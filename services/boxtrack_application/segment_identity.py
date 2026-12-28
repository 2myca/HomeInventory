"""What makes two stock segments the same, and what a split must carry over (#178).

Owner rule: segments may merge only when every stored attribute matches, so a
merge never loses anything. Every split and merge of placements uses this file.
"""
from sqlalchemy import delete, select

from services.boxtrack_persistence.models import Placement, PlacementDetailValue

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
