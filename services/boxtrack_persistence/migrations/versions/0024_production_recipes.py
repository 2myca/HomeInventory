"""Add immutable recipe revisions referencing shared catalogue items."""
from alembic import op
import sqlalchemy as sa

revision = "0024_production_recipes"
down_revision = "0023_stock_lots"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table(
        "production_recipes",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("id", uuid, primary_key=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint("version > 0", name="ck_production_recipe_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "recipe_revisions",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("recipe_id", uuid, primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "recipe_id"],
            [f"{SCHEMA}.production_recipes.group_id", f"{SCHEMA}.production_recipes.id"]),
        sa.CheckConstraint("version > 0", name="ck_recipe_revision_version"),
        schema=SCHEMA,
    )
    op.create_table(
        "recipe_components",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("recipe_id", uuid, primary_key=True),
        sa.Column("recipe_version", sa.Integer(), primary_key=True),
        sa.Column("direction", sa.String(8), primary_key=True),
        sa.Column("item_id", uuid, primary_key=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "recipe_id", "recipe_version"],
            [f"{SCHEMA}.recipe_revisions.group_id", f"{SCHEMA}.recipe_revisions.recipe_id",
             f"{SCHEMA}.recipe_revisions.version"]),
        sa.ForeignKeyConstraint(["group_id", "item_id"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"]),
        sa.CheckConstraint("direction IN ('input', 'output')", name="ck_recipe_component_direction"),
        sa.CheckConstraint("quantity > 0", name="ck_recipe_component_quantity"),
        schema=SCHEMA,
    )
    if op.get_bind().dialect.name == "postgresql":
        scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
        for name in ("production_recipes", "recipe_revisions", "recipe_components"):
            table = f"{SCHEMA}.{name}"
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
