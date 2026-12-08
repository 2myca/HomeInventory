"""Household photographs are independent of their resource associations."""
import base64
from uuid6 import uuid7
from sqlalchemy import select, func
from sqlalchemy.orm.exc import StaleDataError

from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.models import MediaAsset, MediaLink, CatalogueItem, Location, Container
from services.boxtrack_persistence.inventory import Page
from .activity import append_activity
from .custom_images import normalize_custom_image, media_thumbnail

TARGETS = {
    "item": (CatalogueItem, "item_id", "catalogueItem"),
    "location": (Location, "location_id", "location"),
    "box": (Container, "container_id", "container"),
}


def media_entry(asset):
    return {"id": str(asset.id), "title": asset.title, "category": asset.category,
            "thumbnail": base64.b64encode(asset.thumbnail).decode("ascii")}


def encoded_image(asset):
    return base64.b64encode(asset.image).decode("ascii")


def target_filter(group, kind, resource):
    return (MediaLink.group_id == group, getattr(MediaLink, TARGETS[kind][1]) == resource)


def linked_assets(session, group, kind, resource):
    return (select(MediaAsset, MediaLink.position)
            .join(MediaLink, (MediaLink.group_id == MediaAsset.group_id) &
                  (MediaLink.media_id == MediaAsset.id))
            .where(MediaAsset.group_id == group, *target_filter(group, kind, resource))
            .order_by(MediaLink.position))


def page_rows(session, statement, page, page_size):
    if type(page) is not int or page < 1 or type(page_size) is not int or not 1 <= page_size <= 200:
        raise ValueError("Invalid page")
    count = session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
    offset = (page - 1) * page_size
    if offset >= count:
        return Page((), count, page, page_size)
    rows = session.execute(statement.offset(offset).limit(page_size)).all()
    return Page(tuple(media_entry(row[0]) for row in rows), count, page, page_size)


def create_asset(session, group, kind, title, image):
    asset = MediaAsset(group_id=group, id=uuid7(), title=title[:200] or "Photograph",
                       category=kind, image=image, thumbnail=media_thumbnail(image))
    session.add(asset)
    session.flush()
    return asset


def add_link(session, group, kind, resource, media_id, position):
    link = MediaLink(group_id=group, id=uuid7(), media_id=media_id,
                     position=position, **{TARGETS[kind][1]: resource})
    session.add(link)
    session.flush()
    return link


def legacy_state(session, parent, kind):
    """Draft.13/15 compatibility projection, not the media storage model."""
    rows = session.execute(linked_assets(session, parent.group_id, kind, parent.id)
                           .where(MediaLink.position <= (4 if kind == "item" else 1))).all()
    if kind == "item":
        return {"version": parent.version, "photos": [
            {"slot": position, "image": encoded_image(asset)} for asset, position in rows]}
    return {"version": parent.version, "image": encoded_image(rows[0][0]) if rows else None}


