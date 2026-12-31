"""Stored values of the settings registry (#274): one setting at one level.

A missing row reads as "says nothing" at version 1, and the first change stores
it at version 2. So no migration has to find households or accounts, and
creating one needs no write here.

These functions decide no permission. They need an already scoped transaction.
On PostgreSQL row-level security checks every row again; on MariaDB the explicit
predicates are the only boundary, so every statement here names its scope.

The order of locks is: the receipt, the settings (`lock_settings`), the household's
settings document, then values. See "Lock order for settings" in docs/DECISIONS.md.
"""
from collections.abc import Iterable, Mapping
from time import time_ns
from typing import Any
from uuid import UUID

from sqlalchemy import and_, literal, null, or_, select, text
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from .models import HouseholdSettings, SettingTypeRow, SettingValue
from .setting_types import FIRST_VERSION, JSON_NULL, SETTING_TYPES, Level, SettingKey, StoredValue, UnreadableSetting

NOBODY = UUID(int=0)


def sync_setting_types(engine: Engine) -> None:
    """Copy the declarations into the database. A type that the code no longer
    declares stays, because values may refer to it; nothing reads it."""
    with Session(engine) as session, session.begin():
        for key, setting in sorted(SETTING_TYPES.items()):
            session.merge(SettingTypeRow(
                key=str(key), value_type=setting.value_type, constraints=dict(setting.constraints),
                default_value=setting.default, allowed_levels=[str(level) for level in setting.levels],
                lockable=setting.lockable, tab=setting.tab, group_name=setting.group, position=setting.order,
                label_key=setting.label_key, description_key=setting.description_key))


def household_scope(session: Session) -> UUID:
    group = session.info.get("boxtrack_group_id")
    if group is None or not session.in_transaction():
        raise RuntimeError("Settings require a scoped transaction")
    return group


def _allow(session: Session, name: str, value: str) -> None:
    """For the policies of 0042, until the transaction ends. MariaDB has none."""
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT set_config(:name, :value, true)"), {"name": name, "value": value})


def _identity(session: Session, level: Level, account_id: UUID | None) -> dict:
    """The scope columns of a level, for this transaction's household."""
    group = household_scope(session)
    if level is Level.GLOBAL:
        return {"level": str(level), "group_id": NOBODY, "scope_id": NOBODY}
    if level is Level.HOUSEHOLD:
        return {"level": str(level), "group_id": group, "scope_id": group}
    if level is not Level.USER or not isinstance(account_id, UUID):
        raise ValueError("A user value belongs to an account")
    return {"level": str(level), "group_id": group, "scope_id": account_id}


def _matches(identity: Mapping):
    return and_(*(getattr(SettingValue, column) == value for column, value in identity.items()))


def read_settings(session: Session, keys: Iterable[SettingKey], *, account_id: UUID | None = None
                  ) -> tuple[int, dict[SettingKey, dict[Level, StoredValue]]]:
    """What each level says about these settings, and the version of the
    household's settings document. Without an account, no user values.

    One statement, so the version always belongs to the values. Stores nothing.
    """
    scopes = [_identity(session, level, account_id) for level in Level if level is not Level.USER or account_id is not None]
    if account_id is not None:
        _allow(session, "boxtrack.settings_account_id", str(account_id))
    keys = {str(key): key for key in keys}
    document = select(HouseholdSettings.version).where(
        HouseholdSettings.group_id == household_scope(session)).scalar_subquery()
    one = select(literal(1).label("one")).subquery()  # a row for the version when there are no values
    rows = session.execute(select(document, SettingValue.type_key, SettingValue.level, SettingValue.value,
                                  SettingValue.value.is_not(null()), SettingValue.locked, SettingValue.version).select_from(one.outerjoin(
        SettingValue, and_(SettingValue.type_key.in_(sorted(keys)), or_(*map(_matches, scopes)))))).all()
    stored = {key: {} for key in keys.values()}
    for _, key, level, value, exists, locked, version in rows:
        if key is not None:
            stored[keys[key]][Level(level)] = StoredValue(JSON_NULL if exists and value is None else value, locked, version)
    return rows[0][0] or FIRST_VERSION, stored


_HELD = "boxtrack_locked_settings"


