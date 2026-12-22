"""Multi-box packing sessions and box Closed state (Phase 3b-1, #215).

Additive only. No existing row, version, count or receipt is rewritten.

* packing_continuations.source_location_id: optional session area. No
  foreign key: group_id is part of the primary key, so a composite FK
  cannot SET NULL. The service validates same-household on write and
  reads a deleted or inaccessible location as null.
* packing_session_boxes: open boxes of a personal session. Household RLS
  (not account) so the household can see who is packing a box.
* container_packing_states: a box's Closed state, kept off containers so
  the container version, exports and the cost candidate are untouched.
* packing_additions.kind accepts 'transfer_out' (moves out of an open box).
"""
from alembic import op
import sqlalchemy as sa

revision = "0037_packing_sessions"
down_revision = "0036_production_cost"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def _household_rls(table):
    if op.get_bind().dialect.name != "postgresql":
        return
    qualified = f"{SCHEMA}.{table}"
    scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
    op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def upgrade():
    uuid_type = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    containers = [f"{SCHEMA}.containers.group_id", f"{SCHEMA}.containers.id"]

    op.add_column("packing_continuations", sa.Column("source_location_id", uuid_type, nullable=True),
                  schema=SCHEMA)

    op.create_table("packing_session_boxes",
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("account_id", uuid_type, primary_key=True),
        sa.Column("session_id", uuid_type, primary_key=True),
        sa.Column("container_id", uuid_type, primary_key=True),
        sa.Column("opened_at_ms", sa.BigInteger(), nullable=False),
        sa.Column("closed_at_ms", sa.BigInteger(), nullable=True),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "container_id"], containers, ondelete="CASCADE"),
        sa.CheckConstraint("position >= 0", name="ck_packing_session_box_position"),
        sa.CheckConstraint("closed_at_ms IS NULL OR closed_at_ms >= opened_at_ms",
                           name="ck_packing_session_box_closed"),
        schema=SCHEMA)
    op.create_index("ix_packing_session_boxes_container", "packing_session_boxes",
                    ["group_id", "container_id", "closed_at_ms"], schema=SCHEMA)
    _household_rls("packing_session_boxes")

    op.create_table("container_packing_states",
        sa.Column("group_id", uuid_type, primary_key=True),
        sa.Column("container_id", uuid_type, primary_key=True),
        sa.Column("closed_at_ms", sa.BigInteger(), nullable=False),
        sa.Column("closed_by_account_id", uuid_type, nullable=False),
        sa.ForeignKeyConstraint(["group_id", "container_id"], containers, ondelete="CASCADE"),
        schema=SCHEMA)
    _household_rls("container_packing_states")

    op.execute(f"ALTER TABLE {SCHEMA}.packing_additions DROP CONSTRAINT ck_packing_addition_kind")
    op.create_check_constraint("ck_packing_addition_kind", "packing_additions",
                               "kind IN ('acquire', 'transfer', 'transfer_out')", schema=SCHEMA)


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
