# BoxTrack — API Compatibility & Versioning

Updated 2026-12-01. Target design proposal for review.

## Recommendation

Keep the **existing unversioned** `/api/...` endpoints as a compatibility interface for the Home Assistant (HA) frontend. Introduce **`/api/v1/...`** as the first versioned BoxTrack application API, described in a source-controlled OpenAPI contract under `spec/`. The number `v1` denotes a **contract version**, not a promise that the product is production-ready.

The Vue client should consume generated types and API methods from the reviewed versioned contract, never hand-maintained fields. During migration, an adapter behind the `/api/v1` boundary can read/write existing data while presenting the **new** domain model. Do not simply rename the unversioned endpoints; that would falsely make legacy fields the permanent contract.

```mermaid
flowchart TD
  HA[Legacy HA frontend] --> OLD[Unversioned /api]
  VUE[New task-first Vue frontend] --> NEW[Versioned /api/v1]
  NEW --> POL[Authorisation & domain validation]
  POL --> ADP[Temporary legacy adapter]
  ADP --> DATA[Current MariaDB and images]
  POL --> CORE[Future BoxTrack domain service]
  CORE --> NEXT[New data store]
```

### Coexistence rules

1. Old and new UIs are **views of the same authoritative inventory** during the parallel period. Do not dual-write into independent databases without an explicit synchronization and recovery design.
2. Existing HA routes retain documented behavior. Their removal is a **separate approval** after the new interface is proven and old printed QR links remain valid.
3. If a new feature requires domain behavior that the legacy model cannot safely express (nested shelves, per-household auth, restricted Presents), do **not** emulate it by silently dropping fields. Delay exposure until the underlying service supports it.
4. Add explicit versioned routes only with a validated OpenAPI definition and contract tests for both the new and legacy behaviors.
5. Prefer additive updates within `v1`. Breaking request/response changes introduce `v2` or a carefully coordinated, tested transition. Record deprecation and support windows in decisions.
6. Use operation IDs / idempotency keys for writes intended for offline replay, with backend enforcement.
7. Separate data migrations from API version changes: the new API shape may remain stable while its implementation changes from a legacy adapter to the new inventory service.
8. All authorization is server-side. A legacy endpoint is **not** suitable for exposing a new multi-household or private-gift data set without additional enforcement.

### GroundCore boundary during development

Depend on an explicit **household-context interface**, not a hard-coded user in application logic. A configurable development stub may provide a deterministic household and limited test roles **only when explicitly enabled in local/test environments**. Production or public deployment must fail closed without authenticated GroundCore verification (or another separately approved secure provider).

Household role candidates: view, add, update, manage. Presents require a separate creator/private-share policy even when a member has broad household access.

### Migration and rollout order

1. Capture source data and relationships safely; define target data model independently.
2. Establish legacy characterization tests; publish first small `v1` OpenAPI contract for search/box/room/packing/label.
3. Implement a typed compatibility adapter and run both clients against one authoritative store.
4. Introduce the revised domain store behind `v1`, using deterministic migration IDs and read-back reconciliation.
5. Bring GroundCore integration online when its package/contracts are ready; replace dev stub without UI or application-business-rule rewrites.
6. Enable offline/native clients against the same contract after auth, conflict handling and idempotency are verified.
7. Retire HA and unversioned endpoints only after explicit migration and rollback sign-off.

## Testing

- Legacy regression tests and versioned schema contract tests run in CI.
- Both UI paths must show identical box identity, quantity and location for shared records.
- Runtime auth tests verify that dev stubs cannot activate in production and that unauthorized households cannot read/write.
- A migration rehearsal must verify read-back and QR-compatibility, not merely HTTP 200s.

## Local draft.25 — manufacturer warranty estimate

Add the response-only nullable estimatedManufacturerExpiry calendar date
to AssetPurchase on existing GET/PATCH. SetAssetPurchase is unchanged
and rejects the derived property. No persistence or hosted changes;
regenerate local types via the existing npm api:generate gate. The date
is an estimate, not coverage confirmation or policy eligibility.

## Local draft.26 — Explicit purchase save establishes single-unit identity

Existing purchase PATCH can create the individual asset if absent, under the same scoped placement lock and expected version, atomically with purchase facts and activity. No new schema or wire fields; GET unchanged. No multi-unit promotion or stock mutation.

