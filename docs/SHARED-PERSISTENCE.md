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
HA image or cloud container. Shared search and paging are implemented below; writes and full migration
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

## Shared read operations (next increment)

All five list/search operations follow the generated cloud spec defaults:
page 1, size 50 (1–200). Use stable ID order and a household-filtered
total count. Missing and foreign containers return the same internal
not-found result; an existing empty container returns an empty page.
Search returns placement matches, including loose placements with no
container. Unplaced catalogue definitions remain visible in the catalogue
list. Search matches literal, case-insensitive substrings across item
name, UPC, category, container label and placement location note; use
SQLAlchemy bound parameters and LIKE autoescaping. Unicode/collation
behavior may differ between engines; identical accent-sensitive ranking
is not promised. No full-text index or relevance ranking introduced.
A count and page are separate statements; no snapshot guarantee during
concurrent writes. Large catalogues need measured performance review.

Internal Page/SearchMatch results are not HTTP DTOs or platform envelopes.
GroundCore package integration and request validation/error mapping remain
separate; no public endpoint is enabled by this work. Search joins use
both group and ID even on PostgreSQL; tests repeat identical entity IDs
across two households and verify counts, nullable containers, escaped
wildcards, stable pages and no leaked cross-household results on both
real engines.

The HA-local credential database is separate from shared inventory and
has its own local-only Alembic lineage. See [HA-LOCAL-AUTH.md](HA-LOCAL-AUTH.md).
No local identity tables enter the hosted inventory schema.

## Catalogue text — 0018

Two nullable text columns on catalogue_items; same scoped table and RLS.
No data rewrite, default text, new identity or separate database. Exact
item information fetches them with version; ordinary catalogue projections
and receipts remain unchanged. Both-engine upgrade and rollback-of-write
regressions; no destructive Alembic downgrade. Backup/restore required
for operator rollback. Not applied to production HA.

## Individual asset tracking — 2026-12-08

See [ASSET-STOCK-METADATA.md](ASSET-STOCK-METADATA.md) for the owner
clarification, draft.22 and 0019 scope. Explicit quantity-one association
with optional serial/model; stable identity through full movement,
no new stock count and no destructive undo of associated stock. No
legacy backfill, unlink, purchase/warranty, lot or purpose allocation
implemented. Category, type, state and workspace do not create copies.
Ten jars for sale -> nine for sale + one for pantry -> ten total, with
shared batch provenance, is a future allocation acceptance test.

## Individual asset purchase facts — 2026-12-08

See [ASSET-STOCK-METADATA.md](ASSET-STOCK-METADATA.md) for draft.23,
0020, explicit exact amount/currency, calendar date and manufacturer
warranty duration/unit, no coverage calculation. Stable asset purchase
identity survives movement and stock remains unchanged. Legacy raw
purchase and warranty policy mappings remain unpromoted. Shared receipts,
default currency and policy/expiry calculation require owner review.
