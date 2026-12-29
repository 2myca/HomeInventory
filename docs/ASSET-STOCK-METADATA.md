# Stock, asset and lot metadata — proposal for owner review

2026-12-08. HA-local first. This is a design proposal, not an accepted
wire contract, production schema, release or migration authorization.

## Problem and source evidence

Legacy db.py migration 10 converts item_metadata.item_id to a typed
placement_type/placement_id pair (item, box_item, room_item). Each
attachment has at most one metadata row in the intended schema. Legacy
metadata.py permits metadata on all three attachment types and calculates
manufacturer/effective warranty expiry using credit_cards extension
rules. purchase_price is DECIMAL(10,2) in MariaDB; the old API's float
conversion is not a justification to lose precision in the new model.
Legacy placement quantity may exceed one, or be zero. An item's serial
or price on a legacy attachment is not evidence about each individual
unit; the source does not declare price basis or currency.

Current catalogue definitions and integer placements are distinct.
A full transfer retains the placement ID; a partial transfer creates a
new placement and copies placement notes. Packing receipts contain exact
before/after placement snapshots; undo may remove a placement. Copying
asset attributes to a split row or cascading deletion from a placement
could duplicate a serial, invent purchase value, or lose warranty facts.

## Proposed domain boundaries

| Entity | Owns | Does not own |
| --- | --- | --- |
| Catalogue definition | Name, UPC, shared descriptive text, category; model only when established as a product property | Particular purchase, serial, expiry or warranty |
| Individual asset | Stable identity for one physical unit, optional serial/model override and instance notes; purchase/warranty reference | Location name or duplicate stock quantity |
| Lot | Stable identity of homogeneous stock with optional batch/expiry and acquisition provenance | Individual serials or independent location balance |
| Placement | Actual recorded quantity and location/container, placement notes; optional association to an asset or lot | Purchase identity or duplicate monetary totals |
| Acquisition record | Exact decimal amount, explicitly selected currency and amount basis, purchase date/store, source reference; optional warranty terms | A mutable stock balance |
| Warranty policy | Named extension rule and revision or immutable terms snapshot; no card number or payment credentials | Asset identity or proof of eligibility |

One source of truth for recorded stock: placements. No automatic double
count from asset or lot records. No requirement to create asset records
for normal counted packing. A tracked asset has at most one active
quantity-one placement; do not invent a serial uniqueness rule across
brands/households. A lot can have multiple placements, and quantity
splits retain the same lot identity. Different lots must not be silently
merged. No asset/lots created from legacy rows without reviewed mapping.
Acquisition references must preserve amount basis (total vs unit vs
unknown) and currency (unknown allowed for legacy); never divide an
ambiguous legacy total across stock or assign CAD from locale alone.
Use decimal string wire values and exact database decimal storage once
scale/range are reviewed. Purchase date and expiry are calendar dates,
not timestamps. Keep warranty terms and policy association independently
from computed expiry; legacy extension type/unit/cap and original
values preserved. Review policy revision/snapshot behavior and
calendar edge cases before implementing warranty calculations.

## Movement and undo invariants (future acceptance)

- Full transfer retains asset/lot identity and acquisition provenance.
- Partial transfer of an individual asset is invalid; homogeneous lot
  split preserves lot reference without cloning acquisition or warranty.
  Mixed/unknown provenance requires selection or explicit review.
- Existing anonymous counted stock remains supported. Adding metadata to
  an existing placement must never increment quantity or silently split
  it. An asset may be associated only with a quantity-one placement in
  the first slice, under the same transaction and expected version.
- Compensations compare relevant association/state as well as placement
  snapshot and version. Association changes advance placement version
  under the same transaction; old receipts cannot erase an associated
  asset or its metadata. A stale snapshot must reject rather than guess.
  No destructive cascade of purchase/warranty history. Version and
  receipt compatibility require both-engine and concurrency tests.
- Access always derives from live household/area authorization; references
  include household and catalogue identity. Private gift/personal records
  remain out of ordinary views. Never return metadata via activity logs,
  generic recents or unrestricted projections.

