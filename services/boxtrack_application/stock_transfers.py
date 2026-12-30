"""Shared stock acquisition and transfers; public transport remains count-only."""
from collections.abc import Mapping
from uuid import UUID
from time import time_ns

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm.exc import StaleDataError
from uuid6 import uuid7

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.models import CatalogueItem, Container, Location, Placement, PackingAddition
from .inventory_creates import ADD_PERMISSION
from .inventory_reads import InventoryNotFound, ReadAccessCheck, _require_uuidv7
from .inventory_updates import (UPDATE_PERMISSION, MAX_VERSION, InventoryVersionMismatch,
                                require_expected_version)
from .write_validation import (PermissionCheck, authorize_write, normalize_text,
                               normalize_idempotency_key, parse_body_uuid)

from .activity import append_activity, optional_id
from .packing_history import record_addition, scope_history, timestamp
from .packing_states import (BOX_NOT_OPEN, PackingSessionConflict, lock_session, require_session,
                             stock_added, stock_removed)

from .lock_order import share_types
from .quantities import MAX_COUNT as MAX_QUANTITY, require_count
from .segment_identity import (carried_columns, copy_detail_values, delete_detail_values,
                               has_segment_details, may_merge)


from .stock_quantities import (
    StockConflict, requested_quantity, catalogue_basis, require_basis,
    storage_amount, receipt_amount, placement_snapshot, debit_stock, restore_quantity,
    stored_quantity,
)


def _packing_session(payload, key):
    if "packingSessionId" not in payload:
        return None
    if key is None:
        raise ValueError("Packing session requires a receipt key")
    return parse_body_uuid(payload["packingSessionId"], "packingSessionId")


def _lock_packing(session, group_id, account_id, session_id):
    """Lock the session first (shared lock order); None without a token."""
    if session_id is None:
        return None
    locked = lock_session(session, group_id, account_id)
    require_session(locked, session_id)
    return locked


def _packing_kind(locked, destination, source):
    """INTO an open box -> transfer; else OUT of an open box -> transfer_out."""
    if locked.is_open(destination):
        return "transfer", destination
    if locked.is_open(source):
        return "transfer_out", source
    raise PackingSessionConflict(BOX_NOT_OPEN, "Box is not open in this session")


def _quantity(value):
    return require_count(value)


def _require_record(session, model, group, record_id):
    # Foreign keys also enforce this relationship; explicit scope avoids
    # exposing whether an ID exists in another household.
    if session.scalar(select(model.id).where(
        model.group_id == group, model.id == record_id
    )) is None:
        raise InventoryNotFound("Inventory not found")


