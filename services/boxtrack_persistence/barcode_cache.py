"""Instance-wide cache of online barcode answers (#237, 0041).

Every household shares it, by owner decision, so it says nothing about any of
them: no household, no account, and only the day on which an answer expires.
These functions take no household at all, and run outside any household scope.
"""
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from .models import BarcodeLookupCache

DROP_AT_ONCE = 20


@dataclass(frozen=True)
class CachedAnswer:
    """What a provider said. Without a provider: none of them knew the code."""
    provider: str | None
    name: str | None = None
    brand: str | None = None
    quantity: str | None = None


def read_answer(engine: Engine, code: str, *, today: date) -> CachedAnswer | None:
    """The stored answer for a normalised code, unless it has expired."""
    table = BarcodeLookupCache
    with Session(engine) as session:
        row = session.execute(select(table.provider, table.name, table.brand, table.quantity).where(
            table.code == code, table.expires_on > today)).one_or_none()
    return None if row is None else CachedAnswer(*row)


def store_answer(engine: Engine, code: str, answer: CachedAnswer, *, expires_on: date, today: date) -> None:
    """Replace what is stored for this code, then drop a few expired answers."""
    table = BarcodeLookupCache.__table__
    values = {"provider": answer.provider, "name": answer.name, "brand": answer.brand,
              "quantity": answer.quantity, "expires_on": expires_on}
    dialect = engine.dialect.name
    if dialect == "postgresql":
        statement = postgres_insert(table).values(code=code, **values).on_conflict_do_update(
            index_elements=[table.c.code], set_=values)
    elif dialect in ("mysql", "mariadb"):
        statement = mysql_insert(table).values(code=code, **values).on_duplicate_key_update(**values)
    else:
        raise RuntimeError("Unsupported barcode cache dialect")
    with Session(engine) as session, session.begin():
        session.execute(statement)
    _drop_expired(engine, today)


def _drop_expired(engine, today):
    """At most DROP_AT_ONCE. Each stored answer adds one row at most, so this keeps up.

    Every row is locked by its code first, in order, as storing an answer does. With
    the date in the condition of a DELETE, MariaDB finds the row through the expiry
    index and locks that before the row, and two lookups can deadlock.
    """
    row = BarcodeLookupCache
    with Session(engine) as session:
        codes = session.scalars(select(row.code).where(row.expires_on <= today).limit(DROP_AT_ONCE)).all()
    if not codes:
        return
    with Session(engine) as session, session.begin():
        for code in sorted(codes):
            found = session.get(row, code, with_for_update=True)
            if found is not None and found.expires_on <= today:  # not stored anew in the meantime
                session.delete(found)
