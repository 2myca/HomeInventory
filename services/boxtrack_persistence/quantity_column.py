"""Transitional count-only adapter for widened exact amount columns.

Existing HTTP, receipt and activity projections must still receive int.
A future coordinated measured rollout will replace this adapter, never
silently coerce a fractional value to a count.
"""
from decimal import Decimal

from sqlalchemy import Numeric, TypeDecorator


class CountQuantityColumn(TypeDecorator):
    impl = Numeric(18, 6)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if type(value) is not int:
            raise ValueError("Count-only storage cannot bind a measured quantity")
        return Decimal(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if type(value) is int:
            return value
        if not isinstance(value, Decimal) or not value.is_finite() or value != value.to_integral_value():
            raise ValueError("Count-only storage cannot read a measured quantity")
        # Aggregates may exceed the per-placement limit. Existing read
        # service enforces its separate safe-JSON-integer bound.
        return int(value)


class ExactQuantityColumn(TypeDecorator):
    """Exact mapped storage adapter; Python projections require an explicit unit.

    It never infers a unit from an integral amount. Unit-aware projections
    must use the catalogue/snapshot basis. Reject lossy binds before SQL
    can round them. Aggregate results may exceed the per-row bound.
    """
    impl = Numeric(18, 6)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        from decimal import localcontext
        if type(value) not in (int, Decimal):
            raise ValueError("Exact decimal quantity required")
        value = Decimal(value)
        if not value.is_finite() or value < 0 or value > Decimal("999999999999.999999"):
            raise ValueError("Quantity outside storage bounds")
        with localcontext() as context:
            context.prec = 50
            fixed = value.quantize(Decimal("0.000001"))
            if fixed != value:
                raise ValueError("Quantity loses storage precision")
            return abs(fixed) if fixed == 0 else fixed

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if type(value) not in (int, Decimal):
            raise ValueError("Exact database quantity required")
        result = Decimal(value)
        if not result.is_finite() or result < 0:
            raise ValueError("Invalid database quantity")
        return result


def project_storage_amount(value, unit, *, aggregate=False):
    """Project persisted numeric facts without guessing the stock dimension."""
    if type(value) not in (int, Decimal):
        raise ValueError("Exact database quantity required")
    amount = Decimal(value)
    if not amount.is_finite() or amount < 0:
        raise ValueError("Invalid database quantity")
    if unit == "count":
        if amount != amount.to_integral_value() or (not aggregate and amount > 2147483647):
            raise ValueError("Invalid stored count")
        return int(amount)
    if unit not in ("g", "mL", "mm"):
        raise ValueError("Unknown stored quantity basis")
    # The exact column validates persisted row amounts; the aggregate may
    # exceed a single row. Never silently round a database result.
    from decimal import localcontext
    maximum = Decimal("99999999999999999999999999999999.999999") if aggregate else Decimal("999999999999.999999")
    if amount > maximum:
        raise ValueError("Stored quantity outside bounds")
    with localcontext() as context:
        context.prec = 50
        fixed = amount.quantize(Decimal("0.000001"))
        if fixed != amount:
            raise ValueError("Stored quantity loses precision")
        return abs(fixed) if fixed == 0 else fixed
