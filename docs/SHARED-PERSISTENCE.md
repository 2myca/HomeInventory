# Shared inventory persistence — issue #30

One BoxTrack domain and API, two deployment databases. Use SQLAlchemy 2.x
and Alembic, PyMySQL for MariaDB and Psycopg 3 for PostgreSQL. Exact direct
dependency pins are in services/boxtrack_persistence/requirements.txt.
No custom driver framework. The same model/query code and migration lineage
runs on both engines; PostgreSQL adds forced RLS, MariaDB does not.

The schema name is boxtrack_inventory on PostgreSQL; on MariaDB use a
separately provisioned database of that name. This avoids automatically
altering existing HA box_inventory tables. HA compatibility with existing
installations needs a reviewed operator migration and tested rollback;
no schema is applied at app startup. The initial migration is frozen
and Alembic tracks its version; model definitions are the current ORM
contract, not retroactively imported into old migrations. MariaDB DDL is
not transactional: a partial upgrade requires operator recovery, not
automatic destructive rollback. Production role separation, TLS and
migration execution/backup policy remain pending.

The session boundary takes an already authorized UUIDv7 group ID, not a
client request value; the shared reader requires a scoped transaction,
and always filters by group even on PostgreSQL. PostgreSQL additionally
forces RLS and rejects unscoped writes; MariaDB cannot provide that same
database-level behavior, so the trusted local authorization adapter and
explicit predicates are essential. Composite foreign keys and
per-household box numbers are enforced on both engines. No HTTP route
or deployment auth changes yet. The new models are not in the running
HA image or cloud container. Search, paging, writes and full migration
mapping are subsequent work.

PR #29 was merged into PR #27's development branch, not main. Its
PostgreSQL proof is preserved on that branch; the new migration and
dual-engine tests supersede that raw SQL for the new application.
PostgreSQL role/schema and MariaDB remain separate from private migration
staging. No existing data has been migrated.

CI runs identical ORM queries and constraints on MariaDB 11.4 and
PostgreSQL 17, including migration replay, cross-household lookup and
FK rejection, transaction cleanup and PostgreSQL-only RLS tests.
The synthetic CI fixtures never target a deployed database. Do not
enable the new persistence layer in HA or cloud until authorization,
real data migration and parity are independently verified.
