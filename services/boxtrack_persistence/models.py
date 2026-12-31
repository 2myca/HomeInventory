"""Portable ordinary inventory models, shared by MariaDB and PostgreSQL."""
from uuid import UUID
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, ForeignKeyConstraint, Index, Integer, JSON, LargeBinary, MetaData, Numeric, String, Text,
    UniqueConstraint, Uuid, column, event, func, inspect, select, text,
)
from sqlalchemy.dialects.mysql import MEDIUMBLOB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, synonym

from .detail_columns import MAX_BARCODES, ExactNumberColumn, OptionKeySetColumn, ascii_text, is_barcode
from .quantity_column import ExactQuantityColumn, project_storage_amount
from .money_column import ExactMoneyColumn

SCHEMA = "boxtrack_inventory"
# Native PostgreSQL UUID, portable CHAR(32) on MariaDB (including older releases).
UUID_TYPE = Uuid().with_variant(Uuid(native_uuid=False), "mysql", "mariadb")


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class QuantityContractGate(Base):
    """Installation-wide shared lock for compatibility admission."""
    __tablename__ = "quantity_contract_gate"
    singleton: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    __table_args__ = (CheckConstraint("singleton = 1", name="ck_quantity_contract_gate_singleton"),)


class QuantityHouseholdMode(Base):
    """Marker only: presence denies every current inventory contract.

    No row means count-only. There is no runtime setter or v2 admission.
    """
    __tablename__ = "quantity_household_modes"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    minimum_contract: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (
        CheckConstraint("minimum_contract = 2", name="ck_quantity_household_minimum_contract"),
        UniqueConstraint("group_id", "minimum_contract", name="uq_quantity_household_contract"),
    )


class HouseholdSettings(Base):
    """Version of one household's settings document (0040). No row means version 1.

    The settings themselves are in setting_values since 0042. This row counts
    changes of the document as a whole, and every write of one of its settings
    locks it first. Use household_settings.py.
    """
    __tablename__ = "household_settings"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (CheckConstraint("version > 0", name="ck_household_settings_version"),)


class SettingTypeRow(Base):
    """A declared setting (0042, #274), copied from setting_types.py by migrate.upgrade.

    Of the instance, not of a household, so without row-level security. The code
    never reads it back: the declaration is what counts.
    """
    __tablename__ = "setting_types"
    key: Mapped[str] = mapped_column(ascii_text(64), primary_key=True)
    value_type: Mapped[str] = mapped_column(ascii_text(16))
    constraints: Mapped[dict] = mapped_column(JSON)
    default_value: Mapped[object] = mapped_column(JSON)
    allowed_levels: Mapped[list] = mapped_column(JSON)
    lockable: Mapped[bool] = mapped_column(Boolean)
    tab: Mapped[str] = mapped_column(ascii_text(32))
    group_name: Mapped[str] = mapped_column(ascii_text(32))
    position: Mapped[int] = mapped_column(Integer)
    label_key: Mapped[str] = mapped_column(ascii_text(128))
    description_key: Mapped[str] = mapped_column(ascii_text(128))
    __table_args__ = (
        CheckConstraint("value_type IN ('bool','string','enum','number','currency')", name="ck_setting_type_value_type"),
    )


class SettingValue(Base):
    """One setting at one level (0042, #274). Read and write it with setting_values.py.

    Global rows have the zero UUID as household and scope, household rows the
    household twice, user rows the household and the account. The checks of that,
    and against a JSON null, are in the migration, because each engine writes them
    differently. Python's None is SQL NULL here: this level says nothing.
    """
    __tablename__ = "setting_values"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    scope_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    level: Mapped[str] = mapped_column(ascii_text(16), primary_key=True)
    type_key: Mapped[str] = mapped_column(ascii_text(64), primary_key=True)
    value: Mapped[object | None] = mapped_column(JSON(none_as_null=True))
    locked: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    updated_by: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    updated_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (
        ForeignKeyConstraint(["type_key"], [f"{SCHEMA}.setting_types.key"], name="fk_setting_value_type"),
        CheckConstraint("version > 0", name="ck_setting_value_version"),
        CheckConstraint("NOT locked OR value IS NOT NULL", name="ck_setting_value_lock"),
    )


class BarcodeLookupCache(Base):
    """Answers of online barcode providers, shared by the whole instance (0041, #237).

    Never add a household, an account or a time of lookup. Without a group_id it
    has no row-level security, deliberately; see the migration. Use barcode_cache.py.
    """
    __tablename__ = "barcode_lookup_cache"
    code: Mapped[str] = mapped_column(ascii_text(14), primary_key=True)
    provider: Mapped[str | None] = mapped_column(ascii_text(32))
    name: Mapped[str | None] = mapped_column(String(200))
    brand: Mapped[str | None] = mapped_column(String(100))
    quantity: Mapped[str | None] = mapped_column(String(100))
    expires_on: Mapped[date] = mapped_column(Date)
    __table_args__ = (
        CheckConstraint("LENGTH(code) IN (8, 13, 14) AND LENGTH(REGEXP_REPLACE(code, '[^0-9]', '')) = LENGTH(code)", name="ck_barcode_cache_code"),
        CheckConstraint("(provider IS NOT NULL AND LENGTH(provider) > 0 AND name IS NOT NULL AND LENGTH(name) > 0) OR (provider IS NULL AND name IS NULL AND brand IS NULL AND quantity IS NULL)", name="ck_barcode_cache_answer"),
        Index("barcode_lookup_cache_expiry_idx", "expires_on"),
    )


def _unit_amount_property(attribute):
    """One physical exact column; explicit row basis selects Python projection.

    A transient legacy count row may not have received its server default
    yet. SQL expressions use the exact column and must project with a unit
    explicitly rather than inferring one from an integral Decimal.
    """
    def get(row):
        value = getattr(row, attribute)
        if value is None:
            return None
        unit = row.quantity_unit if row.quantity_unit is not None else "count"
        return project_storage_amount(value, unit)

    def set_(row, value):
        setattr(row, attribute, value)

    return synonym(attribute, descriptor=property(get, set_))


class HouseholdRecord:
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)


class Location(HouseholdRecord, Base):
    __tablename__ = "locations"
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    __mapper_args__ = {"version_id_col": version}
    name: Mapped[str] = mapped_column(Text)
    parent_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    gallery_image_id: Mapped[str | None] = mapped_column(String(32))
    custom_image: Mapped[bytes | None] = mapped_column(LargeBinary().with_variant(MEDIUMBLOB(), 'mysql', 'mariadb'), deferred=True)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "parent_id"], [f"{SCHEMA}.locations.group_id", f"{SCHEMA}.locations.id"]),
        CheckConstraint("version > 0", name="ck_locations_version"),
        CheckConstraint("id <> parent_id", name="ck_location_not_self"),
        Index("locations_parent_idx", "group_id", "parent_id"),
    )


