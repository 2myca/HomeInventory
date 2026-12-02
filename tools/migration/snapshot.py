"""Read-only complete HA inventory snapshot. Contains sensitive data: keep archives private.
Requires the application writers to be stopped: database and image directory
cannot otherwise be captured at one logical point in time.
"""
import argparse
import base64
from datetime import date, datetime, time
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import zipfile
from transform import TABLES, MigrationError

def encode(value):
    if isinstance(value, Decimal):
        return {"$legacy_type": "decimal", "value": str(value)}
    for klass, name in ((datetime, "datetime"), (date, "date"), (time, "time")):
        if isinstance(value, klass):
            return {"$legacy_type": name, "value": value.isoformat()}
    if isinstance(value, bytes):
        return {"$legacy_type": "bytes", "base64": base64.b64encode(value).decode("ascii")}
    raise TypeError(f"Unsupported database type: {type(value).__name__}")

def json_bytes(data):
    return (json.dumps(data, default=encode, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("utf-8")

def capture_tables(connection):
    """Must be run while all app writers are stopped; SELECTs never mutate source."""
    with connection.cursor() as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        cur.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT")
        cur.execute("SELECT TABLE_NAME FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE'")
        found = {row["TABLE_NAME"] for row in cur.fetchall()}
        if found != set(TABLES):
            raise MigrationError(f"Unexpected schema: missing={sorted(set(TABLES)-found)}, "
                                 f"extra={sorted(found-set(TABLES))}")
        cur.execute("SELECT TABLE_NAME, AUTO_INCREMENT FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_TYPE='BASE TABLE'")
        allocator_state = {row["TABLE_NAME"]: row["AUTO_INCREMENT"] for row in cur.fetchall()}
        tables = {}
        for table in TABLES:
            if not re.fullmatch("[a-z][a-z0-9_]*", table):
                raise MigrationError("Invalid table identifier")
            cur.execute(f"SELECT * FROM `{table}` ORDER BY id")
            tables[table] = cur.fetchall()
        connection.commit()
    return {"format": "boxtrack-legacy-snapshot-v1", "tables": tables,
            "allocator_state": allocator_state}

def image_path(folder, filename):
    if not isinstance(filename, str) or filename in ("", ".", "..") or \
       "/" in filename or "\\" in filename or Path(filename).name != filename:
        raise MigrationError("Unsafe image filename")
    result = Path(folder) / filename
    if result.is_symlink() or not result.is_file():
        raise MigrationError(f"Missing or unsafe image: {filename}")
    return result

def save_archive(snapshot, image_dir, destination):
    """Fail closed on missing media/schema; never replace a previous archive."""
    tables = snapshot.get("tables", {})
    if set(tables) != set(TABLES):
        raise MigrationError("Snapshot table set does not match expected schema")
    rows = tables["images"]
    filenames = [row.get("filename") for row in rows]
    if len(filenames) != len(set(filenames)):
        raise MigrationError("Duplicate image filename")
    images = [(name, image_path(image_dir, name)) for name in filenames]
    payload = json_bytes(snapshot)
    manifest = {"format": "boxtrack-archive-v1",
                "snapshot_sha256": hashlib.sha256(payload).hexdigest(),
                "snapshot_bytes": len(payload),
                "table_counts": {table: len(tables[table]) for table in TABLES},
                "images": {}}
    destination = Path(destination)
    fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            with zipfile.ZipFile(handle, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as z:
                z.writestr("snapshot.json", payload)
                for name, path in images:
                    contents = path.read_bytes()
                    z.writestr("images/" + name, contents)
                    manifest["images"][name] = {
                        "sha256": hashlib.sha256(contents).hexdigest(), "bytes": len(contents)}
                z.writestr("manifest.json", json_bytes(manifest))
        verify_archive(destination)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return manifest

def verify_archive(path):
    """Read back every archive entry and validate hashes, counts and referenced media."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if len(names) != len(set(names)):
            raise MigrationError("Duplicate archive entries")
        if not {"manifest.json", "snapshot.json"}.issubset(names):
            raise MigrationError("Incomplete archive")
        manifest = json.loads(z.read("manifest.json"))
        if manifest.get("format") != "boxtrack-archive-v1":
            raise MigrationError("Unsupported archive format")
        raw = z.read("snapshot.json")
        if hashlib.sha256(raw).hexdigest() != manifest["snapshot_sha256"] or \
           len(raw) != manifest["snapshot_bytes"]:
            raise MigrationError("Snapshot checksum mismatch")
        snapshot = json.loads(raw)
        tables = snapshot.get("tables", {})
        if set(tables) != set(TABLES) or \
           {k: len(tables[k]) for k in TABLES} != manifest["table_counts"]:
            raise MigrationError("Snapshot table counts mismatch")
        images = manifest["images"]
        if {r["filename"] for r in tables["images"]} != set(images):
            raise MigrationError("Image manifest differs from table")
        expected = {"manifest.json", "snapshot.json"} | {"images/" + n for n in images}
        if set(names) != expected:
            raise MigrationError("Missing or unexpected archive member")
        for name, details in images.items():
            if name in ("", ".", "..") or Path(name).name != name or "/" in name or "\\" in name:
                raise MigrationError("Unsafe archived filename")
            contents = z.read("images/" + name)
            if len(contents) != details["bytes"] or \
               hashlib.sha256(contents).hexdigest() != details["sha256"]:
                raise MigrationError(f"Image checksum mismatch: {name}")
        return snapshot, manifest

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export")
    export.add_argument("--images", required=True, type=Path)
    export.add_argument("--out", required=True, type=Path)
    export.add_argument("--writes-paused", action="store_true")
    check = sub.add_parser("verify")
    check.add_argument("archive", type=Path)
    args = parser.parse_args()
    if args.command == "verify":
        snap, meta = verify_archive(args.archive)
        print(f"Verified {sum(meta['table_counts'].values())} rows, {len(meta['images'])} photos")
        return
    if not args.writes_paused:
        parser.error("Pause all HA app writes and explicitly pass --writes-paused")
    import pymysql
    import pymysql.cursors
    connection = pymysql.connect(
        host=os.environ["DB_HOST"], port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
        database=os.environ.get("DB_NAME", "box_inventory"),
        cursorclass=pymysql.cursors.DictCursor, charset="utf8mb4", read_timeout=120)
    try:
        snap = capture_tables(connection)
        meta = save_archive(snap, args.images, args.out)
        print(f"Saved and verified {sum(meta['table_counts'].values())} rows, {len(meta['images'])} photos")
    finally:
        connection.close()

if __name__ == "__main__":
    main()
