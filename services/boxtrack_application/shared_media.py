"""One media library with system, household and owner-private visibility."""
import base64
import re
from contextlib import contextmanager
from uuid import UUID
from uuid6 import uuid7
from sqlalchemy import select, func, or_, and_, text, case, cast, String
from sqlalchemy.orm.exc import StaleDataError

from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.models import (MediaAsset, MediaLink, CatalogueItem, Location, Container,
                                                   Placement, RecentView, PackingContinuation)
from services.boxtrack_persistence.inventory import Page
from .activity import append_activity
from .custom_images import normalize_custom_image, media_thumbnail

GLOBAL = UUID(int=0)
TARGETS = {
    "item": (CatalogueItem, "item_id", "catalogueItem"),
    "location": (Location, "location_id", "location"),
    "box": (Container, "container_id", "container"),
}


def media_entry(asset):
    return {"id": str(asset.id), "title": asset.title, "category": asset.category,
            "visibility": asset.visibility, "systemKey": asset.system_key,
            "thumbnail": base64.b64encode(asset.thumbnail).decode("ascii") if asset.thumbnail else None}


def encoded_image(asset):
    return base64.b64encode(asset.image).decode("ascii") if asset.image else None


def visible_assets(group, account):
    # MariaDB has no RLS; every lookup includes this predicate. PostgreSQL
    # additionally enforces the same boundary on the underlying tables.
    return or_(
        and_(MediaAsset.group_id == GLOBAL, MediaAsset.visibility == "system"),
        and_(MediaAsset.group_id == group, or_(
            MediaAsset.visibility == "household",
            and_(MediaAsset.visibility == "private", MediaAsset.owner_id == account))))


def target_filter(group, kind, resource):
    return (MediaLink.group_id == group, getattr(MediaLink, TARGETS[kind][1]) == resource)


def linked_assets(session, group, kind, resource, account=GLOBAL):
    return (select(MediaAsset, MediaLink.position)
            .join(MediaLink, (MediaLink.asset_group_id == MediaAsset.group_id) &
                  (MediaLink.media_id == MediaAsset.id))
            .where(visible_assets(group, account), *target_filter(group, kind, resource),
                   MediaLink.audience_id.in_((GLOBAL, account)))
            .order_by(MediaLink.audience_id, MediaLink.position))


def page_rows(session, statement, page, page_size):
    if type(page) is not int or page < 1 or type(page_size) is not int or not 1 <= page_size <= 200:
        raise ValueError("Invalid page")
    count = session.scalar(statement.with_only_columns(func.count(), maintain_column_froms=True).order_by(None))
    offset = (page - 1) * page_size
    if offset >= count:
        return Page((), count, page, page_size)
    rows = session.execute(statement.offset(offset).limit(page_size)).all()
    return Page(tuple(media_entry(row[0]) for row in rows), count, page, page_size)


def create_asset(session, group, kind, title, image, owner=None):
    asset = MediaAsset(group_id=group, id=uuid7(), title=title[:200] or "Photograph",
                       category=kind, visibility="private" if owner else "household",
                       owner_id=owner, audience_id=owner or GLOBAL, image=image, thumbnail=media_thumbnail(image))
    session.add(asset)
    session.flush()
    return asset


def add_link(session, group, kind, resource, media_id, position, *, asset_group=None, audience=GLOBAL):
    link = MediaLink(group_id=group, id=uuid7(), media_id=media_id,
                     asset_group_id=asset_group if asset_group is not None else group,
                     audience_id=audience, position=position, **{TARGETS[kind][1]: resource})
    session.add(link)
    session.flush()
    return link


def legacy_state(session, parent, kind):
    """Earlier clients see only household JPEG links, never private or system refs."""
    rows = session.execute(linked_assets(session, parent.group_id, kind, parent.id)
                           .where(MediaLink.audience_id == GLOBAL,
                                  MediaAsset.visibility.in_(("household", "system")),
                                  MediaAsset.system_key.is_(None),
                                  MediaLink.position <= (4 if kind == "item" else 1))).all()
    if kind == "item":
        return {"version": parent.version, "photos": [
            {"slot": position, "image": encoded_image(asset)} for asset, position in rows]}
    return {"version": parent.version, "image": encoded_image(rows[0][0]) if rows else None}


