"""Writes for Type details, barcodes and Item details (#178 phase 6b).

Every write here holds its Type exclusively before it locks anything else, so
the writes of one Type follow each other: see lock_order.py.

A change of a whole display group (#263) is a change of several segments under
one change ID: one row for each segment, linked through `previous_values`.

Every write needs live update permission and a receipt key. The receipt and the
activity hold IDs, versions and counts only, never a value, a store or a
barcode: read the current record for those. A creation receipt of a definition
holds the definition, as every creation receipt does.
"""
from collections.abc import Mapping
from decimal import Decimal
import re
from time import time_ns
from uuid import UUID

from sqlalchemy import and_, bindparam, or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm.exc import StaleDataError
from uuid6 import uuid7

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.detail_columns import MAX_BARCODES, is_barcode
from services.boxtrack_persistence.inventory import InventoryReader
from services.boxtrack_persistence.models import (CatalogueItem, Placement, PlacementDetailValue, SegmentDetailChange,
                                                  TypeDetailDefinition, stored_barcodes)
from .activity import append_activity
from .inventory_reads import InventoryNotFound, ReadAccessCheck, _require_uuidv7
from .inventory_updates import (MAX_VERSION, UPDATE_PERMISSION, InventoryPreconditionRequired, InventoryVersionMismatch,
                                require_expected_version)
from .lock_order import lock_rows, lock_type
from .packing_history import timestamp
from .quantities import Quantity
from .segment_identity import merge_back, split_segment
from .stock_quantities import StockConflict, receipt_amount, require_basis, requested_quantity, stored_quantity
from .type_detail_rules import (DetailConflict, calendar_date, edit_definition, new_definition, parse_value,
                                single_line, value_fields)
from .type_details import MAX_GROUP_SEGMENTS, canonical_value, definition_state, group_segments, group_token
from .write_validation import PermissionCheck, authorize_write, normalize_idempotency_key, parse_body_uuid

DEFINITION_FIELDS = {"key": "key", "label": "label", "kind": "kind", "unit": "unit", "options": "options",
                     "splitsDisplay": "splits_display", "position": "position"}
EDITABLE_FIELDS = {**{wire: name for wire, name in DEFINITION_FIELDS.items() if wire not in ("key", "kind")},
                   "archived": "archived"}
MAX_VALUES = 100  # one request; a Type has at most 20 active details
UNDO_MS = 24 * 60 * 60 * 1000  # owner decision of 2026-12-28: replaced values are kept this long
GROUP_TOKEN = re.compile(r"[0-9a-f]{64}", re.ASCII)


def _required_key(value):
    key = normalize_idempotency_key(value)
    if key is None:
        raise ValueError("Receipt key required")
    return key


def _require_current(row, expected_version):
    if row is None:
        raise InventoryNotFound("Inventory not found")
    if row.version != expected_version:
        raise InventoryVersionMismatch("Inventory version changed")
    if row.version == MAX_VERSION:
        raise OverflowError("Inventory version exhausted")


def _now_ms():
    return time_ns() // 1_000_000


