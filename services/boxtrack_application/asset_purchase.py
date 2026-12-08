"""Validate explicit purchase facts without estimating warranty coverage."""
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
import re

from .write_validation import normalize_text


def normalize_asset_purchase(payload):
    keys = {"purchaseDate", "amount", "currency", "store", "warrantyDuration", "warrantyUnit"}
    if not isinstance(payload, Mapping) or set(payload) != keys:
        raise ValueError("All purchase fields are required")
    raw_date = payload["purchaseDate"]
    purchase_date = None
    if raw_date is not None:
        if not isinstance(raw_date, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw_date):
            raise ValueError("Invalid purchase date")
        purchase_date = date.fromisoformat(raw_date)
        # MariaDB DATE supports 1000 through 9999 in the shared contract.
        if purchase_date.year < 1000:
            raise ValueError("Invalid purchase date")
    amount, currency = payload["amount"], payload["currency"]
    if (amount is None) != (currency is None):
        raise ValueError("Amount and currency must be provided together")
    if amount is not None:
        if not isinstance(amount, str) or not re.fullmatch(r"(0|[1-9][0-9]{0,11})(\.[0-9]{1,4})?", amount):
            raise ValueError("Invalid exact purchase amount")
        if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("Invalid currency code")
        amount = Decimal(amount)
    duration, unit = payload["warrantyDuration"], payload["warrantyUnit"]
    if (duration is None) != (unit is None):
        raise ValueError("Warranty duration and unit must be provided together")
    if duration is not None and (type(duration) is not int or not 1 <= duration <= 10000
                                 or unit not in ("days", "months", "years")):
        raise ValueError("Invalid warranty duration")
    return {"purchase_date": purchase_date, "amount": amount, "currency": currency,
            "store": normalize_text(payload["store"], "store", 200, optional=True),
            "warranty_duration": duration, "warranty_unit": unit}
