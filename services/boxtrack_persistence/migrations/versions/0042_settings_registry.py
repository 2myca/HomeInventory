"""Settings registry: types and values at three levels (#274).

setting_types mirrors the declarations in setting_types.py, which
migrate.upgrade copies after every upgrade. It belongs to the instance and says
nothing about anyone, so it has no group_id and no row-level security.

setting_values holds one setting at one level. A global row has the zero UUID as
household and scope, as the system artwork of 0015. A household row has the
household twice, a user row the household and the account. A row whose value is
SQL NULL says nothing; it only keeps its version. JSON has a null of its own, which
is not SQL NULL and would pass for a value. No setting can hold it, so it is refused.

The two settings of household_settings (0040, 0041) move here, with the version
that their row had. The columns are then dropped: a second copy would go stale
without anyone noticing, and an old server that still runs fails instead of
writing where nobody reads. household_settings stays as the version of the
household's settings document, which counts one change of two settings once.

A household without a row gets none. It has never changed its settings, and it
still reads as the defaults at version 1.

On MariaDB each table change is final at once, so the columns are dropped last,
after every copied value has been read back and compared.
"""
from uuid import UUID

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision = "0042_settings_registry"
down_revision = "0041_barcode_lookup"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
NOBODY = UUID(int=0)

# As declared when this migration was written. Values refer to them.
TYPES = (
    dict(key="household.currency", value_type="currency", constraints={}, default_value="CAD",
         allowed_levels=["global", "household"], lockable=False, tab="household", group_name="money", position=10,
         label_key="settings.household.currency.label", description_key="settings.household.currency.description"),
    dict(key="lookup.online", value_type="bool", constraints={}, default_value=True,
         allowed_levels=["global", "household"], lockable=True, tab="household", group_name="barcodes", position=20,
         label_key="settings.lookup.online.label", description_key="settings.lookup.online.description"),
)


def _ascii(length):
    return sa.String(length).with_variant(
        mysql.VARCHAR(length, charset="ascii", collation="ascii_bin"), "mysql", "mariadb")


def _move_household_settings(types, values, settings):
    """Copy both settings of every household that has a row, or stop the migration."""
    connection = op.get_bind()
    postgres = connection.dialect.name == "postgresql"
    connection.execute(types.insert(), list(TYPES))
    # Forced RLS hides every household from the table owner too. As in 0038,
    # lift it only inside this transaction; PostgreSQL DDL is transactional.
    if postgres:
        op.execute(f"ALTER TABLE {SCHEMA}.household_settings NO FORCE ROW LEVEL SECURITY")
    expected = {}
    for row in connection.execute(sa.select(settings)):
        expected["household.currency", row.group_id] = (row.default_currency, row.version)
        expected["lookup.online", row.group_id] = (row.online_lookup, row.version)
    if postgres:
        op.execute(f"ALTER TABLE {SCHEMA}.household_settings FORCE ROW LEVEL SECURITY")
    if expected:
        connection.execute(values.insert(), [
            {"type_key": key, "level": "household", "group_id": group, "scope_id": group,
             "value": value, "locked": False, "version": version} for (key, group), (value, version) in expected.items()])
    copied = {(row.type_key, row.group_id): (row.value, row.version) for row in connection.execute(sa.select(values))}
    if copied != expected:
        raise RuntimeError("Household settings were not copied exactly; restore the verified backup")


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    postgres = op.get_bind().dialect.name == "postgresql"
    nobody = f"'{NOBODY}'" if postgres else f"'{NOBODY.hex}'"
    no_json_null = "json_typeof(value) <> 'null'" if postgres else "JSON_TYPE(value) <> 'NULL'"
    types = op.create_table("setting_types",
        sa.Column("key", _ascii(64), primary_key=True),
        sa.Column("value_type", _ascii(16), nullable=False),
        sa.Column("constraints", sa.JSON(), nullable=False),
        sa.Column("default_value", sa.JSON(), nullable=False),
        sa.Column("allowed_levels", sa.JSON(), nullable=False),
        sa.Column("lockable", sa.Boolean(), nullable=False),
        sa.Column("tab", _ascii(32), nullable=False),
        sa.Column("group_name", _ascii(32), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("label_key", _ascii(128), nullable=False),
        sa.Column("description_key", _ascii(128), nullable=False),
        sa.CheckConstraint("value_type IN ('bool','string','enum','number','currency')", name="ck_setting_type_value_type"),
        schema=SCHEMA)
    values = op.create_table("setting_values",
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("scope_id", uuid_type, primary_key=True),
        sa.Column("level", _ascii(16), primary_key=True),
        sa.Column("type_key", _ascii(64), primary_key=True),
        sa.Column("value", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("locked", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        # Null: moved from household_settings or saved by an operator, so no account is known.
        sa.Column("updated_by", uuid_type, nullable=True),
        sa.Column("updated_at_ms", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["type_key"], [f"{SCHEMA}.setting_types.key"], name="fk_setting_value_type"),
        sa.CheckConstraint(f"(level = 'global' AND group_id = {nobody} AND scope_id = {nobody}) "
                           f"OR (level = 'household' AND group_id <> {nobody} AND scope_id = group_id) "
                           f"OR (level = 'user' AND group_id <> {nobody} AND scope_id <> {nobody})",
                           name="ck_setting_value_scope"),
        sa.CheckConstraint("version > 0", name="ck_setting_value_version"),
        sa.CheckConstraint("NOT locked OR value IS NOT NULL", name="ck_setting_value_lock"),
        sa.CheckConstraint(no_json_null, name="ck_setting_value_json_null"),  # unknown, so allowed, for SQL NULL
        schema=SCHEMA)
    _move_household_settings(types, values, sa.table("household_settings",
        sa.column("group_id", uuid_type), sa.column("version", sa.Integer()),
        sa.column("default_currency", sa.String(3)), sa.column("online_lookup", sa.Boolean()), schema=SCHEMA))

    if postgres:
        table = f"{SCHEMA}.setting_values"
        household = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        account = "scope_id = nullif(current_setting('boxtrack.settings_account_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        for name, scope in (("household_scope", f"level = 'household' AND {household}"),
                            ("account_scope", f"level = 'user' AND {household} AND {account}"),
                            ("global_admin", "level = 'global' AND current_setting('boxtrack.settings_admin', true) = 'on'")):
            op.execute(f"CREATE POLICY {name} ON {table} USING ({scope}) WITH CHECK ({scope})")
        op.execute(f"CREATE POLICY global_read ON {table} FOR SELECT USING (level = 'global')")
        # The export and import of one household read the values of all its accounts.
        op.execute(f"CREATE POLICY household_transfer ON {table} FOR SELECT USING "
                   f"(level = 'user' AND {household} AND current_setting('boxtrack.settings_transfer', true) = 'on')")

    op.drop_constraint("ck_household_default_currency", "household_settings", schema=SCHEMA, type_="check")
    op.drop_column("household_settings", "default_currency", schema=SCHEMA)
    op.drop_column("household_settings", "online_lookup", schema=SCHEMA)


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
