"""Validation of explicitly named reusable extension definitions."""
import unittest
from datetime import date
from dataclasses import FrozenInstanceError

from services.boxtrack_application.warranty import CalendarTerm, ExtensionTerms, extended_expiry_estimate
from services.boxtrack_application.warranty_policy import normalize_warranty_policy, policy_extension_terms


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

    def test_policy_definition_to_calculation_inputs(self):
        definition = {"name": "Example", "mode": "double", "fixedDuration": None,
                      "fixedUnit": None, "capDuration": 1, "capUnit": "years",
                      "capBasis": "additional"}
        projected = {**definition, "id": "synthetic-id", "groupId": "synthetic-group", "version": 1}
        terms = policy_extension_terms(projected)
        self.assertEqual(terms, ExtensionTerms("double", cap=CalendarTerm(1, "years"),
                                               cap_basis="additional"))
        self.assertEqual(extended_expiry_estimate(date(2024, 2, 29), 2, "years", terms),
                         date(2027, 2, 28))
        # The calculator inputs are values, not a mutable definition reference.
        # This does not decide how purchases will store or retrieve policy terms.
        projected.update(mode="fixed", fixedDuration=6, fixedUnit="months", version=2)
        self.assertEqual(extended_expiry_estimate(date(2024, 2, 29), 2, "years", terms),
                         date(2027, 2, 28))
        self.assertEqual(extended_expiry_estimate(date(2024, 2, 29), 2, "years",
                                                 policy_extension_terms(projected)), date(2026, 8, 28))
        with self.assertRaises(FrozenInstanceError):
            terms.mode = "fixed"

    def test_policy_calculation_requires_all_explicit_terms(self):
        definition = {"mode": "double", "fixedDuration": None, "fixedUnit": None,
                      "capDuration": None, "capUnit": None, "capBasis": None}
        self.assertEqual(policy_extension_terms(definition), ExtensionTerms("double"))
        for key in definition:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                policy_extension_terms({k: v for k, v in definition.items() if k != key})
        for invalid in ({"capDuration": 1}, {"capBasis": "total"}, {"mode": "fixed"},
                        {"fixedDuration": 1, "fixedUnit": "years"}, {"mode": "unknown"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                policy_extension_terms({**definition, **invalid})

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
