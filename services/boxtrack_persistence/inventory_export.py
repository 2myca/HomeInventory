"""Operator-only household export of the BoxTrack inventory database.

This is the export for the *new* ``boxtrack_inventory`` schema (MariaDB or
PostgreSQL). It is separate from, and does not change, the legacy HA
complete migration export (box-inventory-tracker/app/full_migration_export.py),
which captures the old app's 12 tables.

Safety rules, mirroring the legacy exporter:

* Every table in the schema must be explicitly classified as exported or
  excluded. Any unknown or missing table stops the export (fail closed), so
  each future migration must classify its tables here.
* The database must be at the migration head this code expects.
* One read-only REPEATABLE READ snapshot; rows are household-scoped by an
  explicit ``group_id`` predicate (and PostgreSQL RLS).
* The archive is written privately (directory 0700, file 0600) and verified
  on disk (format, table set, row counts, SHA-256 per member) before success.
* An archive is verified against the tables of the schema revision it records,
  so one made before a later migration stays verifiable.

Owner decision 5 (#215, 2026-12-21): ``container_packing_states`` is exported;
the packing session tables are excluded as transient.

Phase 6a (#178): ``type_detail_definitions``, ``placement_detail_values`` and
``type_barcodes`` are household data and are exported. Phase 6b's
``segment_detail_changes`` only serves Undo and is excluded: the current values
are exported, and an archive should not bring back values that were replaced.

``household_settings`` (#251) and ``setting_values`` (0042, #274) are exported: the
settings of the household and of its accounts, and their versions. No row means that
nobody ever changed them. ``household_settings.restore_household_settings`` puts them
back. Global values are the instance's, so they are left out, and ``setting_types`` is
excluded: it is declared in the code. ``barcode_lookup_cache`` is excluded: it belongs
to the instance, and an archive of one household must not carry what other households
looked up.

The database URL comes from the environment, never the command line.
"""
import argparse
import base64
from datetime import date, datetime, time
from decimal import Decimal
import hashlib
import io
import json
import os
from pathlib import Path
import sys
from time import time_ns
from uuid import UUID, RFC_4122
import zipfile

from sqlalchemy import inspect, select, text
from sqlalchemy.engine import Engine

from .models import Base, SCHEMA
from .setting_types import UnreadableSetting
from .setting_values import allow_transfer, refuse_json_null

FORMAT = "boxtrack-inventory-export-v1"
URL_VARIABLE = "BOXTRACK_INVENTORY_EXPORT_DATABASE_URL"

# Household inventory data. Every table here has a group_id column.
EXPORTED_TABLES = (
    "asset_purchases", "catalogue_items", "container_number_sequences", "container_packing_states",
    "containers", "cost_household_modes", "household_settings", "individual_assets", "inventory_activity", "item_photos",
    "locations", "material_cost_debits", "material_cost_destinations", "material_cost_operations",
    "media_assets", "media_links", "placement_cost_components", "placement_cost_states",
    "placement_detail_values", "placements",
    "production_cost_events", "production_cost_outputs", "production_events", "production_inputs",
    "production_outputs", "production_recipes", "purchase_warranty_snapshots", "quantity_household_modes",
    "recipe_components", "recipe_revisions", "setting_values", "stock_acquisitions", "stock_lots", "type_barcodes",
    "type_detail_definitions", "warranty_policies",
)

# Not exported, with the reason recorded in the manifest.
EXCLUDED_TABLES = {
    "packing_continuations": "packing session (transient; owner decision 5)",
    "packing_session_boxes": "packing session (transient; owner decision 5)",
    "packing_additions": "personal per-account packing history (account-private)",
    "packing_cost_additions": "personal per-account packing history (account-private)",
    "packing_cost_undos": "personal per-account packing history (account-private)",
    "recent_views": "personal per-account navigation",
    "workspace_preferences": "personal per-account preferences",
    "creation_receipts": "transient 24-hour idempotency receipts",
    "segment_detail_changes": "Undo state of detail changes (transient; replaced values)",
    "quantity_contract_gate": "global schema marker, not household data",
    "setting_types": "declared in the code and copied from it, not household data",
    "barcode_lookup_cache": "instance-wide cache of online barcode answers, not household data",
}
MIGRATION_TABLE = "alembic_version"

