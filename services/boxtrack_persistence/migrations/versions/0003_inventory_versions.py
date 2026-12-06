"""Add optimistic versions to catalogue definitions and locations."""
from alembic import op
import sqlalchemy as sa

revision = "0003_inventory_versions"
down_revision = "0002_creation_receipts"
branch_labels = None
depends_on = None

SCHEMA = "boxtrack_inventory"


def upgrade():
    for table in ("locations", "catalogue_items"):
        # A constant default initializes existing rows without bypassing RLS.
        op.add_column(table, sa.Column("version", sa.Integer(), nullable=False,
                                      server_default=sa.text("1")), schema=SCHEMA)
        op.create_check_constraint(f"ck_{table}_version", table, "version > 0", schema=SCHEMA)


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
