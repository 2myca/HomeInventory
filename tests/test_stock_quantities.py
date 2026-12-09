"""Unit-aware stock transition and internal service tests.

No test enables measured SQL writes through the count-only migration.
Real database regressions exercise the same transaction path with counts.
"""
from decimal import Decimal, localcontext
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.quantities import Quantity
from services.boxtrack_application.stock_quantities import (
    StockConflict, debit_stock, placement_snapshot, requested_quantity,
    restore_quantity, stored_quantity, catalogue_basis,
)
from services.boxtrack_application.stock_transfers import StockTransferService
from services.boxtrack_application.inventory_reads import InventoryNotFound
from services.boxtrack_persistence.models import Placement

ID = UUID("018f0000-0000-7000-8000-000000000001")
PID = UUID("018f0000-0000-7000-8000-000000000002")
ITEM = UUID("018f0000-0000-7000-8000-000000000003")
SCOPE = {"group_id": ID, "account_id": ID}


class StockQuantityTests(TestCase):
    def row(self, quantity, asset_id=None, unit=None):
        return Placement(group_id=ID, id=PID, version=3, item_id=ITEM,
                         quantity=quantity, quantity_unit=unit or ("g" if isinstance(quantity, Decimal) else "count"),
                         asset_id=asset_id, notes="keep")

    def test_measured_transition_preserves_exact_amount_and_receipt(self):
        source = self.row(Decimal("1000.000000"))
        with localcontext() as context:
            context.prec = 4
            requested = Quantity.from_entry("0.250125", "kg", expected_unit="g")
            change = debit_stock(source, requested, "g")
            before = placement_snapshot(source, "g")
            change.apply(source)
            self.assertEqual(source.quantity, Decimal("749.875000"))
            self.assertEqual(placement_snapshot(source, "g")["quantity"],
                             {"amount": "749.875000", "unit": "g"})
            destination = self.row(Decimal("250.125000"))
            self.assertEqual(restore_quantity(source, destination, before["quantity"], "g"),
                             Decimal("1000.000000"))
            destination.quantity = Decimal("250.125001")
            with self.assertRaises(StockConflict):
                restore_quantity(source, destination, before["quantity"], "g")
        self.assertEqual(source.notes, "keep")
        self.assertEqual(source.version, 3)  # transaction service owns version changes

    def test_basis_mismatch_assets_stale_and_zero(self):
        source = self.row(Decimal("1.000000"), asset_id=ID)
        with self.assertRaises(StockConflict):
            debit_stock(source, Quantity(Decimal("1"), "g"), "g", allow_full_asset=True)
        source.asset_id = None
        with self.assertRaises(StockConflict):
            debit_stock(source, Quantity(Decimal("1"), "mL"), "g")
        with self.assertRaises(StockConflict):
            debit_stock(source, Quantity(Decimal("2"), "g"), "g")
        change = debit_stock(source, Quantity(Decimal("1"), "g"), "g")
        self.assertTrue(change.full)
        source.quantity = Decimal("0.9")
        with self.assertRaises(StockConflict):
            change.apply(source)
        source.quantity = Decimal("1")
        change.apply(source)
        self.assertEqual(source.quantity, Decimal("0.000000"))
        counted = self.row(1, asset_id=ID)
        self.assertTrue(debit_stock(counted, requested_quantity(1), "count", allow_full_asset=True).full)
        with self.assertRaises(StockConflict):
            debit_stock(counted, requested_quantity(1), "count")
        self.assertIs(type(placement_snapshot(counted, "count")["quantity"]), int)

    def test_scoped_basis_is_authoritative(self):
        session = Mock()
        session.info = {"boxtrack_group_id": ID}
        session.in_transaction.return_value = True
        session.scalar.return_value = "g"
        self.assertEqual(catalogue_basis(session, ID, ITEM), "g")
        session.scalar.return_value = None
        with self.assertRaises(InventoryNotFound):
            catalogue_basis(session, ID, ITEM)
        session.info = {"boxtrack_group_id": PID}
        with self.assertRaises(RuntimeError):
            catalogue_basis(session, ID, ITEM)

    def test_internal_fractional_consume_uses_same_receipt_and_version_path(self):
        source = self.row(Decimal("1000.000000"), unit="mL")
        service = StockTransferService(Mock(), check_access=lambda *_: True,
                                       check_permission=lambda *_: True, canonical_quantities=True)
        session = Mock()
        session.info = {"boxtrack_group_id": ID}
        session.in_transaction.return_value = True
        session.scalar.side_effect = [source, "mL"]
        path = "services.boxtrack_application.stock_transfers"
        with patch(path + ".inventory_session") as scoped, patch(path + ".create_once") as receipt, \
                patch(path + ".append_activity") as activity:
            scoped.return_value.__enter__.return_value = session
            receipt.side_effect = lambda _session, **kwargs: kwargs["create"]()
            result = service.consume_placement(PID, {"quantity": {"amount": "125.125000", "unit": "mL"}},
                                               **SCOPE, expected_version=3, idempotency_key="same")
        self.assertEqual(source.quantity, Decimal("874.875000"))
        self.assertEqual(result["quantity"], {"amount": "874.875000", "unit": "mL"})
        self.assertEqual(result["version"], 4)
        self.assertEqual(receipt.call_args.kwargs["operation"], "consumePlacement")
        self.assertEqual(receipt.call_args.kwargs["payload"]["quantity"],
                         {"amount": "125.125000", "unit": "mL"})
        self.assertEqual(activity.call_args.kwargs["details"]["beforeQuantity"],
                         {"amount": "1000.000000", "unit": "mL"})
        self.assertEqual(activity.call_args.kwargs["details"]["remainingQuantity"], result["quantity"])
        session.flush.assert_called_once()

    def test_legacy_wire_still_rejects_measured_before_session(self):
        service = StockTransferService(Mock(), check_access=lambda *_: True, check_permission=lambda *_: True)
        with patch("services.boxtrack_application.stock_transfers.inventory_session") as scoped:
            with self.assertRaises(ValueError):
                service.consume_placement(PID, {"quantity": {"amount": "1.000000", "unit": "g"}},
                                          **SCOPE, expected_version=3, idempotency_key="x")
            scoped.assert_not_called()
