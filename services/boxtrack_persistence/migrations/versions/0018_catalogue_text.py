"""Add optional ordinary catalogue text; no inference from legacy metadata."""
from alembic import op
import sqlalchemy as sa

revision = "0018_catalogue_text"
down_revision = "0017_packing_undo"
branch_labels = None
depends_on = None


def upgrade():
    for name in ("description", "notes"):
        op.add_column("catalogue_items", sa.Column(name, sa.Text(), nullable=True),
                      schema="boxtrack_inventory")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
