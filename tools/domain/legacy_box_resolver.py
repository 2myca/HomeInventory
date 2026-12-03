"""Private legacy printed-box resolution boundary, NOT a public API.

A QR number is a locator, never a credential. Before any database lookup the
caller must supply a verified authorization decision from its trusted identity
provider. This module cannot derive that decision from HTTP headers, query
strings, client-supplied household IDs, or the development identity stub.

Future GroundCore integration must provide a separately verified decision.
No Flask route or redirect is installed by this module.
"""
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID


class LegacyBoxDenied(PermissionError):
    """No verified permission for the requested household/installation."""


@dataclass(frozen=True)
class VerifiedInventoryReader:
    """Created only by a future trusted authorization adapter (not an API body).

    This value is deliberately a typed boundary, not proof of a real login.
    The caller must validate membership/role and supply this decision.
    """
    household_id: str
    allowed_source_installations: frozenset[str]
    can_view_inventory: bool


def parse_legacy_box_query(value: str) -> int | None:
    """Strict parser for the legacy query component `?box=42`.

    This rejects duplicates, empty/negative/huge values, malformed syntax,
    other parameters and fragments; never accepts a URL to an arbitrary host.
    Invalid QR values resolve to a generic not-found at the eventual API.
    """
    if not isinstance(value, str) or len(value) > 64:
        return None
    if not value.startswith("?") or "#" in value:
        return None
    query = value[1:]
    # Avoid ambiguous percent decoding and parallel parameters entirely.
    if not query.startswith("box=") or "&" in query or ";" in query:
        return None
    number = query[4:]
    if not number.isascii() or not number.isdigit() or number.startswith("0"):
        return None
    if len(number) > 18:
        return None
    parsed = int(number)
    return parsed if 0 < parsed <= 9223372036854775807 else None


def resolve_printed_box(connection, *, source_installation: str,
                        number: int, decision: VerifiedInventoryReader):
    """Resolve only a previously staged, household-authorized printed number.

    Returns an opaque UUID string or None, without box labels, contents,
    household identifiers or sensitive metadata. Callers must not reveal
    whether unauthorized boxes exist; deny/unknown should both map to 404.
    """
    if not isinstance(decision, VerifiedInventoryReader):
        raise LegacyBoxDenied("Verified inventory authorization is required")
    if (not decision.can_view_inventory or
            not decision.household_id or not decision.household_id.strip() or
            not isinstance(decision.allowed_source_installations, frozenset) or
            source_installation not in decision.allowed_source_installations):
        raise LegacyBoxDenied("No household inventory permission")
    if (not isinstance(source_installation, str) or not source_installation.strip()
            or type(number) is not int or number <= 0 or number > 9223372036854775807):
        return None

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT map.container_id::text "
            "FROM boxtrack_migration.box_number_map AS map "
            "JOIN boxtrack_migration.batch AS batch "
            "  ON batch.source_installation=map.source_installation "
            " AND batch.household_id=map.household_id "
            "JOIN boxtrack_migration.source_row AS record "
            "  ON record.source_installation=map.source_installation "
            " AND record.household_id=map.household_id "
            " AND record.id=map.container_id AND record.source_table='boxes' "
            "WHERE map.source_installation=%s AND map.household_id=%s "
            "AND map.legacy_box_number=%s AND batch.status='verified-staging'",
            (source_installation, decision.household_id, number),
        )
        rows = cursor.fetchall()
    if len(rows) != 1:
        return None
    try:
        return str(UUID(rows[0][0]))
    except (ValueError, TypeError, AttributeError):
        return None
