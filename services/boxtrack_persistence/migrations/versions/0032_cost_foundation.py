"""Dormant material cost facts, separate from existing asset purchase facts.

No marker, acquisition or cost state is created. No admission to cost-bearing
households is implemented. Existing rows and receipts remain untouched.
"""
from alembic import op
import sqlalchemy as sa

revision = "0032_cost_foundation"
down_revision = "0031_measured_production"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"
CURRENCY = "LENGTH(currency) = 3 AND ASCII(SUBSTRING(currency, 1, 1)) BETWEEN 65 AND 90 AND ASCII(SUBSTRING(currency, 2, 1)) BETWEEN 65 AND 90 AND ASCII(SUBSTRING(currency, 3, 1)) BETWEEN 65 AND 90"
PAIR = "(amount IS NULL AND currency IS NULL) OR (amount IS NOT NULL AND currency IS NOT NULL AND amount >= 0 AND (LENGTH(currency) = 3 AND ASCII(SUBSTRING(currency, 1, 1)) BETWEEN 65 AND 90 AND ASCII(SUBSTRING(currency, 2, 1)) BETWEEN 65 AND 90 AND ASCII(SUBSTRING(currency, 3, 1)) BETWEEN 65 AND 90))"
QUANTITY = "quantity > 0 AND (quantity_unit <> 'count' OR (quantity = FLOOR(quantity) AND quantity <= 2147483647))"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    op.create_table("cost_household_modes",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("minimum_contract", sa.Integer(), nullable=False),
        sa.CheckConstraint("minimum_contract = 1", name="ck_cost_contract"),
        schema=SCHEMA)
    op.create_table("stock_acquisitions",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("lot_id", uuid, primary_key=True),
        sa.Column("item_id", uuid, nullable=False),
        sa.Column("quantity", sa.Numeric(18, 6), nullable=False),
        sa.Column("quantity_unit", sa.String(5), nullable=False),
        sa.Column("purchase_date", sa.Date(), nullable=True),
        sa.Column("store", sa.String(200), nullable=True),
        sa.Column("reference", sa.String(200), nullable=True),
        sa.Column("amount", sa.Numeric(16, 4), nullable=True),
        sa.Column("currency", sa.String(3), nullable=True),
        sa.ForeignKeyConstraint(["group_id"], [f"{SCHEMA}.cost_household_modes.group_id"],
                                name="fk_acquisition_cost_mode"),
        sa.ForeignKeyConstraint(["group_id", "item_id", "lot_id"],
            [f"{SCHEMA}.stock_lots.group_id", f"{SCHEMA}.stock_lots.item_id", f"{SCHEMA}.stock_lots.id"],
            name="fk_acquisition_lot"),
        sa.ForeignKeyConstraint(["group_id", "item_id", "quantity_unit"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id", f"{SCHEMA}.catalogue_items.quantity_unit"],
            name="fk_acquisition_basis"),
        sa.CheckConstraint(QUANTITY, name="ck_acquisition_quantity"),
        sa.CheckConstraint(PAIR, name="ck_acquisition_money"),
        schema=SCHEMA)
    op.create_table("placement_cost_states",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("placement_id", uuid, primary_key=True),
        sa.Column("incomplete", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], [f"{SCHEMA}.cost_household_modes.group_id"],
                                name="fk_placement_cost_mode"),
        sa.ForeignKeyConstraint(["group_id", "placement_id"],
            [f"{SCHEMA}.placements.group_id", f"{SCHEMA}.placements.id"], name="fk_cost_placement"),
        sa.CheckConstraint("incomplete IN (0, 1)", name="ck_placement_cost_complete"),
        schema=SCHEMA)
    op.create_table("placement_cost_components",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("placement_id", uuid, primary_key=True),
        sa.Column("currency", sa.String(3), primary_key=True),
        sa.Column("amount", sa.Numeric(28, 4), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "placement_id"],
            [f"{SCHEMA}.placement_cost_states.group_id", f"{SCHEMA}.placement_cost_states.placement_id"],
            name="fk_cost_component_state"),
        sa.CheckConstraint(CURRENCY, name="ck_cost_component_currency"),
        sa.CheckConstraint("amount >= 0", name="ck_cost_component_amount"),
        schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        for name in ("cost_household_modes", "stock_acquisitions",
                     "placement_cost_states", "placement_cost_components"):
            table = f"{SCHEMA}.{name}"
            scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY household_scope ON {table} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
