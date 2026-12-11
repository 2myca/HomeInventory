# Shared production costing — behavior proposal

2026-12-10. Checkpoint A for review. This document and its arithmetic
oracle are proposals, not a new schema, API, accounting ledger or release.
Measured activation and existing HA migration remain independently gated.

## Product behavior

Pantry, Crafts, Garden, Make & Sell and other ordinary inventory
workspaces use the same catalogue, stock placements, stock lots, and
actual production events. Record an optional purchase/acquisition total
for a specific quantity of stock; calculate the value actually used
during production and carry it to output lots. A recipe plan never
consumes stock, allocates actual cost or creates a financial transaction.
A recipe estimate, current replacement price, selling price, profit
and historical actual cost are different facts. None is silently
substituted for another.

An individually tracked asset already has explicit purchase amount and
currency (asset_purchases, 0020). Preserve that record and warranty
behavior; do not copy it into every ordinary unit or consume assets via
production. Existing catalogue/placement/lot records and historical
events have no ordinary cost basis today. Do not infer one from
catalogue names, old purchase metadata, asset values, retail prices,
workspace, currency preferences or historical quantities.

## Acquisition and cost identity

- Ordinary acquired stock has a distinct acquisition identity scoped
  to the existing household/item and a specific positive canonical
  quantity, optional purchase date/store/reference, and an explicit
  total amount and currency or both absent. One lot may contain stock
  from a single acquisition or production output; reuse existing
  stock lot identity and create a lot for costed acquisitions when no
  batch code exists. Do not merge separately acquired stock based on
  a common batch label or catalogue ID. Different costs for the same
  item remain distinguishable when selecting stock.
- First exposure should be an explicit acquisition operation with
  versioned/receipt-backed stock creation; cost entry is optional.
  UI may calculate an entry total from a stated price and quantity
  for review, but persist the confirmed acquisition total, not an
  imprecise per-unit rate. The user can enter the actual net total
  including taxes/discount/shipping already accounted for, if desired.
  No automatic tax handling or invoice apportionment.
- Historical existing stock is unknown by default; attaching an
  acquisition basis to currently uncosted stock is a separately
  reviewed opening-balance operation for its *remaining* quantity,
  not a fabricated historical purchase or modification of old events.
  A new acquisition must never increment an existing valued placement
  without explicit identity and conservation. New ordinary stock
  through current uncosted actions remains unknown.
- Model cost state for the exact placement remainder, with provenance
  to its acquisition/producer lot. Placements remain the only stock
  quantity owners. Do not store a second inventory quantity on a lot
  or count the immutable acquisition/event total as live value.
  Proposed future persistence: immutable acquisition and event facts,
  per-placement remaining cost components, append-only snapshots of
  allocation/debit effects. Precise schema and permission boundary
  follow review. Retain zero placements for lineage, with no remaining
  cost after full depletion.

## Exact money and completeness

Use explicit three-letter currency as with the existing asset purchase
contract; validate syntax and do not infer an exchange rate or default
currency. Entry total: nonnegative canonical decimal text, at most 12
whole and four fractional digits, matching Numeric(16,4) purchase
precision; no float, exponent, negative amount or rounding on input.
Use integer ticks of 0.0001 currency units for allocation, not binary
floating point or a rounded unit price. Proposed computed component
and event per-currency upper bound: 24 whole and four decimal digits
(Numeric(28,4)); reject overflow before mutation. Wider roll-up totals
require an explicitly reviewed bound, never silently overflow.
Amounts and currency codes remain strings on the eventual wire;
numeric representation must not depend on UI currency display digits.
A unit price is a derived display estimate, not authoritative.

A proposed cost vector has known nonnegative amounts keyed by
currency (one component per currency) and an incomplete/unknown flag.
No cost information = empty vector + incomplete; an explicitly free
acquisition = zero with its recorded currency + complete. A partially
known production output retains known components and incomplete status;
unknown does not mean zero, and a known subtotal is not a complete
cost. Preserve zero components when a known small positive amount
allocates to zero ticks; show allocated zero, not an assertion of a
free acquisition. Fully depleted remainder has zero value and no
remaining unknown portion, while historical evidence retains what
was used. Multiple currencies remain separate (e.g. CAD 2.5000 and
USD 1.0000); never add them as a single monetary total or perform
automatic FX. No implicit cost for labour, overhead, equipment
depreciation, electricity or packaging not recorded as material.
Show "materials cost", not total economic cost or profit.

