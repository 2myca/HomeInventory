"""Offline migration acceptance report tests; uses only synthetic records."""
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "domain"))
sys.path.insert(0, str(ROOT / "tools" / "migration"))
from import_target import convert
from acceptance_report import build_report, render_markdown, write_reports
from snapshot import save_archive
from transform import MigrationError
from test_domain_import import sample


class AcceptanceReportTests(unittest.TestCase):
    def fixture(self, folder):
        root = Path(folder)
        (root / "test.png").write_bytes(b"synthetic-image")
        archive = root / "archive.zip"
        save_archive(sample(), root, archive)
        target = root / "target.sqlite"
        convert(archive, target, source="synthetic-only", household="offline-only")
        return archive, target

    def test_complete_coverage_and_typed_vs_preserved_only(self):
        with TemporaryDirectory() as folder:
            archive, target = self.fixture(folder)
            result = build_report(archive, target)
            self.assertEqual(result["source_rows"], 12)
            self.assertEqual(result["retained_source_rows"], 12)
            self.assertEqual(result["target_domain_counts"]["containers"], 1)
            self.assertEqual(result["target_domain_counts"]["placements"], 2)
            self.assertEqual(result["target_domain_counts"]["photos"], 1)
            self.assertEqual(result["placement_summary"]["box_quantity"], 3)
            self.assertEqual(result["placement_summary"]["room_quantity"], 1)
            self.assertEqual(result["placement_summary"]["distinct_placed_catalogue_items"], 1)
            self.assertEqual(result["placement_summary"]["catalogue_items_without_placements"], 0)
            self.assertEqual(result["preserved_only"]["storage_lockers"]["source_rows"], 1)
            self.assertEqual(result["preserved_only"]["item_metadata"]["source_rows"], 1)
            self.assertEqual(result["next_legacy_box_number"], 43)
            self.assertFalse(result["cutover_approved"])
            self.assertFalse(result["hosted_import_verified"])

    def test_report_does_not_expose_original_values(self):
        with TemporaryDirectory() as folder:
            archive, target = self.fixture(folder)
            report = build_report(archive, target)
            text = render_markdown(report) + json.dumps(report)
            for private in ("sample-only", "AA-123", "Spare batteries",
                            "Camping gear", "test.png", "Lantern", "Shelf 3"):
                self.assertNotIn(private, text)
            self.assertIn("preserved", text.lower())

    def test_reject_mismatched_source_archive(self):
        with TemporaryDirectory() as folder:
            archive, target = self.fixture(folder)
            root = Path(folder)
            alternate = sample()
            alternate["tables"]["boxes"][0]["label"] = "Different"
            other = root / "different.zip"
            save_archive(alternate, root, other)
            with self.assertRaisesRegex(MigrationError, "exact source archive"):
                build_report(other, target)

    def test_detect_target_tampering(self):
        with TemporaryDirectory() as folder:
            archive, target = self.fixture(folder)
            with sqlite3.connect(target) as db:
                db.execute("UPDATE placement SET quantity=5")
            with self.assertRaisesRegex(MigrationError, "Placement"):
                build_report(archive, target)

    def test_private_reports_and_no_overwriting(self):
        with TemporaryDirectory() as folder:
            archive, target = self.fixture(folder)
            result = build_report(archive, target)
            json_path = Path(folder) / "report.json"
            md_path = Path(folder) / "report.md"
            write_reports(result, json_path, md_path)
            self.assertEqual(json_path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(md_path.stat().st_mode & 0o777, 0o600)
            self.assertIn("NOT APPROVED", md_path.read_text())
            with self.assertRaises(FileExistsError):
                write_reports(result, json_path, Path(folder) / "other.md")
            self.assertFalse((Path(folder) / "other.md").exists())


if __name__ == "__main__":
    unittest.main()
