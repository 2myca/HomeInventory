"""Add optimistic versions to existing counted-stock placements."""
from alembic import op
import sqlalchemy as sa

revision = "0005_placement_versions"
down_revision = "0004_container_numbers"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    op.add_column("placements", sa.Column("version", sa.Integer(), nullable=False,
                                          server_default=sa.text("1")), schema=SCHEMA)
    op.create_check_constraint("ck_placements_version", "placements", "version > 0", schema=SCHEMA)


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
