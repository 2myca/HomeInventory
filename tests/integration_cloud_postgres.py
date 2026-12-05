"""Synthetic, disposable PostgreSQL tests; never connect to a deployed database."""
import os
import unittest
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg import errors

MIGRATION = Path(__file__).resolve().parents[1] / (
    "services/boxtrack_cloud_api/migrations/0001_inventory.sql"
)
ADMIN = "host=127.0.0.1 port=55433 dbname=boxtrack_cloud_test user=cloud_test password=ci-local-only sslmode=disable"
APP = "host=127.0.0.1 port=55433 dbname=boxtrack_cloud_test user=boxtrack_inventory password=ci-app-only sslmode=disable"
A = UUID("018f0000-0000-7000-8000-000000000001")
B = UUID("018f0000-0000-7000-8000-000000000002")
LOCATION = UUID("018f0000-0000-7000-8000-000000000010")
BOX = UUID("018f0000-0000-7000-8000-000000000011")
ITEM = UUID("018f0000-0000-7000-8000-000000000012")
PLACEMENT = UUID("018f0000-0000-7000-8000-000000000013")
OTHER_LOCATION = UUID("018f0000-0000-7000-8000-000000000020")
OTHER_BOX = UUID("018f0000-0000-7000-8000-000000000021")
OTHER_ITEM = UUID("018f0000-0000-7000-8000-000000000022")
OTHER_PLACEMENT = UUID("018f0000-0000-7000-8000-000000000023")
TABLES = ("locations", "containers", "catalogue_items", "placements")


def scope(conn, group):
    conn.execute("SELECT set_config('boxtrack.group_id', %s, true)", (str(group),))


@unittest.skipUnless(os.environ.get("BOXTRACK_CLOUD_DISPOSABLE_TEST") == "1",
                     "requires dedicated local disposable database")
class CloudPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Fail rather than drop/reuse an existing schema or role.
        with psycopg.connect(ADMIN) as conn:
            conn.execute("CREATE ROLE boxtrack_inventory LOGIN PASSWORD 'ci-app-only' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS")
            conn.execute("CREATE SCHEMA boxtrack_inventory AUTHORIZATION boxtrack_inventory")
            conn.execute("CREATE SCHEMA forbidden_fixture")
            conn.execute("CREATE TABLE forbidden_fixture.secret (value text)")
            conn.execute("REVOKE ALL ON SCHEMA forbidden_fixture FROM PUBLIC")
        with psycopg.connect(APP) as conn:
            conn.execute(MIGRATION.read_text(encoding="utf-8"))
            for group, location, box, item, placement in (
                (A, LOCATION, BOX, ITEM, PLACEMENT),
                (B, OTHER_LOCATION, OTHER_BOX, OTHER_ITEM, OTHER_PLACEMENT),
            ):
                scope(conn, group)
                conn.execute("INSERT INTO boxtrack_inventory.locations (group_id,id,name) VALUES (%s,%s,'Room')", (group, location))
                conn.execute("INSERT INTO boxtrack_inventory.containers (group_id,id,number,location_id) VALUES (%s,%s,1,%s)", (group, box, location))
                conn.execute("INSERT INTO boxtrack_inventory.catalogue_items (group_id,id,name) VALUES (%s,%s,'Sample')", (group, item))
                conn.execute("INSERT INTO boxtrack_inventory.placements (group_id,id,item_id,container_id,quantity) VALUES (%s,%s,%s,%s,1)", (group, placement, item, box))

    def test_application_role_has_no_bypass_or_access_to_other_schema(self):
        with psycopg.connect(APP) as conn:
            self.assertEqual(conn.execute(
                "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname=current_user"
            ).fetchone(), (False, False, False, False))
            self.assertEqual(conn.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid "
                "WHERE n.nspname='boxtrack_inventory' AND c.relkind='r'"
            ).fetchall(), [(True, True)] * 4)
            with self.assertRaises(errors.InsufficientPrivilege):
                conn.execute("SELECT * FROM forbidden_fixture.secret")
            conn.rollback()

    def test_no_scope_or_expired_transaction_has_no_rows(self):
        with psycopg.connect(APP) as conn:
            for table in TABLES:
                self.assertEqual(conn.execute(f"SELECT count(*) FROM boxtrack_inventory.{table}").fetchone()[0], 0)
            scope(conn, A)
            self.assertEqual(conn.execute("SELECT count(*) FROM boxtrack_inventory.locations").fetchone()[0], 1)
            conn.commit()
            for table in TABLES:
                self.assertEqual(conn.execute(f"SELECT count(*) FROM boxtrack_inventory.{table}").fetchone()[0], 0)
            with self.assertRaises(errors.InsufficientPrivilege):
                conn.execute("INSERT INTO boxtrack_inventory.locations (group_id,id,name) VALUES (%s,%s,'Denied')", (A, OTHER_LOCATION))
            conn.rollback()

    def test_unfiltered_reads_and_writes_are_group_scoped(self):
        with psycopg.connect(APP) as conn:
            for group in (A, B):
                scope(conn, group)
                for table in TABLES:
                    self.assertEqual(conn.execute(f"SELECT group_id FROM boxtrack_inventory.{table}").fetchall(), [(group,)])
            scope(conn, A)
            self.assertEqual(conn.execute("SELECT id FROM boxtrack_inventory.containers WHERE id=%s", (OTHER_BOX,)).fetchall(), [])
            self.assertEqual(conn.execute("UPDATE boxtrack_inventory.containers SET label='Denied' WHERE group_id=%s", (B,)).rowcount, 0)
            self.assertEqual(conn.execute("DELETE FROM boxtrack_inventory.placements WHERE group_id=%s", (B,)).rowcount, 0)
            with self.assertRaises(errors.InsufficientPrivilege):
                conn.execute("INSERT INTO boxtrack_inventory.locations (group_id,id,name) VALUES (%s,%s,'Denied')", (B, LOCATION))
            conn.rollback()

    def test_cross_group_references_fail_even_when_parent_exists(self):
        statements = (
            ("INSERT INTO boxtrack_inventory.locations (group_id,id,name,parent_id) VALUES (%s,%s,'Child',%s)", (A, OTHER_LOCATION, OTHER_LOCATION)),
            ("UPDATE boxtrack_inventory.locations SET parent_id=%s WHERE group_id=%s AND id=%s", (OTHER_LOCATION, A, LOCATION)),
            ("UPDATE boxtrack_inventory.containers SET location_id=%s WHERE group_id=%s AND id=%s", (OTHER_LOCATION, A, BOX)),
            ("UPDATE boxtrack_inventory.placements SET item_id=%s WHERE group_id=%s AND id=%s", (OTHER_ITEM, A, PLACEMENT)),
            ("UPDATE boxtrack_inventory.placements SET container_id=%s WHERE group_id=%s AND id=%s", (OTHER_BOX, A, PLACEMENT)),
            ("UPDATE boxtrack_inventory.placements SET location_id=%s WHERE group_id=%s AND id=%s", (OTHER_LOCATION, A, PLACEMENT)),
        )
        # The first insert uses a distinct child ID; self-parenting is covered separately.
        for sql, params in statements[1:]:
            with self.subTest(sql=sql), psycopg.connect(APP) as conn:
                scope(conn, A)
                with self.assertRaises(errors.ForeignKeyViolation):
                    conn.execute(sql, params)
                conn.rollback()
        with psycopg.connect(APP) as conn:
            scope(conn, A)
            with self.assertRaises(errors.ForeignKeyViolation):
                conn.execute(statements[0][0], (A, UUID("018f0000-0000-7000-8000-000000000030"), OTHER_LOCATION))
            conn.rollback()

    def test_inventory_constraints_and_uuidv7(self):
        with psycopg.connect(APP) as conn:
            scope(conn, A)
            with self.assertRaises(errors.UniqueViolation):
                conn.execute("INSERT INTO boxtrack_inventory.containers (group_id,id,number) VALUES (%s,%s,1)", (A, OTHER_BOX))
            conn.rollback()
            scope(conn, A)
            with self.assertRaises(errors.CheckViolation):
                conn.execute("UPDATE boxtrack_inventory.placements SET quantity=-1 WHERE id=%s", (PLACEMENT,))
            conn.rollback()
            scope(conn, A)
            with self.assertRaises(errors.CheckViolation):
                conn.execute("UPDATE boxtrack_inventory.locations SET parent_id=id WHERE id=%s", (LOCATION,))
            conn.rollback()
            invalid = UUID("018f0000-0000-4000-8000-000000000099")
            scope(conn, invalid)
            with self.assertRaises(errors.CheckViolation):
                conn.execute("INSERT INTO boxtrack_inventory.locations (group_id,id,name) VALUES (%s,%s,'Invalid')", (invalid, LOCATION))
            conn.rollback()


if __name__ == "__main__":
    unittest.main()