class SharedMediaService:
    def __init__(self, engine, *, check_access, check_permission):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted media access and permission checks required")
        self.engine = engine
        self.check_access = check_access
        self.check_permission = check_permission

    def _read(self, account_id, group_id):
        from .inventory_reads import InventoryNotFound, _require_uuidv7
        _require_uuidv7(account_id, "account ID")
        _require_uuidv7(group_id, "household ID")
        if self.check_access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")
        return inventory_session(self.engine, authorized_group_id=group_id)

    def list(self, *, account_id, group_id, page, page_size):
        with self._read(account_id, group_id) as session:
            statement = select(MediaAsset).where(MediaAsset.group_id == group_id).order_by(MediaAsset.id.desc())
            return page_rows(session, statement, page, page_size)

    def image(self, media_id, *, account_id, group_id):
        from .inventory_reads import InventoryNotFound
        with self._read(account_id, group_id) as session:
            asset = session.get(MediaAsset, (group_id, media_id))
            if asset is None:
                raise InventoryNotFound("Inventory not found")
            return {"id": str(asset.id), "image": encoded_image(asset)}

    def gallery(self, kind, resource, *, account_id, group_id, page, page_size):
        from .inventory_reads import InventoryNotFound
        with self._read(account_id, group_id) as session:
            parent = session.get(TARGETS[kind][0], (group_id, resource))
            if parent is None:
                raise InventoryNotFound("Inventory not found")
            # Parent lock gives a consistent version and link snapshot even
            # on PostgreSQL READ COMMITTED. All association edits lock it.
            session.refresh(parent, with_for_update=True)
            result = page_rows(session, linked_assets(session, group_id, kind, resource), page, page_size)
            return parent.version, result

    def change(self, kind, resource, payload, *, account_id, group_id, expected_version):
        from .inventory_reads import InventoryNotFound, _require_uuidv7
        from .inventory_updates import require_expected_version, InventoryVersionMismatch, MAX_VERSION
        from .write_validation import authorize_write, normalize_text, parse_body_uuid
        authorize_write(self.check_access, self.check_permission, account_id, group_id,
                        "boxtrack.inventory.update")
        _require_uuidv7(resource, "resource ID")
        require_expected_version(expected_version)
        if not isinstance(payload, dict):
            raise ValueError("Invalid media change")
        action = payload.get("action")
        upload_fields = {"action", "title", "image"}
        if (action == "upload" and set(payload) == upload_fields or
                action == "replace" and set(payload) == upload_fields | {"mediaId"}):
            title = normalize_text(payload["title"], "title", 200)
            title.encode("utf-8")
            image = normalize_custom_image({"image": payload["image"]})
            if image is None:
                raise ValueError("Image required")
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
            with inventory_session(self.engine, authorized_group_id=group_id) as session:
                parent = session.scalar(select(model).where(model.group_id == group_id,
                    model.id == resource).with_for_update())
                if parent is None:
                    raise InventoryNotFound("Inventory not found")
                if parent.version != expected_version:
                    raise InventoryVersionMismatch("Inventory version changed")
                if parent.version == MAX_VERSION:
                    raise OverflowError("Inventory version exhausted")
                predicate = target_filter(group_id, kind, resource)
                if action == "upload":
                    media_id = create_asset(session, group_id, kind, title, image).id
                    link = None
                else:
                    if session.get(MediaAsset, (group_id, media_id)) is None:
                        raise InventoryNotFound("Inventory not found")
                    link = session.scalar(select(MediaLink).where(*predicate, MediaLink.media_id == media_id))
                if action == "detach":
                    if link is None:
                        raise InventoryNotFound("Inventory not found")
                    session.delete(link)
                elif action == "replace":
                    if link is None:
                        raise InventoryNotFound("Inventory not found")
                    media_id = create_asset(session, group_id, kind, title, image).id
                    link.media_id = media_id
                elif action == "select":
                    previous = session.scalar(select(MediaLink).where(*predicate, MediaLink.position == 1))
                    if previous is not None and previous.media_id != media_id:
                        session.delete(previous)
                        session.flush()
                    if link is None:
                        add_link(session, group_id, kind, resource, media_id, 1)
                    else:
                        link.position = 1
                elif link is None:
                    last = session.scalar(select(func.max(MediaLink.position)).where(*predicate)) or 0
                    add_link(session, group_id, kind, resource, media_id, last + 1)
                else:
                    # Reattaching the same asset is a harmless no-op.
                    return {"version": parent.version, "mediaId": str(media_id)}
                parent.version += 1
                if kind == "location" and action != "detach":
                    parent.gallery_image_id = None
                session.flush()
                append_activity(session, account_id=account_id, kind="metadata_changed",
                    subject_type=subject, subject_id=resource,
                    details={"version": parent.version, "fields": ["photos"]})
                return {"version": parent.version, "mediaId": str(media_id)}
        except StaleDataError:
            raise InventoryVersionMismatch("Inventory version changed") from None