class Container(HouseholdRecord, Base):
    __tablename__ = "containers"
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    __mapper_args__ = {"version_id_col": version}
    number: Mapped[int] = mapped_column(Integer)
    label: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    location_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    move_status: Mapped[str | None] = mapped_column(Text)
    container_type: Mapped[str | None] = mapped_column(String(200))
    relative_size: Mapped[str | None] = mapped_column(String(32))
    body_color: Mapped[str | None] = mapped_column(String(100))
    lid_color: Mapped[str | None] = mapped_column(String(100))
    stored_for: Mapped[str | None] = mapped_column(String(200))
    qr_status: Mapped[str | None] = mapped_column(String(32))
    contents_status: Mapped[str | None] = mapped_column(String(32))
    __table_args__ = (
        UniqueConstraint("group_id", "number", name="uq_container_group_number"),
        CheckConstraint("number > 0", name="ck_container_number"),
        CheckConstraint("version > 0", name="ck_containers_version"),
        ForeignKeyConstraint(["group_id", "location_id"], [f"{SCHEMA}.locations.group_id", f"{SCHEMA}.locations.id"]),
        Index("containers_location_idx", "group_id", "location_id"),
    )


class CatalogueItem(HouseholdRecord, Base):
    __tablename__ = "catalogue_items"
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    __mapper_args__ = {"version_id_col": version}
    name: Mapped[str] = mapped_column(Text)
    # First barcode, kept for compatibility; see the mirror below TypeBarcode.
    upc: Mapped[str | None] = mapped_column(Text, active_history=True)
    category: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text, deferred=True)
    notes: Mapped[str | None] = mapped_column(Text, deferred=True)
    quantity_unit: Mapped[str] = mapped_column(String(5), server_default=text("'count'"), nullable=False)
    measured_contract: Mapped[int | None] = mapped_column(Integer)
    # Prefills a new purchase later; never evidence about an existing one.
    default_warranty_duration: Mapped[int | None] = mapped_column(Integer)
    default_warranty_unit: Mapped[str | None] = mapped_column(String(6))
    __table_args__ = (
        CheckConstraint("version > 0", name="ck_catalogue_items_version"),
        CheckConstraint("(default_warranty_duration IS NULL AND default_warranty_unit IS NULL) OR (default_warranty_duration IS NOT NULL AND default_warranty_unit IS NOT NULL AND default_warranty_duration BETWEEN 1 AND 10000 AND default_warranty_unit IN ('days','months','years'))", name="ck_catalogue_default_warranty"),
        CheckConstraint("(((LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116) AND measured_contract IS NULL) OR (((LENGTH(quantity_unit) = 1 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 103) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 76) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 109)) AND measured_contract IS NOT NULL AND measured_contract = 2))", name="ck_catalogue_quantity_mode"),
        ForeignKeyConstraint(["group_id", "measured_contract"],
            [f"{SCHEMA}.quantity_household_modes.group_id", f"{SCHEMA}.quantity_household_modes.minimum_contract"],
            name="fk_catalogue_measured_contract"),
        UniqueConstraint("group_id", "id", "quantity_unit", name="uq_catalogue_quantity_basis"),
    )
    _chosen_barcodes = None  # not mapped: set_barcodes hands its list to the mirror

    def set_barcodes(self, codes):
        """Replace the ordered barcodes; the next flush saves them and upc together."""
        self._chosen_barcodes = tuple(codes)
        if self.upc is None or is_barcode(self.upc):
            self.upc = codes[0] if codes else None


class IndividualAsset(HouseholdRecord, Base):
    """Stable identity and optional attributes, not a second stock balance."""
    __tablename__ = "individual_assets"
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    quantity_unit: Mapped[str] = mapped_column(String(5), server_default=text("'count'"), nullable=False)
    serial_number: Mapped[str | None] = mapped_column(Text)
    model_number: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint("(LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116)", name="ck_asset_count_basis"),
        ForeignKeyConstraint(["group_id", "item_id", "quantity_unit"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id", f"{SCHEMA}.catalogue_items.quantity_unit"],
            name="fk_asset_quantity_basis"),
        UniqueConstraint("group_id", "item_id", "id", name="uq_asset_item_identity"),
        ForeignKeyConstraint(["group_id", "item_id"], [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]),
    )


class AssetPurchase(HouseholdRecord, Base):
    """First acquisition slice: one stable purchase record per individual asset."""
    __tablename__ = "asset_purchases"
    asset_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    purchase_date: Mapped[date | None] = mapped_column(Date)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(16, 4))
    currency: Mapped[str | None] = mapped_column(String(3))
    store: Mapped[str | None] = mapped_column(Text)
    warranty_duration: Mapped[int | None] = mapped_column(Integer)
    warranty_unit: Mapped[str | None] = mapped_column(String(6))
    __table_args__ = (
        UniqueConstraint("group_id", "asset_id", name="uq_asset_purchase"),
        ForeignKeyConstraint(["group_id", "asset_id"], [f"{SCHEMA}.individual_assets.group_id", f"{SCHEMA}.individual_assets.id"]),
        CheckConstraint("(amount IS NULL AND currency IS NULL) OR (amount IS NOT NULL AND currency IS NOT NULL AND amount >= 0)", name="ck_asset_purchase_amount"),
        CheckConstraint("(warranty_duration IS NULL AND warranty_unit IS NULL) OR (warranty_duration IS NOT NULL AND warranty_unit IS NOT NULL AND warranty_duration BETWEEN 1 AND 10000 AND warranty_unit IN ('days','months','years'))", name="ck_asset_purchase_warranty"),
    )


class WarrantyPolicy(HouseholdRecord, Base):
    """Named, editable household extension definition; not purchase evidence."""
    __tablename__ = "warranty_policies"
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    __mapper_args__ = {"version_id_col": version}
    name: Mapped[str] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(6))
    fixed_duration: Mapped[int | None] = mapped_column(Integer)
    fixed_unit: Mapped[str | None] = mapped_column(String(6))
    cap_duration: Mapped[int | None] = mapped_column(Integer)
    cap_unit: Mapped[str | None] = mapped_column(String(6))
    cap_basis: Mapped[str | None] = mapped_column(String(10))
    __table_args__ = (
        CheckConstraint("version > 0", name="ck_warranty_policy_version"),
        CheckConstraint("(mode = 'double' AND fixed_duration IS NULL AND fixed_unit IS NULL) OR (mode = 'fixed' AND fixed_duration IS NOT NULL AND fixed_unit IS NOT NULL AND fixed_duration BETWEEN 1 AND 10000 AND fixed_unit IN ('days','months','years'))", name="ck_warranty_policy_fixed"),
        CheckConstraint("(cap_duration IS NULL AND cap_unit IS NULL AND cap_basis IS NULL) OR (cap_duration IS NOT NULL AND cap_unit IS NOT NULL AND cap_basis IS NOT NULL AND cap_duration BETWEEN 1 AND 10000 AND cap_unit IN ('days','months','years') AND cap_basis IN ('total','additional'))", name="ck_warranty_policy_cap"),
    )


