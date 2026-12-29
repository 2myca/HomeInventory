"""Validation of Type details that the database cannot express (#178).

Building blocks of detail_writes.py. They validate inside its scoped
transaction, but do not authorize. The database checks kinds, value columns,
units, options and long text itself.
"""
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
import re
from time import time_ns

from sqlalchemy import Text, cast, or_, select
from uuid6 import uuid7

from services.boxtrack_persistence.detail_columns import MAX_BARCODES, OPTION_KEY
from services.boxtrack_persistence.models import CatalogueItem, PlacementDetailValue, TypeDetailDefinition
from .inventory_reads import InventoryNotFound
from .stock_quantities import StockConflict
from .type_details import CHOICES, MAX_GROUP_SEGMENTS
from .write_validation import normalize_text

KINDS = ("short_text", "long_text", "number", "choice_single", "choice_multi", "date", "yes_no")
MAX_ACTIVE_DEFINITIONS = 20
MAX_OPTIONS = 50
MAX_POSITION = 9999
TEXT_LIMITS = {"short_text": 200, "long_text": 2000}
_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?", re.ASCII)
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)


class DetailConflict(StockConflict):
    """409 with a machine-readable `reason`. The texts are fixed, never input."""
    REASONS = {
        "detail_limit": f"A Type has at most {MAX_ACTIVE_DEFINITIONS} active details",
        "detail_key_used": "This Type already has a detail with this key, maybe an archived one",
        "option_in_use": "An option that recorded stock uses cannot be removed",
        "detail_archived": "An archived detail takes no new values",
        "measured_whole_only": "Measured stock can only be changed as a whole",
        "no_change": "These units already have the requested details",
        "group_limit": f"Details of more than {MAX_GROUP_SEGMENTS} stock segments cannot be read or changed together",
        "barcode_used": "This Type already has this barcode",
        "barcode_limit": f"A Type has at most {MAX_BARCODES} barcodes",
    }

    def __init__(self, reason: str):
        super().__init__(self.REASONS[reason])
        self.reason = reason


def lock_type(session, group_id, type_id, *, shared=False) -> str:
    """Lock the Type's row and return its stock unit.

    A writer of definitions holds it exclusively, so that the limit cannot be
    raced. A writer of values shares it, so that no option it uses is removed
    at the same time.
    """
    unit = session.scalar(select(CatalogueItem.quantity_unit).where(
        CatalogueItem.group_id == group_id, CatalogueItem.id == type_id).with_for_update(read=shared))
    if unit is None:
        raise InventoryNotFound("Type not found")
    return unit


def _require_free_slot(session, group_id, type_id) -> int:
    """Holding the Type, refuse a 21st active detail; return the last position."""
    # A locking read, so MariaDB counts committed rows and not an older snapshot.
    active = session.scalars(select(TypeDetailDefinition.position).where(
        TypeDetailDefinition.group_id == group_id, TypeDetailDefinition.type_id == type_id,
        TypeDetailDefinition.archived_at_ms.is_(None)).with_for_update(read=True)).all()
    if len(active) >= MAX_ACTIVE_DEFINITIONS:
        raise DetailConflict("detail_limit")
    return max(active, default=-1)


def normalize_options(options):
    """Ordered [{key, label}] with unique keys and labels."""
    if not isinstance(options, (list, tuple)) or not 1 <= len(options) <= MAX_OPTIONS:
        raise ValueError(f"A choice needs 1 to {MAX_OPTIONS} options")
    result = []
    for option in options:
        if not isinstance(option, Mapping) or set(option) != {"key", "label"}:
            raise ValueError("An option has a key and a label")
        if not isinstance(option["key"], str) or not OPTION_KEY.fullmatch(option["key"]):
            raise ValueError("Invalid option key")
        result.append({"key": option["key"], "label": normalize_text(option["label"], "option label", 100)})
    if len({row["key"] for row in result}) != len(result) or len({row["label"] for row in result}) != len(result):
        raise ValueError("Option keys and labels must be unique")
    return result


def _checked(kind, *, unit, options, splits_display, position) -> dict:
    """The columns of a definition that depend on its kind, for create and edit."""
    if type(splits_display) is not bool or (splits_display and kind == "long_text"):
        raise ValueError("Long text cannot split the display")
    if type(position) is not int or not 0 <= position <= MAX_POSITION:
        raise ValueError("Invalid position")
    if unit is not None and kind != "number":
        raise ValueError("Only a number has a unit")
    if (options is not None) != (kind in CHOICES):
        raise ValueError("Exactly the choice kinds have options")
    return {"unit": normalize_text(unit, "unit", 20, optional=True), "splits_display": splits_display,
            "position": position, "options": normalize_options(options) if options is not None else None}


