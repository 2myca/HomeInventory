"""Calendar estimates do not manufacture missing warranty terms."""
from datetime import date, datetime
import unittest

from services.boxtrack_application.warranty import manufacturer_expiry_estimate


class ManufacturerExpiryEstimateTests(unittest.TestCase):
    def test_calendar_duration_and_clamping(self):
        examples = [
            (date(2024, 2, 28), 1, "days", date(2024, 2, 29)),
            (date(2024, 2, 29), 1, "days", date(2024, 3, 1)),
            (date(2025, 1, 31), 1, "months", date(2025, 2, 28)),
            (date(2024, 1, 31), 1, "months", date(2024, 2, 29)),
            (date(2024, 1, 31), 2, "months", date(2024, 3, 31)),
            (date(2024, 2, 29), 1, "years", date(2025, 2, 28)),
            (date(2024, 2, 29), 4, "years", date(2028, 2, 29)),
            (date(2024, 12, 31), 2, "months", date(2025, 2, 28)),
            (date(9999, 12, 30), 1, "days", date.max),
        ]
        for start, term, unit, expected in examples:
            with self.subTest(start=start, term=term, unit=unit):
                self.assertEqual(manufacturer_expiry_estimate(start, term, unit), expected)

    def test_unknown_invalid_and_out_of_range_never_guess(self):
        start = date(2024, 1, 31)
        examples = [
            (None, 1, "years"), (start, None, "years"), (start, 1, None),
            (start, True, "years"), (start, 0, "days"), (start, 10001, "days"),
            (start, -1, "months"), (start, 1, "weeks"),
            (datetime(2024, 1, 31), 1, "years"), (date(999, 1, 1), 1, "days"),
            (date.max, 1, "days"), (date.max, 1, "months"),
            (date(9999, 1, 1), 1, "years"), (start, 10000, "years"),
        ]
        for start, term, unit in examples:
            with self.subTest(start=start, term=term, unit=unit):
                self.assertIsNone(manufacturer_expiry_estimate(start, term, unit))
