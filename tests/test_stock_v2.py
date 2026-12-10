"""Candidate v2 count bridge; no mounted endpoint or fractional writes."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock
from uuid import UUID

from services.boxtrack_application.inventory_reads import InventoryNotFound
from services.boxtrack_application.stock_transfers import StockConflict
from services.boxtrack_application.write_validation import InventoryWriteForbidden
from services.boxtrack_application.stock_v2 import CountStockV2Bridge, count_total, match
from services.boxtrack_persistence.inventory import Page

ID = UUID("018f0000-0000-7000-8000-000000000001")
SCOPE = {"group_id": ID, "account_id": ID}
COUNT = {"amount": "2", "unit": "count"}


class StockV2Tests(TestCase):
    def setUp(self):
        self.reads, self.creates, self.updates, self.stock, self.packing = (Mock() for _ in range(5))
        self.access, self.permission = Mock(return_value=True), Mock(return_value=True)
        self.bridge = CountStockV2Bridge(reads=self.reads, creates=self.creates,
            updates=self.updates, stock=self.stock, packing=self.packing,
            check_access=self.access, check_permission=self.permission)

    def test_counted_writes_delegate_original_key_and_integer_payload(self):
        original = {"id": str(ID), "quantity": 2, "version": 1}
        self.stock.create_packed_placement.return_value = original
        self.stock.transfer_placement.return_value = {"remaining": None, "destination": original}
        self.stock.consume_placement.return_value = original
        self.updates.update_stock_details.return_value = original
        data = {"itemId": str(ID), "quantity": COUNT}
        self.assertEqual(self.bridge.create_packed_placement(ID, data, **SCOPE,
                         idempotency_key="same")["quantity"], COUNT)
        self.stock.create_packed_placement.assert_called_once_with(ID,
            {"itemId": str(ID), "quantity": 2}, **SCOPE, idempotency_key="same")
        self.bridge.transfer_placement(ID, {"quantity": COUNT, "locationId": str(ID)},
            **SCOPE, expected_version=1, idempotency_key="move")
        self.stock.transfer_placement.assert_called_once_with(ID, {"quantity": 2,
            "locationId": str(ID)}, **SCOPE, expected_version=1, idempotency_key="move")
        self.bridge.consume_placement(ID, {"quantity": COUNT}, **SCOPE,
                                      expected_version=1, idempotency_key="consume")
        self.stock.consume_placement.assert_called_once_with(ID, {"quantity": 2},
                         **SCOPE, expected_version=1, idempotency_key="consume")
        self.bridge.update_stock_details(ID, {"action": "allocate", "quantity": COUNT,
            "purpose": "sale"}, **SCOPE, expected_version=1)
        self.updates.update_stock_details.assert_called_once_with(ID, {"action": "allocate",
            "quantity": 2, "purpose": "sale"}, **SCOPE, expected_version=1)
        self.assertEqual(original["quantity"], 2)  # do not mutate receipt snapshots
        self.assertEqual(data["quantity"], COUNT)

    def test_gate_rejects_measured_without_touching_delegate_and_checks_permissions(self):
        value = {"amount": "250.000000", "unit": "g"}
        for operation in (
            lambda: self.bridge.create_catalogue_item({"name": "Flour", "quantityUnit": "g"},
                **SCOPE, idempotency_key="create"),
            lambda: self.bridge.create_packed_placement(ID, {"quantity": value},
                **SCOPE, idempotency_key="add"),
            lambda: self.bridge.transfer_placement(ID, {"quantity": value},
                **SCOPE, idempotency_key="move", expected_version=1),
            lambda: self.bridge.consume_placement(ID, {"quantity": value},
                **SCOPE, idempotency_key="consume", expected_version=1),
            lambda: self.bridge.update_stock_details(ID, {"action": "allocate", "quantity": value},
                **SCOPE, expected_version=1),
        ):
            self.access.return_value = False
            with self.assertRaises(InventoryNotFound):
                operation()
            self.access.return_value = True
            self.permission.return_value = False
            with self.assertRaises(InventoryWriteForbidden):
                operation()
            self.permission.return_value = True
            with self.assertRaises(StockConflict):
                operation()
        self.assertEqual(self.stock.mock_calls, [])
        self.assertEqual(self.creates.mock_calls, [])
        self.assertEqual(self.updates.mock_calls, [])

    def test_no_implicit_count_conversion_or_fresh_retry_key(self):
        for value in (1, True, {"amount": "2.0", "unit": "count"},
                      {"amount": "0", "unit": "count"}, {"amount": "2", "unit": ["count"]}):
            with self.assertRaises(ValueError):
                self.bridge.create_packed_placement(ID, {"quantity": value}, **SCOPE, idempotency_key="x")
        with self.assertRaises(ValueError):
            self.bridge.create_packed_placement(ID, {"quantity": COUNT}, **SCOPE)
        self.stock.create_packed_placement.assert_not_called()

    def test_read_projection_is_explicit_and_preserves_page(self):
        original = {"item": {"id": str(ID)}, "placement": {"id": str(ID), "quantity": 2},
                    "container": None, "effectiveLocationId": None}
        self.reads.stock_by_barcode.return_value = Page((original,), 30, 2, 10)
        result = self.bridge.stock_by_barcode("001", **SCOPE, page=2, page_size=10)
        self.assertEqual(result.items[0], match(original))
        self.assertEqual((result.total_count, result.page, result.page_size), (30, 2, 10))
        self.assertEqual(original["placement"]["quantity"], 2)
        self.reads.stock_by_barcode.assert_called_once_with("001", **SCOPE, page=2, page_size=10)
        self.reads.item_information.return_value = {"item": original["item"],
            "recordedQuantity": 9007199254740993, "placementCount": 5000000}
        result = self.bridge.item_information(ID, **SCOPE)
        self.assertEqual(result["recordedQuantity"], {"amount": "9007199254740993", "unit": "count"})
        self.reads.item_information.assert_called_once_with(ID, **SCOPE, exact_count_total=True)
        self.assertEqual(count_total(0), {"amount": "0", "unit": "count"})

    def test_candidate_contract_has_v2_namespace_and_no_integer_quantity_shapes(self):
        root = Path(__file__).resolve().parents[1] / "spec"
        v1 = json.loads((root / "boxtrack-local-reads.openapi.json").read_text())
        v2 = json.loads((root / "boxtrack-local-v2.openapi.json").read_text())
        self.assertEqual(v2["servers"], [{"url": "/api/boxtrack/v2"}])
        self.assertEqual(set(v1["paths"]), set(v2["paths"]))
        def verify(value):
            if isinstance(value, list):
                for member in value:
                    verify(member)
            elif isinstance(value, dict):
                for key, member in value.items():
                    if key in ("quantity", "recordedQuantity", "beforeQuantity", "remainingQuantity"):
                        self.assertNotEqual(member.get("type"), "integer")
                    verify(member)
        verify(v2["components"]["schemas"])
        self.assertNotIn("quantityUnit", v2["components"]["schemas"]["UpdateCatalogueItem"])


class CanonicalProjectionTests(TestCase):
    def test_receipt_projection_is_exact_and_nonmutating(self):
        from services.boxtrack_application.quantity_projections import quantity_response, historical_amount
        count = {"quantity": 2, "version": 1}
        measured = {"quantity": {"amount": "1.000000", "unit": "mL"}, "version": 1}
        self.assertEqual(quantity_response(count)["quantity"], COUNT)
        self.assertEqual(count["quantity"], 2)
        self.assertEqual(quantity_response(measured), measured)
        self.assertIsNot(quantity_response(measured)["quantity"], measured["quantity"])
        for invalid in (True, 1.5, "2", {"amount": "1.0", "unit": "g"},
                        {"amount": "1.000000", "unit": "G"}):
            with self.assertRaises(ValueError):
                historical_amount(invalid)

    def test_projection_facade_delegates_canonical_payload_and_key_once(self):
        from services.boxtrack_application.stock_v2 import CanonicalStockV2Writes
        facade = CanonicalStockV2Writes(Mock(), check_access=lambda *_: True,
                                       check_permission=lambda *_: True)
        facade._stock = Mock()
        facade._stock.create_packed_placement.return_value = {"quantity": 2}
        payload = {"itemId": str(ID), "quantity": COUNT}
        self.assertEqual(facade.create_packed_placement(ID, payload, **SCOPE,
                         idempotency_key="legacy")["quantity"], COUNT)
        facade._stock.create_packed_placement.assert_called_once_with(ID, payload, **SCOPE,
                                                                     idempotency_key="legacy")
        self.assertEqual(facade._stock.create_packed_placement.return_value, {"quantity": 2})
