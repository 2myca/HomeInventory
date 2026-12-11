"""Extend durable cost history for transfers and purpose allocation."""
from alembic import op
import sqlalchemy as sa

revision = "0034_cost_movement"
down_revision = "0033_cost_history"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    op.execute(f"ALTER TABLE {SCHEMA}.material_cost_operations DROP CONSTRAINT ck_cost_operation_kind")
    op.create_check_constraint("ck_cost_operation_kind", "material_cost_operations",
        "kind IN ('consume', 'transfer', 'allocate')", schema=SCHEMA)
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table("material_cost_destinations",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("operation_id", uuid, primary_key=True),
        sa.Column("source_placement_id", uuid, nullable=False),
        sa.Column("placement_id", uuid, nullable=False),
        sa.Column("placement_version", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "operation_id", "source_placement_id"],
            [f"{SCHEMA}.material_cost_debits.group_id", f"{SCHEMA}.material_cost_debits.operation_id",
             f"{SCHEMA}.material_cost_debits.placement_id"], name="fk_cost_destination_debit"),
        sa.ForeignKeyConstraint(["group_id", "placement_id"],
            [f"{SCHEMA}.placements.group_id", f"{SCHEMA}.placements.id"], name="fk_cost_destination_placement"),
        sa.CheckConstraint("placement_version > 0", name="ck_cost_destination_version"),
        schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        table = f"{SCHEMA}.material_cost_destinations"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
