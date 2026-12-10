"""Unit-aware stock arithmetic and snapshots, inside existing transactions.

Measured stock is guarded by persistent household contract admission.
Canonical services remain unmounted until coordinated activation. Count
receipts retain their original integer JSON shape.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select

from services.boxtrack_persistence.models import CatalogueItem
from services.boxtrack_persistence.quantity_column import project_storage_amount
from .inventory_reads import InventoryNotFound
from .quantities import CANONICAL, Quantity, require_count
from .records import placement_record


class StockConflict(ValueError):
    """The requested stock transition cannot be applied."""


def requested_quantity(value, *, canonical=False):
    if not canonical:
        return Quantity(Decimal(require_count(value)), "count")
    if not isinstance(value, Mapping):
        raise ValueError("Canonical quantity required")
    return Quantity.from_wire(value, expected_unit=value.get("unit"))


def catalogue_basis(session, group_id, item_id):
    if session.info.get("boxtrack_group_id") != group_id or not session.in_transaction():
        raise RuntimeError("Quantity requires a scoped transaction")
    unit = session.scalar(select(CatalogueItem.quantity_unit).where(
        CatalogueItem.group_id == group_id, CatalogueItem.id == item_id))
    if unit is None:
        raise InventoryNotFound("Inventory not found")
    if unit not in CANONICAL:
        raise StockConflict("Invalid inventory quantity basis")
    return unit


def require_basis(unit, expected):
    if unit != expected:
        raise StockConflict("Quantity does not match catalogue basis")


def stored_quantity(value, unit):
    if unit == "count":
        return Quantity(Decimal(project_storage_amount(value, unit)), unit)
    if type(value) is not Decimal:
        raise StockConflict("Measured stock requires exact decimal storage")
    return Quantity(value, unit)


def storage_amount(quantity):
    return int(quantity.amount) if quantity.unit == "count" else quantity.amount


def receipt_amount(quantity):
    return int(quantity.amount) if quantity.unit == "count" else quantity.to_wire()


def snapshot_amount(value, unit):
    if unit == "count":
        return stored_quantity(value, unit)
    return Quantity.from_wire(value, expected_unit=unit, allow_zero=True)


def placement_snapshot(row, unit):
    require_basis(row.quantity_unit if row.quantity_unit is not None else "count", unit)
    return placement_record(row, quantity=receipt_amount(stored_quantity(row.quantity, unit)))


@dataclass(frozen=True)
class StockDebit:
    before: Quantity
    taken: Quantity
    remaining: Quantity

    @property
    def full(self):
        return self.remaining.amount == 0

    def apply(self, row):
        # A caller holds the placement lock or optimistic version guard.
        # Never silently apply a previously calculated change to new stock.
        if stored_quantity(row.quantity, self.before.unit) != self.before:
            raise StockConflict("Stock changed before applying quantity")
        row.quantity = storage_amount(self.remaining)


def debit_stock(row, requested, unit, *, allow_full_asset=False):
    require_basis(unit, requested.unit)
    require_basis(row.quantity_unit if row.quantity_unit is not None else "count", unit)
    before = stored_quantity(row.quantity, unit)
    if row.asset_id is not None:
        if unit != "count" or not allow_full_asset or before.amount != 1 or requested != before:
            raise StockConflict("An individual asset cannot be split or consumed")
    try:
        remaining = before.subtract(requested)
    except ValueError:
        raise StockConflict("Insufficient source stock") from None
    return StockDebit(before, requested, remaining)


def restore_quantity(source, target, recorded_before, unit):
    """Check conservation against an immutable packing receipt."""
    expected = snapshot_amount(recorded_before, unit)
    current = stored_quantity(source.quantity, unit)
    try:
        actual = current if target is None else current.add(stored_quantity(target.quantity, unit))
    except ValueError:
        raise StockConflict("Transfer quantity changed") from None
    if actual != expected:
        raise StockConflict("Transfer quantity changed")
    return storage_amount(expected)
