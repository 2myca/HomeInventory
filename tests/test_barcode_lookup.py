"""Barcode lookup without a database (#237): codes, provider clients and what protects them.

No test reaches the internet. The provider clients talk to a fake server on this
machine, so the request is checked as it leaves, byte for byte. Both-engine coverage is
in integration_shared_persistence.py, the HTTP contract in integration_local_inventory_http.py.
"""
import inspect
import json
from pathlib import Path
from queue import SimpleQueue
import re
import socket
from threading import Event, Semaphore, Thread, current_thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch
from uuid import UUID

from services.boxtrack_application import barcode_lookup, barcode_providers
from services.boxtrack_application.barcode_codes import equivalent_codes, is_product_code, normalized_code
from services.boxtrack_application.barcode_lookup import (
    BREAKER_FAILURES, BREAKER_SECONDS, CALLS_AT_ONCE, LOOKUPS_PER_MINUTE, CircuitBreaker, OnlineLookup, household_limit)
from services.boxtrack_application.barcode_providers import (
    APP_NAME, APP_VERSION, BarcodeProvider, JsonClient, OpenFoodFacts, ProviderDeclined, ProviderError, ProviderTimeout, Suggestion, UpcItemDb,
    clean_text, default_providers, user_agent)
from services.boxtrack_persistence.models import BarcodeLookupCache

ROOT = Path(__file__).resolve().parents[1]
GROUP, OTHER = (UUID(f"018f0000-0000-7000-8000-00000000000{n}") for n in (1, 2))
UPC, EAN, PLAIN = "036000291452", "0036000291452", "4006381333931"
AGENT = "Comb/0.1.0 (https://example.test/contact)"
LOG = "boxtrack.barcode_lookup"


class BarcodeCodeTests(unittest.TestCase):
    def test_a_upc_and_its_ean_are_one_product_and_nothing_else_is(self):
        self.assertEqual(equivalent_codes(UPC), (UPC, EAN))
        self.assertEqual(equivalent_codes(EAN), (EAN, UPC))
        self.assertEqual({normalized_code(UPC), normalized_code(EAN)}, {EAN})
        for code in (PLAIN, "00036000291452", "36000291452", "96385074", "7", "0", "0" * 14, "1" * 64):
            with self.subTest(code=code):
                self.assertEqual((equivalent_codes(code), normalized_code(code)), ((code,), code))

    def test_only_a_correct_gtin_is_a_product_code(self):
        for code in (UPC, EAN, PLAIN, "96385074", "00036000291452", "10036000291459"):
            self.assertTrue(is_product_code(code), code)
        # A wrong digit, two swapped ones, and lengths that no product code has.
        for code in ("036000291453", "4006381333913", "96385075", "7", "12345678901", "123456789012345", "1" * 64):
            self.assertFalse(is_product_code(code), code)


class FakeServer:
    """One provider on this machine. It keeps every request as received and sends raw bytes back."""

    def __init__(self, answer):
        self.requests, self.released = [], Event()
        self._answer, self._socket = answer, socket.create_server(("127.0.0.1", 0))
        self.base = f"http://127.0.0.1:{self._socket.getsockname()[1]}"
        self._thread = Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        while True:
            try:
                connection, _ = self._socket.accept()
            except OSError:
                return
            with connection:
                received = b""
                while b"\r\n\r\n" not in received and (part := connection.recv(65536)):
                    received += part
                self.requests.append(received)
                try:
                    self._answer(connection, self)
                except OSError:
                    pass  # the client has given up

    def close(self):
        self.released.set()
        self._socket.shutdown(socket.SHUT_RDWR)
        self._socket.close()
        self._thread.join(5)


def reply(status, body, *headers):
    body = body if isinstance(body, bytes) else json.dumps(body).encode()
    head = [f"HTTP/1.1 {status} Fixture", f"Content-Length: {len(body)}", "Content-Type: application/json", *headers]
    return lambda connection, _server: connection.sendall("\r\n".join(head).encode() + b"\r\n\r\n" + body)


def off_error(message, result="product_not_found", *more):
    """An Open Food Facts failure, as its server builds it (APIProductRead.pm)."""
    return {"code": EAN, "status": "failure", "warnings": [], "result": {"id": result, "name": "Fixture"},
            "errors": [{"message": {"id": name}, "field": {"id": "code", "value": EAN}, "impact": {"id": "failure"}} for name in (*more, message)]}


def off_product(**product):
    return {"code": EAN, "status": "success", "warnings": [], "errors": [], "result": {"id": "product_found", "name": "Product found"}, "product": product}


def upc_items(*items):
    return {"code": "OK", "total": len(items), "offset": 0, "items": list(items)}


