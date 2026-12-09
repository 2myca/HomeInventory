"""Add completed production event and immutable actual stock lineage."""
from alembic import op
import sqlalchemy as sa

revision = "0025_production_events"
down_revision = "0024_production_recipes"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table(
        "production_events",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("id", uuid, primary_key=True),
        sa.Column("actor_id", uuid, nullable=False),
        sa.Column("occurred_at_ms", sa.BigInteger(), nullable=False),
        sa.Column("recipe_id", uuid, nullable=True),
        sa.Column("recipe_version", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["group_id", "recipe_id", "recipe_version"],
            [f"{SCHEMA}.recipe_revisions.group_id", f"{SCHEMA}.recipe_revisions.recipe_id",
             f"{SCHEMA}.recipe_revisions.version"]),
        sa.CheckConstraint("(recipe_id IS NULL AND recipe_version IS NULL) OR "
                           "(recipe_id IS NOT NULL AND recipe_version IS NOT NULL AND recipe_version > 0)",
                           name="ck_production_event_recipe"),
        schema=SCHEMA,
    )
    op.create_index("production_events_time_idx", "production_events",
                    ["group_id", "occurred_at_ms", "id"], schema=SCHEMA)
    op.create_table(
        "production_inputs",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("event_id", uuid, primary_key=True),
        sa.Column("placement_id", uuid, primary_key=True),
        sa.Column("item_id", uuid, nullable=False),
        sa.Column("lot_id", uuid, nullable=True),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("before_quantity", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "event_id"],
            [f"{SCHEMA}.production_events.group_id", f"{SCHEMA}.production_events.id"]),
        sa.ForeignKeyConstraint(["group_id", "item_id"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]),
        sa.ForeignKeyConstraint(["group_id", "item_id", "lot_id"],
            [f"{SCHEMA}.stock_lots.group_id", f"{SCHEMA}.stock_lots.item_id", f"{SCHEMA}.stock_lots.id"]),
        sa.CheckConstraint("quantity > 0 AND before_quantity >= quantity AND source_version > 0",
                           name="ck_production_input_count"),
        schema=SCHEMA,
    )
    op.create_index("production_inputs_lot_idx", "production_inputs",
                    ["group_id", "lot_id"], schema=SCHEMA)
    op.create_table(
        "production_outputs",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("lot_id", uuid, primary_key=True),
        sa.Column("event_id", uuid, nullable=False),
        sa.Column("placement_id", uuid, nullable=False),
        sa.Column("item_id", uuid, nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("initial_facts", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "event_id"],
            [f"{SCHEMA}.production_events.group_id", f"{SCHEMA}.production_events.id"]),
        sa.ForeignKeyConstraint(["group_id", "item_id", "lot_id"],
            [f"{SCHEMA}.stock_lots.group_id", f"{SCHEMA}.stock_lots.item_id", f"{SCHEMA}.stock_lots.id"]),
        sa.CheckConstraint("quantity > 0", name="ck_production_output_count"),
        schema=SCHEMA,
    )
    op.create_index("production_outputs_event_idx", "production_outputs",
                    ["group_id", "event_id"], schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        for name in ("production_events", "production_inputs", "production_outputs"):
            table = f"{SCHEMA}.{name}"
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
