"""Validation, fail-closed permissions and preconditions before touching stock."""
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.inventory_reads import InventoryNotFound, InventoryAccessUnavailable
from services.boxtrack_application.inventory_updates import InventoryPreconditionRequired
from services.boxtrack_application.stock_transfers import StockTransferService
from services.boxtrack_application.write_validation import InventoryWriteForbidden

ID = UUID("018f0000-0000-7000-8000-000000000001")
SESSION = "services.boxtrack_application.stock_transfers.inventory_session"


class StockBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.access = Mock(return_value=True)
        self.permission = Mock(return_value=True)
        self.service = StockTransferService(Mock(), check_access=self.access,
                                           check_permission=self.permission)
        self.scope = {"account_id": ID, "group_id": ID}

    def test_denied_and_unavailable_access(self):
        for operation, permission in (
            (lambda: self.service.create_packed_placement(ID,
                {"itemId": str(ID), "quantity": 1}, **self.scope), "boxtrack.inventory.add"),
            (lambda: self.service.transfer_placement(ID,
                {"locationId": str(ID), "quantity": 1}, **self.scope, expected_version=1),
             "boxtrack.inventory.update"),
        ):
            with patch(SESSION) as session:
                self.permission.reset_mock()
                self.access.return_value = False
                with self.assertRaises(InventoryNotFound):
                    operation()
                self.permission.assert_not_called()
                self.access.return_value = True
                self.permission.return_value = 1
                with self.assertRaises(InventoryWriteForbidden):
                    operation()
                self.permission.assert_called_once_with(ID, ID, permission)
                self.permission.side_effect = InventoryAccessUnavailable("offline")
                with self.assertRaises(InventoryAccessUnavailable):
                    operation()
                self.permission.side_effect = None
                self.permission.return_value = True
                session.assert_not_called()

    def test_consumption_requires_version_receipt_and_positive_whole_quantity(self):
        with patch(SESSION) as session:
            for payload in ({"quantity": 0}, {"quantity": True}, {"quantity": -1},
                            {"quantity": 1.5}, {"quantity": 2**31}, {"quantity": 1, "purpose": "sale"}):
                with self.assertRaises(ValueError):
                    self.service.consume_placement(ID, payload, **self.scope, expected_version=1,
                                                   idempotency_key="consume")
            with self.assertRaises(InventoryPreconditionRequired):
                self.service.consume_placement(ID, {"quantity": 1}, **self.scope, idempotency_key="consume")
            with self.assertRaises(ValueError):
                self.service.consume_placement(ID, {"quantity": 1}, **self.scope, expected_version=1)
            self.permission.return_value = False
            with self.assertRaises(InventoryWriteForbidden):
                self.service.consume_placement(ID, {"quantity": 1}, **self.scope, expected_version=1,
                                               idempotency_key="consume")
            session.assert_not_called()

    def test_invalid_counts_destinations_and_fields(self):
        with patch(SESSION) as session:
            for quantity in (0, -1, True, 1.5, "1", 2**31):
                with self.assertRaises(ValueError):
                    self.service.create_packed_placement(ID, {"itemId": str(ID), "quantity": quantity},
                                                         **self.scope)
                with self.assertRaises(ValueError):
                    self.service.transfer_placement(ID, {"locationId": str(ID), "quantity": quantity},
                                                    **self.scope, expected_version=1)
            for payload in ({"quantity": 1}, {"quantity": 1, "locationId": None},
                            {"quantity": 1, "locationId": str(ID), "containerId": str(ID)},
                            {"quantity": 1, "locationId": str(ID), "itemId": str(ID)},
                            {"quantity": 1, "locationId": str(ID), "groupId": str(ID)}):
                with self.assertRaises(ValueError):
                    self.service.transfer_placement(ID, payload, **self.scope, expected_version=1)
            with self.assertRaises(InventoryPreconditionRequired):
                self.service.transfer_placement(ID, {"locationId": str(ID), "quantity": 1}, **self.scope)
            with self.assertRaises(ValueError):
                self.service.create_packed_placement(ID, {"itemId": str(ID), "quantity": 1,
                                                         "groupId": str(ID)}, **self.scope)
            session.assert_not_called()
