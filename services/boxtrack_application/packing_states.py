"""Multi-box packing session state and household box states (Phase 3b-1, #215).

Shared by the session service and by stock writes. Callers own the
transaction and authorization. Lock order everywhere is:
continuation -> session boxes by container ID -> Types and then placements,
each by ID (lock_order.py); the box Closed-state row is written last.

A personal session is the account's current ``packing_continuations`` row.
Its open boxes are its ``packing_session_boxes`` rows with no
``closed_at_ms`` plus the continuation's active box (``container_id``).
The active box always counts as open, even without a row, so a session
started by the legacy one-box endpoint keeps its exact behaviour. Rows of a
session that is no longer current (finished or switched by the legacy
endpoint) are history and never count as open.
"""
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from time import time_ns
from uuid import UUID

from sqlalchemy import and_, func, select

from services.boxtrack_persistence.models import (ContainerPackingState, PackingContinuation,
                                                  PackingSessionBox, Placement)
from .activity import append_activity
from .stock_quantities import StockConflict, stored_quantity

# Defensive bound against runaway clients (owner decision 4, 2026-12-21).
# Not a product rule; the UI must handle many open boxes.
OPEN_BOX_BOUND = 200

# Arguments: account IDs. Returns display names for the IDs it knows.
DisplayNames = Callable[[frozenset[UUID]], dict[UUID, str]]

SESSION_CHANGED = "session_changed"
BOX_NOT_OPEN = "box_not_open"
OPEN_BOX_BOUND_REACHED = "open_box_bound"


class PackingSessionConflict(StockConflict):
    """409 with an additive machine-readable ``reason``.

    The legacy one-box continuation endpoint never raises this subclass, so
    its responses are unchanged.
    """

    def __init__(self, reason: str, message: str = "Packing session conflict"):
        super().__init__(message)
        self.reason = reason


def now_ms() -> int:
    return time_ns() // 1_000_000


def timestamp(ms: int) -> str:
    seconds, milliseconds = divmod(ms, 1000)
    moment = datetime.fromtimestamp(seconds, tz=timezone.utc).replace(microsecond=milliseconds * 1000)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class LockedSession:
    """The locked continuation (or None) and all rows of its current session."""

    def __init__(self, continuation, rows):
        self.continuation = continuation
        self.rows = rows  # container_id -> PackingSessionBox, current session only

    @property
    def session_id(self):
        return self.continuation.session_id if self.continuation is not None else None

    def open_ids(self) -> list[UUID]:
        """Open boxes in display order; the active box is always included."""
        if self.continuation is None:
            return []
        open_rows = sorted((row for row in self.rows.values() if row.closed_at_ms is None),
                           key=lambda row: (row.position, str(row.container_id)))
        ids = [row.container_id for row in open_rows]
        # A legacy-started active box has no row yet; it is implicitly open.
        if self.continuation.container_id not in self.rows:
            ids.insert(0, self.continuation.container_id)
        return ids

    def is_open(self, container_id) -> bool:
        return container_id is not None and container_id in self.open_ids()


def lock_session(session, group_id, account_id, *, lock=True) -> LockedSession:
    """Lock the continuation, then its current session's box rows by container ID."""
    statement = select(PackingContinuation).where(
        PackingContinuation.group_id == group_id, PackingContinuation.account_id == account_id)
    continuation = session.scalar(statement.with_for_update() if lock else statement)
    if continuation is None:
        return LockedSession(None, {})
    rows = select(PackingSessionBox).where(
        PackingSessionBox.group_id == group_id, PackingSessionBox.account_id == account_id,
        PackingSessionBox.session_id == continuation.session_id,
    ).order_by(PackingSessionBox.container_id)
    found = session.scalars(rows.with_for_update() if lock else rows).all()
    return LockedSession(continuation, {row.container_id: row for row in found})


def require_session(locked: LockedSession, session_id) -> None:
    """Compare-and-set on the caller's expected session ID."""
    if locked.session_id != session_id:
        raise PackingSessionConflict(SESSION_CHANGED, "Packing continuation changed")


