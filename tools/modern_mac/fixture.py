"""Atomic one-time synthetic inventory; never import or overwrite user data."""
from uuid import UUID
from decimal import Decimal

from sqlalchemy import select, func

from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.container_numbers import initialize_number_sequence
from services.boxtrack_persistence.models import (
    Base, ContainerNumberSequence, Location, Container, CatalogueItem, Placement, MediaAsset,
    QuantityContractGate, QuantityHouseholdMode, SettingTypeRow,
)
from services.boxtrack_persistence.setting_types import SettingKey


def fixture_id(number):
    return UUID(f"018f0000-0000-7000-8000-{number:012d}")


GROUP = fixture_id(100)
MEASURED_GROUP = fixture_id(200)


def seed_once(engine, *, allow_new: bool, measured: bool = False):
    group = MEASURED_GROUP if measured else GROUP
    with inventory_session(engine, authorized_group_id=group, quantity_contract=2 if measured else 1) as session:
        marker = session.get(ContainerNumberSequence, group)
        if marker is not None:
            # A later restart must preserve the high-water mark and all edits.
            if measured and session.get(QuantityHouseholdMode, group) is None:
                raise RuntimeError("Measured fixture marker missing; refusing to retrofit")
            return False
        if not allow_new:
            raise RuntimeError("Existing owner or installation has no inventory marker")
        # MariaDB has no RLS: refuse ANY existing domain rows, regardless of
        # household, before claiming this is a new synthetic installation.
        for table in Base.metadata.sorted_tables:
            statement = select(func.count()).select_from(table)
            if table is QuantityContractGate.__table__:
                # Migration 0028 seeds exactly one installation-wide lock.
                # Admission already verified row 1 in this transaction.
                # Ignore only that infrastructure row, not household modes.
                statement = statement.where(table.c.singleton != 1)
            elif table is MediaAsset.__table__:
                # Migration 0015 seeds global artwork references in a fresh
                # database. Ignore only the reserved global system scope,
                # not household/private media or any existing associations.
                statement = statement.where(
                    (table.c.group_id != UUID(int=0)) | (table.c.visibility != "system"))
            elif table is SettingTypeRow.__table__:
                # Every upgrade copies the declared settings (#274). Ignore only
                # those, not a type this version does not know, nor any value.
                statement = statement.where(table.c.key.not_in([str(key) for key in SettingKey]))
            if session.scalar(statement):
                raise RuntimeError("Refusing to seed a nonempty inventory database")
        if measured:
            # Only this empty synthetic database, before owner creation and
            # serving requests. Exclusive lock on the persistent admission gate.
            session.scalar(select(QuantityContractGate.singleton).where(
                QuantityContractGate.singleton == 1).with_for_update())
            session.add(QuantityHouseholdMode(group_id=group, minimum_contract=2))
            session.flush()
        garage, shelf, basement, camping, tools, lantern, cable, tote = (
            fixture_id(n) for n in range(101, 109)
        )
        session.add_all([Location(id=garage, group_id=group, name="Garage"),
                         Location(id=basement, group_id=group, name="Storage room")])
        session.flush()
        session.add(Location(id=shelf, group_id=group, name="Upper shelf", parent_id=garage))
        session.add_all([
            CatalogueItem(id=lantern, group_id=group, name="Camping lantern", category="Camping"),
            CatalogueItem(id=cable, group_id=group, name="USB-C cable", upc="000123", category="Electronics"),
        ])
        session.flush()
        session.add_all([
            Container(id=camping, group_id=group, number=42, label="Camping gear", location_id=shelf,
                      container_type="Plastic tote", relative_size="large", body_color="black",
                      lid_color="yellow", qr_status="unlabelled", contents_status="partial"),
            Container(id=tools, group_id=group, number=43, label="Tools", location_id=garage,
                      description="Hand tools", qr_status="labelled", contents_status="summary"),
            Container(id=tote, group_id=group, number=44, location_id=basement,
                      description="Inherited kitchen supplies", container_type="Plastic tote",
                      relative_size="medium", body_color="clear", qr_status="unlabelled",
                      contents_status="unknown"),
        ])
        session.flush()
        session.add_all([
            Placement(id=fixture_id(109), group_id=group, item_id=lantern, container_id=camping, quantity=5),
            Placement(id=fixture_id(110), group_id=group, item_id=cable, location_id=shelf, quantity=2),
        ])
        if measured:
            pantry = fixture_id(201)
            flour, milk, bread = (fixture_id(n) for n in range(202, 205))
            session.add(Location(id=pantry, group_id=group, name="Test pantry"))
            session.add_all([
                CatalogueItem(id=flour, group_id=group, name="Test flour", category="Food",
                              quantity_unit="g", measured_contract=2),
                CatalogueItem(id=milk, group_id=group, name="Test oat milk", category="Food",
                              quantity_unit="mL", measured_contract=2),
                CatalogueItem(id=bread, group_id=group, name="Test bread", category="Food"),
            ])
            session.flush()
            session.add_all([
                Placement(id=fixture_id(205), group_id=group, item_id=flour, location_id=pantry,
                          quantity_unit="g", quantity=Decimal("1000.000001")),
                Placement(id=fixture_id(206), group_id=group, item_id=milk, location_id=pantry,
                          quantity_unit="mL", quantity=Decimal("500.000000")),
            ])
        # Verified synthetic number history is 42..44; no real source.
        initialize_number_sequence(session, historical_next_number=45)
        return True