## Allocation and conservation

All operations operate on the current locked placement and its
remaining cost, not on the original lot total divided by changing
stock. Quantity basis is the authoritative catalogue unit; validate
using the existing exact Quantity rules. Convert canonical counts to
integer count ticks, other bases to integer millionths. Same item/unit
only for splitting. No density/package conversions in this proposal.

For each known currency component C (integer money ticks), a partial
transfer/debit taking q quantity ticks out of Q available (0 < q <= Q)
takes floor(C*q/Q), and leaves C - taken. On full debit use all
remaining ticks. The floor residual stays with remaining stock until
later allocation; sequential splits are intentionally order-dependent
at the last 0.0001 tick but never create/destroy value. This is a
proposed accounting policy, not a change to quantity rounding.
Retain incomplete on both positive children of incomplete stock;
a depleted remainder is complete zero/empty. Example: CAD 10.0000
over 3 counted units -> 3.3333, then 3.3333, then 3.3334. One kg of
flour bought for CAD 5.0000, 250 g used -> CAD 1.2500, remainder
CAD 3.7500. Moving stock transfers cost, not an expense.

For each actual production event:

1. Lock and validate all exact input placement versions, quantities
   and current cost state; calculate source cost taken and remaining.
   A cost edit affecting a reviewed source must invalidate its version.
   Review the actual material quantities and allocated cost before
   committing. Missing costs remain incomplete, not a reason to force
   fictitious price entry or block ordinary production.
2. Sum consumed known components per currency; preserve incomplete
   if any actual input is incomplete. Use one output's entire material
   cost if there is one output. With multiple outputs, require explicit
   positive integer relative cost weights, one per ordered output
   (proposed 1..1,000,000; max 50 outputs as today). Offer a quantity-
   proportional suggestion for same item/unit only where representable,
   requiring confirmation; never compare grams of one item with counts
   of another or automatically distribute by selling price.
3. Allocate each currency independently by floor(total * weight / sum).
   Distribute remaining indivisible ticks by descending integer
   remainder (largest-remainder method), breaking ties by reviewed
   output order. All outputs inherit incomplete if any input unknown.
   Even when all known components allocate to zero, incomplete remains.
   Output cost sum equals input known cost exactly in each currency.
4. In the existing transaction decrement sources, advance versions,
   create ordinary output lots/placements and immutable cost snapshots,
   add minimized activity, persist the receipt with the canonical
   cost-related request and response. Save source identity/version,
   before/taken/remaining amounts, unknown flag, output weight,
   allocated total, currency and policy version; no later joins to
   mutable acquisition prices for historical actual cost.
   An exact authorized retry must return the original snapshot without
   repeating cost allocation or stock changes. Conflict/stale source/
   wrong basis/overflow/failed output rolls back quantities and value
   together. Use the existing 24-hour receipt window and uncertainty
   handling; historical receipts remain unchanged.
5. Produced stock may later be used as an input; only its remaining
   material cost is consumed, no double charging of original upstream
   purchases. Later sale/household purpose or physical destination
   change does not edit its production history.

Example: CAD 1.2500 flour + CAD 0.7500 milk -> 4 rolls, material cost
CAD 2.0000 (CAD 0.5000 each if all same output lot). If the milk cost
is unknown, show CAD 1.2500 known plus incomplete; do not label the
four rolls as having a complete CAD 1.2500 cost. For two different
output lots with confirmed weights 2:1 and CAD 10.0000 total,
allocate CAD 6.6667 and CAD 3.3333. A simultaneous USD cost is
allocated separately. No actual market or tax prices assumed.

## Integration boundaries and safe incremental delivery

