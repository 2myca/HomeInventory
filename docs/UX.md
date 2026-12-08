# BoxTrack — UI / UX Design

## Guiding principles

**Find it. Pack it. Label it.** A task-first modern application, not a dashboard. Universal search is always available, workspace selection is optional, and fast actions remain in context. Show compact, readable cards and real item images where available; do not force statistics screens or a mode picker on every launch.

## Navigation

Desktop: unobtrusive sidebar with Find, Locations, Scan/Pack, Labels, Items, optional workspace links and Settings. Mobile: few primary tabs and a persistent Scan action. Tablet: larger panes for browsing locations alongside item/box detail. Deep links open the addressed item or location directly with authorization.

Workspace configuration allows users to enable/disable Storage, Pantry, Belongings, Crafts, Make & Sell, Garden, Camping/RV, Digital and Presents. Workspaces are views and task defaults, not data silos or access controls. Show only authorized data in the global search.

## Adaptive item detail

Read typed capability metadata and permitted server actions, then show relevant fields:
- Food: stock lots, expiry, quantity/units, Use, Give away, Spoiled, Spilled, Transfer, Cook/Produce.
- Durable asset: purchase, warranty, serial, photos, Move, Lend, Return, List for sale.
- Craft supply: attributes such as filament type/colour or yarn lot, stock level, project use, scrap and reorder.
- Plant: variety, location, growing stage, harvest and care history.
- Digital: licence entitlements, seats, renewal and subscription details.
- Gift: private idea/order/shipping/hiding/wrapping/recipient/attribution workflow, never mixed into ordinary search for unauthorized users.

Server remains the final authority on actions; client manifests are not security controls.

## Core interaction flows

```mermaid
flowchart TD
  A[Open BoxTrack] --> B[Universal Find]
  A --> C[Scan]
  B --> D[Item or box detail]
  C --> E{Code type?}
  E -->|Box QR| F[Open box or use as source]
  E -->|Shelf QR| G[Open shelf or set destination]
  E -->|UPC/EAN| H[Identify product]
  F --> I[Add contents / change location / print]
  G --> J[Scan boxes in bulk / audit]
  H --> K[Quick add to active destination]
```

### Packing

Select box once, keep camera active for rapid photo/UPC scanning or item-name entry; offer an Undo; defer category/warranty/expiry metadata until later.

### Precise placement

Show breadcrumb e.g. Storage Locker A / Shelving Unit 2 / Shelf 3 / Box 42. Allow text-only description when granular structure is not worth creating. Scan Box then Shelf **or** Shelf then Box. Shelf-first mode supports scanning multiple boxes in sequence. A scan alone does not imply confirmed physical placement unless explicit placement/audit action is completed.

### Labels

Finish pack -> auto-generate editable human summary -> show real-size preview -> print to remembered printer/roll preset. Support reprint and stale-summary indication.

### Presents privacy

Presents entry point may use a quiet/private appearance; avoid gift-related banners, history, recents, autocomplete or notifications visible to the intended recipient. Require appropriate authorization even on shared tablets.

## Visual direction

Refined consumer-app visual design: warm neutral surfaces, restrained evergreen accent, clean typography, full-width mobile interactions and high contrast for scanning. Mockups are illustrative, not implementation or binding API specs.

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
