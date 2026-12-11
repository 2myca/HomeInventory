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

## 2026-12-08 — Exact selected stock read and shareable detail

Local draft.24 adds GET /groups/{groupId}/placements/{placementId},
authorized local-only, single detail envelope using existing
SearchMatch (ordinary catalogue item, placement, nullable container
and effectiveLocationId). No paging or query parameters, strict
UUIDv7 validation, live access, no-store and existing error protocol.
Explicit group predicate and same-group item and container joins in
one statement, both MariaDB and PostgreSQL. No additional asset,
purchase or private metadata; no schema changes, hosted route or
writes. Missing or inaccessible returns ordinary minimized 404.
UI route #/groups/{groupId}/items/{itemId}/stock/{placementId}
addresses a selected placement independently of catalogue page
contents. Exact read verifies the group, item, placement and box
context before displaying quantity/location, notes and available
existing actions. Zero is recorded quantity, not physical
confirmation; absent location stays unknown. Parent catalogue total
is not the quantity of selected stock. Return to all stock restores
item URL. Refresh after an existing move or metadata edit re-reads
the exact record, does not follow a replacement or infer a split
destination. Missing/mismatched placement shows error and no
actionable fallback. Existing asset/purchase and move modals
unchanged; their action-specific URLs and entry from other views
are next slice. New both-engine, local HTTP and Vue regression
tests authored; CI pending. Owner real-browser acceptance pending.

## 2026-12-08 — Named warranty policy definitions (internal, 0021)

Named reusable household extension definitions are now independent of
purchase facts. An additive warranty_policies table uses compound
household/id identity and an optimistic version, explicit fixed or
double terms and optional explicit total or additional cap. Calendar
bounds and paired terms are validated through the shared calculator
types; portable CHECK constraints prevent incomplete terms. PostgreSQL
forced RLS and explicit household predicates on both engines. Create
uses existing scoped add permission and optional transactional receipt;
edit uses update permission and expected version. Reads use live
access, bounded paging and exact ID. Activity records field names and
versions only, not names or raw values. Duplicate display names are
not identity; no deletion/archive operation yet. Name is a label, not
payment credentials. No seeded policies or legacy conversion.
This is an internal service slice, not an exposed HTTP/UI contract.
No purchase links, snapshot/retroactive choice, eligibility, coverage,
actual-date override, stock, or historical warranty changes. Existing
local draft.27, auth draft.1 and hosted draft.8 unchanged.
Both-engine and unit tests authored; full CI pending. No deployment.
Next: define local versioned policy management endpoints and
addressable Settings UI; review snapshot semantics and association
separately before locking those contracts. Owner visual acceptance
of issue #105 remains outstanding.


## 2026-12-08 — Approved purchase warranty snapshot foundation (0022)

Owner approved frozen selected terms, explicit actual dates as a later
separate fact, ambiguous legacy preservation/review, searchable policy
selection with contextual creation and server calendar estimates. New
purchase_warranty_snapshots relation keyed by group/purchase with
compound group/purchase and group/policy FKs, full terms/name/version,
portable CHECK constraints and forced PostgreSQL RLS. No backfill.
Internal explicit selection/replacement/clear requires an existing
individual acquisition, live access and update permission, placement
version, locked exact policy version. Historical terms independent of
policy edits; ordinary purchase edits and moves preserve snapshot.
Internal read joins placement, purchase, snapshot and current policy
version; estimate from frozen terms only. Minimized metadata activity
uses existing assetPurchase field, no raw terms. Existing HTTP and Vue
remain unchanged; next local contract and UI. No actual dates, legacy
mapping, receipt/currency changes or production deployment. Both-engine
regression authored; CI pending. No independent DB run.


## 2026-12-09 — Shared batch/expiry and intended use (0023, local draft.33)

