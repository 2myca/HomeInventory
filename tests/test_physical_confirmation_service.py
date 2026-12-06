"""Physical confirmation must be explicitly authorized and version checked."""
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.inventory_reads import InventoryNotFound, InventoryAccessUnavailable
from services.boxtrack_application.inventory_updates import InventoryUpdateService, InventoryPreconditionRequired
from services.boxtrack_application.write_validation import InventoryWriteForbidden

ID = UUID("018f0000-0000-7000-8000-000000000001")


class ConfirmationBoundaryTests(unittest.TestCase):
    def test_validation_and_denial_precede_database(self):
        access = Mock(return_value=True)
        permission = Mock(return_value=True)
        service = InventoryUpdateService(Mock(), check_access=access, check_permission=permission)
        scope = {"account_id": ID, "group_id": ID}
        with patch("services.boxtrack_application.inventory_updates.inventory_session") as session:
            for body in ({}, {"locationId": None}, {"locationId": str(ID), "observedAt": "yesterday"},
                         {"locationId": str(ID), "actorId": str(ID)}, {"locationId": "not-uuid"}):
                with self.assertRaises(ValueError):
                    service.confirm_container_location(ID, body, **scope, expected_version=1)
            with self.assertRaises(InventoryPreconditionRequired):
                service.confirm_container_location(ID, {"locationId": str(ID)}, **scope)
            permission.return_value = False
            with self.assertRaises(InventoryWriteForbidden):
                service.confirm_container_location(ID, {"locationId": str(ID)}, **scope, expected_version=1)
            access.return_value = False
            with self.assertRaises(InventoryNotFound):
                service.confirm_container_location(ID, {"locationId": str(ID)}, **scope, expected_version=1)
            access.side_effect = InventoryAccessUnavailable("offline")
            with self.assertRaises(InventoryAccessUnavailable):
                service.confirm_container_location(ID, {"locationId": str(ID)}, **scope, expected_version=1)
            session.assert_not_called()
