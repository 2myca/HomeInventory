"""Regression against the accepted independent proposal oracle.

No cost-bearing database writes or admission in this slice.
"""
from decimal import Decimal, localcontext
from unittest import TestCase

from services.boxtrack_application.material_cost import (
    EMPTY_COST, UNKNOWN_COST, MAX_TICKS, MaterialCost, debit_cost,
    combine_costs, allocate_output_costs,
)
from services.boxtrack_application.quantities import Quantity
from test_production_costing_proposal import (
    Cost as OracleCost, entry as oracle_entry, split as oracle_split,
    combine as oracle_combine, weighted as oracle_weighted,
)


def quantity(amount, unit="count"):
    return Quantity.from_wire({"amount": amount, "unit": unit}, expected_unit=unit,
                              allow_zero=True)


def oracle(cost):
    return OracleCost(cost.components, cost.incomplete)


class MaterialCostTests(TestCase):
    def test_acquisition_and_storage_round_trip(self):
        with localcontext() as context:
            context.prec = 3
            for amount, currency in [(None, None), ("0", "CAD"), ("3.5", "USD"),
                                     ("0.0001", "JPY"), ("999999999999.9999", "CAD")]:
                cost = MaterialCost.from_acquisition(amount, currency)
                self.assertEqual(oracle(cost), oracle_entry(amount, currency))
                self.assertEqual(MaterialCost.from_storage(cost.storage_components(),
                                 incomplete=cost.incomplete), cost)
            maximum = MaterialCost.from_storage(
                [("USD", Decimal("999999999999999999999999.9999"))], incomplete=False)
            self.assertEqual(maximum.components, (("USD", MAX_TICKS),))
            self.assertEqual(maximum.storage_components(),
                             (("USD", Decimal("999999999999999999999999.9999")),))
        self.assertEqual(MaterialCost.from_acquisition(None, None), UNKNOWN_COST)
        self.assertNotEqual(MaterialCost.from_acquisition("0", "CAD"), UNKNOWN_COST)
        self.assertNotEqual(MaterialCost.from_acquisition("0", "CAD"), EMPTY_COST)

    def test_strict_input_and_immutable_components(self):
        for amount, currency in [(None, "CAD"), ("1", None), (1, "CAD"),
                                 ("1e2", "CAD"), ("1.00001", "CAD"), ("-1", "CAD"),
                                 ("1000000000000", "CAD"), ("01", "CAD"), ("1", "cad")]:
            with self.subTest(amount=amount, currency=currency), self.assertRaises(ValueError):
                MaterialCost.from_acquisition(amount, currency)
        for pairs, incomplete in [
            ([("CAD", 1)], False), ((("CAD", True),), False),
            ((("CAD", 1), ("CAD", 2)), False), ((("cad", 1),), False),
            ((("USD", MAX_TICKS + 1),), False), ((("USD", -1),), False),
            ((("CAD", 1),), 1), ((["CAD", 1],), False),
        ]:
            with self.subTest(pairs=pairs, incomplete=incomplete), self.assertRaises(ValueError):
                MaterialCost(pairs, incomplete)
        self.assertEqual(MaterialCost((("USD", 1), ("CAD", 2)), False).components,
                         (("CAD", 2), ("USD", 1)))
        with self.assertRaises(ValueError):
            MaterialCost.from_storage([("CAD", Decimal("0.00001"))], incomplete=False)

    def test_remaining_quantity_and_rejection(self):
        EMPTY_COST.require_remaining_quantity(quantity("0"))
        for cost, amount in [(EMPTY_COST, "1"), (UNKNOWN_COST, "0"),
                             (MaterialCost.from_acquisition("0", "CAD"), "0")]:
            with self.assertRaises(ValueError):
                cost.require_remaining_quantity(quantity(amount))
        for before, taken in [
            (quantity("1"), quantity("2")), (quantity("1"), quantity("0")),
            (quantity("1.000000", "g"), quantity("0.000001", "mL")),
            (quantity("0"), quantity("1")),
        ]:
            with self.assertRaises(ValueError):
                debit_cost(UNKNOWN_COST, before, taken)
        with self.assertRaises(ValueError):
            allocate_output_costs(EMPTY_COST, [1])

    def test_fractional_and_full_debit_matches_oracle(self):
        cost = MaterialCost((("CAD", 50_000), ("USD", 1)), True)
        for before, taken, unit in [
            ("1000.000000", "250.000000", "g"),
            ("1.000000", "0.000001", "mL"),
            ("100.000000", "25.000000", "mm"),
            ("3", "1", "count"), ("3", "3", "count"),
            ("999999999999.999999", "0.000001", "g"),
        ]:
            with self.subTest(unit=unit, before=before, taken=taken):
                with localcontext() as context:
                    context.prec = 3
                    change = debit_cost(cost, quantity(before, unit), quantity(taken, unit))
                    expected = oracle_split(oracle(cost), before, taken, unit, unit)
                    self.assertEqual((oracle(change.taken), oracle(change.remaining)), expected)
                    self.assertEqual(change.before, cost)
                    self.assertEqual(combine_costs([change.taken, change.remaining]), cost)

    def test_sequential_rounding_and_downstream_production(self):
        first = debit_cost(MaterialCost.from_acquisition("10", "CAD"), quantity("3"), quantity("1"))
        second = debit_cost(first.remaining, quantity("2"), quantity("1"))
        third = debit_cost(second.remaining, quantity("1"), quantity("1"))
        self.assertEqual([x.taken.components for x in (first, second, third)],
                         [(("CAD", 33333),), (("CAD", 33333),), (("CAD", 33334),)])
        self.assertEqual(third.remaining, EMPTY_COST)
        total = combine_costs([first.taken, UNKNOWN_COST, MaterialCost.from_acquisition("1", "USD")])
        outputs = allocate_output_costs(total, [2, 1])
        self.assertEqual(tuple(oracle(c) for c in outputs),
                         tuple(oracle_weighted(oracle(total), [2, 1])))
        self.assertTrue(all(c.incomplete for c in outputs))
        # A produced lot used again only contributes its remaining material cost.
        downstream = debit_cost(outputs[0], quantity("2"), quantity("1"))
        self.assertEqual(allocate_output_costs(downstream.taken, [1]), (downstream.taken,))
        self.assertEqual(combine_costs([downstream.taken, downstream.remaining]), outputs[0])

    def test_weighted_bounds_and_overflow(self):
        maximum = MaterialCost((("CAD", MAX_TICKS), ("USD", 1)), False)
        for weights in ([1], [1, 1, 1], [1_000_000, 999_999, 1], [1] * 50):
            result = allocate_output_costs(maximum, weights)
            self.assertEqual(combine_costs(result), maximum)
            self.assertEqual([oracle(c) for c in result], oracle_weighted(oracle(maximum), weights))
        for weights in ([], [0], [-1], [True], [1.5], [1000001], [1] * 51):
            with self.assertRaises(ValueError):
                allocate_output_costs(maximum, weights)
        with self.assertRaises(ValueError):
            combine_costs([maximum, MaterialCost.from_acquisition("0.0001", "CAD")])
        with self.assertRaises(ValueError):
            combine_costs([])

    def test_exhaustive_small_conservation_and_independent_oracle(self):
        for ticks in range(21):
            for incomplete in (False, True):
                cost = MaterialCost((("CAD", ticks), ("USD", 20 - ticks)), incomplete)
                for before in range(1, 11):
                    for used in range(1, before + 1):
                        debit = debit_cost(cost, quantity(str(before)), quantity(str(used)))
                        expected = oracle_split(oracle(cost), str(before), str(used), "count", "count")
                        self.assertEqual((oracle(debit.taken), oracle(debit.remaining)), expected)
                        self.assertEqual(oracle(combine_costs([debit.taken, debit.remaining])),
                                         oracle_combine(expected))
                for first in range(1, 6):
                    for second in range(1, 6):
                        outputs = allocate_output_costs(cost, [first, second])
                        self.assertEqual([oracle(row) for row in outputs],
                                         oracle_weighted(oracle(cost), [first, second]))
                        self.assertEqual(combine_costs(outputs), cost)
