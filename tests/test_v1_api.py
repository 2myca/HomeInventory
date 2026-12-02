"""Contract smoke tests for the local-only versioned inventory read service.

Uses a verified synthetic legacy snapshot imported into the new Step-2 domain.
Never connects to Home Assistant or a network-accessible database.
"""
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "boxtrack_api"))
sys.path.insert(0, str(ROOT / "tools" / "migration"))
sys.path.insert(0, str(ROOT / "tools" / "domain"))
from app import create_app
from import_target import convert
from snapshot import save_archive
from test_domain_import import sample


class APIReadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        (directory / "test.png").write_bytes(b"synthetic-image")
        archive = directory / "source.zip"
        save_archive(sample(), directory, archive)
        cls.db_path = directory / "domain.sqlite"
        convert(archive, cls.db_path, source="test-install",
                household="test-household")
        cls.app = create_app(domain_database=cls.db_path)
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def configured(self, **changes):
        env = {
            "BOXTRACK_ENV": "test",
            "BOXTRACK_USE_DEV_AUTH": "1",
            "BOXTRACK_DEV_HOUSEHOLD": "test-household",
            "BOXTRACK_DEV_ACTOR": "test-actor",
            "BOXTRACK_DEV_PERMISSIONS": "inventory.view",
        }
        env.update(changes)
        return patch.dict(os.environ, env, clear=True)

    def test_denies_without_opted_in_identity(self):
        with patch.dict(os.environ, {}, clear=True):
            response = self.client.get("/api/v1/containers")
            self.assertEqual(response.status_code, 503)

    def test_denies_in_production_even_with_stub_flags(self):
        with self.configured(BOXTRACK_ENV="production"):
            self.assertEqual(self.client.get("/api/v1/containers").status_code, 503)

    def test_view_permission_required(self):
        with self.configured(BOXTRACK_DEV_PERMISSIONS="inventory.add"):
            self.assertEqual(self.client.get("/api/v1/containers").status_code, 403)

    def test_list_locations_and_catalogue(self):
        with self.configured():
            places = self.client.get("/api/v1/locations")
            items = self.client.get("/api/v1/catalogue-items")
        self.assertEqual(places.status_code, 200)
        self.assertEqual(items.status_code, 200)
        self.assertEqual(places.json[0]["name"], "Garage")
        self.assertEqual(places.json[0]["householdId"], "test-household")
        self.assertEqual(items.json[0]["name"], "Lantern")
        self.assertEqual(items.json[0]["upc"], "0123456789")

    def test_list_box_and_placements_preserves_printed_number(self):
        with self.configured():
            result = self.client.get("/api/v1/containers")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(len(result.json), 1)
            box = result.json[0]
            self.assertEqual(box["number"], 42)
            detailed = self.client.get("/api/v1/containers/" + box["id"])
            placements = self.client.get(
                "/api/v1/containers/" + box["id"] + "/placements")
        self.assertEqual(detailed.status_code, 200)
        self.assertEqual(placements.status_code, 200)
        self.assertEqual(placements.json[0]["quantity"], 3)
        self.assertEqual(placements.json[0]["containerId"], box["id"])

    def test_search_returns_typed_item_location_context(self):
        with self.configured():
            matches = self.client.get("/api/v1/search?q=Lantern")
        self.assertEqual(matches.status_code, 200)
        self.assertEqual(len(matches.json), 2)
        self.assertTrue(any(m["container"]["number"] == 42
                            for m in matches.json if m["container"]))
        self.assertTrue(any(m["placement"]["locationNote"] == "Shelf 3"
                            for m in matches.json))

    def test_empty_and_wildcard_query_are_not_global_search(self):
        with self.configured():
            self.assertEqual(self.client.get("/api/v1/search?q=").status_code, 400)
            self.assertEqual(self.client.get("/api/v1/search?q=%25").json, [])
            self.assertEqual(self.client.get("/api/v1/search?q=%5F").json, [])

    def test_other_household_cannot_read_even_if_header_is_supplied(self):
        with self.configured(BOXTRACK_DEV_HOUSEHOLD="another-household"):
            self.assertEqual(self.client.get(
                "/api/v1/containers", headers={"X-Household-Id": "test-household"}
            ).json, [])
            self.assertEqual(self.client.get("/api/v1/catalogue-items").json, [])
            self.assertEqual(self.client.get("/api/v1/search?q=Lantern").json, [])
            original_id = self._box_id()
            self.assertEqual(self.client.get(
                "/api/v1/containers/" + original_id
            ).status_code, 404)

    def _box_id(self):
        with sqlite3.connect(self.db_path) as db:
            return db.execute("SELECT id FROM container LIMIT 1").fetchone()[0]

    def test_unknown_id_returns_404(self):
        with self.configured():
            self.assertEqual(self.client.get(
                "/api/v1/containers/" + str(uuid4())).status_code, 404)
            self.assertEqual(self.client.get(
                "/api/v1/containers/not-a-uuid").status_code, 404)

    def test_no_write_routes_are_exposed(self):
        with self.configured():
            self.assertEqual(self.client.post("/api/v1/containers",
                                              json={"number": 999}).status_code, 405)

    def test_source_provenance_never_exposed(self):
        with self.configured():
            response = self.client.get("/api/v1/containers")
        self.assertNotIn("legacy", str(response.json))
        self.assertNotIn("gate_code", str(response.json))
        self.assertNotIn("source_record", str(response.json))


if __name__ == "__main__":
    unittest.main()
