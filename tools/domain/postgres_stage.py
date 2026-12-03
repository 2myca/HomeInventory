"""Private PostgreSQL *staging* import for verified Home Assistant ZIP archives.

No HTTP endpoint, no GroundCore development stub and no live HA connection.
This is NOT the public BoxTrack domain, production authorization, or a cutover.
No password or DSN is accepted on the command line: set the connection string
in BOXTRACK_MIGRATION_DSN only in a trusted operator environment.

Requires psycopg[binary]==3.2.9. In normal mode TLS verify-full is mandatory.
The explicit insecure loopback override is ONLY for disposable integration tests.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import zipfile

import psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "migration"))
from snapshot import verify_archive
from transform import transform, MigrationError
from reconcile import reconcile


SCHEMA = """
CREATE SCHEMA IF NOT EXISTS boxtrack_migration;
CREATE TABLE IF NOT EXISTS boxtrack_migration.batch (
  source_installation TEXT NOT NULL,
  household_id TEXT NOT NULL,
  archive_digest TEXT NOT NULL,
  source_rows INTEGER NOT NULL CHECK (source_rows >= 0),
  media_count INTEGER NOT NULL CHECK (media_count >= 0),
  status TEXT NOT NULL CHECK (status = 'verified-staging'),
  PRIMARY KEY (source_installation),
  UNIQUE (household_id, source_installation)
);
CREATE TABLE IF NOT EXISTS boxtrack_migration.source_row (
  source_installation TEXT NOT NULL REFERENCES boxtrack_migration.batch(source_installation)
    ON DELETE RESTRICT,
  household_id TEXT NOT NULL,
  id UUID NOT NULL,
  source_table TEXT NOT NULL,
  source_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  legacy JSONB NOT NULL,
  links JSONB NOT NULL,
  PRIMARY KEY (source_installation, id),
  UNIQUE (source_installation, source_table, source_id)
);
CREATE TABLE IF NOT EXISTS boxtrack_migration.asset (
  source_installation TEXT NOT NULL REFERENCES boxtrack_migration.batch(source_installation)
    ON DELETE RESTRICT,
  household_id TEXT NOT NULL,
  id UUID NOT NULL,
  attached_to UUID NOT NULL,
  sha256 TEXT NOT NULL,
  filename TEXT NOT NULL,
  contents BYTEA NOT NULL,
  PRIMARY KEY (source_installation, id)
);
CREATE TABLE IF NOT EXISTS boxtrack_migration.allocator (
  source_installation TEXT NOT NULL REFERENCES boxtrack_migration.batch(source_installation)
    ON DELETE RESTRICT,
  table_name TEXT NOT NULL,
  next_id BIGINT,
  PRIMARY KEY (source_installation, table_name)
);
CREATE TABLE IF NOT EXISTS boxtrack_migration.box_number_map (
  source_installation TEXT NOT NULL REFERENCES boxtrack_migration.batch(source_installation)
    ON DELETE RESTRICT,
  household_id TEXT NOT NULL,
  legacy_box_number BIGINT NOT NULL CHECK (legacy_box_number > 0),
  container_id UUID NOT NULL,
  PRIMARY KEY (source_installation, legacy_box_number),
  UNIQUE (source_installation, container_id)
);
REVOKE ALL ON SCHEMA boxtrack_migration FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA boxtrack_migration FROM PUBLIC;
"""


def require_connection_settings(dsn, local_test):
    if not dsn:
        raise MigrationError("BOXTRACK_MIGRATION_DSN is required (never put secrets in CLI args)")
    settings = conninfo_to_dict(dsn)
    if local_test:
        if (settings.get("host") not in ("localhost", "127.0.0.1", "::1")
                or settings.get("dbname") != "boxtrack_test"
                or os.environ.get("BOXTRACK_ENABLE_INSECURE_TESTS") != "1"):
            raise MigrationError(
                "Insecure local test requires explicit loopback, boxtrack_test DB "
                "and BOXTRACK_ENABLE_INSECURE_TESTS=1")
    elif settings.get("sslmode") != "verify-full":
        raise MigrationError("Hosted staging requires TLS sslmode=verify-full")
    return settings


def verify_existing(connection, installation, household, digest, expected_rows, expected_media):
    """Idempotency only if the complete existing staging batch still verifies."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT household_id, archive_digest, source_rows, media_count, status "
            "FROM boxtrack_migration.batch WHERE source_installation=%s",
            (installation,),
        )
        prior = cursor.fetchone()
        if prior is None:
            return False
        if prior != (household, digest, expected_rows, expected_media, "verified-staging"):
            raise MigrationError("Existing installation conflicts with requested household/archive")
        cursor.execute(
            "SELECT COUNT(*) FROM boxtrack_migration.source_row WHERE source_installation=%s",
            (installation,),
        )
        if cursor.fetchone()[0] != expected_rows:
            raise MigrationError("Previously imported row count differs; refuse idempotent success")
        cursor.execute(
            "SELECT COUNT(*) FROM boxtrack_migration.asset WHERE source_installation=%s",
            (installation,),
        )
        if cursor.fetchone()[0] != expected_media:
            raise MigrationError("Previously imported media count differs")
        # A count alone is not a digest: verify individual bytes on replay.
        return True


