"""Migrate preview media into a household library; retain old source bytes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMBLOB
from uuid6 import uuid7
from io import BytesIO
from PIL import Image

revision = "0015_shared_media"
down_revision = "0014_item_photos"
branch_labels = None
depends_on = None
SCHEMA = "boxtrack_inventory"


def upgrade():
    uuid = sa.Uuid().with_variant(sa.Uuid(native_uuid=False), "mysql", "mariadb")
    binary = sa.LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb")
    assets = op.create_table("media_assets",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("id", uuid, primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(16), nullable=False),
        sa.Column("image", binary, nullable=False),
        sa.Column("thumbnail", sa.LargeBinary(), nullable=False),
        sa.CheckConstraint("category IN ('item', 'location', 'box')", name="ck_media_category"),
        schema=SCHEMA)
    links = op.create_table("media_links",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("id", uuid, primary_key=True),
        sa.Column("media_id", uuid, nullable=False),
        sa.Column("item_id", uuid, nullable=True),
        sa.Column("location_id", uuid, nullable=True),
        sa.Column("container_id", uuid, nullable=True),
        sa.Column("position", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["group_id", "media_id"],
            [f"{SCHEMA}.media_assets.group_id", f"{SCHEMA}.media_assets.id"]),
        sa.ForeignKeyConstraint(["group_id", "item_id"],
            [f"{SCHEMA}.catalogue_items.group_id", f"{SCHEMA}.catalogue_items.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["group_id", "location_id"],
            [f"{SCHEMA}.locations.group_id", f"{SCHEMA}.locations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["group_id", "container_id"],
            [f"{SCHEMA}.containers.group_id", f"{SCHEMA}.containers.id"], ondelete="CASCADE"),
        sa.CheckConstraint("(CASE WHEN item_id IS NULL THEN 0 ELSE 1 END + "
                           "CASE WHEN location_id IS NULL THEN 0 ELSE 1 END + "
                           "CASE WHEN container_id IS NULL THEN 0 ELSE 1 END) = 1",
                           name="ck_media_link_target"),
        sa.CheckConstraint("position > 0", name="ck_media_link_position"),
        *[sa.UniqueConstraint("group_id", target, field, name=f"uq_{label}_media{suffix}")
          for target, label in (("item_id", "item"), ("location_id", "location"), ("container_id", "container"))
          for field, suffix in (("media_id", ""), ("position", "_position"))],
        schema=SCHEMA)
    conn = op.get_bind()
    pg = conn.dialect.name == "postgresql"
    # Offline, explicit migration under the table owner. PostgreSQL DDL
    # is transactional: locks and restored FORCE policies are committed
    # together. Never alter RLS from an application request.
    if pg:
        for table in ("locations", "catalogue_items", "item_photos"):
            op.execute(f"ALTER TABLE {SCHEMA}.{table} NO FORCE ROW LEVEL SECURITY")
    metadata = sa.MetaData(schema=SCHEMA)
    locations = sa.Table("locations", metadata,
        sa.Column("group_id", uuid), sa.Column("id", uuid),
        sa.Column("name", sa.Text), sa.Column("custom_image", binary))
    items = sa.Table("catalogue_items", metadata,
        sa.Column("group_id", uuid), sa.Column("id", uuid), sa.Column("name", sa.Text))
    photos = sa.Table("item_photos", metadata,
        sa.Column("group_id", uuid), sa.Column("item_id", uuid),
        sa.Column("slot", sa.Integer), sa.Column("image", binary))

    def copy(group, resource, title, image, category, target, position):
        media_id = uuid7()
        # Freeze the migration's thumbnail algorithm rather than depending
        # on a mutable application helper.
        with Image.open(BytesIO(image), formats=["JPEG"]) as source:
            source.thumbnail((160, 160))
            output = BytesIO()
            source.convert("RGB").save(output, format="JPEG", quality=65)
        conn.execute(assets.insert().values(group_id=group, id=media_id,
            title=(title or "Photograph")[:200], category=category, image=image,
            thumbnail=output.getvalue()))
        conn.execute(links.insert().values(group_id=group, id=uuid7(),
            media_id=media_id, position=position, **{target: resource}))

    # Batch by key, not an unbounded materialization of all image bytes.
    query = sa.select(locations.c.group_id, locations.c.id, locations.c.name,
                      locations.c.custom_image).where(locations.c.custom_image.is_not(None))
    offset = 0
    while True:
        batch = conn.execute(query.order_by(locations.c.group_id, locations.c.id)
                             .offset(offset).limit(16)).all()
        if not batch:
            break
        for group, resource, title, image in batch:
            copy(group, resource, title, image, "location", "location_id", 1)
        offset += len(batch)
    query = sa.select(photos.c.group_id, photos.c.item_id, items.c.name, photos.c.image,
                      photos.c.slot).select_from(photos).join(items, sa.and_(items.c.group_id == photos.c.group_id,
                                                        items.c.id == photos.c.item_id))
    offset = 0
    while True:
        batch = conn.execute(query.order_by(photos.c.group_id, photos.c.item_id, photos.c.slot)
                             .offset(offset).limit(16)).all()
        if not batch:
            break
        for group, resource, title, image, slot in batch:
            copy(group, resource, title, image, "item", "item_id", slot)
        offset += len(batch)
    if pg:
        for table in ("locations", "catalogue_items", "item_photos"):
            op.execute(f"ALTER TABLE {SCHEMA}.{table} FORCE ROW LEVEL SECURITY")
        for table in ("media_assets", "media_links"):
            qualified = f"{SCHEMA}.{table}"
            scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
            op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
            op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
