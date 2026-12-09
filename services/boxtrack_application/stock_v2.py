"""Unmounted v2 count bridge, using the existing authoritative stock services.

The legacy count bridge is retained for unmarked-household compatibility
regressions only. Never mount it for measured households. The canonical
mutation facade below delegates to the explicit v2 services instead.
No duplicate ledger, permission bypass or new replay namespace.
"""
from collections.abc import Mapping
from decimal import Decimal

from services.boxtrack_persistence.inventory import Page
from .quantities import CANONICAL, MAX_TOTAL, Quantity, require_count
from .inventory_creates import ADD_PERMISSION
from .inventory_updates import UPDATE_PERMISSION
from .stock_transfers import StockConflict
from .write_validation import authorize_write, normalize_idempotency_key


def count_quantity(value):
    return Quantity(Decimal(require_count(value, allow_zero=True)), "count").to_wire()


def count_total(value):
    if type(value) is not int or value < 0 or Decimal(value) > MAX_TOTAL:
        raise ValueError("Invalid counted aggregate")
    return {"amount": str(value), "unit": "count"}


def catalogue(record):
    return {**record, "quantityUnit": "count"}


def placement(record):
    return {**record, "quantity": count_quantity(record["quantity"])}


def match(record):
    return {**record, "item": catalogue(record["item"]),
            "placement": placement(record["placement"])}


def stock_row(record):
    return {"match": match(record["match"]), "details": placement(record["details"])}


def information(record):
    return {**record, "item": catalogue(record["item"]),
            "recordedQuantity": count_total(record["recordedQuantity"])}


def page(result, mapper):
    return Page(tuple(mapper(row) for row in result.items), result.total_count,
                result.page, result.page_size)


def _body(payload):
    if not isinstance(payload, Mapping):
        raise ValueError("Expected object")
    return dict(payload)


def _count_payload(payload):
    payload = _body(payload)
    if "quantity" not in payload:
        raise ValueError("Explicit quantity required")
    value = payload["quantity"]
    unit = value.get("unit") if isinstance(value, Mapping) else None
    if type(unit) is not str or unit not in CANONICAL:
        raise ValueError("Invalid canonical quantity unit")
    quantity = Quantity.from_wire(value, expected_unit=unit)
    if unit != "count":
        raise StockConflict("Measured stock is not activated")
    payload["quantity"] = int(quantity.amount)
    return payload


def _required_key(key):
    key = normalize_idempotency_key(key)
    if key is None:
        raise ValueError("Original receipt key required")
    return key