# What each provider sends when it has searched and found nothing. Only this may be stored as "not found".
NOT_FOUND = {"openfoodfacts": (404, off_error("product_not_found")), "upcitemdb": (200, upc_items())}
A_PRODUCT = {"openfoodfacts": (200, off_product(product_name="Recovered")), "upcitemdb": (200, upc_items({"title": "Recovered"}))}
NO_NAME = {"openfoodfacts": (200, off_product(brands="Example")), "upcitemdb": (200, upc_items({"title": "", "brand": "Example"}))}
# The provider works, but has not said whether it knows the code.
DECLINED = {
    "openfoodfacts": ((404, off_error("product_found_with_a_different_product_type", "product_found_with_a_different_product_type")),
                      (404, off_error("product_not_found", "product_not_found", "invalid_code"))),
    "upcitemdb": ((400, {"code": "INVALID_UPC", "message": "x"}), (404, {"code": "NOT_FOUND", "message": "x"})),
}
# Friendly looking answers of something else, or of a provider in trouble: (reason, status, body).
UNUSABLE = {
    "openfoodfacts": (
        ("answer", 404, {"message": "route not found"}), ("answer", 404, {}), ("answer", 404, {"status": 0, "status_verbose": "product not found"}),
        ("answer", 404, {"status": "failure"}), ("answer", 404, {"result": {"id": "product_not_found"}}), ("answer", 404, {"status": "failure", "result": "product_not_found"}),
        ("answer", 404, off_error("invalid_api_method", "unknown")), ("answer", 200, NOT_FOUND["openfoodfacts"][1]), ("answer", 400, NOT_FOUND["openfoodfacts"][1]),
        ("answer", 200, {}), ("answer", 200, {"product": {}}), ("answer", 200, {**off_product(), "status": "failure"}), ("answer", 200, {**off_product(), "result": None}),
        ("answer", 200, {**off_product(), "product": None}), ("answer", 200, {**off_product(), "product": []}), ("answer", 404, off_product())),
    "upcitemdb": (
        ("limit", 200, {"code": "EXCEED_LIMIT", "items": []}), ("limit", 200, {"code": "TOO_FAST", "items": []}), ("answer", 200, {"code": "SERVER_ERR", "items": []}),
        ("answer", 200, {"items": []}), ("answer", 200, {"code": "ok", "items": []}), ("answer", 200, {"code": ["OK"], "items": []}), ("answer", 200, {"code": "NEW", "items": []}),
        ("answer", 200, {"code": "NOT_FOUND", "items": []}), ("answer", 200, {"code": "OK"}), ("answer", 200, {"code": "OK", "items": None}), ("answer", 200, {"code": "OK", "items": ["text"]}),
        ("answer", 404, {"message": "route not found"}), ("answer", 404, upc_items()), ("answer", 400, {"code": "INVALID_QUERY", "message": "x"}), ("answer", 400, upc_items())),
}


