"""PostgreSQL staging integration tests. Run only against disposable loopback DB.

These tests deliberately never use the user's HA export or hosted services.
"""
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "domain"))
sys.path.insert(0, str(ROOT / "tools" / "migration"))
sys.path.insert(0, str(ROOT / "tests"))

from postgres_stage import SCHEMA, require_connection_settings, stage_archive
from postgres_audit import audit_committed
from legacy_box_resolver import (VerifiedInventoryReader, LegacyBoxDenied,
                                 resolve_printed_box, parse_legacy_box_query)
from snapshot import save_archive
from transform import MigrationError
from test_domain_import import sample


@unittest.skipUnless(os.environ.get("BOXTRACK_POSTGRES_TEST_DSN"), "Disposable test DB required")
class PostgreSQLStagingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dsn = os.environ["BOXTRACK_POSTGRES_TEST_DSN"]
        require_connection_settings(cls.dsn, local_test=True)
        with psycopg.connect(cls.dsn) as db:
            for statement in SCHEMA.strip().split(";"):
                if statement.strip():
                    db.execute(statement)

    def setUp(self):
        with psycopg.connect(self.dsn) as db:
            for table in ("asset", "allocator", "box_number_map", "source_row", "batch"):
                db.execute("DELETE FROM boxtrack_migration." + table)

    def create_archive(self, folder, data=None):
        root = Path(folder)
        (root / "test.png").write_bytes(b"synthetic-image")
        archive = root / "snapshot.zip"
        save_archive(data or sample(), root, archive)
        return archive

    def test_import_and_replay(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                result = stage_archive(db, archive, installation="synthetic-A", household="H1")
                self.assertEqual(result["status"], "verified-staging")
                self.assertEqual(result["source_rows"], 12)
                self.assertEqual(result["photos"], 1)
            with psycopg.connect(self.dsn) as db:
                replay = stage_archive(db, archive, installation="synthetic-A", household="H1")
                self.assertEqual(replay["status"], "verified-idempotent-replay")
                self.assertFalse(replay["cutover_approved"])
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM boxtrack_migration.source_row").fetchone()[0], 12)
                self.assertEqual(db.execute(
                    "SELECT next_id FROM boxtrack_migration.allocator "
                    "WHERE table_name='box_number_seq'").fetchone()[0], 43)
                self.assertEqual(db.execute(
                    "SELECT household_id FROM boxtrack_migration.batch").fetchone()[0], "H1")

    def test_household_reassignment_and_different_archive_are_rejected(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                stage_archive(db, archive, installation="synthetic-B", household="H1")
            with psycopg.connect(self.dsn) as db:
                with self.assertRaisesRegex(MigrationError, "conflicts"):
                    stage_archive(db, archive, installation="synthetic-B", household="H2")
            with TemporaryDirectory() as other:
                otherdata = sample()
                otherdata["tables"]["boxes"][0]["label"] = "Changed"
                changed = self.create_archive(other, otherdata)
                with psycopg.connect(self.dsn) as db:
                    with self.assertRaisesRegex(MigrationError, "conflicts"):
                        stage_archive(db, changed, installation="synthetic-B", household="H1")
            with psycopg.connect(self.dsn) as db:
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM boxtrack_migration.batch").fetchone()[0], 1)

    def test_two_installations_can_coexist_without_cross_household_rows(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                stage_archive(db, archive, installation="source-one", household="H1")
                stage_archive(db, archive, installation="source-two", household="H2")
            with psycopg.connect(self.dsn) as db:
                batches = dict(db.execute(
                    "SELECT source_installation,household_id FROM boxtrack_migration.batch"
                ).fetchall())
                self.assertEqual(batches, {"source-one": "H1", "source-two": "H2"})
                for installation, household in batches.items():
                    self.assertEqual(db.execute(
                        "SELECT COUNT(*) FROM boxtrack_migration.source_row "
                        "WHERE source_installation=%s AND household_id=%s",
                        (installation, household),
                    ).fetchone()[0], 12)
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM boxtrack_migration.asset").fetchone()[0], 2)

    def audited(self, archive, *, installation="audited-source", household="H1"):
        # A fresh connection and an explicitly read-only transaction enforce
        # that audit works after a commit and cannot silently repair data.
        with psycopg.connect(self.dsn, autocommit=True) as db:
            with db.transaction():
                db.execute("SET TRANSACTION READ ONLY")
                return audit_committed(db, archive,
                                       installation=installation, household=household)

    def test_post_commit_audit_and_printed_number_map(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                stage_archive(db, archive, installation="audited-source", household="H1")
            report = self.audited(archive)
            self.assertEqual(report["source_rows"], 12)
            self.assertEqual(report["printed_box_numbers"], 1)
            self.assertEqual(report["photos"], 1)
            self.assertFalse(report["cutover_approved"])
            self.assertFalse(report["hosted_domain_activated"])
            with psycopg.connect(self.dsn) as db:
                row = db.execute(
                    "SELECT legacy_box_number,household_id FROM "
                    "boxtrack_migration.box_number_map"
                ).fetchone()
                self.assertEqual(row, (42, "H1"))

    def test_audit_rejects_changed_box_number_map_after_commit(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                stage_archive(db, archive, installation="audited-source", household="H1")
            with psycopg.connect(self.dsn) as db:
                db.execute(
                    "UPDATE boxtrack_migration.box_number_map "
                    "SET legacy_box_number=99"
                )
            with self.assertRaisesRegex(MigrationError, "box-number map"):
                self.audited(archive)

    def test_post_commit_audit_catches_tampered_source_or_media(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                stage_archive(db, archive, installation="audited-source", household="H1")
            with psycopg.connect(self.dsn) as db:
                db.execute(
                    "UPDATE boxtrack_migration.source_row SET kind='tampered' "
                    "WHERE source_table='boxes'"
                )
            with self.assertRaisesRegex(MigrationError, "read-back mismatch"):
                self.audited(archive)
            with psycopg.connect(self.dsn) as db:
                db.execute(
                    "UPDATE boxtrack_migration.source_row SET kind='container' "
                    "WHERE source_table='boxes'"
                )
                db.execute("UPDATE boxtrack_migration.asset SET contents=%s",
                           (b"corrupted-media",))
            with self.assertRaisesRegex(MigrationError, "media bytes"):
                self.audited(archive)

    def test_audit_rejects_household_and_zip_mismatch(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                stage_archive(db, archive, installation="audited-source", household="H1")
            with self.assertRaisesRegex(MigrationError, "does not match"):
                self.audited(archive, household="other-household")
            changed = sample()
            changed["tables"]["boxes"][0]["label"] = "Another description"
            with TemporaryDirectory() as folder2:
                different = self.create_archive(folder2, changed)
                with self.assertRaisesRegex(MigrationError, "does not match"):
                    self.audited(different)

    def test_staging_replay_rejects_qr_mapping_tamper(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                stage_archive(db, archive, installation="audited-source", household="H1")
            with psycopg.connect(self.dsn) as db:
                db.execute("DELETE FROM boxtrack_migration.box_number_map")
            with psycopg.connect(self.dsn) as db:
                with self.assertRaisesRegex(MigrationError, "box-number map"):
                    stage_archive(db, archive, installation="audited-source", household="H1")

    def test_legacy_qr_query_parser_rejects_ambiguity(self):
        self.assertEqual(parse_legacy_box_query("?box=42"), 42)
        self.assertEqual(parse_legacy_box_query("?box=9223372036854775807"),
                         9223372036854775807)
        for invalid in ("", "box=42", "?box=", "?box=0", "?box=042",
                        "?box=-1", "?box=+1", "?box=42&box=42",
                        "?box=42&household=H1", "?box=%34%32", "?box= 42",
                        "?BOX=42", "?box=42#fragment", "?box=99999999999999999999999"):
            with self.subTest(invalid=invalid):
                self.assertIsNone(parse_legacy_box_query(invalid))

    def test_legacy_resolution_requires_verified_household_permission(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                stage_archive(db, archive, installation="legacy-install", household="H1")
            approved = VerifiedInventoryReader(
                household_id="H1", allowed_source_installations=frozenset({"legacy-install"}),
                can_view_inventory=True,
            )
            with psycopg.connect(self.dsn) as db:
                container_id = resolve_printed_box(
                    db, source_installation="legacy-install",
                    number=42, decision=approved,
                )
                self.assertEqual(container_id, db.execute(
                    "SELECT id::text FROM boxtrack_migration.source_row "
                    "WHERE source_table='boxes'"
                ).fetchone()[0])
                self.assertIsNone(resolve_printed_box(
                    db, source_installation="legacy-install",
                    number=99, decision=approved,
                ))
                self.assertIsNone(resolve_printed_box(
                    db, source_installation="legacy-install",
                    number=True, decision=approved,
                ))
                # A valid decision for a different household must not
                # reveal whether another household owns this box number.
                self.assertIsNone(resolve_printed_box(
                    db, source_installation="legacy-install", number=42,
                    decision=VerifiedInventoryReader(
                        "H2", frozenset({"legacy-install"}), True),
                ))
                for unauthorized in (
                    VerifiedInventoryReader("H1", frozenset({"other-install"}), True),
                    VerifiedInventoryReader("H1", frozenset({"legacy-install"}), False),
                    VerifiedInventoryReader("", frozenset({"legacy-install"}), True),
                ):
                    with self.assertRaises(LegacyBoxDenied):
                        resolve_printed_box(
                            db, source_installation="legacy-install",
                            number=42, decision=unauthorized,
                        )
                with self.assertRaises(LegacyBoxDenied):
                    resolve_printed_box(
                        db, source_installation="legacy-install",
                        number=42, decision={"household_id": "H1"},
                    )

    def test_legacy_resolution_fails_on_corrupt_map_or_deleted_source(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                stage_archive(db, archive, installation="legacy-install", household="H1")
            approved = VerifiedInventoryReader(
                "H1", frozenset({"legacy-install"}), True,
            )
            with psycopg.connect(self.dsn) as db:
                db.execute("UPDATE boxtrack_migration.box_number_map "
                           "SET container_id=%s",
                           ("00000000-0000-0000-0000-000000000001",))
            with psycopg.connect(self.dsn) as db:
                self.assertIsNone(resolve_printed_box(
                    db, source_installation="legacy-install",
                    number=42, decision=approved,
                ))

    def test_missing_foreign_key_aborts_without_committing_rows(self):
        with TemporaryDirectory() as folder:
            bad = sample()
            bad["tables"]["box_items"][0]["item_id"] = 999
            archive = self.create_archive(folder, bad)
            with psycopg.connect(self.dsn) as db:
                with self.assertRaises(MigrationError):
                    stage_archive(db, archive, installation="synthetic-C", household="H1")
            with psycopg.connect(self.dsn) as db:
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM boxtrack_migration.batch").fetchone()[0], 0)

    def test_changed_media_fails_replay_verification(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                stage_archive(db, archive, installation="synthetic-D", household="H1")
            with psycopg.connect(self.dsn) as db:
                db.execute("UPDATE boxtrack_migration.asset SET contents=%s", (b"corrupt",))
            with psycopg.connect(self.dsn) as db:
                with self.assertRaisesRegex(MigrationError, "media bytes"):
                    stage_archive(db, archive, installation="synthetic-D", household="H1")

    def test_failed_post_write_verification_rolls_back_entire_batch(self):
        with TemporaryDirectory() as folder:
            archive = self.create_archive(folder)
            with psycopg.connect(self.dsn) as db:
                with patch("postgres_stage.verify_rows",
                           side_effect=MigrationError("simulated target readback failure")):
                    with self.assertRaisesRegex(MigrationError, "simulated"):
                        stage_archive(db, archive, installation="synthetic-rollback",
                                      household="H1")
            with psycopg.connect(self.dsn) as db:
                for table in ("batch", "source_row", "asset", "allocator", "box_number_map"):
                    self.assertEqual(db.execute(
                        "SELECT COUNT(*) FROM boxtrack_migration." + table).fetchone()[0], 0)

    def test_empty_optional_tables_and_exact_household_scope(self):
        with TemporaryDirectory() as folder:
            data = sample()
            for table in ("item_metadata", "credit_cards", "storage_lockers",
                          "wizard_sessions", "room_items"):
                data["tables"][table] = []
            archive = self.create_archive(folder, data)
            with psycopg.connect(self.dsn) as db:
                result = stage_archive(db, archive, installation="synthetic-E", household="H1")
                self.assertEqual(result["source_rows"], 7)
                self.assertEqual(db.execute(
                    "SELECT COUNT(*) FROM boxtrack_migration.source_row "
                    "WHERE household_id <> 'H1'").fetchone()[0], 0)

    def test_connection_policy_rejects_remote_insecure_and_missing(self):
        with self.assertRaisesRegex(MigrationError, "required"):
            require_connection_settings("", False)
        with self.assertRaisesRegex(MigrationError, "verify-full"):
            require_connection_settings(self.dsn, False)
        with self.assertRaisesRegex(MigrationError, "loopback"):
            require_connection_settings(
                "host=db.example.com dbname=boxtrack user=operator sslmode=disable", True
            )


if __name__ == "__main__":
    unittest.main()
