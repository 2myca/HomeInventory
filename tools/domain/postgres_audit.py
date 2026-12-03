"""Independent, read-only post-commit audit of an operator-staged HA archive.

Unlike stage_archive(), this uses a NEW PostgreSQL connection AFTER the
import transaction has committed, reads the complete persisted target,
and fails closed on source, metadata, media or printed-label mismatches.
No data is returned to API callers. No inventory is activated.
"""
import argparse
import json
import os
from pathlib import Path
import sys

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "migration"))
from snapshot import verify_archive
from transform import transform, MigrationError
from reconcile import reconcile
from postgres_stage import require_connection_settings, verify_rows


def audit_committed(connection, archive, *, installation, household):
    if not isinstance(installation, str) or not installation.strip():
        raise MigrationError("Explicit installation ID required")
    if not isinstance(household, str) or not household.strip():
        raise MigrationError("Explicit destination household ID required")
    snapshot, manifest = verify_archive(archive)
    staged = transform(snapshot, installation, household)
    reconcile(snapshot, staged)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT household_id,archive_digest,source_rows,media_count,status "
            "FROM boxtrack_migration.batch WHERE source_installation=%s",
            (installation,),
        )
        found = cursor.fetchone()
        expected = (
            household, manifest["snapshot_sha256"], len(staged["entities"]),
            len(snapshot["tables"]["images"]), "verified-staging",
        )
        if found != expected:
            raise MigrationError("Committed staging batch does not match source and household")
        # Read-only verification is intentionally not a no-op replay;
        # the caller must connect again after the staging commit.
        verify_rows(connection, installation, household, staged["entities"],
                    snapshot, manifest)
        cursor.execute(
            "SELECT COUNT(*) FROM boxtrack_migration.source_row "
            "WHERE source_installation=%s", (installation,),
        )
        row_count = cursor.fetchone()[0]
        cursor.execute(
            "SELECT COUNT(*) FROM boxtrack_migration.box_number_map "
            "WHERE source_installation=%s", (installation,),
        )
        box_count = cursor.fetchone()[0]

    return {
        "status": "committed-staging-audit-verified",
        "source_rows": row_count,
        "printed_box_numbers": box_count,
        "photos": len(snapshot["tables"]["images"]),
        "hosted_domain_activated": False,
        "cutover_approved": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--source", required=True)
    parser.add_argument("--household", required=True)
    parser.add_argument("--allow-insecure-local-test", action="store_true")
    args = parser.parse_args()
    if not args.archive.is_file():
        parser.error("Complete migration archive required")
    dsn = os.environ.get("BOXTRACK_MIGRATION_DSN", "")
    require_connection_settings(dsn, args.allow_insecure_local_test)
    # Use a distinct connection and PostgreSQL's read-only transaction.
    with psycopg.connect(dsn, autocommit=True) as connection:
        with connection.transaction():
            connection.execute("SET TRANSACTION READ ONLY")
            report = audit_committed(connection, args.archive,
                                     installation=args.source, household=args.household)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
