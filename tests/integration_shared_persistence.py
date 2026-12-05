"""Same synthetic inventory contract on real MariaDB and PostgreSQL."""
import os
import unittest
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.orm import Session

from services.boxtrack_persistence.database import inventory_session, make_engine
from services.boxtrack_persistence.inventory import InventoryReader
from services.boxtrack_persistence.migrate import upgrade
from services.boxtrack_persistence.models import CatalogueItem, Container, Location, Placement

A = UUID("018f0000-0000-7000-8000-000000000001")
B = UUID("018f0000-0000-7000-8000-000000000002")


def identifier(n):
    return UUID(f"018f0000-0000-7000-8000-{n:012d}")


@unittest.skipUnless(os.getenv("BOXTRACK_PERSISTENCE_CI") == "1", "disposable CI only")
class PersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dialect = os.environ["BOXTRACK_TEST_DATABASE"]
        if dialect == "postgresql":
            # Test provisioner only; production provisioning belongs to GroundCore.
            from sqlalchemy import create_engine
            admin = create_engine("postgresql+psycopg://cloud_test:ci-local-only@127.0.0.1:55433/boxtrack_cloud_test")
            with admin.begin() as conn:
                conn.execute(text("CREATE ROLE boxtrack_inventory LOGIN PASSWORD 'ci-app-only' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"))
                conn.execute(text("CREATE SCHEMA boxtrack_inventory AUTHORIZATION boxtrack_inventory"))
                conn.execute(text("CREATE SCHEMA forbidden_fixture"))
                conn.execute(text("CREATE TABLE forbidden_fixture.secret(value text)"))
                conn.execute(text("REVOKE ALL ON SCHEMA forbidden_fixture FROM PUBLIC"))
            admin.dispose()
            url = "postgresql+psycopg://boxtrack_inventory:ci-app-only@127.0.0.1:55433/boxtrack_cloud_test"
        elif dialect == "mariadb":
            url = "mariadb+pymysql://boxtrack_inventory:ci-app-only@127.0.0.1:55434/boxtrack_inventory?charset=utf8mb4"
        else:
            raise ValueError("Unsupported disposable database")
        cls.engine = make_engine(url)
        cls.postgres = dialect == "postgresql"
        upgrade(cls.engine)
        upgrade(cls.engine)  # Alembic revision makes upgrade repeatable.
        for group, offset in ((A, 10), (B, 20)):
            with inventory_session(cls.engine, authorized_group_id=group) as session:
                session.add(Location(group_id=group, id=identifier(offset), name="Room"))
                session.flush()
                session.add(Container(group_id=group, id=identifier(offset+1), number=1, location_id=identifier(offset)))
                session.add(CatalogueItem(group_id=group, id=identifier(offset+2), name="Item"))
                session.flush()
                session.add(Placement(group_id=group, id=identifier(offset+3), item_id=identifier(offset+2),
                                      container_id=identifier(offset+1), quantity=1))

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def test_read_operations_scope_each_household_and_reject_unscoped_session(self):
        with Session(self.engine) as raw:
            with self.assertRaises(ValueError):
                InventoryReader(raw)
        for group, offset, other in ((A, 10, 20), (B, 20, 10)):
            with inventory_session(self.engine, authorized_group_id=group) as session:
                reader = InventoryReader(session)
                self.assertEqual([r.id for r in reader.locations()], [identifier(offset)])
                self.assertEqual([r.id for r in reader.containers()], [identifier(offset+1)])
                self.assertEqual([r.id for r in reader.catalogue_items()], [identifier(offset+2)])
                self.assertEqual([r.id for r in reader.container_placements(identifier(offset+1))], [identifier(offset+3)])
                self.assertIsNone(reader.container(identifier(other+1)))
                self.assertEqual(reader.container_placements(identifier(other+1)), [])
            with self.assertRaises(RuntimeError):
                reader.locations()

    def assert_constraint_violation(self, operation, *, kind):
        """Check the actual database diagnostic, not just its exception wrapper.

        PyMySQL maps MariaDB CHECK error 4025 to OperationalError. Other
        operational errors (lost connection, syntax, permissions) must fail.
        """
        postgres_codes = {"check": "23514", "foreign_key": "23503", "unique": "23505"}
        mariadb_codes = {"check": 4025, "foreign_key": 1452, "unique": 1062}
        expected = IntegrityError if self.postgres or kind != "check" else OperationalError
        with self.assertRaises(expected) as caught:
            operation()
        original = caught.exception.orig
        if self.postgres:
            self.assertEqual(original.sqlstate, postgres_codes[kind])
        else:
            self.assertEqual(original.args[0], mariadb_codes[kind])

    def test_constraints_and_cross_group_foreign_keys(self):
        candidates = (
            ("foreign_key", Location(group_id=A, id=identifier(30), name="Child", parent_id=identifier(20))),
            ("check", Location(group_id=A, id=identifier(30), name="Self", parent_id=identifier(30))),
            ("foreign_key", Container(group_id=A, id=identifier(31), number=2, location_id=identifier(20))),
            ("unique", Container(group_id=A, id=identifier(31), number=1)),
            ("check", Container(group_id=A, id=identifier(31), number=0)),
            ("foreign_key", Placement(group_id=A, id=identifier(32), item_id=identifier(22), quantity=1)),
            ("foreign_key", Placement(group_id=A, id=identifier(32), item_id=identifier(12), container_id=identifier(21), quantity=1)),
            ("foreign_key", Placement(group_id=A, id=identifier(32), item_id=identifier(12), location_id=identifier(20), quantity=1)),
            ("check", Placement(group_id=A, id=identifier(32), item_id=identifier(12), quantity=-1)),
        )
        for kind, candidate in candidates:
            with self.subTest(model=type(candidate).__name__, constraint=kind):
                def insert_candidate():
                    with inventory_session(self.engine, authorized_group_id=A) as session:
                        session.add(candidate)
                        session.flush()

                self.assert_constraint_violation(insert_candidate, kind=kind)

    def test_database_rejects_non_uuidv7_group_even_without_application_validation(self):
        invalid = UUID("018f0000-0000-4000-8000-000000000099")

        def insert_invalid():
            with Session(self.engine) as session, session.begin():
                if self.postgres:
                    # Set the same invalid group only in this isolated test to
                    # exercise the CHECK rather than the preceding RLS policy.
                    session.execute(text("SELECT set_config('boxtrack.group_id', :group_id, true)"),
                                    {"group_id": str(invalid)})
                session.add(Location(group_id=invalid, id=identifier(30), name="Invalid"))
                session.flush()

        self.assert_constraint_violation(insert_invalid, kind="check")

    def test_rollback_and_uuidv7_validation(self):
        invalid = UUID("018f0000-0000-4000-8000-000000000099")
        with self.assertRaises(ValueError):
            with inventory_session(self.engine, authorized_group_id=invalid):
                pass
        with self.assertRaises(RuntimeError):
            with inventory_session(self.engine, authorized_group_id=A) as session:
                session.add(Location(group_id=A, id=identifier(30), name="Rollback"))
                session.flush()
                raise RuntimeError("rollback")
        with inventory_session(self.engine, authorized_group_id=A) as session:
            self.assertEqual(len(InventoryReader(session).locations()), 1)

    def test_postgres_rls_extra_defense(self):
        if not self.postgres:
            self.skipTest("MariaDB does not implement PostgreSQL RLS")
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")).one(), (False, False))
            self.assertEqual(conn.execute(text("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid WHERE n.nspname='boxtrack_inventory' AND relrowsecurity AND relforcerowsecurity")).scalar_one(), 4)
            self.assertEqual(conn.execute(select(func.count()).select_from(Location)).scalar_one(), 0)
            with self.assertRaises(DBAPIError):
                conn.execute(text("SELECT * FROM forbidden_fixture.secret"))
            conn.rollback()
        with inventory_session(self.engine, authorized_group_id=A) as session:
            for model in (Location, Container, CatalogueItem, Placement):
                self.assertEqual(session.scalars(select(model.group_id)).all(), [A])
            self.assertEqual(session.execute(text("UPDATE boxtrack_inventory.containers SET label='Denied' WHERE group_id=:group"), {"group": B}).rowcount, 0)
            self.assertEqual(session.execute(text("DELETE FROM boxtrack_inventory.placements WHERE group_id=:group"), {"group": B}).rowcount, 0)
        with self.assertRaises(DBAPIError):
            with inventory_session(self.engine, authorized_group_id=A) as session:
                session.add(Location(group_id=B, id=identifier(30), name="Denied"))
                session.flush()
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(select(func.count()).select_from(Location)).scalar_one(), 0)
