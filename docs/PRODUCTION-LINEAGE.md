# Production and recipe lineage

2026-12-09. Shared domain, HA-local first. This document distinguishes the
internal recipe foundation under review from proposed completed production
behavior. It is not a new HTTP contract or a production deployment decision.

## Requirements and boundaries

Food, crafts, Garden and Make & Sell reuse the existing catalogue, placements,
lots and intended use. A saved or scheduled recipe does not move, acquire or
consume stock. Completed production explicitly records actual inputs and outputs.
Leftovers/byproducts can become inputs to another event, retaining lineage.
Allocation or physical movement of the output must not clone the production
event or the lot. Gift/private inventory is not part of this ordinary household
slice. No GroundCore implementation or MealPlanner integration yet.

## Internal foundation — 0024

- Stable household recipe ID; version is the current revision pointer. Every
  create or edit appends a complete immutable name and terms snapshot. No delete,
  archive or in-place historical revision edit. No recipe name uniqueness
  assumption. Explicit read by exact historical revision or current head.
- Components point to existing catalogue IDs through compound household
  foreign keys; direction input/output and positive integer quantity.
  One occurrence of each item per direction; the same item may appear in both
  directions (for example, material rework). Component order is nonsemantic.
  Both directions require 1–50 distinct rows, each count <= 2147483647.
  These limits are provisional implementation choices for review.
- Recipe units are only the existing counted inventory units (one jar, one
  packet, one portion as separately defined by the catalogue). Do not interpret
  a count as grams, millilitres, currency, or a conversion. Fractional/measured
  inventory requires explicit units and exact arithmetic in a later contract.
- Use live ordinary add permission on create, update on revise, household read
  access on get. A current expected recipe version and a row lock serialize edits.
  Both writes require the existing scoped receipt (24 hours). Exact authorized
  replay returns the original snapshot, not the latest revision. No stock
  mutation; minimized activity only records recipe identity and version.
- Append-only service behavior; no public mutation or deletion route. Shared
  MariaDB and PostgreSQL schema, explicit scoped queries plus forced RLS.
  New tables only; no existing record changed, no inferred historical data.

## Internal completed production — 0025 (review candidate)

A completion records one stable event with an optional explicit recipe ID and
exact immutable revision. Recipe terms are planned quantities, not a claim of
what happened. Actual inputs identify exact non-asset positive placements,
current versions and actual positive whole counts; reject duplicate source
IDs, stale/insufficient/foreign stock, and individually tracked assets.
Actual output lines identify existing catalogue IDs, quantities, explicit
destination and purpose, batch facts (production date, optional expiry/code).
Never assume purpose from a workspace or infer expiry. New output stock uses
ordinary placements and new lot IDs, not a parallel inventory ledger.

One scoped transaction: live add **and** update permission, required receipt
claim, validate/lock all source placements in deterministic ID order, verify
versions and scoped catalogue/destinations, reduce source quantities once,
advance versions, create output lots and placements, append immutable actual
input/output lineage and activity, return exact identifiers. Rollback all on
any failure. Zero input placements remain for provenance. Store source lot
identity and actual consumed count, not a mutable join to current quantity.
A later split, allocation, transfer or consumption keeps the output lot's
provenance. Never replay after receipt expiry without checking current state.

Conservation is per item/unit: previous balance minus its actual inputs plus
its actual outputs. Do not compare numeric totals across different products
or units (three ingredient packets may produce ten jars). A plan alone changes
no balance. Output may subsequently become an input; the chronological directed
event graph must not invent cyclic historical lineage. No silent sale, disposal,
spoilage, undo, waste, conversion, cost or automated recipe scaling in this
initial whole-count completion proposal.

Acceptance: 5 ingredient units -> use 3 -> 2 remain and 10 new jars;
one atomic completion, exact replay without double decrement; changed receipt
conflict; stale competing completion fails; no partial write on output or
activity error; historical recipe revision still resolves after edits; allocate
one of 10 jars to household (9 sale + 1 household) then consume it (9 remain);
all 10 share original production lineage. Test cross-household/permission,
both engines, concurrent updates, replay, subsequent output-as-input and
rollback before exposing a local spec and UI. Explicit separate review for
measured quantities, waste, corrections/reversal, expiry propagation, cost
basis and recipe import/integration.

## Implemented 0025 details and remaining exposure

The internal service now implements the atomic completion described above.
The payload is closed: nullable recipe reference (id/version), 1–50
unique exact source placements (id/version/count), 1–50 actual output
lines, each with a positive count, one explicit room or box, explicit
purpose (including null), mandatory production calendar date and optional
batch code/expiry. Repeated output item IDs are permitted and create
separate lots, not inferred merges. The chosen explicit destination and
batch facts are historical snapshots, not changing current metadata.
The event points to the immutable recipe revision even if it is no longer
current. Actual inputs and outputs can differ from the plan; the completed
event is not a claim of adherence to a recipe. Zero-count sources survive.