class DetailWriteService:
    def __init__(self, engine: Engine, *, check_access: ReadAccessCheck,
                 check_permission: PermissionCheck, canonical_quantities: bool = False):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks are required")
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._engine = engine
        self._check_access = check_access
        self._check_permission = check_permission
        self._canonical_quantities = canonical_quantities

    def _authorize(self, account_id, group_id, *record_ids):
        """The start of every write here: the permission that editing a Type or
        a segment needs, and straight after it the erasing of expired values.

        Before the request is validated and in a transaction of its own, so
        that a request that is then refused, for whatever reason, erases too.
        """
        authorize_write(self._check_access, self._check_permission, account_id, group_id, UPDATE_PERMISSION)
        with self._transaction(group_id) as session:
            _erase_expired(session, group_id, _now_ms())
        for record_id in record_ids:
            _require_uuidv7(record_id, "resource ID")

    def _transaction(self, group_id):
        return inventory_session(self._engine, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    def _look(self, group_id, read):
        """Find out which Type and rows a write is about, before it locks any.

        In a transaction of its own: on MariaDB the first plain read fixes what
        all later ones see, and what counts is read again with the locks held.
        Never refuses, so that a retry still gets its first answer.
        """
        with self._transaction(group_id) as session:
            return read(session)

    def _once(self, operation, change, *, account_id, group_id, key, payload):
        """One transaction with its receipt. A retry with the same key returns
        the original result before any version is compared."""
        key = _required_key(key)
        try:
            with self._transaction(group_id) as session:
                return create_once(session, account_id=account_id, operation=operation, key=key,
                                   payload=payload, create=lambda: change(session))
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    # --- Details of a Type ----------------------------------------------------

    def create_definition(self, item_id: UUID, payload: Mapping, *, account_id: UUID, group_id: UUID,
                          idempotency_key: str | None = None) -> dict:
        self._authorize(account_id, group_id, item_id)
        if (not isinstance(payload, Mapping) or not {"key", "label", "kind"} <= set(payload)
                or set(payload) - set(DEFINITION_FIELDS)):
            raise ValueError("Invalid detail definition")
        # As in other creations, null and omitted optional fields are the same.
        fields = {DEFINITION_FIELDS[wire]: value for wire, value in payload.items() if value is not None}

        def create(session):
            row = new_definition(session, group_id=group_id, type_id=item_id,
                                 **{"key": None, "label": None, "kind": None, **fields})
            self._definition_activity(session, account_id, row, "create", sorted(payload))
            return definition_state(row)
        return self._once("createTypeDetail", create, account_id=account_id, group_id=group_id, key=idempotency_key,
                          payload={"itemId": str(item_id), "definition": fields})

    def update_definition(self, item_id: UUID, definition_id: UUID, payload: Mapping, *, account_id: UUID,
                          group_id: UUID, expected_version: int | None = None, idempotency_key: str | None = None) -> dict:
        """Edit, archive or restore. Changes no stock and no recorded value."""
        self._authorize(account_id, group_id, item_id, definition_id)
        require_expected_version(expected_version)
        if not isinstance(payload, Mapping) or not payload or set(payload) - set(EDITABLE_FIELDS):
            raise ValueError("Invalid detail change")

        def update(session):
            lock_type(session, group_id, item_id)
            row = session.scalar(select(TypeDetailDefinition).where(
                TypeDetailDefinition.group_id == group_id, TypeDetailDefinition.type_id == item_id,
                TypeDetailDefinition.id == definition_id).with_for_update())
            _require_current(row, expected_version)
            edit_definition(session, row, {EDITABLE_FIELDS[wire]: value for wire, value in payload.items()})
            row.version += 1
            session.flush()
            self._definition_activity(session, account_id, row, "edit", sorted(payload))
            return definition_state(row)
        return self._once("updateTypeDetail", update, account_id=account_id, group_id=group_id, key=idempotency_key,
                          payload={"itemId": str(item_id), "definitionId": str(definition_id),
                                   "expectedVersion": expected_version, "change": dict(payload)})

    @staticmethod
    def _definition_activity(session, account_id, row, operation, fields):
        append_activity(session, account_id=account_id, kind="metadata_changed", subject_type="catalogueItem",
                        subject_id=row.type_id, details={"operation": operation + "_detail", "definitionId": str(row.id),
                                                         "definitionVersion": row.version, "fields": fields})

    # --- Barcodes of a Type ---------------------------------------------------

    def change_barcodes(self, item_id: UUID, payload: Mapping, *, account_id: UUID, group_id: UUID,
                        expected_version: int | None = None, idempotency_key: str | None = None) -> dict:
        """Add, remove or reorder. The model saves upc in the same flush."""
        self._authorize(account_id, group_id, item_id)
        require_expected_version(expected_version)
        action = payload.get("action") if isinstance(payload, Mapping) else None
        if action in ("add", "remove") and set(payload) == {"action", "code"}:
            wanted = [payload["code"]]
        elif action == "reorder" and set(payload) == {"action", "barcodes"} and isinstance(payload["barcodes"], list):
            wanted = payload["barcodes"]
        else:
            raise ValueError("Add, remove or reorder barcodes")
        if not all(is_barcode(code) for code in wanted):
            raise ValueError("A barcode is 1 to 64 ASCII digits")

        def change(session):
            item = session.scalar(select(CatalogueItem).where(
                CatalogueItem.group_id == group_id, CatalogueItem.id == item_id).with_for_update())
            _require_current(item, expected_version)
            codes = list(stored_barcodes(session.connection(), group_id, item_id))
            if action == "add":
                if wanted[0] in codes:
                    raise DetailConflict("barcode_used")
                if len(codes) >= MAX_BARCODES:
                    raise DetailConflict("barcode_limit")
                codes.append(wanted[0])
            elif action == "remove":
                if wanted[0] not in codes:
                    raise ValueError("This Type does not have this barcode")
                codes.remove(wanted[0])
            else:
                if sorted(wanted) != sorted(codes):
                    raise ValueError("Reorder needs exactly the current barcodes")
                codes = wanted
            item.set_barcodes(codes)
            item.version += 1
            session.flush()
            append_activity(session, account_id=account_id, kind="metadata_changed", subject_type="catalogueItem",
                            subject_id=item.id, details={"operation": action + "_barcode", "fields": ["barcodes"],
                                                         "version": item.version, "barcodeCount": len(codes)})
            return {"itemId": str(item.id), "version": item.version, "barcodeCount": len(codes)}
        return self._once("changeTypeBarcodes", change, account_id=account_id, group_id=group_id, key=idempotency_key,
                          payload={"itemId": str(item_id), "expectedVersion": expected_version,
                                   "action": action, "barcodes": wanted})

    # --- Details of an Item (one stock segment) -------------------------------

    def set_segment_details(self, placement_id: UUID, payload: Mapping, *, account_id: UUID, group_id: UUID,
                            expected_version: int | None = None, idempotency_key: str | None = None) -> dict:
        """Set or clear details of a segment, or of some of its units.

        For fewer units than the segment has, those units split off first.
        """
        self._authorize(account_id, group_id, placement_id)
        require_expected_version(expected_version)
        wanted = _requested_values(payload)
        quantity = (requested_quantity(payload["quantity"], canonical=self._canonical_quantities)
                    if "quantity" in payload else None)
        type_id = self._look(group_id, lambda session: session.scalar(select(Placement.item_id).where(
            Placement.group_id == group_id, Placement.id == placement_id)))

        def change(session):
            if type_id is None:
                raise InventoryNotFound("Inventory not found")
            unit = lock_type(session, group_id, type_id)
            source = lock_rows(session, Placement, group_id, [placement_id])[placement_id]
            _require_current(source, expected_version)
            available = stored_quantity(source.quantity, unit)
            if available.amount == 0:
                raise StockConflict("Used-up stock takes no new details")
            if quantity is not None:
                require_basis(unit, quantity.unit)
                if quantity.amount > available.amount:
                    raise StockConflict("Insufficient source stock")
            partial = quantity is not None and quantity != available
            if partial and unit != "count":
                raise DetailConflict("measured_whole_only")
            definitions = _definitions(session, source, wanted["details"])
            values = _normalized(definitions, wanted)
            previous = _current_values(session, [source], values)
            if partial and values == previous[source.id]:
                raise DetailConflict("no_change")
            change_id, (changed,) = _change_segments(session, account_id, [(source, quantity if partial else None)],
                                                     unit, definitions, values, previous)
            return {"changeId": change_id, **changed}
        return self._once("setSegmentDetails", change, account_id=account_id, group_id=group_id, key=idempotency_key,
                          payload={"placementId": str(placement_id), "expectedVersion": expected_version, **wanted,
                                   "quantity": receipt_amount(quantity) if quantity is not None else None})

    def set_group_details(self, placement_id: UUID, payload: Mapping, *, account_id: UUID, group_id: UUID,
                          expected_token: str | None = None, idempotency_key: str | None = None) -> dict:
        """Set or clear details of the whole display group of a segment, or of
        its first units, in one transaction (#263).

        `expected_token` is from `display_group_details`. Whole segments change
        in place; the last one splits when only some of its units are needed.
        """
        self._authorize(account_id, group_id, placement_id)
        if expected_token is None:
            raise InventoryPreconditionRequired("A current group token is required")
        if not isinstance(expected_token, str) or not GROUP_TOKEN.fullmatch(expected_token):
            raise ValueError("Invalid group token")
        wanted = _requested_values(payload)
        quantity = (requested_quantity(payload["quantity"], canonical=self._canonical_quantities)
                    if "quantity" in payload else None)

        def members_of(session):
            anchor = session.scalar(select(Placement).where(Placement.group_id == group_id, Placement.id == placement_id))
            if anchor is None:
                return None, []
            return anchor.item_id, [row.id for row in group_segments(InventoryReader(session), anchor)]
        type_id, listed = self._look(group_id, members_of)

        def change(session):
            if len(listed) > MAX_GROUP_SEGMENTS:
                raise DetailConflict("group_limit")
            if type_id is None:
                raise InventoryNotFound("Inventory not found")
            unit = lock_type(session, group_id, type_id)
            locked = lock_rows(session, Placement, group_id, {placement_id, *listed})
            anchor = locked[placement_id]
            if anchor is None:
                raise InventoryNotFound("Inventory not found")
            rows = group_segments(InventoryReader(session), anchor)
            # The second test: between the look and the lock, a detail can start and
            # again stop splitting the display, so that too few members were listed.
            if group_token(rows) != expected_token or not {row.id for row in rows} <= set(locked):
                raise InventoryVersionMismatch("Inventory version changed")
            members = [locked[row.id] for row in rows]
            if not members:
                raise StockConflict("Used-up stock takes no new details")
            total = sum((stored_quantity(row.quantity, unit).amount for row in members), Decimal(0))
            if quantity is not None:
                require_basis(unit, quantity.unit)
                if quantity.amount > total:
                    raise StockConflict("Insufficient source stock")
            partial = quantity is not None and quantity.amount != total
            if partial and unit != "count":
                raise DetailConflict("measured_whole_only")
            chosen = _first_units(members, quantity.amount, unit) if partial else [(row, None) for row in members]
            definitions = _definitions(session, anchor, wanted["details"])
            values = _normalized(definitions, wanted)
            previous = _current_values(session, [row for row, _ in chosen], values)
            # What already has the requested values is not touched: no new
            # version, no split, no history, and nothing for Undo to check.
            chosen = [(row, units) for row, units in chosen if previous[row.id] != values]
            if not chosen:
                raise DetailConflict("no_change")
            if any(row.version == MAX_VERSION for row, _ in chosen):
                raise OverflowError("Inventory version exhausted")
            change_id, changed = _change_segments(session, account_id, chosen, unit, definitions, values, previous)
            return {"changeId": change_id, "changes": changed}
        return self._once("setGroupDetails", change, account_id=account_id, group_id=group_id, key=idempotency_key,
                          payload={"placementId": str(placement_id), "expectedToken": expected_token, **wanted,
                                   "quantity": receipt_amount(quantity) if quantity is not None else None})

    def undo_segment_details(self, change_id: UUID, payload: Mapping, *, account_id: UUID, group_id: UUID,
                             idempotency_key: str | None = None) -> dict:
        """Reverse one of the account's own changes exactly, or refuse.

        Only within 24 hours, and only while every segment that it changed, and
        the part that split off, are unchanged. Never a part of a group change.
        """
        arrived = _now_ms()
        self._authorize(account_id, group_id, change_id)
        if not isinstance(payload, Mapping) or payload:
            raise ValueError("Undo has no fields")
        record = SegmentDetailChange

        def touched(session):
            """The Type, the rows of the change and its segments; None if there is no such change."""
            head = session.execute(select(record.previous_values, Placement.item_id).join(
                Placement, and_(Placement.group_id == record.group_id, Placement.id == record.placement_id),
            ).where(record.group_id == group_id, record.id == change_id, record.account_id == account_id)).one_or_none()
            kept = head.previous_values or {} if head is not None else {}
            if head is None or PART_OF in kept:  # a part's own ID is never given to anyone
                return None
            row_ids = [change_id, *map(UUID, kept.get(PARTS, ()))]
            found = session.execute(select(record.placement_id, record.created_placement_id).where(
                record.group_id == group_id, record.id.in_(row_ids))).all()
            return head.item_id, row_ids, {segment_id for ids in found for segment_id in ids if segment_id}
        about = self._look(group_id, touched)

        def undo(session):
            if about is None:
                raise InventoryNotFound("Inventory not found")
            type_id, row_ids, segment_ids = about
            unit = lock_type(session, group_id, type_id)
            segments = lock_rows(session, Placement, group_id, segment_ids)
            found = lock_rows(session, record, group_id, row_ids)
            # Gone before the look, or while this waited for a segment.
            if None in segments.values() or None in found.values():
                raise StockConflict("Stock changed since this change")
            rows = list(found.values())
            changed = []  # in member order, as the IDs of the rows ascend
            for row in rows:
                if row.previous_values is None or row.undoable_until_ms <= arrived:
                    raise StockConflict("Stock changed since this change")
                source, part = segments[row.placement_id], segments.get(row.created_placement_id)
                if (source.version != row.placement_version
                        or (row.created_placement_id is not None and part.version != row.created_version)):
                    raise StockConflict("Stock changed since this change")
                if source.version == MAX_VERSION:
                    raise OverflowError("Inventory version exhausted")
                changed.append((source, part, row.previous_values,
                                receipt_amount(stored_quantity((part or source).quantity, unit))))
            first, _, previous, _ = changed[0]
            try:
                _write_values(session, _definitions(session, first, previous["details"], restoring=True),
                              [(part or source, replaced) for source, part, replaced, _ in changed])
            except ValueError:
                # Its option was removed since, so the old value cannot return.
                raise StockConflict("The Type's details changed since this change") from None
            for source, part, *_ in changed:
                if part is None:
                    source.version += 1
            session.flush()
            for source, part, *_ in changed:
                if part is not None:
                    merge_back(session, source, part, unit)
            undone_at = _now_ms()
            for row in rows:
                row.undone_at_ms, row.previous_values, row.undoable_until_ms = undone_at, None, None
            session.flush()
            for source, part, _, units in changed:
                append_activity(session, account_id=account_id, kind="metadata_changed", subject_type="placement",
                                subject_id=source.id, details={
                                    "operation": "undo_details", "itemId": str(source.item_id), "changeId": str(change_id),
                                    "mergedPlacementId": str(part.id) if part is not None else None,
                                    "quantity": units, "version": source.version})
            restored = [_segment_record(source, unit) for source, *_ in changed]
            # `sources` only for a change of several segments: others answer as before #263.
            return {"changeId": str(change_id), "undoneAt": timestamp(undone_at), "source": restored[0],
                    **({"sources": restored} if len(restored) > 1 else {})}
        return self._once("undoSegmentDetails", undo, account_id=account_id, group_id=group_id, key=idempotency_key,
                          payload={"changeId": str(change_id)})


def _first_units(members, amount, unit) -> list:
    """The members that hold the first units, each with the units to split off,
    or None when it is needed as a whole. The caller checked the total."""
    chosen = []
    for row in members:
        if amount == 0:
            break
        available = stored_quantity(row.quantity, unit).amount
        taken = min(amount, available)
        chosen.append((row, Quantity(taken, unit) if taken < available else None))
        amount -= taken
    return chosen


# How the rows of one group change know each other, for as long as it can be
# undone. The first row has the change ID that the caller gets, and lists the
# others, so that Undo notices a missing one. Neither key names a value.
PARTS, PART_OF = "parts", "partOf"


def _change_segments(session, account_id, chosen, unit, definitions, values, previous):
    """Write `values` to every chosen (segment, units), where units are split
    off first unless None. All locked and checked. Returns the one change ID
    and, for each segment, its receipt."""
    _forget_superseded(session, [source for source, _ in chosen])
    changed = [(source, split_segment(session, source, units, unit) if units is not None else None)
               for source, units in chosen]
    _write_values(session, definitions, [(part or source, values) for source, part in changed])
    for source, part in changed:
        if part is None:
            source.version += 1
    session.flush()
    now, ids = _now_ms(), sorted(uuid7() for _ in changed)
    change_id = str(ids[0])
    for (source, part), row_id in zip(changed, ids):
        link = {}  # a change of one segment is stored as before #263
        if row_id != ids[0]:
            link = {PART_OF: change_id}
        elif len(ids) > 1:
            link = {PARTS: [str(other) for other in ids[1:]]}
        session.add(SegmentDetailChange(
            group_id=source.group_id, id=row_id, account_id=account_id, placement_id=source.id,
            placement_version=source.version, created_placement_id=part.id if part is not None else None,
            created_version=part.version if part is not None else None, previous_values={**previous[source.id], **link},
            undoable_until_ms=now + UNDO_MS, occurred_at_ms=now))
    session.flush()
    for source, part in changed:
        append_activity(session, account_id=account_id, kind="metadata_changed", subject_type="placement",
                        subject_id=source.id, details={
                            "operation": "set_details", "itemId": str(source.item_id), "changeId": change_id,
                            "definitionIds": sorted(values["details"]),
                            "fields": sorted(name for name in values if name != "details"),
                            "quantity": receipt_amount(stored_quantity((part or source).quantity, unit)),
                            "createdPlacementId": str(part.id) if part is not None else None, "version": source.version})
    return change_id, [{"source": _segment_record(source, unit),
                        "created": _segment_record(part, unit) if part is not None else None} for source, part in changed]


def _segment_record(row, unit):
    return {"placementId": str(row.id), "version": row.version,
            "quantity": receipt_amount(stored_quantity(row.quantity, unit))}


# --- Values as JSON: {"details": {definition ID: value}, "purchasedOn", "purchaseStore"} ---
# None is "not recorded". Only what a change names is present, so the same
# structure is a request, what it replaced, and what Undo writes back.

BUILT_IN = {"purchasedOn": "purchased_on", "purchaseStore": "purchase_store"}


def _requested_values(payload) -> dict:
    if not isinstance(payload, Mapping) or set(payload) - {"details", "quantity", *BUILT_IN} or not set(payload) - {"quantity"}:
        raise ValueError("Invalid detail values")
    details = payload.get("details", [])
    if not isinstance(details, list) or len(details) > MAX_VALUES or ("details" in payload and not details):
        raise ValueError("Invalid detail values")
    values = {}
    for entry in details:
        if not isinstance(entry, Mapping) or set(entry) != {"definitionId", "value"}:
            raise ValueError("A definition and a value are required")
        definition_id = str(parse_body_uuid(entry["definitionId"], "definitionId"))
        if definition_id in values:
            raise ValueError("One value for each detail")
        values[definition_id] = entry["value"]
    return {"details": values, **{name: payload[name] for name in BUILT_IN if name in payload}}


def _definitions(session, segment, values, *, restoring=False) -> dict:
    """The named definitions of the segment's Type. A new value needs an active
    one; clearing a value, or restoring it with Undo, also works when archived."""
    ids = [UUID(definition_id) for definition_id in values]
    found = {str(row.id): row for row in session.scalars(select(TypeDetailDefinition).where(
        TypeDetailDefinition.group_id == segment.group_id, TypeDetailDefinition.type_id == segment.item_id,
        TypeDetailDefinition.id.in_(ids)).order_by(TypeDetailDefinition.id).with_for_update(read=True))} if ids else {}
    if set(found) != set(values):
        raise InventoryNotFound("Inventory not found")
    if not restoring and any(row.archived_at_ms is not None and values[key] is not None for key, row in found.items()):
        raise DetailConflict("detail_archived")
    return found


def _normalized(definitions, wanted) -> dict:
    """Checked values in the form that reads return."""
    def detail(definition_id, value):
        if value is None:
            return None
        definition = definitions[definition_id]
        return canonical_value(PlacementDetailValue(**value_fields(definition, parse_value(definition.kind, value))))
    result = {**wanted, "details": {key: detail(key, value) for key, value in wanted["details"].items()}}
    if result.get("purchasedOn") is not None:
        result["purchasedOn"] = calendar_date(result["purchasedOn"]).isoformat()
    if result.get("purchaseStore") is not None:
        result["purchaseStore"] = single_line(result["purchaseStore"], "purchaseStore", 200)
    return result


def _recorded(session, segments, definition_ids) -> dict:
    """The value rows of these details, by segment and definition."""
    found, ids = {segment.id: {} for segment in segments}, [UUID(definition_id) for definition_id in definition_ids]
    if ids:
        for row in session.scalars(select(PlacementDetailValue).where(
                PlacementDetailValue.group_id == segments[0].group_id, PlacementDetailValue.placement_id.in_(list(found)),
                PlacementDetailValue.definition_id.in_(ids))):
            found[row.placement_id][str(row.definition_id)] = row
    return found


def _current_values(session, segments, named) -> dict:
    """What each segment records now for every detail that `named` names."""
    recorded, result = _recorded(session, segments, named["details"]), {}
    for segment in segments:
        rows = recorded[segment.id]
        values = {"details": {key: canonical_value(rows[key]) if key in rows else None for key in named["details"]}}
        if "purchasedOn" in named:
            values["purchasedOn"] = segment.purchased_on.isoformat() if segment.purchased_on else None
        if "purchaseStore" in named:
            values["purchaseStore"] = segment.purchase_store
        result[segment.id] = values
    return result


def _write_values(session, definitions, written) -> None:
    """Record or clear exactly the named details of each (segment, values). The
    caller advances the versions."""
    recorded = _recorded(session, [segment for segment, _ in written], definitions)
    for segment, values in written:
        rows = recorded[segment.id]
        for key, value in values["details"].items():
            if value is None:
                if key in rows:
                    session.delete(rows[key])
                continue
            fields = value_fields(definitions[key], parse_value(definitions[key].kind, value))
            if key in rows:
                for name, column in fields.items():
                    setattr(rows[key], name, column)
            else:
                session.add(PlacementDetailValue(group_id=segment.group_id, placement_id=segment.id, **fields))
    # Before the segments' own columns, so that each segment is saved in one update.
    session.flush()
    for segment, values in written:
        if "purchasedOn" in values:
            segment.purchased_on = calendar_date(values["purchasedOn"]) if values["purchasedOn"] is not None else None
        if "purchaseStore" in values:
            segment.purchase_store = values["purchaseStore"]


def _forget_superseded(session, segments) -> None:
    """Erase what Undo kept for earlier changes of these segments: they can never
    be undone again. A group change is undone as a whole or not at all, so all
    of its rows go, also those of other segments.

    By primary key in ascending order and all at once, as in `_erase_expired`.
    """
    record, ids = SegmentDetailChange, [segment.id for segment in segments]
    kept = select(record).where(record.group_id == segments[0].group_id, record.previous_values.is_not(None))
    rows = session.scalars(kept.where(or_(record.placement_id.in_(ids), record.created_placement_id.in_(ids)))).all()
    heads = {UUID(row.previous_values[PART_OF]) for row in rows if PART_OF in row.previous_values}
    if heads:
        rows += session.scalars(kept.where(record.id.in_(heads))).all()
    parts = {UUID(part) for row in rows for part in row.previous_values.get(PARTS, ())}
    if parts:
        rows += session.scalars(kept.where(record.id.in_(parts))).all()
    for row in rows:
        row.previous_values = row.undoable_until_ms = None
    session.flush()


def _erase_expired(session, group_id, now) -> None:
    """Erase what Undo kept for 24 hours or more, for the whole household.
    There is no background job: every authorized detail write does this first.

    By primary key in ascending order, as other writers update these rows, so
    that two of them never wait for each other and MariaDB locks no range.
    """
    table = SegmentDetailChange.__table__
    expired = session.scalars(select(table.c.id).where(
        table.c.group_id == group_id, table.c.undoable_until_ms <= now).order_by(table.c.id)).all()
    if expired:
        session.execute(table.update().where(table.c.group_id == group_id, table.c.id == bindparam("change_id"))
                        .values(previous_values=None, undoable_until_ms=None),
                        [{"change_id": change_id} for change_id in expired])