## Local draft.27 — Explicit identify-one

Add optional identifyOne:true to SetPlacementAsset. When supplied,
PATCH returns the new single-unit PlacementAssetState rather than
source; If-Match still applies to original grouped source. Omit for
existing quantity-one edits. False, zero/single-unit split and stale
source rejected; source remains addressable. No schema changes.

## Local draft.28 — Named policy management

GET/POST /groups/{groupId}/warranty-policies and GET/PATCH
/groups/{groupId}/warranty-policies/{policyId} expose current definitions.
Bounded list, exact scope, complete explicit terms, existing create
receipt and strong versioned edit contract. No delete or purchase
association. Shared 0021/auth 0003, auth draft.1, hosted draft.8 unchanged.

## Local draft.29 — Scan-aware read-only lookup

GET /groups/{groupId}/catalogue-items/by-barcode?q={numericCode}
returns exact stored code definitions, paged including duplicates and
unplaced definitions, preserving leading zeros. ASCII digits 1–64;
not a GTIN validity assertion. GET /groups/{groupId}/containers/
{containerId}/stock returns paged SearchMatchPage of positive placements
with item/container context in exact authorized box. Existing fuzzy
search and container placement endpoints unchanged. Both local-only.

## Local draft.30 — Exact positive stock by barcode

GET /groups/{groupId}/stock/by-barcode?q={numericCode} returns paged
SearchMatchPage for positive recorded placements with exact stored
numeric catalogue code, including duplicate definitions and loose
stock, preserving leading zeros. Same ASCII digits 1–64, authorization
and paging as exact catalogue lookup. Zero quantity and substring
matches excluded. Local only; no change to ordinary fuzzy search,
hosted/auth contracts, schema or stock writes.

## Local draft.31 — Location list search

Local GET /groups/{groupId}/locations accepts optional q, 1–200
characters, literal case-insensitive name substring. Existing stable
pagination, live household access, validation and response shape
retained. Omit q for unfiltered browse. No ancestor-path search.
Hosted reads still reject undeclared q; no generated hosted changes.
Shared 0021/auth 0003/hosted draft.8 unchanged.


## 2026-12-08 — Local purchase warranty association (draft.32)

GET/PATCH /groups/{groupId}/placements/{placementId}/warranty-policy
exposes existing frozen snapshot service. Explicit closed object
{policy:{policyId,policyVersion}} or {policy:null}; strong placement
If-Match, current policy version, existing live access/update permission,
Origin/CSRF, no-store, request limits and error mapping. No implicit
purchase creation, write on GET or retry. Return exact purchase facts,
placement version, historical policy terms/name/version/currentVersion
and nullable estimatedExtendedExpiry. Ordinary purchase GET/PATCH
unchanged; explicit existing-purchase operation preserves snapshot on
normal edits. UI must present two explicit saves for new purchases,
not pretend atomicity. Policy listing supports optional literal
case-insensitive name substring q with real filtered pagination.
Generated client methods and contract/transport regressions authored;
CI pending. No new migration, hosted/auth change, actual-date override,
legacy interpretation, dependency, deployment or GroundCore change.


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


## 2026-12-09 — Stock views, purpose and expiry (local draft.34)

Resume functional work after verified owner merges #128/#129/#132.
One authorized read-only GET /groups/{groupId}/stock projection:
positive placements joined to scoped catalogue, container and optional
lot; exact stock identity/version/quantity, lot code and dates, purpose.
Filters combine before server paging: all/household/sale/unassigned,
known expiry <= explicit calendar date or unknown expiry, literal
name/category/batch/box substring, exact barcode and optional exact
box/item. Null expiry is not expired; known dates sort first and then
placement ID. No new stock table, quantity mutation, category-based
ACL or hosted/receipt shape change. Pantry initially shows explicitly
household-allocated stock (not inferred food); Make & Sell shows sale
intent only. All-stock view accessible from catalogue and exact-item
stock list; filters and page in scoped fragment, exact stock drilldown
returns to filters. Shared choice controls, neutral/forest ordinary
filter action, lime explicit scan, contextual existing code scanner,
box scope + exact barcode, no inferred matches or mutation. Existing
visual reference inspected and tokens/mobile nav/gallery preserved.
Tests authored for both engines, HTTP validation, route/app workflow;
existing visual runner extended for stock desktop/mobile screenshots,
computed action colours, filters, overflow, clearance and axe. CI
pending; no local or device test claimed. #130 approved separate
functional scope after consumption or before further production/UI
work, #131 manual/physical checks deferred. No production migration.