## First implementation after this proposal is reviewed

Start with an optional, explicitly assigned individual asset on an
existing quantity-one ordinary placement (stable UUIDv7, optional serial
and model; no required serial). No stock acquisition, inferred legacy
mapping, purchase/warranty arithmetic, lot, consumption or sale actions.
Design exact ownership/association constraints, local OpenAPI and
versioned write contract before coding. Use composite household/item
references, PostgreSQL forced RLS and MariaDB explicit scope. Existing
placement/receipt shapes stay compatible; keep any new association
projection local-only. Test full transfer, stale packing undo, concurrent
association, same-ID foreign household, rollback, permission and
legacy upgrade. Then expose explicit selected-asset details on the
item page using generated types; never display one asset's fields as
aggregate item facts. Next acquisition/price/warranty model, then lot
identity and date/batch controls. Review unlink/archive semantics,
retention, historical receipt compatibility and import mapping before
each contract is locked. Do not enable hosted runtime.

## Implemented in this PR: offline migration evidence

The verified SQLite rehearsal remains the offline target, not the
live shared persistence schema. The acceptance report now counts legacy
metadata attachments by catalogue, quantity-one placement, multi-unit
placement and zero-quantity placement, and counts field presence.
Every metadata row requires mapping review, even a quantity-one row.
It emits no raw identifiers, amounts, dates, serials, model names,
policy names, or notes. A tagged decimal/date remains unchanged in
the retained private payload; distinct policy reference is preserved.
Independent readback derives attachment/policy from the source rather
than trusting staging. An older catalogue item_id is a fallback
only for catalogue attachment; missing placement IDs or conflicting
catalogue references fail rather than guess. No live migration or
backfill. No source archive from the real household was accessed.

## Owner clarification — one inventory, reversible purpose allocation

2026-12-08. Typing, categories and labels are meaningful classification
and capability inputs, not identity boundaries. Changing state, category,
label, type, intended use or workspace must not clone an asset, lot,
acquisition record or media. Stock for sale and household inventory are
purpose views of the same recorded stock, not separate copies. One
catalogue entry can appear in multiple applicable views; totals must not
count it twice. Privacy/authorization is independent of category.

Acceptance example from the owner: produce ten jars of jam for sale.
Allocate one unopened jar for household use and move it to the pantry.
Nine remain available for sale, one for household use, ten total. The
original batch, recipe/ingredient lineage, production and expiry dates,
and acquisition/production cost basis remain unchanged. No new product,
batch, receipt, asset or transformation event just because intended use
changed. Reallocation alone need not physically move stock; a combined
operation should be atomic when it does both. Reallocation back to sale
must be possible for eligible unconsumed stock. Consumption/sale/disposal
is a separate confirmed quantity-reducing operation, not reallocation.

Proposed future representation: purpose applies to a quantity segment
of the existing stock balance, not exclusively to the catalogue or lot.
A partial reallocation splits quantity into two non-overlapping placement
segments sharing the same lot/provenance; a full reallocation changes
purpose in place. Preserve physical location independently; same-location
reallocation must be possible. No automatic per-jar asset creation.
Enforce conservation, nonnegative quantities, no duplicate allocations,
current version/permissions, atomicity, receipts and replay safety.
Category/type changes never assign or erase a purpose implicitly. A
workspace is a view; security restrictions remain independent. A return
to sale is not an assertion of food safety or regulatory eligibility;
review applicable capability/eligibility rules in that feature slice.
Exact purpose vocabulary, persistence and write contract remain to be
reviewed; this PR does not implement stock reallocation or sales.

## 2026-12-08 — Individual asset association (local draft.22)