class ProviderClientTests(unittest.TestCase):
    def ask(self, provider, answer, code=EAN, seconds=2.0):
        """The provider's result, and the server that saw the request."""
        server = FakeServer(answer if callable(answer) else reply(*answer))
        self.addCleanup(server.close)
        with patch.dict("os.environ", {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}):
            client = provider(JsonClient(AGENT), base=server.base)
            return client.look_up(code, seconds), server

    def refused(self, provider, answer, reason, seconds=2.0):
        with self.assertRaises(ProviderError) as caught:
            self.ask(provider, answer, seconds=seconds)
        self.assertEqual(caught.exception.reason, reason)
        self.assertEqual(isinstance(caught.exception, ProviderTimeout), reason == "timeout")
        # The address has the barcode in it, so no error may carry it into a log.
        self.assertIsNone(caught.exception.__cause__)
        self.assertNotRegex(repr(caught.exception), r"[0-9]{8}")

    def test_only_the_barcode_and_the_app_leave_the_server(self):
        for provider, code, target in (
                (OpenFoodFacts, EAN, f"/api/v3/product/{EAN}?fields=product_name,generic_name,brands,quantity"),
                (OpenFoodFacts, PLAIN, f"/api/v3/product/{PLAIN}?fields=product_name,generic_name,brands,quantity"),
                (UpcItemDb, EAN, f"/prod/trial/lookup?upc={UPC}"), (UpcItemDb, PLAIN, f"/prod/trial/lookup?upc={PLAIN}")):
            with self.subTest(provider=provider.name, code=code):
                _, server = self.ask(provider, NOT_FOUND[provider.name], code)
                request, = server.requests  # one request, no retry
                head, body = request.decode("ascii").split("\r\n\r\n")
                line, *headers = head.split("\r\n")
                self.assertEqual((line, body), (f"GET {target} HTTP/1.1", ""))
                self.assertEqual({name.lower(): value for name, value in (header.split(": ", 1) for header in headers)}, {
                    "host": server.base.removeprefix("http://"), "user-agent": AGENT, "accept": "application/json",
                    "accept-encoding": "identity", "connection": "close"})

    def test_a_provider_is_given_nothing_but_the_code_and_its_time(self):
        for provider in (BarcodeProvider, OpenFoodFacts, UpcItemDb):
            self.assertEqual(list(inspect.signature(provider.look_up).parameters), ["self", "code", "seconds"])

    def test_the_real_providers_are_asked_over_https(self):
        for provider in default_providers({}):
            self.assertEqual(provider._base, f"https://{provider.host}")
        self.assertEqual([provider.name for provider in default_providers({})], ["openfoodfacts", "upcitemdb"])
        # What they allow one address, as published on 2026-12-29.
        self.assertEqual([provider.limits for provider in default_providers({})], [((15, 60),), ((6, 60), (100, 86400))])

    def test_user_agent_names_the_app_and_a_configured_contact(self):
        self.assertEqual(user_agent({}), f"{APP_NAME}/{APP_VERSION} (https://github.com/2myca/HomeInventory)")
        self.assertEqual(user_agent({"BOXTRACK_LOOKUP_CONTACT_URL": "https://example.test/contact"}), AGENT)
        for contact in ("http://example.test", "example.test", "mailto:me@example.test", "https://", "https://example.test/a b",
                        "https://example.test/\r\nX-Household: 1", "https://example.test/)", "https://exämple.test", "https://example.test/" + "a" * 200):
            with self.subTest(contact=contact), self.assertRaisesRegex(ValueError, "BOXTRACK_LOOKUP_CONTACT_URL"):
                default_providers({"BOXTRACK_LOOKUP_CONTACT_URL": contact})

    def test_an_optional_key_goes_to_upcitemdb_alone(self):
        key = "fixture-key"
        trial, paid = (default_providers(environ) for environ in ({"BOXTRACK_UPCITEMDB_KEY": ""}, {"BOXTRACK_UPCITEMDB_KEY": key}))
        self.assertEqual([provider.limits for provider in paid], [((15, 60),), ((15, 30), (20000, 86400))])
        self.assertEqual(UpcItemDb.limits, trial[1].limits)  # a key changes one provider, not the class
        self.assertEqual(trial[1]._headers, {})
        self.assertNotIn(key, str(vars(paid[0])) + str(vars(paid[0]._client)))
        found, server = self.ask(lambda client, base: UpcItemDb(client, key=key, base=base), (200, upc_items({"title": "Lamp"})))
        self.assertEqual(found, Suggestion("Lamp"))
        line, *headers = server.requests[0].decode("ascii").split("\r\n\r\n")[0].split("\r\n")
        self.assertEqual(line, f"GET /prod/v1/lookup?upc={UPC} HTTP/1.1")
        sent = {name.lower(): value for name, value in (header.split(": ", 1) for header in headers)}
        self.assertEqual({name: sent.pop(name) for name in ("user_key", "key_type")}, {"user_key": key, "key_type": "3scale"})
        self.assertEqual(set(sent), {"host", "user-agent", "accept", "accept-encoding", "connection"})
        for wrong in ("two words", "line\r\nX: 1", "schlüssel", "k" * 201):
            with self.assertRaises(ValueError) as caught:
                default_providers({"BOXTRACK_UPCITEMDB_KEY": wrong})
            self.assertNotIn(wrong, str(caught.exception))

    def test_open_food_facts_answers(self):
        product = {"product_name": "Tomato ketchup", "generic_name": "Sauce", "brands": "Example, Other", "quantity": "570 g"}
        for change, expected in (
                ({}, Suggestion("Tomato ketchup", "Example", "570 g")),
                ({"product_name": " "}, Suggestion("Sauce", "Example", "570 g")),
                ({"brands": None, "quantity": ""}, Suggestion("Tomato ketchup")),
                ({"brands": ["Example"], "quantity": 570}, Suggestion("Tomato ketchup")),
                ({"product_name": None, "generic_name": None}, None),  # a brand alone is no name
                ({"product_name": "A\u0000B\n\tC\ud800 " + "d" * 300}, Suggestion("A B C " + "d" * 194, "Example", "570 g"))):
            with self.subTest(change=change):
                found, _ = self.ask(OpenFoodFacts, (200, off_product(**{**product, **change})))
                self.assertEqual(found, expected)
        for status in ("success_with_warnings", "success_with_errors"):  # such as a code that it had to normalise
            self.assertEqual(self.ask(OpenFoodFacts, (200, {**off_product(product_name="Ketchup"), "status": status}))[0], Suggestion("Ketchup"))

    def test_upcitemdb_answers(self):
        item = {"title": "Tomato ketchup", "brand": "Example", "size": "20 oz", "offers": [{"merchant": "x" * 9000}], "images": ["https://x.test/1"]}
        for items, expected in (([item], Suggestion("Tomato ketchup", "Example", "20 oz")),
                                ([{**item, "title": ""}, "text", {**item, "title": "Second", "brand": "", "size": None}], Suggestion("Second")),
                                ([{**item, "title": None}], None)):
            with self.subTest(expected=expected):
                self.assertEqual(self.ask(UpcItemDb, (200, upc_items(*items)))[0], expected)
        for code in ("EXCEED_LIMIT", "TOO_FAST"):
            self.refused(UpcItemDb, (429, {"code": code}, "X-RateLimit-Remaining: 0"), "limit")

    def test_only_a_searched_and_not_found_answer_is_a_miss(self):
        for provider in (OpenFoodFacts, UpcItemDb):
            for answer in (NOT_FOUND[provider.name], NO_NAME[provider.name]):
                self.assertIsNone(self.ask(provider, answer)[0])
            for answer in DECLINED[provider.name]:
                with self.subTest(provider=provider.name, answer=answer), self.assertRaises(ProviderDeclined):
                    self.ask(provider, answer)
            for reason, *answer in UNUSABLE[provider.name]:
                with self.subTest(provider=provider.name, answer=answer):
                    self.refused(provider, answer, reason)

    def test_failures_of_the_server_and_the_network(self):
        page = b"<html>Sign in to this network</html>"
        for provider in (OpenFoodFacts, UpcItemDb):
            with self.subTest(provider=provider.name):
                for status in (401, 403):  # a wrong key, or an address that is blocked
                    self.refused(provider, (status, {"code": "AUTH_ERR"}), "refused")
                for status in (500, 502, 503):
                    self.refused(provider, (status, {"product": {"product_name": "No"}, "items": [{"title": "No"}]}), "status")
                self.refused(provider, (429, {}), "limit")
                for status, body in ((200, page), (404, page), (200, b"[]"), (200, b"\xff"), (200, b'{"product": '), (200, b"[" * 100000), (200, b"")):
                    self.refused(provider, (status, body), "answer")
                self.refused(provider, (200, b'{"a": "' + b"x" * barcode_providers.MAX_ANSWER_BYTES + b'"}'), "answer")
                self.refused(provider, lambda connection, _: None, "network")  # closed without an answer
                self.refused(provider, lambda connection, _: connection.sendall(b"nonsense\r\n\r\n"), "network")

    def test_a_redirect_is_never_followed(self):
        target = FakeServer(reply(200, {"product": {"product_name": "Elsewhere"}, "items": [{"title": "Elsewhere"}]}))
        self.addCleanup(target.close)
        for status in (301, 302, 303, 307, 308):
            for provider in (OpenFoodFacts, UpcItemDb):
                self.refused(provider, (status, {}, f"Location: {target.base}/"), "status")
        self.assertEqual(target.requests, [])

    def test_nobody_listens(self):
        with socket.create_server(("127.0.0.1", 0)) as unused:
            base = f"http://127.0.0.1:{unused.getsockname()[1]}"
        with patch.dict("os.environ", {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"}), self.assertRaises(ProviderError) as caught:
            OpenFoodFacts(JsonClient(AGENT), base=base).look_up(EAN, 1.0)
        self.assertEqual(caught.exception.reason, "network")

    def test_a_silent_server_and_one_that_sends_a_byte_at_a_time_time_out(self):
        def drip(connection, server):
            connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100000\r\n\r\n")
            while not server.released.wait(0.05):  # never quiet for as long as the socket's timeout
                connection.sendall(b" ")
        for answer in (lambda _, server: server.released.wait(10), drip):
            started = monotonic()
            self.refused(OpenFoodFacts, answer, "timeout", seconds=0.3)
            self.assertLess(monotonic() - started, 2)

    def test_suggestion_text_is_one_bounded_line(self):
        for value, expected in ((" a \r\n b\u2028c\x7f ", "a b c"), ("\ud83d", None), ("", None), (None, None), (5, None), ("Crème 🍮", "Crème 🍮"),
                                ("x" * 99 + " y", "x" * 99)):
            self.assertEqual(clean_text(value, 100), expected)


class FakeProvider:
    """`answer` is a suggestion, None for a miss, an error to raise, or a function to call."""

    def __init__(self, name, answer=None, *limits):
        self.name, self.host, self.answer, self.asked = name, f"{name}.example.test", answer, []
        self.limits = limits or ((1_000_000, 60),)

    def look_up(self, code, seconds):
        self.asked.append((code, seconds))
        answer = self.answer() if callable(self.answer) else self.answer
        if isinstance(answer, Exception):
            raise answer
        return answer

    def attribution(self, code):
        return None


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class OnlineLookupTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.first, self.second = FakeProvider("openfoodfacts"), FakeProvider("upcitemdb")
        self.online = OnlineLookup((self.first, self.second), clock=self.clock)
        logs = self.assertLogs(LOG, "WARNING")  # every test starts with one line, so this never fails
        self.logs = logs.__enter__()
        self.addCleanup(logs.__exit__, None, None, None)
        barcode_lookup.logger.warning("start")

    def lines(self):
        return [record.getMessage() for record in self.logs.records[1:]]

    def ask(self, group=GROUP, code=EAN):
        """Outcomes in order, and the suggestion."""
        name, suggestion, attempts = self.online.ask(code, group_id=group)
        self.assertEqual([attempt["provider"] for attempt in attempts], ["openfoodfacts", "upcitemdb"][:len(attempts)])
        self.assertEqual(name, attempts[-1]["provider"] if suggestion else None)
        return [attempt["outcome"] for attempt in attempts], suggestion

    def test_the_first_hit_ends_it_and_everything_else_falls_through(self):
        found = Suggestion("Ketchup")
        self.first.answer = found
        self.assertEqual(self.ask(), (["hit"], found))
        self.assertEqual(self.second.asked, [])
        self.second.answer = found
        # A miss in between, so that the circuit stays closed.
        for answer, outcome in ((ProviderError("status"), "error"), (None, "miss"), (ProviderError("limit"), "error"), (None, "miss"),
                                (ProviderTimeout(), "timeout"), (None, "miss"), (KeyError("bug"), "error")):
            self.first.answer = answer
            self.assertEqual(self.ask(), ([outcome, "hit"], found))
        self.first.answer = self.second.answer = None
        self.assertEqual(self.ask(), (["miss", "miss"], None))
        self.assertEqual({code for code, _ in self.first.asked + self.second.asked}, {EAN})

    def test_the_circuit_opens_after_repeated_failures_and_recovers(self):
        for failure, outcome in ((ProviderTimeout(), "timeout"), (ProviderError("limit"), "error")):
            with self.subTest(outcome=outcome):
                self.first.answer = failure
                self.first.asked.clear()
                for _ in range(BREAKER_FAILURES):
                    self.assertEqual(self.ask()[0], [outcome, "miss"])
                    self.clock.now += 10
                for _ in range(3):  # left alone, and the other provider still works
                    self.assertEqual(self.ask()[0], ["circuit_open", "miss"])
                self.assertEqual(len(self.first.asked), BREAKER_FAILURES)
                self.clock.now += BREAKER_SECONDS
                self.assertEqual(self.ask()[0], [outcome, "miss"])  # one trial, which fails
                self.assertEqual(self.ask()[0], ["circuit_open", "miss"])
                self.assertEqual(len(self.first.asked), BREAKER_FAILURES + 1)
                self.clock.now += BREAKER_SECONDS
                self.first.answer = None  # a miss is an answer too
                self.assertEqual([self.ask()[0] for _ in range(2)], [["miss", "miss"]] * 2)
                self.first.answer = failure  # closed again: it takes as many failures as before
                self.assertEqual([self.ask()[0][0] for _ in range(BREAKER_FAILURES - 1)], [outcome] * (BREAKER_FAILURES - 1))
                self.first.answer = None
                self.assertEqual(self.ask()[0], ["miss", "miss"])
                self.clock.now += 60

    def test_failures_with_an_answer_in_between_do_not_open_the_circuit(self):
        for answer in (ProviderTimeout(), ProviderTimeout(), None) * 4:
            self.first.answer = answer
            self.assertNotIn("circuit_open", self.ask()[0])
            self.clock.now += 10

    def test_a_declined_code_is_an_error_but_not_the_providers_failure(self):
        """Three shampoos in a row must not switch off the lookup of food."""
        self.first.answer = ProviderDeclined()
        for _ in range(BREAKER_FAILURES * 2):
            self.assertEqual(self.ask()[0], ["error", "miss"])
        self.first.answer = Suggestion("Ketchup")
        self.assertEqual(self.ask()[0], ["hit"])
        line, = self.lines()
        self.assertIn("openfoodfacts.example.test gave no usable answer (it did not take a code)", line)

    def test_only_one_trial_at_a_time(self):
        self.first.answer = ProviderTimeout()
        for _ in range(BREAKER_FAILURES):
            self.ask()
        self.clock.now += BREAKER_SECONDS
        during = []
        def slow():
            during.append(self.ask()[0])  # another scan while the trial is still running
        self.first.answer = slow
        self.assertEqual(self.ask()[0], ["miss", "miss"])
        self.assertEqual(during, [["circuit_open", "miss"]])

    def open_circuit(self):
        self.first.answer = ProviderTimeout()
        for _ in range(BREAKER_FAILURES):
            self.assertEqual(self.ask()[0][0], "timeout")
        self.assertEqual(self.ask()[0][0], "circuit_open")

    def test_a_trial_that_is_not_made_does_not_keep_the_circuit_open(self):
        """The day's quota is still used up when the circuit may be tried, and has room a moment later."""
        self.limited(first=((BREAKER_FAILURES, 1000),))
        self.open_circuit()  # with the last requests of the quota, all at the same moment
        self.clock.now += 999
        self.first.answer = None
        for _ in range(3):  # each could be the trial, and none is made
            self.assertEqual(self.ask()[0], ["rate_limited", "miss"])
        self.assertEqual(len(self.first.asked), BREAKER_FAILURES)
        self.clock.now += 1
        self.assertEqual([self.ask()[0] for _ in range(2)], [["miss", "miss"]] * 2)  # the trial, and closed again

    def test_a_trial_that_cannot_start_does_not_keep_the_circuit_open(self):
        self.limited()
        self.open_circuit()
        self.clock.now += BREAKER_SECONDS
        with patch.object(barcode_lookup.Thread, "start", side_effect=RuntimeError("can't start new thread")):
            self.assertEqual(self.ask()[0], ["error", "error"])
        self.assertEqual(self.ask()[0][0], "timeout")  # the real trial, which fails
        self.assertEqual(self.ask()[0][0], "circuit_open")  # and that does count
        self.clock.now += BREAKER_SECONDS - 1
        self.assertEqual(self.ask()[0][0], "circuit_open")
        self.clock.now += 1
        self.first.answer = None
        self.assertEqual(self.ask()[0], ["miss", "miss"])

    def overlapping(self, count):
        """`count` lookups that have all been sent, each waiting for its own answer.
        `finish(number, answer)` lets one end, waits for it and returns its outcome."""
        self.limited()
        arrived, answers, outcomes = Semaphore(0), [SimpleQueue() for _ in range(count)], [None] * count
        def answer():
            number = int(current_thread().name)
            arrived.release()
            return answers[number].get(timeout=30)
        real_thread, scans = Thread, []
        def scan(number):
            outcomes[number] = self.ask()[0][0]
        def named(*args, **options):  # the call's own thread, by the number of its scan
            return real_thread(*args, **{**options, "name": current_thread().name})
        self.first.answer = answer
        patches = (patch.object(barcode_lookup, "Thread", named), patch.object(barcode_lookup, "PROVIDER_SECONDS", 20), patch.object(barcode_lookup, "TOTAL_SECONDS", 40))
        for each in patches:
            each.start()
            self.addCleanup(each.stop)
        for number in range(count):
            scans.append(real_thread(target=scan, args=(number,), name=str(number), daemon=True))
            scans[-1].start()
            self.assertTrue(arrived.acquire(timeout=10))
        def finish(number, result):
            answers[number].put(result)
            scans[number].join(10)
            self.assertFalse(scans[number].is_alive())
            return outcomes[number]
        return finish

    def test_a_late_answer_does_not_close_a_circuit_that_opened_after_its_request(self):
        finish = self.overlapping(4)  # all sent while the circuit was closed
        self.assertEqual([finish(number, ProviderError("status")) for number in range(3)], ["error"] * 3)
        self.assertEqual(finish(3, None), "miss")  # its own scan still gets the answer
        self.first.answer = None
        self.assertEqual(self.ask()[0], ["circuit_open", "miss"])
        self.clock.now += BREAKER_SECONDS - 1
        self.assertEqual(self.ask()[0], ["circuit_open", "miss"])
        self.assertEqual(len(self.first.asked), 4)
        self.clock.now += 1  # only a trial closes it
        self.assertEqual([self.ask()[0] for _ in range(2)], [["miss", "miss"]] * 2)

    def test_a_late_failure_does_not_keep_a_circuit_open_or_open_it_again(self):
        finish = self.overlapping(4)
        for number in range(3):
            finish(number, ProviderError("status"))
        self.clock.now += BREAKER_SECONDS - 1
        self.assertEqual(finish(3, ProviderError("status")), "error")  # just before the trial is due
        self.clock.now += 1
        self.first.answer = None
        self.assertEqual(self.ask()[0], ["miss", "miss"])

    def test_answers_from_before_do_not_count_after_a_trial_closed_the_circuit(self):
        breaker = CircuitBreaker(self.clock)
        early = [breaker.admit() for _ in range(BREAKER_FAILURES * 2)]
        for admission in early[:BREAKER_FAILURES]:
            breaker.settle(admission, False)
        self.assertIsNone(breaker.admit())
        self.clock.now += BREAKER_SECONDS
        trial = breaker.admit()
        self.assertTrue(trial.trial)
        self.assertIsNone(breaker.admit())  # one trial, however long it takes
        self.clock.now += BREAKER_SECONDS * 10
        self.assertIsNone(breaker.admit())
        breaker.settle(early[-1], True)  # not the trial's answer
        self.assertIsNone(breaker.admit())
        breaker.settle(trial, True)
        for admission in early[BREAKER_FAILURES:-1]:
            breaker.settle(admission, False)
        self.assertFalse(breaker.admit().trial)
        # A trial is settled once. Its admission means nothing for a later one.
        for admission in [breaker.admit() for _ in range(BREAKER_FAILURES)]:
            breaker.settle(admission, False)
        breaker.settle(trial, True)
        self.assertIsNone(breaker.admit())
        self.clock.now += BREAKER_SECONDS
        second = breaker.admit()
        breaker.settle(trial, True)
        self.assertIsNone(breaker.admit())
        breaker.settle(second, None)  # cancelled: the next request is the trial, at once
        self.assertTrue(breaker.admit().trial)

    def test_a_household_has_a_limit_and_the_others_do_not_notice(self):
        for _ in range(LOOKUPS_PER_MINUTE):
            self.assertEqual(self.ask()[0], ["miss", "miss"])
        for provider in (self.first, self.second):
            provider.asked.clear()
        self.assertEqual(self.ask(), (["rate_limited", "rate_limited"], None))
        self.assertEqual(self.first.asked + self.second.asked, [])
        self.assertEqual(self.ask(OTHER)[0], ["miss", "miss"])
        self.clock.now += 59.9
        self.assertEqual(self.ask()[0], ["rate_limited"] * 2)
        self.clock.now += 0.1
        self.assertEqual(self.ask()[0], ["miss", "miss"])
        self.clock.now += 60
        self.ask(OTHER)
        self.assertEqual(set(self.online._household._recent), {OTHER})  # nothing is kept of a household that stopped

    def test_the_limit_of_a_household_can_be_set(self):
        self.assertEqual([household_limit(environ) for environ in ({}, {"BOXTRACK_LOOKUP_HOUSEHOLD_LIMIT": ""}, {"BOXTRACK_LOOKUP_HOUSEHOLD_LIMIT": "5"})], [30, 30, 5])
        for wrong in ("0", "-1", "05", "1.5", " 5", "many", "100000", "\uff15"):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ValueError, "BOXTRACK_LOOKUP_HOUSEHOLD_LIMIT"):
                household_limit({"BOXTRACK_LOOKUP_HOUSEHOLD_LIMIT": wrong})

    def limited(self, first=((1_000_000, 60),), second=((1_000_000, 60),)):
        self.first.limits, self.second.limits = first, second
        self.online = OnlineLookup((self.first, self.second), per_household=1000, clock=self.clock)

    def test_the_limit_of_a_provider_is_shared_by_all_households(self):
        self.limited(first=((4, 60),))
        for group in (GROUP, OTHER, GROUP, OTHER):
            self.assertEqual(self.ask(group)[0], ["miss", "miss"])
        for group in (GROUP, OTHER):  # used up by both together, and only for this provider
            self.assertEqual(self.ask(group)[0], ["rate_limited", "miss"])
        self.assertEqual((len(self.first.asked), len(self.second.asked)), (4, 6))
        self.second.answer = Suggestion("Found")
        self.assertEqual(self.ask()[0], ["rate_limited", "hit"])
        self.clock.now += 60
        self.assertEqual(self.ask()[0], ["miss", "hit"])
        line, = self.lines()  # so that an operator notices, once an hour
        self.assertIn("used all requests that openfoodfacts.example.test allows", line)

    def test_a_provider_can_have_a_limit_for_the_minute_and_for_the_day(self):
        self.limited(second=((2, 60), (5, 86400)))
        outcomes = []
        for _ in range(4):  # one round a minute
            outcomes += [self.ask()[0][1] for _ in range(3)]
            self.clock.now += 60
        self.assertEqual(outcomes, ["miss", "miss", "rate_limited"] * 2 + ["miss"] + ["rate_limited"] * 5)
        self.clock.now += 86400 - 240 - 1
        self.assertEqual(self.ask()[0][1], "rate_limited")
        self.clock.now += 1  # a day after the first two
        self.assertEqual([self.ask()[0][1] for _ in range(3)], ["miss", "miss", "rate_limited"])

    def test_only_requests_that_are_made_use_up_a_provider(self):
        self.limited(first=((BREAKER_FAILURES + 2, 86400),))
        self.first.answer = ProviderTimeout()
        for _ in range(BREAKER_FAILURES + 10):
            self.ask()
        self.assertEqual(len(self.first.asked), BREAKER_FAILURES)  # skipped while the circuit is open
        self.clock.now += BREAKER_SECONDS
        self.first.answer = None
        self.assertEqual([self.ask()[0][0] for _ in range(4)], ["miss", "miss", "rate_limited", "rate_limited"])
        self.second.answer = None
        for _ in range(BREAKER_FAILURES + 1):  # being out of requests is no failure of the provider
            self.assertEqual(self.ask()[0], ["rate_limited", "miss"])
        self.clock.now += 86400
        self.assertEqual(self.ask()[0], ["miss", "miss"])

    def requests_left(self):
        """What the provider would still take today, by asking it. Its own count of calls decides."""
        self.first.answer = None
        before = len(self.first.asked)
        while self.ask()[0][0] == "miss":
            self.assertLess(len(self.first.asked) - before, 100)
        return len(self.first.asked) - before

    def free_slots(self):
        for _ in range(200):  # a call that hung gives its slot back a moment after it ends
            if self.online._slots["openfoodfacts"]._value == CALLS_AT_ONCE:
                return
            sleep(0.01)
        self.fail("A slot was not given back")

    def test_full_slots_cost_no_quota(self):
        released, quota = Event(), CALLS_AT_ONCE + 3
        self.addCleanup(released.set)
        self.limited(first=((1000, 60), (quota, 86400)))
        self.first.answer = lambda: released.wait(30) and None
        with patch.object(barcode_lookup, "PROVIDER_SECONDS", 0.05), patch.object(barcode_lookup, "BREAKER_FAILURES", 99):
            outcomes = [self.ask()[0][0] for _ in range(CALLS_AT_ONCE + 10)]
        self.assertEqual(outcomes, ["timeout"] * CALLS_AT_ONCE + ["error"] * 10)
        self.assertEqual(len(self.first.asked), CALLS_AT_ONCE)
        released.set()
        self.free_slots()
        self.assertEqual(self.requests_left(), 3)  # those that hung were made and count, the others do not
        self.assertEqual(len(self.first.asked), quota)
        self.clock.now += 86399
        self.assertEqual(self.requests_left(), 0)
        self.clock.now += 1
        self.assertEqual(self.requests_left(), quota)

    def test_a_request_that_cannot_start_costs_no_quota(self):
        quota = 5
        self.limited(first=((1000, 60), (quota, 86400)))
        self.first.answer = Suggestion("Never")
        for problem in (RuntimeError("can't start new thread"), MemoryError()):
            with patch.object(barcode_lookup.Thread, "start", side_effect=problem):
                for _ in range(BREAKER_FAILURES + quota + CALLS_AT_ONCE):
                    self.assertEqual(self.ask(), (["error", "error"], None))
        self.assertEqual(self.first.asked, [])
        self.free_slots()
        self.assertEqual(self.requests_left(), quota)  # all of the day, and no circuit has opened
        self.clock.now += 86399
        self.assertEqual(self.requests_left(), 0)
        self.clock.now += 1  # the day starts with the first real request
        self.assertEqual(self.requests_left(), quota)

    def failures_before_a_request(self):
        """Every step before the provider is asked, made to fail."""
        quota = self.online._service["openfoodfacts"]
        return {
            "queue": patch.object(barcode_lookup, "SimpleQueue", side_effect=MemoryError()),
            "lock": patch.object(barcode_lookup, "Lock", side_effect=MemoryError()),
            "thread object": patch.object(barcode_lookup, "Thread", side_effect=MemoryError()),
            "quota": patch.object(quota, "take", side_effect=MemoryError()),
            "thread start": patch.object(barcode_lookup.Thread, "start", side_effect=RuntimeError("can't start new thread")),
        }

    def assert_untouched(self, calls):
        """No call, and nothing is held: at once, not after a while."""
        self.assertEqual(len(self.first.asked), calls)
        self.assertEqual(self.online._slots["openfoodfacts"]._value, CALLS_AT_ONCE)
        self.assertEqual(len(self.online._service["openfoodfacts"]._recent.get(None, ())), calls)

    def test_a_failure_before_a_request_leaves_no_trace(self):
        """Review of #270, finding 4: a queue that could not be made cost a slot for good,
        a part of the day's quota, and counted as the provider's failure."""
        quota = 5
        for step in self.failures_before_a_request():
            with self.subTest(step=step):
                self.limited(first=((1000, 60), (quota, 86400)))
                self.first.asked.clear()
                with self.failures_before_a_request()[step]:
                    for _ in range(BREAKER_FAILURES + CALLS_AT_ONCE + quota):
                        self.assertEqual(self.ask()[0][0], "error")
                self.assert_untouched(calls=0)
                self.first.answer = Suggestion("Found")  # the very next lookup works, at the same moment
                self.assertEqual(self.ask(), (["hit"], Suggestion("Found")))
                self.assertEqual(self.requests_left(), quota - 1)
                self.assertEqual(len(self.first.asked), quota)

    def test_a_failure_before_a_trial_leaves_no_trace(self):
        quota = BREAKER_FAILURES + 3
        for step in self.failures_before_a_request():
            with self.subTest(step=step):
                self.limited(first=((1000, 60), (quota, 86400)))
                self.first.asked.clear()
                self.open_circuit()
                self.free_slots()
                self.clock.now += BREAKER_SECONDS
                with self.failures_before_a_request()[step]:
                    for _ in range(CALLS_AT_ONCE + 2):  # each one is the trial, and is not made
                        self.assertEqual(self.ask()[0][0], "error")
                self.assert_untouched(calls=BREAKER_FAILURES)
                self.first.answer = Suggestion("Found")  # no longer wait: this is the trial, and it closes the circuit
                self.assertEqual([self.ask()[0] for _ in range(2)], [["hit"]] * 2)
                self.assertEqual(self.requests_left(), 1)
                self.assertEqual(len(self.first.asked), quota)

    def test_a_request_counts_once_it_has_begun_even_if_its_start_fails(self):
        """`Thread.start` waits for the new thread, and can run out of memory while it does."""
        self.limited(first=((1000, 60), (5, 86400)))
        self.first.answer = Suggestion("Found")
        start = barcode_lookup.Thread.start
        def start_then_fail(thread):
            start(thread)
            for _ in range(500):
                if self.first.asked:
                    break
                sleep(0.01)
            raise MemoryError()
        with patch.object(barcode_lookup.Thread, "start", start_then_fail):
            self.assertEqual(self.ask(), (["hit"], Suggestion("Found")))
        self.free_slots()
        self.assert_untouched(calls=1)  # one call, paid once, and its slot is free once
        self.assertEqual(self.requests_left(), 4)

    def test_a_request_that_was_given_up_is_never_sent_later(self):
        self.limited(first=((1000, 60), (5, 86400)))
        self.first.answer = Suggestion("Never")
        for problem in (None, MemoryError()):  # the thread never gets its turn, or its start fails
            threads = []
            def start(thread):
                threads.append(thread)
                if problem is not None:
                    raise problem
            with self.subTest(problem=problem), patch.object(barcode_lookup, "PROVIDER_SECONDS", 0.05), patch.object(barcode_lookup.Thread, "start", start):
                for _ in range(BREAKER_FAILURES + CALLS_AT_ONCE):
                    self.assertEqual(self.ask()[0][0], "error")
            for thread in threads:  # and now they do run
                thread.run()
            self.assert_untouched(calls=0)
        self.assertEqual(self.ask()[0], ["hit"])

    def test_quota_and_requests_agree_when_many_ask_at_once(self):
        quota = 25
        self.limited(first=((1000, 60), (quota, 86400)))
        self.first.answer = lambda: sleep(0.002)
        start, started, go = barcode_lookup.Thread.start, [], Event()
        def sometimes(thread):
            started.append(thread)
            if len(started) % 3 == 0:
                raise RuntimeError("can't start new thread")
            start(thread)
        def scan(number):
            go.wait(30)
            for _ in range(6):
                self.online.ask(EAN, group_id=UUID(int=number))
        scans = [Thread(target=scan, args=(number,)) for number in range(12)]
        for each in scans:
            each.start()
        with patch.object(barcode_lookup.Thread, "start", sometimes):
            go.set()
            for each in scans:
                each.join(30)
        self.assertGreater(len(started), 3)  # so some of them did fail
        self.free_slots()
        self.requests_left()
        self.assertEqual(len(self.first.asked), quota)  # not one more, and not one less

    def test_a_provider_that_hangs_costs_two_seconds_and_all_of_them_four(self):
        online = OnlineLookup((self.first, self.second))  # the real clock
        released = Event()
        self.addCleanup(released.set)
        self.first.answer = self.second.answer = lambda: released.wait(30) and None
        with patch.object(barcode_lookup, "PROVIDER_SECONDS", 0.2), patch.object(barcode_lookup, "TOTAL_SECONDS", 0.3):
            started = monotonic()
            _, suggestion, attempts = online.ask(EAN, group_id=GROUP)
            taken = monotonic() - started
        self.assertEqual(([attempt["outcome"] for attempt in attempts], suggestion), (["timeout", "timeout"], None))
        self.assertTrue(0.28 <= taken < 1.5, taken)
        (_, first), (_, second) = self.first.asked + self.second.asked
        self.assertAlmostEqual(first, 0.2, delta=0.02)
        self.assertLess(second, 0.11)  # only what was left of the total
        self.assertEqual((barcode_lookup.PROVIDER_SECONDS, barcode_lookup.TOTAL_SECONDS), (2.0, 4.0))

    def test_without_time_left_a_provider_is_not_asked_or_blamed(self):
        def slow():
            self.clock.now += 4
        self.first.answer = slow
        for _ in range(BREAKER_FAILURES + 1):
            self.assertEqual(self.ask()[0], ["miss", "timeout"])
        self.assertEqual(self.second.asked, [])
        self.first.answer = None
        self.assertEqual(self.ask()[0], ["miss", "miss"])

    def test_hanging_calls_cannot_pile_up(self):
        released = Event()
        self.addCleanup(released.set)
        self.first.answer = lambda: released.wait(30) and None
        with patch.object(barcode_lookup, "PROVIDER_SECONDS", 0.05), patch.object(barcode_lookup, "BREAKER_FAILURES", 99):
            outcomes = [self.ask()[0][0] for _ in range(CALLS_AT_ONCE + 2)]
        self.assertEqual(outcomes, ["timeout"] * CALLS_AT_ONCE + ["error"] * 2)
        self.assertEqual(len(self.first.asked), CALLS_AT_ONCE)
        released.set()
        self.first.answer = None
        for _ in range(100):  # the calls end by themselves and make room
            if self.online._slots["openfoodfacts"]._value == CALLS_AT_ONCE:
                break
            sleep(0.02)
        self.assertEqual(self.ask()[0], ["miss", "miss"])

    def test_a_blocked_network_is_one_clear_line_an_hour(self):
        self.first.answer = self.second.answer = ProviderError("network")
        for _ in range(4):
            self.ask()
        line, = self.lines()
        for part in ("no answer from openfoodfacts.example.test (network)", "allow it to openfoodfacts.example.test and upcitemdb.example.test"):
            self.assertIn(part, line)
        self.clock.now += 3599
        self.ask()
        self.assertEqual(len(self.lines()), 1)
        self.clock.now += BREAKER_SECONDS  # it is an hour now, and the providers are asked again
        self.ask()
        self.assertEqual(len(self.lines()), 2)

    def test_other_problems_are_reported_for_each_provider_without_the_barcode(self):
        self.first.answer, self.second.answer = ValueError(f"private {EAN}"), ProviderError("limit")
        for _ in range(3):
            self.ask()
        first, second = self.lines()
        self.assertIn("openfoodfacts.example.test gave no usable answer (unexpected answer)", first)
        self.assertIn("upcitemdb.example.test gave no usable answer (its request limit is reached)", second)
        for line in (first, second):
            self.assertNotRegex(line, r"private|[0-9]{8}|" + str(GROUP))


class LookupContractTests(unittest.TestCase):
    def test_the_cache_cannot_say_anything_about_a_household(self):
        """Every column by name: adding one is a privacy decision (owner, 2026-12-27)."""
        table = BarcodeLookupCache.__table__
        self.assertEqual(set(table.c.keys()), {"code", "provider", "name", "brand", "quantity", "expires_on"})
        self.assertEqual(str(table.c.expires_on.type), "DATE")  # a day, not a moment
        self.assertEqual(table.foreign_keys, set())

    def test_both_local_contracts_know_every_step(self):
        providers = [provider.name for provider in default_providers({})]
        for name in ("boxtrack-local-reads.openapi.json", "boxtrack-local-v2.openapi.json"):
            schemas = json.loads((ROOT / "spec" / name).read_text(encoding="utf-8"))["components"]["schemas"]
            self.assertEqual(schemas["BarcodeLookupAttempt"]["properties"]["provider"]["enum"], ["household", "global", "cache", *providers])
            self.assertEqual(schemas["BarcodeLookup"]["properties"]["source"]["enum"], ["household", "global", *providers, "none"])
            limits = {field: schemas["BarcodeLookupSuggestion"]["properties"][field]["maxLength"] for field in ("name", "brand", "quantity")}
            self.assertEqual(limits, {field: BarcodeLookupCache.__table__.c[field].type.length for field in limits})
            self.assertEqual(limits, {"name": barcode_providers.NAME_LENGTH, "brand": barcode_providers.DETAIL_LENGTH, "quantity": barcode_providers.DETAIL_LENGTH})

    def test_the_hosted_contract_has_no_lookup(self):
        for path in ("spec/boxtrack-cloud-openapi.yaml", "deploy/gateway/routes/boxtrack.json"):
            self.assertNotRegex((ROOT / path).read_text(), r"barcodes/|onlineLookup")

    def test_only_the_provider_module_can_call_another_server(self):
        found = {path.name for path in (ROOT / "services").rglob("*.py")
                 if re.search(r"^\s*(import|from) (urllib\.request|http\.client|requests|httpx|urllib3|aiohttp|socket)\b", path.read_text(), re.M)}
        self.assertEqual(found, {"barcode_providers.py"})


if __name__ == "__main__":
    unittest.main()
