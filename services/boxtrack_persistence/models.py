"""Portable ordinary inventory models, shared by MariaDB and PostgreSQL."""
from uuid import UUID

from sqlalchemy import (
    CheckConstraint, ForeignKeyConstraint, Index, Integer, MetaData, Text,
    UniqueConstraint, Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "boxtrack_inventory"
# Native PostgreSQL UUID, portable CHAR(32) on MariaDB (including older releases).
UUID_TYPE = Uuid().with_variant(Uuid(native_uuid=False), "mysql", "mariadb")


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class HouseholdRecord:
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)


class Location(HouseholdRecord, Base):
    __tablename__ = "locations"
    name: Mapped[str] = mapped_column(Text)
    parent_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "parent_id"], [f"{SCHEMA}.locations.group_id", f"{SCHEMA}.locations.id"]),
        CheckConstraint("id <> parent_id", name="ck_location_not_self"),
        Index("locations_parent_idx", "group_id", "parent_id"),
    )


class Container(HouseholdRecord, Base):
    __tablename__ = "containers"
    number: Mapped[int] = mapped_column(Integer)
    label: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    location_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    move_status: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("group_id", "number", name="uq_container_group_number"),
        CheckConstraint("number > 0", name="ck_container_number"),
        ForeignKeyConstraint(["group_id", "location_id"], [f"{SCHEMA}.locations.group_id", f"{SCHEMA}.locations.id"]),
        Index("containers_location_idx", "group_id", "location_id"),
    )


class CatalogueItem(HouseholdRecord, Base):
    __tablename__ = "catalogue_items"
    name: Mapped[str] = mapped_column(Text)
    upc: Mapped[str | None] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)


class Placement(HouseholdRecord, Base):
    __tablename__ = "placements"
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    container_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    location_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    location_note: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[int] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "item_id"], [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]),
        ForeignKeyConstraint(["group_id", "container_id"], [f"{SCHEMA}.containers.group_id", f"{SCHEMA}.containers.id"]),
        ForeignKeyConstraint(["group_id", "location_id"], [f"{SCHEMA}.locations.group_id", f"{SCHEMA}.locations.id"]),
        CheckConstraint("quantity >= 0", name="ck_placement_quantity"),
        Index("placements_container_idx", "group_id", "container_id"),
        Index("placements_item_idx", "group_id", "item_id"),
        Index("placements_location_idx", "group_id", "location_id"),
    )
