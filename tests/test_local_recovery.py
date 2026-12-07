"""Operator recovery guards and interactive CLI behavior."""
import io
import unittest
import warnings
from getpass import GetPassWarning
from unittest.mock import Mock, patch
from uuid import UUID

from sqlalchemy.engine import make_url

from services.boxtrack_local_auth.administration import owner_status, reset_owner_password
from services.boxtrack_local_auth.provision import PasswordInputError, _prompt_password, main

MODE = {"BOXTRACK_DEPLOYMENT": "home-assistant",
        "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "true",
        "BOXTRACK_LOCAL_AUTH_ENABLED": "true"}
ACCOUNT = UUID("018f0000-0000-7000-8000-000000000001")
PASSWORD = "Fixture only recovery password"
URL = "mariadb+pymysql://local:fixture@localhost/boxtrack_local_auth"


class RecoveryBoundaryTests(unittest.TestCase):
    def test_mode_and_target_before_hash_or_db(self):
        engine = Mock(url=make_url(URL))
        with patch("services.boxtrack_local_auth.administration.generate_password_hash") as kdf, \
                patch("services.boxtrack_local_auth.administration.Session") as session:
            for mode in ({}, {**MODE, "BOXTRACK_DEPLOYMENT": "cloud"}):
                with self.assertRaises(RuntimeError):
                    owner_status(engine, environ=mode)
                with self.assertRaises(RuntimeError):
                    reset_owner_password(engine, account_id=ACCOUNT, password=PASSWORD, environ=mode)
            with self.assertRaises(ValueError):
                reset_owner_password(engine, account_id=UUID(int=0), password=PASSWORD, environ=MODE)
            with self.assertRaises(ValueError):
                reset_owner_password(engine, account_id=ACCOUNT, password="short", environ=MODE)
            kdf.assert_not_called()
            session.assert_not_called()

    def test_interactive_input_and_no_echo_fallback(self):
        with patch("services.boxtrack_local_auth.provision.sys.stdin.isatty", return_value=False), \
                patch("services.boxtrack_local_auth.provision.getpass") as read:
            with self.assertRaises(RuntimeError):
                _prompt_password()
            read.assert_not_called()
        with patch("services.boxtrack_local_auth.provision.sys.stdin.isatty", return_value=True), \
                patch("services.boxtrack_local_auth.provision.getpass", side_effect=[PASSWORD, "different"]):
            with self.assertRaises(ValueError):
                _prompt_password()
        def cannot_hide(_prompt):
            warnings.warn("fixture no echo", GetPassWarning)
            return PASSWORD
        with patch("services.boxtrack_local_auth.provision.sys.stdin.isatty", return_value=True), \
                patch("services.boxtrack_local_auth.provision.getpass", side_effect=cannot_hide):
            with self.assertRaises(GetPassWarning):
                _prompt_password()

    def test_cli_password_prompt_and_sanitized_failure(self):
        engine = Mock()
        result = Mock(enabled=True)
        with patch("sys.argv", ["provision", "reset-password", "--account-id", str(ACCOUNT)]), \
                patch.dict("os.environ", {"BOXTRACK_LOCAL_AUTH_DATABASE_URL": URL}), \
                patch("services.boxtrack_local_auth.provision.make_local_auth_engine", return_value=engine), \
                patch("services.boxtrack_local_auth.provision._prompt_password", return_value=PASSWORD), \
                patch("services.boxtrack_local_auth.provision.reset_owner_password", return_value=result) as reset, \
                patch("sys.stdout", new_callable=io.StringIO) as stdout, \
                patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.assertEqual(main(), 0)
            reset.assert_called_once_with(engine, account_id=ACCOUNT, password=PASSWORD)
            reset.side_effect = RuntimeError(PASSWORD)
            self.assertEqual(main(), 1)
            self.assertNotIn(PASSWORD, stdout.getvalue() + stderr.getvalue())
            self.assertNotIn(URL, stdout.getvalue() + stderr.getvalue())
        self.assertEqual(engine.dispose.call_count, 2)


    def test_prompt_validates_length_and_preserves_whitespace(self):
        for password in ("short", "x" * 129, "x" * 20 + "\x00", "\ud800" * 20):
            with self.subTest(length=len(password)), \
                    patch("services.boxtrack_local_auth.provision.sys.stdin.isatty", return_value=True), \
                    patch("services.boxtrack_local_auth.provision.getpass", side_effect=[password, password]):
                with self.assertRaisesRegex(PasswordInputError, "15 to 128 characters"):
                    _prompt_password()
        valid = "  long fixture passphrase  "
        with patch("services.boxtrack_local_auth.provision.sys.stdin.isatty", return_value=True), \
                patch("services.boxtrack_local_auth.provision.getpass", side_effect=[valid, valid]):
            self.assertEqual(_prompt_password(), valid)
