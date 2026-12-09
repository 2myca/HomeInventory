# BoxTrack — Product & System Design

Updated 2026-11-24. **Design direction**, not an assertion that all features are implemented.

## Product

BoxTrack answers *what do I have, where is it, what changed, and what can I do with it?* The app should be fast to use while packing or shopping: scan or photograph now; organize later. It is **not a statistics dashboard**. The app has universal search and configurable entry-point workspaces, all reading the same inventory engine.

## Workspaces

Optional views: Storage, Pantry & Food, Belongings, Crafts & Hobbies, Make & Sell, Garden, Camping/RV, Digital, and **Presents** (privacy-sensitive). Additional workspaces can be registered without creating another inventory database. A second home/cabin is primarily a distinct property/location tree, not by default another workspace. Hiding/disabling a workspace does **not** grant or revoke access to records.

## GroundCore boundary

GroundCore owns account login, groups/households, people/profiles, household memberships, roles, consent, sessions, authorization infrastructure and shared API conventions. BoxTrack owns its inventory records, capability rules, physical locations, activity, labels, gift privacy policy and domain authorization decisions. Ordinary inventory is **household-owned**; members receive role-based permissions to view/add/update/manage it. The Presents workspace is an explicit exception with private or selectively shared records; see [PRESENTS.md](PRESENTS.md).

App data remains in the BoxTrack service's store. The platform never depends on BoxTrack, and BoxTrack does not read another app's tables. Cross-app access is through authorized APIs/events, with explicitly defined scopes and allowed app relationships.

## Domain model

- **Catalogue definition:** what an item/product is; optional UPC/EAN/GTIN, name, imagery, category and capabilities.
- **Stock/asset instance:** quantity and unit, or individually identifiable asset; batch, purchase metadata, serial, expiry, warranties and provenance as applicable.
- **Location/container:** recursive physical hierarchy: property > room/locker > shelf unit > shelf > bin/box, with optional free-text placement. A location may have a permanent QR identity.
- **Activity:** acquisition, placement, scanning, digital open/view, physical confirmation, move, adjustment, consumption, spoilage, gift, loan, sale, return and disposal. These are distinct event types with distinct meaning.
- **Transformation:** recorded inputs -> outputs/byproducts/waste. Ingredients -> cooked meal -> leftovers -> ingredient; filament -> printed object; plants -> harvest; flour -> baked goods. Preserve lineage and quantity units.
- **Allocation:** a batch may be available for household use or earmarked for sale without duplicating the underlying stock.
- **Capabilities:** independent flags such as locatable, stockable, perishable, transformable, sellable, lendable, warrantable, renewable, serializable and traceable. Capabilities drive applicable fields and actions, not unchecked arbitrary frontend code.
- **Visibility:** household defaults, plus restricted classes including private gift records.

A product record is **not** always one physical unit. A drill is typically an individually identifiable asset; rice may be a measured stock quantity split into lots; a digital licence is an entitlement.

## Ownership, authorization and isolation

Every regular inventory record belongs to a household (tenant/group ID). Household permissions distinguish read, add, edit, move, manage and destructive operations; enforce them on the server. User-specific inventory ACLs are not the default. Private gifts use an additional allowlist/policy and must be excluded from global search, autocomplete, counts, activity, exports, notifications, AI prompts, shared caches and QR responses for unauthorized viewers.

## Data-driven application

A workspace is a registered view: query/filter, navigation, field groups, actions, and optional domain-specific workflow. Item capability schemas select visible fields and actions. Rules govern bridge actions between views; most "bridges" are changes to location, allocation, custody or state, not movement between separate inventory stores. Backend services validate every transition, permissions and transactional stock update.

## Migration principle

Keep the Home Assistant deployment working while extracting reusable service and Vue UI pieces in tested slices. Target: standalone responsive web plus iOS/Android/tablet clients with offline cache; the app **will not depend on Home Assistant in production**. Current endpoints and SQL are a source for migration mapping, not the final API contract.

References: [MIGRATION.md](MIGRATION.md), [SCANNING-LABELS.md](SCANNING-LABELS.md), [OFFLINE.md](OFFLINE.md).

## Cloud process boundary (Step 5a)

