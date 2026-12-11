"""Exact nonnegative money storage, rejecting lossy binds before SQL."""
from decimal import Decimal, localcontext
from sqlalchemy import Numeric, TypeDecorator


def exact_money(value, precision):
    if type(value) is not Decimal or not value.is_finite() or value < 0:
        raise ValueError("Exact nonnegative Decimal money required")
    with localcontext() as context:
        context.prec = 50
        maximum = Decimal(10) ** (precision - 4) - Decimal("0.0001")
        if value > maximum:
            raise ValueError("Money outside storage bounds")
        fixed = value.quantize(Decimal("0.0001"))
        if fixed != value:
            raise ValueError("Money loses storage precision")
        return abs(fixed) if fixed == 0 else fixed


class ExactMoneyColumn(TypeDecorator):
    impl = Numeric
    cache_ok = True

    def __init__(self, precision=28):
        if precision not in (16, 28):
            raise ValueError("Unsupported money precision")
        self.precision = precision
        super().__init__(precision=precision, scale=4, asdecimal=True)

    def process_bind_param(self, value, dialect):
        return None if value is None else exact_money(value, self.precision)

    def process_result_value(self, value, dialect):
        return None if value is None else exact_money(value, self.precision)
