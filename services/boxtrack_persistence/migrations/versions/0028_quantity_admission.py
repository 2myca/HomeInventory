"""Prepare durable household quantity-contract admission, without activation."""
from alembic import op
import sqlalchemy as sa

revision = "0028_quantity_admission"
down_revision = "0027_quantity_snapshots"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    gate = op.create_table(
        "quantity_contract_gate",
        sa.Column("singleton", sa.Integer(), primary_key=True, autoincrement=False),
        sa.CheckConstraint("singleton = 1", name="ck_quantity_contract_gate_singleton"),
        schema=SCHEMA,
    )
    op.bulk_insert(gate, [{"singleton": 1}])
    op.create_table(
        "quantity_household_modes",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("minimum_contract", sa.Integer(), nullable=False),
        sa.CheckConstraint("minimum_contract = 2", name="ck_quantity_household_minimum_contract"),
        schema=SCHEMA,
    )
    if op.get_bind().dialect.name == "postgresql":
        table = f"{SCHEMA}.quantity_household_modes"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")
    # No household marker, storage gate removal, or runtime enablement.


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
