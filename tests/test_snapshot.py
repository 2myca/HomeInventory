"""Offline regression tests for complete migration archive and media integrity."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1] / "tools" / "migration"
sys.path.insert(0, str(ROOT))
from transform import TABLES, MigrationError
from snapshot import save_archive, verify_archive, json_bytes, image_path


def sample():
    tables = {name: [] for name in TABLES}
    tables["rooms"] = [{"id": 1, "name": "Garage"}]
    tables["boxes"] = [{"id": 2, "box_number": 42, "room_id": 1}]
    tables["items"] = [{"id": 5, "name": "Lantern", "upc": "123"}]
    tables["room_items"] = [{"id": 4, "room_id": 1, "item_id": 5, "quantity": 2,
                             "location": "Shelf 3"}]
    tables["images"] = [{"id": 3, "entity_type": "box", "entity_id": 2,
                         "filename": "photo.png"}]
    tables["item_metadata"] = [{"id": 7, "placement_type": "item",
                                "placement_id": 5, "serial_number": "A"}]
    return {"format": "boxtrack-legacy-snapshot-v1", "tables": tables}


class FullSnapshotTests(unittest.TestCase):
    def test_complete_archive_roundtrips_rows_placements_and_photos(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "photo.png").write_bytes(b"image-data")
            target = base / "backup.zip"
            save_archive(sample(), base, target)
            restored, metadata = verify_archive(target)
            self.assertEqual(restored, sample())
            self.assertEqual(metadata["table_counts"]["room_items"], 1)
            self.assertEqual(metadata["table_counts"]["item_metadata"], 1)
            self.assertEqual(metadata["images"]["photo.png"]["bytes"], 10)

    def test_never_overwrite_existing_backup(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "photo.png").write_bytes(b"x")
            target = base / "backup.zip"
            target.write_bytes(b"previous")
            with self.assertRaises(FileExistsError):
                save_archive(sample(), base, target)
            self.assertEqual(target.read_bytes(), b"previous")

    def test_missing_photo_refuses_to_create_archive(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "backup.zip"
            with self.assertRaises(MigrationError):
                save_archive(sample(), folder, target)
            self.assertFalse(target.exists())

    def test_unsafe_photo_name_is_rejected(self):
        data = sample()
        data["tables"]["images"][0]["filename"] = "../outside"
        with TemporaryDirectory() as folder:
            with self.assertRaises(MigrationError):
                save_archive(data, folder, Path(folder) / "backup.zip")

    def test_changed_photo_is_detected(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "photo.png").write_bytes(b"a")
            target = base / "backup.zip"
            save_archive(sample(), base, target)
            with zipfile.ZipFile(target) as archive:
                data = {name: archive.read(name) for name in archive.namelist()}
            data["images/photo.png"] = b"b"
            with zipfile.ZipFile(target, "w") as archive:
                for name, contents in data.items():
                    archive.writestr(name, contents)
            with self.assertRaisesRegex(MigrationError, "checksum mismatch"):
                verify_archive(target)

    def test_unknown_table_fails_closed(self):
        data = sample()
        data["tables"]["new_table"] = [{"id": 1}]
        with TemporaryDirectory() as folder:
            with self.assertRaises(MigrationError):
                save_archive(data, folder, Path(folder) / "backup.zip")

    def test_decimal_and_date_are_not_rounded(self):
        from decimal import Decimal
        from datetime import date
        result = json.loads(json_bytes({"value": Decimal("1.20"),
                                        "date": date(2025, 1, 2)}))
        self.assertEqual(result["value"], {"$legacy_type": "decimal", "value": "1.20"})
        self.assertEqual(result["date"], {"$legacy_type": "date", "value": "2025-01-02"})


if __name__ == "__main__":
    unittest.main()
