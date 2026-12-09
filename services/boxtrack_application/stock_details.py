"""Explicit batch facts and purpose allocation for existing stock."""
from collections.abc import Mapping
from datetime import date
import re

from .write_validation import normalize_text
from .quantities import require_count


def normalize_stock_details(payload, *, quantity_parser=require_count):
    if not isinstance(payload, Mapping):
        raise ValueError("Invalid stock details")
    action = payload.get("action")
    if action == "allocate":
        if set(payload) != {"action", "quantity", "purpose"}:
            raise ValueError("Explicit quantity and purpose required")
        quantity, purpose = payload["quantity"], payload["purpose"]
        if purpose not in (None, "household", "sale"):
            raise ValueError("Invalid allocation")
        return action, {"quantity": quantity_parser(quantity), "purpose": purpose}
    keys = {"action", "batchCode", "producedOn", "expiresOn"}
    if action not in ("createLot", "editLot") or set(payload) != (keys | {"lotVersion"} if action == "editLot" else keys):
        raise ValueError("Explicit lot facts required")
    def calendar(value):
        if value is None:
            return None
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("Invalid calendar date")
        result = date.fromisoformat(value)
        if result.year < 1000:
            raise ValueError("Date out of range")
        return result
    produced, expires = calendar(payload["producedOn"]), calendar(payload["expiresOn"])
    if produced is not None and expires is not None and produced > expires:
        raise ValueError("Expiry precedes production")
    fields = {"batch_code": normalize_text(payload["batchCode"], "batchCode", 200, optional=True),
              "produced_on": produced, "expires_on": expires}
    return action, fields


def stock_details_record(placement, lot):
    return {"placementId": str(placement.id), "itemId": str(placement.item_id),
            "version": placement.version, "quantity": placement.quantity,
            "assetId": str(placement.asset_id) if placement.asset_id else None,
            "purpose": placement.purpose,
            "lot": None if lot is None else {"id": str(lot.id), "version": lot.version,
                "batchCode": lot.batch_code,
                "producedOn": lot.produced_on.isoformat() if lot.produced_on else None,
                "expiresOn": lot.expires_on.isoformat() if lot.expires_on else None}}
