"""Guard the safe Home Assistant migration export launch sequence.

The full export is an operator option, not a public endpoint. These static
checks complement the MariaDB end-to-end export/import CI rehearsal.
"""
from pathlib import Path
import re
import os
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "box-inventory-tracker" / "run.sh"
CONFIG = ROOT / "box-inventory-tracker" / "config.yaml"
LEGACY_EXPORT = ROOT / "box-inventory-tracker" / "app" / "routes" / "export_reset.py"
FULL_EXPORT = ROOT / "box-inventory-tracker" / "app" / "full_migration_export.py"


class StartupExportTests(unittest.TestCase):
    def test_option_disabled_by_default_and_boolean(self):
        config = CONFIG.read_text()
        self.assertRegex(config, r"(?m)^  migration_export_on_start: false$")
        self.assertRegex(config, r"(?m)^  migration_export_on_start: bool$")
        self.assertIn("  - share:rw", config)

    def test_full_export_before_any_app_writer_or_web_server(self):
        script = SCRIPT.read_text()
        self.assertIn("set -e", script)
        self.assertIn("bashio::config.true 'migration_export_on_start'", script)
        init = script.index('python3 -c "from db import init_db, migrate_db; init_db(); migrate_db()"')
        export = script.index("python3 full_migration_export.py --writes-paused")
        sync = script.index('python3 -c "from db import sync_ha_areas; sync_ha_areas()"')
        serve = script.index("exec gunicorn")
        self.assertLess(init, export)
        self.assertLess(export, sync)
        self.assertLess(sync, serve)
        self.assertIn('bashio::log.fatal "Complete migration export failed', script)
        self.assertIn("exit 1", script)

    def _run_mock_startup(self, request_export, fail_export=False, groundcore_disabled=True):
        # Execute a temporary copy of run.sh with only its hard-coded /app
        # directory replaced. Bashio functions, Python commands and Gunicorn
        # are stubbed so no database or Home Assistant is touched.
        with TemporaryDirectory() as root:
            directory = Path(root)
            script = SCRIPT.read_text().replace("cd /app", f"cd {directory}")
            (directory / "run.sh").write_text(script)
            (directory / "python3").write_text(
                '''#!/bin/sh
printf 'python:%s\\n' "$*" >> "$LOG_FILE"
case "$*" in
  *full_migration_export.py*) [ "$FAIL_EXPORT" = 1 ] && exit 3 ;;
esac
exit 0
'''
            )
            (directory / "gunicorn").write_text(
                '''#!/bin/sh
printf 'gunicorn:%s\\n' "$*" >> "$LOG_FILE"
'''
            )
            for name in ("python3", "gunicorn"):
                (directory / name).chmod(0o755)
            log_path = directory / "steps.txt"
            # No eval of untrusted data: the executable location is generated
            # inside a temporary directory owned by this test.
            harness = """
bashio::services.available() { return 0; }
bashio::services() { printf 'test-db'; }
bashio::config() { printf 'none'; }
bashio::config.true() {
  if [ "$1" = "groundcore_authentication_disabled" ]; then
    [ "$MOCK_GROUNDCORE_DISABLED" = 1 ]
  else
    [ "$MOCK_EXPORT_REQUESTED" = 1 ]
  fi
}
bashio::log.warning() { :; }
bashio::log.info() { :; }
bashio::log.fatal() { :; }
source "$MOCK_RUN_SH"
"""
            env = dict(os.environ, PATH=str(directory) + os.pathsep + os.environ["PATH"],
                       MOCK_RUN_SH=str(directory / "run.sh"),
                       MOCK_EXPORT_REQUESTED="1" if request_export else "0",
                       MOCK_GROUNDCORE_DISABLED="1" if groundcore_disabled else "0",
                       FAIL_EXPORT="1" if fail_export else "0",
                       LOG_FILE=str(log_path), SUPERVISOR_TOKEN="fake")
            result = subprocess.run(
                ["bash", "-c", harness], env=env,
                capture_output=True, text=True, timeout=10,
            )
            lines = log_path.read_text().splitlines() if log_path.exists() else []
            return result.returncode, lines

    def test_enabled_export_occurs_before_area_sync_and_web_server(self):
        code, lines = self._run_mock_startup(request_export=True)
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 4)
        self.assertIn("init_db", lines[0])
        self.assertIn("full_migration_export.py --writes-paused", lines[1])
        self.assertIn("sync_ha_areas", lines[2])
        self.assertTrue(lines[3].startswith("gunicorn:"))

    def test_disabled_option_does_not_export(self):
        code, lines = self._run_mock_startup(request_export=False)
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 3)
        self.assertNotIn("full_migration_export.py", "\\n".join(lines))

    def test_export_failure_fails_closed_before_area_sync_and_web(self):
        code, lines = self._run_mock_startup(request_export=True, fail_export=True)
        self.assertNotEqual(code, 0)
        self.assertEqual(len(lines), 2)
        self.assertIn("full_migration_export.py", lines[1])

    def test_groundcore_enabled_never_initializes_legacy_database_or_server(self):
        code, lines = self._run_mock_startup(
            request_export=True, groundcore_disabled=False)
        self.assertNotEqual(code, 0)
        self.assertEqual(lines, [])

    def test_local_mode_environment_is_explicit(self):
        script = SCRIPT.read_text()
        self.assertIn('export BOXTRACK_DEPLOYMENT="home-assistant"', script)
        self.assertIn('export BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED="true"', script)

    def test_legacy_json_export_preserved(self):
        legacy = LEGACY_EXPORT.read_text()
        self.assertIn('@bp.route("/api/export", methods=["POST"])', legacy)
        self.assertIn('return jsonify(payload)', legacy)
        self.assertNotIn("full_migration_export", legacy)

    def test_full_export_is_not_a_flask_route(self):
        code = FULL_EXPORT.read_text()
        self.assertNotIn("Blueprint(", code)
        self.assertNotIn("@bp.route(", code)
        self.assertNotIn("Flask(", code)


if __name__ == "__main__":
    unittest.main()
