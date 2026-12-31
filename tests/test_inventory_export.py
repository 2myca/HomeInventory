"""Inventory export classification (no database). Both-engine coverage lives in
integration_shared_persistence.py (test_inventory_export_household_scope_and_classification)."""
import io
from contextlib import redirect_stderr
import json
from pathlib import Path
import re
import tempfile
import unittest
import zipfile

from services.boxtrack_persistence import migrate
from services.boxtrack_persistence.inventory_export import (
    EXCLUDED_TABLES, EXPORTED_TABLES, FIRST_EXPORT_REVISION, FORMAT, TABLES_ADDED_AT, InventoryExportError,
    classify, exported_tables_at, main, verify_archive, write_archive)
from services.boxtrack_persistence.models import Base, SCHEMA


class InventoryExportClassificationTests(unittest.TestCase):
    def test_every_model_table_is_classified_exactly_once(self):
        names = {table.name for table in Base.metadata.tables.values()}
        self.assertEqual(set(EXPORTED_TABLES) | set(EXCLUDED_TABLES), names)
        self.assertFalse(set(EXPORTED_TABLES) & set(EXCLUDED_TABLES))
        classify(names | {"alembic_version"})

    def test_owner_decision_five(self):
        self.assertIn("container_packing_states", EXPORTED_TABLES)
        self.assertIn("packing_continuations", EXCLUDED_TABLES)
        self.assertIn("packing_session_boxes", EXCLUDED_TABLES)

    def test_type_details_are_household_data(self):
        self.assertLessEqual({"type_detail_definitions", "placement_detail_values", "type_barcodes"}, set(EXPORTED_TABLES))

    def test_exported_tables_are_household_scoped_and_self_contained(self):
        # Every instance has the declared settings (#274), and the import refuses any other.
        declared = ("setting_values", "setting_types")
        for name in EXPORTED_TABLES:
            table = Base.metadata.tables[f"{SCHEMA}.{name}"]
            self.assertIn("group_id", table.c, name)
            for key in table.foreign_keys:
                if (name, key.column.table.name) == declared:
                    continue
                self.assertNotIn(key.column.table.name, EXCLUDED_TABLES, f"{name} references an excluded table")

    def test_unknown_or_missing_tables_fail_closed(self):
        names = {table.name for table in Base.metadata.tables.values()}
        with self.assertRaisesRegex(InventoryExportError, "unknown=\\['new_table'\\]"):
            classify(names | {"new_table"})
        with self.assertRaisesRegex(InventoryExportError, "missing=\\['placements'\\]"):
            classify(names - {"placements"})

    def test_database_url_is_never_taken_from_the_command_line(self):
        errors = io.StringIO()
        with redirect_stderr(errors):
            status = main(["--group-id", "018f0000-0000-7000-8000-000000000001", "--output-dir", "/tmp/x"],
                          environ={})
        self.assertEqual(status, 2)
        self.assertIn("never accepted on the command line", errors.getvalue())


