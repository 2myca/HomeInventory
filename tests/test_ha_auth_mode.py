"""Ensure legacy HA login mode can never be used as a cloud/GroundCore fallback."""
import importlib.util
from pathlib import Path
import os
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "box-inventory-tracker" / "app"
CONFIG = ROOT / "box-inventory-tracker" / "config.yaml"

spec = importlib.util.spec_from_file_location("ha_auth_mode", APP / "auth_mode.py")
auth_mode = importlib.util.module_from_spec(spec)
spec.loader.exec_module(auth_mode)


class AuthenticationBoundaryTests(unittest.TestCase):
    def test_cloud_is_rejected_even_if_legacy_opt_out_is_requested(self):
        cases = (
            {},
            {"BOXTRACK_DEPLOYMENT": "cloud",
             "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "true"},
            {"BOXTRACK_DEPLOYMENT": "home-assistant"},
            {"BOXTRACK_DEPLOYMENT": "home-assistant",
             "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "false"},
            {"BOXTRACK_DEPLOYMENT": "home-assistant",
             "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "TRUE"},
            {"BOXTRACK_DEPLOYMENT": "home-assistant",
             "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "1"},
        )
        for config in cases:
            with self.subTest(config=config):
                with self.assertRaisesRegex(RuntimeError, "Legacy Home Assistant UI disabled"):
                    auth_mode.require_ha_local_mode(config)

    def test_only_ha_explicit_single_user_configuration_allows_legacy(self):
        auth_mode.require_ha_local_mode({
            "BOXTRACK_DEPLOYMENT": "home-assistant",
            "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "true",
        })

    def test_actual_server_import_rejected_before_flask_blueprints(self):
        script = ("import sys; sys.path.insert(0, sys.argv[1]); "
                  "import server")
        env = dict(os.environ)
        env.pop("BOXTRACK_DEPLOYMENT", None)
        env.pop("BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED", None)
        result = subprocess.run([sys.executable, "-c", script, str(APP)],
                                env=env, capture_output=True, text=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Legacy Home Assistant UI disabled", result.stderr)

    def test_ha_default_and_origin_config_exist(self):
        contents = CONFIG.read_text()
        self.assertIn("  groundcore_authentication_disabled: true", contents)
        self.assertIn("  groundcore_authentication_disabled: bool", contents)
        self.assertIn('  groundcore_origin: ""', contents)
        self.assertIn("  groundcore_origin: str", contents)


if __name__ == "__main__":
    unittest.main()