0019 adds a stable household-scoped individual_assets identity with
catalogue FK, optional serial/model text and a nullable placement asset_id.
Composite household/item/asset FK, one placement per asset and quantity
one check prevent duplicate or cross-item association. PostgreSQL forced
RLS; MariaDB explicit scope. No backfill; existing anonymous counted
stock unchanged. Placement remains the sole counted balance. No serial
uniqueness assumption. Local GET/PATCH placements/{placementId}/asset
uses current placement version, existing live update permission and
Origin/CSRF boundary; both nullable fields required, trimmed nonblank
text <=200 characters, clear by null. Explicit tracking with both fields
null is valid; clearing does not erase identity. Save locks placement,
creates or updates asset and advances placement version atomically with
metadata activity (no serial/model values in event). Ordinary list,
search, existing placement/receipt shapes and hosted contract unchanged.
Full transfer retains placement and associated identity; split prohibited
for individual asset. Old undo snapshot is stale after association or
edit; destructive undo also explicitly guards against associated assets.
Full unchanged transfer undo can retain identity. No unlink/archive,
quantity adjustment, legacy promotion, price/warranty or allocation API.
Item page opens a focused editor only for quantity-one stock, loads
current version on demand, explicitly tracks or edits and refreshes on
save; stale or uncertain writes block until review. Synthetic both-engine,
HTTP and Vue tests added; actual CI pending. No production migration.

## 2026-12-08 — Individual purchase and manufacturer warranty facts

Local draft.23 and additive shared Alembic 0020 add a stable ordinary
household asset_purchases identity, one record per already tracked asset
in this first slice; no purchase facts on catalogue or placement rows.
Exact nonnegative DECIMAL(16,4) amount (12 integer, 4 fraction digits),
decimal string wire input and four-digit fractional output. Total for
this individual asset only; no receipt allocation or currency conversion.
An amount requires an explicit three-letter uppercase currency code,
not inferred from locale; syntax only, not a currency registry check.
Unknown amount and currency both null, zero distinct from unknown.
Optional ISO calendar purchase date (1000–9999), store <=200 chars,
manufacturer duration integer 1–10000 paired with days/months/years.
Limits are provisional implementation choices. Nullable fields may
be cleared without deleting the stable purchase record. No automatic
expiry, warranty eligibility, payment details, policy calculation,
receipts, depreciation, tax calculation, or batch acquisition.
Separate local-only GET/PATCH placements/{placementId}/purchase,
closed full field replacement, shared placement version and live
permission/Origin/CSRF; no idempotency key or auto-retry. Locks placement,
updates purchase and increments version atomically with minimized
activity, never changes quantity or location. Exact read joins purchase
and placement version. Unique group/asset FK and forced PostgreSQL RLS,
MariaDB explicit scope. Old API projections and receipts unchanged.
Item stock row opens explicit editor; no asset inferred from purchase.
Synthetic both-engine, HTTP, Vue tests authored; CI pending. No production
migration or legacy backfill.

### Owner review questions before warranty-policy/receipt expansion

- Household default currency for new entries (user can override each),
  or always enter explicitly? Recommend configurable default, never infer
  for legacy records.
- Should payment-card warranty extensions be reusable named policies
  with purchase-time terms frozen, or should policy edits recalculate
  past assets? Recommend snapshot/version with explicit correction.
- One purchase receipt can cover multiple assets/lots; should it be
  a shared receipt with per-item allocations, or simply separate
  purchase facts? Recommend shared receipt with explicit allocations,
  no duplication of the total. Do not lock receipt sharing yet.
- Manufacturer expiry: calendar duration from purchase date, clamp
  month-end/leap-day, optionally allow documented actual expiry/start
  override (delivery/registration). Review before calculation.

## Workspace clarification — 2026-12-08

Owner reaffirmed shared backend and content across RV, Inventory,
Belongings and other stacks where semantics match. A workspace is a
view/capability context, never a stock identity or automatic privacy
boundary. See DESIGN.md for explicit cross-workspace acceptance and
shared route requirements. No new type or allocation contract locked.

## 2026-12-08 — Manufacturer warranty calendar estimate (local draft.25)

