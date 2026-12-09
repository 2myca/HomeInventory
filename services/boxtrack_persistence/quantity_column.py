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
