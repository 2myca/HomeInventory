"""Guard the safe Home Assistant migration export launch sequence.

The full export is an operator option, not a public endpoint. These static
checks complement the MariaDB end-to-end export/import CI rehearsal.
"""
from pathlib import Path
import re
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
