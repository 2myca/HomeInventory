"""Relocation validates permission, destination and version before database access."""
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.inventory_reads import InventoryNotFound, InventoryAccessUnavailable
from services.boxtrack_application.inventory_updates import InventoryUpdateService, InventoryPreconditionRequired
from services.boxtrack_application.write_validation import InventoryWriteForbidden

ID = UUID("018f0000-0000-7000-8000-000000000001")
SESSION = "services.boxtrack_application.inventory_updates.inventory_session"


class RelocationBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.access = Mock(return_value=True)
        self.permission = Mock(return_value=True)
        self.service = InventoryUpdateService(Mock(), check_access=self.access,
                                              check_permission=self.permission)
        self.scope = {"account_id": ID, "group_id": ID}

    def test_denial_and_outage_precede_database(self):
        with patch(SESSION) as session:
            self.access.return_value = False
            with self.assertRaises(InventoryNotFound):
                self.service.relocate_container(ID, {"locationId": str(ID)}, **self.scope,
                                                expected_version=1, idempotency_key="move")
            self.permission.assert_not_called()
            self.access.return_value = True
            self.permission.return_value = False
            with self.assertRaises(InventoryWriteForbidden):
                self.service.relocate_container(ID, {"locationId": str(ID)}, **self.scope,
                                                expected_version=1, idempotency_key="move")
            self.permission.assert_called_once_with(ID, ID, "boxtrack.inventory.update")
            self.permission.side_effect = InventoryAccessUnavailable("offline")
            with self.assertRaises(InventoryAccessUnavailable):
                self.service.relocate_container(ID, {"locationId": str(ID)}, **self.scope,
                                                expected_version=1)
            session.assert_not_called()

    def test_closed_body_and_required_version(self):
        with patch(SESSION) as session:
            for payload in ({}, {"locationId": None}, {"locationId": 1}, {"locationId": str(UUID(int=0))},
                            {"locationId": str(ID), "number": 2},
                            {"locationId": str(ID), "moveStatus": "moved"},
                            {"locationId": str(ID), "groupId": str(ID)}):
                with self.assertRaises(ValueError):
                    self.service.relocate_container(ID, payload, **self.scope, expected_version=1)
            with self.assertRaises(InventoryPreconditionRequired):
                self.service.relocate_container(ID, {"locationId": str(ID)}, **self.scope)
            with self.assertRaises(ValueError):
                self.service.relocate_container(ID, {"locationId": str(ID)}, **self.scope, expected_version=True)
            with self.assertRaises(ValueError):
                self.service.relocate_container(ID, {"locationId": str(ID)}, **self.scope,
                                                expected_version=1, idempotency_key=" ")
            session.assert_not_called()