class PurchaseWarrantySnapshot(Base):
    """Frozen terms selected explicitly for one stable acquisition."""
    __tablename__ = "purchase_warranty_snapshots"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    purchase_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    policy_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    policy_version: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(200))
    mode: Mapped[str] = mapped_column(String(6))
    fixed_duration: Mapped[int | None] = mapped_column(Integer)
    fixed_unit: Mapped[str | None] = mapped_column(String(6))
    cap_duration: Mapped[int | None] = mapped_column(Integer)
    cap_unit: Mapped[str | None] = mapped_column(String(6))
    cap_basis: Mapped[str | None] = mapped_column(String(10))
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "purchase_id"], [f"{SCHEMA}.asset_purchases.group_id", f"{SCHEMA}.asset_purchases.id"], name="fk_warranty_snapshot_purchase"),
        ForeignKeyConstraint(["group_id", "policy_id"], [f"{SCHEMA}.warranty_policies.group_id", f"{SCHEMA}.warranty_policies.id"], name="fk_warranty_snapshot_policy"),
        CheckConstraint("policy_version > 0", name="ck_warranty_snapshot_version"),
        CheckConstraint("(mode = 'double' AND fixed_duration IS NULL AND fixed_unit IS NULL) OR (mode = 'fixed' AND fixed_duration IS NOT NULL AND fixed_unit IS NOT NULL AND fixed_duration BETWEEN 1 AND 10000 AND fixed_unit IN ('days','months','years'))", name="ck_warranty_snapshot_fixed"),
        CheckConstraint("(cap_duration IS NULL AND cap_unit IS NULL AND cap_basis IS NULL) OR (cap_duration IS NOT NULL AND cap_unit IS NOT NULL AND cap_basis IS NOT NULL AND cap_duration BETWEEN 1 AND 10000 AND cap_unit IN ('days','months','years') AND cap_basis IN ('total','additional'))", name="ck_warranty_snapshot_cap"),
    )


class StockLot(HouseholdRecord, Base):
    """Shared batch facts; placements alone own quantities."""
    __tablename__ = "stock_lots"
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    __mapper_args__ = {"version_id_col": version}
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    batch_code: Mapped[str | None] = mapped_column(String(200))
    produced_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)
    __table_args__ = (
        UniqueConstraint("group_id", "item_id", "id", name="uq_stock_lot_item"),
        ForeignKeyConstraint(["group_id", "item_id"], [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]),
        CheckConstraint("version > 0", name="ck_stock_lot_version"),
        CheckConstraint("produced_on IS NULL OR expires_on IS NULL OR produced_on <= expires_on", name="ck_stock_lot_dates"),
    )


class ProductionRecipe(HouseholdRecord, Base):
    """Stable identity and current revision; planning never owns stock."""
    __tablename__ = "production_recipes"
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (
        CheckConstraint("version > 0", name="ck_production_recipe_version"),
    )


class RecipeRevision(Base):
    """Append-only recipe terms, kept independently of later edits."""
    __tablename__ = "recipe_revisions"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    recipe_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "recipe_id"],
                             [f"{SCHEMA}.production_recipes.group_id", f"{SCHEMA}.production_recipes.id"]),
        CheckConstraint("version > 0", name="ck_recipe_revision_version"),
    )


class RecipeComponent(Base):
    """An explicit planned input or output in its immutable catalogue basis."""
    __tablename__ = "recipe_components"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    recipe_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    recipe_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    direction: Mapped[str] = mapped_column(String(8), primary_key=True)
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    _quantity: Mapped[Decimal] = mapped_column("quantity", ExactQuantityColumn())
    quantity = _unit_amount_property("_quantity")
    quantity_unit: Mapped[str] = mapped_column(String(5), server_default=text("'count'"), nullable=False)
    __table_args__ = (
        CheckConstraint("((LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116) OR (LENGTH(quantity_unit) = 1 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 103) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 76) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 109))", name="ck_recipe_components_quantity_unit"),
        ForeignKeyConstraint(["group_id", "item_id", "quantity_unit"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id", f"{SCHEMA}.catalogue_items.quantity_unit"],
            name="fk_recipe_components_quantity_basis"),
        CheckConstraint("(quantity_unit <> 'count' OR (quantity = FLOOR(quantity) AND quantity <= 2147483647))", name="ck_recipe_components_count_range"),
        ForeignKeyConstraint(["group_id", "recipe_id", "recipe_version"],
                             [f"{SCHEMA}.recipe_revisions.group_id", f"{SCHEMA}.recipe_revisions.recipe_id",
                              f"{SCHEMA}.recipe_revisions.version"]),
        ForeignKeyConstraint(["group_id", "item_id"],
                             [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]),
        CheckConstraint("direction IN ('input', 'output')", name="ck_recipe_component_direction"),
        CheckConstraint("quantity > 0", name="ck_recipe_component_quantity"),
    )


class ProductionEvent(HouseholdRecord, Base):
    """Completed production, never a plan or a second inventory balance."""
    __tablename__ = "production_events"
    actor_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    occurred_at_ms: Mapped[int] = mapped_column(BigInteger)
    recipe_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    recipe_version: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "recipe_id", "recipe_version"],
            [f"{SCHEMA}.recipe_revisions.group_id", f"{SCHEMA}.recipe_revisions.recipe_id",
             f"{SCHEMA}.recipe_revisions.version"]),
        CheckConstraint("(recipe_id IS NULL AND recipe_version IS NULL) OR "
                        "(recipe_id IS NOT NULL AND recipe_version IS NOT NULL AND recipe_version > 0)",
                        name="ck_production_event_recipe"),
        Index("production_events_time_idx", "group_id", "occurred_at_ms", "id"),
    )


