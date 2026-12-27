# BoxTrack visual and interaction direction — owner feedback 2026-12-07

Phase 1a-2 (#202): the modern visible rename to Comb is complete; technical names and the legacy preview remain unchanged.

## Architecture — Phase 0a-5 (#185 complete on merge), 2026-12-13

`components/views/BoxView.vue` renders box details, activity, label/gallery/confirmation, movement, container forms and the box editor-only reference manager. `components/views/PackView.vue` renders the Pack toolbar, box list and existing quick-packing child. Separate fragment compositions preserve the shared Find/Pack search and result order, keyed child lifecycle, DOM markup, focus, copy and event payloads. Existing children and API calls are unchanged.

LocalInventoryView retains orchestration, including route resolution, search/barcode, preferences, packing continuation, movement, return context, and all live lock inputs. Per the revision to #185 after #206, the approximate 400-line target no longer applies to this parent. The redesign phases retire the orchestration they replace in #188 (Home/Find), #189 (scan), #190 (persisted packing), #191 (places), and #192 (items), reporting the parent line count in each phase. No temporary composables.

## Architecture — Phase 0a-4 (#185), 2026-12-13

`components/views/LocationsView.vue` composes the existing reference manager (location hierarchy, details, gallery, print and edit entry points) and both placement tasks. `components/views/ItemsView.vue` composes the existing catalogue/stock record manager and recorded-stock views. The existing shared reference manager, item-information, stock and placement components retain their form, focus, request-generation and unmount handling; no extra DOM wrapper is introduced. Box's editor-only reference manager and Pack remain in LocalInventoryView; production remains independent.

The parent still owns route resolution, manager instance keys, route-entry parameters, cross-workspace return context, shared lookups and the live navigation lock. Both views forward editing and completion events synchronously; scanPlacement stays in the parent, as do routeStore.isCurrent guards for exact location resolution. The stock-view and production precedence, route hashes, and Find/Items navigation highlights are unchanged. No new API calls or changes to record components.

## Architecture — Phase 0a-3 (#185), 2026-12-13

`LocalInventoryView.vue` remains the authenticated route orchestrator and chooses `components/views/SettingsView.vue` and `LabelsView.vue` from the accepted Pinia route, after existing route-error, household and other view guards. Settings composes the existing workspace-preferences and keyed warranty-policy components, using the accepted warranty route rather than a duplicate local route ref. Warranty sub-navigation retains the existing internal setRoute semantics; the Back, editing and expiry events return to the parent. Labels composes the existing QR lookup with unchanged record-opening events. Label preview and printing still belong to the shared record screens.

The preference cache, loading/saving/error state and API calls remain at authenticated scope because Find also consumes preferences and loads them on sign-in. The exact preference-saving and manager-editing flags still feed the route lock. Existing component-local async generation/unmount guards and the route-store invalidation path remain untouched; no new stores, API calls, CSS or UX changes.

## Architecture — Phase 0a-2 (#185), 2026-12-13

The authenticated `AppShell.vue` owns the persistent sidebar, responsive phone top brand and fixed bottom navigation, account slot and main content slot. The same navigation landmark and buttons serve both layouts; no duplicate mobile navigation. The existing BoxTrack brand is a real Home link on both layouts. The shell derives one active item from the Pinia accepted route: Home, barcode, stock views and production map to Find; box records and box tasks to Pack; location records and placement tasks to Locations; item and stock records to Items; warranty policies to Settings. No Home tab until #188.

`localRoutes.ts` is the sole URL grammar and builder. Empty hash, `#/` and `#/home` resolve to Home (canonical `#/home`), temporarily rendering the existing Find dashboard. All prior explicit links retain their grammar and hashes. The logo requests navigation through the route store's existing lock and history restoration path, not the unlocked internal `setRoute()`. A blocked logo click leaves the draft and accepted route intact and displays the existing notice. No API, persistence or authorization changes.

## Architecture — Phase 0a-1 (#185), 2026-12-12

Pinia owns accepted route/hash, browser history listeners, route request generation and the existing navigation lock predicate in stores/route.ts. LocalInventoryView supplies live workflow state and renders the accepted route, retaining household checks and existing API calls. localRoutes.ts remains unchanged; no vue-router, new Home route or visual changes in this slice. The following shell/Home work is separate.

The owner's two supplied concept boards, **BoxTrack — Scan. Place. Find.**
and **BoxTrack Inventory App Showcase**, are the visual target, not the
disposable proof-of-concept styling. The modern build was exercised on
the owner's Mac and the owner requested closer fidelity.

**2026-12-07 owner decision:** the revised interface still does not match
our original mockups. Continue functional development for now, return to
visual refinement later. This is a sequencing decision, not acceptance
of the current visual design. Do not describe it as final, and do not
let the current CSS become the design specification.

## Integrated Find visual review — 2026-12-09

Integrated application revision `f96e5260428cec2c558e2c5194dae83d3c8f056b`: [Python](https://github.com/2myca/HomeInventory/actions/runs/48363142395), [Vue](https://github.com/2myca/HomeInventory/actions/runs/48363142193) and [modern Mac runtime](https://github.com/2myca/HomeInventory/actions/runs/48363142945) all completed successfully. Job steps confirm Python inventory/migration/API tests, Vue generated types/typecheck/component tests/both builds and ARM/x64 real local runtime smoke; x64 alone executed and uploaded authenticated visual captures. Existing component tests cover QR modal cancel and focus restoration, explicit camera start, and custom/room/decorative photo precedence. These are component tests, not physical-device/browser-modal interaction tests.

Downloaded genuine synthetic-fixture artifact [16313653401](https://github.com/2myca/HomeInventory/actions/runs/48363142945/artifacts/16313653401), verified archive SHA-256 `878506eb60853e420bb6d9bc91ebe27c42194037f2b78f656c290c96120cc20f`, and compared all four captures against the repository showcase PNG (matching Git blob `ce803f3a204f534298334127c54afcb12563acf8`). Desktop 1440x900: proportionate sidebar, brand, 212px photographic hero, wide search, real workspace chips, three continuation/recent columns. Mobile 390x844 and scrolled 390x844: compact header, stacked cards, persistent bottom six-tab navigation, clear last card, no horizontal overflow; full-page 390x1474 capture places the fixed bar at its initial viewport position, not a layout defect. The mobile placeholder is clipped inside the search field. Only Storage/More and actual authorized fixture data are shown; no invented workspace, offline/sync badge or record imagery. The integrated storage-room photograph is visible. Hero outline is heavier than the mockup but visibly legible. No further wholesale redesign indicated.

Fresh audit: zero automated WCAG 2.0/2.1 A/AA violations in each viewport, 15.026:1 computed white text-to-opaque-halo contrast (2px stroke, stroke paint order). Both retain the incomplete color-contrast rule for h1 and subtitle on gradient/photo. Manual visual inspection finds visible separation on both tested backgrounds; not a complete WCAG conformance audit. Runtime checks verified keyboard account disclosure, Escape and focus restoration, visible account focus, accessible search/scan names, single nav landmark, active state and scroll/clearance. Full keyboard traversal and real browser scanner modal interaction are not established by the screenshot runner; no physical iOS/Android test performed.

Owner decision still required: explicitly accept deferring cold-session photograph precedence (generic artwork until existing authorized reads supply metadata; no new requests or persistent cache) or approve a separate functional scope. Also explicitly accept deferring outstanding manual/physical-device accessibility checks, or complete them: on iOS Safari and Android Chrome with the disposable fixture, confirm safe area and bottom tabs in portrait/landscape; focus search, type, dismiss keyboard and confirm no covered controls or jump; open scanner, check manual field and camera permission/cancel, focus return and dialog above navigation; keyboard Tab/Shift+Tab navigation and visible focus, Escape dismissal; check text legibility with device font scaling. Automated checks alone do not satisfy these limitations. Owner approval of visual direction is not acceptance of these deferrals.

Keep PR #129 draft until explicit owner decisions and any remaining gates are satisfied. The evidence-only follow-up commit does not change application source, API calls, permissions, data, gallery IDs, legacy preview, HA or GroundCore. No production deployment/migration. Owner alone squash-merges.

See [permanent integrated evidence](design/screenshots/f96e526/) and [the screenshot README](design/screenshots/README.md). Earlier pre-gallery descriptions below are historical.

## Action-colour alignment — 2026-12-09

The owner squash-merged #129 and explicitly approved separate cold-session
photograph work (#130) and deferring manual/device accessibility (#131).
Earlier pending acceptance wording is historical. Main push Python and
Vue passed at 62cbcbe4; all three checks passed on the final #129 head.

[Reference README](design/reference/README.md) governs action colour:
forest primary buttons (Save, Create, Sign in, ordinary actions); lime
only for explicit scan, placement and label-print actions. Shared
`.local-primary` and `.local-scan-action` classes use tokens for resting
and distinct darker hover states, preserving disabled and visible focus
behavior. Existing search/scan icons remain neutral forest icons; no
obsolete lime text-submit style. The visual runner checks computed
foreground, background, border and hover on sign-in, box detail
packing/print, and an unsaved Create box form, retaining actual screenshots
alongside Find. No invented actions or changed event handlers.

## Design tokens

The modern local-shell palette and geometry are defined in
[apps/web/src/tokens.css](../apps/web/src/tokens.css). The visual source of
truth for Find is the desktop screen at the top centre of
[BoxTrack Inventory App Showcase](design/reference/boxtrack-showcase.png),
not the prose in this document or the earlier dark-sidebar implementation.
Decorative imagery (hero, room gallery, generic card photographs) is allowed.
Do not fabricate inventory data, counts, history, or record photo associations.
Use [the screenshot runner](design/screenshots/README.md) to compare actual
desktop and mobile renders. Do not claim visual acceptance without captures.

## Responsive navigation — owner correction 2026-12-09

The six existing task destinations (Find, Locations, Pack, Labels, Items,
Settings) stay in the left sidebar above 700px. At 700px and below, keep
the brand and account control in the top header and place the same single
navigation landmark in a fixed bottom tab bar, with icon and label for each
destination and the existing active/disabled states. Reserve bottom content
space and respect available device safe-area insets; do not duplicate
navigation or change routes, permissions or action handlers. Native modal
dialogs stay above the bar. Real iOS/Android keyboard and safe-area behavior
still requires physical-device acceptance.

## Current design baseline

Warm ivory/off-white canvas and panels, near-black forest green text,
cream sidebar with pale sage selection, forest primary buttons and lime scan/place/print accents, generous but compact
rounded panels, simple consistent line icons and a recognizable cube
BoxTrack brand. Desktop keeps navigation visible beside the content;
small screens use the same six working destinations in the persistent
bottom navigation bar described above. Search is the central action with a wide rounded
search field. Storage workspace chip, clear content sections, explicit
contextual actions, approachable hierarchy and restrained typography.
Do not claim offline or sync readiness, show unavailable workspace
buttons, or present synthetic activity as real history.

This first styling pass uses a green gradient banner rather than the
photographic search hero, and a compact box grid and detail layout.
It is not a pixel-perfect reproduction, nor has the new styling been
visually verified on the owner's browser. Continue toward the supplied
boards, including photographic assets, actual location hierarchy/tree,
recent/resume cards from real history, details/contents/activity/location
tabs, small-screen task flows and label previews as the supporting data
and functionality become available. Do not hard-code fake recents,
unimplemented workspaces or photos in inventory records.

## Interaction feedback

- Box creation/general metadata edit does not ask if a physical QR label
  exists; omit qrStatus from the body and preserve existing stored status.
  Generating a QR code, printing it and confirming it physically attached
  are distinct actions. External-label association is a future reviewed
  workflow; no automatic labelled state.
- Persistent menu on Storage locations and Item catalogue; current
  destination visibly selected. Keep it visible but disable switching
  during an open write form (finish/cancel/review), so unresolved keys
  cannot be silently discarded.
- Say "Add items to box", "Move items", "Move box" and "Edit item details".
  Acquisition adds stock not already recorded; transfer conserves
  quantity. Editing shared item details uses existing catalogue version
  and does not modify stock. Quantity correction/disposal/placement
  metadata are separate future operations, not an implicit edit.
- Exact startup URL on its own line, no localhost alias or TLS bypass.

Keep existing legacy preview and API unchanged. Owner feedback on real
Mac browser precedes HA preview and remaining workflows.

## Preserve the original visual references for the later redesign

The supplied boards are visual concept images, not screenshots of the
running app. The original images were supplied in the owner's first Mac
feedback chat; they are not stored as image assets in this repository.
Use these notes to preserve intent, and reopen the actual boards for the
later visual fidelity pass rather than inventing a replacement design.

- **Inventory App Showcase**: warm off-white desktop, slim light sidebar
  with green active Find, wide photographic storage-room search hero and
  central rounded search field, compact workspace pills underneath;
  continuation cards with photos and three concise recent columns
  (locations, boxes, items). Workspace toggles are user choices. Tablet
  item detail has large real photo, thumbnail strip, capability chips,
  quantity/location/expiry/batch controls, contextual actions and tabs.
  Phone packing is camera-first with persistent active box, quick name/
  photo/UPC add, recent adds and keep-scanning action. Phone label screen
  has printer, size/orientation, real label preview and print action.
- **Scan. Place. Find.**: forest sidebar/lime selection on tablet, true
  location tree and right detail panel with Details/Contents/Activity/
  Location tabs. Phone relocation uses box-first and shelf-first scan
  sequences, large camera preview, step progress, destination breadcrumb,
  manual fallback and explicit confirmation. Shelf detail shows actual
  expected boxes and distinct physical confirmation vs last digital view;
  separate bulk placement and audit. Label previews have clear black QR,
  large box/shelf identifier and compact text, multiple media orientations.
- Both boards emphasize real imagery, information hierarchy, compact
  cards and task-first layouts, not a recolour of the disposable app.
  Use real available data; do not invent recents, photos, sync indicators,
  printer connectivity, or features merely to resemble the mockup.

The current forest/ivory/lime pass is a functional interim UI. Later
browser/device comparisons should assess layout, typography, photography,
information architecture and task flows against the boards, not merely
colour matching. Keep all currently working interactions and accessibility
when redesigning. Owner explicitly deferred the visual work for now.


## Item information page — explicit owner reference, 2026-12-07

Owner supplied a close-up of the tablet item-information mockup
(Homemade Tomato Sauce — 6 jars) and expressly asked that the eventual
item information page look like it. This is a separate design acceptance
requirement even though the broader visual redesign is deferred. Reopen
the original attachment at implementation time; image is in the chat,
not committed as a repository asset.

- Full information page, not the current catalogue edit form. Back to
  Items and overflow action at top; warm off-white canvas and rounded
  information panels, compact density.
- Responsive two-column tablet/desktop composition: large real item
  photo at left (image count overlay), four-thumbnail strip below.
  At right title with stock quantity and unit, followed by capability
  chips (Locatable, Perishable, Sellable, Traceable), description and
  batch context. On phone stack content without losing gallery/actions.
- Compact structured 2x2 field panel: quantity step controls and units,
  location with pin and drill-in, expiry/best-by date, batch/lot.
  Use actual typed fields and actual stock/lot context; an aggregate
  catalogue definition is not a unique stock lot or placement. Only
  supported capability chips/actions appear, no inferred expiry/lot.
- Equal prominent action cards with icon/text: Move, Consume, Allocate
  for Sale, Print Label. Show only working capabilities; don't implement
  quantity adjustment as a silent metadata edit or confuse consumption
  with transfer. Require existing permission/concurrency/receipt rules.
- Lower full-width tabs Notes & History (selected, green underline),
  Details, Linked, Images. Readable dated history rows and contextual
  Edit. No fabricated history, linked items, photos or fake buttons.
- The sample sauce, quantity, expiry and batch are illustrative only;
  never seed or hardcode this mockup as real inventory. When the item
  detail slice arrives, verify actual browser rendering against the
  attachment, preserve accessibility and include empty/loading/error
  and missing-media states.

The owner wants functional development to continue now. This specific
page layout must guide the item-information implementation rather than
being deferred into generic recolouring.

## Dashboard navigation correction — 2026-12-07

Owner supplied a fresh dashboard mockup crop and rejected the standalone
Find by QR button. Find is a search-first entry, with photographic hero,
workspace chips, continuation cards and three recent columns (locations,
boxes, items). Do not add a dashboard shortcut for each newly implemented
workflow. Desktop navigation order: Find, Locations, Pack, Labels, Items,
then Settings. Keep task actions contextual: QR lookup in Labels, placement
in Locations, packing/acquisition in Pack and box detail. Label previews
may remain in box/location details. Only working destinations are shown;
Settings, real recents/resume data, photographic assets and full visual
fidelity remain future work. The interim Find box list remains available;
this is not acceptance of the final dashboard design. The new reference
is a user attachment, not a committed image asset.


## Complete visual boards resupplied — 2026-12-07

Owner explicitly asked to remember both complete boards:
- **BoxTrack_ Scan, Place, Find(1).png**: left phone Move a Box (selected box,
  two-step progress, framed camera, destination breadcrumb, manual choice,
  explicit confirmation); middle phone Place Boxes Here (persistent
  destination, camera, keep scanning, recent results, Undo last, Done);
  right phone Shelf 3 (real shelf image, breadcrumb, expected boxes and
  per-box status, distinct last physically confirmed/last viewed,
  Place boxes here and Audit shelf); tablet Locations (expandable tree,
  selected node, box detail tabs Details/Contents/Activity/Location,
  chronological event distinctions); separate Niimbot label preview
  panel (box/shelf QR, size, horizontal/vertical, print).
- **BoxTrack Inventory App Showcase(2).png**: desktop Find (light sidebar,
  photo hero, search shortcut, workspace pills, continuation cards and
  three recent columns); phone Workspaces (individual preference
  switches); phone Packing Box 42 (persistent active box, camera/UPC/photo,
  quick name entry, recent additions, Undo, Keep Scanning); tablet item
  information (gallery, capability chips, quantity/location/expiry/lot,
  contextual action cards, history/details/linked/images tabs); phone
  Print Label (printer selection/status, size chips, orientation, actual
  label preview and print action).

These are the authoritative visual references, including layout and
workflow context, not just palette suggestions. They are concept boards,
not evidence that offline, direct printer connectivity, UPC lookup,
undo, audit, media or history are implemented. Never fabricate those
states. Preserve distinctions between physical confirmation, viewing,
scanning and moving; implement reviewed safe operations behind the
design. The complete PNG attachments are in the owner chat; this file
records the screen inventory for future sessions. Reopen the original
boards for visual acceptance. No images have been committed to GitHub.

## Owner clarification — universal QR search

The owner rejected the standalone Find by QR button, not dashboard QR
search. Restore a compact QR icon INSIDE the universal search field, next
to the keyboard shortcut hint. Explicit tap opens the reusable scanner
immediately with manual fallback; authorized box/location results open
the corresponding record. This supersedes any earlier wording restricting
QR lookup to Labels. Labels remains the label management task; placement
remains in Locations. Command/Ctrl+K focuses the search field when present.
No scan-triggered writes or unsupported product barcode claims.

## Dashboard refinement priority — 2026-12-07

Owner requested actual Find dashboard refinement before continuing history.
Use the original desktop crop as reference: light sidebar, wide storage
hero, integrated QR/search/shortcut, horizontal workspace chips, three
continuation cards and three recent columns. Candidate uses a local SVG
illustration rather than a photo and icon panels rather than inventory
photos. Only Storage is working; other workspace chips are visibly marked
unavailable. Recents reflect actual opens in the current signed-in session,
not seeded examples or persistent history. Retain working box browse
below the dashboard. Settings and offline/sync status are not fabricated.
Browser visual comparison and remaining photographic fidelity outstanding.


## Owner dashboard and interaction corrections — 2026-12-07

- The owner rejected SVG hero imagery. Use a locally bundled generated
  photographic storage scene, not an SVG drawing or screenshot of UI.
  The initial compressed WebP is generated artwork (600x273) and is
  decorative; browser comparison and higher-resolution review remain.
- Find contains the hero/search controls, registry-driven workspace
  pills, continuation and recent panels. Remove the old All boxes grid
  and Add a box from Find; browse/create in Pack, find through search
  and access expected boxes through Locations.
- Workspace availability comes from a central registry, never an
  authorization decision. Future account preferences control enabled
  workspaces and their display order. As implementations become
  available, render from the registry, not manually authored chips.
- Recent activity and continuation must persist across sessions, scoped
  to the authenticated account and household, with live authorization on
  read and write. Do not store sensitive inventory in unscoped browser
  storage. Distinguish actual viewing, packing progress, modifications,
  scans and physical confirmations. Current session-only recents are
  interim and must be replaced by the persistent read/write slice.
- Generate a reusable local room image gallery: living room, primary
  bedroom, bedroom variants 1/2/3, kids' room variants 1/2/3, bathroom,
  ensuite, kitchen, pantry, storage room, basement, garage, office and
  laundry room. Images are decorative representations, never evidence
  of actual inventory. Choose a gallery image, upload a real custom
  image, or leave a location without an image; never infer a choice
  solely from a custom location name. Review media upload authorization,
  size limits, content validation, retention and migration before shipping.
- Modal standard: short focused interactions returning to the existing
  context (QR lookup, quick add, image picker, simple metadata, print
  setup, confirmation) use accessible dialogs where suitable. Long or
  multi-step tasks, rich details, hierarchy, packing and settings use
  pages or full-screen workflows. Avoid modal stacking. Native dialog
  semantics provide background inertness, Escape cancellation and focus
  restoration; close/unmount releases camera and ignores late results.
  Mobile sizing and hardware behavior require browser verification.

## 2026-12-07 — Personal workspace settings (review)

Dedicated Settings destination with registry-driven visibility switches.
Local draft.10 GET/POST workspace-preferences persists a closed personal
preference object in additive shared table 0010, scoped by authenticated
account and household with live local owner checks and exact Origin/CSRF
on writes. Storage is core and always visible; unavailable modules may
be hidden individually or globally but cannot be activated. Preferences
are not permissions. Last successful replacement wins; no local browser
storage, display-order editing or new module activation. New registry
entries appear by default unless hidden by upcoming preference.
CI and visual acceptance pending.

## 2026-12-07 — Representative location gallery (draft)

Local draft.12 adds separate versioned gallery GET/PATCH so existing
location wire contracts remain unchanged. Nullable stable image ID in
additive 0012, live ordinary inventory access and update permission,
strong If-Match, exact Origin/CSRF; no URL input or custom upload.
Image choice is explicit, independent of location name, and not proof
of actual room contents. Manifest has 16 room IDs; locally bundled
WebP assets are expected in apps/web/src/assets/rooms/. Missing assets
are shown as unavailable and cannot be newly selected. All sixteen generated WebP assets are now committed by the owner.
Selection/restore/clear regression added; corrected CI pending.
No production migration. CI and browser acceptance pending.

## 2026-12-08 — Custom location photo (review)

Local draft.13 and additive 0013: one custom JPEG or representative
room image or none. Explicit upload/replace/clear; selecting gallery or
none removes prior custom bytes in the same versioned transaction.
JPEG/PNG input only, 1 MiB, 12 MP, single frame, normalized to <=1280px
JPEG with original metadata discarded. Private deferred DB bytes, scoped
no-store read, live update permission and exact Origin/CSRF, strong
If-Match. Only custom upload gets a bounded 1.4 MB request limit.
No public media URL, original upload, external image service or offline
storage. Deletion is logical removal from current DB; backups may retain
older bytes. Legacy media migration, larger phone photo preprocessing,
HEIC, item photos, backup retention and real-device acceptance remain
separate. CI pending.

## 2026-12-08 — Dedicated item information (review)

Original Inventory App Showcase board reopened: tablet two-column
media/information, structured fields, contextual actions and lower tabs.
Local draft.14 implements exact-ID live authorized summary and paginated
placement context, using SQL aggregate across all recorded quantities.
Zero recorded quantity is not physical verification. Item definition is
not a lot or unique placement; transfers use the actual placement version
and existing protected workflow. Existing explicit edit actions remain.
No schema migration or hosted endpoint changes. Missing image state is
explicit; do not invent stock unit, expiry, lot, sales, consumption,
linked items or history. Only working actions and tabs shown. Item media
and real browser comparison remain next; original reference files are
not yet stored in Git. CI pending.

## 2026-12-08 — Private item photo gallery (review)

Local draft.15 and additive 0014. Four stable independently replaceable
photo slots, first occupied image by default, selected-image count and
thumbnail strip consistent with the item reference. Explicit upload,
replacement and removal; absent slots are not placeholder photographs.
Shared JPEG/PNG validation: 1 MiB input, 12 MP, 1280px JPEG output,
metadata stripped. Separate scoped table with composite catalogue FK,
forced PostgreSQL RLS and slot constraint; ordinary list/stock responses
exclude media. Local-only GET and versioned PATCH, live access/update,
Origin/CSRF and bounded body. Lock parent and increment catalogue version
in the same transaction; no stock mutation. Do not log image bytes.
Logical deletion from current data, not historical backups; migration
from preserved original archive, HEIC, larger-phone preprocessing,
additional images and browser acceptance are separate. CI pending.

## 2026-12-08 — Owner correction: shared media library and room relevance

Four thumbnails are presentation only; no photo count cap in live media
storage. A household-wide media library stores UUIDv7 images with title,
origin category (item/location/box), normalized JPEG and small thumbnail.
Resource links allow any image to be reused on any item, location or box.
Categories do not restrict reuse. Unlinking or replacement preserves the
asset and other associations. One picker across these contexts. Explicit
room hero selection; name/phrase/type relevance ranks representative
images (Garage, Bedroom etc.) without auto-assignment. Local draft.16,
additive 0015 backfills existing exact normalized image bytes and links;
old source storage retained pending verification, slot APIs deprecated.
No global photo count setting imposed. Permanent deletion, retention,
primary/reordering, large-phone preprocessing and HEIC deferred. CI and
visual/device acceptance pending. Resume fast packing after merge.

## 2026-12-08 — Owner correction: global and private media visibility

One logical library contains global system assets stored once, default
household uploads, and explicitly owner-private photographs. Category
records origin, never authorization or allowed reuse. System artwork
references are seeded once in additive 0015, with no household copies;
ordinary users cannot create system media. System-admin management must
use separate verified authorization. Private assets/links enforce
owner audience, including a composite database FK, account-scoped RLS
and explicit MariaDB predicates. Private changes do not leak shared
version/history or counts. Shared room hero rejects private media.
Gift/personal records must inherit their restricted ACL, not default to
household; these resource types and collaborator grants are not mounted.
One picker ranks all authorized system/household/own private entries by
location title/context, without automatic assignment. See MEDIA-LIBRARY.md
for future ACL/admin gates, compatibility and deletion policy. CI pending.

## 2026-12-08 — Continuous quick packing (local draft.17)

Persistent active box opens a dedicated packing screen with box number,
label and location. Server-paginated catalogue lookup includes unplaced
definitions, searches literal name/UPC/category (typed UPC, not camera
barcode decoding), and debounces input with explicit Search as fallback.
Explicit Add unrecorded stock vs Move existing stock; move lists exact
item placements and excludes zero stock and the destination box.
Quantity stepper, positive integer/available quantity validation and
optional acquisition notes. Uses existing authorized acquisition and
versioned transfer endpoints with one idempotency key per logical write;
uncertain writes freeze inputs and allow exact same-key retry only in the
safe window, otherwise review current inventory. Successful receipt shows
one transient confirmation and clears selection/quantity for the next item,
without leaving the packing screen. This is not persisted recent additions
or undo. Cancel pauses; Finish explicitly clears continuation; either exit
refreshes authoritative box contents. A failed finish blocks further edits
until review. Existing stock permissions, versions, counts and migration
unchanged. Hosted contract unchanged. CI and real-device acceptance pending.
Inline catalogue creation, photo capture/link during packing, persistent
session additions and safe undo remain separate increments. UPC/EAN camera
decoding remains backlogged; no fake camera or history controls.

## 2026-12-08 — Inline item creation and photos while packing

Quick packing can explicitly create a catalogue definition in a focused
modal without leaving the active box. Prefill from typed search; name,
optional UPC/category, no automatic creation from a failed search.
Creation uses the existing catalogue POST with a captured body and
idempotency key; ambiguous response locks the form and close action,
allows exact replay within the safe window or explicit review/search.
A confirmed receipt selects the returned definition but does not add
stock. The next stock action has a separate key and explicit quantity.
Cancelling packing after creation leaves the legitimate unplaced item;
never silently delete it. The parent refreshes catalogue name lookups.
The optional item photo panel reuses LocalMediaGallery (one authorized
system/household/private library; no separate packing photo store), with
explicit library link or upload and owner-private option. Block parent
packing controls while editing photos; no automatic photo or stock
submission. Media uncertainty uses existing refresh-before-edit flow.
This is not atomic create+photo+stock, and no new API or migration.
Existing JPEG/PNG size limit remains; native capture/resize and HEIC
are deferred. CI and device acceptance pending. Next: persistent packing
additions and safe undo design with actual receipt/version semantics.

## 2026-12-08 — Persistent personal packing additions (local draft.18)

Explicit active packing session token is optional on ordinary acquisition
and box-directed transfer, mandatory in quick packing and requires an
idempotency key. Fresh writes lock and validate the current account's
continuation and matching box inside the inventory transaction. Finish and
switch use the same row lock; a stale token cannot write to a different
session. Session ID is included in the receipt fingerprint only when
provided, preserving ordinary request compatibility. Exact authorized
same-key replay returns the original receipt even after finish, with no
new stock or history event. No session token on loose-location transfers.

Additive 0016 records one immutable personal packing addition in the same
transaction as stock, domain activity and creation receipt. Internal
before/after placement snapshots preserve source provenance and versions
for future undo design; read projection exposes only action ID, kind,
item ID/name snapshot, amount and server time. No session data in ordinary
shared activity. PostgreSQL account-scoped forced RLS; MariaDB explicit
account/household/session predicates. Current active session history only,
paginated newest first. Pause/reopen/sign-in restores it; finish or switch
hides prior session, not a stock reset. Retain historic rows pending an
explicit retention policy. History is confirmed historical actions, not
current contents or proof that an action remains reversible. No undo UI or
mutation yet; must verify live permissions, active session, exact current
source/destination versions and complete stock state before compensating;
partial transfer restoration, rollback, idempotency and conflict tests
required. Never reverse a historical receipt blindly. No production
migration or hosted contract changes. CI and browser acceptance pending.


## 2026-12-08 — Guarded packing undo (local draft.19)

Undo is an explicit confirmed correction of a single recorded action in
the current personal packing session. Requires live inventory update
permission and its own idempotency key. Within the inventory transaction,
lock the continuation and addition, then lock placement IDs in stable
order and compare complete current placement snapshots with the original
receipt, including version, quantity, destination and notes. Reject any
missing/changed placement, stale session or previously undone action.
Acquisition reversal removes only the exact unchanged placement created
by that acquisition; it does not delete the item definition or media.
Full transfer restores the original source placement/location/notes and
advances its version. Split transfer restores the exact remaining source
quantity and removes the unchanged split destination. Quantity conserved
for transfers. Original snapshots remain immutable; additive 0017 adds a
nullable reversal timestamp. Reversal, stock, domain activity and new
receipt commit together. Replay with the same key returns the original
response, including after finish; a different key cannot reverse twice.
No arbitrary stock deletion route or permission expansion. No physical
movement is inferred; user confirms physical reconciliation. UI shows
persisted undone status; uncertain writes reuse exact key or review
current inventory, and conflicts block until review. Strict comparison
may reject an earlier action even after a later action was undone
(versions never roll back); do not weaken this for convenience.
History retention remains a separate policy. Both-engine, HTTP and Vue
regressions added; CI and actual device acceptance pending. No hosted
activation, production migration or GroundCore changes.

## 2026-12-08 — Native phone capture and bounded local photo preparation

Ordinary media upload/replace, the shared room hero and quick packing's
existing media gallery offer separate JPEG/PNG file selection and native
camera input (`capture="environment"`, a browser hint, not guaranteed
hardware access). No camera stream or new permission request beyond the
native file chooser. Explicit Upload/Replace remains necessary; capture
alone does not write inventory or media. Input accepts at most 25 MiB.
Use browser decoding with source orientation, check decoded dimensions
<=60 MP, preserve aspect ratio without upscaling and render a fresh
white canvas within 1280px. Encode JPEG at bounded quality attempts
until <=1 MiB, then base64 the prepared still image; do not send original
file bytes or source metadata. Release the bitmap/object URL and canvas.
Decoder memory may be allocated before dimension validation. A missing
or failing decoder/encoder or unsupported format reports a retryable
local error, not an uncertain write. File choice is retained during
preparation failure. Existing server limits (1 MiB, 12 MP, single frame)
and independent JPEG normalization remain authoritative. Existing
resource versions, permission checks, private/household selection and
shared-room restriction remain unchanged; no schema or API change.
No HEIC decoder, animation support, external converter, automatic
stock action or production data change. Physical iOS/Android camera
selection, format, EXIF orientation, memory behavior and accessibility
require real-device acceptance. Vue regressions use mocked browser
primitives; no real-device test or local CI result claimed.

## 2026-12-08 — Ordinary item activity (local draft.20)

Local-only GET /groups/{groupId}/catalogue-items/{itemId}/activity
requires live authenticated local access and a current catalogue record.
Missing/foreign item is 404. Existing strict UUIDv7/query guards and
no-store envelope apply. Use existing ordinary activity rows, scoped
explicitly to the household (and PostgreSQL RLS). Catalogue subjects
allow created and metadata_changed. Placement subjects match the
recorded itemId in controlled event details and allow move or
contents_changed with acquire/undo_acquire/undo_transfer only. Match
the recorded ID, not current placement rows, so undo/deleted placements
retain historical events. Newest server time/id first, bounded SQL page
and count. Project exactly kind and occurredAt; stock events map to
stock_added, stock_moved, stock_addition_undone or stock_move_undone.
No actor/event/placement identifiers, quantities, location names,
free text, raw details, private media, personal session receipts or
inferred whole-box moves. Unknown kinds/operations are excluded.
No history backfill, mutation or new table. Ordinary compensation is
already a shared stock event, not a disclosure of the personal session.

The existing item information page adds on-demand Notes & history
alongside Stock & locations and Details, with actual timestamps in
device-local format, bounded paging, refresh, empty/error/retry and
session expiry. No invented item notes or history. The selected stock
tab remains the initial view; visual redesign is still deferred.
Both-engine tests exercise actual create/transfer/undo, scope and
paging; real local HTTP tests exercise minimized contract, historical
removed placement references, excluded unrelated/unknown events and
private media; Vue tests exercise on-demand paging and retry. CI pending,
no local/device acceptance. History retention, actor visibility and
JSON predicate performance/indexing remain review gates. No changes
to hosted routes, production deployment, migrations or GroundCore.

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

## 2026-12-08 — Item detail visibility regression

Owner's real browser showed a blank item detail with navigation and
footer still visible, despite green #95 component/runtime checks.
LocalItemInformation.vue contained an unconditional nested native
HTML template after #92 modal conversion. Its contents are not
painted, although programmatic DOM children can be connected and
text/query assertions succeed. Remove the wrapper; keep normal
content and conditional Vue blocks, modal context and route behavior.
Minimal Chromium DOM reproduction verified zero height inside template
versus 37 px after moving heading outside. This is not an application
browser smoke run. Added component regression verifies no native
template, visible connected heading, stock rows and direct-link
reload with modal open/close. New CI and owner acceptance pending.

## 2026-12-08 — Exact selected stock read and shareable detail

Local draft.24 adds GET /groups/{groupId}/placements/{placementId},
authorized local-only, single detail envelope using existing
SearchMatch (ordinary catalogue item, placement, nullable container
and effectiveLocationId). No paging or query parameters, strict
UUIDv7 validation, live access, no-store and existing error protocol.
Explicit group predicate and same-group item and container joins in
one statement, both MariaDB and PostgreSQL. No additional asset,
purchase or private metadata; no schema changes, hosted route or
writes. Missing or inaccessible returns ordinary minimized 404.
UI route #/groups/{groupId}/items/{itemId}/stock/{placementId}
addresses a selected placement independently of catalogue page
contents. Exact read verifies the group, item, placement and box
context before displaying quantity/location, notes and available
existing actions. Zero is recorded quantity, not physical
confirmation; absent location stays unknown. Parent catalogue total
is not the quantity of selected stock. Return to all stock restores
item URL. Refresh after an existing move or metadata edit re-reads
the exact record, does not follow a replacement or infer a split
destination. Missing/mismatched placement shows error and no
actionable fallback. Existing asset/purchase and move modals
unchanged; their action-specific URLs and entry from other views
are next slice. New both-engine, local HTTP and Vue regression
tests authored; CI pending. Owner real-browser acceptance pending.

## 2026-12-08 — Shareable selected-stock actions

Canonical selected-stock route now accepts optional /move, /asset
and /purchase suffix only. Direct entry reads the exact authorized
placement with the existing draft.24 endpoint, verifies identity
and quantity, and opens the corresponding existing modal once.
Move requires positive quantity; individual asset and purchase
require exactly one unit; purchase still requires explicit asset
tracking before a purchase can be saved. Missing/mismatched or
ineligible record returns to the selected stock address with error.
No fallback to another placement, implicit action, draft values,
credentials, retry keys or session transfer. Normal catalogue
and stock buttons set the same URL, restore original context on
close/save/review, and preserve version checks and guarded dismissal.
Box/Find movement also uses the canonical link, returns to its
originating view; direct link exits to selected stock. Normal
rendered-row moves retain the original version for conflict checks.
Asset and purchase detail responses verify placement ID. No new
API, dependency or migration. Tests cover strict grammar, login,
outside-page selection, no implicit mutation, guarded history,
zero/multi-unit eligibility, mismatched identity and return context.
CI pending; real-browser acceptance outstanding. Remaining
create/search/settings and functional entry contexts still need
review; shared workspace architecture unchanged.

## 2026-12-08 — Shareable standalone creation forms

Canonical household-scoped /boxes/new, /locations/new and /items/new
open the existing blank standalone forms over their parent workspace.
Direct entry after sign-in and refresh creates a fresh form, not
a restored draft. No names, parent IDs, UPCs, submit commands,
credentials or replay keys in links. Ordinary Add buttons publish
the same route. Explicit submit only; all prior validation, live
authorization and uncertain-create retry guards remain. Cancel or
explicit review returns to the originating workspace. Successful
box creation opens the new authoritative box; location and item
creation refresh their lists. Item definition creation never creates
stock. Quick Pack inline definition creation is a distinct contextual
workflow and unchanged. Delayed box browse cannot reopen a form
after navigation. No schema/API/dependency change. Regression tests
cover grammar, authentication, blank reload, draft exclusion,
guarded navigation, no writes on entry and exact retry keys.
CI pending, real-browser acceptance outstanding. Search terms
remain absent from URLs pending owner's privacy decision.

## 2026-12-08 — Shareable detail sections and scanner entry

The ordinary box and catalogue URLs remain canonical for default
contents/stock. Item /history and /details and box /activity identify
existing read-only sections, using exact scoped records. Selecting a
tab changes URL; direct links and refresh restore the section.
Contextual item edit returns to its originating tab; box edit/move
from Activity retains the tab and re-reads current record on save.
Direct action links use default context. Quick Pack remains separate.
Find and Pack support household-scoped /find/scan and /pack/scan.
A copied scanner link opens blank QR lookup without auto-starting
camera; recipient explicitly starts camera or enters a code.
Ordinary user-click scanner auto-start remains unchanged. Cancel
returns to parent and preserves existing in-memory search; valid
lookup opens authorized record, Pack still restricts to boxes.
No search/scan values or drafts in URL, no automatic writes.
Settings and Labels retain their existing workspace routes; inline
controls are contextual. Search query sharing awaits owner decision.
New tests cover strict route grammar, direct sections, visible DOM,
refresh/history, modal return, login, scanner entry and no camera
auto-start or stock writes, foreign household rejection. CI pending.
No API, schema or dependency change. Actual browser/device acceptance
outstanding. Next: item and box page visual refinement.

## 2026-12-08 — Reference-driven item and selected stock layout

Reopened original BoxTrack Inventory App Showcase owner image with
tablet sauce mockup. Refine existing detail toward large real photo
and thumbnail strip left, compact heading, classification/location
chips, description, 2x2 field panel and eligible action cards right.
Catalogue overview reports aggregate quantity, stock records,
category, UPC and list of stock locations. Selected placement title
uses exact current quantity (no fallback to aggregate), with location,
explicit catalogue total, UPC and stock notes. Eligible Move, Open box,
Individual asset, Purchase & warranty use existing actions and routes.
Photos are shared catalogue photos, not evidence of a unique asset.
Photo position/total overlay is actual page index; four visible
scrollable thumbnails, existing paging and unlimited attachments.
No fabricated units/expiry/batch/sales/linked data or inactive buttons;
no quantity stepper until actual quantity operations are implemented.
Compact read-only history/details tabs, default stock tab and visible
return-to-all-stock control retain URL behavior and modal context.
Container-width layout stacks at narrow widths; no external images,
fonts or dependencies. Gallery controls remain accessible; no fake
Images/Linked tabs. New regressions cover distinct quantities, actual
fields/actions, modal return and no writes on entry; CI pending.
Full real-browser visual comparison not yet done. Box detail next.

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

Find artwork may reuse already-authorized gallery responses in a bounded,
revision-checked, in-memory cache scoped to the authenticated shell. Nothing is
persisted or fetched by the dashboard. A fresh session or missing/ambiguous
association uses explicitly decorative fallback art; actual recent views and
inventory counts still come from the existing APIs. Do not infer a room from a
record name or an incomplete/multi-room placement list.

## 2026-12-09 — Gallery recovery and actual render review (#129)

The owner approved the Find visual direction, with persistent mobile bottom navigation. The 59183c2 CI artifact (run 48352484529, artifact 16309065629) was opened at desktop/mobile and scrolled sizes against the actual showcase; all three workflows passed. Text is legible in those captures, but the stronger halo and axe's unresolved gradient contrast require manual acceptance. The 15 prepared native 1536x1024 decorative WebPs are external and not yet installed; only laundry-room remains to generate. Preserve the exact IDs, existing gallery precedence and no-new-API boundary. After integration obtain fresh screenshots and audit; see design handoff. No new production code or behavior changes in this continuation.

## 2026-12-09 — Complete native room gallery integrated (#129)

All 16 existing room asset paths now contain individually generated, visually reviewed native 1536x1024 WebPs, each below 150000 bytes (2287852 bytes combined). The newly generated standalone laundry room completes the set. The two owner-supplied archives were checked against recorded SHA-256 digests and all 34 manifest entries verified. Shared images were byte-identical. All 16 replacement Git blob hashes were verified against the local bytes before integration. Decorative artwork only; no application logic, IDs, inventory, API calls, permissions or database changes. Earlier visual evidence is pre-gallery. Obtain fresh CI and fixture screenshots; manual accessibility and cold-session limitations remain.

## 2026-12-09 — Cold-session Find photograph precedence (#130, local draft.36)

Read-only GET /groups/{groupId}/find-artwork derives bounded targets from
the authenticated account's current recents (three items, one location)
and active packing box. Uses the shared media visibility predicates,
explicit household/owner audience, existing PostgreSQL RLS setting,
ranked per-kind thumbnail queries (not per-card gallery requests), no
full images or arbitrary caller-selected IDs. A box's actual room or
a recent item's complete positive stock in a single known effective
room permits explicitly selected gallery fallback; no name matching or
private room photo propagation. Location card may show its own authorized
custom photo. Live Find refreshes on mount/return and relevant record
changes; clears old previews before refresh, ignores late results,
matches ID/version, uses decorative fallback on missing/revoked/error.
No persistent browser cache, new dependencies, database or hosted changes.
Synthetic both-engine, local HTTP and Vue cold/warm regressions added;
CI pending. #131 physical/manual acceptance remains deferred.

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

## Brand foundation — Comb, 2026-12-13 (#200, #202 PR 1a-1)

Comb is the working display name; selected geometric brand board in `docs/design/reference/brand/`. Three pointy-top nested honeycomb cells represent storage places: honey top, pollen bottom-left and lime bottom-right, outlined in forest. The shell uses the bundled SVG mark and visible Fredoka wordmark as a single Home link, accessible as “Comb home”; the existing route lock, keyboard focus and mobile/desktop layout are unchanged. The HTML entry points use Comb titles, beeswax theme colour and the bundled SVG favicon. Both entry points import the official Fontsource weight CSS; the runtime smoke tests verify the emitted favicon and CSS-referenced WOFF2 assets on each build. Body remains Inter. Fredoka is reserved for headings/wordmark, with only the shell wordmark switched in this slice.

See [UI-CONTROL-STANDARDS.md](UI-CONTROL-STANDARDS.md) for the current action roles, accessibility rules and token test. Existing CSS names remain aliases; future action-colour adoption, headings, display-copy rename, character art, manifest/PNG icons and Home redesign are separate. Room photos, APIs and storage identifiers remain unchanged. Trademark clearance remains required before public/commercial release as recorded in #200. Phone/desktop synthetic header visual evidence is a CI/review gate; do not infer physical-device acceptance from unit tests.


## 2026-12-13 — Phase 1: Home and navigation (#188)

Home is a separate route and selected destination. Phone (up to 700px) has one persistent five-action navigation bar: Home, Find, raised lime Scan, Pack, More. More opens the shared BottomSheet with Locations, Items, Labels and Settings; its active route is represented by More while closed and the actual destination while open. Desktop uses one seven-destination sidebar. All navigation uses the route-store lock; the disabled state and explanatory notice use that same predicate, including DOM close-blocked dialogs. The logo still goes Home. Scan uses the existing scoped Find label lookup and camera auto-start, with exact product barcode handling; the universal resolver is deferred to #189. No new route grammar or API.

Home has forest Find, lime Scan and honey Pack actions, conditional continuation and real recents, plus enabled Pantry and Make & Sell shortcuts. Phone shows at most five recent rows initially; View all expands the same real records. Desktop has the shared search hero and three recent columns. No invented stats or empty cards; use the Comb mark, retain authorized room/record photos. Find is search-first, with no Home cards; focus on desktop arrival or explicit phone Find tap (preserve scanner focus restoration). Existing search results, URLs and domain writes remain unchanged. Recent activity orchestration lives in useHomeRecents for the authenticated session, independent of route mounting; HomeView owns presentation and artwork reads.


## Phase 1 polish (#213)

The desktop Home and Find search share one rounded, 3px semantic-primary focus-within ring; the inner input has no competing frame. Home shows one compact, mixed five-record list on both widths, with a type icon, name, optional existing authorized thumbnail, chevron and View all. The current recent-views response has no cross-kind timestamps; confirmed visits in the authenticated session are ordered newest first, with deterministic interleaving of unknown history while preserving each server-ranked queue. The cold-history cross-kind ordering requires a separately approved contract decision; no timestamp or history is fabricated. Keep packing and workspace behaviour, room art, route lock and navigation unchanged. CI captures the existing screenshots plus explicit phone viewport and bottom images and tests focus and physical bottom clearance.


## Phase 3a-1 — Packing screen and quick capture (#190)

| Area | Design |
|---|---|
| Header | Optional "Packing from {area}" chip (BottomSheet with a location SearchField), Pause |
| Active box | Number, label and recorded location; packing never changes the location |
| Contents | One row per item: 48 px photo thumbnail (or icon), name, ×total; honey edge and a pollen "New · add details" chip for items created in this session (opens the item's photos) |
| Live refresh | Polls about every 10 s while visible and on focus; a pollen "Updated" chip when someone else changed rows |
| Bottom bar | Thumb zone, sticky above the phone nav: Add item (honey, dark text), Scan (lime), Finish (forest) |
| Quick capture | BottomSheet: camera first → Skip photo → "What is it?" (stock rows, "add another", "+ New item" last; each row says what Save will do) → quantity → collapsed More details → Save |
| Feedback | Toast "Wool blanket → Box 43 · Undo"; a new save replaces the previous save toast; "This session" list (collapsed) keeps older Undo |

Phone captures (synthetic data) are in the existing find-dashboard-screenshots artifact: `find-pack-screen-mobile.png`, `find-pack-capture-mobile.png`.

### Phase 3a-2 packing flow (#190)

Grouped box contents have an accessible per-item action menu: Move to another
box, Set aside, and Details. Moves select one source placement and a destination
in a sheet. Done with this box opens a summary after finishing the continuation,
with Print label, Place it, Pack another box, and Done. While paused, a compact
Now packing bar sits above the phone navigation (with extra content clearance)
or at the top of desktop content. An unconfirmed save is recoverable on resume
using the original descriptor and safe retry window; other form locks remain.

### Phase 3b-2 multi-box packing (#190, #215 Amendment 3)

The packing header has a horizontal row of chips (number, short label,
item-kind count; active honey with dark text), plus an existing/new box
picker and an All open boxes sheet for overflow. State and presence are
separate: Empty, Packing, Open or Closed, then one name pill per person.
A Closed box may still have a packing pill. Save into it implicitly reopens
it. The capture Into row suggests the most recent open destination for the
selected category without changing the explicit add-vs-move decision.
Done closes the active box and retains the four-action summary; Finish
packing is separate and offers a checked Close these boxes? choice.


## Phase 4d — Home visual uplift (#227)

Home uses the shared shell for Find, Scan and Pack instead of duplicating its actions. The forest greeting shows the local time of day and only observed packing-session and top-level place counts; the empty version uses the same hello bee and offers Set up places and Start packing. The places grid/phone snap strip displays five top-level locations, descendant counts from the existing lookup, and the existing authorized preview or decorative matching system room art. Unknown rooms use a neutral place icon. Recents keep their prior five-record and View all ordering, with numbered honey box tiles, room/item art or lime icon tiles, and separate state/presence pills. Workspaces retain their preferences and destinations with tinted cards. The packed and empty Done sheets use the celebrate and pack WebP characters respectively; static confetti remains. No weekly or low-stock counts: no new production read, write or persistence contract. CI visual evidence uses disposable synthetic places and the existing screenshot artifact.


## Phase 5 — Find empty state (part of #192)

The blank Find workspace shows the approved decorative find bee, the hint “Type a name, scan a label, or paste a barcode.” and a lime Scan a code action using the same scanner as the shared search. Recently viewed reuses Home's mixed recent records, initially five with the existing View all disclosure, and Browse by place uses Home's top-level place cards and existing location routes. Both sections disappear when their data is absent. The scanner can overlay the blank landing; submitted queries, loading, barcode results, selected records and other workspaces retain the prior screen. The single hidden Find h1 remains in the shell. Home's welcome requires both successful recent activity and a completed, error-free locations lookup. No new search history or persistence. Grouped Find results and the item page redesign remain open in #192.
