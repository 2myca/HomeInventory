"""Small SQLAlchemy configuration and request transaction boundary."""
from contextlib import contextmanager
from uuid import UUID, RFC_4122

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.orm import Session

from .models import SCHEMA


def make_engine(url: str | URL) -> Engine:
    """Only supported drivers; caller supplies connection and TLS configuration."""
    parsed = make_url(url)
    if parsed.drivername not in ("postgresql+psycopg", "mariadb+pymysql"):
        raise ValueError("Unsupported BoxTrack database dialect/driver")
    if parsed.drivername == "mariadb+pymysql" and parsed.database != SCHEMA:
        raise ValueError("MariaDB requires the separate boxtrack_inventory database")
    return create_engine(parsed, pool_pre_ping=True, hide_parameters=True)


@contextmanager
def inventory_session(engine: Engine, *, authorized_group_id: UUID):
    """Internal boundary: caller must already have verified authorization.

    This parameter is not a permission decision; never pass unverified request
    values here. MariaDB requires explicit predicates on every inventory query.
    PostgreSQL additionally enforces transaction-local row-level security.
    """
    if (not isinstance(authorized_group_id, UUID)
            or authorized_group_id.version != 7
            or authorized_group_id.variant != RFC_4122):
        raise ValueError("A verified UUIDv7 household scope is required")
    with Session(engine, expire_on_commit=False) as session, session.begin():
        if engine.dialect.name == "postgresql":
            session.execute(
                text("SELECT set_config('boxtrack.group_id', :group_id, true)"),
                {"group_id": str(authorized_group_id)},
            )
        session.info["boxtrack_group_id"] = authorized_group_id
        try:
            yield session
        finally:
            session.info.pop("boxtrack_group_id", None)
