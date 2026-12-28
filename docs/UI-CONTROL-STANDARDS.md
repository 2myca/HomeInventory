# BoxTrack interaction and form-control standards

Owner direction, 2026-12-08. Applies to all modern BoxTrack workspaces,
desktop/tablet/mobile, new screens and touched existing screens.
Use shared Vue controls and tokens; do not create divergent controls
for the same interaction. Track rollout in #111; scanning in #75.

## Control choice

| Data/interaction | Standard |
| --- | --- |
| Independent true/false setting | Labeled on/off switch; native checkbox semantics with role=switch, shared local-switch styling |
| Small fixed mutually exclusive choices | Visible button-style toggles, selected state unmistakable and announced; conditional fields directly below |
| User-created record (room, box, product, stock, policy) | One editable searchable dropdown/combobox with directly selectable results |
| Quantity or integer duration | Compact editable number between minus and plus controls, practical starting width grows for actual digits |
| Codes, exact money, identifiers, dates | Preserve representation; no integer coercion of barcode/serial, no floating point money; use suitable constrained input |

Do not represent a task or irreversible action as an on/off switch.
For optional/unknown or three-state values use explicit choices, not a
misleading boolean. Large genuinely static lists may use searchable
selection where buttons are impractical; document the reason. Do not
turn a destructive confirmation into a toggle. Avoid giant full-width
quantity inputs and duplicate search/filter controls.

## Record selector

One field is both input and selected display. Typing filters its own
dropdown, not a second dropdown; clicking a result directly selects the
stable authorized record ID. Results show disambiguating context (box
number/path, barcode/category, stock quantity/location), not raw IDs.
Opening the dropdown allows browsing; search results can page and must
not assume the client has all records. Show loading, empty, error and
retry states, ignore outdated async results. Clear or change selection
explicitly; changing query invalidates incompatible selection. Keyboard
arrow/Enter/Escape and touch supported, visible focus, labeled controls,
comfortable 44px target size. No implicit save from selection or scan.

When no match exists, show + New item/box/location as appropriate inside
the same control. Use contextual existing creation form with prefilled
query or scanned code; confirm real save, then select returned record
and restore parent draft. Cancel/retry must preserve existing idempotency
and version safeguards. Never offer creation where semantics forbid it
(e.g. a move of existing stock cannot silently invent stock). Existing
matches may also permit deliberate creation when duplicates are valid.
Access checks enforced server-side. Do not turn search into authorization.

### Shared SearchField (phase 0b-2, #186)

Use `components/ui/SearchField.vue` for searchable record fields.
`LocalRecordPicker` is a compatibility re-export, not a second implementation.
Results must overlay surrounding content; never expand the form's layout.
Anchor the desktop popover to the input row, flip above when below is
insufficient and above has more room, and scroll within the overlay.
At 700px and below, keep the overlay full input-row width and below the
input, limited by the visual viewport (including the on-screen keyboard).
Do not use a bottom sheet or move focus away from the editable input.
Keep loading, no-match, retry, pagination and contextual creation inside
the overlay. Use ARIA combobox/listbox/option semantics, a stable list ID,
aria-expanded, aria-controls and aria-activedescendant; support arrows,
Home/End while open, Enter and Escape. Escape closes without clearing
the query, matching the existing picker contract. Preserve domain-level
request invalidation, debounce, scope validation and selection safeguards.
Find dashboard and stock search migrate separately in #188.
Toast announcements use a persistent visually hidden polite live region,
independent of the conditional visible notification.

## Scan-aware selector and search

