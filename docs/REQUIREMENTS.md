# BoxTrack — Product Requirements

## Primary jobs

1. Add items to boxes, add boxes to rooms/lockers, track items directly in rooms and precise positions (shelf, bin, drawer or descriptive note).
2. Find an item by name, category, barcode, image or box number; display the complete breadcrumb to its expected placement.
3. Rapidly pack using item-name entry, photos and UPC/EAN scanning without navigating lengthy metadata forms. Repeated scans increment quantity with confirmation and Undo.
4. Print human-readable QR labels for boxes and locations, multiple Niimbot B1 sizes and portrait/landscape orientation.
5. Track category, image, receipt, purchase date/cost, warranty, serial, expiration, current value, lending and sale history as applicable.
6. Maintain separate last-scanned, last-digitally-opened, last-moved, last-physically-confirmed and last-contents-updated timestamps; never treat a digital view as proof of physical location.
7. Enable optional workspaces sharing one inventory: Storage, Pantry, Belongings, Crafts, Make & Sell, Garden, Camping/RV, Digital, Presents.
8. Track ingredients, purchases, consumptions, giving away without recipient tracking, spilled/spoiled/discarded quantities, corrections, cooking outputs and leftovers; outputs may become inputs to new production.
9. Track materials, production inputs/outputs/waste, resale allocations, craft fair selling, and future POS/Square integration.
10. Support multiple properties (including cabins/RVs), locations, custody, and structured or free-text placement.
11. Run as HA app during transition; target standalone web and iOS/Android/tablet with offline capture and sync.
12. Use GroundCore household membership/roles for shared inventory; keep gift records restricted to creators and specifically granted viewers.

## Functional acceptance examples

- Scan Box #42 then Shelf 3 (or reverse): confirm a location update; previous placement stays in audit trail; offline queue can replay safely.
- Scan Shelf 3, scan boxes 42/37/19, then Done: all assigned to that shelf and individually confirmed.
- Shelf lookup shows **expected** items/boxes and last physical confirmation dates, not unqualified "currently present" claims.
- Scan Box #42: open the box contents directly, without exposing inventory to someone lacking authorization.
- Pack five UPC-identified items: user chooses destination once; duplicate UPC has a reviewable count; photos may be named later.
- Print label: real QR, large box number, location and concise English summary; layout protects QR scanability on small labels.
- Household role with view-only access cannot create/change stock; role with edit cannot change gift privacy or bypass API validation.
- Gift creator can track idea -> ordered -> shipping -> arrived -> hidden -> wrapped -> given; recipient cannot discover it via any other workspace or aggregate.
- Cooking six portions reduces batch ingredients on actual completion and creates stored portions; planned recipes alone do not deplete inventory.
- Use a material for production, produce stock for sale, sell one at a fair: transactions remain consistent and idempotent.

## Quality attributes

- Low-tap, accessible, touch-friendly workflows; focus on actions rather than KPI dashboards.
- Stable immutable IDs, UTC events, device-local display time.
- Offline queue with idempotency keys and explicit conflicts for competing location updates.
- Tenant isolation, restricted gift ACLs, secure handling of location history and private photos.
- Reversible migration with backups, compatibility contracts, staged releases and tests.

### Phone photo acceptance

Take a photo or choose a JPEG/PNG (up to 25 MiB) on a phone and explicitly
upload a prepared JPEG within the existing 1 MiB/1280px envelope, including
while packing. Unsupported HEIC and preparation failures must be clear,
retryable and cause no write; existing sharing choice and active box stay
intact. Verify real-device orientation, capture/file-picker fallback,
private visibility and no automatic stock addition. No HEIC guarantee.

### Item activity acceptance

Open an item, request its history and see actual creation/edit, recorded
stock addition, transfer and compensation in server-recorded order.
Paginate and retry unavailable reads without fabricated rows. Exclude
private media and unrelated item/household events, including from counts.
Retain historical events after a placement is removed by undo. No physical
confirmation or imported history inference.

### Catalogue text acceptance

