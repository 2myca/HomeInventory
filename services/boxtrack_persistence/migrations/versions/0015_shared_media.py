"""Migrate preview media into a household library; retain old source bytes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.mysql import MEDIUMBLOB
from uuid6 import uuid7
from uuid import UUID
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
        sa.Column("visibility", sa.String(16), nullable=False),
        sa.Column("owner_id", uuid, nullable=True),
        sa.Column("audience_id", uuid, nullable=False),
        sa.Column("system_key", sa.String(32), nullable=True, unique=True),
        sa.UniqueConstraint("id", name="uq_media_global_identity"),
        sa.UniqueConstraint("group_id", "id", "audience_id", name="uq_media_asset_audience"),
        sa.CheckConstraint("(visibility = 'private' AND audience_id = owner_id AND audience_id <> '00000000000000000000000000000000') OR (visibility <> 'private' AND audience_id = '00000000000000000000000000000000')", name="ck_media_audience"),
        sa.Column("image", binary, nullable=True),
        sa.Column("thumbnail", sa.LargeBinary(), nullable=True),
        sa.CheckConstraint("visibility IN ('system', 'household', 'private')", name="ck_media_visibility"),
        sa.CheckConstraint("(visibility = 'private' AND owner_id IS NOT NULL) OR (visibility <> 'private' AND owner_id IS NULL)", name="ck_media_owner"),
        sa.CheckConstraint("(visibility = 'system' AND group_id = '00000000000000000000000000000000') OR (visibility <> 'system' AND group_id <> '00000000000000000000000000000000')", name="ck_media_scope"),
        sa.CheckConstraint("(system_key IS NOT NULL AND visibility = 'system') OR (system_key IS NULL AND image IS NOT NULL AND thumbnail IS NOT NULL)", name="ck_media_content"),
        sa.CheckConstraint("category IN ('item', 'location', 'box')", name="ck_media_category"),
        schema=SCHEMA)
    links = op.create_table("media_links",
        sa.Column("group_id", uuid, primary_key=True),
        sa.Column("id", uuid, primary_key=True),
        sa.Column("media_id", uuid, nullable=False),
        sa.Column("asset_group_id", uuid, nullable=False),
        sa.Column("audience_id", uuid, nullable=False),
        sa.Column("item_id", uuid, nullable=True),
        sa.Column("location_id", uuid, nullable=True),
        sa.Column("container_id", uuid, nullable=True),
        sa.Column("position", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["asset_group_id", "media_id", "audience_id"],
            [f"{SCHEMA}.media_assets.group_id", f"{SCHEMA}.media_assets.id", f"{SCHEMA}.media_assets.audience_id"]),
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
        sa.CheckConstraint("asset_group_id = group_id OR asset_group_id = '00000000000000000000000000000000'", name="ck_media_link_scope"),
        *[sa.UniqueConstraint(*(["group_id", target, "audience_id", field] if field == "position" else ["group_id", target, field]), name=f"uq_{label}_media{suffix}")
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
        sa.Column("name", sa.Text), sa.Column("custom_image", binary),
        sa.Column("gallery_image_id", sa.String(32)))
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
            title=(title or "Photograph")[:200], category=category, visibility="household", audience_id=UUID(int=0), image=image,
            thumbnail=output.getvalue()))
        conn.execute(links.insert().values(group_id=group, id=uuid7(),
            media_id=media_id, asset_group_id=group, audience_id=UUID(int=0), position=position, **{target: resource}))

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
    # One global catalogue of system artwork references; no household copies.
    system_keys = ("living-room", "primary-bedroom", "bathroom", "kitchen",
        "storage-room", "basement", "kids-room-1", "kids-room-2", "kids-room-3",
        "bedroom-1", "bedroom-2", "bedroom-3", "ensuite", "garage", "office", "laundry-room")
    system_ids = {}
    for index, key in enumerate(system_keys, 1):
        system_ids[key] = UUID(f"018f0000-0000-7000-8000-{index:012d}")
        conn.execute(assets.insert().values(group_id=UUID(int=0),
            id=system_ids[key],
            title=key.replace("-", " ").title(), category="location",
            visibility="system", audience_id=UUID(int=0), system_key=key))
    # Existing representative room selections become links to global
    # artwork, not copies. Custom photos already migrated above take precedence.
    for group, resource, key in conn.execute(sa.select(locations.c.group_id, locations.c.id,
            locations.c.gallery_image_id).where(locations.c.gallery_image_id.is_not(None),
                                                locations.c.custom_image.is_(None))):
        if key in system_ids:
            conn.execute(links.insert().values(group_id=group, id=uuid7(),
                media_id=system_ids[key], asset_group_id=UUID(int=0), audience_id=UUID(int=0),
                position=1, location_id=resource))
    if pg:
        for table in ("locations", "catalogue_items", "item_photos"):
            op.execute(f"ALTER TABLE {SCHEMA}.{table} FORCE ROW LEVEL SECURITY")
        for table in ("media_assets", "media_links"):
            qualified = f"{SCHEMA}.{table}"
            scope = "group_id = nullif(current_setting('boxtrack.group_id', true), '')::uuid"
            op.execute(f"ALTER TABLE {qualified} ENABLE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {qualified} FORCE ROW LEVEL SECURITY")
            account = "nullif(current_setting('boxtrack.media_account_id', true), '')::uuid"
            if table == "media_assets":
                scope += f" AND (visibility = 'household' OR (visibility = 'private' AND owner_id = {account}))"
                op.execute(f"CREATE POLICY global_media_read ON {qualified} FOR SELECT USING (visibility = 'system' AND group_id = '00000000-0000-0000-0000-000000000000'::uuid)")
            else:
                scope += f" AND (audience_id = '00000000-0000-0000-0000-000000000000'::uuid OR audience_id = {account})"
            op.execute(f"CREATE POLICY household_scope ON {qualified} USING ({scope}) WITH CHECK ({scope})")


def downgrade():
    raise RuntimeError("Restore a verified backup for rollback; destructive downgrade is unsupported")
