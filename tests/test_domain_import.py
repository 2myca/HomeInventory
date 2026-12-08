"""Unit tests for Step 2 source-to-new-domain importer.

Only synthetic data. Full archive checks and the new domain readback run here.
"""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "migration"))
sys.path.insert(0, str(ROOT / "tools" / "domain"))
from snapshot import save_archive
from transform import TABLES, MigrationError
from import_target import convert, verify_target


def sample():
    tables = {table: [] for table in TABLES}
    tables["rooms"] = [{"id": 1, "name": "Garage", "ha_area_id": "garage"}]
    tables["categories"] = [{"id": 2, "name": "Camping"}]
    tables["items"] = [{"id": 3, "name": "Lantern", "upc": "0123456789",
                         "category_id": 2}]
    tables["boxes"] = [{"id": 4, "box_number": 42, "label": "Camping gear",
                        "description": "Long-term", "room_id": 1, "move_status": "packing"}]
    tables["box_items"] = [{"id": 5, "box_id": 4, "item_id": 3,
                            "quantity": 3, "notes": "Spare batteries"}]
    tables["room_items"] = [{"id": 6, "room_id": 1, "item_id": 3,
                             "quantity": 1, "location": "Shelf 3"}]
    tables["images"] = [{"id": 7, "filename": "test.png",
                         "entity_type": "box", "entity_id": 4,
                         "mime_type": "image/png"}]
    tables["item_metadata"] = [{"id": 8, "placement_type": "box_item",
                                "placement_id": 5, "serial_number": "AA-123"}]
    tables["storage_lockers"] = [{"id": 9, "name": "Locker", "room_id": 1,
                                  "gate_code": "sample-only"}]
    tables["credit_cards"] = [{"id": 10, "name": "Sample warranty"}]
    tables["wizard_sessions"] = [{"id": 11, "context": "packing",
                                  "state": {"items": [1, 2]}}]
    tables["box_number_seq"] = [{"id": 42, "dummy": 0}]
    return {"format": "boxtrack-legacy-snapshot-v1", "tables": tables,
            "allocator_state": {"box_number_seq": 43}}


