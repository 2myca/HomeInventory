"""Exact shared quantity value; no measured stock activation or HTTP routing."""
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, localcontext
import re

MAX_COUNT = 2_147_483_647
MAX_MEASURED = Decimal("999999999999.999999")
QUANTUM = Decimal("0.000001")
MAX_TOTAL = Decimal("99999999999999999999999999999999.999999")
UNITS = {
    "count": ("count", "1"),
    "mg": ("g", "0.001"),
    "g": ("g", "1"),
    "kg": ("g", "1000"),
    "mL": ("mL", "1"),
    "L": ("mL", "1000"),
    "mm": ("mm", "1"),
    "cm": ("mm", "10"),
    "m": ("mm", "1000"),
}
CANONICAL = frozenset(("count", "g", "mL", "mm"))
_ENTRY = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?", re.ASCII)
_COUNT = re.compile(r"(?:0|[1-9][0-9]{0,9})", re.ASCII)
_MEASURED = re.compile(r"(?:0|[1-9][0-9]{0,11})\.[0-9]{6}", re.ASCII)


def require_count(value, *, allow_zero=False):
    """Preserve draft.37 integer semantics; bool and decimal JSON rejected."""
    if type(value) is not int or not (0 if allow_zero else 1) <= value <= MAX_COUNT:
        raise ValueError("quantity must be a positive whole number")
    return value


@dataclass(frozen=True)
class Quantity:
    """Nonnegative, bounded canonical amount in one immutable stock basis."""
    amount: Decimal
    unit: str

    def __post_init__(self):
        if type(self.unit) is not str or self.unit not in CANONICAL:
            raise ValueError("Invalid canonical quantity unit")
        value = self.amount
        maximum = Decimal(MAX_COUNT) if self.unit == "count" else MAX_MEASURED
        scale = Decimal(1) if self.unit == "count" else QUANTUM
        if type(value) is not Decimal or not value.is_finite() or value < 0 or value > maximum:
            raise ValueError("Quantity outside bounds")
        # Independent of a caller's Decimal context, no implicit rounding.
        with localcontext() as context:
            context.prec = 50
            exact = value.quantize(scale)
            if exact != value:
                raise ValueError("Quantity loses precision")
            object.__setattr__(self, "amount", abs(exact) if exact == 0 else exact)

    @classmethod
    def from_wire(cls, payload, *, expected_unit, allow_zero=False):
        if not isinstance(payload, Mapping) or set(payload) != {"amount", "unit"}:
            raise ValueError("Explicit canonical amount and unit required")
        unit, amount = payload["unit"], payload["amount"]
        if type(unit) is not str or unit not in CANONICAL or unit != expected_unit:
            raise ValueError("Quantity does not match catalogue basis")
        pattern = _COUNT if unit == "count" else _MEASURED
        if type(amount) is not str or not pattern.fullmatch(amount):
            raise ValueError("Invalid canonical decimal text")
        result = cls(Decimal(amount), unit)
        if not allow_zero and result.amount == 0:
            raise ValueError("Positive quantity required")
        return result

    @classmethod
    def from_entry(cls, amount, unit, *, expected_unit, allow_zero=False):
        """Exact same-dimension entry conversion, not a wire parser."""
        if type(amount) is not str or not _ENTRY.fullmatch(amount):
            raise ValueError("Invalid decimal entry")
        if type(unit) is not str or unit not in UNITS or UNITS[unit][0] != expected_unit:
            raise ValueError("Wrong quantity dimension")
        if unit == "count" and "." in amount:
            raise ValueError("Whole count required")
        with localcontext() as context:
            context.prec = 50
            result = cls(Decimal(amount) * Decimal(UNITS[unit][1]), expected_unit)
        if not allow_zero and result.amount == 0:
            raise ValueError("Positive quantity required")
        return result

    def to_wire(self):
        return {"amount": format(self.amount, "f"), "unit": self.unit}

    def subtract(self, used):
        self._require_same_unit(used)
        if used.amount <= 0 or used.amount > self.amount:
            raise ValueError("Insufficient stock or nonpositive quantity")
        with localcontext() as context:
            context.prec = 50
            return Quantity(self.amount - used.amount, self.unit)

    def add(self, other):
        self._require_same_unit(other)
        with localcontext() as context:
            context.prec = 50
            return Quantity(self.amount + other.amount, self.unit)

    def _require_same_unit(self, other):
        if not isinstance(other, Quantity) or other.unit != self.unit:
            raise ValueError("Quantities must share the canonical unit")


def total_wire(rows, *, unit):
    """Aggregate one catalogue identity at the caller's scoped read boundary.

    Caller must already have selected a single catalogue ID. This function
    cannot authorize a read or infer that two same-unit items are identical.
    """
    if type(unit) is not str or unit not in CANONICAL:
        raise ValueError("Invalid aggregate unit")
    with localcontext() as context:
        context.prec = 50
        total = Decimal(0)
        for row in rows:
            if not isinstance(row, Quantity) or row.unit != unit:
                raise ValueError("Mismatched aggregate unit")
            total += row.amount
            if total > MAX_TOTAL:
                raise ValueError("Recorded total exceeds aggregate range")
        scale = Decimal(1) if unit == "count" else QUANTUM
        return {"amount": format(total.quantize(scale), "f"), "unit": unit}