Owner's ten-jars conservation example implemented as one cohesive
feature. Nullable lot_id and purpose on existing placement, additive
stock_lots table scoped by group and catalogue identity, versioned
batch code, production and expiry calendar dates. Existing stock has
no inferred lot/purpose. Lot correction changes shared facts across
all placements in the batch and checks both versions. First slice
keeps lot versus individual asset mutually exclusive; no attaching
an independently created stock record to an existing lot, automatic
merging, legacy backfill or acquisition/recipe/cost lineage yet.
Purpose vocabulary deliberately minimal: null (unassigned), household,
sale. Full allocation changes purpose in place; partial allocation
splits exact quantity at same physical location, shares lot, advances
source version and returns new exact destination identity. Move is a
separate existing explicit action, retaining lot and purpose even on
partial split; identify-one preserves purpose for non-lot stock.
Allocation back to sale permitted as intent, not eligibility, and
no consumption, sale, new acquisition or cloned lot. Explicit update
uses strong placement If-Match and editLot additionally requires
lotVersion. Versioned PATCH no auto retry; stale/uncertain result
requires review. Packing undo guards associated acquisition and
incompatible split segments; old receipts retain existing shape.
GET/PATCH placements/{placementId}/stock-details, closed operation
bodies, existing local auth/origin/CSRF/limits/errors, no hosted change.
Vue exact stock shows purpose, code, dates; /lot action uses shared
choice buttons and stepper, explicit save and exact returned split
navigation. Both-engine, local HTTP and component regressions added;
CI pending. No actual local device run, production migration or
GroundCore change. Workspace filtering/aggregation, recipe lineage,
consumption, additional purpose categories and combined move/allocation
remain follow-up functionality.

## 2026-12-09 — Production recipe revision foundation (internal 0024)

See [PRODUCTION-LINEAGE.md](PRODUCTION-LINEAGE.md). Shared recipe identity,
append-only revisions and input/output components reference the existing
household catalogue. No duplicate balances or stock changes on planning.
Explicit positive whole counts only, bounded nonempty component lists,
same item allowed once per direction, no unit inference. Create/revise
require live add/update permission and scoped transactional receipts;
revision requires current version and locks the recipe. Historical reads
resolve exact immutable terms independently of the current head. Compound
FKs and forced PostgreSQL RLS protect new tables; MariaDB scope explicit.
No external wire/UI contract, actual production event, cost or measured
units, migration of legacy data or hosted activation. Both-engine and
unit regressions authored; CI pending. Next actual production lineage
transaction, then local contract and UI.

## 2026-12-09 — Atomic counted production and durable lineage (internal 0025)

See [PRODUCTION-LINEAGE.md](PRODUCTION-LINEAGE.md). Live add and update
permission, required scoped receipt, exact source versions, deterministic
source locks, all-or-nothing decrement/new output lot and placement.
Historical input rows retain source placement, item, optional lot,
version and consumed/before counts. Output rows map each new lot to one
producing event and preserve initial facts; later allocation and
consumption retain that identity. Optional exact recipe revision or
explicit ad hoc production; actual counts are not forced to match plans.
Whole counts, 1–50 input/output lines, one explicit room or box per output,
explicit purpose including null, production date required, expiry optional.
No per-item unit conversion, sale, waste, cost, undo, public API or UI.
Internal scoped event/producer reads; activity written in transaction,
new production activity labels not yet exposed by local summary API.
Both-engine and unit regressions authored; CI pending. No production
migration or GroundCore change.

## 2026-12-09 — Exact quantity foundation (candidate 0026)

#141 owner squash-merged the proposed metric and fixed-point model; PR
and main Python checks passed. New unmounted canonical per-row JSON
Schema and shared immutable Decimal Quantity value, explicit basis,
lossless entry conversion, bounded arithmetic and wider exact aggregate
serialization. Existing counted validators use the shared count limit.
Add catalogue quantity_unit default count; widen the six existing
placement, recipe, production and packing amount columns to Numeric(18,6)
without a second stock ledger. Count-only SQL checks still prohibit
measured basis/fractional balances or widened count ranges, and the
transitional ORM adapter binds only int and refuses nonintegral reads,
preserving all current integer JSON projections/receipts. Existing
nonnegative/positive, asset and FK checks remain; old data unchanged.
No new runtime quantity endpoints, frontend controls or activation.
Local draft.37 and hosted draft.8 unchanged. Unit/component-schema
regressions and synthetic 0025->0026 both-engine migration tests authored;
CI pending. No production migration. Next guarded local v2 contracts and
cohesive stock adapter, then mixed-unit recipe/production before gate removal.

