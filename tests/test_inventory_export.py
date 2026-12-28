"""Inventory export classification (no database). Both-engine coverage lives in
integration_shared_persistence.py (test_inventory_export_household_scope_and_classification)."""
import io
from contextlib import redirect_stderr
import unittest

from services.boxtrack_persistence.inventory_export import (
    EXCLUDED_TABLES, EXPORTED_TABLES, InventoryExportError, classify, main)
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
        for name in EXPORTED_TABLES:
            table = Base.metadata.tables[f"{SCHEMA}.{name}"]
            self.assertIn("group_id", table.c, name)
            for key in table.foreign_keys:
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


if __name__ == "__main__":
    unittest.main()
