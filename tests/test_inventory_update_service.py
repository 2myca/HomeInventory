"""Validate update permissions and preconditions before a database transaction."""
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.inventory_reads import InventoryNotFound, InventoryAccessUnavailable
from services.boxtrack_application.inventory_updates import InventoryUpdateService, InventoryPreconditionRequired
from services.boxtrack_application.write_validation import InventoryWriteForbidden

ID = UUID("018f0000-0000-7000-8000-000000000001")
SESSION = "services.boxtrack_application.inventory_updates.inventory_session"


class UpdateBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.access = Mock(return_value=True)
        self.permission = Mock(return_value=True)
        self.service = InventoryUpdateService(Mock(), check_access=self.access,
                                              check_permission=self.permission)
        self.scope = {"account_id": ID, "group_id": ID}

    def test_both_operations_deny_before_transaction(self):
        for method in (self.service.update_location, self.service.update_catalogue_item):
            with patch(SESSION) as session:
                self.access.return_value = False
                self.permission.reset_mock()
                with self.assertRaises(InventoryNotFound):
                    method(ID, {"name": "New"}, **self.scope, expected_version=1)
                self.permission.assert_not_called()
                self.access.return_value = True
                self.permission.return_value = 1
                with self.assertRaises(InventoryWriteForbidden):
                    method(ID, {"name": "New"}, **self.scope, expected_version=1)
                self.permission.assert_called_once_with(ID, ID, "boxtrack.inventory.update")
                self.permission.side_effect = InventoryAccessUnavailable("offline")
                with self.assertRaises(InventoryAccessUnavailable):
                    method(ID, {"name": "New"}, **self.scope, expected_version=1)
                self.permission.side_effect = None
                self.permission.return_value = True
                session.assert_not_called()

    def test_invalid_preconditions_and_payloads(self):
        for method, bodies in (
            (self.service.update_location, ({}, {"name": " "}, {"name": "x", "parentId": None})),
            (self.service.update_catalogue_item, ({}, {"name": None}, {"upc": 123},
                                                 {"quantity": 1}, {"version": 2})),
        ):
            with patch(SESSION) as session:
                with self.assertRaises(InventoryPreconditionRequired):
                    method(ID, {"name": "New"}, **self.scope)
                for version in (False, 0, -1, "1", 2**31):
                    with self.assertRaises(ValueError):
                        method(ID, {"name": "New"}, **self.scope, expected_version=version)
                for body in bodies:
                    with self.assertRaises(ValueError):
                        method(ID, body, **self.scope, expected_version=1)
                session.assert_not_called()
