"""Reviewed non-value-mutating operations for the unmounted cost candidate.

Explicit method reuse, not inheritance of the complete legacy writer.
The remaining stock, asset, warranty and media operations are absent
from this surface. Do not add a generic transaction option to legacy
services or expose either candidate class through existing routes.
"""
from services.boxtrack_persistence.database import _cost_candidate_session
from .inventory_creates import InventoryCreateService
from .inventory_updates import InventoryUpdateService
from .write_validation import normalize_idempotency_key


class _CostMetadataBoundary:
    def __init__(self, engine, *, check_access, check_permission):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks are required")
        self._engine = engine
        self._check_access = check_access
        self._check_permission = check_permission
        self._canonical_quantities = True

    def _metadata_transaction(self, group_id):
        return _cost_candidate_session(self._engine, authorized_group_id=group_id)


def _receipt_key(key):
    if normalize_idempotency_key(key) is None:
        raise ValueError("Receipt key required")
    return key


class CostMetadataCreateService(_CostMetadataBoundary):
    """Only catalogue, location and container creation."""
    _authorize = InventoryCreateService._authorize

    def create_catalogue_item(self, payload, *, account_id, group_id, idempotency_key=None):
        return InventoryCreateService.create_catalogue_item(self, payload,
            account_id=account_id, group_id=group_id,
            idempotency_key=_receipt_key(idempotency_key))

    def create_location(self, payload, *, account_id, group_id, idempotency_key=None):
        return InventoryCreateService.create_location(self, payload,
            account_id=account_id, group_id=group_id,
            idempotency_key=_receipt_key(idempotency_key))

    def create_container(self, payload, *, account_id, group_id, idempotency_key=None):
        return InventoryCreateService.create_container(self, payload,
            account_id=account_id, group_id=group_id,
            idempotency_key=_receipt_key(idempotency_key))


class CostMetadataUpdateService(_CostMetadataBoundary):
    """Only reviewed metadata and whole-container navigation operations."""
    _authorize = InventoryUpdateService._authorize
    _update = InventoryUpdateService._update

    update_location = InventoryUpdateService.update_location
    update_catalogue_item = InventoryUpdateService.update_catalogue_item
    update_item_text = InventoryUpdateService.update_item_text
    update_container_details = InventoryUpdateService.update_container_details

    def relocate_container(self, container_id, payload, *, account_id, group_id,
                           expected_version=None, idempotency_key=None):
        return InventoryUpdateService.relocate_container(self, container_id, payload,
            account_id=account_id, group_id=group_id, expected_version=expected_version,
            idempotency_key=_receipt_key(idempotency_key))

    def confirm_container_location(self, container_id, payload, *, account_id, group_id,
                                   expected_version=None, idempotency_key=None):
        return InventoryUpdateService.confirm_container_location(self, container_id, payload,
            account_id=account_id, group_id=group_id, expected_version=expected_version,
            idempotency_key=_receipt_key(idempotency_key))
