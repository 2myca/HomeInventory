"""Validation and authorization for explicit production completion."""
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.production_events import normalize_completion, ProductionEventService
from services.boxtrack_application.write_validation import InventoryWriteForbidden

SOURCE = "018f0000-0000-7000-8000-000000000001"
ITEM = "018f0000-0000-7000-8000-000000000002"
ROOM = "018f0000-0000-7000-8000-000000000003"
LINE = {"placementId": SOURCE, "version": 1, "quantity": 3}
OUTPUT = {"itemId": ITEM, "quantity": 10, "containerId": None, "locationId": ROOM,
          "purpose": "sale", "batchCode": "Jam", "producedOn": "2026-12-09", "expiresOn": None}
BODY = {"recipe": None, "inputs": [LINE], "outputs": [OUTPUT]}


class ProductionTests(unittest.TestCase):
    def test_closed_shape_positive_counts_and_explicit_destination(self):
        self.assertEqual(normalize_completion(BODY), BODY)
        for body in ({**BODY, "inputs": [LINE, LINE]}, {**BODY, "inputs": []},
                     {**BODY, "outputs": []}, {**BODY, "recipe": {"id": ITEM}},
                     {**BODY, "inputs": [{**LINE, "quantity": True}]},
                     {**BODY, "inputs": [{**LINE, "version": 0}]},
                     {**BODY, "outputs": [{**OUTPUT, "quantity": 1.5}]},
                     {**BODY, "outputs": [{**OUTPUT, "locationId": None}]},
                     {**BODY, "outputs": [{**OUTPUT, "containerId": ROOM}]},
                     {**BODY, "outputs": [{**OUTPUT, "producedOn": None}]},
                     {**BODY, "outputs": [{**OUTPUT, "expiresOn": "2026-12-08"}]},
                     {**BODY, "outputs": [{**OUTPUT, "purpose": "food"}]},
                     {**BODY, "outputs": [{**OUTPUT, "unit": "kg"}]}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                normalize_completion(body)

    def test_both_permissions_and_receipt_required_before_transaction(self):
        service = ProductionEventService(Mock(), check_access=lambda a, g: True,
            check_permission=lambda a, g, p: p == "boxtrack.inventory.add")
        scope = {"account_id": UUID(SOURCE), "group_id": UUID(ITEM)}
        with patch("services.boxtrack_application.production_events.inventory_session") as session:
            with self.assertRaises(InventoryWriteForbidden):
                service.complete(BODY, **scope, idempotency_key="production")
            service._permission = lambda a, g, p: True
            with self.assertRaises(ValueError):
                service.complete(BODY, **scope)
            session.assert_not_called()

    def test_canonical_completion_fingerprint_and_strict_decimal(self):
        counted = {**BODY, "inputs": [{**LINE, "quantity": {"amount": "3", "unit": "count"}}],
                   "outputs": [{**OUTPUT, "quantity": {"amount": "10", "unit": "count"}}]}
        self.assertEqual(normalize_completion(counted, canonical_quantities=True), BODY)
        measured = {**counted, "inputs": [{**LINE, "quantity": {"amount": "0.125001", "unit": "mL"}}]}
        self.assertEqual(normalize_completion(measured, canonical_quantities=True)["inputs"], measured["inputs"])
        with self.assertRaises(ValueError):
            normalize_completion(BODY, canonical_quantities=True)
        with self.assertRaises(ValueError):
            normalize_completion({**measured, "outputs": [{**OUTPUT,
                "quantity": {"amount": "0.000000", "unit": "g"}}]}, canonical_quantities=True)
