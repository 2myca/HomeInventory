"""Online barcode lookup: a household setting and an instance-wide cache (#237).

Additive only. Existing household_settings rows get online_lookup = true, which
is also what a household without a row reads as.

barcode_lookup_cache is deliberately not household-scoped: online providers'
answers are shared by every household of the instance (owner, 2026-12-27). It
has no group_id, so it gets no row-level security: a policy would have to let
every household in and would only look like protection. What protects households
is that the table cannot say anything about them: no household, no account, and
no time except the day on which an answer expires. The only other table without
a policy is quantity_contract_gate.

The code is the normalised form: digits only, and a 12-digit UPC-A is stored as
its 13-digit EAN. The check refuses 12 digits, so one product cannot have two rows.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

revision = "0041_barcode_lookup"
down_revision = "0040_household_settings"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def _ascii(length):
    return sa.String(length).with_variant(
        mysql.VARCHAR(length, charset="ascii", collation="ascii_bin"), "mysql", "mariadb")


def upgrade():
    op.add_column("household_settings",
                  sa.Column("online_lookup", sa.Boolean(), server_default=sa.true(), nullable=False), schema=SCHEMA)
    op.create_table("barcode_lookup_cache",
        sa.Column("code", _ascii(14), primary_key=True),
        # Null: no provider knew the code.
        sa.Column("provider", _ascii(32), nullable=True),
        sa.Column("name", sa.String(200), nullable=True),
        sa.Column("brand", sa.String(100), nullable=True),
        sa.Column("quantity", sa.String(100), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=False),
        sa.CheckConstraint("LENGTH(code) IN (8, 13, 14) AND LENGTH(REGEXP_REPLACE(code, '[^0-9]', '')) = LENGTH(code)",
                           name="ck_barcode_cache_code"),
        sa.CheckConstraint("(provider IS NOT NULL AND LENGTH(provider) > 0 AND name IS NOT NULL AND LENGTH(name) > 0) "
                           "OR (provider IS NULL AND name IS NULL AND brand IS NULL AND quantity IS NULL)",
                           name="ck_barcode_cache_answer"),
        schema=SCHEMA)
    op.create_index("barcode_lookup_cache_expiry_idx", "barcode_lookup_cache", ["expires_on"], schema=SCHEMA)


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
