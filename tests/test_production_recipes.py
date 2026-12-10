"""Recipe planning validation before a database transaction."""
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.production_recipes import normalize_recipe, ProductionRecipeService
from services.boxtrack_application.inventory_reads import InventoryNotFound
from services.boxtrack_application.inventory_updates import InventoryPreconditionRequired
from services.boxtrack_application.write_validation import InventoryWriteForbidden

ID = "018f0000-0000-7000-8000-000000000001"
SECOND = "018f0000-0000-7000-8000-000000000002"
BODY = {"name": "  Jam  ", "inputs": [{"itemId": ID, "quantity": 3}],
        "outputs": [{"itemId": SECOND, "quantity": 10}]}


class RecipeTests(unittest.TestCase):
    def test_normalization_does_not_infer_units_or_duplicate_lines(self):
        self.assertEqual(normalize_recipe(BODY), {**BODY, "name": "Jam"})
        for value in (0, -1, True, 1.5, "1", 2**31):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_recipe({**BODY, "inputs": [{"itemId": ID, "quantity": value}]})
        for body in ({**BODY, "inputs": []}, {**BODY, "outputs": []},
                     {**BODY, "inputs": BODY["inputs"] * 2},
                     {**BODY, "inputs": [{"itemId": ID, "quantity": 1, "unit": "kg"}]},
                     {**BODY, "outputs": [{"itemId": "foreign", "quantity": 1}]},
                     {**BODY, "groupId": ID}):
            with self.assertRaises(ValueError):
                normalize_recipe(body)
        a = {**BODY, "inputs": [{"itemId": SECOND, "quantity": 2}, *BODY["inputs"]]}
        self.assertEqual(normalize_recipe(a), normalize_recipe({**a, "inputs": list(reversed(a["inputs"]))}))

    def test_fail_closed_access_permission_version_and_receipt(self):
        access = Mock(return_value=False)
        permission = Mock(return_value=True)
        service = ProductionRecipeService(Mock(), check_access=access, check_permission=permission)
        scope = {"account_id": UUID(ID), "group_id": UUID(SECOND)}
        with patch("services.boxtrack_application.production_recipes.inventory_session") as session:
            with self.assertRaises(InventoryNotFound):
                service.create(BODY, **scope, idempotency_key="create")
            permission.assert_not_called()
            access.return_value = True
            permission.return_value = 1
            with self.assertRaises(InventoryWriteForbidden):
                service.create(BODY, **scope, idempotency_key="create")
            permission.return_value = True
            with self.assertRaises(ValueError):
                service.create(BODY, **scope)
            with self.assertRaises(InventoryPreconditionRequired):
                service.revise(UUID(ID), BODY, **scope, idempotency_key="revise")
            with self.assertRaises(ValueError):
                service.revise(UUID(ID), BODY, **scope, expected_version=1)
            session.assert_not_called()

    def test_canonical_recipe_normalization_keeps_count_fingerprints(self):
        counted = {**BODY, "inputs": [{"itemId": ID, "quantity": {"amount": "3", "unit": "count"}}],
                   "outputs": [{"itemId": SECOND, "quantity": {"amount": "10", "unit": "count"}}]}
        self.assertEqual(normalize_recipe(counted, canonical_quantities=True), normalize_recipe(BODY))
        measured = {**counted, "inputs": [{"itemId": ID, "quantity": {"amount": "0.125001", "unit": "g"}}]}
        self.assertEqual(normalize_recipe(measured, canonical_quantities=True)["inputs"], measured["inputs"])
        for invalid in (3, {"amount": "0.000000", "unit": "g"}, {"amount": "1.0", "unit": "g"},
                        {"amount": "1.000000", "unit": "kg"}):
            with self.assertRaises(ValueError):
                normalize_recipe({**counted, "inputs": [{"itemId": ID, "quantity": invalid}]},
                                 canonical_quantities=True)
