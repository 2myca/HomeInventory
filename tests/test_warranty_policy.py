"""Validation of explicitly named reusable extension definitions."""
import unittest

from services.boxtrack_application.warranty_policy import normalize_warranty_policy


class WarrantyPolicyTests(unittest.TestCase):
    def test_explicit_fixed_double_and_caps(self):
        base = {"name": "  Example card  ", "mode": "double", "fixedDuration": None,
                "fixedUnit": None, "capDuration": None, "capUnit": None, "capBasis": None}
        self.assertEqual(normalize_warranty_policy(base), {**base, "name": "Example card"})
        for mode, duration, unit in (("fixed", 12, "months"), ("double", None, None)):
            for basis in ("total", "additional"):
                payload = {**base, "mode": mode, "fixedDuration": duration, "fixedUnit": unit,
                           "capDuration": 2, "capUnit": "years", "capBasis": basis}
                with self.subTest(mode=mode, basis=basis):
                    self.assertEqual(normalize_warranty_policy(payload), {**payload, "name": "Example card"})

    def test_reject_incomplete_or_ambiguous_policy(self):
        base = {"name": "Example", "mode": "double", "fixedDuration": None,
                "fixedUnit": None, "capDuration": None, "capUnit": None, "capBasis": None}
        for changes in ({"name": " "}, {"name": "x" * 201}, {"mode": "add"},
                        {"fixedDuration": 1, "fixedUnit": "years"}, {"mode": "fixed"},
                        {"capDuration": 1}, {"capBasis": "total"},
                        {"capDuration": 1, "capUnit": "years", "capBasis": "unknown"},
                        {"capDuration": True, "capUnit": "years", "capBasis": "total"},
                        {"capDuration": 10001, "capUnit": "days", "capBasis": "total"},
                        {"mode": "fixed", "fixedDuration": 1, "fixedUnit": "weeks"},
                        {"cardNumber": "not permitted"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                normalize_warranty_policy({**base, **changes})
        for key in base:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                normalize_warranty_policy({k: v for k, v in base.items() if k != key})
