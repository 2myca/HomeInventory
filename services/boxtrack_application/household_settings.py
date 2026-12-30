"""Household settings: the default currency (#251) and online barcode lookup (#237).

The currency only prefills new money entries. Changing it touches no other
record: every recorded or imported amount keeps its own currency. Turning online
lookup off means that no barcode of this household is sent to a provider.

Every member can read it. Only the household owner can change it: that needs
the manage permission, because in the hosted plan adults who are not the owner
have the update permission too.
"""
from collections.abc import Mapping
from uuid import UUID

from sqlalchemy.engine import Engine

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.currencies import require_currency
from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.household_settings import lock_household_settings, read_household_settings
from .activity import append_activity
from .inventory_reads import InventoryNotFound, ReadAccessCheck, _require_uuidv7
from .inventory_updates import MAX_VERSION, InventoryVersionMismatch, require_expected_version
from .write_validation import PermissionCheck, authorize_write, normalize_idempotency_key

# For every owner-only household action, not only settings (docs/DECISIONS.md, 2026-12-29).
MANAGE_PERMISSION = "boxtrack.household.manage"


def _record(row):
    return {"defaultCurrency": row.default_currency, "onlineLookup": row.online_lookup, "version": row.version}


def _answer(record, can_manage):
    """`canManage` is about the caller, now. So it is never stored, also not in a receipt."""
    # A receipt from before 0041 does not have onlineLookup, which was on for everyone.
    return {"onlineLookup": True, **record, "canManage": can_manage}


def _changes(payload):
    """One or both settings, validated; anything else is refused."""
    if not isinstance(payload, Mapping) or not payload or not set(payload) <= {"defaultCurrency", "onlineLookup"}:
        raise ValueError("Only defaultCurrency and onlineLookup can be changed")
    if "defaultCurrency" in payload:
        require_currency(payload["defaultCurrency"])
    if type(payload.get("onlineLookup", True)) is not bool:
        raise ValueError("onlineLookup is true or false")
    return dict(payload)


class HouseholdSettingsService:
    def __init__(self, engine: Engine, *, check_access: ReadAccessCheck,
                 check_permission: PermissionCheck, canonical_quantities: bool = False):
        if not callable(check_access) or not callable(check_permission):
            raise TypeError("Trusted inventory access and permission checks are required")
        if type(canonical_quantities) is not bool:
            raise TypeError("Explicit internal quantity contract required")
        self._engine = engine
        self._check_access = check_access
        self._check_permission = check_permission
        self._canonical_quantities = canonical_quantities

    def _transaction(self, group_id):
        return inventory_session(self._engine, authorized_group_id=group_id,
                                 quantity_contract=2 if self._canonical_quantities else 1)

    def _read(self, account_id, group_id):
        _require_uuidv7(account_id, "authenticated account ID")
        _require_uuidv7(group_id, "household ID")
        if self._check_access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")
        with self._transaction(group_id) as session:
            return read_household_settings(session)

    def get(self, *, account_id: UUID, group_id: UUID) -> dict:
        """With `canManage`: whether this account may change them. It tells a screen
        what to offer and grants nothing; `update` authorizes every change itself."""
        settings = self._read(account_id, group_id)
        return _answer(_record(settings), self._check_permission(account_id, group_id, MANAGE_PERMISSION) is True)

    def online_lookup(self, *, account_id: UUID, group_id: UUID) -> bool:
        """For the barcode lookup (#237), which does not care who may change it."""
        return self._read(account_id, group_id).online_lookup

    def update(self, payload: Mapping, *, account_id: UUID, group_id: UUID,
               expected_version: int | None = None, idempotency_key: str | None = None) -> dict:
        """A retry with the same key returns the original result, before any
        version is compared. There is no Undo: changing it back is the same edit."""
        authorize_write(self._check_access, self._check_permission, account_id, group_id, MANAGE_PERMISSION)
        require_expected_version(expected_version)
        changes = _changes(payload)
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")

        def change():
            row = lock_household_settings(session)
            if row.version != expected_version:
                raise InventoryVersionMismatch("Inventory version changed")
            if row.version == MAX_VERSION:
                raise OverflowError("Inventory version exhausted")
            details = {"fields": sorted(changes), **changes}
            if "defaultCurrency" in changes:
                details["previousCurrency"], row.default_currency = row.default_currency, changes["defaultCurrency"]
            if "onlineLookup" in changes:
                details["previousOnlineLookup"], row.online_lookup = row.online_lookup, changes["onlineLookup"]
            # As in every metadata edit, also when the value stays the same.
            row.version += 1
            session.flush()
            append_activity(session, account_id=account_id, kind="metadata_changed", subject_type="household",
                            subject_id=group_id, details={**details, "version": row.version})
            return _record(row)

        with self._transaction(group_id) as session:
            saved = create_once(session, account_id=account_id, operation="updateHouseholdSettings", key=key,
                                payload={"expectedVersion": expected_version, **changes}, create=change)
        return _answer(saved, True)  # authorized above, also for a retry
