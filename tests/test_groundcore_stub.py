"""Security guard for the explicit, nonproduction household-context stub."""
import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "tools" / "groundcore_stub.py"
spec = importlib.util.spec_from_file_location("groundcore_stub", PATH)
auth = importlib.util.module_from_spec(spec)
import sys
sys.modules[spec.name] = auth
spec.loader.exec_module(auth)


class DevelopmentIdentityTests(unittest.TestCase):
    def test_production_always_fails_even_if_opted_in(self):
        with self.assertRaises(auth.AuthorizationUnavailable):
            auth.get_development_context({
                "BOXTRACK_ENV": "production",
                "BOXTRACK_USE_DEV_AUTH": "1",
                "BOXTRACK_DEV_HOUSEHOLD": "test-household",
                "BOXTRACK_DEV_ACTOR": "test-actor",
            })

    def test_test_mode_requires_explicit_opt_in(self):
        with self.assertRaises(auth.AuthorizationUnavailable):
            auth.get_development_context({
                "BOXTRACK_ENV": "test",
                "BOXTRACK_DEV_HOUSEHOLD": "test-household",
                "BOXTRACK_DEV_ACTOR": "test-actor",
            })

    def test_local_test_context_and_roles(self):
        context = auth.get_development_context({
            "BOXTRACK_ENV": "test",
            "BOXTRACK_USE_DEV_AUTH": "1",
            "BOXTRACK_DEV_HOUSEHOLD": "test-household",
            "BOXTRACK_DEV_ACTOR": "test-actor",
            "BOXTRACK_DEV_PERMISSIONS": "inventory.view, inventory.add",
        })
        self.assertEqual(context.household_id, "test-household")
        context.require("inventory.view")
        with self.assertRaises(PermissionError):
            context.require("inventory.update")

    def test_rejects_unrecognized_permissions_and_missing_ids(self):
        config = {
            "BOXTRACK_ENV": "local", "BOXTRACK_USE_DEV_AUTH": "1",
            "BOXTRACK_DEV_HOUSEHOLD": "h", "BOXTRACK_DEV_ACTOR": "a",
            "BOXTRACK_DEV_PERMISSIONS": "inventory.manage",
        }
        with self.assertRaises(auth.AuthorizationUnavailable):
            auth.get_development_context(config)
        config["BOXTRACK_DEV_PERMISSIONS"] = "inventory.view"
        config["BOXTRACK_DEV_ACTOR"] = ""
        with self.assertRaises(auth.AuthorizationUnavailable):
            auth.get_development_context(config)

    def test_authenticated_integration_fails_closed(self):
        with self.assertRaises(auth.AuthorizationUnavailable):
            auth.get_authenticated_context()


if __name__ == "__main__":
    unittest.main()
