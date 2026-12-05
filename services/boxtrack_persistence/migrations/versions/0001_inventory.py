"""Initial portable inventory schema; PostgreSQL RLS as extra protection."""
from alembic import op
import sqlalchemy as sa

revision = "0001_inventory"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = "boxtrack_inventory"
TABLES = ("locations", "containers", "catalogue_items", "placements")


def uuid_type():
    return sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")


def identity_columns():
    return [sa.Column("group_id", uuid_type(), primary_key=True),
            sa.Column("id", uuid_type(), primary_key=True)]


def group_check(table):
    if op.get_bind().dialect.name == "postgresql":
        expression = "(get_byte(uuid_send(group_id), 6) >> 4) = 7 AND (get_byte(uuid_send(group_id), 8) & 192) = 128"
    else:
        expression = "substring(group_id, 13, 1) = '7' AND lower(substring(group_id, 17, 1)) IN ('8','9','a','b')"
    return sa.CheckConstraint(expression, name=f"ck_{table}_group_uuidv7")


def foreign_key(column, table):
    return sa.ForeignKeyConstraint(
        ["group_id", column], [f"{SCHEMA}.{table}.group_id", f"{SCHEMA}.{table}.id"]
    )


def upgrade():
    op.create_table("locations", *identity_columns(),
                    sa.Column("name", sa.Text(), nullable=False),
                    sa.Column("parent_id", uuid_type()),
                    foreign_key("parent_id", "locations"),
                    sa.CheckConstraint("id <> parent_id", name="ck_location_not_self"),
                    group_check("locations"), schema=SCHEMA)
    op.create_table("containers", *identity_columns(),
                    sa.Column("number", sa.Integer(), nullable=False),
                    sa.Column("label", sa.Text()),
                    sa.Column("description", sa.Text()),
                    sa.Column("location_id", uuid_type()),
                    sa.Column("move_status", sa.Text()),
                    sa.UniqueConstraint("group_id", "number", name="uq_container_group_number"),
                    sa.CheckConstraint("number > 0", name="ck_container_number"),
                    foreign_key("location_id", "locations"), group_check("containers"),
                    schema=SCHEMA)
    op.create_table("catalogue_items", *identity_columns(),
                    sa.Column("name", sa.Text(), nullable=False),
                    sa.Column("upc", sa.Text()), sa.Column("category", sa.Text()),
                    group_check("catalogue_items"), schema=SCHEMA)
    op.create_table("placements", *identity_columns(),
                    sa.Column("item_id", uuid_type(), nullable=False),
                    sa.Column("container_id", uuid_type()),
                    sa.Column("location_id", uuid_type()),
                    sa.Column("location_note", sa.Text()),
                    sa.Column("quantity", sa.Integer(), nullable=False),
                    sa.Column("notes", sa.Text()),
                    foreign_key("item_id", "catalogue_items"),
                    foreign_key("container_id", "containers"),
                    foreign_key("location_id", "locations"),
                    sa.CheckConstraint("quantity >= 0", name="ck_placement_quantity"),
                    group_check("placements"), schema=SCHEMA)
    for table, column, name in (
        ("locations", "parent_id", "locations_parent_idx"),
        ("containers", "location_id", "containers_location_idx"),
        ("placements", "container_id", "placements_container_idx"),
        ("placements", "item_id", "placements_item_idx"),
        ("placements", "location_id", "placements_location_idx"),
    ):
        op.create_index(name, table, ["group_id", column], schema=SCHEMA)
    if op.get_bind().dialect.name == "postgresql":
        for table in TABLES:
            qualified = f"{SCHEMA}.{table}"
            scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
            op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    # Do not provide an accidental destructive downgrade against inventory data.
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
