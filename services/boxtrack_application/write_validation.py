"""Shared validation and fail-closed permission boundary for ordinary writes."""
from collections.abc import Callable
from uuid import UUID

from .inventory_reads import InventoryNotFound, _require_uuidv7

PermissionCheck = Callable[[UUID, UUID, str], bool]


class InventoryWriteForbidden(PermissionError):
    """The authenticated caller lacks the required live permission."""


def normalize_text(value, field: str, limit: int, *, optional: bool = False):
    if value is None and optional:
        return None
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\x00" in value:
        raise ValueError(f"{field} must be non-blank text of at most {limit} characters")
    return value.strip()


def authorize_write(check_access, check_permission, account_id, group_id, permission):
    _require_uuidv7(account_id, "authenticated account ID")
    _require_uuidv7(group_id, "household ID")
    if check_access(account_id, group_id) is not True:
        raise InventoryNotFound("Inventory not found")
    if check_permission(account_id, group_id, permission) is not True:
        raise InventoryWriteForbidden("Inventory write permission required")


def normalize_idempotency_key(key):
    if key is None:
        return None
    if (not isinstance(key, str) or not key.strip() or len(key) > 64
            or any(ord(char) < 32 or ord(char) == 127 for char in key)):
        raise ValueError("Invalid Idempotency-Key")
    return key




def parse_body_uuid(value, field):
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a UUIDv7 string")
    try:
        result = UUID(value)
    except ValueError:
        raise ValueError(f"{field} must be a UUIDv7 string") from None
    _require_uuidv7(result, field)
    if str(result) != value.lower():
        raise ValueError(f"{field} must be a UUIDv7 string")
    return result


