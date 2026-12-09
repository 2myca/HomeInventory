"""Internal canonical read subset; never register as a mounted v2 API."""
from contextlib import contextmanager

from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.inventory import InventoryReader
from .inventory_reads import InventoryNotFound, _require_uuidv7
from .records import catalogue_record, container_record
from .quantities import Quantity, MAX_TOTAL
from .stock_details import stock_details_record
from .stock_quantities import placement_snapshot
from decimal import Decimal, localcontext


def wire_amount(value, unit):
    return Quantity(Decimal(value), unit).to_wire()


class CanonicalStockReadService:
    """Only the explicitly unit-aware read operations may admit v2 households."""

    def __init__(self, engine, *, check_access):
        if not callable(check_access):
            raise TypeError("Trusted access required")
        self._engine = engine
        self._access = check_access

    @contextmanager
    def _reader(self, account_id, group_id):
        _require_uuidv7(account_id, "authenticated account ID")
        _require_uuidv7(group_id, "household ID")
        if self._access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")
        with inventory_session(self._engine, authorized_group_id=group_id, quantity_contract=2) as session:
            yield InventoryReader(session)

    def item_information(self, item_id, *, account_id, group_id):
        _require_uuidv7(item_id, "item ID")
        with self._reader(account_id, group_id) as reader:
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
            return {"item": {**catalogue_record(item), "quantityUnit": unit},
                    "recordedQuantity": {"amount": amount, "unit": unit},
                    "placementCount": count, "description": item.description, "notes": item.notes}

    def placement_information(self, placement_id, *, account_id, group_id):
        _require_uuidv7(placement_id, "placement ID")
        with self._reader(account_id, group_id) as reader:
            match = reader.placement_information(placement_id)
            if match is None:
                raise InventoryNotFound("Inventory not found")
            row, item, box = match.placement, match.item, match.container
            unit = item.quantity_unit
            effective = box.location_id if box is not None else row.location_id
            return {"item": {**catalogue_record(item), "quantityUnit": unit},
                    "placement": {**placement_snapshot(row, unit), "quantity": wire_amount(row.quantity, unit)},
                    "container": container_record(box) if box is not None else None,
                    "effectiveLocationId": str(effective) if effective is not None else None}

    def stock_details(self, placement_id, *, account_id, group_id):
        _require_uuidv7(placement_id, "placement ID")
        with self._reader(account_id, group_id) as reader:
            result = reader.stock_details(placement_id)
            if result is None:
                raise InventoryNotFound("Inventory not found")
            row, lot = result
            return {**stock_details_record(row, lot), "quantity": wire_amount(row.quantity, row.quantity_unit)}
