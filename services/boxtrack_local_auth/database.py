"""Explicit HA-local database boundary; never reuse an inventory or cloud DB."""
import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, URL, make_url

SCHEMA = "boxtrack_local_auth"


def require_local_auth_mode(environ=None):
    values = os.environ if environ is None else environ
    if (values.get("BOXTRACK_DEPLOYMENT") != "home-assistant"
            or values.get("BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED") != "true"
            or values.get("BOXTRACK_LOCAL_AUTH_ENABLED") != "true"):
        raise RuntimeError("Explicit modern Home Assistant local authentication is required")


def _require_url(url: URL):
    if url.drivername != "mariadb+pymysql" or url.database != SCHEMA:
        raise ValueError("Local authentication requires its separate MariaDB database")


def make_local_auth_engine(url: str | URL, *, environ=None) -> Engine:
    require_local_auth_mode(environ)
    parsed = make_url(url)
    _require_url(parsed)
    return create_engine(parsed, pool_pre_ping=True, hide_parameters=True)


def require_local_auth_engine(engine: Engine, *, environ=None):
    require_local_auth_mode(environ)
    _require_url(engine.url)
