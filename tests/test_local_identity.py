"""Fail-closed mode and credential input checks, no DB required."""
import unittest
from unittest.mock import Mock, patch
from sqlalchemy.engine import make_url

from services.boxtrack_local_auth.database import make_local_auth_engine, require_local_auth_engine
from services.boxtrack_local_auth.identity import normalize_username, validate_password

MODE = {"BOXTRACK_DEPLOYMENT": "home-assistant",
        "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "true",
        "BOXTRACK_LOCAL_AUTH_ENABLED": "true"}


class LocalIdentityBoundaryTests(unittest.TestCase):
    def test_only_explicit_modern_ha_mode(self):
        url = "mariadb+pymysql://local:fixture@localhost/boxtrack_local_auth"
        for mode in ({}, {**MODE, "BOXTRACK_DEPLOYMENT": "cloud"},
                     {**MODE, "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "false"},
                     {**MODE, "BOXTRACK_LOCAL_AUTH_ENABLED": "false"}):
            with patch("services.boxtrack_local_auth.database.create_engine") as create:
                with self.assertRaises(RuntimeError):
                    make_local_auth_engine(url, environ=mode)
                create.assert_not_called()

    def test_separate_mariadb_database_only(self):
        for url in ("mariadb+pymysql://local:fixture@localhost/box_inventory",
                    "mariadb+pymysql://local:fixture@localhost/boxtrack_inventory",
                    "postgresql+psycopg://local:fixture@localhost/boxtrack_local_auth",
                    "sqlite:///:memory:"):
            with patch("services.boxtrack_local_auth.database.create_engine") as create:
                with self.assertRaises(ValueError):
                    make_local_auth_engine(url, environ=MODE)
                create.assert_not_called()
                with self.assertRaises(ValueError):
                    require_local_auth_engine(Mock(url=make_url(url)), environ=MODE)

    def test_username_and_password_validation(self):
        self.assertEqual(normalize_username("Owner.Name"), "owner.name")
        for value in ("", "a/b", "Sue Smith", "é", "x" * 65, None):
            with self.assertRaises(ValueError):
                normalize_username(value)
        password = "  a long passphrase  "
        self.assertEqual(validate_password(password), password)
        for value in ("short", "x" * 129, "x" * 20 + "\x00", None):
            with self.assertRaises(ValueError):
                validate_password(value)
