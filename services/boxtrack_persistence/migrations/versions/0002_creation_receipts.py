"""Add transactional creation receipts without changing existing inventory."""
from alembic import op
import sqlalchemy as sa

revision = "0002_creation_receipts"
down_revision = "0001_inventory"
branch_labels = None
depends_on = None

SCHEMA = "boxtrack_inventory"
TABLE = "creation_receipts"


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table(
        TABLE,
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("account_id", uuid_type, primary_key=True),
        sa.Column("operation", sa.String(32), primary_key=True),
        sa.Column("key_digest", sa.String(64), primary_key=True),
        sa.Column("payload_digest", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.BigInteger(), nullable=False),
        sa.Column("response", sa.JSON(none_as_null=True), nullable=True),
        schema=SCHEMA,
    )
    op.create_index("creation_receipts_expiry_idx", TABLE, ["group_id", "expires_at"], schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        qualified = f"{SCHEMA}.{TABLE}"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
