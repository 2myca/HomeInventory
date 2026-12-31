"""The settings registry in use (#274): effective values, and one change at one level.

`get_setting(SettingKey.LOOKUP_ONLINE, context)` is how code asks for a setting.
Which settings there are, and what they may hold, is in setting_types.py.

| Level | Who may change it |
| --- | --- |
| global | Who administers the instance: INSTANCE_PERMISSION |
| household | Who manages the household: MANAGE_PERMISSION |
| user | The account itself, and nobody else |

Every member of a household can read what applies to them. A value that is
locked at one level cannot be changed at the levels below it.
"""
from collections.abc import Mapping
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from services.boxtrack_persistence.creation_receipts import create_once
from services.boxtrack_persistence.database import inventory_session
from services.boxtrack_persistence.household_settings import DOCUMENT, lock_household_settings
from services.boxtrack_persistence.setting_types import (SETTING_TYPES, Level, SettingKey, SettingType, StoredValue,
                                                         is_locked_above, resolve, setting_type)
from services.boxtrack_persistence.setting_values import lock_setting, lock_settings, read_settings, store_setting
from .activity import append_activity
from .inventory_reads import InventoryNotFound, ReadAccessCheck, _require_uuidv7
from .inventory_updates import MAX_VERSION, InventoryVersionMismatch, require_expected_version
from .write_validation import PermissionCheck, authorize_write, normalize_idempotency_key

# For every owner-only household action, not only settings (docs/DECISIONS.md, 2026-12-29).
MANAGE_PERMISSION = "boxtrack.household.manage"
# For what concerns every household of the installation. Never implied by the one above.
INSTANCE_PERMISSION = "boxtrack.instance.manage"
PERMISSIONS = {Level.GLOBAL: INSTANCE_PERMISSION, Level.HOUSEHOLD: MANAGE_PERMISSION}


class SettingLocked(RuntimeError):
    """A less specific level has locked this setting."""


class SettingContext(NamedTuple):
    """For whom a setting is asked: the household of a scoped transaction and,
    for settings that an account can have for itself, the account."""
    session: Session
    account_id: UUID | None = None


def get_setting(key: SettingKey, context: SettingContext) -> Any:
    """The effective value. The caller has already checked access to the household."""
    setting = setting_type(key)
    _, stored = read_settings(context.session, [key], account_id=context.account_id)
    return resolve(setting, stored[key]).value


def advance(row) -> None:
    """The next version of the household's settings document, which must be locked."""
    if row.version == MAX_VERSION:
        raise OverflowError("Inventory version exhausted")
    row.version += 1


def change_setting(session: Session, setting: SettingType, level: Level, value: Any, *,
                   account_id: UUID, locked: bool | None = None, expected_version: int | None = None) -> tuple[StoredValue, StoredValue, Any]:
    """Save a checked value at one level: what it said before, what it says now,
    and the value that applied before. `locked` None leaves the lock as it is.

    The caller has locked the setting (`lock_settings`), so no level of it can
    change between the check here and the end of the transaction.
    """
    row = lock_setting(session, setting.key, level, account_id=account_id)
    if expected_version is not None and row.version != expected_version:
        raise InventoryVersionMismatch("Inventory version changed")
    if row.version == MAX_VERSION:
        raise OverflowError("Inventory version exhausted")
    _, stored = read_settings(session, [setting.key], account_id=account_id)
    if is_locked_above(setting, stored[setting.key], level):
        raise SettingLocked("The setting is locked")
    before = StoredValue(row.value, row.locked, row.version)
    applied = resolve(setting, stored[setting.key]).value
    # Without a value there is nothing to lock, so a reset also unlocks.
    store_setting(session, row, value, locked=value is not None and (row.locked if locked is None else locked),
                  account_id=account_id)
    return before, StoredValue(row.value, row.locked, row.version), applied


def _change(setting: SettingType, level: Level, payload) -> dict:
    """The request, validated; anything else is refused."""
    if level not in setting.levels:
        raise ValueError("The setting has no such level")
    if not isinstance(payload, Mapping) or "value" not in payload or not set(payload) <= {"value", "locked"}:
        raise ValueError("Only value and locked can be changed")
    if payload["value"] is not None:
        setting.require(payload["value"])
    if "locked" in payload:
        if type(payload["locked"]) is not bool:
            raise ValueError("locked is true or false")
        if payload["locked"] and (payload["value"] is None or not setting.can_lock_at(level)):
            raise ValueError("The setting cannot be locked like this")
    return dict(payload)


