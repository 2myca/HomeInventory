"""Same synthetic inventory contract on real MariaDB and PostgreSQL."""
import os
import json
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout, wait
from threading import Barrier, Event, current_thread
from unittest.mock import patch
import unittest
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import event, func, inspect, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from services.boxtrack_application.records import CONTAINER_DETAIL_FIELDS
from services.boxtrack_application.inventory_reads import InventoryReadService, InventoryNotFound, InventoryAccessUnavailable
from services.boxtrack_application.inventory_creates import InventoryCreateService, InventoryWriteForbidden
from services.boxtrack_application.stock_transfers import StockTransferService, StockConflict
from services.boxtrack_application.inventory_updates import (InventoryUpdateService, InventoryVersionMismatch,
                                                               InventoryPreconditionRequired, ContainerRelocationConflict)
from services.boxtrack_persistence.creation_receipts import CreationConflict
from services.boxtrack_persistence.container_numbers import (
    initialize_number_sequence, MAX_BOX_NUMBER, NumberSequenceExhausted,
)
from services.boxtrack_persistence.database import inventory_session, make_engine
from services.boxtrack_persistence.inventory import InventoryReader, Page
from services.boxtrack_persistence.migrate import upgrade
from services.boxtrack_persistence.models import CatalogueItem, Container, Location, Placement, CreationReceipt, ContainerNumberSequence, InventoryActivity

A = UUID("018f0000-0000-7000-8000-000000000001")
B = UUID("018f0000-0000-7000-8000-000000000002")


def identifier(n):
    return UUID(f"018f0000-0000-7000-8000-{n:012d}")


SETTINGS_AT_0040 = identifier(995)
# Settings saved at 0041: currency, online lookup and version.
SETTINGS_AT_0041 = {identifier(990): ("CAD", False, 2), identifier(991): ("JPY", True, 1),
                    identifier(992): ("BGN", False, 2_147_483_646)}  # a code that has been withdrawn since


@contextmanager
def migration_fixture_session(engine, group_id):
    """Seed historical schema only in this disposable integration fixture.

    Current application sessions intentionally fail closed on a missing
    admission table. Do not add a runtime compatibility bypass.
    """
    with Session(engine) as session, session.begin():
        if engine.dialect.name == "postgresql":
            session.execute(text("SELECT set_config('boxtrack.group_id', :group_id, true)"),
                            {"group_id": str(group_id)})
        yield session


@unittest.skipUnless(os.getenv("BOXTRACK_PERSISTENCE_CI") == "1", "disposable CI only")
class PersistenceTests(unittest.TestCase):
    LEGACY_UPC = {
        identifier(970): {
            972: "000123450", 973: "000123450",  # one barcode on two Types
            974: "7", 975: "1" * 64,
            # Never found by the exact barcode reads, so not barcodes now.
            976: " 000123450", 977: "000123450 ", 978: "000123450\n", 979: "ABC-123",
            980: "\uff11\uff12\uff13", 981: "1" * 65, 982: "", 983: None},
        identifier(971): {972: "000123450", 973: "999"}}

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
        upgrade(cls.engine, revision="0001_inventory")
        # Seed pre-version rows using Core inserts without ORM version tracking.

        for group, offset in ((A, 10), (B, 20)):
            with migration_fixture_session(cls.engine, group) as session:
                session.execute(Location.__table__.insert().inline().values(
                    group_id=group, id=identifier(offset), name="Room"))
                session.flush()
                session.execute(Container.__table__.insert().inline().values(
                    group_id=group, id=identifier(offset+1), number=1, location_id=identifier(offset)))
                session.execute(CatalogueItem.__table__.insert().inline().values(
                    group_id=group, id=identifier(offset+2), name="Item"))
                session.flush()
                session.execute(Placement.__table__.insert().inline().values(
                    group_id=group, id=identifier(offset+3), item_id=identifier(offset+2),
                    container_id=identifier(offset+1), quantity=1))

        upgrade(cls.engine, revision="0002_creation_receipts")
        # A real pre-version receipt and row; replay must retain the creation
        # snapshot even after subsequent edits advance the current version.
        import hashlib
        legacy_group, legacy_account = identifier(700), identifier(701)
        original = {"id": str(identifier(702)), "groupId": str(legacy_group),
                    "name": "Original", "upc": None, "category": None}
        payload = {"name": "Original", "upc": None, "category": None}
        digest = lambda value: hashlib.sha256(value.encode()).hexdigest()
        with migration_fixture_session(cls.engine, legacy_group) as session:
            session.execute(CatalogueItem.__table__.insert().inline().values(
                group_id=legacy_group, id=identifier(702), name="Original"))
            session.add(CreationReceipt(group_id=legacy_group, account_id=legacy_account,
                operation="createCatalogueItem", key_digest=digest("legacy"),
                payload_digest=digest(json.dumps(payload, sort_keys=True, separators=(",", ":"))),
                expires_at=9999999999, response=original))
        upgrade(cls.engine, revision="0005_placement_versions")
        # Pre-version container and its old creation receipt.
        box_group, box_account, box_id = identifier(850), identifier(851), identifier(852)
        box_payload = {"label": "Legacy box", "description": None, "locationId": None}
        box_response = {"id": str(box_id), "groupId": str(box_group), "number": 7,
                        **box_payload, "moveStatus": None}
        with migration_fixture_session(cls.engine, box_group) as session:
            session.execute(Container.__table__.insert().inline().values(
                group_id=box_group, id=box_id, number=7, label="Legacy box"))
            session.add(CreationReceipt(group_id=box_group, account_id=box_account,
                operation="createContainer", key_digest=digest("legacy-box"),
                payload_digest=digest(json.dumps(box_payload, sort_keys=True, separators=(",", ":"))),
                expires_at=9999999999, response=box_response))
        upgrade(cls.engine, revision="0006_container_versions")
        upgrade(cls.engine, revision="0007_container_details")
        upgrade(cls.engine, revision="0014_item_photos")
        # Upgrade real legacy photo data on both engines, with identical
        # resource IDs across distinct households to expose missed scoping.
        from io import BytesIO
        from PIL import Image
        from services.boxtrack_persistence.models import ItemPhoto
        for group, color in ((identifier(950), "red"), (identifier(951), "blue")):
            stream = BytesIO()
            Image.new("RGB", (32, 32), color).save(stream, format="JPEG")
            jpeg = stream.getvalue()
            with migration_fixture_session(cls.engine, group) as session:
                session.add(Location(group_id=group, id=identifier(952), name="Legacy room", custom_image=jpeg))
                session.add(Location(group_id=group, id=identifier(954), name="Legacy Garage", gallery_image_id="garage"))
                # Seed at 0014 using only columns present at that revision.
                session.execute(CatalogueItem.__table__.insert().inline().values(
                    group_id=group, id=identifier(953), name="Legacy item"))
                session.flush()
                session.add(ItemPhoto(group_id=group, item_id=identifier(953), slot=4, image=jpeg))
        upgrade(cls.engine, revision="0025_production_events")
        # Synthetic 0025 fixture, using only pre-0026 fields. In addition
        # to earlier legacy receipts, exercise zero and maximum counts.
        from services.boxtrack_persistence.models import ProductionRecipe, RecipeRevision, RecipeComponent
        group = identifier(960)
        with migration_fixture_session(cls.engine, group) as session:
            session.execute(CatalogueItem.__table__.insert().inline().values(
                group_id=group, id=identifier(961), name="Count migration"))
            session.execute(Placement.__table__.insert().inline(), [
                {"group_id": group, "id": identifier(962), "item_id": identifier(961), "quantity": 0},
                {"group_id": group, "id": identifier(963), "item_id": identifier(961), "quantity": 2147483647},
            ])
            session.execute(ProductionRecipe.__table__.insert().inline().values(group_id=group, id=identifier(964)))
            session.execute(RecipeRevision.__table__.insert().values(group_id=group, recipe_id=identifier(964),
                            version=1, name="Count recipe"))
            session.execute(RecipeComponent.__table__.insert().values(group_id=group, recipe_id=identifier(964),
                            recipe_version=1, direction="input", item_id=identifier(961), quantity=2147483647))
        upgrade(cls.engine, revision="0037_packing_sessions")
        cls.tables_at_0037 = set(inspect(cls.engine).get_table_names(schema="boxtrack_inventory"))
        # Barcodes as they exist before 0038; the same IDs in two households.
        for group, codes in cls.LEGACY_UPC.items():
            with migration_fixture_session(cls.engine, group) as session:
                session.execute(CatalogueItem.__table__.insert().inline(), [
                    {"group_id": group, "id": identifier(number), "name": "Legacy barcode", "upc": upc}
                    for number, upc in codes.items()])
        upgrade(cls.engine, revision="0040_household_settings")
        # Settings that a household saved before online lookup existed, with its receipt.
        from sqlalchemy import Boolean, Integer, String, column, table
        from services.boxtrack_persistence.models import UUID_TYPE
        # The table as it was before 0042, when the settings were its columns.
        settings = table("household_settings", column("group_id", UUID_TYPE), column("version", Integer), schema="boxtrack_inventory")
        settings.append_column(column("default_currency", String))
        with migration_fixture_session(cls.engine, SETTINGS_AT_0040) as session:
            session.execute(settings.insert().values(group_id=SETTINGS_AT_0040, default_currency="USD", version=2))
            session.add(CreationReceipt(group_id=SETTINGS_AT_0040, account_id=identifier(996), operation="updateHouseholdSettings",
                key_digest=digest("before-0041"), expires_at=9999999999, response={"defaultCurrency": "USD", "version": 2},
                payload_digest=digest(json.dumps({"expectedVersion": 1, "defaultCurrency": "USD"}, sort_keys=True, separators=(",", ":")))))
        upgrade(cls.engine, revision="0041_barcode_lookup")
        settings.append_column(column("online_lookup", Boolean))
        for group, (currency, online, version) in SETTINGS_AT_0041.items():
            with migration_fixture_session(cls.engine, group) as session:
                session.execute(settings.insert().values(group_id=group, default_currency=currency, online_lookup=online, version=version))
        upgrade(cls.engine)
        upgrade(cls.engine)  # Alembic revision makes upgrade repeatable.

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()

    def test_quantity_contract_marker_blocks_all_current_transactions_and_replay(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.database import QuantityContractRequired
        from services.boxtrack_persistence.models import QuantityContractGate, QuantityHouseholdMode
        group, other, account = (uuid7() for _ in range(3))
        scope = {"account_id": account, "group_id": group}
        creates = InventoryCreateService(self.engine, check_access=lambda *_: True,
                                         check_permission=lambda *_: True)
        reads = InventoryReadService(self.engine, check_access=lambda *_: True)
        payload = {"name": "Compatibility fixture"}
        original = creates.create_catalogue_item(payload, **scope, idempotency_key="old")
        with migration_fixture_session(self.engine, group) as session:
            self.assertEqual(session.scalar(select(QuantityContractGate.singleton).with_for_update()), 1)
            session.add(QuantityHouseholdMode(group_id=group, minimum_contract=2))
        try:
            with self.assertRaises(QuantityContractRequired):
                reads.catalogue_items(**scope)
            with self.assertRaises(QuantityContractRequired):
                creates.create_catalogue_item(payload, **scope, idempotency_key="old")
            with self.assertRaises(QuantityContractRequired):
                creates.create_catalogue_item({"name": "Must not create"}, **scope, idempotency_key="new")
            with self.assertRaises(QuantityContractRequired):
                with inventory_session(self.engine, authorized_group_id=group):
                    self.fail("Marked household must not enter the transaction")
            self.assertEqual(reads.catalogue_items(account_id=account, group_id=other).total_count, 0)
            with migration_fixture_session(self.engine, other) as session:
                if self.postgres:
                    self.assertIsNone(session.get(QuantityHouseholdMode, group))
            with migration_fixture_session(self.engine, group) as session:
                self.assertEqual(session.scalar(select(func.count()).select_from(CatalogueItem).where(
                    CatalogueItem.group_id == group)), 1)
                self.assertEqual(session.scalar(select(func.count()).select_from(CreationReceipt).where(
                    CreationReceipt.group_id == group)), 1)
        finally:
            # Test fixture cleanup only. Real activated households must
            # never return to count mode without a verified backup restore.
            with migration_fixture_session(self.engine, group) as session:
                session.scalar(select(QuantityContractGate.singleton).with_for_update())
                session.delete(session.get(QuantityHouseholdMode, group))
        self.assertEqual(creates.create_catalogue_item(payload, **scope, idempotency_key="old"), original)

    def test_dormant_cost_persistence_and_admission(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, StockAcquisition, PlacementCostState,
            PlacementCostComponent, StockLot, QuantityContractGate,
        )
        from services.boxtrack_persistence.database import QuantityContractRequired
        group, other, account, item, lot, placement = (uuid7() for _ in range(6))
        creates = InventoryCreateService(self.engine, check_access=lambda *_: True,
                                         check_permission=lambda *_: True)
        scope = {"account_id": account, "group_id": group}
        creates.create_catalogue_item({"name": "Existing uncosted"}, **scope, idempotency_key="before-cost")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(CostHouseholdMode).where(
                CostHouseholdMode.group_id == group)), 0)
            session.add(CatalogueItem(group_id=group, id=item, name="Cost fixture"))
            session.flush()
            session.add(StockLot(group_id=group, id=lot, item_id=item))
            session.flush()
            session.add(Placement(group_id=group, id=placement, item_id=item, lot_id=lot, quantity=3))

        def add_acquisition(**override):
            fields = dict(group_id=group, lot_id=lot, item_id=item, quantity=Decimal("3"),
                          quantity_unit="count", amount=Decimal("0"), currency="CAD")
            fields.update(override)
            with migration_fixture_session(self.engine, group) as session:
                session.add(StockAcquisition(**fields))
                session.flush()

        self.assert_constraint_violation(add_acquisition, kind="foreign_key")
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=group, minimum_contract=1))
        for contract in (1, 2):
            with self.assertRaises(QuantityContractRequired):
                with inventory_session(self.engine, authorized_group_id=group, quantity_contract=contract):
                    self.fail("No current cost-aware contract")
        with self.assertRaises(QuantityContractRequired):
            creates.create_catalogue_item({"name": "Existing uncosted"}, **scope, idempotency_key="before-cost")
        with inventory_session(self.engine, authorized_group_id=other) as session:
            self.assertIsNone(session.get(CostHouseholdMode, (other,)))
            if self.postgres:
                self.assertIsNone(session.get(CostHouseholdMode, (group,)))

        for fields, kind in [
            ({"currency": None}, "check"),
            ({"amount": None}, "check"),
            ({"currency": "cad"}, "check"),
            ({"quantity": Decimal("1.5")}, "check"),
            ({"quantity_unit": "g"}, "foreign_key"),
            ({"lot_id": uuid7()}, "foreign_key"),
        ]:
            with self.subTest(fields=fields):
                self.assert_constraint_violation(lambda: add_acquisition(**fields), kind=kind)
        add_acquisition()
        self.assert_constraint_violation(add_acquisition, kind="unique")
        with migration_fixture_session(self.engine, group) as session:
            session.add(PlacementCostState(group_id=group, placement_id=placement, incomplete=1))
            session.flush()
            session.add_all([
                PlacementCostComponent(group_id=group, placement_id=placement,
                                       currency="CAD", amount=Decimal("0.0000")),
                PlacementCostComponent(group_id=group, placement_id=placement,
                                       currency="USD", amount=Decimal("999999999999999999999999.9999")),
            ])
        with migration_fixture_session(self.engine, group) as session:
            acquisition = session.get(StockAcquisition, (group, lot))
            self.assertEqual(acquisition.amount, Decimal("0.0000"))
            self.assertEqual(acquisition.currency, "CAD")
            self.assertEqual(acquisition.quantity, Decimal("3.000000"))
            self.assertEqual(session.get(PlacementCostState, (group, placement)).incomplete, 1)
            self.assertEqual(session.get(PlacementCostComponent, (group, placement, "USD")).amount,
                             Decimal("999999999999999999999999.9999"))
            self.assertEqual(session.get(Placement, (group, placement)).quantity, 3)
        if self.postgres:
            with migration_fixture_session(self.engine, other) as session:
                self.assertIsNone(session.get(StockAcquisition, (group, lot)))
                self.assertIsNone(session.get(PlacementCostState, (group, placement)))
                self.assertIsNone(session.get(PlacementCostComponent, (group, placement, "USD")))
        # Fixture is deliberately left marked; no production unmark path.

    def test_cost_media_privacy_and_stock_preservation(self):
        import base64
        from io import BytesIO
        from PIL import Image
        from uuid6 import uuid7
        from services.boxtrack_application.shared_media import SharedMediaService
        from services.boxtrack_application.cost_media import CostSharedMediaService, CostLegacyMediaService
        from services.boxtrack_application.stock_acquisition import StockAcquisitionService
        from services.boxtrack_application.cost_stock import locked_remaining_cost
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityContractGate, MaterialCostOperation, RecentView,
        )
        group, foreign, owner, peer, outsider, item, room = (uuid7() for _ in range(7))
        scope = {"group_id": group, "account_id": owner}
        other = {"group_id": group, "account_id": peer}
        allowed = {(owner, group), (peer, group), (outsider, foreign)}
        access = unittest.mock.Mock(side_effect=lambda a, g: (a, g) in allowed)
        permission = unittest.mock.Mock(return_value=True)
        config = dict(check_access=access, check_permission=permission)
        media = CostSharedMediaService(self.engine, **config)
        legacy = CostLegacyMediaService(self.engine, **config)
        old = SharedMediaService(self.engine, **config, canonical_quantities=True)
        for household in (group, foreign):
            with inventory_session(self.engine, authorized_group_id=household) as session:
                session.add_all([CatalogueItem(group_id=household, id=item, name="Fixture"),
                                 Location(group_id=household, id=room, name="Garage")])
            with migration_fixture_session(self.engine, household) as session:
                session.scalar(select(QuantityContractGate.singleton).with_for_update())
                if household == foreign:
                    session.add(CostHouseholdMode(group_id=household, minimum_contract=1))
        with self.assertRaises(QuantityContractRequired):
            media.list(**scope, page=1, page_size=50)
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=group, minimum_contract=1))
        acquired = StockAcquisitionService(self.engine, **config).acquire({
            "itemId": str(item), "quantity": {"amount": "2", "unit": "count"},
            "containerId": None, "locationId": str(room), "purpose": "household",
            "batchCode": None, "producedOn": None, "expiresOn": None,
            "purchaseDate": None, "store": None, "reference": None,
            "amount": "12.3456", "currency": "CAD"}, **scope, idempotency_key="media-stock")
        placement = UUID(acquired["placementId"])
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            before = locked_remaining_cost(session, group_id=group, placement_id=placement)
            version = session.get(CatalogueItem, (group, item)).version
            session.add(RecentView(group_id=group, account_id=owner, kind="catalogue",
                                   resource_id=item, viewed_at_ms=1))
        stream = BytesIO()
        Image.new("RGB", (32, 32), "red").save(stream, format="PNG")
        data = base64.b64encode(stream.getvalue()).decode("ascii")
        upload = {"action": "upload", "title": "Shared photo", "image": data}
        with patch("services.boxtrack_application.shared_media.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                media.change("item", item, upload, **scope, expected_version=version)
        self.assertEqual(media.gallery("item", item, **scope, page=1, page_size=50)[1].total_count, 0)
        public = media.change("item", item, upload, **scope, expected_version=version)
        secret = media.change("item", item, {**upload, "title": "Private", "visibility": "private"},
                              **scope, expected_version=public["version"])
        self.assertEqual(secret["version"], public["version"])
        for denied in (other, {"group_id": foreign, "account_id": outsider}):
            with self.assertRaises(InventoryNotFound):
                media.image(UUID(secret["mediaId"]), **denied)
            self.assertNotIn(secret["mediaId"], {row["id"] for row in
                media.list(**denied, page=1, page_size=50).items})
        self.assertEqual(media.gallery("item", item, **other, page=1, page_size=50)[1].total_count, 1)
        self.assertEqual(media.gallery("item", item, **scope, page=1, page_size=50)[1].total_count, 2)
        self.assertEqual(len(legacy.item_photos(item, **scope)["photos"]), 1)
        self.assertEqual(media.find_artwork(**scope)[0]["id"], str(item))
        self.assertNotIn("materialCosts", media.find_artwork(**scope)[0])
        with self.assertRaises(InventoryNotFound):
            media.change("item", item, {"action": "attach", "mediaId": secret["mediaId"]},
                         **other, expected_version=public["version"])
        with self.assertRaises(ValueError):
            media.change("location", room, {"action": "select", "mediaId": secret["mediaId"]},
                         **scope, expected_version=1)
        with self.assertRaises(InventoryVersionMismatch):
            media.change("item", item, upload, **scope, expected_version=version)
        garage = next(row for row in media.list(**scope, page=1, page_size=50, query="Garage").items
                      if row["systemKey"] == "garage")
        selected = legacy.set_location_gallery(room, {"imageId": "garage"}, **scope, expected_version=1)
        self.assertEqual(selected["imageId"], "garage")
        self.assertEqual(media.gallery("location", room, **scope, page=1, page_size=50)[1].items[0]["id"],
                         garage["id"])
        self.assertEqual(legacy.location_gallery(room, **scope), selected)
        legacy.set_item_photo(item, 1, {"image": data}, **scope, expected_version=public["version"])
        self.assertEqual(media.gallery("item", item, **scope, page=1, page_size=50)[1].total_count, 2)
        permission.return_value = False
        with self.assertRaises(InventoryWriteForbidden):
            media.change("item", item, upload, **scope, expected_version=public["version"] + 1)
        access.side_effect = None
        access.return_value = False
        with self.assertRaises(InventoryNotFound):
            media.find_artwork(**scope)
        access.return_value = True
        with self.assertRaises(QuantityContractRequired):
            old.list(**scope, page=1, page_size=50)
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=placement), before)
            self.assertEqual(session.scalar(select(func.count()).select_from(MaterialCostOperation).where(
                MaterialCostOperation.group_id == group)), 0)

    def test_cost_lot_asset_warranty_metadata_boundaries(self):
        from uuid6 import uuid7
        from services.boxtrack_application.cost_asset_metadata import (
            CostLotMetadataService, CostAssetMetadataService, CostWarrantyCreateService, CostAssetReadService,
        )
        from services.boxtrack_application.stock_acquisition import StockAcquisitionService
        from services.boxtrack_application.cost_stock import locked_remaining_cost
        from services.boxtrack_application.material_cost import UNKNOWN_COST
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityContractGate, PlacementCostState, StockAcquisition, MaterialCostOperation,
        )
        group, account, item, room, legacy, grouped = (uuid7() for _ in range(6))
        scope = {"group_id": group, "account_id": account}
        access, permission, financial = (unittest.mock.Mock(return_value=True) for _ in range(3))
        config = dict(check_access=access, check_permission=permission)
        lots = CostLotMetadataService(self.engine, **config)
        assets = CostAssetMetadataService(self.engine, **config, check_purchase_access=financial)
        reads = CostAssetReadService(self.engine, check_access=access, check_purchase_access=financial)
        policies = CostWarrantyCreateService(self.engine, **config)
        acquire = StockAcquisitionService(self.engine, **config)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Fixture"),
                             Location(group_id=group, id=room, name="Shelf")])
            session.flush()
            session.add_all([Placement(group_id=group, id=legacy, item_id=item, quantity=2),
                             Placement(group_id=group, id=grouped, item_id=item, quantity=3)])
        facts = {"action": "createLot", "batchCode": "Batch", "producedOn": None, "expiresOn": None}
        with self.assertRaises(QuantityContractRequired):
            lots.update_stock_details(legacy, facts, **scope, expected_version=1)
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=group, minimum_contract=1))
        made = lots.update_stock_details(legacy, facts, **scope, expected_version=1)
        self.assertEqual(made["quantity"], {"amount": "2", "unit": "count"})
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=legacy).cost, UNKNOWN_COST)
        body = {"itemId": str(item), "quantity": {"amount": "1", "unit": "count"},
                "containerId": None, "locationId": str(room), "purpose": "household",
                "batchCode": "Original", "producedOn": None, "expiresOn": None,
                "purchaseDate": None, "store": None, "reference": None, "amount": "10.1234", "currency": "CAD"}
        bought = acquire.acquire(body, **scope, idempotency_key="bought")
        source = UUID(bought["placementId"])
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            original = locked_remaining_cost(session, group_id=group, placement_id=source)
        edit = {**facts, "action": "editLot", "lotVersion": 1, "batchCode": "Corrected"}
        with patch("services.boxtrack_application.cost_asset_metadata.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                lots.update_stock_details(source, edit, **scope, expected_version=bought["version"])
        edited = lots.update_stock_details(source, edit, **scope, expected_version=bought["version"])
        self.assertEqual(edited["lot"]["id"], bought["lotId"])
        self.assertEqual(edited["lot"]["version"], 2)
        with self.assertRaises(InventoryVersionMismatch):
            lots.update_stock_details(source, edit, **scope, expected_version=edited["version"])
        with self.assertRaises(ValueError):
            lots.update_stock_details(source, {"action": "allocate", "quantity": body["quantity"], "purpose": "sale"},
                                      **scope, expected_version=edited["version"])
        asset_body = {"serialNumber": "S-01", "modelNumber": None}
        purchase = {"purchaseDate": "2024-02-29", "amount": "1234.5678", "currency": "CAD",
                    "store": "Fixture", "warrantyDuration": 2, "warrantyUnit": "years"}
        for value, currency, key in [("0", "CAD", "zero"), (None, None, "unknown")]:
            row = acquire.acquire({**body, "amount": value, "currency": currency}, **scope, idempotency_key=key)
            with self.assertRaises(StockConflict):
                assets.set_asset_purchase(UUID(row["placementId"]), purchase, **scope, expected_version=row["version"])
        with self.assertRaises(StockConflict):
            assets.set_placement_asset(source, asset_body, **scope, expected_version=edited["version"])
        with self.assertRaises(StockConflict):
            assets.set_asset_purchase(source, purchase, **scope, expected_version=edited["version"])
        with self.assertRaises(StockConflict):
            assets.set_placement_asset(legacy, {**asset_body, "identifyOne": True}, **scope,
                                      expected_version=made["version"])
        identified = assets.set_placement_asset(grouped, {**asset_body, "identifyOne": True},
                                                **scope, expected_version=1)
        asset_placement = UUID(identified["placementId"])
        self.assertEqual(identified["quantity"], {"amount": "1", "unit": "count"})
        self.assertEqual(reads.placement_asset(asset_placement, **scope), identified)
        financial.return_value = False
        with self.assertRaises(InventoryWriteForbidden):
            assets.set_asset_purchase(asset_placement, purchase, **scope, expected_version=identified["version"])
        with self.assertRaises(InventoryWriteForbidden):
            reads.asset_purchase(asset_placement, **scope)
        self.assertEqual(reads.placement_asset(asset_placement, **scope), identified)
        financial.return_value = True
        saved = assets.set_asset_purchase(asset_placement, purchase, **scope, expected_version=identified["version"])
        self.assertEqual(saved["purchase"]["amount"], "1234.5678")
        policy_body = {"name": "Original terms", "mode": "double", "fixedDuration": None,
                       "fixedUnit": None, "capDuration": 1, "capUnit": "years", "capBasis": "additional"}
        policy = policies.create_warranty_policy(policy_body, **scope, idempotency_key="policy")
        self.assertEqual(policies.create_warranty_policy(policy_body, **scope, idempotency_key="policy"), policy)
        selected = assets.set_purchase_warranty(asset_placement, {"policyId": policy["id"], "policyVersion": 1},
                                                **scope, expected_version=saved["version"])
        assets.update_warranty_policy(UUID(policy["id"]), {**policy_body, "name": "New terms"},
                                      **scope, expected_version=1)
        historical = reads.purchase_warranty(asset_placement, **scope)
        self.assertEqual(historical["policy"]["name"], "Original terms")
        self.assertEqual(historical["policy"]["currentVersion"], 2)
        self.assertEqual(historical["estimatedExtendedExpiry"], selected["estimatedExtendedExpiry"])
        financial.return_value = False
        with self.assertRaises(InventoryWriteForbidden):
            reads.purchase_warranty(asset_placement, **scope)
        with self.assertRaises(InventoryWriteForbidden):
            assets.set_purchase_warranty(asset_placement, None, **scope, expected_version=selected["version"])
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            remaining = locked_remaining_cost(session, group_id=group, placement_id=source)
            self.assertEqual((remaining.cost, remaining.quantity, remaining.lot_id),
                             (original.cost, original.quantity, original.lot_id))
            self.assertEqual(remaining.version, original.version + 1)
            self.assertEqual(str(session.get(StockAcquisition, (group, original.lot_id)).amount), "10.1234")
            self.assertEqual(session.get(Placement, (group, grouped)).quantity, 2)
            self.assertIsNone(session.get(PlacementCostState, (group, asset_placement)))
            self.assertEqual(session.scalar(select(func.count()).select_from(MaterialCostOperation).where(
                MaterialCostOperation.group_id == group)), 0)

    def test_cost_candidate_nonmonetary_reads_and_lineage(self):
        from uuid6 import uuid7
        from services.boxtrack_application.cost_reads import CostInventoryReadService, CostProductionReadService
        from services.boxtrack_application.measured_stock_reads import CanonicalStockReadService
        from services.boxtrack_application.production_events import ProductionEventService
        from services.boxtrack_application.stock_acquisition import StockAcquisitionService
        from services.boxtrack_application.cost_production import CostProductionService
        from services.boxtrack_application.cost_stock import locked_remaining_cost
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityHouseholdMode, QuantityContractGate, MaterialCostOperation,
        )
        group, foreign, account, room, box, item, output_item, foreign_item = (uuid7() for _ in range(8))
        scope = {"group_id": group, "account_id": account}
        access = unittest.mock.Mock(return_value=True)
        config = dict(check_access=access, check_permission=lambda *_: True)
        reads = CostInventoryReadService(self.engine, check_access=access)
        lineage = CostProductionReadService(self.engine, check_access=access)
        ordinary = CanonicalStockReadService(self.engine, check_access=access)
        old_lineage = ProductionEventService(self.engine, **config, canonical_quantities=True)
        acquire = StockAcquisitionService(self.engine, **config)
        produce = CostProductionService(self.engine, **config)
        with inventory_session(self.engine, authorized_group_id=foreign) as session:
            session.add(CatalogueItem(group_id=foreign, id=foreign_item, name="Foreign flour", upc="00123"))
        with self.assertRaises(QuantityContractRequired):
            reads.locations(**scope)
        with self.assertRaises(QuantityContractRequired):
            lineage.list(**scope)
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add_all([CostHouseholdMode(group_id=group, minimum_contract=1),
                             QuantityHouseholdMode(group_id=group, minimum_contract=2)])
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            session.add_all([Location(group_id=group, id=room, name="Pantry"),
                CatalogueItem(group_id=group, id=item, name="Flour", upc="00123",
                              quantity_unit="g", measured_contract=2),
                CatalogueItem(group_id=group, id=output_item, name="Rolls")])
            session.flush()
            session.add(Container(group_id=group, id=box, location_id=room, number=42, label="Materials"))
        q = lambda amount, unit: {"amount": amount, "unit": unit}
        body = {"itemId": str(item), "quantity": q("250.000001", "g"),
                "containerId": str(box), "locationId": None, "purpose": "household",
                "batchCode": "A", "producedOn": None, "expiresOn": None,
                "purchaseDate": "2026-12-11", "store": "Private supplier fixture",
                "reference": "Private purchase fixture", "amount": "10.1234", "currency": "CAD"}
        purchased = acquire.acquire(body, **scope, idempotency_key="acquire")
        source = UUID(purchased["placementId"])
        self.assertEqual(reads.catalogue_by_barcode("00123", **scope).total_count, 1)
        self.assertEqual(reads.catalogue_by_barcode("123", **scope).total_count, 0)
        self.assertEqual(reads.search("Flour", **scope).items[0]["placement"]["quantity"], body["quantity"])
        self.assertEqual(reads.stock_by_barcode("00123", **scope).total_count, 1)
        self.assertEqual(reads.container_stock(box, **scope).total_count, 1)
        self.assertEqual(reads.stock_view(container_id=box, **scope).total_count, 1)
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], body["quantity"])
        self.assertEqual(reads.resolve_label(f"boxtrack:v1:{group}:container:{box}", **scope)["container"]["number"], 42)
        self.assertEqual(reads.location_containers(room, **scope).items[0]["container"]["id"], str(box))
        with self.assertRaises(InventoryNotFound):
            reads.item_information(foreign_item, **scope)
        with self.assertRaises(InventoryNotFound):
            reads.resolve_label(f"boxtrack:v1:{foreign}:container:{box}", **scope)
        result = produce.complete({"recipe": None,
            "inputs": [{"placementId": str(source), "version": purchased["version"], "quantity": body["quantity"]}],
            "outputs": [{"itemId": str(output_item), "quantity": q("2", "count"),
                "containerId": None, "locationId": str(room), "purpose": "household",
                "batchCode": "Finished", "producedOn": "2026-12-11", "expiresOn": None}],
            "outputWeights": [1]}, **scope, idempotency_key="produce")
        event_id = UUID(result["id"])
        lot_id = UUID(result["outputs"][0]["lotId"])
        output_placement = UUID(result["outputs"][0]["placementId"])
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            before = locked_remaining_cost(session, group_id=group, placement_id=output_placement)
            operation_count = session.scalar(select(func.count()).select_from(MaterialCostOperation).where(
                MaterialCostOperation.group_id == group))
        historical = lineage.get(event_id, **scope)
        self.assertEqual(historical, {k: v for k, v in result.items() if k != "materialCosts"})
        self.assertEqual(lineage.for_output_lot(lot_id, **scope), historical)
        self.assertIsNone(lineage.for_output_lot(UUID(purchased["lotId"]), **scope))
        self.assertEqual(lineage.list(**scope).items[0]["id"], str(event_id))
        with self.assertRaises(InventoryNotFound):
            lineage.for_output_lot(uuid7(), **scope)
        with self.assertRaises(InventoryNotFound):
            lineage.get(uuid7(), **scope)
        self.assertEqual(reads.stock_by_barcode("00123", **scope).total_count, 0)
        self.assertEqual(reads.container_stock(box, **scope).total_count, 0)
        self.assertEqual(reads.stock_view(container_id=box, **scope).total_count, 0)
        zero = q("0.000000", "g")
        self.assertEqual(reads.placement_information(source, **scope)["placement"]["quantity"], zero)
        self.assertEqual(reads.stock_details(source, **scope)["quantity"], zero)
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], zero)
        # Recorded-placement views retain zero rows for historical navigation;
        # never confuse these with available stock or contents verification.
        self.assertEqual(reads.item_placements(item, **scope).items[0]["placement"]["quantity"], zero)
        self.assertEqual(reads.container_placements(box, **scope).items[0]["quantity"], zero)
        self.assertEqual(reads.search("Flour", **scope).items[0]["placement"]["quantity"], zero)
        activities = reads.item_activity(item, **scope).items
        self.assertEqual({row["kind"] for row in activities}, {"stock_added", "stock_production_input"})
        self.assertTrue(all(set(row) == {"kind", "occurredAt"} for row in activities))
        # Test actual result shape rather than just assuming no monetary joins.
        projections = [historical, lineage.list(**scope).items,
            reads.catalogue_items(**scope).items, reads.locations(**scope).items,
            reads.containers(**scope).items, reads.search("Rolls", **scope).items,
            reads.stock_view(**scope).items, reads.stock_details(output_placement, **scope),
            reads.item_information(output_item, **scope), activities]
        encoded = json.dumps(projections)
        for secret in ("10.1234", "CAD", "Private supplier fixture", "Private purchase fixture",
                       "materialCosts", "currency", "costIncomplete", "initialCost"):
            self.assertNotIn(secret, encoded)
        for name in ("asset_purchase", "purchase_warranty", "warranty_policies", "placement_asset",
                     "item_photos", "custom_location_image", "activity"):
            self.assertFalse(hasattr(reads, name))
        self.assertFalse(hasattr(lineage, "complete"))
        access.return_value = False
        for read in (lambda: reads.search("Flour", **scope), lambda: lineage.get(event_id, **scope)):
            with self.assertRaises(InventoryNotFound):
                read()
        access.return_value = True
        with self.assertRaises(QuantityContractRequired):
            ordinary.search("Flour", **scope)
        with self.assertRaises(QuantityContractRequired):
            old_lineage.get(event_id, **scope)
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=output_placement), before)
            self.assertEqual(session.scalar(select(func.count()).select_from(MaterialCostOperation).where(
                MaterialCostOperation.group_id == group)), operation_count)

    def test_cost_metadata_preserves_stock_numbering_and_receipts(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_application.cost_metadata import CostMetadataCreateService, CostMetadataUpdateService
        from services.boxtrack_application.stock_acquisition import StockAcquisitionService
        from services.boxtrack_application.cost_stock import locked_remaining_cost
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityHouseholdMode, QuantityContractGate,
            StockAcquisition, MaterialCostOperation, PlacementCostComponent,
        )
        group, foreign, account, foreign_room = (uuid7() for _ in range(4))
        scope = {"group_id": group, "account_id": account}
        access, permission = unittest.mock.Mock(return_value=True), unittest.mock.Mock(return_value=True)
        config = dict(check_access=access, check_permission=permission)
        creates = CostMetadataCreateService(self.engine, **config)
        updates = CostMetadataUpdateService(self.engine, **config)
        legacy_create = InventoryCreateService(self.engine, **config, canonical_quantities=True)
        legacy_update = InventoryUpdateService(self.engine, **config, canonical_quantities=True)
        acquire = StockAcquisitionService(self.engine, **config)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            initialize_number_sequence(session, historical_next_number=42)
        with inventory_session(self.engine, authorized_group_id=foreign) as session:
            session.add(Location(group_id=foreign, id=foreign_room, name="Foreign"))
        room = legacy_create.create_location({"name": "Pantry"}, **scope, idempotency_key="room")
        item = legacy_create.create_catalogue_item({"name": "Flour", "quantityUnit": "count"},
                                                   **scope, idempotency_key="item")
        box_body = {"label": "Original", "locationId": room["id"]}
        original_box = legacy_create.create_container(box_body, **scope, idempotency_key="box")
        self.assertEqual(original_box["number"], 42)
        with self.assertRaises(QuantityContractRequired):
            creates.create_location({"name": "Unavailable"}, **scope, idempotency_key="unmarked")
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=group, minimum_contract=1))
        self.assertEqual(creates.create_location({"name": "Pantry"}, **scope, idempotency_key="room"), room)
        self.assertEqual(creates.create_catalogue_item({"name": "Flour", "quantityUnit": "count"},
                                                       **scope, idempotency_key="item"), item)
        self.assertEqual(creates.create_container(box_body, **scope, idempotency_key="box"), original_box)
        with self.assertRaises(CreationConflict):
            creates.create_container({**box_body, "label": "Different"}, **scope, idempotency_key="box")
        with self.assertRaises(QuantityContractRequired):
            creates.create_catalogue_item({"name": "Mass", "quantityUnit": "g"}, **scope, idempotency_key="mass")
        with self.assertRaises(InventoryNotFound):
            creates.create_location({"name": "Child", "parentId": str(foreign_room)},
                                    **scope, idempotency_key="foreign")
        with self.assertRaises(InventoryNotFound):
            creates.create_container({"locationId": str(foreign_room)}, **scope, idempotency_key="foreign-box")
        with self.assertRaises(ValueError):
            creates.create_container(box_body, **scope)
        permission.return_value = False
        with self.assertRaises(InventoryWriteForbidden):
            creates.create_container(box_body, **scope, idempotency_key="box")
        permission.return_value = True
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(QuantityHouseholdMode(group_id=group, minimum_contract=2))
        flour = creates.create_catalogue_item({"name": "Measured flour", "quantityUnit": "g"},
                                             **scope, idempotency_key="mass")
        self.assertEqual(flour["quantityUnit"], "g")
        child = creates.create_location({"name": "Shelf", "parentId": room["id"]},
                                       **scope, idempotency_key="shelf")
        with patch("services.boxtrack_application.inventory_creates.append_activity",
                   side_effect=RuntimeError("after allocation")):
            with self.assertRaisesRegex(RuntimeError, "after allocation"):
                creates.create_container({"label": "New", "locationId": child["id"]},
                                         **scope, idempotency_key="new-box")
        box = creates.create_container({"label": "New", "locationId": child["id"]},
                                       **scope, idempotency_key="new-box")
        self.assertEqual(box["number"], 43)
        b = UUID(box["id"])
        i = UUID(flour["id"])
        stock = acquire.acquire({"itemId": flour["id"], "quantity": {"amount": "250.125000", "unit": "g"},
            "containerId": box["id"], "locationId": None, "purpose": "household", "batchCode": None,
            "producedOn": None, "expiresOn": None, "purchaseDate": None, "store": None,
            "reference": None, "amount": "10.1234", "currency": "CAD"}, **scope, idempotency_key="stock")
        p = UUID(stock["placementId"])
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            before = locked_remaining_cost(session, group_id=group, placement_id=p)
        updated = updates.update_catalogue_item(i, {"name": "Renamed flour"}, **scope,
                                               expected_version=flour["version"])
        self.assertEqual(updated["quantityUnit"], "g")
        updates.update_item_text(i, {"description": "Baking"}, **scope, expected_version=updated["version"])
        with self.assertRaises(ValueError):
            updates.update_catalogue_item(i, {"quantityUnit": "count"}, **scope,
                                          expected_version=updated["version"])
        with self.assertRaises(InventoryVersionMismatch):
            updates.update_catalogue_item(i, {"name": "Stale"}, **scope, expected_version=flour["version"])
        updates.update_location(UUID(child["id"]), {"name": "Renamed shelf"}, **scope,
                                expected_version=child["version"])
        labelled = updates.update_container_details(b, {"label": "Materials"}, **scope,
                                                   expected_version=box["version"])
        self.assertEqual(labelled["number"], box["number"])
        destination = {"locationId": room["id"]}
        with self.assertRaises(InventoryNotFound):
            updates.relocate_container(b, {"locationId": str(foreign_room)}, **scope,
                                       expected_version=labelled["version"], idempotency_key="foreign-move")
        with patch("services.boxtrack_application.inventory_updates.append_activity",
                   side_effect=RuntimeError("after relocation")):
            with self.assertRaisesRegex(RuntimeError, "after relocation"):
                updates.relocate_container(b, destination, **scope, expected_version=labelled["version"],
                                           idempotency_key="move")
        moved = updates.relocate_container(b, destination, **scope, expected_version=labelled["version"],
                                           idempotency_key="move")
        self.assertEqual(updates.relocate_container(b, destination, **scope,
            expected_version=labelled["version"], idempotency_key="move"), moved)
        confirmed = updates.confirm_container_location(b, destination, **scope,
            expected_version=moved["version"], idempotency_key="confirm")
        self.assertEqual(confirmed["container"]["number"], 43)
        self.assertEqual(updates.confirm_container_location(b, destination, **scope,
            expected_version=moved["version"], idempotency_key="confirm"), confirmed)
        with self.assertRaises(QuantityContractRequired):
            legacy_update.update_container_details(b, {"label": "Blocked"}, **scope,
                                                    expected_version=confirmed["container"]["version"])
        with self.assertRaises(QuantityContractRequired):
            legacy_create.create_container(box_body, **scope, idempotency_key="box")
        for name in ("update_stock_details", "set_placement_asset", "set_asset_purchase",
                     "set_purchase_warranty", "set_item_photo", "update_warranty_policy"):
            self.assertFalse(hasattr(updates, name))
        self.assertFalse(hasattr(creates, "create_warranty_policy"))
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=p), before)
            self.assertEqual(session.get(Placement, (group, p)).container_id, b)
            self.assertEqual(session.get(Container, (group, b)).location_id, UUID(room["id"]))
            self.assertEqual(session.get(ContainerNumberSequence, group).next_number, 44)
            self.assertEqual(session.get(StockAcquisition, (group, UUID(stock["lotId"]))).amount, Decimal("10.1234"))
            self.assertEqual(session.get(PlacementCostComponent, (group, p, "CAD")).amount, Decimal("10.1234"))
            self.assertEqual(session.scalar(select(func.count()).select_from(MaterialCostOperation).where(
                MaterialCostOperation.group_id == group)), 0)

    def test_cost_recipe_planning_keeps_stock_and_value_unchanged(self):
        from uuid6 import uuid7
        from services.boxtrack_application.production_recipes import CostRecipeService, ProductionRecipeService
        from services.boxtrack_application.stock_acquisition import StockAcquisitionService
        from services.boxtrack_application.cost_production import CostProductionService
        from services.boxtrack_application.cost_stock import locked_remaining_cost
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityContractGate, MaterialCostOperation, ProductionEvent,
        )
        group, foreign, account, item, result_item, room, foreign_item = (uuid7() for _ in range(7))
        scope = {"group_id": group, "account_id": account}
        access, permission = unittest.mock.Mock(return_value=True), unittest.mock.Mock(return_value=True)
        config = dict(check_access=access, check_permission=permission)
        recipes = CostRecipeService(self.engine, **config)
        legacy = ProductionRecipeService(self.engine, **config, canonical_quantities=True)
        acquire = StockAcquisitionService(self.engine, **config)
        produce = CostProductionService(self.engine, **config)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Input"),
                             CatalogueItem(group_id=group, id=result_item, name="Output"),
                             Location(group_id=group, id=room, name="Room")])
        with inventory_session(self.engine, authorized_group_id=foreign) as session:
            session.add(CatalogueItem(group_id=foreign, id=foreign_item, name="Foreign"))
        plan = {"name": "First revision", "inputs": [{"itemId": str(item),
            "quantity": {"amount": "1", "unit": "count"}}], "outputs": [{"itemId": str(result_item),
            "quantity": {"amount": "2", "unit": "count"}}]}
        original_recipe = legacy.create(plan, **scope, idempotency_key="existing-plan")
        with self.assertRaises(QuantityContractRequired):
            recipes.create(plan, **scope, idempotency_key="before-marker")
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=group, minimum_contract=1))
        stock = acquire.acquire({"itemId": str(item), "quantity": {"amount": "3", "unit": "count"},
            "containerId": None, "locationId": str(room), "purpose": "household", "batchCode": None,
            "producedOn": None, "expiresOn": None, "purchaseDate": None, "store": None,
            "reference": None, "amount": "10", "currency": "CAD"}, **scope, idempotency_key="stock")
        placement = UUID(stock["placementId"])
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            before = locked_remaining_cost(session, group_id=group, placement_id=placement)
        # Prior canonical planning receipt is still valid in the new candidate.
        self.assertEqual(recipes.create(plan, **scope, idempotency_key="existing-plan"), original_recipe)
        fresh = recipes.create({**plan, "name": "Fresh plan"}, **scope, idempotency_key="fresh")
        recipe_id = UUID(fresh["id"])
        revised = recipes.revise(recipe_id, {**plan, "name": "Second revision"}, **scope,
                                 expected_version=1, idempotency_key="revise")
        self.assertEqual(revised["version"], 2)
        self.assertEqual(recipes.get(recipe_id, **scope, version=1), fresh)
        self.assertEqual(recipes.get(recipe_id, **scope), revised)
        self.assertEqual(recipes.revisions(recipe_id, **scope).total_count, 2)
        self.assertEqual(recipes.list(**scope, query="Second").total_count, 1)
        with self.assertRaises(InventoryVersionMismatch):
            recipes.revise(recipe_id, plan, **scope, expected_version=1, idempotency_key="stale")
        with self.assertRaises(InventoryNotFound):
            recipes.create({**plan, "inputs": [{"itemId": str(foreign_item),
                "quantity": {"amount": "1", "unit": "count"}}]}, **scope, idempotency_key="foreign")
        permission.return_value = False
        with self.assertRaises(InventoryWriteForbidden):
            recipes.create(plan, **scope, idempotency_key="existing-plan")
        permission.return_value = True
        access.return_value = False
        with self.assertRaises(InventoryNotFound):
            recipes.get(recipe_id, **scope)
        access.return_value = True
        with self.assertRaises(QuantityContractRequired):
            legacy.get(recipe_id, **scope)
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=placement), before)
            for model in (MaterialCostOperation, ProductionEvent):
                self.assertEqual(session.scalar(select(func.count()).select_from(model).where(
                    model.group_id == group)), 0)
        result = produce.complete({"recipe": {"id": str(recipe_id), "version": 1},
            "inputs": [{"placementId": str(placement), "version": stock["version"],
                        "quantity": {"amount": "1", "unit": "count"}}],
            "outputs": [{"itemId": str(result_item), "quantity": {"amount": "2", "unit": "count"},
                "containerId": None, "locationId": str(room), "purpose": "household",
                "batchCode": None, "producedOn": "2026-12-11", "expiresOn": None}],
            "outputWeights": [1]}, **scope, idempotency_key="produce")
        self.assertEqual(result["recipe"], {"id": str(recipe_id), "version": 1})
        self.assertEqual(result["materialCosts"]["total"]["components"],
                         [{"currency": "CAD", "amount": "3.3333"}])

    def test_actual_production_cost_and_downstream_conservation(self):
        from uuid6 import uuid7
        from services.boxtrack_application.stock_acquisition import StockAcquisitionService
        from services.boxtrack_application.cost_production import CostProductionService
        from services.boxtrack_application.cost_stock import locked_remaining_cost
        from services.boxtrack_application.material_cost import MaterialCost, EMPTY_COST, combine_costs
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityHouseholdMode, QuantityContractGate,
            ProductionCostEvent, ProductionCostOutput, MaterialCostDebit,
            MaterialCostOperation, ProductionEvent, ProductionOutput, PlacementCostState,
        )
        group, other, account, room, flour, water, jars, dough, rolls = (uuid7() for _ in range(9))
        scope = {"group_id": group, "account_id": account}
        access, permission = unittest.mock.Mock(return_value=True), unittest.mock.Mock(return_value=True)
        acquire = StockAcquisitionService(self.engine, check_access=access, check_permission=permission)
        produce = CostProductionService(self.engine, check_access=access, check_permission=permission)
        q = lambda amount, unit="count": {"amount": amount, "unit": unit}
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add_all([QuantityHouseholdMode(group_id=group, minimum_contract=2),
                             CostHouseholdMode(group_id=group, minimum_contract=1)])
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            session.add_all([Location(group_id=group, id=room, name="Pantry"),
                CatalogueItem(group_id=group, id=flour, name="Flour", quantity_unit="g", measured_contract=2),
                CatalogueItem(group_id=group, id=water, name="Water", quantity_unit="mL", measured_contract=2),
                CatalogueItem(group_id=group, id=jars, name="Jars"),
                CatalogueItem(group_id=group, id=dough, name="Dough", quantity_unit="g", measured_contract=2),
                CatalogueItem(group_id=group, id=rolls, name="Rolls")])
        def bought(item, quantity, amount, currency, key):
            return acquire.acquire({"itemId": str(item), "quantity": quantity,
                "containerId": None, "locationId": str(room), "purpose": "household",
                "batchCode": None, "producedOn": None, "expiresOn": None,
                "purchaseDate": None, "store": None, "reference": None,
                "amount": amount, "currency": currency}, **scope, idempotency_key=key)
        f = bought(flour, q("1000.000000", "g"), "10", "CAD", "flour")
        w = bought(water, q("500.000000", "mL"), None, None, "water")
        j = bought(jars, q("3"), "3", "USD", "jars")
        def source(row, quantity):
            return {"placementId": row["placementId"], "version": row["version"], "quantity": quantity}
        def output(item, quantity):
            return {"itemId": str(item), "quantity": quantity, "containerId": None,
                    "locationId": str(room), "purpose": "household", "batchCode": "B",
                    "producedOn": "2026-12-11", "expiresOn": None}
        body = {"recipe": None, "inputs": [source(f, q("250.000000", "g")),
            source(w, q("100.000000", "mL")), source(j, q("1"))],
            "outputs": [output(dough, q("350.000000", "g")), output(rolls, q("2"))],
            "outputWeights": [2, 1]}
        for weights in ([1], [0, 1], [True, 1], [1000001, 1]):
            with self.assertRaises(ValueError):
                produce.complete({**body, "outputWeights": weights}, **scope, idempotency_key="bad")
        with patch("services.boxtrack_application.production_events.append_activity",
                   side_effect=[None, None, None, RuntimeError("after costed output")]):
            with self.assertRaisesRegex(RuntimeError, "after costed output"):
                produce.complete(body, **scope, idempotency_key="make")
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            for model in (ProductionEvent, ProductionCostEvent, ProductionCostOutput, MaterialCostDebit):
                self.assertEqual(session.scalar(select(func.count()).select_from(model).where(model.group_id == group)), 0)
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=UUID(f["placementId"])).cost,
                             MaterialCost.from_acquisition("10", "CAD"))
        result = produce.complete(body, **scope, idempotency_key="make")
        costs = result["materialCosts"]
        self.assertEqual(costs["total"], {"incomplete": True, "components": [
            {"currency": "CAD", "amount": "2.5000"}, {"currency": "USD", "amount": "1.0000"}]})
        self.assertEqual([row["weight"] for row in costs["outputs"]], [2, 1])
        self.assertEqual(costs["outputs"][0]["cost"], {"incomplete": True, "components": [
            {"currency": "CAD", "amount": "1.6667"}, {"currency": "USD", "amount": "0.6667"}]})
        self.assertEqual(produce.complete({**body, "inputs": list(reversed(body["inputs"]))},
                         **scope, idempotency_key="make"), result)
        with self.assertRaises(CreationConflict):
            produce.complete({**body, "outputWeights": [1, 2]}, **scope, idempotency_key="make")
        permission.return_value = False
        with self.assertRaises(InventoryWriteForbidden):
            produce.complete(body, **scope, idempotency_key="make")
        permission.return_value = True
        with self.assertRaises(InventoryVersionMismatch):
            produce.complete(body, **scope, idempotency_key="stale")
        first_id = UUID(result["id"])
        product = costs["outputs"][0]
        second = produce.complete({"recipe": None, "inputs": [{"placementId": product["placementId"],
            "version": 1, "quantity": q("350.000000", "g")}],
            "outputs": [output(rolls, q("4"))], "outputWeights": [1]}, **scope, idempotency_key="second")
        self.assertEqual(second["materialCosts"]["total"], product["cost"])
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            header = session.get(ProductionCostEvent, (group, first_id))
            self.assertEqual(header.total_cost, costs["total"])
            self.assertEqual(session.get(MaterialCostOperation, (group, first_id)).kind, "production")
            for row in costs["outputs"]:
                stored = session.get(ProductionCostOutput, (group, UUID(row["lotId"])))
                self.assertEqual((stored.ordinal, stored.weight, stored.initial_cost),
                                 (row["ordinal"], row["weight"], row["cost"]))
                self.assertEqual(session.get(ProductionOutput, (group, UUID(row["lotId"]))).event_id, first_id)
            self.assertEqual(locked_remaining_cost(session, group_id=group,
                placement_id=UUID(product["placementId"])).cost, EMPTY_COST)
            self.assertEqual(session.scalar(select(func.count()).select_from(MaterialCostDebit).where(
                MaterialCostDebit.group_id == group)), 4)
            balances = [locked_remaining_cost(session, group_id=group, placement_id=UUID(row["placementId"])).cost
                        for row in (f, w, j, costs["outputs"][1], second["materialCosts"]["outputs"][0])]
            self.assertEqual(combine_costs(balances), MaterialCost((("CAD", 100000), ("USD", 30000)), True))
        # Costed producer must never silently become an unknown historical lot.
        with migration_fixture_session(self.engine, group) as session:
            session.delete(session.get(PlacementCostState, (group, UUID(product["placementId"]))))
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            with self.assertRaises(StockConflict):
                locked_remaining_cost(session, group_id=group, placement_id=UUID(product["placementId"]))
        if self.postgres:
            with migration_fixture_session(self.engine, other) as session:
                self.assertIsNone(session.get(ProductionCostEvent, (group, first_id)))
                self.assertIsNone(session.get(ProductionCostOutput, (group, UUID(product["lotId"]))))
        for contract in (1, 2):
            with self.assertRaises(QuantityContractRequired):
                with inventory_session(self.engine, authorized_group_id=group, quantity_contract=contract):
                    self.fail("Existing contracts must remain closed")

    def test_cost_packing_exact_compensation(self):
        from uuid6 import uuid7
        from services.boxtrack_application.cost_packing import CostPackingService
        from services.boxtrack_application.stock_acquisition import StockAcquisitionService
        from services.boxtrack_application.cost_consumption import CostConsumptionService
        from services.boxtrack_application.cost_stock import locked_remaining_cost
        from services.boxtrack_application.material_cost import MaterialCost, EMPTY_COST
        from services.boxtrack_application.packing_history import scope_history
        from services.boxtrack_persistence.database import _cost_candidate_session
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityContractGate, PackingContinuation, PackingAddition,
            PackingCostAddition, PackingCostUndo, StockAcquisition, MaterialCostOperation,
        )
        group, account, peer, item, room, box, token, peer_token = (uuid7() for _ in range(8))
        scope = {"group_id": group, "account_id": account}
        active = {**scope, "packing_session_id": token}
        access, permission = unittest.mock.Mock(return_value=True), unittest.mock.Mock(return_value=True)
        packing = CostPackingService(self.engine, check_access=access, check_permission=permission)
        acquire = StockAcquisitionService(self.engine, check_access=access, check_permission=permission)
        consume = CostConsumptionService(self.engine, check_access=access, check_permission=permission)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Material"),
                             Location(group_id=group, id=room, name="Room")])
            session.flush()
            session.add(Container(group_id=group, id=box, location_id=room, number=1))
            session.flush()
            session.add_all([PackingContinuation(group_id=group, account_id=account, session_id=token, container_id=box),
                             PackingContinuation(group_id=group, account_id=peer, session_id=peer_token, container_id=box)])
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=group, minimum_contract=1))
        body = {"itemId": str(item), "quantity": {"amount": "3", "unit": "count"},
                "containerId": None, "locationId": str(room), "purpose": "household",
                "batchCode": None, "producedOn": None, "expiresOn": None,
                "purchaseDate": None, "store": None, "reference": None,
                "amount": "10", "currency": "CAD"}
        original = acquire.acquire(body, **scope, idempotency_key="source")
        source = UUID(original["placementId"])
        partial_body = {"quantity": {"amount": "1", "unit": "count"}, "containerId": str(box)}
        def transfer(payload, version, key):
            return packing.transfer(source, payload, **active, expected_version=version, idempotency_key=key)
        def undo(result, key):
            return packing.undo(UUID(result["additionId"]), **active, idempotency_key=key)
        with self.assertRaises(StockConflict):
            packing.transfer(source, partial_body, **scope, packing_session_id=uuid7(),
                             expected_version=original["version"], idempotency_key="wrong-session")
        partial = transfer(partial_body, original["version"], "partial")
        self.assertEqual(transfer(partial_body, original["version"], "partial"), partial)
        target = UUID(partial["destination"]["placementId"])
        with self.assertRaises(InventoryNotFound):
            packing.undo(UUID(partial["additionId"]), group_id=group, account_id=peer,
                         packing_session_id=peer_token, idempotency_key="peer")
        with patch("services.boxtrack_application.cost_packing.append_activity",
                   side_effect=RuntimeError("after compensation flush")):
            with self.assertRaisesRegex(RuntimeError, "after compensation flush"):
                undo(partial, "undo-partial")
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=source).cost,
                             MaterialCost.from_acquisition("6.6667", "CAD"))
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=target).cost,
                             MaterialCost.from_acquisition("3.3333", "CAD"))
        reverted = undo(partial, "undo-partial")
        self.assertEqual(undo(partial, "undo-partial"), reverted)
        with self.assertRaises(StockConflict):
            undo(partial, "different-undo")
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            restored = locked_remaining_cost(session, group_id=group, placement_id=source)
            self.assertEqual(restored.quantity.to_wire(), body["quantity"])
            self.assertEqual(restored.cost, MaterialCost.from_acquisition("10", "CAD"))
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=target).cost, EMPTY_COST)
            self.assertEqual(session.get(Placement, (group, target)).quantity, 0)
            self.assertEqual(session.get(Placement, (group, source)).location_id, room)
        full = transfer({"quantity": body["quantity"], "containerId": str(box)}, restored.version, "full")
        undo(full, "undo-full")
        boxed = {**body, "containerId": str(box), "locationId": None, "amount": "0"}
        bought = packing.acquire(boxed, **active, idempotency_key="box-acquire")
        self.assertEqual(packing.acquire(boxed, **active, idempotency_key="box-acquire"), bought)
        undo(bought, "undo-acquire")
        unknown = packing.acquire({**boxed, "amount": None, "currency": None}, **active,
                                  idempotency_key="unknown")
        consume.consume(UUID(unknown["placementId"]), {"quantity": {"amount": "1", "unit": "count"}},
                        **scope, expected_version=unknown["version"], idempotency_key="changed")
        with self.assertRaises(StockConflict):
            undo(unknown, "stale")
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            scope_history(session, account)
            self.assertEqual(session.scalar(select(func.count()).select_from(PackingCostAddition).where(
                PackingCostAddition.group_id == group, PackingCostAddition.account_id == account)), 4)
            self.assertEqual(session.scalar(select(func.count()).select_from(PackingCostUndo).where(
                PackingCostUndo.group_id == group, PackingCostUndo.account_id == account)), 3)
            record = session.get(PackingCostUndo, (group, UUID(partial["additionId"])))
            self.assertEqual(record.operation_id, UUID(reverted["operationId"]))
            self.assertEqual(session.get(MaterialCostOperation, (group, record.operation_id)).kind, "packing_undo")
            self.assertEqual(session.get(StockAcquisition, (group, UUID(bought["lotId"]))).currency, "CAD")
            self.assertEqual(locked_remaining_cost(session, group_id=group,
                                                   placement_id=UUID(bought["placementId"])).cost, EMPTY_COST)
            self.assertEqual(session.get(Placement, (group, source)).location_id, room)
            history = session.get(PackingAddition, (group, UUID(bought["additionId"])))
            self.assertNotIn("cost", history.result)
            self.assertIsNotNone(history.undone_at_ms)
        if self.postgres:
            with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
                scope_history(session, peer)
                self.assertIsNone(session.get(PackingCostAddition, (group, UUID(partial["additionId"]))))
                self.assertIsNone(session.get(PackingCostUndo, (group, UUID(partial["additionId"]))))

    def test_cost_movement_and_purpose_conservation(self):
        from uuid6 import uuid7
        from services.boxtrack_application.stock_acquisition import StockAcquisitionService
        from services.boxtrack_application.cost_movement import CostMovementService
        from services.boxtrack_application.cost_stock import locked_remaining_cost
        from services.boxtrack_application.material_cost import MaterialCost, combine_costs
        from services.boxtrack_persistence.database import _cost_candidate_session
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityContractGate, MaterialCostOperation, MaterialCostDebit,
            MaterialCostDestination,
        )
        group, other, account, item, room, box, foreign = (uuid7() for _ in range(7))
        scope = {"group_id": group, "account_id": account}
        access = unittest.mock.Mock(return_value=True)
        permission = unittest.mock.Mock(return_value=True)
        acquire = StockAcquisitionService(self.engine, check_access=access, check_permission=permission)
        move = CostMovementService(self.engine, check_access=access, check_permission=permission)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Craft material"),
                             Location(group_id=group, id=room, name="Room")])
            session.flush()
            session.add(Container(group_id=group, id=box, location_id=room, number=1))
        with inventory_session(self.engine, authorized_group_id=other) as session:
            session.add(Location(group_id=other, id=foreign, name="Other"))
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=group, minimum_contract=1))
        body = {"itemId": str(item), "quantity": {"amount": "3", "unit": "count"},
                "containerId": None, "locationId": str(room), "purpose": "household",
                "batchCode": None, "producedOn": None, "expiresOn": None,
                "purchaseDate": None, "store": None, "reference": None,
                "amount": "10", "currency": "CAD"}
        acquired = acquire.acquire(body, **scope, idempotency_key="acq")
        source = UUID(acquired["placementId"])
        v = acquired["version"]
        one = {"amount": "1", "unit": "count"}
        two = {"amount": "2", "unit": "count"}
        request = {"quantity": one, "containerId": str(box)}
        def transfer(key, payload=request, version=v):
            return move.transfer(source, payload, **scope, expected_version=version, idempotency_key=key)
        with self.assertRaises(InventoryNotFound):
            transfer("foreign", {"quantity": one, "locationId": str(foreign)})
        with self.assertRaises(StockConflict):
            transfer("same", {"quantity": one, "locationId": str(room)})
        with patch("services.boxtrack_application.cost_movement.append_activity",
                   side_effect=RuntimeError("after destination history")):
            with self.assertRaisesRegex(RuntimeError, "after destination history"):
                transfer("partial")
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=source).version, v)
            self.assertEqual(session.scalar(select(func.count()).select_from(MaterialCostOperation).where(
                MaterialCostOperation.group_id == group)), 0)
            self.assertEqual(session.scalar(select(func.count()).select_from(Placement).where(
                Placement.group_id == group)), 1)
        partial = transfer("partial")
        dest = UUID(partial["destination"]["placementId"])
        self.assertNotEqual(dest, source)
        self.assertFalse(partial["full"])
        self.assertEqual(partial["destination"]["cost"]["components"][0]["amount"], "3.3333")
        self.assertEqual(partial["remaining"]["cost"]["components"][0]["amount"], "6.6667")
        self.assertEqual(transfer("partial"), partial)
        with self.assertRaises(CreationConflict):
            transfer("partial", {"quantity": two, "containerId": str(box)})
        permission.return_value = False
        with self.assertRaises(InventoryWriteForbidden):
            transfer("partial")
        permission.return_value = True
        with self.assertRaises(InventoryVersionMismatch):
            transfer("stale")
        full = transfer("full", {"quantity": two, "containerId": str(box)}, partial["version"])
        self.assertTrue(full["full"])
        self.assertEqual(full["destination"]["placementId"], str(source))
        self.assertEqual(full["destination"]["cost"]["components"][0]["amount"], "6.6667")
        self.assertEqual(full["remaining"]["quantity"]["amount"], "0")
        allocated = move.allocate(source, {"quantity": one, "purpose": "sale"}, **scope,
                                  expected_version=full["version"], idempotency_key="allocate")
        sale = UUID(allocated["destination"]["placementId"])
        self.assertEqual(allocated["destination"]["cost"]["components"][0]["amount"], "3.3333")
        self.assertEqual(allocated["target"]["purpose"], "sale")
        final = move.allocate(dest, {"quantity": one, "purpose": None}, **scope,
            expected_version=partial["destination"]["version"], idempotency_key="allocate-full")
        self.assertTrue(final["full"])
        self.assertEqual(final["destination"]["placementId"], str(dest))
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            states = [locked_remaining_cost(session, group_id=group, placement_id=p)
                      for p in (source, dest, sale)]
            self.assertEqual(combine_costs([s.cost for s in states]), MaterialCost.from_acquisition("10", "CAD"))
            self.assertEqual(sum(int(s.quantity.amount) for s in states), 3)
            self.assertEqual({s.lot_id for s in states}, {UUID(acquired["lotId"])})
            self.assertEqual([session.get(Placement, (group, p)).purpose for p in (source, dest, sale)],
                             ["household", None, "sale"])
            for model in (MaterialCostOperation, MaterialCostDebit, MaterialCostDestination):
                self.assertEqual(session.scalar(select(func.count()).select_from(model).where(model.group_id == group)), 4)
            record = session.get(MaterialCostDestination, (group, UUID(partial["operationId"])))
            self.assertEqual(record.snapshot["destination"], partial["destination"])
            self.assertEqual(record.snapshot["origin"]["locationId"], str(room))
            self.assertEqual(record.snapshot["target"]["containerId"], str(box))
        if self.postgres:
            with migration_fixture_session(self.engine, other) as session:
                self.assertIsNone(session.get(MaterialCostDestination, (group, UUID(partial["operationId"]))))

    def test_durable_cost_consumption_and_replay(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_application.stock_acquisition import StockAcquisitionService
        from services.boxtrack_application.cost_consumption import CostConsumptionService
        from services.boxtrack_application.cost_stock import locked_remaining_cost
        from services.boxtrack_application.material_cost import MaterialCost, EMPTY_COST
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityContractGate, MaterialCostOperation, MaterialCostDebit,
            StockAcquisition,
        )
        group, other, account, item, room = (uuid7() for _ in range(5))
        scope = {"account_id": account, "group_id": group}
        access = unittest.mock.Mock(return_value=True)
        permission = unittest.mock.Mock(return_value=True)
        acquire = StockAcquisitionService(self.engine, check_access=access, check_permission=permission)
        consume = CostConsumptionService(self.engine, check_access=access, check_permission=permission)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Material"),
                             Location(group_id=group, id=room, name="Room")])
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=group, minimum_contract=1))
        body = {"itemId": str(item), "quantity": {"amount": "3", "unit": "count"},
                "containerId": None, "locationId": str(room), "purpose": "household",
                "batchCode": None, "producedOn": None, "expiresOn": None,
                "purchaseDate": None, "store": None, "reference": None,
                "amount": "10", "currency": "CAD"}
        first = acquire.acquire(body, **scope, idempotency_key="acquire")
        source = UUID(first["placementId"])
        original_version = first["version"]
        def debit(version, key, n="1"):
            return consume.consume(source, {"quantity": {"amount": n, "unit": "count"}},
                **scope, expected_version=version, idempotency_key=key)
        with patch("services.boxtrack_application.cost_consumption.append_activity",
                   side_effect=RuntimeError("fixture after history flush")):
            with self.assertRaisesRegex(RuntimeError, "fixture after history flush"):
                debit(original_version, "first")
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            state = locked_remaining_cost(session, group_id=group, placement_id=source)
            self.assertEqual(state.quantity.to_wire(), body["quantity"])
            self.assertEqual(state.cost, MaterialCost.from_acquisition("10", "CAD"))
            for model in (MaterialCostOperation, MaterialCostDebit):
                self.assertEqual(session.scalar(select(func.count()).select_from(model).where(
                    model.group_id == group)), 0)
            self.assertEqual(session.scalar(select(func.count()).select_from(CreationReceipt).where(
                CreationReceipt.group_id == group)), 1)
        result = debit(original_version, "first")
        self.assertEqual(result["taken"]["cost"], {"incomplete": False,
            "components": [{"currency": "CAD", "amount": "3.3333"}]})
        self.assertEqual(result["remaining"]["cost"]["components"][0]["amount"], "6.6667")
        self.assertEqual(debit(original_version, "first"), result)
        with self.assertRaises(CreationConflict):
            debit(original_version, "first", "2")
        permission.return_value = False
        with self.assertRaises(InventoryWriteForbidden):
            debit(original_version, "first")
        permission.return_value = True
        with self.assertRaises(InventoryVersionMismatch):
            debit(original_version, "stale")
        second = debit(result["version"], "second")
        final = debit(second["version"], "final")
        self.assertEqual(final["taken"]["cost"]["components"][0]["amount"], "3.3334")
        self.assertEqual(final["remaining"]["cost"], {"incomplete": False, "components": []})
        self.assertEqual(debit(original_version, "first"), result)
        unknown = acquire.acquire({**body, "amount": None, "currency": None},
                                   **scope, idempotency_key="unknown")
        unknown_debit = consume.consume(UUID(unknown["placementId"]),
            {"quantity": {"amount": "3", "unit": "count"}}, **scope,
            expected_version=unknown["version"], idempotency_key="unknown-consume")
        self.assertEqual(unknown_debit["taken"]["cost"], {"incomplete": True, "components": []})
        self.assertEqual(unknown_debit["remaining"]["cost"], {"incomplete": False, "components": []})
        # Expire the original scoped receipt without touching durable evidence.
        operation_id = UUID(result["operationId"])
        with migration_fixture_session(self.engine, group) as session:
            for receipt in session.scalars(select(CreationReceipt).where(
                CreationReceipt.group_id == group, CreationReceipt.operation == "consumeStockWithCost")):
                receipt.expires_at = 0
        with self.assertRaises(InventoryVersionMismatch):
            debit(original_version, "first")
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            history = session.get(MaterialCostDebit, (group, operation_id, source))
            self.assertEqual(history.snapshot, {k: result[k] for k in ("before", "taken", "remaining")})
            header = session.get(MaterialCostOperation, (group, operation_id))
            self.assertEqual((header.actor_id, header.kind, header.policy),
                             (account, "consume", "material-cost-v1"))
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=source).cost, EMPTY_COST)
            self.assertEqual(session.get(StockAcquisition, (group, UUID(first["lotId"]))).amount, Decimal("10"))
            for model in (MaterialCostOperation, MaterialCostDebit):
                self.assertEqual(session.scalar(select(func.count()).select_from(model).where(
                    model.group_id == group)), 4)
            for activity in session.scalars(select(InventoryActivity).where(
                    InventoryActivity.group_id == group)):
                self.assertNotIn("cost", activity.details)
                self.assertNotIn("amount", activity.details)
        if self.postgres:
            with migration_fixture_session(self.engine, other) as session:
                self.assertIsNone(session.get(MaterialCostOperation, (group, operation_id)))
                self.assertIsNone(session.get(MaterialCostDebit, (group, operation_id, source)))
        for contract in (1, 2):
            with self.assertRaises(QuantityContractRequired):
                with inventory_session(self.engine, authorized_group_id=group, quantity_contract=contract):
                    self.fail("Current contracts must remain closed")

    def test_receipt_backed_cost_acquisition(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_application.stock_acquisition import StockAcquisitionService
        from services.boxtrack_application.cost_stock import locked_remaining_cost
        from services.boxtrack_application.material_cost import MaterialCost, UNKNOWN_COST
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityHouseholdMode, QuantityContractGate,
            StockAcquisition, StockLot, PlacementCostState, PlacementCostComponent,
        )
        group, other, account, item, measured, room, box, foreign_room = (uuid7() for _ in range(8))
        scope = {"account_id": account, "group_id": group}
        access, permission = unittest.mock.Mock(return_value=True), unittest.mock.Mock(return_value=True)
        service = StockAcquisitionService(self.engine, check_access=access, check_permission=permission)
        body = {"itemId": str(item), "quantity": {"amount": "3", "unit": "count"},
                "containerId": None, "locationId": str(room), "purpose": "household",
                "batchCode": "A", "producedOn": None, "expiresOn": None,
                "purchaseDate": "2026-12-10", "store": "Store", "reference": "Receipt",
                "amount": "10", "currency": "CAD"}
        with self.assertRaises(QuantityContractRequired):
            service.acquire(body, **scope, idempotency_key="unmarked")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Counted"),
                             Location(group_id=group, id=room, name="Pantry")])
            session.flush()
            session.add(Container(group_id=group, id=box, location_id=room, number=1))
        with inventory_session(self.engine, authorized_group_id=other) as session:
            session.add(Location(group_id=other, id=foreign_room, name="Other"))
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add_all([CostHouseholdMode(group_id=group, minimum_contract=1),
                             QuantityHouseholdMode(group_id=group, minimum_contract=2)])
            session.flush()
            session.add(CatalogueItem(group_id=group, id=measured, name="Flour",
                                      quantity_unit="g", measured_contract=2))
        first = service.acquire(body, **scope, idempotency_key="first")
        self.assertEqual(first["amount"], "10.0000")
        self.assertFalse(first["costIncomplete"])
        self.assertEqual(service.acquire({**body, "amount": "10.0000"}, **scope,
                                         idempotency_key="first"), first)
        with self.assertRaises(CreationConflict):
            service.acquire({**body, "amount": "11"}, **scope, idempotency_key="first")
        permission.return_value = False
        with self.assertRaises(InventoryWriteForbidden):
            service.acquire(body, **scope, idempotency_key="first")
        permission.return_value = True
        zero = service.acquire({**body, "amount": "0"}, **scope, idempotency_key="zero")
        unknown = service.acquire({**body, "amount": None, "currency": None},
                                  **scope, idempotency_key="unknown")
        fractional = service.acquire({**body, "itemId": str(measured),
            "quantity": {"amount": "250.000001", "unit": "g"}, "amount": "2.3456",
            "containerId": str(box), "locationId": None}, **scope, idempotency_key="measured")
        self.assertEqual(len({row["lotId"] for row in (first, zero, unknown, fractional)}), 4)
        self.assertTrue(unknown["costIncomplete"])
        self.assertFalse(zero["costIncomplete"])
        with self.assertRaises(InventoryNotFound):
            service.acquire({**body, "locationId": str(foreign_room)}, **scope, idempotency_key="foreign")
        with self.assertRaises(StockConflict):
            service.acquire({**body, "itemId": str(measured)}, **scope, idempotency_key="wrong-unit")
        with patch("services.boxtrack_application.stock_acquisition.append_activity",
                   side_effect=RuntimeError("fixture failure")):
            with self.assertRaisesRegex(RuntimeError, "fixture failure"):
                service.acquire(body, **scope, idempotency_key="rollback")
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            for model in (StockLot, Placement, StockAcquisition, PlacementCostState,
                          CreationReceipt, InventoryActivity):
                self.assertEqual(session.scalar(select(func.count()).select_from(model).where(
                    model.group_id == group)), 4)
            self.assertEqual(session.scalar(select(func.count()).select_from(PlacementCostComponent).where(
                PlacementCostComponent.group_id == group)), 3)
            for result, cost in [(first, MaterialCost.from_acquisition("10", "CAD")),
                                 (zero, MaterialCost.from_acquisition("0", "CAD")),
                                 (unknown, UNKNOWN_COST),
                                 (fractional, MaterialCost.from_acquisition("2.3456", "CAD"))]:
                state = locked_remaining_cost(session, group_id=group,
                                              placement_id=UUID(result["placementId"]))
                self.assertEqual(state.cost, cost)
                self.assertEqual(state.quantity.to_wire(), result["quantity"])
                self.assertTrue(state.recorded)
                original = session.get(StockAcquisition, (group, UUID(result["lotId"])))
                self.assertEqual(original.quantity, state.quantity.amount)
                self.assertEqual(original.currency, result["currency"])
                self.assertEqual(original.amount, Decimal(result["amount"]) if result["amount"] else None)
            for row in session.scalars(select(InventoryActivity).where(InventoryActivity.group_id == group)):
                self.assertNotIn("amount", row.details)
                self.assertNotIn("reference", row.details)
        recovered = service.acquire(body, **scope, idempotency_key="rollback")
        self.assertEqual(service.acquire(body, **scope, idempotency_key="rollback"), recovered)
        for contract in (1, 2):
            with self.assertRaises(QuantityContractRequired):
                with inventory_session(self.engine, authorized_group_id=group, quantity_contract=contract):
                    self.fail("Cost candidate must stay unmounted")

    def test_locked_material_cost_debit_and_rollback(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_application.cost_stock import (
            locked_remaining_cost, debit_remaining_cost,
        )
        from services.boxtrack_application.material_cost import EMPTY_COST, UNKNOWN_COST, MaterialCost
        from services.boxtrack_application.quantities import Quantity
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, StockAcquisition, PlacementCostState,
            PlacementCostComponent, StockLot, QuantityContractGate,
        )
        group, other, item, lot, source, legacy, missing = (uuid7() for _ in range(7))
        with self.assertRaises(QuantityContractRequired):
            with _cost_candidate_session(self.engine, authorized_group_id=group):
                self.fail("Unmarked household must not enter cost candidate")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            with self.assertRaises(RuntimeError):
                locked_remaining_cost(session, group_id=group, placement_id=source)
            session.add(CatalogueItem(group_id=group, id=item, name="Cost debit fixture"))
            session.flush()
            session.add(StockLot(group_id=group, id=lot, item_id=item))
            session.flush()
            session.add_all([
                Placement(group_id=group, id=source, item_id=item, lot_id=lot, quantity=3),
                Placement(group_id=group, id=legacy, item_id=item, quantity=2),
                Placement(group_id=group, id=missing, item_id=item, lot_id=lot, quantity=1),
            ])
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=group, minimum_contract=1))
            session.flush()
            session.add(StockAcquisition(group_id=group, lot_id=lot, item_id=item,
                quantity=Decimal("4"), quantity_unit="count", amount=Decimal("10"), currency="CAD"))
            session.add(PlacementCostState(group_id=group, placement_id=source, incomplete=0))
            session.flush()
            session.add(PlacementCostComponent(group_id=group, placement_id=source,
                currency="CAD", amount=Decimal("10")))
        def amount(n):
            return Quantity(Decimal(n), "count")
        def debit(session, version, n):
            return debit_remaining_cost(session, group_id=group, placement_id=source,
                                        expected_version=version, requested=amount(n))
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            original = locked_remaining_cost(session, group_id=group, placement_id=source)
            self.assertEqual(original.cost, MaterialCost.from_acquisition("10", "CAD"))
            self.assertEqual(original.quantity, amount(3))
            self.assertTrue(original.recorded)
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=legacy).cost,
                             UNKNOWN_COST)
            with self.assertRaises(StockConflict):
                locked_remaining_cost(session, group_id=group, placement_id=missing)
            with self.assertRaises(RuntimeError):
                locked_remaining_cost(session, group_id=other, placement_id=source)
            with self.assertRaises(InventoryNotFound):
                locked_remaining_cost(session, group_id=group, placement_id=uuid7())
        with self.assertRaisesRegex(RuntimeError, "fixture rollback"):
            with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
                result = debit(session, original.version, 1)
                self.assertEqual(result.taken_cost, MaterialCost.from_acquisition("3.3333", "CAD"))
                self.assertEqual(result.remaining.cost, MaterialCost.from_acquisition("6.6667", "CAD"))
                raise RuntimeError("fixture rollback")
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=source), original)
            result = debit(session, original.version, 1)
            self.assertEqual(result.before, original)
            self.assertEqual(result.remaining.version, original.version + 1)
            self.assertEqual(result.remaining.quantity, amount(2))
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            with self.assertRaises(InventoryVersionMismatch):
                debit(session, original.version, 1)
            with self.assertRaises(StockConflict):
                debit(session, result.remaining.version, 3)
            second = debit(session, result.remaining.version, 1)
            final = debit(session, second.remaining.version, 1)
            self.assertEqual(final.taken_cost, MaterialCost.from_acquisition("3.3334", "CAD"))
            self.assertEqual(final.remaining.cost, EMPTY_COST)
            self.assertEqual(final.remaining.quantity, amount(0))
            unknown = debit_remaining_cost(session, group_id=group, placement_id=legacy,
                expected_version=1, requested=amount(2))
            self.assertEqual(unknown.taken_cost, UNKNOWN_COST)
            self.assertEqual(unknown.remaining.cost, EMPTY_COST)
            self.assertFalse(unknown.remaining.recorded)
        with _cost_candidate_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(locked_remaining_cost(session, group_id=group, placement_id=source),
                             final.remaining)
            self.assertIsNone(session.get(PlacementCostComponent, (group, source, "CAD")))
            self.assertEqual(session.get(StockAcquisition, (group, lot)).amount, Decimal("10"))
        for contract in (1, 2):
            with self.assertRaises(QuantityContractRequired):
                with inventory_session(self.engine, authorized_group_id=group, quantity_contract=contract):
                    self.fail("Existing contract must remain closed")

    def test_quantity_admission_fails_closed_if_singleton_is_missing(self):
        from services.boxtrack_persistence.database import QuantityAdmissionUnavailable
        from services.boxtrack_persistence.models import QuantityContractGate
        with migration_fixture_session(self.engine, A) as session:
            session.delete(session.get(QuantityContractGate, 1))
        try:
            with self.assertRaises(QuantityAdmissionUnavailable):
                with inventory_session(self.engine, authorized_group_id=A):
                    self.fail("Missing singleton must not permit access")
        finally:
            with migration_fixture_session(self.engine, A) as session:
                session.add(QuantityContractGate(singleton=1))

    def test_placement_quantity_basis_fk_and_exact_mapped_column(self):
        from decimal import Decimal
        from sqlalchemy import inspect
        fks = inspect(self.engine).get_foreign_keys("placements", schema="boxtrack_inventory")
        basis = next(row for row in fks if row["name"] == "fk_placement_quantity_basis")
        self.assertEqual(basis["constrained_columns"], ["group_id", "item_id", "quantity_unit"])
        self.assertEqual(basis["referred_columns"], ["group_id", "id", "quantity_unit"])
        group = identifier(960)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            row = session.get(Placement, (group, identifier(963)))
            self.assertIs(type(row.quantity), int)
            self.assertEqual(row.quantity_unit, "count")
            raw = session.scalar(select(Placement.quantity).where(
                Placement.group_id == group, Placement.id == identifier(963)))
            self.assertIs(type(raw), Decimal)
            self.assertEqual(raw, Decimal("2147483647.000000"))
        # A measured value is rejected by the still-authoritative DB gate,
        # even though the mapped exact amount column can represent it.
        def fractional():
            with inventory_session(self.engine, authorized_group_id=group) as session:
                row = session.get(Placement, (group, identifier(963)))
                row.quantity = Decimal("0.125000")
                session.flush()
        self.assert_constraint_violation(fractional, kind="check")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.get(Placement, (group, identifier(963))).quantity, 2147483647)

    def test_exact_adapter_round_trips_decimal_without_enabling_measured_stock(self):
        from decimal import Decimal
        from sqlalchemy import cast, literal
        from services.boxtrack_persistence.quantity_column import ExactQuantityColumn
        with inventory_session(self.engine, authorized_group_id=A) as session:
            for expected in (Decimal("0.000001"), Decimal("1.000000"), Decimal("999999999999.999999")):
                value = session.scalar(select(cast(literal(expected, type_=ExactQuantityColumn()),
                                                   ExactQuantityColumn())))
                self.assertIs(type(value), Decimal)
                self.assertEqual(value, expected)

    def test_count_only_quantity_migration_preserves_exact_old_data_and_blocks_activation(self):
        from decimal import Decimal
        from services.boxtrack_persistence.models import RecipeComponent
        group = identifier(960)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            item = session.get(CatalogueItem, (group, identifier(961)))
            self.assertEqual(item.quantity_unit, "count")
            self.assertEqual(item.version, 1)
            for pid, expected in ((962, 0), (963, 2147483647)):
                row = session.get(Placement, (group, identifier(pid)))
                self.assertIs(type(row.quantity), int)
                self.assertEqual(row.quantity_unit, "count")
                self.assertEqual(row.quantity, expected)
                self.assertEqual(row.version, 1)
            row = session.get(RecipeComponent, (group, identifier(964), 1, "input", identifier(961)))
            self.assertIs(type(row.quantity), int)
            self.assertEqual(row.quantity, 2147483647)
            self.assertEqual(row.quantity_unit, "count")
            self.assertEqual(session.scalar(select(func.sum(Placement.quantity)).where(
                Placement.group_id == group)), 2147483647)
            # Cast bypasses the count adapter, proving actual fixed-point storage.
            from sqlalchemy import cast, Numeric
            raw = session.scalar(select(cast(Placement.quantity, Numeric(18, 6))).where(
                Placement.group_id == group, Placement.id == identifier(963)))
            self.assertEqual(raw, Decimal("2147483647.000000"))
        reads = InventoryReadService(self.engine, check_access=lambda a, g: g == group)
        result = reads.item_information(identifier(961), group_id=group, account_id=identifier(965))
        self.assertIs(type(result["recordedQuantity"]), int)
        self.assertEqual(result["recordedQuantity"], 2147483647)
        json.dumps(result)
        for statement in (
            "UPDATE boxtrack_inventory.catalogue_items SET quantity_unit='g'",
            "UPDATE boxtrack_inventory.placements SET quantity=0.5",
            "UPDATE boxtrack_inventory.placements SET quantity_unit='g'",
            "UPDATE boxtrack_inventory.placements SET quantity=2147483648",
            "UPDATE boxtrack_inventory.recipe_components SET quantity=1.5",
        ):
            # Restrict raw SQL to the isolated fixture tenant on MariaDB too.
            def invalid():
                with inventory_session(self.engine, authorized_group_id=group) as session:
                    # UUID columns have different native wire formats.
                    predicate = "group_id=CAST(:group AS uuid)" if self.postgres else "group_id=:group"
                    value = str(group) if self.postgres else group.hex
                    session.execute(text(statement + " WHERE " + predicate), {"group": value})
            with self.subTest(statement=statement):
                kind = "foreign_key" if "placements SET quantity_unit" in statement else "check"
                self.assert_constraint_violation(invalid, kind=kind)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.get(CatalogueItem, (group, identifier(961))).quantity_unit, "count")
            self.assertEqual(session.get(Placement, (group, identifier(963))).quantity, 2147483647)

    def test_v2_count_bridge_reuses_authoritative_receipts_and_conserves_stock(self):
        from uuid6 import uuid7
        from services.boxtrack_application.stock_v2 import CountStockV2Bridge
        group, account, room, box = (uuid7() for _ in range(4))
        scope = {"account_id": account, "group_id": group}
        access = lambda a, g: a == account and g == group
        permission = lambda a, g, p: access(a, g)
        reads = InventoryReadService(self.engine, check_access=access)
        creates = InventoryCreateService(self.engine, check_access=access, check_permission=permission)
        updates = InventoryUpdateService(self.engine, check_access=access, check_permission=permission)
        stock = StockTransferService(self.engine, check_access=access, check_permission=permission)
        bridge = CountStockV2Bridge(reads=reads, creates=creates, updates=updates, stock=stock,
            packing=None, check_access=access, check_permission=permission)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add(Location(group_id=group, id=room, name="V2 fixture"))
            session.flush()
            session.add(Container(group_id=group, id=box, number=1, location_id=room))
        original = creates.create_catalogue_item({"name": "Counted flour packages"}, **scope,
                                                  idempotency_key="v2-definition")
        definition = bridge.create_catalogue_item({"name": "Counted flour packages", "quantityUnit": "count"},
                                                   **scope, idempotency_key="v2-definition")
        self.assertEqual(definition["id"], original["id"])
        self.assertEqual(definition["quantityUnit"], "count")
        item = UUID(original["id"])
        counted = lambda n: {"amount": str(n), "unit": "count"}
        body = {"itemId": str(item), "quantity": 10}
        legacy = stock.create_packed_placement(box, body, **scope, idempotency_key="v2-acquire")
        created = bridge.create_packed_placement(box, {**body, "quantity": counted(10)},
                                                  **scope, idempotency_key="v2-acquire")
        self.assertEqual(created["id"], legacy["id"])
        pid = UUID(created["id"])
        self.assertEqual(bridge.item_information(item, **scope)["recordedQuantity"], counted(10))
        moved = bridge.transfer_placement(pid, {"quantity": counted(3), "locationId": str(room)},
                     **scope, expected_version=created["version"], idempotency_key="v2-move")
        replay = stock.transfer_placement(pid, {"quantity": 3, "locationId": str(room)},
                     **scope, expected_version=created["version"], idempotency_key="v2-move")
        self.assertEqual(moved["destination"]["id"], replay["destination"]["id"])
        self.assertEqual(moved["remaining"]["quantity"], counted(7))
        self.assertEqual(moved["destination"]["quantity"], counted(3))
        dest = UUID(moved["destination"]["id"])
        consumed = bridge.consume_placement(dest, {"quantity": counted(2)}, **scope,
                     expected_version=moved["destination"]["version"], idempotency_key="v2-consume")
        self.assertEqual(consumed["quantity"], counted(1))
        self.assertEqual(bridge.item_information(item, **scope)["recordedQuantity"], counted(8))
        with self.assertRaises(StockConflict):
            bridge.consume_placement(dest, {"quantity": {"amount": "0.500000", "unit": "g"}}, **scope,
                     expected_version=consumed["version"], idempotency_key="v2-disabled")
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 8)
        with self.assertRaises(InventoryNotFound):
            bridge.item_information(item, account_id=account, group_id=uuid7())

    def test_guarded_measured_stock_real_transactions_and_undo(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_persistence.database import QuantityContractRequired
        from services.boxtrack_persistence.models import (
            QuantityContractGate, QuantityHouseholdMode, PackingContinuation, PackingAddition, IndividualAsset,
        )
        from services.boxtrack_application.measured_stock_reads import CanonicalStockReadService
        from services.boxtrack_application.stock_v2 import CanonicalStockV2Writes
        from services.boxtrack_application.packing_history import list_additions, scope_history
        group, other, account, box, room, token = (uuid7() for _ in range(6))
        scope = {"group_id": group, "account_id": account}
        auth = lambda a, g: a == account and g in (group, other)
        permission = lambda a, g, p: auth(a, g)
        legacy = StockTransferService(self.engine, check_access=auth, check_permission=permission)
        stock = StockTransferService(self.engine, check_access=auth, check_permission=permission,
                                     canonical_quantities=True)
        updates = InventoryUpdateService(self.engine, check_access=auth, check_permission=permission,
                                         canonical_quantities=True)
        creates = InventoryCreateService(self.engine, check_access=auth, check_permission=permission,
                                         canonical_quantities=True)
        reads = CanonicalStockReadService(self.engine, check_access=auth)
        old_reads = InventoryReadService(self.engine, check_access=auth)
        amount = lambda n: {"amount": n, "unit": "g"}
        body = {"name": "Synthetic flour", "quantityUnit": "g", "upc": "000123450"}
        wire = CanonicalStockV2Writes(self.engine, check_access=auth, check_permission=permission)
        with self.assertRaises(QuantityContractRequired):
            creates.create_catalogue_item(body, **scope, idempotency_key="not-marked")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([Container(group_id=group, id=box, number=1),
                             Location(group_id=group, id=room, name="Shelf")])
            session.flush()
            session.add(PackingContinuation(group_id=group, account_id=account,
                        session_id=token, container_id=box))
        # Disposable fixture only; no runtime marker writer.
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(QuantityHouseholdMode(group_id=group, minimum_contract=2))
        item_record = creates.create_catalogue_item(body, **scope, idempotency_key="measured-item")
        self.assertEqual(item_record["quantityUnit"], "g")
        self.assertEqual(creates.create_catalogue_item(body, **scope,
                         idempotency_key="measured-item"), item_record)
        item = UUID(item_record["id"])
        with self.assertRaises(QuantityContractRequired):
            old_reads.catalogue_items(**scope)
        self.assertEqual(old_reads.catalogue_items(group_id=other, account_id=account).total_count, 0)
        acquisition = {"itemId": str(item), "quantity": amount("1000.000000")}
        packed = stock.create_packed_placement(box, acquisition, **scope, idempotency_key="acquire")
        source = UUID(packed["id"])
        self.assertEqual(stock.create_packed_placement(box, acquisition, **scope,
                         idempotency_key="acquire"), packed)
        with self.assertRaises(QuantityContractRequired):
            legacy.create_packed_placement(box, {"itemId": str(item), "quantity": 1},
                                           **scope, idempotency_key="old")
        moved = stock.transfer_placement(source, {"quantity": amount("250.125000"), "locationId": str(room)},
                                         **scope, expected_version=1, idempotency_key="move")
        self.assertEqual(moved["remaining"]["quantity"], amount("749.875000"))
        dest = UUID(moved["destination"]["id"])
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], amount("1000.000000"))
        self.assertEqual(reads.placement_information(dest, **scope)["placement"]["quantity"], amount("250.125000"))
        # Every lookup path uses the same canonical records and exact amounts.
        self.assertEqual(reads.catalogue_items(**scope, query="flour").items[0]["quantityUnit"], "g")
        self.assertEqual(reads.catalogue_by_barcode("000123450", **scope).items[0]["id"], str(item))
        for result in (reads.search("flour", **scope), reads.stock_by_barcode("000123450", **scope),
                       reads.item_placements(item, **scope)):
            self.assertEqual(result.total_count, 2)
            self.assertEqual({row["placement"]["quantity"]["amount"] for row in result.items},
                             {"749.875000", "250.125000"})
        self.assertEqual(reads.container_stock(box, **scope).items[0]["placement"]["quantity"], amount("749.875000"))
        self.assertEqual(reads.container_placements(box, **scope).items[0]["quantity"], amount("749.875000"))
        self.assertEqual(reads.stock_details(dest, **scope)["quantity"], amount("250.125000"))
        self.assertEqual(reads.placement_asset(dest, **scope)["quantity"], amount("250.125000"))
        for row in reads.stock_view(item_id=item, **scope).items:
            self.assertEqual(row["match"]["placement"]["quantity"], row["details"]["quantity"])
            json.dumps(row)
        self.assertEqual(reads.search("flour", **scope, page=1, page_size=1).total_count, 2)
        self.assertEqual(reads.search("flour", account_id=account, group_id=other).total_count, 0)
        # Same measured receipt, adapted without another acquisition.
        self.assertEqual(wire.create_packed_placement(box, acquisition, **scope, idempotency_key="acquire"), packed)
        self.assertEqual(wire.update_catalogue_item(item, {"name": "Synthetic flour"}, **scope,
                         expected_version=item_record["version"])["quantityUnit"], "g")
        with self.assertRaises(ValueError):
            wire.update_catalogue_item(item, {"quantityUnit": "mL"}, **scope, expected_version=2)
        # Transfer back into the active packing box and undo that exact
        # split, proving the immutable fractional history and merge.
        request = {"quantity": amount("100.000001"), "containerId": str(box),
                   "packingSessionId": str(token)}
        repacked = stock.transfer_placement(dest, request, **scope, expected_version=1, idempotency_key="repack")
        with inventory_session(self.engine, authorized_group_id=group, quantity_contract=2) as session:
            history = list_additions(session, **scope, session_id=token, page=1, page_size=10)
            addition = UUID(history.items[0]["id"])
            self.assertEqual(history.items[0]["quantity"], amount("100.000001"))
            canonical = list_additions(session, **scope, session_id=token, page=1, page_size=10,
                                       canonical_quantities=True)
            self.assertEqual(canonical.items[0], history.items[0])
        undo = stock.undo_packing_addition(addition, {"packingSessionId": str(token)},
                                           **scope, idempotency_key="undo")
        self.assertEqual(stock.undo_packing_addition(addition, {"packingSessionId": str(token)},
                         **scope, idempotency_key="undo"), undo)
        self.assertEqual(reads.placement_information(dest, **scope)["placement"]["quantity"], amount("250.125000"))
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], amount("1000.000000"))
        restored_version = reads.placement_information(dest, **scope)["placement"]["version"]
        allocated = updates.update_stock_details(dest, {"action": "allocate", "quantity": amount("50.000001"),
                       "purpose": "sale"}, **scope, expected_version=restored_version)
        self.assertEqual(allocated["quantity"], amount("50.000001"))
        sale = UUID(allocated["placementId"])
        consumed = stock.consume_placement(sale, {"quantity": amount("0.000001")}, **scope,
                            expected_version=allocated["version"], idempotency_key="consume")
        self.assertEqual(consumed["quantity"], amount("50.000000"))
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], amount("999.999999"))
        self.assertEqual(wire.consume_placement(sale, {"quantity": amount("0.000001")}, **scope,
                         expected_version=allocated["version"], idempotency_key="consume"), consumed)
        activity = reads.activity(**scope).items
        consumed_event = next(row for row in activity if row["details"].get("operation") == "consume")
        self.assertEqual(consumed_event["details"]["quantity"], amount("0.000001"))
        self.assertEqual(consumed_event["details"]["remainingQuantity"], amount("50.000000"))
        summary = reads.item_activity(item, **scope)
        self.assertIn("stock_consumed", {row["kind"] for row in summary.items})
        self.assertTrue(all(set(row) == {"kind", "occurredAt"} for row in summary.items))
        # A mixed household still has ordinary counted inventory; exact
        # facade outputs count objects without rewriting legacy receipts.
        counted = wire.create_catalogue_item({"name": "Counted tools", "quantityUnit": "count"},
                                              **scope, idempotency_key="counted-item")
        count_body = {"itemId": counted["id"], "quantity": {"amount": "2", "unit": "count"},
                      "packingSessionId": str(token)}
        count_result = wire.create_packed_placement(box, count_body, **scope, idempotency_key="counted-acquire")
        self.assertEqual(count_result["quantity"], count_body["quantity"])
        self.assertEqual(wire.create_packed_placement(box, count_body, **scope,
                         idempotency_key="counted-acquire"), count_result)
        with inventory_session(self.engine, authorized_group_id=group, quantity_contract=2) as session:
            canonical = list_additions(session, **scope, session_id=token, page=1, page_size=10,
                                       canonical_quantities=True)
            self.assertEqual({row["quantity"]["unit"] for row in canonical.items}, {"count", "g"})
            self.assertEqual(session.get(Placement, (group, UUID(count_result["id"]))).quantity, 2)
        self.assertEqual(reads.item_information(UUID(counted["id"]), **scope)["recordedQuantity"],
                         count_body["quantity"])
        with self.assertRaises(StockConflict):
            stock.consume_placement(sale, {"quantity": {"amount": "1.000000", "unit": "mL"}}, **scope,
                                expected_version=consumed["version"], idempotency_key="wrong-unit")
        with self.assertRaises(InventoryNotFound):
            reads.item_information(item, account_id=account, group_id=other)
        with inventory_session(self.engine, authorized_group_id=group, quantity_contract=2) as session:
            row = session.get(Placement, (group, sale))
            self.assertIs(type(row.quantity), Decimal)
            self.assertEqual(row.quantity, Decimal("50.000000"))
            self.assertEqual(row.quantity_unit, "g")
        def invalid_asset():
            with inventory_session(self.engine, authorized_group_id=group, quantity_contract=2) as session:
                session.add(IndividualAsset(group_id=group, id=uuid7(), item_id=item))
                session.flush()
        self.assert_constraint_violation(invalid_asset, kind="foreign_key")
        def remove_marker():
            with migration_fixture_session(self.engine, group) as session:
                session.scalar(select(QuantityContractGate.singleton).with_for_update())
                session.delete(session.get(QuantityHouseholdMode, group))
                session.flush()
        # MariaDB reports 1451 for attempted referenced-parent deletion,
        # whereas our insertion FK helper expects 1452.
        with self.assertRaises(IntegrityError):
            remove_marker()

    def test_measured_catalogue_requires_matching_marker_and_exact_case(self):
        from uuid6 import uuid7
        group, other = uuid7(), uuid7()
        from services.boxtrack_persistence.models import QuantityHouseholdMode, QuantityContractGate
        with migration_fixture_session(self.engine, other) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(QuantityHouseholdMode(group_id=other, minimum_contract=2))
        def invalid(unit, contract, scope):
            with migration_fixture_session(self.engine, scope) as session:
                session.add(CatalogueItem(group_id=scope, id=uuid7(), name="Rejected",
                                          quantity_unit=unit, measured_contract=contract))
                session.flush()
        self.assert_constraint_violation(lambda: invalid("g", None, group), kind="check")
        self.assert_constraint_violation(lambda: invalid("g", 2, group), kind="foreign_key")
        for unit in ("G", "ml", "ML", "mL ", "COUNT"):
            self.assert_constraint_violation(lambda: invalid(unit, 2, other), kind="check")

    def test_internal_canonical_stock_path_preserves_count_replay_and_rejects_wrong_basis(self):
        from uuid6 import uuid7
        from services.boxtrack_application.stock_transfers import StockTransferService
        from services.boxtrack_application.inventory_updates import InventoryUpdateService
        from services.boxtrack_persistence.models import PackingContinuation, PackingAddition
        from services.boxtrack_application.packing_history import list_additions, scope_history
        group, account, item, box, room, token = (uuid7() for _ in range(6))
        scope = {"group_id": group, "account_id": account}
        access = lambda a, g: a == account and g == group
        permission = lambda a, g, p: access(a, g)
        legacy = StockTransferService(self.engine, check_access=access, check_permission=permission)
        internal = StockTransferService(self.engine, check_access=access, check_permission=permission,
                                        canonical_quantities=True)
        update = InventoryUpdateService(self.engine, check_access=access, check_permission=permission,
                                        canonical_quantities=True)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Count fixture"),
                             Location(group_id=group, id=room, name="Shelf"),
                             Container(group_id=group, id=box, number=1)])
            session.flush()
            session.add(PackingContinuation(group_id=group, account_id=account,
                        session_id=token, container_id=box))
        counted = lambda n: {"amount": str(n), "unit": "count"}
        body = {"itemId": str(item), "quantity": 10, "packingSessionId": str(token)}
        acquired = legacy.create_packed_placement(box, body, **scope, idempotency_key="old-acquire")
        self.assertEqual(internal.create_packed_placement(box, {**body, "quantity": counted(10)},
                         **scope, idempotency_key="old-acquire"), acquired)
        pid = UUID(acquired["id"])
        with self.assertRaises(StockConflict):
            internal.consume_placement(pid, {"quantity": {"amount": "1.000000", "unit": "g"}},
                                       **scope, expected_version=1, idempotency_key="wrong")
        moved = internal.transfer_placement(pid, {"quantity": counted(3), "locationId": str(room)},
                                           **scope, expected_version=1, idempotency_key="move")
        self.assertEqual(moved["remaining"]["quantity"], 7)
        dest = UUID(moved["destination"]["id"])
        allocated = update.update_stock_details(dest, {"action": "allocate", "quantity": counted(2),
                       "purpose": "sale"}, **scope, expected_version=1)
        self.assertEqual(allocated["quantity"], 2)
        consumed = internal.consume_placement(UUID(allocated["placementId"]), {"quantity": counted(1)},
                       **scope, expected_version=allocated["version"], idempotency_key="consume")
        self.assertEqual(consumed["quantity"], 1)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.scalar(select(func.sum(Placement.quantity)).where(
                Placement.group_id == group, Placement.item_id == item)), 9)
            scope_history(session, account)
            historical = session.scalar(select(PackingAddition).where(
                PackingAddition.group_id == group, PackingAddition.account_id == account))
            self.assertEqual(historical.quantity_unit, "count")
            self.assertEqual(historical.result["quantity"], 10)
            self.assertEqual(list_additions(session, **scope, session_id=token,
                             page=1, page_size=10).items[0]["quantity"], 10)

    def test_exact_placement_information_uses_scoped_joins_and_current_location(self):
        from uuid6 import uuid7
        group, other, denied, account, item, pid, second, room, box = (uuid7() for _ in range(9))
        allowed = {group, other}
        reads = InventoryReadService(self.engine, check_access=lambda a, g: a == account and g in allowed)
        scope = {"group_id": group, "account_id": account}
        for tenant, name in ((group, "Ordinary"), (other, "Foreign secret")):
            with inventory_session(self.engine, authorized_group_id=tenant) as session:
                session.add_all([CatalogueItem(group_id=tenant, id=item, name=name),
                                 Location(group_id=tenant, id=room, name=name)])
                session.flush()
                session.add(Container(group_id=tenant, id=box, number=1, label=name, location_id=room))
                session.flush()
                session.add(Placement(group_id=tenant, id=pid, item_id=item, container_id=box,
                                      quantity=3 if tenant == group else 99))
                if tenant == group:
                    session.add(Placement(group_id=tenant, id=second, item_id=item, quantity=0))
        match = reads.placement_information(pid, **scope)
        self.assertEqual(match["item"]["name"], "Ordinary")
        self.assertEqual(match["container"]["label"], "Ordinary")
        self.assertEqual(match["placement"]["quantity"], 3)
        self.assertEqual(match["effectiveLocationId"], str(room))
        self.assertEqual(reads.placement_information(second, **scope)["placement"]["quantity"], 0)
        self.assertIsNone(reads.placement_information(second, **scope)["container"])
        self.assertIsNone(reads.placement_information(second, **scope)["effectiveLocationId"])
        self.assertEqual(reads.placement_information(pid, group_id=other, account_id=account)["placement"]["quantity"], 99)
        for tenant, target in ((other, second), (group, uuid7()), (denied, pid)):
            with self.assertRaises(InventoryNotFound):
                reads.placement_information(target, group_id=tenant, account_id=account)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            record = session.get(Placement, (group, pid))
            record.container_id = None
            record.location_id = room
        moved = reads.placement_information(pid, **scope)
        self.assertIsNone(moved["container"])
        self.assertEqual(moved["effectiveLocationId"], str(room))
        self.assertEqual(moved["placement"]["quantity"], 3)
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 3)
        allowed.remove(group)
        with self.assertRaises(InventoryNotFound):
            reads.placement_information(pid, **scope)

    def test_asset_purchase_facts_are_exact_scoped_and_survive_movement(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import AssetPurchase
        group, other, account, item, pid, room = (uuid7() for _ in range(6))
        scope = {"group_id": group, "account_id": account}
        permissions = {"boxtrack.inventory.update"}
        access = lambda a, g: g in (group, other, A)
        permission = lambda a, g, p: p in permissions
        reads = InventoryReadService(self.engine, check_access=access)
        writes = InventoryUpdateService(self.engine, check_access=access, check_permission=permission)
        stock = StockTransferService(self.engine, check_access=access, check_permission=permission)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Purchased fixture"),
                             Location(group_id=group, id=room, name="Shelf")])
            session.flush()
            session.add(Placement(group_id=group, id=pid, item_id=item, quantity=1))
        payload = {"purchaseDate": "2024-02-29", "amount": "12345678.9012", "currency": "CAD",
                   "store": "  Fixture store  ", "warrantyDuration": 24, "warrantyUnit": "months"}
        self.assertEqual(reads.asset_purchase(pid, **scope),
                         {"placementId": str(pid), "version": 1, "assetId": None, "purchase": None})
        with self.assertRaises(ValueError):
            writes.set_asset_purchase(pid, {**payload, "currency": None}, **scope, expected_version=1)
        with patch("services.boxtrack_application.inventory_updates.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                writes.set_asset_purchase(pid, payload, **scope, expected_version=1)
        self.assertEqual(reads.asset_purchase(pid, **scope),
                         {"placementId": str(pid), "version": 1, "assetId": None, "purchase": None})
        created = writes.set_asset_purchase(pid, payload, **scope, expected_version=1)
        self.assertEqual(created["version"], 2)
        self.assertIsNotNone(created["assetId"])
        asset = reads.placement_asset(pid, **scope)
        self.assertEqual(asset["quantity"], 1)
        self.assertEqual(asset["version"], 2)
        self.assertEqual(asset["asset"]["id"], created["assetId"])
        self.assertEqual(reads.asset_purchase(pid, **scope), created)
        for invalid in ({"amount": 1.23}, {"amount": "1e2"}, {"amount": "1.00001"},
                        {"currency": None}, {"purchaseDate": "2025-02-29"},
                        {"warrantyDuration": True}, {"warrantyUnit": None}):
            with self.assertRaises(ValueError):
                writes.set_asset_purchase(pid, {**payload, **invalid}, **scope, expected_version=2)
        permissions.clear()
        with self.assertRaises(InventoryWriteForbidden):
            writes.set_asset_purchase(pid, payload, **scope, expected_version=2)
        permissions.add("boxtrack.inventory.update")
        with patch("services.boxtrack_application.inventory_updates.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                writes.set_asset_purchase(pid, payload, **scope, expected_version=2)
        self.assertEqual(reads.asset_purchase(pid, **scope), created)
        saved = writes.set_asset_purchase(pid, payload, **scope, expected_version=2)
        purchase_id = saved["purchase"]["id"]
        self.assertEqual(saved["purchase"], {"id": purchase_id, **payload, "store": "Fixture store",
                                             "estimatedManufacturerExpiry": "2026-02-28"})
        self.assertEqual(saved["assetId"], asset["asset"]["id"])
        self.assertEqual(reads.asset_purchase(pid, **scope), saved)
        with self.assertRaises(InventoryVersionMismatch):
            writes.set_asset_purchase(pid, payload, **scope, expected_version=2)
        with self.assertRaises(InventoryNotFound):
            reads.asset_purchase(pid, account_id=account, group_id=other)
        stock.transfer_placement(pid, {"quantity": 1, "locationId": str(room)}, **scope, expected_version=3)
        moved = reads.asset_purchase(pid, **scope)
        self.assertEqual(moved["purchase"], saved["purchase"])
        self.assertEqual(moved["version"], 4)
        cleared = writes.set_asset_purchase(pid, dict.fromkeys(payload), **scope, expected_version=4)
        self.assertEqual(cleared["purchase"], {"id": purchase_id, **dict.fromkeys(payload),
                                               "estimatedManufacturerExpiry": None})
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 1)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(AssetPurchase).where(AssetPurchase.group_id == group)), 1)
        if self.postgres:
            with inventory_session(self.engine, authorized_group_id=other) as session:
                self.assertIsNone(session.scalar(select(AssetPurchase).where(AssetPurchase.id == UUID(purchase_id))))

    def test_stock_view_filters_before_paging_and_preserves_shared_lot(self):
        from datetime import date
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import StockLot
        group, other, account, item, lot, room, box, sale, home, unknown, zero = (uuid7() for _ in range(11))
        scope = {"group_id": group, "account_id": account}
        reads = InventoryReadService(self.engine, check_access=lambda a, g: a == account and g in (group, other))
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Jam", upc="000123"),
                             Location(group_id=group, id=room, name="Pantry")])
            session.flush()
            session.add(StockLot(group_id=group, id=lot, item_id=item, batch_code="JAM%1", expires_on=date(2027, 6, 1)))
            session.add(Container(group_id=group, id=box, number=99, label="Jam box", location_id=room))
            session.flush()
            session.add_all([Placement(group_id=group, id=sale, item_id=item, container_id=box, quantity=9, purpose="sale", lot_id=lot),
                             Placement(group_id=group, id=home, item_id=item, location_id=room, quantity=1, purpose="household", lot_id=lot),
                             Placement(group_id=group, id=unknown, item_id=item, quantity=2),
                             Placement(group_id=group, id=zero, item_id=item, quantity=0)])
        result = reads.stock_view(**scope, page_size=1)
        self.assertEqual(result.total_count, 3)
        self.assertEqual(len(result.items), 1)
        due = reads.stock_view(**scope, expires_by=date(2027, 6, 1), query="JAM%", barcode="000123")
        self.assertEqual(due.total_count, 2)
        self.assertEqual(sum(row["details"]["quantity"] for row in due.items), 10)
        self.assertEqual({row["details"]["lot"]["id"] for row in due.items}, {str(lot)})
        self.assertEqual(reads.stock_view(**scope, expires_by=date(2027, 5, 31)).total_count, 0)
        self.assertEqual(reads.stock_view(**scope, purpose="sale", container_id=box).items[0]["details"]["quantity"], 9)
        self.assertEqual(reads.stock_view(**scope, purpose="household", item_id=item).items[0]["details"]["quantity"], 1)
        self.assertEqual(reads.stock_view(**scope, purpose="unassigned", unknown_expiry=True).total_count, 1)
        self.assertEqual(reads.stock_view(**scope, barcode="123").total_count, 0)
        self.assertEqual(reads.stock_view(account_id=account, group_id=other).total_count, 0)
        with self.assertRaises(InventoryNotFound):
            reads.stock_view(account_id=account, group_id=other, container_id=box)

    def test_consumption_conserves_lot_and_replays_only_once(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import StockLot
        group, other, account, item, lot, first, second = (uuid7() for _ in range(7))
        scope = {"group_id": group, "account_id": account}
        access = lambda a, g: a == account and g in (group, other)
        permissions = {"boxtrack.inventory.update"}
        stock = StockTransferService(self.engine, check_access=access,
                                     check_permission=lambda a, g, p: p in permissions)
        reads = InventoryReadService(self.engine, check_access=access)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add(CatalogueItem(group_id=group, id=item, name="Consumption fixture"))
            session.flush()
            session.add(StockLot(group_id=group, id=lot, item_id=item, batch_code="TEST"))
            session.flush()
            session.add_all([Placement(group_id=group, id=first, item_id=item, lot_id=lot,
                                       purpose="household", quantity=3),
                             Placement(group_id=group, id=second, item_id=item, lot_id=lot,
                                       purpose="sale", quantity=7)])
        def consume(quantity, version=1, key="first", **override):
            return stock.consume_placement(first, {"quantity": quantity},
                                           **{**scope, **override}, expected_version=version,
                                           idempotency_key=key)
        with self.assertRaises(StockConflict):
            consume(4)
        with patch("services.boxtrack_application.stock_transfers.append_activity",
                   side_effect=RuntimeError("fixture rollback")):
            with self.assertRaises(RuntimeError):
                consume(1)
        self.assertEqual(reads.stock_details(first, **scope)["quantity"], 3)
        result = consume(1)
        self.assertEqual(result, {"placementId": str(first), "itemId": str(item),
                                  "quantity": 2, "version": 2})
        self.assertEqual(consume(1), result)
        with self.assertRaises(CreationConflict):
            consume(2)
        with self.assertRaises(InventoryVersionMismatch):
            consume(1, key="stale")
        with self.assertRaises(InventoryNotFound):
            consume(1, group_id=other)
        permissions.clear()
        with self.assertRaises(InventoryWriteForbidden):
            consume(1)
        permissions.add("boxtrack.inventory.update")
        self.assertEqual(consume(2, version=2, key="finish")["quantity"], 0)
        self.assertEqual(reads.stock_details(first, **scope)["lot"]["id"], str(lot))
        self.assertEqual(reads.stock_details(second, **scope)["quantity"], 7)
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 7)
        self.assertEqual(reads.stock_view(item_id=item, **scope).total_count, 1)
        self.assertEqual([event["kind"] for event in reads.item_activity(item, **scope).items],
                         ["stock_consumed", "stock_consumed"])

    def test_lot_expiry_and_reversible_purpose_allocation(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import StockLot
        group, other, account, item, pid, room, pantry = (uuid7() for _ in range(7))
        scope = {"group_id": group, "account_id": account}
        access = lambda a, g: a == account and g in (group, other)
        permissions = {"boxtrack.inventory.update"}
        perm = lambda a, g, p: p in permissions
        reads = InventoryReadService(self.engine, check_access=access)
        writes = InventoryUpdateService(self.engine, check_access=access, check_permission=perm)
        stock = StockTransferService(self.engine, check_access=access, check_permission=perm)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Jam"),
                             Location(group_id=group, id=room, name="Shelf"),
                             Location(group_id=group, id=pantry, name="Pantry")])
            session.flush()
            session.add(Placement(group_id=group, id=pid, item_id=item, location_id=room, quantity=10))
        original = reads.stock_details(pid, **scope)
        self.assertIsNone(original["lot"])
        self.assertIsNone(original["purpose"])
        lot_body = {"action": "createLot", "batchCode": "JAM-001", "producedOn": "2026-12-01", "expiresOn": "2027-06-01"}
        with self.assertRaises(ValueError):
            writes.update_stock_details(pid, {**lot_body, "expiresOn": "2026-11-01"}, **scope, expected_version=1)
        permissions.clear()
        with self.assertRaises(InventoryWriteForbidden):
            writes.update_stock_details(pid, lot_body, **scope, expected_version=1)
        permissions.add("boxtrack.inventory.update")
        with patch("services.boxtrack_application.inventory_updates.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                writes.update_stock_details(pid, lot_body, **scope, expected_version=1)
        self.assertEqual(reads.stock_details(pid, **scope), original)
        created = writes.update_stock_details(pid, lot_body, **scope, expected_version=1)
        self.assertEqual(created["quantity"], 10)
        self.assertEqual(created["lot"]["batchCode"], "JAM-001")
        sale = writes.update_stock_details(pid, {"action": "allocate", "quantity": 10, "purpose": "sale"}, **scope, expected_version=2)
        self.assertEqual(sale["placementId"], str(pid))
        body = {"action": "allocate", "quantity": 1, "purpose": "household"}
        with patch("services.boxtrack_application.inventory_updates.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                writes.update_stock_details(pid, body, **scope, expected_version=3)
        self.assertEqual(reads.stock_details(pid, **scope), sale)
        household = writes.update_stock_details(pid, body, **scope, expected_version=3)
        unit = UUID(household["placementId"])
        self.assertNotEqual(unit, pid)
        self.assertEqual(household["lot"], sale["lot"])
        self.assertEqual(household["quantity"], 1)
        self.assertEqual(reads.stock_details(pid, **scope)["quantity"], 9)
        self.assertEqual(reads.stock_details(pid, **scope)["purpose"], "sale")
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 10)
        with self.assertRaises(InventoryVersionMismatch):
            writes.update_stock_details(pid, body, **scope, expected_version=3)
        stock.transfer_placement(unit, {"quantity": 1, "locationId": str(pantry)}, **scope, expected_version=1)
        moved = reads.stock_details(unit, **scope)
        self.assertEqual(moved["lot"], sale["lot"])
        self.assertEqual(moved["purpose"], "household")
        correction = {**lot_body, "action": "editLot", "lotVersion": 1, "expiresOn": "2027-07-01"}
        corrected = writes.update_stock_details(pid, correction, **scope, expected_version=4)
        self.assertEqual(reads.stock_details(unit, **scope)["lot"], corrected["lot"])
        with self.assertRaises(InventoryVersionMismatch):
            writes.update_stock_details(unit, correction, **scope, expected_version=2)
        split = stock.transfer_placement(pid, {"quantity": 2, "locationId": str(pantry)}, **scope, expected_version=5)
        split_state = reads.stock_details(UUID(split["destination"]["id"]), **scope)
        self.assertEqual(split_state["lot"], corrected["lot"])
        self.assertEqual(split_state["purpose"], "sale")
        returned = writes.update_stock_details(unit, {"action": "allocate", "quantity": 1, "purpose": "sale"}, **scope, expected_version=2)
        self.assertEqual(returned["lot"], corrected["lot"])
        self.assertEqual(returned["purpose"], "sale")
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 10)
        with self.assertRaises(ValueError):
            writes.set_placement_asset(unit, {"serialNumber": None, "modelNumber": None}, **scope, expected_version=3)
        with self.assertRaises(InventoryNotFound):
            reads.stock_details(unit, account_id=account, group_id=other)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(StockLot).where(StockLot.group_id == group)), 1)
        if self.postgres:
            with inventory_session(self.engine, authorized_group_id=other) as session:
                self.assertEqual(session.scalar(select(func.count()).select_from(StockLot)), 0)

    def test_purchase_warranty_snapshots_freeze_terms_and_preserve_stock(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import PurchaseWarrantySnapshot
        group, other, account, item, pid, room, grouped = (uuid7() for _ in range(7))
        scope = {"group_id": group, "account_id": account}
        foreign = {"group_id": other, "account_id": account}
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        access = lambda a, g: a == account and g in (group, other)
        permission = lambda a, g, p: p in permissions
        reads = InventoryReadService(self.engine, check_access=access)
        creates = InventoryCreateService(self.engine, check_access=access, check_permission=permission)
        writes = InventoryUpdateService(self.engine, check_access=access, check_permission=permission)
        stock = StockTransferService(self.engine, check_access=access, check_permission=permission)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Fixture"),
                             Location(group_id=group, id=room, name="Shelf")])
            session.flush()
            session.add_all([Placement(group_id=group, id=pid, item_id=item, quantity=1),
                             Placement(group_id=group, id=grouped, item_id=item, quantity=2)])
        body = {"name": "Original terms", "mode": "double", "fixedDuration": None,
                "fixedUnit": None, "capDuration": 1, "capUnit": "years", "capBasis": "additional"}
        policy = creates.create_warranty_policy(body, **scope, idempotency_key="policy")
        other_policy = creates.create_warranty_policy(body, **foreign, idempotency_key="policy")
        selection = {"policyId": policy["id"], "policyVersion": 1}
        with self.assertRaises(ValueError):
            writes.set_purchase_warranty(pid, selection, **scope, expected_version=1)
        with self.assertRaises(ValueError):
            writes.set_purchase_warranty(grouped, selection, **scope, expected_version=1)
        payload = {"purchaseDate": "2024-02-29", "amount": None, "currency": None,
                   "store": None, "warrantyDuration": 2, "warrantyUnit": "years"}
        saved = writes.set_asset_purchase(pid, payload, **scope, expected_version=1)
        before = reads.purchase_warranty(pid, **scope)
        self.assertIsNone(before["policy"])
        self.assertIsNone(before["estimatedExtendedExpiry"])
        self.assertEqual(reads.asset_purchase(pid, **scope), saved)
        permissions.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            writes.set_purchase_warranty(pid, selection, **scope, expected_version=2)
        permissions.add("boxtrack.inventory.update")
        with self.assertRaises(InventoryNotFound):
            writes.set_purchase_warranty(pid, {"policyId": other_policy["id"], "policyVersion": 1}, **scope, expected_version=2)
        with self.assertRaises(InventoryVersionMismatch):
            writes.set_purchase_warranty(pid, {**selection, "policyVersion": 2}, **scope, expected_version=2)
        for invalid in ({}, {**selection, "name": "Injected"}, {**selection, "policyVersion": True}):
            with self.assertRaises(ValueError):
                writes.set_purchase_warranty(pid, invalid, **scope, expected_version=2)
        with patch("services.boxtrack_application.inventory_updates.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                writes.set_purchase_warranty(pid, selection, **scope, expected_version=2)
        self.assertEqual(reads.purchase_warranty(pid, **scope), before)
        frozen = writes.set_purchase_warranty(pid, selection, **scope, expected_version=2)
        self.assertEqual(frozen["version"], 3)
        self.assertEqual(frozen["purchase"]["id"], saved["purchase"]["id"])
        self.assertEqual(frozen["estimatedExtendedExpiry"], "2027-02-28")
        self.assertEqual(reads.purchase_warranty(pid, **scope), frozen)
        changed = {**body, "name": "New terms", "capDuration": 6, "capUnit": "months"}
        writes.update_warranty_policy(UUID(policy["id"]), changed, **scope, expected_version=1)
        historical = reads.purchase_warranty(pid, **scope)
        self.assertEqual(historical["policy"]["name"], "Original terms")
        self.assertEqual(historical["policy"]["version"], 1)
        self.assertEqual(historical["policy"]["currentVersion"], 2)
        self.assertEqual(historical["estimatedExtendedExpiry"], frozen["estimatedExtendedExpiry"])
        with self.assertRaises(InventoryVersionMismatch):
            writes.set_purchase_warranty(pid, selection, **scope, expected_version=3)
        writes.set_asset_purchase(pid, {**payload, "purchaseDate": "2025-02-28"}, **scope, expected_version=3)
        edited = reads.purchase_warranty(pid, **scope)
        self.assertEqual(edited["policy"], historical["policy"])
        self.assertEqual(edited["estimatedExtendedExpiry"], "2028-02-28")
        stock.transfer_placement(pid, {"quantity": 1, "locationId": str(room)}, **scope, expected_version=4)
        moved = reads.purchase_warranty(pid, **scope)
        self.assertEqual(moved["policy"], historical["policy"])
        self.assertEqual(moved["version"], 5)
        with self.assertRaises(InventoryVersionMismatch):
            writes.set_purchase_warranty(pid, None, **scope, expected_version=4)
        replacement = writes.set_purchase_warranty(pid, {**selection, "policyVersion": 2}, **scope, expected_version=5)
        self.assertEqual(replacement["policy"]["name"], "New terms")
        self.assertEqual(replacement["estimatedExtendedExpiry"], "2027-08-28")
        purchase_id = UUID(saved["purchase"]["id"])
        def invalid_cap():
            with inventory_session(self.engine, authorized_group_id=group) as session:
                session.get(PurchaseWarrantySnapshot, (group, purchase_id)).cap_unit = None
        self.assert_constraint_violation(invalid_cap, kind="check")
        with self.assertRaises(InventoryNotFound):
            reads.purchase_warranty(pid, **foreign)
        if self.postgres:
            with inventory_session(self.engine, authorized_group_id=other) as session:
                self.assertIsNone(session.scalar(select(PurchaseWarrantySnapshot).where(PurchaseWarrantySnapshot.purchase_id == purchase_id)))
        cleared = writes.set_purchase_warranty(pid, None, **scope, expected_version=6)
        self.assertIsNone(cleared["policy"])
        self.assertIsNone(cleared["estimatedExtendedExpiry"])
        self.assertEqual(cleared["purchase"], replacement["purchase"])
        self.assertEqual(reads.purchase_warranty(pid, **scope), cleared)
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 3)

    def test_named_warranty_policy_definitions_are_scoped_versioned_and_replayable(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import WarrantyPolicy
        group, other, account = (uuid7() for _ in range(3))
        scope = {"group_id": group, "account_id": account}
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        access = lambda a, g: g in (group, other)
        permission = lambda a, g, p: p in permissions
        reads = InventoryReadService(self.engine, check_access=access)
        creates = InventoryCreateService(self.engine, check_access=access, check_permission=permission)
        writes = InventoryUpdateService(self.engine, check_access=access, check_permission=permission)
        body = {"name": "  Example warranty  ", "mode": "double", "fixedDuration": None,
                "fixedUnit": None, "capDuration": 1, "capUnit": "years", "capBasis": "additional"}
        self.assertEqual(reads.warranty_policies(**scope).total_count, 0)
        self.assertEqual(reads.warranty_policies(account_id=account, group_id=other).total_count, 0)
        permissions.remove("boxtrack.inventory.add")
        with self.assertRaises(InventoryWriteForbidden):
            creates.create_warranty_policy(body, **scope, idempotency_key="new")
        permissions.add("boxtrack.inventory.add")
        with patch("services.boxtrack_application.inventory_creates.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                creates.create_warranty_policy(body, **scope, idempotency_key="new")
        self.assertEqual(reads.warranty_policies(**scope).total_count, 0)
        created = creates.create_warranty_policy(body, **scope, idempotency_key="new")
        pid = UUID(created["id"])
        self.assertEqual(created, {**body, "name": "Example warranty", "id": str(pid),
                                  "groupId": str(group), "version": 1})
        self.assertEqual(reads.warranty_policy(pid, **scope), created)
        self.assertEqual(reads.warranty_policies(**scope).items, (created,))
        with self.assertRaises(InventoryNotFound):
            reads.warranty_policy(pid, account_id=account, group_id=other)
        with self.assertRaises(CreationConflict):
            creates.create_warranty_policy({**body, "name": "Different"}, **scope, idempotency_key="new")
        changed = {**body, "name": "Updated", "mode": "fixed", "fixedDuration": 6,
                   "fixedUnit": "months", "capDuration": None, "capUnit": None, "capBasis": None}
        permissions.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            writes.update_warranty_policy(pid, changed, **scope, expected_version=1)
        permissions.add("boxtrack.inventory.update")
        with self.assertRaises(InventoryNotFound):
            writes.update_warranty_policy(pid, changed, account_id=account, group_id=other, expected_version=1)
        with patch("services.boxtrack_application.inventory_updates.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                writes.update_warranty_policy(pid, changed, **scope, expected_version=1)
        self.assertEqual(reads.warranty_policy(pid, **scope), created)
        updated = writes.update_warranty_policy(pid, changed, **scope, expected_version=1)
        self.assertEqual(updated, {**created, **changed, "version": 2})
        self.assertEqual(creates.create_warranty_policy(body, **scope, idempotency_key="new"), created)
        with self.assertRaises(InventoryVersionMismatch):
            writes.update_warranty_policy(pid, changed, **scope, expected_version=1)
        self.assertEqual(reads.warranty_policy(pid, **scope), updated)
        self.assertEqual(reads.warranty_policies(**scope, page=2, page_size=1).items, ())
        self.assertEqual(reads.warranty_policies(account_id=account, group_id=other).total_count, 0)
        history = reads.activity(**scope).items
        self.assertEqual(len(history), 2)
        self.assertTrue(all(event["subjectType"] == "warrantyPolicy" for event in history))
        self.assertNotIn("Example warranty", json.dumps(history))
        self.assertNotIn("Updated", json.dumps(history))
        # Check the portable database constraint independently of application validation.
        def invalid_cap():
            with inventory_session(self.engine, authorized_group_id=group) as session:
                session.get(WarrantyPolicy, (group, pid)).cap_duration = 2
        self.assert_constraint_violation(invalid_cap, kind="check")
        self.assertEqual(reads.warranty_policy(pid, **scope), updated)
        if self.postgres:
            with inventory_session(self.engine, authorized_group_id=other) as session:
                self.assertIsNone(session.scalar(select(WarrantyPolicy).where(WarrantyPolicy.id == pid)))

    def test_identify_one_conserves_grouped_stock_and_rejects_stale_or_unauthorized_writes(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import IndividualAsset
        group, other, owner, item, box, pid = (uuid7() for _ in range(6))
        scope = {"group_id": group, "account_id": owner}
        permissions = {"boxtrack.inventory.update"}
        access = lambda a, g: g in (group, other)
        permission = lambda a, g, p: p in permissions
        reads = InventoryReadService(self.engine, check_access=access)
        writes = InventoryUpdateService(self.engine, check_access=access, check_permission=permission)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Grouped fixture"),
                             Container(group_id=group, id=box, number=1)])
            session.flush()
            session.add(Placement(group_id=group, id=pid, item_id=item, container_id=box,
                                  quantity=3, notes="Group context", location_note="Shelf context"))
        payload = {"serialNumber": "  ONE-001  ", "modelNumber": None, "identifyOne": True}
        before = reads.placement_asset(pid, **scope)
        for invalid in ({**payload, "identifyOne": False}, {**payload, "identifyOne": 1},
                        {"serialNumber": "ONE-001", "modelNumber": None}):
            with self.assertRaises(ValueError):
                writes.set_placement_asset(pid, invalid, **scope, expected_version=1)
        with self.assertRaises(InventoryNotFound):
            writes.set_placement_asset(pid, payload, account_id=owner, group_id=other, expected_version=1)
        permissions.clear()
        with self.assertRaises(InventoryWriteForbidden):
            writes.set_placement_asset(pid, payload, **scope, expected_version=1)
        permissions.add("boxtrack.inventory.update")
        with patch("services.boxtrack_application.inventory_updates.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                writes.set_placement_asset(pid, payload, **scope, expected_version=1)
        self.assertEqual(reads.placement_asset(pid, **scope), before)
        self.assertEqual(reads.item_information(item, **scope)["placementCount"], 1)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(IndividualAsset).where(
                IndividualAsset.group_id == group)), 0)
        saved = writes.set_placement_asset(pid, payload, **scope, expected_version=1)
        unit_id = UUID(saved["placementId"])
        self.assertNotEqual(unit_id, pid)
        self.assertEqual((saved["quantity"], saved["version"], saved["asset"]["serialNumber"]), (1, 1, "ONE-001"))
        self.assertEqual(reads.placement_asset(unit_id, **scope), saved)
        self.assertEqual(reads.placement_asset(pid, **scope),
                         {"placementId": str(pid), "version": 2, "quantity": 2, "asset": None})
        with self.assertRaises(InventoryVersionMismatch):
            writes.set_placement_asset(pid, payload, **scope, expected_version=1)
        with self.assertRaises(ValueError):
            writes.set_placement_asset(unit_id, payload, **scope, expected_version=1)
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 3)
        self.assertEqual(reads.item_information(item, **scope)["placementCount"], 2)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            unit = session.get(Placement, (group, unit_id))
            self.assertEqual((unit.container_id, unit.location_id, unit.notes, unit.location_note),
                             (box, None, "Group context", "Shelf context"))
        # The isolated unit can now receive its own purchase facts normally.
        purchase = writes.set_asset_purchase(unit_id, {"purchaseDate": "2024-02-29",
            "amount": None, "currency": None, "store": None, "warrantyDuration": 1,
            "warrantyUnit": "years"}, **scope, expected_version=1)
        self.assertEqual(purchase["assetId"], saved["asset"]["id"])
        self.assertEqual(purchase["purchase"]["estimatedManufacturerExpiry"], "2025-02-28")
        self.assertIsNone(reads.asset_purchase(pid, **scope)["purchase"])

    def test_individual_asset_identity_moves_and_guards_undo(self):
        from uuid6 import uuid7
        from services.boxtrack_application.packing_history import list_additions
        from services.boxtrack_persistence.models import IndividualAsset, PackingContinuation
        group, other, owner, item, box, room, token = (uuid7() for _ in range(7))
        scope = {"group_id": group, "account_id": owner}
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        access = lambda a, g: g in (group, other, A)
        permission = lambda a, g, p: p in permissions
        reads = InventoryReadService(self.engine, check_access=access)
        writes = InventoryUpdateService(self.engine, check_access=access, check_permission=permission)
        stock = StockTransferService(self.engine, check_access=access, check_permission=permission)
        self.assertIsNone(reads.placement_asset(identifier(13), account_id=owner, group_id=A)["asset"])
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Asset fixture"),
                             Container(group_id=group, id=box, number=1),
                             Location(group_id=group, id=room, name="Shelf")])
            session.flush()
            session.add(PackingContinuation(group_id=group, account_id=owner, session_id=token, container_id=box))
        def pack(quantity, key):
            return stock.create_packed_placement(box, {"itemId": str(item), "quantity": quantity,
                "packingSessionId": str(token)}, **scope, idempotency_key=key)
        multi = pack(10, "multi")
        one = pack(1, "one")
        pid = UUID(one["id"])
        with inventory_session(self.engine, authorized_group_id=group) as session:
            addition = list_additions(session, **scope, session_id=token, page=1, page_size=20).items[0]
        payload = {"serialNumber": "  S-01  ", "modelNumber": None}
        with self.assertRaises(ValueError):
            writes.set_placement_asset(UUID(multi["id"]), payload, **scope, expected_version=1)
        with self.assertRaises(InventoryNotFound):
            reads.placement_asset(pid, account_id=owner, group_id=other)
        permissions.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            writes.set_placement_asset(pid, payload, **scope, expected_version=1)
        permissions.add("boxtrack.inventory.update")
        with patch("services.boxtrack_application.inventory_updates.append_activity", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                writes.set_placement_asset(pid, payload, **scope, expected_version=1)
        self.assertIsNone(reads.placement_asset(pid, **scope)["asset"])
        saved = writes.set_placement_asset(pid, payload, **scope, expected_version=1)
        aid = UUID(saved["asset"]["id"])
        self.assertEqual((saved["version"], saved["quantity"], saved["asset"]["serialNumber"]), (2, 1, "S-01"))
        self.assertEqual(pack(1, "one"), one)  # historical receipt unchanged
        with self.assertRaises(InventoryVersionMismatch):
            writes.set_placement_asset(pid, payload, **scope, expected_version=1)
        with self.assertRaises(StockConflict):
            stock.undo_packing_addition(UUID(addition["id"]), {"packingSessionId": str(token)},
                                        **scope, idempotency_key="reject-associated")
        moved = stock.transfer_placement(pid, {"quantity": 1, "locationId": str(room)},
                                         **scope, expected_version=2)
        self.assertEqual(moved["destination"]["id"], str(pid))
        edited = writes.set_placement_asset(pid, {"serialNumber": None, "modelNumber": "Model"},
                                            **scope, expected_version=3)
        self.assertEqual(edited["asset"], {"id": str(aid), "serialNumber": None, "modelNumber": "Model"})
        self.assertEqual(reads.placement_asset(pid, **scope), edited)
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 11)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(IndividualAsset).where(
                IndividualAsset.group_id == group)), 1)
            self.assertEqual(session.get(Placement, (group, pid)).location_id, room)
        # Check the actual database diagnostics, including PyMySQL's
        # OperationalError wrapper for MariaDB CHECK violations.
        def invalid_quantity():
            with inventory_session(self.engine, authorized_group_id=group) as session:
                session.get(Placement, (group, pid)).quantity = 2

        def duplicate_association():
            with inventory_session(self.engine, authorized_group_id=group) as session:
                session.add(Placement(group_id=group, id=uuid7(), item_id=item, quantity=1, asset_id=aid))

        self.assert_constraint_violation(invalid_quantity, kind="check")
        self.assert_constraint_violation(duplicate_association, kind="unique")
        self.assertEqual(reads.placement_asset(pid, **scope), edited)
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 11)

        # An earlier packing receipt cannot remove a group after one unit
        # has been explicitly identified, even though the total is unchanged.
        with inventory_session(self.engine, authorized_group_id=group) as session:
            multi_addition = next(row for row in list_additions(session, **scope, session_id=token,
                page=1, page_size=20).items if row["quantity"] == 10)
        split = writes.set_placement_asset(UUID(multi["id"]), {**payload, "identifyOne": True},
                                            **scope, expected_version=1)
        self.assertEqual(split["quantity"], 1)
        self.assertEqual(pack(10, "multi"), multi)
        with self.assertRaises(StockConflict):
            stock.undo_packing_addition(UUID(multi_addition["id"]), {"packingSessionId": str(token)},
                                        **scope, idempotency_key="reject-split-group")
        self.assertEqual(reads.placement_asset(UUID(multi["id"]), **scope)["quantity"], 9)
        self.assertEqual(reads.item_information(item, **scope)["recordedQuantity"], 11)

        # Independently verify the asset table itself is invisible across
        # household boundaries on PostgreSQL, even without an ORM filter.
        if self.postgres:
            with inventory_session(self.engine, authorized_group_id=other) as session:
                self.assertIsNone(session.scalar(select(IndividualAsset).where(IndividualAsset.id == aid)))
            with self.engine.connect() as conn:
                self.assertIsNone(conn.execute(select(IndividualAsset.id).where(IndividualAsset.id == aid)).scalar_one_or_none())

    def test_catalogue_text_upgrade_scope_versions_and_receipts(self):
        from uuid6 import uuid7
        group, other, account = (uuid7() for _ in range(3))
        allowed = {group, other, A}
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        access = lambda a, g: g in allowed
        permission = lambda a, g, p: p in permissions
        creates = InventoryCreateService(self.engine, check_access=access, check_permission=permission)
        writes = InventoryUpdateService(self.engine, check_access=access, check_permission=permission)
        reads = InventoryReadService(self.engine, check_access=access)
        scope = {"group_id": group, "account_id": account}
        # Rows seeded at 0001 before all upgrades keep their values and
        # gain null text, not inferred descriptions or placement notes.
        legacy = reads.item_information(identifier(12), account_id=account, group_id=A)
        self.assertEqual((legacy["item"]["name"], legacy["description"], legacy["notes"]), ("Item", None, None))
        body = {"name": "Fixture", "upc": "000123"}
        created = creates.create_catalogue_item(body, **scope, idempotency_key="text-create")
        item_id = UUID(created["id"])
        with inventory_session(self.engine, authorized_group_id=other) as session:
            session.add(CatalogueItem(group_id=other, id=item_id, name="Other", notes="Other notes"))
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add(Placement(group_id=group, id=uuid7(), item_id=item_id, quantity=3, notes="Placement notes"))
        saved = writes.update_item_text(item_id, {"description": "  Fixture description  ", "notes": "Line one\nLine two"},
                                        **scope, expected_version=1)
        self.assertEqual(saved, {"description": "Fixture description", "notes": "Line one\nLine two", "version": 2})
        self.assertEqual(creates.create_catalogue_item(body, **scope, idempotency_key="text-create"), created)
        self.assertNotIn("notes", created)
        with self.assertRaises(InventoryVersionMismatch):
            writes.update_catalogue_item(item_id, {"name": "Stale"}, **scope, expected_version=1)
        with self.assertRaises(InventoryVersionMismatch):
            writes.update_item_text(item_id, {"notes": None}, **scope, expected_version=1)
        for payload in ({}, {"quantity": 9}, {"notes": " "}, {"description": "x" * 501}, {"notes": 42}):
            with self.assertRaises(ValueError):
                writes.update_item_text(item_id, payload, **scope, expected_version=2)
        permissions.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            writes.update_item_text(item_id, {"notes": None}, **scope, expected_version=2)
        permissions.add("boxtrack.inventory.update")
        with patch("services.boxtrack_application.inventory_updates.append_activity", side_effect=RuntimeError("test rollback")):
            with self.assertRaises(RuntimeError):
                writes.update_item_text(item_id, {"notes": None}, **scope, expected_version=2)
        info = reads.item_information(item_id, **scope)
        self.assertEqual((info["item"]["version"], info["notes"], info["recordedQuantity"]), (2, "Line one\nLine two", 3))
        self.assertEqual(reads.item_placements(item_id, **scope).items[0]["placement"]["notes"], "Placement notes")
        self.assertEqual(reads.item_information(item_id, account_id=account, group_id=other)["notes"], "Other notes")
        cleared = writes.update_item_text(item_id, {"notes": None}, **scope, expected_version=2)
        self.assertEqual(cleared, {"description": "Fixture description", "notes": None, "version": 3})
        history = reads.activity(**scope)
        self.assertEqual(history.total_count, 3)
        self.assertNotIn("Fixture description", json.dumps(history.items))
        self.assertNotIn("Line one", json.dumps(history.items))
        allowed.remove(group)
        with self.assertRaises(InventoryNotFound):
            reads.item_information(item_id, **scope)
        with self.assertRaises(InventoryNotFound):
            writes.update_item_text(item_id, {"notes": None}, **scope, expected_version=3)

    def test_mixed_unit_recipe_and_atomic_production(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_application.production_recipes import ProductionRecipeService
        from services.boxtrack_application.production_events import ProductionEventService
        from services.boxtrack_application.measured_stock_reads import CanonicalStockReadService
        from services.boxtrack_persistence.database import QuantityContractRequired
        from services.boxtrack_persistence.models import (
            QuantityContractGate, QuantityHouseholdMode, RecipeComponent,
            ProductionEvent, ProductionInput, StockLot,
        )
        group, other, account, room, flour, water, jars, dough, source_f, source_w, source_j = (
            uuid7() for _ in range(11))
        scope = {"group_id": group, "account_id": account}
        access = lambda a, g: a == account and g in (group, other)
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        permission = lambda a, g, p: access(a, g) and p in permissions
        config = dict(check_access=access, check_permission=permission, canonical_quantities=True)
        recipes = ProductionRecipeService(self.engine, **config)
        events = ProductionEventService(self.engine, **config)
        reads = CanonicalStockReadService(self.engine, check_access=access)
        legacy = ProductionEventService(self.engine, check_access=access, check_permission=permission)
        q = lambda n, unit: {"amount": n, "unit": unit}
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(QuantityHouseholdMode(group_id=group, minimum_contract=2))
        with inventory_session(self.engine, authorized_group_id=group, quantity_contract=2) as session:
            session.add_all([Location(group_id=group, id=room, name="Synthetic pantry"),
                CatalogueItem(group_id=group, id=flour, name="Flour", quantity_unit="g", measured_contract=2),
                CatalogueItem(group_id=group, id=water, name="Water", quantity_unit="mL", measured_contract=2),
                CatalogueItem(group_id=group, id=jars, name="Jars"),
                CatalogueItem(group_id=group, id=dough, name="Dough", quantity_unit="g", measured_contract=2)])
            session.flush()
            session.add_all([
                Placement(group_id=group, id=source_f, item_id=flour, location_id=room,
                          quantity=Decimal("1000.000000"), quantity_unit="g"),
                Placement(group_id=group, id=source_w, item_id=water, location_id=room,
                          quantity=Decimal("500.000001"), quantity_unit="mL"),
                Placement(group_id=group, id=source_j, item_id=jars, location_id=room, quantity=6)])
        plan = {"name": "Dough fixture", "inputs": [
            {"itemId": str(flour), "quantity": q("250.125000", "g")},
            {"itemId": str(water), "quantity": q("100.000001", "mL")},
            {"itemId": str(jars), "quantity": q("2", "count")}],
            "outputs": [{"itemId": str(dough), "quantity": q("340.125001", "g")}]}
        with self.assertRaises(StockConflict):
            recipes.create({**plan, "outputs": [{"itemId": str(dough), "quantity": q("1", "count")}]},
                           **scope, idempotency_key="bad-plan")
        recipe = recipes.create(plan, **scope, idempotency_key="plan")
        self.assertEqual(recipes.create(plan, **scope, idempotency_key="plan"), recipe)
        rid = UUID(recipe["id"])
        revised = recipes.revise(rid, {**plan, "name": "Revised dough"}, **scope,
                                 expected_version=1, idempotency_key="revision")
        self.assertEqual(revised["version"], 2)
        self.assertEqual(recipes.get(rid, **scope, version=1), recipe)
        self.assertEqual(reads.item_information(flour, **scope)["recordedQuantity"], q("1000.000000", "g"))
        body = {"recipe": {"id": str(rid), "version": 1}, "inputs": [
            {"placementId": str(source_f), "version": 1, "quantity": q("250.125000", "g")},
            {"placementId": str(source_w), "version": 1, "quantity": q("100.000001", "mL")},
            {"placementId": str(source_j), "version": 1, "quantity": q("2", "count")}],
            "outputs": [{"itemId": str(dough), "quantity": q("340.125001", "g"),
                "containerId": None, "locationId": str(room), "purpose": "household",
                "batchCode": "DOUGH", "producedOn": "2026-12-09", "expiresOn": None}]}
        with self.assertRaises(QuantityContractRequired):
            legacy.list(**scope)
        with self.assertRaises(StockConflict):
            events.complete({**body, "outputs": [{**body["outputs"][0], "quantity": q("1", "count")}]},
                            **scope, idempotency_key="make")
        with patch("services.boxtrack_application.production_events.append_activity",
                   side_effect=[None, None, None, RuntimeError("output rollback")]):
            with self.assertRaises(RuntimeError):
                events.complete(body, **scope, idempotency_key="make")
        self.assertEqual(reads.item_information(flour, **scope)["recordedQuantity"], q("1000.000000", "g"))
        self.assertEqual(reads.item_information(water, **scope)["recordedQuantity"], q("500.000001", "mL"))
        self.assertEqual(reads.item_information(jars, **scope)["recordedQuantity"], q("6", "count"))
        self.assertEqual(reads.item_information(dough, **scope)["recordedQuantity"], q("0.000000", "g"))
        self.assertEqual(events.list(**scope).total_count, 0)
        first = events.complete(body, **scope, idempotency_key="make")
        self.assertEqual(events.get(UUID(first["id"]), **scope), first)
        self.assertEqual(events.complete({**body, "inputs": list(reversed(body["inputs"]))},
                         **scope, idempotency_key="make"), first)
        consumed = {line["itemId"]: line for line in first["inputs"]}
        self.assertEqual(consumed[str(flour)]["remainingQuantity"], q("749.875000", "g"))
        self.assertEqual(consumed[str(water)]["remainingQuantity"], q("400.000000", "mL"))
        self.assertEqual(consumed[str(jars)]["remainingQuantity"], q("4", "count"))
        self.assertEqual(reads.item_information(dough, **scope)["recordedQuantity"], q("340.125001", "g"))
        output = first["outputs"][0]
        lot = UUID(output["lotId"])
        self.assertEqual(events.for_output_lot(lot, **scope), first)
        with self.assertRaises(InventoryVersionMismatch):
            events.complete(body, **scope, idempotency_key="stale")
        with self.assertRaises(CreationConflict):
            events.complete({**body, "outputs": [{**body["outputs"][0], "quantity": q("1.000000", "g")}]},
                            **scope, idempotency_key="make")
        permissions.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            events.complete(body, **scope, idempotency_key="make")
        permissions.add("boxtrack.inventory.update")
        with self.assertRaises(InventoryNotFound):
            events.for_output_lot(lot, account_id=account, group_id=other)
        next_body = {"recipe": None, "inputs": [{"placementId": output["placementId"], "version": 1,
                       "quantity": q("40.125001", "g")}], "outputs": [
                       {**body["outputs"][0], "itemId": str(jars), "quantity": q("1", "count")}]}
        next_event = events.complete(next_body, **scope, idempotency_key="next")
        self.assertEqual(next_event["inputs"][0]["lotId"], str(lot))
        self.assertEqual(next_event["inputs"][0]["remainingQuantity"], q("300.000000", "g"))
        self.assertEqual(events.for_output_lot(lot, **scope), first)
        self.assertEqual(reads.item_information(dough, **scope)["recordedQuantity"], q("300.000000", "g"))
        self.assertEqual(reads.item_information(jars, **scope)["recordedQuantity"], q("5", "count"))
        with inventory_session(self.engine, authorized_group_id=group, quantity_contract=2) as session:
            snapshots = session.scalars(select(ProductionInput).where(
                ProductionInput.group_id == group, ProductionInput.event_id == UUID(first["id"]))).all()
            self.assertEqual({row.quantity_unit for row in snapshots}, {"count", "g", "mL"})
            self.assertIs(type(next(row.quantity for row in snapshots if row.quantity_unit == "g")), Decimal)
            component = session.get(RecipeComponent, (group, rid, 1, "input", flour))
            self.assertEqual(component.quantity, Decimal("250.125000"))
            self.assertEqual(component.quantity_unit, "g")
            self.assertEqual(session.scalar(select(func.count()).select_from(ProductionEvent).where(
                ProductionEvent.group_id == group)), 2)
            self.assertEqual(session.scalar(select(func.count()).select_from(StockLot).where(
                StockLot.group_id == group)), 2)

    def test_production_completion_is_atomic_and_retains_lot_lineage(self):
        from uuid6 import uuid7
        from services.boxtrack_application.production_events import ProductionEventService
        from services.boxtrack_application.production_recipes import ProductionRecipeService
        from services.boxtrack_persistence.models import StockLot, ProductionEvent, ProductionInput, ProductionOutput
        group, other, owner, ingredient, jam, meal, source, room, foreign_room = (uuid7() for _ in range(9))
        scope = {"account_id": owner, "group_id": group}
        access = lambda a, g: a == owner and g in (group, other)
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        perm = lambda a, g, p: p in permissions
        production = ProductionEventService(self.engine, check_access=access, check_permission=perm)
        recipes = ProductionRecipeService(self.engine, check_access=access, check_permission=perm)
        reads = InventoryReadService(self.engine, check_access=access)
        writes = InventoryUpdateService(self.engine, check_access=access, check_permission=perm)
        stock = StockTransferService(self.engine, check_access=access, check_permission=perm)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=ingredient, name="Ingredient"),
                             CatalogueItem(group_id=group, id=jam, name="Jam"),
                             CatalogueItem(group_id=group, id=meal, name="Meal"),
                             Location(group_id=group, id=room, name="Pantry")])
            session.flush()
            session.add(Placement(group_id=group, id=source, item_id=ingredient, quantity=5, location_id=room))
        with inventory_session(self.engine, authorized_group_id=other) as session:
            session.add(Location(group_id=other, id=foreign_room, name="Foreign"))
        plan = {"name": "Jam", "inputs": [{"itemId": str(ingredient), "quantity": 3}],
                "outputs": [{"itemId": str(jam), "quantity": 10}]}
        recipe = recipes.create(plan, **scope, idempotency_key="plan")
        reference = {"id": recipe["id"], "version": 1}
        recipes.revise(UUID(recipe["id"]), {**plan, "name": "Revised"},
                       **scope, expected_version=1, idempotency_key="revise")
        output = {"itemId": str(jam), "quantity": 10, "containerId": None,
                  "locationId": str(room), "purpose": "sale", "batchCode": "JAM-1",
                  "producedOn": "2026-12-09", "expiresOn": "2027-01-01"}
        body = {"recipe": reference, "inputs": [{"placementId": str(source), "version": 1, "quantity": 3}],
                "outputs": [output]}
        def complete(payload=body, key="make"):
            return production.complete(payload, **scope, idempotency_key=key)
        with self.assertRaises(InventoryNotFound):
            complete({**body, "outputs": [{**output, "locationId": str(foreign_room)}]})
        with self.assertRaises(InventoryNotFound):
            complete({**body, "recipe": {**reference, "version": 99}})
        with self.assertRaises(StockConflict):
            complete({**body, "inputs": [{**body["inputs"][0], "quantity": 6}]})
        original = reads.stock_details(source, **scope)
        with patch("services.boxtrack_application.production_events.append_activity",
                   side_effect=[None, RuntimeError("output activity failed")]):
            with self.assertRaises(RuntimeError):
                complete()
        self.assertEqual(reads.stock_details(source, **scope), original)
        self.assertEqual(reads.item_information(jam, **scope)["recordedQuantity"], 0)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(ProductionEvent).where(
                ProductionEvent.group_id == group)), 0)
            self.assertEqual(session.scalar(select(func.count()).select_from(StockLot).where(
                StockLot.group_id == group)), 0)
        first = complete()
        self.assertEqual(first["recipe"], reference)
        self.assertEqual(first["inputs"][0]["remainingQuantity"], 2)
        self.assertEqual(first["outputs"][0]["quantity"], 10)
        self.assertEqual(complete(), first)
        with self.assertRaises(CreationConflict):
            complete({**body, "outputs": [{**output, "quantity": 11}]})
        with self.assertRaises(InventoryVersionMismatch):
            complete(key="different")
        permissions.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            complete()
        permissions.add("boxtrack.inventory.update")
        lot = UUID(first["outputs"][0]["lotId"])
        pid = UUID(first["outputs"][0]["placementId"])
        event = UUID(first["id"])
        self.assertEqual(production.get(event, **scope), first)
        self.assertEqual(production.for_output_lot(lot, **scope), first)
        self.assertEqual(reads.item_information(ingredient, **scope)["recordedQuantity"], 2)
        self.assertEqual(reads.item_information(jam, **scope)["recordedQuantity"], 10)
        with self.assertRaises(InventoryNotFound):
            production.get(event, account_id=owner, group_id=other)
        with self.assertRaises(InventoryNotFound):
            production.for_output_lot(lot, account_id=owner, group_id=other)
        household = writes.update_stock_details(pid, {"action": "allocate", "quantity": 1, "purpose": "household"},
                                                **scope, expected_version=1)
        self.assertEqual(household["lot"]["id"], str(lot))
        self.assertEqual(reads.stock_details(pid, **scope)["quantity"], 9)
        self.assertEqual(reads.item_information(jam, **scope)["recordedQuantity"], 10)
        unit = UUID(household["placementId"])
        second = complete({"recipe": None, "inputs": [{"placementId": str(unit), "version": 1, "quantity": 1}],
            "outputs": [{**output, "itemId": str(meal), "quantity": 2, "purpose": "household",
                         "batchCode": None, "expiresOn": None}]}, key="leftovers")
        self.assertEqual(second["inputs"][0]["lotId"], str(lot))
        self.assertEqual(second["inputs"][0]["remainingQuantity"], 0)
        self.assertEqual(reads.item_information(jam, **scope)["recordedQuantity"], 9)
        self.assertEqual(reads.item_information(meal, **scope)["recordedQuantity"], 2)
        self.assertEqual(production.for_output_lot(UUID(second["outputs"][0]["lotId"]), **scope), second)
        self.assertEqual(production.for_output_lot(lot, **scope), first)
        self.assertEqual(recipes.get(UUID(recipe["id"]), **scope, version=1)["name"], "Jam")
        self.assertEqual(complete(), first)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(ProductionEvent).where(
                ProductionEvent.group_id == group)), 2)
            self.assertEqual(session.scalar(select(func.count()).select_from(ProductionInput).where(
                ProductionInput.group_id == group)), 2)
            self.assertEqual(session.scalar(select(func.count()).select_from(ProductionOutput).where(
                ProductionOutput.group_id == group)), 2)
        # A different receipt cannot consume the same reviewed source twice.
        current = reads.stock_details(source, **scope)
        competing = {**body, "inputs": [{"placementId": str(source), "version": current["version"], "quantity": 1}]}
        barrier = Barrier(2)
        def attempt(key):
            barrier.wait(timeout=10)
            try:
                return complete(competing, key=key)
            except InventoryVersionMismatch:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(attempt, ["race-a", "race-b"]))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(reads.item_information(ingredient, **scope)["recordedQuantity"], 1)
        self.assertEqual(reads.item_information(jam, **scope)["recordedQuantity"], 19)

    def test_production_recipe_revisions_are_immutable_and_do_not_change_stock(self):
        from uuid6 import uuid7
        from services.boxtrack_application.production_recipes import ProductionRecipeService
        from services.boxtrack_persistence.models import ProductionRecipe, RecipeRevision, RecipeComponent
        group, other, owner, ingredient, product, foreign, placement = (uuid7() for _ in range(7))
        own = {"account_id": owner, "group_id": group}
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        access = lambda a, g: a == owner and g in (group, other)
        service = ProductionRecipeService(self.engine, check_access=access,
                                          check_permission=lambda a, g, p: p in permissions)
        reads = InventoryReadService(self.engine, check_access=access)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=ingredient, name="Ingredient"),
                             CatalogueItem(group_id=group, id=product, name="Jam")])
            session.flush()
            session.add(Placement(group_id=group, id=placement, item_id=ingredient, quantity=5))
        with inventory_session(self.engine, authorized_group_id=other) as session:
            session.add(CatalogueItem(group_id=other, id=foreign, name="Foreign"))
        body = {"name": "Jam", "inputs": [{"itemId": str(ingredient), "quantity": 3}],
                "outputs": [{"itemId": str(product), "quantity": 10}]}
        def create(payload, key="recipe"):
            return service.create(payload, **own, idempotency_key=key)
        with self.assertRaises(InventoryNotFound):
            create({**body, "inputs": [{"itemId": str(foreign), "quantity": 1}]})
        with patch("services.boxtrack_application.production_recipes.append_activity",
                   side_effect=RuntimeError("fixture rollback")):
            with self.assertRaises(RuntimeError):
                create(body)
        first = create(body)
        self.assertEqual(first, {**body, "id": first["id"], "version": 1})
        self.assertEqual(create(body), first)
        with self.assertRaises(CreationConflict):
            create({**body, "name": "Changed"})
        recipe = UUID(first["id"])
        changed = {**body, "name": "Jam revised", "outputs": [{"itemId": str(product), "quantity": 12}]}
        def revise(payload, key="revision", version=1):
            return service.revise(recipe, payload, **own, expected_version=version, idempotency_key=key)
        second = revise(changed)
        self.assertEqual(second, {**changed, "id": first["id"], "version": 2})
        self.assertEqual(revise(changed), second)
        with self.assertRaises(InventoryVersionMismatch):
            revise(body, key="stale")
        self.assertEqual(service.get(recipe, **own, version=1), first)
        self.assertEqual(service.get(recipe, **own), second)
        with self.assertRaises(InventoryNotFound):
            service.get(recipe, account_id=owner, group_id=other)
        permissions.clear()
        with self.assertRaises(InventoryWriteForbidden):
            revise(changed)
        self.assertEqual(reads.item_information(ingredient, **own)["recordedQuantity"], 5)
        self.assertEqual(reads.item_information(product, **own)["recordedQuantity"], 0)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.get(Placement, (group, placement)).version, 1)
            self.assertEqual(session.scalar(select(func.count()).select_from(ProductionRecipe).where(
                ProductionRecipe.group_id == group)), 1)
            self.assertEqual(session.scalar(select(func.count()).select_from(RecipeRevision).where(
                RecipeRevision.group_id == group)), 2)
            self.assertEqual(session.scalar(select(func.count()).select_from(RecipeComponent).where(
                RecipeComponent.group_id == group)), 4)
        # A direct relation cannot connect catalogue identities across groups.
        with self.assertRaises(IntegrityError):
            with inventory_session(self.engine, authorized_group_id=group) as session:
                session.add(RecipeComponent(group_id=group, recipe_id=recipe, recipe_version=1,
                    direction="input", item_id=foreign, quantity=1))
                session.flush()

    def test_find_artwork_cold_scope_and_revocation(self):
        import base64
        from io import BytesIO
        from PIL import Image
        from uuid6 import uuid7
        from services.boxtrack_application.shared_media import SharedMediaService
        from services.boxtrack_persistence.models import RecentView, PackingContinuation
        group, other, owner, peer, item, room, box = (uuid7() for _ in range(7))
        own = {"account_id": owner, "group_id": group}
        member = {"account_id": peer, "group_id": group}
        service = SharedMediaService(self.engine, check_access=lambda a, g: g == group and a in (owner, peer),
                                     check_permission=lambda a, g, p: True)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Fixture"),
                             Location(group_id=group, id=room, name="Room", gallery_image_id="garage")])
            session.flush()
            session.add(Container(group_id=group, id=box, number=1, location_id=room))
            session.flush()
            session.add(Placement(group_id=group, id=uuid7(), item_id=item, container_id=box, quantity=1))
            session.add(PackingContinuation(group_id=group, account_id=owner, session_id=uuid7(), container_id=box))
            for account in (owner, peer):
                session.add(RecentView(group_id=group, account_id=account, kind="catalogue", resource_id=item, viewed_at_ms=1))
            session.add(RecentView(group_id=group, account_id=owner, kind="location", resource_id=room, viewed_at_ms=1))
        def by_kind(scope):
            return {row["kind"]: row for row in service.find_artwork(**scope)}
        self.assertEqual(by_kind(own)["item"]["roomGalleryKey"], "garage")
        self.assertEqual(by_kind(own)["box"]["roomGalleryKey"], "garage")
        self.assertEqual(by_kind(own)["location"]["roomGalleryKey"], "garage")
        self.assertEqual(set(by_kind(member)), {"item"})
        stream = BytesIO()
        Image.new("RGB", (32, 32), "red").save(stream, format="PNG")
        photo = service.change("item", item, {"action": "upload", "title": "Private fixture",
            "image": base64.b64encode(stream.getvalue()).decode("ascii"), "visibility": "private"},
            **own, expected_version=1)
        self.assertIsNotNone(by_kind(own)["item"]["thumbnail"])
        self.assertIsNone(by_kind(member)["item"]["thumbnail"])
        service.change("item", item, {"action": "detach", "mediaId": photo["mediaId"]},
                       **own, expected_version=1)
        self.assertIsNone(by_kind(own)["item"]["thumbnail"])
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add(Placement(group_id=group, id=uuid7(), item_id=item, quantity=1))
        self.assertIsNone(by_kind(own)["item"]["roomGalleryKey"])
        with self.assertRaises(InventoryNotFound):
            service.find_artwork(account_id=owner, group_id=other)

    def test_media_visibility_global_identity_and_private_audience(self):
        import base64
        from io import BytesIO
        from PIL import Image
        from services.boxtrack_application.shared_media import SharedMediaService, GLOBAL
        from services.boxtrack_persistence.models import MediaAsset, MediaLink
        group, other_group = identifier(960), identifier(961)
        owner, member, outsider = identifier(962), identifier(963), identifier(964)
        item_id, room_id = identifier(965), identifier(966)
        for household in (group, other_group):
            with inventory_session(self.engine, authorized_group_id=household) as session:
                session.add(CatalogueItem(group_id=household, id=item_id, name="Personal item"))
                session.add(Location(group_id=household, id=room_id, name="Garage"))
        allowed = {(owner, group), (member, group), (outsider, other_group)}
        service = SharedMediaService(self.engine, check_access=lambda a, g: (a, g) in allowed,
                                     check_permission=lambda a, g, p: (a, g) in allowed)
        own = {"account_id": owner, "group_id": group}
        peer = {"account_id": member, "group_id": group}
        other = {"account_id": outsider, "group_id": other_group}
        def list_entries(scope, query=None):
            return service.list(**scope, page=1, page_size=200, query=query)
        def gallery(scope):
            return service.gallery("item", item_id, **scope, page=1, page_size=200)
        systems = [row for row in list_entries(own, "Garage").items if row["visibility"] == "system"]
        self.assertEqual(len(systems), 16)
        self.assertEqual(systems[0]["systemKey"], "garage")
        self.assertEqual({row["id"] for row in systems},
                         {row["id"] for row in list_entries(other).items})
        self.assertEqual(list_entries(own, "Bedroom").items[0]["category"], "location")
        self.assertIn("bedroom", list_entries(own, "Bedroom").items[0]["systemKey"])
        garage_id = systems[0]["id"]
        self.assertEqual(service.image(UUID(garage_id), **own)["systemKey"], "garage")
        for scope in (own, other):
            service.change("location", room_id, {"action": "select", "mediaId": garage_id},
                           **scope, expected_version=1)
        stream = BytesIO()
        Image.new("RGB", (32, 32), "red").save(stream, format="PNG")
        data = base64.b64encode(stream.getvalue()).decode("ascii")
        public = service.change("item", item_id,
            {"action": "upload", "title": "Shared photo", "image": data},
            **own, expected_version=1)
        secret = service.change("item", item_id,
            {"action": "upload", "title": "Private photo", "image": data, "visibility": "private"},
            **own, expected_version=2)
        self.assertEqual(secret["version"], 2)
        self.assertEqual(gallery(own)[1].total_count, 2)
        self.assertEqual(gallery(peer)[1].total_count, 1)
        self.assertEqual(gallery(peer)[1].items[0]["id"], public["mediaId"])
        self.assertEqual(list_entries(own).total_count, 18)
        self.assertEqual(list_entries(peer).total_count, 17)
        self.assertEqual(list_entries(other).total_count, 16)
        self.assertEqual(service.image(UUID(secret["mediaId"]), **own)["id"], secret["mediaId"])
        for scope in (peer, other):
            with self.assertRaises(InventoryNotFound):
                service.image(UUID(secret["mediaId"]), **scope)
        with self.assertRaises(InventoryNotFound):
            service.change("item", item_id, {"action": "attach", "mediaId": secret["mediaId"]},
                           **peer, expected_version=2)
        with self.assertRaises(ValueError):
            service.change("location", room_id, {"action": "select", "mediaId": secret["mediaId"]},
                           **own, expected_version=2)
        replaced = service.change("item", item_id,
            {"action": "replace", "title": "Private replacement", "image": data,
             "mediaId": secret["mediaId"]}, **own, expected_version=2)
        self.assertEqual(replaced["version"], 2)
        self.assertEqual(gallery(peer)[1].total_count, 1)
        with self.assertRaises(InventoryNotFound):
            service.image(UUID(replaced["mediaId"]), **peer)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.get(CatalogueItem, (group, item_id)).version, 2)
            self.assertEqual(session.scalar(select(func.count()).select_from(InventoryActivity).where(
                InventoryActivity.group_id == group, InventoryActivity.subject_id == item_id)), 1)
            system_link = session.scalar(select(MediaLink).where(MediaLink.group_id == group,
                                                               MediaLink.location_id == room_id))
            self.assertEqual(system_link.asset_group_id, GLOBAL)
            self.assertEqual(system_link.media_id, UUID(garage_id))
            self.assertEqual(session.scalar(select(func.count()).select_from(MediaAsset).where(
                MediaAsset.group_id == GLOBAL)), 16)
            if self.postgres:
                self.assertIsNone(session.get(MediaAsset, (group, UUID(secret["mediaId"]))))
        # Direct database association must not be able to broaden a private audience.
        from uuid6 import uuid7
        with self.assertRaises(IntegrityError):
            with inventory_session(self.engine, authorized_group_id=group) as session:
                session.add(MediaLink(group_id=group, id=uuid7(), media_id=UUID(secret["mediaId"]),
                    asset_group_id=group, audience_id=GLOBAL, location_id=room_id, position=2))
                session.flush()

    def test_shared_media_migration_preserves_original_bytes_and_household_associations(self):
        from services.boxtrack_persistence.models import MediaAsset, MediaLink, ItemPhoto
        for group in (identifier(950), identifier(951)):
            with inventory_session(self.engine, authorized_group_id=group) as session:
                assets = {row.category: row for row in session.scalars(select(MediaAsset).where(MediaAsset.group_id == group))}
                self.assertEqual(set(assets), {"item", "location"})
                old_item = session.get(ItemPhoto, (group, identifier(953), 4))
                old_location = session.get(Location, (group, identifier(952)))
                self.assertEqual(assets["item"].image, old_item.image)
                self.assertEqual(assets["location"].image, old_location.custom_image)
                self.assertTrue(assets["item"].thumbnail)
                links = {row.media_id: row for row in session.scalars(select(MediaLink).where(MediaLink.group_id == group))}
                self.assertEqual(links[assets["item"].id].item_id, identifier(953))
                self.assertEqual(links[assets["item"].id].position, 4)
                self.assertEqual(links[assets["location"].id].location_id, identifier(952))
                self.assertEqual(links[assets["location"].id].position, 1)
                from services.boxtrack_application.shared_media import GLOBAL
                garage = session.scalar(select(MediaAsset).where(MediaAsset.group_id == GLOBAL,
                                                                MediaAsset.system_key == "garage"))
                self.assertEqual(links[garage.id].location_id, identifier(954))
                self.assertEqual(links[garage.id].asset_group_id, GLOBAL)

    def test_read_operations_scope_each_household_and_reject_unscoped_session(self):
        with Session(self.engine) as raw:
            with self.assertRaises(ValueError):
                InventoryReader(raw)
        for group, offset, other in ((A, 10, 20), (B, 20, 10)):
            with inventory_session(self.engine, authorized_group_id=group) as session:
                reader = InventoryReader(session)
                self.assertEqual([r.id for r in reader.locations().items], [identifier(offset)])
                self.assertEqual([r.id for r in reader.containers().items], [identifier(offset+1)])
                self.assertEqual([r.id for r in reader.catalogue_items().items], [identifier(offset+2)])
                self.assertEqual([r.id for r in reader.container_placements(identifier(offset+1)).items], [identifier(offset+3)])
                self.assertIsNone(reader.container(identifier(other+1)))
                self.assertIsNone(reader.container_placements(identifier(other+1)))
            with self.assertRaises(RuntimeError):
                reader.locations()

    def test_scan_lookups_exact_codes_and_positive_box_scope(self):
        from uuid6 import uuid7
        group, other, account, item, duplicate, substring, box, elsewhere, pid, zero, outside = (uuid7() for _ in range(11))
        for household in (group, other):
            with inventory_session(self.engine, authorized_group_id=household) as session:
                session.add_all([CatalogueItem(group_id=household, id=item, name="Cable", upc="000123"),
                    CatalogueItem(group_id=household, id=duplicate, name="Second", upc="000123"),
                    CatalogueItem(group_id=household, id=substring, name="000123", upc="1000123"),
                    Container(group_id=household, id=box, number=1),
                    Container(group_id=household, id=elsewhere, number=2)])
                session.flush()
                session.add_all([Placement(group_id=household, id=pid, item_id=item, container_id=box, quantity=2),
                    Placement(group_id=household, id=zero, item_id=duplicate, container_id=box, quantity=0),
                    Placement(group_id=household, id=outside, item_id=substring, container_id=elsewhere, quantity=1)])
        allowed = {group}
        service = InventoryReadService(self.engine, check_access=lambda a, g: a == account and g in allowed)
        scope = {"account_id": account, "group_id": group}
        first = service.catalogue_by_barcode("000123", **scope, page_size=1)
        second = service.catalogue_by_barcode("000123", **scope, page=2, page_size=1)
        self.assertEqual(first.total_count, 2)
        self.assertEqual({row["id"] for row in first.items + second.items}, {str(item), str(duplicate)})
        self.assertTrue(all(row["groupId"] == str(group) for row in first.items + second.items))
        self.assertEqual(service.catalogue_by_barcode("123", **scope).total_count, 0)
        for code in ("", " 000123", "１２３", "https://example.invalid", "1" * 65):
            with self.subTest(code=code), self.assertRaises(ValueError):
                service.catalogue_by_barcode(code, **scope)
        # Exact stock lookup also excludes zero and substring matches, but
        # includes positive loose stock on duplicate catalogue definitions.
        loose = uuid7()
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add(Placement(group_id=group, id=loose, item_id=duplicate, quantity=3))
        by_code = service.stock_by_barcode("000123", **scope, page_size=1)
        next_code = service.stock_by_barcode("000123", **scope, page=2, page_size=1)
        self.assertEqual(by_code.total_count, 2)
        self.assertEqual({row["placement"]["id"] for row in by_code.items + next_code.items}, {str(pid), str(loose)})
        self.assertTrue(all(row["placement"]["groupId"] == str(group) for row in by_code.items + next_code.items))
        self.assertEqual(service.stock_by_barcode("123", **scope).total_count, 0)
        for code in ("", "１２３", "1" * 65):
            with self.subTest(code=code), self.assertRaises(ValueError):
                service.stock_by_barcode(code, **scope)
        stock = service.container_stock(box, **scope, page_size=1)
        self.assertEqual(stock.total_count, 1)
        self.assertEqual(stock.items[0]["placement"]["id"], str(pid))
        self.assertEqual(stock.items[0]["item"]["id"], str(item))
        self.assertEqual(stock.items[0]["container"]["id"], str(box))
        self.assertEqual(service.container_stock(box, **scope, page=2, page_size=1).items, ())
        with self.assertRaises(InventoryNotFound):
            service.container_stock(uuid7(), **scope)
        allowed.clear()
        for call in (lambda: service.catalogue_by_barcode("000123", **scope),
                     lambda: service.container_stock(box, **scope),
                     lambda: service.stock_by_barcode("000123", **scope)):
            with self.assertRaises(InventoryNotFound):
                call()

    def test_paging_and_literal_search_on_both_engines(self):
        # Separate household fixtures preserve the original constraint tests.
        # Identical IDs across households expose missing tenant join predicates
        # on MariaDB, where no PostgreSQL RLS is available.
        group = identifier(100)
        other = identifier(200)
        for scope in (group, other):
            with inventory_session(self.engine, authorized_group_id=scope) as session:
                session.add_all([
                    Location(group_id=scope, id=identifier(101), name="Room"),
                    Location(group_id=scope, id=identifier(102), name="Garage" if scope == group else "Secret location"),
                    CatalogueItem(group_id=scope, id=identifier(110),
                                  name="Cable 50%_!", upc="123456789", category="Tools"),
                    CatalogueItem(group_id=scope, id=identifier(111),
                                  name="Unplaced cable"),
                    CatalogueItem(group_id=scope, id=identifier(112),
                                  name="Other thing" if scope == group else "Secret cable"),
                ])
                session.flush()
                session.add_all([
                    Container(group_id=scope, id=identifier(120), number=1,
                              label="Blue box" if scope == group else "Secret box"),
                    Container(group_id=scope, id=identifier(121), number=2),
                ])
                session.flush()
                session.add_all([
                    Placement(group_id=scope, id=identifier(130), item_id=identifier(110),
                              container_id=identifier(120), quantity=1),
                    Placement(group_id=scope, id=identifier(131), item_id=identifier(110),
                              container_id=identifier(120), quantity=2),
                    Placement(group_id=scope, id=identifier(132), item_id=identifier(112),
                              location_id=identifier(102), location_note="Top shelf", quantity=1),
                ])
        with inventory_session(self.engine, authorized_group_id=group) as session:
            reader = InventoryReader(session)
            for method, expected in (
                (reader.locations, [101, 102]),
                (reader.containers, [120, 121]),
                (reader.catalogue_items, [110, 111, 112]),
                (lambda **kwargs: reader.container_placements(identifier(120), **kwargs), [130, 131]),
            ):
                first = method(page_size=1)
                self.assertEqual((first.total_count, first.page, first.page_size),
                                 (len(expected), 1, 1))
                self.assertEqual([row.id for row in first.items], [identifier(expected[0])])
                second = method(page=2, page_size=1)
                self.assertEqual([row.id for row in second.items], [identifier(expected[1])])
                self.assertEqual(method(page=10**30, page_size=1),
                                 Page((), len(expected), 10**30, 1))
            self.assertEqual(reader.container_placements(identifier(121)), Page((), 0, 1, 50))
            self.assertIsNone(reader.container_placements(identifier(999)))

            self.assertEqual(reader.locations(query="GARAGE", page_size=1).items[0].id, identifier(102))
            self.assertEqual(reader.locations(query="a", page_size=1).total_count, 1)
            self.assertEqual(reader.locations(query="garage", page=2, page_size=1).items, ())
            for literal in ("%", "_", "!", "secret"):
                self.assertEqual(reader.locations(query=literal).total_count, 0)
            for invalid in ("", " ", "x" * 201):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    reader.locations(query=invalid)
            catalogue = reader.catalogue_items(query="CABLE", page_size=1)
            self.assertEqual(catalogue.total_count, 2)
            self.assertEqual(catalogue.items[0].id, identifier(110))
            self.assertEqual(reader.catalogue_items(query="cable", page=2, page_size=1).items[0].id, identifier(111))
            for literal in ("50%_!", "%", "_", "!", "123456789", "tools"):
                self.assertEqual(reader.catalogue_items(query=literal).total_count, 1, literal)
            self.assertEqual(reader.catalogue_items(query="secret").total_count, 0)
            first = reader.search("CABLE", page_size=1)
            second = reader.search("cable", page=2, page_size=1)
            self.assertEqual(first.total_count, 2)  # unplaced catalogue item is not a placement
            self.assertEqual([m.placement.id for m in first.items + second.items],
                             [identifier(130), identifier(131)])
            for match in first.items + second.items:
                self.assertEqual(match.item.group_id, group)
                self.assertEqual(match.placement.group_id, group)
                self.assertEqual(match.container.group_id, group)
                self.assertEqual(match.container.label, "Blue box")
            for query in ("50%_!", "%", "_", "!", "123456789", "tools", "BLUE BOX"):
                self.assertEqual(reader.search(query).total_count, 2, query)
            for query in ("secret", "missing", "%_!missing", "' OR 1=1 --"):
                self.assertEqual(reader.search(query).total_count, 0, query)
            loose = reader.search("top shelf")
            self.assertEqual(loose.total_count, 1)
            self.assertIsNone(loose.items[0].container)
            self.assertEqual(loose.items[0].placement.location_id, identifier(102))

    def test_application_reads_return_plain_contract_values_and_recheck_access(self):
        # The test policy is synthetic, NOT a GroundCore adapter. A successful
        # read followed by revocation must fail before a second database read.
        account = identifier(900)
        allowed = {A}
        checks = []

        def check_access(account_id, group_id):
            checks.append((account_id, group_id))
            return account_id == account and group_id in allowed

        service = InventoryReadService(self.engine, check_access=check_access)
        scope = {"account_id": account, "group_id": A}
        locations = service.locations(**scope)
        self.assertEqual(locations.items, ({
            "id": str(identifier(10)), "groupId": str(A), "name": "Room", "parentId": None, "version": 1,
        },))
        self.assertEqual((locations.total_count, locations.page, locations.page_size), (1, 1, 50))
        box = service.container(identifier(11), **scope)
        self.assertEqual(box, {"id": str(identifier(11)), "groupId": str(A), "number": 1,
                              "label": None, "description": None, "locationId": str(identifier(10)),
                              "moveStatus": None, "version": 1, **dict.fromkeys(CONTAINER_DETAIL_FIELDS)})
        self.assertEqual(service.containers(**scope).items, (box,))
        item = service.catalogue_items(**scope).items[0]
        self.assertEqual(item, {"id": str(identifier(12)), "groupId": str(A), "name": "Item",
                                "upc": None, "category": None, "version": 1})
        placement = service.container_placements(identifier(11), **scope).items[0]
        self.assertEqual(placement, {"id": str(identifier(13)), "groupId": str(A),
                                     "itemId": str(identifier(12)), "containerId": str(identifier(11)),
                                     "locationId": None, "locationNote": None, "quantity": 1,
                                     "notes": None, "version": 1})
        result = service.search("item", **scope)
        self.assertEqual(result.items, ({"item": item, "placement": placement, "container": box,
                                         "effectiveLocationId": str(identifier(10))},))
        # JSON serializable after the ORM transaction has been closed.
        self.assertEqual(json.loads(json.dumps(result.items)), list(result.items))
        with self.assertRaisesRegex(InventoryNotFound, "^Inventory not found$"):
            service.container(identifier(21), **scope)
        with self.assertRaisesRegex(InventoryNotFound, "^Inventory not found$"):
            service.locations(account_id=account, group_id=B)
        allowed.clear()
        with self.assertRaisesRegex(InventoryNotFound, "^Inventory not found$"):
            service.locations(**scope)
        self.assertEqual(checks, [(account, A)] * 7 + [(account, B), (account, A)])

    def test_creation_and_replay_scope(self):
        group, other, account, other_account = (identifier(n) for n in (301, 302, 303, 304))
        enabled = {group, other}
        permitted = {account, other_account}
        service = InventoryCreateService(
            self.engine, check_access=lambda a, g: g in enabled,
            check_permission=lambda a, g, p: a in permitted,
        )
        scope = {"account_id": account, "group_id": group}
        first = service.create_location({"name": " Garage "}, **scope, idempotency_key="same")
        self.assertEqual(first["name"], "Garage")
        self.assertEqual(UUID(first["id"]).version, 7)
        self.assertEqual(first["groupId"], str(group))
        self.assertEqual(first, service.create_location(
            {"name": "Garage", "parentId": None}, **scope, idempotency_key="same"))
        with self.assertRaises(CreationConflict):
            service.create_location({"name": "Other"}, **scope, idempotency_key="same")
        child = service.create_location({"name": "Shelf", "parentId": first["id"]}, **scope)
        self.assertEqual(child["parentId"], first["id"])
        other_scope = {"account_id": account, "group_id": other}
        with self.assertRaises(InventoryNotFound):
            service.create_location({"name": "Child", "parentId": first["id"]},
                                    **other_scope, idempotency_key="failed-parent")
        # Failed request must not reserve key; different input may now succeed.
        service.create_location({"name": "Root"}, **other_scope, idempotency_key="failed-parent")
        item = service.create_catalogue_item({"name": " Cable ", "upc": "00123"},
                                             **scope, idempotency_key="same")
        self.assertEqual(item["upc"], "00123")
        self.assertEqual(item, service.create_catalogue_item(
            {"name": "Cable", "upc": "00123", "category": None}, **scope, idempotency_key="same"))
        self.assertNotEqual(item["id"], service.create_catalogue_item(
            {"name": "Cable", "upc": "00123"}, account_id=other_account,
            group_id=group, idempotency_key="same")["id"])
        self.assertNotEqual(item["id"], service.create_catalogue_item(
            {"name": "Cable", "upc": "00123"}, **other_scope, idempotency_key="same")["id"])
        permitted.clear()
        with self.assertRaises(InventoryWriteForbidden):
            service.create_catalogue_item({"name": "Cable", "upc": "00123"},
                                          **scope, idempotency_key="same")
        permitted.add(account)
        enabled.clear()
        with self.assertRaises(InventoryNotFound):
            service.create_catalogue_item({"name": "Cable", "upc": "00123"},
                                          **scope, idempotency_key="same")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            reader = InventoryReader(session)
            self.assertEqual(reader.catalogue_items().total_count, 2)
            self.assertEqual(reader.locations().total_count, 2)
            self.assertEqual(reader.search("Cable").total_count, 0)
            receipts = session.scalars(select(CreationReceipt).where(
                CreationReceipt.group_id == group)).all()
            self.assertEqual(len(receipts), 3)
            self.assertTrue(all(receipt.response is not None for receipt in receipts))
        if self.postgres:
            with self.engine.connect() as conn:
                self.assertEqual(conn.execute(select(func.count()).select_from(CreationReceipt)).scalar_one(), 0)

    def test_concurrent_creates_and_conflicting_payloads(self):
        group, account = identifier(310), identifier(311)
        service = InventoryCreateService(self.engine, check_access=lambda *_: True,
                                         check_permission=lambda *_: True)
        scope = {"account_id": account, "group_id": group}

        def run_pair(names, key):
            barrier = Barrier(2, timeout=10)
            def run(name):
                barrier.wait()
                try:
                    return service.create_catalogue_item({"name": name}, **scope, idempotency_key=key)
                except CreationConflict:
                    return "conflict"
            with ThreadPoolExecutor(max_workers=2) as executor:
                return list(executor.map(run, names))

        identical = run_pair(["Same", "Same"], "identical")
        self.assertEqual(identical[0], identical[1])
        self.assertIsInstance(identical[0], dict)
        conflict = run_pair(["First", "Second"], "different")
        self.assertEqual(conflict.count("conflict"), 1)
        self.assertEqual(sum(isinstance(result, dict) for result in conflict), 1)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(InventoryReader(session).catalogue_items().total_count, 2)
            self.assertEqual(len(session.scalars(select(CreationReceipt).where(
                CreationReceipt.group_id == group)).all()), 2)

    def test_creation_expiry_and_rollback(self):
        group, account = identifier(320), identifier(321)
        service = InventoryCreateService(self.engine, check_access=lambda *_: True,
                                         check_permission=lambda *_: True)
        scope = {"account_id": account, "group_id": group}
        with patch("services.boxtrack_application.inventory_creates.catalogue_record",
                   side_effect=RuntimeError("failure after record flush")):
            with self.assertRaises(RuntimeError):
                service.create_catalogue_item({"name": "Rollback"}, **scope, idempotency_key="rollback")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(InventoryReader(session).catalogue_items().total_count, 0)
            self.assertEqual(session.scalars(select(CreationReceipt).where(
                CreationReceipt.group_id == group)).all(), [])
        with patch("services.boxtrack_persistence.creation_receipts.time", return_value=100000):
            first = service.create_catalogue_item({"name": "Recovered"}, **scope, idempotency_key="rollback")
        with patch("services.boxtrack_persistence.creation_receipts.time", return_value=186399):
            self.assertEqual(first, service.create_catalogue_item(
                {"name": "Recovered"}, **scope, idempotency_key="rollback"))
        with patch("services.boxtrack_persistence.creation_receipts.time", return_value=186400):
            second = service.create_catalogue_item({"name": "New"}, **scope, idempotency_key="rollback")
        self.assertNotEqual(first["id"], second["id"])
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(InventoryReader(session).catalogue_items().total_count, 2)

    def test_versioned_updates_and_historical_replay(self):
        group, account, item_id = identifier(700), identifier(701), identifier(702)
        scope = {"account_id": account, "group_id": group}
        allowed = {group}
        permitted = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        access = lambda a, g: g in allowed
        permission = lambda a, g, p: p in permitted
        creates = InventoryCreateService(self.engine, check_access=access, check_permission=permission)
        updates = InventoryUpdateService(self.engine, check_access=access, check_permission=permission)
        reads = InventoryReadService(self.engine, check_access=access)
        self.assertEqual(reads.catalogue_items(**scope).items[0]["version"], 1)
        with self.assertRaises(InventoryPreconditionRequired):
            updates.update_catalogue_item(item_id, {"name": "New"}, **scope)
        changed = updates.update_catalogue_item(item_id, {"name": " New ", "upc": "001"},
                                                **scope, expected_version=1)
        self.assertEqual((changed["name"], changed["version"], changed["upc"]), ("New", 2, "001"))
        with self.assertRaises(InventoryVersionMismatch):
            updates.update_catalogue_item(item_id, {"name": "Stale"}, **scope, expected_version=1)
        self.assertEqual(reads.catalogue_items(**scope).items[0], changed)
        original = creates.create_catalogue_item({"name": "Original"}, **scope, idempotency_key="legacy")
        self.assertEqual((original["name"], original["version"]), ("Original", 1))
        cleared = updates.update_catalogue_item(item_id, {"upc": None}, **scope, expected_version=2)
        self.assertEqual((cleared["name"], cleared["version"], cleared["upc"]), ("New", 3, None))
        unchanged = updates.update_catalogue_item(item_id, {"upc": None}, **scope, expected_version=3)
        self.assertEqual(unchanged["version"], 4)
        with self.assertRaises(InventoryNotFound):
            updates.update_catalogue_item(identifier(22), {"name": "Foreign"}, **scope, expected_version=1)
        room = creates.create_location({"name": "Room"}, **scope)
        renamed = updates.update_location(UUID(room["id"]), {"name": "Garage"}, **scope, expected_version=1)
        self.assertEqual((renamed["name"], renamed["version"], renamed["parentId"]), ("Garage", 2, None))
        permitted.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            updates.update_location(UUID(room["id"]), {"name": "Denied"}, **scope, expected_version=2)
        allowed.clear()
        with self.assertRaises(InventoryNotFound):
            updates.update_catalogue_item(item_id, {"name": "Denied"}, **scope, expected_version=4)

    def test_competing_updates_one_wins_and_orm_detects_stale_row(self):
        group, account = identifier(710), identifier(711)
        scope = {"account_id": account, "group_id": group}
        creates = InventoryCreateService(self.engine, check_access=lambda *_: True,
                                         check_permission=lambda *_: True)
        item = creates.create_catalogue_item({"name": "Original"}, **scope)
        item_id = UUID(item["id"])
        barrier = Barrier(2, timeout=10)
        def permission(*_):
            barrier.wait()
            return True
        updates = InventoryUpdateService(self.engine, check_access=lambda *_: True,
                                         check_permission=permission)
        def run(name):
            try:
                return updates.update_catalogue_item(item_id, {"name": name}, **scope, expected_version=1)
            except InventoryVersionMismatch:
                return "stale"
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(run, ("One", "Two")))
        self.assertEqual(results.count("stale"), 1)
        winner = next(result for result in results if isinstance(result, dict))
        self.assertEqual(winner["version"], 2)
        # Guarantee a second stale ORM instance regardless of request scheduling.
        with self.assertRaises(StaleDataError):
            with inventory_session(self.engine, authorized_group_id=group) as stale_session:
                stale = stale_session.get(CatalogueItem, (group, item_id))
                self.assertEqual(stale.version, 2)
                with inventory_session(self.engine, authorized_group_id=group) as fresh:
                    current = fresh.get(CatalogueItem, (group, item_id))
                    current.name = "Fresh"
                    fresh.flush()
                stale.name = "Must not win"
                stale_session.flush()
        with inventory_session(self.engine, authorized_group_id=group) as session:
            record = session.get(CatalogueItem, (group, item_id))
            self.assertEqual((record.name, record.version), ("Fresh", 3))

    def test_container_number_history_replay_and_household_scope(self):
        group, other, account = identifier(810), identifier(811), identifier(812)
        scope = {"account_id": account, "group_id": group}
        other_scope = {"account_id": account, "group_id": other}
        permitted = {account}
        service = InventoryCreateService(self.engine, check_access=lambda *_: True,
                                         check_permission=lambda a, g, p: a in permitted)
        with self.assertRaises(InventoryAccessUnavailable):
            service.create_container({}, **scope, idempotency_key="uninitialized")
        # Existing imported box 7, historical sequence 42 (deleted labels).
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add(Container(group_id=group, id=identifier(813), number=7))
            session.flush()
            self.assertEqual(initialize_number_sequence(session, historical_next_number=42), 42)
        with inventory_session(self.engine, authorized_group_id=other) as session:
            self.assertEqual(initialize_number_sequence(session, historical_next_number=1), 1)
        first = service.create_container({"label": " Tools "}, **scope, idempotency_key="uninitialized")
        self.assertEqual((first["number"], first["label"]), (42, "Tools"))
        self.assertEqual(first, service.create_container(
            {"label": "Tools", "locationId": None}, **scope, idempotency_key="uninitialized"))
        with self.assertRaises(CreationConflict):
            service.create_container({"label": "Other"}, **scope, idempotency_key="uninitialized")
        self.assertEqual(service.create_container({}, **other_scope)["number"], 1)
        # A committed number remains reserved even when its row is removed.
        # Deletion is a direct synthetic fixture, not a public delete API.
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.delete(session.get(Container, (group, UUID(first["id"]))))
            session.flush()
            self.assertEqual(initialize_number_sequence(session, historical_next_number=1), 43)
            self.assertEqual(session.get(Container, (group, identifier(813))).number, 7)
        with self.assertRaises(InventoryNotFound):
            service.create_container({"locationId": str(identifier(20))}, **scope,
                                     idempotency_key="bad-location")
        second = service.create_container({}, **scope, idempotency_key="bad-location")
        self.assertEqual(second["number"], 43)
        permitted.clear()
        with self.assertRaises(InventoryWriteForbidden):
            service.create_container({}, **scope, idempotency_key="bad-location")
        if self.postgres:
            with self.engine.connect() as connection:
                self.assertEqual(connection.execute(
                    select(func.count()).select_from(ContainerNumberSequence)).scalar_one(), 0)

    def test_container_number_concurrent_creation_and_rollback(self):
        group, account = identifier(820), identifier(821)
        scope = {"account_id": account, "group_id": group}
        service = InventoryCreateService(self.engine, check_access=lambda *_: True,
                                         check_permission=lambda *_: True)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            initialize_number_sequence(session, historical_next_number=100)
        barrier = Barrier(2, timeout=10)
        def create(key):
            barrier.wait()
            return service.create_container({}, **scope, idempotency_key=key)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(create, ("a", "b")))
        self.assertEqual(sorted(row["number"] for row in results), [100, 101])
        barrier = Barrier(2, timeout=10)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(create, ("same", "same")))
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0]["number"], 102)
        with patch("services.boxtrack_application.inventory_creates.container_record",
                   side_effect=RuntimeError("failed after flush")):
            with self.assertRaises(RuntimeError):
                service.create_container({}, **scope, idempotency_key="rollback")
        self.assertEqual(service.create_container({}, **scope, idempotency_key="rollback")["number"], 103)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(InventoryReader(session).containers().total_count, 4)
            initialize_number_sequence(session, historical_next_number=MAX_BOX_NUMBER)
        self.assertEqual(service.create_container({}, **scope)["number"], MAX_BOX_NUMBER)
        with self.assertRaises(NumberSequenceExhausted):
            service.create_container({}, **scope)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(InventoryReader(session).containers().total_count, 5)

    def test_packing_undo_requires_exact_snapshots_and_conserves_transferred_stock(self):
        from uuid6 import uuid7
        from services.boxtrack_application.packing_history import list_additions
        from services.boxtrack_persistence.models import PackingContinuation
        group, owner, peer, item, box, room, token, source_id = (uuid7() for _ in range(8))
        scope = {"group_id": group, "account_id": owner}
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        service = StockTransferService(self.engine, check_access=lambda *_: True,
                                       check_permission=lambda a, g, p: p in permissions)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Undo fixture"),
                             Container(group_id=group, id=box, number=1),
                             Location(group_id=group, id=room, name="Shelf")])
            session.flush()
            session.add_all([PackingContinuation(group_id=group, account_id=owner, session_id=token, container_id=box),
                             Placement(group_id=group, id=source_id, item_id=item, location_id=room,
                                       quantity=5, notes="Keep", location_note="Original shelf")])
        def history():
            with inventory_session(self.engine, authorized_group_id=group) as session:
                return list_additions(session, **scope, session_id=token, page=1, page_size=20).items
        def undo(entry, key):
            return service.undo_packing_addition(UUID(entry["id"]), {"packingSessionId": str(token)},
                                                  **scope, idempotency_key=key)
        packed = service.create_packed_placement(box,
            {"itemId": str(item), "quantity": 2, "packingSessionId": str(token)}, **scope, idempotency_key="acquire")
        acquire = history()[0]
        with self.assertRaises(InventoryNotFound):
            service.undo_packing_addition(UUID(acquire["id"]), {"packingSessionId": str(token)},
                                          account_id=peer, group_id=group, idempotency_key="peer")
        permissions.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            undo(acquire, "denied")
        permissions.add("boxtrack.inventory.update")
        result = undo(acquire, "reverse-acquire")
        self.assertEqual(undo(acquire, "reverse-acquire"), result)
        with self.assertRaises(StockConflict):
            undo(acquire, "different-key")
        self.assertIsNotNone(history()[0]["undoneAt"])
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertIsNone(session.get(Placement, (group, UUID(packed["id"]))))
        split = service.transfer_placement(source_id, {"quantity": 2, "containerId": str(box),
            "packingSessionId": str(token)}, **scope, expected_version=1, idempotency_key="split")
        entry = history()[0]
        undo(entry, "reverse-split")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            restored = session.get(Placement, (group, source_id))
            self.assertEqual((restored.quantity, restored.version, restored.location_id,
                              restored.location_note, restored.notes), (5, 3, room, "Original shelf", "Keep"))
            self.assertIsNone(session.get(Placement, (group, UUID(split["destination"]["id"]))))
        service.transfer_placement(source_id, {"quantity": 5, "containerId": str(box),
            "packingSessionId": str(token)}, **scope, expected_version=3, idempotency_key="full")
        full = history()[0]
        undo(full, "reverse-full")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            restored = session.get(Placement, (group, source_id))
            self.assertEqual((restored.quantity, restored.version, restored.location_id,
                              restored.location_note), (5, 5, room, "Original shelf"))
        changed = service.create_packed_placement(box,
            {"itemId": str(item), "quantity": 1, "packingSessionId": str(token)}, **scope, idempotency_key="changed")
        entry = history()[0]
        service.transfer_placement(UUID(changed["id"]), {"quantity": 1, "locationId": str(room)},
                                   **scope, expected_version=1)
        with self.assertRaises(StockConflict):
            undo(entry, "reject-stale")
        self.assertIsNone(history()[0]["undoneAt"])
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(sum(row.placement.quantity for row in InventoryReader(session).search("Undo fixture").items), 6)
            session.delete(session.get(PackingContinuation, (group, owner)))
        with self.assertRaises(StockConflict):
            undo(entry, "finished")
        self.assertEqual(undo(acquire, "reverse-acquire"), result)
        reads = InventoryReadService(self.engine, check_access=lambda *_: True)
        events = reads.item_activity(item, **scope)
        self.assertEqual(events.total_count, 8)
        self.assertEqual([row["kind"] for row in events.items], [
            "stock_moved", "stock_added", "stock_move_undone", "stock_moved",
            "stock_move_undone", "stock_moved", "stock_addition_undone", "stock_added"])
        self.assertTrue(all(set(row) == {"kind", "occurredAt"} for row in events.items))

    def test_packing_history_account_scope_and_atomic_replay(self):
        from services.boxtrack_application.packing_history import list_additions, scope_history
        from services.boxtrack_persistence.models import PackingAddition, PackingContinuation
        from uuid6 import uuid7
        # This suite shares its database across tests. Allocate a unique
        # household rather than reusing another test's numeric fixture range.
        group, owner, peer = (uuid7() for _ in range(3))
        item, box, other_box, token, peer_token = (uuid7() for _ in range(5))
        scope = {"group_id": group, "account_id": owner}
        service = StockTransferService(self.engine, check_access=lambda *_: True,
                                       check_permission=lambda *_: True)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Packing fixture"),
                             Container(group_id=group, id=box, number=1),
                             Container(group_id=group, id=other_box, number=2)])
            session.flush()
            session.add_all([PackingContinuation(group_id=group, account_id=owner, session_id=token, container_id=box),
                             PackingContinuation(group_id=group, account_id=peer, session_id=peer_token, container_id=box)])
        body = {"itemId": str(item), "quantity": 2, "packingSessionId": str(token)}
        with self.assertRaises(StockConflict):
            service.create_packed_placement(other_box, body, **scope, idempotency_key="wrong box")
        with self.assertRaises(StockConflict):
            service.create_packed_placement(box, body, group_id=group, account_id=peer, idempotency_key="wrong owner")
        with self.assertRaises(ValueError):
            service.create_packed_placement(box, body, **scope)
        first = service.create_packed_placement(box, body, **scope, idempotency_key="history")
        self.assertEqual(service.create_packed_placement(box, body, **scope, idempotency_key="history"), first)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            history = list_additions(session, **scope, session_id=token, page=1, page_size=10)
            self.assertEqual(history.total_count, 1)
            self.assertEqual(history.items[0]["quantity"], 2)
            row = session.scalar(select(PackingAddition).where(PackingAddition.group_id == group,
                                                              PackingAddition.account_id == owner))
            self.assertEqual(row.result, first)
            self.assertIsNone(row.source_before)
            self.assertEqual(list_additions(session, group_id=group, account_id=peer,
                                            session_id=token, page=1, page_size=10).total_count, 0)
            if self.postgres:
                scope_history(session, peer)
                self.assertEqual(session.scalar(select(func.count()).select_from(PackingAddition).where(
                    PackingAddition.group_id == group)), 0)
        # Fresh session-bound work fails after finish; authorized exact replay
        # still returns the original snapshot without creating another event.
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.delete(session.get(PackingContinuation, (group, owner)))
        with self.assertRaises(StockConflict):
            service.create_packed_placement(box, body, **scope, idempotency_key="new action")
        self.assertEqual(service.create_packed_placement(box, body, **scope, idempotency_key="history"), first)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(list_additions(session, **scope, session_id=token,
                                            page=1, page_size=10).total_count, 1)
            self.assertEqual(sum(row.placement.quantity for row in InventoryReader(session).search("Packing fixture").items), 2)

    def test_packing_and_unpacking_conserve_stock_and_replay(self):
        group, account = identifier(830), identifier(831)
        item, box, other_box, room = (identifier(n) for n in (832, 833, 834, 835))
        scope = {"account_id": account, "group_id": group}
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        service = StockTransferService(self.engine, check_access=lambda *_: True,
                                       check_permission=lambda a, g, p: p in permissions)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Cables"),
                             Container(group_id=group, id=box, number=1),
                             Container(group_id=group, id=other_box, number=2),
                             Location(group_id=group, id=room, name="Shelf")])
        packed = service.create_packed_placement(box, {"itemId": str(item), "quantity": 5,
                                                       "notes": " Keep "},
                                                  **scope, idempotency_key="pack")
        self.assertEqual((packed["quantity"], packed["version"], packed["notes"]), (5, 1, "Keep"))
        self.assertEqual(packed, service.create_packed_placement(
            box, {"itemId": str(item), "quantity": 5, "notes": "Keep"}, **scope, idempotency_key="pack"))
        with self.assertRaises(CreationConflict):
            service.create_packed_placement(other_box, {"itemId": str(item), "quantity": 5,
                                                        "notes": "Keep"}, **scope, idempotency_key="pack")
        with self.assertRaises(InventoryNotFound):
            service.create_packed_placement(box, {"itemId": str(identifier(22)), "quantity": 1}, **scope)
        source_id = UUID(packed["id"])
        unpack = {"quantity": 2, "locationId": str(room)}
        with self.assertRaises(InventoryNotFound):
            service.transfer_placement(source_id, {"quantity": 2, "locationId": str(identifier(20))},
                                       **scope, expected_version=1)
        with self.assertRaises(StockConflict):
            service.transfer_placement(source_id, {"quantity": 6, "locationId": str(room)},
                                       **scope, expected_version=1)
        with self.assertRaises(StockConflict):
            service.transfer_placement(source_id, {"quantity": 1, "containerId": str(box)},
                                       **scope, expected_version=1)
        split = service.transfer_placement(source_id, unpack, **scope, expected_version=1,
                                           idempotency_key="unpack")
        self.assertEqual((split["remaining"]["quantity"], split["remaining"]["version"]), (3, 2))
        loose = split["destination"]
        self.assertEqual((loose["quantity"], loose["version"], loose["locationId"],
                          loose["containerId"], loose["notes"]), (2, 1, str(room), None, "Keep"))
        self.assertNotEqual(loose["id"], packed["id"])
        self.assertEqual(split, service.transfer_placement(source_id, unpack, **scope,
                                                           expected_version=1, idempotency_key="unpack"))
        with self.assertRaises(InventoryVersionMismatch):
            service.transfer_placement(source_id, unpack, **scope, expected_version=1)
        with self.assertRaises(CreationConflict):
            service.transfer_placement(source_id, {"quantity": 1, "locationId": str(room)},
                                       **scope, expected_version=1, idempotency_key="unpack")
        repacked = service.transfer_placement(UUID(loose["id"]),
            {"quantity": 2, "containerId": str(other_box)}, **scope, expected_version=1)
        self.assertIsNone(repacked["remaining"])
        self.assertEqual((repacked["destination"]["id"], repacked["destination"]["version"],
                          repacked["destination"]["locationId"]), (loose["id"], 2, None))
        permissions.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            service.transfer_placement(source_id, unpack, **scope,
                                       expected_version=1, idempotency_key="unpack")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            rows = InventoryReader(session).search("Cables").items
            self.assertEqual(sum(row.placement.quantity for row in rows), 5)
            self.assertEqual(len(rows), 2)

    def test_competing_transfers_and_atomic_rollback(self):
        group, account = identifier(840), identifier(841)
        item, box, room = identifier(842), identifier(843), identifier(844)
        scope = {"account_id": account, "group_id": group}
        service = StockTransferService(self.engine, check_access=lambda *_: True,
                                       check_permission=lambda *_: True)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Tools"),
                             Container(group_id=group, id=box, number=1),
                             Location(group_id=group, id=room, name="Shelf")])
        packed = service.create_packed_placement(box, {"itemId": str(item), "quantity": 5}, **scope)
        source = UUID(packed["id"])
        request = {"quantity": 3, "locationId": str(room)}
        # The unit-aware refactor projects the same post-flush result
        # through placement_snapshot. Inject the failure at that boundary,
        # not at the removed import, so the original rollback test executes.
        with patch("services.boxtrack_application.stock_transfers.placement_snapshot",
                   side_effect=RuntimeError("failure after flush")) as projection:
            with self.assertRaisesRegex(RuntimeError, "failure after flush"):
                service.transfer_placement(source, request, **scope, expected_version=1,
                                           idempotency_key="rollback")
            projection.assert_called_once()
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.get(Placement, (group, source)).quantity, 5)
            self.assertEqual(session.get(Placement, (group, source)).version, 1)
            self.assertEqual(session.scalar(select(func.count()).select_from(Placement).where(
                Placement.group_id == group, Placement.item_id == item)), 1)
            self.assertEqual(session.scalars(select(CreationReceipt).where(
                CreationReceipt.group_id == group)).all(), [])
        barrier = Barrier(2, timeout=10)
        def permission(*_):
            barrier.wait()
            return True
        concurrent = StockTransferService(self.engine, check_access=lambda *_: True,
                                          check_permission=permission)
        def run(key):
            try:
                return concurrent.transfer_placement(source, request, **scope, expected_version=1,
                                                     idempotency_key=key)
            except InventoryVersionMismatch:
                return "stale"
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(run, ("rollback", "second")))
        self.assertEqual(results.count("stale"), 1)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            rows = InventoryReader(session).search("Tools").items
            self.assertEqual(sorted(row.placement.quantity for row in rows), [2, 3])
            self.assertEqual(len(session.scalars(select(CreationReceipt).where(
                CreationReceipt.group_id == group)).all()), 1)

    def test_container_relocation_preserves_stock_and_historical_receipt(self):
        group, account, box = identifier(850), identifier(851), identifier(852)
        old, new, item, packed, loose = (identifier(n) for n in (853, 854, 855, 856, 857))
        scope = {"account_id": account, "group_id": group}
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        allowed = {group}
        access = lambda a, g: g in allowed
        permission = lambda a, g, p: p in permissions
        reads = InventoryReadService(self.engine, check_access=access)
        writes = InventoryUpdateService(self.engine, check_access=access, check_permission=permission)
        creates = InventoryCreateService(self.engine, check_access=access, check_permission=permission)
        self.assertEqual(reads.container(box, **scope)["version"], 1)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([Location(group_id=group, id=old, name="Old shelf"),
                             Location(group_id=group, id=new, name="New shelf"),
                             CatalogueItem(group_id=group, id=item, name="Cable")])
            session.flush()
            row = session.get(Container, (group, box))
            row.location_id = old
            row.move_status = "legacy-status"
            session.flush()
            session.add_all([Placement(group_id=group, id=packed, item_id=item, container_id=box,
                                       location_id=old, location_note="legacy note", quantity=5),
                             Placement(group_id=group, id=loose, item_id=item, location_id=old,
                                       quantity=2)])
        before = reads.container(box, **scope)
        before_contents = reads.container_placements(box, **scope)
        with self.assertRaises(InventoryNotFound):
            writes.relocate_container(box, {"locationId": str(identifier(20))},
                                      **scope, expected_version=before["version"])
        with self.assertRaises(ContainerRelocationConflict):
            writes.relocate_container(box, {"locationId": str(old)}, **scope,
                                      expected_version=before["version"])
        request = {"locationId": str(new)}
        moved = writes.relocate_container(box, request, **scope,
                                         expected_version=before["version"], idempotency_key="move")
        self.assertEqual(moved, {**before, "locationId": str(new), "version": before["version"] + 1})
        self.assertEqual(reads.container_placements(box, **scope), before_contents)
        search = {match["placement"]["id"]: match for match in reads.search("Cable", **scope).items}
        self.assertEqual(search[str(packed)]["effectiveLocationId"], str(new))
        self.assertEqual(search[str(loose)]["effectiveLocationId"], str(old))
        self.assertEqual(search[str(packed)]["placement"]["locationId"], str(old))
        self.assertEqual(sum(match["placement"]["quantity"] for match in search.values()), 7)
        self.assertEqual(writes.relocate_container(box, request, **scope,
            expected_version=before["version"], idempotency_key="move"), moved)
        with self.assertRaises(InventoryVersionMismatch):
            writes.relocate_container(box, request, **scope, expected_version=before["version"])
        with self.assertRaises(CreationConflict):
            writes.relocate_container(box, {"locationId": str(old)}, **scope,
                expected_version=before["version"], idempotency_key="move")
        original = creates.create_container({"label": "Legacy box"}, **scope, idempotency_key="legacy-box")
        self.assertEqual((original["version"], original["number"], original["locationId"]), (1, 7, None))
        self.assertEqual(reads.container(box, **scope), moved)
        permissions.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            writes.relocate_container(box, request, **scope,
                expected_version=before["version"], idempotency_key="move")
        allowed.clear()
        with self.assertRaises(InventoryNotFound):
            writes.relocate_container(box, request, **scope,
                expected_version=before["version"], idempotency_key="move")

    def test_competing_container_relocations_and_rollback(self):
        group, account, box, first, second = (identifier(n) for n in range(860, 865))
        scope = {"account_id": account, "group_id": group}
        writes = InventoryUpdateService(self.engine, check_access=lambda *_: True,
                                       check_permission=lambda *_: True)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([Location(group_id=group, id=first, name="First"),
                             Location(group_id=group, id=second, name="Second"),
                             Container(group_id=group, id=box, number=1)])
        with patch("services.boxtrack_application.inventory_updates.container_record",
                   side_effect=RuntimeError("failure after flush")):
            with self.assertRaises(RuntimeError):
                writes.relocate_container(box, {"locationId": str(first)}, **scope,
                                          expected_version=1, idempotency_key="rollback")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.get(Container, (group, box)).version, 1)
            self.assertIsNone(session.get(Container, (group, box)).location_id)
            self.assertEqual(session.scalars(select(CreationReceipt).where(
                CreationReceipt.group_id == group)).all(), [])
        barrier = Barrier(2, timeout=10)
        def permission(*_):
            barrier.wait()
            return True
        concurrent = InventoryUpdateService(self.engine, check_access=lambda *_: True,
                                           check_permission=permission)
        def run(args):
            destination, key = args
            try:
                return concurrent.relocate_container(box, {"locationId": str(destination)}, **scope,
                                                     expected_version=1, idempotency_key=key)
            except InventoryVersionMismatch:
                return "stale"
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(run, ((first, "rollback"), (second, "second"))))
        self.assertEqual(results.count("stale"), 1)
        winner = next(row for row in results if isinstance(row, dict))
        self.assertEqual(winner["version"], 2)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(str(session.get(Container, (group, box)).location_id), winner["locationId"])
            self.assertEqual(len(session.scalars(select(CreationReceipt).where(
                CreationReceipt.group_id == group)).all()), 1)

    def test_descriptive_boxes_without_placements(self):
        group, other, account, room = (identifier(n) for n in range(880, 884))
        scope = {"account_id": account, "group_id": group}
        allowed = {group, other}
        access = lambda a, g: g in allowed
        creates = InventoryCreateService(self.engine, check_access=access, check_permission=lambda *_: True)
        updates = InventoryUpdateService(self.engine, check_access=access, check_permission=lambda *_: True)
        reads = InventoryReadService(self.engine, check_access=access)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add(Location(group_id=group, id=room, name="Shelf"))
            initialize_number_sequence(session, historical_next_number=1)
        with inventory_session(self.engine, authorized_group_id=other) as session:
            initialize_number_sequence(session, historical_next_number=1)
        payload = {"description": "Kitchen junk 50%_", "containerType": "Cardboard box",
                   "size": "medium", "qrStatus": "unlabelled", "contentsStatus": "summary",
                   "locationId": str(room)}
        first = creates.create_container(payload, **scope, idempotency_key="quick")
        self.assertEqual(first, creates.create_container({**payload, "lidColor": None},
                                                         **scope, idempotency_key="quick"))
        with self.assertRaises(CreationConflict):
            creates.create_container({**payload, "size": "large"}, **scope, idempotency_key="quick")
        sue = creates.create_container({"storedFor": "Sue", "containerType": "Heavy-duty plastic tote",
                                        "size": "large", "bodyColor": "black", "lidColor": "yellow",
                                        "qrStatus": "unlabelled", "contentsStatus": "unknown"}, **scope)
        creates.create_container({"storedFor": "Sue"}, account_id=account, group_id=other)
        self.assertEqual(reads.containers(**scope, query="SUE").items, (sue,))
        self.assertEqual(reads.containers(**scope, query="yellow").items, (sue,))
        self.assertEqual(reads.containers(**scope, query="50%_").items, (first,))
        self.assertEqual(reads.containers(**scope, query="cardboard").items, (first,))
        self.assertEqual(reads.containers(**scope, query="%").total_count, 1)
        self.assertEqual(reads.containers(**scope, query="sue", page=2, page_size=1).items, ())
        self.assertEqual(reads.container_placements(UUID(first["id"]), **scope).total_count, 0)
        self.assertEqual(reads.search("Kitchen", **scope).total_count, 0)
        changed = updates.update_container_details(UUID(sue["id"]),
            {"qrStatus": "labelled", "contentsStatus": "partial", "description": "A few books",
             "lidColor": None}, **scope, expected_version=1)
        self.assertEqual((changed["number"], changed["version"], changed["storedFor"],
                          changed["qrStatus"], changed["lidColor"]), (sue["number"], 2, "Sue", "labelled", None))
        with self.assertRaises(InventoryVersionMismatch):
            updates.update_container_details(UUID(sue["id"]), {"size": "small"}, **scope, expected_version=1)
        self.assertEqual(reads.containers(**scope, query="yellow").total_count, 0)
        self.assertEqual(reads.container_placements(UUID(sue["id"]), **scope).total_count, 0)
        self.assertEqual(reads.containers(**scope, query="books").items, (changed,))
        with self.assertRaises(ValueError):
            reads.containers(**scope, query=" ")
        allowed.clear()
        with self.assertRaises(InventoryNotFound):
            reads.containers(**scope, query="Sue")

    def test_activity_and_explicit_container_confirmation(self):
        group, other, account = (identifier(n) for n in range(900, 903))
        scope = {"account_id": account, "group_id": group}
        allowed = {group, other}
        permissions = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        access = lambda a, g: g in allowed
        permission = lambda a, g, p: p in permissions
        creates = InventoryCreateService(self.engine, check_access=access, check_permission=permission)
        updates = InventoryUpdateService(self.engine, check_access=access, check_permission=permission)
        stock = StockTransferService(self.engine, check_access=access, check_permission=permission)
        reads = InventoryReadService(self.engine, check_access=access)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            initialize_number_sequence(session, historical_next_number=1)
        room = creates.create_location({"name": "Shelf"}, **scope)
        other_room = creates.create_location({"name": "Other shelf"}, **scope)
        item = creates.create_catalogue_item({"name": "Cable"}, **scope)
        box = creates.create_container({"description": "Private text not in activity", "qrStatus": "unlabelled",
                                         "contentsStatus": "unknown", "locationId": room["id"]},
                                        **scope, idempotency_key="box")
        box_id = UUID(box["id"])
        self.assertEqual(box, creates.create_container({"description": "Private text not in activity",
            "qrStatus": "unlabelled", "contentsStatus": "unknown", "locationId": room["id"]},
            **scope, idempotency_key="box"))
        self.assertEqual(reads.activity(**scope).total_count, 4)
        self.assertIsNone(reads.container_confirmation(box_id, **scope))
        self.assertEqual(reads.container_placements(box_id, **scope).total_count, 0)
        self.assertEqual(reads.activity(**scope).total_count, 4)  # reads are not sightings
        with self.assertRaises(ContainerRelocationConflict):
            updates.confirm_container_location(box_id, {"locationId": other_room["id"]},
                                               **scope, expected_version=1, idempotency_key="confirm")
        confirmed = updates.confirm_container_location(box_id, {"locationId": room["id"]},
                                                       **scope, expected_version=1, idempotency_key="confirm")
        self.assertEqual(confirmed["container"]["version"], 2)
        self.assertEqual(confirmed["activity"]["kind"], "physical_confirm")
        self.assertEqual(confirmed["activity"]["actorId"], str(account))
        self.assertEqual(confirmed["activity"]["subjectId"], box["id"])
        self.assertTrue(confirmed["activity"]["occurredAt"].endswith("Z"))
        self.assertEqual(reads.container_confirmation(box_id, **scope), confirmed["activity"])
        self.assertEqual(confirmed, updates.confirm_container_location(box_id, {"locationId": room["id"]},
                                                       **scope, expected_version=1, idempotency_key="confirm"))
        self.assertEqual(reads.activity(**scope).total_count, 5)
        edited = updates.update_container_details(box_id, {"label": "Updated private title"}, **scope,
                                                 expected_version=2)
        self.assertEqual(edited["version"], 3)
        self.assertEqual(reads.container_confirmation(box_id, **scope), confirmed["activity"])
        packed = stock.create_packed_placement(box_id, {"itemId": item["id"], "quantity": 3,
                                                       "notes": "Private stock notes"}, **scope)
        stock.transfer_placement(UUID(packed["id"]), {"quantity": 1, "locationId": room["id"]},
                                 **scope, expected_version=1)
        self.assertEqual(reads.container_confirmation(box_id, **scope), confirmed["activity"])
        moved = updates.relocate_container(box_id, {"locationId": other_room["id"]}, **scope,
                                           expected_version=3, idempotency_key="move")
        self.assertIsNone(reads.container_confirmation(box_id, **scope))
        returned = updates.relocate_container(box_id, {"locationId": room["id"]}, **scope,
                                              expected_version=moved["version"])
        self.assertIsNone(reads.container_confirmation(box_id, **scope))  # away and back
        self.assertEqual(confirmed, updates.confirm_container_location(box_id, {"locationId": room["id"]},
                                                       **scope, expected_version=1, idempotency_key="confirm"))
        self.assertIsNone(reads.container_confirmation(box_id, **scope))  # replay not new sighting
        history = reads.activity(**scope)
        self.assertEqual(history.total_count, 10)
        kinds = [event["kind"] for event in history.items]
        self.assertEqual(kinds.count("physical_confirm"), 1)
        self.assertEqual(kinds.count("move"), 3)
        self.assertEqual(kinds.count("contents_changed"), 1)
        self.assertEqual(kinds.count("metadata_changed"), 1)
        self.assertNotIn("Private", json.dumps(history.items))
        self.assertNotIn("private title", json.dumps(history.items))
        self.assertEqual(reads.activity(**scope, page_size=2).items, history.items[:2])
        item_id = UUID(item["id"])
        item_history = reads.item_activity(item_id, **scope, page_size=2)
        self.assertEqual(item_history.total_count, 3)
        self.assertEqual([row["kind"] for row in item_history.items], ["stock_moved", "stock_added"])
        self.assertEqual([row["kind"] for row in reads.item_activity(item_id, **scope, page=2, page_size=2).items], ["created"])
        self.assertTrue(all(set(row) == {"kind", "occurredAt"} for row in item_history.items))
        updates.update_catalogue_item(item_id, {"name": "Updated private item"}, **scope, expected_version=1)
        self.assertEqual(reads.item_activity(item_id, **scope).items[0]["kind"], "metadata_changed")
        with self.assertRaises(InventoryNotFound):
            reads.item_activity(item_id, account_id=account, group_id=other)
        self.assertEqual(reads.activity(account_id=account, group_id=other).total_count, 0)
        with self.assertRaises(InventoryNotFound):
            reads.container_confirmation(box_id, account_id=account, group_id=other)
        permissions.remove("boxtrack.inventory.update")
        with self.assertRaises(InventoryWriteForbidden):
            updates.confirm_container_location(box_id, {"locationId": room["id"]}, **scope,
                                               expected_version=returned["version"])
        allowed.clear()
        with self.assertRaises(InventoryNotFound):
            reads.activity(**scope)
        with self.assertRaises(InventoryNotFound):
            reads.item_activity(item_id, **scope)
        if self.postgres:
            with self.engine.connect() as connection:
                self.assertEqual(connection.execute(select(func.count()).select_from(InventoryActivity)).scalar_one(), 0)

    def test_confirmation_and_move_compete_and_activity_rolls_back(self):
        group, account, box, first, second = (identifier(n) for n in range(910, 915))
        scope = {"account_id": account, "group_id": group}
        writes = InventoryUpdateService(self.engine, check_access=lambda *_: True,
                                       check_permission=lambda *_: True)
        reads = InventoryReadService(self.engine, check_access=lambda *_: True)
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([Location(group_id=group, id=first, name="First"),
                             Location(group_id=group, id=second, name="Second")])
            session.flush()
            session.add(Container(group_id=group, id=box, number=1, location_id=first))
        self.assertEqual(reads.activity(**scope).total_count, 0)  # no invented imported history
        with patch("services.boxtrack_application.inventory_updates.activity_record",
                   side_effect=RuntimeError("after activity flush")):
            with self.assertRaises(RuntimeError):
                writes.confirm_container_location(box, {"locationId": str(first)}, **scope,
                                                  expected_version=1, idempotency_key="rollback")
        self.assertEqual(reads.container(box, **scope)["version"], 1)
        self.assertEqual(reads.activity(**scope).total_count, 0)
        self.assertIsNone(reads.container_confirmation(box, **scope))
        barrier = Barrier(2, timeout=10)
        def permission(*_):
            barrier.wait()
            return True
        concurrent = InventoryUpdateService(self.engine, check_access=lambda *_: True,
                                           check_permission=permission)
        def run(kind):
            try:
                if kind == "confirm":
                    return concurrent.confirm_container_location(box, {"locationId": str(first)}, **scope,
                        expected_version=1, idempotency_key="rollback")
                return concurrent.relocate_container(box, {"locationId": str(second)}, **scope,
                        expected_version=1, idempotency_key="move")
            except InventoryVersionMismatch:
                return "stale"
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(run, ("confirm", "move")))
        self.assertEqual(results.count("stale"), 1)
        history = reads.activity(**scope)
        self.assertEqual(history.total_count, 1)
        self.assertEqual(reads.container(box, **scope)["version"], 2)
        if history.items[0]["kind"] == "move":
            self.assertIsNone(reads.container_confirmation(box, **scope))
        else:
            self.assertEqual(reads.container_confirmation(box, **scope), history.items[0])
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(len(session.scalars(select(CreationReceipt).where(
                CreationReceipt.group_id == group)).all()), 1)

    def test_invalid_paging_and_search_parameters(self):
        with inventory_session(self.engine, authorized_group_id=A) as session:
            reader = InventoryReader(session)
            for page, size in ((0, 50), (-1, 50), (1, 0), (1, 201), (True, 50), (1, 1.5)):
                with self.subTest(page=page, page_size=size), self.assertRaises(ValueError):
                    reader.locations(page=page, page_size=size)
                with self.assertRaises(ValueError):
                    reader.search("item", page=page, page_size=size)
            for query in ("", "   ", "x" * 201, None):
                with self.subTest(query=query), self.assertRaises(ValueError):
                    reader.search(query)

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
        )
        for kind, candidate in candidates:
            with self.subTest(model=type(candidate).__name__, constraint=kind):
                def insert_candidate():
                    with inventory_session(self.engine, authorized_group_id=A) as session:
                        session.add(candidate)
                        session.flush()

                self.assert_constraint_violation(insert_candidate, kind=kind)

        # The exact adapter now rejects negative binds before SQL; bypass
        # only the adapter with scoped raw SQL to retain the database CHECK
        # regression (not a weaker assertion against Python validation).
        def negative_quantity():
            with inventory_session(self.engine, authorized_group_id=A) as session:
                predicate = "group_id=CAST(:group AS uuid)" if self.postgres else "group_id=:group"
                value = str(A) if self.postgres else A.hex
                session.execute(text("UPDATE boxtrack_inventory.placements SET quantity=-1 WHERE " + predicate),
                                {"group": value})
        self.assert_constraint_violation(negative_quantity, kind="check")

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
            self.assertEqual(len(InventoryReader(session).locations().items), 1)

    def test_postgres_rls_extra_defense(self):
        if not self.postgres:
            self.skipTest("MariaDB does not implement PostgreSQL RLS")
        with self.engine.connect() as conn:
            self.assertEqual(conn.execute(text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")).one(), (False, False))
            protected = set(conn.execute(text(
                "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid "
                "WHERE n.nspname='boxtrack_inventory' AND relrowsecurity AND relforcerowsecurity"
            )).scalars())
            self.assertEqual(len(protected), 45)
            self.assertIn("setting_values", protected)  # 0042
            self.assertIn("household_settings", protected)  # 0040
            self.assertIn("segment_detail_changes", protected)  # 0039
            self.assertTrue({"type_detail_definitions", "placement_detail_values", "type_barcodes"} <= protected)  # 0038
            self.assertTrue({"packing_session_boxes", "container_packing_states"} <= protected)  # 0037
            self.assertTrue({"production_cost_events", "production_cost_outputs"} <= protected)
            self.assertTrue({"packing_cost_additions", "packing_cost_undos"} <= protected)
            self.assertIn("material_cost_destinations", protected)
            self.assertTrue({"material_cost_operations", "material_cost_debits"} <= protected)
            self.assertTrue({"cost_household_modes", "stock_acquisitions",
                             "placement_cost_states", "placement_cost_components"} <= protected)
            self.assertIn("quantity_household_modes", protected)
            self.assertNotIn("quantity_contract_gate", protected)  # global singleton has no tenant data
            self.assertNotIn("barcode_lookup_cache", protected)  # 0041: the instance's, with no tenant data either
            self.assertNotIn("setting_types", protected)  # 0042: declared in the code
            self.assertTrue({"production_events", "production_inputs", "production_outputs"} <= protected)
            self.assertTrue({"production_recipes", "recipe_revisions", "recipe_components"} <= protected)
            self.assertTrue({"individual_assets", "asset_purchases", "warranty_policies", "purchase_warranty_snapshots", "stock_lots"} <= protected)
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
            from services.boxtrack_persistence.models import RecentView
            self.assertEqual(conn.execute(select(func.count()).select_from(RecentView)).scalar_one(), 0)
            self.assertEqual(conn.execute(select(func.count()).select_from(Location)).scalar_one(), 0)

    # --- Phase 3b-1: multi-box packing sessions (#215) -------------------------

    def _packing_fixture(self, boxes=2, *, names=None):
        """Unique household with boxes, a loose location and one item."""
        from uuid6 import uuid7
        from services.boxtrack_application.packing_sessions import PackingSessionService
        group, alex, brian, item, room = (uuid7() for _ in range(5))
        box_ids = [uuid7() for _ in range(boxes)]
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add_all([CatalogueItem(group_id=group, id=item, name="Blanket"),
                             Location(group_id=group, id=room, name="Hall closet"),
                             *[Container(group_id=group, id=box, number=40 + n) for n, box in enumerate(box_ids)]])
        known = names if names is not None else {alex: "Alex", brian: "Brian"}
        allow = dict(check_access=lambda *_: True, check_permission=lambda *_: True)
        sessions = PackingSessionService(self.engine, display_names=lambda ids: {i: known[i] for i in ids if i in known},
                                         **allow)
        stock = StockTransferService(self.engine, **allow)
        return group, alex, brian, item, room, box_ids, sessions, stock

    def _placements(self, group, item):
        with inventory_session(self.engine, authorized_group_id=group) as session:
            return {row.id: (row.container_id, row.location_id, int(row.quantity), row.version)
                    for row in session.scalars(select(Placement).where(Placement.group_id == group,
                                                                       Placement.item_id == item))}

    def _additions(self, group, account, session_id):
        from services.boxtrack_application.packing_history import list_additions
        with inventory_session(self.engine, authorized_group_id=group) as session:
            return list_additions(session, group_id=group, account_id=account, session_id=session_id,
                                  page=1, page_size=50).items

    def _undo(self, stock, group, account, session_id, addition, key):
        return stock.undo_packing_addition(UUID(addition["id"]), {"packingSessionId": session_id},
                                           group_id=group, account_id=account, idempotency_key=key)

    def test_packing_session_partner_scenario(self):
        """Acceptance 1: A adds to 43; B moves it to 44; A's undo refused; B sets aside and undoes."""
        group, alex, brian, item, room, (b43, b44), sessions, stock = self._packing_fixture()
        a = {"group_id": group, "account_id": alex}
        b = {"group_id": group, "account_id": brian}
        a_session = sessions.open(b43, None, **a)["sessionId"]
        b_session = sessions.open(b43, None, **b)["sessionId"]
        b_view = sessions.open(b44, UUID(b_session), **b)
        self.assertEqual(b_view["sessionId"], b_session)  # opening another box keeps the session
        added = stock.create_packed_placement(b43, {"itemId": str(item), "quantity": 1,
            "packingSessionId": a_session}, **a, idempotency_key="a-add")
        a_addition = self._additions(group, alex, UUID(a_session))[0]
        self.assertEqual(a_addition["kind"], "acquire")
        # B sees it (shared contents) and both packers on 43.
        reads = InventoryReadService(self.engine, check_access=lambda *_: True)
        self.assertEqual([r["placement"]["id"] for r in reads.container_stock(b43, **b).items], [added["id"]])
        box43 = next(entry for entry in sessions.get(**b)["boxes"] if entry["box"]["id"] == str(b43))
        self.assertEqual(box43["state"], "packing")
        self.assertEqual({p["displayName"] for p in box43["packingBy"]}, {"Alex", "Brian"})
        # B moves it into 44 (open in B's session): recorded as a transfer into 44.
        stock.transfer_placement(UUID(added["id"]), {"quantity": 1, "containerId": str(b44),
            "packingSessionId": b_session}, **b, expected_version=added["version"], idempotency_key="b-move")
        b_move = self._additions(group, brian, UUID(b_session))[0]
        self.assertEqual(b_move["kind"], "transfer")
        with self.assertRaisesRegex(StockConflict, "Stock changed"):
            self._undo(stock, group, alex, a_session, a_addition, "a-undo")
        self.assertEqual(sum(q for _, _, q, _ in self._placements(group, item).values()), 1)
        # B sets aside to the area (a loose location): transfer_out of open box 44.
        before = self._placements(group, item)[UUID(added["id"])]
        stock.transfer_placement(UUID(added["id"]), {"quantity": 1, "locationId": str(room),
            "packingSessionId": b_session}, **b, expected_version=before[3], idempotency_key="b-aside")
        aside = self._additions(group, brian, UUID(b_session))[0]
        self.assertEqual(aside["kind"], "transfer_out")
        self.assertEqual(self._placements(group, item)[UUID(added["id"])][:3], (None, room, 1))
        self._undo(stock, group, brian, b_session, aside, "b-undo-aside")
        restored = self._placements(group, item)[UUID(added["id"])]
        self.assertEqual(restored[:3], (b44, None, 1))
        self.assertEqual(restored[3], before[3] + 2)  # versions never roll back
        self.assertEqual(sum(q for _, _, q, _ in self._placements(group, item).values()), 1)
        self.assertIsNotNone(self._additions(group, brian, UUID(b_session))[0]["undoneAt"])

    def test_packing_session_close_implicit_reopen_and_empty(self):
        """Acceptance 2 (decision 2): a save into a closed box reopens it; emptied clears Closed."""
        from services.boxtrack_persistence.models import ContainerPackingState, InventoryActivity
        group, alex, brian, item, room, (b43, b44), sessions, stock = self._packing_fixture()
        a = {"group_id": group, "account_id": alex}
        b = {"group_id": group, "account_id": brian}
        b_session = sessions.open(b43, None, **b)["sessionId"]
        first = stock.create_packed_placement(b43, {"itemId": str(item), "quantity": 2,
            "packingSessionId": b_session}, **b, idempotency_key="b-first")
        closed_view = sessions.close(b43, None, **a)  # A has no session; closes B's open box
        self.assertEqual(closed_view["sessionId"], None)
        b_box = sessions.get(**b)["boxes"][0]
        self.assertEqual((b_box["state"], b_box["closed"]["byName"]), ("closed", "Alex"))
        self.assertEqual([p["displayName"] for p in b_box["packingBy"]], ["Brian"])
        with inventory_session(self.engine, authorized_group_id=group) as session:
            stamp = session.get(ContainerPackingState, (group, b43)).closed_at_ms
        sessions.close(b43, None, **a)  # already closed: state unchanged
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.get(ContainerPackingState, (group, b43)).closed_at_ms, stamp)
        # B's next session write succeeds and implicitly reopens, recorded as B.
        stock.create_packed_placement(b43, {"itemId": str(item), "quantity": 1,
            "packingSessionId": b_session}, **b, idempotency_key="b-second")
        self.assertEqual(sessions.get(**b)["boxes"][0]["state"], "packing")
        with inventory_session(self.engine, authorized_group_id=group) as session:
            events = session.scalars(select(InventoryActivity).where(
                InventoryActivity.group_id == group, InventoryActivity.kind == "packing_state",
                InventoryActivity.subject_id == b43).order_by(InventoryActivity.occurred_at_ms, InventoryActivity.id)).all()
            self.assertEqual([(e.details["operation"], e.details["reason"], e.actor_id) for e in events],
                             [("close", "manual", alex), ("reopen", "stock_added", brian)])
        # Ordinary (no session) writes reopen too.
        sessions.close(b43, UUID(b_session), **b)  # last open box: ends B's session
        self.assertIsNone(sessions.get(**b)["sessionId"])
        self.assertEqual(sessions.packing_state(b43, **a)["state"], "closed")
        stock.create_packed_placement(b43, {"itemId": str(item), "quantity": 1}, **a)
        self.assertEqual(sessions.packing_state(b43, **a)["state"], "open")
        # A box whose positive placements reach zero is Empty, not Closed.
        sessions.close(b43, None, **a)
        for row_id, (box, _, quantity, version) in self._placements(group, item).items():
            if box == b43:
                stock.transfer_placement(row_id, {"quantity": quantity, "locationId": str(room)}, **a,
                                         expected_version=version)
        self.assertEqual((sessions.packing_state(b43, **a)["state"], sessions.packing_state(b43, **a)["closed"]), ("empty", None))
        # Consuming the last stock clears Closed as well.
        placed = stock.create_packed_placement(b44, {"itemId": str(item), "quantity": 1}, **a)
        sessions.close(b44, None, **a)
        stock.consume_placement(UUID(placed["id"]), {"quantity": 1}, **a, expected_version=placed["version"],
                                idempotency_key="consume")
        self.assertEqual(sessions.packing_state(b44, **a)["state"], "empty")
        self.assertEqual(first["containerId"] if "containerId" in first else str(b43), str(b43))

    def test_packing_session_switch_undo_scope_and_bound(self):
        """Acceptance 3 plus the 200 defensive bound."""
        from services.boxtrack_application.packing_states import PackingSessionConflict, OPEN_BOX_BOUND
        group, alex, _, item, room, boxes, sessions, stock = self._packing_fixture(OPEN_BOX_BOUND + 1)
        a = {"group_id": group, "account_id": alex}
        b43, b44 = boxes[0], boxes[1]
        token = sessions.open(b43, None, **a)["sessionId"]
        self.assertEqual(sessions.open(b44, UUID(token), **a)["sessionId"], token)
        view = sessions.set_active(b43, UUID(token), **a)
        self.assertEqual((view["sessionId"], view["activeBoxId"]), (token, str(b43)))
        self.assertEqual([e["box"]["id"] for e in view["boxes"]], [str(b43), str(b44)])
        with self.assertRaises(PackingSessionConflict) as stale:
            sessions.set_active(b44, boxes[2], **a)
        self.assertEqual(stale.exception.reason, "session_changed")
        with self.assertRaises(PackingSessionConflict) as not_open:
            sessions.set_active(boxes[2], UUID(token), **a)
        self.assertEqual(not_open.exception.reason, "box_not_open")
        # Writes into any open box (not only the active one); undo works there.
        into44 = stock.create_packed_placement(b44, {"itemId": str(item), "quantity": 1,
            "packingSessionId": token}, **a, idempotency_key="into-44")
        self._undo(stock, group, alex, token, self._additions(group, alex, UUID(token))[0], "undo-44")
        with self.assertRaises(PackingSessionConflict) as closed_box:
            stock.create_packed_placement(boxes[2], {"itemId": str(item), "quantity": 1,
                "packingSessionId": token}, **a, idempotency_key="not-open")
        self.assertEqual(closed_box.exception.reason, "box_not_open")
        # Undo of an addition whose box was closed is refused.
        stock.create_packed_placement(b43, {"itemId": str(item), "quantity": 1,
            "packingSessionId": token}, **a, idempotency_key="into-43")
        addition = self._additions(group, alex, UUID(token))[0]
        view = sessions.close(b43, UUID(token), **a)
        self.assertEqual((view["sessionId"], view["activeBoxId"]), (token, str(b44)))
        with self.assertRaises(StockConflict):
            self._undo(stock, group, alex, token, addition, "undo-closed")
        # Area: same-household location, cleared with null.
        self.assertEqual(sessions.set_area(room, UUID(token), **a)["area"]["name"], "Hall closet")
        self.assertIsNone(sessions.set_area(None, UUID(token), **a)["area"])
        # Defensive bound: 200 open boxes per session, never a product rule.
        for box in boxes[2:OPEN_BOX_BOUND]:
            sessions.open(box, UUID(token), **a)
        sessions.open(b43, UUID(token), **a)  # reopening a closed session box counts toward the bound
        self.assertEqual(len(sessions.get(**a)["boxes"]), OPEN_BOX_BOUND)
        with self.assertRaises(PackingSessionConflict) as bound:
            sessions.open(boxes[OPEN_BOX_BOUND], UUID(token), **a)
        self.assertEqual(bound.exception.reason, "open_box_bound")
        finished = sessions.finish(UUID(token), True, **a)
        self.assertEqual(finished, {"sessionId": None, "area": None, "activeBoxId": None, "boxes": []})
        self.assertEqual(sessions.packing_state(boxes[5], **a)["state"], "closed")
        self.assertEqual(into44["quantity"], 1)

    def test_packing_session_legacy_one_box_compatibility(self):
        """Acceptance 4: a legacy-started session keeps exact one-box behaviour."""
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import PackingContinuation, PackingSessionBox
        group, alex, _, item, room, (b43, b44), sessions, stock = self._packing_fixture()
        a = {"group_id": group, "account_id": alex}
        token = uuid7()
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add(PackingContinuation(group_id=group, account_id=alex, session_id=token, container_id=b43))
        view = sessions.get(**a)
        self.assertEqual((view["sessionId"], view["activeBoxId"]), (str(token), str(b43)))
        self.assertEqual([(e["box"]["id"], e["openedAt"]) for e in view["boxes"]], [(str(b43), None)])
        body = {"itemId": str(item), "quantity": 1, "packingSessionId": str(token)}
        with self.assertRaises(StockConflict):
            stock.create_packed_placement(b44, body, **a, idempotency_key="legacy-other-box")
        stock.create_packed_placement(b43, body, **a, idempotency_key="legacy-active-box")
        # Opening a second box materializes the active one and keeps the session.
        self.assertEqual(len(sessions.open(b44, token, **a)["boxes"]), 2)
        # A legacy switch (new session id) makes the old session's rows history.
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.get(PackingContinuation, (group, alex)).session_id = uuid7()
        view = sessions.get(**a)  # only the active box (44) of the new session is open
        self.assertEqual([e["box"]["id"] for e in view["boxes"]], [str(b44)])
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(PackingSessionBox).where(
                PackingSessionBox.group_id == group, PackingSessionBox.session_id == token)), 2)
        self.assertEqual(sessions.packing_state(b43, **a)["state"], "open")  # has stock, no longer packing
        self.assertEqual(sessions.packing_state(b44, **a)["state"], "packing")
        # Box reads stay exactly the existing versioned records (Amendment 2).
        plain = InventoryReadService(self.engine, check_access=lambda *_: True)
        self.assertNotIn("state", plain.container(b43, **a))
        self.assertTrue(all("state" not in box for box in plain.containers(**a).items))

    def test_packing_session_household_isolation_and_rls(self):
        """Acceptance 5: session boxes and box states are household-scoped."""
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import ContainerPackingState, PackingSessionBox
        group, alex, _, item, room, (b43, _b44), sessions, stock = self._packing_fixture()
        other = uuid7()
        a = {"group_id": group, "account_id": alex}
        sessions.open(b43, None, **a)
        sessions.open(_b44, UUID(sessions.get(**a)["sessionId"]), **a)
        sessions.close(b43, UUID(sessions.get(**a)["sessionId"]), **a)
        if self.postgres:
            # Forced RLS hides another household's rows even when selected explicitly.
            # (MariaDB relies on the explicit service predicates checked below.)
            with inventory_session(self.engine, authorized_group_id=other) as session:
                self.assertEqual(session.scalars(select(ContainerPackingState).where(
                    ContainerPackingState.group_id == group)).all(), [])
                self.assertEqual(session.scalars(select(PackingSessionBox).where(
                    PackingSessionBox.group_id == group)).all(), [])
        with self.assertRaises(InventoryNotFound):
            sessions.packing_state(b43, group_id=other, account_id=alex)
        self.assertEqual(sessions.packing_states([b43, _b44], group_id=other, account_id=alex), [])
        self.assertEqual(sessions.get(group_id=other, account_id=alex)["boxes"], [])
        with self.assertRaises(InventoryNotFound):
            sessions.close(b43, None, group_id=other, account_id=alex)
        if self.postgres:
            with self.assertRaises(DBAPIError):
                with inventory_session(self.engine, authorized_group_id=other) as session:
                    session.add(ContainerPackingState(group_id=group, container_id=b43, closed_at_ms=1,
                                                      closed_by_account_id=alex))
                    session.flush()
        # Session boxes are visible to the household (who is packing).
        with inventory_session(self.engine, authorized_group_id=group) as session:
            self.assertEqual(len(session.scalars(select(PackingSessionBox).where(
                PackingSessionBox.group_id == group)).all()), 2)

    def test_packing_session_writes_require_permission(self):
        from services.boxtrack_application.packing_sessions import PackingSessionService
        group, alex, _, item, room, (b43, _b44), _sessions, _stock = self._packing_fixture()
        denied = PackingSessionService(self.engine, check_access=lambda *_: True,
                                       check_permission=lambda *_: False, display_names=lambda ids: {})
        self.assertEqual(denied.get(group_id=group, account_id=alex)["boxes"], [])
        for call in (lambda: denied.open(b43, None, group_id=group, account_id=alex),
                     lambda: denied.close(b43, None, group_id=group, account_id=alex),
                     lambda: denied.reopen(b43, None, group_id=group, account_id=alex),
                     lambda: denied.finish(None, True, group_id=group, account_id=alex)):
            with self.assertRaises(InventoryWriteForbidden):
                call()
        hidden = PackingSessionService(self.engine, check_access=lambda *_: False,
                                       check_permission=lambda *_: True, display_names=lambda ids: {})
        for call in (lambda: hidden.get(group_id=group, account_id=alex),
                     lambda: hidden.packing_state(b43, group_id=group, account_id=alex),
                     lambda: hidden.packing_states([b43], group_id=group, account_id=alex)):
            with self.assertRaises(InventoryNotFound):
                call()
        # Reads need only area access, not write permission.
        self.assertEqual(denied.packing_state(b43, group_id=group, account_id=alex)["state"], "empty")

    def test_inventory_export_household_scope_and_classification(self):
        """Acceptance 8 (decision 5): export includes container_packing_states, excludes session tables."""
        import tempfile
        import zipfile as zf
        from services.boxtrack_persistence.inventory_export import (
            InventoryExportError, capture, write_archive, verify_archive, EXCLUDED_TABLES, EXPORTED_TABLES)
        group, alex, _, item, room, (b43, b44), sessions, stock = self._packing_fixture()
        a = {"group_id": group, "account_id": alex}
        token = sessions.open(b43, None, **a)["sessionId"]
        stock.create_packed_placement(b43, {"itemId": str(item), "quantity": 3, "packingSessionId": token},
                                      **a, idempotency_key="export-add")
        sessions.close(b44, UUID(token), **a)
        snapshot = capture(self.engine, group)
        self.assertEqual(set(snapshot["tables"]), set(EXPORTED_TABLES))
        self.assertEqual([row["container_id"] for row in snapshot["tables"]["container_packing_states"]], [b44])
        self.assertEqual(len(snapshot["tables"]["placements"]), 1)
        self.assertEqual(len(snapshot["tables"]["containers"]), 2)
        self.assertTrue({"packing_continuations", "packing_session_boxes"} <= set(EXCLUDED_TABLES))
        self.assertTrue(all(row["group_id"] == group for rows in snapshot["tables"].values() for row in rows))
        with tempfile.TemporaryDirectory() as directory:
            path = write_archive(snapshot, f"{directory}/out")
            self.assertEqual(oct(os.stat(path).st_mode & 0o777), "0o600")
            self.assertEqual(oct(os.stat(f"{directory}/out").st_mode & 0o777), "0o700")
            manifest = verify_archive(path)
            self.assertEqual(manifest["tableCounts"]["container_packing_states"], 1)
            self.assertNotIn("packing_session_boxes", manifest["tableCounts"])
            self.assertIn("packing_session_boxes", manifest["excludedTables"])
            tampered = f"{directory}/tampered.zip"
            with zf.ZipFile(path) as source, zf.ZipFile(tampered, "w") as target:
                for name in source.namelist():
                    data = source.read(name)
                    target.writestr(name, data.replace(b'"quantity"', b'"Quantity"') if name == "tables/placements.json" else data)
            with self.assertRaisesRegex(InventoryExportError, "Checksum"):
                verify_archive(tampered)
        with self.assertRaisesRegex(InventoryExportError, "must be at"):
            capture(self.engine, group, expected_revision="0036_production_cost")
        # Fail closed on any unclassified table.
        with self.engine.begin() as conn:
            conn.execute(text("CREATE TABLE boxtrack_inventory.unclassified_fixture (id integer PRIMARY KEY)"))
        try:
            with self.assertRaisesRegex(InventoryExportError, "unclassified_fixture"):
                capture(self.engine, group)
        finally:
            with self.engine.begin() as conn:
                conn.execute(text("DROP TABLE boxtrack_inventory.unclassified_fixture"))

    def test_packing_session_close_races_add_without_deadlock(self):
        """Lock order (continuation -> session boxes -> placements -> box state) under contention."""
        from services.boxtrack_persistence.models import ContainerPackingState
        group, alex, brian, item, room, (b43, b44), sessions, stock = self._packing_fixture()
        a = {"group_id": group, "account_id": alex}
        b = {"group_id": group, "account_id": brian}
        token = UUID(sessions.open(b43, None, **b)["sessionId"])
        sessions.open(b44, token, **b)
        for attempt in range(6):
            barrier = Barrier(2)
            def close():
                barrier.wait()
                return sessions.close(b43, None, **a)
            def add():
                barrier.wait()
                return stock.create_packed_placement(b43, {"itemId": str(item), "quantity": 1,
                    "packingSessionId": str(token)}, **b, idempotency_key=f"race-{attempt}")
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = [pool.submit(close), pool.submit(add)]
                for future in results:
                    future.result(timeout=30)  # neither may fail or deadlock
            with inventory_session(self.engine, authorized_group_id=group) as session:
                state = session.get(ContainerPackingState, (group, b43))
            self.assertIn(sessions.packing_state(b43, **a)["state"], ("closed", "packing"))
            self.assertEqual(sessions.packing_state(b43, **a)["state"] == "closed", state is not None)
            sessions.reopen(b43, None, **a)
        self.assertEqual(sum(q for _, _, q, _ in self._placements(group, item).values()), 6)

    def test_packing_state_reads_share_the_session_projection(self):
        """Amendment 2: per-box and batch reads use the same projection as GET packing-session."""
        from uuid6 import uuid7
        from services.boxtrack_application.packing_sessions import MAX_STATE_BATCH
        group, alex, brian, item, room, (b43, b44), sessions, stock = self._packing_fixture()
        a = {"group_id": group, "account_id": alex}
        b = {"group_id": group, "account_id": brian}
        token = UUID(sessions.open(b43, None, **a)["sessionId"])
        sessions.open(b44, token, **a)
        b_token = UUID(sessions.open(b43, None, **b)["sessionId"])
        stock.create_packed_placement(b43, {"itemId": str(item), "quantity": 1}, **a)
        sessions.close(b44, b_token, **b)  # Brian closes 44; it stays open in Alex's session
        for entry in sessions.get(**a)["boxes"]:
            per_box = sessions.packing_state(UUID(entry["box"]["id"]), **a)
            self.assertEqual(per_box, {"containerId": entry["box"]["id"],
                                       **{k: v for k, v in entry.items() if k not in ("box", "openedAt")}})
        # Batch: request order, duplicates once, unknown and foreign IDs omitted.
        foreign_box = self._packing_fixture()[5][0]  # a box in another household
        batch = sessions.packing_states([b44, uuid7(), b43, b44, foreign_box], **a)
        self.assertEqual([state["containerId"] for state in batch], [str(b44), str(b43)])
        self.assertEqual(batch, [sessions.packing_state(b44, **a), sessions.packing_state(b43, **a)])
        self.assertEqual(batch[1]["state"], "packing")
        self.assertEqual({p["displayName"] for p in batch[1]["packingBy"]}, {"Alex", "Brian"})
        self.assertEqual((batch[0]["state"], batch[0]["closed"]["byName"]), ("closed", "Brian"))
        for size in (0, MAX_STATE_BATCH + 1):
            with self.assertRaises(ValueError):
                sessions.packing_states([b43] * size, **a)
        self.assertEqual(len(sessions.packing_states([b43] * MAX_STATE_BATCH, **a)), 1)
        with self.assertRaises(InventoryNotFound):
            sessions.packing_state(uuid7(), **a)
        with self.assertRaises(InventoryNotFound):
            sessions.packing_state(foreign_box, **a)

    # --- Phase 3b-1b: box counts and history box/category (#215 Amendment 3) ----

    def _three_reads(self, sessions, box, **scope):
        """Per-box, batch and session entry for one box; all three must agree."""
        per_box = sessions.packing_state(box, **scope)
        self.assertEqual(sessions.packing_states([box], **scope), [per_box])
        entry = next((e for e in sessions.get(**scope)["boxes"] if e["box"]["id"] == str(box)), None)
        if entry is not None:
            self.assertEqual({"containerId": str(box), **{k: v for k, v in entry.items() if k not in ("box", "openedAt")}},
                             per_box)
        return per_box

    def test_packing_counts_mixed_count_and_measured_stock(self):
        """itemKinds counts distinct items; countedUnits sums count units only, never measured."""
        from decimal import Decimal
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_application.packing_sessions import PackingSessionService
        from services.boxtrack_persistence.models import QuantityContractGate, QuantityHouseholdMode
        group, alex, towel, sheet, flour, full, empty = (uuid7() for _ in range(7))
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(QuantityHouseholdMode(group_id=group, minimum_contract=2))
        with inventory_session(self.engine, authorized_group_id=group, quantity_contract=2) as session:
            session.add_all([CatalogueItem(group_id=group, id=towel, name="Towel"),
                             CatalogueItem(group_id=group, id=sheet, name="Sheet"),
                             CatalogueItem(group_id=group, id=flour, name="Flour", quantity_unit="g", measured_contract=2),
                             Container(group_id=group, id=full, number=1), Container(group_id=group, id=empty, number=2)])
            session.flush()
            session.add_all([Placement(group_id=group, id=uuid7(), item_id=towel, container_id=full, quantity=3),
                             Placement(group_id=group, id=uuid7(), item_id=towel, container_id=full, quantity=2),
                             Placement(group_id=group, id=uuid7(), item_id=sheet, container_id=full, quantity=4),
                             Placement(group_id=group, id=uuid7(), item_id=flour, container_id=full,
                                       quantity=Decimal("250.5"), quantity_unit="g")])
        sessions = PackingSessionService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: True,
                                         display_names=lambda ids: {}, canonical_quantities=True)
        a = {"group_id": group, "account_id": alex}
        token = UUID(sessions.open(full, None, **a)["sessionId"])
        sessions.open(empty, token, **a)
        state = self._three_reads(sessions, full, **a)
        self.assertEqual((state["itemKinds"], state["countedUnits"]), (3, 9))  # 250.5 g is never summed
        self.assertEqual(type(state["countedUnits"]), int)
        nothing = self._three_reads(sessions, empty, **a)
        self.assertEqual((nothing["state"], nothing["itemKinds"], nothing["countedUnits"]), ("packing", 0, 0))
        # Measured-only box: kinds counted, units stay 0.
        with inventory_session(self.engine, authorized_group_id=group, quantity_contract=2) as session:
            session.execute(delete(Placement).where(Placement.group_id == group, Placement.item_id != flour))
        measured_only = self._three_reads(sessions, full, **a)
        self.assertEqual((measured_only["itemKinds"], measured_only["countedUnits"]), (1, 0))

    def test_packing_counts_follow_transfer_out_and_all_reads_agree(self):
        from uuid6 import uuid7
        group, alex, _, item, room, (b43, b44), sessions, stock = self._packing_fixture()
        a = {"group_id": group, "account_id": alex}
        second = uuid7()
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.add(CatalogueItem(group_id=group, id=second, name="Pillow"))
        self.assertEqual(self._three_reads(sessions, b43, **a)["itemKinds"], 0)  # no session yet
        token = sessions.open(b43, None, **a)["sessionId"]
        blankets = stock.create_packed_placement(b43, {"itemId": str(item), "quantity": 3,
            "packingSessionId": token}, **a, idempotency_key="count-a")
        pillows = stock.create_packed_placement(b43, {"itemId": str(second), "quantity": 2,
            "packingSessionId": token}, **a, idempotency_key="count-b")
        counts = lambda: (lambda s: (s["state"], s["itemKinds"], s["countedUnits"]))(self._three_reads(sessions, b43, **a))
        self.assertEqual(counts(), ("packing", 2, 5))
        stock.transfer_placement(UUID(blankets["id"]), {"quantity": 1, "locationId": str(room),
            "packingSessionId": token}, **a, expected_version=blankets["version"], idempotency_key="out-1")
        self.assertEqual(counts(), ("packing", 2, 4))
        stock.transfer_placement(UUID(pillows["id"]), {"quantity": 2, "containerId": str(b44)},
                                 **a, expected_version=pillows["version"])
        self.assertEqual(counts(), ("packing", 1, 2))
        self.assertEqual(self._three_reads(sessions, b44, **a)["countedUnits"], 2)
        # Batch read returns the same records for several boxes.
        self.assertEqual(sessions.packing_states([b43, b44], **a),
                         [sessions.packing_state(b43, **a), sessions.packing_state(b44, **a)])

    def test_packing_history_box_and_category(self):
        """History containerId: destination for acquire/transfer, source for transfer_out; current category."""
        from services.boxtrack_persistence.models import PackingAddition
        group, alex, brian, item, room, (b43, b44), sessions, stock = self._packing_fixture()
        a = {"group_id": group, "account_id": alex}
        token = sessions.open(b43, None, **a)["sessionId"]
        sessions.open(b44, UUID(token), **a)
        placed = stock.create_packed_placement(b43, {"itemId": str(item), "quantity": 2,
            "packingSessionId": token}, **a, idempotency_key="h-acquire")
        sessions.close(b44, UUID(token), **a)  # 44 leaves the session: moving 43 -> 44 is transfer_out of 43
        stock.transfer_placement(UUID(placed["id"]), {"quantity": 1, "containerId": str(b44),
            "packingSessionId": token}, **a, expected_version=placed["version"], idempotency_key="h-out")
        sessions.open(b44, UUID(token), **a)
        moved = next(p for p, (box, _, _, _) in self._placements(group, item).items() if box == b44)
        version = self._placements(group, item)[moved][3]
        stock.transfer_placement(moved, {"quantity": 1, "containerId": str(b43), "packingSessionId": token},
                                 **a, expected_version=version, idempotency_key="h-in")
        history = self._additions(group, alex, UUID(token))
        self.assertEqual([(h["kind"], h["containerId"], h["itemCategory"]) for h in history],
                         [("transfer", str(b43), None), ("transfer_out", str(b43), None), ("acquire", str(b43), None)])
        # Receipts and snapshots stay internal.
        self.assertEqual(set(history[0]), {"id", "kind", "itemId", "itemName", "quantity", "occurredAt", "undoneAt",
                                           "containerId", "itemCategory"})
        # Destination of an ordinary transfer into 44 while 44 is open.
        again = stock.create_packed_placement(b44, {"itemId": str(item), "quantity": 1,
            "packingSessionId": token}, **a, idempotency_key="h-acquire-44")
        self.assertEqual(self._additions(group, alex, UUID(token))[0]["containerId"], str(b44))
        # The category is the item's current one.
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.get(CatalogueItem, (group, item)).category = "Linens"
        self.assertEqual({h["itemCategory"] for h in self._additions(group, alex, UUID(token))}, {"Linens"})
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.get(CatalogueItem, (group, item)).category = "Bedding"
        self.assertEqual({h["itemCategory"] for h in self._additions(group, alex, UUID(token))}, {"Bedding"})
        # Account privacy unchanged: another account sees none of Alex's history.
        self.assertEqual(self._additions(group, brian, UUID(token)), ())
        if self.postgres:
            from services.boxtrack_application.packing_history import scope_history
            with inventory_session(self.engine, authorized_group_id=group) as session:
                scope_history(session, brian)
                self.assertEqual(session.scalars(select(PackingAddition).where(
                    PackingAddition.account_id == alex)).all(), [])
        self.assertEqual(again["quantity"], 1)

    # --- Phase 6a: Type details, barcodes, display grouping (#178) ---------------

    COLOURS = [{"key": "white", "label": "White"}, {"key": "black", "label": "Black"}, {"key": "red", "label": "Red"}]

    def _detail_fixture(self, group=None, ids=None):
        """A household with one Type whose definitions were added out of order."""
        from types import SimpleNamespace
        from uuid6 import uuid7
        from services.boxtrack_application.detail_writes import DetailWriteService
        from services.boxtrack_application.type_detail_rules import new_definition
        f = SimpleNamespace(group=group or uuid7(), account=uuid7())
        f.item, f.room, f.box, f.other_box = ids or (uuid7() for _ in range(4))
        f.scope = {"group_id": f.group, "account_id": f.account}
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add_all([CatalogueItem(group_id=f.group, id=f.item, name="USB-C cable", upc="000123"),
                             Location(group_id=f.group, id=f.room, name="Closet"),
                             Container(group_id=f.group, id=f.box, number=1), Container(group_id=f.group, id=f.other_box, number=2)])
            session.flush()
            define = lambda **fields: new_definition(session, group_id=f.group, type_id=f.item, **fields).id
            f.colour = define(key="colour", label="Colour", kind="choice_single", options=self.COLOURS, splits_display=True, position=1)
            f.length = define(key="length", label="Length", kind="number", unit="'", splits_display=True, position=0)
            f.note = define(key="remark", label="Remark", kind="long_text", position=2)
        allow = dict(check_access=lambda a, g: g == f.group, check_permission=lambda *_: True)
        f.reads = InventoryReadService(self.engine, check_access=allow["check_access"], type_details=True)
        f.stock = StockTransferService(self.engine, **allow)
        f.updates = InventoryUpdateService(self.engine, **allow)
        f.writes = DetailWriteService(self.engine, **allow)
        return f

    def _record(self, f, placement, **values):
        """Record values directly, without a version; `values` are named after fixture definitions."""
        from services.boxtrack_application.type_detail_rules import value_fields
        from services.boxtrack_persistence.models import PlacementDetailValue, TypeDetailDefinition
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            for name, value in values.items():
                definition = session.get(TypeDetailDefinition, (f.group, getattr(f, name)))
                session.merge(PlacementDetailValue(group_id=f.group, placement_id=placement, **value_fields(definition, value)))

    def _segment(self, f, quantity=1, *, box=None, room=None, columns=None, **values):
        from uuid6 import uuid7
        placement = uuid7()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(Placement(**{"group_id": f.group, "id": placement, "item_id": f.item, "quantity": quantity,
                                     "container_id": box or (None if room else f.box), "location_id": room, **(columns or {})}))
        self._record(f, placement, **values)
        return placement

    def test_type_barcode_backfill_uses_the_exact_read_rule(self):
        from services.boxtrack_persistence.models import TypeBarcode
        first, second = self.LEGACY_UPC
        expected = {first: {(972, "000123450"), (973, "000123450"), (974, "7"), (975, "1" * 64)},
                    second: {(972, "000123450"), (973, "999")}}
        for group, codes in self.LEGACY_UPC.items():
            with inventory_session(self.engine, authorized_group_id=group) as session:
                rows = session.scalars(select(TypeBarcode).where(TypeBarcode.group_id == group)).all()
                self.assertEqual({(row.type_id, row.code) for row in rows}, {(identifier(n), code) for n, code in expected[group]})
                self.assertEqual({row.position for row in rows}, {0})
                items = session.scalars(select(CatalogueItem).where(CatalogueItem.group_id == group)).all()
                # The original text and version are untouched, scannable or not.
                self.assertEqual({(row.id, row.upc, row.version) for row in items},
                                 {(identifier(n), upc, 1) for n, upc in codes.items()})
        reads = InventoryReadService(self.engine, check_access=lambda *_: True, type_details=True)
        scope = {"group_id": first, "account_id": identifier(990)}
        shared = reads.catalogue_by_barcode("000123450", **scope)
        self.assertEqual([row["id"] for row in shared.items], [str(identifier(972)), str(identifier(973))])
        self.assertEqual(reads.catalogue_by_barcode("123450", **scope).total_count, 0)
        # Text that is no barcode is still returned as upc and still searchable.
        self.assertEqual([(row["upc"], row["barcodes"]) for row in reads.catalogue_items(query="abc-12", **scope).items], [("ABC-123", [])])

    def test_type_detail_migration_has_no_destructive_downgrade(self):
        from alembic import command
        from alembic.config import Config
        from services.boxtrack_persistence import migrate
        config = Config()
        config.set_main_option("script_location", str(os.path.join(os.path.dirname(migrate.__file__), "migrations")))
        with self.engine.connect() as connection:
            config.attributes["connection"] = connection
            with self.assertRaisesRegex(RuntimeError, "Restore a verified backup"):
                command.downgrade(config, "0037_packing_sessions")
        with self.engine.connect() as connection:
            self.assertEqual(connection.execute(text("SELECT version_num FROM boxtrack_inventory.alembic_version")).scalar_one(),
                             "0042_settings_registry")

    def test_type_detail_definition_checks(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import TypeDetailDefinition, TypeBarcode
        f, other = self._detail_fixture(), self._detail_fixture()
        def insert(table, **values):
            def run():
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    session.execute(table.insert().values(group_id=f.group, **values))
            return run
        # Core inserts skip the service, so the database itself must refuse.
        definition = lambda **values: insert(TypeDetailDefinition.__table__, **{
            "id": uuid7(), "type_id": f.item, "key": "x" + uuid7().hex, "label": "X", "kind": "short_text", "position": 9, **values})
        options = self.COLOURS
        for name, values in {
            "unknown kind": dict(kind="colour"), "kind is case-sensitive": dict(kind="Short_Text"),
            "long text splits": dict(kind="long_text", splits_display=True),
            "unit on text": dict(unit="cm"), "unit on choice": dict(kind="choice_single", options=options, unit="cm"),
            "empty unit": dict(kind="number", unit=""),
            "options on number": dict(kind="number", options=options), "options on yes/no": dict(kind="yes_no", options=options),
            "single without options": dict(kind="choice_single"), "multi without options": dict(kind="choice_multi"),
            "empty key": dict(key=""), "key format": dict(key="Colour Name"), "empty label": dict(label=""),
            "position": dict(position=-1), "version": dict(version=0), "archived": dict(archived_at_ms=-1),
        }.items():
            with self.subTest(name):
                self.assert_constraint_violation(definition(**values), kind="check")
        self.assert_constraint_violation(definition(key="colour"), kind="unique")
        self.assert_constraint_violation(definition(type_id=other.item), kind="foreign_key")
        for values in (dict(kind="long_text"), dict(kind="number", unit="cm", splits_display=True), dict(kind="number"),
                       dict(kind="choice_multi", options=options, splits_display=True), dict(kind="date"), dict(kind="yes_no", splits_display=True)):
            with self.subTest(allowed=values["kind"]):
                definition(**values)()

        barcode = lambda **values: insert(TypeBarcode.__table__, **{"type_id": f.item, "code": "55", "position": 1, **values})
        for code in ("", "12a", "12 ", " 12", "12\n"):
            with self.subTest(code=code):
                self.assert_constraint_violation(barcode(code=code), kind="check")
        self.assert_constraint_violation(barcode(code="000123"), kind="unique")
        self.assert_constraint_violation(barcode(type_id=other.item), kind="foreign_key")

        def change(model, row_id, **values):
            def run():
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    table = model.__table__
                    session.execute(table.update().where(table.c.group_id == f.group, table.c.id == row_id).values(**values))
            return run
        for duration, unit in ((1, None), (None, "years"), (0, "years"), (10001, "days"), (1, "weeks")):
            with self.subTest(warranty=(duration, unit)):
                self.assert_constraint_violation(change(CatalogueItem, f.item, default_warranty_duration=duration, default_warranty_unit=unit), kind="check")
        change(CatalogueItem, f.item, default_warranty_duration=10000, default_warranty_unit="days")()
        self.assert_constraint_violation(change(Placement, self._segment(f), purchase_store=""), kind="check")

    def test_type_detail_value_checks(self):
        from datetime import date
        from decimal import Decimal
        from sqlalchemy import Text, cast
        from uuid6 import uuid7
        from services.boxtrack_application.type_detail_rules import new_definition
        from services.boxtrack_persistence.models import PlacementDetailValue, TypeDetailDefinition
        f = self._detail_fixture()
        kinds, second = {}, uuid7()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            for position, kind in enumerate(("short_text", "long_text", "number", "choice_single", "choice_multi", "date", "yes_no")):
                kinds[kind] = new_definition(session, group_id=f.group, type_id=f.item, key="k_" + kind, label=kind, kind=kind,
                    position=position, options=self.COLOURS if kind.startswith("choice") else None).id
            session.add(CatalogueItem(group_id=f.group, id=second, name="Other Type"))
            session.flush()
            foreign = new_definition(session, group_id=f.group, type_id=second, key="other", label="Other", kind="yes_no", position=0).id
        good = {"short_text": ("text_value", "x"), "long_text": ("text_value", "x\ny"), "number": ("number_value", Decimal("-1.5")),
                "choice_single": ("text_value", "red"), "choice_multi": ("choice_keys", ("red",)),
                "date": ("date_value", date(2021, 5, 1)), "yes_no": ("bool_value", False)}
        columns = ("text_value", "number_value", "date_value", "bool_value", "choice_keys")
        table = PlacementDetailValue.__table__
        def value(kind, **values):
            def run():
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    session.execute(table.insert().values(**{"group_id": f.group, "placement_id": segment, "type_id": f.item,
                        "definition_id": kinds.get(kind), "kind": kind, **values}))
            return run
        for kind, (column, right) in good.items():
            segment = self._segment(f)
            with self.subTest(kind=kind):
                self.assert_constraint_violation(value(kind), kind="check")  # nothing set
                for wrong in columns:
                    if wrong != column:
                        sample = next(v for c, v in good.values() if c == wrong)
                        self.assert_constraint_violation(value(kind, **{wrong: sample}), kind="check")
                        self.assert_constraint_violation(value(kind, **{column: right, wrong: sample}), kind="check")
                value(kind, **{column: right})()
                self.assert_constraint_violation(value(kind, **{column: right}), kind="unique")
        segment = self._segment(f)
        for kind, limit in (("short_text", 200), ("long_text", 2000), ("choice_single", 64)):
            with self.subTest(limit=kind):
                self.assert_constraint_violation(value(kind, text_value=""), kind="check")
                self.assert_constraint_violation(value(kind, text_value="\u00e9" * (limit + 1)), kind="check")
                value(kind, text_value="\u00e9" * limit)()
        # The value's kind and Type must be its definition's and its segment's.
        self.assert_constraint_violation(value("yes_no", definition_id=kinds["number"], bool_value=True), kind="foreign_key")
        self.assert_constraint_violation(value("yes_no", definition_id=foreign, bool_value=True), kind="foreign_key")
        self.assert_constraint_violation(value("yes_no", definition_id=foreign, type_id=second, bool_value=True), kind="foreign_key")
        # Lossy or ambiguous values never reach SQL; a set is stored canonically.
        for column, bad in (("number_value", 1.5), ("number_value", Decimal("0.0000001")), ("number_value", Decimal("1e12")),
                            ("choice_keys", ()), ("choice_keys", "red"), ("choice_keys", ("Not a key",)),
                            ("choice_keys", ("red", "red"))):
            with self.subTest(bad=bad), self.assertRaises(Exception) as caught:
                value("number" if column == "number_value" else "choice_multi", **{column: bad})()
            self.assertIn("ValueError", repr(caught.exception.__cause__ or caught.exception) + repr(caught.exception))
        value("choice_multi", choice_keys=("white", "red", "black"))()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            row = session.get(PlacementDetailValue, (f.group, segment, kinds["choice_multi"]))
            self.assertEqual(row.choice_keys, ("black", "red", "white"))
            raw = session.scalar(select(cast(table.c.choice_keys, Text)).where(
                table.c.group_id == f.group, table.c.placement_id == segment, table.c.kind == "choice_multi"))
            self.assertEqual(raw, '["black", "red", "white"]')
        # Archive, never delete: a definition or segment with values stays.
        for model, row_id in ((TypeDetailDefinition, kinds["choice_multi"]), (Placement, segment)):
            with self.subTest(delete=model.__name__), self.assertRaises(IntegrityError) as caught:
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    session.execute(model.__table__.delete().where(model.__table__.c.group_id == f.group, model.__table__.c.id == row_id))
            code = caught.exception.orig.sqlstate if self.postgres else caught.exception.orig.args[0]
            self.assertEqual(code, "23503" if self.postgres else 1451)

    def test_choice_set_is_checked_by_the_database_itself(self):
        """Raw SQL, so neither the type decorator nor the service can help (#246 review 1)."""
        from services.boxtrack_application.type_detail_rules import new_definition, value_fields
        from services.boxtrack_persistence.models import PlacementDetailValue, TypeDetailDefinition
        f = self._detail_fixture()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            f.tones = new_definition(session, group_id=f.group, type_id=f.item, key="tones", label="Tones",
                                     kind="choice_multi", options=self.COLOURS, position=3).id
        own = lambda key: key if self.postgres else key.hex
        def raw(stored):
            segment = self._segment(f)
            statement = ("INSERT INTO boxtrack_inventory.placement_detail_values "
                         "(group_id, placement_id, definition_id, type_id, kind, choice_keys) VALUES "
                         "(:group, :segment, :definition, :type, 'choice_multi', " + ("CAST(:stored AS jsonb))" if self.postgres else ":stored)"))
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                session.execute(text(statement), {"group": own(f.group), "segment": own(segment), "definition": own(f.tones),
                                                  "type": own(f.item), "stored": stored})
            return segment
        for stored in ("[]", "[ ]", " [\n] ", '"red"', '{"red": true}', "{}", "1", "true", "null"):
            with self.subTest(stored=stored):
                self.assert_constraint_violation(lambda: raw(stored), kind="check")
        for stored in ("bad", "", "[", '["red"', "['red']"):
            with self.subTest(invalid=stored), self.assertRaises(DBAPIError) as caught:
                raw(stored)
            # PostgreSQL's jsonb type refuses the text before the check runs.
            code = caught.exception.orig.sqlstate if self.postgres else caught.exception.orig.args[0]
            self.assertEqual(code, "22P02" if self.postgres else 4025)
        segment = raw('["red"]')
        self.assertEqual(f.reads.placement_information(segment, **f.scope)["details"][0]["value"], ["red"])
        # Repeats, order and membership are not the database's: the service refuses them.
        raw('["red","red"]')
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            definition = session.get(TypeDetailDefinition, (f.group, f.tones))
            for chosen in (["red", "red"], ["red", "blue"], [], "red"):
                with self.subTest(chosen=chosen), self.assertRaises(ValueError):
                    value_fields(definition, chosen)
            self.assertEqual(value_fields(definition, ["white", "red"])["choice_keys"], ("red", "white"))
            self.assertEqual(session.scalar(select(func.count()).select_from(PlacementDetailValue).where(
                PlacementDetailValue.group_id == f.group)), 2)

    def test_type_detail_service_rules_and_active_limit(self):
        from uuid6 import uuid7
        from services.boxtrack_application.type_detail_rules import MAX_ACTIVE_DEFINITIONS, new_definition, value_fields
        from services.boxtrack_persistence.models import TypeDetailDefinition
        f = self._detail_fixture()
        def define(**fields):
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                return new_definition(session, **{"group_id": f.group, "type_id": f.item, "key": "x" + uuid7().hex,
                                                  "label": "X", "kind": "short_text", "position": 5, **fields}).id
        option = lambda key, label: {"key": key, "label": label}
        for fields in (dict(kind="colour"), dict(key="Not a slug"), dict(label=" "), dict(label="x" * 101), dict(position=-1),
                       dict(kind="long_text", splits_display=True), dict(unit="cm"), dict(kind="number", unit="x" * 21),
                       dict(options=self.COLOURS), dict(kind="choice_single"), dict(kind="choice_multi", options=[]),
                       dict(kind="choice_single", options=[option("a", "A"), option("a", "B")]),
                       dict(kind="choice_single", options=[option("a", "A"), option("b", "A")]),
                       dict(kind="choice_single", options=[option("A b", "A")]),
                       dict(kind="choice_single", options=[option(f"o{n}", f"O{n}") for n in range(51)])):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                define(**fields)
        with self.assertRaises(LookupError):
            define(type_id=uuid7())
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            colour, length = (session.get(TypeDetailDefinition, (f.group, key)) for key in (f.colour, f.length))
            for definition, bad in ((colour, "blue"), (length, 1.5), (length, "3")):
                with self.assertRaises(ValueError):
                    value_fields(definition, bad)
        # 3 from the fixture. A second writer waits for the first instead of
        # counting without it, so the last slot cannot be taken twice.
        added = [define() for _ in range(MAX_ACTIVE_DEFINITIONS - 4)]
        with ThreadPoolExecutor(1) as pool:
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                new_definition(session, group_id=f.group, type_id=f.item, key="last", label="Last", kind="date", position=6)
                waiting = pool.submit(define)
                with self.assertRaises(FutureTimeout):
                    waiting.result(1)
            with self.assertRaisesRegex(ValueError, "at most 20 active"):
                waiting.result(10)
        # Archiving frees a slot; archived definitions do not count.
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.get(TypeDetailDefinition, (f.group, added[0])).archived_at_ms = 1
        define()
        with self.assertRaises(ValueError):
            define()
        self.assertEqual(len(f.reads.item_information(f.item, **f.scope)["item"]["details"]), MAX_ACTIVE_DEFINITIONS)

    def test_type_reads_return_definitions_barcodes_and_default_warranty(self):
        from services.boxtrack_persistence.models import TypeBarcode
        f = self._detail_fixture()
        self._segment(f, 2)
        creates = InventoryCreateService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: True)
        twin = creates.create_catalogue_item({"name": "Twin", "upc": "777"}, **f.scope)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            row = session.get(CatalogueItem, (f.group, f.item))
            row.default_warranty_duration, row.default_warranty_unit = 2, "years"
            session.add(TypeBarcode(group_id=f.group, type_id=f.item, code="777", position=1))
        item = f.reads.item_information(f.item, **f.scope)["item"]
        self.assertEqual([(d["key"], d["kind"], d["unit"], d["splitsDisplay"], d["position"]) for d in item["details"]],
                         [("length", "number", "'", True, 0), ("colour", "choice_single", None, True, 1), ("remark", "long_text", None, False, 2)])
        self.assertEqual(item["details"][1]["options"], self.COLOURS)
        self.assertEqual((item["upc"], item["barcodes"]), ("000123", ["000123", "777"]))
        self.assertEqual((item["defaultWarrantyDuration"], item["defaultWarrantyUnit"]), (2, "years"))
        json.dumps(item)
        ids = lambda page: [row["id"] for row in page.items]
        self.assertEqual(f.reads.catalogue_by_barcode("000123", **f.scope).items, (item,))
        self.assertIn(item, f.reads.catalogue_items(**f.scope).items)
        # Any barcode finds the Type; a shared one finds every Type.
        self.assertEqual(set(ids(f.reads.catalogue_by_barcode("777", **f.scope))), {str(f.item), twin["id"]})
        for page in (f.reads.stock_by_barcode("777", **f.scope), f.reads.stock_view(barcode="777", **f.scope),
                     f.reads.search("777", **f.scope), f.reads.search("77", **f.scope), f.reads.search("0012", **f.scope)):
            self.assertEqual(page.total_count, 1)
        self.assertEqual(f.reads.stock_by_barcode("77", **f.scope).total_count, 0)  # exact only
        for query in ("\u4e2d", "\U0001f9f6", "77%"):
            self.assertEqual(f.reads.search(query, **f.scope).total_count, 0)
        # Existing upc edits move the first barcode only, and keep scanning right.
        def edit(upc):
            version = f.reads.item_information(f.item, **f.scope)["item"]["version"]
            result = f.updates.update_catalogue_item(f.item, {"upc": upc}, **f.scope, expected_version=version)
            self.assertEqual(result["upc"], upc)
            return f.reads.item_information(f.item, **f.scope)["item"]["barcodes"]
        self.assertEqual(edit("888"), ["888", "777"])
        self.assertEqual(f.reads.catalogue_by_barcode("000123", **f.scope).total_count, 0)
        self.assertEqual(edit("888"), ["888", "777"])
        self.assertEqual(edit("777"), ["777"])
        self.assertEqual(edit("not a barcode"), [])
        self.assertEqual(edit("999"), ["999"])
        self.assertEqual(edit(None), [])
        with self.assertRaises(InventoryVersionMismatch):
            f.updates.update_catalogue_item(f.item, {"upc": "1"}, **f.scope, expected_version=1)
        self.assertEqual(f.reads.catalogue_by_barcode("1", **f.scope).total_count, 0)

    def test_readers_without_opt_in_search_only_the_primary_barcode(self):
        """Hosted contract: same rows as before 0038, not only the same fields (#246 review 3)."""
        from services.boxtrack_persistence.models import TypeBarcode
        f = self._detail_fixture()
        self._segment(f, 2)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(TypeBarcode(group_id=f.group, type_id=f.item, code="777", position=1))
        hosted = InventoryReadService(self.engine, check_access=lambda *_: True)
        def totals(reads, code, part):
            return [reads.catalogue_by_barcode(code, **f.scope).total_count, reads.stock_by_barcode(code, **f.scope).total_count,
                    reads.stock_view(barcode=code, **f.scope).total_count, reads.search(code, **f.scope).total_count,
                    reads.search(part, **f.scope).total_count, reads.catalogue_items(query=code, **f.scope).total_count,
                    reads.catalogue_items(query=part, **f.scope).total_count]
        statements = []
        listener = lambda _c, _cursor, statement, *_: statements.append(statement)
        event.listen(self.engine, "before_cursor_execute", listener)
        try:
            self.assertEqual(totals(hosted, "000123", "0012"), [1] * 7)
            self.assertEqual(totals(hosted, "777", "77"), [0] * 7)
        finally:
            event.remove(self.engine, "before_cursor_execute", listener)
        self.assertTrue(statements)
        for table in ("type_barcodes", "type_detail_definitions", "placement_detail_values"):
            self.assertNotIn(table, " ".join(statements))
        # The opted-in local reader finds the Type by either barcode.
        self.assertEqual(totals(f.reads, "000123", "0012"), [1] * 7)
        self.assertEqual(totals(f.reads, "777", "77"), [1] * 7)

    def test_display_groups_follow_type_place_and_splitting_values(self):
        from datetime import date
        from decimal import Decimal
        from services.boxtrack_application.segment_identity import delete_detail_values
        from services.boxtrack_persistence.models import TypeDetailDefinition
        f = self._detail_fixture()
        white = self._segment(f, 2, length=3, colour="white", columns={"purchased_on": date(2021, 5, 1), "purchase_store": "Old shop"})
        same = self._segment(f, 4, length=Decimal("3.000000"), colour="white", note="Record only", columns={"purpose": "sale", "notes": "Other"})
        black = self._segment(f, 1, length=3, colour="black")
        unknown_colour = self._segment(f, 1, length=3)
        bare, bare_too = self._segment(f, 1), self._segment(f, 5, note="Still nothing that splits")
        elsewhere = self._segment(f, 7, box=f.other_box, length=3, colour="white")
        loose = self._segment(f, 8, room=f.room, length=3, colour="white")
        rows = {UUID(row["placement"]["id"]): row for row in f.reads.item_placements(f.item, **f.scope).items}
        exact = lambda pid: f.reads.placement_information(pid, **f.scope)["displayGroup"]
        members = lambda pid: [(UUID(m["placementId"]), m["quantity"]) for m in exact(pid)["members"]]
        key, label = (lambda pid, field=field: rows[pid]["displayGroup"][field] for field in ("key", "label"))
        # Equal splitting values group, whatever the record-only details say.
        self.assertEqual(members(white), [(white, 2), (same, 4)])
        self.assertEqual(members(same), members(white))
        self.assertEqual(members(bare), [(bare, 1), (bare_too, 5)])
        for alone in (black, unknown_colour, elsewhere, loose):
            self.assertEqual([pid for pid, _ in members(alone)], [alone])
        self.assertEqual(len({key(pid) for pid in rows}), 6)
        self.assertEqual(key(white), key(same))
        # Values in position order, although Colour was defined first.
        self.assertEqual(label(white), "USB-C cable (3', White)")
        self.assertEqual(label(black), "USB-C cable (3', Black)")
        self.assertEqual(label(unknown_colour), "USB-C cable (3')")
        self.assertEqual(label(bare_too), "USB-C cable")
        self.assertEqual((rows[white]["purchasedOn"], rows[white]["purchaseStore"]), ("2021-05-01", "Old shop"))
        self.assertEqual((rows[black]["purchasedOn"], rows[black]["purchaseStore"]), (None, None))
        self.assertEqual([(d["key"], d["label"], d["kind"], d["value"], d["display"]) for d in rows[same]["details"]],
                         [("length", "Length", "number", "3", "3'"), ("colour", "Colour", "choice_single", "white", "White"),
                          ("remark", "Remark", "long_text", "Record only", "Record only")])
        # Box contents, stock and Find agree, and a page never truncates a group.
        for read in (lambda **page: f.reads.container_stock(f.box, **f.scope, **page), lambda **page: f.reads.search("cable", **f.scope, **page),
                     lambda **page: f.reads.stock_by_barcode("000123", **f.scope, **page)):
            found = [read(page=number, page_size=1).items[0] for number in range(1, 7)]
            for row in found:
                self.assertEqual(row, rows[UUID(row["placement"]["id"])])
        stock = f.reads.stock_view(item_id=f.item, **f.scope)
        self.assertEqual({row["match"]["placement"]["id"]: row["match"] for row in stock.items}, {str(pid): row for pid, row in rows.items()})
        # An exact read is the same record, plus the members no list repeats.
        for pid, row in rows.items():
            self.assertEqual(set(row["displayGroup"]), {"key", "label", "quantity", "byPurpose"})
            information = f.reads.placement_information(pid, **f.scope)
            for name in ("members", "memberCount", "membersTruncated"):
                information["displayGroup"].pop(name)
            self.assertEqual(information, row)
        # A filter never hides part of the total; it is split by intended use.
        filtered = f.reads.stock_view(purpose="sale", **f.scope).items
        self.assertEqual([row["match"]["placement"]["id"] for row in filtered], [str(same)])
        group = filtered[0]["match"]["displayGroup"]
        self.assertEqual(group, rows[white]["displayGroup"])
        self.assertEqual((group["quantity"], group["byPurpose"]), (6, {"household": 0, "sale": 4, "unassigned": 2}))
        self.assertEqual([m["purpose"] for m in exact(same)["members"]], [None, "sale"])
        household = self._segment(f, 3, length=3, colour="white", columns={"purpose": "household"})
        group = f.reads.stock_view(purpose="sale", **f.scope).items[0]["match"]["displayGroup"]
        self.assertEqual((group["quantity"], group["byPurpose"]), (9, {"household": 3, "sale": 4, "unassigned": 2}))
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            delete_detail_values(session, session.get(Placement, (f.group, household)))
            session.delete(session.get(Placement, (f.group, household)))
        # Regrouping is display only: no segment, version or value changes.
        before = self._placements(f.group, f.item)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.get(TypeDetailDefinition, (f.group, f.colour)).splits_display = False
        regrouped = f.reads.placement_information(white, **f.scope)["displayGroup"]
        self.assertEqual({UUID(m["placementId"]) for m in regrouped["members"]}, {white, same, black, unknown_colour})
        self.assertEqual(regrouped["label"], "USB-C cable (3')")
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.get(TypeDetailDefinition, (f.group, f.length)).archived_at_ms = 1
        archived = f.reads.placement_information(white, **f.scope)
        self.assertEqual(archived["displayGroup"]["label"], "USB-C cable")
        self.assertEqual(len(archived["displayGroup"]["members"]), 6)
        self.assertEqual([(d["key"], d["archived"], d["display"]) for d in archived["details"]], [("length", True, "3'"), ("colour", False, "White")])
        self.assertEqual(self._placements(f.group, f.item), before)

    def test_used_up_segments_are_never_group_members(self):
        """Same group on every page, filter and exact read: A=5, B=0, C=0 (#246 review 2)."""
        f = self._detail_fixture()
        a, b, c = (self._segment(f, quantity, length=3, colour="white") for quantity in (5, 0, 0))
        other = self._segment(f, 0, length=4)  # used up, and nothing left in its group
        expected = f.reads.placement_information(a, **f.scope)["displayGroup"]
        self.assertEqual([m["placementId"] for m in expected["members"]], [str(a)])
        self.assertEqual((expected["quantity"], expected["byPurpose"]), (5, {"household": 0, "sale": 0, "unassigned": 5}))
        for used in (b, c):  # an exact read keeps key, label and total
            self.assertEqual(f.reads.placement_information(used, **f.scope)["displayGroup"], expected)
        lists = {"Find": lambda **page: f.reads.search("cable", **f.scope, **page),
                 "item": lambda **page: f.reads.item_placements(f.item, **f.scope, **page),
                 "stock": lambda **page: f.reads.stock_view(**f.scope, **page),
                 "unassigned stock": lambda **page: f.reads.stock_view(purpose="unassigned", **f.scope, **page),
                 "box": lambda **page: f.reads.container_stock(f.box, **f.scope, **page)}
        summary = {name: expected[name] for name in ("key", "label", "quantity", "byPurpose")}
        for name, read in lists.items():
            for size in (1, 2, 3, 50):
                total = read(page=1, page_size=size).total_count
                rows = [row.get("match", row) for number in range(1, -(-total // size) + 1)
                        for row in read(page=number, page_size=size).items]
                groups = {row["placement"]["id"]: row["displayGroup"] for row in rows}
                with self.subTest(read=name, page_size=size):
                    # Find and the item list show used-up segments; stock lists do not.
                    self.assertEqual(set(groups), {str(pid) for pid in ((a, b, c, other) if name in ("Find", "item") else (a,))})
                    empty = groups.pop(str(other), None)
                    self.assertEqual(list(groups.values()), [summary] * len(groups))
                    if empty is not None:
                        self.assertEqual((empty["label"], empty["quantity"], empty["byPurpose"]),
                                         ("USB-C cable (4')", 0, {"household": 0, "sale": 0, "unassigned": 0}))
        empty = f.reads.placement_information(other, **f.scope)["displayGroup"]
        self.assertEqual((empty["members"], empty["memberCount"], empty["membersTruncated"]), ([], 0, False))

    def _stock_rows(self, reads, f, **page):
        """Every read that lists stock rows, by name; box contents are those of `f.box`."""
        pages = {"item": reads.item_placements(f.item, **f.scope, **page), "Find": reads.search("cable", **f.scope, **page),
                 "stock": reads.stock_view(item_id=f.item, **f.scope, **page),
                 "barcode": reads.stock_by_barcode("000123", **f.scope, **page),
                 "box": reads.container_stock(f.box, **f.scope, **page)}
        return {name: [row.get("match", row) for row in result.items] for name, result in pages.items()}

    def test_every_stock_row_says_its_own_intended_use(self):
        """The row's own use, not its group's, on every read that lists stock (#254)."""
        from services.boxtrack_application.measured_stock_reads import CanonicalStockReadService
        f = self._detail_fixture()
        uses = ("household", "sale", None)
        add = lambda quantity, purpose, **place: str(self._segment(f, quantity, columns={"purpose": purpose}, **place))
        boxed = {add(quantity, purpose): purpose for quantity, purpose in zip((2, 3, 4), uses)}  # one display group
        used_up = {add(0, purpose): purpose for purpose in uses}
        loose = {add(5, "sale", room=f.room): "sale"}
        # Find and the item list show used-up segments; stock lists do not.
        everything, in_stock = {**boxed, **used_up, **loose}, {**boxed, **loose}
        expected = {"item": everything, "Find": everything, "stock": in_stock, "barcode": in_stock, "box": boxed}
        for service in (InventoryReadService, CanonicalStockReadService):  # local v1 and the v2 candidate
            reads = service(self.engine, check_access=lambda *_: True, type_details=True)
            for name, rows in self._stock_rows(reads, f).items():
                with self.subTest(read=name, service=service.__name__):
                    self.assertEqual({row["placement"]["id"]: row["purpose"] for row in rows}, expected[name])
                    # Receipts and Undo compare this record exactly.
                    self.assertFalse([row for row in rows if "purpose" in row["placement"]])
            for pid, purpose in everything.items():
                self.assertEqual(reads.placement_information(UUID(pid), **f.scope)["purpose"], purpose)
            for purpose in uses:
                rows = reads.stock_view(purpose=purpose or "unassigned", **f.scope).items
                self.assertEqual({row["match"]["placement"]["id"]: row["match"]["purpose"] for row in rows},
                                 {pid: use for pid, use in in_stock.items() if use == purpose})
        # A changed use shows on the next read.
        pid = next(iter(boxed))
        f.updates.update_stock_details(UUID(pid), {"action": "allocate", "quantity": 2, "purpose": "sale"}, **f.scope, expected_version=1)
        rows = self._stock_rows(f.reads, f)["item"]
        self.assertEqual([row["purpose"] for row in rows if row["placement"]["id"] == pid], ["sale"])

    def test_readers_without_opt_in_do_not_return_the_intended_use(self):
        """Hosted contract and paused cost candidate: the same fields as before (#254)."""
        from services.boxtrack_application.cost_reads import CostInventoryReadService
        from services.boxtrack_persistence.models import CostHouseholdMode, QuantityContractGate
        f = self._detail_fixture()
        segment = self._segment(f, 2, columns={"purpose": "sale"})
        def check(service):
            reads = service(self.engine, check_access=lambda *_: True)
            rows = {**self._stock_rows(reads, f), "exact": [reads.placement_information(segment, **f.scope)]}
            for name, found in rows.items():
                with self.subTest(read=name, service=service.__name__):
                    self.assertEqual([set(row) for row in found], [{"item", "placement", "container", "effectiveLocationId"}])
                    self.assertEqual(set(found[0]["placement"]), {"id", "groupId", "version", "itemId", "containerId", "locationId",
                                                                  "locationNote", "quantity", "notes"})
        check(InventoryReadService)
        with migration_fixture_session(self.engine, f.group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=f.group, minimum_contract=1))
        check(CostInventoryReadService)

    def test_large_groups_stay_small_on_the_wire_and_in_memory(self):
        """No list repeats members, and grouping loads only what it compares (#246 review 4)."""
        from unittest import mock
        from uuid6 import uuid7
        from services.boxtrack_application.type_detail_rules import new_definition
        from services.boxtrack_persistence.inventory import InventoryReader
        from services.boxtrack_persistence.models import TypeDetailDefinition
        f = self._detail_fixture()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            f.old = new_definition(session, group_id=f.group, type_id=f.item, key="old", label="Old", kind="short_text",
                                   position=3, splits_display=True).id
        ids = sorted(self._segment(f, 2, length=3, note="Long " * 200, old=f"Archived {number}") for number in range(53))
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.get(TypeDetailDefinition, (f.group, f.old)).archived_at_ms = 1
        exact = f.reads.placement_information(ids[-1], **f.scope)["displayGroup"]
        self.assertEqual((exact["quantity"], exact["memberCount"], exact["membersTruncated"]), (106, 53, True))
        self.assertEqual([m["placementId"] for m in exact["members"]], [str(pid) for pid in ids[:50]])
        with mock.patch.object(InventoryReader, "detail_values", autospec=True, side_effect=InventoryReader.detail_values) as details, \
             mock.patch.object(InventoryReader, "splitting_values", autospec=True, side_effect=InventoryReader.splitting_values) as splitting:
            page = f.reads.container_stock(f.box, **f.scope, page_size=2)
        self.assertEqual(set(details.call_args.args[1]), set(ids[:2]))  # full values for this page alone
        self.assertEqual(splitting.call_args.args[2], {f.length, f.colour})  # no long text, nothing archived
        for row in page.items:
            self.assertEqual(row["displayGroup"], {"key": exact["key"], "label": "USB-C cable (3')", "quantity": 106,
                                                   "byPurpose": {"household": 0, "sale": 0, "unassigned": 106}})
        self.assertEqual(set(splitting.call_args.args[1]), set(ids[2:]))  # the rest of the group
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            found = InventoryReader(session).splitting_values(ids, {f.length, f.colour})
            self.assertEqual({(value.definition_id, value.kind) for values in found.values() for value in values}, {(f.length, "number")})
            self.assertEqual(len(found), 53)
        # One member fewer than the limit, and exactly the limit, are complete.
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            for pid in ids[50:]:
                session.get(Placement, (f.group, pid)).quantity = 0
        exact = f.reads.placement_information(ids[0], **f.scope)["displayGroup"]
        self.assertEqual((len(exact["members"]), exact["memberCount"], exact["membersTruncated"]), (50, 50, False))

    def test_display_groups_compare_choice_sets_and_other_kinds(self):
        from datetime import date
        from services.boxtrack_application.segment_identity import may_merge
        from services.boxtrack_application.type_detail_rules import new_definition
        from services.boxtrack_persistence.models import TypeDetailDefinition
        f = self._detail_fixture()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            for position, (name, kind, fields) in enumerate((("tones", "choice_multi", {"options": self.COLOURS}), ("braided", "yes_no", {}),
                    ("made", "date", {}), ("brand", "short_text", {}), ("weight", "number", {"unit": "kg"})), start=3):
                setattr(f, name, new_definition(session, group_id=f.group, type_id=f.item, key=name, label=name, kind=kind,
                                                position=position, splits_display=True, **fields).id)
        group = lambda pid: f.reads.placement_information(pid, **f.scope)["displayGroup"]
        first = self._segment(f, tones=("red", "white"))
        self.assertEqual(group(first)["key"], group(self._segment(f, tones=["white", "red"]))["key"])
        self.assertEqual(group(first)["label"], "USB-C cable (White + Red)")  # option order
        self.assertEqual(len(group(first)["members"]), 2)
        for other in ({"tones": ("red",)}, {"tones": ("red", "white", "black")}, {}):
            self.assertNotEqual(group(first)["key"], group(self._segment(f, **other))["key"])
        base = dict(braided=False, made=date(2020, 2, 29), brand="Acme", weight=2)
        row = self._segment(f, **base)
        # Yes shows the detail's own name; no and "not recorded" show nothing.
        self.assertEqual(group(row)["label"], "USB-C cable (2020-02-29, Acme, 2 kg)")
        self.assertEqual(group(self._segment(f, braided=True, weight=2))["label"], "USB-C cable (braided, 2 kg)")
        self.assertEqual(group(self._segment(f, braided=True))["label"], "USB-C cable (braided)")
        self.assertEqual(group(self._segment(f, braided=False))["label"], "USB-C cable")
        for changed in (dict(braided=True), dict(made=date(2020, 3, 1)), dict(brand="acme"), dict(weight=-2)):
            self.assertNotEqual(group(row)["key"], group(self._segment(f, **{**base, **changed}))["key"], changed)
        no_answer = {name: value for name, value in base.items() if name != "braided"}
        # A yes/no detail without an answer is assumed no; other kinds are not guessed.
        unanswered = self._segment(f, **no_answer)
        self.assertEqual(group(unanswered), group(row))
        self.assertEqual([m["placementId"] for m in group(row)["members"]], [str(row), str(unanswered)])
        self.assertNotEqual(group(row)["key"], group(self._segment(f, **{**no_answer, "braided": True}))["key"])
        for missing in ("made", "brand", "weight"):
            partial = {name: value for name, value in base.items() if name != missing}
            self.assertNotEqual(group(row)["key"], group(self._segment(f, **partial))["key"], missing)
        # Display only: each row keeps its own answer, and they never merge.
        answers = lambda pid: [d["value"] for d in f.reads.placement_information(pid, **f.scope)["details"] if d["key"] == "braided"]
        self.assertEqual((answers(row), answers(unanswered)), ([False], []))
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            self.assertFalse(may_merge(session, session.get(Placement, (f.group, row)), session.get(Placement, (f.group, unanswered))))
        # Renaming an option relabels it; the stored key and grouping hold.
        key = group(first)["key"]
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            definition = session.get(TypeDetailDefinition, (f.group, f.tones))
            definition.options = [{**o, "label": "Scarlet"} if o["key"] == "red" else o for o in definition.options]
        self.assertEqual((group(first)["key"], group(first)["label"]), (key, "USB-C cable (White + Scarlet)"))

    def test_measured_stock_groups_use_canonical_quantities(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_application.measured_stock_reads import CanonicalStockReadService
        from services.boxtrack_persistence.models import QuantityContractGate, QuantityHouseholdMode
        group, item, room, one, two = (uuid7() for _ in range(5))
        with migration_fixture_session(self.engine, group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(QuantityHouseholdMode(group_id=group, minimum_contract=2))
            session.flush()
            session.add_all([CatalogueItem(group_id=group, id=item, name="Yarn", quantity_unit="g", measured_contract=2),
                             Location(group_id=group, id=room, name="Shelf")])
            session.flush()
            session.add_all([Placement(group_id=group, id=pid, item_id=item, location_id=room, quantity=amount, quantity_unit="g")
                             for pid, amount in ((one, Decimal("0.5")), (two, Decimal("12")))])
        reads = CanonicalStockReadService(self.engine, check_access=lambda *_: True, type_details=True)
        listed = reads.search("yarn", group_id=group, account_id=uuid7()).items[0]
        row = reads.placement_information(one, group_id=group, account_id=uuid7())
        self.assertEqual(listed["displayGroup"], {name: row["displayGroup"][name] for name in ("key", "label", "quantity", "byPurpose")})
        grams = lambda amount: {"amount": amount, "unit": "g"}
        self.assertEqual(row["displayGroup"]["members"], [{"placementId": str(one), "quantity": grams("0.500000"), "purpose": None},
                                                          {"placementId": str(two), "quantity": grams("12.000000"), "purpose": None}])
        self.assertEqual(row["displayGroup"]["quantity"], grams("12.500000"))
        self.assertEqual(row["displayGroup"]["byPurpose"], {"household": grams("0.000000"), "sale": grams("0.000000"), "unassigned": grams("12.500000")})
        self.assertEqual(reads.item_information(item, group_id=group, account_id=uuid7())["item"]["barcodes"], [])

    def test_splits_carry_every_detail_and_undo_restores_them(self):
        from datetime import date
        from uuid6 import uuid7
        from services.boxtrack_application.packing_sessions import PackingSessionService
        from services.boxtrack_persistence.models import PlacementDetailValue
        f = self._detail_fixture()
        sessions = PackingSessionService(self.engine, display_names=lambda ids: {}, check_access=lambda *_: True, check_permission=lambda *_: True)
        facts = dict(length=3, colour="white", note="Same reel")
        columns = {"purchased_on": date(2021, 5, 1), "purchase_store": "Old shop"}
        source = self._segment(f, 10, box=f.other_box, columns=columns, **facts)
        read = lambda pid: f.reads.placement_information(pid, **f.scope)
        def carried(pid):
            row = read(pid)
            return [(d["key"], d["value"]) for d in row["details"]], row["purchasedOn"], row["purchaseStore"]
        expected = ([("length", "3"), ("colour", "white"), ("remark", "Same reel")], "2021-05-01", "Old shop")
        self.assertEqual(carried(source), expected)
        # Partial transfer, partial reallocation and identify-one all split.
        token = sessions.open(f.box, None, **f.scope)["sessionId"]
        moved = f.stock.transfer_placement(source, {"quantity": 4, "containerId": str(f.box), "packingSessionId": token},
                                           **f.scope, expected_version=1, idempotency_key="split")
        target = UUID(moved["destination"]["id"])
        self.assertEqual(set(moved["destination"]), {"id", "groupId", "version", "itemId", "containerId", "locationId", "locationNote", "quantity", "notes"})
        allocated = UUID(f.updates.update_stock_details(source, {"action": "allocate", "quantity": 1, "purpose": "sale"},
                                                        **f.scope, expected_version=2)["placementId"])
        loose = UUID(f.stock.transfer_placement(source, {"quantity": 1, "locationId": str(f.room)}, **f.scope, expected_version=3)["destination"]["id"])
        unit = UUID(f.updates.set_placement_asset(source, {"serialNumber": "S1", "modelNumber": None, "identifyOne": True},
                                                  **f.scope, expected_version=4)["placementId"])
        for pid in (source, target, allocated, loose, unit):
            self.assertEqual(carried(pid), expected)
        # A fresh pair for Undo: an identical half merges back without residue.
        origin = self._segment(f, 5, box=f.other_box, columns=columns, **facts)
        f.stock.transfer_placement(origin, {"quantity": 2, "containerId": str(f.box), "packingSessionId": token},
                                   **f.scope, expected_version=1, idempotency_key="undoable")
        addition = self._additions(f.group, f.account, UUID(token))[0]
        undone = self._undo(f.stock, f.group, f.account, token, addition, "undo")
        self.assertEqual(self._undo(f.stock, f.group, f.account, token, addition, "undo"), undone)
        self.assertEqual(read(origin)["placement"]["quantity"], 5)
        self.assertEqual(carried(origin), expected)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            placements = set(session.scalars(select(Placement.id).where(Placement.group_id == f.group)))
            recorded = session.scalars(select(PlacementDetailValue.placement_id).where(PlacementDetailValue.group_id == f.group)).all()
        self.assertEqual(placements, {source, target, allocated, loose, unit, origin})
        self.assertEqual(len(recorded), 3 * len(placements))

    def test_merge_guard_compares_every_stored_attribute(self):
        from datetime import date
        from uuid6 import uuid7
        from services.boxtrack_application.segment_identity import COMPARED, NOT_COMPARED, PLACE, may_merge
        from services.boxtrack_persistence.models import IndividualAsset, StockLot
        self.assertEqual(sorted(COMPARED + NOT_COMPARED), sorted(Placement.__table__.columns.keys()))
        f = self._detail_fixture()
        lot, asset = uuid7(), uuid7()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add_all([StockLot(group_id=f.group, id=lot, item_id=f.item), IndividualAsset(group_id=f.group, id=asset, item_id=f.item)])
        def compare(first, second, **options):
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                rows = [session.get(Placement, (f.group, pid)) for pid in (first, second)]
                results = {may_merge(session, *rows, **options), may_merge(session, *reversed(rows), **options)}
            self.assertEqual(len(results), 1)
            return results.pop()
        plain = self._segment(f, 2)
        self.assertTrue(compare(plain, self._segment(f, 9)))
        changes = {"container_id": f.other_box, "location_id": f.room, "location_note": "Top", "notes": "Note", "lot_id": lot,
                   "purpose": "sale", "purchased_on": date(2021, 5, 1), "purchase_store": "Shop"}
        self.assertEqual(set(changes) | {"item_id", "quantity_unit"}, set(COMPARED))
        for column, value in changes.items():
            with self.subTest(column=column):
                other = self._segment(f, 1, columns={column: value})
                self.assertFalse(compare(plain, other))  # null-safe: None never equals a value
                self.assertEqual(compare(plain, other, restores_place=True), column in PLACE)
        self.assertFalse(compare(plain, self._segment(f, 1, columns={"asset_id": asset})))
        self.assertTrue(compare(self._segment(f, colour="red", length=3), self._segment(f, length=3, colour="red")))
        for values in (dict(colour="red"), dict(colour="white", length=3), dict(colour="red", length=4), dict(colour="red", length=3, note="x")):
            with self.subTest(values=values):
                self.assertFalse(compare(self._segment(f, colour="red", length=3), self._segment(f, **values)))

    def test_undo_refuses_to_merge_segments_that_now_differ(self):
        from datetime import date
        from sqlalchemy import update
        from services.boxtrack_application.packing_sessions import PackingSessionService
        f = self._detail_fixture()
        sessions = PackingSessionService(self.engine, display_names=lambda ids: {}, check_access=lambda *_: True, check_permission=lambda *_: True)
        token = sessions.open(f.box, None, **f.scope)["sessionId"]
        def transferred(key):
            source = self._segment(f, 5, box=f.other_box, length=3)
            moved = f.stock.transfer_placement(source, {"quantity": 2, "containerId": str(f.box), "packingSessionId": token},
                                               **f.scope, expected_version=1, idempotency_key=key)
            return source, UUID(moved["destination"]["id"])
        def change_columns(pid, **values):
            # Bypass versions on purpose: the snapshot check alone would miss this.
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                table = Placement.__table__
                session.execute(update(table).where(table.c.group_id == f.group, table.c.id == pid).values(**values))
        for name, change in {
            "store on the moved part": lambda source, target: change_columns(target, purchase_store="Shop"),
            "date on the remaining part": lambda source, target: change_columns(source, purchased_on=date(2021, 5, 1)),
            "purpose": lambda source, target: change_columns(target, purpose="sale"),
            "changed value": lambda source, target: self._record(f, target, length=4),
            "extra value": lambda source, target: self._record(f, source, note="Only here"),
        }.items():
            with self.subTest(name):
                source, target = transferred(name)
                change(source, target)
                addition = self._additions(f.group, f.account, UUID(token))[0]
                rows = lambda: [f.reads.placement_information(pid, **f.scope) for pid in (source, target)]
                before = rows()
                with self.assertRaisesRegex(StockConflict, "cannot be merged"):
                    self._undo(f.stock, f.group, f.account, token, addition, "undo " + name)
                self.assertEqual(rows(), before)
        # Undoing an addition deletes the segment, so recorded details stop it too.
        for name, change in {"value": lambda pid: self._record(f, pid, length=3), "store": lambda pid: change_columns(pid, purchase_store="Shop"),
                             "date": lambda pid: change_columns(pid, purchased_on=date(2021, 5, 1))}.items():
            with self.subTest(acquired=name):
                added = UUID(f.stock.create_packed_placement(f.box, {"itemId": str(f.item), "quantity": 1, "packingSessionId": token},
                                                             **f.scope, idempotency_key="add " + name)["id"])
                change(added)
                with self.assertRaisesRegex(StockConflict, "cannot be removed"):
                    self._undo(f.stock, f.group, f.account, token, self._additions(f.group, f.account, UUID(token))[0], "undo add " + name)
                self.assertEqual(f.reads.placement_information(added, **f.scope)["placement"]["quantity"], 1)

    def test_paused_cost_paths_carry_details_and_refuse_lossy_merge(self):
        """The cost candidate stays unmounted; only its split and merge are guarded."""
        from uuid6 import uuid7
        from services.boxtrack_application.cost_packing import CostPackingService
        from services.boxtrack_application.cost_reads import CostInventoryReadService
        from services.boxtrack_application.segment_identity import detail_values
        from services.boxtrack_application.type_detail_rules import value_fields
        from services.boxtrack_persistence.database import _cost_candidate_session
        from services.boxtrack_persistence.models import (CostHouseholdMode, PackingContinuation, PlacementDetailValue,
                                                          QuantityContractGate, TypeBarcode, TypeDetailDefinition)
        f, token = self._detail_fixture(), uuid7()
        sources = [self._segment(f, 3, box=f.other_box, length=3, columns={"purchase_store": "Shop"}) for _ in range(2)]
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(PackingContinuation(group_id=f.group, account_id=f.account, session_id=token, container_id=f.box))
            session.add(TypeBarcode(group_id=f.group, type_id=f.item, code="777", position=1))
        with migration_fixture_session(self.engine, f.group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=f.group, minimum_contract=1))
        packing = CostPackingService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: True)
        active = {**f.scope, "packing_session_id": token}
        moves = [packing.transfer(source, {"quantity": {"amount": "1", "unit": "count"}, "containerId": str(f.box)}, **active,
                                  expected_version=1, idempotency_key=str(source)) for source in sources]
        targets = [UUID(move["destination"]["placementId"]) for move in moves]
        with _cost_candidate_session(self.engine, authorized_group_id=f.group) as session:
            for source, target in zip(sources, targets):
                first, second = (session.get(Placement, (f.group, pid)) for pid in (source, target))
                self.assertEqual(second.purchase_store, "Shop")
                self.assertEqual(detail_values(session, first), detail_values(session, second))
            definition = session.get(TypeDetailDefinition, (f.group, f.length))
            session.merge(PlacementDetailValue(group_id=f.group, placement_id=targets[1], **value_fields(definition, 4)))
        packing.undo(UUID(moves[0]["additionId"]), **active, idempotency_key="same")
        with self.assertRaisesRegex(StockConflict, "Incompatible stock"):
            packing.undo(UUID(moves[1]["additionId"]), **active, idempotency_key="different")
        reads = CostInventoryReadService(self.engine, check_access=lambda *_: True)
        # Only the primary barcode finds a Type here, as before (#246 review 3).
        for find in (reads.catalogue_by_barcode, reads.stock_by_barcode, reads.search,
                     lambda code, **scope: reads.stock_view(barcode=code, **scope), lambda code, **scope: reads.catalogue_items(query=code, **scope)):
            self.assertGreater(find("000123", **f.scope).total_count, 0)
            self.assertEqual(find("777", **f.scope).total_count, 0)
        rows = reads.search("cable", **f.scope).items
        self.assertEqual({tuple(sorted(row)) for row in rows}, {("container", "effectiveLocationId", "item", "placement")})

    def test_paused_cost_acquisition_undo_refuses_recorded_details(self):
        """As ordinary Undo, although the stock snapshot still matches (#246 review 5)."""
        from datetime import date
        from sqlalchemy import update
        from uuid6 import uuid7
        from services.boxtrack_application.cost_packing import CostPackingService
        from services.boxtrack_application.packing_history import scope_history
        from services.boxtrack_application.type_detail_rules import value_fields
        from services.boxtrack_persistence.database import _cost_candidate_session
        from services.boxtrack_persistence.models import (CostHouseholdMode, PackingAddition, PackingContinuation, PlacementCostComponent,
                                                          PlacementDetailValue, QuantityContractGate, TypeDetailDefinition)
        f, token = self._detail_fixture(), uuid7()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(PackingContinuation(group_id=f.group, account_id=f.account, session_id=token, container_id=f.box))
        with migration_fixture_session(self.engine, f.group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=f.group, minimum_contract=1))
        packing = CostPackingService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: True)
        active = {**f.scope, "packing_session_id": token}
        body = {"itemId": str(f.item), "quantity": {"amount": "3", "unit": "count"}, "containerId": str(f.box), "locationId": None,
                "purpose": None, "batchCode": None, "producedOn": None, "expiresOn": None, "purchaseDate": None, "store": None,
                "reference": None, "amount": "6", "currency": "CAD"}
        table = Placement.__table__
        def columns(session, pid, **values):  # no version change, so the snapshot still matches
            session.execute(update(table).where(table.c.group_id == f.group, table.c.id == pid).values(**values))
        def record(session, pid):
            definition = session.get(TypeDetailDefinition, (f.group, f.length))
            session.add(PlacementDetailValue(group_id=f.group, placement_id=pid, **value_fields(definition, 3)))
        def state(pid):
            with _cost_candidate_session(self.engine, authorized_group_id=f.group) as session:
                scope_history(session, f.account)
                row = session.get(Placement, (f.group, pid))
                addition = session.scalar(select(PackingAddition).where(PackingAddition.group_id == f.group).order_by(PackingAddition.id.desc()))
                cost = session.scalars(select(PlacementCostComponent.amount).where(
                    PlacementCostComponent.group_id == f.group, PlacementCostComponent.placement_id == pid)).all()
                return row.quantity, row.version, cost, addition.undone_at_ms
        for name, change in {"value": record, "store": lambda session, pid: columns(session, pid, purchase_store="Shop"),
                             "date": lambda session, pid: columns(session, pid, purchased_on=date(2021, 5, 1))}.items():
            with self.subTest(name):
                bought = packing.acquire(body, **active, idempotency_key="buy " + name)
                pid = UUID(bought["placementId"])
                with _cost_candidate_session(self.engine, authorized_group_id=f.group) as session:
                    change(session, pid)
                before = state(pid)
                self.assertEqual((before[0], before[3]), (3, None))
                with self.assertRaisesRegex(StockConflict, "cannot be removed"):
                    packing.undo(UUID(bought["additionId"]), **active, idempotency_key="undo " + name)
                self.assertEqual(state(pid), before)
        # Without details, Undo works as before.
        bought = packing.acquire(body, **active, idempotency_key="buy plain")
        packing.undo(UUID(bought["additionId"]), **active, idempotency_key="undo plain")
        self.assertEqual(state(UUID(bought["placementId"]))[0], 0)

    def test_details_stay_out_of_history_receipts_and_the_hosted_projection(self):
        from uuid6 import uuid7
        from services.boxtrack_application.packing_sessions import PackingSessionService
        from services.boxtrack_application.packing_history import scope_history
        from services.boxtrack_persistence.models import PackingAddition
        f, marker = self._detail_fixture(), "Marker-" + uuid7().hex
        sessions = PackingSessionService(self.engine, display_names=lambda ids: {}, check_access=lambda *_: True, check_permission=lambda *_: True)
        token = sessions.open(f.box, None, **f.scope)["sessionId"]
        source = self._segment(f, 5, box=f.other_box, note=marker, columns={"purchase_store": marker})
        f.stock.transfer_placement(source, {"quantity": 2, "containerId": str(f.box), "packingSessionId": token},
                                   **f.scope, expected_version=1, idempotency_key="move")
        self._undo(f.stock, f.group, f.account, token, self._additions(f.group, f.account, UUID(token))[0], "undo")
        f.stock.consume_placement(source, {"quantity": 1}, **f.scope, expected_version=3, idempotency_key="use")
        self.assertIn(marker, json.dumps(f.reads.placement_information(source, **f.scope)))  # the marker is real
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            scope_history(session, f.account)
            stored = [row for model, fields in ((InventoryActivity, ("details",)), (CreationReceipt, ("response",)),
                                                (PackingAddition, ("source_before", "result")))
                      for row in session.execute(select(*(getattr(model, name) for name in fields)).where(model.group_id == f.group))]
        self.assertGreaterEqual(len(stored), 7)
        self.assertNotIn(marker, repr(stored))
        # Without the local opt-in, as in the hosted contract, nothing is added.
        hosted = InventoryReadService(self.engine, check_access=lambda *_: True)
        self.assertEqual(set(hosted.search("cable", **f.scope).items[0]), {"item", "placement", "container", "effectiveLocationId"})
        self.assertEqual(set(hosted.catalogue_items(**f.scope).items[0]), {"id", "groupId", "version", "name", "upc", "category"})
        for page in (hosted.search("cable", **f.scope), hosted.container_placements(f.other_box, **f.scope), f.reads.container_placements(f.other_box, **f.scope),
                     f.reads.activity(**f.scope), f.reads.item_activity(f.item, **f.scope)):
            self.assertNotIn(marker, json.dumps(page.items))

    def test_type_details_are_isolated_between_households(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import PlacementDetailValue, TypeBarcode, TypeDetailDefinition
        ids = tuple(uuid7() for _ in range(4))  # identical IDs expose a missing predicate on MariaDB
        mine, theirs = self._detail_fixture(ids=ids), self._detail_fixture(ids=ids)
        with inventory_session(self.engine, authorized_group_id=theirs.group) as session:
            session.get(TypeDetailDefinition, (theirs.group, theirs.colour)).label = "Foreign label"
            session.add(TypeBarcode(group_id=theirs.group, type_id=theirs.item, code="4242", position=1))
        placement = self._segment(mine, 1, length=3)
        with inventory_session(self.engine, authorized_group_id=theirs.group) as session:
            session.add(Placement(group_id=theirs.group, id=placement, item_id=theirs.item, container_id=theirs.box, quantity=9))
        self._record(theirs, placement, length=99, note="Foreign note")
        self._segment(theirs, 6, length=3)
        seen = json.dumps([mine.reads.item_information(mine.item, **mine.scope), mine.reads.catalogue_items(**mine.scope).items,
                           mine.reads.stock_view(**mine.scope).items, mine.reads.container_stock(mine.box, **mine.scope).items,
                           mine.reads.search("cable", **mine.scope).items, mine.reads.placement_information(placement, **mine.scope)])
        self.assertNotIn("Foreign", seen)
        self.assertNotIn("4242", seen)
        self.assertNotIn(str(theirs.group), seen)
        row = mine.reads.placement_information(placement, **mine.scope)
        self.assertEqual([d["value"] for d in row["details"]], ["3"])
        self.assertEqual(row["displayGroup"]["members"], [{"placementId": str(placement), "quantity": 1, "purpose": None}])
        # Same Type, same box and no values on either side: only the household differs.
        plain = self._segment(mine, 2)
        self._segment(theirs, 5)
        group = mine.reads.placement_information(plain, **mine.scope)["displayGroup"]
        self.assertEqual((group["quantity"], [m["placementId"] for m in group["members"]]), (2, [str(plain)]))
        # Even the definition and segment IDs are the same: a foreign value must
        # not pull my unanswered segment into the group.
        shared, one, two = (uuid7() for _ in range(3))
        for household, answered in ((mine, one), (theirs, two)):
            with inventory_session(self.engine, authorized_group_id=household.group) as session:
                session.add(TypeDetailDefinition(group_id=household.group, id=shared, type_id=household.item, key="shared",
                                                 label="Shared", kind="short_text", position=9, splits_display=True))
                session.add_all([Placement(group_id=household.group, id=pid, item_id=household.item, container_id=household.other_box,
                                           quantity=1) for pid in (one, two)])
                session.flush()
                session.add(PlacementDetailValue(group_id=household.group, placement_id=answered, definition_id=shared,
                                                 type_id=household.item, kind="short_text", text_value="Same"))
        group = mine.reads.placement_information(one, **mine.scope)["displayGroup"]
        self.assertEqual((group["quantity"], [m["placementId"] for m in group["members"]]), (1, [str(one)]))
        for read in (mine.reads.catalogue_by_barcode, mine.reads.stock_by_barcode, mine.reads.search):
            self.assertEqual(read("4242", **mine.scope).total_count, 0)
        with self.assertRaises(InventoryNotFound):
            mine.reads.item_information(theirs.item, group_id=theirs.group, account_id=mine.account)
        if self.postgres:
            for model in (TypeDetailDefinition, PlacementDetailValue, TypeBarcode):
                with self.engine.connect() as conn:  # no household selected
                    self.assertEqual(conn.execute(select(func.count()).select_from(model)).scalar_one(), 0)
                with inventory_session(self.engine, authorized_group_id=mine.group) as session:
                    self.assertEqual(set(session.scalars(select(model.group_id))), {mine.group})

    def test_export_knows_the_tables_of_the_earlier_revision(self):
        """Against the real 0037 schema, not a list (#246 review 6)."""
        from services.boxtrack_persistence.inventory_export import EXCLUDED_TABLES, EXPORTED_TABLES, exported_tables_at
        at_0037 = exported_tables_at("0037_packing_sessions")
        excluded_later = {"segment_detail_changes", "barcode_lookup_cache", "setting_types"}  # 0039, 0041, 0042
        self.assertEqual(set(at_0037) | set(EXCLUDED_TABLES) - excluded_later | {"alembic_version"}, self.tables_at_0037)
        for revision in ("0038_type_details", "0039_segment_detail_changes"):
            self.assertEqual(set(exported_tables_at(revision)), set(EXPORTED_TABLES) - {"household_settings", "setting_values"})
        for revision in ("0040_household_settings", "0041_barcode_lookup"):
            self.assertEqual(set(exported_tables_at(revision)), set(EXPORTED_TABLES) - {"setting_values"})
        self.assertEqual(exported_tables_at("0042_settings_registry"), EXPORTED_TABLES)

    def test_household_export_includes_type_details(self):
        import tempfile
        import zipfile
        from datetime import date
        from services.boxtrack_persistence.inventory_export import capture, write_archive, verify_archive
        f, other = self._detail_fixture(), self._detail_fixture()
        self._segment(other, 1, length=5)
        self._segment(f, 2, length=3, colour="white", note="Keep", columns={"purchased_on": date(2021, 5, 1), "purchase_store": "Shop"})
        tables = capture(self.engine, f.group)["tables"]
        self.assertEqual({name: len(tables[name]) for name in ("type_detail_definitions", "placement_detail_values", "type_barcodes")},
                         {"type_detail_definitions": 3, "placement_detail_values": 3, "type_barcodes": 1})
        with tempfile.TemporaryDirectory() as directory:
            path = write_archive(capture(self.engine, f.group), f"{directory}/out")
            self.assertEqual(verify_archive(path)["tableCounts"]["placement_detail_values"], 3)
            with zipfile.ZipFile(path) as archive:
                exported = json.loads(archive.read("tables/placement_detail_values.json"))
                segment, = json.loads(archive.read("tables/placements.json"))
        self.assertEqual({(row["kind"], row["text_value"], json.dumps(row["number_value"])) for row in exported},
                         {("number", None, json.dumps({"$type": "decimal", "value": "3.000000"})), ("choice_single", "white", "null"), ("long_text", "Keep", "null")})
        self.assertEqual((segment["purchased_on"], segment["purchase_store"]), ({"$type": "date", "value": "2021-05-01"}, "Shop"))

    # --- Phase 6b: writes of details, barcodes and group members (#178) ----------

    def _set(self, f, placement, version, *, quantity=None, key=None, service=None, scope=None, **values):
        """A detail write; `values` are named after fixture definitions, or built-in."""
        from uuid6 import uuid7
        return (service or f.writes).set_segment_details(placement, self._detail_body(f, quantity, values), **(scope or f.scope),
                                                         expected_version=version, idempotency_key=key or uuid7().hex)

    @staticmethod
    def _detail_body(f, quantity, values):
        body = {name: values.pop(name) for name in ("purchasedOn", "purchaseStore") if name in values}
        if values:
            body["details"] = [{"definitionId": str(getattr(f, name)), "value": value} for name, value in values.items()]
        if quantity is not None:
            body["quantity"] = quantity
        return body

    def _undo_details(self, f, result, key=None, **scope):
        from uuid6 import uuid7
        return f.writes.undo_segment_details(UUID(result["changeId"]), {}, **{**f.scope, **scope}, idempotency_key=key or uuid7().hex)

    def _stored(self, f):
        """Every stored attribute of every segment, except the versions, and the versions."""
        from services.boxtrack_persistence.models import PlacementDetailValue
        with inventory_session(self.engine, authorized_group_id=f.group, quantity_contract=getattr(f, "contract", 1)) as session:
            values = {}
            for row in session.scalars(select(PlacementDetailValue).where(PlacementDetailValue.group_id == f.group)):
                values.setdefault(row.placement_id, {})[row.definition_id] = (
                    row.kind, row.text_value, row.number_value, row.date_value, row.bool_value, row.choice_keys)
            rows = session.scalars(select(Placement).where(Placement.group_id == f.group)).all()
            facts = {row.id: ({name: getattr(row, name) for name in Placement.__table__.columns.keys() if name not in ("id", "version")},
                              values.pop(row.id, {})) for row in rows}
            self.assertEqual(values, {})  # no value outlives its segment
            return facts, {row.id: row.version for row in rows}

    def _reason(self, reason, operation):
        from services.boxtrack_application.type_detail_rules import DetailConflict
        with self.assertRaises(DetailConflict) as caught:
            operation()
        self.assertEqual(caught.exception.reason, reason)

    def _define(self, f, *, item=None, **fields):
        from uuid6 import uuid7
        body = {"key": "x" + uuid7().hex, "label": "X", "kind": "short_text", **fields}
        return f.writes.create_definition(item or f.item, body, **f.scope, idempotency_key=uuid7().hex)

    def _edit(self, f, definition, version, key=None, item=None, **change):
        from uuid6 import uuid7
        return f.writes.update_definition(item or f.item, UUID(str(definition)), change, **f.scope, expected_version=version,
                                          idempotency_key=key or uuid7().hex)

    def _barcode(self, f, version, *, item=None, key=None, scope=None, **body):
        from uuid6 import uuid7
        return f.writes.change_barcodes(item or f.item, body, **(scope or f.scope), expected_version=version, idempotency_key=key or uuid7().hex)

    @contextmanager
    def _held(self, operation, result):
        """Run one detail write in a thread, stopped between its change and its
        commit. Yields once it is there; it commits about a second later."""
        from services.boxtrack_application.detail_writes import DetailWriteService
        started, original, first = Barrier(2, timeout=10), DetailWriteService._once, [True]
        def slow(service, name, change, **options):
            hold = name == operation and first.pop() if first else False
            def held(session):
                answer = change(session)
                session.flush()
                started.wait()
                session.execute(text("SELECT pg_sleep(1)" if self.postgres else "SELECT SLEEP(1)"))
                return answer
            return original(service, name, held if hold else change, **options)
        with patch.object(DetailWriteService, "_once", slow), ThreadPoolExecutor(1) as pool:
            saving = pool.submit(result)
            started.wait()
            yield
            saving.result(10)

    def test_type_details_can_be_created_edited_archived_and_restored(self):
        from uuid6 import uuid7
        f = self._detail_fixture()
        listed = lambda **page: f.reads.item_details(f.item, **f.scope, **page)
        self.assertEqual([(d["key"], d["archived"]) for d in listed().items], [("length", False), ("colour", False), ("remark", False)])
        body = {"key": "tones", "label": " Tones ", "kind": "choice_multi", "options": self.COLOURS, "splitsDisplay": True, "unit": None}
        made = f.writes.create_definition(f.item, body, **f.scope, idempotency_key="make")
        self.assertEqual(made, {"id": made["id"], "version": 1, "key": "tones", "label": "Tones", "kind": "choice_multi", "unit": None,
                                "options": self.COLOURS, "splitsDisplay": True, "position": 3, "archived": False})  # after the last one
        edited = self._edit(f, made["id"], 1, key="edit", label="Shades", position=0, splitsDisplay=False)
        self.assertEqual(edited, {**made, "version": 2, "label": "Shades", "position": 0, "splitsDisplay": False})
        self.assertEqual([d["key"] for d in listed().items], ["length", "tones", "colour", "remark"])  # equal positions: by key
        # A retry returns the first answer, also after later changes; another body does not.
        archived = self._edit(f, made["id"], 2, archived=True)
        self.assertEqual(archived, {**edited, "version": 3, "archived": True})
        self.assertEqual(f.writes.create_definition(f.item, body, **f.scope, idempotency_key="make"), made)
        self.assertEqual(self._edit(f, made["id"], 1, key="edit", label="Shades", position=0, splitsDisplay=False), edited)
        with self.assertRaises(CreationConflict):
            self._edit(f, made["id"], 1, key="edit", label="Other")
        self.assertEqual([(d["key"], d["archived"]) for d in listed().items],
                         [("length", False), ("colour", False), ("remark", False), ("tones", True)])
        self.assertEqual((listed(page=2, page_size=3).total_count, [d["key"] for d in listed(page=2, page_size=3).items]), (4, ["tones"]))
        self.assertNotIn("tones", [d["key"] for d in f.reads.item_information(f.item, **f.scope)["item"]["details"]])
        # The key stays taken, so a new kind needs a new key.
        self._reason("detail_key_used", lambda: f.writes.create_definition(
            f.item, {**body, "kind": "date", "options": None}, **f.scope, idempotency_key="again"))
        self.assertEqual(self._edit(f, made["id"], 3, archived=False), {**edited, "version": 4})
        with self.assertRaises(InventoryPreconditionRequired):
            self._edit(f, made["id"], None, label="X")
        for version in (1, 3, 5):
            with self.assertRaises(InventoryVersionMismatch):
                self._edit(f, made["id"], version, label="X")
        for change in ({}, {"kind": "date"}, {"key": "new"}, {"label": None}, {"label": " "}, {"unit": "cm"}, {"options": None}, {"options": []},
                       {"splitsDisplay": None}, {"splitsDisplay": 1}, {"position": -1}, {"position": 10000}, {"position": True}, {"archived": None}):
            with self.subTest(change=change), self.assertRaises(ValueError) as caught:
                self._edit(f, made["id"], 4, **change)
            self.assertNotIsInstance(caught.exception, (StockConflict, InventoryVersionMismatch))
        with self.assertRaises(ValueError):
            self._edit(f, f.note, 1, splitsDisplay=True)  # long text
        for bad in ({"label": "No key", "kind": "date"}, {**body, "key": None}, {**body, "kind": None}, {**body, "extra": 1},
                    {**body, "key": "Tones 2"}, {**body, "key": "t2", "options": [{"key": "a"}]}):
            with self.subTest(create=bad), self.assertRaises(ValueError):
                f.writes.create_definition(f.item, bad, **f.scope, idempotency_key=uuid7().hex)
        with self.assertRaisesRegex(ValueError, "Receipt key"):
            f.writes.create_definition(f.item, {**body, "key": "nokey"}, **f.scope)
        self.assertEqual(listed().total_count, 4)
        # Another Type's definition is not found through this Type.
        other = uuid7()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(CatalogueItem(group_id=f.group, id=other, name="Other"))
        for operation in (lambda: self._edit(f, made["id"], 4, item=other, label="X"), lambda: self._define(f, item=uuid7()),
                          lambda: f.reads.item_details(uuid7(), **f.scope), lambda: self._edit(f, uuid7(), 1, label="X")):
            with self.assertRaises(InventoryNotFound):
                operation()

    def test_definition_changes_touch_display_grouping_but_no_stock(self):
        f = self._detail_fixture()
        white, black = self._segment(f, 2, length=3, colour="white"), self._segment(f, 1, length=3, colour="black")
        before = self._stored(f)
        groups = lambda: [f.reads.placement_information(pid, **f.scope)["displayGroup"] for pid in (white, black)]
        self.assertEqual([g["quantity"] for g in groups()], [2, 1])
        self._edit(f, f.colour, 1, splitsDisplay=False)
        self.assertEqual([(g["quantity"], g["label"]) for g in groups()], [(3, "USB-C cable (3')")] * 2)
        self._edit(f, f.colour, 2, splitsDisplay=True)
        self.assertEqual([g["quantity"] for g in groups()], [2, 1])
        # Archived: the values stay readable and stop splitting.
        self._edit(f, f.colour, 3, archived=True)
        self.assertEqual([(g["quantity"], g["label"]) for g in groups()], [(3, "USB-C cable (3')")] * 2)
        row = f.reads.placement_information(white, **f.scope)
        self.assertEqual([(d["key"], d["value"], d["archived"]) for d in row["details"]], [("length", "3", False), ("colour", "white", True)])
        self._edit(f, f.colour, 4, archived=False)
        self.assertEqual([g["quantity"] for g in groups()], [2, 1])
        self.assertEqual(self._stored(f), before)  # and no segment version moved

    def test_twenty_active_details_also_limits_restoring(self):
        from services.boxtrack_application.type_detail_rules import MAX_ACTIVE_DEFINITIONS, new_definition
        f = self._detail_fixture()
        self.assertEqual(MAX_ACTIVE_DEFINITIONS, 20)
        added = [self._define(f) for _ in range(16)]
        self._edit(f, added[0]["id"], 1, archived=True)
        # A restore waits for another writer of this Type, then counts what it saved.
        with ThreadPoolExecutor(1) as pool:
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                for n in range(2):
                    new_definition(session, group_id=f.group, type_id=f.item, key=f"last{n}", label="Last", kind="date")
                waiting = pool.submit(self._edit, f, added[0]["id"], 2, archived=False)
                with self.assertRaises(FutureTimeout):
                    waiting.result(1)
            self._reason("detail_limit", lambda: waiting.result(10))
        self._reason("detail_limit", lambda: self._define(f))
        self._edit(f, added[0]["id"], 2, label="Still editable while archived")
        self._edit(f, added[1]["id"], 1, archived=True)
        self._edit(f, added[0]["id"], 3, archived=False)
        self._reason("detail_limit", lambda: self._edit(f, added[1]["id"], 2, archived=False))
        self._edit(f, added[2]["id"], 1, label="Other edits are not limited", archived=False)
        self.assertEqual(sum(not d["archived"] for d in f.reads.item_details(f.item, **f.scope).items), 20)
        # Two restores for the last place: the second waits for the first.
        self._edit(f, added[3]["id"], 1, archived=True)
        with self._held("updateTypeDetail", lambda: self._edit(f, added[3]["id"], 2, archived=False)):
            self._reason("detail_limit", lambda: self._edit(f, added[1]["id"], 2, archived=False))
        self.assertEqual(sum(not d["archived"] for d in f.reads.item_details(f.item, **f.scope).items), 20)

    def test_an_option_in_use_cannot_be_removed(self):
        f = self._detail_fixture()
        option = lambda key, label=None: {"key": key, "label": label or key}
        # Keys that a substring or a LIKE wildcard would mix up.
        keys = ["red", "red_dark", "redxdark", "dark", "a"]
        for name, kind in (("one", "choice_single"), ("many", "choice_multi")):
            setattr(f, name, UUID(self._define(f, key=name, label=name, kind=kind, options=[option(key) for key in keys])["id"]))
        segment, used_up = self._segment(f, 1, one="red_dark", many=("redxdark", "a")), self._segment(f, 0, one="a", many=("dark",))
        for definition, used in ((f.one, {"red_dark", "a"}), (f.many, {"redxdark", "a", "dark"})):
            version = 1
            for gone in keys:
                left = [option(key) for key in keys if key != gone]
                with self.subTest(definition=definition, gone=gone):
                    if gone in used:
                        self._reason("option_in_use", lambda: self._edit(f, definition, version, options=left))
                    else:
                        self.assertEqual(self._edit(f, definition, version, options=left)["options"], left)
                        self._edit(f, definition, version + 1, options=[option(key) for key in keys])
                        version += 2
            # Used options can be renamed and reordered; the stored key does not change.
            renamed = [option(key, key.upper()) for key in reversed(keys)]
            self.assertEqual(self._edit(f, definition, version, options=renamed)["options"], renamed)
        row = f.reads.placement_information(segment, **f.scope)
        self.assertEqual([(d["value"], d["display"]) for d in row["details"]], [("red_dark", "RED_DARK"), (["a", "redxdark"], "A + REDXDARK")])
        # Also while the value is only being saved: the edit waits, then sees it.
        version = next(d["version"] for d in f.reads.item_details(f.item, **f.scope).items if d["id"] == str(f.one))
        with self._held("setSegmentDetails", lambda: self._set(f, segment, 1, one="red")):
            self._reason("option_in_use", lambda: self._edit(f, f.one, version, options=[option(key) for key in keys if key != "red"]))
        self.assertEqual(self._edit(f, f.one, version, options=[option(key) for key in keys if key != "red_dark"])["version"], version + 1)
        with self.assertRaises(ValueError):
            self._set(f, segment, 2, one="red_dark")

    def test_details_of_a_whole_segment_change_in_place(self):
        from datetime import date
        from decimal import Decimal
        from uuid6 import uuid7
        f = self._detail_fixture()
        for kind, fields in (("yes_no", {}), ("date", {}), ("short_text", {}), ("choice_multi", {"options": self.COLOURS})):
            setattr(f, kind, UUID(self._define(f, kind=kind, label=kind, **fields)["id"]))
        segment, bystander = self._segment(f, 3, colour="red", columns={"purchase_store": "Old"}), self._segment(f, 3, colour="red")
        untouched = self._stored(f)[0][bystander]
        result = self._set(f, segment, 1, length="-12.50", colour="white", note=" Two\nlines ", yes_no=False, date="2020-02-29", short_text=" One line ",
                           choice_multi=["white", "black"], purchasedOn="2021-05-01", purchaseStore=" Shop ")
        self.assertEqual(result, {"changeId": result["changeId"], "source": {"placementId": str(segment), "version": 2, "quantity": 3}, "created": None})
        facts, versions = self._stored(f)
        columns, values = facts[segment]
        self.assertEqual((columns["purchased_on"], columns["purchase_store"], columns["quantity"], versions[segment]), (date(2021, 5, 1), "Shop", 3, 2))
        self.assertEqual(values, {f.length: ("number", None, Decimal("-12.500000"), None, None, None), f.colour: ("choice_single", "white", None, None, None, None),
                                  f.note: ("long_text", "Two\nlines", None, None, None, None), f.yes_no: ("yes_no", None, None, None, False, None),
                                  f.date: ("date", None, None, date(2020, 2, 29), None, None), f.short_text: ("short_text", "One line", None, None, None, None),
                                  f.choice_multi: ("choice_multi", None, None, None, None, ("black", "white"))})
        # Naming every unit is the same; what is not named stays; null clears; a no-op still advances.
        self.assertIsNone(self._set(f, segment, 2, quantity=3, note=None, purchaseStore=None)["created"])
        self.assertEqual(self._set(f, segment, 3, note=None)["source"]["version"], 4)
        columns, values = self._stored(f)[0][segment]
        self.assertEqual((columns["purchased_on"], columns["purchase_store"]), (date(2021, 5, 1), None))
        self.assertEqual(set(values), {f.length, f.colour, f.yes_no, f.date, f.short_text, f.choice_multi})
        self.assertEqual(self._stored(f)[0][bystander], untouched)
        self.assertEqual(self._set(f, segment, 4, length="-0.000")["source"]["version"], 5)
        self.assertEqual([d["value"] for d in f.reads.placement_information(segment, **f.scope)["details"] if d["key"] == "length"], ["0"])
        self._reason("no_change", lambda: self._set(f, segment, 5, quantity=1, length="-0"))
        before = self._stored(f)
        for bad in (dict(length=3), dict(length="3,5"), dict(length="1e3"), dict(length="0.1234567"), dict(length="+1"), dict(length="01"), dict(length="NaN"),
                    dict(length="1234567890123"), dict(colour="blue"), dict(colour=["red"]), dict(colour=True), dict(note=" "), dict(note="x" * 2001), dict(yes_no="yes"),
                    dict(yes_no=0), dict(date="2021-02-30"), dict(date="0999-01-01"), dict(date="20210501"), dict(short_text="Two\nlines"), dict(short_text="x" * 201),
                    dict(choice_multi=[]), dict(choice_multi=["red", "red"]), dict(choice_multi="red"), dict(choice_multi=[["red"]]), dict(purchasedOn="May"),
                    dict(purchasedOn=2021), dict(purchasedOn="0999-01-01"), dict(purchaseStore=""), dict(purchaseStore="a\nb"), dict(purchaseStore="x" * 201), dict(quantity=1),
                    dict(quantity=0, colour="red"), dict(quantity=True, colour="red"), dict(quantity="1", colour="red"), dict(quantity=-1, colour="red")):
            with self.subTest(bad=bad), self.assertRaises(ValueError) as caught:
                self._set(f, segment, 5, **bad)
            self.assertNotIsInstance(caught.exception, StockConflict)
        one = {"definitionId": str(f.colour), "value": "red"}
        for body in ({}, {"details": []}, {"details": [one, one]}, {"details": one}, {"details": [{**one, "kind": "x"}]}, {"details": [{"definitionId": "x", "value": "red"}]},
                     {"details": [one], "extra": 1}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                f.writes.set_segment_details(segment, body, **f.scope, expected_version=5, idempotency_key=uuid7().hex)
        with self.assertRaisesRegex(StockConflict, "Insufficient"):
            self._set(f, segment, 5, quantity=4, colour="red")
        with self.assertRaisesRegex(StockConflict, "Used-up"):
            self._set(f, self._segment(f, 0), 1, colour="red")
        for version in (1, 4, 6):
            with self.assertRaises(InventoryVersionMismatch):
                self._set(f, segment, version, colour="red")
        with self.assertRaises(InventoryPreconditionRequired):
            self._set(f, segment, None, colour="red")
        with self.assertRaisesRegex(ValueError, "Receipt key"):
            f.writes.set_segment_details(segment, {"details": [one]}, **f.scope, expected_version=5)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(CatalogueItem(group_id=f.group, id=(other := uuid7()), name="Other Type"))
        f.foreign, f.missing = UUID(self._define(f, item=other)["id"]), uuid7()
        for operation in (lambda: self._set(f, segment, 5, foreign="x"), lambda: self._set(f, segment, 5, missing="x"), lambda: self._set(f, uuid7(), 1, colour="red")):
            with self.assertRaises(InventoryNotFound):
                operation()
        facts, versions = self._stored(f)
        self.assertEqual({pid: (facts[pid], versions[pid]) for pid in before[0]}, {pid: (before[0][pid], before[1][pid]) for pid in before[0]})
        # An archived detail takes no new value, but an old one can still be cleared.
        self._edit(f, f.colour, 1, archived=True)
        self._reason("detail_archived", lambda: self._set(f, segment, 5, colour="red"))
        self._set(f, segment, 5, colour=None)
        self.assertNotIn(f.colour, self._stored(f)[0][segment][1])

    def test_details_of_some_units_split_them_off_with_every_attribute(self):
        from datetime import date
        from uuid6 import uuid7
        from services.boxtrack_application.segment_identity import COMPARED
        from services.boxtrack_persistence.models import StockLot
        f = self._detail_fixture()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(StockLot(group_id=f.group, id=(lot := uuid7()), item_id=f.item, batch_code="B1"))
        columns = {"location_id": f.room, "location_note": "Top", "notes": "Same reel", "lot_id": lot, "purpose": "sale",
                   "purchased_on": date(2021, 5, 1), "purchase_store": "Old shop"}
        self.assertEqual(set(columns) | {"item_id", "quantity_unit", "container_id"}, set(COMPARED))
        source = self._segment(f, 10, box=f.box, columns=columns, length=3, colour="white", note="Keep")
        before = self._stored(f)[0][source]
        result = self._set(f, source, 1, quantity=4, colour="black", purchaseStore="New shop")
        part = UUID(result["created"]["placementId"])
        facts, versions = self._stored(f)
        self.assertEqual(result["source"], {"placementId": str(source), "version": 2, "quantity": 6})
        self.assertEqual(result["created"], {"placementId": str(part), "version": versions[part], "quantity": 4})
        self.assertEqual(versions[source], 2)
        self.assertEqual(facts[source], ({**before[0], "quantity": 6}, before[1]))
        self.assertEqual(facts[part], ({**before[0], "quantity": 4, "purchase_store": "New shop"},
                                       {**before[1], f.colour: ("choice_single", "black", None, None, None, None)}))
        # Clearing for one unit splits as well, also from a segment that split off itself.
        cleared = self._set(f, part, versions[part], quantity=1, colour=None, note=None)
        unit = UUID(cleared["created"]["placementId"])
        self.assertEqual(self._stored(f)[0][unit], ({**facts[part][0], "quantity": 1}, {f.length: before[1][f.length]}))
        rows = f.reads.item_placements(f.item, **f.scope).items
        self.assertEqual(sorted(row["placement"]["quantity"] for row in rows), [1, 3, 6])
        self.assertEqual({row["displayGroup"]["label"]: row["displayGroup"]["quantity"] for row in rows},
                         {"USB-C cable (3', White)": 6, "USB-C cable (3', Black)": 3, "USB-C cable (3')": 1})
        # Nothing to change: no needless twin. Refusals leave everything as it was.
        now = self._stored(f)
        self._reason("no_change", lambda: self._set(f, source, 2, quantity=2, colour="white", length="3.0", purchasedOn="2021-05-01"))
        with self.assertRaises(ValueError):
            self._set(f, source, 2, quantity=2, colour="blue")
        with self.assertRaises(InventoryVersionMismatch):
            self._set(f, source, 1, quantity=2, colour="red")
        self.assertEqual(self._stored(f), now)

    def test_the_split_primitive_refuses_what_is_not_a_split(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_application.quantities import Quantity
        from services.boxtrack_application.segment_identity import may_merge, merge_back, split_segment
        from services.boxtrack_persistence.models import IndividualAsset
        f, asset = self._detail_fixture(), uuid7()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(IndividualAsset(group_id=f.group, id=asset, item_id=f.item))
        count = lambda n: Quantity(Decimal(n), "count")
        source, unit = self._segment(f, 3, colour="red"), self._segment(f, 1, columns={"asset_id": asset})
        for pid, quantity in ((source, 3), (source, 4), (source, 0), (unit, 1)):
            before = self._stored(f)
            with self.subTest(pid=pid, quantity=quantity), self.assertRaises(StockConflict):
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    split_segment(session, session.get(Placement, (f.group, pid)), count(quantity), "count")
            self.assertEqual(self._stored(f), before)
        # Equal right after the split, whatever the segment records; and exactly reversible.
        before = self._stored(f)[0]
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            row = session.get(Placement, (f.group, source))
            part = split_segment(session, row, count(1), "count")
            self.assertEqual((row.quantity, row.version, part.quantity, part.version), (2, 2, 1, 1))
            self.assertTrue(may_merge(session, row, part))
            merge_back(session, row, part, "count")
        self.assertEqual((self._stored(f)[0], self._stored(f)[1][source]), (before, 3))

    def test_an_identified_unit_changes_in_place_and_measured_stock_as_a_whole(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_application.detail_writes import DetailWriteService
        from services.boxtrack_application.measured_stock_reads import CanonicalStockReadService
        from services.boxtrack_persistence.database import QuantityContractRequired
        from services.boxtrack_persistence.models import QuantityContractGate, QuantityHouseholdMode
        f = self._detail_fixture()
        source = self._segment(f, 3, colour="red")
        unit = UUID(f.updates.set_placement_asset(source, {"serialNumber": "S1", "modelNumber": None, "identifyOne": True},
                                                  **f.scope, expected_version=1)["placementId"])
        for version, quantity, colour in ((1, None, "white"), (2, 1, "black")):
            result = self._set(f, unit, version, quantity=quantity, colour=colour)
            self.assertEqual((result["created"], result["source"]["version"]), (None, version + 1))
        asset = self._stored(f)[0][unit][0]["asset_id"]
        self.assertIsNotNone(asset)
        self._undo_details(f, result)
        self.assertEqual((self._stored(f)[0][unit][0]["asset_id"], self._stored(f)[0][unit][1][f.colour][1]), (asset, "white"))
        # Measured stock exists only behind the candidate contract.
        yarn, wool = uuid7(), uuid7()
        with migration_fixture_session(self.engine, f.group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(QuantityHouseholdMode(group_id=f.group, minimum_contract=2))
            session.flush()
            session.add(CatalogueItem(group_id=f.group, id=yarn, name="Yarn", quantity_unit="g", measured_contract=2))
            session.flush()
            session.add(Placement(group_id=f.group, id=wool, item_id=yarn, location_id=f.room, quantity=Decimal("12.5"), quantity_unit="g"))
        with self.assertRaises(QuantityContractRequired):
            self._set(f, wool, 1, purchaseStore="Shop")
        measured = DetailWriteService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: True, canonical_quantities=True)
        grams = lambda amount: {"amount": amount, "unit": "g"}
        for part in ("0.500000", "12.499999"):
            self._reason("measured_whole_only", lambda: self._set(f, wool, 1, service=measured, quantity=grams(part), purchaseStore="Shop"))
        with self.assertRaisesRegex(StockConflict, "Insufficient"):
            self._set(f, wool, 1, service=measured, quantity=grams("13.000000"), purchaseStore="Shop")
        with self.assertRaisesRegex(StockConflict, "basis"):
            self._set(f, wool, 1, service=measured, quantity={"amount": "1", "unit": "count"}, purchaseStore="Shop")
        whole = self._set(f, wool, 1, service=measured, quantity=grams("12.500000"), purchaseStore="Shop")
        self.assertEqual((whole["source"], whole["created"]), ({"placementId": str(wool), "version": 2, "quantity": grams("12.500000")}, None))
        self.assertEqual(self._set(f, wool, 2, service=measured, purchasedOn="2021-05-01")["source"]["version"], 3)
        counted = self._set(f, source, 2, service=measured, quantity={"amount": "1", "unit": "count"}, colour="black")
        self.assertEqual((counted["source"]["quantity"], counted["created"]["quantity"]), (1, 1))  # as other receipts; v2 projects them
        reads = CanonicalStockReadService(self.engine, check_access=lambda *_: True, type_details=True)
        self.assertEqual(reads.display_group_members(wool, **f.scope).items, ({"placementId": str(wool), "quantity": grams("12.500000"), "purpose": None, "version": 3},))
        self.assertEqual([(row["kind"], row["quantity"]) for row in reads.item_activity(yarn, **f.scope).items], [("details_changed", grams("12.500000"))] * 2)
        self.assertEqual(reads.item_activity(f.item, **f.scope).items[0]["quantity"], {"amount": "1", "unit": "count"})

    def test_a_detail_change_is_saved_once_per_key(self):
        from services.boxtrack_application.detail_writes import DetailWriteService
        f = self._detail_fixture()
        source = self._segment(f, 5, colour="red")
        first = self._set(f, source, 1, quantity=2, key="retry", colour="white")
        after = self._stored(f)
        for _ in range(2):  # the version is old by now, but this is the same request
            self.assertEqual(self._set(f, source, 1, quantity=2, key="retry", colour="white"), first)
        self.assertEqual(self._stored(f), after)
        for other in (dict(quantity=3, colour="white"), dict(quantity=2, colour="black"), dict(colour="white")):
            with self.assertRaises(CreationConflict):
                self._set(f, source, 1, key="retry", **other)
        # Access is checked again before any replay, and nothing was written for a refusal.
        revoked = DetailWriteService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: False)
        with self.assertRaises(InventoryWriteForbidden):
            self._set(f, source, 1, quantity=2, key="retry", colour="white", service=revoked)
        with self.assertRaises(InventoryVersionMismatch):
            self._set(f, source, 1, key="failed", colour="black")
        self.assertEqual(self._set(f, source, 2, key="failed", colour="black")["source"]["version"], 3)
        # The same key at the same time: one change, two equal answers.
        with ThreadPoolExecutor(2) as pool:
            barrier = Barrier(2)
            def send():
                barrier.wait()
                return self._set(f, source, 3, quantity=1, key="twice", colour="red")
            answers = [future.result(10) for future in [pool.submit(send), pool.submit(send)]]
        self.assertEqual(answers[0], answers[1])
        self.assertEqual(sorted(row["quantity"] for row, _ in self._stored(f)[0].values()), [1, 2, 2])
        # Undo has its own key and is replayed the same way.
        undone = self._undo_details(f, answers[0], key="undo")
        self.assertEqual(self._undo_details(f, answers[0], key="undo"), undone)
        with self.assertRaises(StockConflict):
            self._undo_details(f, answers[0], key="undo with another key")

    def test_concurrent_writers_of_one_segment(self):
        f = self._detail_fixture()
        def race(*operations):
            barrier = Barrier(len(operations))
            def run(operation):
                barrier.wait()
                try:
                    return operation()
                except (InventoryVersionMismatch, StockConflict) as error:
                    return error
            with ThreadPoolExecutor(len(operations)) as pool:
                return [future.result(15) for future in [pool.submit(run, operation) for operation in operations]]
        for quantity in (None, 2):
            source = self._segment(f, 6, colour="red")
            results = race(*(lambda colour=colour: self._set(f, source, 1, quantity=quantity, colour=colour) for colour in ("white", "black")))
            self.assertEqual(sorted(type(result).__name__ for result in results), ["InventoryVersionMismatch", "dict"])
        # Against a move and a use: exactly one wins, and no unit is lost.
        for other in (lambda pid: f.stock.transfer_placement(pid, {"quantity": 2, "containerId": str(f.other_box)}, **f.scope, expected_version=1, idempotency_key="move" + pid.hex),
                      lambda pid: f.stock.consume_placement(pid, {"quantity": 2}, **f.scope, expected_version=1, idempotency_key="use" + pid.hex)):
            for _ in range(3):
                source = self._segment(f, 6, colour="red")
                before = set(self._stored(f)[0])
                results = race(lambda: self._set(f, source, 1, quantity=2, colour="white"), lambda: other(source))
                self.assertEqual(sorted(type(result).__name__ for result in results), ["InventoryVersionMismatch", "dict"])
                facts = self._stored(f)[0]
                total = sum(facts[pid][0]["quantity"] for pid in {source} | (set(facts) - before))
                self.assertEqual(total, 4 if isinstance(results[1], dict) and "remaining" not in results[1] else 6)
        # Two Undos of one split, and Undo against another edit of the part.
        source = self._segment(f, 6, colour="red")
        change = self._set(f, source, 1, quantity=2, colour="white")
        results = race(lambda: self._undo_details(f, change), lambda: self._undo_details(f, change))
        self.assertEqual(sorted(type(result).__name__ for result in results), ["StockConflict", "dict"])
        change = self._set(f, source, 3, quantity=2, colour="white")
        part = UUID(change["created"]["placementId"])
        def edit_part():
            try:
                return self._set(f, part, change["created"]["version"], colour="black")
            except InventoryNotFound as error:  # already merged back
                return error
        results = race(lambda: self._undo_details(f, change), edit_part)
        self.assertEqual([isinstance(result, dict) for result in results].count(True), 1)
        self.assertEqual(sum(self._stored(f)[0][pid][0]["quantity"] for pid in (source, part) if pid in self._stored(f)[0]), 6)
        # Changes of neighbouring segments follow each other and never fail each other.
        for _ in range(5):
            pair = [self._segment(f, 2, colour="red") for _ in range(4)]
            results = race(*(lambda pid=pid: self._set(f, pid, 1, quantity=1, colour="white", note="n") for pid in pair))
            self.assertEqual([type(result) for result in results], [dict] * 4)

    def test_undo_restores_a_detail_change_exactly(self):
        from datetime import date
        f = self._detail_fixture()
        columns = {"purchased_on": date(2021, 5, 1), "purchase_store": "Old shop", "notes": "Note"}
        source = self._segment(f, 5, columns=columns, length=3, note="Before")
        before = self._stored(f)
        in_place = self._set(f, source, 1, length=None, colour="white", note="After", purchasedOn=None, purchaseStore="New")
        undone = self._undo_details(f, in_place)
        self.assertEqual(undone, {"changeId": in_place["changeId"], "undoneAt": undone["undoneAt"],
                                  "source": {"placementId": str(source), "version": 3, "quantity": 5}})
        self.assertRegex(undone["undoneAt"], r"^20\d\d-.*Z$")
        self.assertEqual(self._stored(f), (before[0], {source: 3}))  # versions never go back
        split = self._set(f, source, 3, quantity=2, colour="white", purchaseStore="New")
        self.assertEqual(len(self._stored(f)[0]), 2)
        self.assertEqual(self._undo_details(f, split)["source"], {"placementId": str(source), "version": 5, "quantity": 5})
        self.assertEqual(self._stored(f), (before[0], {source: 5}))
        for change in (in_place, split):
            with self.assertRaises(StockConflict):
                self._undo_details(f, change)
        # An old value of a detail that was archived since comes back; it is still the Type's.
        white = self._set(f, source, 5, colour="white")
        black = self._set(f, source, 6, colour="black")
        self._edit(f, f.colour, 1, archived=True)
        self._undo_details(f, black)
        self.assertEqual(self._stored(f)[0][source][1][f.colour][1], "white")
        with self.assertRaises(StockConflict):  # one step only: this one was superseded
            self._undo_details(f, white)

    def test_undo_of_details_is_refused_when_anything_changed_since(self):
        from uuid6 import uuid7
        from sqlalchemy import update
        f = self._detail_fixture()
        move = lambda pid, version: f.stock.transfer_placement(pid, {"quantity": 1, "containerId": str(f.other_box)}, **f.scope, expected_version=version, idempotency_key=uuid7().hex)
        use = lambda pid, version: f.stock.consume_placement(pid, {"quantity": 1}, **f.scope, expected_version=version, idempotency_key=uuid7().hex)
        sell = lambda pid, version: f.updates.update_stock_details(pid, {"action": "allocate", "quantity": 3, "purpose": "sale"}, **f.scope, expected_version=version)
        edit = lambda pid, version: self._set(f, pid, version, note="Later")
        def bypass(pid, _version):  # no version, so only the merge guard can notice
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                table = Placement.__table__
                session.execute(update(table).where(table.c.group_id == f.group, table.c.id == pid).values(notes="Changed"))
        def refused(change, message="changed since"):
            before = self._stored(f)
            with self.assertRaisesRegex(StockConflict, message):
                self._undo_details(f, change)
            self.assertEqual(self._stored(f), before)
        for name, later in {"move": move, "use": use, "purpose": sell, "details": edit}.items():
            with self.subTest(in_place=name):
                source = self._segment(f, 3, colour="red")
                change = self._set(f, source, 1, colour="white")
                later(source, 2)
                refused(change)
            for side in ("source", "created"):
                with self.subTest(split=name, side=side):
                    change = self._set(f, self._segment(f, 6, colour="red"), 1, quantity=3, colour="white")
                    later(UUID(change[side]["placementId"]), change[side]["version"])
                    refused(change)
        for side in ("source", "created"):
            with self.subTest(split="bypass", side=side):
                change = self._set(f, self._segment(f, 6, colour="red"), 1, quantity=3, colour="white")
                bypass(UUID(change[side]["placementId"]), None)
                refused(change, "cannot be merged")
        # A later change that was itself undone does not make the first one undoable again.
        source = self._segment(f, 3, colour="red")
        first = self._set(f, source, 1, colour="white")
        self._undo_details(f, self._set(f, source, 2, colour="black"))
        refused(first)
        # The option of the old value is gone: refuse instead of a value without a meaning.
        change = self._set(f, self._segment(f, 3, colour="black"), 1, colour="white")
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            from services.boxtrack_persistence.models import PlacementDetailValue
            session.execute(PlacementDetailValue.__table__.delete().where(PlacementDetailValue.group_id == f.group, PlacementDetailValue.text_value == "black"))
        self._edit(f, f.colour, 1, options=[option for option in self.COLOURS if option["key"] != "black"])
        refused(change, "details changed since")
        # Someone else's change is not found, and Undo takes no other field.
        change = self._set(f, self._segment(f, 3), 1, colour="white")
        for operation in (lambda: self._undo_details(f, change, account_id=uuid7()), lambda: self._undo_details(f, {"changeId": str(uuid7())})):
            with self.assertRaises(InventoryNotFound):
                operation()
        with self.assertRaises(ValueError):
            f.writes.undo_segment_details(UUID(change["changeId"]), {"quantity": 1}, **f.scope, idempotency_key="body")
        self._undo_details(f, change)

    def test_packing_receipts_notice_detail_changes_and_otherwise_undo_as_before(self):
        from services.boxtrack_application.packing_sessions import PackingSessionService
        f = self._detail_fixture()
        sessions = PackingSessionService(self.engine, display_names=lambda ids: {}, check_access=lambda *_: True, check_permission=lambda *_: True)
        token = sessions.open(f.box, None, **f.scope)["sessionId"]
        def packed(key, quantity):
            source = self._segment(f, 5, box=f.other_box, colour="red")
            result = f.stock.transfer_placement(source, {"quantity": quantity, "containerId": str(f.box), "packingSessionId": token},
                                                **f.scope, expected_version=1, idempotency_key=key)
            return source, UUID(result["destination"]["id"]), self._additions(f.group, f.account, UUID(token))[0]
        def acquired(key):
            added = f.stock.create_packed_placement(f.box, {"itemId": str(f.item), "quantity": 2, "packingSessionId": token}, **f.scope, idempotency_key=key)
            return UUID(added["id"]), self._additions(f.group, f.account, UUID(token))[0]
        undo = lambda addition: self._undo(f.stock, f.group, f.account, token, addition, "undo " + addition["id"])
        # A segment beside it changes its details; the packing action itself is untouched.
        source, moved, addition = packed("plain", 2)
        self._set(f, self._segment(f, 2, colour="red"), 1, quantity=1, colour="white")
        undo(addition)
        self.assertEqual(self._stored(f)[0][source][0]["quantity"], 5)
        for name, pick in {"moved part": lambda source, moved: (moved, 1), "remaining part": lambda source, moved: (source, 2)}.items():
            with self.subTest(name):
                source, moved, addition = packed(name, 2)
                target, version = pick(source, moved)
                change = self._set(f, target, version, colour="white")
                with self.assertRaisesRegex(StockConflict, "changed since packing"):
                    undo(addition)
                self._undo_details(f, change)
                with self.assertRaisesRegex(StockConflict, "changed since packing"):
                    self._undo(f.stock, f.group, f.account, token, addition, "again " + name)
        added, addition = acquired("add")
        self._set(f, added, 1, colour="white", quantity=1)
        with self.assertRaisesRegex(StockConflict, "changed since packing"):
            undo(addition)
        added, addition = acquired("add plain")
        undo(addition)
        self.assertNotIn(added, self._stored(f)[0])

    def test_detail_history_holds_ids_and_counts_and_forgets_old_values(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import SegmentDetailChange
        f, marker = self._detail_fixture(), "Marker-" + uuid7().hex
        code = str(uuid7().int)
        source = self._segment(f, 5, note=marker, columns={"purchase_store": marker})
        def kept():
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                return {row.id: row.previous_values for row in session.scalars(select(SegmentDetailChange).where(SegmentDetailChange.group_id == f.group))}
        first = self._set(f, source, 1, note=marker + "2", purchaseStore=marker + "2")
        self.assertEqual(kept(), {UUID(first["changeId"]): {"details": {str(f.note): marker}, "purchaseStore": marker}})
        second = self._set(f, source, 2, quantity=2, note=None, purchaseStore=marker + "3")
        self.assertEqual({key: value is None for key, value in kept().items()}, {UUID(first["changeId"]): True, UUID(second["changeId"]): False})
        self._undo_details(f, second)
        third = self._set(f, source, 4, quantity=2, note=marker + "4")
        self._set(f, UUID(third["created"]["placementId"]), third["created"]["version"], purchasedOn="2021-05-01")  # the part, not the source
        self.assertEqual([value for value in kept().values() if value is not None], [{"details": {}, "purchasedOn": None}])
        self._barcode(f, 1, action="add", code=code)
        self._barcode(f, 2, action="remove", code=code)
        self._define(f, label="Label-" + marker)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            events = session.scalars(select(InventoryActivity).where(InventoryActivity.group_id == f.group).order_by(InventoryActivity.id)).all()
            receipts = session.execute(select(CreationReceipt.operation, CreationReceipt.response).where(CreationReceipt.group_id == f.group)).all()
        history = json.dumps([[event.kind, event.subject_type, event.details] for event in events])
        for secret in (marker, code):
            self.assertNotIn(secret, history)
            self.assertNotIn(secret, json.dumps([response for operation, response in receipts if operation != "createTypeDetail"]))
        self.assertEqual({operation for operation, _ in receipts}, {"setSegmentDetails", "undoSegmentDetails", "changeTypeBarcodes", "createTypeDetail"})
        split = next(event.details for event in events if event.details.get("createdPlacementId"))
        self.assertEqual(split, {"operation": "set_details", "itemId": str(f.item), "changeId": second["changeId"], "definitionIds": [str(f.note)],
                                 "fields": ["purchaseStore"], "quantity": 2, "createdPlacementId": second["created"]["placementId"], "version": 3})
        # The item's history shows a change of Item details as a number of units, newest first. Other segment edits stay out.
        f.updates.update_stock_details(source, {"action": "allocate", "quantity": 1, "purpose": "sale"}, **f.scope, expected_version=5)
        rows = f.reads.item_activity(f.item, **f.scope).items
        self.assertEqual([(row["kind"], row.get("quantity")) for row in rows],
                         [("metadata_changed", None)] * 3 + [("details_changed", 2), ("details_changed", 2), ("details_change_undone", 2), ("details_changed", 2), ("details_changed", 5)])
        self.assertEqual({tuple(sorted(row)) for row in rows if row["kind"].startswith("details")}, {("kind", "occurredAt", "quantity")})
        self.assertEqual({tuple(sorted(row)) for row in rows if row["kind"] == "metadata_changed"}, {("kind", "occurredAt")})
        page = f.reads.item_activity(f.item, **f.scope, page=2, page_size=5)
        self.assertEqual((page.total_count, page.items), (8, rows[5:]))
        # Readers that did not opt in, such as the paused cost candidate, keep the history they had.
        plain = InventoryReadService(self.engine, check_access=lambda *_: True).item_activity(f.item, **f.scope)
        self.assertEqual((plain.total_count, plain.items), (3, rows[:3]))

    def test_replaced_values_are_erased_after_24_hours_and_undo_is_refused(self):
        """Owner decision of 2026-12-28. No background job: every detail write erases what expired."""
        from uuid6 import uuid7
        from services.boxtrack_application import detail_writes
        from services.boxtrack_persistence.models import SegmentDetailChange
        table, day, start = SegmentDetailChange.__table__, 24 * 60 * 60 * 1000, 1_800_000_000_000
        ids = tuple(uuid7() for _ in range(4))
        f, other = self._detail_fixture(ids=ids), self._detail_fixture(ids=ids)
        at = lambda moment: patch.object(detail_writes, "_now_ms", lambda: moment)
        def kept(household=f):
            with inventory_session(self.engine, authorized_group_id=household.group) as session:
                rows = session.execute(select(table).where(table.c.group_id == household.group)).all()
            self.assertEqual([row.previous_values is None for row in rows], [row.undoable_until_ms is None for row in rows])
            return {str(row.id): row.undoable_until_ms for row in rows if row.previous_values is not None}
        def changed(moment, household=f, **options):
            with at(moment):
                return self._set(household, self._segment(household, 3, colour="red"), 1, colour="white", **options)
        # Until the last millisecond it works, for a split as well.
        for options in ({}, {"quantity": 1}):
            change = changed(start, **options)
            self.assertEqual(kept(), {change["changeId"]: start + day})
            with at(start + day - 1):
                self.assertEqual(self._undo_details(f, change)["source"]["quantity"], 3)
            self.assertEqual(kept(), {})
        # From then on it is refused, and although it is refused, the value is erased.
        for options in ({}, {"quantity": 1}):
            change, stored = changed(start, **options), self._stored(f)
            with at(start + day), self.assertRaisesRegex(StockConflict, "changed since"):
                self._undo_details(f, change)
            self.assertEqual((kept(), self._stored(f)), ({}, stored))
            with at(start), self.assertRaises(StockConflict):  # erased is final, whatever the clock says
                self._undo_details(f, change)
        # The age itself refuses too, not only the missing value.
        change = changed(start)
        with patch.object(detail_writes, "_erase_expired", lambda *_: None), at(start + day), self.assertRaises(StockConflict):
            self._undo_details(f, change)
        self.assertEqual(kept(), {change["changeId"]: start + day})
        # A retry of an Undo that was done in time still gets its answer.
        change = changed(start + 5)
        with at(start + 6):
            undone = self._undo_details(f, change, key="in time")
        with at(start + 2 * day):
            self.assertEqual(self._undo_details(f, change, key="in time"), undone)
        # Any detail write of the household erases, also a refused one, a retry and one of someone else.
        target, version = self._segment(f, 3, colour="red"), f.reads.item_barcodes(f.item, **f.scope)["version"]
        with at(start):
            done = self._set(f, target, 1, colour="black", key="done")
            other_change = self._set(other, self._segment(other, 3, colour="red"), 1, colour="white")
        writes = {
            "create a detail": lambda: self._define(f), "edit a detail": lambda: self._edit(f, f.note, 1, label="Renamed"),
            "add a barcode": lambda: self._barcode(f, version, action="add", code="5"), "change another item": lambda: self._set(f, target, 2, colour="white"),
            "retry": lambda: self.assertEqual(self._set(f, target, 1, colour="black", key="done"), done),
            "stale": lambda: self._set(f, target, 1, colour="red"), "invalid": lambda: self._set(f, target, 3, colour="blue"),
            "limit": lambda: self._barcode(f, version + 1, action="add", code="5"), "unknown undo": lambda: self._undo_details(f, {"changeId": str(uuid7())}),
            "another account": lambda: self._set(f, target, 3, colour="red", scope={**f.scope, "account_id": uuid7()})}
        refused = {"stale": InventoryVersionMismatch, "invalid": ValueError, "limit": StockConflict, "unknown undo": InventoryNotFound}
        for name, write in writes.items():
            with self.subTest(write=name):
                expired, fresh = [changed(start)["changeId"] for _ in range(2)], changed(start + 1)["changeId"]
                self.assertLessEqual({*expired, fresh}, set(kept()))
                with at(start + day):
                    if name in refused:
                        with self.assertRaises(refused[name]):
                            write()
                    else:
                        write()
                self.assertFalse(set(expired) & set(kept()))
                self.assertIn(fresh, kept())  # one millisecond younger
        self.assertEqual(kept(other), {other_change["changeId"]: start + day})  # not this household's to erase
        # An authorized request erases before anything in it is checked (#257 review 2).
        no_uuidv7, detail = UUID(int=1), {"key": "k", "label": "K", "kind": "date"}
        undo_id = UUID(changed(start + 1)["changeId"])
        send = lambda operation, *arguments, **options: getattr(f.writes, operation)(*arguments, **{**f.scope, "idempotency_key": "x", **options})
        invalid = {
            "no details": lambda: send("set_segment_details", target, {"details": []}, expected_version=3),
            "nothing to change": lambda: send("set_segment_details", target, {}, expected_version=3),
            "quantity alone": lambda: send("set_segment_details", target, {"quantity": 1}, expected_version=3),
            "bad quantity": lambda: send("set_segment_details", target, {"purchaseStore": None, "quantity": 0}, expected_version=3),
            "no body": lambda: send("set_segment_details", target, None, expected_version=3),
            "no version": lambda: send("set_segment_details", target, {"purchaseStore": None}),
            "no key": lambda: send("set_segment_details", target, {"purchaseStore": None}, expected_version=3, idempotency_key=None),
            "bad segment ID": lambda: send("set_segment_details", no_uuidv7, {"purchaseStore": None}, expected_version=3),
            "undo with fields": lambda: send("undo_segment_details", undo_id, {"quantity": 1}),
            "undo without a key": lambda: send("undo_segment_details", undo_id, {}, idempotency_key=None),
            "undo of a bad ID": lambda: send("undo_segment_details", no_uuidv7, {}),
            "empty definition": lambda: send("create_definition", f.item, {}),
            "definition without a key": lambda: send("create_definition", f.item, detail, idempotency_key=None),
            "definition of a bad ID": lambda: send("create_definition", no_uuidv7, detail),
            "empty edit": lambda: send("update_definition", f.item, f.note, {}, expected_version=2),
            "edit without a version": lambda: send("update_definition", f.item, f.note, {"label": "X"}),
            "edit of a bad ID": lambda: send("update_definition", f.item, no_uuidv7, {"label": "X"}, expected_version=2),
            "no barcode action": lambda: send("change_barcodes", f.item, {}, expected_version=version + 1),
            "bad barcode": lambda: send("change_barcodes", f.item, {"action": "add", "code": "x"}, expected_version=version + 1),
            "barcodes without a version": lambda: send("change_barcodes", f.item, {"action": "add", "code": "6"})}
        for name, write in invalid.items():
            with self.subTest(invalid=name):
                expired, fresh = changed(start)["changeId"], changed(start + 1)["changeId"]
                stored = self._stored(f)
                with at(start + day), self.assertRaises(ValueError):
                    write()
                self.assertEqual((expired in kept(), fresh in kept(), self._stored(f)), (False, True, stored))
        # Without permission nothing happens at all, whether the request is valid or not.
        waiting = changed(start)["changeId"]
        denied = {"no permission": (InventoryWriteForbidden, dict(check_access=lambda *_: True, check_permission=lambda *_: False)),
                  "no access": (InventoryNotFound, dict(check_access=lambda *_: False, check_permission=lambda *_: True))}
        for name, (error, checks) in denied.items():
            service = detail_writes.DetailWriteService(self.engine, **checks)
            for body in ({"purchaseStore": None}, {}):
                with self.subTest(denied=name, body=body), at(start + day), self.assertRaises(error):
                    service.set_segment_details(target, body, **f.scope, expected_version=3, idempotency_key="x")
                self.assertIn(waiting, kept())
        # Also when another household has a change with the same ID.
        mine = changed(start)["changeId"]
        with inventory_session(self.engine, authorized_group_id=other.group) as session:
            session.execute(table.update().where(table.c.group_id == other.group, table.c.id == UUID(other_change["changeId"])).values(id=UUID(mine)))
        with at(start + day):
            self._define(f)
        self.assertEqual((mine in kept(), kept(other)), (False, {mine: start + day}))
        # Their expired change does not take my younger one with the same ID along.
        younger = changed(start + 1)["changeId"]
        with inventory_session(self.engine, authorized_group_id=other.group) as session:
            session.execute(table.update().where(table.c.group_id == other.group, table.c.id == UUID(mine)).values(id=UUID(younger)))
        with at(start + day):
            self._define(f)
        self.assertIn(younger, kept())
        with at(start + day):
            self._define(other)
        self.assertEqual(kept(other), {})
        # Many at once: nobody waits forever or fails, and everything is erased.
        segments = [self._segment(f, 3, colour="red") for _ in range(4)]
        for _ in range(25):
            changed(start)
        with at(start + 3 * day), ThreadPoolExecutor(4) as pool:
            barrier = Barrier(4)
            def write(pid):
                barrier.wait()
                return self._set(f, pid, 1, quantity=1, colour="white")["changeId"]
            made = {future.result(15) for future in [pool.submit(write, pid) for pid in segments]}
        self.assertEqual(kept(), dict.fromkeys(made, start + 4 * day))

    def test_barcodes_can_be_added_removed_and_reordered(self):
        from uuid6 import uuid7
        f = self._detail_fixture()
        def state(item=None):
            row = f.reads.item_information(item or f.item, **f.scope)["item"]
            own = f.reads.item_barcodes(item or f.item, **f.scope)
            self.assertEqual((own["version"], own["barcodes"], own["itemId"]), (row["version"], row["barcodes"], row["id"]))
            return row["version"], row["upc"], row["barcodes"]
        self.assertEqual(state(), (1, "000123", ["000123"]))
        added = self._barcode(f, 1, key="add", action="add", code="00777")
        self.assertEqual(added, {"itemId": str(f.item), "version": 2, "barcodeCount": 2})
        self.assertEqual(state(), (2, "000123", ["000123", "00777"]))
        self._barcode(f, 2, action="add", code="9" * 64)
        self.assertEqual(self._barcode(f, 1, key="add", action="add", code="00777"), added)  # replayed
        self._reason("barcode_used", lambda: self._barcode(f, 3, action="add", code="00777"))
        self._barcode(f, 3, action="add", code="777")  # another barcode: zeros count
        self._barcode(f, 4, action="reorder", barcodes=["777", "9" * 64, "000123", "00777"])
        self.assertEqual(state(), (5, "777", ["777", "9" * 64, "000123", "00777"]))
        self._barcode(f, 5, action="remove", code="9" * 64)
        self.assertEqual(state(), (6, "777", ["777", "000123", "00777"]))
        self._barcode(f, 6, action="remove", code="777")
        self.assertEqual(state(), (7, "000123", ["000123", "00777"]))
        self.assertEqual(f.reads.catalogue_by_barcode("777", **f.scope).total_count, 0)
        self.assertEqual(f.reads.catalogue_by_barcode("00777", **f.scope).total_count, 1)
        for body in (dict(action="add", code=" 5"), dict(action="add", code=""), dict(action="add", code="5\n"), dict(action="add", code="\uff15"), dict(action="add", code="1" * 65),
                     dict(action="add", code="12a"), dict(action="add", code=5), dict(action="add"), dict(action="add", code="5", barcodes=[]), dict(action="remove", code="5"),
                     dict(action="reorder", barcodes=["000123"]), dict(action="reorder", barcodes=["000123", "00777", "5"]), dict(action="reorder", barcodes=["000123", "000123"]),
                     dict(action="reorder", barcodes="000123"), dict(action="reorder", code="5"), dict(action="clear"), dict()):
            with self.subTest(body=body), self.assertRaises(ValueError) as caught:
                self._barcode(f, 7, **body)
            self.assertNotIsInstance(caught.exception, StockConflict)
        for version in (6, 8):
            with self.assertRaises(InventoryVersionMismatch):
                self._barcode(f, version, action="add", code="5")
        with self.assertRaises(InventoryPreconditionRequired):
            self._barcode(f, None, action="add", code="5")
        for operation in (lambda: self._barcode(f, 1, item=uuid7(), action="add", code="5"), lambda: f.reads.item_barcodes(uuid7(), **f.scope)):
            with self.assertRaises(InventoryNotFound):
                operation()
        self.assertEqual(state(), (7, "000123", ["000123", "00777"]))
        # Another Type of the household may have the same barcode.
        creates = InventoryCreateService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: True)
        twin = UUID(creates.create_catalogue_item({"name": "Twin"}, **f.scope)["id"])
        self.assertEqual(state(twin), (1, None, []))
        self._barcode(f, 1, item=twin, action="add", code="00777")
        self.assertEqual(state(twin), (2, "00777", ["00777"]))
        self.assertEqual({row["id"] for row in f.reads.catalogue_by_barcode("00777", **f.scope).items}, {str(f.item), str(twin)})
        # Barcodes that change during the read never come with the new version.
        original, version = InventoryReader.type_barcodes, state()[0]
        def between(reader, type_ids):
            with patch.object(InventoryReader, "type_barcodes", original):
                self._barcode(f, version, action="reorder", barcodes=["00777", "000123"])
            return original(reader, type_ids)
        with patch.object(InventoryReader, "type_barcodes", between):
            self.assertEqual(f.reads.item_barcodes(f.item, **f.scope)["version"], version)
        self._barcode(f, version + 1, action="reorder", barcodes=["000123", "00777"])
        # At most 20, whichever way they come.
        for n in range(18):
            self._barcode(f, 9 + n, action="add", code=f"5{n:03}")
        self.assertEqual(len(state()[2]), 20)
        self._reason("barcode_limit", lambda: self._barcode(f, 27, action="add", code="6"))
        self._barcode(f, 27, action="remove", code="5000")
        with ThreadPoolExecutor(2) as pool:  # two at once for the last place
            barrier = Barrier(2)
            def add(code):
                barrier.wait()
                try:
                    return self._barcode(f, 28, action="add", code=code)
                except InventoryVersionMismatch as error:
                    return error
            results = [future.result(10) for future in [pool.submit(add, "61"), pool.submit(add, "62")]]
        self.assertEqual(sorted(type(result).__name__ for result in results), ["InventoryVersionMismatch", "dict"])
        self._reason("barcode_limit", lambda: self._barcode(f, 29, action="add", code="63"))
        self.assertEqual(len(state()[2]), 20)
        self.assertEqual(f.updates.update_catalogue_item(f.item, {"upc": "64"}, **f.scope, expected_version=29)["upc"], "64")  # replaces the first
        self.assertEqual((state()[1], state()[2][0], len(state()[2])), ("64", "64", 20))

    def test_editing_upc_keeps_the_other_barcodes_and_legacy_text(self):
        from services.boxtrack_persistence.models import TypeBarcode
        f = self._detail_fixture()
        state = lambda: (lambda row: (row["upc"], row["barcodes"]))(f.reads.item_information(f.item, **f.scope)["item"])
        version = lambda: f.reads.item_barcodes(f.item, **f.scope)["version"]
        def edit(**fields):
            result = f.updates.update_catalogue_item(f.item, fields, **f.scope, expected_version=version())
            self.assertEqual((result["upc"], result["version"]), (state()[0], version()))
            return state()
        def codes(*wanted, upc):
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                session.execute(TypeBarcode.__table__.delete().where(TypeBarcode.group_id == f.group, TypeBarcode.type_id == f.item))
                session.execute(CatalogueItem.__table__.update().where(CatalogueItem.group_id == f.group, CatalogueItem.id == f.item).values(upc=upc))
                session.add_all([TypeBarcode(group_id=f.group, type_id=f.item, code=code, position=n) for n, code in enumerate(wanted)])
        # Clearing removes the first barcode and the next one moves up, until none is left.
        codes("000123", "777", "888", upc="000123")
        self.assertEqual(edit(name="Renamed"), ("000123", ["000123", "777", "888"]))
        self.assertEqual(edit(upc=None), ("777", ["777", "888"]))
        self.assertEqual(f.reads.catalogue_by_barcode("000123", **f.scope).total_count, 0)
        self.assertEqual(edit(upc=None), ("888", ["888"]))
        self.assertEqual(edit(upc=None), (None, []))
        self.assertEqual(edit(upc=None), (None, []))
        # Text that is no barcode, as 0038 left it: barcodes are kept beside it and never touch it.
        for legacy in ("ABC-123", " 000123", "\uff11\uff12", "1" * 65):
            with self.subTest(legacy=legacy):
                codes(upc=legacy)
                self._barcode(f, version(), action="add", code="777")
                self._barcode(f, version(), action="add", code="888")
                self.assertEqual(state(), (legacy, ["777", "888"]))
                self._barcode(f, version(), action="reorder", barcodes=["888", "777"])
                self._barcode(f, version(), action="remove", code="888")
                self.assertEqual(state(), (legacy, ["777"]))
                self._barcode(f, version(), action="remove", code="777")
                self.assertEqual(state(), (legacy, []))
                self._barcode(f, version(), action="add", code="999")
                self.assertEqual(edit(category="Cables"), (legacy, ["999"]))
                # Clearing it removes that text, no barcode, and the first barcode becomes upc.
                self.assertEqual(edit(upc=None), ("999", ["999"]))
        codes("777", upc="ABC-123")
        self.assertEqual(edit(upc="555"), ("555", ["555", "777"]))  # replaced on purpose
        self.assertEqual(edit(upc="XYZ"), ("XYZ", ["777"]))
        self.assertEqual(f.reads.catalogue_items(query="xyz", **f.scope).total_count, 1)
        # A 21st through upc is refused and changes nothing.
        full = [f"5{n:03}" for n in range(20)]
        codes(*full, upc="ABC-123")
        before = version()
        with self.assertRaisesRegex(ValueError, "at most 20 barcodes"):
            f.updates.update_catalogue_item(f.item, {"upc": "6"}, **f.scope, expected_version=before)
        self.assertEqual((state(), version()), (("ABC-123", full), before))
        self.assertEqual(edit(upc=None), ("5000", full))
        self.assertEqual(edit(upc=None), ("5001", full[1:]))

    def test_group_members_page_through_the_whole_group(self):
        f = self._detail_fixture()
        ids = sorted(self._segment(f, n + 1, length=3, columns={"purpose": "sale" if n % 3 == 0 else None}) for n in range(53))
        beside = [self._segment(f, 5, length=4), self._segment(f, 5, box=f.other_box, length=3), self._segment(f, 5, room=f.room, length=3), self._segment(f, 5)]
        self._set(f, ids[7], 1, note="Record only")
        members = lambda anchor, **page: f.reads.display_group_members(anchor, **f.scope, **page)
        facts, versions = self._stored(f)
        expected = [{"placementId": str(pid), "quantity": facts[pid][0]["quantity"], "purpose": facts[pid][0]["purpose"], "version": versions[pid]} for pid in ids]
        self.assertEqual(expected[7]["version"], 2)
        for size in (1, 7, 50, 53, 200):
            for anchor in (ids[0], ids[-1]):
                with self.subTest(size=size, anchor=anchor):
                    pages = [members(anchor, page=n + 1, page_size=size) for n in range(-(-53 // size))]
                    self.assertEqual([row for page in pages for row in page.items], expected)
                    self.assertEqual({(page.total_count, page.page_size) for page in pages}, {(53, size)})
                    self.assertEqual((members(anchor, page=len(pages) + 1, page_size=size).items), ())
        exact = f.reads.placement_information(ids[9], **f.scope)["displayGroup"]
        self.assertEqual([{**row, "version": 0} for row in expected[:50]], [{**row, "version": 0} for row in exact["members"]])
        for pid in beside:
            self.assertEqual([row["placementId"] for row in members(pid).items], [str(pid)])
        # A used-up segment is never a member. As an anchor it still finds its group.
        f.stock.consume_placement(ids[0], {"quantity": 1}, **f.scope, expected_version=1, idempotency_key="use")
        for anchor in (ids[0], ids[1]):
            self.assertEqual([row["placementId"] for row in members(anchor, page_size=200).items], [str(pid) for pid in ids[1:]])
        self.assertEqual(members(self._segment(f, 0, length=9)).items, ())
        for page in (dict(page=0), dict(page_size=0), dict(page_size=201), dict(page=True)):
            with self.subTest(page=page), self.assertRaises(ValueError):
                members(ids[1], **page)
        # Only readers that opted in have these reads.
        hosted = InventoryReadService(self.engine, check_access=lambda *_: True)
        for read in (lambda: hosted.display_group_members(ids[1], **f.scope), lambda: hosted.item_details(f.item, **f.scope), lambda: hosted.item_barcodes(f.item, **f.scope)):
            with self.assertRaisesRegex(RuntimeError, "not part of this contract"):
                read()

    def test_detail_writes_never_cross_households(self):
        """The same IDs in two households, so a missing household predicate shows."""
        from uuid6 import uuid7
        from services.boxtrack_application.detail_writes import DetailWriteService
        from services.boxtrack_persistence.models import SegmentDetailChange, TypeBarcode, TypeDetailDefinition
        ids = tuple(uuid7() for _ in range(4))
        mine, theirs = self._detail_fixture(ids=ids), self._detail_fixture(ids=ids)
        segment, definition = uuid7(), uuid7()
        for household, colour in ((mine, "red"), (theirs, "black")):
            with inventory_session(self.engine, authorized_group_id=household.group) as session:
                session.add(TypeDetailDefinition(group_id=household.group, id=definition, type_id=household.item, key="shared", label="Shared",
                                                 kind="choice_single", options=self.COLOURS, position=9))
                session.add(Placement(group_id=household.group, id=segment, item_id=household.item, container_id=household.box, quantity=4))
            household.shared = definition
            self._record(household, segment, shared=colour)
        def everything(household):
            with inventory_session(self.engine, authorized_group_id=household.group) as session:
                rows = lambda model: sorted(repr([getattr(row, name) for name in model.__table__.columns.keys()])
                                            for row in session.scalars(select(model).where(model.group_id == household.group)))
                return self._stored(household), rows(TypeDetailDefinition), rows(TypeBarcode), rows(SegmentDetailChange), rows(CatalogueItem)
        for household, own in ((mine, "000123"), (theirs, "0000777")):
            household.updates.update_catalogue_item(household.item, {"upc": own}, **household.scope, expected_version=1)
            self._barcode(household, 2, action="add", code="555")
        # Both ways: without a predicate, a query may still happen to find the right household first.
        for household, other, unused, own in ((mine, theirs, "black", "000123"), (theirs, mine, "red", "0000777")):
            before = everything(other)
            change = self._set(household, segment, 1, shared="white", purchaseStore="Changed")
            self._undo_details(household, change)
            split = self._set(household, segment, 3, quantity=1, shared="white")
            self._undo_details(household, split)
            keep = [option for option in self.COLOURS if option["key"] != unused]
            self._edit(household, definition, 1, options=keep, label="Changed")  # only the other household uses that one
            self._edit(household, definition, 2, archived=True)
            self.assertEqual([d["label"] for d in household.reads.item_details(household.item, **household.scope).items], ["Length", "Colour", "Remark", "Changed"])
            self._edit(household, definition, 3, archived=False)
            self.assertEqual(self._barcode(household, 3, action="add", code="4242")["barcodeCount"], 3)
            self._barcode(household, 4, action="reorder", barcodes=["4242", own, "555"])
            self._barcode(household, 5, action="reorder", barcodes=["4242", "555", own])
            self.assertEqual(household.reads.item_barcodes(household.item, **household.scope), {"itemId": str(household.item), "version": 6, "barcodes": ["4242", "555", own]})
            self._barcode(household, 6, action="remove", code="555")
            self.assertEqual(household.updates.update_catalogue_item(household.item, {"upc": None}, **household.scope, expected_version=7)["upc"], own)
            self.assertEqual(household.reads.item_barcodes(household.item, **household.scope)["barcodes"], [own])
            members = household.reads.display_group_members(segment, **household.scope)
            self.assertEqual([(row["placementId"], row["quantity"], row["version"]) for row in members.items], [(str(segment), 4, 5)])
            self.assertEqual(everything(other), before)
            self._barcode(household, 8, action="add", code="555")
        # Their 20 details are not mine, and neither is a Type that only they have.
        for _ in range(16):
            self._define(theirs)
        self._reason("detail_limit", lambda: self._define(theirs))
        self._define(mine)
        only_theirs = uuid7()
        with inventory_session(self.engine, authorized_group_id=theirs.group) as session:
            session.add(CatalogueItem(group_id=theirs.group, id=only_theirs, name="Only theirs", upc="1"))
        for operation in (lambda: self._define(mine, item=only_theirs), lambda: self._barcode(mine, 1, item=only_theirs, action="add", code="5"),
                          lambda: mine.reads.item_details(only_theirs, **mine.scope), lambda: mine.reads.item_barcodes(only_theirs, **mine.scope)):
            with self.assertRaises(InventoryNotFound):
                operation()
        # One account in two households, and even equal change IDs.
        table, shared_change = SegmentDetailChange.__table__, uuid7()
        for household in (mine, theirs):
            scope = {**household.scope, "account_id": mine.account}
            change = self._set(household, segment, 5, shared="white", scope=scope)
            with inventory_session(self.engine, authorized_group_id=household.group) as session:
                session.execute(table.update().where(table.c.group_id == household.group, table.c.id == UUID(change["changeId"])).values(id=shared_change))
        for household, other in ((theirs, mine), (mine, theirs)):
            before = everything(other)
            self._undo_details(household, {"changeId": str(shared_change)}, account_id=mine.account)
            self.assertEqual(everything(other), before)
        # Their household is not found with my account, whatever the ID.
        their_change = self._set(theirs, segment, 7, shared="white")
        before = everything(theirs)
        scope = {"group_id": theirs.group, "account_id": mine.account}
        for operation in (lambda: self._set(mine, segment, 8, shared="red", scope=scope), lambda: self._undo_details(mine, their_change),
                          lambda: self._undo_details(mine, their_change, group_id=theirs.group), lambda: self._barcode(mine, 4, scope=scope, action="add", code="5"),
                          lambda: mine.reads.display_group_members(segment, **scope), lambda: mine.reads.item_barcodes(mine.item, **scope),
                          lambda: mine.writes.create_definition(mine.item, {"key": "k", "label": "K", "kind": "date"}, **scope, idempotency_key="k")):
            with self.assertRaises(InventoryNotFound):
                operation()
        # The account of the change matters inside one household too, and update permission everywhere.
        with self.assertRaises(InventoryNotFound):
            self._undo_details(theirs, their_change, account_id=mine.account)
        asked = []
        denied = DetailWriteService(self.engine, check_access=lambda *_: True, check_permission=lambda account, group, permission: asked.append(permission))
        theirs.writes = denied
        for operation in (lambda: self._set(theirs, segment, 8, shared="red"), lambda: self._undo_details(theirs, their_change), lambda: self._define(theirs),
                          lambda: self._edit(theirs, definition, 4, label="X"), lambda: self._barcode(theirs, 4, action="add", code="5")):
            with self.assertRaises(InventoryWriteForbidden):
                operation()
        self.assertEqual(asked, ["boxtrack.inventory.update"] * 5)
        self.assertEqual(everything(theirs), before)
        if self.postgres:
            with self.engine.connect() as conn:  # no household selected
                self.assertEqual(conn.execute(select(func.count()).select_from(SegmentDetailChange)).scalar_one(), 0)
            with inventory_session(self.engine, authorized_group_id=mine.group) as session:
                self.assertEqual(set(session.scalars(select(SegmentDetailChange.group_id))), {mine.group})
                with self.assertRaises(DBAPIError) as caught, session.begin_nested():
                    session.execute(SegmentDetailChange.__table__.insert().values(group_id=theirs.group, id=uuid7(), account_id=mine.account,
                        placement_id=segment, placement_version=1, occurred_at_ms=1))
                self.assertEqual(caught.exception.orig.sqlstate, "42501")

    def test_detail_change_record_checks_and_paused_costing(self):
        from uuid6 import uuid7
        from services.boxtrack_persistence.database import QuantityContractRequired
        from services.boxtrack_persistence.inventory_export import capture
        from services.boxtrack_persistence.models import CostHouseholdMode, QuantityContractGate, SegmentDetailChange
        f = self._detail_fixture()
        segment = self._segment(f, 2)
        table = SegmentDetailChange.__table__
        def insert(**values):
            def run():
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    session.execute(table.insert().values(**{"group_id": f.group, "id": uuid7(), "account_id": f.account, "placement_id": segment,
                                                             "placement_version": 1, "occurred_at_ms": 1, **values}))
            return run
        for name, values in {"version": dict(placement_version=0), "created without version": dict(created_placement_id=uuid7()), "version without created": dict(created_version=1),
                             "created version": dict(created_placement_id=uuid7(), created_version=0), "created is the source": dict(created_placement_id=segment, created_version=1),
                             "undone but kept": dict(undone_at_ms=2, previous_values={"details": {}}, undoable_until_ms=3), "kept without an end": dict(previous_values={"details": {}}),
                             "an end without a value": dict(undoable_until_ms=3)}.items():
            with self.subTest(name):
                self.assert_constraint_violation(insert(**values), kind="check")
        self.assert_constraint_violation(insert(placement_id=uuid7()), kind="foreign_key")
        insert(created_placement_id=uuid7(), created_version=1, previous_values={"details": {}}, undoable_until_ms=3)()
        self.assertNotIn("segment_detail_changes", capture(self.engine, f.group)["tables"])
        # The record goes with its segment, so it never blocks removing one.
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.delete(session.get(Placement, (f.group, segment)))
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(table).where(table.c.group_id == f.group)), 0)
        # A household with the paused costing contract refuses these writes and reads, as all ordinary ones.
        segment = self._segment(f, 2)
        with migration_fixture_session(self.engine, f.group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=f.group, minimum_contract=1))
        for operation in (lambda: self._set(f, segment, 1, colour="red"), lambda: self._define(f), lambda: self._edit(f, f.colour, 1, label="X"),
                          lambda: self._barcode(f, 1, action="add", code="5"), lambda: self._undo_details(f, {"changeId": str(uuid7())}),
                          lambda: f.reads.display_group_members(segment, **f.scope)):
            with self.assertRaises(QuantityContractRequired):
                operation()

    # --- One read and one write for a whole display group (#263) ------------------

    def _group(self, f, anchor, scope=None):
        return f.reads.display_group_details(anchor, **(scope or f.scope))

    def _set_group(self, f, anchor, token=None, *, quantity=None, key=None, service=None, scope=None, **values):
        """A group write, by default with the token of a read just before it."""
        from uuid6 import uuid7
        scope = scope or f.scope
        return (service or f.writes).set_group_details(anchor, self._detail_body(f, quantity, values), **scope, idempotency_key=key or uuid7().hex,
                                                       expected_token=self._group(f, anchor, scope)["token"] if token is None else token)

    def _changes(self, f):
        """The Undo rows, and how much history and how many receipts there are."""
        from services.boxtrack_persistence.models import SegmentDetailChange
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            rows = session.scalars(select(SegmentDetailChange).where(SegmentDetailChange.group_id == f.group).order_by(SegmentDetailChange.id)).all()
            count = lambda model: session.scalar(select(func.count()).select_from(model).where(model.group_id == f.group))
            return ({row.id: (row.placement_id, row.placement_version, row.created_placement_id, row.previous_values, row.undone_at_ms) for row in rows},
                    count(InventoryActivity), count(CreationReceipt))

    def _shown(self, f, anchor):
        """(mixed, value) of every detail by key, and of Purchased and Store."""
        read = self._group(f, anchor)
        both = lambda shared: (shared["mixed"], shared["value"])
        return {**{detail["definition"]["key"]: both(detail) for detail in read["details"]}, "on": both(read["purchasedOn"]), "store": both(read["purchaseStore"])}

    def test_group_details_say_what_the_members_share(self):
        from datetime import date
        from uuid6 import uuid7
        f, marker = self._detail_fixture(), "Marker-" + uuid7().hex
        for key, kind, fields in (("braided", "yes_no", {}), ("tones", "choice_multi", {"options": self.COLOURS}), ("tested", "date", {}), ("old", "short_text", {"position": 0}), ("unused", "short_text", {"position": 0})):
            setattr(f, key, UUID(self._define(f, key=key, kind=kind, label=key.title(), **fields)["id"]))
        same = dict(length=3, tones=("white", "black"))
        columns = lambda **more: {"purchased_on": date(2021, 5, 1), **more}
        first = self._segment(f, 2, **same, note=marker, braided=False, tested=date(2024, 2, 29), old="Same", columns=columns(purchase_store=marker, purpose="sale"))
        second = self._segment(f, 3, **same, note=marker + "2", tested=date(2024, 2, 29), old="Same", columns=columns(purpose="household"))
        third = self._segment(f, 4, **same, note=marker, tested=date(2024, 2, 29), columns=columns(purchase_store=marker))
        beside = [self._segment(f, 5, length=4, note="Beside"), self._segment(f, 5, box=f.other_box, **same), self._segment(f, 0, **same, note="Used up")]
        for key, version in (("old", 1), ("unused", 1)):
            self._edit(f, getattr(f, key), version, archived=True)
        read = self._group(f, second)
        self.assertEqual({name: read[name] for name in ("placementId", "itemId", "memberCount", "quantity", "byPurpose", "records")},
                         {"placementId": str(second), "itemId": str(f.item), "memberCount": 3, "quantity": 9, "byPurpose": {"household": 3, "sale": 2, "unassigned": 4}, "records": None})
        self.assertRegex(read["token"], r"\A[0-9a-f]{64}\Z")
        # Active details in display order, then archived ones that a member still has a value for.
        # A recorded "no" and no answer are one row, but not one value.
        self.assertEqual([(d["definition"]["key"], d["definition"]["archived"], d["mixed"], d["value"], d["display"]) for d in read["details"]], [
            ("length", False, False, "3", "3'"), ("colour", False, False, None, None), ("remark", False, True, None, None), ("braided", False, True, None, None),
            ("tones", False, False, ["black", "white"], "White + Black"), ("tested", False, False, "2024-02-29", "2024-02-29"), ("old", True, True, None, None)])
        self.assertEqual((read["purchasedOn"], read["purchaseStore"]), ({"mixed": False, "value": "2021-05-01"}, {"mixed": True, "value": None}))
        # The definitions are complete, so the sheet needs no other read.
        listed = {d["id"]: d for d in f.reads.item_details(f.item, **f.scope).items}
        self.assertEqual([d["definition"] for d in read["details"]], [listed[d["definition"]["id"]] for d in read["details"]])
        # Never the value of one of several members, nor which member has one.
        for secret in (marker, "Beside", "Used up", str(first), str(third), *map(str, beside)):
            self.assertNotIn(secret, json.dumps(read))
        # The same answer from every member; other groups have their own.
        for anchor in (first, third, beside[2]):  # a used-up segment still finds the group it would show with
            self.assertEqual({**self._group(f, anchor), "placementId": None}, {**read, "placementId": None})
        self.assertEqual([(self._group(f, pid)["memberCount"], self._shown(f, pid)["remark"]) for pid in beside[:2]], [(1, (False, "Beside")), (1, (False, None))])
        alone = self._group(f, self._segment(f, 0, length=9))
        self.assertEqual((alone["memberCount"], alone["quantity"], alone["records"], {d["mixed"] for d in alone["details"]}, {d["value"] for d in alone["details"]}), (0, 0, None, {False}, {None}))
        with self.assertRaises(InventoryNotFound):
            self._group(f, uuid7())
        with self.assertRaisesRegex(RuntimeError, "not part of this contract"):
            InventoryReadService(self.engine, check_access=lambda *_: True).display_group_details(first, **f.scope)

    def test_group_details_count_read_only_records_and_show_them_for_one_unit(self):
        from datetime import date
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import IndividualAsset, StockLot
        f = self._detail_fixture()
        serial, model, lot, empty = (uuid7() for _ in range(4))
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add_all([IndividualAsset(group_id=f.group, id=serial, item_id=f.item, serial_number="S-1", model_number="M-1"), IndividualAsset(group_id=f.group, id=model, item_id=f.item, model_number="M-2"),
                             StockLot(group_id=f.group, id=lot, item_id=f.item, batch_code="B-1", expires_on=date(2030, 1, 2)), StockLot(group_id=f.group, id=empty, item_id=f.item, expires_on=date(2031, 1, 2))])
        one = self._segment(f, 1, columns={"asset_id": serial})
        two = self._segment(f, 1, columns={"asset_id": model})
        batches = [self._segment(f, n + 1, columns={"lot_id": batch}) for n, batch in enumerate((lot, lot, empty))]
        price = {"purchaseDate": "2024-02-29", "amount": "12.50", "currency": "CAD", "store": "Shop", "warrantyDuration": None, "warrantyUnit": None}
        f.updates.set_asset_purchase(one, {**price, "warrantyDuration": 2, "warrantyUnit": "years"}, **f.scope, expected_version=1)
        f.updates.set_asset_purchase(two, price, **f.scope, expected_version=1)
        read = self._group(f, one)
        self.assertEqual((read["memberCount"], read["records"], read["recordCounts"]), (5, None, {"serialNumber": 1, "modelNumber": 2, "batchCode": 2, "expiresOn": 3, "purchase": 2, "warranty": 1}))
        for secret in ("S-1", "M-1", "B-1", "12.5", "2030"):
            self.assertNotIn(secret, json.dumps(read))
        # One unit on its own: its records, exactly as their own reads return them.
        creates = InventoryCreateService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: True)
        policy = creates.create_warranty_policy({"name": "Card", "mode": "double", "fixedDuration": None, "fixedUnit": None, "capDuration": 1, "capUnit": "years", "capBasis": "additional"}, **f.scope, idempotency_key="policy")
        f.updates.set_purchase_warranty(one, {"policyId": policy["id"], "policyVersion": 1}, **f.scope, expected_version=2)
        for pid in (one, batches[0]):
            self._record(f, pid, length=5 if pid == one else 6)
            warranty, read = f.reads.purchase_warranty(pid, **f.scope), self._group(f, pid)
            self.assertEqual(read["records"], {"asset": f.reads.placement_asset(pid, **f.scope)["asset"], "lot": f.reads.stock_details(pid, **f.scope)["lot"],
                                               **{name: warranty[name] for name in ("purchase", "policy", "estimatedExtendedExpiry")}})
        self.assertEqual((read["records"]["lot"]["batchCode"], read["recordCounts"]["batchCode"]), ("B-1", 1))
        self.assertEqual(self._group(f, one)["records"]["estimatedExtendedExpiry"], "2027-02-28")
        # Neither one segment of several units, nor two single units.
        self._record(f, batches[1], length=7)
        self._record(f, two, length=5)
        self.assertEqual([(self._group(f, pid)["memberCount"], self._group(f, pid)["records"]) for pid in (batches[1], two)], [(1, None), (2, None)])

    def test_a_group_token_stands_for_exactly_its_members_and_versions(self):
        from uuid6 import uuid7
        f = self._detail_fixture()
        a, b = (self._segment(f, 3, length=3) for _ in range(2))
        other = self._segment(f, 3, length=3, box=f.other_box)
        token = lambda: self._group(f, a)["token"]
        move = lambda pid, version, quantity, box: f.stock.transfer_placement(pid, {"quantity": quantity, "containerId": str(box)}, **f.scope, expected_version=version, idempotency_key=uuid7().hex)
        steps = {
            "a detail": lambda: self._set(f, b, 1, note="x"), "Store": lambda: self._set(f, b, 2, purchaseStore="Shop"),
            "the purpose": lambda: f.updates.update_stock_details(b, {"action": "allocate", "quantity": 3, "purpose": "sale"}, **f.scope, expected_version=3),
            "a use": lambda: f.stock.consume_placement(b, {"quantity": 1}, **f.scope, expected_version=4, idempotency_key="use"),
            "one joins": lambda: move(other, 1, 1, f.box), "one leaves": lambda: move(b, 5, 2, f.other_box), "it returns": lambda: move(b, 6, 2, f.box)}
        seen = [token()]
        self.assertEqual(token(), seen[0])
        for name, step in steps.items():
            with self.subTest(name):
                step()
                self.assertNotIn(token(), seen)
                before = self._stored(f)
                for old in seen:
                    with self.assertRaises(InventoryVersionMismatch):
                        self._set_group(f, a, old, purchaseStore="Late")
                self.assertEqual(self._stored(f), before)
                seen.append(token())
        # What is no change of a member keeps it: other stock, the Type, and another anchor.
        self._set(f, other, 2, note="Elsewhere")
        self._edit(f, f.note, 1, label="Renamed")
        self.assertEqual({token(), self._group(f, b)["token"]}, {seen[-1]})
        self.assertNotEqual(self._group(f, other)["token"], seen[-1])
        for wrong, error in ((None, InventoryPreconditionRequired), ("", ValueError), (seen[-1].upper(), ValueError), (seen[-1] + "\n", ValueError), (1, ValueError), ("0" * 64, InventoryVersionMismatch),
                             (self._group(f, other)["token"], InventoryVersionMismatch)):
            with self.subTest(token=wrong), self.assertRaises(error) as caught:
                f.writes.set_group_details(a, {"purchaseStore": "Late"}, **f.scope, expected_token=wrong, idempotency_key="wrong")
            self.assertTrue(type(caught.exception) is error)
        self._set_group(f, a, seen[-1], purchaseStore="In time")

    def test_a_group_read_never_pairs_new_values_with_an_old_token(self):
        """A member changes in the middle of the read: the token is the older one, so a save is refused."""
        from services.boxtrack_application import type_details
        f = self._detail_fixture()
        anchor, member = (self._segment(f, 2, length=3, note="Before") for _ in range(2))
        original = type_details.group_details
        def late(*arguments):
            self._set(f, member, 1, note="After")
            return original(*arguments)
        with patch("services.boxtrack_application.inventory_reads.group_details", late):
            read = self._group(f, anchor)
        with self.assertRaises(InventoryVersionMismatch):
            self._set_group(f, anchor, read["token"], note="Mine")
        self.assertEqual(self._shown(f, anchor)["remark"], (True, None))

    def test_a_whole_group_changes_in_one_write(self):
        from uuid6 import uuid7
        f = self._detail_fixture()
        ids = [self._segment(f, n, length=3, columns={"purchase_store": store, "purpose": purpose}, **note) for n, note, store, purpose in (
            (2, {"note": "One"}, "Old", "sale"), (1, {}, None, None), (4, {"note": "Three"}, "New", None), (3, {"note": "Four"}, "Older", "household"))]
        self.assertEqual(ids, sorted(ids))
        beside = self._segment(f, 5, length=4, columns={"purchase_store": "Old"})
        facts, versions = self._stored(f)
        token = self._group(f, ids[1])["token"]
        result = self._set_group(f, ids[1], token, key="all", purchaseStore="New", colour="red")
        self.assertEqual(result, {"changeId": result["changeId"], "changes": [{"source": {"placementId": str(pid), "version": 2, "quantity": facts[pid][0]["quantity"]}, "created": None} for pid in ids]})
        after, now = self._stored(f)
        for pid in ids:  # only the named details; a mixed Remark, the purpose and the quantity stay as they are
            self.assertEqual(after[pid], ({**facts[pid][0], "purchase_store": "New"}, {**facts[pid][1], f.colour: ("choice_single", "red", None, None, None, None)}))
        self.assertEqual((after[beside], now), (facts[beside], {**versions, **dict.fromkeys(ids, 2)}))
        self.assertEqual((self._shown(f, ids[0])["store"], self._shown(f, ids[0])["remark"]), ((False, "New"), (True, None)))
        # One receipt: a retry answers the same, whatever happened since, and changes nothing.
        saved = self._changes(f)
        self.assertEqual(self._set_group(f, ids[1], token, key="all", purchaseStore="New", colour="red"), result)
        self.assertEqual((self._changes(f), self._stored(f)), (saved, (after, now)))
        for body in (dict(purchaseStore="Other", colour="red"), dict(purchaseStore="New", colour="red", quantity=10), dict(purchaseStore="New", colour="red", token="0" * 64)):
            with self.subTest(body=body), self.assertRaises(CreationConflict):
                self._set_group(f, ids[1], **{"token": token, **body}, key="all")
        with self.assertRaises(CreationConflict):  # the same group and token, but another request
            self._set_group(f, ids[0], token, key="all", purchaseStore="New", colour="red")
        # What already has the values is not touched. Naming every unit is the same as naming none.
        partly = self._set_group(f, ids[3], quantity=10, purchaseStore="New", note="Three")
        self.assertEqual([change["source"] for change in partly["changes"]], [{"placementId": str(pid), "version": 3, "quantity": facts[pid][0]["quantity"]} for pid in (ids[0], ids[1], ids[3])])
        self.assertEqual(self._stored(f)[1][ids[2]], 2)
        self._reason("no_change", lambda: self._set_group(f, ids[0], purchaseStore="New", note="Three"))
        # null clears, for every kind of value.
        self._set_group(f, ids[0], purchaseStore=None, colour=None, note=None)
        self.assertEqual({name: shared for name, shared in self._shown(f, ids[0]).items() if name != "length"}, dict.fromkeys(("colour", "remark", "on", "store"), (False, None)))
        # A detail alone advances the versions too, of the change and of its Undo.
        noted = self._set_group(f, ids[0], note="Noted")
        self.assertEqual([change["source"]["version"] for change in noted["changes"]], [5, 5, 4, 5])
        self.assertEqual([source["version"] for source in self._undo_details(f, noted)["sources"]], [6, 6, 5, 6])
        self.assertEqual([self._stored(f)[1][pid] for pid in ids], [6, 6, 5, 6])
        # A splitting detail moves the units to another row together.
        self._set_group(f, ids[0], length="4")
        self.assertEqual((self._group(f, beside)["memberCount"], self._group(f, beside)["quantity"]), (5, 15))
        # Refusals change nothing.
        before = self._stored(f), self._changes(f)
        f.missing, f.foreign = uuid7(), None
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(CatalogueItem(group_id=f.group, id=(other := uuid7()), name="Other Type"))
        f.foreign = UUID(self._define(f, item=other)["id"])
        before = before[0], self._changes(f)
        refused = {"no unit": (ValueError, dict(quantity=0, purchaseStore="X")), "too many": (StockConflict, dict(quantity=16, purchaseStore="X")), "no option": (ValueError, dict(colour="blue")),
                   "no detail": (InventoryNotFound, dict(missing="x")), "another Type's": (InventoryNotFound, dict(foreign="x")), "nothing": (ValueError, {}), "only a quantity": (ValueError, dict(quantity=1))}
        for name, (error, values) in refused.items():
            with self.subTest(name), self.assertRaises(error):
                self._set_group(f, ids[0], **values)
        with self.assertRaisesRegex(ValueError, "Receipt key"):
            f.writes.set_group_details(ids[0], {"purchaseStore": "X"}, **f.scope, expected_token=self._group(f, ids[0])["token"])
        with self.assertRaises(InventoryNotFound):
            self._set_group(f, uuid7(), "0" * 64, purchaseStore="X")
        with self.assertRaisesRegex(StockConflict, "Used-up"):
            self._set_group(f, self._segment(f, 0, length=9), purchaseStore="X")
        self.assertEqual({pid: fact for pid, fact in self._stored(f)[0].items() if fact[0]["quantity"]}, before[0][0])
        self.assertEqual(self._changes(f), before[1])
        self._edit(f, f.colour, 1, archived=True)
        self._reason("detail_archived", lambda: self._set_group(f, ids[0], colour="red"))

    def test_some_units_of_a_group_are_its_first_ones(self):
        """Every possible number of units over four segments, each followed by its Undo."""
        f = self._detail_fixture()
        sizes = (2, 3, 1, 4)
        ids = [self._segment(f, size, length=3, note=f"Note {n}", columns={"purchase_store": "Old", "notes": f"n{n}"}) for n, size in enumerate(sizes)]
        self.assertEqual([row["placementId"] for row in f.reads.display_group_members(ids[2], **f.scope).items], [str(pid) for pid in ids])
        for units in range(1, 11):
            with self.subTest(units=units):
                before = self._stored(f)
                result = self._set_group(f, ids[units % 4], quantity=units, purchaseStore="New", note="Mine")
                facts, versions = self._stored(f)
                left, expected, new = units, {}, None
                for pid, size, change in zip(ids, sizes, result["changes"] + [None] * 4):
                    taken = min(left, size)
                    left -= taken
                    if taken == 0:
                        self.assertIsNone(change)
                        expected[pid] = before[0][pid]
                        self.assertEqual(versions[pid], before[1][pid])
                        continue
                    self.assertEqual(change["source"], {"placementId": str(pid), "version": before[1][pid] + 1, "quantity": size if taken == size else size - taken})
                    self.assertEqual(versions[pid], before[1][pid] + 1)
                    columns, values = before[0][pid]
                    mine = {**columns, "purchase_store": "New", "quantity": taken}, {**values, f.note: ("long_text", "Mine", None, None, None, None)}
                    if taken == size:
                        self.assertIsNone(change["created"])
                        expected[pid] = mine
                    else:
                        new = UUID(change["created"]["placementId"])
                        self.assertEqual(change["created"], {"placementId": str(new), "version": versions[new], "quantity": taken})
                        expected.update({pid: ({**columns, "quantity": size - taken}, values), new: mine})
                self.assertEqual((left, facts), (0, expected))
                self.assertEqual(new is None, units in (2, 5, 6, 10))
                undone = self._undo_details(f, result)
                self.assertEqual(self._stored(f)[0], before[0])
                sources = [{"placementId": str(pid), "version": before[1][pid] + 2, "quantity": size} for pid, size in zip(ids, sizes[:len(result["changes"])])]
                self.assertEqual(undone, {"changeId": result["changeId"], "undoneAt": undone["undoneAt"], "source": sources[0], **({"sources": sources} if len(sources) > 1 else {})})
        # Units that have the values already count, and are neither changed nor split.
        self._set(f, ids[0], self._stored(f)[1][ids[0]], purchaseStore="New")
        self._set(f, ids[2], self._stored(f)[1][ids[2]], purchaseStore="New")
        self._reason("no_change", lambda: self._set_group(f, ids[0], quantity=1, purchaseStore="New"))
        self.assertEqual([change["source"]["placementId"] for change in self._set_group(f, ids[0], quantity=6, purchaseStore="New")["changes"]], [str(ids[1])])

    def test_an_identified_unit_changes_with_its_group_and_measured_groups_only_as_a_whole(self):
        from decimal import Decimal
        from uuid6 import uuid7
        from services.boxtrack_application.detail_writes import DetailWriteService
        from services.boxtrack_application.measured_stock_reads import CanonicalStockReadService
        from services.boxtrack_persistence.models import QuantityContractGate, QuantityHouseholdMode
        f = self._detail_fixture()
        source = self._segment(f, 3, colour="red")
        unit = UUID(f.updates.set_placement_asset(source, {"serialNumber": "S1", "modelNumber": None, "identifyOne": True}, **f.scope, expected_version=1)["placementId"])
        asset = self._stored(f)[0][unit][0]["asset_id"]
        self.assertEqual(self._undo_details(f, self._set_group(f, unit, purchaseStore="Shop"))["sources"][1]["placementId"], str(unit))
        self._set_group(f, source, purchaseStore="Shop")
        self.assertEqual({(fact[0]["asset_id"], fact[0]["purchase_store"], fact[0]["quantity"]) for fact in self._stored(f)[0].values()}, {(None, "Shop", 2), (asset, "Shop", 1)})
        yarn = uuid7()
        with migration_fixture_session(self.engine, f.group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(QuantityHouseholdMode(group_id=f.group, minimum_contract=2))
            session.flush()
            session.add(CatalogueItem(group_id=f.group, id=yarn, name="Yarn", quantity_unit="g", measured_contract=2))
            session.flush()
            wool = [uuid7() for _ in range(2)]
            session.add_all([Placement(group_id=f.group, id=pid, item_id=yarn, location_id=f.room, quantity=Decimal(amount), quantity_unit="g") for pid, amount in zip(wool, ("999999999999.5", "1"))])
        f.reads = CanonicalStockReadService(self.engine, check_access=lambda *_: True, type_details=True)
        f.writes = DetailWriteService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: True, canonical_quantities=True)
        f.contract, grams = 2, lambda amount: {"amount": amount, "unit": "g"}
        read = self._group(f, wool[1])
        self.assertEqual((read["quantity"], read["byPurpose"]["unassigned"], read["memberCount"], read["records"]), (grams("1000000000000.500000"),) * 2 + (2, None))
        before = self._stored(f)
        for part in ("999999999999.500000", "1.000000", "0.000001"):  # not even exactly one segment
            self._reason("measured_whole_only", lambda: self._set_group(f, wool[0], quantity=grams(part), purchaseStore="Shop"))
        with self.assertRaisesRegex(StockConflict, "basis"):
            self._set_group(f, wool[0], quantity={"amount": "1", "unit": "count"}, purchaseStore="Shop")
        self.assertEqual(self._stored(f), before)
        whole = self._set_group(f, wool[0], purchaseStore="Shop")
        self.assertEqual([(change["source"]["quantity"], change["created"]) for change in whole["changes"]], [(grams("999999999999.500000"), None), (grams("1.000000"), None)])
        self.assertEqual([source["quantity"] for source in self._undo_details(f, whole)["sources"]], [grams("999999999999.500000"), grams("1.000000")])
        f.stock = StockTransferService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: True, canonical_quantities=True)
        f.stock.consume_placement(wool[0], {"quantity": grams("999999999999.000000")}, **f.scope, expected_version=3, idempotency_key="knit")
        with self.assertRaisesRegex(StockConflict, "Insufficient"):
            self._set_group(f, wool[0], quantity=grams("1.500001"), purchaseStore="Shop")
        self.assertEqual(len(self._set_group(f, wool[0], quantity=grams("1.500000"), purchaseStore="Shop")["changes"]), 2)  # the whole amount, named
        self.assertEqual(self._stored(f)[0][wool[0]][0]["quantity"], Decimal("0.5"))

    def test_a_group_change_and_its_undo_save_everything_or_nothing(self):
        """Fail at every single write statement in turn, also in the middle of the group."""
        class Broken(Exception):
            pass
        f = self._detail_fixture()
        ids = [self._segment(f, 2, length=3, note=f"Note {n}", columns={"purchase_store": f"Store {n}"}) for n in range(4)]
        token = self._group(f, ids[0])["token"]
        @contextmanager
        def failing(at):
            """Raise instead of running write number `at`; None only counts."""
            written = []
            def listener(_connection, _cursor, statement, *_):
                if statement.lstrip().split(None, 1)[0].upper() in ("INSERT", "UPDATE", "DELETE"):
                    written.append(statement)
                    if len(written) == at:
                        raise Broken(statement)
            event.listen(self.engine, "before_cursor_execute", listener)
            try:
                yield written
            finally:
                event.remove(self.engine, "before_cursor_execute", listener)
        change = lambda: self._set_group(f, ids[0], token, key="change", quantity=7, purchaseStore="New", note="Mine", colour="red")
        # The number of writes comes from a twin of this household.
        twin = self._detail_fixture()
        twins = [self._segment(twin, 2, length=3, note=f"Note {n}", columns={"purchase_store": f"Store {n}"}) for n in range(4)]
        with failing(None) as written:
            made = self._set_group(twin, twins[0], quantity=7, purchaseStore="New", note="Mine", colour="red")
        with failing(None) as undoing:
            self._undo_details(twin, made)
        for name, statements in (("change", written), ("undo", undoing)):
            updates = [n for n, statement in enumerate(statements, 1) if statement.startswith("UPDATE") and "placements" in statement.split("SET")[0]]
            self.assertGreaterEqual(len(updates), 4, name)  # one for each segment, so failures fall between them
        before = self._stored(f), self._changes(f)
        for at in range(1, len(written) + 1):
            with self.subTest(change=at), failing(at), self.assertRaises(Broken):
                change()
            self.assertEqual((self._stored(f), self._changes(f)), before)
        saved = change()  # the same key works once the cause is gone
        self.assertEqual(len(saved["changes"]), 4)
        before, original = (self._stored(f), self._changes(f)), before[0][0]
        for at in range(1, len(undoing) + 1):
            with self.subTest(undo=at), failing(at), self.assertRaises(Broken):
                self._undo_details(f, saved, key="undo")
            self.assertEqual((self._stored(f), self._changes(f)), before)
        self._undo_details(f, saved, key="undo")
        self.assertEqual(self._stored(f)[0], original)

    def test_concurrent_writers_of_one_group(self):
        from uuid6 import uuid7
        f = self._detail_fixture()
        def race(*operations):
            barrier = Barrier(len(operations))
            def run(operation):
                barrier.wait()
                try:
                    return operation()
                except (InventoryVersionMismatch, StockConflict) as error:
                    return error
            with ThreadPoolExecutor(len(operations)) as pool:
                return [future.result(20) for future in [pool.submit(run, operation) for operation in operations]]
        kinds = lambda results: sorted(type(result).__name__ for result in results)
        def stores(length):
            """The Store of every unit of one row, also of units that moved to another box."""
            return [fact[0]["purchase_store"] for fact in self._stored(f)[0].values() if fact[1][f.length][2] == length for _ in range(fact[0]["quantity"])]
        # With one token exactly one wins, whichever member it is anchored on.
        for length, quantity in ((1, None), (2, 5)):
            ids = [self._segment(f, 2, length=length) for _ in range(4)]
            token = self._group(f, ids[0])["token"]
            results = race(*(lambda pid=pid, store=store: self._set_group(f, pid, token, quantity=quantity, purchaseStore=store) for pid, store in zip(ids, "ABCD")))
            self.assertEqual(kinds(results), ["InventoryVersionMismatch"] * 3 + ["dict"])
            winner = [isinstance(result, dict) for result in results].index(True)
            self.assertEqual((stores(length).count("ABCD"[winner]), stores(length).count(None)), (quantity or 8, 8 - (quantity or 8)))
            self.assertEqual(kinds(race(*[lambda: self._undo_details(f, results[winner])] * 2)), ["StockConflict", "dict"])
            self.assertEqual(stores(length), [None] * 8)
        # Against another writer of one member: one of them wins, and no unit is lost.
        others = {"edit": lambda pid: self._set(f, pid, 1, note="Mine"),
                  "move": lambda pid: f.stock.transfer_placement(pid, {"quantity": 1, "containerId": str(f.other_box)}, **f.scope, expected_version=1, idempotency_key="move" + pid.hex)}
        for length in range(10, 16):
            name = ("edit", "move")[length % 2]
            with self.subTest(name, length=length):
                ids = [self._segment(f, 2, length=length) for _ in range(3)]
                token = self._group(f, ids[0])["token"]
                results = race(lambda: self._set_group(f, ids[0], token, quantity=5, purchaseStore="New"), lambda: others[name](ids[1]))
                self.assertEqual(kinds(results), ["InventoryVersionMismatch", "dict"])
                self.assertEqual((len(stores(length)), stores(length).count("New")), (6, 5 if isinstance(results[0], dict) else 0))
        # Other groups of the same Type never fail each other.
        for length in range(20, 40, 4):
            groups = [[self._segment(f, 2, length=length + n) for _ in range(3)] for n in range(4)]
            results = race(*(lambda ids=ids: self._undo_details(f, self._set_group(f, ids[1], quantity=5, purchaseStore="New")) for ids in groups))
            self.assertEqual(kinds(results), ["dict"] * 4)

    def test_a_group_write_sees_what_was_saved_before_its_first_lock(self):
        """A segment that joins changes no version of the others, so only the members can tell."""
        from services.boxtrack_application import detail_writes
        f, lock = self._detail_fixture(), detail_writes.lock_type
        ids = [self._segment(f, 2, length=3) for _ in range(3)]
        elsewhere = self._segment(f, 2, length=3, box=f.other_box)
        def after_listing(change, *, error=None):
            """`change` is saved after the write has listed the members and before it holds any stock.
            Without a receipt of its own, because MariaDB can lock the gap beside the one that is held."""
            token, pending = self._group(f, ids[0])["token"], [change]
            def late(*arguments):
                if pending:
                    pending.pop()()
                return lock(*arguments)
            with patch.object(detail_writes, "lock_type", late):
                if error is None:
                    return self._set_group(f, ids[0], token, note="Mine")
                with self.assertRaises(error):
                    self._set_group(f, ids[0], token, note="Mine")
        before = self._stored(f)
        move = lambda pid, version, box: lambda: f.stock.transfer_placement(pid, {"quantity": 2, "containerId": str(box)}, **f.scope, expected_version=version)
        after_listing(move(elsewhere, 1, f.box), error=InventoryVersionMismatch)
        self.assertEqual({pid: fact[1] for pid, fact in self._stored(f)[0].items()}, {pid: fact[1] for pid, fact in before[0].items()})
        self.assertEqual(self._group(f, ids[0])["memberCount"], 4)
        after_listing(move(ids[2], 1, f.other_box), error=InventoryVersionMismatch)
        self.assertEqual((self._group(f, ids[0])["memberCount"], self._shown(f, ids[0])["remark"]), (3, (False, None)))
        self.assertEqual(len(after_listing(lambda: None)["changes"]), 3)
        # Stock can be used up without the Type, so also while the write already waits for that segment.
        token = self._group(f, ids[0])["token"]
        with ThreadPoolExecutor(1) as pool:
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                row = session.scalar(select(Placement).where(Placement.group_id == f.group, Placement.id == ids[1]).with_for_update())
                waiting = pool.submit(self._set_group, f, ids[0], token, note="Later")
                with self.assertRaises(FutureTimeout):
                    waiting.result(0.5)
                row.quantity = 1
            with self.assertRaises(InventoryVersionMismatch):
                waiting.result(10)
        self.assertEqual(self._shown(f, ids[0])["remark"], (False, "Mine"))
        # And the other way round: another writer waits for the whole group.
        ids = [self._segment(f, 2, length=5) for _ in range(3)]
        with self._held("setGroupDetails", lambda: self._set_group(f, ids[0], purchaseStore="New")):
            with self.assertRaises(InventoryVersionMismatch):
                self._set(f, ids[2], 1, purchaseStore="Theirs")
        self.assertEqual(self._shown(f, ids[0])["store"], (False, "New"))
        # The details of the Type, and so the group, stay as they are until the change is saved.
        with ThreadPoolExecutor(1) as pool:
            with self._held("setGroupDetails", lambda: self._set_group(f, ids[0], purchaseStore="Newer")):
                editing = pool.submit(self._edit, f, f.length, 1, splitsDisplay=False)
                with self.assertRaises(FutureTimeout):
                    editing.result(0.3)
            editing.result(10)
        self._edit(f, f.length, 2, splitsDisplay=True)
        # An option cannot go while a group is being given it.
        version = next(d["version"] for d in f.reads.item_details(f.item, **f.scope).items if d["id"] == str(f.colour))
        with self._held("setGroupDetails", lambda: self._set_group(f, ids[0], colour="red")):
            self._reason("option_in_use", lambda: self._edit(f, f.colour, version, options=[option for option in self.COLOURS if option["key"] != "red"]))

    def test_a_group_write_changes_only_members_it_has_locked(self):
        """A detail splits the display for a moment, so the group is listed too small and is whole again afterwards."""
        from services.boxtrack_application.detail_writes import DetailWriteService
        f = self._detail_fixture()
        self._edit(f, f.colour, 1, splitsDisplay=False)
        ids = [self._segment(f, 2, colour=colour) for colour in ("red", "white")]
        token, before = self._group(f, ids[0])["token"], self._stored(f)
        authorize, once = DetailWriteService._authorize, DetailWriteService._once
        def split(service, *arguments):
            authorize(service, *arguments)
            with patch.object(DetailWriteService, "_authorize", authorize), patch.object(DetailWriteService, "_once", once):
                self._edit(f, f.colour, 2, splitsDisplay=True)
        def join(service, *arguments, **options):
            with patch.object(DetailWriteService, "_authorize", authorize), patch.object(DetailWriteService, "_once", once):
                self._edit(f, f.colour, 3, splitsDisplay=False)
            return once(service, *arguments, **options)
        with patch.object(DetailWriteService, "_authorize", split), patch.object(DetailWriteService, "_once", join), self.assertRaises(InventoryVersionMismatch):
            self._set_group(f, ids[0], token, purchaseStore="New")
        self.assertEqual((self._stored(f), self._group(f, ids[0])["token"]), (before, token))
        self._set_group(f, ids[0], token, purchaseStore="New")

    def test_a_group_has_a_limit_for_reading_and_changing_it_together(self):
        from uuid6 import uuid7
        from services.boxtrack_application.type_details import MAX_GROUP_SEGMENTS
        self.assertEqual(MAX_GROUP_SEGMENTS, 200)
        f = self._detail_fixture()
        ids = [uuid7() for _ in range(200)]
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add_all([Placement(group_id=f.group, id=pid, item_id=f.item, container_id=f.box, quantity=2) for pid in ids])
        token = self._group(f, ids[5])["token"]
        result = self._set_group(f, ids[5], token, key="all", purchaseStore="Shop", quantity=399)
        self.assertEqual([change["source"]["placementId"] for change in result["changes"]], [str(pid) for pid in ids])
        self.assertEqual([change["created"] is None for change in result["changes"]], [True] * 199 + [False])
        # The part is the 201st segment. Too many for another change, but not for the Undo, nor for a retry.
        before = self._stored(f)
        for operation in (lambda: self._group(f, ids[0]), lambda: self._set_group(f, ids[0], token, purchaseStore=None), lambda: self._set_group(f, ids[0], "0" * 64, purchaseStore=None, quantity=1)):
            self._reason("group_limit", operation)
        self.assertEqual(self._stored(f), before)
        self.assertEqual(self._set_group(f, ids[5], token, key="all", purchaseStore="Shop", quantity=399), result)
        self.assertEqual(self._set(f, ids[0], 2, note="Single segments still change")["source"]["version"], 3)
        self._undo_details(f, self._set(f, ids[0], 3, note=None))
        self.assertEqual(f.reads.display_group_members(ids[0], **f.scope).total_count, 201)

    def test_undo_of_a_group_change_is_refused_when_any_segment_changed_since(self):
        from sqlalchemy import update
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import PlacementDetailValue, SegmentDetailChange
        f = self._detail_fixture()
        lengths = iter(range(1000))
        def changed(**options):
            """Three segments and a part, in a row of their own."""
            length = next(lengths)
            ids = [self._segment(f, 3, length=length, note=f"Note {n}") for n in range(4)]
            result = self._set_group(f, ids[0], quantity=10, purchaseStore="New", note=None, **options)
            return [*ids, UUID(result["changes"][3]["created"]["placementId"])], result
        def refused(change, message="changed since", **scope):
            before = self._stored(f)
            with self.assertRaisesRegex(StockConflict, message):
                self._undo_details(f, change, **scope)
            self.assertEqual(self._stored(f), before)
        later = {"move": lambda pid, version: f.stock.transfer_placement(pid, {"quantity": 1, "containerId": str(f.other_box)}, **f.scope, expected_version=version, idempotency_key=uuid7().hex),
                 "use": lambda pid, version: f.stock.consume_placement(pid, {"quantity": 1}, **f.scope, expected_version=version, idempotency_key=uuid7().hex),
                 "purpose": lambda pid, version: f.updates.update_stock_details(pid, {"action": "allocate", "quantity": self._stored(f)[0][pid][0]["quantity"], "purpose": "sale"}, **f.scope, expected_version=version),
                 "details": lambda pid, version: self._set(f, pid, version, colour="red")}
        for name, edit in later.items():
            for position in range(5):  # each whole segment, the one that was split, and the part
                with self.subTest(name, position=position):
                    ids, change = changed()
                    edit(ids[position], self._stored(f)[1][ids[position]])
                    refused(change)
        # A change that bypasses the versions: the merge guard refuses, for the whole group.
        for position in (3, 4):
            ids, change = changed()
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                table = Placement.__table__
                session.execute(update(table).where(table.c.group_id == f.group, table.c.id == ids[position]).values(notes="Changed"))
            refused(change, "cannot be merged")
        # One of its rows is gone: never a part of the Undo.
        ids, change = changed()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            table = SegmentDetailChange.__table__
            session.execute(table.delete().where(table.c.group_id == f.group, table.c.placement_id == ids[2]))
        refused(change)
        # Only the change's own ID, only its author, only once.
        ids, change = changed()
        rows = {placement: row for row, (placement, *_) in self._changes(f)[0].items()}
        self.assertEqual(str(rows[ids[0]]), change["changeId"])
        for operation in (*(lambda pid=pid: self._undo_details(f, {"changeId": str(rows[pid])}) for pid in ids[1:4]), lambda: self._undo_details(f, change, account_id=uuid7())):
            with self.assertRaises(InventoryNotFound):
                operation()
        undone = self._undo_details(f, change, key="undo")
        self.assertEqual(self._undo_details(f, change, key="undo"), undone)
        refused(change)
        # An old value whose option is gone since cannot return, so nothing does.
        ids = [self._segment(f, 2, length=2000, colour="black", note=note) for note in ("A", "B")]
        change = self._set_group(f, ids[0], colour="white", note=None)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.execute(PlacementDetailValue.__table__.delete().where(PlacementDetailValue.group_id == f.group, PlacementDetailValue.text_value == "black"))
        self._edit(f, f.colour, 1, options=[option for option in self.COLOURS if option["key"] != "black"])
        refused(change, "details changed since")

    def test_replaced_values_of_a_group_go_together(self):
        """After 24 hours, after Undo, and as soon as one of its segments changes again."""
        from uuid6 import uuid7
        from services.boxtrack_application import detail_writes
        f, day, start = self._detail_fixture(), 24 * 60 * 60 * 1000, 1_800_000_000_000
        at = lambda moment: patch.object(detail_writes, "_now_ms", lambda: moment)
        kept = lambda: {placement: values for placement, _, _, values, _ in self._changes(f)[0].values() if values is not None}
        def changed(moment=start):
            ids = [self._segment(f, 2, length=uuid7().int % 10 ** 9, note=f"Secret {n}") for n in range(1)]
            ids += [self._segment(f, 2, length=self._stored(f)[0][ids[0]][1][f.length][2], note=f"Secret {n}") for n in range(1, 4)]
            with at(moment):
                return ids, self._set_group(f, ids[0], note="New", quantity=7)
        ids, change = changed()
        self.assertEqual([kept()[pid]["details"] for pid in ids], [{str(f.note): f"Secret {n}"} for n in range(4)])
        with at(start + day - 1):
            self._undo_details(f, change)
        self.assertEqual(kept(), {})
        self.assertEqual({undone for *_, undone in self._changes(f)[0].values()}, {start + day - 1})
        # Too late for one is too late for all, and every value is erased.
        ids, change = changed()
        stored = self._stored(f)
        with at(start + day), self.assertRaisesRegex(StockConflict, "changed since"):
            self._undo_details(f, change)
        self.assertEqual((kept(), self._stored(f)), ({}, stored))
        # The change of any single segment, or of the part, ends the Undo of all.
        for position in range(5):
            with self.subTest(position=position):
                ids, change = changed()
                pid = [*ids, UUID(change["changes"][3]["created"]["placementId"])][position]
                with at(start + 1):
                    self._set(f, pid, self._stored(f)[1][pid], purchaseStore="Shop")
                self.assertEqual(list(kept()), [pid])
                with at(start + 1):
                    self._undo_details(f, {"changeId": next(str(row) for row, (_, _, _, values, _) in self._changes(f)[0].items() if values is not None)})
        # A group change does the same to earlier changes, of a segment and of another group.
        ids, first = changed()
        with at(start + 1):
            rest = self._set(f, ids[3], self._stored(f)[1][ids[3]], colour="red")  # leaves the row
            second = self._set_group(f, ids[0], purchaseStore="Shop")
        self.assertEqual(set(kept()), {ids[0], ids[1], ids[2], UUID(first["changes"][3]["created"]["placementId"]), ids[3]})
        self.assertEqual({tuple(values)[1] for pid, values in kept().items() if pid != ids[3]}, {"purchaseStore"})
        with at(start + 2):
            self._undo_details(f, rest)
            self._undo_details(f, second)
        # Two writers of two segments of one earlier group change erase the same rows without a deadlock.
        for _ in range(5):
            ids, change = changed()
            barrier = Barrier(4)
            def write(pid, version):
                barrier.wait()
                return self._set(f, pid, version, purchaseStore="Shop")
            versions = self._stored(f)[1]
            with at(start + 1), ThreadPoolExecutor(4) as pool:
                self.assertEqual(len([future.result(15) for future in [pool.submit(write, pid, versions[pid]) for pid in ids]]), 4)
            self.assertLessEqual(set(ids), set(kept()))
            self.assertFalse([values for values in kept().values() if str(f.note) in values["details"]])

    def test_a_group_change_never_passes_the_last_version(self):
        from sqlalchemy import update
        from services.boxtrack_application.inventory_updates import MAX_VERSION
        f = self._detail_fixture()
        ids = [self._segment(f, 2) for _ in range(3)]
        def at_version(pid, version):
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                table = Placement.__table__
                session.execute(update(table).where(table.c.group_id == f.group, table.c.id == pid).values(version=version))
        at_version(ids[1], MAX_VERSION)
        before = self._stored(f), self._changes(f)
        with self.assertRaises(OverflowError):
            self._set_group(f, ids[0], purchaseStore="New")
        self.assertEqual((self._stored(f), self._changes(f)), before)
        self._set_group(f, ids[0], quantity=2, purchaseStore="New")  # the others are not touched
        at_version(ids[1], MAX_VERSION - 1)
        change = self._set_group(f, ids[0], purchaseStore="Newer")
        before = self._stored(f)
        with self.assertRaises(OverflowError):
            self._undo_details(f, change)
        self.assertEqual(self._stored(f), before)

    def test_group_history_and_receipts_hold_ids_and_counts_only(self):
        from uuid6 import uuid7
        f, marker = self._detail_fixture(), "Marker-" + uuid7().hex
        ids = [self._segment(f, 2, length=3, note=f"{marker} {n}", columns={"purchase_store": marker}) for n in range(3)]
        events = lambda: self._activity_rows(f)
        seen = len(events())
        change = self._set_group(f, ids[0], quantity=5, note=marker + " new", purchaseStore=marker + " new")
        part = change["changes"][2]["created"]["placementId"]
        expected = {"operation": "set_details", "itemId": str(f.item), "changeId": change["changeId"], "definitionIds": [str(f.note)], "fields": ["purchaseStore"], "version": 2}
        self.assertEqual(events()[seen:], [("metadata_changed", "placement", pid, f.account, {**expected, "quantity": quantity, "createdPlacementId": created})
                                           for pid, quantity, created in zip(ids, (2, 2, 1), (None, None, part))])
        self._undo_details(f, change)
        self.assertEqual(events()[seen + 3:], [("metadata_changed", "placement", pid, f.account, {"operation": "undo_details", "itemId": str(f.item), "changeId": change["changeId"],
                                                "mergedPlacementId": merged, "quantity": quantity, "version": 3}) for pid, quantity, merged in zip(ids, (2, 2, 1), (None, None, part))])
        self.assertEqual([(row["kind"], row["quantity"]) for row in f.reads.item_activity(f.item, **f.scope).items],
                         [("details_change_undone", n) for n in (1, 2, 2)] + [("details_changed", n) for n in (1, 2, 2)])
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            receipts = session.execute(select(CreationReceipt.operation, CreationReceipt.response).where(CreationReceipt.group_id == f.group)).all()
        self.assertEqual(sorted(operation for operation, _ in receipts), ["setGroupDetails", "undoSegmentDetails"])
        self.assertNotIn(marker, json.dumps([[*map(str, row)] for row in events()] + [response for _, response in receipts]))

    def _activity_rows(self, f):
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            return [(row.kind, row.subject_type, row.subject_id, row.actor_id, row.details) for row in session.scalars(
                select(InventoryActivity).where(InventoryActivity.group_id == f.group).order_by(InventoryActivity.id))]

    def test_group_reads_and_writes_never_cross_households(self):
        """The same IDs, equal change rows included, in two households and in both directions."""
        from uuid6 import uuid7
        from services.boxtrack_application.detail_writes import DetailWriteService
        from services.boxtrack_application.lock_order import lock_rows
        from services.boxtrack_persistence.models import IndividualAsset, SegmentDetailChange, StockLot, TypeDetailDefinition
        ids = tuple(uuid7() for _ in range(4))
        mine, theirs = self._detail_fixture(ids=ids), self._detail_fixture(ids=ids)
        segments, definition, lot = [uuid7() for _ in range(3)], uuid7(), uuid7()
        for household, colour, label in ((mine, "red", "Mine"), (theirs, "black", "Theirs")):
            household.label, household.shared = label, definition
            with inventory_session(self.engine, authorized_group_id=household.group) as session:
                session.add_all([TypeDetailDefinition(group_id=household.group, id=definition, type_id=household.item, key="shared", label=label, kind="choice_single", options=self.COLOURS, position=9),
                                 StockLot(group_id=household.group, id=lot, item_id=household.item, batch_code=label)])
                session.flush()
                session.add_all([Placement(group_id=household.group, id=pid, item_id=household.item, container_id=household.box, quantity=2, lot_id=lot, purchase_store=label) for pid in segments])
            for pid in segments:
                self._record(household, pid, shared=colour)
        only_theirs = self._segment(theirs, 2, shared="black")
        table = SegmentDetailChange.__table__
        def rows(household):
            with inventory_session(self.engine, authorized_group_id=household.group) as session:
                return session.execute(select(table).where(table.c.group_id == household.group).order_by(table.c.id)).all()
        everything = lambda household: (self._stored(household), rows(household), self._activity_rows(household), self._changes(household))
        self.assertEqual([(self._group(h, segments[0])["memberCount"], self._shown(h, segments[0])["store"], self._shown(h, segments[0])["shared"]) for h in (mine, theirs)],
                         [(3, (False, "Mine"), (False, "red")), (4, (True, None), (False, "black"))])
        self.assertEqual([d["definition"]["label"] for d in self._group(mine, segments[0])["details"]][-1], "Mine")
        for household, other in ((mine, theirs), (theirs, mine)):
            before = everything(other)
            change = self._set_group(household, segments[1], shared="white", purchaseStore="Changed", quantity=5)
            self.assertEqual(everything(other), before)
            self._undo_details(household, change)
            self.assertEqual(everything(other), before)
            for unavailable in (lambda: self._group(household, segments[0], {**household.scope, "group_id": other.group}),
                                lambda: self._set_group(household, segments[0], "0" * 64, scope={**household.scope, "group_id": other.group}, purchaseStore="X")):
                with self.assertRaises(InventoryNotFound):
                    unavailable()
        for operation in (lambda: self._group(mine, only_theirs), lambda: self._set_group(mine, only_theirs, self._group(theirs, only_theirs)["token"], purchaseStore="X")):
            with self.assertRaises(InventoryNotFound):
                operation()
        with self.assertRaises(InventoryVersionMismatch):  # their token, my segment
            self._set_group(mine, segments[0], self._group(theirs, segments[0])["token"], purchaseStore="X")
        # One segment ID in both, in different places: each finds the group of its own.
        both = uuid7()
        for household, box in ((mine, mine.box), (theirs, theirs.other_box)):
            with inventory_session(self.engine, authorized_group_id=household.group) as session:
                session.add_all([Placement(group_id=household.group, id=pid, item_id=household.item, container_id=box, quantity=1) for pid in (both, uuid7())])
            for pid in self._stored(household)[0]:
                if self._stored(household)[0][pid][0]["quantity"] == 1:
                    self._record(household, pid, length=77)
        for household in (mine, theirs):
            self.assertEqual(len(self._undo_details(household, self._set_group(household, both, purchaseStore="Own"))["sources"]), 2)
        # Equal change IDs, and one account in both: each Undo and each erasing stays at home.
        account = {"account_id": mine.account}
        def aligned():
            """One change of three segments in each household, with the same row IDs."""
            for household in (mine, theirs):
                household.change = self._set_group(household, segments[0], quantity=6, scope={**household.scope, **account}, purchaseStore="Both " + uuid7().hex)
            pairs = [(str(a.id), str(b.id)) for a, b in zip(*([row for row in rows(h) if row.previous_values] for h in (mine, theirs)))]
            self.assertEqual(len(pairs), 3)
            with inventory_session(self.engine, authorized_group_id=theirs.group) as session:
                for new, old in pairs:
                    values = next(row.previous_values for row in rows(theirs) if str(row.id) == old)
                    text_ = json.dumps(values)
                    for to, was in pairs:
                        text_ = text_.replace(was, to)
                    session.execute(table.update().where(table.c.group_id == theirs.group, table.c.id == UUID(old)).values(id=UUID(new), previous_values=json.loads(text_)))
            theirs.change = {**theirs.change, "changeId": mine.change["changeId"]}
        for household, other in ((mine, theirs), (theirs, mine)):
            aligned()
            before = everything(other)
            self._undo_details(household, household.change, **account)
            self.assertEqual(everything(other), before)
            self._undo_details(other, other.change, **account)
            aligned()
            before = everything(other)
            pid = segments[1]
            self._set(household, pid, self._stored(household)[1][pid], shared="white")  # ends the Undo of the group, at home
            self.assertEqual(sum(row.previous_values is not None for row in rows(household)), 1)
            self.assertEqual(everything(other), before)
            self._undo_details(other, other.change, **account)
            self._set(household, pid, self._stored(household)[1][pid], shared="red" if household is mine else "black")
        # One segment ID in both, of a Type that only its own household has.
        both = uuid7()
        for household in (mine, theirs):
            with inventory_session(self.engine, authorized_group_id=household.group) as session:
                session.add(CatalogueItem(group_id=household.group, id=(own := uuid7()), name="Own Type"))
                session.flush()
                session.add(Placement(group_id=household.group, id=both, item_id=own, container_id=household.box, quantity=2))
        for household in (mine, theirs):
            self._undo_details(household, self._set(household, both, 1, purchaseStore="Own"))
            self._undo_details(household, self._set_group(household, both, purchaseStore="Own"))
        # The same change ID, for a group here and for one segment there, which only they have.
        for household, other in ((mine, theirs), (theirs, mine)):
            pid = self._segment(other, 2, length=88)
            single = self._set(other, pid, self._stored(other)[1][pid], scope={**other.scope, **account}, purchaseStore="One " + uuid7().hex)
            group = self._set_group(household, segments[0], quantity=6, scope={**household.scope, **account}, purchaseStore="All " + uuid7().hex)
            with inventory_session(self.engine, authorized_group_id=other.group) as session:
                session.execute(table.update().where(table.c.group_id == other.group, table.c.id == UUID(single["changeId"])).values(id=UUID(group["changeId"])))
            self.assertEqual(len(self._undo_details(household, group, **account)["sources"]), 3)
            self.assertNotIn("sources", self._undo_details(other, group, **account))
        # Locks stay at home as well: rows with the same IDs, held in one household, never make the other wait.
        for household, other in ((mine, theirs), (theirs, mine)):
            with ThreadPoolExecutor(1) as pool, inventory_session(self.engine, authorized_group_id=other.group) as session:
                # As every write does it: a list could make MariaDB use another index and lock the gap between the households.
                lock_rows(session, CatalogueItem, other.group, [other.item])
                lock_rows(session, Placement, other.group, segments)
                def write():
                    self._undo_details(household, self._set_group(household, segments[0], purchaseStore="Free"))
                    pid = segments[2]
                    return household.stock.transfer_placement(pid, {"quantity": 1, "locationId": str(household.room)}, **household.scope,
                                                              expected_version=self._stored(household)[1][pid], idempotency_key=uuid7().hex)
                self.assertIsNotNone(pool.submit(write).result(5)["remaining"])
        # Without access or permission there is no answer and no change, and nothing is erased.
        before = everything(mine)
        for checks, error in ((dict(check_access=lambda *_: True, check_permission=lambda *_: False), InventoryWriteForbidden), (dict(check_access=lambda *_: False, check_permission=lambda *_: True), InventoryNotFound)):
            with self.assertRaises(error):
                self._set_group(mine, segments[0], "0" * 64, service=DetailWriteService(self.engine, **checks), purchaseStore="X")
        denied = InventoryReadService(self.engine, check_access=lambda *_: False, type_details=True)
        with self.assertRaises(InventoryNotFound):
            denied.display_group_details(segments[0], **mine.scope)
        self.assertEqual(everything(mine), before)

    def test_group_writes_erase_expired_values_and_respect_the_paused_costing(self):
        from services.boxtrack_application import detail_writes
        from services.boxtrack_persistence.database import QuantityContractRequired
        from services.boxtrack_persistence.models import CostHouseholdMode, QuantityContractGate
        f, day, start = self._detail_fixture(), 24 * 60 * 60 * 1000, 1_800_000_000_000
        at = lambda moment: patch.object(detail_writes, "_now_ms", lambda: moment)
        kept = lambda: [values for _, _, _, values, _ in self._changes(f)[0].values() if values is not None]
        target = self._segment(f, 2, length=1)
        send = lambda token="0" * 64, body={"purchaseStore": "X"}, key="x": f.writes.set_group_details(target, body, **f.scope, expected_token=token, idempotency_key=key)
        requests = {"stale": (send, InventoryVersionMismatch), "no token": (lambda: send(None), InventoryPreconditionRequired), "bad token": (lambda: send("x"), ValueError),
                    "nothing": (lambda: send(body={}), ValueError), "no key": (lambda: send(key=None), ValueError)}
        for name, (request, error) in requests.items():
            with self.subTest(name):
                with at(start):
                    self._set_group(f, self._segment(f, 2, length=2), note=name)
                self.assertTrue(kept())
                with at(start + day), self.assertRaises(error):
                    request()
                self.assertEqual(kept(), [])
        token = self._group(f, target)["token"]
        with migration_fixture_session(self.engine, f.group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=f.group, minimum_contract=1))
        for operation in (lambda: self._group(f, target), lambda: send(token)):
            with self.assertRaises(QuantityContractRequired):
                operation()

    def test_a_group_read_costs_the_same_for_every_size(self):
        """One read for the edit sheet: a fixed number of statements, not some for each member."""
        def statements(operation):
            found = []
            listener = lambda _c, _cursor, statement, *_: found.append(statement)
            event.listen(self.engine, "before_cursor_execute", listener)
            try:
                operation()
            finally:
                event.remove(self.engine, "before_cursor_execute", listener)
            return len(found)
        f = self._detail_fixture()
        sizes = {}
        for length, size in ((1, 1), (2, 2), (3, 60)):
            ids = [self._segment(f, 2, length=length, note=f"Note {n}") for n in range(size)]
            sizes[size] = statements(lambda: self._group(f, ids[0]))
        self.assertEqual(sizes[60], sizes[2])
        self.assertLessEqual(sizes[1], sizes[2])
        self.assertLessEqual(sizes[2], 13)

    # Second review of #265: one lock order, whole reads, and rows that are missing.

    def test_every_write_locks_the_type_before_segments(self):
        """While someone else holds the Type, no write may already hold a segment: a detail write
        holds the Type and waits for segments, so the two would wait for each other forever.
        Not only explicit locks count. A new segment, batch or asset locks its Type for the foreign key."""
        from uuid6 import uuid7
        from services.boxtrack_application.packing_sessions import PackingSessionService
        from services.boxtrack_application.production_events import ProductionEventService
        allow = dict(check_access=lambda *_: True, check_permission=lambda *_: True)
        f = self._detail_fixture()
        creates, production = InventoryCreateService(self.engine, **allow), ProductionEventService(self.engine, **allow)
        token = PackingSessionService(self.engine, display_names=lambda ids: {}, **allow).open(f.box, None, **f.scope)["sessionId"]
        product = UUID(creates.create_catalogue_item({"name": "Product"}, **f.scope)["id"])
        policy = creates.create_warranty_policy({"name": "Card", "mode": "double", "fixedDuration": None, "fixedUnit": None, "capDuration": 1, "capUnit": "years", "capBasis": "additional"}, **f.scope, idempotency_key="policy")
        lengths = iter(range(1, 1000))
        new = lambda quantity=4, **options: self._segment(f, quantity, length=next(lengths), **options)
        version = lambda pid: self._stored(f)[1][pid]
        move = lambda pid, quantity, **more: f.stock.transfer_placement(pid, {"quantity": quantity, "containerId": str(f.other_box), **more}, **f.scope, expected_version=version(pid), idempotency_key=uuid7().hex)
        details = lambda pid, **body: f.updates.update_stock_details(pid, body, **f.scope, expected_version=version(pid))
        batch = {"batchCode": "B", "producedOn": None, "expiresOn": None}
        asset = lambda pid, **more: f.updates.set_placement_asset(pid, {"serialNumber": "S", "modelNumber": None, **more}, **f.scope, expected_version=version(pid))
        purchase = lambda pid: f.updates.set_asset_purchase(pid, {"purchaseDate": "2024-02-29", "amount": None, "currency": None, "store": None, "warrantyDuration": 1, "warrantyUnit": "years"}, **f.scope, expected_version=version(pid))
        type_version = lambda: f.reads.item_barcodes(f.item, **f.scope)["version"]
        def packed(source, box, **more):
            f.stock.transfer_placement(source, {"quantity": 1, "containerId": str(box), "packingSessionId": token, **more}, **f.scope, expected_version=1, idempotency_key=uuid7().hex)
            return self._additions(f.group, f.account, UUID(token))[0]
        def acquired():
            f.stock.create_packed_placement(f.box, {"itemId": str(f.item), "quantity": 1, "packingSessionId": token}, **f.scope, idempotency_key=uuid7().hex)
            return self._additions(f.group, f.account, UUID(token))[0]
        undo = lambda addition: self._undo(f.stock, f.group, f.account, token, addition, uuid7().hex)
        def group():
            ids = [new()]
            return [*ids, self._segment(f, 4, length=self._stored(f)[0][ids[0]][1][f.length][2])]
        def make(pid):
            line = {"itemId": str(product), "quantity": 1, "containerId": str(f.box), "locationId": None, "purpose": None, "batchCode": None, "producedOn": "2026-01-01", "expiresOn": None}
            return production.complete({"recipe": None, "inputs": [{"placementId": str(pid), "version": version(pid), "quantity": 1}], "outputs": [line]}, **f.scope, idempotency_key=uuid7().hex)
        # Name: what it needs first, the write, and whether it needs the Type at all.
        writes = {
            "details of a segment": (new, lambda pid: self._set(f, pid, version(pid), note="x"), True), "details of some units": (new, lambda pid: self._set(f, pid, version(pid), quantity=1, note="x"), True),
            "details of a group": (group, lambda ids: self._set_group(f, ids[0], quantity=5, note="x"), True),
            "undo of a detail change": (lambda: self._set_group(f, group()[0], quantity=5, note="x"), lambda change: self._undo_details(f, change), True),
            "edit a detail": (lambda: None, lambda _: self._edit(f, f.note, 1, label="Renamed"), True), "add a barcode": (type_version, lambda number: self._barcode(f, number, action="add", code="77"), True),
            "rename the Type": (type_version, lambda number: f.updates.update_catalogue_item(f.item, {"name": "Renamed"}, **f.scope, expected_version=number), True),
            "move all": (new, lambda pid: move(pid, 4), True), "move some": (new, lambda pid: move(pid, 1), True), "use": (new, lambda pid: f.stock.consume_placement(pid, {"quantity": 1}, **f.scope, expected_version=1, idempotency_key=uuid7().hex), False),
            "add stock": (lambda: None, lambda _: f.stock.create_packed_placement(f.box, {"itemId": str(f.item), "quantity": 1}, **f.scope), True),
            "undo added stock": (acquired, undo, False), "undo packing in": (lambda: packed(new(box=f.other_box), f.box), undo, False), "undo taking out": (lambda: packed(new(), f.other_box), undo, False),
            "purpose of all": (new, lambda pid: details(pid, action="allocate", quantity=4, purpose="sale"), True), "purpose of some": (new, lambda pid: details(pid, action="allocate", quantity=1, purpose="sale"), True),
            "create a batch": (new, lambda pid: details(pid, action="createLot", **batch), True), "edit a batch": (lambda: UUID(details(new(), action="createLot", **batch)["placementId"]), lambda pid: details(pid, action="editLot", lotVersion=1, **batch), True),
            "identify one": (new, lambda pid: asset(pid, identifyOne=True), True), "first serial number": (lambda: new(1), asset, True),
            "first purchase": (lambda: new(1), purchase, True), "edit a purchase": (lambda: UUID(purchase(new(1))["placementId"]), purchase, True),
            "warranty": (lambda: UUID(purchase(new(1))["placementId"]), lambda pid: f.updates.set_purchase_warranty(pid, {"policyId": policy["id"], "policyVersion": 1}, **f.scope, expected_version=version(pid)), True),
            "production, input": (new, make, True), "production, output": (new, make, True)}
        for name, (prepare, write, needs_type) in writes.items():
            with self.subTest(name), ThreadPoolExecutor(1) as pool:
                prepared = prepare()
                stored = list(self._stored(f)[0])
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    session.execute(select(CatalogueItem.id).where(CatalogueItem.group_id == f.group, CatalogueItem.id == (product if name == "production, output" else f.item)).with_for_update())
                    running = pool.submit(write, prepared)
                    try:
                        running.result(0.5)
                        waited = False
                    except FutureTimeout:
                        waited, held = True, []
                        for pid in stored:
                            try:
                                with inventory_session(self.engine, authorized_group_id=f.group) as other:
                                    other.execute(select(Placement.id).where(Placement.group_id == f.group, Placement.id == pid).with_for_update(nowait=True))
                            except DBAPIError:
                                held.append(pid)
                        self.assertEqual(held, [], "holds a segment while it waits for the Type")
                running.result(10)
                self.assertEqual(waited, needs_type)

    def test_a_split_never_copies_values_from_before_it_waited(self):
        """On MariaDB its first read fixes what it sees, so a change saved before its lock refuses it,
        even when the request already names the new version. That change writes no receipt: the split
        holds one already, and MariaDB can lock the gap beside it when a page of receipts is full."""
        from services.boxtrack_application import inventory_updates, stock_transfers
        f = self._detail_fixture()
        writes = {
            "purpose": (inventory_updates, lambda pid, version: f.updates.update_stock_details(pid, {"action": "allocate", "quantity": 1, "purpose": "sale"}, **f.scope, expected_version=version)),
            "identify one": (inventory_updates, lambda pid, version: f.updates.set_placement_asset(pid, {"serialNumber": "S", "modelNumber": None, "identifyOne": True}, **f.scope, expected_version=version)),
            "move": (stock_transfers, lambda pid, version: f.stock.transfer_placement(pid, {"quantity": 1, "containerId": str(f.other_box)}, **f.scope, expected_version=version, idempotency_key=f"{pid}{version}"[-60:]))}
        for name, (module, write) in writes.items():
            for expected in (1, 2):
                with self.subTest(name, expected=expected):
                    source, share, pending = self._segment(f, 3, note="Before"), module.share_types, [True]
                    def late(*arguments):
                        if pending:
                            pending.pop()
                            self._record(f, source, note="After")
                            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                                session.get(Placement, (f.group, source)).version += 1
                        return share(*arguments)
                    count = len(self._stored(f)[0])
                    with patch.object(module, "share_types", late), self.assertRaises(InventoryVersionMismatch):
                        write(source, expected)
                    self.assertEqual((pending, len(self._stored(f)[0])), ([] if expected == 1 or module is inventory_updates else [True], count))
            source = self._segment(f, 3, note="Copied")
            before = set(self._stored(f)[0])
            write(source, 1)
            part, = set(self._stored(f)[0]) - before
            self.assertEqual(self._stored(f)[0][part][1][f.note][1], "Copied")

    def test_detail_writes_of_one_type_validate_one_after_the_other(self):
        """Both writers pause after their checks and before they write. Without one lock for the
        whole Type both get there, because they lock different segments, and both are saved."""
        from threading import BrokenBarrierError
        from services.boxtrack_application import detail_writes
        original = detail_writes._write_values
        def race(first, second):
            """Start `first`, and `second` once it is there or cannot come any further."""
            barrier, arrived = Barrier(2), []
            def paused(*arguments):
                arrived.append(True)
                try:
                    barrier.wait(1.5)
                except BrokenBarrierError:
                    pass  # nobody else can come this far
                return original(*arguments)
            def run(operation):
                try:
                    return operation()
                except (InventoryVersionMismatch, StockConflict) as error:
                    return error
            with patch.object(detail_writes, "_write_values", paused), ThreadPoolExecutor(2) as pool:
                one = pool.submit(run, first)
                while not arrived:
                    self.assertFalse(one.done())
                other = pool.submit(run, second)
                return one.result(15), other.result(15)
        def fixture():
            f = self._detail_fixture()
            f.reds, f.whites = ([self._segment(f, 2, colour=colour) for _ in range(2)] for colour in ("red", "white"))
            f.colours = lambda: [self._stored(f)[0][pid][1][f.colour][1] for pid in (*f.reds, *f.whites)]
            f.tokens = {ids[0]: self._group(f, ids[0])["token"] for ids in (f.reds, f.whites)}
            f.turn = lambda ids, colour: lambda: self._set_group(f, ids[0], f.tokens[ids[0]], colour=colour)
            return f
        # Reds to white against whites to red: whoever is first joins the other row, so the other token is outdated.
        for swapped in (False, True):
            with self.subTest("two groups", swapped=swapped):
                f = fixture()
                writers = [f.turn(f.reds, "white"), f.turn(f.whites, "red")]
                won, lost = race(*(reversed(writers) if swapped else writers))
                self.assertIsInstance(won, dict)
                self.assertIs(type(lost), InventoryVersionMismatch)
                self.assertEqual(f.colours(), ["red" if swapped else "white"] * 4)
        # One white segment turns red, by a write of its own or by Undo, and so joins the reds.
        def single(f):
            return lambda: self._set(f, f.whites[0], 1, colour="red")
        def undoing(f):
            change = self._set(f, f.whites[0], self._stored(f)[1][f.whites[0]], colour="white")
            f.tokens[f.reds[0]] = self._group(f, f.reds[0])["token"]
            return lambda: self._undo_details(f, change)
        for name, joining in {"a segment": single, "an Undo": undoing}.items():
            with self.subTest(name, first=True):
                f = fixture()
                if joining is undoing:
                    self._set(f, f.whites[0], 1, colour="red")
                won, lost = race(joining(f), f.turn(f.reds, "white"))
                self.assertIsInstance(won, dict)
                self.assertIs(type(lost), InventoryVersionMismatch)
                self.assertEqual(f.colours(), ["red", "red", "red", "white"])
            with self.subTest(name, first=False):  # it checks only its own segment, so after the group it is fine
                f = fixture()
                if joining is undoing:
                    self._set(f, f.whites[0], 1, colour="red")
                join = joining(f)
                results = race(f.turn(f.reds, "white"), join)
                self.assertEqual([type(result) for result in results], [dict, dict])
                self.assertEqual(f.colours(), ["white", "white", "red", "white"])

    def test_a_group_read_covers_every_member_it_counts(self):
        """A split is undone in the middle of the read, so a listed member no longer exists."""
        from services.boxtrack_persistence.inventory import InventoryReader
        facts, values = InventoryReader.segment_facts, InventoryReader.detail_values
        for moment in ("before the facts", "before the values"):
            with self.subTest(moment):
                f = self._detail_fixture()
                source = self._segment(f, 5, length=3, columns={"purchase_store": "Old"})
                split = self._set(f, source, 1, quantity=2, purchaseStore="New", note="New")
                pending = [split]
                def vanish(ids):
                    if len(ids) == 2 and pending:  # the whole group, not the anchor alone
                        self._undo_details(f, pending.pop())
                def late_facts(reader, ids):
                    if moment == "before the facts":
                        vanish(ids)
                    return facts(reader, ids)
                def late_values(reader, ids):
                    if moment == "before the values":
                        vanish(ids)
                    return values(reader, ids)
                with patch.object(InventoryReader, "segment_facts", late_facts), patch.object(InventoryReader, "detail_values", late_values):
                    read = self._group(f, source)
                self.assertEqual(pending, [])
                shown = read["memberCount"], read["quantity"], read["purchaseStore"], next(d["mixed"] for d in read["details"] if d["definition"]["key"] == "remark")
                after = (1, 5, {"mixed": False, "value": "Old"}, False)
                # MariaDB reads one snapshot, so it still sees both. PostgreSQL has to read again.
                self.assertEqual(shown, after if self.postgres else (2, 5, {"mixed": True, "value": None}, True))
                self.assertEqual(self._group(f, source)["token"] == read["token"], self.postgres)
        # On both engines: a read that stays incomplete is refused after three tries, and never answered.
        f = self._detail_fixture()
        ids = [self._segment(f, 2, length=3, columns={"purchase_store": store}) for store in ("Old", "New")]
        for incomplete, readable in ((1, True), (2, True), (3, False), (99, False)):
            with self.subTest(incomplete=incomplete):
                tries = []
                def short(reader, wanted):
                    tries.append(wanted)
                    found = facts(reader, wanted)
                    return found[:1] if len(tries) <= incomplete else found
                with patch.object(InventoryReader, "segment_facts", short):
                    if readable:
                        self.assertEqual(self._group(f, ids[0])["purchaseStore"], {"mixed": True, "value": None})
                    else:
                        with self.assertRaises(StockConflict) as caught:
                            self._group(f, ids[0])
                        self.assertIs(type(caught.exception), StockConflict)  # no reason, as other conflicts
                self.assertEqual(len(tries), min(incomplete + 1, 3))

    def test_undo_is_refused_when_one_of_its_rows_is_missing(self):
        """Gone before Undo looks, or while it waits for a segment. Never an error, never a part of the Undo."""
        from services.boxtrack_persistence.models import SegmentDetailChange
        table = SegmentDetailChange.__table__
        f = self._detail_fixture()
        def changed(members):
            length = len(self._stored(f)[0]) + 1
            ids = [self._segment(f, 2, length=length, note=f"Note {n}") for n in range(members)]
            change = self._set_group(f, ids[0], note="New", quantity=2 * members - 1)
            rows = [row for row, (placement, *_) in self._changes(f)[0].items() if placement in ids]
            self.assertEqual((len(rows), str(rows[0])), (members, change["changeId"]))
            return ids, change, rows
        remove = lambda session, row: session.execute(table.delete().where(table.c.group_id == f.group, table.c.id == row))
        for members in (1, 3):
            for position in range(members):
                with self.subTest("before", members=members, position=position):
                    ids, change, rows = changed(members)
                    with inventory_session(self.engine, authorized_group_id=f.group) as session:
                        remove(session, rows[position])
                    before = self._stored(f), self._changes(f)
                    # Without the first row nothing has this change ID any more, as for any unknown ID.
                    with self.assertRaises(StockConflict if position else InventoryNotFound):
                        self._undo_details(f, change)
                    self.assertEqual((self._stored(f), self._changes(f)), before)
                with self.subTest("while waiting", members=members, position=position):
                    ids, change, rows = changed(members)
                    before = self._stored(f)
                    with ThreadPoolExecutor(1) as pool:
                        with inventory_session(self.engine, authorized_group_id=f.group) as session:
                            session.execute(select(Placement.id).where(Placement.group_id == f.group, Placement.id == ids[-1]).with_for_update())
                            waiting = pool.submit(self._undo_details, f, change)
                            with self.assertRaises(FutureTimeout):
                                waiting.result(0.5)
                            remove(session, rows[position])
                        with self.assertRaisesRegex(StockConflict, "changed since"):
                            waiting.result(10)
                    self.assertEqual(self._stored(f), before)

    def test_replaced_values_go_together_also_when_a_row_is_missing(self):
        """Whichever row is gone, a change of any other segment finds and erases the rest."""
        from services.boxtrack_persistence.models import SegmentDetailChange
        table = SegmentDetailChange.__table__
        for missing in range(3):
            for edited in {0, 1, 2} - {missing}:
                with self.subTest(missing=missing, edited=edited):
                    f = self._detail_fixture()
                    ids = [self._segment(f, 2, length=3, note=f"Secret {n}") for n in range(3)]
                    self._set_group(f, ids[0], note="New")
                    rows = list(self._changes(f)[0])
                    with inventory_session(self.engine, authorized_group_id=f.group) as session:
                        session.execute(table.delete().where(table.c.group_id == f.group, table.c.id == rows[missing]))
                    self._set(f, ids[edited], 2, purchaseStore="Shop")
                    kept = {row: values for row, (_, _, _, values, _) in self._changes(f)[0].items() if values is not None}
                    self.assertEqual([set(values) for values in kept.values()], [{"details", "purchaseStore"}])
                    self.assertNotIn("Secret", json.dumps(list(kept.values())))

    # --- Household default currency (#251) ----------------------------------------

    def _currency_household(self, group=None):
        """An owner, a member who may add and edit inventory, and the settings service."""
        from types import SimpleNamespace
        from uuid6 import uuid7
        from services.boxtrack_application.household_settings import HouseholdSettingsService
        f = SimpleNamespace(group=group or uuid7(), owner=uuid7(), member=uuid7())
        member = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
        # The admin of the instance is here only a member of the household, to keep the two apart (#274).
        f.admin = uuid7()
        granted = {f.owner: member | {"boxtrack.household.manage"}, f.member: member, f.admin: member | {"boxtrack.instance.manage"}}
        f.allow = dict(check_access=lambda a, g: g == f.group and a in granted,
                       check_permission=lambda a, g, p: g == f.group and p in granted.get(a, ()))
        f.settings = HouseholdSettingsService(self.engine, **f.allow)
        f.as_owner, f.as_member, f.as_admin = ({"group_id": f.group, "account_id": account} for account in (f.owner, f.member, f.admin))
        def change(code, version, key=None, **scope):
            return f.settings.update({"defaultCurrency": code}, **{**f.as_owner, **scope}, expected_version=version,
                                     idempotency_key=key or uuid7().hex)
        f.change = change
        return f

    def _currency_rows(self, group):
        """The household's own currency with the document's version, and what a change writes next to them."""
        from services.boxtrack_persistence.models import HouseholdSettings, SettingValue
        with inventory_session(self.engine, authorized_group_id=group) as session:
            version = session.scalar(select(HouseholdSettings.version).where(HouseholdSettings.group_id == group))
            own = dict(session.execute(select(SettingValue.type_key, SettingValue.value).where(
                SettingValue.group_id == group, SettingValue.level == "household")).all())
            self.assertFalse(own and version is None, "a value without its document")
            count = lambda model: session.scalar(select(func.count()).select_from(model).where(model.group_id == group))
            return (own.get("household.currency"), version) if version else None, count(InventoryActivity), count(CreationReceipt)

    def _forget_settings(self, group):
        """As if the household had never changed a setting. Those of its accounts stay."""
        from services.boxtrack_persistence.models import HouseholdSettings, SettingValue
        with inventory_session(self.engine, authorized_group_id=group) as session:
            session.execute(SettingValue.__table__.delete().where(SettingValue.group_id == group, SettingValue.level == "household"))
            session.execute(HouseholdSettings.__table__.delete().where(HouseholdSettings.group_id == group))

    def test_household_currency_is_read_by_members_and_changed_by_the_owner(self):
        from uuid6 import uuid7
        f = self._currency_household()
        for scope in (f.as_owner, f.as_member):
            self.assertEqual(f.settings.get(**scope), {"defaultCurrency": "CAD", "onlineLookup": True, "canManage": scope is f.as_owner, "version": 1})
        self.assertEqual(self._currency_rows(f.group), (None, 0, 0))  # reading stores nothing
        for refused, error in ((f.as_member, InventoryWriteForbidden), ({"account_id": uuid7()}, InventoryNotFound)):
            with self.assertRaises(error):
                f.change("USD", 1, **refused)
        for refused in ({**f.as_owner, "account_id": uuid7()}, {**f.as_owner, "group_id": uuid7()}):
            with self.assertRaises(InventoryNotFound):
                f.settings.get(**refused)
        for code in ("usd", "Usd", "USD ", "ZZZ", "BGN", "XAU", "", None):
            with self.subTest(code=code), self.assertRaises(ValueError):
                f.change(code, 1)
        with self.assertRaises(InventoryPreconditionRequired):
            f.change("USD", None)
        with self.assertRaises(InventoryVersionMismatch):
            f.change("USD", 2)
        self.assertEqual(self._currency_rows(f.group), (None, 0, 0))  # and so does every refusal

        self.assertEqual(f.change("USD", 1), {"defaultCurrency": "USD", "onlineLookup": True, "canManage": True, "version": 2})
        self.assertEqual(f.settings.get(**f.as_member), {"defaultCurrency": "USD", "onlineLookup": True, "canManage": False, "version": 2})
        with self.assertRaises(InventoryVersionMismatch):
            f.change("EUR", 1)
        self.assertEqual(f.change("CAD", 2)["version"], 3)  # changing it back is the same edit
        self.assertEqual(f.change("CAD", 3)["version"], 4)  # the same code is an accepted edit too
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            events = session.scalars(select(InventoryActivity).where(InventoryActivity.group_id == f.group)
                                     .order_by(InventoryActivity.id)).all()
        self.assertEqual({(e.kind, e.subject_type, e.subject_id, e.actor_id) for e in events},
                         {("metadata_changed", "household", f.group, f.owner)})
        self.assertEqual([e.details for e in events], [
            {"fields": ["defaultCurrency"], "previousCurrency": old, "defaultCurrency": new, "version": version}
            for old, new, version in (("CAD", "USD", 2), ("USD", "CAD", 3), ("CAD", "CAD", 4))])

    def test_existing_households_read_cad_without_a_backfill(self):
        from services.boxtrack_persistence.models import HouseholdSettings
        for group in (A, B, *self.LEGACY_UPC):  # households with records from before 0040
            f = self._currency_household(group)
            self.assertEqual(f.settings.get(**f.as_member), {"defaultCurrency": "CAD", "onlineLookup": True, "canManage": False, "version": 1})
            with inventory_session(self.engine, authorized_group_id=group) as session:
                self.assertIsNone(session.get(HouseholdSettings, group))

    def test_household_currency_change_is_saved_once_per_key(self):
        f = self._currency_household()
        first = f.change("USD", 1, "same")
        self.assertEqual(f.change("USD", 1, "same"), first)
        self.assertEqual(self._currency_rows(f.group), (("USD", 2), 1, 1))
        f.change("EUR", 2)
        # Still the original answer, although the household has moved on.
        self.assertEqual(f.change("USD", 1, "same"), first)
        for other in (("GBP", 1), ("USD", 3)):
            with self.assertRaises(CreationConflict):
                f.change(*other, "same")
        with self.assertRaises(InventoryWriteForbidden):  # a retry is authorized again
            f.change("USD", 1, "same", **f.as_member)
        self.assertEqual(self._currency_rows(f.group), (("EUR", 3), 2, 2))
        with patch("services.boxtrack_application.household_settings.append_activity", side_effect=RuntimeError("fixture")):
            with self.assertRaises(RuntimeError):
                f.change("JPY", 3, "failed")
        self.assertEqual(self._currency_rows(f.group), (("EUR", 3), 2, 2))
        self.assertEqual(f.change("JPY", 3, "failed"), {"defaultCurrency": "JPY", "onlineLookup": True, "canManage": True, "version": 4})

    def test_household_currency_changes_at_once(self):
        """Also the first change ever, when there is no row to lock yet."""
        f = self._currency_household()
        for version in range(1, 7):
            barrier = Barrier(2, timeout=10)
            def attempt(code):
                barrier.wait()
                try:
                    return f.change(code, version)["defaultCurrency"]
                except InventoryVersionMismatch:
                    return "stale"
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(attempt, ("USD", "EUR")))
            self.assertEqual(results.count("stale"), 1, results)
            winner, = set(results) - {"stale"}
            self.assertEqual(f.settings.get(**f.as_owner), {"defaultCurrency": winner, "onlineLookup": True, "canManage": True, "version": version + 1})
        def retry(_):
            return f.change("CHF", 7, "one key")
        with ThreadPoolExecutor(3) as pool:
            self.assertEqual(list(pool.map(retry, range(3))), [{"defaultCurrency": "CHF", "onlineLookup": True, "canManage": True, "version": 8}] * 3)
        self.assertEqual(self._currency_rows(f.group), (("CHF", 8), 7, 7))

    def test_household_currency_is_isolated_between_households(self):
        from services.boxtrack_persistence.models import HouseholdSettings
        mine, theirs = self._currency_household(), self._currency_household()
        theirs.change("JPY", 1, "key")
        self.assertEqual(mine.settings.get(**mine.as_owner), {"defaultCurrency": "CAD", "onlineLookup": True, "canManage": True, "version": 1})
        # The same key and version belong to my household alone.
        self.assertEqual(mine.change("USD", 1, "key"), {"defaultCurrency": "USD", "onlineLookup": True, "canManage": True, "version": 2})
        self.assertEqual(theirs.settings.get(**theirs.as_owner), {"defaultCurrency": "JPY", "onlineLookup": True, "canManage": True, "version": 2})
        for call in (lambda: mine.settings.get(**{**mine.as_owner, "group_id": theirs.group}),
                     lambda: mine.change("EUR", 2, group_id=theirs.group)):
            with self.assertRaises(InventoryNotFound):
                call()
        self.assertEqual(self._currency_rows(theirs.group), (("JPY", 2), 1, 1))
        if self.postgres:
            table = HouseholdSettings.__table__
            with self.engine.connect() as conn:  # no household selected
                self.assertEqual(conn.execute(select(func.count()).select_from(table)).scalar_one(), 0)
            with inventory_session(self.engine, authorized_group_id=mine.group) as session:
                self.assertEqual(session.scalars(select(table.c.group_id)).all(), [mine.group])
                self.assertEqual(session.execute(table.update().values(version=9).where(
                    table.c.group_id == theirs.group)).rowcount, 0)
            with self.assertRaises(DBAPIError):
                with inventory_session(self.engine, authorized_group_id=mine.group) as session:
                    session.execute(table.insert().values(group_id=self._currency_household().group, version=1))

    def test_settings_document_database_checks(self):
        from services.boxtrack_persistence.models import HouseholdSettings
        table, group = HouseholdSettings.__table__, self._currency_household().group
        def insert(**values):
            with inventory_session(self.engine, authorized_group_id=group) as session:
                session.execute(table.insert().values(group_id=group, **values))
        # Core inserts skip the service, so the database itself must refuse. For the values: test_setting_value_checks.
        self.assert_constraint_violation(lambda: insert(version=0), kind="check")
        insert()
        self.assertEqual(self._currency_rows(group)[0], (None, 1))
        self.assert_constraint_violation(lambda: insert(), kind="unique")

    def test_household_currency_changes_no_recorded_amount(self):
        from decimal import Decimal
        from datetime import date
        from uuid6 import uuid7
        from services.boxtrack_persistence.database import QuantityContractRequired
        from services.boxtrack_persistence.inventory_export import capture
        from services.boxtrack_persistence.models import (AssetPurchase, CostHouseholdMode, IndividualAsset, PlacementCostComponent,
                                                          PlacementCostState, QuantityContractGate, StockAcquisition, StockLot)
        f = self._currency_household()
        item, purchased = uuid7(), {}
        updates = InventoryUpdateService(self.engine, **f.allow)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(CatalogueItem(group_id=f.group, id=item, name="Priced"))
            session.flush()
            # Recorded in the default, in another currency, without a price, and imported as it was.
            for amount, currency in (("12.5000", "CAD"), ("99.0000", "USD"), (None, None), ("0.0000", "DEM")):
                asset, placement = uuid7(), uuid7()
                session.add(IndividualAsset(group_id=f.group, id=asset, item_id=item))
                session.flush()
                session.add_all([
                    AssetPurchase(group_id=f.group, id=uuid7(), asset_id=asset, purchase_date=date(2024, 2, 3), store="Shop",
                                  amount=None if amount is None else Decimal(amount), currency=currency),
                    Placement(group_id=f.group, id=placement, item_id=item, asset_id=asset, quantity=1)])
                purchased[placement] = currency
        def recorded():
            tables = capture(self.engine, f.group)["tables"]
            return {name: rows for name, rows in tables.items() if name not in ("household_settings", "setting_values", "inventory_activity")}
        before = recorded()
        self.assertEqual(len(before["asset_purchases"]), 4)
        for version, code in enumerate(("USD", "JPY", "CAD"), 1):
            f.change(code, version)
            self.assertEqual(recorded(), before)
        # Nor does the server fill in the default when an amount is saved without a currency.
        placement = next(key for key, currency in purchased.items() if currency is None)
        body = {"purchaseDate": None, "amount": "5", "currency": None, "store": None, "warrantyDuration": None, "warrantyUnit": None}
        with self.assertRaisesRegex(ValueError, "Amount and currency"):
            updates.set_asset_purchase(placement, body, **f.as_owner, expected_version=1)
        self.assertEqual(recorded(), before)

        # A household with costs stays closed to current services, so its amounts cannot change either.
        lot, stock = uuid7(), uuid7()
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(StockLot(group_id=f.group, id=lot, item_id=item))
            session.flush()
            session.add(Placement(group_id=f.group, id=stock, item_id=item, lot_id=lot, quantity=3))
        with migration_fixture_session(self.engine, f.group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=f.group, minimum_contract=1))
            session.flush()
            session.add(StockAcquisition(group_id=f.group, lot_id=lot, item_id=item, quantity=Decimal(3), quantity_unit="count",
                                         amount=Decimal("7.5"), currency="GBP"))
            session.add(PlacementCostState(group_id=f.group, placement_id=stock, incomplete=0))
            session.flush()
            session.add(PlacementCostComponent(group_id=f.group, placement_id=stock, currency="GBP", amount=Decimal("7.5")))
        before = capture(self.engine, f.group)["tables"]
        for call in (lambda: f.change("USD", 4), lambda: f.settings.get(**f.as_owner)):
            with self.assertRaises(QuantityContractRequired):
                call()
        self.assertEqual(capture(self.engine, f.group)["tables"], before)

    def test_provisioned_household_currency(self):
        from services.boxtrack_persistence.household_settings import HouseholdSettingsConflict, initialize_default_currency
        def provision(f, code):
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                initialize_default_currency(session, code)
        without, chosen = self._currency_household(), self._currency_household()
        self.assertEqual(without.settings.get(**without.as_owner), {"defaultCurrency": "CAD", "onlineLookup": True, "canManage": True, "version": 1})
        for code in ("usd", "ZZZ", None):
            with self.assertRaises(ValueError):
                provision(chosen, code)
        provision(chosen, "USD")
        provision(chosen, "USD")  # a repeated run is harmless
        self.assertEqual(self._currency_rows(chosen.group), (("USD", 1), 0, 0))
        with self.assertRaises(HouseholdSettingsConflict):
            provision(chosen, "EUR")
        self.assertEqual(chosen.settings.get(**chosen.as_owner), {"defaultCurrency": "USD", "onlineLookup": True, "canManage": True, "version": 1})
        # The owner's first change works the same with and without a stored row.
        for f in (without, chosen):
            self.assertEqual(f.change("GBP", 1), {"defaultCurrency": "GBP", "onlineLookup": True, "canManage": True, "version": 2})
            with self.assertRaises(HouseholdSettingsConflict):
                provision(f, "USD")
            self.assertEqual(self._currency_rows(f.group)[0], ("GBP", 2))

    def test_household_currency_export_and_import(self):
        import tempfile
        from services.boxtrack_persistence.household_settings import HouseholdSettingsConflict, restore_household_settings
        from services.boxtrack_persistence.inventory_export import InventoryExportError, capture, verify_archive, write_archive
        from services.boxtrack_persistence.models import HouseholdSettings
        f, untouched = self._currency_household(), self._currency_household()
        f.change("USD", 1)
        f.change("EUR", 2)
        def restore(path, group=f.group):
            with inventory_session(self.engine, authorized_group_id=group) as session:
                return restore_household_settings(session, path)
        def forget():
            self._forget_settings(f.group)
        with tempfile.TemporaryDirectory() as directory:
            snapshot = capture(self.engine, f.group)
            path = write_archive(snapshot, f"{directory}/new")
            counts = verify_archive(path)["tableCounts"]
            self.assertEqual((counts["household_settings"], counts["setting_values"]), (1, 1))
            forget()
            self.assertEqual(f.settings.get(**f.as_owner)["defaultCurrency"], "CAD")
            self.assertTrue(restore(path))
            self.assertTrue(restore(path.read_bytes()))  # or its bytes; again changes nothing
            self.assertEqual(f.settings.get(**f.as_owner), {"defaultCurrency": "EUR", "onlineLookup": True, "canManage": True, "version": 3})
            self.assertEqual(capture(self.engine, f.group)["tables"], snapshot["tables"])
            self.assertEqual(f.change("JPY", 3)["version"], 4)  # the version goes on from there
            with self.assertRaises(HouseholdSettingsConflict):  # never overwrites a later choice
                restore(path)
            self.assertEqual(self._currency_rows(f.group)[0], ("JPY", 4))
            with self.assertRaisesRegex(InventoryExportError, "another household"):
                restore(path, untouched.group)

            # Never changed: no row to export, and CAD again after an import.
            path = write_archive(capture(self.engine, untouched.group), f"{directory}/untouched")
            self.assertEqual(verify_archive(path)["tableCounts"]["household_settings"], 0)
            self.assertFalse(restore(path, untouched.group))
            self.assertEqual(untouched.settings.get(**untouched.as_owner), {"defaultCurrency": "CAD", "onlineLookup": True, "canManage": True, "version": 1})
            # An export from before 0040 has no such table.
            older = {**snapshot, "schemaRevision": "0039_segment_detail_changes",
                     "tables": {name: rows for name, rows in snapshot["tables"].items() if name not in ("household_settings", "setting_values")}}
            self.assertFalse(restore(write_archive(older, f"{directory}/older")))
            self.assertEqual(self._currency_rows(f.group)[0], ("JPY", 4))

            forget()
            def altered(name, table="setting_values", **values):
                row, = snapshot["tables"][table]
                return write_archive({**snapshot, "tables": {**snapshot["tables"], table: [{**row, **values}]}}, f"{directory}/{name}")
            for number, (table, values) in enumerate((
                    ("household_settings", dict(version=0)), ("household_settings", dict(version="3")), ("household_settings", dict(version=True)),
                    *(("setting_values", values) for values in (
                        dict(value="eur"), dict(value=True), dict(version=0), dict(version="3"), dict(locked=1), dict(locked=True),
                        dict(level="global"), dict(level="user"), dict(level="device"), dict(type_key="household.colour"),
                        dict(scope_id=untouched.group), dict(scope_id="x"), dict(level="global", scope_id=f.member), dict(level="global", scope_id=UUID(int=0)), dict(updated_at_ms="now"), dict(updated_by="me"))))):
                with self.subTest(table=table, values=values), self.assertRaises(InventoryExportError):
                    restore(altered(f"bad{number}", table, **values))
            self.assertIsNone(self._currency_rows(f.group)[0])
            # A code that was active when it was saved comes back, even if it has been withdrawn since.
            self.assertTrue(restore(altered("withdrawn", value="BGN")))
            self.assertEqual(f.settings.get(**f.as_owner), {"defaultCurrency": "BGN", "onlineLookup": True, "canManage": True, "version": 3})
            self.assertEqual(f.change("EUR", 3), {"defaultCurrency": "EUR", "onlineLookup": True, "canManage": True, "version": 4})

    def test_an_archive_replaced_after_verification_is_not_imported(self):
        """Second review of #260: the settings must come from the bytes that were verified."""
        import os
        import tempfile
        from pathlib import Path
        from services.boxtrack_persistence import inventory_export
        from services.boxtrack_persistence.household_settings import restore_household_settings
        from services.boxtrack_persistence.models import HouseholdSettings
        verify = inventory_export.verify_archive
        def overwrite(path, data):
            path.write_bytes(data)
        def swap(path, data):
            other = path.with_suffix(".other")
            other.write_bytes(data)
            os.replace(other, path)
        for replace in (overwrite, swap):
            with self.subTest(replace.__name__), tempfile.TemporaryDirectory() as directory:
                mine, theirs = self._currency_household(), self._currency_household()
                mine.change("USD", 1)
                theirs.change("JPY", 1)
                theirs.change("EUR", 2)
                path, other = (inventory_export.write_archive(inventory_export.capture(self.engine, f.group), f"{directory}/{name}")
                               for name, f in (("mine", mine), ("theirs", theirs)))
                self._forget_settings(mine.group)
                def verify_then_replace(archive):
                    manifest = verify(archive)
                    replace(Path(path), other.read_bytes())
                    return manifest
                def restore():
                    with inventory_session(self.engine, authorized_group_id=mine.group) as session:
                        return restore_household_settings(session, path)
                with patch.object(inventory_export, "verify_archive", side_effect=verify_then_replace) as verified:
                    self.assertTrue(restore())
                verified.assert_called_once()
                self.assertEqual(path.read_bytes(), other.read_bytes())  # it really was replaced
                self.assertEqual(self._currency_rows(mine.group)[0], ("USD", 2))  # not their EUR, version 3
                with self.assertRaisesRegex(inventory_export.InventoryExportError, "another household"):
                    restore()  # the other archive, now that it is verified itself
                self.assertEqual(self._currency_rows(mine.group)[0], ("USD", 2))

    # --- Settings registry (#274) ---------------------------------------------

    @staticmethod
    def _every_level(**changes):
        """The declared settings, but with all three levels and a lock. No declared
        one has a user level yet."""
        from dataclasses import replace
        from services.boxtrack_persistence.setting_types import SETTING_TYPES, Level
        return patch.dict(SETTING_TYPES, {key: replace(setting, levels=tuple(Level), lockable=True, **changes)
                                          for key, setting in SETTING_TYPES.items()})

    def _settings_household(self, f=None):
        """A household with the registry. Global values are the whole database's, so they go afterwards."""
        from uuid6 import uuid7
        from services.boxtrack_application.settings import SettingsService
        from services.boxtrack_persistence.setting_types import Level, SettingKey
        f = f or self._currency_household()
        f.registry = SettingsService(self.engine, **f.allow)
        actors = {"global": f.as_admin, "household": f.as_owner, "user": f.as_member}
        def put(key, level, value, version, *, receipt=None, by=None, **options):
            return f.registry.update(SettingKey(key), Level(level), {"value": value, **options}, **(by or actors[level]),
                                     expected_version=version, idempotency_key=receipt or uuid7().hex)
        def seen(key, by=None):
            """The effective value, its source, whether it is locked, and where the account may change it."""
            row, = (row for row in f.registry.list(**(by or f.as_member))["settings"] if row["key"] == key)
            return row["value"], row["source"], row["locked"], [level["level"] for level in row["levels"] if level["canChange"]]
        f.put, f.seen = put, seen
        self.addCleanup(self._forget_global_settings)
        return f

    def _forget_global_settings(self):
        from services.boxtrack_persistence.models import SettingValue
        with Session(self.engine) as session, session.begin():
            if self.postgres:
                session.execute(text("SELECT set_config('boxtrack.settings_admin', 'on', true)"))
            session.execute(SettingValue.__table__.delete().where(SettingValue.level == "global"))

    def _setting_rows(self, group):
        """Every stored value of the household, its accounts and the instance, as the export would see them."""
        from services.boxtrack_persistence.models import SettingValue
        from services.boxtrack_persistence.setting_values import NOBODY, allow_transfer
        with inventory_session(self.engine, authorized_group_id=group) as session:
            allow_transfer(session.connection())
            return {(row.level, row.scope_id, row.type_key): (row.value, row.locked, row.version) for row in session.scalars(
                select(SettingValue).where(SettingValue.group_id.in_([group, NOBODY])))}

    def test_setting_resolution_at_every_level(self):
        from services.boxtrack_application.settings import SettingContext, SettingLocked, get_setting
        from services.boxtrack_persistence.setting_types import SettingKey
        key = "household.currency"
        with self._every_level():
            f = self._settings_household()
            other = self._settings_household()
            def effective(by):
                with inventory_session(self.engine, authorized_group_id=by["group_id"]) as session:
                    return get_setting(SettingKey(key), SettingContext(session, by["account_id"]))
            def check(member, owner, elsewhere):
                """Value and source for the member who has an own value, for the owner who has none, and in another household."""
                for (value, source, locked, _), by, household in ((member, f.as_member, f), (owner, f.as_owner, f), (elsewhere, other.as_member, other)):
                    self.assertEqual(household.seen(key, by)[:3], (value, source, locked))
                    self.assertEqual(effective(by), value)
            default = ("CAD", "default", False, None)
            check(default, default, default)
            self.assertEqual(self._setting_rows(f.group), {})  # reading stores nothing
            f.put(key, "global", "USD", 1)
            check(*[("USD", "global", False, None)] * 3)
            f.put(key, "household", "EUR", 1)
            check(("EUR", "household", False, None), ("EUR", "household", False, None), ("USD", "global", False, None))
            f.put(key, "user", "JPY", 1)
            check(("JPY", "user", False, None), ("EUR", "household", False, None), ("USD", "global", False, None))
            self.assertEqual((f.seen(key)[3], f.seen(key, f.as_owner)[3], f.seen(key, f.as_admin)[3]),
                             (["user"], ["household", "user"], ["global", "user"]))

            # A lock ends the search there. What is stored below stays, but does not count and cannot change.
            f.put(key, "household", "EUR", 2, locked=True)
            check(("EUR", "household", True, None), ("EUR", "household", True, None), ("USD", "global", False, None))
            self.assertEqual((f.seen(key)[3], f.seen(key, f.as_owner)[3]), ([], ["household"]))
            for value in ("GBP", None):
                with self.assertRaises(SettingLocked):
                    f.put(key, "user", value, 2)
            f.put(key, "global", "USD", 2, locked=True)
            check(*[("USD", "global", True, None)] * 3)
            self.assertEqual((f.seen(key)[3], f.seen(key, f.as_owner)[3], f.seen(key, f.as_admin)[3]), ([], [], ["global"]))
            for level, version in (("household", 3), ("user", 2)):
                with self.assertRaises(SettingLocked):
                    f.put(key, level, "GBP", version)
            f.put(key, "global", "CHF", 3)  # the lock stays when it is not mentioned
            check(*[("CHF", "global", True, None)] * 3)
            f.put(key, "global", "CHF", 4, locked=False)
            check(("EUR", "household", True, None), ("EUR", "household", True, None), ("CHF", "global", False, None))

            # A reset says nothing at that level again, and takes the lock with it.
            f.put(key, "household", None, 3)
            check(("JPY", "user", False, None), ("CHF", "global", False, None), ("CHF", "global", False, None))
            f.put(key, "user", None, 2)
            f.put(key, "global", None, 5)
            check(default, default, default)
            # The rows remain for their versions, so an old If-Match stays old.
            from services.boxtrack_persistence.setting_values import NOBODY
            self.assertEqual(self._setting_rows(f.group), {("global", NOBODY, key): (None, False, 6), ("household", f.group, key): (None, False, 4),
                                                           ("user", f.member, key): (None, False, 3)})
            for level in ("global", "household", "user"):
                with self.assertRaises(InventoryVersionMismatch):
                    f.put(key, level, "USD", 1)

    def test_setting_changes_that_are_refused(self):
        from services.boxtrack_application.settings import SettingContext, get_setting
        from services.boxtrack_persistence.setting_types import SettingKey
        from uuid6 import uuid7
        f = self._settings_household()
        currency, online, nobody = "household.currency", "lookup.online", {**f.as_owner, "account_id": uuid7()}
        # Neither of the two permissions covers the other, and a user level that a setting does not have is not reachable.
        for level, by, error in (("household", f.as_member, InventoryWriteForbidden), ("household", f.as_admin, InventoryWriteForbidden),
                                 ("global", f.as_member, InventoryWriteForbidden), ("global", f.as_owner, InventoryWriteForbidden),
                                 *((level, nobody, InventoryNotFound) for level in ("global", "household", "user")),
                                 *((level, {**f.as_owner, "group_id": uuid7()}, InventoryNotFound) for level in ("global", "household", "user"))):
            with self.subTest(level=level, by=by), self.assertRaises(error):
                f.put(online, level, False, 1, by=by)
        with self.assertRaises(InventoryNotFound):
            f.registry.list(**nobody)
        for key, level, value, options in (
                *((currency, "household", value, {}) for value in ("usd", "USD ", "ZZZ", "BGN", "", 840, True, ["USD"], {"code": "USD"})),
                *((online, "household", value, {}) for value in (0, 1, "false", "", [], {})),
                (online, "user", False, {}), (currency, "user", "USD", {}),  # no such level
                (online, "household", False, {"locked": True}),  # nothing below it
                (currency, "global", "USD", {"locked": True}),  # not lockable
                (online, "global", None, {"locked": True}),  # nothing to lock
                *((online, "global", False, {"locked": value}) for value in (None, 0, 1, "true")),
                (online, "household", False, {"accountId": str(f.member)}), (online, "household", False, {"canChange": True})):
            with self.subTest(key=key, level=level, value=value, options=options), self.assertRaises(ValueError):
                f.put(key, level, value, 1, **options)
        for payload in ({}, None, [], {"locked": True}, "USD"):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                f.registry.update(SettingKey.LOOKUP_ONLINE, "global", payload, **f.as_admin, expected_version=1, idempotency_key="k")
        with self.assertRaises(InventoryPreconditionRequired):
            f.put(online, "household", False, None)
        with self.assertRaises(InventoryVersionMismatch):
            f.put(online, "household", False, 2)
        with self.assertRaises(ValueError):
            f.registry.update(SettingKey.LOOKUP_ONLINE, "household", {"value": False}, **f.as_owner, expected_version=1)
        with self.assertRaises(TypeError):  # plain text is no key, also when it is spelled right
            f.registry.update(online, "household", {"value": False}, **f.as_owner, expected_version=1, idempotency_key="k")
        with inventory_session(self.engine, authorized_group_id=f.group) as session, self.assertRaises(TypeError):
            get_setting(online, SettingContext(session))
        self.assertEqual((self._setting_rows(f.group), self._currency_rows(f.group)), ({}, (None, 0, 0)))

        # Only an explicit True is a permission, asked for exactly this account and household.
        from services.boxtrack_application.settings import SettingsService
        asked = []
        for answer in (False, None, 1, "yes"):
            service = SettingsService(self.engine, check_access=f.allow["check_access"],
                                      check_permission=lambda *question: asked.append(question) or answer)
            for level in ("global", "household"):
                with self.assertRaises(InventoryWriteForbidden):
                    service.update(SettingKey.LOOKUP_ONLINE, level, {"value": False}, **f.as_owner, expected_version=1, idempotency_key="k")
            self.assertEqual({level["canChange"] for row in service.list(**f.as_owner)["settings"] for level in row["levels"]}, {False})
        self.assertEqual(set(asked), {(f.owner, f.group, "boxtrack.instance.manage"), (f.owner, f.group, "boxtrack.household.manage")})

    def test_setting_changes_are_versioned_recorded_and_saved_once(self):
        f = self._settings_household()
        saved = f.put("lookup.online", "household", False, 1, receipt="same")
        self.assertEqual(saved, {"key": "lookup.online", "level": "household", "value": False, "locked": False, "version": 2})
        f.put("lookup.online", "household", True, 2)
        self.assertEqual(f.put("lookup.online", "household", False, 1, receipt="same"), saved)  # still the original answer
        for key, level, value, version in (("lookup.online", "household", True, 1), ("lookup.online", "household", False, 3),
                                           ("household.currency", "household", "USD", 1)):
            with self.assertRaises(CreationConflict):
                f.put(key, level, value, version, receipt="same")
        with self.assertRaises(InventoryWriteForbidden):  # a retry is authorized again
            f.put("lookup.online", "household", False, 1, receipt="same", by=f.as_member)
        f.put("lookup.online", "global", False, 1, locked=True)
        self.assertEqual(f.put("lookup.online", "household", False, 1, receipt="same"), saved)  # it was made before the lock
        f.put("lookup.online", "global", None, 2)
        with patch("services.boxtrack_application.settings.append_activity", side_effect=RuntimeError("fixture")):
            with self.assertRaises(RuntimeError):
                f.put("household.currency", "household", "USD", 1, receipt="failed")
        self.assertEqual(self._currency_rows(f.group), ((None, 3), 4, 4))
        f.put("household.currency", "household", "USD", 1, receipt="failed")
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            events = session.scalars(select(InventoryActivity).where(InventoryActivity.group_id == f.group).order_by(InventoryActivity.id)).all()
        self.assertEqual({(e.kind, e.subject_type, e.subject_id) for e in events}, {("metadata_changed", "household", f.group)})
        online = {"fields": ["lookup.online"], "level": "household"}
        self.assertEqual([(e.actor_id, e.details) for e in events], [
            (f.owner, {**online, "previousValue": None, "value": False, "version": 2}),
            (f.owner, {**online, "previousValue": False, "value": True, "version": 3}),
            (f.admin, {**online, "level": "global", "previousValue": None, "value": False, "previousLocked": False, "locked": True, "version": 2}),
            (f.admin, {**online, "level": "global", "previousValue": False, "value": None, "previousLocked": True, "locked": False, "version": 3}),
            (f.owner, {"fields": ["household.currency"], "level": "household", "previousValue": None, "value": "USD", "version": 2})])
        # The same value again is an edit too, also by the same account within the same millisecond.
        with patch("services.boxtrack_persistence.setting_values.time_ns", return_value=1_800_000_000_000_000_000):
            self.assertEqual([f.put("lookup.online", "household", True, version)["version"] for version in (3, 4)], [4, 5])
        # Who and when, next to the value.
        from services.boxtrack_persistence.models import SettingValue
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            row = session.scalars(select(SettingValue).where(SettingValue.group_id == f.group, SettingValue.type_key == "household.currency")).one()
            self.assertEqual(row.updated_by, f.owner)
            self.assertAlmostEqual(row.updated_at_ms, events[-1].occurred_at_ms, delta=5000)

    def test_personal_settings_stay_out_of_the_history(self):
        with self._every_level():
            f = self._settings_household()
            f.put("household.currency", "user", "JPY", 1)
            self.assertEqual(self._currency_rows(f.group), (None, 0, 1))  # nor does it touch the household's document
            self.assertNotIn("JPY", str(f.registry.list(**f.as_owner)))
        # A household's free text is named, never quoted.
        with self._every_level(value_type="string", default="None"):
            f = self._settings_household()
            f.put("household.currency", "household", "Grandma's house", 1)
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                details = session.scalars(select(InventoryActivity.details).where(InventoryActivity.group_id == f.group)).all()
            self.assertEqual(details, [{"fields": ["household.currency"], "level": "household", "version": 2}])

    def test_household_settings_answer_from_the_registry(self):
        """Both contracts change the same values. The older one keeps its own version."""
        from services.boxtrack_application.barcode_providers import Suggestion
        from services.boxtrack_application.settings import SettingLocked
        f = self._settings_household(self._lookup_household(Suggestion("Online")))
        document = lambda: tuple(f.settings.get(**f.as_member)[name] for name in ("defaultCurrency", "onlineLookup", "version"))
        f.change("USD", 1)
        self.assertEqual(document(), ("USD", True, 2))
        self.assertEqual(f.seen("household.currency"), ("USD", "household", False, []))
        # A change in the registry makes an older If-Match of the document outdated.
        f.put("lookup.online", "household", False, 1)
        self.assertEqual(document(), ("USD", False, 3))
        with self.assertRaises(InventoryVersionMismatch):
            f.change("EUR", 2)
        # And the other way around, for the setting that was changed only.
        f.settings.update({"onlineLookup": True}, **f.as_owner, expected_version=3, idempotency_key="on")
        with self.assertRaises(InventoryVersionMismatch):
            f.put("lookup.online", "household", False, 2)
        f.put("household.currency", "household", None, 2)
        self.assertEqual(document(), ("CAD", True, 5))

        # A global value applies to households that chose nothing, and is no change of theirs.
        f.put("household.currency", "global", "GBP", 1)
        self.assertEqual(document(), ("GBP", True, 5))
        self.assertEqual(f.change("USD", 5)["version"], 6)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            last = session.scalars(select(InventoryActivity).where(InventoryActivity.group_id == f.group).order_by(InventoryActivity.id.desc())).first()
        self.assertEqual(last.details, {"fields": ["defaultCurrency"], "previousCurrency": "GBP", "defaultCurrency": "USD", "version": 6})

        # Locked off for the instance: no provider is asked, and the older contract cannot turn it on either.
        f.put("lookup.online", "global", False, 1, locked=True)
        self.assertEqual(document(), ("USD", False, 6))
        self.assertEqual([outcome for step, outcome in f.steps(f.look_up(self._new_code()))][-2:], ["disabled", "disabled"])
        self.assertEqual(f.asked(), [])
        before = self._setting_rows(f.group), self._currency_rows(f.group)
        for body in ({"onlineLookup": True}, {"onlineLookup": False}, {"defaultCurrency": "EUR", "onlineLookup": True}):
            with self.assertRaises(SettingLocked):
                f.settings.update(body, **f.as_owner, expected_version=6, idempotency_key="locked")
        self.assertEqual((self._setting_rows(f.group), self._currency_rows(f.group)), before)  # and the currency did not change alone
        self.assertEqual(f.change("EUR", 6)["version"], 7)  # the other setting is not locked
        self.assertIs(f.settings.get(**f.as_owner)["canManage"], True)

    def test_an_unreadable_stored_setting_is_never_replaced_by_the_default(self):
        """The default would turn online lookup back on."""
        from services.boxtrack_application.barcode_providers import Suggestion
        from services.boxtrack_persistence.models import SettingValue
        from services.boxtrack_persistence.setting_types import UnreadableSetting
        f = self._settings_household(self._lookup_household(Suggestion("Online")))
        f.put("lookup.online", "household", False, 1)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.execute(SettingValue.__table__.update().where(SettingValue.group_id == f.group).values(value="off"))
        for call in (lambda: f.settings.get(**f.as_owner), lambda: f.registry.list(**f.as_owner), lambda: f.look_up(self._new_code())):
            with self.assertRaises(UnreadableSetting):
                call()
        self.assertEqual(f.asked(), [])

    @contextmanager
    def _without_setting_checks(self):
        """A session in which the database does not check values, as after a restored or repaired table."""
        table, names = "boxtrack_inventory.setting_values", ("ck_setting_value_lock", "ck_setting_value_json_null")
        definitions = {}
        with Session(self.engine) as session, session.begin():
            if self.postgres:
                for name in names:
                    definitions[name] = session.scalar(text("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = :name"), {"name": name})
                    session.execute(text(f"ALTER TABLE {table} DROP CONSTRAINT {name}"))
        try:
            with Session(self.engine) as session, session.begin():
                if self.postgres:
                    session.execute(text("SELECT set_config('boxtrack.settings_admin', 'on', true)"))
                else:
                    session.execute(text("SET SESSION check_constraint_checks = 0"))
                try:
                    yield session
                finally:
                    if not self.postgres:
                        session.execute(text("SET SESSION check_constraint_checks = 1"))
        finally:
            with Session(self.engine) as session, session.begin():
                for name, definition in definitions.items():  # the rows that broke them stay until the end of the test
                    session.execute(text(f"ALTER TABLE {table} ADD CONSTRAINT {name} {definition} NOT VALID"))

    def _validate_setting_checks(self):
        """Valid again for every row, as the migration made them. The corrupted ones must be gone."""
        if self.postgres:
            with Session(self.engine) as session, session.begin():
                for name in ("ck_setting_value_lock", "ck_setting_value_json_null"):
                    session.execute(text(f"ALTER TABLE boxtrack_inventory.setting_values VALIDATE CONSTRAINT {name}"))

    def test_a_corrupted_value_is_never_exported_or_restored_as_a_reset(self):
        """A reset lets the default apply, which asks providers. So a JSON null must not become one."""
        import tempfile
        from sqlalchemy import JSON
        from services.boxtrack_application.barcode_providers import Suggestion
        from services.boxtrack_persistence.household_settings import restore_household_settings
        from services.boxtrack_persistence.inventory_export import InventoryExportError, capture, write_archive
        from services.boxtrack_persistence.models import SettingValue
        from services.boxtrack_persistence.setting_types import UnreadableSetting
        table, key = SettingValue.__table__, "lookup.online"
        def scope_of(session, f):
            if self.postgres:
                for name, value in (("group_id", f.group), ("settings_account_id", f.member)):
                    session.execute(text("SELECT set_config(:name, :value, true)"), {"name": "boxtrack." + name, "value": str(value)})
        for level in ("household", "user"):
            with self.subTest(level=level), self._every_level(), tempfile.TemporaryDirectory() as directory:
                f = self._settings_household(self._lookup_household(Suggestion("Online")))
                f.put(key, level, False, 1)
                f.put(key, level, None, 2)  # a reset, which is SQL NULL
                where = (table.c.group_id == f.group, table.c.level == level)
                reset = capture(self.engine, f.group)
                archive = write_archive(reset, f"{directory}/reset")
                def restore(path):
                    with inventory_session(self.engine, authorized_group_id=f.group) as session:
                        return restore_household_settings(session, path)
                def stored():
                    """The row as the database has it: whether it is SQL NULL, and its text."""
                    with Session(self.engine) as session, session.begin():
                        scope_of(session, f)
                        return session.execute(text("SELECT level, value IS NULL, CAST(value AS CHAR(20)), locked, version FROM boxtrack_inventory.setting_values "
                                                    "WHERE group_id = :group"), {"group": f.group if self.postgres else f.group.hex}).tuples().all()
                self.assertEqual([row[:2] for row in stored()], [(level, True)])
                with self._without_setting_checks() as session:
                    scope_of(session, f)
                    self.assertEqual(session.execute(table.update().where(*where).values(value=JSON.NULL)).rowcount, 1)
                corrupted, document = stored(), self._currency_rows(f.group)
                self.assertEqual([(row[1], row[2].strip()) for row in corrupted], [(False, "null")])
                # Not exported, so there is no archive that says "reset".
                with self.assertRaisesRegex(InventoryExportError, "JSON null"):
                    capture(self.engine, f.group)
                # Nor taken for the reset of a good archive, though value, lock and version look the same.
                with self.assertRaises(UnreadableSetting):
                    restore(archive)
                self.assertEqual((stored(), self._currency_rows(f.group)), (corrupted, document))
                with self.assertRaises(UnreadableSetting):
                    f.look_up(self._new_code())
                self.assertEqual(f.asked(), [])
                # Another household is not affected by it.
                other = self._settings_household()
                other.put(key, "household", None, 1)
                self.assertEqual(len(capture(self.engine, other.group)["tables"]["setting_values"]), 1)
                # The real reset still goes out and comes back as SQL NULL, with its version.
                with Session(self.engine) as session, session.begin():
                    scope_of(session, f)
                    self.assertEqual(session.execute(table.delete().where(*where)).rowcount, 1)
                self._forget_settings(f.group)
                self.assertEqual(stored(), [])
                self.assertTrue(restore(archive))
                self.assertEqual([(row[0], row[1], row[4]) for row in stored()], [(level, True, 3)])
                self.assertEqual(capture(self.engine, f.group)["tables"]["setting_values"], reset["tables"]["setting_values"])
                self.assertTrue(restore(archive))  # again changes nothing
                self.assertEqual(f.seen(key)[:2], (True, "default"))
        self._validate_setting_checks()

    def test_a_corrupted_lock_never_leads_to_a_provider_call(self):
        """The global lock is "off", and then loses its value. The default is "on"."""
        from sqlalchemy import JSON, null
        from services.boxtrack_application.barcode_providers import Suggestion
        from services.boxtrack_persistence.models import SettingValue
        from services.boxtrack_persistence.setting_types import UnreadableSetting
        for corrupt, locked in ((JSON.NULL, True), (null(), True), (JSON.NULL, False), ("off", True)):
            for own in (None, True, False):
                with self.subTest(corrupt=str(corrupt), locked=locked, own=own):
                    self._forget_global_settings()
                    f = self._settings_household(self._lookup_household(Suggestion("Online")))
                    if own is not None:
                        f.put("lookup.online", "household", own, 1)
                    f.put("lookup.online", "global", False, 1, locked=True)
                    with self._without_setting_checks() as session:
                        self.assertEqual(session.execute(SettingValue.__table__.update().where(
                            SettingValue.level == "global").values(value=corrupt, locked=locked)).rowcount, 1)
                    before = self._setting_rows(f.group), self._currency_rows(f.group)
                    for call in (lambda: f.look_up(self._new_code()), lambda: f.settings.online_lookup(**f.as_member),
                                 lambda: f.settings.get(**f.as_member), lambda: f.registry.list(**f.as_admin),
                                 lambda: f.put("lookup.online", "household", True, 1 if own is None else 2),
                                 lambda: f.settings.update({"onlineLookup": True}, **f.as_owner, expected_version=1 if own is None else 2, idempotency_key="k")):
                        with self.assertRaises(UnreadableSetting):
                            call()
                    self.assertEqual(f.asked(), [])
                    self.assertEqual((self._setting_rows(f.group), self._currency_rows(f.group)), before)
        self._forget_global_settings()
        self._validate_setting_checks()

    def test_nothing_writes_a_json_null(self):
        """Not a reset, a claimed row, provisioning or an import: "says nothing" is SQL NULL."""
        import tempfile
        from services.boxtrack_persistence.household_settings import restore_household_settings
        from services.boxtrack_persistence.inventory_export import capture, write_archive
        from services.boxtrack_persistence.setting_values import allow_transfer
        with self._every_level(), tempfile.TemporaryDirectory() as directory:
            f = self._settings_household()
            for level in ("household", "user", "global"):
                f.put("household.currency", level, "USD", 1)
                f.put("household.currency", level, None, 2)
            def kinds():
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    allow_transfer(session.connection())
                    return set(session.execute(text("SELECT level, value IS NULL FROM boxtrack_inventory.setting_values "
                                                    "WHERE group_id = :group OR level = 'global'"),
                                               {"group": f.group if self.postgres else f.group.hex}).tuples())
            self.assertEqual(kinds(), {("household", True), ("user", True), ("global", True)})
            path = write_archive(capture(self.engine, f.group), f"{directory}/out")
            self._forget_settings(f.group)
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                self.assertTrue(restore_household_settings(session, path))
            self.assertEqual(kinds(), {("household", True), ("user", True), ("global", True)})

    def test_setting_changes_at_once(self):
        """At every level, also the first change, when there is no row to lock yet."""
        key = "household.currency"
        with self._every_level():
            f = self._settings_household()
            for level in ("global", "household", "user"):
                for version in range(1, 5):
                    barrier = Barrier(2, timeout=10)
                    def attempt(code):
                        barrier.wait()
                        try:
                            return f.put(key, level, code, version)["value"]
                        except InventoryVersionMismatch:
                            return "stale"
                    with ThreadPoolExecutor(2) as pool:
                        results = list(pool.map(attempt, ("USD", "EUR")))
                    self.assertEqual(results.count("stale"), 1, (level, results))
                    winner, = set(results) - {"stale"}
                    self.assertEqual(f.seen(key)[:2], (winner, level))
                with ThreadPoolExecutor(3) as pool:
                    retried = list(pool.map(lambda _: f.put(key, level, "CHF", 5, receipt="one key " + level), range(3)))
                self.assertEqual(retried, [{"key": key, "level": level, "value": "CHF", "locked": False, "version": 6}] * 3)
        # Through both contracts: one of them sees the other's version, and nothing is counted twice.
        f = self._settings_household()
        barrier = Barrier(2, timeout=10)
        def older():
            barrier.wait()
            try:
                return f.settings.update({"onlineLookup": False}, **f.as_owner, expected_version=1, idempotency_key="older")["version"]
            except InventoryVersionMismatch:
                return "stale"
        def registry():
            barrier.wait()
            try:
                return f.put("lookup.online", "household", False, 1)["version"]
            except InventoryVersionMismatch:
                return "stale"
        with ThreadPoolExecutor(2) as pool:
            results = [future.result() for future in (pool.submit(older), pool.submit(registry))]
        self.assertEqual(sorted(map(str, results)), ["2", "stale"])
        self.assertEqual(self._currency_rows(f.group), ((None, 2), 1, 1))

    def _overlapping_lock(self, prepare, lower, lock, *, first, lower_level="household"):
        """Two writes of one setting at different levels that overlap, in a fixed order (second review of #278).

        `first` has read what it checks, and stops there. The other one starts and has to
        wait, while anyone can still read. Returns what was read meanwhile and both outcomes.
        """
        from services.boxtrack_application import settings as module
        from services.boxtrack_application.settings import SettingLocked
        f = prepare()
        read, reached, go_on, admin_rights = module.read_settings, Event(), Event(), []
        def stop_after_the_check(session, keys, *, account_id=None):
            result = read(session, keys, account_id=account_id)
            if current_thread().name.startswith(first):
                if self.postgres and first == "lower":
                    admin_rights.append(session.scalar(text("SELECT current_setting('boxtrack.settings_admin', true)")))
                reached.set()
                self.assertTrue(go_on.wait(20))
            return result
        def outcome(write):
            try:
                return write(f)
            except SettingLocked:
                return "locked"
        with patch.object(module, "read_settings", stop_after_the_check), \
                ThreadPoolExecutor(1, thread_name_prefix="lower") as below, ThreadPoolExecutor(1, thread_name_prefix="lock") as above:
            jobs = {"lower": (below, lower), "lock": (above, lock)}
            second = "lock" if first == "lower" else "lower"
            try:
                running = {first: jobs[first][0].submit(outcome, jobs[first][1])}
                self.assertTrue(reached.wait(10))
                running[second] = jobs[second][0].submit(outcome, jobs[second][1])
                finished, _ = wait([running[second]], timeout=0.5)
                meanwhile = f.seen("lookup.online", f.as_owner)[:3]
            finally:
                go_on.set()
            results = {name: job.result(20) for name, job in running.items()}
        self.assertFalse(finished, "the second write did not wait for the first")
        self.assertNotIn("on", admin_rights)  # the lower write never had the right to change global rows
        return f, meanwhile, results["lower"], results["lock"]

    def test_a_lock_and_a_write_below_it_never_overlap(self):
        """The write below is refused, or done before the lock. Through both contracts,
        with and without a row above, and with someone reading in between."""
        from services.boxtrack_persistence.setting_values import NOBODY
        key = "lookup.online"
        def existing():
            f = self._settings_household()
            f.put(key, "global", False, 1)
            f.put(key, "household", False, 1)
            return f, 2
        def absent():
            f = self._settings_household()
            f.put(key, "household", False, 1)
            return f, 1
        older = lambda body: lambda f: f.settings.update(body, **f.as_owner, expected_version=2, idempotency_key="lower")
        contracts = {"registry": lambda f: f.put(key, "household", True, 2, receipt="lower"),
                     "older": older({"onlineLookup": True}), "older, both": older({"onlineLookup": True, "defaultCurrency": "USD"})}
        for rows, (name, lower), first in ((rows, contract, first) for rows in (existing, absent) for contract in contracts.items() for first in ("lock", "lower")):
            with self.subTest(rows=rows.__name__, contract=name, first=first):
                self._forget_global_settings()
                before = {}
                def prepare():
                    f, f.global_version = rows()
                    before.update(rows=self._setting_rows(f.group), document=self._currency_rows(f.group))
                    return f
                lock = lambda f: f.put(key, "global", False, f.global_version, locked=True, receipt="lock")
                f, meanwhile, below, above = self._overlapping_lock(prepare, lower, lock, first=first)
                self.assertEqual(meanwhile, (False, "household", False))  # neither is visible before it is complete
                self.assertEqual((above["value"], above["locked"], above["version"]), (False, True, f.global_version + 1))
                self.assertEqual(f.seen(key, f.as_owner)[:3], (False, "global", True))
                after, (document, events, receipts) = self._setting_rows(f.group), self._currency_rows(f.group)
                self.assertEqual(after.pop(("global", NOBODY, key)), (False, True, f.global_version + 1))
                before["rows"].pop(("global", NOBODY, key), None)
                (currency, version), old_events, old_receipts = before["document"]
                if first == "lock":  # nothing of the refused write remains, also not of its other setting
                    self.assertEqual(below, "locked")
                    self.assertEqual((after, document), (before["rows"], (currency, version)))
                    self.assertEqual((events, receipts), (old_events + 1, old_receipts + 1))  # the lock's
                else:
                    self.assertNotEqual(below, "locked")
                    self.assertEqual(after["household", f.group, key], (True, False, 3))
                    self.assertEqual((document[1], events, receipts), (version + 1, old_events + 2, old_receipts + 2))
                # Whichever came first, no later write gets below the lock.
                from services.boxtrack_application.settings import SettingLocked
                with self.assertRaises(SettingLocked):
                    f.put(key, "household", True, after["household", f.group, key][2])

    def test_a_household_lock_and_an_accounts_own_write_never_overlap(self):
        key = "lookup.online"
        with self._every_level():
            for first in ("lock", "lower"):
                with self.subTest(first=first):
                    f, meanwhile, below, above = self._overlapping_lock(
                        self._settings_household, lambda f: f.put(key, "user", False, 1),
                        lambda f: f.put(key, "household", True, 1, locked=True), first=first)
                    self.assertEqual((meanwhile, above["locked"]), ((True, "default", False), True))
                    self.assertEqual(below == "locked", first == "lock")
                    self.assertEqual(("user", f.member, key) in self._setting_rows(f.group), first == "lower")
                    self.assertEqual(f.seen(key)[:3], (True, "household", True))

    def test_an_import_and_a_change_of_another_setting_in_its_scope_never_overlap(self):
        """The archive has one setting of one account, and no document. The account changes
        another one meanwhile. An import restores a whole scope, so it refuses that, or was
        complete before (re-check of #278)."""
        import tempfile
        from services.boxtrack_application import settings as writes
        from services.boxtrack_persistence import household_settings as imports
        from services.boxtrack_persistence.inventory_export import capture, verify_archive, write_archive
        from services.boxtrack_persistence.models import SettingValue
        archived, other = "household.currency", "lookup.online"
        for first in ("import", "change"):
            with self.subTest(first=first), self._every_level(), tempfile.TemporaryDirectory() as directory:
                f = self._settings_household()
                f.put(archived, "user", "JPY", 1)
                path = write_archive(capture(self.engine, f.group), f"{directory}/out")
                counts = verify_archive(path)["tableCounts"]
                self.assertEqual((counts["household_settings"], counts["setting_values"]), (0, 1))
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    if self.postgres:
                        session.execute(text("SELECT set_config('boxtrack.settings_account_id', :account, true)"), {"account": str(f.member)})
                    self.assertEqual(session.execute(SettingValue.__table__.delete().where(SettingValue.group_id == f.group)).rowcount, 1)
                reached, go_on = Event(), Event()
                def pausing(read, name):
                    def paused(*args, **kwargs):
                        result = read(*args, **kwargs)
                        if first == name and current_thread().name.startswith(name):
                            reached.set()
                            self.assertTrue(go_on.wait(20))
                        return result
                    return paused
                def restore():
                    try:
                        with inventory_session(self.engine, authorized_group_id=f.group) as session:
                            return imports.restore_household_settings(session, path)
                    except imports.HouseholdSettingsConflict:
                        return "refused"
                jobs = {"import": restore, "change": lambda: f.put(other, "user", False, 1)["version"]}
                second = "change" if first == "import" else "import"
                with patch.object(imports, "read_transferred", pausing(imports.read_transferred, "import")), \
                        patch.object(writes, "read_settings", pausing(writes.read_settings, "change")), \
                        ThreadPoolExecutor(1, thread_name_prefix="import") as importing, ThreadPoolExecutor(1, thread_name_prefix="change") as changing:
                    pools = {"import": importing, "change": changing}
                    try:
                        running = {first: pools[first].submit(jobs[first])}
                        self.assertTrue(reached.wait(10))
                        running[second] = pools[second].submit(jobs[second])
                        finished, _ = wait([running[second]], timeout=0.5)
                        meanwhile = f.seen(archived)[:2], f.seen(other)[:2]
                    finally:
                        go_on.set()
                    results = {name: job.result(20) for name, job in running.items()}
                self.assertFalse(finished, "the second one did not wait for the first")
                self.assertEqual(meanwhile, (("CAD", "default"), (True, "default")))  # neither is visible before it is complete
                changed = {("user", f.member, other): (False, False, 2)}
                if first == "import":
                    self.assertEqual(results, {"import": True, "change": 2})
                    self.assertEqual(self._setting_rows(f.group), {("user", f.member, archived): ("JPY", False, 2), **changed})
                else:
                    self.assertEqual(results, {"import": "refused", "change": 2})
                    self.assertEqual(self._setting_rows(f.group), changed)
                self.assertEqual(self._currency_rows(f.group)[0], None)

    def test_every_settings_write_locks_its_settings_first_and_in_order(self):
        """No value is read or written before that, and on MariaDB no ordinary read at all:
        it would fix what the check sees to a moment before the wait."""
        import re
        from sqlalchemy import event
        from services.boxtrack_persistence.household_settings import initialize_default_currency, restore_household_settings
        from services.boxtrack_persistence.inventory_export import capture, write_archive
        from services.boxtrack_persistence.setting_types import Level, SettingKey
        from services.boxtrack_persistence.setting_values import lock_setting, lock_settings
        import tempfile
        f = self._settings_household()
        f.put("lookup.online", "household", False, 1)
        statements = []
        def record(_connection, _cursor, statement, parameters, *_):
            values = parameters.values() if isinstance(parameters, dict) else parameters
            statements.append((statement, [value for value in values if value in list(SettingKey)]))
        both, online = ["household.currency", "lookup.online"], ["lookup.online"]
        with tempfile.TemporaryDirectory() as directory:
            path = write_archive(capture(self.engine, f.group), f"{directory}/out")
            def in_session(work):
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    work(session)
            for name, write, locked in (
                    ("global", lambda: f.put("lookup.online", "global", False, 1), online),
                    ("household", lambda: f.put("lookup.online", "household", True, 2), online),
                    ("older", lambda: f.settings.update({"onlineLookup": False}, **f.as_owner, expected_version=3, idempotency_key="one"), both),
                    ("older, both", lambda: f.settings.update({"onlineLookup": False, "defaultCurrency": "USD"}, **f.as_owner, expected_version=4,
                                                              idempotency_key="both"), both),
                    ("provisioning", lambda: in_session(lambda session: initialize_default_currency(session, "USD")), both),
                    ("import", lambda: (self._forget_settings(f.group), statements.clear(),
                                        in_session(lambda session: restore_household_settings(session, path))), both)):
                with self.subTest(write=name):
                    statements.clear()
                    event.listen(self.engine, "before_cursor_execute", record)
                    try:
                        write()
                    finally:
                        event.remove(self.engine, "before_cursor_execute", record)
                    types = [index for index, (statement, _) in enumerate(statements) if "setting_types" in statement]
                    self.assertEqual([statements[index][1] for index in types], [[key] for key in locked])
                    self.assertTrue(all("FOR UPDATE" in statements[index][0] for index in types))
                    for statement, _ in statements[:types[-1]]:
                        self.assertNotRegex(statement, "setting_values|household_settings")
                        if re.match(r"\s*SELECT", statement) and "set_config" not in statement:
                            self.assertRegex(statement, "FOR (UPDATE|SHARE)|LOCK IN SHARE MODE")
        # A write that forgets it, forgets one of them, or takes them one after the other does not run.
        for keys in ((), (SettingKey.HOUSEHOLD_CURRENCY,)):
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                lock_settings(session, keys)
                with self.assertRaisesRegex(RuntimeError, "without its lock"):
                    lock_setting(session, SettingKey.LOOKUP_ONLINE, Level.HOUSEHOLD)
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            lock_settings(session, [SettingKey.LOOKUP_ONLINE])
            lock_settings(session, [SettingKey.LOOKUP_ONLINE])
            with self.assertRaisesRegex(RuntimeError, "at once"):
                lock_settings(session, SettingKey)
        # The lock ends with its transaction, also in the same session.
        with Session(self.engine) as session:
            session.info["boxtrack_group_id"] = f.group
            with session.begin():
                lock_settings(session, [SettingKey.LOOKUP_ONLINE])
            with session.begin(), self.assertRaisesRegex(RuntimeError, "without its lock"):
                lock_setting(session, SettingKey.LOOKUP_ONLINE, Level.HOUSEHOLD)

    def test_many_settings_writes_at_once_never_wait_in_a_circle(self):
        """Several households, both contracts and the admin, in whatever order they come."""
        from random import Random
        from services.boxtrack_application.settings import SettingLocked
        households = [self._settings_household() for _ in range(3)]
        def work(seed):
            random = Random(seed)
            done = 0
            for _ in range(12):
                f, key = random.choice(households), random.choice(("household.currency", "lookup.online"))
                value = random.choice(("USD", "EUR")) if key == "household.currency" else random.choice((True, False))
                try:
                    if random.random() < 0.4:
                        f.settings.update({"onlineLookup": True, "defaultCurrency": "USD"}, **f.as_owner,
                                          expected_version=f.settings.get(**f.as_owner)["version"], idempotency_key=str(random.random()))
                    else:
                        level = random.choice(("global", "household"))
                        row, = (row for row in f.registry.list(**f.as_owner)["settings"] if row["key"] == key)
                        version, = (each["version"] for each in row["levels"] if each["level"] == level)
                        options = {"locked": random.random() < 0.3} if (key, level) == ("lookup.online", "global") else {}
                        f.put(key, level, value, version, **options)
                    done += 1
                except (InventoryVersionMismatch, SettingLocked):
                    pass  # a deadlock would be an OperationalError
            return done
        with ThreadPoolExecutor(6) as pool:
            self.assertGreater(sum(pool.map(work, range(6))), 6)

    def test_settings_are_isolated_between_households_and_accounts(self):
        from services.boxtrack_persistence.models import SettingValue
        from services.boxtrack_persistence.setting_types import Level, SettingKey
        from services.boxtrack_persistence.setting_values import NOBODY, read_settings
        key = "household.currency"
        with self._every_level():
            mine, theirs = self._settings_household(), self._settings_household()
            theirs.put(key, "household", "JPY", 1, receipt="key")
            theirs.put(key, "user", "EUR", 1, receipt="user key")
            self.assertEqual(mine.seen(key)[:2], ("CAD", "default"))
            self.assertEqual(theirs.seen(key, theirs.as_owner)[:2], ("JPY", "household"))  # not the member's own
            mine.put(key, "household", "USD", 1, receipt="key")  # version and receipt key belong to one household
            mine.put(key, "user", "GBP", 1, receipt="user key")
            mine.put(key, "user", "CHF", 1, receipt="user key", by=mine.as_owner)  # and here to one account
            mine.put(key, "global", "SEK", 1)
            self.assertEqual([mine.seen(key, by)[0] for by in (mine.as_member, mine.as_owner, mine.as_admin)], ["GBP", "CHF", "USD"])
            self.assertEqual([theirs.seen(key, by)[0] for by in (theirs.as_member, theirs.as_owner)], ["EUR", "JPY"])
            for call in (lambda: mine.registry.list(**{**mine.as_owner, "group_id": theirs.group}),
                         lambda: mine.put(key, "household", "EUR", 2, by={**mine.as_owner, "group_id": theirs.group}),
                         lambda: mine.put(key, "user", "EUR", 2, by={**mine.as_member, "group_id": theirs.group})):
                with self.assertRaises(InventoryNotFound):
                    call()
            # The same account in another household has other values there.
            with inventory_session(self.engine, authorized_group_id=theirs.group) as session:
                _, stored = read_settings(session, [SettingKey(key)], account_id=mine.member)
                self.assertEqual({level: row.value for level, row in stored[SettingKey(key)].items()}, {Level.GLOBAL: "SEK", Level.HOUSEHOLD: "JPY"})
            with inventory_session(self.engine, authorized_group_id=mine.group) as session:  # without an account, no account's values
                self.assertNotIn(Level.USER, read_settings(session, [SettingKey(key)])[1][SettingKey(key)])
        if not self.postgres:
            return
        # Row-level security alone, with statements that name no scope or a wrong one.
        table = SettingValue.__table__
        def rows(group=None, **config):
            with Session(self.engine) as session, session.begin():
                if group is not None:
                    config["group_id"] = str(group)
                for name, value in config.items():
                    session.execute(text("SELECT set_config(:name, :value, true)"), {"name": "boxtrack." + name, "value": value})
                return {(row.level, row.scope_id) for row in session.execute(select(table).where(table.c.group_id.in_([mine.group, theirs.group, NOBODY])))}
        shared, own = ("global", NOBODY), ("household", mine.group)
        self.assertEqual(rows(), {shared})
        self.assertEqual(rows(mine.group), {shared, own})
        self.assertEqual(rows(settings_account_id=str(mine.member)), {shared})  # an account without a household
        self.assertEqual(rows(mine.group, settings_account_id=str(mine.member)), {shared, own, ("user", mine.member)})
        self.assertEqual(rows(mine.group, settings_account_id=str(theirs.member)), {shared, own})
        self.assertEqual(rows(mine.group, settings_transfer="on"), {shared, own, ("user", mine.member), ("user", mine.owner)})
        self.assertEqual(rows(mine.group, settings_transfer="off"), {shared, own})
        def write(statement, **config):
            with Session(self.engine) as session, session.begin():
                for name, value in {"group_id": str(mine.group), **config}.items():
                    session.execute(text("SELECT set_config(:name, :value, true)"), {"name": "boxtrack." + name, "value": value})
                return session.execute(statement).rowcount
        change = table.update().values(value="DKK")
        account = {"settings_account_id": str(mine.member)}
        for scope, allowed in ((shared, {"settings_admin": "on"}), (own, {}), (("user", mine.member), account),
                               (("user", mine.owner), {"settings_account_id": str(mine.owner)})):
            statement = change.where(table.c.level == scope[0], table.c.scope_id == scope[1])
            for config in ({}, account, {"settings_transfer": "on"}, {"settings_admin": "yes"}, {"settings_admin": "on"}):
                self.assertEqual(write(statement, **config), int(allowed.items() <= config.items()), (scope, config))
        for scope in (("household", theirs.group), ("user", theirs.member)):
            self.assertEqual(write(change.where(table.c.level == scope[0], table.c.scope_id == scope[1]), settings_admin="on",
                                   settings_transfer="on", settings_account_id=str(theirs.member)), 0)
        for level, group, scope, config in (("global", NOBODY, NOBODY, {}), ("household", theirs.group, theirs.group, {"settings_admin": "on"}),
                                            ("user", mine.group, mine.admin, account), ("user", theirs.group, mine.member, account)):
            with self.subTest(level=level, group=group), self.assertRaisesRegex(DBAPIError, "row-level security"):
                write(table.insert().values(group_id=group, scope_id=scope, level=level, type_key="lookup.online", value=False), **config)

    def test_setting_value_checks(self):
        from sqlalchemy import JSON, null
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import SettingValue
        from services.boxtrack_persistence.setting_values import NOBODY
        self.addCleanup(self._forget_global_settings)
        group, account = uuid7(), uuid7()
        def insert(level="household", scope=group, household=group, **values):
            with inventory_session(self.engine, authorized_group_id=group) as session:
                if self.postgres:  # so that the checks refuse, and not the policies
                    for name, value in (("settings_admin", "on"), ("settings_account_id", str(scope)), ("group_id", str(household))):
                        session.execute(text("SELECT set_config(:name, :value, true)"), {"name": "boxtrack." + name, "value": value})
                session.execute(SettingValue.__table__.insert().values(**{
                    "group_id": household, "scope_id": scope, "level": level, "type_key": "lookup.online", "value": False, **values}))
        for values in (dict(level="global", household=NOBODY), dict(level="global", scope=NOBODY), dict(scope=account),
                       dict(level="household", household=NOBODY, scope=NOBODY), dict(level="user", scope=NOBODY),
                       dict(level="user", household=NOBODY, scope=account), dict(version=0), dict(locked=True, value=None)):
            with self.subTest(values=values):
                self.assert_constraint_violation(lambda: insert(**values), kind="check")
        # JSON has a null of its own, which SQL does not take for NULL. Neither with a lock nor without one.
        levels = (dict(), dict(level="user", scope=account), dict(level="global", household=NOBODY, scope=NOBODY))
        for where in levels:
            for locked in (True, False):
                with self.subTest(where=where, locked=locked):
                    self.assert_constraint_violation(lambda: insert(**where, locked=locked, value=JSON.NULL), kind="check")
        for values in (dict(type_key="lookup.offline"), dict(type_key="Lookup.Online")):  # not declared
            with self.subTest(values=values):
                self.assert_constraint_violation(lambda: insert(**values), kind="foreign_key")
        for level in ("device", "HOUSEHOLD"):  # PostgreSQL has no policy for these, so that refuses first
            with self.subTest(level=level), self.assertRaisesRegex(DBAPIError, "row-level security|ck_setting_value_scope"):
                insert(level=level)
        for values in levels:
            insert(**values)
            self.assert_constraint_violation(lambda: insert(**values), kind="unique")
        def update(**values):
            with inventory_session(self.engine, authorized_group_id=group) as session:
                session.execute(SettingValue.__table__.update().where(SettingValue.scope_id == group).values(**values))
        self.assert_constraint_violation(lambda: update(value=JSON.NULL), kind="check")
        self.assert_constraint_violation(lambda: update(value=null(), locked=True), kind="check")
        update(value=null())  # a reset

    def test_settings_migration_moves_every_value(self):
        from services.boxtrack_persistence.models import HouseholdSettings, SettingTypeRow, SettingValue
        from services.boxtrack_persistence.setting_types import SETTING_TYPES
        from services.boxtrack_persistence.setting_values import sync_setting_types
        columns = {column["name"] for column in inspect(self.engine).get_columns("household_settings", schema="boxtrack_inventory")}
        self.assertEqual(columns, {"group_id", "version"})
        for group, (currency, online, version) in {**SETTINGS_AT_0041, SETTINGS_AT_0040: ("USD", True, 2)}.items():
            with self.subTest(currency=currency):
                f = self._settings_household(self._currency_household(group))
                self.assertEqual(f.settings.get(**f.as_member), {"defaultCurrency": currency, "onlineLookup": online, "canManage": False, "version": version})
                self.assertEqual(self._setting_rows(group), {("household", group, "household.currency"): (currency, False, version),
                                                             ("household", group, "lookup.online"): (online, False, version)})
                with inventory_session(self.engine, authorized_group_id=group) as session:  # nobody is known to have done it
                    self.assertEqual(set(session.execute(select(SettingValue.updated_by, SettingValue.updated_at_ms).where(
                        SettingValue.group_id == group))), {(None, None)})
                    self.assertEqual(session.scalars(select(HouseholdSettings.version).where(HouseholdSettings.group_id == group)).all(), [version])
        # The older contract goes on from the version it had, up to the last one.
        self.assertEqual(f.settings.get(**f.as_owner)["version"], 2)
        last = self._currency_household(identifier(992))
        self.assertEqual(last.change("EUR", 2_147_483_646), {"defaultCurrency": "EUR", "onlineLookup": False, "canManage": True, "version": 2_147_483_647})
        with self.assertRaises(OverflowError):
            last.change("USD", 2_147_483_647)
        # Households without a row did not get one, and still read as the defaults.
        for group in (A, B, *self.LEGACY_UPC):
            f = self._settings_household(self._currency_household(group))
            self.assertEqual((self._setting_rows(group), self._currency_rows(group)[0]), ({}, None))
            self.assertEqual(f.settings.get(**f.as_member), {"defaultCurrency": "CAD", "onlineLookup": True, "canManage": False, "version": 1})

        # The type table says what the code says, and each upgrade corrects it.
        def declared():
            with Session(self.engine) as session:
                return {row.key: (row.value_type, row.constraints, row.default_value, row.allowed_levels, row.lockable, row.tab, row.group_name,
                                  row.position, row.label_key, row.description_key) for row in session.scalars(select(SettingTypeRow))}
        expected = {str(key): (s.value_type, dict(s.constraints), s.default, [str(level) for level in s.levels], s.lockable, s.tab, s.group,
                               s.order, s.label_key, s.description_key) for key, s in SETTING_TYPES.items()}
        self.assertEqual(declared(), expected)
        with self._every_level(tab="elsewhere"):
            sync_setting_types(self.engine)
        self.assertNotEqual(declared(), expected)
        upgrade(self.engine)  # no migration to run
        self.assertEqual(declared(), expected)

    def test_settings_of_a_household_and_its_accounts_are_exported_and_restored(self):
        import tempfile
        from services.boxtrack_persistence.household_settings import HouseholdSettingsConflict, restore_household_settings
        from services.boxtrack_persistence.inventory_export import InventoryExportError, capture, verify_archive, write_archive
        with self._every_level(), tempfile.TemporaryDirectory() as directory:
            f, other = self._settings_household(), self._settings_household()
            f.put("household.currency", "global", "SEK", 1)
            f.put("household.currency", "household", "USD", 1, locked=True)
            f.put("household.currency", "household", "USD", 2, locked=False)
            f.put("lookup.online", "household", False, 1, locked=True)
            f.put("household.currency", "user", "JPY", 1)
            f.put("household.currency", "user", "EUR", 1, by=f.as_owner)
            f.put("household.currency", "user", None, 2, by=f.as_owner)  # a reset keeps its version
            other.put("household.currency", "user", "GBP", 1)
            snapshot = capture(self.engine, f.group)
            rows = snapshot["tables"]["setting_values"]
            self.assertEqual({(row["level"], row["scope_id"], row["type_key"], row["value"], row["locked"], row["version"]) for row in rows},
                             {("household", f.group, "household.currency", "USD", False, 3), ("household", f.group, "lookup.online", False, True, 2),
                              ("user", f.member, "household.currency", "JPY", False, 2), ("user", f.owner, "household.currency", None, False, 3)})
            path = write_archive(snapshot, f"{directory}/all")
            self.assertIn("declared in the code", verify_archive(path)["excludedTables"]["setting_types"])
            def restore(path, group=f.group):
                with inventory_session(self.engine, authorized_group_id=group) as session:
                    return restore_household_settings(session, path)
            def forget():
                from services.boxtrack_persistence.models import SettingValue
                for account in (f.member, f.owner):
                    with inventory_session(self.engine, authorized_group_id=f.group) as session:
                        if self.postgres:
                            session.execute(text("SELECT set_config('boxtrack.settings_account_id', :account, true)"), {"account": str(account)})
                        session.execute(SettingValue.__table__.delete().where(SettingValue.group_id == f.group, SettingValue.scope_id == account))
                self._forget_settings(f.group)
            forget()
            self.assertEqual(f.seen("household.currency")[:2], ("SEK", "global"))
            self.assertTrue(restore(path))
            self.assertEqual(capture(self.engine, f.group)["tables"]["setting_values"], rows)
            self.assertTrue(restore(path))  # again changes nothing
            self.assertEqual((f.seen("household.currency")[:2], f.seen("lookup.online")[:3]), (("JPY", "user"), (False, "household", True)))
            with self.assertRaisesRegex(InventoryExportError, "another household"):
                restore(path, other.group)
            # The same values, but the document has moved on or back since.
            document, = snapshot["tables"]["household_settings"]
            moved = {**snapshot, "tables": {**snapshot["tables"], "household_settings": [{**document, "version": document["version"] + 1}]}}
            with self.assertRaises(HouseholdSettingsConflict):
                restore(write_archive(moved, f"{directory}/moved"))
            # What an account has in another household is no reason to refuse, and stays as it is.
            forget()
            from services.boxtrack_application.settings import SettingsService
            from services.boxtrack_persistence.setting_types import Level, SettingKey
            SettingsService(self.engine, check_access=lambda *_: True, check_permission=lambda *_: False).update(
                SettingKey.HOUSEHOLD_CURRENCY, Level.USER, {"value": "NOK"}, account_id=f.member, group_id=other.group,
                expected_version=1, idempotency_key="elsewhere")
            self.assertTrue(restore(path))
            self.assertEqual(capture(self.engine, f.group)["tables"]["setting_values"], rows)
            self.assertEqual(self._setting_rows(other.group)["user", f.member, "household.currency"], ("NOK", False, 2))
            f.put("household.currency", "user", "CHF", 2)  # a later choice of one account is kept, and then nothing is restored
            self._forget_settings(f.group)
            with self.assertRaises(HouseholdSettingsConflict):
                restore(path)
            self.assertEqual({scope for _, scope, _ in self._setting_rows(f.group)} - {UUID(int=0)}, {f.member, f.owner})

            # Only accounts have settings here: there is no document to restore.
            alone = write_archive(capture(self.engine, other.group), f"{directory}/alone")
            counts = verify_archive(alone)["tableCounts"]
            self.assertEqual((counts["household_settings"], counts["setting_values"], restore(alone, other.group)), (0, 2, True))
            self.assertEqual(self._currency_rows(other.group)[0], None)

    def test_an_archive_with_the_same_setting_twice_is_refused_as_a_whole(self):
        """The checksums are right, so only the import can see it. Nothing is restored, not even the first row."""
        import tempfile
        from services.boxtrack_persistence.household_settings import restore_household_settings
        from services.boxtrack_persistence.inventory_export import InventoryExportError, capture, verify_archive, write_archive
        with self._every_level(), tempfile.TemporaryDirectory() as directory:
            f = self._settings_household()
            f.put("lookup.online", "household", False, 1)
            f.put("lookup.online", "user", False, 1)
            f.put("household.currency", "user", "JPY", 1)
            snapshot = capture(self.engine, f.group)
            rows = snapshot["tables"]["setting_values"]
            self.assertEqual(len(rows), 3)
            self._forget_settings(f.group)
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                if self.postgres:
                    session.execute(text("SELECT set_config('boxtrack.settings_account_id', :account, true)"), {"account": str(f.member)})
                session.execute(text("DELETE FROM boxtrack_inventory.setting_values WHERE group_id = :group"),
                                {"group": f.group if self.postgres else f.group.hex})
            empty = self._setting_rows(f.group), self._currency_rows(f.group)
            self.assertEqual((empty[0], empty[1][0]), ({}, None))
            def attempt(name, rows):
                path = write_archive({**snapshot, "tables": {**snapshot["tables"], "setting_values": rows}}, f"{directory}/{name}")
                self.assertEqual(verify_archive(path)["tableCounts"]["setting_values"], len(rows))
                # Its own transaction, committed by whoever catches the error: the import itself must not have begun.
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    with patch.object(session, "execute", side_effect=AssertionError("the database was used")), \
                            patch.object(session, "scalar", side_effect=AssertionError("the database was used")):
                        with self.assertRaisesRegex(InventoryExportError, "Invalid household settings"):
                            restore_household_settings(session, path)
                self.assertEqual((self._setting_rows(f.group), self._currency_rows(f.group)), empty)
            for number, row in enumerate(rows):
                for kind, again in (("other", {**row, "value": "USD" if row["type_key"] == "household.currency" else True, "version": 3}),
                                    ("identical", dict(row)), ("reset", {**row, "value": None, "version": 7})):
                    with self.subTest(level=row["level"], key=row["type_key"], again=kind):
                        attempt(f"after-{number}-{kind}", [*rows, again])
                        attempt(f"before-{number}-{kind}", [again, *rows])
            # The same key at another level or for another account is no duplicate.
            account, = (row for row in rows if row["level"] == "user" and row["type_key"] == "lookup.online")
            path = write_archive({**snapshot, "tables": {**snapshot["tables"], "setting_values": [*rows, {**account, "scope_id": f.owner}]}}, f"{directory}/good")
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                self.assertTrue(restore_household_settings(session, path))
            self.assertEqual(len(self._setting_rows(f.group)), 4)

    def test_provisioning_a_currency_next_to_a_global_one(self):
        from services.boxtrack_persistence.household_settings import HouseholdSettingsConflict, initialize_default_currency
        def provision(f, code):
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                initialize_default_currency(session, code)
        f, changed = self._settings_household(), self._settings_household()
        f.put("household.currency", "global", "GBP", 1)
        provision(f, "USD")  # the instance's default is no choice of the household
        provision(f, "USD")
        self.assertEqual(f.settings.get(**f.as_owner), {"defaultCurrency": "USD", "onlineLookup": True, "canManage": True, "version": 1})
        changed.put("lookup.online", "household", False, 1)
        provision(changed, "GBP")
        with self.assertRaises(HouseholdSettingsConflict):  # as before 0042: this household already has settings
            provision(changed, "USD")
        self.assertEqual(self._currency_rows(changed.group)[0], (None, 2))
        # The export of a provisioned household fits the same household when it is provisioned again.
        import tempfile
        from services.boxtrack_persistence.household_settings import restore_household_settings
        from services.boxtrack_persistence.inventory_export import capture, write_archive
        with tempfile.TemporaryDirectory() as directory:
            path = write_archive(capture(self.engine, f.group), f"{directory}/out")
            for code, result in (("USD", True), ("EUR", None)):
                self._forget_settings(f.group)
                provision(f, code)
                with inventory_session(self.engine, authorized_group_id=f.group) as session:
                    if result:
                        self.assertTrue(restore_household_settings(session, path))
                    else:
                        with self.assertRaises(HouseholdSettingsConflict):
                            restore_household_settings(session, path)

    def test_settings_of_a_household_with_the_paused_costing_stay_closed(self):
        from services.boxtrack_persistence.database import QuantityContractRequired
        from services.boxtrack_persistence.models import CostHouseholdMode, QuantityContractGate
        f = self._settings_household()
        with migration_fixture_session(self.engine, f.group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=f.group, minimum_contract=1))
        for call in (lambda: f.registry.list(**f.as_owner), lambda: f.put("lookup.online", "household", False, 1),
                     lambda: f.put("lookup.online", "global", False, 1)):
            with self.assertRaises(QuantityContractRequired):
                call()

    # --- Barcode lookup (#237) ------------------------------------------------

    def _lookup_household(self, first=None, second=None, *, online=None, global_types=None, group=None, **options):
        """A household with the lookup, two fake providers and a calendar that the test can turn."""
        from datetime import date
        from test_barcode_lookup import Clock, FakeProvider  # no real provider, no network
        from services.boxtrack_application.barcode_lookup import BarcodeLookupService, NoGlobalTypes, OnlineLookup
        f = self._currency_household(group)
        f.today, f.clock = date(2027, 1, 1), Clock()
        f.first, f.second = FakeProvider("openfoodfacts", first), FakeProvider("upcitemdb", second)
        f.online = online or OnlineLookup((f.first, f.second), clock=f.clock)
        f.reads = InventoryReadService(self.engine, check_access=f.allow["check_access"], type_details=True)
        f.service = BarcodeLookupService(self.engine, reads=f.reads, settings=f.settings, online=f.online,
                                         global_types=global_types or NoGlobalTypes(), today=lambda: f.today, **options)
        f.creates = InventoryCreateService(self.engine, **f.allow)
        f.look_up = lambda code, **scope: f.service.look_up(code, **{**f.as_member, **scope})
        f.steps = lambda answer: [(attempt["provider"], attempt["outcome"]) for attempt in answer["attempts"]]
        f.asked = lambda: [code for provider in (f.first, f.second) for code, _ in provider.asked]
        return f

    @staticmethod
    def _new_code(length=13, start="4"):
        """A product code that no other test uses: the cache is the whole database's."""
        from random import choices
        from services.boxtrack_application.barcode_codes import is_product_code
        body = start + "".join(choices("0123456789", k=length - len(start) - 1))
        return next(code for code in (body + digit for digit in "0123456789") if is_product_code(code))

    def _cached(self, code):
        from services.boxtrack_persistence.models import BarcodeLookupCache
        with Session(self.engine) as session:
            row = session.get(BarcodeLookupCache, code)
            return row and (row.provider, row.name, row.brand, row.quantity, row.expires_on.isoformat())

    MISSED = [("household", "miss"), ("global", "miss"), ("cache", "miss")]
    ALL_MISSED = MISSED + [("openfoodfacts", "miss"), ("upcitemdb", "miss")]

    def test_barcode_lookup_stops_at_the_first_step_that_knows_the_code(self):
        from services.boxtrack_application.barcode_providers import Suggestion
        from services.boxtrack_persistence.inventory_export import capture
        empty = {"types": [], "typeCount": 0, "stock": [], "stockCount": 0}
        ketchup = {"name": "Ketchup", "brand": "Example", "quantity": "570 g"}
        nothing = {"source": "none", "cached": False, "household": empty, "global": [], "suggestion": None, "attribution": None}

        # 5. UPCitemdb, after Open Food Facts did not know it. 3. Then the cache, for either provider.
        f = self._lookup_household(None, Suggestion(**ketchup))
        code = self._new_code()
        self.assertEqual(f.look_up(code), {**nothing, "code": code, "source": "upcitemdb", "suggestion": ketchup, "attempts": [
            {"provider": step, "outcome": outcome} for step, outcome in self.ALL_MISSED[:4] + [("upcitemdb", "hit")]]})
        cached = f.look_up(code)
        self.assertEqual((cached["source"], cached["cached"], cached["suggestion"], f.steps(cached)),
                         ("upcitemdb", True, ketchup, self.MISSED[:2] + [("cache", "hit")]))
        # 4. Open Food Facts
        f.first.answer, code = Suggestion("Only a name"), self._new_code()
        answer = f.look_up(code)
        self.assertEqual((answer["source"], answer["suggestion"], f.steps(answer)),
                         ("openfoodfacts", {"name": "Only a name", "brand": None, "quantity": None}, self.MISSED + [("openfoodfacts", "hit")]))
        self.assertEqual(f.look_up(code)["suggestion"], answer["suggestion"])
        # Nobody
        f.first.answer = f.second.answer = None
        code = self._new_code()
        self.assertEqual(f.look_up(code), {**nothing, "code": code, "attempts": [
            {"provider": step, "outcome": outcome} for step, outcome in self.ALL_MISSED]})

        # 2. Global types, once #238 supplies them: no cache and no provider after them.
        found = {"globalTypeId": str(identifier(5)), "name": "Shared", "brand": None, "quantity": None}
        asked = []
        class GlobalTypes:
            def by_barcode(self, codes):
                asked.append(codes)
                return (found,)
        g = self._lookup_household(Suggestion("Never"), global_types=GlobalTypes())
        code = self._new_code(12)
        answer = g.look_up(code)
        self.assertEqual((answer["source"], answer["global"], answer["suggestion"], g.steps(answer)),
                         ("global", [found], None, [("household", "miss"), ("global", "hit")]))
        self.assertEqual((asked, g.asked()), ([(code, "0" + code)], []))

        # 1. The household, although a provider and a global type know the code too.
        item = g.creates.create_catalogue_item({"name": "Ours", "upc": code}, **g.as_owner)
        answer = g.look_up(code)
        self.assertEqual((answer["source"], answer["global"], g.steps(answer)), ("household", [], [("household", "hit")]))
        self.assertEqual([row["id"] for row in answer["household"]["types"]], [item["id"]])
        self.assertEqual((len(asked), g.asked()), (1, []))

        # Looking up never creates or changes anything in the household.
        before = capture(self.engine, f.group)["tables"]
        self.assertFalse(any(before.values()))
        for provider in (f.first, f.second):
            provider.answer = Suggestion("New")
            f.look_up(self._new_code())
        self.assertEqual(capture(self.engine, f.group)["tables"], before)

    def test_barcode_lookup_finds_both_forms_and_every_code_of_a_type(self):
        from services.boxtrack_application.barcode_providers import Suggestion
        f = self._lookup_household(Suggestion("Never"))
        upc, second = self._new_code(12, "0"), self._new_code(12, "7")
        def type_with(*codes):
            item = f.creates.create_catalogue_item({"name": "Type " + codes[0], "upc": codes[0]}, **f.as_owner)
            if codes[1:]:
                from services.boxtrack_application.detail_writes import DetailWriteService
                writes = DetailWriteService(self.engine, **f.allow)
                for version, code in enumerate(codes[1:], 1):
                    writes.change_barcodes(UUID(item["id"]), {"action": "add", "code": code}, **f.as_owner,
                                           expected_version=version, idempotency_key=code)
            return item["id"]
        ids = lambda code: [row["id"] for row in f.look_up(code)["household"]["types"]]
        as_upc = type_with(upc)
        self.assertEqual((ids(upc), ids("0" + upc)), ([as_upc], [as_upc]))
        as_ean = type_with("0" + upc)  # the same product again: both are returned, whichever is scanned
        self.assertEqual((ids(upc), ids("0" + upc)), ([as_upc, as_ean], [as_upc, as_ean]))
        secondary = type_with(self._new_code(), "0" + second)
        self.assertEqual((ids(second), ids("0" + second)), ([secondary], [secondary]))
        # One Type with both forms is one match.
        both = type_with(first := self._new_code(12, "8"), "0" + first)
        self.assertEqual(f.look_up(first)["household"]["typeCount"], 1)
        self.assertEqual(ids("0" + first), [both])
        # No other zeros are ignored, and a code that is no product code still matches as stored.
        plain = type_with("12")
        self.assertEqual((ids("12"), ids("012"), ids("0" + "0" + upc)), ([plain], [], []))
        # Stored codes and the existing exact reads are unchanged.
        self.assertEqual([[row["id"] for row in f.reads.catalogue_by_barcode(code, **f.as_member).items] for code in (upc, "0" + upc)],
                         [[as_upc], [as_ean]])
        self.assertEqual(f.reads.catalogue_by_barcode(second, **f.as_member).total_count, 0)
        self.assertEqual(f.look_up(upc)["code"], "0" + upc)

        # The cache has one row for both forms.
        g = self._lookup_household(Suggestion("Once"))
        code = self._new_code(12)
        self.assertEqual((g.look_up(code)["cached"], g.look_up("0" + code)["cached"], g.look_up(code)["cached"]), (False, True, True))
        self.assertEqual(g.asked(), ["0" + code])
        self.assertIsNone(self._cached(code))
        self.assertEqual(self._cached("0" + code)[1], "Once")

    def test_barcode_lookup_returns_stock_and_stays_small(self):
        f = self._lookup_household()
        code, total = self._new_code(), 53
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            from uuid6 import uuid7
            items = [CatalogueItem(group_id=f.group, id=uuid7(), name=f"Type {n}", upc=code) for n in range(total)]
            session.add_all(items)
            session.flush()
            session.add_all([Placement(group_id=f.group, id=uuid7(), item_id=items[0].id, quantity=n) for n in (0, 2, 3)])
        household = f.look_up(code)["household"]
        self.assertEqual((household["typeCount"], len(household["types"])), (total, 50))
        self.assertEqual((household["stockCount"], sorted(row["placement"]["quantity"] for row in household["stock"])), (2, [2, 3]))
        # The same records as the existing exact reads.
        self.assertEqual(household["types"], list(f.reads.catalogue_by_barcode(code, **f.as_member).items))
        self.assertEqual(household["stock"], list(f.reads.stock_by_barcode(code, **f.as_member).items))

    def test_barcode_lookup_never_crosses_households(self):
        """The queries themselves: MariaDB has no row-level security to catch a missing scope."""
        from services.boxtrack_application.barcode_providers import Suggestion
        mine = self._lookup_household()
        theirs = self._lookup_household()
        code = self._new_code(12)
        secret = theirs.creates.create_catalogue_item({"name": "Their secret", "upc": "0" + code}, **theirs.as_owner)
        with inventory_session(self.engine, authorized_group_id=theirs.group) as session:
            from uuid6 import uuid7
            session.add(Placement(group_id=theirs.group, id=uuid7(), item_id=UUID(secret["id"]), quantity=4))
        for scanned in (code, "0" + code):
            answer = mine.look_up(scanned)
            self.assertEqual(answer["household"], {"types": [], "typeCount": 0, "stock": [], "stockCount": 0})
            self.assertNotIn("secret", str(answer))
        # The same Type ID in both households: the stock of one must not appear in the other.
        with inventory_session(self.engine, authorized_group_id=mine.group) as session:
            session.add(CatalogueItem(group_id=mine.group, id=UUID(secret["id"]), name="Mine", upc=code))
        household = mine.look_up(code)["household"]
        self.assertEqual(([row["name"] for row in household["types"]], household["stockCount"]), (["Mine"], 0))
        self.assertEqual(theirs.look_up(code)["household"]["stockCount"], 1)
        # Without access there is no answer, and no provider hears of the code.
        mine.first.answer, unknown = Suggestion("Never"), self._new_code()
        mine.first.asked.clear()
        for scope in ({"group_id": theirs.group}, {"account_id": theirs.owner}):
            with self.assertRaises(InventoryNotFound):
                mine.look_up(unknown, **scope)
        self.assertEqual((mine.first.asked, self._cached(unknown)), ([], None))

    def test_cached_barcode_answers_expire(self):
        from datetime import date, timedelta
        from services.boxtrack_application.barcode_providers import Suggestion
        f = self._lookup_household(Suggestion("Old name", "Example", "1 l"))
        known, unknown = self._new_code(), self._new_code()
        f.look_up(known)
        f.first.answer = None
        f.look_up(unknown)
        self.assertEqual(self._cached(known), ("openfoodfacts", "Old name", "Example", "1 l", "2027-06-30"))  # 180 days
        self.assertEqual(self._cached(unknown), (None, None, None, None, "2027-01-08"))  # 7 days
        f.first.asked.clear()
        f.first.answer = Suggestion("New name")

        f.today = date(2027, 1, 7)
        answer = f.look_up(unknown)
        self.assertEqual((answer["source"], answer["cached"], answer["suggestion"], f.steps(answer)), ("none", True, None, self.MISSED))
        self.assertEqual(f.first.asked, [])
        f.today += timedelta(days=1)  # now it is asked again
        answer = f.look_up(unknown)
        self.assertEqual((answer["cached"], answer["suggestion"]["name"]), (False, "New name"))
        self.assertEqual(self._cached(unknown)[1], "New name")

        f.today = date(2027, 6, 29)
        self.assertEqual((f.look_up(known)["suggestion"]["name"], len(f.first.asked)), ("Old name", 1))
        f.today += timedelta(days=1)
        self.assertEqual((f.look_up(known)["suggestion"]["name"], len(f.first.asked)), ("New name", 2))
        self.assertEqual(self._cached(known), ("openfoodfacts", "New name", None, None, "2027-12-27"))
        # Storing answers drops expired ones, a few at a time, so the table does not only grow.
        f.first.answer, f.today = None, date(2028, 1, 1)
        for _ in range(100):  # other tests leave some behind too
            f.clock.now += 60
            f.look_up(self._new_code())
            if self._cached(known) is None and self._cached(unknown) is None:
                break
        else:
            self.fail("Expired answers are still there")

    def test_only_an_answer_from_every_provider_is_cached_as_not_found(self):
        from services.boxtrack_application.barcode_providers import ProviderError, ProviderTimeout, Suggestion
        for failure, outcome in ((ProviderTimeout(), "timeout"), (ProviderError("limit"), "error"), (ProviderError("network"), "error")):
            f = self._lookup_household(failure)
            code = self._new_code()
            with self.assertLogs("boxtrack.barcode_lookup", "WARNING"):
                answer = f.look_up(code)
            self.assertEqual((answer["source"], answer["suggestion"], f.steps(answer)[3:]), ("none", None, [("openfoodfacts", outcome), ("upcitemdb", "miss")]))
            self.assertIsNone(self._cached(code))
            for _ in range(2):
                f.look_up(code)
            self.assertEqual(f.steps(f.look_up(code))[3:], [("openfoodfacts", "circuit_open"), ("upcitemdb", "miss")])
            self.assertIsNone(self._cached(code))
            # The other provider's answer is worth keeping all the same.
            f.second.answer = Suggestion("Found")
            self.assertEqual(f.look_up(code)["source"], "upcitemdb")
            self.assertEqual(self._cached(code)[0], "upcitemdb")
            f.clock.now += 300  # the first one works again
            f.first.answer, code = Suggestion("Back"), self._new_code()
            self.assertEqual(f.look_up(code)["source"], "openfoodfacts")

    def test_an_unusable_answer_never_hides_a_product_from_later_lookups(self):
        """The real clients, a fake server for each, the service and the cache (review of #270):
        a proxy's or an overloaded provider's answer must not become seven days of "not found"."""
        from datetime import timedelta
        from test_barcode_lookup import A_PRODUCT, AGENT, DECLINED, NO_NAME, NOT_FOUND, UNUSABLE, Clock, FakeServer, reply
        from services.boxtrack_application.barcode_lookup import OnlineLookup
        from services.boxtrack_application.barcode_providers import JsonClient, OpenFoodFacts, UpcItemDb
        environment = patch.dict("os.environ", {"no_proxy": "127.0.0.1", "NO_PROXY": "127.0.0.1"})
        environment.start()
        self.addCleanup(environment.stop)
        now, providers, names = {}, [], ("openfoodfacts", "upcitemdb")
        for provider in (OpenFoodFacts, UpcItemDb):
            server = FakeServer(lambda connection, _, name=provider.name: reply(*now[name])(connection, _))
            self.addCleanup(server.close)
            providers.append(provider(JsonClient(AGENT), base=server.base))
        f = self._lookup_household(online=OnlineLookup(providers, per_household=1000, clock=(clock := Clock())))
        def look_up(code, **answers):
            clock.now += 1000  # the providers' own limits are not what this is about
            now.update(answers)
            answer = f.look_up(code)
            return answer["source"], answer["cached"], [outcome for _, outcome in f.steps(answer)[3:]]
        logger = self.assertLogs("boxtrack.barcode_lookup", "WARNING")
        logger.__enter__()
        self.addCleanup(logger.__exit__, None, None, None)
        for name, other in (names, names[::-1]):
            outcomes = lambda one, two: [one, two] if name == names[0] else [two, one]
            for status, body in [answer[1:] for answer in UNUSABLE[name]] + list(DECLINED[name]) + [(404, b"<html>Not here</html>"), (503, {}), (429, {})]:
                with self.subTest(provider=name, status=status, body=body):
                    code = self._new_code()
                    self.assertEqual(look_up(code, **{name: (status, body), other: NOT_FOUND[other]}), ("none", False, outcomes("error", "miss")))
                    self.assertIsNone(self._cached(code))
                    # The provider is itself again, and the same code is found at once.
                    self.assertEqual(look_up(code, **{name: A_PRODUCT[name]})[:2], (name, False))
                    self.assertEqual(self._cached(code)[:2], (name, "Recovered"))
        # Both searched, or knew only a product without a name: this is stored, and for seven days nobody is asked.
        for answers in (NOT_FOUND, NO_NAME, {**NOT_FOUND, names[0]: NO_NAME[names[0]]}):
            code = self._new_code()
            self.assertEqual(look_up(code, **answers), ("none", False, ["miss", "miss"]))
            self.assertIsNone(self._cached(code)[0])
            self.assertEqual(look_up(code, **A_PRODUCT), ("none", True, []))
            f.today += timedelta(days=7)
            self.assertEqual(look_up(code), (names[0], False, ["hit"]))

    def test_the_barcode_cache_and_the_providers_learn_nothing_about_a_household(self):
        from services.boxtrack_application.barcode_providers import Suggestion
        f, other = self._lookup_household(Suggestion("Shared")), self._lookup_household(Suggestion("Not asked"))
        code = self._new_code()
        statements = []
        def record(_connection, _cursor, statement, parameters, _context, _many):
            if "barcode_lookup_cache" in statement:
                statements.append((statement, str(parameters)))
        event.listen(self.engine, "before_cursor_execute", record)
        try:
            f.look_up(code)
            answer = other.look_up(code)  # the owner decided that every household can use it
        finally:
            event.remove(self.engine, "before_cursor_execute", record)
        self.assertEqual((answer["source"], answer["cached"], answer["suggestion"]["name"]), ("openfoodfacts", True, "Shared"))
        self.assertEqual(other.asked(), [])
        (asked, seconds), = f.first.asked
        self.assertEqual((asked, type(seconds)), (code, float))
        # Nothing in the statements, the stored row or the answer names a household, an account or a moment.
        self.assertGreaterEqual(len(statements), 4)  # read, store, look for expired ones; read
        for value in (f.group, f.member, f.owner):
            for text_of in (statements, self._cached(code), answer):
                self.assertNotIn(str(value), str(text_of))
                self.assertNotIn(value.hex, str(text_of))
        self.assertNotRegex(str(answer), "2027|expire")
        with self.engine.connect() as connection:
            row = connection.execute(text("SELECT * FROM boxtrack_inventory.barcode_lookup_cache WHERE code = :code"), {"code": code}).mappings().one()
        self.assertEqual({key: str(value) for key, value in row.items()}, {"code": code, "provider": "openfoodfacts", "name": "Shared", "brand": "None",
                                                                         "quantity": "None", "expires_on": "2027-06-30"})

    def test_no_transaction_is_open_while_a_provider_is_asked(self):
        in_use = []
        f = self._lookup_household(lambda: in_use.append(self.engine.pool.checkedout()), lambda: in_use.append(self.engine.pool.checkedout()))
        f.look_up(self._new_code())
        self.assertEqual(in_use, [0, 0])

    def test_online_lookup_is_the_owners_choice(self):
        from services.boxtrack_application.barcode_providers import Suggestion
        from services.boxtrack_persistence.models import HouseholdSettings
        from uuid6 import uuid7
        f, other = self._lookup_household(Suggestion("Online")), self._lookup_household(Suggestion("Online"))
        def switch(value, version, key=None, **scope):
            return f.settings.update({"onlineLookup": value}, **{**f.as_owner, **scope}, expected_version=version, idempotency_key=key or uuid7().hex)
        default = {"defaultCurrency": "CAD", "onlineLookup": True, "canManage": True, "version": 1}
        self.assertEqual(f.settings.get(**f.as_owner), default)  # no row reads as true
        known = self._new_code()
        f.look_up(known)
        self.assertEqual(self._currency_rows(f.group), (None, 0, 0))

        with self.assertRaises(InventoryWriteForbidden):
            switch(False, 1, **f.as_member)
        with self.assertRaises(InventoryPreconditionRequired):
            switch(False, None)
        with self.assertRaises(InventoryVersionMismatch):
            switch(False, 2)
        for body in ({"onlineLookup": None}, {"onlineLookup": 0}, {"onlineLookup": "false"}, {}, {"onlineLookup": False, "region": "CA"},
                     {"onlineLookup": False, "defaultCurrency": "cad"}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                f.settings.update(body, **f.as_owner, expected_version=1, idempotency_key="k")
        self.assertEqual(self._currency_rows(f.group), (None, 0, 0))

        off = {**default, "onlineLookup": False, "version": 2}
        self.assertEqual(switch(False, 1, "off"), off)
        self.assertEqual(f.settings.get(**f.as_member), {**off, "canManage": False})
        f.first.asked.clear()
        disabled = [("openfoodfacts", "disabled"), ("upcitemdb", "disabled")]
        for code in (self._new_code(), "123"):
            answer = f.look_up(code)
            self.assertEqual((answer["source"], answer["suggestion"], f.steps(answer)), ("none", None, self.MISSED + disabled))
        # Steps 1 to 3 still run.
        self.assertEqual((f.look_up(known)["source"], f.look_up(known)["cached"]), ("openfoodfacts", True))
        f.creates.create_catalogue_item({"name": "Ours", "upc": known}, **f.as_owner)
        self.assertEqual(f.look_up(known)["source"], "household")
        # "Not found" of another household is known too, and the setting is still what the client is told.
        other.first.answer, code = None, self._new_code()
        other.look_up(code)
        answer = f.look_up(code)
        self.assertEqual((answer["source"], answer["cached"], f.steps(answer)), ("none", True, self.MISSED + disabled))
        self.assertEqual(f.asked(), [])
        self.assertTrue(other.settings.get(**other.as_member)["onlineLookup"])  # another household's choice is its own

        # Both at once is one change. Each leaves the other setting alone.
        self.assertEqual(f.change("USD", 2), {"defaultCurrency": "USD", "onlineLookup": False, "canManage": True, "version": 3})
        self.assertEqual(f.settings.update({"defaultCurrency": "EUR", "onlineLookup": True}, **f.as_owner, expected_version=3, idempotency_key="both"),
                         {"defaultCurrency": "EUR", "onlineLookup": True, "canManage": True, "version": 4})
        self.assertEqual(switch(False, 1, "off"), off)  # a retry returns the original answer
        with self.assertRaises(CreationConflict):
            switch(True, 1, "off")
        self.assertEqual(f.look_up(self._new_code())["source"], "openfoodfacts")
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            events = session.scalars(select(InventoryActivity).where(InventoryActivity.group_id == f.group, InventoryActivity.subject_type == "household")
                                     .order_by(InventoryActivity.id)).all()
            self.assertEqual([event.details for event in events], [
                {"fields": ["onlineLookup"], "previousOnlineLookup": True, "onlineLookup": False, "version": 2},
                {"fields": ["defaultCurrency"], "previousCurrency": "CAD", "defaultCurrency": "USD", "version": 3},
                {"fields": ["defaultCurrency", "onlineLookup"], "previousCurrency": "USD", "defaultCurrency": "EUR",
                 "previousOnlineLookup": False, "onlineLookup": True, "version": 4}])
        self.assertIs(f.settings.online_lookup(**f.as_member), True)

    def test_settings_say_whether_the_caller_may_change_them(self):
        """`canManage` (owner, 2026-12-29) is about the caller, not the household, and grants nothing."""
        from services.boxtrack_application.household_settings import HouseholdSettingsService
        from services.boxtrack_persistence.inventory_export import capture
        f = self._currency_household()
        can_manage = lambda **scope: f.settings.get(**scope)["canManage"]
        self.assertIs(can_manage(**f.as_owner), True)
        self.assertIs(can_manage(**f.as_member), False)
        # A member who has read it can change nothing, whatever the request claims.
        for body in ({"onlineLookup": False}, {"canManage": True}, {"onlineLookup": False, "canManage": True}):
            with self.assertRaises(InventoryWriteForbidden):
                f.settings.update(body, **f.as_member, expected_version=1, idempotency_key="member")
            if "canManage" in body:
                with self.assertRaises(ValueError):  # it is no setting, for the owner either
                    f.settings.update(body, **f.as_owner, expected_version=1, idempotency_key="owner")
        self.assertEqual(self._currency_rows(f.group), (None, 0, 0))

        # Not stored anywhere: a permission can be taken away later.
        self.assertIs(f.change("USD", 1, "key")["canManage"], True)
        self.assertIs(f.change("USD", 1, "key")["canManage"], True)  # a retry is authorized again
        tables = capture(self.engine, f.group)["tables"]
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            receipt = session.scalars(select(CreationReceipt.response).where(CreationReceipt.group_id == f.group)).one()
        self.assertEqual(receipt, {"defaultCurrency": "USD", "onlineLookup": True, "version": 2})
        self.assertNotIn("canmanage", str(tables).lower().replace("_", ""))

        # Only an explicit True counts, for exactly this permission, account and household, at every read.
        asked, answers = [], [False, None, 1, "yes", True]
        def check(*question):
            asked.append(question)
            return answers.pop(0)
        settings = HouseholdSettingsService(self.engine, check_access=f.allow["check_access"], check_permission=check)
        self.assertEqual([settings.get(**f.as_owner)["canManage"] for _ in range(5)], [False] * 4 + [True])
        self.assertEqual(set(asked), {(f.owner, f.group, "boxtrack.household.manage")})
        # Without access there is no answer at all, and the permission is not even looked up.
        with self.assertRaises(InventoryNotFound):
            settings.get(**{**f.as_owner, "group_id": self._currency_household().group})
        self.assertEqual(len(asked), 5)
        # The barcode lookup reads the setting without it.
        self.assertIs(settings.online_lookup(**f.as_member), True)
        self.assertEqual(len(asked), 5)

    def test_settings_from_before_online_lookup_read_as_on(self):
        f = self._lookup_household(group=SETTINGS_AT_0040)
        saved = {"defaultCurrency": "USD", "onlineLookup": True, "canManage": True, "version": 2}
        self.assertEqual(f.settings.get(**f.as_owner), saved)
        # An exact retry of a change that was answered before 0041.
        f.settings = type(f.settings)(self.engine, check_access=lambda *_: True, check_permission=lambda *_: True)
        self.assertEqual(f.settings.update({"defaultCurrency": "USD"}, account_id=identifier(996), group_id=f.group, expected_version=1,
                                           idempotency_key="before-0041"), saved)

    def test_online_lookup_setting_is_exported_and_restored(self):
        import tempfile
        from services.boxtrack_persistence.household_settings import HouseholdSettingsConflict, restore_household_settings
        from services.boxtrack_persistence.inventory_export import InventoryExportError, capture, verify_archive, write_archive
        from services.boxtrack_persistence.models import HouseholdSettings
        from services.boxtrack_application.barcode_providers import Suggestion
        f = self._lookup_household(Suggestion("Cached for everyone"))
        f.look_up(self._new_code())
        f.settings.update({"onlineLookup": False}, **f.as_owner, expected_version=1, idempotency_key="off")
        snapshot = capture(self.engine, f.group)
        self.assertNotIn("barcode_lookup_cache", snapshot["tables"])
        self.assertNotIn("Cached for everyone", str(snapshot))
        def restore(name, revision="0041_barcode_lookup", drop=(), **values):
            """An archive made before 0042, when the settings were columns."""
            row = {**snapshot["tables"]["household_settings"][0], "default_currency": "CAD", "online_lookup": False, **values}
            row = {key: value for key, value in row.items() if key not in drop}
            tables = {name: rows for name, rows in snapshot["tables"].items() if name != "setting_values"}
            path = write_archive({**snapshot, "schemaRevision": revision, "tables": {**tables, "household_settings": [row]}}, f"{directory}/{name}")
            self.assertIn("instance-wide", verify_archive(path)["excludedTables"]["barcode_lookup_cache"])
            with inventory_session(self.engine, authorized_group_id=f.group) as session:
                return restore_household_settings(session, path)
        def forget():
            self._forget_settings(f.group)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(HouseholdSettingsConflict):  # the same version with another choice is another choice
                restore("other", online_lookup=True)
            forget()
            self.assertTrue(restore("same"))
            self.assertEqual(f.settings.get(**f.as_owner), {"defaultCurrency": "CAD", "onlineLookup": False, "canManage": True, "version": 2})
            forget()
            for number, value in enumerate((None, 0, "false")):
                with self.assertRaises(InventoryExportError):
                    restore(f"bad{number}", online_lookup=value)
            # An export made at 0040 has no such column.
            self.assertTrue(restore("older", "0040_household_settings", drop=("online_lookup",), default_currency="USD"))
            self.assertEqual(f.settings.get(**f.as_owner), {"defaultCurrency": "USD", "onlineLookup": True, "canManage": True, "version": 2})

    def test_online_lookups_of_a_household_are_limited(self):
        from services.boxtrack_application.barcode_lookup import LOOKUPS_PER_MINUTE
        from services.boxtrack_application.barcode_providers import Suggestion
        f = self._lookup_household(Suggestion("Online"))
        known, stored = self._new_code(), self._new_code()
        f.look_up(known)
        f.creates.create_catalogue_item({"name": "Ours", "upc": stored}, **f.as_owner)
        for _ in range(LOOKUPS_PER_MINUTE + 5):  # answers without a provider do not count
            self.assertTrue(f.look_up(known)["cached"])
            f.look_up(stored)
        for _ in range(LOOKUPS_PER_MINUTE - 1):
            self.assertEqual(f.look_up(self._new_code())["source"], "openfoodfacts")
        code = self._new_code()
        answer = f.look_up(code)
        self.assertEqual((answer["source"], f.steps(answer)), ("none", self.MISSED + [("openfoodfacts", "rate_limited"), ("upcitemdb", "rate_limited")]))
        self.assertEqual((len(f.first.asked), self._cached(code)), (LOOKUPS_PER_MINUTE, None))
        self.assertEqual((f.look_up(known)["cached"], f.look_up(stored)["source"]), (True, "household"))
        other = self._lookup_household(online=f.online)  # the same server, another household
        self.assertEqual(other.look_up(code)["source"], "openfoodfacts")
        f.clock.now += 60
        self.assertEqual(f.look_up(self._new_code())["source"], "openfoodfacts")

    def test_all_households_share_what_a_provider_allows(self):
        """Providers count by address, which is the server's (owner, 2026-12-29)."""
        from test_barcode_lookup import Clock, FakeProvider
        from services.boxtrack_application.barcode_lookup import OnlineLookup
        first, second = FakeProvider("openfoodfacts", None, (3, 60)), FakeProvider("upcitemdb")
        online = OnlineLookup((first, second), clock=Clock())
        mine, theirs = (self._lookup_household(online=online) for _ in range(2))
        for f in (mine, theirs, mine):
            self.assertEqual(f.steps(f.look_up(self._new_code())), self.ALL_MISSED)
        code = self._new_code()
        with self.assertLogs("boxtrack.barcode_lookup", "WARNING") as logs:
            for f in (theirs, mine):
                answer = f.look_up(code)
                self.assertEqual((answer["source"], answer["cached"], f.steps(answer)[3:]), ("none", False, [("openfoodfacts", "rate_limited"), ("upcitemdb", "miss")]))
        self.assertEqual(len(logs.output), 1)
        self.assertNotIn(code, logs.output[0])
        self.assertEqual((len(first.asked), len(second.asked)), (3, 5))
        self.assertIsNone(self._cached(code))  # one of them was not asked, so nobody can say "not found"

    def test_a_household_cannot_use_up_what_all_of_them_share(self):
        """The limit per household is for fairness, and an operator can set it."""
        from test_barcode_lookup import Clock, FakeProvider
        from services.boxtrack_application.barcode_lookup import OnlineLookup, household_limit
        first, second = FakeProvider("openfoodfacts", None, (5, 60)), FakeProvider("upcitemdb")
        online = OnlineLookup((first, second), per_household=household_limit({"BOXTRACK_LOOKUP_HOUSEHOLD_LIMIT": "3"}), clock=Clock())
        greedy, other = (self._lookup_household(online=online) for _ in range(2))
        outcomes = lambda f: [outcome for _, outcome in f.steps(f.look_up(self._new_code()))[3:]]
        self.assertEqual([outcomes(greedy) for _ in range(5)], [["miss", "miss"]] * 3 + [["rate_limited"] * 2] * 2)
        with self.assertLogs("boxtrack.barcode_lookup", "WARNING"):  # what is left of 5, then the server's limit
            self.assertEqual([outcomes(other) for _ in range(3)], [["miss", "miss"]] * 2 + [["rate_limited", "miss"]])
        self.assertEqual((len(first.asked), len(second.asked)), (5, 6))

    def test_codes_that_are_no_product_code_are_never_sent(self):
        from services.boxtrack_application.barcode_providers import Suggestion
        f = self._lookup_household(Suggestion("Never"))
        valid = self._new_code()
        for code in ("7", "1" * 64, "12345678901", valid[:-1] + str((int(valid[-1]) + 1) % 10)):
            answer = f.look_up(code)
            self.assertEqual((answer["code"], answer["source"], f.steps(answer)),
                             (code, "none", self.MISSED + [("openfoodfacts", "unsupported"), ("upcitemdb", "unsupported")]))
        self.assertEqual(f.asked(), [])

    def test_barcode_lookup_works_without_its_cache(self):
        from services.boxtrack_application import barcode_lookup
        from services.boxtrack_application.barcode_providers import Suggestion
        f = self._lookup_household(Suggestion("Online"))
        broken = OperationalError("private statement", {}, Exception("private host"))
        with patch.object(barcode_lookup, "read_answer", side_effect=broken), patch.object(barcode_lookup, "store_answer", side_effect=broken), \
                self.assertLogs("boxtrack.barcode_lookup", "WARNING") as logs:
            for _ in range(2):
                answer = f.look_up(self._new_code())
                self.assertEqual((answer["source"], answer["cached"], f.steps(answer)),
                                 ("openfoodfacts", False, self.MISSED[:2] + [("cache", "error"), ("openfoodfacts", "hit")]))
        line, = logs.output
        self.assertIn("cache is not available (OperationalError)", line)
        self.assertNotIn("private", line)
        # A row of a provider that this version does not have is not used, and replaced.
        from datetime import date
        from services.boxtrack_persistence.barcode_cache import CachedAnswer, store_answer
        code = self._new_code()
        store_answer(self.engine, code, CachedAnswer("retired", "Old"), expires_on=date(2027, 5, 1), today=f.today)
        self.assertEqual((f.look_up(code)["source"], self._cached(code)[0]), ("openfoodfacts", "openfoodfacts"))

    def test_barcode_cache_writers_at_once(self):
        from datetime import date, timedelta
        from services.boxtrack_persistence.barcode_cache import CachedAnswer, read_answer, store_answer
        today, codes = date(2027, 1, 1), [self._new_code() for _ in range(6)]
        dropped = []
        def record(_connection, _cursor, statement, _parameters, _context, _many):
            if statement.startswith("DELETE") and "barcode_lookup_cache" in statement:
                dropped.append(statement)
        event.listen(self.engine, "before_cursor_execute", record)
        try:
            for round_number in range(25):
                barrier = Barrier(12, timeout=20)
                def store(number):
                    barrier.wait()
                    # Every fifth round stores answers that have expired already.
                    store_answer(self.engine, codes[number % 6], CachedAnswer("upcitemdb", f"Name {number}"), today=today,
                                 expires_on=today + timedelta(days=round_number % 5))
                with ThreadPoolExecutor(12) as pool:
                    list(pool.map(store, range(12)))
        finally:
            event.remove(self.engine, "before_cursor_execute", record)
        # The date in this condition made MariaDB lock the expiry index before the row, and deadlock.
        self.assertTrue(dropped)
        self.assertFalse([statement for statement in dropped if "expires_on" in statement.split("WHERE")[1]])
        for number, code in enumerate(codes):
            self.assertIn(read_answer(self.engine, code, today=today).name, {f"Name {number}", f"Name {number + 6}"})

    def test_barcode_cache_database_checks(self):
        from datetime import date
        from services.boxtrack_persistence.models import BarcodeLookupCache
        table = BarcodeLookupCache.__table__
        def insert(**values):
            with Session(self.engine) as session, session.begin():
                session.execute(table.insert().values(**{"code": self._new_code(), "provider": "openfoodfacts", "name": "Name",
                                                         "expires_on": date(2027, 1, 1), **values}))
        for values in (dict(code=self._new_code(12)), dict(code="1234567"), dict(code="40063813339ab"), dict(code=""), dict(name=None), dict(name=""),
                       dict(provider=""), dict(provider=None), dict(provider=None, name=None, brand="Example")):
            with self.subTest(values=values):
                self.assert_constraint_violation(lambda: insert(**values), kind="check")
        with self.assertRaises((IntegrityError, OperationalError)):
            insert(expires_on=None)
        code = self._new_code()
        insert(code=code, name="Crème brûlée 🍮")
        self.assertEqual(self._cached(code)[1], "Crème brûlée 🍮")
        self.assert_constraint_violation(lambda: insert(code=code), kind="unique")

    def test_a_household_with_the_paused_costing_is_not_looked_up(self):
        from services.boxtrack_application.barcode_providers import Suggestion
        from services.boxtrack_persistence.database import QuantityContractRequired
        from services.boxtrack_persistence.models import CostHouseholdMode, QuantityContractGate
        f = self._lookup_household(Suggestion("Never"))
        with migration_fixture_session(self.engine, f.group) as session:
            session.scalar(select(QuantityContractGate.singleton).with_for_update())
            session.add(CostHouseholdMode(group_id=f.group, minimum_contract=1))
        with self.assertRaises(QuantityContractRequired):
            f.look_up(self._new_code())
        self.assertEqual(f.asked(), [])

    # --- Store names for suggestions (#272) ---------------------------------------

    def _store_household(self, *, purchases=(), stock=(), group=None):
        """A household with these exact store texts, past every check of the writes. None is not recorded."""
        from types import SimpleNamespace
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import AssetPurchase, IndividualAsset
        f = SimpleNamespace(group=group or uuid7(), member=uuid7(), item=uuid7())
        f.reads = InventoryReadService(self.engine, check_access=lambda a, g: (a, g) == (f.member, f.group))
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.add(CatalogueItem(group_id=f.group, id=f.item, name="Item"))
            session.flush()
            assets = [(uuid7(), store) for store in purchases]
            session.add_all([IndividualAsset(group_id=f.group, id=asset, item_id=f.item) for asset, _ in assets])
            session.flush()
            session.add_all([AssetPurchase(group_id=f.group, id=uuid7(), asset_id=asset, store=store) for asset, store in assets])
            session.add_all([Placement(group_id=f.group, id=uuid7(), item_id=f.item, quantity=1, purchase_store=store) for store in stock])
        def stores(query="", **options):
            return [(row["name"], row["useCount"]) for row in f.reads.store_names(
                **{"account_id": f.member, "group_id": f.group, "query": query, **options})]
        f.stores = stores
        return f

    def test_store_names_count_purchases_and_stock_as_one_list(self):
        f = self._store_household(purchases=["Costco", "costco ", "IKEA", None, "", "  "],
                                  stock=["Costco", "COSTCO", " Costco", "Zellers", "apple", "Best Buy", "Zellers", "ikea", "ikea", None, " "])
        self.assertEqual(f.stores(), [("Costco", 5), ("ikea", 3), ("Zellers", 2), ("apple", 1), ("Best Buy", 1)])
        self.assertEqual(f.stores(limit=2), [("Costco", 5), ("ikea", 3)])
        # Only what both engines would call the same: MariaDB's collation ignores accents, too.
        f = self._store_household(purchases=["Café", "CAFÉ"], stock=["Cafe", "café", "café", "Straße", "STRASSE"])
        self.assertEqual(f.stores(), [("café", 4), ("STRASSE", 2), ("Cafe", 1)])
        self.assertEqual(f.stores("CAFÉ"), [("café", 4)])
        self.assertEqual(f.stores("cafe"), [("Cafe", 1)])

    def test_store_names_match_anywhere_and_literally(self):
        f = self._store_household(purchases=["Home Depot", "Home Depot", "100% Wool", "back\\slash"], stock=["The Depot", "a_b", "acb", "O'Neil", "x!y"])
        for query, expected in {"DEPOT": ["Home Depot", "The Depot"], " e dep ": ["Home Depot", "The Depot"], "%": ["100% Wool"], "_": ["a_b"],
                                "\\": ["back\\slash"], "'": ["O'Neil"], "!": ["x!y"], "\x00": [], "Depot%": [], "none": []}.items():
            with self.subTest(query=query):
                self.assertEqual([name for name, _ in f.stores(query)], expected)
        self.assertEqual(f.stores("   "), f.stores())
        self.assertEqual(len(f.stores()), 8)

    def test_store_names_limit(self):
        f = self._store_household(stock=[f"Store {number:02}" for number in range(55)])
        self.assertEqual(f.stores(), [(f"Store {number:02}", 1) for number in range(20)])
        self.assertEqual((len(f.stores(limit=1)), len(f.stores(limit=50))), (1, 50))
        for limit in (0, 51):
            with self.assertRaises(ValueError):
                f.stores(limit=limit)

    def test_store_names_never_cross_households(self):
        """The queries themselves: MariaDB has no row-level security to catch a missing scope."""
        mine = self._store_household(purchases=["Mine"], stock=["Shared"])
        theirs = self._store_household(purchases=["Their secret", "Shared"], stock=["Their other secret", "Shared"])
        empty = self._store_household()
        self.assertEqual(mine.stores(), [("Mine", 1), ("Shared", 1)])
        self.assertEqual((mine.stores("secret"), empty.stores(), empty.stores("s")), ([], [], []))
        self.assertEqual(theirs.stores()[0], ("Shared", 2))
        for scope in ({"group_id": theirs.group}, {"account_id": theirs.member}):
            with self.assertRaises(InventoryNotFound):
                mine.stores(**scope)

    def test_store_names_are_only_read_and_include_used_up_stock(self):
        f = self._store_household(purchases=["Shop"], stock=["Shop"])
        with inventory_session(self.engine, authorized_group_id=f.group) as session:
            session.execute(Placement.__table__.update().where(Placement.group_id == f.group).values(quantity=0))
        statements = []
        def record(_connection, _cursor, statement, _parameters, _context, _many):
            statements.append(statement)
        event.listen(self.engine, "before_cursor_execute", record)
        try:
            self.assertEqual(f.stores("sho"), [("Shop", 2)])
        finally:
            event.remove(self.engine, "before_cursor_execute", record)
        self.assertTrue(statements)
        self.assertEqual({statement.split()[0] for statement in statements}, {"SELECT"})
