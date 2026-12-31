"""Unit tests for the internal access boundary; no GroundCore fixture or live auth."""
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from services.boxtrack_application.inventory_reads import (
    InventoryAccessUnavailable, InventoryNotFound, InventoryReadService,
)

ACCOUNT = UUID("018f0000-0000-7000-8000-000000000101")
GROUP = UUID("018f0000-0000-7000-8000-000000000102")
BOX = UUID("018f0000-0000-7000-8000-000000000103")
SESSION = "services.boxtrack_application.inventory_reads.inventory_session"


class InventoryReadBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.check = Mock(return_value=False)
        self.service = InventoryReadService(Mock(), check_access=self.check)
        self.scope = {"account_id": ACCOUNT, "group_id": GROUP}

    def operations(self):
        return (
            lambda: self.service.locations(**self.scope),
            lambda: self.service.containers(**self.scope),
            lambda: self.service.catalogue_items(**self.scope),
            lambda: self.service.container(BOX, **self.scope),
            lambda: self.service.container_placements(BOX, **self.scope),
            lambda: self.service.search("item", **self.scope),
            lambda: self.service.activity(**self.scope),
            lambda: self.service.store_names(**self.scope),
            lambda: self.service.container_confirmation(BOX, **self.scope),
        )

    def test_every_operation_checks_access_before_database(self):
        for operation in self.operations():
            with self.subTest(operation=operation), patch(SESSION) as session:
                self.check.reset_mock()
                with self.assertRaisesRegex(InventoryNotFound, "^Inventory not found$"):
                    operation()
                self.check.assert_called_once_with(ACCOUNT, GROUP)
                session.assert_not_called()

    def test_only_explicit_true_allows_access(self):
        for value in (None, 1, "true", [], {}):
            self.check.return_value = value
            with self.subTest(value=value), patch(SESSION) as session:
                with self.assertRaises(InventoryNotFound):
                    self.service.locations(**self.scope)
                session.assert_not_called()

    def test_outage_and_unexpected_errors_never_open_database(self):
        for error in (InventoryAccessUnavailable("unavailable"), RuntimeError("unexpected")):
            self.check.side_effect = error
            with self.subTest(error=error), patch(SESSION) as session:
                with self.assertRaises(type(error)):
                    self.service.locations(**self.scope)
                session.assert_not_called()

    def test_invalid_account_or_group_is_rejected_before_check(self):
        for scope in ({"account_id": "unverified", "group_id": GROUP},
                      {"account_id": ACCOUNT, "group_id": UUID(int=0)}):
            with self.subTest(scope=scope), patch(SESSION) as session:
                self.check.reset_mock()
                with self.assertRaises(ValueError):
                    self.service.locations(**scope)
                self.check.assert_not_called()
                session.assert_not_called()

    def test_no_default_access_adapter(self):
        with self.assertRaises(TypeError):
            InventoryReadService(Mock(), check_access=None)
