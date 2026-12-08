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
