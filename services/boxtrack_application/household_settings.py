"""Household settings: the default currency (#251).

It only prefills new money entries. Changing it touches no other record: every
recorded or imported amount keeps its own currency.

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


def _record(currency, version):
    return {"defaultCurrency": currency, "version": version}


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

    def get(self, *, account_id: UUID, group_id: UUID) -> dict:
        _require_uuidv7(account_id, "authenticated account ID")
        _require_uuidv7(group_id, "household ID")
        if self._check_access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")
        with self._transaction(group_id) as session:
            return _record(*read_household_settings(session))

    def update(self, payload: Mapping, *, account_id: UUID, group_id: UUID,
               expected_version: int | None = None, idempotency_key: str | None = None) -> dict:
        """A retry with the same key returns the original result, before any
        version is compared. There is no Undo: changing it back is the same edit."""
        authorize_write(self._check_access, self._check_permission, account_id, group_id, MANAGE_PERMISSION)
        require_expected_version(expected_version)
        if not isinstance(payload, Mapping) or set(payload) != {"defaultCurrency"}:
            raise ValueError("Only defaultCurrency can be changed")
        currency = require_currency(payload["defaultCurrency"])
        key = normalize_idempotency_key(idempotency_key)
        if key is None:
            raise ValueError("Receipt key required")

        def change():
            row = lock_household_settings(session)
            if row.version != expected_version:
                raise InventoryVersionMismatch("Inventory version changed")
            if row.version == MAX_VERSION:
                raise OverflowError("Inventory version exhausted")
            previous, row.default_currency = row.default_currency, currency
            # As in every metadata edit, also when the code stays the same.
            row.version += 1
            session.flush()
            append_activity(session, account_id=account_id, kind="metadata_changed", subject_type="household",
                            subject_id=group_id, details={
                                "fields": ["defaultCurrency"], "previousCurrency": previous,
                                "defaultCurrency": currency, "version": row.version})
            return _record(row.default_currency, row.version)

        with self._transaction(group_id) as session:
            return create_once(session, account_id=account_id, operation="updateHouseholdSettings", key=key,
                               payload={"expectedVersion": expected_version, "defaultCurrency": currency}, create=change)
