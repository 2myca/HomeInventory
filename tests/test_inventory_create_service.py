"""Fail-closed creation validation without a database or platform client."""
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.inventory_creates import InventoryCreateService, InventoryWriteForbidden
from services.boxtrack_application.inventory_reads import InventoryNotFound, InventoryAccessUnavailable

ACCOUNT = UUID("018f0000-0000-7000-8000-000000000001")
GROUP = UUID("018f0000-0000-7000-8000-000000000002")
SESSION = "services.boxtrack_application.inventory_creates.inventory_session"


class CreationBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.access = Mock(return_value=True)
        self.permission = Mock(return_value=True)
        self.service = InventoryCreateService(Mock(), check_access=self.access,
                                              check_permission=self.permission)
        self.scope = {"account_id": ACCOUNT, "group_id": GROUP}

    def test_denial_and_outage_do_not_open_database(self):
        for method in (self.service.create_location, self.service.create_catalogue_item, self.service.create_container):
            with patch(SESSION) as session:
                self.access.return_value = False
                self.permission.reset_mock()
                with self.assertRaises(InventoryNotFound):
                    method({"name": "Box"}, **self.scope, idempotency_key="retry")
                self.permission.assert_not_called()
                self.access.return_value = True
                self.permission.return_value = 1  # not literal True
                with self.assertRaises(InventoryWriteForbidden):
                    method({"name": "Box"}, **self.scope)
                self.permission.assert_called_once_with(ACCOUNT, GROUP, "boxtrack.inventory.add")
                self.permission.side_effect = InventoryAccessUnavailable("offline")
                with self.assertRaises(InventoryAccessUnavailable):
                    method({"name": "Box"}, **self.scope)
                self.permission.side_effect = None
                self.permission.return_value = True
                session.assert_not_called()

    def test_closed_bodies_and_invalid_fields(self):
        for method, payloads in (
            (self.service.create_container, ({"number": 1}, {"id": str(GROUP)}, {"groupId": str(GROUP)},
                                             {"moveStatus": "packed"}, {"label": " "},
                                             {"description": "x" * 2001}, {"locationId": 3})),
            (self.service.create_location, ({}, {"name": " "}, {"name": "x", "parentId": 3},
                                           {"name": "x", "parentId": str(UUID(int=0))},
                                           {"name": "x", "groupId": str(GROUP)})),
            (self.service.create_catalogue_item, ({"name": "x", "upc": 123},
                                                 {"name": "x", "category": " "},
                                                 {"name": "x", "id": str(GROUP)},
                                                 {"name": "x", "quantity": 1},
                                                 {"name": "x" * 201})),
        ):
            for payload in payloads:
                with self.subTest(payload=payload), patch(SESSION) as session:
                    with self.assertRaises(ValueError):
                        method(payload, **self.scope)
                    session.assert_not_called()
        for key in ("", " ", "x" * 65, "x\ny"):
            with patch(SESSION) as session:
                with self.assertRaises(ValueError):
                    self.service.create_location({"name": "Room"}, **self.scope, idempotency_key=key)
                session.assert_not_called()

    def test_no_default_permission_adapter(self):
        with self.assertRaises(TypeError):
            InventoryCreateService(Mock(), check_access=self.access, check_permission=None)
