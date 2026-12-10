"""Permit measured recipe and production history with exact catalogue basis.

Existing compound basis FKs require measured catalogue rows to reference
a household marker. No marker is created and existing rows are untouched.
"""
from alembic import op

revision = "0031_measured_production"
down_revision = "0030_measured_stock"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
UNITS = "((LENGTH(quantity_unit) = 5 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 99 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 111 AND ASCII(SUBSTRING(quantity_unit, 3, 1)) = 117 AND ASCII(SUBSTRING(quantity_unit, 4, 1)) = 110 AND ASCII(SUBSTRING(quantity_unit, 5, 1)) = 116) OR (LENGTH(quantity_unit) = 1 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 103) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 76) OR (LENGTH(quantity_unit) = 2 AND ASCII(SUBSTRING(quantity_unit, 1, 1)) = 109 AND ASCII(SUBSTRING(quantity_unit, 2, 1)) = 109))"


def replace_check(table, old, new, expression):
    op.execute(f"ALTER TABLE {SCHEMA}.{table} DROP CONSTRAINT {old}")
    op.create_check_constraint(new, table, expression, schema=SCHEMA)


def count_range(field):
    return f"(quantity_unit <> 'count' OR ({field} = FLOOR({field}) AND {field} <= 2147483647))"


def upgrade():
    for table in ("recipe_components", "production_inputs", "production_outputs"):
        replace_check(table, f"ck_{table}_unit_count_only", f"ck_{table}_quantity_unit", UNITS)
        replace_check(table, f"ck_{table}_quantity_count_only",
                      f"ck_{table}_count_range", count_range("quantity"))
    replace_check("production_inputs", "ck_production_inputs_before_quantity_count_only",
                  "ck_production_inputs_before_count_range", count_range("before_quantity"))


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
