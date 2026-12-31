"""The household's settings document: default currency (#251) and online lookup (#237).

Since 0042 its two settings are values of the settings registry (#274). What is
stored here is the version of the document, which counts a change of both
settings once. Every write of one of them locks the settings, then this row, and
advances it, whichever way it came in. So an old If-Match never overwrites a
newer choice.

A household without a row is at version 1. So no migration has to find
households, and creating one needs no write here. The first change stores a row.

These functions decide no permission. They need an already scoped transaction.
"""
import json
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.orm import Session

from .currencies import require_currency
from .models import HouseholdSettings
from .setting_types import FIRST_VERSION, SETTING_TYPES, Level, SettingKey, resolve
from .setting_values import (household_scope, insert_transferred, lock_setting, lock_settings, read_settings,
                             read_transferred, store_setting)

# The settings of the document, by their name in it.
DOCUMENT = {"defaultCurrency": SettingKey.HOUSEHOLD_CURRENCY, "onlineLookup": SettingKey.LOOKUP_ONLINE}


class HouseholdSettingsConflict(ValueError):
    """The household already has other settings; they are never overwritten."""


def lock_household_settings(session: Session, first_version: int = FIRST_VERSION) -> HouseholdSettings:
    """The document's row, locked, after `lock_settings`. Without one, it is added at this version.

    Two first changes at once wait for each other here, so the second one sees
    the version that the first one saved.
    """
    group = household_scope(session)
    table = HouseholdSettings.__table__
    values = {"group_id": group, "version": first_version}
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        statement = postgres_insert(table).values(**values).on_conflict_do_nothing(index_elements=[table.c.group_id])
    elif dialect in ("mysql", "mariadb"):
        # Changes nothing, but locks an existing row. The primary key is the only unique key.
        statement = mysql_insert(table).values(**values).on_duplicate_key_update(version=table.c.version)
    else:
        raise RuntimeError("Unsupported household settings dialect")
    session.execute(statement)
    return session.scalars(select(HouseholdSettings).where(
        HouseholdSettings.group_id == group).with_for_update()).one()


def initialize_default_currency(session: Session, currency: str) -> None:
    """Trusted provisioning only; never from a user request.

    Running it again with the same code changes nothing. Another code than the
    household already has, for example from a restored export, is refused. The
    instance's own default is no choice of the household, so it does not count.
    """
    require_currency(currency)
    lock_settings(session, DOCUMENT.values())
    document = lock_household_settings(session)
    _, stored = read_settings(session, DOCUMENT.values())
    if document.version == FIRST_VERSION and not any(Level.HOUSEHOLD in levels for levels in stored.values()):
        # The document stays at version 1: what a household starts with is no change of it.
        store_setting(session, lock_setting(session, SettingKey.HOUSEHOLD_CURRENCY, Level.HOUSEHOLD), currency,
                      locked=False, account_id=None)
    elif resolve(SETTING_TYPES[SettingKey.HOUSEHOLD_CURRENCY], stored[SettingKey.HOUSEHOLD_CURRENCY]).value != currency:
        raise HouseholdSettingsConflict("The household already has another default currency")


