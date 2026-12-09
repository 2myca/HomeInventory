"""Allow exact stock only behind the persistent measured-household marker.

No marker is created by this migration. Existing rows remain counts. The
internal canonical services are not exposed by any HTTP composition.
"""
from alembic import op
import sqlalchemy as sa

revision = "0030_measured_stock"
down_revision = "0029_placement_quantity_basis"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"

# ASCII checks make canonical case/spacing independent of DB collation.
COUNT = "(LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116)"
MEASURED = "(LENGTH(quantity_unit) = 1 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 103) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 76) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 109)"
UNITS = "((LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116) OR (LENGTH(quantity_unit) = 1 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 103) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 76) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 109))"
MODE = "(((LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116) AND measured_contract IS NULL) OR (((LENGTH(quantity_unit) = 1 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 103) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 76) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 109)) AND measured_contract IS NOT NULL AND measured_contract = 2))"
COUNT_RANGE = "(quantity_unit <> 'count' OR (quantity = FLOOR(quantity) AND quantity <= 2147483647))"


def replace_check(table, old, name, expression):
    op.execute(f"ALTER TABLE {SCHEMA}.{table} DROP CONSTRAINT {old}")
    op.create_check_constraint(name, table, expression, schema=SCHEMA)


def basis_fk(table, name):
    op.create_foreign_key(name, table, "catalogue_items",
        ["group_id", "item_id", "quantity_unit"], ["group_id", "id", "quantity_unit"],
        source_schema=SCHEMA, referent_schema=SCHEMA)


def marker_column(table, name):
    op.add_column(table, sa.Column("measured_contract", sa.Integer(), nullable=True), schema=SCHEMA)
    op.create_foreign_key(name, table, "quantity_household_modes",
        ["group_id", "measured_contract"], ["group_id", "minimum_contract"],
        source_schema=SCHEMA, referent_schema=SCHEMA)


def upgrade():
    op.create_unique_constraint("uq_quantity_household_contract", "quantity_household_modes",
                                ["group_id", "minimum_contract"], schema=SCHEMA)
    marker_column("catalogue_items", "fk_catalogue_measured_contract")
    replace_check("catalogue_items", "ck_catalogue_count_only", "ck_catalogue_quantity_mode", MODE)
    replace_check("placements", "ck_placements_unit_count_only", "ck_placements_quantity_unit", UNITS)
    replace_check("placements", "ck_placements_quantity_count_only", "ck_placements_count_range", COUNT_RANGE)
    replace_check("placements", "ck_placement_asset_quantity", "ck_placement_asset_quantity",
                  "asset_id IS NULL OR (quantity_unit = 'count' AND quantity = 1)")
    op.add_column("individual_assets", sa.Column("quantity_unit", sa.String(5), nullable=False,
                                                 server_default=sa.text("'count'")), schema=SCHEMA)
    op.create_check_constraint("ck_asset_count_basis", "individual_assets", COUNT, schema=SCHEMA)
    basis_fk("individual_assets", "fk_asset_quantity_basis")
    # Recipes and production remain count-only until the next slice. Their
    # historical catalogue relationships cannot be converted to measured.
    for table in ("recipe_components", "production_inputs", "production_outputs"):
        name = f"ck_{table}_unit_count_only"
        replace_check(table, name, name, COUNT)
        basis_fk(table, f"fk_{table}_quantity_basis")
    # Packing history intentionally has no live item FK. Its own marker FK
    # prevents old clients from seeing measured historical snapshots even
    # if their original placement is later removed.
    marker_column("packing_additions", "fk_packing_measured_contract")
    replace_check("packing_additions", "ck_packing_additions_unit_count_only",
                  "ck_packing_additions_quantity_mode", MODE)
    replace_check("packing_additions", "ck_packing_additions_quantity_count_only",
                  "ck_packing_additions_count_range", COUNT_RANGE)


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