class ProductionInput(Base):
    """Immutable actual source identity and quantity, not a current stock join."""
    __tablename__ = "production_inputs"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    event_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    placement_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    lot_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    source_version: Mapped[int] = mapped_column(Integer)
    _quantity: Mapped[Decimal] = mapped_column("quantity", ExactQuantityColumn())
    quantity = _unit_amount_property("_quantity")
    quantity_unit: Mapped[str] = mapped_column(String(5), server_default=text("'count'"), nullable=False)
    _before_quantity: Mapped[Decimal] = mapped_column("before_quantity", ExactQuantityColumn())
    before_quantity = _unit_amount_property("_before_quantity")
    __table_args__ = (
        CheckConstraint("((LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116) OR (LENGTH(quantity_unit) = 1 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 103) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 76) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 109))", name="ck_production_inputs_quantity_unit"),
        ForeignKeyConstraint(["group_id", "item_id", "quantity_unit"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id", f"{SCHEMA}.catalogue_items.quantity_unit"],
            name="fk_production_inputs_quantity_basis"),
        CheckConstraint("(quantity_unit <> 'count' OR (before_quantity = FLOOR(before_quantity) AND before_quantity <= 2147483647))",
                        name="ck_production_inputs_before_count_range"),
        CheckConstraint("(quantity_unit <> 'count' OR (quantity = FLOOR(quantity) AND quantity <= 2147483647))", name="ck_production_inputs_count_range"),
        ForeignKeyConstraint(["group_id", "event_id"],
            [f"{SCHEMA}.production_events.group_id", f"{SCHEMA}.production_events.id"]),
        ForeignKeyConstraint(["group_id", "item_id"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]),
        ForeignKeyConstraint(["group_id", "item_id", "lot_id"],
            [f"{SCHEMA}.stock_lots.group_id", f"{SCHEMA}.stock_lots.item_id", f"{SCHEMA}.stock_lots.id"]),
        CheckConstraint("quantity > 0 AND before_quantity >= quantity AND source_version > 0",
                        name="ck_production_input_count"),
        Index("production_inputs_lot_idx", "group_id", "lot_id"),
    )


class ProductionOutput(Base):
    """Each new lot has exactly one producing event; later splits retain it."""
    __tablename__ = "production_outputs"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    lot_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    event_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    placement_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    _quantity: Mapped[Decimal] = mapped_column("quantity", ExactQuantityColumn())
    quantity = _unit_amount_property("_quantity")
    quantity_unit: Mapped[str] = mapped_column(String(5), server_default=text("'count'"), nullable=False)
    # Historical initial destination/purpose/batch facts; not live metadata.
    initial_facts: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        CheckConstraint("((LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116) OR (LENGTH(quantity_unit) = 1 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 103) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 76) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 109))", name="ck_production_outputs_quantity_unit"),
        ForeignKeyConstraint(["group_id", "item_id", "quantity_unit"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id", f"{SCHEMA}.catalogue_items.quantity_unit"],
            name="fk_production_outputs_quantity_basis"),
        CheckConstraint("(quantity_unit <> 'count' OR (quantity = FLOOR(quantity) AND quantity <= 2147483647))", name="ck_production_outputs_count_range"),
        ForeignKeyConstraint(["group_id", "event_id"],
            [f"{SCHEMA}.production_events.group_id", f"{SCHEMA}.production_events.id"]),
        ForeignKeyConstraint(["group_id", "item_id", "lot_id"],
            [f"{SCHEMA}.stock_lots.group_id", f"{SCHEMA}.stock_lots.item_id", f"{SCHEMA}.stock_lots.id"]),
        CheckConstraint("quantity > 0", name="ck_production_output_count"),
        Index("production_outputs_event_idx", "group_id", "event_id"),
    )


class Placement(HouseholdRecord, Base):
    __tablename__ = "placements"
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    __mapper_args__ = {"version_id_col": version}
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    container_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    location_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    location_note: Mapped[str | None] = mapped_column(Text)
    _quantity: Mapped[Decimal] = mapped_column("quantity", ExactQuantityColumn())
    quantity = _unit_amount_property("_quantity")
    quantity_unit: Mapped[str] = mapped_column(String(5), server_default=text("'count'"), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    asset_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    lot_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    purpose: Mapped[str | None] = mapped_column(String(12))
    # Built-in record-only details of every Type (0038): "Purchased" and "Store".
    purchased_on: Mapped[date | None] = mapped_column(Date)
    purchase_store: Mapped[str | None] = mapped_column(String(200))
    __table_args__ = (
        CheckConstraint("purchase_store IS NULL OR LENGTH(purchase_store) > 0", name="ck_placement_purchase_store"),
        UniqueConstraint("group_id", "item_id", "id", name="uq_placement_item_identity"),
        CheckConstraint("((LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116) OR (LENGTH(quantity_unit) = 1 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 103) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 76) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 109))", name="ck_placements_quantity_unit"),
        ForeignKeyConstraint(["group_id", "item_id", "quantity_unit"],
                             [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id",
                              f"{SCHEMA}.catalogue_items.quantity_unit"], name="fk_placement_quantity_basis"),
        CheckConstraint("(quantity_unit <> 'count' OR (quantity = FLOOR(quantity) AND quantity <= 2147483647))", name="ck_placements_count_range"),
        ForeignKeyConstraint(["group_id", "item_id", "lot_id"],
                             [f"{SCHEMA}.stock_lots.group_id", f"{SCHEMA}.stock_lots.item_id", f"{SCHEMA}.stock_lots.id"],
                             name="fk_placement_lot"),
        CheckConstraint("asset_id IS NULL OR lot_id IS NULL", name="ck_placement_asset_or_lot"),
        CheckConstraint("purpose IS NULL OR purpose IN ('household','sale')", name="ck_placement_purpose"),
        UniqueConstraint("group_id", "asset_id", name="uq_placement_asset"),
        ForeignKeyConstraint(["group_id", "item_id", "asset_id"],
                             [f"{SCHEMA}.individual_assets.group_id", f"{SCHEMA}.individual_assets.item_id", f"{SCHEMA}.individual_assets.id"],
                             name="fk_placement_asset"),
        CheckConstraint("asset_id IS NULL OR (quantity_unit = 'count' AND quantity = 1)", name="ck_placement_asset_quantity"),
        ForeignKeyConstraint(["group_id", "item_id"], [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]),
        ForeignKeyConstraint(["group_id", "container_id"], [f"{SCHEMA}.containers.group_id", f"{SCHEMA}.containers.id"]),
        ForeignKeyConstraint(["group_id", "location_id"], [f"{SCHEMA}.locations.group_id", f"{SCHEMA}.locations.id"]),
        CheckConstraint("quantity >= 0", name="ck_placement_quantity"),
        CheckConstraint("version > 0", name="ck_placements_version"),
        Index("placements_container_idx", "group_id", "container_id"),
        Index("placements_item_idx", "group_id", "item_id"),
        Index("placements_location_idx", "group_id", "location_id"),
    )


class TypeDetailDefinition(HouseholdRecord, Base):
    """One detail a Type has. Archived, never deleted, so old values stay readable."""
    __tablename__ = "type_detail_definitions"
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), nullable=False)
    __mapper_args__ = {"version_id_col": version}
    type_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    key: Mapped[str] = mapped_column(ascii_text(64))
    label: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(ascii_text(16))
    unit: Mapped[str | None] = mapped_column(String(20))
    # [{"key": stable, "label": editable}, ...] in display order.
    options: Mapped[list | None] = mapped_column(JSON(none_as_null=True))
    splits_display: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    position: Mapped[int] = mapped_column(Integer)
    archived_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "type_id"], [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"], name="fk_type_detail_type"),
        UniqueConstraint("group_id", "type_id", "key", name="uq_type_detail_key"),
        UniqueConstraint("group_id", "type_id", "id", "kind", name="uq_type_detail_identity"),
        CheckConstraint("version > 0", name="ck_type_detail_version"),
        # `key` is reserved in MariaDB; an expression quotes it.
        CheckConstraint((func.length(column("key")) >= 1) & (func.length(func.regexp_replace(column("key"), "[^a-z0-9_]", "")) == func.length(column("key"))), name="ck_type_detail_key"),
        CheckConstraint("LENGTH(label) > 0", name="ck_type_detail_label"),
        CheckConstraint("kind IN ('short_text','long_text','number','choice_single','choice_multi','date','yes_no')", name="ck_type_detail_kind"),
        CheckConstraint("unit IS NULL OR (kind = 'number' AND LENGTH(unit) > 0)", name="ck_type_detail_unit"),
        CheckConstraint("(kind IN ('choice_single','choice_multi') AND options IS NOT NULL) OR (kind NOT IN ('choice_single','choice_multi') AND options IS NULL)", name="ck_type_detail_options"),
        CheckConstraint("kind <> 'long_text' OR NOT splits_display", name="ck_type_detail_splits"),
        CheckConstraint("position >= 0", name="ck_type_detail_position"),
        CheckConstraint("archived_at_ms IS NULL OR archived_at_ms >= 0", name="ck_type_detail_archived"),
    )


