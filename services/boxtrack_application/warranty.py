"""Calendar-only manufacturer warranty estimate; never proof of coverage."""
from calendar import monthrange
from dataclasses import dataclass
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


@dataclass(frozen=True)
class CalendarTerm:
    value: int
    unit: str

    def __post_init__(self):
        if (type(self.value) is not int or not 1 <= self.value <= 10000
                or self.unit not in ("days", "months", "years")):
            raise ValueError("Invalid calendar term")


@dataclass(frozen=True)
class ExtensionTerms:
    """Explicit calculation inputs, not a persisted or verified policy."""
    mode: str
    fixed: CalendarTerm | None = None
    cap: CalendarTerm | None = None
    cap_basis: str | None = None

    def __post_init__(self):
        if self.mode == "fixed":
            if not isinstance(self.fixed, CalendarTerm):
                raise ValueError("Fixed extension requires a calendar term")
        elif self.mode != "double" or self.fixed is not None:
            raise ValueError("Invalid extension mode or fixed term")
        if self.cap is None:
            if self.cap_basis is not None:
                raise ValueError("Cap basis requires a cap")
        elif not isinstance(self.cap, CalendarTerm) or self.cap_basis not in ("total", "additional"):
            raise ValueError("Cap requires explicit total or additional basis")


def extended_expiry_estimate(purchase_date: date | None, duration: int | None,
                             unit: str | None, terms: ExtensionTerms | None) -> date | None:
    """Estimate an explicitly supplied extension, never infer eligibility.

    Double adds the original term to the manufacturer anniversary. A cap
    is measured from purchase (total) or manufacturer expiry (additional).
    It can restrict the extension, but never shorten manufacturer coverage.
    An unrepresentable future candidate can still be bounded by a valid cap.
    """
    manufacturer = manufacturer_expiry_estimate(purchase_date, duration, unit)
    if manufacturer is None or terms is None:
        return None
    if not isinstance(terms, ExtensionTerms):
        raise ValueError("Explicit extension terms required")
    extension = terms.fixed if terms.mode == "fixed" else CalendarTerm(duration, unit)
    candidate = manufacturer_expiry_estimate(manufacturer, extension.value, extension.unit)
    if terms.cap is None:
        return candidate
    anchor = purchase_date if terms.cap_basis == "total" else manufacturer
    cap = manufacturer_expiry_estimate(anchor, terms.cap.value, terms.cap.unit)
    if cap is None:
        # All inputs are valid here: an unrepresentable cap lies beyond date.max.
        return candidate
    if candidate is None:
        return max(manufacturer, cap)
    return max(manufacturer, min(candidate, cap))