def materialize_active(session, locked: LockedSession) -> None:
    """Give a legacy-started active box its own row before changing the open set."""
    continuation = locked.continuation
    if continuation is None or continuation.container_id in locked.rows:
        return
    row = PackingSessionBox(group_id=continuation.group_id, account_id=continuation.account_id,
                            session_id=continuation.session_id,
                            container_id=continuation.container_id, opened_at_ms=now_ms(),
                            closed_at_ms=None, position=_next_position(locked))
    session.add(row)
    locked.rows[row.container_id] = row


def _next_position(locked: LockedSession) -> int:
    return max((row.position for row in locked.rows.values()), default=-1) + 1


def open_box(session, locked: LockedSession, container_id) -> None:
    """Add a box to the open set (or reopen its session row) within the bound."""
    if locked.is_open(container_id):
        return
    if len(locked.open_ids()) >= OPEN_BOX_BOUND:
        raise PackingSessionConflict(OPEN_BOX_BOUND_REACHED, "Too many open boxes in this session")
    materialize_active(session, locked)
    continuation = locked.continuation
    row = locked.rows.get(container_id)
    if row is None:
        row = PackingSessionBox(group_id=continuation.group_id, account_id=continuation.account_id,
                                session_id=continuation.session_id, container_id=container_id,
                                opened_at_ms=now_ms(), closed_at_ms=None, position=_next_position(locked))
        session.add(row)
        locked.rows[container_id] = row
    else:
        row.opened_at_ms, row.closed_at_ms, row.position = now_ms(), None, _next_position(locked)


def close_session_box(session, locked: LockedSession, container_id) -> None:
    """Remove a box from the open set; move the active box or end the session."""
    if not locked.is_open(container_id):
        return
    materialize_active(session, locked)
    row = locked.rows[container_id]
    row.closed_at_ms = max(now_ms(), row.opened_at_ms)
    continuation = locked.continuation
    if continuation.container_id == container_id:
        remaining = locked.open_ids()
        if remaining:
            continuation.container_id = remaining[0]
        else:
            end_session(session, locked)


def end_session(session, locked: LockedSession) -> None:
    """Finish: close every open session row and clear the continuation."""
    if locked.continuation is None:
        return
    materialize_active(session, locked)
    stamp = now_ms()
    for row in locked.rows.values():
        if row.closed_at_ms is None:
            row.closed_at_ms = max(stamp, row.opened_at_ms)
    session.flush()
    session.delete(locked.continuation)
    session.flush()
    locked.continuation = None


# Household box Closed state -------------------------------------------------

def _state_row(session, group_id, container_id, *, lock=True):
    statement = select(ContainerPackingState).where(
        ContainerPackingState.group_id == group_id, ContainerPackingState.container_id == container_id)
    return session.scalar(statement.with_for_update() if lock else statement)


def _state_activity(session, account_id, container_id, operation, reason):
    append_activity(session, account_id=account_id, kind="packing_state", subject_type="container",
                    subject_id=container_id,
                    details={"operation": operation, "reason": reason, "containerId": str(container_id)})


def close_box(session, group_id, account_id, container_id) -> bool:
    """Write the Closed state. Already closed is a no-op; returns True if written."""
    if _state_row(session, group_id, container_id) is not None:
        return False
    session.add(ContainerPackingState(group_id=group_id, container_id=container_id,
                                      closed_at_ms=now_ms(), closed_by_account_id=account_id))
    session.flush()
    _state_activity(session, account_id, container_id, "close", "manual")
    return True


def reopen_box(session, group_id, account_id, container_id, *, reason="manual") -> bool:
    """Clear the Closed state; returns True if a Closed state was cleared."""
    row = _state_row(session, group_id, container_id)
    if row is None:
        return False
    session.delete(row)
    session.flush()
    _state_activity(session, account_id, container_id, "reopen", reason)
    return True


def stock_added(session, group_id, account_id, container_id) -> None:
    """A write that adds stock to a closed box implicitly reopens it (decision 2)."""
    if container_id is not None:
        reopen_box(session, group_id, account_id, container_id, reason="stock_added")


def stock_removed(session, group_id, account_id, container_id) -> None:
    """A box whose positive placements reach zero is Empty, not Closed (decision 2)."""
    if container_id is None:
        return
    session.flush()
    if _positive_counts(session, group_id, [container_id]).get(container_id, 0) == 0:
        reopen_box(session, group_id, account_id, container_id, reason="emptied")


# Derived box state (read projection) ----------------------------------------