class PlacementDetailValue(Base):
    """One recorded value of one stock segment; no row means "not recorded"."""
    __tablename__ = "placement_detail_values"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    placement_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    definition_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    # Repeated so the foreign keys prove the segment's Type and the definition's kind.
    type_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    kind: Mapped[str] = mapped_column(ascii_text(16))
    text_value: Mapped[str | None] = mapped_column(Text)
    number_value: Mapped[Decimal | None] = mapped_column(ExactNumberColumn())
    date_value: Mapped[date | None] = mapped_column(Date)
    bool_value: Mapped[bool | None] = mapped_column(Boolean)
    choice_keys: Mapped[tuple | None] = mapped_column(OptionKeySetColumn())
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "type_id", "placement_id"],
            [f"{SCHEMA}.placements.group_id", f"{SCHEMA}.placements.item_id", f"{SCHEMA}.placements.id"],
            name="fk_detail_value_placement"),
        ForeignKeyConstraint(["group_id", "type_id", "definition_id", "kind"],
            [f"{SCHEMA}.type_detail_definitions.group_id", f"{SCHEMA}.type_detail_definitions.type_id",
             f"{SCHEMA}.type_detail_definitions.id", f"{SCHEMA}.type_detail_definitions.kind"],
            name="fk_detail_value_definition"),
        CheckConstraint("(text_value IS NOT NULL AND kind IN ('short_text','long_text','choice_single')) OR (text_value IS NULL AND kind NOT IN ('short_text','long_text','choice_single'))", name="ck_detail_text_value"),
        CheckConstraint("(number_value IS NOT NULL AND kind IN ('number')) OR (number_value IS NULL AND kind NOT IN ('number'))", name="ck_detail_number_value"),
        CheckConstraint("(date_value IS NOT NULL AND kind IN ('date')) OR (date_value IS NULL AND kind NOT IN ('date'))", name="ck_detail_date_value"),
        CheckConstraint("(bool_value IS NOT NULL AND kind IN ('yes_no')) OR (bool_value IS NULL AND kind NOT IN ('yes_no'))", name="ck_detail_bool_value"),
        CheckConstraint("(choice_keys IS NOT NULL AND kind IN ('choice_multi')) OR (choice_keys IS NULL AND kind NOT IN ('choice_multi'))", name="ck_detail_choice_keys"),
        CheckConstraint("text_value IS NULL OR (CHAR_LENGTH(text_value) >= 1 AND CHAR_LENGTH(text_value) <= CASE kind WHEN 'long_text' THEN 2000 WHEN 'choice_single' THEN 64 ELSE 200 END)", name="ck_detail_text_length"),
        CheckConstraint("choice_keys IS NULL OR CASE WHEN jsonb_typeof(choice_keys) = 'array' THEN jsonb_array_length(choice_keys) > 0 ELSE false END", name="ck_detail_choice_set").ddl_if(dialect="postgresql"),
        CheckConstraint("choice_keys IS NULL OR (JSON_VALID(choice_keys) AND JSON_TYPE(choice_keys) = 'ARRAY' AND JSON_LENGTH(choice_keys) > 0)", name="ck_detail_choice_set").ddl_if(dialect=("mysql", "mariadb")),
    )


class TypeBarcode(Base):
    """One scannable code of a Type; several Types may share a code."""
    __tablename__ = "type_barcodes"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    type_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    code: Mapped[str] = mapped_column(ascii_text(64), primary_key=True)
    position: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "type_id"], [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"],
                             name="fk_type_barcode_type", ondelete="CASCADE"),
        CheckConstraint("LENGTH(code) BETWEEN 1 AND 64 AND LENGTH(REGEXP_REPLACE(code, '[^0-9]', '')) = LENGTH(code)", name="ck_type_barcode_code"),
        CheckConstraint("position >= 0", name="ck_type_barcode_position"),
        Index("type_barcodes_code_idx", "group_id", "code"),
    )


# Create and edit still write upc, while lookups read type_barcodes. The mapper
# keeps both together in one flush, so every ORM writer is covered: a new one
# cannot save a upc that then does not scan. Core statements bypass this.
#
# upc is the first barcode, or null without one. The one exception is text that
# is no barcode ("ABC-123", left in upc by 0038): it stays until someone edits
# upc itself, and barcodes are kept beside it without touching it.

def stored_barcodes(connection, group_id, type_id) -> dict[str, int]:
    """Position by code, first one first. Locks, so MariaDB returns committed
    rows and not an older snapshot; the caller holds the Type's row already."""
    table = TypeBarcode.__table__
    return {code: position for code, position in connection.execute(
        select(table.c.code, table.c.position).where(table.c.group_id == group_id, table.c.type_id == type_id)
        .order_by(table.c.position, table.c.code).with_for_update())}


@event.listens_for(CatalogueItem, "after_insert")
def _mirror_new_upc(_mapper, connection, item):
    if is_barcode(item.upc):
        connection.execute(TypeBarcode.__table__.insert().values(
            group_id=item.group_id, type_id=item.id, code=item.upc, position=0))


@event.listens_for(CatalogueItem, "before_update")
def _next_barcode_moves_up(_mapper, connection, item):
    """Clearing upc removes what it showed; the next barcode takes its place.

    Reads without a lock: the Type's row must be locked first, and that is this
    update itself. Every barcode change advances the Type's version, so an
    outdated answer fails the update's version check.
    """
    history = inspect(item).attrs.upc.history
    if item._chosen_barcodes is None and history.has_changes() and item.upc is None:
        table = TypeBarcode.__table__
        item.upc = connection.scalar(select(table.c.code).where(
            table.c.group_id == item.group_id, table.c.type_id == item.id,
            table.c.code.not_in([code for code in history.deleted if is_barcode(code)]),
        ).order_by(table.c.position, table.c.code).limit(1))


@event.listens_for(CatalogueItem, "after_update")
def _mirror_barcodes(_mapper, connection, item):
    history, chosen = inspect(item).attrs.upc.history, item._chosen_barcodes
    item._chosen_barcodes = None
    if chosen is None and not history.has_changes():
        return
    stored = stored_barcodes(connection, item.group_id, item.id)
    if chosen is None:
        # An edit of upc replaces only the first barcode; it never named the others.
        first = [item.upc] if is_barcode(item.upc) else []
        chosen = first + [code for code in stored if code != item.upc and code not in history.deleted]
    if len(chosen) > MAX_BARCODES:
        raise ValueError(f"A Type has at most {MAX_BARCODES} barcodes")
    table = TypeBarcode.__table__
    mine = (table.c.group_id == item.group_id) & (table.c.type_id == item.id)
    for code in stored:
        if code not in chosen:
            connection.execute(table.delete().where(mine, table.c.code == code))
    for position, code in enumerate(chosen):
        if code not in stored:
            connection.execute(table.insert().values(group_id=item.group_id, type_id=item.id, code=code, position=position))
        elif stored[code] != position:
            connection.execute(table.update().where(mine, table.c.code == code).values(position=position))