The cloud service is built separately from the HA server and development
preview; the initial disposable image exposes only process liveness.
A future protected service may join dedicated GroundCore networks only
after the platform overlay and its authorization/event requirements are
reviewed. No data volume or local-auth switch is part of the cloud
foundation. See [CLOUD-SERVICE.md](CLOUD-SERVICE.md).

## Shared persistence

The on-prem MariaDB and cloud PostgreSQL targets share SQLAlchemy models,
queries and Alembic migrations. Authentication selection is independent
but cloud always requires GroundCore. PostgreSQL RLS supplements explicit
household predicates; MariaDB does not have equivalent RLS. No parallel
domain implementations or automatic legacy database upgrades. See
[SHARED-PERSISTENCE.md](SHARED-PERSISTENCE.md).

## Ordinary inventory writes

The proposed first slice creates locations and catalogue definitions via the
existing shared backend. Household and principal are trusted context, not
body fields. Use GroundCore's standard idempotency and optimistic concurrency
conventions; no deployment-specific write engines. See
[INVENTORY-WRITES.md](INVENTORY-WRITES.md) for contract and test gates.

## Quick descriptive containers

A physical box may be unlabelled and have no itemized stock yet. Record
summary, optional appearance and custody independently from placements.
Search boxes directly and allow later itemization/label printing; no
fictional inventory. See [DESCRIPTIVE-CONTAINERS.md](DESCRIPTIVE-CONTAINERS.md).

## Ordinary activity implementation checkpoint

Transactional minimal ordinary history and explicit versioned physical
location confirmation are internal domain operations. See
[INVENTORY-ACTIVITY.md](INVENTORY-ACTIVITY.md); API visibility, retention,
scan/digital-open events and offline observation semantics are separate.

## Phone photograph intake (HA-local)

Use the shared browser preparation utility for ordinary gallery and room
hero writes, including packing. Native camera and file choice are two
explicit inputs, not new media categories. Only prepared bounded JPEGs
are transmitted by the modern UI; existing server authorization and
normalization remain authoritative. See MEDIA-LIBRARY.md for limits,
privacy and device acceptance. No hosted, contract or persistence change.

## Ordinary item history (HA-local)

Project actual existing ordinary catalogue and stock events by current
item identity, retaining historical placement references after undo.
Do not treat history as current stock or physical confirmation; exclude
private media and session state. Notes and stock-instance-specific
metadata need separate modelling. See INVENTORY-ACTIVITY.md.

## Catalogue description and notes (HA-local)

Ordinary household description and reference notes belong to the catalogue
identity; placement notes and individual asset/lot attributes do not.
Read exact item detail and write with the existing catalogue version.
See INVENTORY-WRITES.md and DATA-MIGRATION.md. No hosted activation.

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

## 2026-12-08 — Box information layout

The existing box record now uses the item-detail visual vocabulary:
actual gallery at left on wider content, compact identity/description,
six recorded fields and action cards at right, responsive stacking,
compact contents rows and separate activity tab. Recorded placements
are a count of records, not total units or proof of physical contents.
Expected location, physical sighting, label status and contents
knowledge remain distinct. The existing photo attachment, paging,
packing continuation, confirmation, print preview and exact contextual
routes retain their original handlers and guards. Activity retains
identity and edit/move/pack controls, without mounting the gallery.
No API, schema, dependencies, legacy UI or auth changes. No implicit
print, sighting or stock writes. New component assertions cover the
visible detail, fields, photo empty state and existing attachment count,
actual count vs unit quantity, modal return and no implicit mutations.
Real-browser visual acceptance still outstanding; CI pending.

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

## 2026-12-08 — Physical-item and photo UX correction (#105)

Box contents and Find results open the exact item/stock placement URL,
not the catalogue aggregate; item names are links and shared-product
editing is labelled separately. Back from box/search context restores
the source; direct URLs retain exact authorized lookup. Single-unit
detail shows serial/model, purchase amount/date and estimated warranty
from matching versioned reads, not another unit's data. Serial & model
and Purchase & warranty are direct actions. Explicit purchase save can
create the required individual identity atomically using the existing
placement lock/version and update permission (local draft.26); no asset
creation on read and no quantity/location change. Multi-unit and zero
quantity records explain the limitation; explicit quantity-preserving
identify-one operation remains outstanding, never silently split.
The shared gallery uses only the plus thumbnail, a pencil/edit overlay
on the selected photo (existing replace/detach modal), and left/right
controls including page transitions; no new storage limits or global
media deletion. User visual/browser acceptance and full CI pending.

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