def _positive_counts(session, group_id, ids) -> dict[UUID, int]:
    rows = session.execute(select(Placement.container_id, func.count()).where(
        Placement.group_id == group_id, Placement.container_id.in_(ids), Placement.quantity > 0,
    ).group_by(Placement.container_id))
    return {container_id: count for container_id, count in rows}


def _contents(session, group_id, ids) -> dict[UUID, tuple[int, int]]:
    """Per box: (distinct items with positive stock, sum of positive count units).

    Measured quantities (g, mL, mm) count toward item kinds but are never
    summed. Count amounts go through the shared storage decoder so the
    compat and canonical quantity contracts agree.
    """
    kinds: dict[UUID, set[UUID]] = {}
    units: dict[UUID, int] = {}
    rows = session.execute(select(Placement.container_id, Placement.item_id, Placement.quantity,
                                  Placement.quantity_unit).where(
        Placement.group_id == group_id, Placement.container_id.in_(ids), Placement.quantity > 0))
    for container_id, item_id, quantity, unit in rows:
        kinds.setdefault(container_id, set()).add(item_id)
        if (unit or "count") == "count":
            units[container_id] = units.get(container_id, 0) + int(stored_quantity(quantity, "count").amount)
    return {container_id: (len(items), units.get(container_id, 0)) for container_id, items in kinds.items()}


def _packing_accounts(session, group_id, ids) -> dict[UUID, set[UUID]]:
    found: dict[UUID, set[UUID]] = {}
    rows = session.execute(select(PackingSessionBox.container_id, PackingSessionBox.account_id).join(
        PackingContinuation, and_(PackingContinuation.group_id == PackingSessionBox.group_id,
                                  PackingContinuation.account_id == PackingSessionBox.account_id,
                                  PackingContinuation.session_id == PackingSessionBox.session_id),
    ).where(PackingSessionBox.group_id == group_id, PackingSessionBox.container_id.in_(ids),
            PackingSessionBox.closed_at_ms.is_(None)))
    active = session.execute(select(PackingContinuation.container_id, PackingContinuation.account_id).where(
        PackingContinuation.group_id == group_id, PackingContinuation.container_id.in_(ids)))
    for container_id, account_id in list(rows) + list(active):
        found.setdefault(container_id, set()).add(account_id)
    return found


def box_states(session, group_id, container_ids: Iterable[UUID],
               display_names: DisplayNames) -> dict[UUID, dict]:
    """The one packing-state projection (#215 Amendment 2).

    Used by GET packing-state, GET packing-states and the per-box entries of
    GET packing-session, so all three always agree. Packing state changes
    without the box version changing, so it is never part of the versioned
    box record. Callers pass IDs already known to exist in the household.

    Precedence: closed > packing > empty > open. ``packingBy`` is a separate
    list (decision 3), shown even when the box is also closed. ``itemKinds``
    and ``countedUnits`` summarize positive stock (Amendment 3).
    """
    ids = list(dict.fromkeys(container_ids))
    if not ids:
        return {}
    contents = _contents(session, group_id, ids)
    packing = _packing_accounts(session, group_id, ids)
    closed = {row.container_id: row for row in session.scalars(select(ContainerPackingState).where(
        ContainerPackingState.group_id == group_id, ContainerPackingState.container_id.in_(ids)))}
    accounts = set().union(*packing.values()) if packing else set()
    accounts |= {row.closed_by_account_id for row in closed.values()}
    names = display_names(frozenset(accounts)) if accounts else {}
    result = {}
    for container_id in ids:
        packers = sorted(packing.get(container_id, ()), key=str)
        state_row = closed.get(container_id)
        if state_row is not None:
            state = "closed"
        elif packers:
            state = "packing"
        elif contents.get(container_id, (0, 0))[0] == 0:
            state = "empty"
        else:
            state = "open"
        result[container_id] = {
            "containerId": str(container_id),
            "state": state,
            "packingBy": [{"accountId": str(account), "displayName": names.get(account)}
                          for account in packers],
            "closed": None if state_row is None else {
                "at": timestamp(state_row.closed_at_ms),
                "byName": names.get(state_row.closed_by_account_id)},
            "itemKinds": contents.get(container_id, (0, 0))[0],
            "countedUnits": contents.get(container_id, (0, 0))[1],
        }
    return result
