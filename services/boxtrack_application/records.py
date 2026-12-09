"""Explicit wire-field mapping shared by inventory read and create use cases."""
from uuid import UUID

from services.boxtrack_persistence.inventory import SearchMatch
from services.boxtrack_persistence.models import CatalogueItem, Container, Location, Placement
from .warranty import manufacturer_expiry_estimate


def _uuid(value: UUID | None) -> str | None:
    return str(value) if value is not None else None


def _identity(record):
    return {"id": str(record.id), "groupId": str(record.group_id)}


def location_record(row: Location):
    return {**_identity(row), "version": row.version, "name": row.name, "parentId": _uuid(row.parent_id)}


CONTAINER_DETAIL_FIELDS = {
    "containerType": "container_type",
    "size": "relative_size",
    "bodyColor": "body_color",
    "lidColor": "lid_color",
    "storedFor": "stored_for",
    "qrStatus": "qr_status",
    "contentsStatus": "contents_status",
}


def container_snapshot(result: dict) -> dict:
    """Adapt older receipts without consulting or changing current inventory."""
    return {**dict.fromkeys(CONTAINER_DETAIL_FIELDS), "version": 1, **result}


def container_record(row: Container):
    return {**_identity(row), "version": row.version, "number": row.number, "label": row.label,
            "description": row.description, "locationId": _uuid(row.location_id),
            "moveStatus": row.move_status,
            **{wire: getattr(row, attr) for wire, attr in CONTAINER_DETAIL_FIELDS.items()}}


def catalogue_record(row: CatalogueItem):
    return {**_identity(row), "version": row.version, "name": row.name, "upc": row.upc,
            "category": row.category}


def catalogue_text_record(row: CatalogueItem):
    """Local text projection, not part of shared list or receipt contracts."""
    return {"description": row.description, "notes": row.notes, "version": row.version}


def asset_purchase_record(row: Placement, purchase):
    estimate = (manufacturer_expiry_estimate(purchase.purchase_date, purchase.warranty_duration, purchase.warranty_unit)
                if purchase is not None else None)
    return {"placementId": str(row.id), "version": row.version, "assetId": _uuid(row.asset_id),
            "purchase": None if purchase is None else {
                "id": str(purchase.id),
                "purchaseDate": purchase.purchase_date.isoformat() if purchase.purchase_date else None,
                "amount": format(purchase.amount, ".4f") if purchase.amount is not None else None,
                "currency": purchase.currency, "store": purchase.store,
                "warrantyDuration": purchase.warranty_duration, "warrantyUnit": purchase.warranty_unit,
                "estimatedManufacturerExpiry": estimate.isoformat() if estimate is not None else None}}


def placement_asset_record(row: Placement, asset):
    return {"placementId": str(row.id), "version": row.version, "quantity": row.quantity,
            "asset": None if asset is None else {
                "id": str(asset.id), "serialNumber": asset.serial_number,
                "modelNumber": asset.model_number}}


def placement_record(row: Placement, *, quantity=None):
    if quantity is None:
        quantity = row.quantity
        if type(quantity) is not int:
            raise ValueError("Measured placement requires a newer inventory contract")
    return {**_identity(row), "version": row.version, "itemId": str(row.item_id),
            "containerId": _uuid(row.container_id), "locationId": _uuid(row.location_id),
            "locationNote": row.location_note, "quantity": quantity, "notes": row.notes}


def search_record(row: SearchMatch):
    effective_location = (row.container.location_id if row.container is not None
                          else row.placement.location_id)
    return {"item": catalogue_record(row.item), "placement": placement_record(row.placement),
            "container": container_record(row.container) if row.container is not None else None,
            "effectiveLocationId": _uuid(effective_location)}


