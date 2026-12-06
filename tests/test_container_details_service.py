"""Descriptive edits share the existing fail-closed write boundaries."""
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.inventory_creates import InventoryCreateService
from services.boxtrack_application.inventory_updates import InventoryUpdateService, InventoryPreconditionRequired
from services.boxtrack_application.write_validation import InventoryWriteForbidden

ID = UUID("018f0000-0000-7000-8000-000000000001")


class ContainerDetailsTests(unittest.TestCase):
    def test_closed_body_permission_and_version(self):
        permission = Mock(return_value=True)
        service = InventoryUpdateService(Mock(), check_access=lambda *_: True, check_permission=permission)
        scope = {"account_id": ID, "group_id": ID}
        with patch("services.boxtrack_application.inventory_updates.inventory_session") as session:
            for body in ({}, {"number": 8}, {"locationId": str(ID)}, {"size": "giant"},
                         {"contentsStatus": "empty"}, {"qrStatus": "yes"}, {"lidColor": " "},
                         {"storedFor": {"accountId": str(ID)}}):
                with self.assertRaises(ValueError):
                    service.update_container_details(ID, body, **scope, expected_version=1)
            with self.assertRaises(InventoryPreconditionRequired):
                service.update_container_details(ID, {"size": "medium"}, **scope)
            permission.return_value = False
            with self.assertRaises(InventoryWriteForbidden):
                service.update_container_details(ID, {"size": "medium"}, **scope, expected_version=1)
            session.assert_not_called()

    def test_invalid_create_metadata_never_opens_session(self):
        service = InventoryCreateService(Mock(), check_access=lambda *_: True, check_permission=lambda *_: True)
        with patch("services.boxtrack_application.inventory_creates.inventory_session") as session:
            for body in ({"size": "giant"}, {"qrStatus": True}, {"contentsStatus": []},
                         {"storedFor": " "}, {"bodyColor": "x" * 101}):
                with self.assertRaises(ValueError):
                    service.create_container(body, account_id=ID, group_id=ID)
            session.assert_not_called()
