"""Reconciliation tests: every record and printed box number must survive."""
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / "tools" / "migration"
sys.path.insert(0, str(ROOT))
from transform import TABLES, MigrationError, transform
from reconcile import reconcile


def source():
    tables = {table: [] for table in TABLES}
    tables["rooms"] = [{"id": 1, "name": "Locker"}]
    tables["items"] = [{"id": 2, "name": "Flashlight"}]
    tables["boxes"] = [{"id": 3, "room_id": 1, "box_number": 42}]
    tables["box_items"] = [{"id": 4, "box_id": 3, "item_id": 2, "quantity": 2}]
    tables["room_items"] = [{"id": 5, "room_id": 1, "item_id": 2,
                             "quantity": 1, "location": "Shelf 3"}]
    return {"format": "boxtrack-legacy-snapshot-v1", "tables": tables,
            "allocator_state": {"box_number_seq": 51}}


class ReconciliationTests(unittest.TestCase):
    def test_all_rows_and_quantities_are_reconciled(self):
        source_data = source()
        stage = transform(source_data, "test-ha", "test-household")
        result = reconcile(source_data, stage)
        self.assertEqual(result["source_rows"], 5)
        self.assertEqual(result["staged_rows"], 5)
        self.assertEqual(result["box_numbers"], [42])
        self.assertEqual(result["legacy_next_box_number"], 51)
        self.assertEqual(result["box_placement_quantity"], 2)
        self.assertEqual(result["room_placement_quantity"], 1)

    def test_missing_staged_record_is_detected(self):
        data = source()
        stage = transform(data, "test-ha", "test-household")
        stage["entities"].pop()
        with self.assertRaisesRegex(MigrationError, "lost or duplicated"):
            reconcile(data, stage)

    def test_changed_legacy_data_is_detected(self):
        data = source()
        stage = transform(data, "test-ha", "test-household")
        stage["entities"][0]["legacy"] = dict(stage["entities"][0]["legacy"], name="Changed")
        with self.assertRaisesRegex(MigrationError, "changed"):
            reconcile(data, stage)

    def test_next_box_number_must_exceed_existing_printed_numbers(self):
        data = source()
        data["allocator_state"]["box_number_seq"] = 42
        stage = transform(data, "test-ha", "test-household")
        with self.assertRaisesRegex(MigrationError, "next box-number"):
            reconcile(data, stage)

    def test_duplicate_printed_box_number_is_rejected(self):
        data = source()
        data["tables"]["boxes"].append({"id": 6, "room_id": 1, "box_number": 42})
        stage = transform(data, "test-ha", "test-household")
        with self.assertRaisesRegex(MigrationError, "Duplicate printed"):
            reconcile(data, stage)


if __name__ == "__main__":
    unittest.main()
