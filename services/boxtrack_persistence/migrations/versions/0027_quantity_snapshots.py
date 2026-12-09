"""Preserve canonical quantity basis in immutable historical snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "0027_quantity_snapshots"
down_revision = "0026_quantity_foundation"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
TABLES = ("recipe_components", "production_inputs", "production_outputs", "packing_additions")


def upgrade():
    for table in TABLES:
        op.add_column(table, sa.Column("quantity_unit", sa.String(5), nullable=False,
                                      server_default=sa.text("'count'")), schema=SCHEMA)
        op.create_check_constraint(f"ck_{table}_unit_count_only", table,
                                   "quantity_unit = 'count'", schema=SCHEMA)


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
