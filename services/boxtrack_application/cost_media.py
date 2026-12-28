"""Explicit unmounted media compatibility, without monetary projections."""
from services.boxtrack_persistence.database import _cost_candidate_session
from .shared_media import SharedMediaService
from .cost_metadata import _CostMetadataBoundary
from .inventory_updates import InventoryUpdateService
from .inventory_reads import InventoryReadService
from .cost_reads import _CostReadBoundary


class CostSharedMediaService(SharedMediaService):
    """Preserve scoped media ACLs, including transaction-local account RLS."""

    def __init__(self, engine, *, check_access, check_permission):
        super().__init__(engine, check_access=check_access, check_permission=check_permission,
                         canonical_quantities=True)

    def _inventory_transaction(self, group_id):
        return _cost_candidate_session(self.engine, authorized_group_id=group_id)


class CostLegacyMediaService(_CostMetadataBoundary):
    """Transitional household-only photo projections; no private asset reads."""

    _authorize = InventoryUpdateService._authorize
    _legacy_photo = InventoryUpdateService._legacy_photo
    set_location_gallery = InventoryUpdateService.set_location_gallery
    set_custom_location_image = InventoryUpdateService.set_custom_location_image
    set_item_photo = InventoryUpdateService.set_item_photo

    _type_details = False
    _reader = InventoryReadService._reader
    _read_transaction = _CostReadBoundary._read_transaction
    location_gallery = InventoryReadService.location_gallery
    custom_location_image = InventoryReadService.custom_location_image
    item_photos = InventoryReadService.item_photos
