"""Add location custom image bytes; preserve existing data and artwork."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMBLOB

revision = "0013_custom_location_image"
down_revision = "0012_location_gallery"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("locations", sa.Column("custom_image",
        sa.LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"),
        nullable=True), schema="boxtrack_inventory")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
