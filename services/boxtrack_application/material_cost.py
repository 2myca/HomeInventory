"""Exact material cost arithmetic; no inventory writes or public contract.

Money is integer ticks of 0.0001 currency units. Quantity uses the existing
canonical Quantity value. No exchange rates or inferred historical costs.
"""
from dataclasses import dataclass
from decimal import Decimal
import re

from services.boxtrack_persistence.money_column import exact_money
from .quantities import Quantity

MAX_TICKS = 10**28 - 1
MAX_OUTPUTS = 50
MAX_WEIGHT = 1_000_000
ALLOCATION_POLICY = "material-cost-v1"
_CURRENCY = re.compile(r"[A-Z]{3}", re.ASCII)
_ENTRY = re.compile(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,4})?", re.ASCII)


def _money_ticks(amount, precision):
    # exact_money normalizes to four places without ambient context rounding.
    fixed = exact_money(amount, precision)
    return int(format(fixed, "f").replace(".", ""))


def _money_decimal(ticks):
    whole, fraction = divmod(ticks, 10_000)
    return Decimal(f"{whole}.{fraction:04d}")


def _quantity_ticks(quantity):
    if not isinstance(quantity, Quantity):
        raise ValueError("Canonical Quantity required")
    # Quantity already validates count / six-place measured scale.
    return int(format(quantity.amount, "f").replace(".", ""))


@dataclass(frozen=True)
class MaterialCost:
    """Canonical immutable per-currency components and completeness.

    Empty incomplete means unknown. Empty complete is reserved for a
    depleted remainder (not a free positive acquisition). Explicit zero
    and allocated zero retain their currency component.
    """
    components: tuple[tuple[str, int], ...]
    incomplete: bool

    def __post_init__(self):
        if type(self.incomplete) is not bool or type(self.components) is not tuple:
            raise ValueError("Explicit immutable cost state required")
        seen = set()
        for pair in self.components:
            if type(pair) is not tuple or len(pair) != 2:
                raise ValueError("Invalid cost component")
            currency, ticks = pair
            if (type(currency) is not str or not _CURRENCY.fullmatch(currency)
                    or currency in seen or type(ticks) is not int
                    or not 0 <= ticks <= MAX_TICKS):
                raise ValueError("Invalid or out-of-range cost component")
            seen.add(currency)
        object.__setattr__(self, "components", tuple(sorted(self.components)))

    @classmethod
    def from_acquisition(cls, amount, currency):
        """Parse a confirmed acquisition total, not a per-unit price."""
        if amount is None and currency is None:
            return UNKNOWN_COST
        if (type(amount) is not str or not _ENTRY.fullmatch(amount)
                or type(currency) is not str or not _CURRENCY.fullmatch(currency)):
            raise ValueError("Explicit exact acquisition amount and currency required")
        return cls(((currency, _money_ticks(Decimal(amount), 16)),), False)

    @classmethod
    def from_storage(cls, components, *, incomplete):
        """Convert scoped Decimal rows; caller establishes ownership and locks."""
        return cls(tuple((currency, _money_ticks(amount, 28))
                         for currency, amount in components), incomplete)

    def storage_components(self):
        """Exact Decimals for Numeric(28,4), independent of ambient context."""
        return tuple((currency, _money_decimal(ticks)) for currency, ticks in self.components)

    def require_remaining_quantity(self, quantity):
        """Reject invalid cost state for the existing physical balance."""
        ticks = _quantity_ticks(quantity)
        if ticks == 0 and self != EMPTY_COST:
            raise ValueError("Depleted stock must have empty complete cost")
        if ticks > 0 and self == EMPTY_COST:
            raise ValueError("Positive stock requires explicit cost or unknown state")


UNKNOWN_COST = MaterialCost((), True)
EMPTY_COST = MaterialCost((), False)


@dataclass(frozen=True)
class CostDebit:
    before: MaterialCost
    taken: MaterialCost
    remaining: MaterialCost


def debit_cost(cost, before, taken):
    """Split cost using the existing quantity invariant.

    No item identity is inferred from equal units; the stock service must
    establish same item, scope, version and lot before applying a debit.
    """
    if not isinstance(cost, MaterialCost):
        raise ValueError("Explicit material cost required")
    cost.require_remaining_quantity(before)
    if not isinstance(taken, Quantity):
        raise ValueError("Canonical Quantity required")
    remaining_quantity = before.subtract(taken)
    if remaining_quantity.amount == 0:
        return CostDebit(cost, cost, EMPTY_COST)
    available, used = _quantity_ticks(before), _quantity_ticks(taken)
    debited = tuple((code, ticks * used // available) for code, ticks in cost.components)
    remainder = tuple((code, ticks - used_ticks)
                      for (code, ticks), (_, used_ticks) in zip(cost.components, debited))
    return CostDebit(cost, MaterialCost(debited, cost.incomplete),
                     MaterialCost(remainder, cost.incomplete))


def combine_costs(costs):
    """Sum only like currencies, propagating incompleteness and checking bounds."""
    values = {}
    incomplete = False
    found = False
    for cost in costs:
        if not isinstance(cost, MaterialCost):
            raise ValueError("Explicit material cost required")
        found = True
        incomplete = incomplete or cost.incomplete
        for code, ticks in cost.components:
            values[code] = values.get(code, 0) + ticks
            if values[code] > MAX_TICKS:
                raise ValueError("Combined material cost outside bounds")
    if not found:
        raise ValueError("Actual input costs required")
    return MaterialCost(tuple(values.items()), incomplete)


def allocate_output_costs(cost, weights):
    """Largest remainder for each currency, ties in reviewed output order.

    Require explicit positive relative weights even for unknown or zero cost.
    A single output can be represented by (1,). No implicit unit or value
    comparison across different outputs.
    """
    if not isinstance(cost, MaterialCost) or cost == EMPTY_COST:
        raise ValueError("Actual material cost or explicit unknown required")
    if (not isinstance(weights, (tuple, list)) or not 1 <= len(weights) <= MAX_OUTPUTS
            or any(type(weight) is not int or not 1 <= weight <= MAX_WEIGHT for weight in weights)):
        raise ValueError("Explicit bounded positive output weights required")
    total_weight = sum(weights)
    outputs = [[] for _ in weights]
    for currency, ticks in cost.components:
        shares = [divmod(ticks * weight, total_weight) for weight in weights]
        residual = ticks - sum(share for share, _ in shares)
        order = sorted(range(len(weights)), key=lambda i: (-shares[i][1], i))
        bonus = set(order[:residual])
        for i, (share, _) in enumerate(shares):
            outputs[i].append((currency, share + int(i in bonus)))
    return tuple(MaterialCost(tuple(row), cost.incomplete) for row in outputs)
