# Measured inventory: exact quantity contract proposal

2026-12-09 — Checkpoint A, **proposed for owner review**, not an approved
OpenAPI contract, migration or feature activation. PR #140 delivers counted
production. The following decisions must be reviewed before implementing
measured stock. This is common BoxTrack inventory, HA-local first; neither
a separate Pantry ledger nor a GroundCore change.

## 1. Product behavior

The catalogue definition fixes its inventory dimension. A placement, recipe
component, acquisition, production event and activity refers to the same
catalogue identity and quantity basis. A display preference may change, but
the recorded amount and dimension cannot. An individually identified asset
is only eligible when its dimension is counted and its quantity is exactly
one. A package of flour tracked by count is not automatically 1 kg of flour.

Recommended initial units (case-sensitive codes, not arbitrary free text):

| Dimension | Canonical storage/wire unit | Selectable entry/display units |
| --- | --- | --- |
| count | count | count |
| mass | g | mg, g, kg |
| volume | mL | mL, L |
| length | mm | mm, cm, m |

Use count for all existing catalogue items and quantities, including legacy
records and zero placements. Count means the existing recorded unit, not
a newly inferred package size or SI measurement. An explicit conversion of
packaged stock to measured stock is a distinct future transaction with
source/output lineage, never a metadata edit, unit inference from UPC/name,
or a migration multiplier. New definitions may choose a dimension. Once
created, the canonical basis is immutable in this initial proposal; a
different physical basis requires a different definition and an explicit
future correction or transformation. Review more flexible corrections
separately; no silent reinterpretation of historic recipes or receipts.

Allow decimal entry and exact conversion only within a dimension. No mass
to volume conversion, assumed density, package-size inference, recipe
auto-scaling, household/sale balance duplication, or rounding of stock.
Imperial/culinary units (oz, lb, cups, tbsp), area, time, count-to-measure
conversion factors and per-household preferred display units are subsequent
decisions. Metric is an initial bounded release, not a claim that all
households use metric. Counts still require whole numbers.

## 2. Proposed exact arithmetic and wire shape

Compare alternatives:
- Binary floating point and JSON number for fractional quantities: reject;
  arithmetic and receipt equality can be inexact in both Python and JS.
- Integer micro-units: exact, but a 64-bit value can exceed JS safe integer
  and every aggregate/read needs scale awareness; do not expose raw ticks.
- **Recommend fixed-point decimal with explicit unit**, using SQLAlchemy
  Numeric(18,6) for per-placement and historical measured amounts on both
  engines and standard Python Decimal. A JS exact-decimal library or scaled
  BigInt behind a shared helper can be evaluated before implementation;
  never Number, parseFloat, or toFixed as the authoritative calculation.

Suggested per-row measured range: zero through 999999999999.999999 in
canonical units, smallest increment 0.000001. Writes consume/create
positive amounts; stored zero remains a historical placement. Preserve
the existing count per-row limit 2147483647; do not widen it incidentally.
Check canonical bounds and precision **before** database assignment
because SQL NUMERIC can round an over-scale input. A split cannot exceed
its source. Reject a zero result after conversion, exponent notation,
negative values, NaN, infinity, booleans and numeric JSON values in the
new representation. Reject overprecision rather than rounding. No
locale guessing in the wire parser; accessible localized display may be
added separately.

Candidate quantity object (illustrative, not an endpoint or locked
schema): {"amount":"250.000000","unit":"g"}. Count is
{"amount":"3","unit":"count"}. Canonical wire amounts are decimal
strings: exactly six fractional digits for measured canonical units,
whole digits for count, no leading zero except zero itself. The UI may
accept up to six fractional digits in entry units, normalize exactly,
and display a readable unit without unnecessary trailing zeroes. For
example 0.25 kg and 250 g normalize to the same canonical quantity. The
server accepts canonical form only, cross-checks the immutable catalogue
dimension/unit inside the scoped transaction, and fingerprints the
normalized string plus unit, operation and exact resource/version with
the existing receipt mechanism. A change of display unit alone is not
a write. A different amount is a receipt conflict. Historical receipts
retain their old payload/response shape and operation namespace; never
re-hash or translate them as though they were new writes.

