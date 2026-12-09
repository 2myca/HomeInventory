"""Executable arithmetic oracle for the proposed measured-stock contract.

Not an application module, migration, or approved API. See
docs/MEASURED-INVENTORY.md. Deliberately uses only the standard library.
"""
import re
import unittest
from decimal import Decimal, localcontext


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
MAX_MEASURED = Decimal("999999999999.999999")
MAX_COUNT = Decimal("2147483647")
QUANTUM = Decimal("0.000001")


def normalize_entry(amount, unit, expected_unit, *, allow_zero=False):
    """Test-only oracle for lossless entry-to-canonical conversion."""
    if type(amount) is not str or not re.fullmatch(
        r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?", amount, re.ASCII
    ):
        raise ValueError("Invalid decimal text")
    if unit not in UNITS or UNITS[unit][0] != expected_unit:
        raise ValueError("Wrong dimension")
    if expected_unit == "count" and "." in amount:
        raise ValueError("Whole count required")
    with localcontext() as context:
        context.prec = 40
        value = Decimal(amount) * Decimal(UNITS[unit][1])
        maximum = MAX_COUNT if expected_unit == "count" else MAX_MEASURED
        scale = Decimal(1) if expected_unit == "count" else QUANTUM
        if value > maximum or (not allow_zero and value == 0):
            raise ValueError("Quantity outside bounds")
        exact = value.quantize(scale)
        if value != exact:
            raise ValueError("Conversion would lose precision")
        return {"amount": format(exact, "f"), "unit": expected_unit}


class MeasuredQuantityProposalTests(unittest.TestCase):
    def test_equivalent_entry_units_have_identical_canonical_facts(self):
        expected = {"amount": "250.000000", "unit": "g"}
        self.assertEqual(normalize_entry("0.25", "kg", "g"), expected)
        self.assertEqual(normalize_entry("250", "g", "g"), expected)
        self.assertEqual(normalize_entry("250000", "mg", "g"), expected)
        self.assertEqual(normalize_entry("1.25", "L", "mL"),
                         {"amount": "1250.000000", "unit": "mL"})
        self.assertEqual(normalize_entry("2.5", "m", "mm"),
                         {"amount": "2500.000000", "unit": "mm"})

    def test_exact_split_and_consumption(self):
        initial = Decimal(normalize_entry("1", "kg", "g")["amount"])
        moved = Decimal(normalize_entry("250", "g", "g")["amount"])
        remaining = initial - moved
        self.assertEqual(remaining, Decimal("750"))
        self.assertEqual(remaining + moved, initial)
        self.assertEqual(Decimal("1000.000000") - Decimal("125.000000"),
                         Decimal("875.000000"))
        self.assertEqual(Decimal("0.1") + Decimal("0.2"), Decimal("0.3"))

    def test_rejects_wrong_dimension_and_ambiguous_or_lossy_amounts(self):
        for amount, unit, expected in (
            ("1", "g", "mL"), ("1", "count", "g"), ("1", "cup", "mL"),
            ("1.0", "count", "count"), ("0.000001", "mg", "g"),
            ("0.0000001", "g", "g"), ("1000000000", "kg", "g"),
            ("2147483648", "count", "count"), ("0", "g", "g"),
            ("-1", "g", "g"), ("1e3", "g", "g"), ("NaN", "g", "g"),
            ("Infinity", "g", "g"), ("01", "g", "g"), ("1,5", "g", "g"),
            (" 1", "g", "g"), ("１", "g", "g"), (1.5, "g", "g"),
            (True, "count", "count"),
        ):
            with self.subTest(amount=amount, unit=unit, expected=expected):
                with self.assertRaises(ValueError):
                    normalize_entry(amount, unit, expected)

    def test_boundaries_and_wide_aggregate(self):
        self.assertEqual(normalize_entry("0", "count", "count", allow_zero=True),
                         {"amount": "0", "unit": "count"})
        self.assertEqual(normalize_entry("2147483647", "count", "count"),
                         {"amount": "2147483647", "unit": "count"})
        self.assertEqual(normalize_entry("0.001", "mg", "g"),
                         {"amount": "0.000001", "unit": "g"})
        self.assertEqual(normalize_entry(str(MAX_MEASURED), "g", "g"),
                         {"amount": str(MAX_MEASURED), "unit": "g"})
        with localcontext() as context:
            context.prec = 40
            total = MAX_MEASURED * 10000
            self.assertEqual(format(total, "f"), "9999999999999999.990000")
            self.assertGreater(total, Decimal("9007199254740991"))


if __name__ == "__main__":
    unittest.main()
