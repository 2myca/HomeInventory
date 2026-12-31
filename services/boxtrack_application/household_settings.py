"""Household settings: the default currency (#251) and online barcode lookup (#237).

The currency only prefills new money entries. Changing it touches no other
record: every recorded or imported amount keeps its own currency. Turning online
lookup off means that no barcode of this household is sent to a provider.

Every member can read it. Only the household owner can change it: that needs
the manage permission, because in the hosted plan adults who are not the owner
have the update permission too.

Since #274 both are settings of the registry (settings.py). This is the older
contract on top of it: the values that apply to the household, and a change at
the household level. It keeps its own version, receipts and history.
"""
from collections.abc import Mapping
from uuid import UUID

from sqlalchemy.engine import Engine

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.household_settings import DOCUMENT, lock_household_settings
from services.boxtrack_persistence.setting_types import Level, SettingKey, resolve, setting_type
from services.boxtrack_persistence.setting_values import lock_settings, read_settings
from .activity import append_activity
from .inventory_reads import InventoryNotFound, ReadAccessCheck, _require_uuidv7
from .inventory_updates import InventoryVersionMismatch, require_expected_version
from .settings import MANAGE_PERMISSION, SettingContext, advance, change_setting, get_setting
from .write_validation import PermissionCheck, authorize_write, normalize_idempotency_key

# What the history calls the value before a change.
PREVIOUS = {"defaultCurrency": "previousCurrency", "onlineLookup": "previousOnlineLookup"}


def _record(session):
    version, stored = read_settings(session, DOCUMENT.values())
    return {**{name: resolve(setting_type(key), stored[key]).value for name, key in DOCUMENT.items()}, "version": version}


def _answer(record, can_manage):
    """`canManage` is about the caller, now. So it is never stored, also not in a receipt."""
    # A receipt from before 0041 does not have onlineLookup, which was on for everyone.
    return {"onlineLookup": True, **record, "canManage": can_manage}


def _changes(payload):
    """One or both settings, validated; anything else is refused."""
    if not isinstance(payload, Mapping) or not payload or not set(payload) <= set(DOCUMENT):
        raise ValueError("Only defaultCurrency and onlineLookup can be changed")
    return {name: setting_type(DOCUMENT[name]).require(value) for name, value in payload.items()}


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
        return self._transaction(group_id)

    def get(self, *, account_id: UUID, group_id: UUID) -> dict:
        """With `canManage`: whether this account may change them. It tells a screen
        what to offer and grants nothing; `update` authorizes every change itself."""
        with self._read(account_id, group_id) as session:
            record = _record(session)
        return _answer(record, self._check_permission(account_id, group_id, MANAGE_PERMISSION) is True)

    def online_lookup(self, *, account_id: UUID, group_id: UUID) -> bool:
        """For the barcode lookup (#237), which does not care who may change it."""
        with self._read(account_id, group_id) as session:
            return get_setting(SettingKey.LOOKUP_ONLINE, SettingContext(session, account_id))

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
            # Both, also for a change of one: the answer has both.
            lock_settings(session, DOCUMENT.values())
            document = lock_household_settings(session)
            if document.version != expected_version:
                raise InventoryVersionMismatch("Inventory version changed")
            details = {"fields": sorted(changes), **changes}
            for name in sorted(changes):
                _, _, details[PREVIOUS[name]] = change_setting(
                    session, setting_type(DOCUMENT[name]), Level.HOUSEHOLD, changes[name], account_id=account_id)
            # As in every metadata edit, also when the value stays the same.
            advance(document)
            session.flush()
            append_activity(session, account_id=account_id, kind="metadata_changed", subject_type="household",
                            subject_id=group_id, details={**details, "version": document.version})
            return _record(session)

        with self._transaction(group_id) as session:
            saved = create_once(session, account_id=account_id, operation="updateHouseholdSettings", key=key,
                                payload={"expectedVersion": expected_version, **changes}, create=change)
        return _answer(saved, True)  # authorized above, also for a retry
