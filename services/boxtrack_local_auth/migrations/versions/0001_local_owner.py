"""Create a separate HA-local owner credential table; no default account."""
from alembic import op
import sqlalchemy as sa

revision = "0001_local_owner"
down_revision = None
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_local_auth"


def upgrade():
    op.create_table(
        "local_owner",
        sa.Column("singleton", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("account_id", sa.Uuid(native_uuid=False), nullable=False, unique=True),
        sa.Column("group_id", sa.Uuid(native_uuid=False), nullable=False),
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.CheckConstraint("singleton = 1", name="ck_local_owner_singleton"),
        schema=SCHEMA,
    )


def downgrade():
    raise RuntimeError("Restore a verified local credential backup instead")
