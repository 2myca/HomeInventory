"""Seed one installation-wide login budget, even before owner provisioning."""
from alembic import op
import sqlalchemy as sa

revision = "0003_login_budget"
down_revision = "0002_local_sessions"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_local_auth"


def upgrade():
    table = op.create_table(
        "login_budget",
        sa.Column("singleton", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("window_started_at", sa.BigInteger(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.CheckConstraint("singleton = 1", name="ck_login_budget_singleton"),
        sa.CheckConstraint("attempts >= 0", name="ck_login_budget_attempts"),
        schema=SCHEMA,
    )
    op.bulk_insert(table, [{"singleton": 1, "window_started_at": 0, "attempts": 0}])


def downgrade():
    raise RuntimeError("Restore a verified local credential backup instead")