Aggregates use wider exact decimal arithmetic (propose NUMERIC(38,6)
or exact integer/Decimal accumulation with explicit overflow detection).
Do not apply the per-placement limit to an aggregate. Return totals as
strings in the new representation, never int(quantity), JSON float or
Number. Sum only the same catalogue/basis, not 3 jars + 250 g of flour;
a number of placements is a separate integer. Existing v1 counted totals
retain the safe-integer contract while supported.

## 3. Existing implementation impact (reviewed against main e7df9caa)

| Surface | Current assumption / required change before activation |
| --- | --- |
| services/boxtrack_persistence/models.py | Placement.quantity, RecipeComponent.quantity, ProductionInput.quantity/before_quantity, ProductionOutput.quantity, PackingAddition.quantity are Integer. Widen the existing ledger, not a parallel stock table. |
| services/boxtrack_persistence/inventory.py and inventory_reads.py | Catalogue total coerces SUM to int and checks JS safe integer range. New exact aggregate adapter, no truncation. |
| stock_transfers.py and packing_history.py | Acquisition, full/partial transfer, consumption and packing undo use positive integer and exact count comparisons. Apply common quantity validation, same unit and asset guards, locks, versions, receipt and undo snapshot semantics. |
| stock_details.py and inventory_updates.py | Purpose split uses an integer, asset identification and purchase use quantity=1. Unit-aware splits conserve lot; mass/volume/length of 1 never qualifies as one asset. |
| records.py and activity.py | Existing numeric JSON projections and activity facts. New canonical strings and historical count adapter; no historic rewrite. |
| production_recipes.py and production_events.py | Whole-count validation, immutable planned and actual snapshots. Store explicit unit basis for new snapshots; preserve historical count semantics, exact revision and output lot identity. |
| spec/boxtrack-local-reads.openapi.json and localApi.ts | Draft.37 numeric contracts and generated types. Versioned replacement with explicit quantities in every affected request/response; preserve closed validation. |
| LocalProductionCompletion.vue, LocalProductionWorkspace.vue and stock/packing screens | Number(row.quantity), integer stepper, numeric totals and comparisons. Shared measured input and exact display/arithmetic, review all affected screens and links. |

## 4. Compatibility and migration plan

Do not expose measured writes piecemeal through existing integer APIs.
Keep current local draft.37, shared 0025 and hosted draft.8 unchanged in
this PR. A subsequent reviewed local contract must specify a versioned
quantity representation and compatibility handshake for old clients
(including already-open tabs), stale writes and cached bundles. New
quantity-bearing endpoints or a negotiated representation must be
explicitly gated, not silently replace a field type in existing responses.
Before enabling measured stock, every reachable ordinary read/write,
search/scan, packing history/undo, catalogue aggregate, allocation, asset,
production, activity and export path must either support the new
representation or reject it explicitly. Do not hide measured placements
from old stock lists or truncate them to make them look compatible.
Count-only clients in a measured-enabled household may be explicitly
blocked from affected routes pending reload; test all actual old paths.
Final versioning mechanism must be agreed before locking OpenAPI.

Proposed migration: add immutable catalogue basis with count default for
existing records; widen the existing amount columns and preserve every
integer exactly; add historical canonical unit snapshots where needed.
Retain compound household FKs, PostgreSQL forced RLS, MariaDB scope,
nonnegative and asset/count checks. Add dimension-aware validation and
database constraints where expressible; test the application guard as
well. Preserve versions, IDs, zero rows, printed QR mappings, lot links,
recipe revisions, historical activity and receipt bytes. Inventory item
or unit changes must never mutate quantities. New and historical replay
namespaces cannot accidentally execute the same logical mutation twice;
a cross-version uncertain operation must review the original receipt/state,
not mint a new key. Apply migrations first only on disposable MariaDB and
PostgreSQL with synthetic 0025 fixtures including zero, maximum counts,
existing receipt, packing undo and production history. Verify round-trip,
exact old data, backup/restore and bounded migration duration. A downgrade
after fractional data exists is not a lossless rollback; stop and restore
a verified compatible backup under an approved recovery plan, never round,
delete or coerce data to downgrade. HA legacy 3.6.9 remains authoritative;
no production migration or deployment.

## 5. UI behavior

