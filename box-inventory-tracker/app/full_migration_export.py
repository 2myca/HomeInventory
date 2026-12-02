"""Operator-only full migration export for the Home Assistant add-on.

NOT an HTTP endpoint. Never expose complete archives via the legacy Flask app:
they can contain private photographs, storage access codes and financial data.

This program may run while the HA addon process is still running, but the
operator MUST ensure that no box, image, metadata or HA area sync writes can
occur during the snapshot. It is deliberately gated on an explicit assertion.
"""
import argparse
import base64
from datetime import date, datetime, time, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import zipfile

TABLES = (
    "rooms", "categories", "boxes", "items", "box_items", "room_items",
    "images", "item_metadata", "credit_cards", "storage_lockers",
    "wizard_sessions", "box_number_seq",
)
FORMAT = "boxtrack-legacy-snapshot-v1"
ARCHIVE_FORMAT = "boxtrack-archive-v1"


class ExportError(ValueError):
    """The complete archive cannot be safely exported or verified."""


def encode(value):
    if isinstance(value, Decimal):
        return {"$legacy_type": "decimal", "value": str(value)}
    for kind, cls in (("datetime", datetime), ("date", date), ("time", time)):
        if isinstance(value, cls):
            return {"$legacy_type": kind, "value": value.isoformat()}
    if isinstance(value, bytes):
        return {"$legacy_type": "bytes", "base64": base64.b64encode(value).decode("ascii")}
    raise TypeError(f"Unsupported database type: {type(value).__name__}")


def json_bytes(data):
    return (json.dumps(data, default=encode, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")


def capture(connection):
    """Capture every known table using one read-only logical DB snapshot."""
    with connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cursor.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT")
        cursor.execute(
            "SELECT TABLE_NAME, AUTO_INCREMENT FROM information_schema.TABLES "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE'"
        )
        found = {row["TABLE_NAME"]: row["AUTO_INCREMENT"] for row in cursor.fetchall()}
        if set(found) != set(TABLES):
            raise ExportError(
                f"Unexpected database tables; missing={sorted(set(TABLES)-set(found))}, "
                f"extra={sorted(set(found)-set(TABLES))}"
            )
        tables = {}
        for table in TABLES:
            if not re.fullmatch(r"[a-z][a-z0-9_]*", table):
                raise ExportError("Invalid table name")
            cursor.execute(f"SELECT * FROM `{table}` ORDER BY id")
            tables[table] = cursor.fetchall()
        connection.commit()
    return {"format": FORMAT, "tables": tables, "allocator_state": found}


def image_file(image_dir, filename):
    if (not isinstance(filename, str) or filename in ("", ".", "..")
            or "/" in filename or "\\" in filename or Path(filename).name != filename):
        raise ExportError("Unsafe image filename in inventory database")
    folder = Path(image_dir)
    path = folder / filename
    if path.is_symlink() or not path.is_file():
        raise ExportError(f"Missing or unsafe inventory image: {filename}")
    return path


def verify(path):
    """Verify compatibility with the standalone migration acceptance format."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise ExportError("Duplicate archive members")
        if not {"manifest.json", "snapshot.json"}.issubset(names):
            raise ExportError("Archive is missing required files")
        manifest = json.loads(archive.read("manifest.json"))
        if manifest.get("format") != ARCHIVE_FORMAT:
            raise ExportError("Unexpected archive format")
        payload = archive.read("snapshot.json")
        if hashlib.sha256(payload).hexdigest() != manifest["snapshot_sha256"]:
            raise ExportError("Snapshot hash mismatch")
        if len(payload) != manifest["snapshot_bytes"]:
            raise ExportError("Snapshot byte count mismatch")
        snapshot = json.loads(payload)
        tables = snapshot.get("tables", {})
        if snapshot.get("format") != FORMAT or set(tables) != set(TABLES):
            raise ExportError("Snapshot format/table set mismatch")
        if {table: len(rows) for table, rows in tables.items()} != manifest["table_counts"]:
            raise ExportError("Table record counts mismatch")
        images = manifest["images"]
        if {row["filename"] for row in tables["images"]} != set(images):
            raise ExportError("Image references differ from manifest")
        expected = {"snapshot.json", "manifest.json"} | {
            "images/" + filename for filename in images
        }
        if set(names) != expected:
            raise ExportError("Missing or unexpected archive members")
        for filename, details in images.items():
            if (not filename or filename in (".", "..")
                    or "/" in filename or "\\" in filename
                    or Path(filename).name != filename):
                raise ExportError("Unsafe image filename in archive")
            image = archive.read("images/" + filename)
            if (len(image) != details["bytes"] or
                    hashlib.sha256(image).hexdigest() != details["sha256"]):
                raise ExportError(f"Corrupt image: {filename}")
        return snapshot, manifest


def write_archive(snapshot, images_dir, destination):
    """Create a private, non-overwriting archive and verify every image."""
    tables = snapshot.get("tables", {})
    if set(tables) != set(TABLES):
        raise ExportError("Unexpected table set")
    rows = tables["images"]
    names = [row.get("filename") for row in rows]
    if len(names) != len(set(names)):
        raise ExportError("Duplicate image filenames")
    paths = [(name, image_file(images_dir, name)) for name in names]
    payload = json_bytes(snapshot)
    manifest = {
        "format": ARCHIVE_FORMAT,
        "snapshot_sha256": hashlib.sha256(payload).hexdigest(),
        "snapshot_bytes": len(payload),
        "table_counts": {table: len(tables[table]) for table in TABLES},
        "images": {},
    }
    destination = Path(destination)
    handle_fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(handle_fd, "wb") as output:
            with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED,
                                 allowZip64=True) as archive:
                archive.writestr("snapshot.json", payload)
                for name, path in paths:
                    contents = path.read_bytes()
                    manifest["images"][name] = {
                        "sha256": hashlib.sha256(contents).hexdigest(),
                        "bytes": len(contents),
                    }
                    archive.writestr("images/" + name, contents)
                archive.writestr("manifest.json", json_bytes(manifest))
        verify(destination)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return manifest


def export(connection, images_dir, destination):
    snapshot = capture(connection)
    return write_archive(snapshot, images_dir, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, help="new ZIP file; default is a timestamped private share export"
    )
    parser.add_argument("--writes-paused", action="store_true",
                        help="assert there are no concurrent HA/BoxTrack DB or image writers")
    args = parser.parse_args()
    if not args.writes_paused:
        parser.error("Pause all inventory and HA sync writes before --writes-paused")

    # /share is mounted explicitly by the HA app. Keep exports separate from
    # photos and accessible only via operator-controlled local file transfer.
    destination = args.out
    if destination is None:
        folder = Path("/share/boxtrack-migration")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        name = datetime.now(timezone.utc).strftime("boxtrack-full-%Y%m%dT%H%M%S%fZ.zip")
        destination = folder / name

    from db import get_db, UPLOAD_DIR
    connection = get_db()
    try:
        result = export(connection, UPLOAD_DIR, destination)
    finally:
        connection.close()

    print(f"Verified private migration archive: {destination}")
    print(f"Rows: {sum(result['table_counts'].values())}; photos: {len(result['images'])}")
    print("No database rows or images modified. Keep this archive private.")


if __name__ == "__main__":
    main()