def lock_settings(session: Session, keys: Iterable[SettingKey]) -> None:
    """Let one transaction at a time write these settings, at whatever level.

    So what a write read about the other levels still holds when it saves:
    otherwise a higher level could be locked in between. Every write calls this
    once, for all its settings, before it reads or locks any value.

    It locks the row of the type, which exists also when no level has a row. That
    needs no right to change global values. The rows are taken one by one, sorted
    by key, so two writes never wait for each other in a circle. The locks end
    with the transaction, however it ends.

    On MariaDB the first ordinary read fixes what a transaction sees. After
    waiting here, a transaction with such a read behind it would check outdated
    values. So there must be none, of any table; the household's contract gate and
    the receipt are read with locks, which fix nothing.

    Never inside a savepoint: rolling it back can release the locks, while this
    session still counts them as held until the transaction ends.
    """
    names = sorted({str(key) for key in keys})
    if names and set(names) <= _held(session):
        return
    if _held(session):
        raise RuntimeError("Lock all settings of a transaction at once, in order")
    household_scope(session)
    for name in names:
        if session.scalar(select(SettingTypeRow.key).where(SettingTypeRow.key == name).with_for_update()) is None:
            raise RuntimeError("A declared setting is missing in the database; run the upgrade")
    session.info[_HELD] = session.get_transaction(), frozenset(names)


def _held(session: Session) -> frozenset:
    transaction, names = session.info.get(_HELD, (None, frozenset()))
    return names if transaction is not None and transaction is session.get_transaction() else frozenset()


def _require_lock(session: Session, key: str) -> None:
    if key not in _held(session):
        raise RuntimeError("A setting is written without its lock; see lock_settings")


def lock_setting(session: Session, key: SettingKey, level: Level, *, account_id: UUID | None = None) -> SettingValue:
    """The row of one setting at one level, for a change. Without one, it is added.

    Only after `lock_settings`. For a global row the caller must have checked
    that the account administers the instance.
    """
    _require_lock(session, str(key))
    identity = _identity(session, level, account_id)
    if level is Level.GLOBAL:
        _allow(session, "boxtrack.settings_admin", "on")
    elif level is Level.USER:
        _allow(session, "boxtrack.settings_account_id", str(account_id))
    table = SettingValue.__table__
    values = {**identity, "type_key": str(key), "version": FIRST_VERSION, "locked": False}
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        statement = postgres_insert(table).values(**values).on_conflict_do_nothing(
            index_elements=list(table.primary_key.columns))
    elif dialect in ("mysql", "mariadb"):
        # Changes nothing, but locks an existing row. The primary key is the only unique key.
        statement = mysql_insert(table).values(**values).on_duplicate_key_update(version=table.c.version)
    else:
        raise RuntimeError("Unsupported settings dialect")
    session.execute(statement)
    return session.scalars(select(SettingValue).where(
        SettingValue.type_key == str(key), _matches(identity)).with_for_update()).one()


def store_setting(session: Session, row: SettingValue, value: Any, *, locked: bool, account_id: UUID | None) -> None:
    """A checked value in a locked row; None for "says nothing". Also when it
    stays the same, as in every metadata edit."""
    row.value, row.locked = value, locked
    row.updated_by, row.updated_at_ms = account_id, time_ns() // 1_000_000
    row.version += 1  # by hand, so that there is an UPDATE when nothing else differs
    session.flush()


def allow_transfer(connection) -> None:
    """Export and import only: read the values of all accounts of the household."""
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT set_config('boxtrack.settings_transfer', 'on', true)"))


def refuse_json_null(connection, group_id: UUID) -> None:
    """Export and import only, after `allow_transfer`: a stored JSON null reads as
    None in Python, just like the SQL NULL of a reset. The database refuses it; when
    it did not, the household must not be exported or compared as if it were a reset."""
    if None in connection.scalars(select(SettingValue.value).where(
            SettingValue.group_id == group_id, SettingValue.value.is_not(null()))).all():
        raise UnreadableSetting("A stored setting is a JSON null")


def read_transferred(session: Session) -> dict[tuple[Level, UUID], dict[str, dict]]:
    """Import only: everything the household and its accounts have stored, by scope
    and key. A value None is a reset, never a JSON null."""
    group = household_scope(session)
    allow_transfer(session.connection())
    refuse_json_null(session.connection(), group)
    result = {}
    for row in session.scalars(select(SettingValue).where(
            SettingValue.group_id == group, SettingValue.level.in_([str(Level.HOUSEHOLD), str(Level.USER)]))):
        result.setdefault((Level(row.level), row.scope_id), {})[row.type_key] = {
            column: getattr(row, column) for column in ("type_key", "value", "locked", "version", "updated_by", "updated_at_ms")}
    return result


def insert_transferred(session: Session, level: Level, scope_id: UUID, rows: Iterable[Mapping]) -> None:
    """Import only: checked rows of one scope that has none, with their versions."""
    if level is Level.USER:
        _allow(session, "boxtrack.settings_account_id", str(scope_id))
    identity = _identity(session, level, scope_id)
    if level is Level.GLOBAL or identity["scope_id"] != scope_id:
        raise ValueError("Only values of the household and its accounts are transferred")
    for row in rows:
        _require_lock(session, row["type_key"])
        session.execute(SettingValue.__table__.insert().values(**identity, **row))
