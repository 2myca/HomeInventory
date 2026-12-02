"""Regression tests for the operator-only full HA export ZIP format."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "box-inventory-tracker" / "app"))
sys.path.insert(0, str(ROOT / "tools" / "migration"))
from full_migration_export import ExportError, verify, write_archive
from snapshot import verify_archive
from transform import TABLES
from test_domain_import import sample


class CompleteHAExportTests(unittest.TestCase):
    def test_produces_portable_complete_archive(self):
        with TemporaryDirectory() as root:
            directory = Path(root)
            (directory / "test.png").write_bytes(b"synthetic-image")
            archive = directory / "full.zip"
            full = sample()
            full["tables"]["storage_lockers"][0]["gate_code"] = "dummy-private"
            result = write_archive(full, directory, archive)
            self.assertEqual(result["table_counts"]["room_items"], 1)
            self.assertEqual(result["table_counts"]["storage_lockers"], 1)
            self.assertEqual(result["images"]["test.png"]["bytes"], 15)
            normalized, manifest = verify_archive(archive)
            self.assertEqual(manifest["images"]["test.png"], result["images"]["test.png"])
            self.assertEqual(normalized["tables"]["room_items"][0]["location"], "Shelf 3")
            self.assertEqual(normalized["tables"]["storage_lockers"][0]["gate_code"],
                             "dummy-private")
            self.assertEqual(normalized["allocator_state"]["box_number_seq"], 43)
            self.assertEqual(archive.stat().st_mode & 0o777, 0o600)

    def test_archive_is_not_overwritten(self):
        with TemporaryDirectory() as root:
            directory = Path(root)
            (directory / "test.png").write_bytes(b"synthetic-image")
            destination = directory / "full.zip"
            destination.write_bytes(b"previous")
            with self.assertRaises(FileExistsError):
                write_archive(sample(), directory, destination)
            self.assertEqual(destination.read_bytes(), b"previous")

    def test_missing_media_blocks_export(self):
        with TemporaryDirectory() as root:
            directory = Path(root)
            destination = directory / "full.zip"
            with self.assertRaisesRegex(ExportError, "Missing or unsafe"):
                write_archive(sample(), directory, destination)
            self.assertFalse(destination.exists())

    def test_new_unrecognized_table_blocks_export(self):
        with TemporaryDirectory() as root:
            directory = Path(root)
            bad = sample()
            bad["tables"]["future_data"] = [{"id": 10}]
            with self.assertRaisesRegex(ExportError, "Unexpected table"):
                write_archive(bad, directory, directory / "full.zip")

    def test_archive_detects_image_tampering(self):
        with TemporaryDirectory() as root:
            directory = Path(root)
            (directory / "test.png").write_bytes(b"synthetic-image")
            archive = directory / "full.zip"
            write_archive(sample(), directory, archive)
            with zipfile.ZipFile(archive) as z:
                members = {name: z.read(name) for name in z.namelist()}
            members["images/test.png"] = b"tampered"
            with zipfile.ZipFile(archive, "w") as z:
                for name, contents in members.items():
                    z.writestr(name, contents)
            with self.assertRaisesRegex(ExportError, "Corrupt image"):
                verify(archive)


if __name__ == "__main__":
    unittest.main()
