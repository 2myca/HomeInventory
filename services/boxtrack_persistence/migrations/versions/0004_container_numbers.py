"""Add explicit household number allocation state, without renumbering boxes."""
from alembic import op
import sqlalchemy as sa

revision = "0004_container_numbers"
down_revision = "0003_inventory_versions"
branch_labels = None
depends_on = None

SCHEMA = "boxtrack_inventory"
TABLE = "container_number_sequences"


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table(
        TABLE,
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("next_number", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("next_number >= 1 AND next_number <= 2147483648",
                           name="ck_container_number_sequence_range"),
        schema=SCHEMA,
    )
    if op.get_bind().dialect.name == "postgresql":
        qualified = f"{SCHEMA}.{TABLE}"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
