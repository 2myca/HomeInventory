"""Persist each placement's authoritative catalogue basis; retain count-only gates."""
from alembic import op
import sqlalchemy as sa

revision = "0029_placement_quantity_basis"
down_revision = "0028_quantity_admission"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    # Constant defaults preserve every existing counted placement, including
    # zero quantity, without cross-household data updates or bypassing RLS.
    op.add_column("placements", sa.Column("quantity_unit", sa.String(5), nullable=False,
                                          server_default=sa.text("'count'")), schema=SCHEMA)
    op.create_unique_constraint("uq_catalogue_quantity_basis", "catalogue_items",
                                ["group_id", "id", "quantity_unit"], schema=SCHEMA)
    op.create_foreign_key("fk_placement_quantity_basis", "placements", "catalogue_items",
                          ["group_id", "item_id", "quantity_unit"], ["group_id", "id", "quantity_unit"],
                          source_schema=SCHEMA, referent_schema=SCHEMA)
    op.create_check_constraint("ck_placements_unit_count_only", "placements",
                               "quantity_unit = 'count'", schema=SCHEMA)


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
