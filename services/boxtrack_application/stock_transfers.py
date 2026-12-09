"""Counted-stock acquisition and transfers, independent of HTTP and deployment."""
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
from .records import placement_record
from .write_validation import (PermissionCheck, authorize_write, normalize_text,
                               normalize_idempotency_key, parse_body_uuid)

from .activity import append_activity, optional_id
from .packing_history import lock_active_packing, record_addition, scope_history, timestamp

MAX_QUANTITY = 2_147_483_647


class StockConflict(ValueError):
    """The requested stock transition cannot be applied."""


def _packing_session(payload, key, container_id):
    if "packingSessionId" not in payload:
        return None
    if key is None or container_id is None:
        raise ValueError("Packing session requires a box destination and receipt key")
    return parse_body_uuid(payload["packingSessionId"], "packingSessionId")


def _check_packing(session, group_id, account_id, session_id, container_id):
    if session_id is None:
        return
    row = lock_active_packing(session, group_id, account_id)
    if row is None or row.session_id != session_id or row.container_id != container_id:
        raise StockConflict("Packing continuation changed")


def _quantity(value):
    if type(value) is not int or not 1 <= value <= MAX_QUANTITY:
        raise ValueError("quantity must be a positive whole number")
    return value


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
                 check_permission: PermissionCheck):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks are required")
        self._engine = engine
        self._check_access = check_access
        self._check_permission = check_permission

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
        quantity = _quantity(payload["quantity"])
        notes = normalize_text(payload.get("notes"), "notes", 2000, optional=True)
        key = normalize_idempotency_key(idempotency_key)
        packing_id = _packing_session(payload, key, container_id)
        normalized = {"containerId": str(container_id), "itemId": str(item_id),
                      "quantity": quantity, "notes": notes}
        if packing_id is not None:
            normalized["packingSessionId"] = str(packing_id)
        with inventory_session(self._engine, authorized_group_id=group_id) as session:
            def create():
                _check_packing(session, group_id, account_id, packing_id, container_id)
                _require_record(session, Container, group_id, container_id)
                _require_record(session, CatalogueItem, group_id, item_id)
                placement = Placement(group_id=group_id, id=uuid7(), item_id=item_id,
                                      container_id=container_id, quantity=quantity, notes=notes)
                session.add(placement)
                session.flush()
                append_activity(session, account_id=account_id, kind="contents_changed",
                                subject_type="placement", subject_id=placement.id,
                                details={"operation": "acquire", "itemId": str(item_id),
                                         "containerId": str(container_id), "quantity": quantity,
                                         "version": placement.version})
                result = placement_record(placement)
                if packing_id is not None:
                    record_addition(session, group_id=group_id, account_id=account_id, session_id=packing_id,
                        container_id=container_id, item_id=item_id, quantity=quantity, kind="acquire", result=result)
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
            {"quantity", "containerId"}, {"quantity", "locationId"}, {"quantity", "containerId", "packingSessionId"}
        ):
            raise ValueError("Specify quantity and exactly one destination")
        quantity = _quantity(payload["quantity"])
        container = parse_body_uuid(payload["containerId"], "containerId") if "containerId" in payload else None
        location = parse_body_uuid(payload["locationId"], "locationId") if "locationId" in payload else None
        key = normalize_idempotency_key(idempotency_key)
        packing_id = _packing_session(payload, key, container)
        normalized = {"placementId": str(placement_id), "expectedVersion": expected_version,
                      "quantity": quantity, "containerId": str(container) if container else None,
                      "locationId": str(location) if location else None}
        if packing_id is not None:
            normalized["packingSessionId"] = str(packing_id)
        try:
            with inventory_session(self._engine, authorized_group_id=group_id) as session:
                def transfer():
                    _check_packing(session, group_id, account_id, packing_id, container)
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
                    if quantity > source.quantity:
                        raise StockConflict("Insufficient source stock")
                    if source.asset_id is not None and quantity != source.quantity:
                        raise StockConflict("An individual asset cannot be split")
                    if container is not None:
                        _require_record(session, Container, group_id, container)
                    else:
                        _require_record(session, Location, group_id, location)
                    origin = {"containerId": optional_id(source.container_id),
                              "locationId": optional_id(source.location_id) if source.container_id is None else None}
                    target = {"containerId": optional_id(container), "locationId": optional_id(location)}
                    before = placement_record(source) if packing_id is not None else None
                    def recorded(result):
                        if packing_id is not None:
                            record_addition(session, group_id=group_id, account_id=account_id, session_id=packing_id,
                                container_id=container, item_id=source.item_id, quantity=quantity,
                                kind="transfer", result=result, source_before=before)
                        return result
                    source.version += 1
                    if quantity == source.quantity:
                        source.container_id = container
                        source.location_id = location
                        source.location_note = None
                        session.flush()
                        append_activity(session, account_id=account_id, kind="move",
                                        subject_type="placement", subject_id=source.id,
                                        details={"itemId": str(source.item_id), "quantity": quantity,
                                                 "from": origin, "to": target,
                                                 "destinationPlacementId": str(source.id),
                                                 "version": source.version})
                        return recorded({"remaining": None, "destination": placement_record(source)})
                    # Update source with its version predicate before inserting
                    # the split row. A stale update rolls back the receipt too.
                    source.quantity -= quantity
                    session.flush()
                    destination = Placement(group_id=group_id, id=uuid7(), item_id=source.item_id,
                                            container_id=container, location_id=location,
                                            quantity=quantity, notes=source.notes,
                                            lot_id=source.lot_id, purpose=source.purpose)
                    session.add(destination)
                    session.flush()
                    append_activity(session, account_id=account_id, kind="move",
                                    subject_type="placement", subject_id=source.id,
                                    details={"itemId": str(source.item_id), "quantity": quantity,
                                             "from": origin, "to": target,
                                             "destinationPlacementId": str(destination.id),
                                             "version": source.version})
                    return recorded({"remaining": placement_record(source),
                            "destination": placement_record(destination)})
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
        quantity = _quantity(payload["quantity"])
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")
        normalized = {"placementId": str(placement_id), "expectedVersion": expected_version,
                      "quantity": quantity}
        try:
            with inventory_session(self._engine, authorized_group_id=group_id) as session:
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
                    if source.asset_id is not None:
                        raise StockConflict("Individually tracked assets require separate retirement")
                    if quantity > source.quantity:
                        raise StockConflict("Insufficient source stock")
                    before = source.quantity
                    source.quantity -= quantity
                    source.version += 1
                    session.flush()
                    append_activity(session, account_id=account_id, kind="contents_changed",
                                    subject_type="placement", subject_id=source.id,
                                    details={"operation": "consume", "itemId": str(source.item_id),
                                             "quantity": quantity, "beforeQuantity": before,
                                             "remainingQuantity": source.quantity,
                                             "containerId": optional_id(source.container_id),
                                             "locationId": optional_id(source.location_id) if source.container_id is None else None,
                                             "lotId": optional_id(source.lot_id),
                                             "purpose": source.purpose, "version": source.version})
                    return {"placementId": str(source.id), "itemId": str(source.item_id),
                            "quantity": source.quantity, "version": source.version}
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
            with inventory_session(self._engine, authorized_group_id=group_id) as session:
                def undo():
                    active = lock_active_packing(session, group_id, account_id)
                    scope_history(session, account_id)
                    row = session.scalar(select(PackingAddition).where(
                        PackingAddition.group_id == group_id, PackingAddition.id == addition_id,
                        PackingAddition.account_id == account_id,
                        PackingAddition.session_id == session_id).with_for_update())
                    if row is None:
                        raise InventoryNotFound("Inventory not found")
                    if (active is None or active.session_id != session_id
                            or active.container_id != row.container_id or row.undone_at_ms is not None):
                        raise StockConflict("Packing action cannot be reversed")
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
                        if placement is None or placement_record(placement) != snapshot:
                            raise StockConflict("Stock changed since packing")
                        current[snapshot["id"]] = placement
                    target = current[destination["id"]]
                    if target.container_id != row.container_id or target.item_id != row.item_id or target.quantity != row.quantity:
                        raise StockConflict("Packing receipt does not match stock")
                    subject_id = target.id
                    if row.kind == "acquire":
                        if target.asset_id is not None or target.lot_id is not None or target.purpose is not None:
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
                        if remaining is not None:
                            if source.quantity + target.quantity != before["quantity"]:
                                raise StockConflict("Transfer quantity changed")
                            if (target.asset_id is not None or source.asset_id is not None
                                    or source.lot_id != target.lot_id or source.purpose != target.purpose):
                                raise StockConflict("Incompatible stock cannot be merged by undo")
                            session.delete(target)
                        elif source.quantity != before["quantity"]:
                            raise StockConflict("Transfer quantity changed")
                        source.quantity = before["quantity"]
                        source.container_id = UUID(before["containerId"]) if before["containerId"] else None
                        source.location_id = UUID(before["locationId"]) if before["locationId"] else None
                        source.location_note = before["locationNote"]
                        source.notes = before["notes"]
                        source.version += 1
                        subject_id = source.id
                    row.undone_at_ms = time_ns() // 1_000_000
                    session.flush()
                    append_activity(session, account_id=account_id, kind="contents_changed",
                                    subject_type="placement", subject_id=subject_id,
                                    details={"operation": "undo_" + row.kind, "itemId": str(row.item_id),
                                             "containerId": str(row.container_id), "quantity": row.quantity})
                    return {"additionId": str(addition_id), "undoneAt": timestamp(row.undone_at_ms)}
                return create_once(session, account_id=account_id, operation="undoPackingAddition",
                                   key=key, payload=normalized, create=undo)
        except StaleDataError:
            raise StockConflict("Stock changed since packing") from None
