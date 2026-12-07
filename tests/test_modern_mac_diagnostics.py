"""Connection retry is read-only, bounded and never exposes DB details."""
import unittest
from unittest.mock import MagicMock, Mock
from sqlalchemy.exc import OperationalError

from tools.modern_mac.diagnostics import (
    check_connection, database_code, failure_summary, inspect_connection,
)


def failure(code):
    return OperationalError("SELECT secret_sql", {"password": "secret_param"},
                            Exception(code, "secret_driver_message"))


class DiagnosticTests(unittest.TestCase):
    def test_summary_never_formats_driver_exception(self):
        message = failure_summary("authentication schema migration", failure(1045))
        self.assertIn("authentication schema migration", message)
        self.assertIn("MariaDB code 1045", message)
        self.assertIn("authentication denied", message)
        self.assertNotIn("secret", message)
        self.assertIsNone(database_code(failure("1045 secret")))
        self.assertIsNone(database_code(failure(True)))

    def test_only_transient_transport_failure_retried(self):
        engine = MagicMock()
        connection = engine.connect.return_value
        engine.connect.side_effect = [failure(2003), connection]
        sleep = Mock()
        check_connection(engine, sleep=sleep)
        self.assertEqual(engine.connect.call_count, 2)
        sleep.assert_called_once_with(2)
        connection.__enter__.return_value.execute.assert_called_once()

    def test_credential_and_schema_failures_not_retried(self):
        for code in (1044, 1045, 1049, 1146, 9999):
            with self.subTest(code=code):
                engine = Mock()
                engine.connect.side_effect = failure(code)
                sleep = Mock()
                with self.assertRaises(OperationalError):
                    check_connection(engine, sleep=sleep)
                engine.connect.assert_called_once()
                sleep.assert_not_called()

    def test_transport_failure_is_bounded(self):
        engine = Mock()
        engine.connect.side_effect = failure(2013)
        sleep = Mock()
        with self.assertRaises(OperationalError):
            check_connection(engine, attempts=3, sleep=sleep)
        self.assertEqual(engine.connect.call_count, 3)
        self.assertEqual(sleep.call_count, 2)

    def test_diagnostic_does_not_mutate_schema(self):
        engine = MagicMock()
        conn = engine.connect.return_value.__enter__.return_value
        conn.execute.return_value.scalar_one.return_value = 0
        report = Mock()
        self.assertTrue(inspect_connection(engine, "Inventory database", report=report))
        statements = [str(call.args[0]) for call in conn.execute.call_args_list]
        self.assertEqual(len(statements), 2)
        self.assertTrue(all(statement.startswith("SELECT ") for statement in statements))
        self.assertIn("not present", report.call_args.args[0])
        conn.commit.assert_not_called()

    def test_diagnostic_failure_does_not_leak(self):
        engine = Mock()
        engine.connect.side_effect = failure(1049)
        report = Mock()
        self.assertFalse(inspect_connection(engine, "Inventory database", report=report))
        self.assertIn("1049", report.call_args.args[0])
        self.assertNotIn("secret", report.call_args.args[0])
        engine.connect.assert_called_once()
