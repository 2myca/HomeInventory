"""Explicit representative gallery image, no automatic assignment."""
from alembic import op
import sqlalchemy as sa

revision = "0012_location_gallery"
down_revision = "0011_packing_continuations"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("locations", sa.Column("gallery_image_id", sa.String(32), nullable=True),
                  schema="boxtrack_inventory")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
