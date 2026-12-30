"""Type details on the wire and computed display grouping (#178). Reads only;
the writes are in detail_writes.py.

Never put a detail value, "Store" or a barcode into activity, recents,
receipts or logs. Only the authorized projections below return them.
"""
from dataclasses import replace
from decimal import Decimal
import hashlib
import json

from services.boxtrack_persistence.inventory import Page

CHOICES = ("choice_single", "choice_multi")
MAX_LISTED_MEMBERS = 50
MAX_GROUP_SEGMENTS = 200  # read or changed together (#263)
GROUP_READS = 3  # tries, when members disappear while they are read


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


def definition_state(row) -> dict:
    """A definition where archived ones are possible too: their own list and writes."""
    return {**definition_record(row), "archived": row.archived_at_ms is not None}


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


def _group_values(row, definitions, values) -> tuple:
    """Same Type, Place and splitting values: equal tuples, one group.

    "Not recorded" counts as a value of its own, except that a yes/no detail
    without an answer is assumed no. Display only: merging still compares what
    is stored (segment_identity.py).
    """
    recorded = {value.definition_id: canonical_value(value) for value in values}
    parts = []
    for definition in definitions:
        value = recorded.get(definition.id, False if definition.kind == "yes_no" else None)
        parts.append((str(definition.id), tuple(value) if isinstance(value, list) else value))
    # By definition ID, so reordering or relabelling a detail keeps the key.
    return str(row.item_id), _place(row), tuple(sorted(parts, key=lambda part: part[0]))


def _group_key(group: tuple) -> str:
    """Hashed, so that the key carries no readable value."""
    encoded = json.dumps(group, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()


def _group_label(name, definitions, values) -> str:
    """Type name and what is worth saying: Cable (3', White, Braided).

    A detail that is not recorded is left out. A yes/no detail reads as its own
    name when yes and is left out when no; "Yes" alone would mean nothing.
    """
    recorded = {value.definition_id: value for value in values}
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
                          for name, purpose in (("household", "household"), ("sale", "sale"), ("unassigned", None))}}


def _group_members(service, rows) -> dict:
    """The first members, for an exact read only: a list would repeat them on
    every row. `member_page` expands a whole group."""
    first = sorted(rows, key=lambda row: row.id)[:MAX_LISTED_MEMBERS]
    return {"members": [{"placementId": str(row.id), "quantity": service._segment_quantity(row),
                         "purpose": row.purpose} for row in first],
            "memberCount": len(rows), "membersTruncated": len(rows) > len(first)}


def _display_groups(reader, placements, details):
    """The whole groups of these segments, from their already read `details`."""
    splitting = {type_id: [row for row in rows if row.splits_display]
                 for type_id, rows in reader.type_definitions({row.item_id for row in placements}).items()}
    split_ids = {definition.id for rows in splitting.values() for definition in rows}
    # A used-up segment is never a member, not even of the group of its own row,
    # so members do not depend on the page or filter. The rows' own stock is
    # included again in case one moved between the two statements.
    segments = {row.id: row for row in (*reader.segments_beside(placements), *placements) if row.quantity > 0}
    values = {row_id: [value for value, _ in pairs if value.definition_id in split_ids]
              for row_id, pairs in details.items()}
    values.update(reader.splitting_values(
        [row.id for row in segments.values() if row.id not in values and splitting.get(row.item_id)], split_ids))
    group_of = lambda row: _group_values(row, splitting.get(row.item_id, ()), values.get(row.id, ()))
    groups = {}
    for row in segments.values():
        groups.setdefault(group_of(row), []).append(row)
    return splitting, values, groups, group_of


def group_segments(reader, placement) -> list:
    """Every segment that shows as one row with `placement`, by ID.

    Anchored on a segment, because a group key is not an identity: it changes
    with the values. The anchor itself is a member only while it has stock.
    This order is the one in which a change of some units takes them.
    """
    *_, groups, group_of = _display_groups(reader, [placement], reader.detail_values({placement.id}))
    return sorted(groups.get(group_of(placement), ()), key=lambda row: row.id)


def member_page(service, reader, placement, page, page_size) -> Page:
    """One page of `group_segments`."""
    rows = group_segments(reader, placement)
    start = (page - 1) * page_size
    return Page(tuple({"placementId": str(row.id), "quantity": service._segment_quantity(row),
                       "purpose": row.purpose, "version": row.version} for row in rows[start:start + page_size]),
                len(rows), page, page_size)


def group_token(rows) -> str:
    """Stands for exactly these members at exactly these versions (#263).

    Hashed, because 200 IDs would not fit safely in a header. Every change of a
    segment advances its version, so an equal token means unchanged members.
    """
    encoded = json.dumps([[str(row.id), row.version] for row in rows], separators=(",", ":"))
    return hashlib.sha256(encoded.encode("ascii")).hexdigest()


