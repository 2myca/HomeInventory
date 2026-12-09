"""Add optional shared lot facts and independent stock purpose; no backfill."""
from alembic import op
import sqlalchemy as sa

revision = "0023_stock_lots"
down_revision = "0022_warranty_snapshots"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table("stock_lots",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("id", uuid, primary_key=True),
        sa.Column("item_id", uuid, nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("batch_code", sa.String(200), nullable=True),
        sa.Column("produced_on", sa.Date(), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.UniqueConstraint("group_id", "item_id", "id", name="uq_stock_lot_item"),
        sa.ForeignKeyConstraint(["group_id", "item_id"], [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]),
        sa.CheckConstraint("version > 0", name="ck_stock_lot_version"),
        sa.CheckConstraint("produced_on IS NULL OR expires_on IS NULL OR produced_on <= expires_on", name="ck_stock_lot_dates"),
        schema=SCHEMA)
    op.add_column("placements", sa.Column("lot_id", uuid, nullable=True), schema=SCHEMA)
    op.add_column("placements", sa.Column("purpose", sa.String(12), nullable=True), schema=SCHEMA)
    op.create_foreign_key("fk_placement_lot", "placements", "stock_lots",
                         ["group_id", "item_id", "lot_id"], ["group_id", "item_id", "id"],
                         source_schema=SCHEMA, referent_schema=SCHEMA)
    op.create_check_constraint("ck_placement_asset_or_lot", "placements",
                               "asset_id IS NULL OR lot_id IS NULL", schema=SCHEMA)
    op.create_check_constraint("ck_placement_purpose", "placements",
                               "purpose IS NULL OR purpose IN ('household','sale')", schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        table = f"{SCHEMA}.stock_lots"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