class SegmentDetailChange(HouseholdRecord, Base):
    """What the exact Undo of one change to an Item's details needs (0039).

    `previous_values` holds only the details that the change touched. It may be
    free text, so it is erased, together with `undoable_until_ms`, once the
    change can no longer be undone: after Undo, when the segment's details
    change again, or after 24 hours. The rest is IDs.

    A change of a whole display group (#263) has one row for each segment. For
    as long as they can be undone, each also lists all of them in
    `previous_values`: see ROWS in detail_writes.py.
    """
    __tablename__ = "segment_detail_changes"
    account_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    placement_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    placement_version: Mapped[int] = mapped_column(Integer)
    # The split-off part. No foreign key: Undo removes that segment.
    created_placement_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    created_version: Mapped[int | None] = mapped_column(Integer)
    previous_values: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    undoable_until_ms: Mapped[int | None] = mapped_column(BigInteger)
    occurred_at_ms: Mapped[int] = mapped_column(BigInteger)
    undone_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "placement_id"], [f"{SCHEMA}.placements.group_id", f"{SCHEMA}.placements.id"],
                             name="fk_detail_change_placement", ondelete="CASCADE"),
        CheckConstraint("placement_version > 0", name="ck_detail_change_version"),
        CheckConstraint("(created_placement_id IS NULL AND created_version IS NULL) OR (created_placement_id IS NOT NULL AND created_version IS NOT NULL AND created_version > 0 AND created_placement_id <> placement_id)", name="ck_detail_change_created"),
        CheckConstraint("(previous_values IS NULL AND undoable_until_ms IS NULL) OR (previous_values IS NOT NULL AND undoable_until_ms IS NOT NULL)", name="ck_detail_change_expiry"),
        CheckConstraint("undone_at_ms IS NULL OR previous_values IS NULL", name="ck_detail_change_undone"),
        Index("detail_changes_placement_idx", "group_id", "placement_id"),
        Index("detail_changes_created_idx", "group_id", "created_placement_id"),
        Index("detail_changes_expiry_idx", "group_id", "undoable_until_ms"),
    )


class CreationReceipt(Base):
    """Transactional replay of a successful ordinary inventory creation."""
    __tablename__ = "creation_receipts"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    account_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    operation: Mapped[str] = mapped_column(String(32), primary_key=True)
    key_digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload_digest: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[int] = mapped_column(BigInteger)
    response: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    __table_args__ = (Index("creation_receipts_expiry_idx", "group_id", "expires_at"),)


class ContainerNumberSequence(Base):
    """Household-scoped high-water mark; initialized only by trusted provisioning."""
    __tablename__ = "container_number_sequences"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    next_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    __table_args__ = (
        CheckConstraint("next_number >= 1 AND next_number <= 2147483648",
                        name="ck_container_number_sequence_range"),
    )


class InventoryActivity(HouseholdRecord, Base):
    """Ordinary inventory history, not a platform event or security access log."""
    __tablename__ = "inventory_activity"
    actor_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    kind: Mapped[str] = mapped_column(String(32))
    subject_type: Mapped[str] = mapped_column(String(32))
    subject_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    occurred_at_ms: Mapped[int] = mapped_column(BigInteger)
    details: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        Index("activity_group_time_idx", "group_id", "occurred_at_ms", "id"),
        Index("activity_subject_time_idx", "group_id", "subject_type", "subject_id",
              "occurred_at_ms", "id"),
    )


class RecentView(Base):
    """Bounded personal navigation state, not an inventory audit event."""
    __tablename__ = "recent_views"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    account_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), primary_key=True)
    resource_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    viewed_at_ms: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (
        CheckConstraint("kind IN ('container', 'location', 'catalogue')", name="ck_recent_views_kind"),
        Index("recent_views_order_idx", "group_id", "account_id", "kind", "viewed_at_ms"),
    )


class WorkspacePreference(Base):
    """Personal display preferences, never access grants."""
    __tablename__ = "workspace_preferences"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    account_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    preferences: Mapped[dict] = mapped_column(JSON)


class PackingContinuation(Base):
    """One explicit active packing target per account and household."""
    __tablename__ = "packing_continuations"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    account_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    session_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    container_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    # Optional session area (0037). No FK: validated same-household on write;
    # a deleted or inaccessible location reads as null.
    source_location_id: Mapped[UUID | None] = mapped_column(UUID_TYPE, nullable=True)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "container_id"],
                             [f"{SCHEMA}.containers.group_id", f"{SCHEMA}.containers.id"],
                             ondelete="CASCADE"),
    )


class PackingSessionBox(Base):
    """An open (or since closed) box of one personal packing session (0037).

    Household RLS so the household can see who is packing a box. A row only
    counts as open while its session is the account's current continuation.
    """
    __tablename__ = "packing_session_boxes"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    account_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    session_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    container_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    opened_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    closed_at_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "container_id"],
                             [f"{SCHEMA}.containers.group_id", f"{SCHEMA}.containers.id"],
                             ondelete="CASCADE"),
        CheckConstraint("position >= 0", name="ck_packing_session_box_position"),
        CheckConstraint("closed_at_ms IS NULL OR closed_at_ms >= opened_at_ms",
                        name="ck_packing_session_box_closed"),
        Index("ix_packing_session_boxes_container", "group_id", "container_id", "closed_at_ms"),
    )


class ContainerPackingState(Base):
    """A box's household-visible Closed state (0037); absent means not closed."""
    __tablename__ = "container_packing_states"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    container_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    closed_at_ms: Mapped[int] = mapped_column(BigInteger, nullable=False)
    closed_by_account_id: Mapped[UUID] = mapped_column(UUID_TYPE, nullable=False)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "container_id"],
                             [f"{SCHEMA}.containers.group_id", f"{SCHEMA}.containers.id"],
                             ondelete="CASCADE"),
    )


class ItemPhoto(Base):
    """Four bounded, independently replaceable private catalogue photo slots."""
    __tablename__ = "item_photos"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    slot: Mapped[int] = mapped_column(Integer, primary_key=True)
    image: Mapped[bytes] = mapped_column(
        LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"))
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "item_id"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"],
            ondelete="CASCADE"),
        CheckConstraint("slot >= 1 AND slot <= 4", name="ck_item_photo_slot"),
    )