def _shared(values) -> dict:
    """The value that all members have, or mixed. None is "not recorded" and
    differs from every value, also from a recorded no."""
    mixed = any(value != values[0] for value in values)
    return {"mixed": mixed, "value": values[0] if values and not mixed else None}


def group_details(service, reader, placement, rows) -> dict | None:
    """What the members `rows` have in common: never the value of one of several.

    `rows`, with their versions, were read before anything here. If a member
    changes in between, the token is the older one and a change with it is
    refused; the other way round it would overwrite values nobody saw.

    None if a member is gone, because its split was undone in between: what
    the others share is not what all of them shared. The facts are read last,
    so a member that has them also had its values.
    """
    ids = [row.id for row in rows]
    recorded, facts = reader.detail_values(ids), reader.segment_facts(ids)
    if {fact.placement.id for fact in facts} != set(ids):
        return None
    # An archived detail as long as a member has a value, which can be cleared.
    definitions = {row.id: row for row in reader.type_definitions([placement.item_id]).get(placement.item_id, ())}
    definitions.update((definition.id, definition) for pairs in recorded.values() for _, definition in pairs)
    values = {row_id: {definition.id: value for value, definition in pairs} for row_id, pairs in recorded.items()}
    details = []
    for definition in sorted(definitions.values(), key=lambda row: (row.archived_at_ms is not None, row.position, row.key)):
        found = [values.get(row_id, {}).get(definition.id) for row_id in ids]
        shared = _shared([canonical_value(value) if value is not None else None for value in found])
        details.append({"definition": definition_state(definition), **shared,
                        "display": display_value(found[0], definition) if shared["value"] is not None else None})
    one_unit = len(rows) == 1 and rows[0].quantity_unit == "count" and rows[0].quantity == 1
    return {"placementId": str(placement.id), "itemId": str(placement.item_id), "token": group_token(rows),
            "memberCount": len(rows), **_group_stock(service, rows, placement.quantity_unit), "details": details,
            "purchasedOn": _shared([fact.placement.purchased_on.isoformat() if fact.placement.purchased_on else None
                                    for fact in facts]),
            "purchaseStore": _shared([fact.placement.purchase_store for fact in facts]),
            "records": _unit_records(service, facts[0]) if one_unit else None,
            "recordCounts": _record_counts(facts)}


def _unit_records(service, fact) -> dict:
    """The read-only records of a single unit, as their own reads return them."""
    from .warranty_policy import purchase_warranty_record
    purchase = purchase_warranty_record(fact.placement, fact.purchase, fact.warranty, fact.policy_version)
    return {"asset": service._placement_asset_record(fact.placement, fact.asset)["asset"],
            "lot": service._stock_details_record(fact.placement, fact.lot)["lot"],
            **{name: purchase[name] for name in ("purchase", "policy", "estimatedExtendedExpiry")}}


def _record_counts(facts) -> dict:
    """How many members have each read-only record."""
    count = lambda found: sum(value is not None for value in found)
    return {"serialNumber": count(fact.asset and fact.asset.serial_number for fact in facts),
            "modelNumber": count(fact.asset and fact.asset.model_number for fact in facts),
            "batchCode": count(fact.lot and fact.lot.batch_code for fact in facts),
            "expiresOn": count(fact.lot and fact.lot.expires_on for fact in facts),
            "purchase": count(fact.purchase for fact in facts),
            "warranty": count(fact.warranty or (fact.purchase and fact.purchase.warranty_duration) for fact in facts)}


def match_records(service, reader, matches, *, list_members=False) -> tuple[dict, ...]:
    """Stock, box-contents and Find rows, with details and their display group.

    A group is always whole: a page or a filter, such as "For sale", never
    hides part of its total. `byPurpose` says how much is meant for what.
    """
    records = tuple(service._search_record(match) for match in matches)
    if not service._type_details or not matches:
        return records
    placements = [match.placement for match in matches]
    details = reader.detail_values({row.id for row in placements})  # everything, for this page alone
    splitting, values, groups, group_of = _display_groups(reader, placements, details)
    result, stock = [], {}
    for match, record in zip(matches, records):
        row = match.placement
        group = group_of(row)
        if group not in stock:
            stock[group] = _group_stock(service, groups.get(group, ()), row.quantity_unit)
        shown = {"key": _group_key(group), "label": _group_label(match.item.name, splitting.get(row.item_id, ()),
                                                                values.get(row.id, ())), **stock[group]}
        if list_members:
            shown.update(_group_members(service, groups.get(group, ())))
        result.append({**record, "details": [detail_record(*pair) for pair in details.get(row.id, ())],
                       "purchasedOn": row.purchased_on.isoformat() if row.purchased_on else None,
                       "purchaseStore": row.purchase_store, "purpose": row.purpose, "displayGroup": shown})
    return tuple(result)


def match_page(service, reader, page):
    return replace(page, items=match_records(service, reader, page.items))
