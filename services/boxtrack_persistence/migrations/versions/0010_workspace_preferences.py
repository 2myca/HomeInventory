"""Add personal workspace preferences without changing existing inventory."""
from alembic import op
import sqlalchemy as sa

revision = "0010_workspace_preferences"
down_revision = "0009_recent_views"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
TABLE = "workspace_preferences"


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table(TABLE,
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("account_id", uuid_type, primary_key=True),
        sa.Column("preferences", sa.JSON(), nullable=False), schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        qualified = f"{SCHEMA}.{TABLE}"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
