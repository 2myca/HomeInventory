"""Add ordinary inventory activity without inventing historical events."""
from alembic import op
import sqlalchemy as sa

revision = "0008_inventory_activity"
down_revision = "0007_container_details"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
TABLE = "inventory_activity"


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table(
        TABLE,
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("actor_id", uuid_type, nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("subject_type", sa.String(32), nullable=False),
        sa.Column("subject_id", uuid_type, nullable=False),
        sa.Column("occurred_at_ms", sa.BigInteger(), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        schema=SCHEMA,
    )
    op.create_index("activity_group_time_idx", TABLE,
                    ["group_id", "occurred_at_ms", "id"], schema=SCHEMA)
    op.create_index("activity_subject_time_idx", TABLE,
                    ["group_id", "subject_type", "subject_id", "occurred_at_ms", "id"],
                    schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        qualified = f"{SCHEMA}.{TABLE}"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
