"""Explicit Alembic entry point; never invoked by HA or the API on startup."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect
from sqlalchemy.engine import Engine

from .models import SCHEMA
from .setting_values import sync_setting_types


def upgrade(engine: Engine, *, revision: str = "head"):
    """Upgrade explicitly to a revision; defaults to the current head.

    Afterwards the settings that this code declares are copied into
    setting_types (#274), also when there was no migration to run.
    """
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)
        declared = inspect(connection).has_table("setting_types", schema=SCHEMA)
    if declared:
        sync_setting_types(engine)


def _scripts():
    from alembic.script import ScriptDirectory
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    return ScriptDirectory.from_config(config)


def head_revision() -> str:
    """The single migration head this code expects (used by the inventory export)."""
    return _scripts().get_current_head()


def known_revisions() -> tuple[str, ...]:
    """Every migration this code knows, oldest first."""
    return tuple(script.revision for script in _scripts().walk_revisions())[::-1]
