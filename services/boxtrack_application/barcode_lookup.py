"""One barcode, one call: the household first, online providers last (#237).

| Step | Source | Runs |
| --- | --- | --- |
| 1 | The household's Types and stock | Always |
| 2 | Global types | Always; empty until #238 |
| 3 | The instance-wide cache | Always |
| 4, 5 | Open Food Facts, UPCitemdb | Unless the household turned online lookup off |

The first hit ends it. A miss, an error, a timeout, a provider that is off or
one that is being left alone goes on to the next step. Nothing is ever created.

The limits, the circuit breakers and the log's memory live in this process. With
several server processes each has its own; they start empty.
"""
from collections import deque
from datetime import date, datetime, timedelta, timezone
import logging
from queue import Empty, SimpleQueue
import re
from threading import BoundedSemaphore, Lock, Thread
from time import monotonic
from typing import Protocol
from uuid import UUID

from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from services.boxtrack_persistence.barcode_cache import CachedAnswer, read_answer, store_answer
from .barcode_codes import equivalent_codes, is_product_code, normalized_code
from .barcode_providers import ProviderDeclined, ProviderError, ProviderTimeout, Suggestion
from .household_settings import HouseholdSettingsService
from .inventory_reads import InventoryReadService

PROVIDER_SECONDS, TOTAL_SECONDS = 2.0, 4.0
HIT_DAYS, NOT_FOUND_DAYS = 180, 7
# Only for fairness: one household must not use up what all of them share. What a
# provider allows is a limit of the whole server (`BarcodeProvider.limits`).
LOOKUPS_PER_MINUTE = 30
HOUSEHOLD_LIMIT_VARIABLE = "BOXTRACK_LOOKUP_HOUSEHOLD_LIMIT"
BREAKER_FAILURES, BREAKER_SECONDS = 3, 300
CALLS_AT_ONCE = 4  # per provider
LOG_SECONDS = 3600

logger = logging.getLogger("boxtrack.barcode_lookup")


def household_limit(environ) -> int:
    """Online lookups of one household in a minute."""
    value = environ.get(HOUSEHOLD_LIMIT_VARIABLE) or str(LOOKUPS_PER_MINUTE)
    if not re.fullmatch(r"[1-9][0-9]{0,4}", value):
        raise ValueError(f"{HOUSEHOLD_LIMIT_VARIABLE} must be a whole number from 1 to 99999")
    return int(value)


class GlobalTypes(Protocol):
    """Step 2. #238 supplies the real one."""

    def by_barcode(self, codes: tuple[str, ...]) -> tuple[dict, ...]:
        """The global Types with any of these exact codes."""


class NoGlobalTypes:
    def by_barcode(self, codes):
        return ()


class Admission:
    """Leave to ask a provider once. Settled exactly once, by who got it."""

    def __init__(self, opened: int, trial: bool):
        self.opened, self.trial = opened, trial


class CircuitBreaker:
    """Leaves a provider alone for a while after several failures in a row.

    | State | A request | How it ends |
    | --- | --- | --- |
    | Closed | Is admitted | BREAKER_FAILURES failures in a row open it |
    | Open | Is refused | After BREAKER_SECONDS one request is admitted, the trial |
    | Trial | Is refused, all but the one | Its answer closes the circuit, its failure opens it anew |

    Requests overlap. So an answer counts only for the state in which its request was
    admitted: one from before the circuit opened neither closes it nor keeps it open.
    """

    def __init__(self, clock=monotonic):
        self._clock, self._lock = clock, Lock()
        self._failures = 0
        self._opened = 0  # how often; tells requests from before and after apart
        self._trial_from: float | None = None  # None while it is closed
        self._trial: Admission | None = None

    def admit(self) -> Admission | None:
        with self._lock:
            if self._trial_from is None:
                return Admission(self._opened, trial=False)
            if self._trial is not None or self._clock() < self._trial_from:
                return None
            self._trial = Admission(self._opened, trial=True)
            return self._trial

    def settle(self, admission: Admission, works: bool | None) -> None:
        """`works` is None when the provider was not asked after all: nothing is known,
        so nothing changes, and the next request can be the trial at once."""
        with self._lock:
            if admission.trial:
                if admission is not self._trial:
                    return
                self._trial = None
                if works:
                    self._failures, self._trial_from = 0, None
                elif works is False:
                    self._open()
            elif works is not None and admission.opened == self._opened:
                self._failures = 0 if works else self._failures + 1
                if self._failures >= BREAKER_FAILURES:
                    self._open()

    def _open(self):
        self._opened += 1
        self._trial_from = self._clock() + BREAKER_SECONDS


