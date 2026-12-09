"""Frozen purchase-specific warranty terms, no automatic association."""
from alembic import op
import sqlalchemy as sa

revision = "0022_warranty_snapshots"
down_revision = "0021_warranty_policies"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
TABLE = "purchase_warranty_snapshots"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table(TABLE,
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("purchase_id", uuid, primary_key=True),
        sa.Column("policy_id", uuid, nullable=False),
        sa.Column("policy_version", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("mode", sa.String(6), nullable=False),
        sa.Column("fixed_duration", sa.Integer(), nullable=True),
        sa.Column("fixed_unit", sa.String(6), nullable=True),
        sa.Column("cap_duration", sa.Integer(), nullable=True),
        sa.Column("cap_unit", sa.String(6), nullable=True),
        sa.Column("cap_basis", sa.String(10), nullable=True),
        sa.ForeignKeyConstraint(["group_id", "purchase_id"], [f"{SCHEMA}.asset_purchases.group_id", f"{SCHEMA}.asset_purchases.id"], name="fk_warranty_snapshot_purchase"),
        sa.ForeignKeyConstraint(["group_id", "policy_id"], [f"{SCHEMA}.warranty_policies.group_id", f"{SCHEMA}.warranty_policies.id"], name="fk_warranty_snapshot_policy"),
        sa.CheckConstraint("policy_version > 0", name="ck_warranty_snapshot_version"),
        sa.CheckConstraint("(mode = 'double' AND fixed_duration IS NULL AND fixed_unit IS NULL) OR (mode = 'fixed' AND fixed_duration IS NOT NULL AND fixed_unit IS NOT NULL AND fixed_duration BETWEEN 1 AND 10000 AND fixed_unit IN ('days','months','years'))", name="ck_warranty_snapshot_fixed"),
        sa.CheckConstraint("(cap_duration IS NULL AND cap_unit IS NULL AND cap_basis IS NULL) OR (cap_duration IS NOT NULL AND cap_unit IS NOT NULL AND cap_basis IS NOT NULL AND cap_duration BETWEEN 1 AND 10000 AND cap_unit IN ('days','months','years') AND cap_basis IN ('total','additional'))", name="ck_warranty_snapshot_cap"),
        schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        table = f"{SCHEMA}.{TABLE}"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