Edit or clear a shared description or catalogue note on an item without
changing its stock, placement notes or identity. The next read displays
the saved text with actual history; stale/uncertain writes require review,
not automatic retry. No text copied into activity events. Private and
instance-specific information is not ordinary catalogue text.

## 2026-12-08 — Asset/lot metadata design review

See [ASSET-STOCK-METADATA.md](ASSET-STOCK-METADATA.md) for the proposed
asset/lot/acquisition/warranty model and movement/undo invariants. Not a
locked live contract. Current implementation only strengthens offline
migration reference verification and adds aggregate attachment/field
presence counts to the private acceptance report. Legacy item metadata
is retained with exact original attachment and warranty policy; no
serial duplication, inferred price basis/currency, or production import.
Owner review gates the first individual-asset association slice. Tests
use synthetic archives; CI pending. No runtime/API/schema change.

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

## 2026-12-08 — Owner UX correction priority (before warranty calculations)

The owner's supplied 978 × 610 tomato-sauce concept image shows a
large photo with thumbnail strip on the left, compact item title with
quantity and capability pills on the right, description, two-column
quantity/location and expiry/batch panels, clear contextual action
buttons (Move, Consume, Allocate for Sale, Print Label), and Notes &
History / Details / Linked / Images tabs. It is a visual target, not
evidence that those underlying operations are implemented. Owner asks
for a catalogue-level list of locations, quantities, expiry and UPC/
batch/lot, with selected instance details where appropriate. Preserve
actual data scope; distinguish catalogue total from individual asset,
placement and lot, show unknown when unrecorded and omit unsupported
actions. Box detail should use the same photo/details/action/tabs
hierarchy with box-specific capabilities and actual contents. No new
hard four-photo limit. The actual image is attached in the owner's
2026-12-08 feedback chat; not checked into this repository.

Priority order:
1. Shareable URLs and consistent Find box selection (this PR).
2. Focused modals for short contextual actions: edit, Move Box,
   Print QR Label (preview inside), Confirm Location and similar.
   Preserve background detail and address, modal focus, guarded close/
   Escape while busy or unresolved. Keep multi-step packing as a
   page and avoid unnecessary nested dialogs.
3. Refine catalogue versus selected-instance item page and box page
   to the same visual language. Use actual photos, compact grid and
   clear supported actions; don't fabricate expiry/lot/consumption/
   allocation support before its data model is available.
4. Resume warranty calculations/policy, receipt and lot development.
   Physical device and owner Mac acceptance remain required.

### Implemented navigation and Pack selection

