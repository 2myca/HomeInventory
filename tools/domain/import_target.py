"""Step 2: import the complete legacy migration archive into a NEW domain store.

The store uses SQLite as an isolated *migration acceptance fixture*, not as a
production database decision. This tool never talks to MariaDB, HA or GroundCore.
A later API service may implement the same domain against PostgreSQL.

Preservation policy: typed locations/containers/catalogue/placements plus an
explicit mapping and lossless source payload for EVERY legacy row. Binary media
are stored with content hashes in the test datastore. No silent exceptions.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "migration"))
from snapshot import verify_archive
from transform import MigrationError, transform
from reconcile import reconcile

DDL = """
PRAGMA foreign_keys = ON;
CREATE TABLE import_source (
    installation TEXT NOT NULL,
    household TEXT NOT NULL,
    source_digest TEXT NOT NULL,
    format TEXT NOT NULL
);
CREATE TABLE source_record (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    source_table TEXT NOT NULL,
    source_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    original_json TEXT NOT NULL,
    links_json TEXT NOT NULL,
    UNIQUE (source_table, source_id)
);
CREATE TABLE location (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    name TEXT NOT NULL,
    parent_id TEXT REFERENCES location(id),
    legacy_area_id TEXT
);
CREATE TABLE container (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    number INTEGER NOT NULL UNIQUE,
    label TEXT,
    description TEXT,
    location_id TEXT REFERENCES location(id),
    move_status TEXT,
    box_type TEXT
);
CREATE TABLE catalogue_item (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    name TEXT NOT NULL,
    upc TEXT,
    category TEXT,
    category_id TEXT REFERENCES category(id)
);
CREATE TABLE placement (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    item_id TEXT NOT NULL REFERENCES catalogue_item(id),
    container_id TEXT REFERENCES container(id),
    location_id TEXT REFERENCES location(id),
    location_note TEXT,
    quantity INTEGER NOT NULL CHECK (quantity >= 0),
    notes TEXT,
    flagged INTEGER NOT NULL DEFAULT 0,
    CHECK ((container_id IS NOT NULL) != (location_id IS NOT NULL))
);
CREATE TABLE category (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    name TEXT NOT NULL
);
CREATE TABLE warranty_policy (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    name TEXT,
    private_json TEXT NOT NULL
);
CREATE TABLE storage_locker (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    name TEXT,
    location_id TEXT REFERENCES location(id),
    private_json TEXT NOT NULL
);
CREATE TABLE item_attribute (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    attached_to_id TEXT NOT NULL REFERENCES source_record(id),
    warranty_policy_id TEXT REFERENCES warranty_policy(id),
    serial_number TEXT,
    private_json TEXT NOT NULL
);
CREATE TABLE workflow_state (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    context TEXT,
    phase TEXT,
    private_json TEXT NOT NULL
);
CREATE TABLE legacy_sequence_row (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    original_id INTEGER NOT NULL,
    private_json TEXT NOT NULL
);
CREATE TABLE media (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    attached_to_id TEXT NOT NULL REFERENCES source_record(id),
    name TEXT NOT NULL,
    mime_type TEXT,
    sha256 TEXT NOT NULL,
    contents BLOB NOT NULL
);
CREATE TABLE legacy_allocator (
    table_name TEXT PRIMARY KEY,
    next_id INTEGER
);
"""

def convert(archive, output, *, source, household):
    """Create an exclusive new SQLite test store, fully validate, never overwrite."""
    snapshot, manifest = verify_archive(archive)
    staged = transform(snapshot, source, household)
    report = reconcile(snapshot, staged)
    records = staged["entities"]
    by_legacy = {(r["source"]["table"], str(r["source"]["id"])): r for r in records}
    tables = snapshot["tables"]

    # Indexed relationship resolution is checked by transform() before writing.
    def ident(table, id_value):
        if id_value is None:
            return None
        return by_legacy[(table, str(id_value))]["id"]

    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(target, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(fd)
    try:
        db = sqlite3.connect(target)
        try:
            db.executescript(DDL)
            with db:
                db.execute(
                    "INSERT INTO import_source VALUES (?,?,?,?)",
                    (source, household, manifest["snapshot_sha256"], "boxtrack-archive-v1"),
                )
                for item in records:
                    src = item["source"]
                    db.execute(
                        "INSERT INTO source_record VALUES (?,?,?,?,?,?,?)",
                        (item["id"], household, src["table"], str(src["id"]),
                         item["kind"], json.dumps(item["legacy"], sort_keys=True),
                         json.dumps(item["links"], sort_keys=True)),
                    )
                # Current rooms become typed physical locations; deeper nesting
                # can be introduced without changing source or printed IDs.
                for row in tables["rooms"]:
                    db.execute("INSERT INTO location VALUES (?,?,?,?,?)",
                               (ident("rooms", row["id"]), household, row["name"], None,
                                row.get("ha_area_id")))
                # Structured private-domain projections; not public API resources.
                for row in tables["categories"]:
                    db.execute("INSERT INTO category VALUES (?,?,?)",
                               (ident("categories", row["id"]), household, row["name"]))
                for row in tables["credit_cards"]:
                    db.execute("INSERT INTO warranty_policy VALUES (?,?,?,?)",
                               (ident("credit_cards", row["id"]), household,
                                row.get("name"), json.dumps(row, sort_keys=True)))
                for row in tables["storage_lockers"]:
                    db.execute("INSERT INTO storage_locker VALUES (?,?,?,?,?)",
                               (ident("storage_lockers", row["id"]), household,
                                row.get("name"), ident("rooms", row.get("room_id")),
                                json.dumps(row, sort_keys=True)))
                for row in tables["item_metadata"]:
                    links = by_legacy[("item_metadata", str(row["id"]))]["links"]
                    db.execute("INSERT INTO item_attribute VALUES (?,?,?,?,?,?)",
                               (ident("item_metadata", row["id"]), household,
                                links["attached_to"], links.get("credit_card_id"),
                                row.get("serial_number"), json.dumps(row, sort_keys=True)))
                for row in tables["wizard_sessions"]:
                    db.execute("INSERT INTO workflow_state VALUES (?,?,?,?,?)",
                               (ident("wizard_sessions", row["id"]), household,
                                row.get("context"), row.get("phase"),
                                json.dumps(row, sort_keys=True)))
                for row in tables["box_number_seq"]:
                    db.execute("INSERT INTO legacy_sequence_row VALUES (?,?,?,?)",
                               (ident("box_number_seq", row["id"]), household,
                                row["id"], json.dumps(row, sort_keys=True)))
                categories = {r["id"]: r["name"] for r in tables["categories"]}
                for row in tables["items"]:
                    db.execute("INSERT INTO catalogue_item VALUES (?,?,?,?,?,?)",
                               (ident("items", row["id"]), household, row["name"],
                                row.get("upc"), categories.get(row.get("category_id")),
                                ident("categories", row.get("category_id"))))
                for row in tables["boxes"]:
                    db.execute("INSERT INTO container VALUES (?,?,?,?,?,?,?,?)",
                               (ident("boxes", row["id"]), household, row["box_number"],
                                row.get("label"), row.get("description"),
                                ident("rooms", row.get("room_id")), row.get("move_status"),
                                row.get("box_type")))
                for row in tables["box_items"]:
                    db.execute("INSERT INTO placement VALUES (?,?,?,?,?,?,?,?,?)",
                               (ident("box_items", row["id"]), household,
                                ident("items", row["item_id"]),
                                ident("boxes", row["box_id"]), None, None,
                                row["quantity"], row.get("notes"), int(bool(row.get("flagged")))))
                for row in tables["room_items"]:
                    db.execute("INSERT INTO placement VALUES (?,?,?,?,?,?,?,?,?)",
                               (ident("room_items", row["id"]), household,
                                ident("items", row["item_id"]), None,
                                ident("rooms", row["room_id"]), row.get("location"),
                                row["quantity"], row.get("notes"), 0))
                with zipfile.ZipFile(archive) as zipped:
                    for row in tables["images"]:
                        name = row["filename"]
                        image = zipped.read("images/" + name)
                        expected = manifest["images"][name]["sha256"]
                        if hashlib.sha256(image).hexdigest() != expected:
                            raise MigrationError("Image changed after verification")
                        target_id = by_legacy[("images", str(row["id"]))]["links"]["attached_to"]
                        db.execute("INSERT INTO media VALUES (?,?,?,?,?,?,?)",
                                   (ident("images", row["id"]), household, target_id,
                                    name, row.get("mime_type"), expected, image))
                for table, next_id in snapshot.get("allocator_state", {}).items():
                    db.execute("INSERT INTO legacy_allocator VALUES (?,?)", (table, next_id))
            # Verify in a separate connection, not only in-memory pending inserts.
        finally:
            db.close()
        readback = verify_target(target, snapshot, staged, manifest)
        return readback
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def verify_target(target, snapshot, staged, manifest):
    """Read back from the new store and compare every legacy row and all media."""
    expected = staged["entities"]
    counts = staged["counts"]
    db = sqlite3.connect(f"file:{Path(target).resolve()}?mode=ro", uri=True)
    try:
        source_rows = db.execute(
            "SELECT id, household_id, source_table, source_id, kind, original_json, links_json "
            "FROM source_record").fetchall()
        if len(source_rows) != len(expected):
            raise MigrationError("Source record coverage mismatch")
        found = {row[0]: row for row in source_rows}
        for item in expected:
            row = found.get(item["id"])
            if row is None or row[1] != staged["destination_household"] or \
               row[2] != item["source"]["table"] or row[3] != str(item["source"]["id"]) or \
               row[4] != item["kind"] or json.loads(row[5]) != item["legacy"] or \
               json.loads(row[6]) != item["links"]:
                raise MigrationError(f"Read-back mismatch: {item['source']}")
        expected_typed = {
            "location": counts["rooms"], "container": counts["boxes"],
            "catalogue_item": counts["items"],
            "placement": counts["box_items"] + counts["room_items"],
            "media": counts["images"],
            "category": counts["categories"],
            "warranty_policy": counts["credit_cards"],
            "storage_locker": counts["storage_lockers"],
            "item_attribute": counts["item_metadata"],
            "workflow_state": counts["wizard_sessions"],
            "legacy_sequence_row": counts["box_number_seq"],
        }
        for name, expected_count in expected_typed.items():
            actual = db.execute("SELECT COUNT(*) FROM " + name).fetchone()[0]
            if actual != expected_count:
                raise MigrationError(f"{name} read-back count mismatch")
        for table in ("source_record", "location", "container", "catalogue_item",
                      "placement", "media", "category", "warranty_policy",
                      "storage_locker", "item_attribute", "workflow_state",
                      "legacy_sequence_row"):
            owners = db.execute(
                "SELECT DISTINCT household_id FROM " + table).fetchall()
            if owners and owners != [(staged["destination_household"],)]:
                raise MigrationError(f"{table} household assignment mismatch")
        # Independently compare each private projection to its source row,
        # its typed reference, and its full private payload.
        mapped_private = {(e["source"]["table"], str(e["source"]["id"])): e
                          for e in expected}
        def expected_attribute(original, entity):
            # Derive references independently from the original archive,
            # not from the same staged links used by the importer.
            target_table = {"item": "items", "box_item": "box_items",
                            "room_item": "room_items"}.get(original.get("placement_type", "item"))
            target_id = original.get("placement_id")
            if target_table == "items" and target_id is None:
                target_id = original.get("item_id")
            if target_table == "items" and original.get("item_id") is not None and (
                    str(target_id) != str(original["item_id"])):
                raise MigrationError("item_attribute read-back mismatch")
            try:
                parent = mapped_private[(target_table, str(target_id))]["id"]
                policy = (mapped_private[("credit_cards", str(original["credit_card_id"]))]["id"]
                          if original.get("credit_card_id") is not None else None)
            except KeyError:
                raise MigrationError("item_attribute read-back mismatch") from None
            if (entity["links"].get("attached_to") != parent
                    or entity["links"].get("credit_card_id") != policy):
                raise MigrationError("item_attribute read-back mismatch")
            return (parent, policy, original.get("serial_number"),
                    json.dumps(original, sort_keys=True))

        projections = (
            ("categories", "category",
             "SELECT name FROM category WHERE id=?",
             lambda row, e: (row["name"],)),
            ("credit_cards", "warranty_policy",
             "SELECT name,private_json FROM warranty_policy WHERE id=?",
             lambda row, e: (row.get("name"), json.dumps(row, sort_keys=True))),
            ("storage_lockers", "storage_locker",
             "SELECT name,location_id,private_json FROM storage_locker WHERE id=?",
             lambda row, e: (
                 row.get("name"),
                 mapped_private[("rooms", str(row["room_id"]))]["id"]
                 if row.get("room_id") is not None else None,
                 json.dumps(row, sort_keys=True))),
            ("item_metadata", "item_attribute",
             "SELECT attached_to_id,warranty_policy_id,serial_number,private_json "
             "FROM item_attribute WHERE id=?",
             expected_attribute),
            ("wizard_sessions", "workflow_state",
             "SELECT context,phase,private_json FROM workflow_state WHERE id=?",
             lambda row, e: (row.get("context"), row.get("phase"),
                             json.dumps(row, sort_keys=True))),
            ("box_number_seq", "legacy_sequence_row",
             "SELECT original_id,private_json FROM legacy_sequence_row WHERE id=?",
             lambda row, e: (row["id"], json.dumps(row, sort_keys=True))),
        )
        for source_table, target_table, query, expected_fields in projections:
            for original in snapshot["tables"][source_table]:
                item = mapped_private[(source_table, str(original["id"]))]
                actual = db.execute(query, (item["id"],)).fetchone()
                if actual != expected_fields(original, item):
                    raise MigrationError(f"{target_table} read-back mismatch")
        # Entity-to-entity placement linkage and quantity/location detail.
        mapped = {(e["source"]["table"], str(e["source"]["id"])): e for e in expected}
        for table in ("box_items", "room_items"):
            for row in snapshot["tables"][table]:
                expected_id = mapped[(table, str(row["id"]))]["id"]
                got = db.execute(
                    "SELECT quantity, location_note, item_id, container_id, location_id "
                    "FROM placement WHERE id=?", (expected_id,)).fetchone()
                want_item = mapped[("items", str(row["item_id"]))]["id"]
                want_container = (mapped[("boxes", str(row["box_id"]))]["id"]
                                  if table == "box_items" else None)
                want_location = (mapped[("rooms", str(row["room_id"]))]["id"]
                                 if table == "room_items" else None)
                if got != (row["quantity"], row.get("location") if table == "room_items" else None,
                           want_item, want_container, want_location):
                    raise MigrationError("Placement value/read-back mismatch")
        # Validate materialized location and catalogue fields independently of
        # the full source-provenance row, so errors in new domain projections
        # cannot be hidden by a correct legacy audit record.
        category_names = {r["id"]: r["name"] for r in snapshot["tables"]["categories"]}
        for row in snapshot["tables"]["rooms"]:
            location_id = mapped[("rooms", str(row["id"]))]["id"]
            got = db.execute(
                "SELECT name,parent_id,legacy_area_id FROM location WHERE id=?",
                (location_id,)).fetchone()
            if got != (row["name"], None, row.get("ha_area_id")):
                raise MigrationError("Location read-back mismatch")
        for row in snapshot["tables"]["items"]:
            item_id = mapped[("items", str(row["id"]))]["id"]
            got = db.execute(
                "SELECT name,upc,category,category_id FROM catalogue_item WHERE id=?",
                (item_id,)).fetchone()
            if got != (row["name"], row.get("upc"),
                       category_names.get(row.get("category_id")),
                       mapped[("categories", str(row["category_id"]))]["id"]
                       if row.get("category_id") is not None else None):
                raise MigrationError("Catalogue read-back mismatch")
        for row in snapshot["tables"]["boxes"]:
            target_id = mapped[("boxes", str(row["id"]))]["id"]
            got = db.execute("SELECT number, label, description, location_id "
                             "FROM container WHERE id=?", (target_id,)).fetchone()
            wanted_room = (mapped[("rooms", str(row["room_id"]))]["id"]
                           if row.get("room_id") is not None else None)
            if got != (row["box_number"], row.get("label"), row.get("description"),
                       wanted_room):
                raise MigrationError("Box read-back mismatch")
        for row in snapshot["tables"]["images"]:
            media_id = mapped[("images", str(row["id"]))]["id"]
            found_media = db.execute("SELECT attached_to_id,name,mime_type,sha256,contents FROM media WHERE id=?",
                                     (media_id,)).fetchone()
            expected_parent = mapped[("images", str(row["id"]))]["links"]["attached_to"]
            expected_sha = manifest["images"][row["filename"]]["sha256"]
            if (not found_media or found_media[0] != expected_parent
                    or found_media[1] != row["filename"]
                    or found_media[2] != row.get("mime_type")
                    or found_media[3] != expected_sha
                    or hashlib.sha256(found_media[4]).hexdigest() != expected_sha):
                raise MigrationError("Media read-back checksum mismatch")
        for name, value in snapshot.get("allocator_state", {}).items():
            got = db.execute("SELECT next_id FROM legacy_allocator WHERE table_name=?",
                             (name,)).fetchone()
            if got != (value,):
                raise MigrationError("Auto-increment read-back mismatch")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise MigrationError("SQLite integrity check failed")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise MigrationError("SQLite foreign key check failed")
    finally:
        db.close()
    return {
        "status": "target-readback-verified",
        "source_rows": len(expected),
        "locations": counts["rooms"],
        "containers": counts["boxes"],
        "catalogue_items": counts["items"],
        "placements": counts["box_items"] + counts["room_items"],
        "photos": counts["images"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--source", required=True)
    parser.add_argument("--household", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    report = convert(args.archive, args.out, source=args.source, household=args.household)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
