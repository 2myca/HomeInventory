"""Local-only Alembic lineage; explicit connection required."""
from alembic import context

from services.boxtrack_local_auth.database import SCHEMA, _require_url
from services.boxtrack_local_auth.models import LocalBase

connection = context.config.attributes.get("connection")
if connection is None or context.is_offline_mode():
    raise RuntimeError("Supply an explicitly provisioned local auth database")
_require_url(connection.engine.url)
context.configure(connection=connection, target_metadata=LocalBase.metadata,
                  version_table_schema=SCHEMA, include_schemas=True)
with context.begin_transaction():
    context.run_migrations()
connection.commit()