## 2026-12-09 — Local recipe and completed production transport (draft.37)

Local-only authenticated /production-recipes list/create, exact current
GET/PATCH with strong If-Match + required receipt, paged /revisions and
exact revision GET; /production-events list/complete and exact event GET;
 /stock-lots/{lotId}/producer GET (null for existing non-produced lot,
404 missing/inaccessible). Lists return bounded summaries, not N+1 detail
reads; current recipes optionally filter literal case-insensitive name.
Existing scoped access, no-store, origin/CSRF and replay boundaries.
Completion carries exact versions per input, no global If-Match, returns
201 on success/replay; stale input 412, conflict 409. Only new writes have
a bounded 262144-byte JSON stream with known content length; other limits
unchanged. Existing ordinary item activity now projects production input
and output labels; no arbitrary details. Generated Vue client transport,
real local HTTP and client tests authored; CI pending. No production UI
yet, new migration, deployment or hosted contract change.

## Local measured quantity version boundary — 2026-12-09

Recommend an explicit /api/boxtrack/v2 local inventory namespace rather
than changing JSON types under v1. Canonical quantity component at
spec/boxtrack-quantity-v2.schema.json; no mounted v2 routes yet. Reuse
current cookie authentication, live scope, Origin/CSRF, version and
permission checks. Until full compatibility tests, 0026 database gate
rejects all measured basis/amounts; v1 behavior remains count-only.
Before measured activation, old v1 inventory requests must fail closed
for measured-enabled households (including cached tabs and writes),
not hide or round records. Login/session may remain on existing auth
contract. Define the persistent household gate, transaction and race
semantics, cross-version receipt/reload review, error and complete
operation schemas in next PR; do not expose v2 piecemeal. Hosted and
legacy HA interfaces remain separate and unchanged.

## 2026-12-09 — Unmounted v2 contract and count bridge

#142 owner squash-merged at 36be1ea; all eight final PR workflows passed,
including both database engines, Mac rehearsal and isolated/local HTTP.
Candidate local v2 draft.1 covers existing inventory routes and explicit
canonical quantity/positive/aggregate schemas, immutable quantityUnit on
create and read. Counted compatibility bridge delegates catalogue,
acquisition, movement, consumption, allocation, packing undo/history and
stock read/scan/aggregate operations to existing services; no second ledger
or receipt namespace. Receipt-backed writes require the original key;
stock-details retains strong version and reconcile-on-uncertainty semantics.
Authorized count bridge does not accept measured writes; DB 0026 count-only
gate remains authoritative. Large count aggregate projection uses an explicit
internal read option; v1 safe integer range unchanged. Full candidate spec
is unmounted; other routes including mixed-unit recipes/production need
implementation before activation. No generated client yet because no v2
transport is exposed. Unit, both-engine replay/conservation and local schema
regressions authored; CI pending. No production migration or GroundCore work.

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

## 2026-12-09 — Canonical inventory stock projections

#147 owner squash-merged at d6c210e; all six final PR workflows passed,
including actual fractional transactions on MariaDB and PostgreSQL.
CanonicalStockReadService now reuses InventoryReadService's authorized,
scoped query methods with explicit record projection hooks and v2 admission.
Catalogue, search/barcode/box/item placement lists, stock view/details,
asset state, item totals and known activity quantity snapshots are mapped
without inferring units from amount or looking up historical count basis.
Existing minimized item/box activity shapes remain unchanged. Canonical
mutation facade delegates to the existing v2 create/update/stock services,
normalizing counted receipt output to quantity objects without rewriting
stored receipts or changing keys. Canonical catalogue metadata edits preserve
basis. Ordinary versioned create/update operations, local packing history,
recent views and workspace preferences support opt-in internal v2 admission;
local owner/permission checks unchanged. Count bridge retained only for
unmarked-household compatibility regressions. No mounted v2 routes, marker
writer, new migration, production deployment or GroundCore change.
Tests authored for both-engine fractional and mixed-household projections,
replay, immutable metadata basis, activity minimization and v2 schema
validation against local real count records; CI pending. Media service and
mixed-unit recipe/production still require v2 integration and contract tests.
Next: mixed-unit recipe/production, remaining media and route parity,
generated client/UI and separately approved offline activation with old
instance exclusion and restore evidence.