class SharedMediaService:
    def __init__(self, engine, *, check_access, check_permission, canonical_quantities=False):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted media access and permission checks required")
        self.engine = engine
        self.check_access = check_access
        self.check_permission = check_permission
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._canonical_quantities = canonical_quantities

    def _inventory_transaction(self, group_id):
        return inventory_session(self.engine, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    @contextmanager
    def _transaction(self, account_id, group_id):
        with self._inventory_transaction(group_id) as session:
            if self.engine.dialect.name == "postgresql":
                session.execute(text("SELECT set_config('boxtrack.media_account_id', :account, true)"),
                                {"account": str(account_id)})
            yield session

    def _read(self, account_id, group_id):
        from .inventory_reads import InventoryNotFound, _require_uuidv7
        _require_uuidv7(account_id, "account ID")
        _require_uuidv7(group_id, "household ID")
        if self.check_access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")
        return self._transaction(account_id, group_id)

    def find_artwork(self, *, account_id, group_id):
        """Bounded account-selected dashboard previews; no arbitrary target inputs."""
        with self._read(account_id, group_id) as session:
            def recent(model, kind, limit):
                return session.scalars(select(model).join(RecentView, and_(
                    RecentView.group_id == model.group_id, RecentView.resource_id == model.id
                )).where(RecentView.group_id == group_id, RecentView.account_id == account_id,
                         RecentView.kind == kind).order_by(RecentView.viewed_at_ms.desc(),
                         RecentView.resource_id.desc()).limit(limit)).all()

            items = recent(CatalogueItem, "catalogue", 3)
            rooms = recent(Location, "location", 1)
            boxes = session.scalars(select(Container).join(PackingContinuation, and_(
                PackingContinuation.group_id == Container.group_id,
                PackingContinuation.container_id == Container.id
            )).where(PackingContinuation.group_id == group_id,
                     PackingContinuation.account_id == account_id)).all()

            # Match ordinary search semantics: a box overrides a redundant
            # legacy location. Only a complete set of positive placements
            # in one known room permits item fallback, never a name guess.
            item_places = {}
            if items:
                effective = case((Placement.container_id.is_not(None), Container.location_id),
                                 else_=Placement.location_id)
                rows = session.execute(select(Placement.item_id, func.min(cast(effective, String(36))))
                    .outerjoin(Container, and_(Container.group_id == Placement.group_id,
                                               Container.id == Placement.container_id))
                    .where(Placement.group_id == group_id, Placement.item_id.in_([row.id for row in items]),
                           Placement.quantity > 0)
                    .group_by(Placement.item_id)
                    .having(func.count() == func.count(effective),
                            func.count(func.distinct(effective)) == 1)).all()
                item_places = {item_id: UUID(location) for item_id, location in rows}

            room_ids = {row.id for row in rooms} | set(item_places.values()) | {
                row.location_id for row in boxes if row.location_id is not None}
            gallery = dict(session.execute(select(Location.id, Location.gallery_image_id).where(
                Location.group_id == group_id, Location.id.in_(room_ids))).all()) if room_ids else {}
            result = []
            for kind, records in (("item", items), ("location", rooms), ("box", boxes)):
                if not records:
                    continue
                target = getattr(MediaLink, TARGETS[kind][1])
                # One ranked query per target kind, not one gallery request per
                # card. Reuse gallery audience/position ordering and ACL.
                ranked = (select(target.label("resource_id"), MediaAsset.thumbnail.label("thumbnail"),
                    func.row_number().over(partition_by=target, order_by=(
                        MediaLink.audience_id, MediaLink.position)).label("rank"))
                    .join(MediaAsset, and_(MediaLink.asset_group_id == MediaAsset.group_id,
                                           MediaLink.media_id == MediaAsset.id))
                    .where(MediaLink.group_id == group_id, target.in_([row.id for row in records]),
                           MediaLink.audience_id.in_((GLOBAL, account_id)),
                           visible_assets(group_id, account_id), MediaAsset.system_key.is_(None),
                           MediaAsset.thumbnail.is_not(None))).subquery()
                thumbs = dict(session.execute(select(ranked.c.resource_id, ranked.c.thumbnail)
                                              .where(ranked.c.rank == 1)).all())
                for row in records:
                    room_id = (row.id if kind == "location" else row.location_id if kind == "box"
                               else item_places.get(row.id))
                    thumb = thumbs.get(row.id)
                    result.append({"kind": kind, "id": str(row.id), "version": row.version,
                                   "thumbnail": base64.b64encode(thumb).decode("ascii") if thumb else None,
                                   "roomGalleryKey": gallery.get(room_id)})
            return result

    def list(self, *, account_id, group_id, page, page_size, query=None):
        with self._read(account_id, group_id) as session:
            statement = select(MediaAsset).where(visible_assets(group_id, account_id))
            if query:
                value = query.strip().lower()
                title = func.lower(MediaAsset.title)
                terms = [word for word in re.findall(r'[a-z0-9]+', value) if len(word) > 2]
                conditions = [(title == value, 100), (title.icontains(value, autoescape=True), 80)]
                room_terms = ('garage', 'bedroom', 'bathroom', 'kitchen', 'pantry', 'storage', 'office', 'laundry', 'basement', 'ensuite', 'living')
                for term in room_terms:
                    if term in terms:
                        conditions.append((title.icontains(term, autoescape=True), 70))
                if terms:
                    conditions.append((or_(*(title.icontains(term, autoescape=True) for term in terms)), 30))
                statement = statement.order_by(case(*conditions, else_=0).desc())
            statement = statement.order_by(MediaAsset.id.desc())
            return page_rows(session, statement, page, page_size)

    def image(self, media_id, *, account_id, group_id):
        from .inventory_reads import InventoryNotFound
        with self._read(account_id, group_id) as session:
            asset = session.scalar(select(MediaAsset).where(
                visible_assets(group_id, account_id), MediaAsset.id == media_id))
            if asset is None:
                raise InventoryNotFound("Inventory not found")
            return {"id": str(asset.id), "image": encoded_image(asset), "systemKey": asset.system_key}

    def gallery(self, kind, resource, *, account_id, group_id, page, page_size):
        from .inventory_reads import InventoryNotFound
        with self._read(account_id, group_id) as session:
            parent = session.scalar(select(TARGETS[kind][0]).where(
                TARGETS[kind][0].group_id == group_id, TARGETS[kind][0].id == resource).with_for_update())
            if parent is None:
                raise InventoryNotFound("Inventory not found")
            result = page_rows(session, linked_assets(session, group_id, kind, resource, account_id), page, page_size)
            return parent.version, result

    def change(self, kind, resource, payload, *, account_id, group_id, expected_version):
        from .inventory_reads import InventoryNotFound, _require_uuidv7
        from .inventory_updates import require_expected_version, InventoryVersionMismatch, MAX_VERSION
        from .write_validation import authorize_write, normalize_text, parse_body_uuid
        authorize_write(self.check_access, self.check_permission, account_id, group_id,
                        "boxtrack.inventory.update")
        _require_uuidv7(resource, "resource ID")
        require_expected_version(expected_version)
        if kind not in TARGETS or not isinstance(payload, dict):
            raise ValueError("Invalid media change")
        action = payload.get("action")
        upload_fields = {"action", "title", "image"}
        if (action == "upload" and set(payload) in (upload_fields, upload_fields | {"visibility"}) or
                action == "replace" and set(payload) == upload_fields | {"mediaId"}):
            title = normalize_text(payload["title"], "title", 200)
            title.encode("utf-8")
            image = normalize_custom_image({"image": payload["image"]})
            if image is None:
                raise ValueError("Image required")
            visibility = payload.get("visibility", "household")
            if visibility not in ("household", "private"):
                raise ValueError("Invalid upload visibility")
            if action == "replace":
                media_id = parse_body_uuid(payload["mediaId"], "mediaId")
        elif action in ("attach", "detach", "select") and set(payload) == {"action", "mediaId"}:
            if action == "select" and kind != "location":
                raise ValueError("Select is for a location hero")
            media_id = parse_body_uuid(payload["mediaId"], "mediaId")
        else:
            raise ValueError("Invalid media change")
        model, _, subject = TARGETS[kind]
        try:
            with self._transaction(account_id, group_id) as session:
                parent = session.scalar(select(model).where(model.group_id == group_id,
                    model.id == resource).with_for_update())
                if parent is None:
                    raise InventoryNotFound("Inventory not found")
                if parent.version != expected_version:
                    raise InventoryVersionMismatch("Inventory version changed")
                if action == "upload":
                    asset = create_asset(session, group_id, kind, title, image,
                                         owner=account_id if visibility == "private" else None)
                    link = None
                else:
                    asset = session.scalar(select(MediaAsset).where(
                        visible_assets(group_id, account_id), MediaAsset.id == media_id))
                    if asset is None:
                        raise InventoryNotFound("Inventory not found")
                private = asset.visibility == "private"
                audience = account_id if private else GLOBAL
                predicate = (*target_filter(group_id, kind, resource), MediaLink.audience_id == audience)
                if action != "upload":
                    link = session.scalar(select(MediaLink).where(*predicate,
                        MediaLink.asset_group_id == asset.group_id, MediaLink.media_id == asset.id))
                if action == "select" and private:
                    # A shared room hero is never an owner-private attachment.
                    raise ValueError("Private photographs cannot be shared room heroes")
                if action == "detach":
                    if link is None:
                        raise InventoryNotFound("Inventory not found")
                    session.delete(link)
                    if kind == "location" and not private and link.position == 1:
                        parent.gallery_image_id = None
                elif action == "replace":
                    if link is None:
                        raise InventoryNotFound("Inventory not found")
                    # Replacement inherits private visibility; never silently publish.
                    asset = create_asset(session, group_id, kind, title, image,
                                         owner=account_id if private else None)
                    link.media_id = asset.id
                    link.asset_group_id = asset.group_id
                    if kind == "location" and not private and link.position == 1:
                        parent.gallery_image_id = None
                elif action == "select":
                    previous = session.scalar(select(MediaLink).where(*predicate, MediaLink.position == 1))
                    if previous is not None and previous.media_id != asset.id:
                        session.delete(previous)
                        session.flush()
                    if link is None:
                        add_link(session, group_id, kind, resource, asset.id, 1,
                                 asset_group=asset.group_id, audience=audience)
                    else:
                        link.position = 1
                    parent.gallery_image_id = asset.system_key
                elif link is None:
                    last = session.scalar(select(func.max(MediaLink.position)).where(*predicate)) or 0
                    add_link(session, group_id, kind, resource, asset.id, last + 1,
                             asset_group=asset.group_id, audience=audience)
                    if kind == "location" and not private and last == 0:
                        parent.gallery_image_id = asset.system_key
                else:
                    return {"version": parent.version, "mediaId": str(asset.id)}
                # Private-only association changes cannot leak into the ordinary
                # resource's version or public activity history.
                if not private:
                    if parent.version == MAX_VERSION:
                        raise OverflowError("Inventory version exhausted")
                    parent.version += 1
                    session.flush()
                    append_activity(session, account_id=account_id, kind="metadata_changed",
                        subject_type=subject, subject_id=resource,
                        details={"version": parent.version, "fields": ["photos"]})
                return {"version": parent.version, "mediaId": str(asset.id)}
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None