Choose inventory dimension explicitly on new catalogue creation (count
default for ordinary packing, no unit inference). Use shared choice
buttons and searchable record controls. Count uses LocalNumberStepper.
Measured entry uses a compact decimal text input with inputmode decimal,
unit selector restricted to the same dimension, exact validation and
a clear normalized amount. Prefer decimal entry rather than inventing
a universal +/- increment; an explicit step preference can be reviewed.
Changing units preserves the exact amount or flags unrepresentable display,
never silently rounds it. Display units wherever a quantity appears.
Barcode identifies catalogue or stock only, not package weight; scanning
a measured item never implicitly adds 1 g. Output/ingredient picker
shows amount and unit; before/used/remaining quantities are exact, and
production requires explicit confirmation. Keep approved forest/sage
controls and shareable scoped routes. No new tab or workspace-specific
balance. Mobile, keyboard, screen-reader and locale testing required.

## 6. Acceptance and sequencing

The isolated stdlib test oracle in tests/test_measured_quantity_proposal.py
exercises the proposed numeric limits/conversions and conservation. It is
not imported by the app and does not prove database/HTTP/browser support.

Required implementation acceptance:
1. Existing count data and wire behavior survive migration, old receipt
   replay, zero placements, assets, historical recipes and packing undo.
2. 1 kg flour -> transfer 250 g -> 750 g source + 250 g destination;
   move, partial purpose allocation and consumption conserve exact stock
   and lot. 0.1 + 0.2 = 0.3 exactly. No duplicate or asset masquerading.
3. 1 L input consumes 125 mL -> 875 mL remains. Production can mix counted
   jars and measured ingredients with immutable exact source versions,
   recipe revision and distinct output lots; no arithmetic across units.
4. Same canonical request/retry commits once even with different display
   units; mismatched units, changed amount, stale version, insufficient
   quantity, overprecision or overflow reject with no partial write.
   Verify live permissions, tenant isolation and rollback on both engines.
5. Aggregate larger than per-row limit and JS safe integer stays exact;
   stock list/search/scan/history/print/export show units and do not
   suppress fractional stock. Older client can't write or misread it.
6. Test exact OpenAPI schemas/generated types, HTTP, all affected Vue
   flows including decimal edit and review, actual Mac runtime, both
   database engines, migration backup/restore and device acceptance.

Next after approval: contract-first, cohesive measured-stock foundation
for definition, acquisition, transfer, allocation, consumption, read and
packing/history/undo compatibility. Keep activation disabled until all
affected surfaces (including recipe and production) are supported or
explicitly guarded. Then complete mixed-unit recipe and production UI/
lineage on that foundation. Cost basis, waste, reversal, unit-aware
MealPlanner integration and imperial/package conversions remain separate.
No invented APIs or migrations before review.

## Owner decisions requested

Recommended defaults: count/g/mL/mm with six canonical fractional digits;
metric display choices first; immutable definition basis; no inferred
package conversion or rounding; coordinated versioned local rollout.
Review these choices and limits before accepting the contract. If the
owner wants imperial/culinary units or changing catalogue basis in the
first release, define exact conversion/precision and history semantics
first. No permission to migrate production follows from merging this
proposal.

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

## 2026-12-10 — Candidate measured Quick Pack and catalogue creation

#151 owner squash-merged at 1498d1e; Vue and Mac runtime workflows passed.
The existing LocalQuickPack and contextual LocalPackingItemCreate accept
an explicitly discriminated generated candidate client, retaining existing
scan, scoped pagination, photo, undo, stable retry and selection flows.
V1 remains unchanged for existing callers. Candidate creation shows shared
fixed measurement-basis choices; catalogue response basis must match.
Measured packing requires matching canonical catalogue/placement basis,
exact positive stock, same-dimension entry-unit choices and bounded shared
quantity control. Quantity and unit are normalized before receipt capture;
retry uses exact captured body/version/key, not mutable draft. Fractional
source, historical additions and undo labels display exact amount and unit.
Shared media components depend only on their unchanged media methods.
No active shell/runtime switch: only explicit candidate component composition
is supported in this slice; full catalogue manager/search/item/stock and
production screens remain to be adapted before exposing the candidate shell.
Component regressions authored against generated candidate HTTP transport;
CI pending, no live browser/device acceptance or production changes.

## 2026-12-10 — Candidate catalogue, item detail, stock list and consumption

