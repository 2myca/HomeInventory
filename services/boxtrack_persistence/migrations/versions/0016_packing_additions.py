"""Personal packing additions; do not rewrite existing inventory or receipts."""
from alembic import op
import sqlalchemy as sa

revision = "0016_packing_additions"
down_revision = "0015_shared_media"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
TABLE = "packing_additions"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table(TABLE,
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("id", uuid, primary_key=True),
        sa.Column("account_id", uuid, nullable=False),
        sa.Column("session_id", uuid, nullable=False),
        sa.Column("container_id", uuid, nullable=False),
        sa.Column("item_id", uuid, nullable=False),
        sa.Column("item_name", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("occurred_at_ms", sa.BigInteger(), nullable=False),
        sa.Column("source_before", sa.JSON(), nullable=True),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.CheckConstraint("kind IN ('acquire', 'transfer')", name="ck_packing_addition_kind"),
        sa.CheckConstraint("quantity > 0", name="ck_packing_addition_quantity"),
        schema=SCHEMA)
    op.create_index("packing_addition_session_idx", TABLE,
                    ["group_id", "account_id", "session_id", "occurred_at_ms", "id"], schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        qualified = f"{SCHEMA}.{TABLE}"
        scope = ("group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid "
                 "AND account_id = nullif(current_setting('boxtrack.packing_account_id', true), '')::uuid")
        op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY packing_account_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
