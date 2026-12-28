"""Type details, several barcodes per Type, segment values (Phase 6a, #178).

Additive only. No existing row, version, count or receipt is rewritten.

* type_detail_definitions: which details a Type has. Archived, never deleted.
* placement_detail_values: one typed value per segment and definition. The
  composite foreign keys carry the Type and the kind, so the database rejects
  a value for another Type's definition or of another kind.
* type_barcodes: backfilled from catalogue_items.upc with the rule the exact
  barcode reads already use (1 to 64 ASCII digits, no trimming, leading zeros
  kept). Any other text was never found by those reads and stays only in upc.
* catalogue_items.default_warranty_*: prefill for a later purchase, not a fact
  about one.
* placements.purchased_on / purchase_store: record-only details of every Type.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql, postgresql

revision = "0038_type_details"
down_revision = "0037_packing_sessions"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"

KINDS = "'short_text','long_text','number','choice_single','choice_multi','date','yes_no'"
# Exactly the value column of its kind is set. Text columns hold a choice_single
# option key; choice_keys holds the JSON array of a choice_multi's option keys.
VALUE_COLUMNS = {
    "text_value": "'short_text','long_text','choice_single'", "number_value": "'number'",
    "date_value": "'date'", "bool_value": "'yes_no'", "choice_keys": "'choice_multi'",
}
# A valid, non-empty JSON array. Unique keys, their order and whether they are
# options of the definition stay in the service layer. CASE, because PostgreSQL
# may evaluate both sides of AND and an array length of a non-array is an error;
# JSON_VALID first, because MariaDB's JSON_TYPE of invalid text is NULL, which a
# check would let through.
CHOICE_SET = {
    "postgresql": "choice_keys IS NULL OR CASE WHEN jsonb_typeof(choice_keys) = 'array' "
                  "THEN jsonb_array_length(choice_keys) > 0 ELSE false END",
    "mariadb": "choice_keys IS NULL OR (JSON_VALID(choice_keys) AND JSON_TYPE(choice_keys) = 'ARRAY' "
               "AND JSON_LENGTH(choice_keys) > 0)",
}
BARCODE = ("LENGTH({0}) BETWEEN 1 AND 64 "
           "AND LENGTH(REGEXP_REPLACE({0}, '[^0-9]', '')) = LENGTH({0})")


def _ascii(length):
    """Case-sensitive on both engines; MariaDB's default collation is not."""
    return sa.String(length).with_variant(
        mysql.VARCHAR(length, charset="ascii", collation="ascii_bin"), "mysql", "mariadb")


