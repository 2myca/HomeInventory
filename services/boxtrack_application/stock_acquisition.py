"""Explicit ordinary stock acquisition, internal unmounted cost candidate."""
from collections.abc import Mapping
from datetime import date
from uuid import UUID
import re

from uuid6 import uuid7

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import _cost_candidate_session
from services.boxtrack_persistence.models import (
    Container, Location, Placement, StockLot, StockAcquisition,
    PlacementCostState, PlacementCostComponent,
)
from .activity import append_activity
from .inventory_creates import ADD_PERMISSION
from .material_cost import MaterialCost
from .quantities import Quantity
from .stock_details import normalize_stock_details
from .stock_quantities import catalogue_basis, require_basis, storage_amount
from .stock_transfers import _require_record
from .write_validation import (
    authorize_write, normalize_idempotency_key, normalize_text, parse_body_uuid,
)


def _calendar(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Invalid purchase date")
    result = date.fromisoformat(value)
    if result.year < 1000:
        raise ValueError("Purchase date out of range")
    return result.isoformat()


def normalize_acquisition(payload):
    """Closed candidate shape; explicit null is not a guessed fact."""
    fields = {"itemId", "quantity", "containerId", "locationId", "purpose",
              "batchCode", "producedOn", "expiresOn", "purchaseDate",
              "store", "reference", "amount", "currency"}
    if not isinstance(payload, Mapping) or set(payload) != fields:
        raise ValueError("Explicit acquisition fields required")
    item = parse_body_uuid(payload["itemId"], "itemId")
    container, location = payload["containerId"], payload["locationId"]
    if (container is None) == (location is None):
        raise ValueError("Select exactly one destination")
    raw_quantity = payload["quantity"]
    if not isinstance(raw_quantity, Mapping):
        raise ValueError("Canonical quantity required")
    quantity = Quantity.from_wire(raw_quantity, expected_unit=raw_quantity.get("unit"))
    purpose = payload["purpose"]
    if purpose not in (None, "household", "sale"):
        raise ValueError("Invalid purpose")
    _, lot = normalize_stock_details({"action": "createLot",
        **{key: payload[key] for key in ("batchCode", "producedOn", "expiresOn")}})
    cost = MaterialCost.from_acquisition(payload["amount"], payload["currency"])
    components = cost.storage_components()
    return {
        "itemId": str(item), "quantity": quantity.to_wire(),
        "containerId": str(parse_body_uuid(container, "containerId")) if container is not None else None,
        "locationId": str(parse_body_uuid(location, "locationId")) if location is not None else None,
        "purpose": purpose, "batchCode": lot["batch_code"],
        "producedOn": lot["produced_on"].isoformat() if lot["produced_on"] else None,
        "expiresOn": lot["expires_on"].isoformat() if lot["expires_on"] else None,
        "purchaseDate": _calendar(payload["purchaseDate"]),
        "store": normalize_text(payload["store"], "store", 200, optional=True),
        "reference": normalize_text(payload["reference"], "reference", 200, optional=True),
        "amount": format(components[0][1], "f") if components else None,
        "currency": components[0][0] if components else None,
    }


class StockAcquisitionService:
    """Candidate only; never mounted by current HTTP or runtime composition."""

    def __init__(self, engine, *, check_access, check_permission):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks required")
        self._engine = engine
        self._access = check_access
        self._permission = check_permission

    def acquire(self, payload, *, account_id, group_id, idempotency_key=None):
        authorize_write(self._access, self._permission, account_id, group_id, ADD_PERMISSION)
        body = normalize_acquisition(payload)
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")
        with _cost_candidate_session(self._engine, authorized_group_id=group_id) as session:
            return create_once(session, account_id=account_id, operation="acquireStockWithCost",
                               key=key, payload=body,
                               create=lambda: self._acquire(session, group_id, account_id, body))

    @staticmethod
    def _acquire(session, group_id, account_id, body):
        item = UUID(body["itemId"])
        quantity = Quantity.from_wire(body["quantity"], expected_unit=body["quantity"]["unit"])
        require_basis(catalogue_basis(session, group_id, item), quantity.unit)
        container = UUID(body["containerId"]) if body["containerId"] else None
        location = UUID(body["locationId"]) if body["locationId"] else None
        if container is not None:
            _require_record(session, Container, group_id, container)
        else:
            _require_record(session, Location, group_id, location)
        cost = MaterialCost.from_acquisition(body["amount"], body["currency"])
        cost.require_remaining_quantity(quantity)
        _, facts = normalize_stock_details({"action": "createLot",
            **{key: body[key] for key in ("batchCode", "producedOn", "expiresOn")}})
        # Every purchase is a fresh lot, even with matching batch metadata.
        lot = StockLot(group_id=group_id, id=uuid7(), item_id=item, **facts)
        session.add(lot)
        session.flush()
        placement = Placement(group_id=group_id, id=uuid7(), item_id=item, lot_id=lot.id,
            quantity=storage_amount(quantity), quantity_unit=quantity.unit,
            container_id=container, location_id=location, purpose=body["purpose"])
        session.add(placement)
        session.flush()
        components = cost.storage_components()
        session.add(StockAcquisition(group_id=group_id, lot_id=lot.id, item_id=item,
            quantity=quantity.amount, quantity_unit=quantity.unit,
            purchase_date=date.fromisoformat(body["purchaseDate"]) if body["purchaseDate"] else None,
            store=body["store"], reference=body["reference"],
            amount=components[0][1] if components else None, currency=body["currency"]))
        session.add(PlacementCostState(group_id=group_id, placement_id=placement.id,
                                       incomplete=int(cost.incomplete)))
        session.flush()
        for currency, amount in components:
            session.add(PlacementCostComponent(group_id=group_id, placement_id=placement.id,
                                               currency=currency, amount=amount))
        session.flush()
        # Generic activity contains no monetary amount or purchase reference.
        append_activity(session, account_id=account_id, kind="contents_changed",
            subject_type="placement", subject_id=placement.id,
            details={"operation": "acquire", "itemId": str(item), "lotId": str(lot.id),
                     "quantity": quantity.to_wire(), "version": placement.version})
        # Immutable creation snapshot; replay never joins to live balances.
        return {**body, "lotId": str(lot.id), "placementId": str(placement.id),
                "version": placement.version, "costIncomplete": cost.incomplete}