The current stock services support transfer, consumption, packing undo,
purpose allocation, lot creation/edit/linking, individual asset
identification, and production debit. Review each path before
admitting cost-bearing stock. All changes to quantity or lot identity
must preserve/reconcile value; incompatible merges and relinking that
would orphan cost provenance must fail closed. Partial purpose
allocation is a split just like movement. Full movement retains cost.
Consumption records an immutable material cost debit. Packing undo
can reverse an exact unchanged allocation only when snapshot/version
and cost provenance match; never recalculate an old allocation from
a newer price or auto-return an unknown value. Uncosted legacy
stock must retain existing behavior. Asset purchase facts remain
distinct; converting costed ordinary stock to an asset needs a
separate explicit rule, not an implicit discard or duplication.

No new cost-bearing mutation exposed until **every** affected write
path is cost-aware or explicitly blocked for cost-bearing records.
An older binary or client unaware of the cost invariant must not be
able to edit valued stock; design persistence constraints, admission
and fencing/version strategy as a separate compatibility review.
Do not silently introduce new receipt shape or required fields into
v1 or candidate v2 draft.2; agree on a versioned contract and rollout.
Use household FKs, live permissions and PostgreSQL forced RLS in
future persistence; MariaDB scoped queries. Cost read visibility
needs explicit review (ordinary inventory only, no gifts/private
records, no new GroundCore policy assumption or public price data).
UI use existing record selectors, exact amount controls and explicit
review; currency choice can remember a preference but the saved
currency is always explicit. Optional cost entry never blocks packing
ordinary uncosted inventory. No independent costing silo.

Corrections to recorded cost, waste/spoilage and production reversal
will need immutable adjustments and rules for downstream lineage.
Do not allow in-place overwrites of consumed or historical cost.
Refunds, discounts after purchase, disposal, profit/sale accounting,
Square integration, invoice splitting, current valuation, exchange
conversion, labour/overhead and MealPlanner are outside this first
slice. Keep them separately reviewable. Do not activate measured
inventory, migrate HA or change GroundCore.

## Acceptance before implementation

The test-only standard-library oracle
`tests/test_production_costing_proposal.py` illustrates proposed exact
integer allocation, known/unknown semantics and bounded input.
It is not an application API or proof of database behavior.

- Acquisition: explicit zero versus unknown; exact decimals, currency
  validation, overprecision, invalid amount/currency pair, bound;
  separate acquisition identities and no asset purchase duplication.
- Quantity proportional split, move, purpose allocation, debit and
  last remainder; conserved known components and incomplete markers.
  Repeated 0.0001 allocation, fractional g/mL/mm, full depletion,
  incompatible units, invalid weights and overflow.
- Multi-output weighting and deterministic tie-break; known and
  unknown inputs, mixed currencies, produced output as later input;
  no cost or stock change from recipe planning.
- Future real MariaDB/PostgreSQL: schema/constraint/tenant/permission
  tests, replay conflict, concurrency/stale price review, rollback on
  post-flush failure, old receipts, compatible v1 behavior, protected
  cost-bearing rows on obsolete writers, preservation across restore.
- Future API/UI: versioned generated types, per-source review,
  known/unknown labels, currency-separated totals and no mutation
  until confirmation; actual browser/device acceptance.

## Decisions for review

Proposed defaults: 4-place money ticks aligned with asset purchases,
floor on source splits with residual retained, largest-remainder
weighted allocation on multiple outputs, multi-currency separate
components, incomplete propagated without blocking production.
Confirm these semantics before persistence and HTTP design. A
preference for weighted average, FIFO, different precision or another
allocation method is a product decision; none should be silently
introduced. The initial method is specific source/lot identification,
consistent with existing actual production source selection.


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


## 2026-12-10 — Exact internal material cost allocation

#164 owner squash-merged at 42321c1; all six final workflows passed
on 6c846af, with the dormant cost persistence/admission test passing
on both real database engines. Add material_cost.py as an immutable
internal value and pure calculation boundary. Use four-place integer
money ticks with exact Decimal storage conversion and the existing
Quantity value; reject invalid basis, insufficient quantity, overflow,
duplicate currencies and invalid empty/depleted state. Currency order
canonical; explicit zero component preserved. Floor source splits,
full residual on depletion, per-currency combination and deterministic
largest-remainder output allocation follow the accepted oracle.
No inferred cost, FX, lot lookup, permission or DB mutation.
The independent test-only oracle is unchanged; new tests compare
implementation parity, Decimal context independence, maximum amounts,
mixed currencies/incomplete, downstream output use and exhaustive
small allocations. CI pending. No admission change or service wiring.
Next locked persistence adapter and narrow internal transaction
design, then acquisition and complete mutation coverage. Keep existing
cost marker denial and public contracts unchanged; no activation,
production migration, HA or GroundCore change.


