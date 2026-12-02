"""Exercise the real legacy schema, full snapshot, and reconciliation on test data.

Run only in the isolated Docker Compose stack under deploy/dev/. Never connects
to Home Assistant, and never deletes or overwrites existing data.
"""
import base64
from datetime import datetime, timezone
from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "box-inventory-tracker" / "app"))
sys.path.insert(0, str(ROOT / "tools" / "migration"))
sys.path.insert(0, str(ROOT / "tools" / "domain"))

from snapshot import capture_tables, save_archive, verify_archive
from transform import transform, TABLES
from reconcile import reconcile
from import_target import convert
from full_migration_export import export as addon_full_export


def require_isolated_environment():
    if (
        os.environ.get("BOXTRACK_ENV") != "local"
        or os.environ.get("BOXTRACK_DEV_FIXTURE") != "1"
        or os.environ.get("DB_HOST") != "127.0.0.1"
        or os.environ.get("DB_NAME") != "box_inventory_dev"
        or os.environ.get("UPLOAD_DIR") != "/images"
    ):
        raise RuntimeError("Refusing to seed outside the isolated rehearsal stack")


def seed(db):
    """Create a small synthetic household with a numbered box and loose item."""
    connection = db.get_db()
    try:
        with connection.cursor() as cur:
            for table in TABLES:
                cur.execute(f"SELECT COUNT(*) AS n FROM `{table}`")
                if cur.fetchone()["n"]:
                    raise RuntimeError(
                        "Rehearsal database is not empty. Refusing to change existing data. "
                        "Use a fresh Compose project/volume for another run."
                    )
            cur.execute("INSERT INTO rooms (name) VALUES ('Garage')")
            room_id = cur.lastrowid
            cur.execute("INSERT INTO categories (name) VALUES ('Camping')")
            category_id = cur.lastrowid
            cur.execute("INSERT INTO items (name, category_id, upc) VALUES (%s,%s,%s)",
                        ("Camping lantern", category_id, "012345678905"))
            item_id = cur.lastrowid

            # The legacy box number allocator is an AUTO_INCREMENT table.
            # A real printed box number can be much larger than the row count.
            cur.execute("INSERT INTO box_number_seq (id, dummy) VALUES (42, 0)")
            cur.execute(
                "INSERT INTO boxes (box_number,label,description,room_id) "
                "VALUES (42,'Camping gear','Lantern, cables',%s)", (room_id,)
            )
            box_id = cur.lastrowid
            cur.execute(
                "INSERT INTO box_items (box_id,item_id,quantity,notes) "
                "VALUES (%s,%s,2,'Batteries packed')", (box_id, item_id)
            )
            box_item_id = cur.lastrowid
            cur.execute(
                "INSERT INTO room_items (room_id,item_id,quantity,notes,location) "
                "VALUES (%s,%s,1,'Spare','Second shelving unit, third shelf')",
                (room_id, item_id)
            )
            cur.execute(
                "INSERT INTO credit_cards (name,extension_type,extension_value,extension_unit) "
                "VALUES ('Sample warranty extension','add',12,'months')"
            )
            card_id = cur.lastrowid
            cur.execute(
                "INSERT INTO item_metadata "
                "(placement_type,placement_id,serial_number,purchase_price,credit_card_id) "
                "VALUES ('box_item',%s,'SAMPLE-123',24.50,%s)",
                (box_item_id, card_id)
            )
            cur.execute(
                "INSERT INTO storage_lockers (name,provider,room_id) "
                "VALUES ('Sample locker','Example provider',%s)", (room_id,)
            )
            cur.execute(
                "INSERT INTO wizard_sessions (context,phase,state) "
                "VALUES ('packing','packing',%s)", ('{"example":true}',)
            )
            cur.execute(
                "INSERT INTO images (filename,original_name,mime_type,entity_type,entity_id) "
                "VALUES ('synthetic.png','synthetic.png','image/png','box',%s)", (box_id,)
            )
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()

    # Image bytes are synthetic, not copied from the user's inventory.
    # The image file is created after DB fixture commit, with no concurrent writers.
    tiny_png = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
        "/x8AAwMCAO+/ytkAAAAASUVORK5CYII="
    )
    (Path("/images") / "synthetic.png").write_bytes(base64.b64decode(tiny_png))


def main():
    require_isolated_environment()
    import db

    db.init_db()
    db.migrate_db()
    seed(db)

    output = Path("/output")
    output.mkdir(parents=True, exist_ok=True)
    name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    archive = output / f"synthetic-{name}.zip"

    connection = db.get_db()
    try:
        snapshot = capture_tables(connection)
    finally:
        connection.close()
    save_archive(snapshot, Path("/images"), archive)
    recovered, manifest = verify_archive(archive)
    # Exercise the exact CLI exporter bundled in the HA add-on. The archive
    # format must remain consumable by the independent new-domain importer.
    ha_archive = output / f"ha-complete-{name}.zip"
    connection = db.get_db()
    try:
        addon_full_export(connection, Path("/images"), ha_archive)
    finally:
        connection.close()
    ha_snapshot, ha_manifest = verify_archive(ha_archive)
    assert ha_snapshot["tables"] == recovered["tables"], "HA export lost source rows"
    assert ha_manifest["table_counts"] == {key: len(rows) for key, rows in snapshot["tables"].items()}
    addon_import = output / f"addon-domain-{name}.sqlite"
    addon_report = convert(ha_archive, addon_import, source="sample-ha-installation",
                           household="sample-household")
    assert addon_report["status"] == "target-readback-verified", addon_report
    assert addon_report["photos"] == 1 and addon_report["containers"] == 1, addon_report
    print("PASS: HA add-on complete ZIP exporter imports to the new domain model")

    staged = transform(recovered, "sample-ha-installation", "sample-household")
    report = reconcile(recovered, staged)
    assert report["box_numbers"] == [42], report
    assert report["legacy_next_box_number"] > 42, report
    assert report["box_placement_quantity"] == 2, report
    assert report["room_placement_quantity"] == 1, report
    assert report["media_rows"] == 1, report

    target = output / f"domain-{name}.sqlite"
    import_report = convert(archive, target, source="sample-ha-installation",
                            household="sample-household")
    assert import_report["status"] == "target-readback-verified", import_report
    assert import_report["containers"] == 1, import_report
    assert import_report["placements"] == 2, import_report
    assert import_report["photos"] == 1, import_report

    print("PASS: new-domain typed import and independent SQL read-back verified")
    print(f"Domain test store: {target}")
    print("PASS: original MariaDB schema initialized and migrated")
    print("PASS: synthetic inventory, box #42 and room-shelf placements preserved")
    print("PASS: all table rows, IDs, references and media hashes reconciled")
    print(f"Archive: {archive}")
    print(f"Rows: {report['source_rows']}; photos: {len(manifest['images'])}")
    print("No production services or Home Assistant data accessed.")


if __name__ == "__main__":
    main()