## 2026-12-08 — Shared form control standards (#111)

See [UI-CONTROL-STANDARDS.md](UI-CONTROL-STANDARDS.md). Owner direction:
boolean switches, visible static choices, searchable created-record
selectors with contextual creation, compact +/- numeric fields,
scan-aware selection and no filter feeding a separate dropdown.
First slice shared components and quick packing/warranty controls;
remaining migration and actual UPC/EAN/QR scoping tracked in #111/#75.
No database or API change. CI and device acceptance pending.

## 2026-12-08 — Scan-aware packing selection (local draft.29)

Exact stored numeric code lookup (including legacy non-GTIN codes) and
paged positive placements for an exact authorized box are independent
read-only endpoints; preserve leading zeros, list duplicates, never
substring match a scanned barcode. No inventory write or implicit
selection of stock on scan. Quick packing shares the record-picker scan
icon and contextual code modal: unique barcode selects definition,
duplicates remain selectable, unknown can explicitly create a definition
with code prefilled in add mode. Box QR in move mode scopes actual
positive stock to the resolved source box, rejects destination box,
requires explicit placement choice and exposes clear scope. Existing
versioned transfer and replay protections unchanged. No item-specific
QR format or global search fallback.

Existing jsQR camera remains. Optional browser-native BarcodeDetector
progressive enhancement for supported UPC-A, EAN-8 and EAN-13 formats,
checksum validation, no upload and no arbitrary QR navigation. Other
browsers use manual or keyboard-scanner entry; UPC-E, Code 128 and
cross-browser software decoder still outstanding. Registry DNS failure
(EAI_AGAIN) prevented retrieving/verifying an npm dependency and
regenerating lockfile; no fabricated lockfile or unverified package.
Native detector adapter tested with mocked format/results, not a real
encoded image/device. Keep #75/#111 open; next evaluate pinned maintained
cross-browser library and real encoded fixtures, then universal Find
and other selectors, actual device testing. Local draft.29, shared
0021/auth 0003, hosted draft.8 unchanged; no migration or dependency.

## 2026-12-08 — Exact barcode Universal Find (local draft.30)

Universal Find's existing QR scan dialog also accepts numeric product
codes via camera (native supported formats), manual or keyboard scanner.
Pack's top-level scanner remains box-only; label and placement QR
flows remain typed. Find uses exact stock-by-barcode (positive
placements) and catalogue-by-barcode (including unplaced definitions)
with independent server paging, no global substring or box-name
fallback, leading zeros preserved. Results distinguish physical stock
from shared definitions; physical links open exact placement and
return to barcode results, definition links open all owned copies.
Multiple matches remain selectable; never assume a barcode identifies
one physical copy. No inventory write on lookup or direct route.
Scoped fragment /groups/{groupId}/find/barcode/{code} and /new for
explicit unknown-code creation; revalidate exact zero matches on
direct creation entry, prefill fixed barcode and require actual
save in existing receipt-backed form. Cancel/review return to exact
lookup; do not create inventory quantities. Reject foreign or
malformed links and mismatched returned records.

Registry recheck still failed with EAI_AGAIN for @zxing/library@0.21.3;
no unverified dependency or lockfile. Native camera compatibility
unchanged; #75 remains open for a maintained cross-browser decoder,
real encoded fixtures and Mac/iOS/Android acceptance. #111 remains
open for other selectors and control rollout. Local draft.30, shared
0021/auth 0003, hosted draft.8 unchanged otherwise; no migration.
Both-engine, local HTTP, route and Vue regressions authored; CI
pending, no independently executed full build or real devices.

## 2026-12-08 — Movement destination box picker (#111)