class ArchiveRevisionTests(unittest.TestCase):
    """An archive is verified against the revision it records (#246 review 6)."""
    GROUP = "018f0000-0000-7000-8000-000000000001"
    OLD, NEW, SETTINGS = "0037_packing_sessions", "0038_type_details", "0040_household_settings"
    ADDED = {"placement_detail_values", "type_barcodes", "type_detail_definitions"}
    REGISTRY = "0042_settings_registry"
    AT_OLD = set(EXPORTED_TABLES) - ADDED - {"household_settings", "setting_values"}
    AT_NEW = AT_OLD | ADDED
    AT_SETTINGS = AT_NEW | {"household_settings"}

    def write(self, revision, tables, *, group=None):
        row = {"group_id": {"$type": "uuid", "value": group or self.GROUP}, "quantity": 1}
        snapshot = {"format": FORMAT, "groupId": self.GROUP, "schemaRevision": revision, "dialect": "mariadb",
                    "exportedAtMs": 1, "tables": {name: [row] if name == "placements" else [] for name in tables}}
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return write_archive(snapshot, directory.name)

    def test_archives_of_every_table_set_verify(self):
        self.assertEqual((len(self.AT_OLD), len(self.AT_NEW), len(self.AT_SETTINGS), len(EXPORTED_TABLES)), (31, 34, 35, 36))
        for revision, tables in ((self.OLD, self.AT_OLD), (self.NEW, self.AT_NEW), (self.SETTINGS, self.AT_SETTINGS),
                                 ("0041_barcode_lookup", self.AT_SETTINGS), (self.REGISTRY, set(EXPORTED_TABLES))):
            with self.subTest(revision=revision):
                manifest = verify_archive(self.write(revision, tables))
                self.assertEqual((manifest["schemaRevision"], set(manifest["tableCounts"])), (revision, tables))

    def test_table_set_must_match_the_recorded_revision(self):
        old = self.AT_OLD
        for revision, tables in ((self.OLD, self.AT_NEW), (self.OLD, old | {"type_barcodes"}),
                                 (self.OLD, old - {"placements"}), (self.NEW, old),
                                 (self.NEW, set(EXPORTED_TABLES)), (self.SETTINGS, self.AT_NEW),
                                 (self.SETTINGS, set(EXPORTED_TABLES)), (self.REGISTRY, self.AT_SETTINGS)):
            with self.subTest(revision=revision, tables=len(tables)), self.assertRaisesRegex(InventoryExportError, "member set mismatch"):
                self.write(revision, tables)

    def test_missing_unknown_or_too_old_revision_fails_closed(self):
        for revision in (None, "", "0036_production_cost", "0099_future", 38, ["0038_type_details"]):
            with self.subTest(revision=revision), self.assertRaisesRegex(InventoryExportError, "schema revision"):
                self.write(revision, EXPORTED_TABLES)

    def test_older_archives_keep_every_other_check(self):
        old = self.AT_OLD
        with self.assertRaisesRegex(InventoryExportError, "Foreign household"):
            self.write(self.OLD, old, group="018f0000-0000-7000-8000-000000000002")
        path = self.write(self.OLD, old)
        with zipfile.ZipFile(path) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        for change, message in (({"tables/placements.json": b"[]\n"}, "Checksum mismatch"),
                                ({"manifest.json": json.dumps({**json.loads(members["manifest.json"]), "schemaRevision": self.NEW}).encode()}, "member set")):
            with zipfile.ZipFile(path, "w") as archive:
                for name, data in {**members, **change}.items():
                    archive.writestr(name, data)
            with self.subTest(message), self.assertRaisesRegex(InventoryExportError, message):
                verify_archive(path)

    def test_the_bytes_of_an_archive_verify_like_its_file(self):
        path = self.write(self.SETTINGS, self.AT_SETTINGS)
        data = path.read_bytes()
        self.assertEqual(verify_archive(data), verify_archive(path))
        path.unlink()  # nothing is read from disk again
        self.assertEqual(verify_archive(data)["schemaRevision"], self.SETTINGS)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        changed = io.BytesIO()
        with zipfile.ZipFile(changed, "w") as archive:
            for name, member in {**members, "tables/household_settings.json": b"[{}]\n"}.items():
                archive.writestr(name, member)
        with self.assertRaisesRegex(InventoryExportError, "Checksum mismatch"):
            verify_archive(changed.getvalue())

    def test_every_later_exported_table_names_its_migration(self):
        versions = Path(migrate.__file__).with_name("migrations") / "versions"
        order = migrate.known_revisions()
        self.assertEqual(order[-1], migrate.head_revision())
        created = {}
        for revision in order[order.index(FIRST_EXPORT_REVISION) + 1:]:
            source = (versions / f"{revision}.py").read_text()
            tables = set(re.findall(r"create_table\(\s*[\"'](\w+)", source)) & set(EXPORTED_TABLES)
            if tables:
                created[revision] = tables
        self.assertEqual(created, {name: set(tables) for name, tables in TABLES_ADDED_AT.items()})
        self.assertEqual(exported_tables_at(order[-1]), EXPORTED_TABLES)


if __name__ == "__main__":
    unittest.main()