## 2026-12-09 — Unit-aware shared stock transitions (candidate 0027)

#143 owner squash-merged; all nine PR workflows passed. Acquisition,
transfer, consumption, purpose allocation and packing undo now use the
same exact Quantity basis checks, stock debit and snapshot helpers within
the existing scoped transactions. Default services still parse only v1
integers. An internal, unmounted canonical mode parses v2 requests and
uses the authoritative catalogue unit in the transaction; count payloads
and receipts remain byte-compatible. Measured amounts use Decimal and
canonical JSON snapshots; no float coercion. Count-only asset guards
explicitly check catalogue basis. Counted production uses the shared
debit and rejects a mismatched output basis. Migration 0027 adds
count-default historical unit snapshots to packing additions, recipe
components, production inputs/outputs, with count-only checks retained.
No actual measured DB writes are enabled: 0026 storage adapter and count
checks remain, and no canonical-mode service is mounted. Unit tests
exercise fractional transition and consumption with synthetic rows and
mocked transaction boundaries; real-engine tests exercise counted paths,
receipt compatibility, migration and explicit basis rejection. CI pending.

Next: implement persistent household activation and old-client transaction
guard before lifting count-only schema checks. Keep mode changes offline
with all writers stopped and schema/rollback verification; no runtime
activation endpoint. Decide how every scoped inventory session obtains a
version-compatible admission decision and prevents old instances from
starting after activation. Implement exact storage/result adapters and
real-engine fractional write/read/undo tests before mounting v2; complete
mixed-unit production, generated client and UI. No legacy or hosted
activation, production migration, deployment or GroundCore change.

## 2026-12-09 — Persistent quantity contract admission (candidate 0028)

#144 owner squash-merged at 4adb958; all six corrected PR workflows
passed, including both engines and post-flush rollback/concurrency.
Migration 0028 seeds an installation-wide compatibility singleton and
empty household marker table (PostgreSQL forced household RLS, MariaDB
explicit group predicate). Every current scoped inventory transaction
acquires a shared singleton lock and checks its own marker before yielding
or accessing receipts. Missing singleton fails closed; marked households
reject every current transaction, including internal canonical candidate
mode, with local existing 503 problem and reload guidance. Authorization
still precedes transaction admission; no new identity or permission logic.
No marker writer, online activation or v2 admission is provided. An offline
future operator transition must drain all old writers, prevent obsolete
binaries from reconnecting (credential rotation/DB access controls and
schema version verification), hold the singleton exclusively before changing
a marker, verify backup/restore, and never downgrade an activated household
by deleting its marker. Earlier binaries lack the guard; they are NOT made
safe by this migration alone. Count-only schema checks stay in force.
An unmapped ExactQuantityColumn candidate retains Decimal even when integral,
rejects lossy/float binds and allows wider aggregate reads. Both-engine
round-trip tests use SQL expressions only, not measured stock rows. Current
ORM and v1 projections unchanged. Historical migration seeding uses a
fixture-only scoped session, never a runtime bypass. Tests authored for
scope, missing singleton, old-client HTTP, receipt replay and exact adapter;
CI pending. No measured stock activation or real production migration.

Next: map exact amount columns and explicit unit-aware projections, implement
safe v2 admission and catalogue basis persistence with DB constraints and
real-engine measured stock/undo acceptance, then mixed-unit production,
generated v2 client/UI and coordinated activation. No GroundCore changes.

## 2026-12-09 — Exact mapped stock amounts and placement basis (candidate 0029)