## 2026-12-09 — Mixed-unit recipe and production candidate (0031)

#148 owner squash-merged at ba66cf5; six final workflows passed. 0031
relaxes only recipe/production unit and count-range checks: existing
compound catalogue basis FKs require a matching canonical unit and, for
measured catalogue, durable household marker. ASCII checks retain exact
case; positive quantities, count bounds, before >= consumed, asset
eligibility, household scope and immutable lot/revision links retained.
Existing rows untouched. Recipe planning accepts explicit canonical input
and output quantities with no stock effect. Completion locks sources in
existing deterministic order, uses shared exact debit, validates all output
bases/destinations before writing, and persists unit snapshots for consumed,
before and output amounts; exact remaining reconstructed with Quantity.
Count fingerprints and stored receipt JSON unchanged; v2 response conversion
occurs after create_once, including old receipts. Legacy sessions still
reject marked households. Both-engine regression authored for mixed g/mL/
count, wrong basis, atomic output failure, replay/conflict, stale versions,
permissions, subsequent measured output as input and historical revision;
local candidate schema and preexisting count receipt checks plus strict
unit tests. CI pending; no local runtime execution. No marker writer,
mounted v2, production migration or GroundCore changes.

Next: remaining media service and v2 route parity with authenticated local
composition, generated client/UI, real-device and backup/restore gates.
Keep activation disabled until every surface is verified and old binaries
excluded. Cost, waste, reversal and MealPlanner remain separate slices.

## 2026-12-10 — Candidate local v2 route parity (draft.2)

#149 owner squash-merged at d20cc27; six final workflows passed, including
mixed-unit recipe/production on both engines. Shared read/write route
builders now register distinct v1/v2 namespaces with identical auth,
Origin/CSRF, scope, bounds, no-store and error boundaries. The isolated
local app factory has an explicit code-only enable_candidate_v2 opt-in;
default false, no environment setting, no public activation endpoint.
All 49 path templates reuse existing domain services, including media
ACL and artwork, and exact receipt response projections for stock and
asset mutations. No new database migration, marker writer or runtime
entrypoint changes. Existing v1 clients still fail closed for marked
households; unmarked households cannot create measured catalogue rows.
Candidate spec draft.2 describes test composition only. CI pending:
route/method parity, real authenticated MariaDB count and measured HTTP,
legacy receipt replay, origin/CSRF, scope, logout, media/navigation
reads, default v1-only absence and persistent marker denial authored.
Next: generate isolated v2 client from draft.2, UI unit-aware entry,
exact display and production forms; expand real HTTP/schema tests across
all mutations and device acceptance, only then separately approve offline
activation with obsolete-binary exclusion and tested backup/restore.
No HA deployment, production migration, GroundCore or real activation.

## 2026-12-10 — Candidate generated client and exact quantity controls

#150 owner squash-merged at 7dc9bf2; nine final PR workflows passed.
Generate candidate draft.2 OpenAPI types alongside existing v1/auth types
and a candidate-only typed wrapper from the maintained local transport.
Generation asserts exact operation and method/path parity, and shares
error, version and receipt header handling. Candidate wrapper binds to
v2 only; auth unchanged; no auto-fallback, no active UI/runtime switch.
Exact BigInt helpers validate bounded canonical per-row amounts and wider
totals, normalize approved metric entry units without rounding, reject
incompatible basis/overprecision, compare same-basis rows and support
lossless display unit conversion. Shared compact quantity stepper keeps
raw text drafts and explicit errors; plus/minus changes one display unit
only within bounds. No new dependency, schema change or activation.
Next: integrate candidate typed transport and quantity controls into
isolated catalogue/packing/search/stock/recipe/production screens, then
real HTTP/browser/device acceptance, old writer exclusion and separately
approved offline activation with backup/restore. CI pending; no local
runtime execution. No HA/GroundCore change.

## Local v1 draft.39 and v2 candidate draft.4 — Type details and display groups (#178)

