"""What makes two stock segments the same, and what a split must carry over (#178).

Owner rule: segments may merge only when every stored attribute matches, so a
merge never loses anything. Every split and merge of placements uses this file.
"""
from sqlalchemy import delete, select
from uuid6 import uuid7

from services.boxtrack_persistence.models import Placement, PlacementDetailValue
from .stock_quantities import StockConflict, debit_stock, storage_amount, stored_quantity

PLACE = ("container_id", "location_id", "location_note")
COMPARED = ("item_id", "quantity_unit", *PLACE, "notes", "lot_id", "purpose",
            "purchased_on", "purchase_store")
# asset_id is checked on its own: an identified unit never merges at all.
# The rest is what differs by nature. A test fails when a new placement column
# is in neither list, so it cannot be forgotten here.
NOT_COMPARED = ("group_id", "id", "version", "quantity", "asset_id")


def detail_values(session, placement: Placement) -> dict:
    """Every recorded value by definition; also those of archived definitions."""
    rows = session.scalars(select(PlacementDetailValue).where(
        PlacementDetailValue.group_id == placement.group_id,
        PlacementDetailValue.placement_id == placement.id))
    return {row.definition_id: (row.kind, row.text_value, row.number_value, row.date_value,
                                row.bool_value, row.choice_keys) for row in rows}


def has_segment_details(session, placement: Placement) -> bool:
    return (placement.purchased_on is not None or placement.purchase_store is not None
            or bool(detail_values(session, placement)))


def may_merge(session, first: Placement, second: Placement, *, restores_place: bool = False) -> bool:
    """True only when merging loses nothing. None equals only None.

    `restores_place` is for Undo, which moves the unit back to its recorded
    Place itself; every other attribute must still match.
    """
    if first.asset_id is not None or second.asset_id is not None:
        return False
    attributes = [name for name in COMPARED if not (restores_place and name in PLACE)]
    return (all(getattr(first, name) == getattr(second, name) for name in attributes)
            and detail_values(session, first) == detail_values(session, second))


def carried_columns(source: Placement) -> dict:
    """The record-only purchase details, for a new Placement split from `source`."""
    return {"purchased_on": source.purchased_on, "purchase_store": source.purchase_store}


def copy_detail_values(session, source: Placement, target: Placement) -> None:
    """Give a split-off segment the source's values. Both rows must be flushed."""
    for row in session.scalars(select(PlacementDetailValue).where(
            PlacementDetailValue.group_id == source.group_id,
            PlacementDetailValue.placement_id == source.id)).all():
        session.add(PlacementDetailValue(
            group_id=target.group_id, placement_id=target.id, type_id=row.type_id,
            definition_id=row.definition_id, kind=row.kind, text_value=row.text_value,
            number_value=row.number_value, date_value=row.date_value,
            bool_value=row.bool_value, choice_keys=row.choice_keys))
    session.flush()


def delete_detail_values(session, placement: Placement) -> None:
    """Only before removing a segment that merged into an identical one."""
    session.execute(delete(PlacementDetailValue).where(
        PlacementDetailValue.group_id == placement.group_id,
        PlacementDetailValue.placement_id == placement.id))


def split_segment(session, source: Placement, quantity, unit) -> Placement:
    """Divide a segment where it is: take `quantity` out of `source` and return
    it as a new segment, equal in every stored attribute.

    For any change that should apply to some units only: call this, then change
    the returned segment. The caller holds the lock on `source` and has checked
    its version, which advances once here. An identified unit cannot be split.
    """
    change = debit_stock(source, quantity, unit)
    if change.full:
        raise StockConflict("A split must leave stock behind")
    change.apply(source)
    source.version += 1
    session.flush()
    part = Placement(group_id=source.group_id, id=uuid7(), quantity=storage_amount(quantity),
                     **{name: getattr(source, name) for name in COMPARED})
    session.add(part)
    session.flush()
    copy_detail_values(session, source, part)
    return part


def merge_back(session, source: Placement, part: Placement, unit) -> None:
    """The exact reverse of `split_segment`, only while nothing would be lost.

    The caller holds both locks and has checked both versions.
    """
    if not may_merge(session, source, part):
        raise StockConflict("Incompatible stock cannot be merged by undo")
    whole = stored_quantity(source.quantity, unit).add(stored_quantity(part.quantity, unit))
    delete_detail_values(session, part)
    session.delete(part)
    session.flush()
    source.quantity = storage_amount(whole)
    source.version += 1
    session.flush()
