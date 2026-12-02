"""Compare all table rows and sequence values after a disposable SQL restore."""
import os
import sys
from pathlib import Path
import pymysql
import pymysql.cursors

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "migration"))
from transform import TABLES

def connect(name, user, password):
    return pymysql.connect(
        host=os.environ["DB_HOST"], port=int(os.environ.get("DB_PORT", "3306")),
        database=name, user=user, password=password,
        charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor)

def main():
    if (os.environ.get("BOXTRACK_ENV") != "local" or
        os.environ.get("BOXTRACK_DEV_FIXTURE") != "1" or
        os.environ.get("DB_HOST") != "127.0.0.1" or
        os.environ.get("DB_NAME") != "box_inventory_dev"):
        raise RuntimeError("Refusing to compare outside the local rehearsal")

    original = connect("box_inventory_dev", os.environ["DB_USER"],
                       os.environ["DB_PASSWORD"])
    restored = connect("box_inventory_restored", "root",
                       os.environ["BOXTRACK_DEV_ROOT_PASSWORD"])
    try:
        with original.cursor() as src, restored.cursor() as dst:
            for table in TABLES:
                src.execute("SELECT * FROM " + table + " ORDER BY id")
                dst.execute("SELECT * FROM " + table + " ORDER BY id")
                if src.fetchall() != dst.fetchall():
                    raise AssertionError("Restored table differs: " + table)
                query = ("SELECT AUTO_INCREMENT FROM information_schema.TABLES "
                         "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s")
                src.execute(query, ("box_inventory_dev", table))
                dst.execute(query, ("box_inventory_restored", table))
                if src.fetchone() != dst.fetchone():
                    raise AssertionError("Restored sequence differs: " + table)
    finally:
        original.close()
        restored.close()
    print("PASS: restored MariaDB rows and next-ID allocation match all 12 tables")

if __name__ == "__main__":
    main()