class MediaAsset(HouseholdRecord, Base):
    """Household-owned photograph; origin category is descriptive, not a grant."""
    __tablename__ = "media_assets"
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(16))
    visibility: Mapped[str] = mapped_column(String(16))
    owner_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    audience_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    system_key: Mapped[str | None] = mapped_column(String(32), unique=True)
    thumbnail: Mapped[bytes | None] = mapped_column(LargeBinary())
    image: Mapped[bytes | None] = mapped_column(
        LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"), deferred=True)
    __table_args__ = (
        CheckConstraint("category IN ('item', 'location', 'box')", name="ck_media_category"),
        CheckConstraint("visibility IN ('system', 'household', 'private')", name="ck_media_visibility"),
        CheckConstraint("(visibility = 'private' AND owner_id IS NOT NULL) OR (visibility <> 'private' AND owner_id IS NULL)", name="ck_media_owner"),
        CheckConstraint("(visibility = 'system' AND group_id = '00000000000000000000000000000000') OR (visibility <> 'system' AND group_id <> '00000000000000000000000000000000')", name="ck_media_scope"),
        CheckConstraint("(system_key IS NOT NULL AND visibility = 'system') OR (system_key IS NULL AND image IS NOT NULL AND thumbnail IS NOT NULL)", name="ck_media_content"),
        UniqueConstraint("id", name="uq_media_global_identity"),
        UniqueConstraint("group_id", "id", "audience_id", name="uq_media_asset_audience"),
        CheckConstraint("(visibility = 'private' AND audience_id = owner_id AND audience_id <> '00000000000000000000000000000000') OR (visibility <> 'private' AND audience_id = '00000000000000000000000000000000')", name="ck_media_audience"),
    )


class MediaLink(HouseholdRecord, Base):
    """A reusable asset linked to exactly one real resource; no photo-count cap."""
    __tablename__ = "media_links"
    media_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    asset_group_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    audience_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    item_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    location_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    container_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    position: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (
        ForeignKeyConstraint(["asset_group_id", "media_id", "audience_id"],
            [f"{SCHEMA}.media_assets.group_id", f"{SCHEMA}.media_assets.id", f"{SCHEMA}.media_assets.audience_id"]),
        ForeignKeyConstraint(["group_id", "item_id"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["group_id", "location_id"],
            [f"{SCHEMA}.locations.group_id", f"{SCHEMA}.locations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["group_id", "container_id"],
            [f"{SCHEMA}.containers.group_id", f"{SCHEMA}.containers.id"], ondelete="CASCADE"),
        CheckConstraint("(CASE WHEN item_id IS NULL THEN 0 ELSE 1 END + "
                        "CASE WHEN location_id IS NULL THEN 0 ELSE 1 END + "
                        "CASE WHEN container_id IS NULL THEN 0 ELSE 1 END) = 1", name="ck_media_link_target"),
        CheckConstraint("position > 0", name="ck_media_link_position"),
        CheckConstraint("asset_group_id = group_id OR asset_group_id = '00000000000000000000000000000000'", name="ck_media_link_scope"),
        UniqueConstraint("group_id", "item_id", "media_id", name="uq_item_media"),
        UniqueConstraint("group_id", "location_id", "media_id", name="uq_location_media"),
        UniqueConstraint("group_id", "container_id", "media_id", name="uq_container_media"),
        UniqueConstraint("group_id", "item_id", "audience_id", "position", name="uq_item_media_position"),
        UniqueConstraint("group_id", "location_id", "audience_id", "position", name="uq_location_media_position"),
        UniqueConstraint("group_id", "container_id", "audience_id", "position", name="uq_container_media_position"),
    )


class PackingAddition(HouseholdRecord, Base):
    """Historical confirmed stock action, visible only to its packing account."""
    __tablename__ = "packing_additions"
    account_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    session_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    container_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    item_name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(16))
    _quantity: Mapped[Decimal] = mapped_column("quantity", ExactQuantityColumn())
    quantity = _unit_amount_property("_quantity")
    quantity_unit: Mapped[str] = mapped_column(String(5), server_default=text("'count'"), nullable=False)
    measured_contract: Mapped[int | None] = mapped_column(Integer)
    occurred_at_ms: Mapped[int] = mapped_column(BigInteger)
    source_before: Mapped[dict | None] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    undone_at_ms: Mapped[int | None] = mapped_column(BigInteger)
    __table_args__ = (
        CheckConstraint("(((LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116) AND measured_contract IS NULL) OR (((LENGTH(quantity_unit) = 1 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 103) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 76) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 109)) AND measured_contract IS NOT NULL AND measured_contract = 2))", name="ck_packing_additions_quantity_mode"),
        ForeignKeyConstraint(["group_id", "measured_contract"],
            [f"{SCHEMA}.quantity_household_modes.group_id", f"{SCHEMA}.quantity_household_modes.minimum_contract"],
            name="fk_packing_measured_contract"),
        CheckConstraint("(quantity_unit <> 'count' OR (quantity = FLOOR(quantity) AND quantity <= 2147483647))", name="ck_packing_additions_count_range"),
        CheckConstraint("kind IN ('acquire', 'transfer', 'transfer_out')", name="ck_packing_addition_kind"),
        CheckConstraint("quantity > 0", name="ck_packing_addition_quantity"),
        Index("packing_addition_session_idx", "group_id", "account_id", "session_id", "occurred_at_ms", "id"),
    )



# Dormant costing schema. No application writer or cost-aware admission.
class CostHouseholdMode(Base):
    __tablename__ = "cost_household_modes"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    minimum_contract: Mapped[int] = mapped_column(Integer, nullable=False)
    __table_args__ = (CheckConstraint("minimum_contract = 1", name="ck_cost_contract"),)


class StockAcquisition(Base):
    """Immutable original acquired quantity and total, not live stock."""
    __tablename__ = "stock_acquisitions"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    lot_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    quantity: Mapped[Decimal] = mapped_column(ExactQuantityColumn())
    quantity_unit: Mapped[str] = mapped_column(String(5))
    purchase_date: Mapped[date | None] = mapped_column(Date)
    store: Mapped[str | None] = mapped_column(String(200))
    reference: Mapped[str | None] = mapped_column(String(200))
    amount: Mapped[Decimal | None] = mapped_column(ExactMoneyColumn(16))
    currency: Mapped[str | None] = mapped_column(String(3))
    __table_args__ = (
        ForeignKeyConstraint(["group_id"], [f"{SCHEMA}.cost_household_modes.group_id"],
                             name="fk_acquisition_cost_mode"),
        ForeignKeyConstraint(["group_id", "item_id", "lot_id"],
            [f"{SCHEMA}.stock_lots.group_id", f"{SCHEMA}.stock_lots.item_id", f"{SCHEMA}.stock_lots.id"],
            name="fk_acquisition_lot"),
        ForeignKeyConstraint(["group_id", "item_id", "quantity_unit"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id", f"{SCHEMA}.catalogue_items.quantity_unit"],
            name="fk_acquisition_basis"),
        CheckConstraint("quantity > 0 AND (quantity_unit <> 'count' OR (quantity = FLOOR(quantity) AND quantity <= 2147483647))", name="ck_acquisition_quantity"),
        CheckConstraint("(amount IS NULL AND currency IS NULL) OR (amount IS NOT NULL AND currency IS NOT NULL AND amount >= 0 AND (LENGTH(currency) = 3 AND ASCII(SUBSTRING(currency, 1, 1)) BETWEEN 65 AND 90 AND ASCII(SUBSTRING(currency, 2, 1)) BETWEEN 65 AND 90 AND ASCII(SUBSTRING(currency, 3, 1)) BETWEEN 65 AND 90))", name="ck_acquisition_money"),
    )


class PlacementCostState(Base):
    """Optional remaining cost state; absence on existing stock is unknown."""
    __tablename__ = "placement_cost_states"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    placement_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    incomplete: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        ForeignKeyConstraint(["group_id"], [f"{SCHEMA}.cost_household_modes.group_id"],
                             name="fk_placement_cost_mode"),
        ForeignKeyConstraint(["group_id", "placement_id"],
            [f"{SCHEMA}.placements.group_id", f"{SCHEMA}.placements.id"], name="fk_cost_placement"),
        CheckConstraint("incomplete IN (0, 1)", name="ck_placement_cost_complete"),
    )


class PlacementCostComponent(Base):
    """Remaining known amount in one explicit currency; no quantity column."""
    __tablename__ = "placement_cost_components"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    placement_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    amount: Mapped[Decimal] = mapped_column(ExactMoneyColumn())
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "placement_id"],
            [f"{SCHEMA}.placement_cost_states.group_id", f"{SCHEMA}.placement_cost_states.placement_id"],
            name="fk_cost_component_state"),
        CheckConstraint("LENGTH(currency) = 3 AND ASCII(SUBSTRING(currency, 1, 1)) BETWEEN 65 AND 90 AND ASCII(SUBSTRING(currency, 2, 1)) BETWEEN 65 AND 90 AND ASCII(SUBSTRING(currency, 3, 1)) BETWEEN 65 AND 90", name="ck_cost_component_currency"),
        CheckConstraint("amount >= 0", name="ck_cost_component_amount"),
    )


