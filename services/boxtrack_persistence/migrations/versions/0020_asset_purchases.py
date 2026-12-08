"""Stable individual purchase facts, with exact money and calendar dates."""
from alembic import op
import sqlalchemy as sa

revision = "0020_asset_purchases"
down_revision = "0019_individual_assets"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table("asset_purchases",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("id", uuid, primary_key=True),
        sa.Column("asset_id", uuid, nullable=False),
        sa.Column("purchase_date", sa.Date(), nullable=True),
        sa.Column("amount", sa.Numeric(16, 4), nullable=True),
        sa.Column("currency", sa.String(3), nullable=True),
        sa.Column("store", sa.Text(), nullable=True),
        sa.Column("warranty_duration", sa.Integer(), nullable=True),
        sa.Column("warranty_unit", sa.String(6), nullable=True),
        sa.UniqueConstraint("group_id", "asset_id", name="uq_asset_purchase"),
        sa.ForeignKeyConstraint(["group_id", "asset_id"],
                                [f"{SCHEMA}.individual_assets.group_id", f"{SCHEMA}.individual_assets.id"]),
        sa.CheckConstraint("(amount IS NULL AND currency IS NULL) OR (amount IS NOT NULL AND currency IS NOT NULL AND amount >= 0)", name="ck_asset_purchase_amount"),
        sa.CheckConstraint("(warranty_duration IS NULL AND warranty_unit IS NULL) OR (warranty_duration IS NOT NULL AND warranty_unit IS NOT NULL AND warranty_duration BETWEEN 1 AND 10000 AND warranty_unit IN ('days','months','years'))", name="ck_asset_purchase_warranty"),
        schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        table = f"{SCHEMA}.asset_purchases"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
