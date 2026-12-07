"""Add bounded personal recent navigation state."""
from alembic import op
import sqlalchemy as sa

revision = "0009_recent_views"
down_revision = "0008_inventory_activity"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
TABLE = "recent_views"


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table(
        TABLE,
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("account_id", uuid_type, primary_key=True),
        sa.Column("kind", sa.String(32), primary_key=True),
        sa.Column("resource_id", uuid_type, primary_key=True),
        sa.Column("viewed_at_ms", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("kind IN ('container', 'location', 'catalogue')", name="ck_recent_views_kind"),
        schema=SCHEMA,
    )
    op.create_index("recent_views_order_idx", TABLE,
                    ["group_id", "account_id", "kind", "viewed_at_ms"], schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        qualified = f"{SCHEMA}.{TABLE}"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
