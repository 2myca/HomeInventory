"""Unmounted cost-aware packing additions and exact linked compensation.

Reuse the personal active packing target. No current endpoint or marker
writer calls this service. A cancelled acquisition is not consumption;
its immutable lot/acquisition and zero-balance placement remain.
"""
from collections.abc import Mapping
from decimal import Decimal
from time import time_ns
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError
from uuid6 import uuid7

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import _cost_candidate_session
from services.boxtrack_persistence.models import (
    Container, Location, PackingAddition, PackingCostAddition, PackingCostUndo,
    PlacementCostComponent, MaterialCostOperation, StockLot,
)
from .activity import append_activity, optional_id
from .cost_history import cost_snapshot
from .cost_movement import CostMovementService
from .cost_stock import _lock_remaining
from .inventory_creates import ADD_PERMISSION
from .inventory_reads import InventoryNotFound, _require_uuidv7
from .inventory_updates import UPDATE_PERMISSION, MAX_VERSION, require_expected_version
from .material_cost import ALLOCATION_POLICY, EMPTY_COST, MaterialCost, combine_costs
from .packing_history import lock_active_packing, scope_history, record_addition, timestamp
from .quantities import Quantity
from .segment_identity import has_segment_details, may_merge
from .stock_acquisition import StockAcquisitionService, normalize_acquisition
from .stock_quantities import StockConflict, storage_amount, placement_snapshot
from .stock_transfers import _require_record
from .write_validation import authorize_write, normalize_idempotency_key, parse_body_uuid


def _capture(session, group, placement):
    row, state, parts, balance = _lock_remaining(session, group, placement)
    lot_version = None
    if row.lot_id is not None:
        lot = session.get(StockLot, (group, row.lot_id))
        if lot is None:
            raise StockConflict("Missing packing lot")
        lot_version = lot.version
    snapshot = {
        "placement": placement_snapshot(row, balance.quantity.unit),
        "quantity": balance.quantity.to_wire(), "lotId": optional_id(row.lot_id),
        "lotVersion": lot_version, "purpose": row.purpose, "recorded": balance.recorded,
        "cost": cost_snapshot(balance.cost),
    }
    return row, state, parts, balance, snapshot


def _set_balance(session, captured, quantity, cost):
    row, state, parts, balance, _ = captured
    cost.require_remaining_quantity(quantity)
    if row.version == MAX_VERSION:
        raise OverflowError("Inventory version exhausted")
    if state is not None:
        state.incomplete = int(cost.incomplete)
        wanted = dict(cost.storage_components())
        for part in parts:
            if part.currency in wanted:
                part.amount = wanted.pop(part.currency)
            else:
                session.delete(part)
        for currency, amount in wanted.items():
            session.add(PlacementCostComponent(group_id=row.group_id, placement_id=row.id,
                                               currency=currency, amount=amount))
    elif cost.components:
        raise StockConflict("Missing original material cost state")
    row.quantity = storage_amount(quantity)
    row.version += 1


def _restore_position(session, group, row, original):
    for field, model in (("containerId", Container), ("locationId", Location)):
        if original[field] is not None:
            _require_record(session, model, group, UUID(original[field]))
    row.container_id = UUID(original["containerId"]) if original["containerId"] else None
    row.location_id = UUID(original["locationId"]) if original["locationId"] else None
    row.location_note = original["locationNote"]
    row.notes = original["notes"]


def _active(session, group, account, token, container):
    row = lock_active_packing(session, group, account)
    if row is None or row.session_id != token or row.container_id != container:
        raise StockConflict("Packing continuation changed")


def _key(value):
    result = normalize_idempotency_key(value)
    if result is None:
        raise ValueError("Receipt key required")
    return result


