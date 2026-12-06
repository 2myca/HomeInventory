"""Version existing containers without changing their number or location."""
from alembic import op
import sqlalchemy as sa

revision = "0006_container_versions"
down_revision = "0005_placement_versions"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    op.add_column("containers", sa.Column("version", sa.Integer(), nullable=False,
                                          server_default=sa.text("1")), schema=SCHEMA)
    op.create_check_constraint("ck_containers_version", "containers", "version > 0", schema=SCHEMA)


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