#152 owner squash-merged at 690f04f; Vue and Mac runtime smoke passed.
Existing catalogue manager and item information accept explicitly
constructed candidate client. New definitions choose immutable basis;
metadata updates omit it and validate returned identity/basis. Show exact
wider catalogue total separately from placement amount; validate scope,
basis and canonical stock detail equality by value. Stock view filters
retain route/identity behavior. One measured canonical unit is not an
individual asset; never fetch individual serial/warranty for it.
Consumption uses shared exact input, same-dimension unit choice, source
bound, BigInt remaining preview and captured amount/version/key/remaining
verification. Existing count forms stay on v1 for legacy callers.
Unadapted move/batch/asset/purchase editors explicitly unavailable in
candidate detail, including direct-action links, until next increment.
No shell activation or Universal Find adaptation yet. Component tests
against generated candidate transport and exact subtraction authored;
CI pending, no local browser/device execution. No schema/runtime change.

## 2026-12-10 — Candidate measured movement and batch allocation

#153 owner squash-merged at 48fc4f1; final Vue and Mac smoke passed.
Existing movement, catalogue selector and batch/intended-use forms use
explicit candidate transport. Exact quantity entry and lossless unit
selection, scoped destination records/QR, contextual creation and
captured canonical transfer receipt/version are retained. Full/partial
transfer response validation checks quantity conservation and identity.
Allocation checks exact amount, shared lot, intended use and split
identity/version; exact remaining preview. Version-only batch/allocation
writes require review after uncertainty, not automatic retry. Candidate
item detail enables move and batch actions including deep links. Counted
asset and purchase editors remain explicitly unavailable pending their
adaptation. V1 remains unchanged; no shell activation or schema change.
Component tests authored against generated candidate client; CI pending,
no live browser/device execution or production changes.


## 2026-12-10 — Candidate individual asset and purchase editors

Existing forms use the explicitly selected v1 or generated v2 transport.
Only positive counted stock qualifies, never one measured canonical unit.
Candidate editors verify scoped stock, lot exclusion and version before
reading asset or purchase fields; grouped identification preserves the
source total and selects the returned new unit. Purchase and warranty
payloads are unchanged; frozen terms, explicit policy saves, contextual
policy creation and version-only uncertainty review remain in place.
Candidate detail and direct action URLs use the existing controls. No
schema, migration, dependency, activation or GroundCore change.
Component regressions authored; CI pending. Next: Universal Find/box/scan
and recent views, then mixed recipe/production and isolated acceptance.


## 2026-12-10 — Candidate Universal Find and box workspace

Shared inventory view accepts explicit v1 or candidate v2 client.
Search, exact barcode, box contents and recent definitions retain canonical
basis and quantity; no numeric comparison or v1 conversion. Reuse QR,
placement, activity, artwork and unchanged record contracts. Validate
candidate scope and canonical rows; retain existing routes and views.
Production routes explicitly unavailable until their own candidate UI
conversion. No runtime entrypoint switch or fallback, schema, migration,
deployment or GroundCore change. Component tests authored; CI pending.
Next mixed recipe/production UI and isolated integrated acceptance.


## 2026-12-10 — Candidate mixed-unit production interface

Shared recipe and completion forms use explicit v1 or candidate transport.
Catalogue basis-aware entries, lossless same-dimension metric switches,
positive exact source bounds and remaining previews; recipe plans do not
change stock. Reviewed completion preserves per-source version, exact
canonical body and receipt on uncertainty; response quantities compared
by value with source conservation and output lot identity. History
displays canonical revision and immutable event amounts, not current
balances. Existing scan and destination controls reused. Candidate
production links enabled; active LocalApp remains v1. No schema,
migration, dependency, activation or deployment. CI pending.
Next isolated integrated authenticated candidate acceptance.


## 2026-12-10 — Isolated measured Mac candidate

Explicit `bash modern-dev.sh --measured` selects a distinct synthetic
Compose project, state directory, volume, credentials and household.
The frontend is built from an explicit measured entrypoint, using the
generated v2 client for auth and inventory with no fallback. Runtime
checks owner, inventory sequence and durable measured marker. Fixture
initialization writes the marker only after the empty-domain check and
exclusive gate lock, never retrofits an existing database; seeded
fractional g/mL and counted records are invented. No changes to existing
HA or ordinary Mac preview data. Same fixed loopback TLS port prevents
concurrent operation; stop the other preview first and trust the new
dedicated CA explicitly. CI pending; not production activation.