class CostPackingService:
    def __init__(self, engine, *, check_access, check_permission):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks required")
        self._engine = engine
        self._access = check_access
        self._permission = check_permission

    def acquire(self, payload, *, account_id, group_id, packing_session_id, idempotency_key=None):
        authorize_write(self._access, self._permission, account_id, group_id, ADD_PERMISSION)
        _require_uuidv7(packing_session_id, "packing session ID")
        body = normalize_acquisition(payload)
        if body["containerId"] is None:
            raise ValueError("Packing requires a box destination")
        key = _key(idempotency_key)
        container = UUID(body["containerId"])
        with _cost_candidate_session(self._engine, authorized_group_id=group_id) as session:
            def create():
                _active(session, group_id, account_id, packing_session_id, container)
                result = StockAcquisitionService._acquire(session, group_id, account_id, body)
                destination = _capture(session, group_id, UUID(result["placementId"]))
                return self._record(session, group_id, account_id, packing_session_id,
                                    container, "acquire", None, None, destination, result, None)
            return create_once(session, account_id=account_id, operation="packAcquireWithCost",
                key=key, payload={**body, "packingSessionId": str(packing_session_id)}, create=create)

    def transfer(self, placement_id, payload, *, account_id, group_id, packing_session_id,
                 expected_version=None, idempotency_key=None):
        authorize_write(self._access, self._permission, account_id, group_id, UPDATE_PERMISSION)
        _require_uuidv7(placement_id, "placement ID")
        _require_uuidv7(packing_session_id, "packing session ID")
        require_expected_version(expected_version)
        key = _key(idempotency_key)
        if not isinstance(payload, Mapping) or set(payload) != {"quantity", "containerId"}:
            raise ValueError("Explicit quantity and box required")
        container = parse_body_uuid(payload["containerId"], "containerId")
        raw = payload["quantity"]
        if not isinstance(raw, Mapping):
            raise ValueError("Canonical quantity required")
        requested = Quantity.from_wire(raw, expected_unit=raw.get("unit"))
        body = {"placementId": str(placement_id), "quantity": requested.to_wire(),
                "containerId": str(container), "expectedVersion": expected_version,
                "packingSessionId": str(packing_session_id)}
        try:
            with _cost_candidate_session(self._engine, authorized_group_id=group_id) as session:
                def create():
                    _active(session, group_id, account_id, packing_session_id, container)
                    before = _capture(session, group_id, placement_id)[4]
                    result = CostMovementService._apply(session, "transfer", group_id, account_id,
                        placement_id, expected_version, requested, {"containerId": str(container)})
                    destination = _capture(session, group_id, UUID(result["destination"]["placementId"]))
                    remaining = None if result["full"] else _capture(session, group_id, placement_id)
                    return self._record(session, group_id, account_id, packing_session_id, container,
                        "transfer", before, remaining, destination, result, UUID(result["operationId"]))
                return create_once(session, account_id=account_id, operation="packTransferWithCost",
                                   key=key, payload=body, create=create)
        except StaleDataError:
            raise StockConflict("Stock changed since packing") from None

    @staticmethod
    def _record(session, group, account, token, container, kind, before, remaining,
                destination, result, movement):
        balance = destination[3]
        # The existing personal history retains its non-monetary projection.
        projection = destination[4]["placement"] if kind == "acquire" else {
            "destination": destination[4]["placement"],
            "remaining": remaining[4]["placement"] if remaining is not None else None}
        addition = record_addition(session, group_id=group, account_id=account,
            session_id=token, container_id=container, item_id=balance.item_id,
            quantity=storage_amount(balance.quantity), quantity_unit=balance.quantity.unit,
            kind=kind, result=projection, source_before=before["placement"] if before else None)
        session.add(PackingCostAddition(group_id=group, addition_id=addition.id, account_id=account,
            movement_id=movement, snapshot={"before": before,
                "remaining": remaining[4] if remaining is not None else None,
                "destination": destination[4]}))
        session.flush()
        return {**result, "additionId": str(addition.id)}

    def undo(self, addition_id, *, account_id, group_id, packing_session_id, idempotency_key=None):
        authorize_write(self._access, self._permission, account_id, group_id, UPDATE_PERMISSION)
        _require_uuidv7(addition_id, "addition ID")
        _require_uuidv7(packing_session_id, "packing session ID")
        key = _key(idempotency_key)
        body = {"additionId": str(addition_id), "packingSessionId": str(packing_session_id)}
        try:
            with _cost_candidate_session(self._engine, authorized_group_id=group_id) as session:
                return create_once(session, account_id=account_id, operation="undoPackingWithCost",
                    key=key, payload=body, create=lambda: self._undo(
                        session, group_id, account_id, packing_session_id, addition_id))
        except StaleDataError:
            raise StockConflict("Stock changed since packing") from None

    @staticmethod
    def _undo(session, group, account, token, addition_id):
        active = lock_active_packing(session, group, account)
        scope_history(session, account)
        addition = session.scalar(select(PackingAddition).where(
            PackingAddition.group_id == group, PackingAddition.id == addition_id,
            PackingAddition.account_id == account, PackingAddition.session_id == token
        ).with_for_update())
        if addition is None:
            raise InventoryNotFound("Inventory not found")
        if (active is None or active.session_id != token or active.container_id != addition.container_id
                or addition.undone_at_ms is not None):
            raise StockConflict("Packing action cannot be reversed")
        history = session.scalar(select(PackingCostAddition).where(
            PackingCostAddition.group_id == group, PackingCostAddition.addition_id == addition_id,
            PackingCostAddition.account_id == account).with_for_update())
        if history is None:
            raise StockConflict("No cost-aware packing evidence")
        original = history.snapshot
        before = original["before"]
        destination = original["destination"]
        remaining = original["remaining"]
        expected = [destination] + ([remaining] if remaining is not None else [])
        current = {}
        for snapshot in sorted(expected, key=lambda value: value["placement"]["id"]):
            identifier = UUID(snapshot["placement"]["id"])
            captured = _capture(session, group, identifier)
            if captured[4] != snapshot:
                raise StockConflict("Stock or cost changed since packing")
            current[str(identifier)] = captured
        target = current[destination["placement"]["id"]]
        target_row, _, _, moved, _ = target
        if (target_row.container_id != addition.container_id or moved.item_id != addition.item_id
                or moved.quantity != Quantity(Decimal(str(addition.quantity)), addition.quantity_unit)):
            raise StockConflict("Packing receipt does not match stock")
        if addition.kind == "acquire":
            if before is not None or remaining is not None or history.movement_id is not None:
                raise StockConflict("Invalid acquisition evidence")
            # As in ordinary Undo. The snapshot has no details, so it cannot tell.
            if has_segment_details(session, target_row):
                raise StockConflict("Associated or allocated stock cannot be removed by undo")
            _set_balance(session, target, Quantity(Decimal(0), moved.quantity.unit), EMPTY_COST)
        elif addition.kind == "transfer":
            if before is None or history.movement_id is None:
                raise StockConflict("Invalid transfer evidence")
            movement = session.get(MaterialCostOperation, (group, history.movement_id))
            if movement is None or movement.kind != "transfer" or movement.actor_id != account:
                raise StockConflict("Invalid original movement")
            source = current[before["placement"]["id"]]
            original_quantity = Quantity.from_wire(before["quantity"], expected_unit=moved.quantity.unit)
            original_cost = MaterialCost.from_storage(
                [(part["currency"], Decimal(part["amount"])) for part in before["cost"]["components"]],
                incomplete=before["cost"]["incomplete"])
            actual_quantity = moved.quantity
            actual_cost = moved.cost
            if remaining is not None:
                if (source[3].item_id != moved.item_id or source[3].lot_id != moved.lot_id
                        or source[3].recorded != moved.recorded
                        or not may_merge(session, source[0], target_row, restores_place=True)):
                    raise StockConflict("Incompatible stock cannot be restored")
                actual_quantity = source[3].quantity.add(moved.quantity)
                actual_cost = combine_costs([source[3].cost, moved.cost])
            if actual_quantity != original_quantity or actual_cost != original_cost:
                raise StockConflict("Packing restoration does not conserve quantity and value")
            if remaining is not None:
                _set_balance(session, target, Quantity(Decimal(0), moved.quantity.unit), EMPTY_COST)
            _set_balance(session, source, original_quantity, original_cost)
            _restore_position(session, group, source[0], before["placement"])
        else:
            raise StockConflict("Unsupported packing action")
        addition.undone_at_ms = time_ns() // 1_000_000
        session.flush()
        after = [_capture(session, group, UUID(identifier))[4] for identifier in sorted(current)]
        operation = MaterialCostOperation(group_id=group, id=uuid7(), actor_id=account,
            kind="packing_undo", policy=ALLOCATION_POLICY, occurred_at_ms=addition.undone_at_ms)
        session.add(operation)
        session.flush()
        session.add(PackingCostUndo(group_id=group, addition_id=addition_id, account_id=account,
            operation_id=operation.id, snapshot={"before": expected, "after": after}))
        session.flush()
        append_activity(session, account_id=account, kind="contents_changed", subject_type="placement",
            subject_id=target_row.id, details={"operation": "undo_" + addition.kind,
                "itemId": str(addition.item_id), "containerId": str(addition.container_id),
                "quantity": moved.quantity.to_wire()})
        return {"additionId": str(addition_id), "operationId": str(operation.id),
                "undoneAt": timestamp(addition.undone_at_ms)}
