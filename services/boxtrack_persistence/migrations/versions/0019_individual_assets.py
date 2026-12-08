"""Optional stable asset identity; never backfill from ambiguous legacy rows."""
from alembic import op
import sqlalchemy as sa

revision = "0019_individual_assets"
down_revision = "0018_catalogue_text"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table("individual_assets",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("id", uuid, primary_key=True),
        sa.Column("item_id", uuid, nullable=False),
        sa.Column("serial_number", sa.Text(), nullable=True),
        sa.Column("model_number", sa.Text(), nullable=True),
        sa.UniqueConstraint("group_id", "item_id", "id", name="uq_asset_item_identity"),
        sa.ForeignKeyConstraint(["group_id", "item_id"],
                                [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]),
        schema=SCHEMA)
    op.add_column("placements", sa.Column("asset_id", uuid, nullable=True), schema=SCHEMA)
    op.create_unique_constraint("uq_placement_asset", "placements", ["group_id", "asset_id"], schema=SCHEMA)
    op.create_foreign_key("fk_placement_asset", "placements", "individual_assets",
                         ["group_id", "item_id", "asset_id"], ["group_id", "item_id", "id"],
                         source_schema=SCHEMA, referent_schema=SCHEMA)
    op.create_check_constraint("ck_placement_asset_quantity", "placements",
                               "asset_id IS NULL OR quantity = 1", schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        table = f"{SCHEMA}.individual_assets"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
