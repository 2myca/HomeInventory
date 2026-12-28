# Modern BoxTrack — synthetic Mac preview

This is a **separate test application**, not an upgrade of the existing
Home Assistant add-on or the older read-only `dev.sh` preview.
It builds the modern Vue interface and the real local API, with MariaDB
inventory and credential schemas, secure cookie sign-in and ordinary
inventory read/write operations. No GroundCore account or HA connection.

## Readiness gate

Before recommending this command to the owner, verify the candidate's
**BoxTrack modern Mac runtime smoke** checks on both x86-64 and ARM64.
Linux container verification does not establish actual Docker Desktop,
macOS browser trust, responsive device or HA ingress compatibility.
The first owner run on Mac is still a synthetic acceptance test.

## Start (Docker Desktop running)

From the repository root, on a checkout containing the merged runtime:

```bash
bash modern-dev.sh
```

No host Node, Python or MariaDB required. Uses the Mac's Bash, OpenSSL
and curl, and a local Docker Desktop Compose v2 context. First start
builds the frontend/backend, creates a uniquely named project and
private test state, starts MariaDB, explicitly upgrades both schemas,
seeds three boxes (#42–44), locations, items and placements, and prompts
twice for a new **owner** password (15–128 characters). No preset password.
Keep it for later sign-in. The startup command checks actual HTTPS
readiness with the generated CA, never skips TLS validation.

Open **https://127.0.0.1:58443**. Fixed port 58443; if occupied, stop
the conflicting local service or report the conflict, do not publish
BoxTrack to your LAN. Do not use localhost, a different hostname or port.

### One-time certificate trust on the Mac

The script generates a dedicated test CA and a leaf certificate with
IP SAN 127.0.0.1. It discards the CA private key after signing and keeps
the leaf private key inside a private local state directory. No automatic
trust-store changes. The browser needs to trust the public CA certificate:

1. Open Keychain Access on the Mac and choose the **login** keychain.
   Import only `.local/boxtrack-modern/ca.crt` (Finder's Go to Folder
   or the absolute path printed by the script).
2. Open the imported "BoxTrack Mac Preview CA" certificate, expand
   Trust, and explicitly trust it for SSL (if the browser requires
   a different trust store, import the same CA there).
3. Close and reopen the browser if necessary. Check the exact HTTPS
   address and sign in with username `owner` and the chosen password.

Never accept a certificate warning or disable certificate validation.
Do not trust a CA sent by another person or import the private TLS key.
If the dedicated CA is not acceptable, stop here; no insecure fallback.
This CA is for this preview only; remove its trust when finished testing.
The leaf is valid 365 days; certificate expiry fails startup. Renewal
without losing the data is a future operator workflow; do not delete
the state directory to work around it.

## Test workflows

Search for "yellow" or "camping", open box #42, create and edit boxes,
add nested locations, define a catalogue item, pack newly counted
stock, move existing items to a shelf or another box, relocate the
whole box and check search results. No QR camera/printing, photos,
gift/private modes, stock disposal or offline queue yet. Use invented
inventory only. Existing HA data is never read or imported.

## Stop, resume and troubleshoot

```bash
bash modern-dev.sh down
bash modern-dev.sh
bash modern-dev.sh logs
bash modern-dev.sh status
bash modern-dev.sh reset-password
```

Stop retains the named test volume and private state. Restart reuses
the owner, sessions, sample inventory plus your edits, and number
high-water mark. Reset-password is interactive, revokes all preview
sessions, and does not change household identity. Status/reset require
the test database running. Build/migration occurs with the app stopped.
Do not run `docker compose down -v`, prune volumes, remove credentials,
delete the local CA, or point at another database. If a previously
initialized volume or secret is missing, the script refuses automatic
recreation. No silent reseed. If Docker was interrupted and a startup
lock remains, ensure no startup operation is still running before
removing only `.local/boxtrack-modern.lock`.

### After an update (#248)

Run `git pull` and `bash modern-dev.sh`, then reload the page.

| What | What the browser does |
| --- | --- |
| The page | Asks the server for it on every load and never keeps a copy, so a normal reload runs the new build. You don't need to empty the cache. |
| Scripts, styles, fonts, images and the barcode decoder | Kept for up to a year. Their names contain a content hash, so a changed file has a new name. |
| A tab that was already open | Keeps running the old build until you reload it. If it needs a file that is gone, it shows "Comb was updated." with a Reload button. It never reloads by itself, and it waits while a form is open or a change is being saved. |

The reasons are in the 2026-12-28 entry of [DECISIONS.md](DECISIONS.md).

## Boundaries and test evidence

- Unique Compose project name in Git-ignored `.local/boxtrack-modern`.
  Private directory mode 0700, container-readable individual mounted
  files, no secret build context, no root credential in app.
- Official MariaDB 11.4 with two separate databases/users (same isolated
  instance and volume); no published DB port, binds to shared loopback.
  Reuses Docker bridge and shared network namespace to avoid allocating
  another subnet. Host publishes only 127.0.0.1:58443. Other containers
  on the Docker bridge are not a hardened multi-tenant boundary;
  use a trusted local Docker daemon only. Hostname-scoped cookies are
  not port-scoped; do not run untrusted HTTPS apps on the same loopback
  host. No exposed HA/LAN/cloud runtime.
- Built-in Gunicorn 23 TLS, single synchronous worker, no forwarded-header
  trust. Non-root read-only application, temporary filesystem, no access
  log, strict same-origin and CSRF from existing local HTTP boundary.
  No automatic account creation on HTTP, token storage, or insecure cookie
  fallback. No production security/load claims. The one worker is
  suitable for isolated feedback, not HA performance qualification.
- CI drives the actual interactive script on Linux amd64 and arm64, checks
  built assets, CA-verified TLS, secure session, unauthenticated rejection,
  CSRF, real create/edit/pack/transfer/relocate, replay and persistence
  through a stop/start, and actual published ports. Actual macOS trust,
  Docker Desktop and browser testing are owner acceptance, not implied
  by CI. No deploy, migration, or production release approval.

## Troubleshooting provisioning after a healthy database

A healthy MariaDB container does not prove the application's two schema
credentials work over its shared TCP connection. A failed preparation now
reports a fixed stage and numeric MariaDB driver code when available,
without raw driver errors, SQL, URL or credentials. Only pre-migration
read-only transport probes retry transient 2002/2003/2006/2013 errors
(up to six attempts); authorization, missing schemas and migrations are
never automatically retried or repaired. To inspect an existing running
project with the built image, run `bash modern-dev.sh diagnose`. It
independently checks both databases and version-table presence, without
starting, rebuilding, migrating or modifying either schema. Share only
its sanitized output. Preserve the volume and private state together.
If connection probes pass but migration fails, report the exact migration
stage/code. No reset or credential changes without an established cause.

### Access denied for boxtrack_local@127.0.0.1 (1045)

The owner reported this during fresh MariaDB initialization on Mac. The
old startup depended on the official image sourcing a host-mounted shell
script; Docker Desktop file mode differences or interrupted initialization
can affect that step. The precise reason the original account failed is
not proven. First-start now explicitly configures a missing authentication
schema and loopback account using the isolated database administration
socket, after readiness. No existing account password is changed by the
normal startup command. If access is still denied, with the existing
isolated database running, explicitly run:

```bash
bash modern-dev.sh repair-auth
bash modern-dev.sh
```

Repair stops the app, uses the saved generated auth database credential
to align only boxtrack_local@127.0.0.1, grants access only to the auth
schema, and refuses to recreate a missing schema on an established
installation. The inventory account, owner password, sessions, tables,
volume and TLS files are unchanged. No secret is printed; no automatic
repair on established startup. Do not use on a production database.
If repair cannot authenticate to the administration socket, stop and
report its sanitized error. CI exercises a deliberately mismatched
credential and verifies owner/session/inventory persistence after repair.

### Password entry rejected during owner bootstrap

The owner password must be 15–128 characters (no composition rules,
no trimming) and confirmation must match. First-run password input and
password recovery now explain expected validation failures and offer up
to three attempts without rerunning migrations or writing an owner.
Cancel with Ctrl-C; after three invalid attempts rerun the same command.
Unexpected owner-creation failures report a separate sanitized stage.
Never send your password to a support chat. Do not delete the volume,
regenerate database credentials or run repair-auth for password input
errors. A failed owner creation does not require reseeding inventory.

### Confirmed Mac acceptance and first feedback

Owner confirmed startup and browser access at https://127.0.0.1:58443.
Use the printed exact URL (not localhost). After merging UI changes,
`git pull` then `bash modern-dev.sh` rebuilds the app without losing test
inventory. See [UI-DESIGN.md](UI-DESIGN.md) for initial feedback and design
baseline. No need to repair auth or delete state for a UI update.

## Confirmed Mac acceptance gotchas (PRs #59–61)

The owner successfully opened the modern application after two startup
issues. Do not treat green Linux ARM64/AMD64 CI as proof of Docker Desktop
behavior or actual browser fidelity.

| Observed issue | Resolution / guard |
| --- | --- |
| Image built and DB healthy, generic OperationalError | MariaDB log showed access denied for boxtrack_local@127.0.0.1. PR #60 explicitly provisions loopback auth account after readiness, adds sanitized diagnose and opt-in repair-auth. Exact original account mismatch cause not proven. |
| Owner bootstrap ValueError after password | Confirmed password below 15-character minimum. PR #61 gives fixed validation message and three prompt attempts. Do not request or log passwords. |
| HTTPS origin required at localhost:58443 | Use exactly https://127.0.0.1:58443/ (certificate IP SAN and configured origin); no localhost alias or forwarded-header/TLS bypass. Trust only this installation's generated public CA. |
| Gunicorn SSL HTTP_REQUEST / certificate unknown | HTTP sent to TLS port or client rejects cert. Check exact HTTPS URL and CA trust, not a database reset. |
| TypeScript TS2339 in LocalApp.test.ts | Vue Test Utils ID selector yields generic Element; narrow to HTMLInputElement before reading .value. Same frontend build failure blocks both Docker smoke jobs; do not remove typecheck/tests. |

Update after owner squash merge: `git pull`, then `bash modern-dev.sh`.
Existing owner, synthetic inventory, test volume and CA retained; no
reset or new password unless deliberately recovering. No real HA DB
connection. State directory and volume are a matched pair. Use diagnose
before repair; only run repair-auth for an actual auth DB account failure.
PR #61 revised frontend and both runtime checks green. Current design
still does not match mockups; owner deferred design pass, not approval.

### Phone photo preparation — synthetic acceptance

On the modern preview, use an invented JPEG/PNG over 1 MiB in an item,
box or room gallery. Choose the file, explicitly upload and inspect the
result; try an unsupported format or invalid image and verify retry
without an uncertain-write warning. The separate camera control is a
native file-input hint; a Mac browser may present a file picker. Do not
expose the loopback preview on the LAN to test a phone. Actual iOS/Android
camera behavior and orientation need an approved isolated device setup;
CI container smoke is not device acceptance. No production HA changes.

## Shareable navigation and Pack finder acceptance

After merging, use git pull and bash modern-dev.sh (existing volume
and CA unchanged). Open a box, copy its full URL, paste it in a second
browser tab, refresh and sign in if required. Repeat for Locations and
Items; try browser Back/Forward; during edit verify Back retains draft.
From Pack search for a box, use QR modal manual or camera selection,
reject a location QR, and open box without starting packing until
explicit action. Loopback links work only on that Mac; no remote/LAN
exposure or real HA access changes. Actual browser/phone acceptance
not yet performed.

## Contextual modal acceptance

After PR merge update with git pull and bash modern-dev.sh. Open a
box/item/location and invoke Edit, Move, Confirm location or Print QR
label. Parent and URL should remain; Escape/close cancels safe draft,
focus returns to invoking control if still mounted. Confirm and print
only explicitly. Test normal Save and stale-version review with two
browser tabs; unresolved action must not silently dismiss. Quick Pack
still a page. Try narrow browser window and system label preview;
actual print calibration requires device testing. No reset or real HA
connection. Owner's local acceptance results pending.

## Shareable packing and placement workflow acceptance

Open a box, copy its Packing link without starting a session, paste
into a second tab and refresh. Verify selected box is shown and no
session changes until Add items to box is explicitly chosen. Start
packing, copy task URL, try Back (guarded) then Cancel (returns to
parent box; saved stock and personal continuation remain). In Locations
open both placement orders, copy and reload each URL, verify no
selection or move until explicit action, Done returns to Locations.
No device acceptance yet; no real HA access or reset required.

## Contextual box action link acceptance

Open a box, invoke Edit details, Move box or Print QR label and copy
the URL. Open in a second tab; the same current box and modal should
appear without writing or printing. Cancel/Escape returns to the
parent box address. During an edit, Back must not abandon the draft.
For confirmation link, reopen and check the live status before
explicitly opening and submitting physical sighting; no sighting
from navigation. Foreign/invalid IDs fail. Existing test data/CA
remain; no real HA reset or device acceptance claimed.

## Location and catalogue action link acceptance

Open a location, Edit or Print QR label; copy action URL into another
tab, refresh/sign in and confirm correct detail and modal. Repeat for
catalogue Edit item details and Edit description & notes. Cancel or
save returns to parent detail for a direct link; when invoked from a
list or box, returns to that context. Confirm no writes or printing on
entry; stale edits require explicit review. After closing a linked
editor, browse another item and verify no unintended modal opens.
No local execution or real HA reset required.

## Blank item page regression retest

After the item-rendering fix is merged, run git pull and
bash modern-dev.sh from repo root, then reload the existing preview.
Open Items, select an item and verify heading, quantity, stock
locations and actions are actually visible; open and cancel its
editor, reload the detail URL, and repeat. The correction is frontend
only; retain existing data, volumes, owner and CA. Do not reset
inventory. If still blank, capture the URL fragment and browser
console error (omit credentials or sensitive record values).

## Selected stock link acceptance

After merge, git pull and bash modern-dev.sh. Recheck #96 item
visibility first. In Items select an item and View stock record
on a particular row; compare selected quantity and location to
that row, copy the URL, reopen in another tab and refresh.
Check another stock record and All stock locations. Try missing
placement ID; error must not open a different placement. Edit
or move via existing modal, verify refreshed exact record and
no accidental inventory write from a copied link. No reset needed.
Actual owner browser results remain outstanding.

## Stock action URL acceptance

After merge, git pull and bash modern-dev.sh. Recheck visible item
detail and exact stock record. Open Move items, Individual asset,
or Purchase & warranty from eligible stock; copy URL into a second
tab and confirm the correct record and modal without a write.
Cancel returns to selected stock for direct links; ordinary
list/box/Find entry returns to its original context. Back during
edit must not abandon the draft. Multi-unit asset/purchase link
and zero-quantity move link must show eligibility error, missing
ID must not substitute another record. Purchase still requires
explicit individual asset tracking. No reset or real HA change.

## Standalone creation link acceptance

After merge, git pull and bash modern-dev.sh. Open Add a box in
Pack, Add location in Locations, and Add catalogue item in Items.
Copy each action URL to another tab; verify a blank form and no
creation until explicit submission. Type a draft, try Back (guarded),
cancel to parent, and reopen the copied link (blank). After successful
box creation expect new box address; after location/item creation
expect refreshed list. In an uncertain creation, retry preserves
original action key and body. No reset or real HA deployment.

## Detail sections and scanner link acceptance

After merge, git pull and bash modern-dev.sh. Open an item and select
Notes & History or Details, then a box and select Activity. Copy URL
to another tab and refresh; current authorized section must remain.
Open and cancel Edit from a section; same tab returns. Default stock
or contents tab restores parent resource URL. Open QR scanner in
Find or Pack and copy link to another tab: the shared link must show
blank lookup, no automatic camera request. Start camera explicitly,
or paste code; Cancel returns to parent, valid lookup opens exact
record, Pack accepts box only. No reset or real HA deployment.

## Item detail visual acceptance

After merge, git pull and bash modern-dev.sh. Open an item with
photos and more than one stock record. Compare catalogue aggregate
to each exact selected quantity; check photo, thumbnail index,
location path, cards, notes/history and modal open/cancel. Copy
selected stock/action URL and reload. On a narrow browser width
the photo and field panel stack without horizontal page overflow;
thumbnail strip can scroll. Check a missing photo and missing stock
record, no fabricated fields or actions. Compare against original
tomato sauce reference. Browser/device acceptance outstanding;
no reset or real HA deployment.

## Box detail visual acceptance

After merge, git pull and bash modern-dev.sh with the existing preview
volume and CA. Open a box with a photo and multiple contents; compare
the number, expected location, label and contents knowledge to the
record. Verify recorded placement count is not presented as unit count.
Try an unlabelled or unknown-content box without a photograph. Check
responsive stacking, sidebar, contents row actions, shared photo gallery,
Edit/Move/Print modal links and physical confirmation status; no write
or printing on opening a link. Activity remains addressable and returns
to Details & contents. Verify actual browser visibility for both box and
item details. No reset, real HA deployment or device acceptance claimed.

### Box detail regression CI correction (PR #102)

All three initial jobs failed before execution at LocalApp.test.ts:1920
(TS2339): Vue Test Utils get() excludes exists() from its return type.
Use find().exists() for an existence assertion; get() throws for absent
nodes. Keep all checks and assertions. This is a test compilation fix,
not an HA or inventory migration issue. Replacement CI pending.

## Manufacturer warranty estimate acceptance

After merge, git pull and bash modern-dev.sh (keep existing state).
On a synthetic tracked individual asset, record purchase date 2024-02-29
and a one-year manufacturer term; save and reopen Purchase & warranty.
Expect estimated manufacturer expiry 2025-02-28, not verified coverage.
Change unsaved duration: previous estimate disappears. Clear purchase
date or both term fields, save/reopen: estimate is not calculable.
No policy extension, actual coverage status, inventory change or real
HA deployment. Browser acceptance and CI remain separate.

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

### PR #106 first-save version correction

Initial MariaDB/PostgreSQL persistence and local HTTP tests failed on
first-save version 3 instead of 2. The purchase lookup autoflushed the
new asset association before the explicit placement version increment.
A new asset cannot already have a purchase, so skip that lookup only
for the new identity. Existing-asset locking and purchase lookup remain.
Keep the original exact-version tests; strengthen rollback and readback.
Vue and both runtime smoke jobs passed on the initial head. Replacement
CI pending; no independent full database or browser execution.

## Identify-one Mac acceptance

After merge, use git pull and bash modern-dev.sh without resetting
state. On synthetic grouped stock (three units), open exact item,
choose Identify one item, verify before/remaining count and cancel
without a change. Reopen, enter serial/model and explicitly save.
Expect new unit link, quantity one, same location and total three;
all owned copies shows original two and individual one. Reload link,
enter purchase/warranty and confirm separate metadata. Verify old
packing undo refuses stale stock and gallery/browser acceptance.
No production cutover or legacy promotion.

## Named policy definitions (0021)

Additive disposable shared database migration only; git pull and bash
modern-dev.sh use explicit upgrade during local provisioning, retain
existing data and CA. No visible policy UI in this slice. Verify existing
purchase records and inventory totals unchanged; no production HA
migration or legacy mapping. Restore a verified backup if rollback is
needed. Both-engine CI and real browser acceptance remain separate.

## Warranty policy settings acceptance

After merge use git pull and bash modern-dev.sh without resetting data.
Open Settings → Household → Warranty policies. Add synthetic fixed
and double rules, with none/total/additional cap; open exact detail,
edit and reload the shareable link. Cancel without mutation and verify
existing purchase facts remain unchanged. No policy association or
eligibility in this slice. Real-browser and production acceptance separate.

## Shared control acceptance

After merge git pull and bash modern-dev.sh, retain disposable state.
Quick packing: type a name/UPC, choose directly from same field's
results, page, no match then New item, cancel or save and pack.
Check keyboard arrows/Enter/Escape, mobile touch and compact quantity
buttons; verify no change until explicit save and retry behavior.
Warranty settings: change fixed/double and cap using visible buttons,
check conditional duration and bounds. Actual scan support remains
#75/#111; real-browser/device acceptance outstanding.

## Scan-aware packing acceptance

After merge use git pull and bash modern-dev.sh without resetting data.
Open active packing box; use scan icon and manual code (including leading
zeros), confirm exact unique match or duplicates, unknown prefill.
In Move existing stock scan a different box QR, choose actual positive
stock, verify destination QR rejected, clear filter; no write until
explicit save. Verify actual camera QR and supported native barcode
formats on secure origins. Safari/other browsers without native
BarcodeDetector still require manual/keyboard-scanner entry until
software decoder lands; don't treat mocked native results as device proof.

## Universal Find barcode acceptance

After merge git pull and bash modern-dev.sh without resetting local data.
Use Find's scan icon, scan or paste a numeric code with leading zeros.
Verify exact positive stock and separate catalogue matches (including
unplaced and duplicate definitions); open a physical result, return
to exact results and reload the URL. Try an unknown code, explicit
New item, cancel or save and verify no inventory quantity is added.
Check known-code /new link only shows existing matches; foreign link
must not query another household. Pack top-level remains box QR only.
Native camera is still browser-dependent; manual fallback remains
until software decoder is verified. No production or device proof.

### Product barcode camera decoding (#234)

Run `bash modern-dev.sh` after updating, so the image is rebuilt with the new
policy, then reload the page.

| You see | Meaning |
| --- | --- |
| "Line the barcode up inside the box" | The decoder loaded. Aim a UPC or EAN at the lime guide; the overview still sees outside it. |
| "Two barcodes, aim at one" | Two distinct full codes are visible; move the camera so only one is read. |
| "Move closer" | The camera sees a barcode that is too small to read safely. Bring it closer until it fills about 30% of a portrait picture's width, or about a sixth of a landscape one. |
| "Short barcode: type it in instead." | The camera saw a UPC-E or EAN-8 (8 digits) and refused it, because part of a tilted long barcode can look the same. Type the digits or use a keyboard scanner. If the barcode has 12 or 13 digits, hold it straighter. |
| "Product barcode camera decoding is not available in this browser." that stays on screen | The decoder did not load. The browser console has one warning with the reason. Enter the code or use a keyboard scanner. If "Comb was updated." appears after you close the scanner, press Reload. |
| A console message about WebAssembly and Content Security Policy | An old page or image is still being served, or the browser is older than Safari 16.4, Chrome 97 or Firefox 102. Do not add `'unsafe-eval'`, even if the message names it. |

The exact policy and its reasons are in [HA-LOCAL-AUTH.md](HA-LOCAL-AUTH.md) and
[DECISIONS.md](DECISIONS.md). To run the browser check against a disposable
preview: `BOXTRACK_VISUAL_PASSWORD=… npm --prefix tools/visual run barcode`.

## Movement destination acceptance

After merge git pull and bash modern-dev.sh, retain existing disposable
data. Open a physical stock record, Move items, choose Another box;
type a title/number, select a result, change query and verify old selection
cannot submit. Scan source box (reject), then another box (select only).
Create a new box from the same selector, cancel then save; verify quantity
draft retained and no stock moved until explicit move, total unchanged.
Confirm previous packing, location and QR flows still work. Real camera
and mobile-browser acceptance remain separate.

## Searchable location acceptance

After merge git pull and bash modern-dev.sh, retain disposable data.
Create a box: search a location, select by name/path, or scan its QR.
Type unmatched text and verify save is refused until selecting or
clearing it. Leave location unassigned deliberately; no stock changes.
Move stock or a whole box: choose a destination by typed search,
browse/paging, QR, including records outside cached results. Reject
current location and wrong/foreign label; no movement until save.
Check existing two-order scan-placement fixed destination and retry.
Contextual location creation and full hierarchy search are not in this
slice. Real browser/device acceptance remains outstanding.


## Contextual location creation acceptance

From Create box or Move items/box, type a missing location and use
+ New location; cancel and confirm the draft remains. Create a top-level
or nested location by explicit parent choice (search or QR), verify the
returned location is selected and no box or stock change occurs until
the separate save. Standalone Locations uses the same form. Exercise
lost response/retry with identical body/key on synthetic fixtures;
review existing records after uncertain creation. Real browser,
keyboard/touch and camera acceptance are separate from CI.


## Searchable scan-placement acceptance

Open both existing placement URLs. Search box number/title, page
results, scan a box or location with the picker icon, reject foreign
or wrong labels. Select a location outside the initial cached list.
Create a new destination if needed, confirm only the location was
created, then explicitly move. Location-first retains destination for
another existing box. No same-location move or sighting. Verify
keyboard, touch, camera and fixed confirmation target separately on
the owner's browser; CI is not physical-device acceptance.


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


## Current interaction acceptance (after #123)

Use [UI-ACCEPTANCE.md](UI-ACCEPTANCE.md) for the current selector,
barcode, photo and exact-unit checklist. The historical Test workflows
section above predates camera and photo support; it does not describe
the present UI. Keep the Mac preview bound to 127.0.0.1. Responsive
viewport testing on the Mac is useful but is not physical iOS/Android
camera acceptance. Do not expose the preview to the LAN or bypass TLS
to test a phone; use a separately reviewed trusted HTTPS environment.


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

After successful measured smoke CI, from the repository root:

```bash
bash modern-dev.sh down
bash modern-dev.sh --measured
```

Choose a distinct synthetic owner password when prompted. Import ONLY
`.local/boxtrack-measured/ca.crt` into the Mac/browser trust store as
described above. Open https://127.0.0.1:58443; the sign-in and account
header identify the synthetic measured preview. Use invented data only.
Browser cookies share the fixed origin; sign out before switching previews.
Stop with `bash modern-dev.sh --measured down`; restart preserves the
separate measured fixture and edits. No auto trust, no volume deletion,
no external DB URL, no import or migration of any HA data. Do not
use this command to activate measured inventory in an existing install.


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
