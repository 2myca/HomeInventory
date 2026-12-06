"""Add optional descriptive container metadata without assuming legacy facts."""
from alembic import op
import sqlalchemy as sa

revision = "0007_container_details"
down_revision = "0006_container_versions"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    for name, length in (
        ("container_type", 200),
        ("relative_size", 32),
        ("body_color", 100),
        ("lid_color", 100),
        ("stored_for", 200),
        ("qr_status", 32),
        ("contents_status", 32),
    ):
        op.add_column("containers", sa.Column(name, sa.String(length), nullable=True),
                      schema=SCHEMA)


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
