"""Add explicit personal packing continuation without altering inventory."""
from alembic import op
import sqlalchemy as sa

revision = "0011_packing_continuations"
down_revision = "0010_workspace_preferences"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
TABLE = "packing_continuations"


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table(TABLE,
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("account_id", uuid_type, primary_key=True),
        sa.Column("session_id", uuid_type, nullable=False),
        sa.Column("container_id", uuid_type, nullable=False),
        sa.ForeignKeyConstraint(["group_id", "container_id"],
            [f"{SCHEMA}.containers.group_id", f"{SCHEMA}.containers.id"], ondelete="CASCADE"),
        schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        qualified = f"{SCHEMA}.{TABLE}"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
