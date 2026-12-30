"""Stored settings of one household: default currency (#251), online lookup (#237).

A household without a row has CAD and online lookup on, at version 1. So no
migration has to find households, and creating one needs no write here. The
first change stores a row.

These functions decide no permission. They need an already scoped transaction.
"""
import json
from pathlib import Path
from typing import NamedTuple

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.orm import Session

from .currencies import DEFAULT_CURRENCY, is_currency_format, require_currency
from .models import HouseholdSettings

FIRST_VERSION = 1


class StoredSettings(NamedTuple):
    """The defaults are what a household without a row reads as."""
    default_currency: str = DEFAULT_CURRENCY
    online_lookup: bool = True
    version: int = FIRST_VERSION


class HouseholdSettingsConflict(ValueError):
    """The household already has other settings; they are never overwritten."""


def _scope(session: Session):
    group = session.info.get("boxtrack_group_id")
    if group is None or not session.in_transaction():
        raise RuntimeError("Household settings require a scoped transaction")
    return group


def read_household_settings(session: Session) -> StoredSettings:
    """The settings and their version. Stores nothing."""
    table = HouseholdSettings
    row = session.execute(select(table.default_currency, table.online_lookup, table.version).where(
        table.group_id == _scope(session))).one_or_none()
    return StoredSettings() if row is None else StoredSettings(*row)


def lock_household_settings(session: Session, first: StoredSettings = StoredSettings()) -> HouseholdSettings:
    """The household's row, locked. Without one, it is added with these values.

    Two first changes at once wait for each other here, so the second one sees
    the version that the first one saved.
    """
    group = _scope(session)
    table = HouseholdSettings.__table__
    values = {"group_id": group, **first._asdict()}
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
    household already has, for example from a restored export, is refused.
    """
    if lock_household_settings(session, StoredSettings(require_currency(currency))).default_currency != currency:
        raise HouseholdSettingsConflict("The household already has another default currency")


def restore_household_settings(session: Session, archive) -> bool:
    """Trusted import only: the settings part of a verified household export.

    Restores into the household of the export, settings and version as they were.
    Returns False when the export has no stored settings, because it is older
    than 0040 or the household never changed them; both read as the defaults.
    An export made at 0040 has no online lookup setting: it was on for everyone.

    ``archive`` is a path or the archive's bytes. A file is read once: what is
    verified is what is restored, also when the file is replaced meanwhile. An
    importer with more steps should read the file itself and pass every step the bytes.
    """
    from .inventory_export import InventoryExportError, open_archive, verify_archive
    data = archive if isinstance(archive, bytes) else Path(archive).read_bytes()
    manifest = verify_archive(data)
    if manifest["groupId"] != str(_scope(session)):
        raise InventoryExportError("The export belongs to another household")
    if not manifest["tableCounts"].get(HouseholdSettings.__tablename__):
        return False
    with open_archive(data) as members:
        row, = json.loads(members.read(f"tables/{HouseholdSettings.__tablename__}.json"))
    saved = StoredSettings(row["default_currency"], row.get("online_lookup", True), row["version"])
    if (not is_currency_format(saved.default_currency) or type(saved.online_lookup) is not bool
            or type(saved.version) is not int or saved.version < FIRST_VERSION):
        raise InventoryExportError("Invalid household settings in the export")
    stored = lock_household_settings(session, saved)
    if (stored.default_currency, stored.online_lookup, stored.version) != saved:
        raise HouseholdSettingsConflict("The household already has other settings")
    return True
