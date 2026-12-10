"""Explicit v2 projections for current rows and immutable stock receipts.

No quantity inference from numeric magnitude, no generic recursive JSON
rewriting, no database lookup for historical count snapshots.
"""
from collections.abc import Mapping
from decimal import Decimal

from services.boxtrack_persistence.quantity_column import project_storage_amount
from .quantities import CANONICAL, Quantity
from .records import catalogue_record, placement_record, container_record, placement_asset_record
from .stock_details import stock_details_record
from .activity import activity_record


def wire_amount(value, unit):
    return Quantity(Decimal(project_storage_amount(value, unit)), unit).to_wire()


def canonical_catalogue(row):
    if row.quantity_unit not in CANONICAL:
        raise ValueError("Invalid stored catalogue basis")
    return {**catalogue_record(row), "quantityUnit": row.quantity_unit}


def canonical_placement(row):
    return placement_record(row, quantity=wire_amount(row.quantity, row.quantity_unit))


def canonical_match(match):
    row, item, box = match.placement, match.item, match.container
    if row.quantity_unit != item.quantity_unit:
        raise ValueError("Incompatible catalogue and stock basis")
    effective = box.location_id if box is not None else row.location_id
    return {"item": canonical_catalogue(item), "placement": canonical_placement(row),
            "container": container_record(box) if box is not None else None,
            "effectiveLocationId": str(effective) if effective is not None else None}


def canonical_stock_details(row, lot):
    return {**stock_details_record(row, lot), "quantity": wire_amount(row.quantity, row.quantity_unit)}


def canonical_asset(row, asset):
    if asset is not None and row.quantity_unit != "count":
        raise ValueError("Measured stock cannot have an individual asset")
    return {**placement_asset_record(row, asset), "quantity": wire_amount(row.quantity, row.quantity_unit)}


def historical_amount(value):
    """Count receipts predating v2 used int; measured ones store canonical JSON."""
    if type(value) is int:
        return wire_amount(value, "count")
    if not isinstance(value, Mapping):
        raise ValueError("Invalid historical quantity")
    return Quantity.from_wire(value, expected_unit=value.get("unit"), allow_zero=True).to_wire()


def quantity_response(record):
    return {**record, "quantity": historical_amount(record["quantity"])}


def canonical_activity(row):
    record = activity_record(row)
    # Only documented stock snapshot fields, never purchase amounts,
    # versions, IDs, actor information or arbitrary JSON keys.
    if row.subject_type == "placement":
        details = record["details"]
        fields = ("quantity", "beforeQuantity", "remainingQuantity")
        record["details"] = {**details, **{key: historical_amount(details[key])
                              for key in fields if key in details}}
    return record


def normalized_production_quantity(value):
    """Validated receipt form: legacy integer count or canonical measured object."""
    from .stock_quantities import requested_quantity
    return requested_quantity(value, canonical=type(value) is not int)


def canonical_recipe_response(record):
    return {**record, **{key: [quantity_response(line) for line in record[key]]
                        for key in ("inputs", "outputs")}}


def canonical_production_response(record):
    return {**record, "inputs": [
        {**quantity_response(line), "beforeQuantity": historical_amount(line["beforeQuantity"]),
         "remainingQuantity": historical_amount(line["remainingQuantity"])}
        for line in record["inputs"]],
        "outputs": [quantity_response(line) for line in record["outputs"]]}