First nonbinding calculation increment: derive nullable
estimatedManufacturerExpiry in the existing AssetPurchase GET/PATCH
response only, never accept it as input or store it. Add the full
recorded day/month/year duration once from purchase date, clamp to
target month end including leap years; no inferred unit or subtraction
of a day. Dates outside supported range or missing facts yield null,
without rejecting an otherwise valid saved purchase. This follows
legacy manufacturer arithmetic for explicit terms but not legacy
defaulting or extension behavior. Display as an estimate, not actual
coverage/eligibility; hide stale saved estimate when unsaved terms
change. No policy association, actual start/expiry override, reminders,
database migration, legacy mapping, hosted activation or new write.
Existing version, household scope and asset identity unchanged.
Tests cover calendar boundaries, null/overflow, server-only derived
field, scoped purchase and movement, and saved vs draft Vue display.

Policy proposal for owner review: named reusable policy with immutable
purchase-time terms snapshot (edits affect new associations only;
explicit correction for old ones). Support fixed additional duration or
doubling, with explicitly defined total duration cap that cannot
shorten manufacturer coverage. Actual warranty start/expiry overrides
should be separate documented facts. Legacy cap can shorten the base
warranty; preserve raw legacy evidence and review mapping, do not
automatically carry that behavior forward. Receipt sharing and household
default currency still require owner decision. No policy contract locked.

## 2026-12-08 — Extension calculation foundation (internal only)

The pure shared warranty helper now accepts immutable explicit
CalendarTerm and ExtensionTerms values. Fixed adds a positive recorded
term; double adds the original manufacturer term after the manufacturer
anniversary (legacy sequential convention, e.g. Jan 31 plus one month
in leap 2024 gives Feb 29, doubled gives Mar 29). Both total and additional
cap bases are supported explicitly; a total cap is anchored at purchase
and an additional cap at manufacturer expiry. Neither may shorten the
base manufacturer estimate. Missing manufacturer terms or absent policy
inputs yield no extension estimate. A representable cap can bound an
overflowing future date; otherwise overflow returns null. Invalid terms
raise ValueError. Calendar range/term bounds follow draft.25.
This is a proposed internal calculation convention, not a locked wire or
storage contract. No named policy records, purchase-time applicability,
actual warranty overrides, historical policy association or eligibility
inference yet. Do not assume the current terms of a credit card applied
at a past purchase. No DB, API, UI, legacy or GroundCore changes.
Synthetic extension and existing manufacturer tests passed locally;
full CI pending. Next owner review: immutable purchase-time snapshot
and explicit correction, both cap types, separately documented actual
start/expiry, then additive persistence and authorized addressable UI.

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

## 2026-12-08 — Local warranty policy management (draft.28)

Settings → Household → Warranty policies exposes the current named
definitions. Paged list, exact detail, create and edit use the existing
scoped domain services, generated local OpenAPI types and authorized
local transport. List, detail, new and edit have shareable household
fragment routes; opening a link never saves. Names are descriptive
labels, not payment credentials. Fixed extension or double, explicit
optional total/additional cap, complete paired terms. Create retains
the exact body/key for a safe retry after uncertain response; edit
uses strong If-Match and requires current-state review on conflict.
Existing sidebar/contextual modal navigation protections retained.
No delete/archive, no automatic policy association, eligibility,
actual coverage, purchase-time snapshot or retroactive change. No
new migration/dependency or hosted/auth contract change.
Unit/HTTP/Vue tests authored; CI pending and real-browser acceptance
outstanding. Issue #105 remains open for owner visual acceptance.

## 2026-12-08 — Purchase association review boundary

See [WARRANTY-POLICY-ASSOCIATION.md](WARRANTY-POLICY-ASSOCIATION.md)
for proposed behavior, UX, transaction/authorization design and acceptance
criteria. This is a proposal, not an approved persistence or API contract.
The reusable calculation adapter converts complete explicit definition
fields to immutable ExtensionTerms values, using the same validation as
policy management; it does not select a policy or persist an association.
No current purchase, schema, wire, UI, coverage, or legacy behavior changed.
Owner review required before historical association implementation.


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