The new tables use household compound foreign keys for event, item, lot and
recipe revision, and forced PostgreSQL RLS. Historical placement IDs are
snapshots rather than live foreign keys, so later inventory changes cannot
rewrite the past. Output lot primary key prevents multiple producer events
for one lot. Producer lookup walks one hop; earlier events can be found
from input lot IDs, never a recursive unbounded response. Non-produced lots
return no producer; foreign/missing lots fail closed. No historical edits
or delete route. Receipt retry uses existing 24-hour semantics; stale source
versions also block late duplicate completion. Activity operation names
production_input/production_output are stored but not projected by the
existing reviewed local item activity summary until the API/UI slice.

Next: public local contract and generated types, paginated list and exact
historical reads, shared selectors and explicit production review, safe
replay/review, source/output lineage navigation and real local HTTP/UI tests.
No measured units, costs, waste, reversal or deployment approval inferred.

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

## 2026-12-09 — Recipe management and production history UI

Existing stock workspaces link to scoped production recipes and completed
history, and lot rows link to immediate producer. No seventh navigation
tab or duplicated workspace balances. Exact current recipe, immutable
revision, create/edit entry, event and lot producer URLs; no mutation on
navigation. Shared record picker, paged literal catalogue search, exact
barcode lookup via existing code modal, explicit New item via existing
definition editor, compact count stepper and forest save. Recipe edits
preserve receipt/body on uncertain retry within conservative 23-hour
window; conflict/review requires explicit return to records. Historic
event facts and ingredient-lot/recipe-revision links are read-only.
Current names resolved by scoped bounded parallel item reads, ID suffix
fallback if unavailable; no inference. Original showcase board inspected;
existing cream/forest/sage/mobile shell retained. No API/schema/HA
change. Actual multi-source production submission form is next separate
increment; no invented completion affordance. Component/route tests
authored; CI and real browser/device acceptance pending.

## 2026-12-09 — Explicit production completion UI

Ad hoc production from history or exact recipe revision from recipe
detail opens a household-scoped workflow URL, never an automatic write.
Source picker uses paged positive stock and excludes assets and other
selected placements; exact barcode or authorized box QR scopes actual
stock, not a catalogue guess. Room/box destinations use scoped paged
selection and typed QR; existing destinations only (create separately
before entering this workflow). Output catalogue creation uses the
existing explicit editor. Record actual whole quantities, one destination
and explicit intended use per output, required production date and optional
expiry/batch code. Review before/after quantities and actual output facts
before invoking the existing completion API. Keep the exact payload and
receipt in memory for uncertain retry within 23 hours; conflict/rejection
requires reviewing history and current stock. No automatic new receipt,
recipe scaling, source creation, contract/schema, deployment or GroundCore
change. Route and component regressions authored; CI and physical-device
acceptance pending.

## Next contract review — measured inventory

See [MEASURED-INVENTORY.md](MEASURED-INVENTORY.md) for the proposed shared
quantity basis, exact arithmetic, historical compatibility and activation
gates. Counted production remains unchanged until reviewed measured stock
foundation and mixed-unit production are ready. No cost, waste, reversal
or MealPlanner contract is implied.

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


## 2026-12-10 — Shared production material costing proposal

#162 owner squash-merged at 9537fa8 (documentation-only). See
[PRODUCTION-COSTING.md](PRODUCTION-COSTING.md) for Checkpoint A:
explicit acquisition/lot basis and remaining placement cost, exact
four-place money ticks (no implicit currency), unknown/partial versus
explicit zero, independent currency components, source debit/split
floor with residual retained, confirmed output weights and deterministic
largest-remainder allocation, immutable historical snapshots and
atomic receipt-backed integration. Existing individual asset purchase
facts and old history are not retroactively inferred or rewritten.
Test-only arithmetic oracle authored; CI pending. Proposed semantics
require owner review before schema/contract work. No runtime, migration,
activation, HA or GroundCore change. Costs are materials only;
corrections, waste/reversal, labour, overhead, FX, sale and MealPlanner
remain separate. All stock mutation paths and obsolete writer protection
must be reviewed before admitting cost-bearing stock.


## 2026-12-11 — Actual production material cost (0036)

#170 owner squash-merged at e9a1862; all seven final workflows passed
on c5b872a; both-engine packing compensation regression passed.
Add scoped production_cost_events and production_cost_outputs,
forced PostgreSQL RLS, production operation kind and immutable
per-source debit snapshots under the production event's ID. Private
unmounted CostProductionService requires live add/update permission,
explicit reviewed positive weights matching ordered outputs, canonical
quantities and receipt. Reuse existing production completion validation,
recipe revision and quantity/lot lineage via candidate-only adapter;
lock all sources and validate cost before decrement, use exact
per-currency debit and allocation, preserve incompleteness, create
output lot/placement explicit cost states and append historical
cost evidence atomically. Record output order and weights independent
of lot sort. Output used again contributes only its remaining cost.
Costed producer lot with missing cost state or inconsistent origin
fails closed; historical noncosted producers remain unknown. Existing
contract path and receipts unchanged. Both-engine regression authored
for mixed quantity/currency, unknown, rollback, replay, conflict,
permission, stale version, downstream production, conservation and RLS;
CI pending. No public cost reader, contract or runtime mount. Recipe
planning and packing continuation still need compatible candidate
services; review every remaining mutation and access boundary before
versioned API/UI and recovery acceptance. No HA migration, activation,
deployment or GroundCore change.