def _household_rls(table):
    if op.get_bind().dialect.name != "postgresql":
        return
    qualified = f"{SCHEMA}.{table}"
    scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
    op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def _backfill_barcodes():
    """Copy every household's scannable upc, or stop the migration."""
    connection = op.get_bind()
    postgres = connection.dialect.name == "postgresql"
    # Forced RLS hides every household from the table owner too. As in 0015,
    # lift it only inside this transaction; PostgreSQL DDL is transactional.
    if postgres:
        op.execute(f"ALTER TABLE {SCHEMA}.catalogue_items NO FORCE ROW LEVEL SECURITY")
    scannable = "upc IS NOT NULL AND " + BARCODE.format("upc")
    expected = connection.execute(sa.text(
        f"SELECT COUNT(*) FROM {SCHEMA}.catalogue_items WHERE {scannable}")).scalar_one()
    connection.execute(sa.text(
        f"INSERT INTO {SCHEMA}.type_barcodes (group_id, type_id, code, position) "
        f"SELECT group_id, id, upc, 0 FROM {SCHEMA}.catalogue_items WHERE {scannable}"))
    copied = connection.execute(sa.text(f"SELECT COUNT(*) FROM {SCHEMA}.type_barcodes")).scalar_one()
    if postgres:
        op.execute(f"ALTER TABLE {SCHEMA}.catalogue_items FORCE ROW LEVEL SECURITY")
    if copied != expected:
        raise RuntimeError("Barcode backfill count mismatch; restore the verified backup")


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    types = [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]
    # `key` is reserved in MariaDB, so its check is an expression that quotes it.
    key = sa.column("key")

    op.create_table("type_detail_definitions",
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("type_id", uuid_type, nullable=False),
        sa.Column("key", _ascii(64), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("kind", _ascii(16), nullable=False),
        sa.Column("unit", sa.String(20), nullable=True),
        sa.Column("options", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("splits_display", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("archived_at_ms", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["group_id", "type_id"], types, name="fk_type_detail_type"),
        sa.UniqueConstraint("group_id", "type_id", "key", name="uq_type_detail_key"),
        # Referenced by values, so a value always matches its definition's Type and kind.
        sa.UniqueConstraint("group_id", "type_id", "id", "kind", name="uq_type_detail_identity"),
        sa.CheckConstraint("version > 0", name="ck_type_detail_version"),
        sa.CheckConstraint(sa.and_(sa.func.length(key) >= 1,
            sa.func.length(sa.func.regexp_replace(key, "[^a-z0-9_]", "")) == sa.func.length(key)),
            name="ck_type_detail_key"),
        sa.CheckConstraint("LENGTH(label) > 0", name="ck_type_detail_label"),
        sa.CheckConstraint(f"kind IN ({KINDS})", name="ck_type_detail_kind"),
        sa.CheckConstraint("unit IS NULL OR (kind = 'number' AND LENGTH(unit) > 0)", name="ck_type_detail_unit"),
        sa.CheckConstraint("(kind IN ('choice_single','choice_multi') AND options IS NOT NULL) "
                           "OR (kind NOT IN ('choice_single','choice_multi') AND options IS NULL)",
                           name="ck_type_detail_options"),
        sa.CheckConstraint("kind <> 'long_text' OR NOT splits_display", name="ck_type_detail_splits"),
        sa.CheckConstraint("position >= 0", name="ck_type_detail_position"),
        sa.CheckConstraint("archived_at_ms IS NULL OR archived_at_ms >= 0", name="ck_type_detail_archived"),
        schema=SCHEMA)
    _household_rls("type_detail_definitions")

    op.add_column("placements", sa.Column("purchased_on", sa.Date(), nullable=True), schema=SCHEMA)
    op.add_column("placements", sa.Column("purchase_store", sa.String(200), nullable=True), schema=SCHEMA)
    op.create_check_constraint("ck_placement_purchase_store", "placements",
                               "purchase_store IS NULL OR LENGTH(purchase_store) > 0", schema=SCHEMA)
    op.create_unique_constraint("uq_placement_item_identity", "placements",
                                ["group_id", "item_id", "id"], schema=SCHEMA)

    op.create_table("placement_detail_values",
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("placement_id", uuid_type, primary_key=True),
        sa.Column("definition_id", uuid_type, primary_key=True),
        sa.Column("type_id", uuid_type, nullable=False),
        sa.Column("kind", _ascii(16), nullable=False),
        sa.Column("text_value", sa.Text(), nullable=True),
        sa.Column("number_value", sa.Numeric(18, 6), nullable=True),
        sa.Column("date_value", sa.Date(), nullable=True),
        sa.Column("bool_value", sa.Boolean(), nullable=True),
        sa.Column("choice_keys", sa.JSON(none_as_null=True).with_variant(
            postgresql.JSONB(none_as_null=True), "postgresql"), nullable=True),
        # No cascade: neither a definition nor a segment that has values can be
        # deleted by accident. Definitions are archived; Undo removes values itself.
        sa.ForeignKeyConstraint(["group_id", "type_id", "placement_id"],
            [f"{SCHEMA}.placements.group_id", f"{SCHEMA}.placements.item_id", f"{SCHEMA}.placements.id"],
            name="fk_detail_value_placement"),
        sa.ForeignKeyConstraint(["group_id", "type_id", "definition_id", "kind"],
            [f"{SCHEMA}.type_detail_definitions.{name}" for name in ("group_id", "type_id", "id", "kind")],
            name="fk_detail_value_definition"),
        *[sa.CheckConstraint(f"({column} IS NOT NULL AND kind IN ({kinds})) "
                             f"OR ({column} IS NULL AND kind NOT IN ({kinds}))",
                             name=f"ck_detail_{column}") for column, kinds in VALUE_COLUMNS.items()],
        sa.CheckConstraint("text_value IS NULL OR (CHAR_LENGTH(text_value) >= 1 AND CHAR_LENGTH(text_value) <= "
                           "CASE kind WHEN 'long_text' THEN 2000 WHEN 'choice_single' THEN 64 ELSE 200 END)",
                           name="ck_detail_text_length"),
        # Nothing chosen is "not recorded": no row, never an empty array.
        sa.CheckConstraint(CHOICE_SET["postgresql" if op.get_bind().dialect.name == "postgresql" else "mariadb"],
                           name="ck_detail_choice_set"),
        schema=SCHEMA)
    _household_rls("placement_detail_values")

    op.add_column("catalogue_items", sa.Column("default_warranty_duration", sa.Integer(), nullable=True), schema=SCHEMA)
    op.add_column("catalogue_items", sa.Column("default_warranty_unit", sa.String(6), nullable=True), schema=SCHEMA)
    op.create_check_constraint("ck_catalogue_default_warranty", "catalogue_items",
        "(default_warranty_duration IS NULL AND default_warranty_unit IS NULL) OR "
        "(default_warranty_duration IS NOT NULL AND default_warranty_unit IS NOT NULL "
        "AND default_warranty_duration BETWEEN 1 AND 10000 "
        "AND default_warranty_unit IN ('days','months','years'))", schema=SCHEMA)

    op.create_table("type_barcodes",
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("type_id", uuid_type, primary_key=True),
        sa.Column("code", _ascii(64), primary_key=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "type_id"], types, name="fk_type_barcode_type", ondelete="CASCADE"),
        sa.CheckConstraint(BARCODE.format("code"), name="ck_type_barcode_code"),
        sa.CheckConstraint("position >= 0", name="ck_type_barcode_position"),
        schema=SCHEMA)
    # Not unique: a barcode may identify several Types in one household.
    op.create_index("type_barcodes_code_idx", "type_barcodes", ["group_id", "code"], schema=SCHEMA)
    _backfill_barcodes()
    _household_rls("type_barcodes")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
