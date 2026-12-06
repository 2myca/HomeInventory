"""Persist revocable local sessions without changing existing owner identities."""
from alembic import op
import sqlalchemy as sa

revision = "0002_local_sessions"
down_revision = "0001_local_owner"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_local_auth"


def upgrade():
    op.add_column("local_owner", sa.Column("auth_epoch", sa.BigInteger(), nullable=False,
                                           server_default=sa.text("1")), schema=SCHEMA)
    op.create_check_constraint("ck_local_owner_auth_epoch", "local_owner", "auth_epoch > 0",
                               schema=SCHEMA)
    uuid_type = sa.Uuid(native_uuid=False)
    op.create_table(
        "local_sessions",
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("account_id", uuid_type, nullable=False),
        sa.Column("token_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("auth_epoch", sa.BigInteger(), nullable=False),
        sa.Column("issued_at", sa.BigInteger(), nullable=False),
        sa.Column("last_seen_at", sa.BigInteger(), nullable=False),
        sa.Column("idle_expires_at", sa.BigInteger(), nullable=False),
        sa.Column("absolute_expires_at", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], [f"{SCHEMA}.local_owner.account_id"],
                                ondelete="CASCADE"),
        sa.CheckConstraint("auth_epoch > 0", name="ck_local_session_auth_epoch"),
        sa.CheckConstraint("issued_at <= last_seen_at AND last_seen_at < idle_expires_at "
                           "AND idle_expires_at <= absolute_expires_at", name="ck_local_session_times"),
        schema=SCHEMA,
    )
    op.create_index("local_sessions_owner_idx", "local_sessions", ["account_id"], schema=SCHEMA)


def downgrade():
    raise RuntimeError("Restore a verified local credential backup instead")