# The export was written at this revision; no archive can be older.
FIRST_EXPORT_REVISION = "0037_packing_sessions"
# Exported tables that a later migration created. A unit test compares this
# with the migrations, so a new exported table cannot be left out.
TABLES_ADDED_AT = {
    "0038_type_details": frozenset({"placement_detail_values", "type_barcodes", "type_detail_definitions"}),
    "0040_household_settings": frozenset({"household_settings"}),
    "0042_settings_registry": frozenset({"setting_values"}),
}


class InventoryExportError(ValueError):
    """The export cannot be safely created or verified."""


def classify(table_names) -> None:
    """Fail closed unless the live table set is exactly the classified set."""
    found = set(table_names) - {MIGRATION_TABLE}
    known = set(EXPORTED_TABLES) | set(EXCLUDED_TABLES)
    if found != known:
        raise InventoryExportError(
            f"Unclassified inventory tables; unknown={sorted(found - known)}, missing={sorted(known - found)}")


def exported_tables_at(revision) -> tuple[str, ...]:
    """The exported tables of a known schema revision; anything else fails."""
    from .migrate import known_revisions
    order = known_revisions()
    if revision not in order or order.index(revision) < order.index(FIRST_EXPORT_REVISION):
        raise InventoryExportError(f"Archive schema revision is missing or not known to this version: {revision!r}")
    later = set().union(*(TABLES_ADDED_AT.get(name, ()) for name in order[order.index(revision) + 1:]))
    return tuple(name for name in EXPORTED_TABLES if name not in later)