All box/catalogue/item/stock lookup controls should expose a common
scan icon; same typing/manual fallback. Use locally decoded QR and
UPC/EAN (see #75), preserve leading zeros. Distinguish product codes
from canonical scoped BoxTrack QR. Exact unique authorized match can
select; ambiguous matches remain a list. For stock, scanning a box QR
narrows to actual authorized positive placements in that box, with
visible removable scope and pagination; never search all products as
a substitute or automatically choose one arbitrary stock row. Exclude
destination or otherwise invalid stock for current operation. Exact
item QR may select a specific item once such scoped identity exists.
Current QR labels represent boxes and locations only; no invented
item label format. Unknown codes can offer explicit creation when valid
and prefill the code, never auto-add. No arbitrary URL navigation,
camera frame upload or external product lookup without approval.
Keep camera in contextual modal, stop after a result/cancel/navigation,
deny inaccessible/foreign resources, preserve existing QR compatibility,
test real encoded fixtures and actual devices.

## First implementation and rollout

Shared LocalChoiceButtons, LocalNumberStepper, LocalRecordPicker and
local-switch styling. First use: warranty policy and purchase duration
choices, packing action and quantities, movement quantity, workspace
settings, quick packing catalogue selector. Existing backend search
is reused in quick packing, with debounced typing, direct result
selection, paging and explicit contextual New item. This first slice
does not implement camera scanning or migrate all other selectors.
Next: scan-aware lookup contract and decoder (#75/#111), integrate
quick packing and Find, then remaining box/location/stock/policy
selectors, static choices, switches and numeric fields. Audit old
forms rather than silently claiming rollout complete. Preserve the
existing HA-local app/data, shared domain and exact routes.

## Review gate

Every touched form review checks appropriate control type, one input
per selection, no duplicate filters, keyboard/touch and responsive
layout, correct selected identity, disabled/pending state, validation
bounds, no mutation on navigation/search, explicit save and safe retry.
Add component/interaction regressions and server tests when contract
changes. Real browser/device acceptance remains separate from CI.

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


## 2026-12-08 — Shared product barcode software decoder (#75)

Owner moved #75 forward. Candidate zxing-wasm 3.1.8 from the active
ZXing-C++ WASM wrapper, not the older JavaScript port. barcode-detector
uses the same reader plus a browser API shim; direct reader avoids that
extra abstraction and allows our existing camera lifecycle. Keep jsQR
for typed BoxTrack QR; lazy reader for product-enabled contexts only.
The wrapper is MIT, upstream ZXing-C++ Apache-2.0 (writer uses Zint,
BSD-3-Clause). Use matching local Vite WASM asset, never CDN. Native
BarcodeDetector optional fallback on initialization failure. UPC-A/E,
EAN-8/13 checksum, numeric Code128; preserve decoder text/leading zeros
and exact stored lookup. UPC-A vs zero-prefixed EAN-13 may be reported
by a decoder in a different valid symbology; no automatic alias or
catalogue mutation. Unknown codes explicit creation only; arbitrary
QR URLs/text ignored. Existing typed box/location contexts reject
product codes, because UPC does not identify a unique box or location.
No outbound product lookup. Real encoded pixel tests, CI dependency/
lock evidence, same-origin build and actual iOS/Android/Desktop
camera acceptance required. Local npm DNS EAI_AGAIN; no fabricated
package lock. No schema, API, hosted or deployment changes.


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


## #122 CI correction — 2026-12-08

Initial head 6bd7dff30f4570359c1cfaa916ff3f5e20dd357d: Mac runtime
passed; Vue dependency installation, decoder integrity, generated types
and typecheck passed; 166/167 tests passed. LocalLabelLookup.test.ts
still tried to set the two removed native selects. Exercise actual
accessible size/orientation buttons and pressed state, retaining all
40 × 70 mm dimensions, identical QR path, no implicit print, blocked
popup and no printed-event assertions. No production source change.
Replacement CI pending; browser/device acceptance remains open.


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

## 2026-12-13 — Comb colour roles (#200, #202 PR 1a-1)

This is the current brand standard and supersedes older BoxTrack action-colour guidance where it differs. Existing controls retain their aliases and behaviour in this foundation PR; task-specific Pack/create and other action migration belongs to later approved UI slices.

| Semantic token | Hex | Role | Foreground |
| --- | --- | --- | --- |
| `--color-ink` | #1B2A1F | Body text and icons | — |
| `--color-primary` | #1F4A2E | Find, navigation, primary buttons | White |
| `--color-scan` | #C9ED61 | Scan and Place | Ink or forest |
| `--color-pack` | #F2A33A | Pack and create | Ink |
| `--color-celebrate` | #FFD45C | Highlights, celebration, chips | Ink |
| `--color-surface` | #FBF5E6 | Page background | Ink or secondary |
| `--color-card` | #FFFFFF | Cards and sheets | Ink or secondary |
| `--color-danger` | #A33B32 | Destructive actions only | White |
| `--color-secondary` | #66705F | Secondary text | On surface/card |
| `--color-border` | #E8E3D9 | Warm neutral borders | Not text |
| `--color-surface-muted` | #F3F0E9 | Muted surfaces | Dark text |
| `--color-nav-active` | #E4ECCF | Active navigation tint | Dark text |

Light accents (lime, honey, pollen) always carry dark text; never use them as text or thin lines on light backgrounds. Honey and pollen never mean danger. Each action retains its colour everywhere: Find = forest, Scan/Place = lime, Pack/create = honey. Use danger red only for destructive actions. Do not rely on colour alone to communicate state. No cardboard-box hero imagery; existing room photos remain unchanged. Character art is for empty states, success, onboarding and gentle errors, never dense lists or destructive confirmations; motion must respect prefers-reduced-motion. Dark mode is deferred; semantic roles remain stable.

WCAG AA normal-text threshold is 4.5:1. `apps/web/src/tokens.test.ts` reads the CSS and checks ink on surface/card, white on primary, ink on scan/pack/celebrate, primary on scan, secondary on surface/card and white on danger. Existing muted and danger values already pass (4.77:1 on beeswax and 6.50:1 for white on danger); no adjustment required. Automated token contrast is not a full screen accessibility audit.

## 2026-12-13 — Shared overlay, feedback and row actions (#186, 0b-1)

- **BottomSheet:** Use for short contextual choices and quick edits that should preserve the current page. Native modal dialog is centred on desktop and becomes a safe-area-aware sheet at the existing 700px phone breakpoint. Provide a title or external labelledby ID. Own the open prop and set it false on close; keep closeBlocked true during unresolved writes, including retries. Use a dedicated route/page for lengthy, multi-step or deep-linkable workflows rather than stacking sheets or pushing inline panels down. Keep a visible close control; swiping is optional, never the only dismissal method.
- **Toast:** Use useToastStore().show({ message, action, timeout }) for completed quick actions. Write short past-tense copy (e.g. “Box moved.”), never “successfully”. Offer Undo for reversible quick actions, with a real callback that performs the authorized reversal; no fake Undo or optimistic completion claims. Keep critical errors or irreversible confirmations in the relevant workflow. Only one toast is displayed at a time; the host queues, dismisses and pauses on hover/focus. `persistent` and `hold` are for app-level notices that must wait for a safe moment, such as the reload prompt (#248), not for completed actions; a timed toast always goes first. Keep copy meaningful without colour or icons.
- **ActionMenu:** Give each row one primary action and place secondary actions in the named ellipsis menu. Use a contextual accessible label, e.g. “More actions for Box 42”. Keep destructive actions explicitly labelled with danger styling only; require confirmation where the operation warrants it. Disabled actions cannot be selected. Desktop uses an anchored menu; phones use the same actions in BottomSheet. Preserve arrow, Home/End and Escape navigation and focus return. Use semantic colour tokens, 44px touch targets and visible focus indicators.

No existing screens or pickers migrate in 0b-1. Browser/device visual and assistive-technology acceptance remains separate from component tests.


## Phase 1 — Home actions and phone bottom bar (#188)

Use semantic roles: Find = color-primary with white text; Scan/Place = color-scan with dark ink; Pack = color-pack with dark ink. Three Home actions occupy one row and are at least 88px tall. All navigation and other controls have 44px minimum targets and visible focus. No decorative motion without reduced-motion support. A single responsive navigation landmark exposes five phone actions (Home, Find, Scan, Pack, More) or seven desktop destinations. More uses BottomSheet and identifies the active hidden destination when opened. Disabled state and notice must come from the route-store navigation lock; never introduce a second list of locked states. No Home placeholder cards; only real continuation, recent records and enabled workspace shortcuts.


## Phase 3a-1 — Quick capture rules (#190)

1. **Explicit rows, no hidden defaults.** A search that could add or move offers separate rows; each row's detail line states its effect ("Moves it from there into this box", "Adds a new one to this box", "Creates the item, then adds it to this box"). Nothing is selected until the user taps a row, including after a scan.
2. **"+ New item: {typed}" is always last** and appears only when text is typed.
3. **Ordering hints never change writes.** A context such as the packing area may reorder rows; it must not add, remove or re-map a row's write.
4. **Camera first, skippable in one tap.** Use `accept="image/*" capture="environment"`; open it from the user's tap (touch devices only); resize on the device before any upload; on decode failure say so and continue without a photo.
5. **One key per logical write.** Create and stock writes are separate keys; an uncertain write freezes inputs and offers only the exact same-key retry or review. The sheet cannot be closed while a write is pending.
6. **Undo in the toast** uses the guarded endpoint; a refusal says "Changed by someone else. Can't undo." and refreshes.
7. **Thumb zone.** The primary page actions sit in a sticky bottom bar (52 px targets) above the phone navigation; toasts sit above that bar.

### Packing row actions and continuation (#190, 3a-2)
Use the shared ActionMenu with "More actions for {item}" and BottomSheet for
single-placement selection and destination SearchField. A quantity stepper
must be bounded by the selected placement. Outbound ordinary transfers show
confirmation without a misleading Undo. The Done-with-box sheet displays the
recorded location and confirmed counts, then routes to existing print, place,
or next-box flows. The Now packing bar is visible outside the packing screen;
on phones reserve space above the navigation and for the content below it.
Allow packing navigation without abandoning the exact saved retry request.

### Multi-box packing chips (Phase 3b-2)

Use a button per open box with aria-pressed for the selected destination
and a readable number, label and itemKinds count. Keep the selected chip
honey with dark ink; allow horizontal overflow inside the row (not the
page), and a shared BottomSheet listing all open boxes. The state chip
(Empty / Packing / Open / Closed) and individual person-name pills are
read-only text, not controls; do not concatenate names into the state.
Show Closed and presence simultaneously when applicable. Batch-read
visible rows, not one request per row; never infer presence from the
versioned box record.