class RollingLimit:
    """At most `count` in any `seconds`, for every rule. Each key is counted on its own."""

    def __init__(self, *rules: tuple[int, int], clock=monotonic):
        self._rules, self._longest = rules, max(seconds for _, seconds in rules)
        self._clock, self._lock = clock, Lock()
        self._recent: dict[object, deque[float]] = {}

    def take(self, key=None) -> float | None:
        """What was taken, for `give_back`, or None when there is no room."""
        with self._lock:
            now = self._clock()
            # Also forgets households that have stopped, so this cannot grow.
            for known in list(self._recent):
                times = self._recent[known]
                while times and times[0] <= now - self._longest:
                    times.popleft()
                if not times:
                    del self._recent[known]
            times = self._recent.get(key, ())
            if any(sum(moment > now - seconds for moment in times) >= count for count, seconds in self._rules):
                return None
            self._recent.setdefault(key, deque()).append(now)
            return now

    def give_back(self, taken: float, key=None) -> None:
        with self._lock:
            times = self._recent.get(key, ())
            if taken in times:  # otherwise it is so old that it no longer counts
                times.remove(taken)


class OccasionalLog:
    """The same problem is reported at most once an hour."""

    def __init__(self, clock=monotonic):
        self._clock, self._lock = clock, Lock()
        self._last: dict[str, float] = {}

    def warn(self, problem: str, message: str, *values) -> None:
        with self._lock:
            now = self._clock()
            if problem in self._last and now < self._last[problem] + LOG_SECONDS:
                return
            self._last[problem] = now
        logger.warning(message + " Reported at most once an hour.", *values)


class NotAsked(Exception):
    """No request was started. So it costs no quota, and says nothing about the provider."""

    def __init__(self, outcome: str):
        super().__init__(outcome)
        self.outcome = outcome


class ProviderRequest:
    """One request to a provider, in a thread of its own.

    A provider's own timeouts do not cover looking up the server's name: without
    a network that alone can take 10 seconds or more. So we never wait for the
    request itself. One that hangs ends by itself, and few can pile up.

    It takes a slot and a part of the quota. The quota of a day is small, and a slot
    that is lost is lost until the server restarts. So `_begun` decides, once, who is
    responsible for them. As long as the thread has not begun, that is the one who asks:
    whatever goes wrong, both are given back and nothing is sent. Once it has begun, the
    request counts, and the thread frees the slot.
    """

    def __init__(self, name: str, provider, code: str, seconds: float, slots, quota: RollingLimit):
        # All that needs memory comes first, while there is nothing to give back.
        self._provider, self._code, self._seconds = provider, code, seconds
        self._slots, self._quota, self._taken = slots, quota, None
        self._begun, self._answers = Lock(), SimpleQueue()
        self._thread = Thread(target=self._run, name=f"barcode-{name}", daemon=True)

    def start(self) -> None:
        if not self._slots.acquire(blocking=False):
            raise NotAsked("error")
        try:
            self._taken = self._quota.take()
            if self._taken is None:
                raise NotAsked("rate_limited")
            self._thread.start()
        except BaseException as problem:
            # `Thread.start` can also fail after the thread has begun. Then its answer counts.
            if self._withdraw() or not isinstance(problem, Exception):
                raise

    def answer(self) -> Suggestion | None:
        try:
            suggestion, error = self._answers.get(timeout=self._seconds)
        except Exception:
            if self._withdraw():  # the thread has died, or never got its turn
                raise NotAsked("error") from None
            raise ProviderTimeout() from None
        if error is not None:
            raise error
        return suggestion

    def _withdraw(self) -> bool:
        """Give back what was taken, unless the request has begun."""
        if not self._begun.acquire(blocking=False):
            return False
        try:
            if self._taken is not None:
                self._quota.give_back(self._taken)
        finally:
            self._slots.release()
        return True

    def _run(self):
        if not self._begun.acquire(blocking=False):
            return  # withdrawn: nobody waits for it, and nothing was paid
        try:
            answer = self._provider.look_up(self._code, self._seconds), None
        except Exception as error:
            answer = None, error
        finally:
            self._slots.release()
        self._answers.put(answer)