class StockTransferService:
    """Record new counted stock or move existing stock without duplicating it."""

    def __init__(self, engine: Engine, *, check_access: ReadAccessCheck,
                 check_permission: PermissionCheck, canonical_quantities: bool = False):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks are required")
        self._engine = engine
        self._check_access = check_access
        self._check_permission = check_permission
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._canonical_quantities = canonical_quantities

    def create_packed_placement(self, container_id: UUID, payload: Mapping, *,
                                account_id: UUID, group_id: UUID,
                                idempotency_key: str | None = None) -> dict:
        authorize_write(self._check_access, self._check_permission, account_id, group_id,
                        ADD_PERMISSION)
        _require_uuidv7(container_id, "container ID")
        if (not isinstance(payload, Mapping)
                or set(payload) - {"itemId", "quantity", "notes", "packingSessionId"}
                or not {"itemId", "quantity"} <= set(payload)):
            raise ValueError("Invalid packed-stock body")
        item_id = parse_body_uuid(payload["itemId"], "itemId")
        requested = requested_quantity(payload["quantity"], canonical=self._canonical_quantities)
        quantity = storage_amount(requested)
        recorded_quantity = receipt_amount(requested)
        notes = normalize_text(payload.get("notes"), "notes", 2000, optional=True)
        key = normalize_idempotency_key(idempotency_key)
        if self._canonical_quantities and key is None:
            raise ValueError("Receipt key required")
        packing_id = _packing_session(payload, key)
        normalized = {"containerId": str(container_id), "itemId": str(item_id),
                      "quantity": recorded_quantity, "notes": notes}
        if packing_id is not None:
            normalized["packingSessionId"] = str(packing_id)
        with inventory_session(self._engine, authorized_group_id=group_id,
                                   quantity_contract=2 if self._canonical_quantities else 1) as session:
            def create():
                locked = _lock_packing(session, group_id, account_id, packing_id)
                if locked is not None and not locked.is_open(container_id):
                    raise PackingSessionConflict(BOX_NOT_OPEN, "Box is not open in this session")
                _require_record(session, Container, group_id, container_id)
                unit = catalogue_basis(session, group_id, item_id)
                require_basis(unit, requested.unit)
                placement = Placement(group_id=group_id, id=uuid7(), item_id=item_id,
                                      container_id=container_id, quantity=quantity, quantity_unit=unit, notes=notes)
                session.add(placement)
                session.flush()
                append_activity(session, account_id=account_id, kind="contents_changed",
                                subject_type="placement", subject_id=placement.id,
                                details={"operation": "acquire", "itemId": str(item_id),
                                         "containerId": str(container_id), "quantity": recorded_quantity,
                                         "version": placement.version})
                stock_added(session, group_id, account_id, container_id)
                result = placement_snapshot(placement, unit)
                if packing_id is not None:
                    record_addition(session, group_id=group_id, account_id=account_id, session_id=packing_id,
                        container_id=container_id, item_id=item_id, quantity=quantity, quantity_unit=unit,
                        kind="acquire", result=result)
                return result
            return create_once(session, account_id=account_id, operation="createPackedPlacement",
                               key=key, payload=normalized, create=create)

    def transfer_placement(self, placement_id: UUID, payload: Mapping, *,
                           account_id: UUID, group_id: UUID, expected_version: int | None = None,
                           idempotency_key: str | None = None) -> dict:
        authorize_write(self._check_access, self._check_permission, account_id, group_id,
                        UPDATE_PERMISSION)
        _require_uuidv7(placement_id, "placement ID")
        require_expected_version(expected_version)
        if not isinstance(payload, Mapping) or set(payload) not in (
            {"quantity", "containerId"}, {"quantity", "locationId"},
            {"quantity", "containerId", "packingSessionId"}, {"quantity", "locationId", "packingSessionId"},
        ):
            raise ValueError("Specify quantity and exactly one destination")
        requested = requested_quantity(payload["quantity"], canonical=self._canonical_quantities)
        quantity = storage_amount(requested)
        recorded_quantity = receipt_amount(requested)
        container = parse_body_uuid(payload["containerId"], "containerId") if "containerId" in payload else None
        location = parse_body_uuid(payload["locationId"], "locationId") if "locationId" in payload else None
        key = normalize_idempotency_key(idempotency_key)
        if self._canonical_quantities and key is None:
            raise ValueError("Receipt key required")
        packing_id = _packing_session(payload, key)
        normalized = {"placementId": str(placement_id), "expectedVersion": expected_version,
                      "quantity": recorded_quantity, "containerId": str(container) if container else None,
                      "locationId": str(location) if location else None}
        if packing_id is not None:
            normalized["packingSessionId"] = str(packing_id)
        try:
            with inventory_session(self._engine, authorized_group_id=group_id,
                                   quantity_contract=2 if self._canonical_quantities else 1) as session:
                def transfer():
                    locked = _lock_packing(session, group_id, account_id, packing_id)
                    source = session.scalar(select(Placement).where(
                        Placement.group_id == group_id, Placement.id == placement_id,
                    ))
                    if source is None:
                        raise InventoryNotFound("Inventory not found")
                    if source.version != expected_version:
                        raise InventoryVersionMismatch("Inventory version changed")
                    if source.version == MAX_VERSION:
                        raise OverflowError("Inventory version exhausted")
                    # A box overrides a legacy redundant location reference.
                    if ((container is not None and source.container_id == container)
                            or (location is not None and source.container_id is None
                                and source.location_id == location)):
                        raise StockConflict("Stock is already at the destination")
                    source_box = source.container_id
                    packing_kind, packing_box = (_packing_kind(locked, container, source_box)
                                                 if locked is not None else (None, None))
                    # Before the source is changed. If it changed while this
                    # waited, its version predicate below refuses the move.
                    share_types(session, group_id, [source.item_id])
                    unit = catalogue_basis(session, group_id, source.item_id)
                    change = debit_stock(source, requested, unit, allow_full_asset=True)
                    if container is not None:
                        _require_record(session, Container, group_id, container)
                    else:
                        _require_record(session, Location, group_id, location)
                    origin = {"containerId": optional_id(source.container_id),
                              "locationId": optional_id(source.location_id) if source.container_id is None else None}
                    target = {"containerId": optional_id(container), "locationId": optional_id(location)}
                    before = placement_snapshot(source, unit) if packing_id is not None else None
                    def recorded(result):
                        # Closed-state rules after the stock change (decision 2).
                        stock_added(session, group_id, account_id, container)
                        if source_box is not None and source_box != container:
                            stock_removed(session, group_id, account_id, source_box)
                        if packing_id is not None:
                            record_addition(session, group_id=group_id, account_id=account_id, session_id=packing_id,
                                container_id=packing_box, item_id=source.item_id, quantity=quantity, quantity_unit=unit,
                                kind=packing_kind, result=result, source_before=before)
                        return result
                    source.version += 1
                    if change.full:
                        source.container_id = container
                        source.location_id = location
                        source.location_note = None
                        session.flush()
                        append_activity(session, account_id=account_id, kind="move",
                                        subject_type="placement", subject_id=source.id,
                                        details={"itemId": str(source.item_id), "quantity": recorded_quantity,
                                                 "from": origin, "to": target,
                                                 "destinationPlacementId": str(source.id),
                                                 "version": source.version})
                        return recorded({"remaining": None, "destination": placement_snapshot(source, unit)})
                    # Update source with its version predicate before inserting
                    # the split row. A stale update rolls back the receipt too.
                    change.apply(source)
                    session.flush()
                    destination = Placement(group_id=group_id, id=uuid7(), item_id=source.item_id,
                                            container_id=container, location_id=location,
                                            quantity=quantity, quantity_unit=unit, notes=source.notes,
                                            lot_id=source.lot_id, purpose=source.purpose,
                                            **carried_columns(source))
                    session.add(destination)
                    session.flush()
                    copy_detail_values(session, source, destination)
                    append_activity(session, account_id=account_id, kind="move",
                                    subject_type="placement", subject_id=source.id,
                                    details={"itemId": str(source.item_id), "quantity": recorded_quantity,
                                             "from": origin, "to": target,
                                             "destinationPlacementId": str(destination.id),
                                             "version": source.version})
                    return recorded({"remaining": placement_snapshot(source, unit),
                            "destination": placement_snapshot(destination, unit)})
                return create_once(session, account_id=account_id, operation="transferPlacement",
                                   key=key, payload=normalized, create=transfer)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None


    def consume_placement(self, placement_id: UUID, payload: Mapping, *, account_id: UUID,
                          group_id: UUID, expected_version: int | None = None,
                          idempotency_key: str | None = None) -> dict:
        """Reduce counted stock without erasing its identity or batch lineage."""
        authorize_write(self._check_access, self._check_permission, account_id, group_id,
                        UPDATE_PERMISSION)
        _require_uuidv7(placement_id, "placement ID")
        require_expected_version(expected_version)
        if not isinstance(payload, Mapping) or set(payload) != {"quantity"}:
            raise ValueError("Explicit consumption quantity required")
        requested = requested_quantity(payload["quantity"], canonical=self._canonical_quantities)
        quantity = storage_amount(requested)
        recorded_quantity = receipt_amount(requested)
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")
        normalized = {"placementId": str(placement_id), "expectedVersion": expected_version,
                      "quantity": recorded_quantity}
        try:
            with inventory_session(self._engine, authorized_group_id=group_id,
                                   quantity_contract=2 if self._canonical_quantities else 1) as session:
                def consume():
                    source = session.scalar(select(Placement).where(
                        Placement.group_id == group_id, Placement.id == placement_id,
                    ).with_for_update())
                    if source is None:
                        raise InventoryNotFound("Inventory not found")
                    if source.version != expected_version:
                        raise InventoryVersionMismatch("Inventory version changed")
                    if source.version == MAX_VERSION:
                        raise OverflowError("Inventory version exhausted")
                    unit = catalogue_basis(session, group_id, source.item_id)
                    change = debit_stock(source, requested, unit)
                    change.apply(source)
                    source.version += 1
                    session.flush()
                    append_activity(session, account_id=account_id, kind="contents_changed",
                                    subject_type="placement", subject_id=source.id,
                                    details={"operation": "consume", "itemId": str(source.item_id),
                                             "quantity": recorded_quantity, "beforeQuantity": receipt_amount(change.before),
                                             "remainingQuantity": receipt_amount(change.remaining),
                                             "containerId": optional_id(source.container_id),
                                             "locationId": optional_id(source.location_id) if source.container_id is None else None,
                                             "lotId": optional_id(source.lot_id),
                                             "purpose": source.purpose, "version": source.version})
                    stock_removed(session, group_id, account_id, source.container_id)
                    return {"placementId": str(source.id), "itemId": str(source.item_id),
                            "quantity": receipt_amount(change.remaining), "version": source.version}
                return create_once(session, account_id=account_id, operation="consumePlacement",
                                   key=key, payload=normalized, create=consume)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None


    def undo_packing_addition(self, addition_id: UUID, payload: Mapping, *, account_id: UUID,
                              group_id: UUID, idempotency_key: str | None = None) -> dict:
        """Compensate one unchanged, confirmed action; never delete arbitrary stock."""
        authorize_write(self._check_access, self._check_permission, account_id, group_id,
                        UPDATE_PERMISSION)
        _require_uuidv7(addition_id, "addition ID")
        if not isinstance(payload, Mapping) or set(payload) != {"packingSessionId"}:
            raise ValueError("Packing session required")
        session_id = parse_body_uuid(payload["packingSessionId"], "packingSessionId")
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")
        normalized = {"additionId": str(addition_id), "packingSessionId": str(session_id)}
        try:
            with inventory_session(self._engine, authorized_group_id=group_id,
                                   quantity_contract=2 if self._canonical_quantities else 1) as session:
                def undo():
                    locked = lock_session(session, group_id, account_id)
                    scope_history(session, account_id)
                    row = session.scalar(select(PackingAddition).where(
                        PackingAddition.group_id == group_id, PackingAddition.id == addition_id,
                        PackingAddition.account_id == account_id,
                        PackingAddition.session_id == session_id).with_for_update())
                    if row is None:
                        raise InventoryNotFound("Inventory not found")
                    # Allowed while the addition's box is open in the current
                    # session (one-box sessions: the active box, as before).
                    if (locked.session_id != session_id or not locked.is_open(row.container_id)
                            or row.undone_at_ms is not None):
                        raise StockConflict("Packing action cannot be reversed")
                    unit = catalogue_basis(session, group_id, row.item_id)
                    require_basis(unit, row.quantity_unit)
                    if not self._canonical_quantities:
                        require_basis(unit, "count")
                    destination = row.result if row.kind == "acquire" else row.result["destination"]
                    remaining = None if row.kind == "acquire" else row.result["remaining"]
                    snapshots = [destination] + ([remaining] if remaining is not None else [])
                    # Lock in deterministic ID order and compare complete recorded
                    # state, including versions, notes and redundant legacy location.
                    current = {}
                    for snapshot in sorted(snapshots, key=lambda value: value["id"]):
                        placement = session.scalar(select(Placement).where(
                            Placement.group_id == group_id,
                            Placement.id == UUID(snapshot["id"])).with_for_update())
                        if placement is None or placement_snapshot(placement, unit) != snapshot:
                            raise StockConflict("Stock changed since packing")
                        current[snapshot["id"]] = placement
                    target = current[destination["id"]]
                    # transfer_out records the source box; the destination is
                    # compared through the complete snapshot above.
                    recorded_box = (row.source_before or {}).get("containerId") if row.kind == "transfer_out" else optional_id(target.container_id)
                    if recorded_box != str(row.container_id) or target.item_id != row.item_id or stored_quantity(target.quantity, unit) != stored_quantity(row.quantity, unit):
                        raise StockConflict("Packing receipt does not match stock")
                    lost_box = target.container_id
                    subject_id = target.id
                    if row.kind == "acquire":
                        if (target.asset_id is not None or target.lot_id is not None or target.purpose is not None
                                or has_segment_details(session, target)):
                            raise StockConflict("Associated or allocated stock cannot be removed by undo")
                        # Only the unchanged row created by this particular
                        # acquisition is removed. Catalogue and media survive.
                        session.delete(target)
                    else:
                        before = row.source_before
                        source = current[remaining["id"]] if remaining is not None else target
                        if before is None or before["id"] != str(source.id) or before["itemId"] != str(row.item_id):
                            raise StockConflict("Invalid transfer receipt")
                        if source.version == MAX_VERSION:
                            raise OverflowError("Inventory version exhausted")
                        if before["containerId"] is not None:
                            _require_record(session, Container, group_id, UUID(before["containerId"]))
                        if before["locationId"] is not None:
                            _require_record(session, Location, group_id, UUID(before["locationId"]))
                        restored = restore_quantity(source, target if remaining is not None else None,
                                                    before["quantity"], unit)
                        if remaining is not None:
                            if not may_merge(session, source, target, restores_place=True):
                                raise StockConflict("Incompatible stock cannot be merged by undo")
                            delete_detail_values(session, target)
                            session.delete(target)
                        source.quantity = restored
                        source.container_id = UUID(before["containerId"]) if before["containerId"] else None
                        source.location_id = UUID(before["locationId"]) if before["locationId"] else None
                        source.location_note = before["locationNote"]
                        source.notes = before["notes"]
                        source.version += 1
                        subject_id = source.id
                    row.undone_at_ms = time_ns() // 1_000_000
                    session.flush()
                    details = {"operation": "undo_" + row.kind, "itemId": str(row.item_id),
                               "containerId": str(row.container_id), "quantity": receipt_amount(stored_quantity(row.quantity, unit))}
                    if row.kind == "transfer_out":
                        # Projected in item history as an undone stock move.
                        details["operation"], details["packingKind"] = "undo_transfer", "transfer_out"
                    append_activity(session, account_id=account_id, kind="contents_changed",
                                    subject_type="placement", subject_id=subject_id, details=details)
                    if row.kind != "acquire" and row.source_before["containerId"] is not None:
                        stock_added(session, group_id, account_id, UUID(row.source_before["containerId"]))
                    if lost_box is not None and (row.kind == "acquire" or optional_id(lost_box) != row.source_before["containerId"]):
                        stock_removed(session, group_id, account_id, lost_box)
                    return {"additionId": str(addition_id), "undoneAt": timestamp(row.undone_at_ms)}
                return create_once(session, account_id=account_id, operation="undoPackingAddition",
                                   key=key, payload=normalized, create=undo)
        except StaleDataError:
            raise StockConflict("Stock changed since packing") from None