def _encode(value):
    if isinstance(value, UUID):
        return {"$type": "uuid", "value": str(value)}
    if isinstance(value, Decimal):
        return {"$type": "decimal", "value": str(value)}
    if isinstance(value, (bytes, bytearray, memoryview)):
        return {"$type": "bytes", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    for kind, cls in (("datetime", datetime), ("date", date), ("time", time)):
        if isinstance(value, cls):
            return {"$type": kind, "value": value.isoformat()}
    raise TypeError(f"Unsupported database type: {type(value).__name__}")


def _json_bytes(data) -> bytes:
    return (json.dumps(data, default=_encode, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")


def _require_group(group_id):
    if not isinstance(group_id, UUID) or group_id.version != 7 or group_id.variant != RFC_4122:
        raise InventoryExportError("A UUIDv7 household ID is required")


def capture(engine: Engine, group_id: UUID, *, expected_revision: str | None = None) -> dict:
    """Read one household's exported tables in a single read-only snapshot."""
    from .migrate import head_revision
    _require_group(group_id)
    expected_revision = expected_revision or head_revision()
    postgres = engine.dialect.name == "postgresql"
    with engine.connect() as raw:
        connection = raw.execution_options(isolation_level="REPEATABLE READ")
        if postgres:
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            connection.execute(text("SELECT set_config('boxtrack.group_id', :group, true)"),
                               {"group": str(group_id)})
            allow_transfer(connection)
        else:
            connection.exec_driver_sql("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        try:
            classify(inspect(connection).get_table_names(schema=SCHEMA))
            revisions = connection.execute(
                text(f"SELECT version_num FROM {SCHEMA}.{MIGRATION_TABLE}")).scalars().all()
            if revisions != [expected_revision]:
                raise InventoryExportError(
                    f"Inventory schema must be at {expected_revision}; found {revisions}")
            try:
                refuse_json_null(connection, group_id)  # in the same snapshot as the rows
            except UnreadableSetting as error:
                raise InventoryExportError(f"{error}; repair it before the export") from None
            tables = {}
            for name in EXPORTED_TABLES:
                table = Base.metadata.tables[f"{SCHEMA}.{name}"]
                if "group_id" not in table.c:
                    raise InventoryExportError(f"Exported table {name} is not household-scoped")
                statement = select(table).where(table.c.group_id == group_id).order_by(*table.primary_key.columns)
                tables[name] = [dict(row._mapping) for row in connection.execute(statement)]
        finally:
            connection.rollback()
    return {"format": FORMAT, "groupId": str(group_id), "schemaRevision": expected_revision,
            "dialect": engine.dialect.name, "exportedAtMs": time_ns() // 1_000_000, "tables": tables}


def _manifest(snapshot, members) -> dict:
    return {"format": FORMAT, "groupId": snapshot["groupId"], "schemaRevision": snapshot["schemaRevision"],
            "dialect": snapshot["dialect"], "exportedAtMs": snapshot["exportedAtMs"],
            "tableCounts": {name: len(rows) for name, rows in snapshot["tables"].items()},
            "excludedTables": dict(sorted(EXCLUDED_TABLES.items())),
            "sha256": {member: hashlib.sha256(data).hexdigest() for member, data in sorted(members.items())}}


def write_archive(snapshot: dict, directory) -> Path:
    """Write the ZIP privately, then verify it on disk before returning."""
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    members = {f"tables/{name}.json": _json_bytes(rows) for name, rows in snapshot["tables"].items()}
    manifest = _manifest(snapshot, members)
    path = directory / f"boxtrack-inventory-{snapshot['groupId']}-{snapshot['exportedAtMs']}.zip"
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as handle, zipfile.ZipFile(handle, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", _json_bytes(manifest))
        for member, data in sorted(members.items()):
            archive.writestr(member, data)
    verify_archive(path)
    return path


def open_archive(source) -> zipfile.ZipFile:
    """An archive for reading, from its path or from its bytes."""
    return zipfile.ZipFile(io.BytesIO(source) if isinstance(source, bytes) else source)


def verify_archive(source) -> dict:
    """Check format, exact table set, row counts and checksums; return the manifest.

    The table set is that of the revision in the manifest, not of this code.

    ``source`` is a path or the archive's bytes. The result holds only for what was
    read here. To import anything, read the file once and use the same bytes for
    this and for the rows: a file can be replaced between two reads.
    """
    with open_archive(source) as archive:
        names = set(archive.namelist())
        manifest = json.loads(archive.read("manifest.json"))
        if manifest.get("format") != FORMAT:
            raise InventoryExportError("Archive format or member set mismatch")
        exported = exported_tables_at(manifest.get("schemaRevision"))
        expected = {f"tables/{name}.json" for name in exported}
        if names != expected | {"manifest.json"}:
            raise InventoryExportError("Archive format or member set mismatch")
        if set(manifest.get("tableCounts", {})) != set(exported):
            raise InventoryExportError("Archive table set mismatch")
        if set(manifest.get("sha256", {})) != expected:
            raise InventoryExportError("Archive checksum set mismatch")
        for name in exported:
            member = f"tables/{name}.json"
            data = archive.read(member)
            if hashlib.sha256(data).hexdigest() != manifest["sha256"][member]:
                raise InventoryExportError(f"Checksum mismatch for {member}")
            rows = json.loads(data)
            if len(rows) != manifest["tableCounts"][name]:
                raise InventoryExportError(f"Row count mismatch for {member}")
            if any(row.get("group_id") != {"$type": "uuid", "value": manifest["groupId"]} for row in rows):
                raise InventoryExportError(f"Foreign household row in {member}")
    return manifest


def main(argv=None, environ=None) -> int:
    from .database import make_engine
    parser = argparse.ArgumentParser(description="Export one household from the BoxTrack inventory database.")
    parser.add_argument("--group-id", required=True, help="Household UUIDv7")
    parser.add_argument("--output-dir", required=True, help="Private directory for the ZIP (created 0700)")
    args = parser.parse_args(argv)
    environ = os.environ if environ is None else environ
    url = environ.get(URL_VARIABLE)
    if not url:
        print(f"Set {URL_VARIABLE}; the database URL is never accepted on the command line.", file=sys.stderr)
        return 2
    try:
        group_id = UUID(args.group_id)
    except ValueError:
        print("Invalid household ID", file=sys.stderr)
        return 2
    engine = make_engine(url)
    try:
        path = write_archive(capture(engine, group_id), args.output_dir)
    except InventoryExportError as error:
        print(f"Export failed: {error}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    manifest = verify_archive(path)
    print(f"Verified inventory export: {path}")
    print(f"Rows: {sum(manifest['tableCounts'].values())}; tables: {len(manifest['tableCounts'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
