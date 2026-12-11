"""Durable material costs of completed production, not recipe estimates."""
from alembic import op
import sqlalchemy as sa

revision = "0036_production_cost"
down_revision = "0035_cost_packing"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    op.execute(f"ALTER TABLE {SCHEMA}.material_cost_operations DROP CONSTRAINT ck_cost_operation_kind")
    op.create_check_constraint("ck_cost_operation_kind", "material_cost_operations",
        "kind IN ('consume', 'transfer', 'allocate', 'packing_undo', 'production')", schema=SCHEMA)
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table("production_cost_events",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("event_id", uuid, primary_key=True),
        sa.Column("total_cost", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "event_id"],
            [f"{SCHEMA}.production_events.group_id", f"{SCHEMA}.production_events.id"],
            name="fk_production_cost_event"),
        sa.ForeignKeyConstraint(["group_id", "event_id"],
            [f"{SCHEMA}.material_cost_operations.group_id", f"{SCHEMA}.material_cost_operations.id"],
            name="fk_production_cost_operation"),
        schema=SCHEMA)
    op.create_table("production_cost_outputs",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("lot_id", uuid, primary_key=True),
        sa.Column("event_id", uuid, nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("weight", sa.Integer(), nullable=False),
        sa.Column("initial_cost", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "lot_id"],
            [f"{SCHEMA}.production_outputs.group_id", f"{SCHEMA}.production_outputs.lot_id"],
            name="fk_production_cost_output"),
        sa.ForeignKeyConstraint(["group_id", "event_id"],
            [f"{SCHEMA}.production_cost_events.group_id", f"{SCHEMA}.production_cost_events.event_id"],
            name="fk_production_cost_parent"),
        sa.UniqueConstraint("group_id", "event_id", "ordinal", name="uq_production_cost_order"),
        sa.CheckConstraint("ordinal >= 0 AND ordinal < 50", name="ck_production_cost_order"),
        sa.CheckConstraint("weight >= 1 AND weight <= 1000000", name="ck_production_cost_weight"),
        schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        for name in ("production_cost_events", "production_cost_outputs"):
            table = f"{SCHEMA}.{name}"
            scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