Additive response fields only; no new operation, and request bodies are
unchanged. The hosted contract stays at draft.8 and does not return them.

| Schema | Used by | Added |
| --- | --- | --- |
| `SearchMatch` | Search, stock, stock by barcode, box contents, item placements | `details`, `purchasedOn`, `purchaseStore`, `displayGroup` (`key`, `label`, `quantity`, `byPurpose`) |
| `SegmentInformation` (new) | Exact placement | `SearchMatch`, whose `displayGroup` also has `members` (at most 50), `memberCount` and `membersTruncated` |
| `TypeRecord` (new) | Catalogue list, catalogue by barcode, item information | `CatalogueItem` plus `barcodes`, `details`, `defaultWarrantyDuration`, `defaultWarrantyUnit` |
| `CatalogueItem` | Creates, edits, recent views, `SearchMatch.item` | Nothing; `upc` is marked deprecated |

Local v1 draft.40 and v2 candidate draft.5 add `purpose` to `SearchMatch` and
`SegmentInformation` (#254): the segment's own intended use, `household`,
`sale` or null when unassigned.

The server always returns the added fields. They are not in `required`, so
clients typed against the previous draft stay valid until 6c uses them.
A paged read that expands a whole display group follows in draft.41.

## Local v1 draft.41 and v2 candidate draft.6 — Type detail writes, barcodes and group members (#178)

Additive. Both versions have the same operations; v2 uses quantity objects.
The hosted contract stays at draft.8 and local auth at draft.1. The `purpose`
field of draft.40 (#254) is unchanged.

| Operation | Request | Answer |
| --- | --- | --- |
| `GET /catalogue-items/{itemId}/details` | Paged | Every detail, archived ones last, with `archived` and its `version` |
| `POST /catalogue-items/{itemId}/details` | Key | 201 with the detail |
| `PATCH /catalogue-items/{itemId}/details/{definitionId}` | If-Match (detail), key | The detail. `archived: true` archives, `false` restores |
| `GET /catalogue-items/{itemId}/barcodes` | | `barcodes`, and the Type's `version` for If-Match |
| `PATCH /catalogue-items/{itemId}/barcodes` | If-Match (Type), key | `action`: `add`, `remove` or `reorder`. Returns the version and count |
| `PATCH /placements/{placementId}/details` | If-Match (segment), key | `changeId`, `source`, and `created` when some units split off |
| `POST /detail-changes/{changeId}/undo` | Key, body `{}` | `changeId`, `undoneAt`, `source` |
| `GET /placements/{placementId}/group-members` | Paged | `placementId`, `quantity`, `purpose`, `version`, by ascending ID |

| `reason` on a 409 (additive) | When |
| --- | --- |
| `detail_limit` | A 21st active detail, by create or restore |
| `detail_key_used` | The key exists on this Type, also on an archived detail |
| `option_in_use` | An option was left out that a recorded value uses |
| `detail_archived` | A new value for an archived detail |
| `measured_whole_only` | Part of a measured segment |
| `no_change` | Some units already have the requested values, so a split would be pointless |
| `barcode_used`, `barcode_limit` | The Type has this barcode, or has 20 |

A refused Undo, also one after 24 hours, too little stock and a reused key have
no `reason`: they keep the existing conflict shape. `upc` stays deprecated; how it follows the
barcodes is in [ASSET-STOCK-METADATA.md](ASSET-STOCK-METADATA.md).
`GET /catalogue-items/{itemId}/activity` has two more kinds, `details_changed`
and `details_change_undone`. Only these have `quantity`, the number of units.
The request schemas refuse what the server refuses: a detail change needs at
least one of `details`, `purchasedOn` and `purchaseStore`, choice kinds need
`options`, and only a number has a `unit`. Rules that depend on stored records,
such as the kind of an edited detail, and text of spaces only are checked by
the server alone.
Bodies of the three writes with long text or option lists may be up to 262144
bytes; the others keep the 4096-byte limit.

## Local v1 draft.42 and v2 candidate draft.7 — Household default currency (#251)

Additive. The same in both versions. The hosted contract stays at draft.8 and
local auth at draft.1.

| Operation | Who | Request | Answer |
| --- | --- | --- | --- |
| `GET /household-settings` | Any member | | `defaultCurrency`, `version` |
| `PATCH /household-settings` | Owner (`boxtrack.household.manage`) | If-Match, key, `{"defaultCurrency": "USD"}` | The new `defaultCurrency` and `version` |

| Status | When |
| --- | --- |
| 400 | Not an active code in capitals, another field, or no key |
| 403 | Not the owner |
| 404 | Not a member |
| 409 | The key was used for another change |
| 412, 428 | Outdated or missing If-Match |

A household that never changed it has CAD at version 1, so the first change
sends `If-Match: "1"`. `CurrencyCode` lists the codes that can be chosen. The
answer allows any three capitals, because a saved code can be withdrawn later.

## Local v1 draft.46 and v2 candidate draft.11 — Store names for suggestions (#272)

Additive, and the same in both versions. The hosted contract stays at draft.8 and
local auth at draft.1.

| Operation | Who | Request | Answer |
| --- | --- | --- | --- |
| `GET /stores` | Any member | `q`, `limit`, both optional | A list of `name` and `useCount`, most used first, then alphabetical. Empty for a household without stores |

| Parameter | Rule |
| --- | --- |
| `q` | Up to 200 characters. Trimmed. Matches anywhere in the name, regardless of case; `%` and `_` are ordinary characters. Without it, or blank: the most used names |
| `limit` | 1 to 50, 20 by default |

- `name` is trimmed, in the spelling used most. Names that differ only in case or outer spaces are one entry.
- `useCount` counts asset purchases and stock records that have the store, used-up stock included.
- 400 for anything else, 404 for another household. No pages: a longer `q` finds the rest.

## Local v1 draft.45 and v2 candidate draft.10 — Settings registry (#274 phase 1)

Additive, and the same in both versions. The hosted contract stays at draft.8 and
local auth at draft.1. `GET` and `PATCH /household-settings` keep their requests
and answers, and now use the same stored values.

| Operation | Who | Request | Answer |
| --- | --- | --- | --- |
| `GET /settings` | Any member | | `settings[]`, see below |
| `PATCH /settings/{settingKey}/global` | `boxtrack.instance.manage` | If-Match, key, `{"value": …, "locked": …}` | `key`, `level`, `value`, `locked`, `version` |
| `PATCH /settings/{settingKey}/household` | `boxtrack.household.manage` | The same | The same |
| `PATCH /settings/{settingKey}/user` | The account itself | The same | The same |

| Setting | Type | Default | Levels | Lockable |
| --- | --- | --- | --- | --- |
| `household.currency` | currency | `CAD` | global, household | No |
| `lookup.online` | bool | `true` | global, household | Yes |

| In `settings[]` | Meaning |
| --- | --- |
| `value` | What applies to the calling account |
| `source` | Where it comes from: `default`, `global`, `household` or `user` |
| `locked` | The level it comes from has locked it |
| `levels[]` | For each level that the setting has: its own `value` or null, `locked`, `version` for If-Match, and `canChange` for the calling account |
| `valueType`, `constraints`, `default`, `lockable` | What it may hold |
| `tab`, `group`, `order`, `labelKey`, `descriptionKey` | Where and how a screen shows it |

| Status | When |
| --- | --- |
| 400 | Unknown setting or level, a level the setting does not have, a value that does not fit, a lock that is not possible, another field, or no key |
| 403 | No permission for this level |
| 404 | Not a member |
| 409 | The key was used for another change, or a higher level has locked the setting (`reason: "setting_locked"`) |
| 412, 428 | Outdated or missing If-Match |

- `value: null` resets a level, so that the next higher one applies again. It also removes the lock.
- `locked` left out: the lock stays as it is.
- A level that never had a value is at version 1, so the first change sends `If-Match: "1"`.
- The answer to a change says what that level holds now. For the value that applies, read the settings again.
- `canChange` is for showing or hiding the controls. It grants nothing: every `PATCH` is authorized again.
- New: `PATCH /household-settings` can also answer 409 with `setting_locked`, once an admin has locked `lookup.online`.
- A change of either setting for the household advances the `version` of `/household-settings`, whichever endpoint made it.

## Local v1 draft.44 and v2 candidate draft.9 — Barcode lookup (#237)

Additive. The same in both versions; v2 uses quantity objects in `stock`. The
hosted contract stays at draft.8 and local auth at draft.1. The existing barcode
reads are unchanged.

| Operation | Who | Request | Answer |
| --- | --- | --- | --- |
| `GET /barcodes/{code}/lookup` | Any member | 1 to 64 digits, as scanned | See below |
| `GET /household-settings` | Any member | | Also `onlineLookup` and `canManage` |
| `PATCH /household-settings` | Owner (`boxtrack.household.manage`) | `defaultCurrency`, `onlineLookup` or both | As the read, with the new `version` |

| In the answer | Meaning |
| --- | --- |
| `code` | The normalised code: a 12-digit UPC-A gets a leading 0 |
| `source` | `household`, `global`, `openfoodfacts`, `upcitemdb` or `none` |
| `cached` | The answer is an earlier online one. `source` is then the original provider, or `none` when no provider knew the code |
| `household` | `types` and `stock`, the first 50 of each, with `typeCount` and `stockCount` |
| `global` | Empty until #238 |
| `suggestion` | `name`, `brand` and `quantity` (the size on the package) to prefill a new item, or null. Nothing is created |
| `attribution` | `text`, `url` and `licenseUrl` to show with the suggestion, or null |
| `attempts` | The steps that were reached, in order, each with `provider` and `outcome` |

| `outcome` | Meaning |
| --- | --- |
| `hit`, `miss` | It knew the code, or not |
| `error`, `timeout` | No usable answer, or the provider does not take this code. It may still know the product |
| `disabled` | The household turned online lookup off |
| `circuit_open` | The provider failed several times and is left alone for 5 minutes |
| `rate_limited` | The whole server has used the requests that this provider allows for now, or this household asked for more online lookups in a minute than the server is set to, 30 by default |
| `unsupported` | Not a product barcode, so it was not sent |

- A provider that fails never makes the request fail: the status is 200. 400 is for anything but digits, 404 for another household.
- The online steps can take about 4 seconds together.
- A `PATCH` with only `defaultCurrency` works as before. An empty one is refused.
- `canManage` says whether the calling account may change the household's settings. It is for showing or hiding the controls. It grants nothing: every `PATCH` is authorized again, and one that sends `canManage` is refused.
- `onlineLookup` and `canManage` are optional in both contracts, although the server always returns them, so that clients typed against the previous drafts stay valid.

## Local v1 draft.43 and v2 candidate draft.8 — One read and one write for a display group (#263)

Additive. The same operations in both versions; v2 uses quantity objects. The
hosted contract stays at draft.8 and local auth at draft.1. The write of one
segment, `PATCH /placements/{placementId}/details`, is unchanged.

| Operation | Request | Answer |
| --- | --- | --- |
| `GET /placements/{placementId}/group-details` | | `token`, `memberCount`, `quantity`, `byPurpose`, `details`, `purchasedOn`, `purchaseStore`, `records`, `recordCounts` |
| `PATCH /placements/{placementId}/group-details` | If-Match (`"<token>"`), key; the body of a segment change, where `quantity` counts units of the group | `changeId`, and `changes`: `source` and `created` for each touched segment |
| `POST /detail-changes/{changeId}/undo` | As before | As before, plus `sources` when the change touched several segments |

| In the read | Meaning |
| --- | --- |
| `details[]` | `definition` (as in the Type's own list), `mixed`, `value`, `display` |
| `mixed: true` | The members differ. "Not recorded" differs from every value, also from a recorded "no". `value` is then null, and the values are not listed |
| `records` | The asset, batch, purchase and warranty of a single unit. Null for anything larger |
| `recordCounts` | How many members have a serial number, model number, batch code, expiry date, purchase and warranty |
| `token` | 64 hexadecimal digits. Outdated as soon as a member changes, joins or leaves |

| Status | When |
| --- | --- |
| 400 | An `If-Match` that is not a quoted token; otherwise as for one segment |
| 404 | The segment does not exist, or the household is not the caller's |
| 409 `group_limit` | More than 200 segments, for the read and for the write |
| 409 `no_change` | All these units already have the requested values |
| 409 `measured_whole_only`, `detail_archived` | As for one segment |
| 409 without a `reason` | Too many units, used-up stock, a reused key, a refused Undo. For the read: segments disappeared during each of three tries, so read again |
| 412 | The token is outdated. The same shape as an outdated version |
| 428 | No `If-Match` |