Move items uses visible destination-type buttons and the shared searchable
record picker for destination boxes: debounced server-side query, independent
paging, direct ID selection and location context. Changing the query clears
the old selection; reject the current source box and foreign/mismatched QR
resolution. Existing camera QR or manual/hardware label input uses the
contextual code modal. Explicit New box opens the existing receipt-backed
box creation form with query prefilled, preserves movement quantity/draft,
and selects the returned eligible box after success. No movement occurs
until the separate explicit transfer save, with existing version and receipt
protections. Creation can be cancelled; unresolved outcome uses existing
review/retry and never initiates a transfer. No schema or API change.
Location and legacy pack selectors remain for subsequent slices, not a
complete selector rollout. Registry check again failed EAI_AGAIN; #75
cross-browser camera dependency remains blocked. Component regressions
authored; CI and real-browser/device acceptance pending.

## 2026-12-08 — Searchable location selection (#111, local draft.31)

Box creation and movement use one shared editable location picker
with name search, direct stable ID selection and hierarchy context.
Initial known choices browse immediately; typed queries and explicit
Browse all use bounded authorized server paging, with literal
case-insensitive location-name matching (not full ancestor-path
search). Incomplete cached context is labeled; returned choices can
be selected outside the initial cached list. Query changes clear
selected identity; optional box creation requires a deliberate blank
or Not assigned rather than accepting an unmatched typed value.
Typed location QR camera/manual lookup selects only an authorized
matching location; reject source location for movement, mismatched
response and wrong type. Fixed scan-placement destination remains
fixed. Selection does not move or create stock, and existing parent
form receipt/version/permission guards remain. No schema migration,
hosted contract, dependency or GroundCore change.

