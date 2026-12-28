"""Explicit nonmonetary read surface for the unmounted cost candidate.

Only reviewed methods are reused. No inheritance of purchase, warranty,
media, unrestricted activity or production completion methods. Cost
history and acquisition data require a separately reviewed authorization
boundary. Existing mounted readers still reject cost-marked households.
"""
from services.boxtrack_persistence.database import _cost_candidate_session
from .inventory_reads import InventoryReadService
from .measured_stock_reads import CanonicalStockReadService
from .production_events import ProductionEventService
from .quantity_projections import (
    canonical_catalogue, canonical_placement, canonical_match,
    canonical_stock_details, canonical_activity,
)


class _CostReadBoundary:
    # The paused candidate keeps its reviewed shape and search: no Type or
    # segment details, and only the primary barcode finds a Type.
    _type_details = False

    def __init__(self, engine, *, check_access):
        if not callable(check_access):
            raise TypeError("Trusted inventory access check required")
        self._engine = engine
        self._check_access = check_access

    def _read_transaction(self, group_id):
        return _cost_candidate_session(self._engine, authorized_group_id=group_id)


class CostInventoryReadService(_CostReadBoundary):
    """Ordinary canonical inventory views; no implicit monetary projection."""

    _reader = InventoryReadService._reader
    _catalogue_record = staticmethod(canonical_catalogue)
    _placement_record = staticmethod(canonical_placement)
    _search_record = staticmethod(canonical_match)
    _stock_details_record = staticmethod(canonical_stock_details)
    _activity_record = staticmethod(canonical_activity)

    locations = InventoryReadService.locations
    containers = InventoryReadService.containers
    location_containers = InventoryReadService.location_containers
    catalogue_by_barcode = InventoryReadService.catalogue_by_barcode
    stock_by_barcode = InventoryReadService.stock_by_barcode
    container_stock = InventoryReadService.container_stock
    catalogue_items = InventoryReadService.catalogue_items
    stock_view = InventoryReadService.stock_view
    stock_details = InventoryReadService.stock_details
    item_information = CanonicalStockReadService.item_information
    placement_information = InventoryReadService.placement_information
    item_placements = InventoryReadService.item_placements
    container = InventoryReadService.container
    resolve_label = InventoryReadService.resolve_label
    container_placements = InventoryReadService.container_placements
    search = InventoryReadService.search
    item_activity = InventoryReadService.item_activity
    container_activity = InventoryReadService.container_activity
    container_confirmation = InventoryReadService.container_confirmation


class CostProductionReadService(_CostReadBoundary):
    """Existing immutable quantity lineage, never monetary snapshots."""

    _canonical_quantities = True

    def _read_scope(self, account_id, group_id):
        # Same trusted access check as ordinary production reads.
        from .inventory_reads import _require_uuidv7, InventoryNotFound
        _require_uuidv7(account_id, "account ID")
        _require_uuidv7(group_id, "household ID")
        if self._check_access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")

    list = ProductionEventService.list
    get = ProductionEventService.get
    for_output_lot = ProductionEventService.for_output_lot
