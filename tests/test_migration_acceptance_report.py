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
            self.assertEqual(result["private_structured"]["storage_lockers"]["source_rows"], 1)
            self.assertEqual(result["private_structured"]["item_metadata"]["source_rows"], 1)
            self.assertEqual(result["target_domain_counts"]["categories"], 1)
            self.assertEqual(result["target_domain_counts"]["item_attributes"], 1)
            self.assertEqual(result["target_domain_counts"]["warranty_policies"], 1)
            self.assertEqual(result["target_domain_counts"]["storage_lockers"], 1)
            self.assertEqual(result["target_domain_counts"]["workflow_states"], 1)
            self.assertEqual(result["target_domain_counts"]["legacy_sequence_rows"], 1)
            self.assertIn("feature", result["private_structured"]["item_metadata"]["functionality_pending"].lower())
            self.assertEqual(result["next_legacy_box_number"], 43)
            self.assertFalse(result["cutover_approved"])
            self.assertFalse(result["hosted_import_verified"])

    def test_asset_review_counts_attachment_scope_and_preserves_exact_values(self):
        from datetime import date
        from decimal import Decimal
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data = sample()
            tables = data["tables"]
            # One catalogue record, one multi-unit box placement, one
            # single-unit room placement, and a zero-quantity placement.
            tables["box_items"].append({"id": 41, "box_id": 4, "item_id": 3, "quantity": 0})
            tables["item_metadata"][0].update({
                "purchase_price": Decimal("12345678.90"), "purchase_date": date(2025, 2, 3),
                "credit_card_id": 10, "warranty_value": 2, "warranty_unit": "years",
                "notes": "private-reference-sentinel",
            })
            tables["item_metadata"].extend([
                {"id": 81, "item_id": 3, "model_number": "private-model-sentinel"},
                {"id": 82, "placement_type": "room_item", "placement_id": 6, "serial_number": "private-serial-sentinel"},
                {"id": 83, "placement_type": "box_item", "placement_id": 41, "notes": "private-zero-sentinel"},
            ])
            (root / "test.png").write_bytes(b"synthetic-image")
            archive, target = root / "archive.zip", root / "target.sqlite"
            save_archive(data, root, archive)
            convert(archive, target, source="synthetic-only", household="offline-only")
            result = build_report(archive, target)
            summary = result["asset_metadata_review"]
            self.assertEqual(summary["attachment_scope"], {
                "catalogue": 1, "single_unit_placement": 1,
                "multi_unit_placement": 1, "zero_quantity_placement": 1,
            })
            self.assertEqual(summary["source_rows"], 4)
            self.assertEqual(summary["rows_with_warranty_policy"], 1)
            self.assertEqual(summary["rows_with_serial"], 2)
            self.assertEqual(summary["rows_with_purchase_price"], 1)
            self.assertEqual(summary["rows_requiring_mapping_review"], 4)
            self.assertFalse(summary["live_mapping_approved"])
            with sqlite3.connect(target) as db:
                original = json.loads(db.execute(
                    "SELECT private_json FROM item_attribute WHERE serial_number='AA-123'"
                ).fetchone()[0])
                self.assertEqual(original["purchase_price"], {"$legacy_type": "decimal", "value": "12345678.90"})
                self.assertEqual(original["purchase_date"], {"$legacy_type": "date", "value": "2025-02-03"})
            rendered = render_markdown(result) + json.dumps(result)
            self.assertIn("Asset metadata mapping review", rendered)
            for value in ("private-reference-sentinel", "private-model-sentinel", "private-serial-sentinel",
                          "private-zero-sentinel", "12345678.90", "2025-02-03"):
                self.assertNotIn(value, rendered)

    def test_report_does_not_expose_original_values(self):
        with TemporaryDirectory() as folder:
            archive, target = self.fixture(folder)
            report = build_report(archive, target)
            text = render_markdown(report) + json.dumps(report)
            for private in ("sample-only", "AA-123", "Spare batteries",
                            "Camping gear", "test.png", "Lantern", "Shelf 3"):
                self.assertNotIn(private, text)
            self.assertIn("preserved", text.lower())

    def test_empty_source_tables_are_preserved_as_zero_not_missing(self):
        # Real HA installations legitimately have empty optional tables.
        # SQL GROUP BY omits them, but the source archive correctly lists
        # them with zero rows.
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = sample()
            for table in ("credit_cards", "storage_lockers", "wizard_sessions",
                          "item_metadata", "room_items"):
                source["tables"][table] = []
            (root / "test.png").write_bytes(b"synthetic-image")
            archive = root / "empty-optional.zip"
            save_archive(source, root, archive)
            target = root / "target.sqlite"
            convert(archive, target, source="synthetic-only", household="offline-only")
            result = build_report(archive, target)
            self.assertEqual(result["source_rows"], 7)
            self.assertEqual(result["retained_source_rows"], 7)
            self.assertEqual(result["source_table_counts"]["storage_lockers"], 0)
            self.assertEqual(result["private_structured"]["credit_cards"]["source_rows"], 0)
            self.assertEqual(result["target_domain_counts"]["placements"], 1)
            self.assertEqual(result["placement_summary"]["room_quantity"], 0)
            self.assertEqual(result["status"], "offline-readback-verified")
            self.assertEqual(result["asset_metadata_review"]["source_rows"], 0)
            self.assertEqual(sum(result["asset_metadata_review"]["attachment_scope"].values()), 0)

    def test_reject_unexpected_source_provenance_table(self):
        with TemporaryDirectory() as folder:
            archive, target = self.fixture(folder)
            with sqlite3.connect(target) as db:
                db.execute(
                    "INSERT INTO source_record VALUES (?,?,?,?,?,?,?)",
                    ("extra", "offline-only", "new_unknown_table", "1",
                     "unknown", "{}", "{}"),
                )
            with self.assertRaises(MigrationError):
                build_report(archive, target)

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
