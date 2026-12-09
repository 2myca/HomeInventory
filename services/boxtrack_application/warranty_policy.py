"""Internal named extension definitions, independent of historical purchase terms."""
from collections.abc import Mapping

from .warranty import CalendarTerm, ExtensionTerms
from .write_validation import normalize_text

POLICY_FIELDS = {
    "name": "name", "mode": "mode", "fixedDuration": "fixed_duration",
    "fixedUnit": "fixed_unit", "capDuration": "cap_duration",
    "capUnit": "cap_unit", "capBasis": "cap_basis",
}


def _term(value, unit):
    if value is None and unit is None:
        return None
    return CalendarTerm(value, unit)


def policy_extension_terms(payload):
    """Convert explicit policy fields to independent immutable calculation inputs.

    A definition or its read projection may supply the fields. Identity, name,
    version and other metadata do not affect the calculation. This function
    neither chooses a policy nor asserts that it applies to a purchase.
    """
    required = set(POLICY_FIELDS) - {"name"}
    if not isinstance(payload, Mapping) or not required <= set(payload):
        raise ValueError("All warranty extension fields are required")
    return ExtensionTerms(
        mode=payload["mode"],
        fixed=_term(payload["fixedDuration"], payload["fixedUnit"]),
        cap=_term(payload["capDuration"], payload["capUnit"]),
        cap_basis=payload["capBasis"],
    )


def normalize_warranty_policy(payload):
    """Require explicit paired terms; never infer a card's coverage or eligibility."""
    if not isinstance(payload, Mapping) or set(payload) != set(POLICY_FIELDS):
        raise ValueError("All warranty policy fields are required")
    name = normalize_text(payload["name"], "name", 200)
    terms = policy_extension_terms(payload)
    return {**dict(payload), "name": name, "mode": terms.mode}


def warranty_policy_record(row):
    """Current definition only; not a historical applicability assertion."""
    return {"id": str(row.id), "groupId": str(row.group_id), "version": row.version,
            **{key: getattr(row, attr) for key, attr in POLICY_FIELDS.items()}}


def purchase_warranty_record(placement, purchase, snapshot, current_version):
    """Internal read model; estimates use only the recorded immutable terms."""
    from .records import asset_purchase_record
    from .warranty import extended_expiry_estimate

    result = asset_purchase_record(placement, purchase)
    if snapshot is None:
        result.update(policy=None, estimatedExtendedExpiry=None)
        return result
    terms = {key: getattr(snapshot, attr) for key, attr in POLICY_FIELDS.items()}
    estimate = extended_expiry_estimate(purchase.purchase_date, purchase.warranty_duration,
                                       purchase.warranty_unit, policy_extension_terms(terms))
    result.update(policy={"id": str(snapshot.policy_id), "version": snapshot.policy_version,
                          **terms, "currentVersion": current_version},
                  estimatedExtendedExpiry=estimate.isoformat() if estimate is not None else None)
    return result
