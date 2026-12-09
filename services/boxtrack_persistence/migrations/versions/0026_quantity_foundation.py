"""Prepare exact stock columns with a database-enforced count-only gate."""
from alembic import op
import sqlalchemy as sa

revision = "0026_quantity_foundation"
down_revision = "0025_production_events"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"

AMOUNTS = (
    ("placements", "quantity"),
    ("recipe_components", "quantity"),
    ("production_inputs", "quantity"),
    ("production_inputs", "before_quantity"),
    ("production_outputs", "quantity"),
    ("packing_additions", "quantity"),
)


def upgrade():
    op.add_column("catalogue_items",
                  sa.Column("quantity_unit", sa.String(5), nullable=False,
                            server_default=sa.text("'count'")), schema=SCHEMA)
    # Keep the old API safe even if a direct SQL caller attempts to add
    # measured stock. Remove only during a coordinated versioned rollout.
    op.create_check_constraint("ck_catalogue_count_only", "catalogue_items",
                               "quantity_unit = 'count'", schema=SCHEMA)
    for table, column in AMOUNTS:
        op.alter_column(table, column, existing_type=sa.Integer(),
                        type_=sa.Numeric(18, 6), existing_nullable=False,
                        schema=SCHEMA)
        op.create_check_constraint(
            f"ck_{table}_{column}_count_only", table,
            f"{column} = FLOOR({column}) AND {column} <= 2147483647",
            schema=SCHEMA,
        )


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
