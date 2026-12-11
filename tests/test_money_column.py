"""Exact money bind/read tests; no new costing runtime or public API."""
from decimal import Decimal, localcontext
from unittest import TestCase

from services.boxtrack_persistence.money_column import ExactMoneyColumn


class ExactMoneyTests(TestCase):
    def test_exact_bounded_values(self):
        for precision, maximum in [(16, "999999999999.9999"), (28, "999999999999999999999999.9999")]:
            column = ExactMoneyColumn(precision)
            with localcontext() as context:
                context.prec = 3
                for amount in ("0", "-0", "0.0001", maximum):
                    value = Decimal(amount)
                    result = column.process_bind_param(value, None)
                    self.assertEqual(result, value)
                    self.assertEqual(result.as_tuple().exponent, -4)
                    self.assertEqual(column.process_result_value(result, None), value)
                self.assertIsNone(column.process_bind_param(None, None))

    def test_reject_lossy_or_invalid_values(self):
        for precision in (16, 28):
            column = ExactMoneyColumn(precision)
            for value in (0, 1.0, True, "1", Decimal("NaN"), Decimal("Infinity"),
                          Decimal("-0.0001"), Decimal("0.00001"), Decimal("1e30")):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    column.process_bind_param(value, None)
        with self.assertRaises(ValueError):
            ExactMoneyColumn(16).process_bind_param(Decimal("1000000000000"), None)
