"""Calendar-only manufacturer warranty estimate; never proof of coverage."""
from calendar import monthrange
from datetime import date, timedelta


def manufacturer_expiry_estimate(purchase_date: date | None, duration: int | None,
                                 unit: str | None) -> date | None:
    """Return a purchase-date-based anniversary, or None if not calculable.

    Clamp to the last day of the target month; add the full term once.
    No default unit, timezone, inclusive-day subtraction or policy extension.
    A valid stored term can exceed the supported calendar; retain the facts.
    """
    if (type(purchase_date) is not date or purchase_date.year < 1000
            or type(duration) is not int or not 1 <= duration <= 10000
            or unit not in ("days", "months", "years")):
        return None
    try:
        if unit == "days":
            return purchase_date + timedelta(days=duration)
        months = duration * 12 if unit == "years" else duration
        year_offset, month_index = divmod(purchase_date.month - 1 + months, 12)
        year, month = purchase_date.year + year_offset, month_index + 1
        if year > date.max.year:
            return None
        return date(year, month, min(purchase_date.day, monthrange(year, month)[1]))
    except (OverflowError, ValueError):
        return None
