"""Validation and authorization for the unmounted acquisition candidate."""
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.stock_acquisition import normalize_acquisition, StockAcquisitionService
from services.boxtrack_application.write_validation import InventoryWriteForbidden
from services.boxtrack_application.inventory_reads import InventoryNotFound

ITEM = "018f0000-0000-7000-8000-000000000001"
ROOM = "018f0000-0000-7000-8000-000000000002"
BODY = {"itemId": ITEM, "quantity": {"amount": "250.000000", "unit": "g"},
        "containerId": None, "locationId": ROOM, "purpose": "household",
        "batchCode": "A", "producedOn": None, "expiresOn": None,
        "purchaseDate": "2026-12-10", "store": " Example ", "reference": None,
        "amount": "5.2", "currency": "CAD"}


class StockAcquisitionTests(TestCase):
    def test_canonical_fingerprint_facts(self):
        expected = {**BODY, "store": "Example", "amount": "5.2000"}
        self.assertEqual(normalize_acquisition(BODY), expected)
        self.assertEqual(normalize_acquisition(expected), expected)
        self.assertIsNone(normalize_acquisition({**BODY, "amount": None, "currency": None})["amount"])
        self.assertEqual(normalize_acquisition({**BODY, "amount": "0"})["amount"], "0.0000")

    def test_invalid_fields(self):
        for override in (
            {"amount": "0.00001"}, {"amount": None}, {"currency": "cad"},
            {"quantity": {"amount": "0.000000", "unit": "g"}},
            {"quantity": {"amount": "1.5", "unit": "count"}},
            {"quantity": {"amount": "1.000000", "unit": "kg"}},
            {"containerId": ROOM}, {"locationId": None}, {"purpose": "craft"},
            {"purchaseDate": "2026-02-30"}, {"purchaseDate": "0999-01-01"},
            {"producedOn": "2026-12-10", "expiresOn": "2026-12-09"},
            {"assetId": ITEM}, {"reference": "x" * 201},
        ):
            with self.subTest(override=override), self.assertRaises(ValueError):
                normalize_acquisition({**BODY, **override})
        with self.assertRaises(ValueError):
            normalize_acquisition({k: v for k, v in BODY.items() if k != "amount"})

    def test_authorization_and_key_before_transaction(self):
        access, permission = Mock(return_value=False), Mock(return_value=True)
        service = StockAcquisitionService(Mock(), check_access=access, check_permission=permission)
        scope = {"account_id": UUID(ITEM), "group_id": UUID(ROOM)}
        with patch("services.boxtrack_application.stock_acquisition._cost_candidate_session") as session:
            with self.assertRaises(InventoryNotFound):
                service.acquire(BODY, **scope, idempotency_key="acq")
            access.return_value, permission.return_value = True, False
            with self.assertRaises(InventoryWriteForbidden):
                service.acquire(BODY, **scope, idempotency_key="acq")
            permission.return_value = True
            with self.assertRaises(ValueError):
                service.acquire(BODY, **scope)
            session.assert_not_called()
