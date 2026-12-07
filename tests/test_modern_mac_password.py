"""Interactive preview password errors are useful without leaking inputs."""
import io
import unittest
from unittest.mock import Mock, patch

from services.boxtrack_local_auth.administration import OwnerNotFound
from services.boxtrack_local_auth.provision import PasswordInputError
from tools.modern_mac import provision

PASSWORD = "Fixture only valid passphrase"


class ModernMacPasswordTests(unittest.TestCase):
    def test_retry_expected_errors_only(self):
        with patch.object(provision, "_prompt_password", side_effect=[
                PasswordInputError("invalid"), PasswordInputError("mismatch"), PASSWORD]) as read, \
                patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.assertEqual(provision._prompt_preview_password(), PASSWORD)
            self.assertEqual(read.call_count, 3)
            self.assertIn("15 to 128 characters", stderr.getvalue())
            self.assertIn("Passwords do not match", stderr.getvalue())
            self.assertNotIn(PASSWORD, stderr.getvalue())

    def test_three_rejections_abort_without_writes(self):
        auth, inventory = Mock(), Mock()
        with patch("sys.argv", ["provision", "bootstrap"]), \
                patch.object(provision, "engines", return_value=(auth, inventory)), \
                patch.object(provision, "owner_status", side_effect=OwnerNotFound()), \
                patch.object(provision, "seed_once"), \
                patch.object(provision, "_prompt_password", side_effect=PasswordInputError("invalid")) as read, \
                patch.object(provision, "bootstrap_owner") as create, \
                patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.assertEqual(provision.main(), 1)
            self.assertEqual(read.call_count, 3)
            create.assert_not_called()
            self.assertIn("no account changes made", stderr.getvalue())
        auth.dispose.assert_called_once()
        inventory.dispose.assert_called_once()

    def test_unexpected_owner_value_error_is_not_retried_or_exposed(self):
        with patch("sys.argv", ["provision", "bootstrap"]), \
                patch.object(provision, "engines", return_value=(Mock(), Mock())), \
                patch.object(provision, "owner_status", side_effect=OwnerNotFound()), \
                patch.object(provision, "seed_once"), \
                patch.object(provision, "_prompt_password", return_value=PASSWORD) as read, \
                patch.object(provision, "bootstrap_owner", side_effect=ValueError(PASSWORD)) as create, \
                patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.assertEqual(provision.main(), 1)
            read.assert_called_once()
            create.assert_called_once()
            self.assertIn("owner account creation (ValueError)", stderr.getvalue())
            self.assertNotIn(PASSWORD, stderr.getvalue())

    def test_cancellation_does_not_create_owner(self):
        with patch("sys.argv", ["provision", "bootstrap"]), \
                patch.object(provision, "engines", return_value=(Mock(), Mock())), \
                patch.object(provision, "owner_status", side_effect=OwnerNotFound()), \
                patch.object(provision, "seed_once"), \
                patch.object(provision, "_prompt_password", side_effect=EOFError) as read, \
                patch.object(provision, "bootstrap_owner") as create, \
                patch("sys.stderr", new_callable=io.StringIO) as stderr:
            self.assertEqual(provision.main(), 1)
            read.assert_called_once()
            create.assert_not_called()
            self.assertIn("cancelled", stderr.getvalue())