class CountStockV2Bridge:
    """Internal candidate adapter; all mutations delegate once to v1 services."""

    def __init__(self, *, reads, creates, updates, stock, packing,
                 check_access, check_permission):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted access and permission checks required")
        self._reads = reads
        self._creates = creates
        self._updates = updates
        self._stock = stock
        self._packing = packing
        self._access = check_access
        self._permission = check_permission

    def _authorize(self, permission, scope):
        # Validate permission before returning the disabled-basis error;
        # delegated services still recheck live access before transaction.
        authorize_write(self._access, self._permission, scope["account_id"],
                        scope["group_id"], permission)

    def create_catalogue_item(self, payload, *, idempotency_key=None, **scope):
        self._authorize(ADD_PERMISSION, scope)
        data = _body(payload)
        unit = data.pop("quantityUnit", None)
        if type(unit) is not str or unit not in CANONICAL:
            raise ValueError("Explicit catalogue quantity basis required")
        if unit != "count":
            raise StockConflict("Measured stock is not activated")
        return catalogue(self._creates.create_catalogue_item(data, **scope,
                         idempotency_key=_required_key(idempotency_key)))

    def update_catalogue_item(self, item_id, payload, **scope):
        # Delegate strict closed metadata body. A basis edit is forbidden.
        return catalogue(self._updates.update_catalogue_item(item_id, payload, **scope))

    def create_packed_placement(self, container_id, payload, *, idempotency_key=None, **scope):
        self._authorize(ADD_PERMISSION, scope)
        return placement(self._stock.create_packed_placement(
            container_id, _count_payload(payload), **scope,
            idempotency_key=_required_key(idempotency_key)))

    def transfer_placement(self, placement_id, payload, *, idempotency_key=None, **scope):
        self._authorize(UPDATE_PERMISSION, scope)
        result = self._stock.transfer_placement(placement_id, _count_payload(payload),
                      **scope, idempotency_key=_required_key(idempotency_key))
        return {"remaining": placement(result["remaining"]) if result["remaining"] is not None else None,
                "destination": placement(result["destination"])}

    def consume_placement(self, placement_id, payload, *, idempotency_key=None, **scope):
        self._authorize(UPDATE_PERMISSION, scope)
        return placement(self._stock.consume_placement(placement_id, _count_payload(payload),
                         **scope, idempotency_key=_required_key(idempotency_key)))

    def update_stock_details(self, placement_id, payload, **scope):
        self._authorize(UPDATE_PERMISSION, scope)
        data = _body(payload)
        if data.get("action") == "allocate":
            data = _count_payload(data)
        # This existing versioned metadata operation has no receipt. Do
        # not introduce a second replay mechanism outside the transaction.
        return placement(self._updates.update_stock_details(placement_id, data, **scope))

    def undo_packing_addition(self, addition_id, payload, *, idempotency_key=None, **scope):
        self._authorize(UPDATE_PERMISSION, scope)
        return self._stock.undo_packing_addition(addition_id, payload, **scope,
                                                idempotency_key=_required_key(idempotency_key))

    def catalogue_items(self, **scope):
        return page(self._reads.catalogue_items(**scope), catalogue)

    def catalogue_by_barcode(self, code, **scope):
        return page(self._reads.catalogue_by_barcode(code, **scope), catalogue)

    def item_information(self, item_id, **scope):
        return information(self._reads.item_information(item_id, exact_count_total=True, **scope))

    def item_placements(self, item_id, **scope):
        return page(self._reads.item_placements(item_id, **scope), match)

    def placement_information(self, placement_id, **scope):
        return match(self._reads.placement_information(placement_id, **scope))

    def container_placements(self, container_id, **scope):
        return page(self._reads.container_placements(container_id, **scope), placement)

    def container_stock(self, container_id, **scope):
        return page(self._reads.container_stock(container_id, **scope), match)

    def stock_by_barcode(self, code, **scope):
        return page(self._reads.stock_by_barcode(code, **scope), match)

    def search(self, query, **scope):
        return page(self._reads.search(query, **scope), match)

    def stock_view(self, **scope):
        return page(self._reads.stock_view(**scope), stock_row)

    def stock_details(self, placement_id, **scope):
        return placement(self._reads.stock_details(placement_id, **scope))

    def placement_asset(self, placement_id, **scope):
        return placement(self._reads.placement_asset(placement_id, **scope))

    def packing_additions(self, session_id, **scope):
        return page(self._packing.additions(session_id, **scope), placement)


class CanonicalStockV2Writes:
    """Unmounted v2 response facade; keep the authoritative receipt unchanged.

    Concrete delegates are created here so callers cannot accidentally
    inject a v1 service and bypass canonical input/household admission.
    """

    def __init__(self, engine, *, check_access, check_permission):
        from .inventory_creates import InventoryCreateService
        from .inventory_updates import InventoryUpdateService
        from .stock_transfers import StockTransferService
        scope = dict(check_access=check_access, check_permission=check_permission,
                     canonical_quantities=True)
        self._creates = InventoryCreateService(engine, **scope)
        self._updates = InventoryUpdateService(engine, **scope)
        self._stock = StockTransferService(engine, **scope)

    def create_catalogue_item(self, payload, **scope):
        return self._creates.create_catalogue_item(payload, **scope)

    def update_catalogue_item(self, item_id, payload, **scope):
        return self._updates.update_catalogue_item(item_id, payload, **scope)

    def create_packed_placement(self, container_id, payload, **scope):
        from .quantity_projections import quantity_response
        return quantity_response(self._stock.create_packed_placement(container_id, payload, **scope))

    def transfer_placement(self, placement_id, payload, **scope):
        from .quantity_projections import quantity_response
        result = self._stock.transfer_placement(placement_id, payload, **scope)
        return {"remaining": quantity_response(result["remaining"]) if result["remaining"] is not None else None,
                "destination": quantity_response(result["destination"])}

    def consume_placement(self, placement_id, payload, **scope):
        from .quantity_projections import quantity_response
        return quantity_response(self._stock.consume_placement(placement_id, payload, **scope))

    def update_stock_details(self, placement_id, payload, **scope):
        from .quantity_projections import quantity_response
        return quantity_response(self._updates.update_stock_details(placement_id, payload, **scope))

    def set_placement_asset(self, placement_id, payload, **scope):
        from .quantity_projections import quantity_response
        return quantity_response(self._updates.set_placement_asset(placement_id, payload, **scope))

    def undo_packing_addition(self, addition_id, payload, **scope):
        return self._stock.undo_packing_addition(addition_id, payload, **scope)
