"""Unmounted receipt-backed movement of material stock and its exact value."""
from collections.abc import Mapping
from dataclasses import replace
from uuid import UUID

from sqlalchemy.orm.exc import StaleDataError
from uuid6 import uuid7

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import _cost_candidate_session
from services.boxtrack_persistence.models import Container, Location, Placement, PlacementCostState, PlacementCostComponent
from .activity import append_activity, optional_id
from .cost_history import record_movement
from .cost_stock import _lock_remaining, locked_remaining_cost, debit_remaining_cost, MaterialDebitEvidence
from .inventory_reads import _require_uuidv7
from .inventory_updates import UPDATE_PERMISSION, MAX_VERSION, InventoryVersionMismatch, require_expected_version
from .material_cost import ALLOCATION_POLICY, debit_cost
from .quantities import Quantity
from .segment_identity import carried_columns, copy_detail_values
from .stock_quantities import StockConflict, storage_amount
from .stock_transfers import _require_record
from .write_validation import authorize_write, normalize_idempotency_key, parse_body_uuid


def _position(row):
    return {"containerId": optional_id(row.container_id),
            "locationId": optional_id(row.location_id) if row.container_id is None else None,
            "purpose": row.purpose}


class CostMovementService:
    def __init__(self, engine, *, check_access, check_permission):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks required")
        self._engine = engine
        self._access = check_access
        self._permission = check_permission

    def transfer(self, placement_id, payload, *, account_id, group_id,
                 expected_version=None, idempotency_key=None):
        return self._move("transfer", placement_id, payload, account_id, group_id,
                          expected_version, idempotency_key)

    def allocate(self, placement_id, payload, *, account_id, group_id,
                 expected_version=None, idempotency_key=None):
        return self._move("allocate", placement_id, payload, account_id, group_id,
                          expected_version, idempotency_key)

    def _move(self, kind, placement_id, payload, account_id, group_id, version, key):
        authorize_write(self._access, self._permission, account_id, group_id, UPDATE_PERMISSION)
        _require_uuidv7(placement_id, "placement ID")
        require_expected_version(version)
        key = normalize_idempotency_key(key)
        if key is None:
            raise ValueError("Receipt key required")
        if not isinstance(payload, Mapping):
            raise ValueError("Explicit movement fields required")
        if kind == "transfer":
            if set(payload) not in ({"quantity", "containerId"}, {"quantity", "locationId"}):
                raise ValueError("Specify exactly one destination")
            field = "containerId" if "containerId" in payload else "locationId"
            target = {field: str(parse_body_uuid(payload[field], field))}
        else:
            if set(payload) != {"quantity", "purpose"} or payload["purpose"] not in (None, "household", "sale"):
                raise ValueError("Explicit quantity and purpose required")
            target = {"purpose": payload["purpose"]}
        raw = payload["quantity"]
        if not isinstance(raw, Mapping):
            raise ValueError("Canonical quantity required")
        requested = Quantity.from_wire(raw, expected_unit=raw.get("unit"))
        normalized = {"placementId": str(placement_id), "expectedVersion": version,
                      "quantity": requested.to_wire(), **target}
        try:
            with _cost_candidate_session(self._engine, authorized_group_id=group_id) as session:
                return create_once(session, account_id=account_id,
                    operation="transferStockWithCost" if kind == "transfer" else "allocateStockWithCost",
                    key=key, payload=normalized, create=lambda: self._apply(
                        session, kind, group_id, account_id, placement_id, version, requested, target))
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None

    @staticmethod
    def _apply(session, kind, group_id, account_id, placement_id, version, requested, target):
        row, _, _, before = _lock_remaining(session, group_id, placement_id)
        if before.version != version:
            raise InventoryVersionMismatch("Inventory version changed")
        if version == MAX_VERSION:
            raise OverflowError("Inventory version exhausted")
        origin = _position(row)
        if kind == "transfer":
            container = UUID(target["containerId"]) if "containerId" in target else None
            location = UUID(target["locationId"]) if "locationId" in target else None
            if ((container is not None and row.container_id == container)
                    or (location is not None and row.container_id is None and row.location_id == location)):
                raise StockConflict("Stock is already at the destination")
            if container is not None:
                _require_record(session, Container, group_id, container)
            else:
                _require_record(session, Location, group_id, location)
            purpose, location_note = row.purpose, None
        else:
            purpose = target["purpose"]
            if purpose == row.purpose:
                raise StockConflict("Select a different purpose")
            container, location, location_note = row.container_id, row.location_id, row.location_note
        try:
            remaining = before.quantity.subtract(requested)
        except ValueError:
            raise StockConflict("Insufficient stock or wrong quantity basis") from None
        if remaining.amount == 0:
            # Full movement keeps the physical row and exact remaining cost.
            # The debit snapshot describes the amount left at the old origin.
            cost_change = debit_cost(before.cost, before.quantity, requested)
            row.container_id, row.location_id, row.location_note = container, location, location_note
            row.purpose = purpose
            row.version += 1
            session.flush()
            evidence = MaterialDebitEvidence(ALLOCATION_POLICY, before, requested, cost_change.taken,
                replace(before, version=row.version, quantity=remaining, cost=cost_change.remaining))
            destination_row = row
        else:
            evidence = debit_remaining_cost(session, group_id=group_id, placement_id=placement_id,
                                            expected_version=version, requested=requested)
            destination_row = Placement(group_id=group_id, id=uuid7(), item_id=before.item_id,
                lot_id=before.lot_id, quantity=storage_amount(requested), quantity_unit=requested.unit,
                container_id=container, location_id=location, location_note=location_note,
                notes=row.notes, purpose=purpose, **carried_columns(row))
            session.add(destination_row)
            session.flush()
            copy_detail_values(session, row, destination_row)
            if before.recorded:
                session.add(PlacementCostState(group_id=group_id, placement_id=destination_row.id,
                                               incomplete=int(evidence.taken_cost.incomplete)))
                session.flush()
                for currency, amount in evidence.taken_cost.storage_components():
                    session.add(PlacementCostComponent(group_id=group_id, placement_id=destination_row.id,
                                                       currency=currency, amount=amount))
                session.flush()
        destination = locked_remaining_cost(session, group_id=group_id, placement_id=destination_row.id)
        result = record_movement(session, group_id=group_id, account_id=account_id, evidence=evidence,
                                 kind=kind, origin=origin, target=_position(destination_row),
                                 destination=destination)
        append_activity(session, account_id=account_id,
            kind="move" if kind == "transfer" else "metadata_changed",
            subject_type="placement", subject_id=placement_id,
            details={"operation": kind, "itemId": str(before.item_id), "quantity": requested.to_wire(),
                     "from": origin, "to": result["target"], "destinationPlacementId": str(destination.placement_id),
                     "version": evidence.remaining.version})
        return result
