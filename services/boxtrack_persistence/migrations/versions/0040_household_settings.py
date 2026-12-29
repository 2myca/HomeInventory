"""Household settings: the default currency (#251).

Additive only: one new, empty table. No existing row is read or rewritten.

No backfill. A household without a row reads as CAD at version 1. This database
has no list of households: they would have to be collected from the group_id of
every table, one without records would be missed, and on PostgreSQL forced
row-level security would have to be lifted for it.

The check is on the form of the code only. Which codes are active changes over
time and is checked by the service (currencies.py).
"""
from alembic import op
import sqlalchemy as sa

revision = "0040_household_settings"
down_revision = "0039_segment_detail_changes"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
# As in 0032: ASCII values make the case independent of the database's collation.
CURRENCY = ("LENGTH(default_currency) = 3 AND ASCII(SUBSTRING(default_currency, 1, 1)) BETWEEN 65 AND 90 "
            "AND ASCII(SUBSTRING(default_currency, 2, 1)) BETWEEN 65 AND 90 "
            "AND ASCII(SUBSTRING(default_currency, 3, 1)) BETWEEN 65 AND 90")


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table("household_settings",
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("default_currency", sa.String(3), nullable=False),
        sa.CheckConstraint("version > 0", name="ck_household_settings_version"),
        sa.CheckConstraint(CURRENCY, name="ck_household_default_currency"),
        schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        table = f"{SCHEMA}.household_settings"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
