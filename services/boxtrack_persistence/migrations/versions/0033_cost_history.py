"""Durable scoped material debit history, independent of expiring receipts."""
from alembic import op
import sqlalchemy as sa

revision = "0033_cost_history"
down_revision = "0032_cost_foundation"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table("material_cost_operations",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("id", uuid, primary_key=True),
        sa.Column("actor_id", uuid, nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("policy", sa.String(32), nullable=False),
        sa.Column("occurred_at_ms", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], [f"{SCHEMA}.cost_household_modes.group_id"],
                                name="fk_cost_operation_mode"),
        sa.CheckConstraint("kind = 'consume'", name="ck_cost_operation_kind"),
        sa.CheckConstraint("occurred_at_ms >= 0", name="ck_cost_operation_time"),
        schema=SCHEMA)
    op.create_index("cost_operation_time_idx", "material_cost_operations",
                    ["group_id", "occurred_at_ms", "id"], schema=SCHEMA)
    op.create_table("material_cost_debits",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("operation_id", uuid, primary_key=True),
        sa.Column("placement_id", uuid, primary_key=True),
        sa.Column("item_id", uuid, nullable=False),
        sa.Column("lot_id", uuid, nullable=True),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("remaining_version", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "operation_id"],
            [f"{SCHEMA}.material_cost_operations.group_id", f"{SCHEMA}.material_cost_operations.id"],
            name="fk_cost_debit_operation"),
        sa.ForeignKeyConstraint(["group_id", "placement_id"],
            [f"{SCHEMA}.placements.group_id", f"{SCHEMA}.placements.id"],
            name="fk_cost_debit_placement"),
        sa.ForeignKeyConstraint(["group_id", "item_id"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"],
            name="fk_cost_debit_item"),
        sa.ForeignKeyConstraint(["group_id", "item_id", "lot_id"],
            [f"{SCHEMA}.stock_lots.group_id", f"{SCHEMA}.stock_lots.item_id", f"{SCHEMA}.stock_lots.id"],
            name="fk_cost_debit_lot"),
        sa.UniqueConstraint("group_id", "placement_id", "source_version",
                            name="uq_cost_debit_source_version"),
        sa.CheckConstraint("source_version > 0 AND remaining_version > source_version AND remaining_version - source_version = 1",
                           name="ck_cost_debit_versions"),
        schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        for name in ("material_cost_operations", "material_cost_debits"):
            table = f"{SCHEMA}.{name}"
            scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