## 2026-12-28 — Type details, barcodes and display grouping (0038, local draft.39)

Phase 6a of #178: schema and reads. The writes are in the next section.

| Word in the app | Stored as |
| --- | --- |
| Type | `catalogue_items`, now with `default_warranty_duration` and `default_warranty_unit` (prefill only) |
| Detail a Type has | `type_detail_definitions`: key, label, kind, unit, options, `splits_display`, position, `archived_at_ms` |
| Item | `placements`: still the only stock quantity |
| Detail value of an Item | `placement_detail_values`: one row per segment and definition. No row means "not recorded" |
| Purchased, Store | `placements.purchased_on`, `placements.purchase_store` |
| Barcodes of a Type | `type_barcodes`: unique per Type, not per household |

| Kind | Value column | Notes |
| --- | --- | --- |
| `short_text` | `text_value` | Up to 200 characters |
| `long_text` | `text_value` | Up to 2000 characters; never splits the display |
| `number` | `number_value` | Exact decimal, 12 + 6 digits, may be negative; optional unit |
| `choice_single` | `text_value` | The option's key |
| `choice_multi` | `choice_keys` | JSON array of option keys. The database guarantees a non-empty array; the service keeps it sorted and refuses repeated or unknown keys |
| `date` | `date_value` | Calendar date |
| `yes_no` | `bool_value` | No answer is assumed "no" for display. A recorded "no" is still stored and never merges with no answer |

Rules:

1. Values apply to every unit of a segment. A split copies all of them to the new segment.
2. Segments merge only when every stored attribute is equal: Type, unit, Place, both notes, lot, purpose, purchase details and every detail value. An identified unit never merges. `segment_identity.py` is the only place that decides this. Undo ignores Place, because it puts the unit back itself.
3. Undo of an addition removes the segment it created, so it is refused once that segment has details.
4. A display group is computed, never stored: same Type, same Place (a box overrides a leftover location) and equal values of every active splitting detail. Changing `splits_display` regroups rows and changes no stock. A group is always whole: a filter such as "For sale" selects rows, but the group still gives its total and how much is for household use, for sale and unassigned. Used-up segments never count. The exact placement read lists members, at most 50 with the full count; `GET /placements/{placementId}/group-members` pages through all of them.
5. A group label shows recorded values only. A yes/no detail shows its own name when yes and nothing when no: `Cable (3', White, Braided)`.
6. Details never go into activity, recent views, receipts or the hosted contract.

## 2026-12-28 — Writing details and barcodes (0039, local draft.41)

Phase 6b of #178. Endpoints are listed in [API-VERSIONING.md](API-VERSIONING.md), decisions in [DECISIONS.md](DECISIONS.md). No screen yet (6c).

**Every write** needs live update permission, If-Match (except creating a detail and Undo) and an Idempotency-Key. The same key and body within 24 hours return the original answer. Clients retry an uncertain write only within 23 hours, with the same key, body and version; later they read the current record first. These are the packing rules.

| Write | If-Match | Undo |
| --- | --- | --- |
| Create, edit, archive or restore a detail of a Type | The detail's own version | No |
| Add, remove or reorder barcodes of a Type | The Type's version | No |
| Set or clear details of an Item | The segment's version | Yes |

### Details of an Item

1. Only the named details change. `null` clears, which means "not recorded".
2. Without `quantity`, or with the segment's whole quantity, the segment changes in place and its version advances once.
3. With a smaller quantity, `segment_identity.split_segment` takes those units out into a new segment that is equal in every stored attribute. Then the change applies to the new segment. The total never changes.
4. An identified unit has quantity 1, so it always changes in place. Measured stock changes as a whole only (409 `measured_whole_only`).
5. An archived detail takes no new value. Its old value can still be cleared.
6. Moving stock does not merge it into an equal segment. Equal segments already show as one row.

### Details of a whole display group (#263, local draft.43)

One row, `×N`, can be several segments. `GET` and `PATCH /placements/{placementId}/group-details` read and change them together. The segment in the URL only says which group is meant.

