# Ordinary inventory writes — first contract checkpoint

Status: draft.3 approved and merged in #36. The internal shared creation
service is implemented in this increment; no activated write API.
No write routes are mounted; the existing cloud image is health-only.
The shared read blueprint must continue to reject every POST/PATCH/DELETE.

## First slice: catalogue definitions and physical locations

Both operations reuse the existing group-scoped collection paths and
the existing response entities. POST /groups/{groupId}/locations creates
a root or a child of an existing authorized location. POST
/groups/{groupId}/catalogue-items creates a reusable definition, not stock.
Server assigns a UUIDv7 and group ownership. Body cannot set id, groupId,
quantity, number, permissions or arbitrary extra fields. Trim outer
whitespace; reject blank names and supplied blank UPC/category strings.
The proposed input limits are name/category 200 characters, UPC 64.
Preserve leading zeroes and internal characters of UPC strings; no unique
UPC or unique name assumption (legitimate duplicate definitions exist).
Null or omitted optional fields normalize equivalently. No placement,
auto box allocation, parent changes, deletion or private Presents data.

## Authorization and errors

Verify the caller and selected group using the official GroundCore packages.
Check live inventory area access and app enabled state; inaccessible group
or parent is 404. Check boxtrack.inventory.add live (403 for permission
denial, 503 with Retry-After on dependency failure). Repeat authorization
even on a replay; do not replay an earlier authorized response to a caller
whose access has since been revoked. No role table or bypass in BoxTrack.
GroundCore #144 still blocks deployed writes and reads; no platform code
changes are part of this contract.

## Retry safety and database design acceptance gate

Use the shared toolkit Idempotency-Key header (max 64 characters, mandatory
for offline-queued writes, optional online). BoxTrack-owned clients will
always send a fresh stable key per logical create. Key scope is authenticated
account, group and operation. Same normalized payload + key within 24h
returns original successful 201 body (new request correlation metadata);
different payload with same scoped key returns 409. Never treat a replay
key as authorization. After the 24h window no replay guarantee exists;
the queue must not automatically retry stale creates without reconciliation.

Evaluate existing supported idempotency libraries/platform patterns before
implementation. If no suitable supported SQLAlchemy-compatible component
exists, use a small domain-specific table with a unique scoped key,
transactional insert of the inventory record and replay receipt, and
database-specific error diagnostics only at the boundary. No process-local
cache, Redis-only lock, or separate transaction for the receipt. A lost
response must be recoverable; rolled-back creates must leave no successful
receipt. Concurrent identical requests must converge to one record; concurrent
different payloads for one key must not both succeed. Plan retention/purge
for replay receipts and personal data; avoid logging key/payload. The implementation is described below.

## Next slices

1. After this contract review, implement shared creation use cases and
   transactional replay tests against both real database engines. Use a
   supported UUIDv7 implementation compatible with the HA Python runtime.
2. Introduce resource version fields, migration defaults for existing
   records, version-bearing read results and conditional updates using the
   toolkit If-Match header (428 missing, 412 stale). Do not retrofit a
   made-up version into the current read representation. Test competing
   updates and revocation on both engines.
3. Design box-number allocation without reusing old printed labels; define
   placement/packing semantics separately. Deletions and reparenting need
   referential, cycle and retention rules.
4. Only mount HTTP writes after the corresponding permission checks,
   transactional event requirements and real-stack tests pass.

## Contract tests

Pinned generator must produce the committed draft.3 YAML. Spec tests ensure
only the two POST operations are added, closed create bodies, server-owned
identifiers, shared idempotency header, documented permission and 201/409
responses. The staged gateway is path-based; its six paths remain unchanged
and are not an authorization or method gate. Existing HTTP tests still
assert POST returns 405, and deployed cloud tests assert 404 for all
inventory paths. No database or deployment changes in this slice.

## Shared creation implementation