Next implement contextual New location with explicit parent choice,
reuse the picker for parent/reference and scan-placement selectors,
then remaining catalogue/stock selectors and static/control audit.
Cross-browser barcode software decoder remains outstanding (#75).
Both-engine, HTTP and Vue cases authored; CI and browser acceptance
pending.


## 2026-12-08 — Contextual location creation (#111)

Use one receipt-backed location creation form from standalone Locations
and box creation/movement selectors. Prefill unmatched name; an existing
match does not prevent deliberate creation of a separately named location.
Require explicit top-level or nested parent selection, with scoped paged
name search and typed location QR for parent. Do not recursively create
parents in this modal. Keep outer form draft and quantity, block its
actions while the child is open, select the confirmed matching household
record only; separate explicit save for any box or stock movement.
Cancel preserves draft. Uncertain create retains exact body and key;
review discards retry key and searches existing locations, not a new
write. No new route, schema, dependency or hosted contract. Existing
standalone shareable creation route remains; contextual draft stays
in its existing task URL. Scan-placement manual selector follows next.
Vue regression cases authored; CI and device acceptance pending.


## 2026-12-08 — Searchable scan placement (#111)

Both box-first and location-first placement routes use integrated
searchable record pickers with scoped server paging, hierarchy context
and the common typed QR modal (camera/manual/keyboard scanner).
No separate manual dropdown or inline QR form. Only existing boxes
can be placed; a missing destination location can be created explicitly
using the receipt-backed shared form with parent selection, never
implicitly moving a box. Same-location choices excluded from manual
results and same-location scan remains a no-op. Validate exact QR
identity, household and expected kind; stale search cannot select.
Keep fixed destination, original version, idempotency and explicit
move confirmation. Location-first retains destination for subsequent
boxes. Existing routes and local draft.31/shared 0021/auth 0003/
hosted draft.8 unchanged; no dependency or migration.
Vue regressions authored; CI and device acceptance pending.


## 2026-12-08 — Searchable legacy Add items to box (#111)

Use reusable LocalCataloguePicker over LocalRecordPicker: cached initial
choices only, authorized paged server search by name/UPC/category,
exact scanned barcode match; clear prior selection on query, stale
reads ignored, unique exact match selects, duplicates require choice,
foreign/mismatched responses fail closed. Shared QR/barcode modal and
client-side WASM decoder; box QR cannot identify newly counted stock,
use existing-stock transfer instead. Contextual New item reuses receipt-
backed LocalPackingItemCreate, prefill scanned code and lock it, verify
creation response body and household. Quantity/notes retained; cancel
or review existing definitions never packs stock. Explicit separate
pack preserves original payload/key retry semantics. No contract,
schema, dependency, routes, deployment or GroundCore changes. Quick
Pack's existing catalogue/stock orchestration remains unchanged; next
slice its stock selection. CI and physical device acceptance pending.


## 2026-12-08 — Searchable Quick Pack stock source (#111)

Use LocalRecordPicker for actual positive placements, with quantity,
item/UPC, location/box and location note context; select stable
placement ID/version, not a catalogue item alone. Exclude destination.
Selected catalogue or authorized scanned source box limits server
reads. Existing scoped endpoints are paginated only: browse one page,
text search at most four pages per batch, navigate remaining real
source pages explicitly; no global search fallback or inferred total
matching count. Search product, barcode, location, box, notes; exact
product scan while box scoped stays in box and requires explicit stock
selection. Search change cancels prior selection, stale async batches
ignored, scoped row identity checked before display. Existing move
receipt/version/session/undo, quantity bounds and no implicit write
unchanged. No creation in move mode. UPC prefilled by scan locked in
shared Quick Pack create form. No API/schema/dependency changes;
server-side scoped query extension is a separate potential slice.
CI and device acceptance pending.


## 2026-12-08 — Static choices and photo privacy controls (#111)

Existing warranty editor and individual purchase terms already use
shared choice buttons and number steppers; purchase-to-policy record
selection is not implemented because its association contract is
still deferred. Do not introduce an inert selector or store a policy
in unrelated purchase metadata. Box relative size (six options) and
contents knowledge (five, including distinct not-assessed/unknown)
use wrapping shared buttons across full form width, preserve actual
nullable API values and existing receipt/version guards. Label size
(eight supported sizes) and orientation (two) use button groups,
keep same exact physical layout and explicit Print action. Photo
privacy uses the existing switch styling/native checkbox semantics,
household default and replacement visibility unchanged. Tests cover
pressed states, null vs explicit unknown, print size/no implicit print,
private upload and box replay. No contract/schema/dependency/deploy
changes. CI and actual responsive/device acceptance pending.


## 2026-12-08 — Searchable shared media picker (#111)

Retain the visual thumbnail grid because choosing a photograph depends
on appearance. A single editable title query debounces and supports
explicit search/clear and server paging. Existing authorized /media q
ranks all visible images; do not misrepresent it as a strict filter or
invent a filtered count. Clear returns to contextual name relevance,
matching room names first. Discard stale results, invalidate prior
choice on query edits, show loading/error/retry/expiry. No hidden
library copy, category silo, new permission or privacy change. Shared
room image cannot be private; selection is explicit with Save image.
Item/box attachment now selects a visible thumbnail then requires an
explicit Attach selected photo action, preserving original versioned
change path. Search, page, choice and cancellation do not write.
Existing uploads, system media, private visibility and room custom
image behavior unchanged. Tests authored; CI and device acceptance
pending. No contract/schema/dependency/deployment changes.


## 2026-12-08 — Shared controls source audit and acceptance (#111)

After #123, audit all modern Vue SFCs: no native select, radio or
number input remains; binary settings use switch semantics; integer
quantity/duration uses shared steppers; date, decimal amount, currency,
barcode, serial, names and file inputs retain their appropriate types.
Visual media grid is a deliberate image-selection exception. Tighten
LocalRecordPicker keyboard identity across asynchronous page replacement:
reset highlighted index when IDs/order or loading change; reject stale
IDs, close on disable and ignore IME composition. Enter still explicitly
searches during debounce. Exact monetary strings remain unchanged;
compact amount/currency fields, no inferred currency or rounding.
See UI-ACCEPTANCE.md for the source-audit scope, owner checklist and
unverified device gates. No schema/API/dependency/deploy change.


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


## 2026-12-09 — Usable purchase warranty flow

Owner requested faster delivery and fewer tiny warranty PRs. Combine
related backend/UI work into cohesive user-visible increments while
retaining spec-first, tests and data boundaries. Existing draft.32
purchase action stays open after saving purchase facts, refreshes
exact authoritative state, and offers searchable paged policy choice.
Contextual New policy uses the same Settings editor and receipt retry;
selection/creation does not associate until separate explicit save.
Historical terms and version-change warning, deliberate replacement
or clear, both server estimates in exact unit details. Changing input
hides stale estimate; unrelated purchase edits do not replace terms.
No new migration/API/dependency or deployment; Vue CI pending.
Actual dates and legacy review remain separate backlog, not a reason
to block broader functional development. No auto legacy conversion.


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
