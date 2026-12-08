"""Retain original packing receipts and record a successful reversal."""
from alembic import op
import sqlalchemy as sa

revision = "0017_packing_undo"
down_revision = "0016_packing_additions"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("packing_additions", sa.Column("undone_at_ms", sa.BigInteger(), nullable=True),
                  schema="boxtrack_inventory")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
