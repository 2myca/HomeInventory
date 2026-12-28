"""Type details on the wire and computed display grouping (#178). Reads only.

Never put a detail value, "Store" or a barcode into activity, recents,
receipts or logs. Only the authorized projections below return them.
"""
from dataclasses import replace
from decimal import Decimal
import hashlib
import json

CHOICES = ("choice_single", "choice_multi")


def _number(value: Decimal) -> str:
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def canonical_value(row):
    """JSON value that is equal exactly when two recorded values are equal."""
    if row.kind == "number":
        return _number(row.number_value)
    if row.kind == "date":
        return row.date_value.isoformat()
    if row.kind == "yes_no":
        return row.bool_value
    return sorted(row.choice_keys) if row.kind == "choice_multi" else row.text_value


def display_value(row, definition) -> str:
    value = canonical_value(row)
    if row.kind == "yes_no":
        return "Yes" if value else "No"
    if row.kind == "number" and definition.unit is not None:
        # 6" and 20°C, but 3.5 m.
        return value + (" " if definition.unit[0].isalnum() else "") + definition.unit
    if row.kind in CHOICES:
        chosen = [value] if row.kind == "choice_single" else value
        labels = {option["key"]: option["label"] for option in definition.options}
        # Option order for known keys; a key without an option stays visible.
        return " + ".join([labels[key] for key in labels if key in chosen]
                          + [key for key in chosen if key not in labels])
    return value


def definition_record(row) -> dict:
    return {"id": str(row.id), "version": row.version, "key": row.key, "label": row.label,
            "kind": row.kind, "unit": row.unit,
            "options": [{"key": option["key"], "label": option["label"]} for option in row.options]
                       if row.options is not None else None,
            "splitsDisplay": row.splits_display, "position": row.position}


def detail_record(row, definition) -> dict:
    return {"definitionId": str(definition.id), "key": definition.key, "label": definition.label,
            "kind": row.kind, "unit": definition.unit, "splitsDisplay": definition.splits_display,
            "archived": definition.archived_at_ms is not None,
            "value": canonical_value(row), "display": display_value(row, definition)}


def type_record(service, reader, item) -> dict:
    """One Type read; see `type_page`."""
    return type_records(service, reader, (item,))[0]


def type_records(service, reader, items) -> tuple[dict, ...]:
    if not service._type_details:
        return tuple(service._catalogue_record(item) for item in items)
    ids = [item.id for item in items]
    definitions, barcodes = reader.type_definitions(ids), reader.type_barcodes(ids)
    return tuple({**service._catalogue_record(item),
                  "barcodes": list(barcodes.get(item.id, ())),
                  "details": [definition_record(row) for row in definitions.get(item.id, ())],
                  "defaultWarrantyDuration": item.default_warranty_duration,
                  "defaultWarrantyUnit": item.default_warranty_unit} for item in items)


def type_page(service, reader, page):
    return replace(page, items=type_records(service, reader, page.items))


# --- Display grouping: computed on every read, never stored ------------------

def _place(row):
    # A box overrides a legacy redundant location, as everywhere else.
    if row.container_id is not None:
        return "container", str(row.container_id)
    return ("location", str(row.location_id)) if row.location_id is not None else ("none", None)


def _group_key(row, definitions, values) -> str:
    """Same Type, Place and splitting values. Hashed: it carries no readable value.

    Keyed by definition ID, so reordering or relabelling a detail keeps the key.
    "Not recorded" counts as a value of its own, except that a yes/no detail
    without an answer is assumed no. Display only: merging still compares what
    is stored (segment_identity.py).
    """
    recorded = {value.definition_id: canonical_value(value) for value, _ in values}
    parts = sorted((str(definition.id), recorded.get(definition.id, False if definition.kind == "yes_no" else None))
                   for definition in definitions)
    encoded = json.dumps([str(row.item_id), _place(row), [list(part) for part in parts]],
                         separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()


def _group_label(name, definitions, values) -> str:
    """Type name and what is worth saying: Cable (3', White, Braided).

    A detail that is not recorded is left out. A yes/no detail reads as its own
    name when yes and is left out when no; "Yes" alone would mean nothing.
    """
    recorded = {value.definition_id: value for value, _ in values}
    shown = []
    for definition in definitions:
        value = recorded.get(definition.id)
        if value is None or value.bool_value is False:
            continue
        shown.append(definition.label if value.kind == "yes_no" else display_value(value, definition))
    return f"{name} ({', '.join(shown)})" if shown else name


def _group_stock(service, rows, unit) -> dict:
    """The group's total, and how much of it is meant for what. May be empty."""
    total = lambda chosen: service._total_quantity(sum((row.quantity for row in chosen), 0), unit)
    return {"quantity": total(rows),
            "byPurpose": {name: total([row for row in rows if row.purpose == purpose])
                          for name, purpose in (("household", "household"), ("sale", "sale"), ("unassigned", None))},
            "members": [{"placementId": str(row.id), "quantity": service._segment_quantity(row),
                         "purpose": row.purpose} for row in rows]}


def match_records(service, reader, matches) -> tuple[dict, ...]:
    """Stock, box-contents and Find rows, with details and their display group.

    A group is always whole: a page or a filter, such as "For sale", never
    hides part of its total. `byPurpose` says how much is meant for what.
    """
    records = tuple(service._search_record(match) for match in matches)
    if not service._type_details or not matches:
        return records
    placements = [match.placement for match in matches]
    splitting = {type_id: [row for row in rows if row.splits_display]
                 for type_id, rows in reader.type_definitions({row.item_id for row in placements}).items()}
    # A used-up segment is never a member, not even of the group of its own row,
    # so members do not depend on the page or filter. The rows' own stock is
    # included again in case one moved between the two statements.
    segments = {row.id: row for row in (*reader.segments_beside(placements), *placements) if row.quantity > 0}
    segments = [segments[key] for key in sorted(segments)]
    # Only Types that split the display need every member's values.
    values = reader.detail_values({row.id for row in placements} | {
        row.id for row in segments if splitting.get(row.item_id)})
    groups = {}
    for row in segments:
        key = _group_key(row, splitting.get(row.item_id, ()), values.get(row.id, ()))
        groups.setdefault(key, []).append(row)
    result = []
    for match, record in zip(matches, records):
        row = match.placement
        definitions, recorded = splitting.get(row.item_id, ()), values.get(row.id, ())
        key = _group_key(row, definitions, recorded)
        result.append({**record, "details": [detail_record(*pair) for pair in recorded],
                       "purchasedOn": row.purchased_on.isoformat() if row.purchased_on else None,
                       "purchaseStore": row.purchase_store,
                       "displayGroup": {"key": key, "label": _group_label(match.item.name, definitions, recorded),
                                        **_group_stock(service, groups.get(key, ()), row.quantity_unit)}})
    return tuple(result)


def match_page(service, reader, page):
    return replace(page, items=match_records(service, reader, page.items))
