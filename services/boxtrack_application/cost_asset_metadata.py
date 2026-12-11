"""Reviewed lot metadata and separate individual-asset domain.

Unmounted candidate only. Never convert a material lot, even an unknown
or explicitly free acquisition, into an individual asset. Asset-specific
movement and new asset acquisition are separate follow-up operations.
"""
from collections.abc import Mapping
from sqlalchemy import select
from sqlalchemy.orm.exc import StaleDataError
from uuid6 import uuid7

from services.boxtrack_persistence.database import _cost_candidate_session
from services.boxtrack_persistence.models import StockLot, PlacementCostState
from .activity import append_activity
from .cost_metadata import _CostMetadataBoundary, _receipt_key
from .cost_reads import _CostReadBoundary
from .cost_stock import _lock_remaining
from .inventory_creates import InventoryCreateService
from .inventory_reads import InventoryReadService, InventoryNotFound, _require_uuidv7
from .inventory_updates import InventoryUpdateService, InventoryVersionMismatch, MAX_VERSION, require_expected_version
from .material_cost import UNKNOWN_COST
from .quantity_projections import canonical_stock_details, canonical_asset
from .stock_details import normalize_stock_details
from .stock_quantities import StockConflict
from .write_validation import InventoryWriteForbidden


class CostLotMetadataService(_CostMetadataBoundary):
    _authorize = InventoryUpdateService._authorize

    def update_stock_details(self, placement_id, payload, *, account_id, group_id,
                             expected_version=None):
        self._authorize(account_id, group_id, placement_id, expected_version)
        if not isinstance(payload, Mapping) or payload.get("action") not in ("createLot", "editLot"):
            raise ValueError("Only lot metadata is supported here")
        action, fields = normalize_stock_details(payload)
        if action == "editLot":
            require_expected_version(payload["lotVersion"])
        try:
            with self._metadata_transaction(group_id) as session:
                row, _, _, balance = _lock_remaining(session, group_id, placement_id)
                if balance.version != expected_version:
                    raise InventoryVersionMismatch("Inventory version changed")
                if row.version == MAX_VERSION:
                    raise OverflowError("Inventory version exhausted")
                if balance.quantity.amount <= 0:
                    raise ValueError("Positive recorded stock required")
                if action == "createLot":
                    if balance.lot_id is not None or balance.recorded or balance.cost != UNKNOWN_COST:
                        raise StockConflict("Only unrecorded non-lot stock may establish a batch identity")
                    lot = StockLot(group_id=group_id, id=uuid7(), item_id=row.item_id, **fields)
                    session.add(lot)
                    session.flush()
                    row.lot_id = lot.id
                else:
                    if balance.lot_id is None:
                        raise ValueError("No recorded lot")
                    lot = session.scalar(select(StockLot).where(
                        StockLot.group_id == group_id, StockLot.item_id == row.item_id,
                        StockLot.id == balance.lot_id).with_for_update())
                    if lot is None:
                        raise InventoryNotFound("Inventory not found")
                    if lot.version != payload["lotVersion"]:
                        raise InventoryVersionMismatch("Lot version changed")
                    if lot.version == MAX_VERSION:
                        raise OverflowError("Lot version exhausted")
                    for field, value in fields.items():
                        setattr(lot, field, value)
                    lot.version += 1
                row.version += 1
                session.flush()
                append_activity(session, account_id=account_id, kind="metadata_changed",
                    subject_type="placement", subject_id=row.id,
                    details={"itemId": str(row.item_id), "fields": ["lot"], "version": row.version})
                return canonical_stock_details(row, lot)
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None


def _financial_access(check_access, check_purchase_access, account_id, group_id):
    _require_uuidv7(account_id, "authenticated account ID")
    _require_uuidv7(group_id, "household ID")
    if check_access(account_id, group_id) is not True:
        raise InventoryNotFound("Inventory not found")
    if check_purchase_access(account_id, group_id) is not True:
        raise InventoryWriteForbidden("Asset purchase access required")


class CostAssetMetadataService(_CostMetadataBoundary):
    """Explicit asset-only operations; financial responses require extra access."""

    def __init__(self, engine, *, check_access, check_permission, check_purchase_access):
        super().__init__(engine, check_access=check_access, check_permission=check_permission)
        if not callable(check_purchase_access):
            raise TypeError("Trusted asset purchase access check required")
        self._purchase_access = check_purchase_access

    _authorize = InventoryUpdateService._authorize
    _update = InventoryUpdateService._update

    def _asset_transaction(self, group_id):
        return self._metadata_transaction(group_id)

    def _asset_placement(self, session, group_id, placement_id):
        row = InventoryUpdateService._asset_placement(self, session, group_id, placement_id)
        if row is not None:
            state = session.scalar(select(PlacementCostState).where(
                PlacementCostState.group_id == group_id,
                PlacementCostState.placement_id == placement_id).with_for_update())
            if row.lot_id is not None or state is not None:
                raise StockConflict("Material cost and lot stock cannot become an individual asset")
        return row

    def set_placement_asset(self, placement_id, payload, *, account_id, group_id,
                            expected_version=None):
        result = InventoryUpdateService.set_placement_asset(self, placement_id, payload,
            account_id=account_id, group_id=group_id, expected_version=expected_version)
        from .quantity_projections import quantity_response
        return quantity_response(result)

    def set_asset_purchase(self, placement_id, payload, *, account_id, group_id,
                           expected_version=None):
        _financial_access(self._check_access, self._purchase_access, account_id, group_id)
        return InventoryUpdateService.set_asset_purchase(self, placement_id, payload,
            account_id=account_id, group_id=group_id, expected_version=expected_version)

    def set_purchase_warranty(self, placement_id, selection, *, account_id, group_id,
                              expected_version=None):
        _financial_access(self._check_access, self._purchase_access, account_id, group_id)
        return InventoryUpdateService.set_purchase_warranty(self, placement_id, selection,
            account_id=account_id, group_id=group_id, expected_version=expected_version)

    update_warranty_policy = InventoryUpdateService.update_warranty_policy


class CostWarrantyCreateService(_CostMetadataBoundary):
    _authorize = InventoryCreateService._authorize

    def create_warranty_policy(self, payload, *, account_id, group_id, idempotency_key=None):
        return InventoryCreateService.create_warranty_policy(self, payload,
            account_id=account_id, group_id=group_id, idempotency_key=_receipt_key(idempotency_key))


class CostAssetReadService(_CostReadBoundary):
    def __init__(self, engine, *, check_access, check_purchase_access):
        super().__init__(engine, check_access=check_access)
        if not callable(check_purchase_access):
            raise TypeError("Trusted asset purchase access check required")
        self._purchase_access = check_purchase_access

    _reader = InventoryReadService._reader
    _placement_asset_record = staticmethod(canonical_asset)
    placement_asset = InventoryReadService.placement_asset
    warranty_policies = InventoryReadService.warranty_policies
    warranty_policy = InventoryReadService.warranty_policy

    def asset_purchase(self, placement_id, *, account_id, group_id):
        _financial_access(self._check_access, self._purchase_access, account_id, group_id)
        return InventoryReadService.asset_purchase(self, placement_id, account_id=account_id, group_id=group_id)

    def purchase_warranty(self, placement_id, *, account_id, group_id):
        _financial_access(self._check_access, self._purchase_access, account_id, group_id)
        return InventoryReadService.purchase_warranty(self, placement_id, account_id=account_id, group_id=group_id)
