"""Alembic environment for an explicitly supplied SQLAlchemy connection."""
from alembic import context

from services.boxtrack_persistence.models import Base, SCHEMA

connection = context.config.attributes.get("connection")
if connection is None or context.is_offline_mode():
    raise RuntimeError("Supply a supported, explicitly provisioned database connection")
context.configure(connection=connection, target_metadata=Base.metadata,
                  version_table_schema=SCHEMA, include_schemas=True)
with context.begin_transaction():
    context.run_migrations()
# MariaDB DDL is not transactional; commit version metadata explicitly.
connection.commit()