## 2026-12-10 — Locked internal material cost persistence

#165 owner squash-merged at 9358d86; all seven final workflows passed
on d26e2b6. Add private unmounted _cost_candidate_session requiring
explicit cost marker 1, known quantity mode, verified caller scope,
existing singleton lock and PostgreSQL transaction-local RLS. No
generic opt-in, marker writer or public route; inventory_session still
denies both existing contracts. Only disposable integration tests use
the new candidate boundary. cost_stock.py locks/refreshes the scoped
placement before cost children, distinguishes implicit legacy unknown
and depleted from explicit state, rejects individual assets, conflicting
acquisition/producer origin and acquired lot missing state. Known cost
requires acquisition or producer lot. Debit uses exact quantity and cost
arithmetic, advances placement version, updates existing cost state and
components atomically, preserves implicit unknown without inventing
cost, returns immutable policy/before/taken/remaining evidence. Durable
receipt/history and cost-bearing producer completeness are not yet
implemented; the primitive must not be called by a production service
until it persists evidence in the same transaction. No activation,
backfill, schema, API, deployment or GroundCore change. Both-engine
fixture tests authored for scope, marker, rollback, stale versions,
insufficient quantity, residual and depletion; CI pending. Next
receipt-backed acquisition, then full stock/production mutation coverage
and durable history. Old-binary fencing remains mandatory.


## 2026-12-10 — Receipt-backed internal acquisition

#166 owner squash-merged at 12b9082, all seven workflows passed.
Both-engine logs confirm locked cost debit and rollback. Add unmounted
StockAcquisitionService with live ordinary add permission before any
transaction or replay, mandatory scoped receipt, exact canonical
quantity and normalized four-place acquisition total, explicit nullable
currency/date/store/reference and lot facts, exactly one destination
and explicit purpose. Each actual acquisition creates a fresh ordinary
lot and placement, immutable acquisition facts, explicit remaining
cost state (unknown or complete, including zero), per-currency components
and minimized activity together. Replays return original creation
snapshot within existing 24-hour receipt window; changed input conflicts.
No generic activity monetary amounts or references. No inferred past
cost, existing lot attachment, asset or packing undo integration.
Both-engine fixtures cover distinct acquisitions, replay, permission
revocation, foreign destination, wrong basis, counted and measured
stock, rollback after flush and retry, exact readback and existing
contract denial; unit tests cover normalization and authorization.
CI pending. No schema or public contract change, marker writer,
runtime mount, deployment, production migration or GroundCore changes.

### Next history design (proposal)

The existing receipt expires; it is not permanent financial history.
Use append-only scoped cost-operation identity with actor, timestamp,
policy version and explicit operation kind, linked to immutable
placement/version and acquisition/producer facts. Record exact
canonical before/taken/remaining quantity and per-currency cost
components/completeness and destination/output snapshots, including
allocation weights and ordered output identity for production. Use
relational scoped foreign keys and bounded exact amounts where
appropriate; canonical JSON snapshots must contain only decimal
strings and explicit currencies, never floating point or mutable
joins. Durable operation IDs survive receipt expiry. Store history
in the same transaction as stock/version/cost mutation and receipt;
receipt response references original operation ID. No cost values in
generic activity. Review separate cost read authorization before
mounting. Undo/reversal is a new linked immutable operation, not
history deletion or recalculation at a changed price. Test real
engines for rollback after flush, replay, stale versions, conservation,
foreign scope, missing state, concurrency and recovery. First
implement debit/consumption evidence; then move, purpose, packing
undo, production. Old-binary fencing and complete mutation coverage
remain mandatory before release.


## 2026-12-10 — Durable material consumption history (0033)