class SettingsService:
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

    def _require_access(self, account_id, group_id):
        _require_uuidv7(account_id, "authenticated account ID")
        _require_uuidv7(group_id, "household ID")
        if self._check_access(account_id, group_id) is not True:
            raise InventoryNotFound("Inventory not found")

    def list(self, *, account_id: UUID, group_id: UUID) -> dict:
        """Every setting, with what applies to this account, where it comes from
        and what the account may change. That tells a screen what to offer and
        grants nothing; `update` authorizes every change itself."""
        self._require_access(account_id, group_id)
        with self._transaction(group_id) as session:
            _, stored = read_settings(session, SETTING_TYPES, account_id=account_id)
        allowed = {level: level is Level.USER or self._check_permission(account_id, group_id, PERMISSIONS[level]) is True
                   for level in Level}
        ordered = sorted(SETTING_TYPES.values(), key=lambda setting: (setting.tab, setting.order, setting.key))
        return {"settings": [self._record(setting, stored[setting.key], allowed) for setting in ordered]}

    @staticmethod
    def _record(setting: SettingType, stored, allowed) -> dict:
        effective = resolve(setting, stored)
        levels = []
        for level in setting.levels:
            row = stored.get(level, StoredValue())
            levels.append({"level": str(level), "value": row.value, "locked": row.locked, "version": row.version,
                           "canChange": allowed[level] and not is_locked_above(setting, stored, level)})
        return {"key": str(setting.key), "valueType": setting.value_type, "constraints": dict(setting.constraints),
                "default": setting.default, "lockable": setting.lockable, "tab": setting.tab, "group": setting.group,
                "order": setting.order, "labelKey": setting.label_key, "descriptionKey": setting.description_key,
                "value": effective.value, "source": "default" if effective.source is None else str(effective.source),
                "locked": effective.locked, "levels": levels}

    def update(self, key: SettingKey, level: Level, payload: Mapping, *, account_id: UUID, group_id: UUID,
               expected_version: int | None = None, idempotency_key: str | None = None) -> dict:
        """Set one setting at one level, or reset it there with the value null.

        The answer is what that level says now. A retry with the same key returns
        the original one, before any version is compared. There is no Undo:
        changing it back is the same edit.
        """
        setting, level = setting_type(key), Level(level)
        if level is Level.USER:
            self._require_access(account_id, group_id)  # their own value; there is no way to name another account
        else:
            authorize_write(self._check_access, self._check_permission, account_id, group_id, PERMISSIONS[level])
        require_expected_version(expected_version)
        payload = _change(setting, level, payload)
        receipt_key = normalize_idempotency_key(idempotency_key)
        if receipt_key is None:
            raise ValueError("Receipt key required")

        def change():
            lock_settings(session, [key])
            document = None
            if level is Level.HOUSEHOLD and key in DOCUMENT.values():
                document = lock_household_settings(session)
            before, after, _ = change_setting(session, setting, level, payload["value"], locked=payload.get("locked"),
                                              account_id=account_id, expected_version=expected_version)
            if document is not None:
                advance(document)
                session.flush()
            self._record_activity(session, setting, level, before, after, account_id=account_id, group_id=group_id)
            return {"key": str(key), "level": str(level), "value": after.value, "locked": after.locked, "version": after.version}

        with self._transaction(group_id) as session:
            return create_once(session, account_id=account_id, operation="updateSetting", key=receipt_key,
                               payload={"expectedVersion": expected_version, "key": str(key), "level": str(level), **payload},
                               create=change)

    @staticmethod
    def _record_activity(session, setting, level, before, after, *, account_id, group_id):
        """The household can read its history, so an account's own setting is not
        in it. Free text can be personal too, so of a string only the key is."""
        if level is Level.USER:
            return
        details = {"fields": [str(setting.key)], "level": str(level), "version": after.version}
        if setting.value_type != "string":
            details |= {"previousValue": before.value, "value": after.value}
        if before.locked or after.locked:
            details |= {"previousLocked": before.locked, "locked": after.locked}
        append_activity(session, account_id=account_id, kind="metadata_changed", subject_type="household",
                        subject_id=group_id, details=details)
