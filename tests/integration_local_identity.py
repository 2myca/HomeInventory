"""Disposable real MariaDB tests for local-only identity. Never target HA data."""
import os
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from uuid6 import uuid7
from werkzeug.security import generate_password_hash

from services.boxtrack_application.inventory_creates import InventoryCreateService
from services.boxtrack_application.inventory_reads import InventoryReadService, InventoryNotFound, InventoryAccessUnavailable
from services.boxtrack_local_auth.database import make_local_auth_engine
from services.boxtrack_local_auth.identity import AlreadyProvisioned, InvalidCredentials, LocalIdentityStore, bootstrap_owner
from services.boxtrack_local_auth.administration import OwnerNotFound, owner_status, reset_owner_password
from services.boxtrack_local_auth.models import LocalOwner, LocalSession, LoginBudget
from services.boxtrack_local_auth.throttle import LoginThrottle, LoginRateLimited, MAX_ATTEMPTS, WINDOW_SECONDS
from services.boxtrack_local_auth.http import create_local_auth_app, COOKIE, PREFIX
from services.boxtrack_local_auth.sessions import (LocalSessionStore, InvalidSession, SessionLimitReached,
    manage_owner_sessions, IDLE_SECONDS, ABSOLUTE_SECONDS, MAX_ACTIVE_SESSIONS)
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
        upgrade_local_auth(engine, environ=MODE, revision="0001_local_owner")
        # A populated pre-session schema upgrades without rotating identity.
        legacy_account = uuid7()
        with engine.begin() as conn:
            conn.execute(LocalOwner.__table__.insert().inline().values(
                singleton=1, account_id=legacy_account, group_id=GROUP, username="legacy",
                password_hash=generate_password_hash(PASSWORD), enabled=True))
        upgrade_local_auth(engine, environ=MODE)
        upgrade_local_auth(engine, environ=MODE)
        with Session(engine) as session, session.begin():
            legacy = session.get(LocalOwner, 1)
            self.assertEqual((legacy.account_id, legacy.auth_epoch), (legacy_account, 1))
            session.delete(legacy)  # disposable fixture only; test no default owner below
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
        self.assertTrue(store.check_permission(owner.account_id, GROUP, "boxtrack.householdSettings.manage"))
        self.assertFalse(store.check_permission(OTHER, GROUP, "boxtrack.householdSettings.manage"))
        self.assertFalse(store.check_permission(owner.account_id, OTHER, "boxtrack.householdSettings.manage"))
        self.assertFalse(store.check_permission(owner.account_id, GROUP, "boxtrack.inventory.delete"))
        read = InventoryReadService(Mock(), check_access=store.check_access)
        create = InventoryCreateService(Mock(), check_access=store.check_access, check_permission=store.check_permission)
        with patch("services.boxtrack_application.inventory_reads.inventory_session") as transaction:
            with self.assertRaises(InventoryNotFound):
                read.locations(account_id=owner.account_id, group_id=OTHER)
            transaction.assert_not_called()
        self.exercise_sessions(engine, owner)
        self.exercise_http(engine, owner)
        self.exercise_recovery(engine, owner)
        manage_owner_sessions(engine, enabled=False, environ=MODE)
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


    def exercise_sessions(self, engine, owner):
        store = LocalSessionStore(engine, environ=MODE)
        clock = "services.boxtrack_local_auth.sessions.time"
        with patch(clock, return_value=100000):
            first = store.sign_in("owner", PASSWORD)
            second = store.sign_in("owner", PASSWORD)
            self.assertNotEqual(first.token, second.token)
            self.assertNotIn(first.token, repr(first))
            self.assertEqual(len(first.token), 43)
            self.assertEqual(first.session.principal, owner)
            self.assertEqual(first.session.idle_expires_at, 100000 + IDLE_SECONDS)
            self.assertEqual(first.session.absolute_expires_at, 100000 + ABSOLUTE_SECONDS)
            with Session(engine) as session:
                stored = session.get(LocalSession, first.session.session_id)
                self.assertEqual(stored.token_digest, sha256(first.token.encode("ascii")).hexdigest())
                self.assertNotEqual(stored.token_digest, first.token)
            rebuilt = LocalSessionStore(engine, environ=MODE)
            self.assertEqual(rebuilt.authenticate(first.token), first.session)
            self.assertEqual(rebuilt.authenticate(second.token), second.session)
            with self.assertRaises(InvalidSession):
                rebuilt.authenticate("a" * 43)
        with patch(clock, return_value=100000 + IDLE_SECONDS - 1):
            touched = store.authenticate(first.token)
            self.assertEqual(touched.idle_expires_at, 100000 + 2 * IDLE_SECONDS - 1)
        with patch(clock, return_value=100000 + IDLE_SECONDS):
            with self.assertRaises(InvalidSession):
                store.authenticate(second.token)
        # Sliding idle expiration cannot exceed the absolute deadline.
        for day in range(2, 8):
            with patch(clock, return_value=100000 + day * (IDLE_SECONDS - 2)):
                touched = store.authenticate(first.token)
        self.assertEqual(touched.idle_expires_at, 100000 + ABSOLUTE_SECONDS)
        with patch(clock, return_value=100000 + ABSOLUTE_SECONDS):
            with self.assertRaises(InvalidSession):
                store.authenticate(first.token)
            active = store.sign_in("owner", PASSWORD)
            other = store.sign_in("owner", PASSWORD)
            with Session(engine) as session:
                self.assertEqual(session.scalar(select(func.count()).select_from(LocalSession)), 2)
            store.sign_out(active.token)
            store.sign_out(active.token)
            store.sign_out("invalid")
            with self.assertRaises(InvalidSession):
                store.authenticate(active.token)
            self.assertEqual(store.authenticate(other.token).principal, owner)
            with self.assertRaises(InvalidSession):
                store.sign_out_all(active.token)
            self.assertEqual(store.authenticate(other.token).principal, owner)
            third = store.sign_in("owner", PASSWORD)
            store.sign_out_all(other.token)
            for token in (other.token, third.token):
                with self.assertRaises(InvalidSession):
                    store.authenticate(token)
            new = store.sign_in("owner", PASSWORD)
            manage_owner_sessions(engine, enabled=False, environ=MODE)
            with self.assertRaises(InvalidSession):
                store.authenticate(new.token)
            with self.assertRaises(InvalidCredentials):
                store.sign_in("owner", PASSWORD)
            manage_owner_sessions(engine, enabled=True, environ=MODE)
            with self.assertRaises(InvalidSession):
                store.authenticate(new.token)
            new = store.sign_in("owner", PASSWORD)
            self.assertEqual(new.session.principal, owner)
            # Simulate a verified credential snapshot losing a revocation race.
            original_snapshot = store._identity._verify_snapshot
            def race(*args):
                result = original_snapshot(*args)
                manage_owner_sessions(engine, environ=MODE)
                return result
            with patch.object(store._identity, "_verify_snapshot", side_effect=race):
                with self.assertRaises(InvalidCredentials):
                    store.sign_in("owner", PASSWORD)
            with self.assertRaises(InvalidSession):
                store.authenticate(new.token)
            # A real pair of concurrent session issuances at the last slot.
            # Seed bounded sessions without repeatedly running expensive KDFs.
            with Session(engine) as session, session.begin():
                epoch = session.get(LocalOwner, 1).auth_epoch
                now = 100000 + ABSOLUTE_SECONDS
                for i in range(MAX_ACTIVE_SESSIONS - 1):
                    session.add(LocalSession(id=uuid7(), account_id=owner.account_id,
                        token_digest=sha256(f"fixture-{i}".encode()).hexdigest(), auth_epoch=epoch,
                        issued_at=now, last_seen_at=now, idle_expires_at=now + IDLE_SECONDS,
                        absolute_expires_at=now + ABSOLUTE_SECONDS))
            barrier = Barrier(2, timeout=15)
            def sign_in(_):
                barrier.wait()
                try:
                    return store.sign_in("owner", PASSWORD)
                except SessionLimitReached:
                    return "limit"
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(sign_in, range(2)))
            self.assertEqual(results.count("limit"), 1)
            winner = next(result for result in results if result != "limit")
            self.assertEqual(store.authenticate(winner.token).principal, owner)
            with Session(engine) as session:
                self.assertEqual(session.scalar(select(func.count()).select_from(LocalSession)),
                                 MAX_ACTIVE_SESSIONS)
            with patch("services.boxtrack_local_auth.sessions.Session",
                       side_effect=OperationalError("SELECT", {}, Exception("fixture failure"))):
                with self.assertRaises(InventoryAccessUnavailable):
                    store.authenticate(winner.token)
                with self.assertRaises(InventoryAccessUnavailable):
                    store.sign_out(winner.token)
            manage_owner_sessions(engine, environ=MODE)
            self.assertEqual(store.sign_in("owner", PASSWORD).session.principal, owner)


    def exercise_http(self, engine, owner):
        origin = "https://boxtrack.example.test"
        clock = "services.boxtrack_local_auth.throttle.time"
        throttle = LoginThrottle(engine, environ=MODE)
        # Exercise shared limit across independently constructed adapters.
        with patch(clock, return_value=2000000):
            barrier = Barrier(MAX_ATTEMPTS + 2, timeout=15)
            def reserve(_):
                barrier.wait()
                try:
                    LoginThrottle(engine, environ=MODE).reserve()
                    return "allowed"
                except LoginRateLimited as error:
                    self.assertEqual(error.retry_after, WINDOW_SECONDS)
                    return "limited"
            with ThreadPoolExecutor(max_workers=MAX_ATTEMPTS + 2) as pool:
                outcomes = list(pool.map(reserve, range(MAX_ATTEMPTS + 2)))
            self.assertEqual(outcomes.count("allowed"), MAX_ATTEMPTS)
            self.assertEqual(outcomes.count("limited"), 2)
            with self.assertRaises(LoginRateLimited):
                throttle.reserve()
        with patch(clock, return_value=2000000 + WINDOW_SECONDS - 1):
            with self.assertRaises(LoginRateLimited) as limited:
                throttle.reserve()
            self.assertEqual(limited.exception.retry_after, 1)
        with patch(clock, return_value=1999999):
            with self.assertRaises(InventoryAccessUnavailable):
                throttle.reserve()

        app = create_local_auth_app(engine, origin=origin, environ=MODE)
        client = app.test_client()
        headers = {"Origin": origin, "X-CSRF": "1"}
        credentials = {"username": "owner", "password": PASSWORD}
        login = PREFIX + "/login"
        status = PREFIX + "/session"
        def post(path, body, request_headers=headers, browser=client, base=origin):
            return browser.post(path, json=body, headers=request_headers, base_url=base)

        with patch(clock, return_value=2000000 + WINDOW_SECONDS):
            # These never reach the expensive password verifier.
            with patch("services.boxtrack_local_auth.sessions.LocalSessionStore.sign_in") as kdf:
                for bad in ({}, {"Origin": origin}, {"X-CSRF": "1"},
                            {"Origin": "https://evil.example.test", "X-CSRF": "1"},
                            {"Origin": "null", "X-CSRF": "1"}):
                    self.assertEqual(post(login, credentials, bad).status_code, 403)
                self.assertEqual(post(login, credentials, base="http://boxtrack.example.test").status_code, 403)
                self.assertEqual(post(login, credentials, base="https://evil.example.test").status_code, 403)
                self.assertEqual(post(login, credentials, {**headers, "Origin": origin},
                                      base="http://boxtrack.example.test").status_code, 403)
                self.assertEqual(post(login, {**credentials, "accountId": str(OTHER)}).status_code, 400)
                self.assertEqual(client.options(login, base_url=origin).status_code, 405)
                self.assertEqual(client.head(status, base_url=origin).status_code, 405)
                self.assertEqual(post(login, {"username": "x" * 5000, "password": PASSWORD}).status_code, 413)
                kdf.assert_not_called()
            self.assertEqual(client.get(status, base_url=origin).status_code, 401)
            failed = post(login, {"username": "nobody", "password": PASSWORD})
            self.assertEqual(failed.status_code, 401)
            self.assertNotIn(PASSWORD, failed.get_data(as_text=True))
            response = post(login, credentials)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json["accountId"], str(owner.account_id))
            self.assertEqual(response.json["groupId"], str(GROUP))
            cookie = response.headers["Set-Cookie"]
            for flag in ("Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
                self.assertIn(flag, cookie)
            self.assertNotIn("Domain=", cookie)
            value = client.get_cookie(COOKIE, domain="boxtrack.example.test").value
            self.assertNotIn(value, response.get_data(as_text=True))
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)
            self.assertEqual(client.get(status, base_url=origin).status_code, 200)
            self.assertEqual(client.get(status, base_url=origin,
                headers={"Origin": "https://evil.example.test"}).status_code, 403)
            self.assertEqual(post(login, credentials).status_code, 409)
            other = app.test_client()
            self.assertEqual(post(login, credentials, browser=other).status_code, 200)
            self.assertEqual(post(login, credentials, browser=app.test_client()).status_code, 200)
            with patch("services.boxtrack_local_auth.sessions.LocalSessionStore.sign_in") as kdf:
                limited = post(login, credentials, browser=app.test_client())
                self.assertEqual(limited.status_code, 429)
                self.assertEqual(limited.headers["Retry-After"], str(WINDOW_SECONDS))
                kdf.assert_not_called()
            self.assertEqual(post(PREFIX + "/logout", {}, {}).status_code, 403)
            with patch("services.boxtrack_local_auth.sessions.LocalSessionStore.sign_out",
                       side_effect=InventoryAccessUnavailable("sensitive fixture")):
                failed = post(PREFIX + "/logout", {})
                self.assertEqual(failed.status_code, 503)
                self.assertNotIn("Set-Cookie", failed.headers)
                self.assertNotIn("sensitive fixture", failed.get_data(as_text=True))
            self.assertEqual(post(PREFIX + "/logout", {}).status_code, 204)
            self.assertEqual(client.get(status, base_url=origin).status_code, 401)
            self.assertEqual(other.get(status, base_url=origin).status_code, 200)
            replay = app.test_client()
            replay.set_cookie(COOKIE, value, domain="boxtrack.example.test")
            self.assertEqual(replay.get(status, base_url=origin).status_code, 401)
            self.assertEqual(post(PREFIX + "/logout-all", {}, browser=other).status_code, 204)
            self.assertEqual(other.get(status, base_url=origin).status_code, 401)
        with patch("services.boxtrack_local_auth.throttle.Session",
                   side_effect=OperationalError("SELECT", {}, Exception("fixture failure"))):
            with patch("services.boxtrack_local_auth.sessions.LocalSessionStore.sign_in") as kdf:
                self.assertEqual(post(login, credentials).status_code, 503)
                kdf.assert_not_called()


    def exercise_recovery(self, engine, owner):
        """Use the real credential store and previously established local account."""
        from services.boxtrack_local_auth.administration import _invalidate_all
        original = LocalIdentityStore(engine, environ=MODE)
        sessions = LocalSessionStore(engine, environ=MODE)
        replacement = "Replacement fixture passphrase"
        final_password = "Final recovery fixture passphrase"
        status = owner_status(engine, environ=MODE)
        self.assertEqual(status.principal, owner)
        self.assertTrue(status.enabled)
        first = sessions.sign_in("owner", PASSWORD)
        second = sessions.sign_in("owner", PASSWORD)
        with Session(engine) as session:
            row = session.get(LocalOwner, 1)
            epoch = row.auth_epoch
            original_hash = row.password_hash
            budget = session.get(LoginBudget, 1)
            prior_budget = (budget.window_started_at, budget.attempts)
        with self.assertRaises(OwnerNotFound):
            reset_owner_password(engine, account_id=OTHER, password=replacement, environ=MODE)
        with self.assertRaises(ValueError):
            reset_owner_password(engine, account_id=owner.account_id, password="short", environ=MODE)
        # Failure after session deletion/flush must roll back hash, epoch,
        # and every session, rather than leaving the account locked out.
        def fail_after_invalidation(session, row):
            _invalidate_all(session, row)
            raise RuntimeError("synthetic rollback")
        with patch("services.boxtrack_local_auth.administration._invalidate_all",
                   side_effect=fail_after_invalidation):
            with self.assertRaisesRegex(RuntimeError, "synthetic rollback"):
                reset_owner_password(engine, account_id=owner.account_id,
                                     password=replacement, environ=MODE)
        with Session(engine) as session:
            row = session.get(LocalOwner, 1)
            self.assertEqual((row.auth_epoch, row.password_hash), (epoch, original_hash))
        self.assertEqual(sessions.authenticate(first.token).principal, owner)
        self.assertEqual(sessions.authenticate(second.token).principal, owner)
        self.assertEqual(original.verify_credentials("owner", PASSWORD), owner)

        # Force the race at the exact boundary between KDF and issuance.
        verify = sessions._identity._verify_snapshot
        def reset_after_verify(*args):
            result = verify(*args)
            reset_owner_password(engine, account_id=owner.account_id,
                                 password=replacement, environ=MODE)
            return result
        with patch.object(sessions._identity, "_verify_snapshot", side_effect=reset_after_verify):
            with self.assertRaises(InvalidCredentials):
                sessions.sign_in("owner", PASSWORD)
        with Session(engine) as session:
            row = session.get(LocalOwner, 1)
            self.assertEqual(row.auth_epoch, epoch + 1)
            self.assertNotEqual(row.password_hash, original_hash)
            self.assertNotIn(replacement, row.password_hash)
            self.assertTrue(row.password_hash.startswith("scrypt:"))
            self.assertEqual(session.scalar(select(func.count()).select_from(LocalSession)), 0)
            budget = session.get(LoginBudget, 1)
            self.assertEqual((budget.window_started_at, budget.attempts), prior_budget)
        for credential in (first.token, second.token):
            with self.assertRaises(InvalidSession):
                sessions.authenticate(credential)
        with self.assertRaises(InvalidCredentials):
            original.verify_credentials("owner", PASSWORD)
        rebuilt = LocalSessionStore(engine, environ=MODE)
        fresh = rebuilt.sign_in("owner", replacement)
        self.assertEqual(fresh.session.principal, owner)
        self.assertEqual(owner_status(engine, environ=MODE), status)

        # A browser holding an old credential must get 401 after reset.
        origin = "https://boxtrack.example.test"
        app = create_local_auth_app(engine, origin=origin, environ=MODE)
        browser = app.test_client()
        browser.set_cookie(COOKIE, first.token, domain="boxtrack.example.test")
        self.assertEqual(browser.get(PREFIX + "/session", base_url=origin).status_code, 401)
        headers = {"Origin": origin, "X-CSRF": "1"}
        for route in ("/reset-password", "/owner-status"):
            response = browser.post(PREFIX + route, base_url=origin, headers=headers, json={})
            self.assertEqual(response.status_code, 404)

        manage_owner_sessions(engine, enabled=False, environ=MODE)
        disabled = reset_owner_password(engine, account_id=owner.account_id,
                                        password=final_password, environ=MODE)
        self.assertEqual(disabled.principal, owner)
        self.assertFalse(disabled.enabled)
        with self.assertRaises(InvalidCredentials):
            rebuilt.sign_in("owner", final_password)
        manage_owner_sessions(engine, enabled=True, environ=MODE)
        with self.assertRaises(InvalidSession):
            rebuilt.authenticate(fresh.token)
        with self.assertRaises(InvalidCredentials):
            rebuilt.sign_in("owner", replacement)
        self.assertEqual(rebuilt.sign_in("owner", final_password).session.principal, owner)
        with patch("services.boxtrack_local_auth.administration.Session",
                   side_effect=OperationalError("SELECT", {}, Exception("fixture failure"))):
            with self.assertRaises(InventoryAccessUnavailable):
                owner_status(engine, environ=MODE)
            with self.assertRaises(InventoryAccessUnavailable):
                reset_owner_password(engine, account_id=owner.account_id,
                                     password=final_password, environ=MODE)