#167 owner squash-merged at 82f5be2; all seven final workflows passed
on ca270bb, both-engine logs confirm receipt-backed acquisition.
Add empty material_cost_operations and material_cost_debits, scoped
to cost-marked household and existing placement/item/lot, unique
source placement version, explicit policy/actor/time and exact
before/taken/remaining canonical quantity and cost JSON snapshots.
Only consume kind admitted; future kinds require reviewed migration.
Operation ID is independent of the expiring receipt. The unmounted
CostConsumptionService authorizes live update permission before
receipt lookup, locks/debits quantity and value, validates evidence
against policy, inserts header/debit, records minimized activity and
commits receipt atomically. Unknown and allocated zero remain distinct,
depleted balance empty; original acquisition untouched. Cost history
survives receipt expiry and subsequent consumption. No public reader,
marker setter or generic cost-aware admission; append-only at service
boundary, not protection against privileged raw SQL. Both-engine
fixtures cover rollback after history flush, stale version, replay,
revocation, residual, unknown, expiry, RLS and current-contract denial;
CI pending. No historical backfill or new cost-bearing production
deployment. Next movement/purpose allocation and destination evidence,
then undo/production, permissions/API/UI and old-writer exclusion.
No HA migration, deployment, activation or GroundCore change.


## 2026-12-10 — Cost-aware transfer and purpose allocation (0034)

#168 owner squash-merged at f7d9e51, all seven final workflows passed
on 6016fb2; both-engine durable consumption regression passed.
Add material_cost_destinations scoped to source debit and destination
placement, forced PostgreSQL RLS, and operation kinds transfer/allocate.
An unmounted authorized CostMovementService requires exact quantity,
source version and receipt. Full moves preserve the original live
placement/quantity/cost, partial moves split into a fresh placement
with same lot and exact floor/residual allocation. Purpose allocation
changes purpose, not physical destination; transfer changes destination,
not purpose. Cost state follows stock, including explicit unknown or
zero; implicit unknown remains implicit. No expense, sale, new
acquisition or merge. Debit snapshot remaining means remaining at old
origin for movement (zero on full movement); destination snapshot
records actual live moved identity and version at commit. Historical
source and target metadata stored with exact quantity and cost; kind
distinguishes movement from consumption. Generic activity contains
no monetary value. Both-engine fixture covers partial/full movements,
allocation, replay, conflict, permission revocation, stale version,
foreign destination, rollback, exact conservation and RLS; CI pending.
No public mount, marker writer, production data, HA or GroundCore
change. No packing continuation integration yet; implement linked
compensation for unchanged recorded packing actions next. Complete
mutation coverage, separate cost read permission and old-writer
fencing remain release gates.


## 2026-12-10 — Cost-aware packing and exact compensation (0035)

#169 owner squash-merged at 14b5402, all seven final workflows passed
on 526533a; both-engine movement regression passed. Add private
packing_cost_additions and packing_cost_undos with household/actor
scope, forced PostgreSQL RLS, linked original movement and one
compensating cost operation. Unmounted candidate uses existing active
personal packing target and receipt-backed acquisition/transfer
callbacks; generic packing history stays nonmonetary. Capture exact
source-before and destination/remainder snapshots (including notes,
position, versions, lot and cost). Undo requires same active session
and account, unchanged stock and cost, validates original quantity
and cost conservation, restores original source position and exact
value, retains cancelled split/acquisition as zero-balance stock
instead of deleting immutable lineage. Original acquisition fact is
not rewritten; cancellation is packing_undo, not consumption/sale.
Receipt, compensation history, version advances, undone timestamp
and activity commit atomically. No generic merging or arbitrary undo.
Tests use synthetic preexisting active targets; no cost-aware
continuation/read endpoint, production mount or public contract.
Both-engine regressions authored; CI pending. Future actual
production cost output snapshots, complete mutation coverage, separate
read permissions, old-writer fencing and recovery before release.
No HA deployment, production migration/activation or GroundCore change.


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


## 2026-12-11 — Cost-compatible recipe and packing navigation