def stage_archive(connection, archive, *, installation, household):
    """Stage all rows/assets atomically, then read back in the same transaction."""
    if not installation.strip() or not household.strip():
        raise MigrationError("Explicit nonblank installation and household IDs are mandatory")
    snapshot, manifest = verify_archive(archive)
    staged = transform(snapshot, installation, household)
    reconcile(snapshot, staged)
    entities = staged["entities"]
    media = snapshot["tables"]["images"]
    by_source = {(e["source"]["table"], str(e["source"]["id"])): e for e in entities}
    digest = manifest["snapshot_sha256"]
    with connection.transaction():
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (installation,))
            cursor.execute(
                "SELECT to_regclass('boxtrack_migration.batch')"
            )
            if cursor.fetchone()[0] is None:
                raise MigrationError("Staging schema missing; explicit --initialize required")
            if verify_existing(connection, installation, household, digest,
                               len(entities), len(media)):
                verify_rows(connection, installation, household, entities, snapshot, manifest)
                return {"status": "verified-idempotent-replay", "source_rows": len(entities),
                        "photos": len(media), "cutover_approved": False}
            cursor.execute(
                "INSERT INTO boxtrack_migration.batch VALUES (%s,%s,%s,%s,%s,%s)",
                (installation, household, digest, len(entities), len(media), "verified-staging"),
            )
            for e in entities:
                src = e["source"]
                cursor.execute(
                    "INSERT INTO boxtrack_migration.source_row "
                    "(source_installation,household_id,id,source_table,source_id,kind,legacy,links) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                    (installation, household, e["id"], src["table"], str(src["id"]), e["kind"],
                     Jsonb(e["legacy"]), Jsonb(e["links"])),
                )
            with zipfile.ZipFile(archive) as source_zip:
                for image in media:
                    entity = by_source[("images", str(image["id"]))]
                    name = image["filename"]
                    contents = source_zip.read("images/" + name)
                    sha = hashlib.sha256(contents).hexdigest()
                    if sha != manifest["images"][name]["sha256"]:
                        raise MigrationError("Media changed during staging")
                    cursor.execute(
                        "INSERT INTO boxtrack_migration.asset VALUES (%s,%s,%s,%s,%s,%s,%s)",
                        (installation, household, entity["id"], entity["links"]["attached_to"],
                         sha, name, contents),
                    )
            # Preserve physical label lookup as a private migration mapping.
            # This table does NOT enable any HTTP QR redirect or access.
            for box in snapshot["tables"]["boxes"]:
                number = box["box_number"]
                if type(number) is not int or number <= 0:
                    raise MigrationError("Invalid legacy printed box number")
                cursor.execute(
                    "INSERT INTO boxtrack_migration.box_number_map "
                    "VALUES (%s,%s,%s,%s)",
                    (installation, household, number,
                     by_source[("boxes", str(box["id"]))]["id"]),
                )
            for name, number in snapshot.get("allocator_state", {}).items():
                cursor.execute("INSERT INTO boxtrack_migration.allocator VALUES (%s,%s,%s)",
                               (installation, name, number))
        verify_rows(connection, installation, household, entities, snapshot, manifest)
    return {"status": "verified-staging", "source_rows": len(entities),
            "photos": len(media), "cutover_approved": False}