HA-local uses fragment routes to avoid a new web-server rewrite or
base path dependency (example: #/groups/{groupId}/boxes/{boxId},
#/groups/{groupId}/locations/{locationId}, #/groups/{groupId}/items/{itemId}).
Workspaces use #/find, #/pack, #/locations, #/items, #/labels, #/settings.
Empty fragment opens Find. Only canonical UUIDv7, no names, QR payloads,
session IDs, credentials, write instructions, or external redirect URLs.
Auth remains mandatory; direct link does not confer access or switch
households. Resource ID is verified in the current authorized household;
exact location read reuses scoped label resolution even without
physical QR label. Refresh/login retain the fragment; history reopens
read views. Searches, pages, tabs and transient edit/packing drafts are
not serialized. A copied link selects the resource, not a packing
session; recipient chooses Add items to box explicitly. Ordinary
recents may be recorded as for existing view navigation. Link works
only on same reachable installation origin; loopback Mac preview is
not remotely accessible. Actual HA household collaboration is not
yet delivered. During active edit/move/pack/scan actions, history
navigation returns to accepted URL instead of dropping replay keys;
browser unload warning is best effort, not durable draft storage.
Malformed/foreign or unavailable links show errors; existing API
authorization is unchanged. No new API, database or hosted change.

Pack uses the same search bar, keyboard focus and QR dialog as Find,
with server-paginated box-only text results and selection-kind
validation (location labels rejected). Opens box detail without
automatically starting or changing a personal packing session.
Barcode/UPC camera decoding remains backlogged. Tests cover URL
grammar, sign-in/reload, browser history, cross-household rejection,
unknown location, blocked edit navigation and Pack QR/text selection;
CI pending, not tested on actual devices.

## 2026-12-08 — Owner clarification: address every function; share domain structures

All meaningful workspaces, functional views and workflow entry points
must have a stable copyable URL, not just inventory record details.
A recipient with authorized access can open the intended context after
login and explicitly choose or confirm the action. For example:
selected-box packing, location-first/box-first placement, a particular
stock record, and print/edit/move/confirmation intent. Future RV,
Belongings, Pantry, Crafts, Make & Sell, Garden, Digital, Presents
and settings/report functions follow the same rule. Action URLs must
not start a packing session, switch another user's continuation,
print automatically, submit a write, claim a physical sighting, or
replay a mutation. Do not serialize credentials, private text,
unsaved form contents, personal continuation IDs or action/retry keys.
Route availability is not permission. A restricted recipient gets
an appropriately minimized denial. Copyable route context and a
durable task/assignment are different concepts; no assignment feature
is inferred. Exact task route grammar and whether a modal is directly
addressable vs entered from a dedicated view are next design work.
Current short dialogs retain the parent resource URL until task
routes are implemented. Add route/reload/login/back/forward/permission
acceptance for each new function; don't mistake #91 resource routing
for completion of this wider requirement.

RV, Inventory, Belongings, Pantry and other stacks/workspaces are
typed/categorized views and workflows over common domain structures
and content wherever semantics match. Reuse catalogue, assets, lots,
placements, locations, acquisition, media, labels, activity and
authorization services; do not create a duplicate asset or a new
inventory balance merely because another workspace is enabled or an
item changes category/type/purpose. One drill may appear in both
Belongings and RV, a pantry ingredient can be in RV, and jam allocated
for sale or household use retains one lot lineage and conserved count.
Use capability-driven field groups/actions and explicit domain
relationships for specialized behavior (recipes, production,
warranties, loans, gifts, digital entitlements etc.) rather than
forcing unrelated concepts into one generic record or duplicating
backend tables per view. Classification is not authorization; enforce
privacy and access independently, particularly gifts. No new type
taxonomy, workspace schema, cross-workspace or task-link behavior is
implemented by this documentation alone.

## 2026-12-08 — Contextual action dialogs

Short box create/edit, catalogue/location create/edit, box-context item
edit, move stock/box, confirm location, description/notes, asset and
purchase/warranty forms now use the existing native LocalModal. Parent
detail/list remains mounted; the current resource URL is unchanged.
Escape and close button call the same guarded cancel, disabled during
busy, unresolved replay or blocked review states; no backdrop dismissal.
Use existing explicit retry/review actions and expected versions.
Restore previous focus when its element still exists. Global Find
shortcut does not steal modal focus. Existing photo dialogs retain
busy-close protection; browser Back is guarded during busy dialogs.
Native dialog provides browser focus containment; test fallback only
opens the element and does not emulate a browser focus trap.
Quick Pack and sequential scan placement remain dedicated workflows
(their internal relocation step remains inline). No nested dialogs.
QR label button is now Print QR label, opening a preview with actual
media/orientation. Explicit Print label invokes the existing isolated
same-origin print document; no automatic print, physical attachment or
sighting claim. Popup denial is recoverable. CSS responsive width and
viewport scrolling; actual Mac/Safari/mobile accessibility and print
calibration not verified. No backend, schema, API or production change.
Vue regressions authored for guarded dismissal, background/URL/focus,
print document isolation and popup denial; CI pending.

## 2026-12-08 — First shareable workflow routes

The canonical local fragment route parser now distinguishes workspace,
resource and allowlisted task entry routes. All three new routes
require the current household's canonical UUIDv7; packing additionally
requires a box UUIDv7. Unknown actions, parameters and extra segments
are rejected. Existing links remain compatible.

- `#/groups/{groupId}/boxes/{boxId}/pack`: direct entry loads the exact
  authorized box and displays Pack this box with explicit Add items
  to box action. A Packing link on ordinary box details can be copied
  before starting. Entering the URL after sign-in or refresh does not
  create/switch/resume a personal session, even if there is an existing
  continuation. Explicit Add items to box uses existing checks and
  switch confirmation; the URL stays on the packing task during Quick
  Pack. Explicit Resume from home uses the same task URL. Exit by
  Cancel/Finish returns to the parent box; cancellation does not
  discard previously saved stock or end the continuation.
- `#/groups/{groupId}/locations/place-box-first` and
  `#/groups/{groupId}/locations/place-location-first`: direct entry
  opens the corresponding scan/manual selection workflow, with no
  preselected box or destination and no stock write. Done returns to
  Locations list. Existing unresolved write/replay protection remains;
  browser Back during an active workflow is blocked until exit.

No draft, session ID, retry key, label code or private values in URLs.
A link selects a safe context; it is not an assignment, permission or
write instruction. Ordinary recents may be recorded on authorized
resource views as previously. Same reachable origin required; Mac
loopback preview is local only. This is the first task-route increment;
modal and selected-stock action intents, reports and future workspace
functions still need addressable entry points. No backend, API,
migration or new dependencies. Tests cover grammar, login/reload,
explicit start, no write on navigation, task URL, guarded history,
scan order and cross-household rejection; CI pending.

## 2026-12-08 — Addressable contextual box actions

Box actions now use strict household/box UUIDv7 links:
`#/groups/{groupId}/boxes/{boxId}/edit`, `/move`, `/print-label`
and `/confirm-location` (same full prefix). No other action names,
extra segments, queries, credentials or payloads accepted. Existing
pack, placement, resource and workspace URLs remain compatible.
After authentication and exact authorized box/contents read, edit,
move and label routes open the existing modal on the box detail.
Normal UI buttons set the same action URL. Modal close, Cancel,
successful save and explicit stale review restore the parent box
address; form state and existing write/retry guards remain intact.
A direct confirmation link instead opens an entry hint and live
confirmation status. It must use the existing fresh status, known
location and explicit Confirm location button before the sighting
form can open, and explicit submit before recording. Failure or
unknown status never bypasses this gate. Return to box details
exits the entry. The actual confirmation modal uses the same URL.
Print preview remains read-only until explicit Print label invokes
system printing; location label preview remains independent until
location task routes. No automatic stock change, sighting, print,
packing session change or assignment on navigation. Existing
recents may be recorded. Back/Forward guards keep an open edit/move
draft intact until explicit exit; read-only entry/preview can be
left. Refresh opens a new form from current record, not an old draft.
Same reachable installation origin required. No new API, migration
or dependency. New tests cover strict grammar, exact links,
foreign/missing records, login, fresh confirmation, no implicit
writes/printing, close/focus and guarded history; CI pending.
Next: location and catalogue actions, selected stock, and remaining
function entry links; then visual redesign. Not complete all-function
coverage.

## 2026-12-08 — Addressable location and catalogue actions

Location routes allow edit and print-label; catalogue routes allow
edit and edit-text. Each has canonical household and record UUIDv7:
`#/groups/{groupId}/locations/{locationId}/{operation}` and
`#/groups/{groupId}/items/{itemId}/{operation}`. No arbitrary actions,
extra segments or query/draft/session/replay values. Exact scoped
location resolution uses the existing label lookup and verifies ID
and group, even without a physical QR. Catalogue uses its existing
exact item information read with identity check before opening the
editor. Direct links restore canonical detail on exit; normal edits
from list, detail or box contents retain their originating context
on cancel, save or explicit review. Entry intent consumed once;
closing or changing selection clears it. Exact linked location
record remains available outside a bounded list and is refreshed on
save/review. Read-only location print preview can navigate away and
never invokes printing until explicit user action. Existing edit
guards, explicit retry/review, access and version checks remain.
Ordinary recents as before; no stock or record mutation on navigation.
Existing box, packing and scan routes compatible. No API, schema or
dependency changes. New tests for route grammar, direct links after
sign-in, denial/missing records, no writes or automatic print, return
context and one-time intent. CI pending; actual device acceptance
outstanding. Selected-stock/asset/purchase and remaining functional
routes still outstanding.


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