## 2026-12-10 — Integrated measured browser transactions

#158 owner squash-merged at c9c644f; Python, Vue, existing modern Mac
smoke and isolated measured Mac acceptance passed on final head 3954e51.
The explicit synthetic measured preview is available for owner Mac tests.
Extended the existing trusted-TLS Chromium acceptance after the HTTP
smoke: select actual source placements and destination through visible
controls, preserve exact volume through mL/L conversion, review with
no writes, complete mixed g/mL/count production, verify exact receipt
payload and producer URL, then use a 390px viewport for fractional
consumption (reject overdraft) and a partial transfer. Independently
read actual canonical stock and immutable historical event; verify only
expected domain writes and no v1 fallback. No runtime/contract changes.
CI pending. Physical devices, backup/restore and old writer exclusion
remain separate gates; no production activation.


## 2026-12-10 — Synthetic measured offline restore rehearsal

#159 owner squash-merged at b119cf1; final Python, ordinary Mac and
isolated measured acceptance passed (including real Chromium production,
consumption and transfer). Add disposable CI-only MariaDB restore
rehearsal on both runner architectures after the existing acceptance.
Capture authenticated stock/history/revisions, stop source app, dump
both schemas together with deterministic primary-key row ordering,
stop source database without deleting its volume. Restore logical SQL
into a fresh separate Compose project/volume, recreate scoped local
DB accounts with existing fixture secrets, compare complete logical
DDL/row dumps before starting any app writer. No output of dump data,
cookies or credentials. Restored runtime uses existing owner and marker,
no migration or fixture initialization. Verify restored session, fresh
login, canonical stock and history, producer links, replay of the original
production key without changed balances, current gated v1 read/write
denial and foreign-household rejection. No real-data backup tooling or
production restore/cutover command. CI pending; actual Mac/device and
pre-admission obsolete binary exclusion remain release gates. SQL dump
rehearsal covers MariaDB database state, not externally stored files or
production backup lifecycle. Restored sessions are tested only to prove
synthetic identity-store fidelity, not to prescribe production session
retention after recovery. Both disposable volumes retained until runner
cleanup; no deletion or restore over source.


## 2026-12-10 — Obsolete inventory writer fencing rehearsal

#160 owner squash-merged at 1f21645; Python and both measured runtime
jobs passed on 0cbb231. Actual logs confirm identical SQL schema/row
dumps and restored authentication, stock, history and receipt replay.
Add an isolated CI-only fencing probe in the fresh restored database
before app startup. A temporary inventory-schema account directly
executes SQL (no current application gate); prove an uncommitted
measured stock change, lock account, reject new login, verify existing
connection still active, explicitly kill it, reject its attempted
commit, remove account and reject reconnect. Compare the complete
logical dumps again; then run existing restored v2 and gated v1 checks.
This proves the database fencing mechanism, not that a historical
binary has been inventoried or a production deployment fenced.
No production credentials, data, migration, runtime or HA changes.
Actual Mac/device evidence and a separately approved offline activation
plan remain gates. Production plan must enumerate all writers and
principals (including identity and migration roles), disable restart,
drain and terminate old sessions, replace secrets, prevent old binaries
obtaining new credentials, preserve verified backups and reject
destructive downgrade. Hosted PostgreSQL fencing is a separate
deployment gate. CI pending.


## 2026-12-10 — Proposed offline measured activation and recovery

#161 owner squash-merged at fa2ed10; Python and both measured runtime
jobs passed on ca5c2c0. Actual logs prove the synthetic database
fencing mechanism, rollback, exact dump reconciliation and subsequent
restored runtime acceptance. [MEASURED-ACTIVATION.md](MEASURED-ACTIVATION.md)
records the proposed offline procedure, release gates and recovery
decision matrix. Legacy HA migration and modern measured activation
are distinct, neither authorized by this PR. A populated counted-to-
measured rehearsal, production backup including external files,
deployment-specific writer fencing, actual device/HA acceptance,
reviewed operator implementation and explicit owner approval remain
outstanding. No executable operator, marker, schema, API, runtime,
production data or GroundCore changes. Independent production costing
design can continue without activating the candidate.
