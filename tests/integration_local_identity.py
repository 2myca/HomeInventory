"""Disposable real MariaDB tests for local-only identity. Never target HA data."""
import os
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from services.boxtrack_application.inventory_creates import InventoryCreateService
from services.boxtrack_application.inventory_reads import InventoryReadService, InventoryNotFound, InventoryAccessUnavailable
from services.boxtrack_local_auth.database import make_local_auth_engine
from services.boxtrack_local_auth.identity import AlreadyProvisioned, InvalidCredentials, LocalIdentityStore, bootstrap_owner
from services.boxtrack_local_auth.models import LocalOwner
from services.boxtrack_local_auth.provision import upgrade_local_auth

MODE = {"BOXTRACK_DEPLOYMENT": "home-assistant",
        "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "true",
        "BOXTRACK_LOCAL_AUTH_ENABLED": "true"}
GROUP = UUID("018f0000-0000-7000-8000-000000000001")
OTHER = UUID("018f0000-0000-7000-8000-000000000002")
PASSWORD = "Fixture only passphrase"


@unittest.skipUnless(os.getenv("BOXTRACK_LOCAL_AUTH_CI") == "1", "disposable MariaDB only")
class LocalIdentityIntegrationTests(unittest.TestCase):
    def test_provision_verify_recheck_disable_and_outage(self):
        url = "mariadb+pymysql://boxtrack_local:ci-auth-only@127.0.0.1:55435/boxtrack_local_auth?charset=utf8mb4"
        engine = make_local_auth_engine(url, environ=MODE)
        self.addCleanup(engine.dispose)
        upgrade_local_auth(engine, environ=MODE)
        upgrade_local_auth(engine, environ=MODE)
        store = LocalIdentityStore(engine, environ=MODE)
        with self.assertRaises(InvalidCredentials):
            store.verify_credentials("owner", PASSWORD)
        self.assertFalse(store.check_access(OTHER, GROUP))
        owner = bootstrap_owner(engine, group_id=GROUP, username="Owner", password=PASSWORD, environ=MODE)
        self.assertEqual(owner.account_id.version, 7)
        self.assertEqual(owner.group_id, GROUP)
        with self.assertRaises(AlreadyProvisioned):
            bootstrap_owner(engine, group_id=OTHER, username="replacement", password=PASSWORD, environ=MODE)
        with Session(engine) as session:
            row = session.scalar(select(LocalOwner))
            self.assertNotIn(PASSWORD, row.password_hash)
            self.assertTrue(row.password_hash.startswith("scrypt:"))
        # Reconstruct adapter to demonstrate persistence, not a process-local identity.
        store = LocalIdentityStore(engine, environ=MODE)
        self.assertEqual(store.verify_credentials("OWNER", PASSWORD), owner)
        for username, password in (("nobody", PASSWORD), ("owner", "A different passphrase")):
            with self.assertRaisesRegex(InvalidCredentials, "^Invalid username or password$"):
                store.verify_credentials(username, password)
        self.assertTrue(store.check_access(owner.account_id, GROUP))
        self.assertFalse(store.check_access(owner.account_id, OTHER))
        self.assertFalse(store.check_access(OTHER, GROUP))
        self.assertTrue(store.check_permission(owner.account_id, GROUP, "boxtrack.inventory.add"))
        self.assertTrue(store.check_permission(owner.account_id, GROUP, "boxtrack.inventory.update"))
        self.assertFalse(store.check_permission(owner.account_id, GROUP, "boxtrack.inventory.delete"))
        read = InventoryReadService(Mock(), check_access=store.check_access)
        create = InventoryCreateService(Mock(), check_access=store.check_access, check_permission=store.check_permission)
        with patch("services.boxtrack_application.inventory_reads.inventory_session") as transaction:
            with self.assertRaises(InventoryNotFound):
                read.locations(account_id=owner.account_id, group_id=OTHER)
            transaction.assert_not_called()
        with Session(engine) as session, session.begin():
            session.get(LocalOwner, 1).enabled = False
        with self.assertRaises(InvalidCredentials):
            store.verify_credentials("owner", PASSWORD)
        with patch("services.boxtrack_application.inventory_creates.inventory_session") as transaction:
            with self.assertRaises(InventoryNotFound):
                create.create_location({"name": "Denied"}, account_id=owner.account_id, group_id=GROUP)
            transaction.assert_not_called()
        with patch("services.boxtrack_local_auth.identity.Session",
                   side_effect=OperationalError("SELECT", {}, Exception("fixture failure"))):
            with self.assertRaises(InventoryAccessUnavailable):
                store.check_access(owner.account_id, GROUP)
            with self.assertRaises(InventoryAccessUnavailable):
                store.verify_credentials("owner", PASSWORD)