class MaterialCostOperation(HouseholdRecord, Base):
    """Append-only internal cost operation header, not a replay receipt."""
    __tablename__ = "material_cost_operations"
    actor_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    kind: Mapped[str] = mapped_column(String(32))
    policy: Mapped[str] = mapped_column(String(32))
    occurred_at_ms: Mapped[int] = mapped_column(BigInteger)
    __table_args__ = (
        ForeignKeyConstraint(["group_id"], [f"{SCHEMA}.cost_household_modes.group_id"],
                             name="fk_cost_operation_mode"),
        CheckConstraint("kind IN ('consume', 'transfer', 'allocate', 'packing_undo', 'production')", name="ck_cost_operation_kind"),
        CheckConstraint("occurred_at_ms >= 0", name="ck_cost_operation_time"),
        Index("cost_operation_time_idx", "group_id", "occurred_at_ms", "id"),
    )


class MaterialCostDebit(Base):
    """Historical source debit snapshot; never a second live balance."""
    __tablename__ = "material_cost_debits"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    placement_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    item_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    lot_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    source_version: Mapped[int] = mapped_column(Integer)
    remaining_version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "operation_id"],
            [f"{SCHEMA}.material_cost_operations.group_id", f"{SCHEMA}.material_cost_operations.id"],
            name="fk_cost_debit_operation"),
        ForeignKeyConstraint(["group_id", "placement_id"],
            [f"{SCHEMA}.placements.group_id", f"{SCHEMA}.placements.id"],
            name="fk_cost_debit_placement"),
        ForeignKeyConstraint(["group_id", "item_id"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"],
            name="fk_cost_debit_item"),
        ForeignKeyConstraint(["group_id", "item_id", "lot_id"],
            [f"{SCHEMA}.stock_lots.group_id", f"{SCHEMA}.stock_lots.item_id", f"{SCHEMA}.stock_lots.id"],
            name="fk_cost_debit_lot"),
        UniqueConstraint("group_id", "placement_id", "source_version",
                         name="uq_cost_debit_source_version"),
        CheckConstraint("source_version > 0 AND remaining_version > source_version AND remaining_version - source_version = 1",
                        name="ck_cost_debit_versions"),
    )


class MaterialCostDestination(Base):
    """Historical moved value and destination; not a second live balance."""
    __tablename__ = "material_cost_destinations"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    source_placement_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    placement_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    placement_version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "operation_id", "source_placement_id"],
            [f"{SCHEMA}.material_cost_debits.group_id", f"{SCHEMA}.material_cost_debits.operation_id",
             f"{SCHEMA}.material_cost_debits.placement_id"], name="fk_cost_destination_debit"),
        ForeignKeyConstraint(["group_id", "placement_id"],
            [f"{SCHEMA}.placements.group_id", f"{SCHEMA}.placements.id"], name="fk_cost_destination_placement"),
        CheckConstraint("placement_version > 0", name="ck_cost_destination_version"),
    )


class PackingCostAddition(Base):
    """Private immutable cost snapshots for one confirmed packing action."""
    __tablename__ = "packing_cost_additions"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    addition_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    account_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    movement_id: Mapped[UUID | None] = mapped_column(UUID_TYPE)
    snapshot: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "addition_id"],
            [f"{SCHEMA}.packing_additions.group_id", f"{SCHEMA}.packing_additions.id"],
            name="fk_packing_cost_addition"),
        ForeignKeyConstraint(["group_id"], [f"{SCHEMA}.cost_household_modes.group_id"],
                             name="fk_packing_cost_mode"),
        ForeignKeyConstraint(["group_id", "movement_id"],
            [f"{SCHEMA}.material_cost_operations.group_id", f"{SCHEMA}.material_cost_operations.id"],
            name="fk_packing_cost_movement"),
    )


class PackingCostUndo(Base):
    """One immutable compensation linked to its original packing action."""
    __tablename__ = "packing_cost_undos"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    addition_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    account_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    operation_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    snapshot: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "addition_id"],
            [f"{SCHEMA}.packing_cost_additions.group_id", f"{SCHEMA}.packing_cost_additions.addition_id"],
            name="fk_packing_cost_undo_addition"),
        ForeignKeyConstraint(["group_id", "operation_id"],
            [f"{SCHEMA}.material_cost_operations.group_id", f"{SCHEMA}.material_cost_operations.id"],
            name="fk_packing_cost_undo_operation"),
        UniqueConstraint("group_id", "operation_id", name="uq_packing_cost_undo_operation"),
    )


class ProductionCostEvent(Base):
    """Actual combined material cost; event ID is also cost operation ID."""
    __tablename__ = "production_cost_events"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    event_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    total_cost: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "event_id"],
            [f"{SCHEMA}.production_events.group_id", f"{SCHEMA}.production_events.id"],
            name="fk_production_cost_event"),
        ForeignKeyConstraint(["group_id", "event_id"],
            [f"{SCHEMA}.material_cost_operations.group_id", f"{SCHEMA}.material_cost_operations.id"],
            name="fk_production_cost_operation"),
    )


class ProductionCostOutput(Base):
    """Immutable initial allocated cost; live balance belongs to placement."""
    __tablename__ = "production_cost_outputs"
    group_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    lot_id: Mapped[UUID] = mapped_column(UUID_TYPE, primary_key=True)
    event_id: Mapped[UUID] = mapped_column(UUID_TYPE)
    ordinal: Mapped[int] = mapped_column(Integer)
    weight: Mapped[int] = mapped_column(Integer)
    initial_cost: Mapped[dict] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["group_id", "lot_id"],
            [f"{SCHEMA}.production_outputs.group_id", f"{SCHEMA}.production_outputs.lot_id"],
            name="fk_production_cost_output"),
        ForeignKeyConstraint(["group_id", "event_id"],
            [f"{SCHEMA}.production_cost_events.group_id", f"{SCHEMA}.production_cost_events.event_id"],
            name="fk_production_cost_parent"),
        UniqueConstraint("group_id", "event_id", "ordinal", name="uq_production_cost_order"),
        CheckConstraint("ordinal >= 0 AND ordinal < 50", name="ck_production_cost_order"),
        CheckConstraint("weight >= 1 AND weight <= 1000000", name="ck_production_cost_weight"),
    )