class OnlineLookup:
    """Steps 4 and 5, with everything that protects the providers and us.

    One for the whole application, so both API versions share the limits. The
    household is only counted here; it never reaches a provider.
    """

    def __init__(self, providers, *, per_household: int = LOOKUPS_PER_MINUTE, clock=monotonic):
        self.providers = {provider.name: provider for provider in providers}
        self._clock = clock
        self._breakers = {name: CircuitBreaker(clock) for name in self.providers}
        self._slots = {name: BoundedSemaphore(CALLS_AT_ONCE) for name in self.providers}
        self._household = RollingLimit((per_household, 60), clock=clock)
        # Providers count requests by address, so all households share these.
        self._service = {name: RollingLimit(*provider.limits, clock=clock) for name, provider in self.providers.items()}
        self.log = OccasionalLog(clock)

    def skipped(self, outcome: str) -> list[dict]:
        return [{"provider": name, "outcome": outcome} for name in self.providers]

    def ask(self, code: str, *, group_id: UUID) -> tuple[str | None, Suggestion | None, list[dict]]:
        """The provider that knew the code, its suggestion, and how each one answered."""
        if self._household.take(group_id) is None:
            return None, None, self.skipped("rate_limited")
        attempts, deadline = [], self._clock() + TOTAL_SECONDS
        for name, provider in self.providers.items():
            outcome, suggestion = self._ask_one(name, provider, code, deadline)
            attempts.append({"provider": name, "outcome": outcome})
            if suggestion is not None:
                return name, suggestion, attempts
        return None, None, attempts

    def _ask_one(self, name, provider, code, deadline):
        seconds = min(PROVIDER_SECONDS, deadline - self._clock())
        if seconds <= 0:
            return "timeout", None  # our time is up; that says nothing about this provider
        breaker = self._breakers[name]
        admission = breaker.admit()
        if admission is None:
            return "circuit_open", None
        works = None  # unknown until it has been asked
        try:
            suggestion = self._request(name, provider, code, seconds)
            works = True
            return ("miss" if suggestion is None else "hit"), suggestion
        except NotAsked as skipped:
            if skipped.outcome == "rate_limited":
                self.log.warn(f"{name}:used_up", "Online barcode lookup: this server has used all requests that %s allows for now.", provider.host)
            else:
                self._report(provider, "busy")
            return skipped.outcome, None  # the next provider may have room
        except Exception as error:
            works = isinstance(error, ProviderDeclined)  # it answered, only not about this code
            self._report(provider, error.reason if isinstance(error, ProviderError) else "answer")
            return ("timeout" if isinstance(error, ProviderTimeout) else "error"), None
        finally:
            breaker.settle(admission, works)  # always: a trial that nobody settles would block all others

    def _request(self, name, provider, code, seconds) -> Suggestion | None:
        """The provider's answer or its failure. Whatever goes wrong before it has been
        asked is NotAsked, also when this server has no memory or thread for a request."""
        try:
            request = ProviderRequest(name, provider, code, seconds, self._slots[name], self._service[name])
            request.start()
        except NotAsked:
            raise
        except Exception:
            raise NotAsked("error") from None
        return request.answer()

    def _report(self, provider, reason):
        """For the operator. Never the barcode, the household or the provider's words."""
        if reason in ("network", "timeout"):
            # One line for all of them: if one is blocked, the others are too.
            self.log.warn("connection", "Online barcode lookup: no answer from %s (%s). If this server blocks "
                          "outbound HTTPS, allow it to %s, or turn off online lookup for the household.",
                          provider.host, reason, " and ".join(each.host for each in self.providers.values()))
        else:
            self.log.warn(f"{provider.name}:{reason}", "Online barcode lookup: %s gave no usable answer (%s).",
                          provider.host, {"limit": "its request limit is reached", "status": "unexpected HTTP status",
                                          "refused": "it refuses this server or its key",
                                          "declined": "it did not take a code",
                                          "answer": "unexpected answer", "busy": "this server has no room for another call"}.get(reason, "error"))


