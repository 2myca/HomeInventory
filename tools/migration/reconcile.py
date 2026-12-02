"""Verify a complete archive and stage every legacy record into target-domain candidates.

This is a dry run, NOT a new-domain import. A successful report proves that the
staging graph accounts for every source row and reference; it does not prove a
future target database has accepted the records.
"""
import argparse
import json
import os
from pathlib import Path
from snapshot import verify_archive
from transform import MigrationError, transform


def reconcile(snapshot, staged):
    """Check source row coverage, references, unique box labels and quantities."""
    tables = snapshot["tables"]
    expected = {(table, str(row["id"])) for table, rows in tables.items() for row in rows}
    actual = [(e["source"]["table"], str(e["source"]["id"])) for e in staged["entities"]]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise MigrationError("Staging lost or duplicated a source record")
    mapping = {(e["source"]["table"], str(e["source"]["id"])): e for e in staged["entities"]}
    known_ids = {entity["id"] for entity in staged["entities"]}
    for table, rows in tables.items():
        for row in rows:
            entity = mapping[(table, str(row["id"]))]
            if entity["legacy"] != row:
                raise MigrationError(f"Staging changed {table}:{row['id']} values")
            for link in entity["links"].values():
                if link not in known_ids:
                    raise MigrationError(f"Broken staged relation in {table}:{row['id']}")
    numbers = [r["box_number"] for r in tables["boxes"]]
    # MariaDB's sequence may exceed MAX(id) after deletions. Never reuse a printed number.
    state = snapshot.get("allocator_state", {})
    next_number = state.get("box_number_seq")
    if next_number is not None and (not isinstance(next_number, int) or
                                    next_number <= max(numbers, default=0)):
        raise MigrationError("Invalid legacy next box-number sequence")
    if len(numbers) != len(set(numbers)):
        raise MigrationError("Duplicate printed box number")
    for table in ("box_items", "room_items"):
        if any(r.get("quantity") is None for r in tables[table]):
            raise MigrationError(f"Missing quantity in {table}")
    return {
        "format": "boxtrack-reconciliation-v1",
        "source_rows": len(expected),
        "staged_rows": len(actual),
        "counts": {table: len(rows) for table, rows in tables.items()},
        "box_numbers": sorted(numbers),
        "legacy_next_box_number": next_number,
        "box_placement_quantity": sum(r["quantity"] for r in tables["box_items"]),
        "room_placement_quantity": sum(r["quantity"] for r in tables["room_items"]),
        "media_rows": len(tables["images"]),
        "status": "staging-verified",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Full migration archive (NOT the old JSON export)")
    parser.add_argument("--source", required=True)
    parser.add_argument("--household", required=True)
    parser.add_argument("--out", required=True, type=Path, help="New staging JSON path")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Output exists; never overwrite a migration result")
    snapshot, media = verify_archive(args.archive)
    staged = transform(snapshot, args.source, args.household)
    report = reconcile(snapshot, staged)
    report["image_count_verified"] = len(media["images"])
    staged["reconciliation"] = report
    fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(staged, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
    except BaseException:
        args.out.unlink(missing_ok=True)
        raise
    print(f"Staged and verified {report['source_rows']} rows, {report['media_rows']} photos; "
          "no target database modified")


if __name__ == "__main__":
    main()
