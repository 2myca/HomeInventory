"""Synthetic examples for explicitly supplied extension terms."""
from dataclasses import FrozenInstanceError
from datetime import date
import unittest

from services.boxtrack_application.warranty import (
    CalendarTerm, ExtensionTerms, extended_expiry_estimate,
)


class WarrantyExtensionTests(unittest.TestCase):
    def test_fixed_and_double_with_calendar_boundaries(self):
        examples = [
            (date(2024, 2, 29), 1, "years", ExtensionTerms("fixed", CalendarTerm(1, "years")), date(2026, 2, 28)),
            (date(2024, 1, 31), 1, "months", ExtensionTerms("double"), date(2024, 3, 29)),
            (date(2024, 2, 29), 1, "days", ExtensionTerms("fixed", CalendarTerm(1, "months")), date(2024, 4, 1)),
            (date(2024, 2, 29), 4, "years", ExtensionTerms("double"), date(2032, 2, 29)),
        ]
        for start, duration, unit, terms, expected in examples:
            with self.subTest(start=start, terms=terms):
                self.assertEqual(extended_expiry_estimate(start, duration, unit, terms), expected)

    def test_explicit_cap_basis_and_manufacturer_floor(self):
        start = date(2024, 1, 31)
        examples = [
            (ExtensionTerms("double", cap=CalendarTerm(1, "years"), cap_basis="additional"), date(2027, 1, 31)),
            (ExtensionTerms("double", cap=CalendarTerm(30, "months"), cap_basis="total"), date(2026, 7, 31)),
            (ExtensionTerms("double", cap=CalendarTerm(1, "years"), cap_basis="total"), date(2026, 1, 31)),
            (ExtensionTerms("fixed", CalendarTerm(1, "days"), CalendarTerm(10, "years"), "total"), date(2026, 2, 1)),
        ]
        for terms, expected in examples:
            with self.subTest(terms=terms):
                self.assertEqual(extended_expiry_estimate(start, 2, "years", terms), expected)

    def test_missing_facts_and_calendar_overflow(self):
        terms = ExtensionTerms("double")
        for start, duration, unit in [(None, 1, "years"), (date(2024, 1, 1), None, "years"),
                                      (date(2024, 1, 1), 1, None), (date.max, 1, "days")]:
            with self.subTest(start=start, duration=duration, unit=unit):
                self.assertIsNone(extended_expiry_estimate(start, duration, unit, terms))
        self.assertIsNone(extended_expiry_estimate(date(9998, 1, 1), 1, "years", terms))
        capped = ExtensionTerms("double", cap=CalendarTerm(1, "days"), cap_basis="additional")
        self.assertEqual(extended_expiry_estimate(date(9998, 1, 1), 1, "years", capped), date(9999, 1, 2))
        distant_cap = ExtensionTerms("fixed", CalendarTerm(1, "days"), CalendarTerm(10, "years"), "total")
        self.assertEqual(extended_expiry_estimate(date(9998, 1, 1), 1, "years", distant_cap), date(9999, 1, 2))
        self.assertIsNone(extended_expiry_estimate(date(2024, 1, 1), 1, "years", None))

    def test_invalid_terms_and_immutable_values(self):
        for value, unit in [(True, "years"), (0, "days"), (10001, "months"), (1, "weeks")]:
            with self.subTest(value=value, unit=unit), self.assertRaises(ValueError):
                CalendarTerm(value, unit)
        for kwargs in [dict(mode="fixed"), dict(mode="double", fixed=CalendarTerm(1, "years")),
                       dict(mode="unknown"), dict(mode="double", cap_basis="total"),
                       dict(mode="double", cap=CalendarTerm(1, "years")),
                       dict(mode="double", cap=CalendarTerm(1, "years"), cap_basis="unknown"),
                       dict(mode="fixed", fixed="one year")]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                ExtensionTerms(**kwargs)
        terms = ExtensionTerms("fixed", CalendarTerm(1, "years"))
        with self.assertRaises(FrozenInstanceError):
            terms.mode = "double"
        with self.assertRaises(FrozenInstanceError):
            terms.fixed.value = 2
