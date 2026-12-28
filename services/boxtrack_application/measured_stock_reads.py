"""Internal canonical read service; no mounted v2 routes."""
from decimal import Decimal, localcontext

from .inventory_reads import InventoryReadService, InventoryNotFound, _require_uuidv7
from .quantities import MAX_TOTAL
from .quantity_projections import (
    canonical_catalogue, canonical_placement, canonical_match,
    canonical_stock_details, canonical_asset, canonical_activity, wire_amount,
)
from .type_details import type_record


class CanonicalStockReadService(InventoryReadService):
    """Reuse all scoped read paths with explicit canonical record mapping."""

    _quantity_contract = 2
    _catalogue_record = staticmethod(canonical_catalogue)
    _placement_record = staticmethod(canonical_placement)
    _search_record = staticmethod(canonical_match)
    _placement_asset_record = staticmethod(canonical_asset)
    _stock_details_record = staticmethod(canonical_stock_details)
    _activity_record = staticmethod(canonical_activity)

    @staticmethod
    def _segment_quantity(row):
        return wire_amount(row.quantity, row.quantity_unit)

    def item_information(self, item_id, *, account_id, group_id):
        _require_uuidv7(item_id, "item ID")
        with self._reader(account_id=account_id, group_id=group_id) as reader:
            result = reader.item_information(item_id, canonical_quantities=True)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            item, quantity, count = result
            unit = item.quantity_unit
            with localcontext() as context:
                context.prec = 50
                exact = Decimal(quantity)
                if exact > MAX_TOTAL:
                    raise ValueError("Recorded total exceeds aggregate range")
                amount = format(exact.quantize(Decimal(1) if unit == "count" else Decimal("0.000001")), "f")
            return {"item": type_record(self, reader, item),
                    "recordedQuantity": {"amount": amount, "unit": unit},
                    "placementCount": count, "description": item.description, "notes": item.notes}