Use the established uuid6 2025.0.1 package for UUIDv7 on Python 3.12
(stdlib uuid7 requires Python 3.14). PyPI https://pypi.org/project/uuid6/2025.0.1/;
MIT licence, no runtime dependencies. For retry storage, evaluated
https://pypi.org/project/oncely/ (async PostgreSQL-only, not suitable for
our sync dual-engine transactions). No suitable cross-engine library was
identified in this targeted review; reuse SQLAlchemy native PostgreSQL
ON CONFLICT and MariaDB ON DUPLICATE KEY UPDATE plus row locks, not a
general idempotency framework.

Alembic revision 0002 adds only creation_receipts. Scoped composite PK
(group, account, operation, SHA-256 key digest), payload SHA-256, expiry
epoch seconds and original JSON data (not the HTTP envelope). PostgreSQL
forces RLS. Claim the row first and lock it, create and store the response
in the same transaction. MariaDB no-op duplicate update takes an exclusive
lock; PostgreSQL ON CONFLICT DO NOTHING followed by SELECT FOR UPDATE.
No INSERT IGNORE, external cache, broad exception swallowing or
transaction retries. The new row's response is null only inside the
uncommitted transaction. Expired keys can be reused; the old inventory
record is not deleted. Use DB/application clocks synchronized in production.
A real retention job and lifecycle export/delete handling are release gates;
expired receipts are not yet automatically purged. Until implemented,
do not mount these writes. No actual user data or production migration.

CI seeds both engines at revision 0001 before upgrading to 0002, then
replays the migration and verifies existing inventory. It also tests
simultaneous identical and different payloads,
scope isolation, permission revocation before replay, cross-group parent
denial, normalization, barcode leading zeroes, rollback after record flush,
and expiry. The read service and create service share the same field mappers.
No local access fallback and no GroundCore implementation. No writes are
published to the event bus; platform transactional outbox remains pending.

## Versioned metadata updates — draft.4

The next slice adds required version fields to locations and catalogue
definitions, initially 1 for existing and new rows. Alembic 0003 adds a
non-null positive integer with a constant default on both engines.
SQLAlchemy's built-in version_id_col guards ORM updates at flush; no
bulk updates may bypass it. See https://docs.sqlalchemy.org/en/20/orm/versioning.html.
An accepted PATCH advances the version once even if values were unchanged.
A stale request fails rather than overwrites. A lost update response requires
refresh/reconciliation rather than automatic retry with a new version.
A historical draft.3 creation receipt has version 1 in its original
snapshot, not the current row's version; no cross-household receipt rewrite.
The migration is tested with data from both previous revisions.

Draft.4 proposes PATCH locations/{locationId} (rename only) and
catalogue-items/{itemId} (metadata only). Omitted catalogue fields are
unchanged, null clears UPC/category, empty bodies are rejected. No moves,
reparenting, quantity changes, deletes or ownership changes. The service
requires live area access and explicit update permission; missing version
raises a precondition error, mismatch raises a version conflict. The future
HTTP adapter maps these to toolkit 428/412 and parses quoted If-Match;
it is not mounted here. The staged gateway declares the two future paths
but no deployed routing changes occur. Existing GET responses include
entity version in list/search results. Container and placement versions
await their own update contracts. Tests cover old receipts, stale ORM rows,
competing updates, permission revocation and precondition/body validation.
No production DB migration or GroundCore implementation.

Draft.5 adds shared empty-container creation and transactional printed
number allocation (see [CONTAINER-NUMBERS.md](CONTAINER-NUMBERS.md)).
The sequence is explicitly initialized by trusted provisioning/import;
no HTTP write adapter is enabled.

Draft.6 adds counted-stock packing and versioned transfers. See [PACKING.md](PACKING.md).

## Local metadata HTTP checkpoint

The isolated local application now mounts the three versioned metadata
PATCH operations under the approved household paths. Hosted activation
remains deferred. Refer to local draft.3 and INVENTORY-HTTP.md for the
transport contract; no schema changes. Real MariaDB HTTP tests exercise
current/stale/missing versions, closed bodies, permissions and rollback.

## 2026-12-08 — Shared catalogue description and notes (local draft.21)

