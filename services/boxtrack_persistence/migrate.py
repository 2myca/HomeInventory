"""Explicit Alembic entry point; never invoked by HA or the API on startup."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy.engine import Engine


def upgrade(engine: Engine, *, revision: str = "head"):
    """Upgrade explicitly to a revision; defaults to the current head."""
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, revision)
