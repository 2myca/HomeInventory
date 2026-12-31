"""The one order in which writes lock Types and stock segments (#263).

1. The receipt and, for packing, the session and its boxes (packing_states.py)
2. The Type, or several by ID
3. Segments, by ID
4. Everything else: definitions, values, batches, assets, Undo rows

Detail writes hold their Type exclusively (`lock_type`). So they follow each
other within one Type, and what one of them checked about a display group still
holds when it saves: another one could otherwise move its own segments into
that group at the same moment, without touching a segment that the first locked.

Other writes that need the Type share it (`share_types`). A new segment, batch
or asset makes the database do that by itself, for the foreign key, but only
after the write has locked its segment. A detail write that holds the Type and
waits for this segment would then wait forever, so they do it first.

Settings have an order of their own, in setting_values.py, and share nothing with
this one but the receipt.

Using up stock and undoing a packing action never need the Type. A test runs
every write against a held Type and fails if it holds a segment while it waits.
"""
from sqlalchemy import select

from services.boxtrack_persistence.models import CatalogueItem
from .inventory_reads import InventoryNotFound


def lock_type(session, group_id, type_id) -> str:
    """Hold one Type exclusively and return its stock unit."""
    unit = session.scalar(select(CatalogueItem.quantity_unit).where(
        CatalogueItem.group_id == group_id, CatalogueItem.id == type_id).with_for_update())
    if unit is None:
        raise InventoryNotFound("Type not found")
    return unit


def share_types(session, group_id, type_ids) -> None:
    """Take the lock of the foreign key now. The caller reports a missing Type."""
    for type_id in sorted(set(type_ids)):
        session.scalar(select(CatalogueItem.id).where(
            CatalogueItem.group_id == group_id, CatalogueItem.id == type_id,
        ).with_for_update(read=True, key_share=True))


def lock_rows(session, model, group_id, ids) -> dict:
    """Lock rows one by one in ascending ID order, None for a missing one. So two
    writers never wait for each other in a circle, and MariaDB, which could
    choose another index for a list, locks nothing but these rows."""
    return {row_id: session.scalar(select(model).where(
        model.group_id == group_id, model.id == row_id).with_for_update()) for row_id in sorted(set(ids))}
