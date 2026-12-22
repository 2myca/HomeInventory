"""Multi-box personal packing session endpoints (Phase 3b-1, #215).

Additive to the legacy one-box continuation (packing_continuation.py),
which keeps its exact behaviour. Every write compares the caller's
``expectedSessionId`` with the current session (null when none) and runs in
one inventory transaction with the shared lock order (packing_states.py).

Reads need live area access. Writes need live update permission, because
Close and Reopen change household-visible box state.
"""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Engine
from uuid6 import uuid7

from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.models import Container, Location, PackingContinuation
from .inventory_reads import InventoryNotFound, ReadAccessCheck, _require_uuidv7
from .inventory_updates import UPDATE_PERMISSION
from .packing_states import (DisplayNames, LockedSession, box_states, close_box, close_session_box,
                             end_session, lock_session, materialize_active, open_box, reopen_box,
                             require_session, timestamp, BOX_NOT_OPEN, PackingSessionConflict)
from .records import container_record, location_record
from .write_validation import PermissionCheck, authorize_write


MAX_STATE_BATCH = 100


def _require_optional_uuidv7(value, field):
    if value is not None:
        _require_uuidv7(value, field)


class PackingSessionService:
    def __init__(self, engine: Engine, *, check_access: ReadAccessCheck, check_permission: PermissionCheck,
                 display_names: DisplayNames, canonical_quantities: bool = False):
        if not callable(check_access) or not callable(check_permission) or not callable(display_names):
            raise TypeError("Trusted access, permission and display-name adapters are required")
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._engine = engine
        self._check_access = check_access
        self._check_permission = check_permission
        self._display_names = display_names
        self._canonical_quantities = canonical_quantities

    # Transactions ------------------------------------------------------------

    def _transaction(self, group_id):
        return inventory_session(self._engine, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    def _read(self, account_id, group_id):
        _require_uuidv7(account_id, "authenticated account ID")
        _require_uuidv7(group_id, "household ID")
        if self._check_access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")
        with self._transaction(group_id) as session:
            return self._view(session, group_id, lock_session(session, group_id, account_id, lock=False))

    def _write(self, account_id, group_id, expected, change):
        authorize_write(self._check_access, self._check_permission, account_id, group_id, UPDATE_PERMISSION)
        _require_optional_uuidv7(expected, "expected session ID")
        with self._transaction(group_id) as session:
            locked = lock_session(session, group_id, account_id)
            require_session(locked, expected)
            change(session, locked)
            session.flush()
            return self._view(session, group_id, locked)

    @staticmethod
    def _require_container(session, group_id, container_id):
        _require_uuidv7(container_id, "container ID")
        box = session.get(Container, (group_id, container_id))
        if box is None:
            raise InventoryNotFound("Inventory not found")
        return box

    # Projection --------------------------------------------------------------

    def _view(self, session, group_id, locked: LockedSession) -> dict:
        continuation = locked.continuation
        if continuation is None:
            return {"sessionId": None, "area": None, "activeBoxId": None, "boxes": []}
        area = None
        if continuation.source_location_id is not None:
            location = session.get(Location, (group_id, continuation.source_location_id))
            area = location_record(location) if location is not None else None
        ids = locked.open_ids()
        states = box_states(session, group_id, ids, self._display_names)
        boxes = []
        for container_id in ids:
            box = session.get(Container, (group_id, container_id))
            if box is None:
                continue
            row = locked.rows.get(container_id)
            state = {key: value for key, value in states[container_id].items() if key != "containerId"}
            boxes.append({"box": container_record(box),
                          "openedAt": timestamp(row.opened_at_ms) if row is not None else None, **state})
        return {"sessionId": str(continuation.session_id), "area": area,
                "activeBoxId": str(continuation.container_id), "boxes": boxes}

    # Operations --------------------------------------------------------------

    def get(self, *, account_id: UUID, group_id: UUID) -> dict:
        return self._read(account_id, group_id)

    def _household_read(self, account_id, group_id, read):
        _require_uuidv7(account_id, "authenticated account ID")
        _require_uuidv7(group_id, "household ID")
        if self._check_access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")
        with self._transaction(group_id) as session:
            return read(session)

    def packing_state(self, container_id: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        """One box's packing state; 404 when missing or not in this household."""
        _require_uuidv7(container_id, "container ID")
        def read(session):
            if session.get(Container, (group_id, container_id)) is None:
                raise InventoryNotFound("Inventory not found")
            return box_states(session, group_id, [container_id], self._display_names)[container_id]
        return self._household_read(account_id, group_id, read)

    def packing_states(self, container_ids, *, account_id: UUID, group_id: UUID) -> list[dict]:
        """Batch for list badges: 1..MAX_STATE_BATCH IDs, request order, duplicates once.

        Unknown or other-household IDs are omitted without revealing existence.
        """
        ids = list(dict.fromkeys(container_ids))
        if not 1 <= len(container_ids) <= MAX_STATE_BATCH:
            raise ValueError("Between 1 and 100 container IDs are required")
        for container_id in ids:
            _require_uuidv7(container_id, "container ID")
        def read(session):
            visible = set(session.scalars(select(Container.id).where(
                Container.group_id == group_id, Container.id.in_(ids))))
            known = [container_id for container_id in ids if container_id in visible]
            states = box_states(session, group_id, known, self._display_names)
            return [states[container_id] for container_id in known]
        return self._household_read(account_id, group_id, read)

    def open(self, container_id: UUID, expected: UUID | None, *, account_id: UUID, group_id: UUID) -> dict:
        """Open a box (starting a session if none) and make it active.

        Opening does not clear a Closed state; the first save into the box
        does (decision 2). No new session ID while a session exists.
        """
        def change(session, locked):
            self._require_container(session, group_id, container_id)
            if locked.continuation is None:
                continuation = PackingContinuation(group_id=group_id, account_id=account_id,
                                                   session_id=uuid7(), container_id=container_id)
                session.add(continuation)
                session.flush()
                locked.continuation = continuation
                materialize_active(session, locked)
                return
            open_box(session, locked, container_id)
            locked.continuation.container_id = container_id
        return self._write(account_id, group_id, expected, change)

    def set_active(self, container_id: UUID, expected: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        def change(session, locked):
            _require_uuidv7(container_id, "container ID")
            if not locked.is_open(container_id):
                raise PackingSessionConflict(BOX_NOT_OPEN, "Box is not open in this session")
            materialize_active(session, locked)
            locked.continuation.container_id = container_id
        return self._write(account_id, group_id, self._require_expected(expected), change)

    def set_area(self, location_id: UUID | None, expected: UUID, *, account_id: UUID, group_id: UUID) -> dict:
        def change(session, locked):
            if location_id is not None:
                _require_uuidv7(location_id, "location ID")
                if session.get(Location, (group_id, location_id)) is None:
                    raise InventoryNotFound("Inventory not found")
            locked.continuation.source_location_id = location_id
        return self._write(account_id, group_id, self._require_expected(expected), change)

    def close(self, container_id: UUID, expected: UUID | None, *, account_id: UUID, group_id: UUID) -> dict:
        """Close a box for the household and remove it from this session.

        Anyone with update permission may close any household box (decision
        2). Already closed: the state is unchanged (no-op), but the box still
        leaves this session's open set. Closing the last open box ends the
        session, as finish does.
        """
        def change(session, locked):
            self._require_container(session, group_id, container_id)
            close_session_box(session, locked, container_id)
            close_box(session, group_id, account_id, container_id)
        return self._write(account_id, group_id, expected, change)

    def reopen(self, container_id: UUID, expected: UUID | None, *, account_id: UUID, group_id: UUID) -> dict:
        """Manually clear a Closed state. Does not add the box to a session."""
        def change(session, locked):
            self._require_container(session, group_id, container_id)
            reopen_box(session, group_id, account_id, container_id)
        return self._write(account_id, group_id, expected, change)

    def finish(self, expected: UUID | None, close_boxes: bool, *, account_id: UUID, group_id: UUID) -> dict:
        """End the session; optionally close all of its open boxes."""
        if type(close_boxes) is not bool:
            raise ValueError("closeBoxes must be a boolean")

        def change(session, locked):
            ids = locked.open_ids()
            end_session(session, locked)
            if close_boxes:
                for container_id in sorted(ids, key=str):
                    if session.get(Container, (group_id, container_id)) is not None:
                        close_box(session, group_id, account_id, container_id)
        return self._write(account_id, group_id, expected, change)

    @staticmethod
    def _require_expected(expected):
        if expected is None:
            raise PackingSessionConflict("session_changed", "Packing continuation changed")
        return expected