#171 owner squash-merged at ca176f0; all seven final workflows passed
on ca23cac; actual MariaDB and PostgreSQL logs confirm production
cost and downstream conservation. See COST-COMPATIBILITY.md for the
initial operation-by-operation review and explicit blocked paths.
Add narrow unmounted CostRecipeService and CostPackingContinuationService
with fixed private candidate transaction, canonical quantities,
existing recipe validation/revision and receipt behavior, and
unchanged HA-local enabled-owner lock, session tokens and minimized
personal history. No generic admission option, monetary projection,
stock or cost mutation. Tests authored for old planning receipt
replay, revisions, scope, revoked permission, unchanged cost/stock,
recipe-linked production, actual local owner continuation and
nonmonetary history. CI pending; no runtime mount, schema, public
contract, marker setter, production activation or GroundCore change.
Next narrow metadata creates/edits and read compatibility; all
unreviewed operations remain blocked. Separate cost-read authorization,
versioned API/UI, integrated recovery and writer fencing required.


## 2026-12-11 — Cost-compatible storage and catalogue metadata

#172 owner squash-merged at d7a0434; all seven final workflows passed
on 24c84a4. Actual logs confirm both-engine recipe and real HA-local
packing continuation regressions. Add narrow internal cost metadata
create/update services reusing existing validation, receipts, live
permissions, canonical basis, version checks, number allocation and
activity. Explicit reviewed methods only; no inherited legacy stock,
asset, warranty or media writers. Whole-box relocation changes only
the box location, retaining stock identity and value, while
confirmation is an explicit sighting, not contents verification.
Packing position continues to refer to the box identity. Require
candidate creation/relocation/confirmation receipts; old compatible
metadata receipts replay unchanged. Both-engine regression authored
for prior receipt replay, foreign references, allocation rollback,
measured admission, unchanged stock/value, metadata versions,
relocation/confirmation replay and denied unsafe paths. CI pending.
No public mount, schema/API/marker change or production deployment.
Next nonmonetary inventory and production reads, then remaining
operation review and separate cost-read authorization. No HA
migration, activation or GroundCore change.


## 2026-12-11 — Cost-compatible nonmonetary inventory and production reads

#173 owner squash-merged at 708f99c; all seven final workflows passed
on 1777fd7. Actual MariaDB and PostgreSQL logs confirm metadata
regression (59 tests per engine). Add explicit unmounted
CostInventoryReadService and CostProductionReadService reusing existing
canonical projections, scoped queries and live access checks via the
private candidate boundary. Search, barcode, QR labels, catalogue,
storage, stock details and minimized item/box activity are supported;
production list/get/producer uses existing immutable quantity lineage
without monetary snapshots. Available stock excludes zero quantities;
recorded-placement search/details retain exact zero for historical
navigation, not available stock or contents verification. No general
raw activity, asset/purchase/warranty/media or cost reader on this
surface; no production completion or generic admission switch. Both-
engine regression authored for actual acquired/produced stock,
measured quantities, scope, depletion, replay-independent lineage,
minimized history, privacy, revoked access and unchanged monetary
state; CI pending. Next lot and asset/warranty compatibility, then
media/preferences, separate cost authorization and versioned API/UI.
No schema/public contract change, marker setter, deployment, production
migration or GroundCore change.


## 2026-12-11 — Cost-compatible lot and individual asset metadata

#174 owner squash-merged at e1cf0ea; all seven final workflows passed
on 6cb8949; both-engine nonmonetary read regression passed.
Add narrow unmounted lot metadata and individual asset/warranty
services. New batch identity only for positive implicit unknown
non-lot ordinary stock. Existing lot metadata edits require placement
and lot versions, preserve identity, monetary state and immutable
acquisition/production snapshots. Asset identification and purchase
writes reuse existing guarded operations with parent-first locking;
reject all lot stock and any explicit material cost state, even
zero/unknown. Non-lot legacy uncosted stock may be explicitly
identified; existing asset purchase and warranty facts remain separate.
Separate trusted purchase-access callback required for purchase-bearing
read and mutation responses, in addition to ordinary access/permissions;
no new platform permission identifier or runtime adapter. Existing
warranty definitions and frozen purchase terms retained. Both-engine
regression authored for rollback, stale lot version, unchanged cost,
zero/unknown rejection, asset split, separate financial access and
frozen warranty terms; CI pending. Asset movement/new asset acquisition
and packing parity still deferred, not a completed asset workflow.
Next media/preferences, then remaining parity and authorization
review. No public contract, schema, activation, HA or GroundCore change.
