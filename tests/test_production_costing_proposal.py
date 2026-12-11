"""Executable cost allocation proposal; no runtime imports or API contract.

See docs/PRODUCTION-COSTING.md. Integer money ticks (0.0001 currency
units), integer canonical quantity ticks, explicit known/unknown state.
"""
from dataclasses import dataclass
import re
import unittest

MAX_ENTRY = 10**16 - 1
MAX_COST = 10**28 - 1
MAX_COUNT = 2_147_483_647
MAX_MEASURED = 10**18 - 1


@dataclass(frozen=True)
class Cost:
    components: tuple
    incomplete: bool

    def __post_init__(self):
        seen = set()
        for currency, ticks in self.components:
            if (type(currency) is not str or not re.fullmatch(r"[A-Z]{3}", currency)
                    or currency in seen or type(ticks) is not int
                    or not 0 <= ticks <= MAX_COST):
                raise ValueError("Invalid or out-of-range component")
            seen.add(currency)
        if type(self.incomplete) is not bool:
            raise ValueError("Explicit completeness required")


def entry(amount, currency):
    if amount is None and currency is None:
        return Cost((), True)
    if (type(amount) is not str
            or not re.fullmatch(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,4})?", amount)
            or type(currency) is not str or not re.fullmatch(r"[A-Z]{3}", currency)):
        raise ValueError("Explicit exact amount and currency required")
    whole, _, fraction = amount.partition(".")
    ticks = int(whole) * 10000 + int(fraction.ljust(4, "0"))
    if ticks > MAX_ENTRY:
        raise ValueError("Entry outside bounds")
    return Cost(((currency, ticks),), False)


def quantity_ticks(amount, unit):
    if unit == "count":
        if type(amount) is not str or not re.fullmatch(r"(0|[1-9][0-9]{0,9})", amount):
            raise ValueError("Invalid count")
        value = int(amount)
        limit = MAX_COUNT
    elif unit in ("g", "mL", "mm"):
        if type(amount) is not str or not re.fullmatch(r"(0|[1-9][0-9]{0,11})\.[0-9]{6}", amount):
            raise ValueError("Invalid canonical measured amount")
        value = int(amount.replace(".", ""))
        limit = MAX_MEASURED
    else:
        raise ValueError("Invalid canonical unit")
    if not 0 < value <= limit:
        raise ValueError("Positive bounded amount required")
    return value