class TargetImportTests(unittest.TestCase):
    def create_source(self, folder, snapshot=None):
        root = Path(folder)
        (root / "test.png").write_bytes(b"synthetic-image")
        archive = root / "source.zip"
        save_archive(snapshot or sample(), root, archive)
        return archive

    def test_import_and_readback_preserve_original_and_typed_data(self):
        with TemporaryDirectory() as folder:
            archive = self.create_source(folder)
            target = Path(folder) / "target.sqlite"
            result = convert(archive, target, source="test-install",
                             household="test-household")
            self.assertEqual(result["status"], "target-readback-verified")
            self.assertEqual((result["containers"], result["placements"], result["photos"]),
                             (1, 2, 1))
            with sqlite3.connect(target) as db:
                self.assertEqual(db.execute("SELECT number FROM container").fetchone()[0], 42)
                self.assertEqual(db.execute("SELECT location_note FROM placement WHERE "
                                            "location_note IS NOT NULL").fetchone()[0], "Shelf 3")
                self.assertEqual(db.execute("SELECT name,upc FROM catalogue_item").fetchone(),
                                 ("Lantern", "0123456789"))
                self.assertEqual(db.execute("SELECT contents FROM media").fetchone()[0],
                                 b"synthetic-image")
                self.assertEqual(db.execute("SELECT COUNT(*) FROM source_record").fetchone()[0],
                                 12)
                self.assertEqual(db.execute("SELECT next_id FROM legacy_allocator WHERE "
                                            "table_name='box_number_seq'").fetchone()[0], 43)

    def test_private_structural_entities_and_references_read_back(self):
        with TemporaryDirectory() as folder:
            archive = self.create_source(folder)
            target = Path(folder) / "target.sqlite"
            convert(archive, target, source="test-install",
                    household="test-household")
            with sqlite3.connect(target) as db:
                self.assertEqual(db.execute("SELECT name FROM category").fetchone()[0], "Camping")
                category_id = db.execute("SELECT id FROM category").fetchone()[0]
                self.assertEqual(db.execute(
                    "SELECT category_id FROM catalogue_item").fetchone()[0], category_id)
                self.assertEqual(db.execute("SELECT name FROM warranty_policy").fetchone()[0],
                                 "Sample warranty")
                self.assertEqual(db.execute("SELECT name FROM storage_locker").fetchone()[0],
                                 "Locker")
                metadata = db.execute(
                    "SELECT attached_to_id,warranty_policy_id,serial_number,private_json "
                    "FROM item_attribute"
                ).fetchone()
                self.assertEqual(metadata[2], "AA-123")
                self.assertIn("AA-123", metadata[3])
                self.assertEqual(metadata[0], db.execute(
                    "SELECT id FROM source_record WHERE source_table='box_items'"
                ).fetchone()[0])
                self.assertEqual(db.execute("SELECT context FROM workflow_state").fetchone()[0],
                                 "packing")
                self.assertEqual(db.execute(
                    "SELECT original_id FROM legacy_sequence_row").fetchone()[0], 42)
                for table in ("category", "warranty_policy", "storage_locker",
                              "item_attribute", "workflow_state", "legacy_sequence_row"):
                    self.assertEqual(db.execute(
                        "SELECT household_id FROM " + table).fetchone()[0], "test-household")

    def test_metadata_warranty_relationship_is_preserved(self):
        with TemporaryDirectory() as folder:
            data = sample()
            data["tables"]["item_metadata"][0]["credit_card_id"] = 10
            archive = self.create_source(folder, data)
            target = Path(folder) / "target.sqlite"
            convert(archive, target, source="test-install",
                    household="test-household")
            with sqlite3.connect(target) as db:
                actual = db.execute(
                    "SELECT warranty_policy_id FROM item_attribute"
                ).fetchone()[0]
                expected = db.execute("SELECT id FROM warranty_policy").fetchone()[0]
                self.assertEqual(actual, expected)
                location_id = db.execute(
                    "SELECT location_id FROM storage_locker"
                ).fetchone()[0]
                self.assertEqual(location_id,
                                 db.execute("SELECT id FROM location").fetchone()[0])

    def test_metadata_readback_rejects_wrong_link_even_if_staging_agrees(self):
        import json
        from snapshot import verify_archive
        from transform import transform
        with TemporaryDirectory() as folder:
            data = sample()
            data["tables"]["item_metadata"][0]["credit_card_id"] = 10
            data["tables"]["credit_cards"].append({"id": 20, "name": "Another policy"})
            archive = self.create_source(folder, data)
            target = Path(folder) / "target.sqlite"
            convert(archive, target, source="test-install", household="test-household")
            snapshot, manifest = verify_archive(archive)
            staged = transform(snapshot, "test-install", "test-household")
            lookup = {(e["source"]["table"], e["source"]["id"]): e for e in staged["entities"]}
            attribute = lookup[("item_metadata", 8)]
            wrong = lookup[("room_items", 6)]["id"]
            wrong_policy = lookup[("credit_cards", 20)]["id"]
            # A consistent but incorrect mapping must not be accepted merely
            # because the staged graph and the projected database agree.
            for field, column, wrong_id in (
                ("attached_to", "attached_to_id", wrong),
                ("credit_card_id", "warranty_policy_id", wrong_policy),
            ):
                old = attribute["links"][field]
                attribute["links"][field] = wrong_id
                with sqlite3.connect(target) as db:
                    db.execute("UPDATE source_record SET links_json=? WHERE id=?",
                               (json.dumps(attribute["links"], sort_keys=True), attribute["id"]))
                    db.execute("UPDATE item_attribute SET " + column + "=? WHERE id=?",
                               (wrong_id, attribute["id"]))
                with self.assertRaisesRegex(MigrationError, "item_attribute read-back mismatch"):
                    verify_target(target, snapshot, staged, manifest)
                attribute["links"][field] = old
                with sqlite3.connect(target) as db:
                    db.execute("UPDATE source_record SET links_json=? WHERE id=?",
                               (json.dumps(attribute["links"], sort_keys=True), attribute["id"]))
                    db.execute("UPDATE item_attribute SET " + column + "=? WHERE id=?",
                               (old, attribute["id"]))

    def test_private_projection_tampering_is_detected(self):
        with TemporaryDirectory() as folder:
            archive = self.create_source(folder)
            target = Path(folder) / "target.sqlite"
            convert(archive, target, source="test-install",
                    household="test-household")
            with sqlite3.connect(target) as db:
                db.execute("UPDATE storage_locker SET name='changed'")
            from snapshot import verify_archive
            from transform import transform
            snapshot, manifest = verify_archive(archive)
            staged = transform(snapshot, "test-install", "test-household")
            with self.assertRaisesRegex(MigrationError, "storage_locker read-back mismatch"):
                verify_target(target, snapshot, staged, manifest)

    def test_never_overwrite_a_prior_import(self):
        with TemporaryDirectory() as folder:
            archive = self.create_source(folder)
            target = Path(folder) / "target.sqlite"
            target.write_bytes(b"do-not-touch")
            with self.assertRaises(FileExistsError):
                convert(archive, target, source="test-install", household="test-household")
            self.assertEqual(target.read_bytes(), b"do-not-touch")

    def test_missing_referenced_item_aborts_without_target(self):
        with TemporaryDirectory() as folder:
            data = sample()
            data["tables"]["box_items"][0]["item_id"] = 999
            archive = self.create_source(folder, data)
            target = Path(folder) / "target.sqlite"
            with self.assertRaisesRegex(MigrationError, "missing items ID"):
                convert(archive, target, source="test-install", household="test-household")
            self.assertFalse(target.exists())

    def test_target_corruption_is_detected_by_readback(self):
        with TemporaryDirectory() as folder:
            archive = self.create_source(folder)
            target = Path(folder) / "target.sqlite"
            convert(archive, target, source="test-install", household="test-household")
            with sqlite3.connect(target) as db:
                db.execute("UPDATE container SET label='corrupted'")
            from snapshot import verify_archive
            from transform import transform
            snapshot, manifest = verify_archive(archive)
            stage = transform(snapshot, "test-install", "test-household")
            with self.assertRaisesRegex(MigrationError, "Box read-back mismatch"):
                verify_target(target, snapshot, stage, manifest)

    def test_missing_household_rejected(self):
        with TemporaryDirectory() as folder:
            archive = self.create_source(folder)
            with self.assertRaisesRegex(MigrationError, "household"):
                convert(archive, Path(folder) / "target.sqlite",
                        source="test-install", household="")


if __name__ == "__main__":
    unittest.main()