1. The read gives one value for each detail, or `mixed`. It never lists the value of one of several members.
2. The write needs the read's token, which stands for exactly these segments at exactly these versions. A change of any of them, or one that joins or leaves, makes it outdated: 412, nothing changes.
3. All segments change in one transaction, or none does.
4. Without `quantity`, every unit changes. With it, the first units in the order of `group-members` do. Whole segments change in place, and the last one splits when only some of its units are needed.
5. A segment that already has all requested values counts, but is not touched. If that is true for every chosen segment: 409 `no_change`.
6. A measured group changes as a whole only.
7. At most 200 segments, for the read and for the write.

The rules of a single segment apply to each touched one, including the history entry and the erased older Undo.

### Undo of a detail change

One Undo reverses one change. For a group that is every touched segment, or nothing: each row below applies to all of them.

| Situation | Result |
| --- | --- |
| Within 24 hours, and nothing changed since | The old values return exactly. A split is merged back. Versions still advance |
| 24 hours or more after the change | 409, nothing changes. The replaced values are erased |
| The segment, or the part that split off, was changed, moved, used or undone since | 409, nothing changes |
| The two segments differ in any other attribute (`may_merge`) | 409, nothing changes |
| The detail was archived since | Works: archived details keep their values |
| The old value's option was removed since | 409: the value would have no meaning |
| Another account made the change | 404, as for packing history |

- An older packing Undo of the same segment is refused after a detail change, because the version advanced. It stays refused after the detail change is undone.
- `segment_detail_changes` keeps the replaced values of the named details for Undo, for 24 hours. Undo and the next detail change of either segment erase them sooner; a move or a use does not. For a group there is one row for each touched segment, and all of them are erased together, because a group change is never undone in part.
- There is no background job. Every detail write and Undo erases the household's expired values straight after authorization, before the request is validated, in its own transaction. "Detail write" is any write to the details or barcodes of a Type, or to the details of an Item.

| Request | Erases expired values |
| --- | --- |
| Succeeds, or is a retry with the same key | Yes |
| Authorized, then refused: an empty details list, a missing key, an old version, a limit, an Undo that is too late | Yes |
| Not signed in, or without access or update permission | No |
| Refused by the HTTP layer before authorization: no valid JSON, too large, a query parameter, a malformed ID or key, or a missing or malformed `If-Match` | No |

- Without any such request, an expired value stays stored, but Undo no longer uses it, no read returns it and the export leaves it out.
- The item's history shows a change as `details_changed` with the number of units, and its Undo as `details_change_undone`. It never says which details, values or segment.
- Activity, receipts and that table's other columns hold IDs, versions and counts. The receipt for creating or editing a detail holds the definition, as other creation receipts do.

### Barcodes and `upc`

`upc` is deprecated and follows the first barcode. One mapper hook in `models.py` keeps both together for every ORM writer.

| `upc` holds | Barcode changes | Clearing `upc` in a Type edit | Setting `upc` in a Type edit |
| --- | --- | --- | --- |
| The first barcode, or nothing | `upc` becomes the new first barcode, or null | Removes the first barcode; the next one moves up | Replaces the first barcode; the others stay |
| Text that is no barcode, such as `ABC-123` | `upc` is not touched | Removes that text and no barcode; the first barcode moves into `upc` | Replaces that text; a barcode becomes the first one |

So barcodes can exist beside such text, and `upc` is then not the first barcode. The text is still returned as `upc` and still found by text search.

## 2026-12-29 — Household default currency (0040, local draft.42, #251)

The rule above stays: never assign a currency to a recorded or imported amount
from locale alone. The default currency of a household follows it:

| It does | It never does |
| --- | --- |
| Prefill the currency of a new money entry, which the user can change before saving | Fill in the currency of an amount that was saved or imported without one |
| Apply to entries made after it was changed | Change, convert or relabel a stored amount |

The server does not apply it either: a purchase still needs an amount and a
currency together. A region is only used for the first default of a new
household, and is not stored.