Catalogue definition has two optional ordinary household text fields:
description (what the item is) and catalogue notes (shared reference
information). Neither applies to individual stock location, condition,
serial number, receipt, expiry, lot or warranty. No private/gift notes
or per-user text; UI explicitly explains sharing. Additive shared
Alembic 0018 adds nullable text columns to the current catalogue table,
retaining existing household isolation and PostgreSQL RLS; no inferred
data. Read on exact local item information with the catalogue version;
defer in ordinary list/search queries. Separate local-only
PATCH /groups/{groupId}/catalogue-items/{itemId}/text keeps old
catalogue create/edit/list/receipt and hosted generated contracts intact.
Existing live update permission, HTTPS/Origin/X-CSRF and strong If-Match,
closed nonempty partial body, trim surrounding whitespace, null clears,
nonblank text at most 500 characters per field, existing 4096-byte cap.
No new replay semantics. Accepted edits advance the same catalogue
version once; metadata_changed event stores names of changed fields
and version only, not text. Transactional rollback on event failure.
No stock/placement/media mutation. UI shows real description and
catalogue notes with history; separate explicit editor, changed fields
only, blank clears, stale or uncertain writes block until re-read.
No automatic retry or invented legacy text. The 500-character limit
is a provisional implementation choice, not a legacy archive limit.

Legacy items have name/UPC/category, while box_items and room_items
have placement notes and item_metadata has separately attached notes
and serial/purchase/warranty fields. Keep these distinct; don't promote
placement/attribute notes into catalogue text or truncate legacy data.
Archive preserves all raw values and relationships; live import and
asset/lot mapping require separate review. Both-engine upgrade,
authorization, version, receipt, rollback and scope tests; real HTTP
and Vue edit/clear/conflict tests added. CI pending; no production
migration, device validation or GroundCore change.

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

## 2026-12-08 — Identify one item from grouped stock (#105, local draft.27)

The existing versioned asset PATCH accepts optional identifyOne:true
only for a placement with quantity greater than one and no associated
asset. Ordinary two-field edits still require exactly one unit. Lock
the source, advance its version once and decrement by one; create a
new quantity-one placement and stable asset in the same transaction.
The new placement retains the source's exact box/location and group
context notes (not serial/purchase facts); source identity remains
valid. Total stock and location unchanged; no new acquisition, move,
automatic split or inferred eligibility. Two minimized metadata
activities identify source quantity change and new asset association;
no serial/model or free text in history. Existing packing receipt is
unchanged and stale undo is rejected by its current-state predicate.
No schema/migration/dependency changes. No auto-retry: stale or
uncertain save requires review before any new operation.
The existing /stock/{placementId}/asset URL opens a confirmation
with the recorded before/remaining count and serial/model inputs.
On explicit save, select the returned new unit and load its exact
authorized details at its own shareable stock URL; purchase/warranty
is immediately available. Quantity zero is ineligible. Existing
quantity-one edits, read and purchase operations unchanged.
Both-engine, HTTP and Vue regression tests authored; CI pending.
No independent full-stack or browser run. Owner acceptance outstanding.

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

## 2026-12-09 — Explicit counted-stock consumption (local draft.35)

POST placements/{placementId}/consume is a local-only explicit reduction
of a positive whole quantity, with existing live update permission,
strong placement If-Match, required scoped receipt key and closed body.
Replay within the existing 24-hour window precedes the version check
but follows live authorization; changed input conflicts. Lock the exact
scoped placement; decrement and advance version once, with receipt and
minimized consumption activity in one transaction. No new stock, sale,
movement, undo, lot correction or inferred disposal. Keep zero-count
placement and lot/purpose/location identities for history; positive stock
views exclude it. Individually identified assets remain ineligible until
a separate retirement contract preserves purchase and warranty facts.
No migration or hosted change. Exact stock detail opens a shareable
/consume modal; explicit quantity/remaining and confirmation, forest
action, same-key retry for uncertain response within a conservative
window, review on conflict. No mutation on opening a link.
Both-engine, local HTTP and Vue tests authored; CI pending. No production
deployment, HA changes or GroundCore work.