#145 owner squash-merged at 6c56732; all five final workflows passed,
including both engines, local HTTP and both Mac architectures. Migration
0029 adds a count-default placement quantity_unit and compound catalogue
basis FK (group_id, item_id, quantity_unit), retaining the existing
identity FK and every count/asset constraint. Catalogue basis unique key
supports the new FK. No measured unit can yet be stored. Existing count
rows retain their amount, identity, version and unit default.
All six widened amount fields now map through ExactQuantityColumn, with
explicit unit-aware row projections preserving legacy integer count shape
and Decimal measured shape even for integral amounts. SQL expression
results are Decimal; explicit basis projection is required. Packing history
uses its historical unit; v1 item totals reject fractional or measured
values rather than truncate. Placement writes propagate the authoritative
catalogue basis, and shared stock snapshot/debit checks row basis. Current
stock services still use count admission. No v2 activation or runtime
marker writer. Unit and real-engine tests authored for mapped exact values,
compound FK, historical migration, old count projection and database
rejection of fractional writes. Negative CHECK regression uses scoped raw
SQL because the exact adapter now rejects invalid binds. CI pending.

Next: guarded internal v2 admission and measured catalogue/placement
constraints (including case-sensitive unit semantics on MariaDB and
count-only asset eligibility), canonical measured read projections and
real-engine measured acquire/move/consume/allocate/undo with synthetic
fixtures. Complete mixed-unit recipe/production, generated client and UI
before any operator activation. No production migration or GroundCore work.

## 2026-12-09 — Guarded measured stock (candidate 0030)

#146 owner squash-merged at c5ef86c; all six final PR workflows passed.
Migration 0030 permits canonical measured catalogue/placement rows only
with a durable household marker: measured catalogue and packing history
require a compound marker FK, and placements retain compound catalogue
basis FK. ASCII unit checks enforce exact case and spacing across engines;
counts retain their integer/range constraints. Asset identities and counted
recipe/production snapshots require count catalogue basis via compound FKs.
No marker is created by migration; no runtime marker writer or v2 routes.
Current v1 sessions fail closed for marked households, including receipts;
only explicit internal canonical stock create, transfer, consumption,
allocation, undo and selected read methods request v2 admission. Count
receipt compatibility retained; canonical catalogue count receipts reuse
old namespace/payload. Unmounted CanonicalStockReadService handles exact
item aggregates, placement and stock details only. Other read/write paths
remain count-only and cannot admit marked households. Tests authored for
real fractional acquisition, split, history/undo/replay, allocation,
consumption, aggregate conservation, unit mismatch, isolation, asset and
marker integrity; CI pending. No real household is activated. Old binaries
must be excluded and restore proven before any operator activation.

Next: expand canonical reads across search/scan/packing/activity/all stock
surfaces, complete mixed-unit recipe/production and uniform v2 responses,
generate client and implement UI; then separately approve offline activation.
No deployment, production migration or GroundCore changes.


## 2026-12-10 — Dormant material cost persistence foundation (0032)

#163 owner squash-merged at 44e51ae, Python oracle CI passed.
Add four empty tables: cost_household_modes (separate cost contract 1,
not quantity contract 1), stock_acquisitions (one original acquisition
per existing lot, scoped item/basis and explicit nullable amount/currency),
placement_cost_states (remaining completeness), and placement_cost_components
(one exact remaining amount per currency). No duplicate live quantities.
Use compound household FKs and forced RLS, explicit scoped queries on
MariaDB, Numeric(16,4) entry and Numeric(28,4) component storage with
strict Decimal bind validation, uppercase ASCII currency checks.
Current inventory_session denies any marked household under the existing
shared admission lock; no cost-aware opt-in or marker setter. Migration
does not seed a marker or infer/backfill any cost. Real-engine fixture
tests use direct scoped insertion only and verify both contracts and
receipt denial, unknown preexisting stock, constraints and RLS.
CI pending. This is a dormant internal schema, not an acquisition API
or enforced complete cost ledger. Future transactional services must
validate ordinary lot identity (no asset), acquisition versus producer
exclusivity, completeness/components/depletion, snapshot and value
conservation, every mutation path and old-binary fencing before any
cost-bearing writes can be admitted. No runtime costing, API, HA,
production migration or GroundCore changes.