def new_definition(session, *, group_id, type_id, key, label, kind, position=None,
                   unit=None, options=None, splits_display=False) -> TypeDetailDefinition:
    """Add one definition, by default as the last one. Holds the Type's row, so
    the limit cannot be raced."""
    if kind not in KINDS:
        raise ValueError("Unknown detail kind")
    if not isinstance(key, str) or not OPTION_KEY.fullmatch(key):
        raise ValueError("Invalid detail key")
    label = normalize_text(label, "label", 100)
    columns = _checked(kind, unit=unit, options=options, splits_display=splits_display,
                       position=0 if position is None else position)
    lock_type(session, group_id, type_id)
    last = _require_free_slot(session, group_id, type_id)
    if session.scalar(select(TypeDetailDefinition.id).where(
            TypeDetailDefinition.group_id == group_id, TypeDetailDefinition.type_id == type_id,
            TypeDetailDefinition.key == key).with_for_update(read=True)) is not None:
        raise DetailConflict("detail_key_used")
    if position is None:
        columns["position"] = min(last + 1, MAX_POSITION)
    row = TypeDetailDefinition(group_id=group_id, id=uuid7(), type_id=type_id, key=key, label=label, kind=kind, **columns)
    session.add(row)
    session.flush()
    return row


def edit_definition(session, row: TypeDetailDefinition, changes: Mapping) -> None:
    """Apply an edit, holding the Type and this row. Kind and key never change.

    Every query comes before the first change, because an autoflush would
    advance the version an extra time.
    """
    if not changes or set(changes) - {"label", "unit", "options", "splits_display", "position", "archived"}:
        raise ValueError("Invalid detail change")
    if "options" in changes and changes["options"] is None:
        raise ValueError("An edit gives the complete list of options")
    columns = _checked(row.kind, **{name: changes.get(name, getattr(row, name))
                                    for name in ("unit", "options", "splits_display", "position")})
    if "label" in changes:
        columns["label"] = normalize_text(changes["label"], "label", 100)
    if columns["options"] is not None:
        kept = {option["key"] for option in columns["options"]}
        _require_unused(session, row, {option["key"] for option in row.options} - kept)
    archived = changes.get("archived", row.archived_at_ms is not None)
    if type(archived) is not bool:
        raise ValueError("Archived is true or false")
    if archived and row.archived_at_ms is None:
        columns["archived_at_ms"] = time_ns() // 1_000_000
    elif not archived and row.archived_at_ms is not None:
        _require_free_slot(session, row.group_id, row.type_id)
        columns["archived_at_ms"] = None
    for name, value in columns.items():
        setattr(row, name, value)


def _require_unused(session, definition, keys) -> None:
    """Refuse to remove an option that any value uses, also of used-up stock."""
    if not keys:
        return
    value = PlacementDetailValue
    # Keys are lowercase ASCII, so a quoted key is found exactly in the JSON text.
    used = (value.text_value.in_(keys) if definition.kind == "choice_single" else
            or_(*(cast(value.choice_keys, Text).contains(f'"{key}"', autoescape=True) for key in keys)))
    if session.scalar(select(value.placement_id).where(
            value.group_id == definition.group_id, value.type_id == definition.type_id,
            value.definition_id == definition.id, used).limit(1).with_for_update(read=True)) is not None:
        raise DetailConflict("option_in_use")


def single_line(value, field, limit):
    """Text without line breaks, as every input for it is a single line."""
    value = normalize_text(value, field, limit)
    if len(value.splitlines()) > 1:
        raise ValueError(f"{field} must be a single line")
    return value


def calendar_date(value) -> date:
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        raise ValueError("Calendar date required")
    result = date.fromisoformat(value)
    if result.year < 1000:  # MariaDB DATE starts there
        raise ValueError("Calendar date required")
    return result


def parse_value(kind, value):
    """The wire form of a value, the same as in reads, for `value_fields`."""
    if kind == "number":
        # A string, so that no client or JSON parser rounds it.
        if not isinstance(value, str) or not _NUMBER.fullmatch(value):
            raise ValueError("Exact decimal text required")
        number = Decimal(value)
        return abs(number) if number == 0 else number
    if kind == "date":
        return calendar_date(value)
    if kind in CHOICES:
        keys = value if kind == "choice_multi" else [value]
        if not isinstance(keys, list) or not all(isinstance(key, str) for key in keys):
            raise ValueError("Option keys required")
    return value


def value_fields(definition: TypeDetailDefinition, value) -> dict:
    """The typed columns of one PlacementDetailValue for this definition."""
    kind, column = definition.kind, "text_value"
    if kind == "short_text":
        value = single_line(value, definition.key, TEXT_LIMITS[kind])
    elif kind == "long_text":
        value = normalize_text(value, definition.key, TEXT_LIMITS[kind])
    elif kind == "number":
        column = "number_value"
        if type(value) not in (int, Decimal):
            raise ValueError("Exact decimal number required")
    elif kind == "date":
        column = "date_value"
        if type(value) is not date or value.year < 1000:
            raise ValueError("Calendar date required")
    elif kind == "yes_no":
        column = "bool_value"
        if type(value) is not bool:
            raise ValueError("Yes or no required")
    else:
        known = {option["key"] for option in definition.options}
        chosen = [value] if kind == "choice_single" else list(value)
        if not chosen or not set(chosen) <= known:
            raise ValueError("Choose recorded options")
        if len(set(chosen)) != len(chosen):
            raise ValueError("An option can be chosen once")
        if kind == "choice_multi":
            column, value = "choice_keys", tuple(sorted(chosen))
    return {"type_id": definition.type_id, "definition_id": definition.id, "kind": kind, column: value}
