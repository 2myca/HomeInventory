"""Deterministic, read-only conversion of legacy table rows to staging entities.

Input is a *separately captured* JSON object with a 'tables' mapping.
Does not connect to MariaDB, change existing files, or write a new database.
Staging format is internal to the migration and is NOT the BoxTrack API spec.
"""
import argparse
import json
import uuid
from pathlib import Path

# Include all current persistent tables, even those with no final target model.
TABLES = (
    "rooms", "categories", "boxes", "items", "box_items", "room_items",
    "images", "item_metadata", "credit_cards", "storage_lockers",
    "wizard_sessions", "box_number_seq",
)
KIND = {
    "rooms": "location", "categories": "category", "boxes": "container",
    "items": "catalogue_item", "box_items": "placement",
    "room_items": "placement", "images": "media",
    "item_metadata": "attributes", "credit_cards": "warranty_policy",
    "storage_lockers": "locker", "wizard_sessions": "workflow_state",
    "box_number_seq": "number_sequence",
}
RELATIONS = {
    "boxes": {"room_id": "rooms"},
    "items": {"category_id": "categories"},
    "box_items": {"box_id": "boxes", "item_id": "items"},
    "room_items": {"room_id": "rooms", "item_id": "items"},
    "item_metadata": {"credit_card_id": "credit_cards"},
    "storage_lockers": {"room_id": "rooms"},
}
IMAGE_TYPES = {"box": "boxes", "item": "items",
               "box_item": "box_items", "room_item": "room_items"}
META_TYPES = {"box_item": "box_items", "room_item": "room_items",
              "item": "items"}


class MigrationError(ValueError):
    """The snapshot cannot be transformed without risking data loss."""


def transform(snapshot, source, household):
    """Build a staging graph with stable IDs, raw provenance and checked links."""
    if not isinstance(source, str) or not source.strip():
        raise MigrationError("source installation ID is required")
    if not isinstance(household, str) or not household.strip():
        raise MigrationError("explicit destination household ID is required")
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("tables"), dict):
        raise MigrationError("snapshot must contain a tables object")
    tables = snapshot["tables"]
    unknown = set(tables) - set(TABLES)
    missing = set(TABLES) - set(tables)
    if unknown or missing:
        raise MigrationError(f"unsupported/missing tables: {sorted(unknown)} / {sorted(missing)}")
    namespace = uuid.uuid5(uuid.NAMESPACE_URL, "boxtrack-migration:" + source)
    ids = {}
    for table in TABLES:
        rows = tables[table]
        if not isinstance(rows, list):
            raise MigrationError(f"{table} must be an array")
        ids[table] = {}
        for row in rows:
            if not isinstance(row, dict) or "id" not in row or row["id"] is None:
                raise MigrationError(f"{table} has a row without a source ID")
            pk = str(row["id"])
            if pk in ids[table]:
                raise MigrationError(f"duplicate {table} ID {pk}")
            ids[table][pk] = str(uuid.uuid5(namespace, f"{table}:{pk}"))

    def link(table, source_id, origin):
        if source_id is None:
            return None
        try:
            return ids[table][str(source_id)]
        except KeyError as exc:
            raise MigrationError(f"{origin}: missing {table} ID {source_id}") from exc

    entities = []
    for table in TABLES:
        for row in tables[table]:
            links = {}
            for field, target in RELATIONS.get(table, {}).items():
                if row.get(field) is not None:
                    links[field] = link(target, row[field], f"{table}:{row['id']}")
            if table == "images":
                target = IMAGE_TYPES.get(row.get("entity_type"))
                if target is None:
                    raise MigrationError(f"images:{row['id']}: unknown entity_type")
                links["attached_to"] = link(target, row.get("entity_id"), f"images:{row['id']}")
                if not row.get("filename"):
                    raise MigrationError(f"images:{row['id']}: filename is missing")
            if table == "item_metadata":
                target = META_TYPES.get(row.get("placement_type", "item"))
                if target is None:
                    raise MigrationError(f"item_metadata:{row['id']}: invalid placement_type")
                # Before the placement migration, item_id referred only
                # to items. Never use it as a box/room placement ID.
                original_id = row.get("placement_id")
                if target == "items":
                    legacy_id = row.get("item_id")
                    if original_id is None:
                        original_id = legacy_id
                    elif legacy_id is not None and str(original_id) != str(legacy_id):
                        raise MigrationError(f"item_metadata:{row['id']}: conflicting attachment references")
                if original_id is None:
                    raise MigrationError(
                        f"item_metadata:{row['id']}: missing attachment reference")
                links["attached_to"] = link(target, original_id, f"item_metadata:{row['id']}")
            if table in ("box_items", "room_items") and (
                not isinstance(row.get("quantity"), int) or row["quantity"] < 0
            ):
                raise MigrationError(f"{table}:{row['id']}: invalid quantity")
            entities.append({
                "id": ids[table][str(row["id"])],
                "kind": KIND[table],
                "household_id": household,
                "source": {"installation": source, "table": table, "id": row["id"]},
                "links": links,
                "legacy": row,
            })
    return {
        "format": "boxtrack-staging-v1",
        "source_installation": source,
        "destination_household": household,
        "counts": {table: len(tables[table]) for table in TABLES},
        "entities": entities,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="JSON table snapshot; never a live production DB")
    parser.add_argument("--source", required=True, help="stable legacy installation identity")
    parser.add_argument("--household", required=True, help="explicit destination household identity")
    parser.add_argument("--out", required=True, type=Path, help="staging JSON destination")
    args = parser.parse_args()
    if args.snapshot.resolve() == args.out.resolve():
        parser.error("input and output must be different files")
    data = json.loads(args.snapshot.read_text(encoding="utf-8"))
    result = transform(data, args.source, args.household)
    args.out.write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"Staged {len(result['entities'])} records; no target database modified")


if __name__ == "__main__":
    main()
