"""Undo of Item detail changes (Phase 6b, #178).

Additive only: one new table, no existing row is read or rewritten.

An exact Undo needs the values that a change replaced. They can be free text,
so they may not go into activity, creation receipts or packing history, which
hold IDs and counts only. packing_additions cannot hold them either: its kinds,
box and packing session are required.

previous_values is kept until undoable_until_ms, 24 hours after the change. The
service erases both together, sooner when the change can no longer be undone.
The table is not exported: see inventory_export.py.
"""
from alembic import op
import sqlalchemy as sa

revision = "0039_segment_detail_changes"
down_revision = "0038_type_details"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table("segment_detail_changes",
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("id", uuid_type, primary_key=True),
        sa.Column("account_id", uuid_type, nullable=False),
        sa.Column("placement_id", uuid_type, nullable=False),
        sa.Column("placement_version", sa.Integer(), nullable=False),
        # No foreign key: Undo removes the split-off segment.
        sa.Column("created_placement_id", uuid_type, nullable=True),
        sa.Column("created_version", sa.Integer(), nullable=True),
        sa.Column("previous_values", sa.JSON(none_as_null=True), nullable=True),
        sa.Column("undoable_until_ms", sa.BigInteger(), nullable=True),
        sa.Column("occurred_at_ms", sa.BigInteger(), nullable=False),
        sa.Column("undone_at_ms", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(["group_id", "placement_id"],
            [f"{SCHEMA}.placements.group_id", f"{SCHEMA}.placements.id"],
            name="fk_detail_change_placement", ondelete="CASCADE"),
        sa.CheckConstraint("placement_version > 0", name="ck_detail_change_version"),
        sa.CheckConstraint("(created_placement_id IS NULL AND created_version IS NULL) OR "
                           "(created_placement_id IS NOT NULL AND created_version IS NOT NULL "
                           "AND created_version > 0 AND created_placement_id <> placement_id)",
                           name="ck_detail_change_created"),
        sa.CheckConstraint("(previous_values IS NULL AND undoable_until_ms IS NULL) OR "
                           "(previous_values IS NOT NULL AND undoable_until_ms IS NOT NULL)",
                           name="ck_detail_change_expiry"),
        sa.CheckConstraint("undone_at_ms IS NULL OR previous_values IS NULL", name="ck_detail_change_undone"),
        schema=SCHEMA)
    op.create_index("detail_changes_placement_idx", "segment_detail_changes", ["group_id", "placement_id"], schema=SCHEMA)
    op.create_index("detail_changes_created_idx", "segment_detail_changes", ["group_id", "created_placement_id"], schema=SCHEMA)
    # Finds expired rows without passing the erased ones, whose time is null.
    op.create_index("detail_changes_expiry_idx", "segment_detail_changes", ["group_id", "undoable_until_ms"], schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        table = f"{SCHEMA}.segment_detail_changes"
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
