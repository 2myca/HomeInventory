"""Validation of Type details that the database cannot express (#178).

Unmounted building blocks for the 6b writes: no route or service calls them
yet. They validate inside a caller's scoped transaction, but do not authorize.
The database checks kinds, value columns, units, options and long text itself.
"""
from collections.abc import Mapping
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from uuid6 import uuid7

from services.boxtrack_persistence.detail_columns import OPTION_KEY
from services.boxtrack_persistence.models import CatalogueItem, TypeDetailDefinition
from .type_details import CHOICES
from .write_validation import normalize_text

KINDS = ("short_text", "long_text", "number", "choice_single", "choice_multi", "date", "yes_no")
MAX_ACTIVE_DEFINITIONS = 20
MAX_OPTIONS = 50
TEXT_LIMITS = {"short_text": 200, "long_text": 2000}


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


def new_definition(session, *, group_id, type_id, key, label, kind, position,
                   unit=None, options=None, splits_display=False) -> TypeDetailDefinition:
    """Add one definition, holding the Type's row so the limit cannot be raced."""
    if kind not in KINDS:
        raise ValueError("Unknown detail kind")
    if not isinstance(key, str) or not OPTION_KEY.fullmatch(key):
        raise ValueError("Invalid detail key")
    if type(splits_display) is not bool or (splits_display and kind == "long_text"):
        raise ValueError("Long text cannot split the display")
    if type(position) is not int or position < 0:
        raise ValueError("Invalid position")
    if unit is not None and kind != "number":
        raise ValueError("Only a number has a unit")
    if (options is not None) != (kind in CHOICES):
        raise ValueError("Exactly the choice kinds have options")
    if session.scalar(select(CatalogueItem.id).where(
            CatalogueItem.group_id == group_id, CatalogueItem.id == type_id).with_for_update()) is None:
        raise LookupError("Type not found")
    # A locking read, so MariaDB counts committed rows and not an older snapshot.
    active = session.scalars(select(TypeDetailDefinition.id).where(
        TypeDetailDefinition.group_id == group_id, TypeDetailDefinition.type_id == type_id,
        TypeDetailDefinition.archived_at_ms.is_(None)).with_for_update(read=True)).all()
    if len(active) >= MAX_ACTIVE_DEFINITIONS:
        raise ValueError(f"A Type has at most {MAX_ACTIVE_DEFINITIONS} active details")
    row = TypeDetailDefinition(
        group_id=group_id, id=uuid7(), type_id=type_id, key=key, label=normalize_text(label, "label", 100),
        kind=kind, unit=normalize_text(unit, "unit", 20, optional=True), position=position,
        options=normalize_options(options) if options is not None else None, splits_display=splits_display)
    session.add(row)
    session.flush()
    return row


def value_fields(definition: TypeDetailDefinition, value) -> dict:
    """The typed columns of one PlacementDetailValue for this definition."""
    kind, column = definition.kind, "text_value"
    if kind in TEXT_LIMITS:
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