def _today() -> date:
    return datetime.now(timezone.utc).date()


class BarcodeLookupService:
    def __init__(self, engine: Engine, *, reads: InventoryReadService, settings: HouseholdSettingsService,
                 online: OnlineLookup, global_types: GlobalTypes = NoGlobalTypes(), today=_today):
        """`reads` and `settings` check the household's access themselves, on every call."""
        if not isinstance(reads, InventoryReadService) or not isinstance(settings, HouseholdSettingsService):
            raise TypeError("Trusted inventory reads and settings are required")
        if not isinstance(online, OnlineLookup):
            raise TypeError("The application's online lookup is required")
        self._engine, self._reads, self._settings = engine, reads, settings
        self._online, self._global_types, self._today = online, global_types, today

    def look_up(self, code: str, *, account_id: UUID, group_id: UUID) -> dict:
        """No database transaction is open while a provider is asked."""
        scope = {"account_id": account_id, "group_id": group_id}
        codes, key = equivalent_codes(code), normalized_code(code)
        household = self._reads.barcode_matches(codes, **scope)
        attempts = []
        answer = {"code": key, "source": "none", "cached": False, "household": household, "global": [],
                  "suggestion": None, "attribution": None, "attempts": attempts}

        def suggest(provider, suggestion):
            answer.update(source=provider, attribution=self._online.providers[provider].attribution(key),
                          suggestion={"name": suggestion.name, "brand": suggestion.brand, "quantity": suggestion.quantity})
            return answer

        def step(name, found):
            attempts.append({"provider": name, "outcome": "hit" if found else "miss"})
            return found

        if step("household", household["types"]):
            return {**answer, "source": "household"}
        if step("global", found := list(self._global_types.by_barcode(codes))):
            return {**answer, "source": "global", "global": found}

        try:
            stored = read_answer(self._engine, key, today=self._today())
        except SQLAlchemyError as error:
            self._cache_failed(error)
            attempts.append({"provider": "cache", "outcome": "error"})
            stored = None
        else:
            # An answer of a provider that this version no longer has cannot be credited.
            if stored is not None and stored.provider is not None and stored.provider not in self._online.providers:
                stored = None
            step("cache", stored is not None and stored.provider is not None)
        answer["cached"] = stored is not None
        if stored is not None and stored.provider is not None:
            return suggest(stored.provider, stored)

        if not self._settings.online_lookup(**scope):
            attempts += self._online.skipped("disabled")
            return answer
        if stored is not None:
            return answer  # no provider knew it, less than NOT_FOUND_DAYS ago
        if not is_product_code(key):
            attempts += self._online.skipped("unsupported")
            return answer

        provider, suggestion, asked = self._online.ask(key, group_id=group_id)
        attempts += asked
        if suggestion is not None:
            self._store(key, CachedAnswer(provider, suggestion.name, suggestion.brand, suggestion.quantity), HIT_DAYS)
            return suggest(provider, suggestion)
        # Only when every provider has searched for it. One that did not may know it.
        if asked and all(attempt["outcome"] == "miss" for attempt in asked):
            self._store(key, CachedAnswer(None), NOT_FOUND_DAYS)
        return answer

    def _store(self, code, answer, days):
        today = self._today()
        try:
            store_answer(self._engine, code, answer, expires_on=today + timedelta(days=days), today=today)
        except SQLAlchemyError as error:
            self._cache_failed(error)  # the answer itself is still good

    def _cache_failed(self, error):
        self._online.log.warn("cache", "Barcode lookup cache is not available (%s).", type(error).__name__)