def split(cost, before, taken, unit, taken_unit):
    if unit != taken_unit:
        raise ValueError("Incompatible unit")
    before_ticks = quantity_ticks(before, unit)
    taken_ticks = quantity_ticks(taken, taken_unit)
    if taken_ticks > before_ticks:
        raise ValueError("Insufficient quantity")
    if before_ticks == taken_ticks:
        return cost, Cost((), False)
    debited = tuple((code, ticks * taken_ticks // before_ticks) for code, ticks in cost.components)
    remaining = tuple((code, ticks - used) for (code, ticks), (_, used) in zip(cost.components, debited))
    return Cost(debited, cost.incomplete), Cost(remaining, cost.incomplete)


def combine(costs):
    if not costs:
        raise ValueError("Actual input costs required")
    values = {}
    for cost in costs:
        for code, ticks in cost.components:
            values[code] = values.get(code, 0) + ticks
    return Cost(tuple(sorted(values.items())), any(cost.incomplete for cost in costs))


def weighted(cost, weights):
    if (not 1 <= len(weights) <= 50
            or any(type(w) is not int or not 1 <= w <= 1_000_000 for w in weights)):
        raise ValueError("Explicit bounded positive weights required")
    total_weight = sum(weights)
    result = [[] for _ in weights]
    for currency, ticks in cost.components:
        shares = [divmod(ticks * weight, total_weight) for weight in weights]
        remaining = ticks - sum(share[0] for share in shares)
        order = sorted(range(len(weights)), key=lambda i: (-shares[i][1], i))
        bonus = set(order[:remaining])
        for i, (share, _) in enumerate(shares):
            result[i].append((currency, share + int(i in bonus)))
    return [Cost(tuple(row), cost.incomplete) for row in result]


class ProductionCostingProposalTests(unittest.TestCase):
    def test_acquisition_unknown_is_not_free(self):
        self.assertEqual(entry(None, None), Cost((), True))
        self.assertEqual(entry("0", "CAD"), Cost((("CAD", 0),), False))
        self.assertEqual(entry("999999999999.9999", "CAD").components[0][1], MAX_ENTRY)
        for amount, currency in [(None, "CAD"), ("1", None), (1, "CAD"), (True, "CAD"),
                                 ("1.00001", "CAD"), ("1e2", "CAD"), ("-1", "CAD"),
                                 ("1000000000000", "CAD"), ("1", "cad"), ("1", "CAD ")]:
            with self.subTest(amount=amount, currency=currency), self.assertRaises(ValueError):
                entry(amount, currency)

    def test_fractional_and_last_tick(self):
        cost = entry("5", "CAD")
        debit, rest = split(cost, "1000.000000", "250.000000", "g", "g")
        self.assertEqual(debit, entry("1.25", "CAD"))
        self.assertEqual(rest, entry("3.75", "CAD"))
        self.assertEqual(combine([debit, rest]), cost)
        debit, rest = split(entry("0.0001", "USD"), "1.000000", "0.000001", "mL", "mL")
        self.assertEqual(debit, entry("0", "USD"))
        self.assertEqual(rest, entry("0.0001", "USD"))
        final, empty = split(rest, "0.999999", "0.999999", "mL", "mL")
        self.assertEqual(final, entry("0.0001", "USD"))
        self.assertEqual(empty, Cost((), False))
        debit, rest = split(entry("2", "CAD"), "100.000000", "25.000000", "mm", "mm")
        self.assertEqual(combine([debit, rest]), entry("2", "CAD"))

    def test_sequential_count_rounding_conserves_total(self):
        first, rest = split(entry("10", "CAD"), "3", "1", "count", "count")
        second, rest = split(rest, "2", "1", "count", "count")
        third, empty = split(rest, "1", "1", "count", "count")
        self.assertEqual([first, second, third],
                         [entry("3.3333", "CAD"), entry("3.3333", "CAD"), entry("3.3334", "CAD")])
        self.assertEqual(combine([first, second, third]), entry("10", "CAD"))
        self.assertEqual(empty, Cost((), False))

    def test_unknown_survives_positive_splits_and_outputs(self):
        unknown = entry(None, None)
        self.assertEqual(split(unknown, "3", "1", "count", "count"), (unknown, unknown))
        self.assertEqual(split(unknown, "1", "1", "count", "count"), (unknown, Cost((), False)))
        partial = combine([entry("1.25", "CAD"), unknown, entry("1", "USD")])
        self.assertEqual(partial, Cost((("CAD", 12500), ("USD", 10000)), True))
        outputs = weighted(partial, [1, 2, 3])
        self.assertTrue(all(row.incomplete for row in outputs))
        self.assertEqual(combine(outputs), partial)
        self.assertEqual(weighted(unknown, [1, 1]), [unknown, unknown])
        used, remainder = split(outputs[0], "2", "1", "count", "count")
        self.assertEqual(combine([used, remainder]), outputs[0])

    def test_weights_and_ties(self):
        self.assertEqual(weighted(entry("10", "CAD"), [2, 1]),
                         [entry("6.6667", "CAD"), entry("3.3333", "CAD")])
        self.assertEqual(weighted(entry("0.0001", "CAD"), [1, 1, 1]),
                         [entry("0.0001", "CAD"), entry("0", "CAD"), entry("0", "CAD")])
        self.assertEqual(weighted(entry("2", "CAD"), [1]), [entry("2", "CAD")])
        for weights in ([], [0], [-1], [True], [1.5], [1000001], [1] * 51):
            with self.subTest(weights=weights), self.assertRaises(ValueError):
                weighted(entry("1", "CAD"), weights)

    def test_bounds_and_incompatible_units(self):
        cost = Cost((("CAD", MAX_COST),), False)
        with self.assertRaises(ValueError):
            combine([cost, entry("0.0001", "CAD")])
        for before, taken, unit, taken_unit in [
            ("1", "2", "count", "count"), ("1", "0", "count", "count"),
            ("1.000000", "0.000001", "g", "mL"),
            ("1.000000", "0.0000001", "g", "g"),
            ("2147483648", "1", "count", "count"),
            ("1000000000000.000000", "1.000000", "g", "g"),
        ]:
            with self.subTest(before=before, taken=taken, unit=unit), self.assertRaises(ValueError):
                split(cost, before, taken, unit, taken_unit)
        parts = weighted(cost, [1_000_000, 999_999, 1])
        self.assertEqual(combine(parts), cost)
        part, rest = split(cost, "999999999999.999999", "0.000001", "g", "g")
        self.assertEqual(combine([part, rest]), cost)

    def test_exhaustive_small_allocations(self):
        # Verify every small amount/quantity pair conserves known ticks.
        for ticks in range(21):
            cost = Cost((("CAD", ticks),), False)
            for before in range(1, 11):
                for taken in range(1, before + 1):
                    used, rest = split(cost, str(before), str(taken), "count", "count")
                    self.assertEqual(combine([used, rest]), cost)
            for first in range(1, 6):
                for second in range(1, 6):
                    self.assertEqual(combine(weighted(cost, [first, second])), cost)


if __name__ == "__main__":
    unittest.main()
