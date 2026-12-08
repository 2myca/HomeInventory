"""Private, aggregate-only migration acceptance report for an offline ZIP import.

The report does not contain names, source IDs, purchase details, gate codes,
image filenames, or raw source payloads. It independently re-verifies the
archive and the accepted SQLite target before deriving every count.

This verifies migration acceptance *of this offline rehearsal*, NOT production
feature parity or hosted readiness. Never load private archives into CI.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "migration"))
sys.path.insert(0, str(ROOT / "domain"))
from snapshot import verify_archive
from transform import transform, MigrationError
from import_target import verify_target

# Distinguish public-facing typed inventory from private structured projections.
# Private structural rows are NOT a promise of feature parity or API access.
TYPED = {
    "rooms": "location",
    "boxes": "container",
    "items": "catalogue_item",
    "box_items": "placement",
    "room_items": "placement",
    "images": "media",
}
PRIVATE_STRUCTURED = {
    "categories": ("category", "Category management still needs an API and UI."),
    "item_metadata": ("item_attribute", "Warranty, purchase and serial fields need protected feature logic."),
    "credit_cards": ("warranty_policy", "Warranty extension calculations and access rules remain unimplemented."),
    "storage_lockers": ("storage_locker", "Locker permissions and access information require protected functionality."),
    "wizard_sessions": ("workflow_state", "Resume semantics require explicit product decisions."),
    "box_number_seq": ("legacy_sequence_row", "Old sequence rows are retained, but next-number allocation needs production logic."),
}
PRESERVED_ONLY = {}


def read_count(connection, table):
    if table not in ("location", "container", "catalogue_item", "placement",
                     "media", "source_record", "legacy_allocator", "category",
                     "item_attribute", "warranty_policy", "storage_locker",
                     "workflow_state", "legacy_sequence_row"):
        raise MigrationError("Unknown target table")
    return connection.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]


def asset_metadata_review(tables):
    """Count source attachment scopes without deciding asset or lot identity.

    Called only after archive, staging and target verification. This report
    never contains attachment IDs, serials, costs, policy names or text.
    A single-unit placement is evidence, not proof of asset identity.
    """
    scopes = dict.fromkeys(("catalogue", "single_unit_placement",
                            "multi_unit_placement", "zero_quantity_placement"), 0)
    placements = {
        kind: {str(row["id"]): row["quantity"] for row in tables[table]}
        for kind, table in (("box_item", "box_items"), ("room_item", "room_items"))
    }
    rows = tables["item_metadata"]
    for row in rows:
        kind = row.get("placement_type", "item")
        if kind == "item":
            scopes["catalogue"] += 1
        else:
            quantity = placements[kind][str(row["placement_id"])]
            scope = ("zero_quantity_placement" if quantity == 0 else
                     "single_unit_placement" if quantity == 1 else "multi_unit_placement")
            scopes[scope] += 1

    def present(field):
        return sum(row.get(field) is not None and
                   (not isinstance(row[field], str) or bool(row[field].strip()))
                   for row in rows)

    return {
        "source_rows": len(rows),
        "attachment_scope": scopes,
        "rows_with_serial": present("serial_number"),
        "rows_with_model": present("model_number"),
        "rows_with_purchase_date": present("purchase_date"),
        "rows_with_purchase_price": present("purchase_price"),
        "rows_with_purchase_store": present("purchase_store"),
        "rows_with_warranty_duration": present("warranty_value"),
        "rows_with_warranty_policy": present("credit_card_id"),
        "rows_with_notes": present("notes"),
        "rows_requiring_mapping_review": len(rows),
        "live_mapping_approved": False,
    }


def build_report(archive, target):
    """Reconcile every source record and every materialized target field again."""
    snapshot, manifest = verify_archive(archive)
    with sqlite3.connect(f"file:{Path(target).resolve()}?mode=ro", uri=True) as db:
        source_info = db.execute(
            "SELECT installation, household, source_digest, format FROM import_source"
        ).fetchall()
        if len(source_info) != 1 or source_info[0][2] != manifest["snapshot_sha256"] \
                or source_info[0][3] != "boxtrack-archive-v1":
            raise MigrationError("Target does not correspond to this exact source archive")
        installation, household = source_info[0][0], source_info[0][1]
        staged = transform(snapshot, installation, household)
        verified = verify_target(target, snapshot, staged, manifest)
        counts = {t: len(rows) for t, rows in snapshot["tables"].items()}
        typed_counts = {
            "locations": read_count(db, "location"),
            "containers": read_count(db, "container"),
            "catalogue_items": read_count(db, "catalogue_item"),
            "placements": read_count(db, "placement"),
            "photos": read_count(db, "media"),
            "categories": read_count(db, "category"),
            "item_attributes": read_count(db, "item_attribute"),
            "warranty_policies": read_count(db, "warranty_policy"),
            "storage_lockers": read_count(db, "storage_locker"),
            "workflow_states": read_count(db, "workflow_state"),
            "legacy_sequence_rows": read_count(db, "legacy_sequence_row"),
        }
        source_count = read_count(db, "source_record")
        provenance_counts = dict(db.execute(
            "SELECT source_table, COUNT(*) FROM source_record GROUP BY source_table"
        ).fetchall())
        # SQL GROUP BY does not produce a row for an empty source table.
        # Treat absence as zero, but still reject unexpected table names.
        if (source_count != sum(counts.values())
                or set(provenance_counts) - set(counts)
                or any(provenance_counts.get(table, 0) != count
                       for table, count in counts.items())):
            raise MigrationError("Per-table provenance coverage differs from archive")

        assigned = db.execute(
            "SELECT COUNT(DISTINCT item_id) FROM placement"
        ).fetchone()[0]
        unplaced = typed_counts["catalogue_items"] - assigned
        if unplaced < 0:
            raise MigrationError("Unplaced catalogue count is invalid")
        box_placements = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(quantity),0) FROM placement "
            "WHERE container_id IS NOT NULL"
        ).fetchone()
        room_placements = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(quantity),0) FROM placement "
            "WHERE location_id IS NOT NULL"
        ).fetchone()
        source_box_quantity = sum(x["quantity"] for x in snapshot["tables"]["box_items"])
        source_room_quantity = sum(x["quantity"] for x in snapshot["tables"]["room_items"])
        if (box_placements != (counts["box_items"], source_box_quantity)
                or room_placements != (counts["room_items"], source_room_quantity)):
            raise MigrationError("Placement quantities differ from source")
        source_number_state = snapshot.get("allocator_state", {}).get("box_number_seq")
        target_number_state = db.execute(
            "SELECT next_id FROM legacy_allocator WHERE table_name='box_number_seq'"
        ).fetchone()
        if (target_number_state is None
                or target_number_state[0] != source_number_state):
            raise MigrationError("Next box-number allocation differs from source")

    return {
        "format": "boxtrack-migration-acceptance-v1",
        "status": "offline-readback-verified",
        "cutover_approved": False,
        "hosted_import_verified": False,
        "source_snapshot_sha256": manifest["snapshot_sha256"],
        "source_rows": sum(counts.values()),
        "retained_source_rows": source_count,
        "source_table_counts": counts,
        "target_domain_counts": typed_counts,
        "verified_media_files": len(manifest["images"]),
        "typed_table_coverage": {table: {
            "source_rows": counts[table],
            "target_entity": entity
        } for table, entity in TYPED.items()},
        "private_structured": {table: {
            "source_rows": counts[table],
            "target_entity": info[0],
            "functionality_pending": info[1]
        } for table, info in PRIVATE_STRUCTURED.items()},
        "preserved_only": {table: {
            "source_rows": counts[table],
            "reason": reason
        } for table, reason in PRESERVED_ONLY.items()},
        "placement_summary": {
            "box_placement_rows": box_placements[0],
            "box_quantity": box_placements[1],
            "room_placement_rows": room_placements[0],
            "room_quantity": room_placements[1],
            "distinct_placed_catalogue_items": assigned,
            "catalogue_items_without_placements": unplaced
        },
        "asset_metadata_review": asset_metadata_review(snapshot["tables"]),
        "next_legacy_box_number": target_number_state[0],
        "checks": {
            "archive_integrity": "pass",
            "every_source_row_and_relationship": "pass",
            "typed_projection_readback": "pass",
            "media_bytes_and_hashes": "pass",
            "printed_box_numbers_and_allocator": "pass",
            "target_sqlite_integrity_and_foreign_keys": "pass",
        },
        "remaining_gates": [
            "Review unplaced catalogue entries and confirm they are expected.",
            "Review every legacy item metadata attachment before assigning asset or lot identity; preserve purchase and warranty provenance.",
            "Complete protected APIs and functional checks for private structured models.",
            "Verify a source SQL/image backup can be restored independently.",
            "Implement secure hosted target import and validate production storage read-back.",
            "Verify legacy printed QR/box URL resolution and rollback before cutover.",
        ],
    }


def render_markdown(report):
    s = report["source_table_counts"]
    d = report["target_domain_counts"]
    p = report["placement_summary"]
    lines = [
        "# Private BoxTrack migration acceptance",
        "",
        "**Offline source-to-target rehearsal: PASS. Hosted/cutover: NOT APPROVED.**",
        "",
        "This report contains aggregate counts, not item names or personal fields. "
        "Store it privately with the source archive.",
        "",
        f"- Original records in complete HA archive: **{report['source_rows']:,}**",
        f"- Original records preserved as auditable source mappings: **{report['retained_source_rows']:,}**",
        f"- New domain: **{d['locations']:,}** locations, **{d['containers']:,}** containers, "
        f"**{d['catalogue_items']:,}** catalogue entries, **{d['placements']:,}** placement rows, "
        f"**{d['photos']:,}** verified photos",
        "",
        "## Per-table coverage",
        "",
        "| Original MariaDB table | Rows | Destination treatment |",
        "| --- | ---: | --- |",
    ]
    for table, count in s.items():
        if table in TYPED:
            mapping = "Dedicated typed " + TYPED[table] + " + original row retained"
        elif table in PRIVATE_STRUCTURED:
            mapping = "Private structured " + PRIVATE_STRUCTURED[table][0] + " + original retained; feature parity pending"
        else:
            mapping = "Original row retained; final functionality pending"
        lines.append(f"| `{table}` | {count:,} | {mapping} |")
    lines += [
        "",
        "## Catalogue and quantities",
        "",
        f"- Unique catalogue entries with at least one placement: **{p['distinct_placed_catalogue_items']:,}**",
        f"- Catalogue entries with no placement: **{p['catalogue_items_without_placements']:,}** "
        "(review, not automatically an error)",
        f"- Box placement rows and total quantity: **{p['box_placement_rows']:,} / {p['box_quantity']:,}**",
        f"- Loose room placement rows and total quantity: **{p['room_placement_rows']:,} / {p['room_quantity']:,}**",
        f"- Preserved next legacy box number: **{report['next_legacy_box_number']}**",
        "",
        "## Asset metadata mapping review",
        "",
    ]
    if "asset_metadata_review" in report:
        asset = report["asset_metadata_review"]
        scopes = asset["attachment_scope"]
        lines.extend([
            f"- Metadata records requiring mapping review: **{asset['rows_requiring_mapping_review']:,}**",
            f"- Attached to catalogue definitions: **{scopes['catalogue']:,}**",
            f"- Attached to single-unit placements: **{scopes['single_unit_placement']:,}**",
            f"- Attached to multi-unit placements: **{scopes['multi_unit_placement']:,}**",
            f"- Attached to zero-quantity placements: **{scopes['zero_quantity_placement']:,}**",
            "",
            "Field presence counts (not values):",
            "",
        ])
        for key in ("serial", "model", "purchase_date", "purchase_price", "purchase_store",
                    "warranty_duration", "warranty_policy", "notes"):
            lines.append(f"- {key.replace('_', ' ').capitalize()}: **{asset['rows_with_' + key]:,}**")
        lines.extend(["", "No asset or lot identity inferred. Live mapping: NOT APPROVED.", ""])
    else:
        lines.extend(["Not evaluated in this earlier report.", ""])
    lines.extend(["## Validated", ""])
    lines.extend("- " + k.replace("_", " ") for k, v in report["checks"].items() if v == "pass")
    lines += ["", "## Still required before production cutover", ""]
    lines.extend("- " + gate for gate in report["remaining_gates"])
    lines += [
        "",
        "**This does not prove all preserved legacy fields are available in the new UI, "
        "or that a hosted server has imported data. The current HA instance stays authoritative.**",
        ""
    ]
    return "\n".join(lines)


def write_reports(report, json_path, markdown_path):
    """Create both reports privately; reject existing files, never overwrite."""
    paths = [Path(json_path), Path(markdown_path)]
    if paths[0] == paths[1] or any(p.exists() for p in paths):
        raise FileExistsError("Acceptance report path already exists")
    created = []
    try:
        for path, body in ((paths[0], json.dumps(report, indent=2) + "\n"),
                           (paths[1], render_markdown(report))):
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            created.append(path)
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(body)
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--target", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--markdown", type=Path, required=True)
    args = parser.parse_args()
    report = build_report(args.archive, args.target)
    write_reports(report, args.json, args.markdown)
    print("PASS: private migration acceptance report completed (offline only)")
    print(f"Source rows: {report['source_rows']}; retained: {report['retained_source_rows']}")
    print(f"Unplaced catalogue entries needing review: "
          f"{report['placement_summary']['catalogue_items_without_placements']}")
    print("Hosted/cutover approval: NO")


if __name__ == "__main__":
    main()