def verify_rows(connection, installation, household, entities, snapshot, manifest):
    """Read back every source row, attached image byte and allocator value."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id::text,household_id,source_table,source_id,kind,legacy,links "
            "FROM boxtrack_migration.source_row WHERE source_installation=%s",
            (installation,),
        )
        found = {r[0]: r for r in cursor.fetchall()}
        if len(found) != len(entities):
            raise MigrationError("Staging source-record count mismatch")
        for entity in entities:
            row = found.get(entity["id"])
            if (row is None or row[1:5] != (household, entity["source"]["table"],
                                            str(entity["source"]["id"]), entity["kind"])
                    or row[5] != entity["legacy"] or row[6] != entity["links"]):
                raise MigrationError("Staging source-record read-back mismatch")
        cursor.execute(
            "SELECT id::text,household_id,attached_to::text,sha256,filename,contents "
            "FROM boxtrack_migration.asset WHERE source_installation=%s", (installation,),
        )
        assets = {r[0]: r for r in cursor.fetchall()}
        source_by_id = {(e["source"]["table"], str(e["source"]["id"])): e for e in entities}
        if len(assets) != len(snapshot["tables"]["images"]):
            raise MigrationError("Staging media count mismatch")
        for image in snapshot["tables"]["images"]:
            e = source_by_id[("images", str(image["id"]))]
            asset = assets.get(e["id"])
            expected_sha = manifest["images"][image["filename"]]["sha256"]
            if (asset is None or asset[1] != household or
                    asset[2] != e["links"]["attached_to"] or asset[3] != expected_sha or
                    asset[4] != image["filename"] or
                    hashlib.sha256(bytes(asset[5])).hexdigest() != expected_sha):
                raise MigrationError("Staging media bytes/reference mismatch")
        cursor.execute(
            "SELECT table_name,next_id FROM boxtrack_migration.allocator "
            "WHERE source_installation=%s", (installation,),
        )
        if dict(cursor.fetchall()) != snapshot.get("allocator_state", {}):
            raise MigrationError("Staging allocator mismatch")
        cursor.execute(
            "SELECT legacy_box_number,container_id::text,household_id "
            "FROM boxtrack_migration.box_number_map WHERE source_installation=%s",
            (installation,),
        )
        mapped_boxes = {
            number: (identifier, owner) for number, identifier, owner in cursor.fetchall()
        }
        source_by_box = {
            row["box_number"]: row for row in snapshot["tables"]["boxes"]
        }
        if len(source_by_box) != len(snapshot["tables"]["boxes"]):
            raise MigrationError("Duplicate source printed box number")
        if len(mapped_boxes) != len(source_by_box):
            raise MigrationError("Printed box-number map count mismatch")
        for number, source_box in source_by_box.items():
            entity = source_by_id[("boxes", str(source_box["id"]))]
            if mapped_boxes.get(number) != (entity["id"], household):
                raise MigrationError("Printed box-number map mismatch")
        cursor.execute(
            "SELECT COUNT(*) FROM boxtrack_migration.source_row "
            "WHERE source_installation=%s AND household_id <> %s",
            (installation, household),
        )
        if cursor.fetchone()[0]:
            raise MigrationError("Staging household isolation mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("--source", required=True, help="Stable original installation ID")
    parser.add_argument("--household", required=True, help="Explicit destination household ID")
    parser.add_argument("--initialize", action="store_true",
                        help="Create isolated staging schema before first import")
    parser.add_argument("--allow-insecure-local-test", action="store_true",
                        help="Loopback-only integration test; NEVER for hosted deployments")
    parser.add_argument("--authorize-staging-import", action="store_true",
                        help="Operator acknowledgement; does not authorize final cutover")
    args = parser.parse_args()
    if not args.authorize_staging_import:
        parser.error("Explicit --authorize-staging-import required")
    if not args.archive or not args.archive.is_file():
        parser.error("Complete private source ZIP is required")
    dsn = os.environ.get("BOXTRACK_MIGRATION_DSN", "")
    require_connection_settings(dsn, args.allow_insecure_local_test)
    with psycopg.connect(dsn, autocommit=False) as connection:
        if args.initialize:
            with connection.transaction():
                for statement in SCHEMA.strip().split(";"):
                    if statement.strip():
                        connection.execute(statement)
        result = stage_archive(connection, args.archive, installation=args.source,
                               household=args.household)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
