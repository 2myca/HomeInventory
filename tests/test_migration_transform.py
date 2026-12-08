"""Unit tests for the legacy-to-domain staging graph; no database required."""
import importlib.util
from pathlib import Path
import unittest

MODULE_PATH = Path(__file__).resolve().parents[1] / "tools" / "migration" / "transform.py"
spec = importlib.util.spec_from_file_location("migration_transform", MODULE_PATH)
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


def sample():
    tables = {name: [] for name in migration.TABLES}
    tables["rooms"] = [{"id": 10, "name": "Garage"}]
    tables["categories"] = [{"id": 12, "name": "Camping"}]
    tables["items"] = [{"id": 20, "name": "Lantern", "category_id": 12, "upc": "123"}]
    tables["boxes"] = [{"id": 30, "box_number": 42, "room_id": 10,
                        "label": "Camping gear", "description": "Lantern and stove"}]
    tables["box_items"] = [{"id": 40, "box_id": 30, "item_id": 20,
                           "quantity": 2, "notes": "Batteries inside"}]
    tables["room_items"] = [{"id": 41, "room_id": 10, "item_id": 20,
                            "quantity": 1, "location": "Shelf 3"}]
    tables["images"] = [{"id": 50, "filename": "photo.png",
                         "entity_type": "box", "entity_id": 30}]
    tables["item_metadata"] = [{"id": 60, "placement_type": "box_item",
                                "placement_id": 40, "serial_number": "X"}]
    tables["storage_lockers"] = [{"id": 70, "name": "Unit A", "room_id": 10}]
    tables["box_number_seq"] = [{"id": 71, "dummy": 0}]
    return {"tables": tables}


def by_source(graph, table, id_):
    return next(e for e in graph["entities"]
                if e["source"]["table"] == table and e["source"]["id"] == id_)


class MigrationTests(unittest.TestCase):
    def test_mapping_and_replay_are_deterministic(self):
        a = migration.transform(sample(), "ha-one", "household-1")
        b = migration.transform(sample(), "ha-one", "household-1")
        self.assertEqual(a, b)
        box = by_source(a, "boxes", 30)
        garage = by_source(a, "rooms", 10)
        self.assertEqual(box["links"]["room_id"], garage["id"])
        self.assertEqual(box["legacy"]["box_number"], 42)
        self.assertEqual(by_source(a, "room_items", 41)["legacy"]["location"], "Shelf 3")
        self.assertEqual(by_source(a, "box_items", 40)["legacy"]["quantity"], 2)
        self.assertEqual(by_source(a, "images", 50)["links"]["attached_to"], box["id"])
        self.assertEqual(by_source(a, "item_metadata", 60)["links"]["attached_to"],
                         by_source(a, "box_items", 40)["id"])
        self.assertEqual(a["destination_household"], "household-1")
        self.assertEqual(len(a["entities"]), sum(a["counts"].values()))

    def test_missing_relationship_is_rejected(self):
        data = sample()
        data["tables"]["boxes"][0]["room_id"] = 999
        with self.assertRaisesRegex(migration.MigrationError, "missing rooms ID"):
            migration.transform(data, "ha-one", "household-1")

    def test_duplicate_source_id_is_rejected(self):
        data = sample()
        data["tables"]["boxes"].append(dict(data["tables"]["boxes"][0]))
        with self.assertRaisesRegex(migration.MigrationError, "duplicate boxes ID"):
            migration.transform(data, "ha-one", "household-1")

    def test_unrecognized_table_rejected_instead_of_losing_data(self):
        data = sample()
        data["tables"]["future_table"] = [{"id": 1}]
        with self.assertRaisesRegex(migration.MigrationError, "unsupported/missing tables"):
            migration.transform(data, "ha-one", "household-1")

    def test_unrecognized_attachment_rejected(self):
        data = sample()
        data["tables"]["images"][0]["entity_id"] = 999
        with self.assertRaisesRegex(migration.MigrationError, "missing boxes ID"):
            migration.transform(data, "ha-one", "household-1")

    def test_legacy_metadata_falls_back_to_item_id_when_placement_is_null(self):
        data = sample()
        data["tables"]["item_metadata"][0].update(
            {"placement_type": "item", "placement_id": None, "item_id": 20})
        graph = migration.transform(data, "ha-one", "household-1")
        self.assertEqual(
            by_source(graph, "item_metadata", 60)["links"]["attached_to"],
            by_source(graph, "items", 20)["id"],
        )

    def test_placement_metadata_never_falls_back_to_catalogue_id(self):
        data = sample()
        # An unrelated catalogue ID can coincide with a placement ID.
        data["tables"]["item_metadata"][0].update(
            {"placement_type": "box_item", "placement_id": None, "item_id": 40})
        with self.assertRaisesRegex(migration.MigrationError, "missing attachment"):
            migration.transform(data, "ha-one", "household-1")

    def test_conflicting_catalogue_attachment_ids_are_rejected(self):
        data = sample()
        data["tables"]["item_metadata"][0].update(
            {"placement_type": "item", "placement_id": 20, "item_id": 21})
        with self.assertRaisesRegex(migration.MigrationError, "conflicting attachment"):
            migration.transform(data, "ha-one", "household-1")

    def test_metadata_without_any_attachment_is_rejected(self):
        data = sample()
        data["tables"]["item_metadata"][0]["placement_id"] = None
        with self.assertRaisesRegex(migration.MigrationError, "missing attachment"):
            migration.transform(data, "ha-one", "household-1")

    def test_invalid_stock_quantity_rejected(self):
        data = sample()
        data["tables"]["box_items"][0]["quantity"] = -3
        with self.assertRaisesRegex(migration.MigrationError, "invalid quantity"):
            migration.transform(data, "ha-one", "household-1")

    def test_household_must_be_explicit(self):
        with self.assertRaisesRegex(migration.MigrationError, "household"):
            migration.transform(sample(), "ha-one", "")


if __name__ == "__main__":
    unittest.main()
