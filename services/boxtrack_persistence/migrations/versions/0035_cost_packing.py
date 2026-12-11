"""Private cost evidence and linked compensation for confirmed packing actions."""
from alembic import op
import sqlalchemy as sa

revision = "0035_cost_packing"
down_revision = "0034_cost_movement"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    op.execute(f"ALTER TABLE {SCHEMA}.material_cost_operations DROP CONSTRAINT ck_cost_operation_kind")
    op.create_check_constraint("ck_cost_operation_kind", "material_cost_operations",
        "kind IN ('consume', 'transfer', 'allocate', 'packing_undo')", schema=SCHEMA)
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table("packing_cost_additions",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("addition_id", uuid, primary_key=True),
        sa.Column("account_id", uuid, nullable=False),
        sa.Column("movement_id", uuid, nullable=True),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "addition_id"],
            [f"{SCHEMA}.packing_additions.group_id", f"{SCHEMA}.packing_additions.id"],
            name="fk_packing_cost_addition"),
        sa.ForeignKeyConstraint(["group_id"], [f"{SCHEMA}.cost_household_modes.group_id"],
            name="fk_packing_cost_mode"),
        sa.ForeignKeyConstraint(["group_id", "movement_id"],
            [f"{SCHEMA}.material_cost_operations.group_id", f"{SCHEMA}.material_cost_operations.id"],
            name="fk_packing_cost_movement"),
        schema=SCHEMA)
    op.create_table("packing_cost_undos",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("addition_id", uuid, primary_key=True),
        sa.Column("account_id", uuid, nullable=False),
        sa.Column("operation_id", uuid, nullable=False),
        sa.Column("snapshot", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "addition_id"],
            [f"{SCHEMA}.packing_cost_additions.group_id", f"{SCHEMA}.packing_cost_additions.addition_id"],
            name="fk_packing_cost_undo_addition"),
        sa.ForeignKeyConstraint(["group_id", "operation_id"],
            [f"{SCHEMA}.material_cost_operations.group_id", f"{SCHEMA}.material_cost_operations.id"],
            name="fk_packing_cost_undo_operation"),
        sa.UniqueConstraint("group_id", "operation_id", name="uq_packing_cost_undo_operation"),
        schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        for name in ("packing_cost_additions", "packing_cost_undos"):
            table = f"{SCHEMA}.{name}"
            scope = ("group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid "
                     "AND account_id = nullif(current_setting('boxtrack.packing_account_id', true), '')::uuid")
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY packing_cost_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