def restore_household_settings(session: Session, archive) -> bool:
    """Trusted import only: the settings part of a verified household export.

    Restores into the household of the export: its own settings, those of its
    accounts, and every version, as they were. Global values are the instance's
    and are never in an export. Whoever imports for accounts with other IDs has
    to map them first (#261).

    Returns False when the export has no stored settings, because it is older
    than 0040 or nobody ever changed them; both read as the defaults. An export
    made at 0040 has no online lookup setting: it was on for everyone.

    ``archive`` is a path or the archive's bytes. A file is read once: what is
    verified is what is restored, also when the file is replaced meanwhile. An
    importer with more steps should read the file itself and pass every step the bytes.
    It must also call ``lock_settings`` with every declared setting before its first
    ordinary read of any table, and outside a savepoint; see "Lock order for settings"
    in docs/DECISIONS.md.
    """
    from .inventory_export import InventoryExportError, open_archive, verify_archive
    data = archive if isinstance(archive, bytes) else Path(archive).read_bytes()
    manifest = verify_archive(data)
    group = household_scope(session)
    if manifest["groupId"] != str(group):
        raise InventoryExportError("The export belongs to another household")
    with open_archive(data) as members:
        def table(name):
            return json.loads(members.read(f"tables/{name}.json")) if manifest["tableCounts"].get(name) else []
        documents, rows = table("household_settings"), table("setting_values")
    try:
        document, = documents or [None]
        version = None if document is None else _version(document["version"])
        if document is not None and "setting_values" not in manifest["tableCounts"]:
            # Made before 0042, with the settings in the document's own row. As the migration moves them.
            rows = [{"type_key": key, "level": "household", "scope_id": document["group_id"], "value": value, "locked": False,
                     "version": version, "updated_by": None, "updated_at_ms": None}
                    for key, value in ((SettingKey.HOUSEHOLD_CURRENCY, document["default_currency"]),
                                       (SettingKey.LOOKUP_ONLINE, document.get("online_lookup", True)))]
            if any(row["value"] is None for row in rows):
                raise ValueError("A setting of the document always had a value")
        archived = {}
        for row in rows:
            level, scope, values = _archived_value(row, group)
            scoped = archived.setdefault((level, scope), {})
            if values["type_key"] in scoped:
                raise ValueError("One setting twice at the same level")  # no way to know which one is right
            scoped[values["type_key"]] = values
    except (KeyError, TypeError, ValueError, AttributeError):
        raise InventoryExportError("Invalid household settings in the export") from None

    if not archived and version is None:
        return False
    # Every declared setting, not only those of the archive: whether a scope is
    # empty or the same depends on all of them.
    lock_settings(session, SETTING_TYPES)
    if version is not None:
        archived.setdefault((Level.HOUSEHOLD, group), {})
        if lock_household_settings(session, version).version != version:
            raise HouseholdSettingsConflict("The household already has other settings")
    current = read_transferred(session)
    for (level, scope), values in sorted(archived.items()):
        existing = current.get((level, scope), {})
        if not existing:
            insert_transferred(session, level, scope, values.values())
        elif _choices(existing) != _choices(values):
            raise HouseholdSettingsConflict("The household already has other settings")
    return True


def _choices(rows) -> dict:
    """Without who saved it and when: provisioning again saves the same choice later.
    None is a reset on both sides; `read_transferred` has refused a JSON null."""
    return {key: (row["value"], row["locked"], row["version"]) for key, row in rows.items()}


def _version(value) -> int:
    if type(value) is not int or not FIRST_VERSION <= value <= 2_147_483_647:
        raise ValueError("Invalid version")
    return value


def _uuid(value) -> UUID:
    if value["$type"] != "uuid":
        raise ValueError("Invalid ID")
    return UUID(value["value"])


def _archived_value(row, group) -> tuple[Level, UUID, dict]:
    """One exported row, checked like a stored one: a withdrawn currency comes back."""
    setting, level, scope = SETTING_TYPES[SettingKey(row["type_key"])], Level(row["level"]), _uuid(row["scope_id"])
    value, locked, moment = row["value"], row["locked"], row["updated_at_ms"]
    if (level not in setting.levels or level is Level.GLOBAL or scope.version != 7 or (level is Level.HOUSEHOLD) != (scope == group)
            or (value is not None and not setting.is_readable(value)) or type(locked) is not bool
            or (locked and (value is None or not setting.can_lock_at(level))) or type(moment) not in (int, type(None))):
        raise ValueError("Invalid setting value")
    return level, scope, {"type_key": str(setting.key), "value": value, "locked": locked, "version": _version(row["version"]),
                          "updated_by": None if row["updated_by"] is None else _uuid(row["updated_by"]), "updated_at_ms": moment}
