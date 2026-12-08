"""Private item photo gallery projection; no image bytes in normal catalogue records."""
import base64

from sqlalchemy import select

from services.boxtrack_persistence.models import ItemPhoto


def item_photo_state(session, item):
    rows = session.scalars(select(ItemPhoto).where(
        ItemPhoto.group_id == item.group_id, ItemPhoto.item_id == item.id,
    ).order_by(ItemPhoto.slot))
    return photo_gallery_state(item, rows)


def photo_gallery_state(item, rows):
    return {"version": item.version,
            "photos": [{"slot": row.slot, "image": base64.b64encode(row.image).decode("ascii")}
                       for row in rows]}
