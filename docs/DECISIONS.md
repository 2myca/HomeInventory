# BoxTrack — Decisions

## 2027-01-02 — The PM agent may route issues; workers may only suggest (owner decision)

The PM agent sits outside the workers, so it may choose the worker for a `status:ready` issue that has no `worker:*` label. A worker never decides routing from inside its own session. It may suggest another worker, and the owner or the Architect must agree before the issue moves. This replaces the rule in `docs/ARCHITECTURE.md` §8 that a model never decides routing. Only the owner or the Architect adds `status:ready`.

Workers and architects stay in their own project. The GroundCore architect doesn't change AI-PM-Engine, for example. They may request a change in another repo, and only the owner can approve an exception.

§8 now also records cross-review: Claude reviews ChatGPT's work and ChatGPT reviews Claude's. `high-stakes` needs both on the same commit. `review:codex` replaces `review:second`.

## 2026-12-12 — Phase 0a-1: Pinia route state (#185)

Adopt Pinia 3.0.4, exactly pinned and compatible with the existing Vue 3.5 line. Library-first evaluation: MIT licence; official Vue ecosystem store, active upstream maintenance and published security policy (3.0.x remains supported); small, tree-shakable client state library with no new network or persistence requirement. Upstream lists no published advisories at review; this is not a transitive dependency audit. Actual application bundle impact is unmeasured until CI build output is available. The maintained 3.x line avoids the additional explicit devtools peer setup of 4.x for this minimal extraction. References: [package](https://www.npmjs.com/package/pinia/v/3.0.4), [releases](https://github.com/vuejs/pinia/releases), [security policy](https://github.com/vuejs/pinia/security), [installation](https://pinia.vuejs.org/getting-started.html).

Keep localRoutes.ts as the only parser and hash builder; vue-router is deferred because a catch-all wrapper would add risk and dependency overhead without replacing that grammar. Reconsider only if route-level lazy loading is required. Keep household authorization checks, browser history behavior, invalidation, write protection, and all API calls unchanged. The store is in-memory and scoped to the app; listeners and callbacks are removed at authenticated view teardown. No persisted drafts, Home route, shell split, API or visual changes in this slice.

## 2026-12-07 — Minimized local box activity (review)

Expose existing box lifecycle history only as bounded kind/time projection under live local owner access. No raw details, actor IDs, placement history, scan/view telemetry or hosted route. No synthetic legacy events. Contextual Activity panel; broader history and retention review remain separate.

## 2026-12-07 — Persistent personal recents (review)

Use separate bounded recent-view references, three per kind/account/household, with server order and live record projection. Local owner lock serializes writes and checks membership; no view in ordinary mutation history and no browser storage. Additive shared schema with forced PostgreSQL household RLS; local routes only. Count-based retention, no expiry timer; account removal/reset and user clearing remain release review items. CI pending.

## 2026-12-07 — Photographic Find, focused modal and persistent recents requirement (review)

Owner rejected SVG hero; bundle generated photograph locally. Keep box browse/create in Pack and QR search in a native modal from Find. Registry describes workspace implementation availability, not permissions; enabled preferences remain next. Persistent account/household-scoped recents and packing resume are required, not session-only lists. Generated reusable room gallery plus custom location images requires separate media contract. No new API or schema in this visual slice.

## 2026-12-07 — Direct expected boxes and universal QR search (review)

Local draft.7 adds paginated direct-location boxes and minimized current physical confirmation using existing scoped reads. No descendant/loose stock aggregation or raw history. Owner clarified Find QR must be an icon inside the universal search bar, not removed; explicit activation opens shared scanner and resolves authorized box/location directly. Labels and placement remain contextual. CI pending.

## 2026-12-07 — Task navigation and bounded location hierarchy (review)

Owner rejected standalone dashboard QR action. Move lookup to Labels and placement to Locations; align working nav order with mockup. Use bounded location records for hierarchy and metadata detail; mark missing/cyclic paths. Expected boxes and confirmation need a separate location-scoped read contract; no unbounded box joins or inferred empty contents.

## 2026-12-07 — Two-order placement (review)

Compose typed QR lookup and existing versioned relocation form. Manual search/selection fallback; location-first retains destination for successive explicit moves. Same location is not a move or sighting. Conflict review exits to fresh inventory; no implicit retry, scan event or new API.

## 2026-12-07 — One-shot local camera lookup (review)

Use pinned jsQR 1.4.0 for cross-browser local decoding rather than relying on native BarcodeDetector support. Explicit camera start, canonical codes only, one result then stop, manual fallback. No audio, upload, telemetry, automatic movement or sighting. Physical device acceptance remains outstanding.

## 2026-12-07 — Browser label printing (review)

Reuse the existing typed QR and render physical media dimensions in mm. Default 50x30 landscape; per-preview selection, no persisted printer settings. Separate blank print window contains only the selected label; no status mutation or printer success inference. Actual B1 driver sizing and scanning remain owner acceptance gates. See SCANNING-LABELS.md.

## 2026-12-06 — Shared read routes with local protocol adapter (review)

Reuse the six existing inventory routes and service; explicitly inject protocol and authentication. Hosted adapter retains official GroundCore helpers, HA-local uses separate cookie contract with shared domain schema references and no platform runtime package. Live owner/group policy every request. Isolated dual-MariaDB composition only; writes, HA ingress and UI remain separate. See INVENTORY-HTTP.md.

## 2026-12-06 — Operator-only HA-local recovery (proposed for review)

Explicit interactive password reset targets verified local account UUIDv7, preserves identity and enablement, replaces salted hash and revokes all sessions in one owner-locked transaction. No network reset, budget bypass, default account or email workflow. Status exposes only non-secret operator fields. Self-service password change and multi-account administration separate. See HA-LOCAL-AUTH.md.

## 2026-12-06 — Isolated HA-local HTTP auth (proposed for review)

Reuse Flask/Werkzeug cookie/request helpers and durable local MariaDB fixed-window budget (5 attempts/60s before KDF, installation-wide, no untrusted IP buckets). Exact configured HTTPS origin and X-CSRF on all POST, host-only Secure/HttpOnly/Strict cookie, no CORS or forwarded-header trust. Dedicated-origin test composition only; shared HA ingress, edge/resource limits, recovery and actual deployment remain gates. See HA-LOCAL-AUTH.md.

## 2026-12-06 — Persistent HA-local sessions (proposed for review)

Use standard-library opaque random credentials stored only as SHA-256 digests, owner epoch and SQLAlchemy transactions in local-only MariaDB. Proposed 24h idle, 7d absolute, 20 active sessions. Revoke one/all; disable/enable invalidates all. No browser login until cookie, CSRF, throttling, recovery and ingress gates pass. See HA-LOCAL-AUTH.md.

## 2026-12-06 — First HA-local identity checkpoint (proposed for review)

Separate HA-only MariaDB credential database and independent Alembic lineage. Explicit one-time operator bootstrap of local owner and verified household ID; no default account, self-registration or GroundCore dependency. Reuse Werkzeug scrypt helpers and existing live policy interfaces. No network login until session, throttling, CSRF, recovery and ingress tests pass. See HA-LOCAL-AUTH.md.

## 2026-12-06 — Transactional ordinary activity and location confirmation (review)

Append minimal explicit activity in the mutation transaction; do not copy free text or invent import/replay history. A physical confirmation checks current location and version, advances version and records a server-timestamped sighting; relocation invalidates earlier sightings. Metadata and contents edits do not. No scan/view telemetry or public history until actor visibility and retention reviewed. See INVENTORY-ACTIVITY.md. No GroundCore outbox dependency for HA-local history.

## 2026-12-06 — Descriptive boxes and optional QR labels

User requested quick-packed, passed-on and stored-for containers with unknown or summarized contents, physical type, relative size, body/lid colours. Preserve internal number/UUID regardless of label printing. Add nullable descriptive metadata, user-reported QR/cataloguing status and independent container search. Custody note is not ownership/authorization. See DESCRIPTIVE-CONTAINERS.md. Photos/presets and actual UI pending.

## 2026-12-06 — Whole-container relocation (proposed for review)

Version the container and update its physical location atomically with retry receipt. Contents inherit its effective location without rewriting placements. Same destination is not a move; physical confirmation is a separate operation. Preserve printed number, identity and move status. Search exposes effectiveLocationId with container precedence. No deployed writes.

## 2026-12-06 — Counted-stock transfers (proposed for review)

Distinguish newly recorded stock (add) from transfer of existing quantity (update). Full transfer keeps placement ID, partial splits into distinct placement; no implicit merge/delete, total preserved. Require placement version and shared idempotency. Destination is one box or loose physical location. See PACKING.md for scope and deferred workflows.

## 2026-12-05 — Printed container number allocation (proposed for review)

One monotonic per-household sequence, explicit trusted initialization from verified historical next number (legacy box_number_seq AUTO_INCREMENT) or 1 only for a verified new household. Never infer historical floor from remaining boxes; use existing max only as an additional lower bound. Number and receipt commit together. No user-chosen number or renumbering. See CONTAINER-NUMBERS.md.

## 2026-12-05 — Versioned metadata updates (proposed for review)

Locations and catalogue definitions start at version 1; every accepted PATCH advances it, including no-op updates. Use SQLAlchemy ORM version tracking and toolkit If-Match (428/412), not bulk SQL updates. Rename only for locations; partial catalogue metadata with nullable clears. Old create receipts preserve their original version-1 snapshot. No public writes or deployment changes.

## 2026-12-05 — First inventory write contract (approved in #36)

Create locations and catalogue definitions before box allocation or stock movement. Server-owned UUIDv7 and household, closed input bodies, approved `boxtrack.inventory.add` checked live. Reuse toolkit Idempotency-Key (offline required, clients always send); scoped transactional 24-hour replay is approved. No duplicate-name/UPC constraint. Conditional updates need versioned read results and a reviewed migration before adding If-Match operations. See [INVENTORY-WRITES.md](INVENTORY-WRITES.md). No write activation.

## 2026-12-05 — Explicit cloud household selection

GroundCore #142 reviewed contract: use required groupId path selection on all six cloud reads; no header or implicit group. Live area access plus enabled app required; 404 for denied area, 503 if Groups is unavailable. Do not ship Python auth on 0.7.2; wait for #144 fixes and released packages. No live activation. This supersedes the earlier unscoped paths. Owner requests PRs opened ready for review even while CI runs.

## 2026-12-05 — Shared persistence and library-first development

Owner approved #28 Q1–Q3 and directed one shared backend for MariaDB on-prem and PostgreSQL cloud (#30). Use established, supported open-source libraries: SQLAlchemy 2.x, Alembic, PyMySQL and Psycopg 3. Prefer small domain modules over custom frameworks; preserve regression tests. One migration lineage, explicit group predicates on both engines, PostgreSQL RLS in addition. New MariaDB database `boxtrack_inventory` is a proposed implementation detail; legacy HA remains untouched. Actual HTTPS origin remains unspecified. Claude Code owns GroundCore code; BoxTrack raises platform issues only.

## 2026-12-05 — Cloud service foundation

| Status | Direction | Rationale |
| --- | --- | --- |
| **Proposed implementation detail** | Dedicated non-root Python cloud service, internal smoke network, only liveness until real auth | Prove the isolation boundary without using HA or development authentication |
| **Approved (#28)** | PostgreSQL role/schema `boxtrack_inventory`, Redis user `boxtrack_inventory`, contributor `boxtrackInventory`; separate platform networks | Matches GroundCore Step 12; cloud PostgreSQL approved; activation remains separate |
| **Pending** | Configure real HTTPS origin; verify staged registration CI; complete platform provisioning; implement auth and lifecycle events | Avoid broken platform startup, cross-household reads, or stalled platform export/delete jobs |

## 2026-12-04 — Staged GroundCore gateway routing

| Status | Direction | Rationale |
| --- | --- | --- |
| **Confirmed (issue #24 and prior cloud contract)** | Audience `homeInventory`, prefix `boxtrack`, API namespace `/api/boxtrack/v1` | Match approved app identity and generated cloud API |
| **Proposed implementation detail** | App-owned gateway JSON; six explicit cloud paths; future dedicated `boxtrack-cloud-api:8080` internal upstream | Avoid mounting or forwarding to existing HA and development services; minimize exposed paths |
| **Pending** | Actual HTTPS app origin, callback registration, service provisioning and live authorization tests | Do not activate registration or gateway traffic until the protected service is verified |

## 2026-12-02 — PostgreSQL evaluated for migration staging only

| Status | Direction | Rationale |
| --- | --- | --- |
| **Implemented proof; not final architecture** | Isolated PostgreSQL `boxtrack_migration` schema to test transactional archive import, media checksums, repeated-import behavior and household binding | Advances hosted import readiness without deciding production datastore or granting live user access |
| **Confirmed constraint** | Existing HA installation remains authoritative; no hosted cutover without independently restored SQL/media backup, secure household authorization, API privacy and target read-back | Record preservation is necessary but not equivalent to functional readiness |
| **Remaining decisions** | Media object storage, import approval roles and user-driven migration | Must be explicitly reviewed rather than assumed from a staging test |

---
# BoxTrack — Decisions

Updated 2026-11-24. Record new decisions newest first, including alternatives and affected documents. Distinguish user direction from proposed implementation detail.

## 2026-11-24 — Staged transition and household authorization

| Status | Decision / direction | Why |
| --- | --- | --- |
| **Confirmed** | Keep the existing Home Assistant app operational while gradually implementing the new interface and GroundCore integration | Protect existing users/data and permit iterative acceptance |
| **Confirmed** | Target standalone web, iOS, Android and tablet apps with offline storage; **not** a Home Assistant-only product | Mobile packing, scanning and disconnected locker use |
| **Confirmed** | GroundCore provides household, sharing and roles; ordinary inventory is household-owned | Simpler common inventory authorization than person-owned health records |
| **Confirmed** | Permissions distinguish general viewing, adding and updating | Household collaboration |
| **Confirmed** | Presents is privacy-sensitive, per-user or expressly shared, unlike regular household inventory | Surprises must be protected from recipients and some children |
| **Proposed** | GroundCore integration through versioned client packages and gateway APIs; isolate temporary legacy auth | Consistent platform contracts and incremental migration |

## 2026-11-24 — Inventory and workspaces

| Status | Decision / direction | Why |
| --- | --- | --- |
| **Confirmed** | One inventory engine; opt-in/out workspaces are views | Shared items and extensibility |
| **Confirmed** | UI is driven by item capabilities and contextual task | Different fields for food, gifts, tools, licences |
| **Confirmed** | Shelf/room/locker/bin/box codes can identify locations; scan box then shelf or shelf then boxes | Fast relocations and audits |
| **Confirmed** | Track scanned, digitally opened, last confirmed and moved separately | "Viewed" does not prove physical presence |
| **Confirmed** | Niimbot B1 printer, multiple label sizes and both orientations; readable English summary plus QR | Physical searching without a phone |
| **Confirmed** | Food/craft production uses shared transformations including leftovers and byproducts | One source of truth |
| **Proposed** | Opaque stable QR IDs and short HTTPS deep links | Long-lived labels without HA session or internal address leakage |
| **Proposed** | Server-owned declarative workspace manifests and typed action handlers | Safe extensibility without executing arbitrary rules |

## Pending decisions

- Exact household role matrix, household-member/guardian visibility rules for Presents, explicit sharing behavior and revocation.
- Standalone deployment path, migration mapping, image storage and cutover. Cloud PostgreSQL and on-prem MariaDB are approved.
- Native camera/UPC library and supported scanners/printer transport for B1.
- Gift giver attribution: labels such as "Santa" are fiction in the UI; restrictions and disclosures require careful product rules.
- Gift redemption/transfer after delivery: recipient can be given ownership explicitly without leaking the hidden pre-gift record.
- Offline privacy, key protection and sync strategy for private gifts.
- Square catalog/order/inventory mapping and reconciliation direction.
- API contract/spec ownership and build/publish versioning for BoxTrack.

Do not infer that a proposal is approved because it appears in a mockup.

## 2026-12-06 — Local creation transport and proposed HA Ingress identity

Mount only three creates in isolated local app, retaining trusted add policy
and existing transactional receipt logic. Local draft.2; hosted unchanged.
Owner proposed seamless HA authentication with optional extra BoxTrack
login. Record explicit provider choice and trusted ingress mapping for
review; no automatic owner mapping or fallback. See HA-LOCAL-AUTH.md.

## 2026-12-06 — Local conditional metadata editing

Expose only existing versioned metadata updates; reuse local mutation
request guards and shared application service. Single quoted If-Match,
428 missing, 412 stale; no replay key on PATCH. Keep location moves,
stock transfers and physical confirmation separate. No changes to
HA Ingress proposal, hosted spec or deployed runtime.

## 2026-12-06 — Local stock movement transport

Expose existing acquisition, transfer and relocation operations with
local draft.4, shared schemas and existing permission/version/replay
semantics. No stock merging or adjustment, scan-as-confirmation, new
persistence or provider-specific domain logic. Next typed frontend client.

## 2026-12-06 — Generated local frontend transport and early HA preview

Reuse pinned openapi-typescript/openapi-fetch; generate local inventory
and auth types separately from the disposable preview contract. No token
storage, cross-origin base or implicit retry. Bind group selection to
verified session and preserve pagination and original action keys/versions.
Propose opt-in synthetic HA preview with isolated data and trusted Ingress
before full cutover; see HA-PREVIEW.md. No deployment in this increment.

## 2026-12-06 — Separate authenticated Vue entry

Retain existing disposable preview entry, add modern dedicated-origin
build and local session shell using generated contracts. Paginate item
and descriptive-container searches independently; effective location
and explicit contents/QR states, never infer physical emptiness. Clear
workspace on session expiry; uncertain logout hides workspace until
session recheck. No deployed mount or write forms in this increment.

## 2026-12-07 — Modern descriptive container forms

Quick-add minimum optional fields, expandable physical detail, no QR or
itemization requirement. Conditional edit sends changed metadata only.
Explicit uncertain create retry uses same immutable request/key within
23h client window; stale/uncertain PATCH requires review. Memory-only
state, no offline queue; do not repeat unresolved actions after leaving.

## 2026-12-07 — Location and catalogue management

Paginated reference lists, optional parent on create, rename only on
location edit; item definition separate from stock acquisition. Preserve
UPC strings, null clearing and original metadata version. Keyed creates
retain the same request on uncertain retry, no offline persistence.
Display hierarchy paths without guessing missing parents. No runtime
or contract change.

## 2026-12-07 — Movement UI and Mac feedback milestone

Separate acquisition, transfer and whole-box relocation; explicit item,
quantity and destination. Preserve version/key on exact retry, require
review of stale/conflicting actions and read back current state. Owner
requests actual Mac testing before HA; next dedicated loopback HTTPS
Docker environment with real MariaDB and synthetic data, no legacy or
production DB connection.

## 2026-12-06 — Modern synthetic Mac feedback runtime (review)

Separate modern-dev.sh, real built UI and local API via direct Gunicorn
TLS, single worker, loopback-only published port 58443, unique Compose
project using shared bridge namespace and separate MariaDB schemas/users.
No external DB configuration; generated test CA (explicit trust only),
interactive password, one-time synthetic fixture and preserved volume.
Separate runtime CI on amd64/arm64, actual Mac acceptance by owner.
See MODERN-MAC.md. No production/HA deployment.

## 2026-12-06 — Actual Mac provisioning failure

PR #59 Linux smoke green on both architectures; owner Mac reported
OperationalError after healthy DB. Diagnose before claiming root cause.
Expose only fixed stage and numeric driver code, probe both schema users
independently, retry known transient connection failures before DDL only.
Preserve existing test state, no automatic grant/password changes, reseed
or migration retry. Mac acceptance remains blocked pending diagnostics.

## 2026-12-06 — Explicit synthetic authentication DB provisioning

Owner log identifies boxtrack_local@127.0.0.1 access denied, not a
network outage. Avoid reliance on Docker entrypoint sourcing a mounted
shell script. Explicit post-readiness first-start creates only missing
schema and loopback account. Optional operator repair aligns that account
with the saved preview credential; no owner password, inventory account,
volume or table reset. Existing startup does not rotate credentials.
Exact original failure cause not established; test mismatched credentials
and persistence before Mac retry.

## 2026-12-07 — Operator password entry feedback

Mac progressed beyond DB connection to owner bootstrap ValueError.
Keep password policy and no-echo terminal guard; distinguish expected
input validation from account creation and other failures. Three prompt
attempts only, never retry owner writes. Fixed messages only, no secrets.
Mac acceptance still required before next feature/HA work.

## 2026-12-07 — First Mac UI feedback

Owner confirmed password length and exact 127.0.0.1 URL resolved startup.
Defer physical QR status from general metadata forms; keep navigation
visible and highlight active section; distinguish add, move, shared item
edit. Make exact URL prominent. Adopt concept-board forest/ivory/lime
visual system, documented in UI-DESIGN.md. First styling pass, not full
mockup reproduction. Preserve existing state and no false feature claims.

## 2026-12-07 — Defer visual redesign; local confirmation wire view

Owner confirms the mockup fidelity remains insufficient but approves
continuing functional development now. Preserve original boards' intent
in UI-DESIGN.md, not a final CSS approval. Mac observed gotchas recorded
in MODERN-MAC.md, indexed in RESUME.md. Local physical confirmation
exposes only location/version/server time via live authorized GET/POST,
no generic activity/actor IDs, no implicit confirmation or hosted change.
Next stable typed labels and scan resolution. No production data changes.

## 2026-12-07 — Local scoped QR pointers and item detail design

Use versioned typed household/resource UUIDv7 labels, scoped resolution
and actual local SVG preview with quiet zone. No implicit writes,
external URL/UPC resolution or attachment state. Preserve printed numbers
and old migration maps. Owner supplied item-detail close-up; retain
specific gallery, capability fields/actions and tab layout in UI-DESIGN.
Current styling remains interim, no production data or hosted changes.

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

## 2026-12-07 — Explicit active packing continuation (review)

One active box per account/household, explicit start/switch/finish and
compare-and-replace UUIDv7 token. No stock or box-version changes from
continuation itself; dashboard reads current authorized box. Unsaved
form data and stock retry keys are not persisted. Fast packing, recent
additions and undo are separate. Additive 0011 and local draft.11.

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


## #119 CI correction — 2026-12-08

Initial head 98c052112bfac72c1051820dc56e363b23ba14b3: Mac runtime
passed; Vue dependency install, generated lock and typecheck passed,
151/156 tests passed, five encoded-symbol tests returned null. Verified
upstream tag v3.1.8: writer.symbol is one-channel luminance, not RGBA;
reader expects width * height * 4. Rasterize actual symbol modules
with quiet zones/scale/bar height; assert rendered PNG and RGBA decode,
reject malformed buffers instead of masking decoder errors. ZXing-C++
normalizes UPC-E to GTIN-13; validate extra.UPCE against expanded GTIN.
Camera-only policy prefers 12-digit UPC-A for indistinguishable zero-
prefixed EAN-13; no other leading zero removal, alias lookup or stored
barcode mutation. Manual exact entry remains. Initial CI lock artifact
16242437918 downloaded and SHA256 verified; resolved MIT zxing-wasm
3.1.8 and @types/emscripten 1.41.6. Local registry still EAI_AGAIN.
Replacement CI pending; full lock remains CI artifact, not committed.
Real browser/device acceptance remains outstanding. No server decoding,
API/schema, HA deployment or GroundCore changes.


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

## 2026-12-09 — Measured inventory contract proposal (Checkpoint A)

[MEASURED-INVENTORY.md](MEASURED-INVENTORY.md) proposes one shared
quantity basis per catalogue definition, exact decimal strings and
metric units, fixed-point persistence, count compatibility and coordinated
activation across all quantity-bearing routes. Owner review required
before contract/schema implementation. Test-only arithmetic oracle;
no runtime or migration change, no API version bump or hosted activation.

## 2026-12-09 — Exact quantity foundation (candidate 0026)

#141 owner squash-merged the proposed metric and fixed-point model; PR
and main Python checks passed. New unmounted canonical per-row JSON
Schema and shared immutable Decimal Quantity value, explicit basis,
lossless entry conversion, bounded arithmetic and wider exact aggregate
serialization. Existing counted validators use the shared count limit.
Add catalogue quantity_unit default count; widen the six existing
placement, recipe, production and packing amount columns to Numeric(18,6)
without a second stock ledger. Count-only SQL checks still prohibit
measured basis/fractional balances or widened count ranges, and the
transitional ORM adapter binds only int and refuses nonintegral reads,
preserving all current integer JSON projections/receipts. Existing
nonnegative/positive, asset and FK checks remain; old data unchanged.
No new runtime quantity endpoints, frontend controls or activation.
Local draft.37 and hosted draft.8 unchanged. Unit/component-schema
regressions and synthetic 0025->0026 both-engine migration tests authored;
CI pending. No production migration. Next guarded local v2 contracts and
cohesive stock adapter, then mixed-unit recipe/production before gate removal.

## 2026-12-09 — Unmounted v2 contract and count bridge

#142 owner squash-merged at 36be1ea; all eight final PR workflows passed,
including both database engines, Mac rehearsal and isolated/local HTTP.
Candidate local v2 draft.1 covers existing inventory routes and explicit
canonical quantity/positive/aggregate schemas, immutable quantityUnit on
create and read. Counted compatibility bridge delegates catalogue,
acquisition, movement, consumption, allocation, packing undo/history and
stock read/scan/aggregate operations to existing services; no second ledger
or receipt namespace. Receipt-backed writes require the original key;
stock-details retains strong version and reconcile-on-uncertainty semantics.
Authorized count bridge does not accept measured writes; DB 0026 count-only
gate remains authoritative. Large count aggregate projection uses an explicit
internal read option; v1 safe integer range unchanged. Full candidate spec
is unmounted; other routes including mixed-unit recipes/production need
implementation before activation. No generated client yet because no v2
transport is exposed. Unit, both-engine replay/conservation and local schema
regressions authored; CI pending. No production migration or GroundCore work.

## 2026-12-09 — Unit-aware shared stock transitions (candidate 0027)

#143 owner squash-merged; all nine PR workflows passed. Acquisition,
transfer, consumption, purpose allocation and packing undo now use the
same exact Quantity basis checks, stock debit and snapshot helpers within
the existing scoped transactions. Default services still parse only v1
integers. An internal, unmounted canonical mode parses v2 requests and
uses the authoritative catalogue unit in the transaction; count payloads
and receipts remain byte-compatible. Measured amounts use Decimal and
canonical JSON snapshots; no float coercion. Count-only asset guards
explicitly check catalogue basis. Counted production uses the shared
debit and rejects a mismatched output basis. Migration 0027 adds
count-default historical unit snapshots to packing additions, recipe
components, production inputs/outputs, with count-only checks retained.
No actual measured DB writes are enabled: 0026 storage adapter and count
checks remain, and no canonical-mode service is mounted. Unit tests
exercise fractional transition and consumption with synthetic rows and
mocked transaction boundaries; real-engine tests exercise counted paths,
receipt compatibility, migration and explicit basis rejection. CI pending.

Next: implement persistent household activation and old-client transaction
guard before lifting count-only schema checks. Keep mode changes offline
with all writers stopped and schema/rollback verification; no runtime
activation endpoint. Decide how every scoped inventory session obtains a
version-compatible admission decision and prevents old instances from
starting after activation. Implement exact storage/result adapters and
real-engine fractional write/read/undo tests before mounting v2; complete
mixed-unit production, generated client and UI. No legacy or hosted
activation, production migration, deployment or GroundCore change.

## 2026-12-09 — Persistent quantity contract admission (candidate 0028)

#144 owner squash-merged at 4adb958; all six corrected PR workflows
passed, including both engines and post-flush rollback/concurrency.
Migration 0028 seeds an installation-wide compatibility singleton and
empty household marker table (PostgreSQL forced household RLS, MariaDB
explicit group predicate). Every current scoped inventory transaction
acquires a shared singleton lock and checks its own marker before yielding
or accessing receipts. Missing singleton fails closed; marked households
reject every current transaction, including internal canonical candidate
mode, with local existing 503 problem and reload guidance. Authorization
still precedes transaction admission; no new identity or permission logic.
No marker writer, online activation or v2 admission is provided. An offline
future operator transition must drain all old writers, prevent obsolete
binaries from reconnecting (credential rotation/DB access controls and
schema version verification), hold the singleton exclusively before changing
a marker, verify backup/restore, and never downgrade an activated household
by deleting its marker. Earlier binaries lack the guard; they are NOT made
safe by this migration alone. Count-only schema checks stay in force.
An unmapped ExactQuantityColumn candidate retains Decimal even when integral,
rejects lossy/float binds and allows wider aggregate reads. Both-engine
round-trip tests use SQL expressions only, not measured stock rows. Current
ORM and v1 projections unchanged. Historical migration seeding uses a
fixture-only scoped session, never a runtime bypass. Tests authored for
scope, missing singleton, old-client HTTP, receipt replay and exact adapter;
CI pending. No measured stock activation or real production migration.

Next: map exact amount columns and explicit unit-aware projections, implement
safe v2 admission and catalogue basis persistence with DB constraints and
real-engine measured stock/undo acceptance, then mixed-unit production,
generated v2 client/UI and coordinated activation. No GroundCore changes.

## 2026-12-09 — Exact mapped stock amounts and placement basis (candidate 0029)

#145 owner squash-merged at 6c56732; all five final workflows passed,
including both engines, local HTTP and both Mac architectures. Migration
0029 adds a count-default placement quantity_unit and compound catalogue
basis FK (group_id, item_id, quantity_unit), retaining the existing
identity FK and every count/asset constraint. Catalogue basis unique key
supports the new FK. No measured unit can yet be stored. Existing count
rows retain their amount, identity, version and unit default.
All six widened amount fields now map through ExactQuantityColumn, with
explicit unit-aware row projections preserving legacy integer count shape
and Decimal measured shape even for integral amounts. SQL expression
results are Decimal; explicit basis projection is required. Packing history
uses its historical unit; v1 item totals reject fractional or measured
values rather than truncate. Placement writes propagate the authoritative
catalogue basis, and shared stock snapshot/debit checks row basis. Current
stock services still use count admission. No v2 activation or runtime
marker writer. Unit and real-engine tests authored for mapped exact values,
compound FK, historical migration, old count projection and database
rejection of fractional writes. Negative CHECK regression uses scoped raw
SQL because the exact adapter now rejects invalid binds. CI pending.

Next: guarded internal v2 admission and measured catalogue/placement
constraints (including case-sensitive unit semantics on MariaDB and
count-only asset eligibility), canonical measured read projections and
real-engine measured acquire/move/consume/allocate/undo with synthetic
fixtures. Complete mixed-unit recipe/production, generated client and UI
before any operator activation. No production migration or GroundCore work.

## 2026-12-09 — Guarded measured stock (candidate 0030)

#146 owner squash-merged at c5ef86c; all six final PR workflows passed.
Migration 0030 permits canonical measured catalogue/placement rows only
with a durable household marker: measured catalogue and packing history
require a compound marker FK, and placements retain compound catalogue
basis FK. ASCII unit checks enforce exact case and spacing across engines;
counts retain their integer/range constraints. Asset identities and counted
recipe/production snapshots require count catalogue basis via compound FKs.
No marker is created by migration; no runtime marker writer or v2 routes.
Current v1 sessions fail closed for marked households, including receipts;
only explicit internal canonical stock create, transfer, consumption,
allocation, undo and selected read methods request v2 admission. Count
receipt compatibility retained; canonical catalogue count receipts reuse
old namespace/payload. Unmounted CanonicalStockReadService handles exact
item aggregates, placement and stock details only. Other read/write paths
remain count-only and cannot admit marked households. Tests authored for
real fractional acquisition, split, history/undo/replay, allocation,
consumption, aggregate conservation, unit mismatch, isolation, asset and
marker integrity; CI pending. No real household is activated. Old binaries
must be excluded and restore proven before any operator activation.

Next: expand canonical reads across search/scan/packing/activity/all stock
surfaces, complete mixed-unit recipe/production and uniform v2 responses,
generate client and implement UI; then separately approve offline activation.
No deployment, production migration or GroundCore changes.

## 2026-12-09 — Canonical inventory stock projections

#147 owner squash-merged at d6c210e; all six final PR workflows passed,
including actual fractional transactions on MariaDB and PostgreSQL.
CanonicalStockReadService now reuses InventoryReadService's authorized,
scoped query methods with explicit record projection hooks and v2 admission.
Catalogue, search/barcode/box/item placement lists, stock view/details,
asset state, item totals and known activity quantity snapshots are mapped
without inferring units from amount or looking up historical count basis.
Existing minimized item/box activity shapes remain unchanged. Canonical
mutation facade delegates to the existing v2 create/update/stock services,
normalizing counted receipt output to quantity objects without rewriting
stored receipts or changing keys. Canonical catalogue metadata edits preserve
basis. Ordinary versioned create/update operations, local packing history,
recent views and workspace preferences support opt-in internal v2 admission;
local owner/permission checks unchanged. Count bridge retained only for
unmarked-household compatibility regressions. No mounted v2 routes, marker
writer, new migration, production deployment or GroundCore change.
Tests authored for both-engine fractional and mixed-household projections,
replay, immutable metadata basis, activity minimization and v2 schema
validation against local real count records; CI pending. Media service and
mixed-unit recipe/production still require v2 integration and contract tests.
Next: mixed-unit recipe/production, remaining media and route parity,
generated client/UI and separately approved offline activation with old
instance exclusion and restore evidence.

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

## 2026-12-10 — Candidate local v2 route parity (draft.2)

#149 owner squash-merged at d20cc27; six final workflows passed, including
mixed-unit recipe/production on both engines. Shared read/write route
builders now register distinct v1/v2 namespaces with identical auth,
Origin/CSRF, scope, bounds, no-store and error boundaries. The isolated
local app factory has an explicit code-only enable_candidate_v2 opt-in;
default false, no environment setting, no public activation endpoint.
All 49 path templates reuse existing domain services, including media
ACL and artwork, and exact receipt response projections for stock and
asset mutations. No new database migration, marker writer or runtime
entrypoint changes. Existing v1 clients still fail closed for marked
households; unmarked households cannot create measured catalogue rows.
Candidate spec draft.2 describes test composition only. CI pending:
route/method parity, real authenticated MariaDB count and measured HTTP,
legacy receipt replay, origin/CSRF, scope, logout, media/navigation
reads, default v1-only absence and persistent marker denial authored.
Next: generate isolated v2 client from draft.2, UI unit-aware entry,
exact display and production forms; expand real HTTP/schema tests across
all mutations and device acceptance, only then separately approve offline
activation with obsolete-binary exclusion and tested backup/restore.
No HA deployment, production migration, GroundCore or real activation.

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

### PR #153 CI repair

Initial Vue typecheck and both Mac smoke builds failed at the same
TS2353 in LocalApp.test.ts:2177. The narrowed artwork cache parameter
rejected the existing complete SearchMatch fixture's placement field.
Use the union of full generated v1 and candidate v2 SearchMatchPage
contracts. No artwork behavior changes or existing test edits. New CI
required; initial unit tests were not reached.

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


## 2026-12-10 — Candidate individual asset and purchase editors

Existing forms use the explicitly selected v1 or generated v2 transport.
Only positive counted stock qualifies, never one measured canonical unit.
Candidate editors verify scoped stock, lot exclusion and version before
reading asset or purchase fields; grouped identification preserves the
source total and selects the returned new unit. Purchase and warranty
payloads are unchanged; frozen terms, explicit policy saves, contextual
policy creation and version-only uncertainty review remain in place.
Candidate detail and direct action URLs use the existing controls. No
schema, migration, dependency, activation or GroundCore change.
Component regressions authored; CI pending. Next: Universal Find/box/scan
and recent views, then mixed recipe/production and isolated acceptance.


## 2026-12-10 — Candidate Universal Find and box workspace

Shared inventory view accepts explicit v1 or candidate v2 client.
Search, exact barcode, box contents and recent definitions retain canonical
basis and quantity; no numeric comparison or v1 conversion. Reuse QR,
placement, activity, artwork and unchanged record contracts. Validate
candidate scope and canonical rows; retain existing routes and views.
Production routes explicitly unavailable until their own candidate UI
conversion. No runtime entrypoint switch or fallback, schema, migration,
deployment or GroundCore change. Component tests authored; CI pending.
Next mixed recipe/production UI and isolated integrated acceptance.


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


## 2026-12-10 — Proposed offline measured activation and recovery

#161 owner squash-merged at fa2ed10; Python and both measured runtime
jobs passed on ca5c2c0. Actual logs prove the synthetic database
fencing mechanism, rollback, exact dump reconciliation and subsequent
restored runtime acceptance. [MEASURED-ACTIVATION.md](MEASURED-ACTIVATION.md)
records the proposed offline procedure, release gates and recovery
decision matrix. Legacy HA migration and modern measured activation
are distinct, neither authorized by this PR. A populated counted-to-
measured rehearsal, production backup including external files,
deployment-specific writer fencing, actual device/HA acceptance,
reviewed operator implementation and explicit owner approval remain
outstanding. No executable operator, marker, schema, API, runtime,
production data or GroundCore changes. Independent production costing
design can continue without activating the candidate.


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


## 2026-12-11 — Cost-compatible media and personal preferences

#175 owner squash-merged at 31cde577; all seven final workflows passed
on 677cd30, both-engine lot/asset/warranty regression passed (61 tests
each). Add fixed unmounted candidate boundaries for shared media,
legacy household-only image projections, and HA-local recent views
and workspace preferences. Reuse existing media ACLs, transaction-local
account RLS, parent versions, shared room artwork restrictions and
private association isolation. Retain existing enabled local-owner lock
and canonical catalogue projection. No stock or cost mutation, monetary
projection, new permission, marker writer, public contract or runtime
mount. Regressions authored for both engines and actual disposable
HA-local owner; CI pending. Existing mounted admission unchanged.
Unrestricted activity, gift ACLs and system-admin media remain separate.
Next asset-specific movement/acquisition and packing parity or reviewed
deferral, then financial authorization and versioned API/UI. No HA
migration, deployment, production activation or GroundCore change.

## 2026-12-13 — Comb brand foundation (#202 PR 1a-1)

Adopt semantic colour roles in tokens.css and preserve the legacy colour names as var() aliases, leaving radii/shadow unchanged. This isolates the parallel #185 extraction and supports future themes without component churn. Preserve the existing secondary (#66705F) and danger (#A33B32) values because all specified normal-text pairs pass WCAG AA; the beeswax page is the only existing colour value changed. Add a CSS-reading contrast/alias regression. No layout or navigation behaviour change; action-specific remapping and other copy are deferred.

Library-first font choice: exactly pinned [@fontsource-variable/fredoka 5.3.0](https://www.npmjs.com/package/@fontsource-variable/fredoka/v/5.3.0), from the maintained [Fontsource project](https://fontsource.org/fonts/fredoka). The package distributes the SIL OFL 1.1 Fredoka font (copyright/permission text also in assets/fonts/Fredoka-OFL.txt); it is font data, not runtime JavaScript. Use the package's official weight-variable CSS import in both modern and measured entry points (Claude review); Vite resolves the declared subset assets, font-display swap, no CDN or runtime service. The package includes multiple unicode-range subsets; CI verifies emitted files and CSS references. Actual built byte size is not locally measured and must be verified from CI build output. Body stays Inter. The heading token is available, but only the wordmark consumes it in this PR. Use hand-authored viewBox SVG mark, currentColor mono and forest-square favicon; wordmark remains accessible live text, not outlined image. No new dependencies beyond the font, no change to local routing, API, storage, authorization or HA deployment. GitHub Actions only, no local npm build/test.


### Phase 1 polish (#213) — recent-view ordering constraint

The existing v1/v2 RecentViews response exposes three per-kind newest-first arrays, not viewed_at_ms or global ordering. Do not infer a view time from record IDs, creation/update dates, or artwork order. The UI-only projection may use confirmed recordRecentView writes already made in the current authenticated session; cold records are interleaved in per-kind order. No API additions, additional calls, storage, or changed write/scoping/invalidation semantics. Exact cross-kind ordering across reloads or other sessions is not recoverable without an approved API contract change; flag for Claude/owner review rather than declaring it solved.

### Packing 3a-2 — outbound transfer compatibility (#190)
Keep current server contract. A packing token is valid only for an inbound
transfer into the continuation target, not another box or loose location.
Outbound row actions therefore use versioned ordinary transfers and are not
session additions; do not offer guarded Undo for them. Device replay is still
scoped to the active account, household and session.

## 2026-12-22 — Phase 3b-1 multi-box packing sessions, server (#215)

Implements Proposal v1 as amended by the owner decisions of 2026-12-21.

| # | Owner decision | Implementation |
|---|---|---|
| 1 | Keep the **Open** state | Derived `open`: contents, not closed, nobody packing. Finish takes `closeBoxes` so the UI can ask "Close these boxes?" |
| 2 | Anyone with edit permission can close; a save into a closed box implicitly reopens it, no prompt; emptied boxes clear Closed | No `box_closed` 409 and no `reopen` flag. Acquire, transfer and undo that add stock delete the Closed row in the same transaction and record `packing_state` activity (`reopen`/`stock_added`, actor = writer). Reaching zero positive placements records `reopen`/`emptied`. Explicit `/reopen` kept |
| 3 | `packingBy` shown as a separate pill | `packingBy: [{accountId, displayName}]` is its own field, filled even when the state is `closed` |
| 4 | No product limit on open boxes | No 12-box cap. Defensive `OPEN_BOX_BOUND = 200` (409, `reason: open_box_bound`), never a product rule |
| 5 | Export includes `container_packing_states`, excludes session tables | The legacy HA export only covers the old app's 12 tables, so the owner chose a new household export of the inventory database (INVENTORY-EXPORT.md) with explicit, fail-closed table classification |

Implementation choices for review:

- **Spec parity.** Local v1 and v2 specs must list identical operations and
  `apps/web/src/localApi.ts` must map every v2 operation (tests and the web
  build enforce this), so the endpoints go into both specs and seven
  transport-only wrapper methods were added. No Vue change.
- **Legacy compatibility.** The legacy continuation is untouched; a
  legacy-started active box is implicitly open, and session rows only count
  while their session is current. Box state fields are not added to
  `container_record`, which the legacy GET returns.
- **Conflict reason.** New `PackingSessionConflict(StockConflict)` adds an
  additive top-level `reason` (`session_changed`, `box_not_open`,
  `open_box_bound`); status, code and detail unchanged. The legacy endpoint
  never raises it. Token writes into a box that is not open now carry
  `reason: box_not_open` (previously the same 409 without a reason).
- **Transfer classification.** Destination open in the session → `transfer`
  (into); otherwise source open → `transfer_out`; otherwise 409. A token is
  now accepted with `locationId` (previously 400). `transfer_out` undo is
  recorded as operation `undo_transfer` (with `packingKind`) so item history
  shows it as an undone stock move without changing read queries.
- **Opening a closed box** does not clear Closed; the first save does
  (decision 2 names saves only). Flagged for owner confirmation.
- **Closing a box that is already closed** leaves the state untouched but
  still removes it from the caller's open set.
- **Display names.** No name source existed; services take a display-name
  adapter. HA-local uses the local owner's username.
- **HA-local is single-account**, so the two-account partner scenario is
  tested at the service level on both engines.
- **ETag.** SHA-256 of the exact page representation (excluding request ID);
  `Cache-Control: no-store` unchanged, clients send `If-None-Match`.
- **Box state is its own read (Amendment 2, owner decision 2026-12-22,
  option C).** Packing state changes without the box version changing, so
  it must not live inside the versioned box representation. New
  `GET /containers/{c}/packing-state` (strong ETag, 304) and
  `GET /packing-states?containerId=…` (1–100 IDs, unknown or foreign IDs
  omitted); `GET /packing-session` embeds the same projection per open box.
  Box detail, list, create/update and the legacy continuation are unchanged,
  and the two accepted equality tests are untouched. Replaces "additive box
  read fields" in Proposal v1.
- Supersedes the 3a-2 note that a token is valid only for inbound transfers
  into the active box (server side); the 3a-2 UI keeps working unchanged.

Existing test changed: the PostgreSQL RLS inventory count 37 → 39, with the
two new tables asserted by name. No other existing assertion changed.


## 2026-12-27 — WebAssembly under the modern app's CSP (#234)

**Problem.** The camera read Comb QR labels but never product barcodes. QR uses jsQR (plain JavaScript); UPC/EAN uses zxing-wasm. The modern page sent `script-src 'self'`, and browsers refuse to compile WebAssembly under that policy. The scanner swallowed the failure and fell back to `BarcodeDetector`, which Safari and Firefox do not have.

**Decision.** Add `'wasm-unsafe-eval'` to `script-src` and change nothing else in the policy.

| | Policy |
| --- | --- |
| Before | `default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'` |
| After | `default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'` |

- **Permits:** script that already runs on the page may compile WebAssembly.
- **Still blocked:** `eval()`, `Function()`, inline script and script from any other origin. The browser check asserts each one.
- **Never `'unsafe-eval'`.** It would also enable WebAssembly, and Chromium's violation message names it, but it enables JavaScript `eval` too.
- **Residual risk:** script injected by some other flaw could compile WebAssembly. It would already be running as script, and WebAssembly has no DOM or network access of its own, so this adds little.
- **One definition:** `services/boxtrack_local_api/web_policy.py`. Today only `tools/modern_mac/runtime.py` serves the modern HTML (ordinary and measured previews). The HA add-on still serves only the legacy page, which sends no CSP and is unchanged.
- **Alternative rejected:** a JavaScript barcode decoder needs no policy change, but the older JavaScript ZXing port was already rejected under #75.
- **Browser support** (MDN data): Chrome 97, Firefox 102, Safari and iOS 16. Use 16.4 as the acceptance floor. Older browsers keep manual entry and keyboard scanners.

**Failure is visible.** If the decoder cannot load, the scanner logs the reason once per page load with `console.warn` and keeps the existing "not available in this browser" hint.

**Second decoding pass.** A frame is still downsampled to 960 px on its longest side first. Then the middle 60% × 35% is decoded at full camera resolution, to read what the overview cannot and to confirm what it did. If the two passes together take longer than the 150 ms frame interval, they alternate, one per frame. The crop reads product codes only, is skipped when the frame was not downsampled, and is not used with the native fallback.

- **Two matching readings** (owner decision, 2026-12-27). A product code counts only after the same code is read twice in a row, within about a second. Either pass can give either reading, so one frame can be enough when both passes read it. The pair starts again when a different code or several codes appear, when the pass that read the code no longer does, or when the camera stops. A pass that sees nothing does not break a pair that the other pass started, because often only the crop can read a barcode. A Comb QR label still needs one reading: it has its own strict format.
- **Minimum size** (owner decision, 2026-12-27). An EAN-13 or UPC-A counts only when it is at least 2.2 px per module (207 px) wide in the picture it was decoded from, measured between the decoder's corner positions. This applies the same way to both passes and to the native fallback. Smaller ones show "Move closer" and scanning continues. Code 128 has no fixed number of modules, so it has no minimum.
- **The barcode you aim at wins** (owner decision, 2026-12-27). When the overview finds no code and the crop finds exactly one, accepting it is intended: the middle is where the user aims. Trade-off: a second barcode outside the middle is ignored, without a message, when the overview could not read it. When the overview reads one code and the crop reads another, neither is accepted until only one is in view.
- **Two codes in the overview stay ambiguous.** When the overview reads two different codes, the scanner returns nothing and does not read that frame's crop. A code that is too small still counts here.
- **The camera does not accept UPC-E or EAN-8** (owner decision, 2026-12-27). See below.

**Why short barcodes are refused.** ZXing reads along level lines. When an EAN-13 is cut by the picture's edge, or tilted too far for one line to cross every bar, the part it sees can be a complete UPC-E or EAN-8 with a valid check digit: a whole `7435228250860` turned 25° reads as `14352287`. For bars 69, 40 and 20 modules tall this starts at about 36°, 23° and 12°, and then affects 71 of 600 random EAN-13 codes. An earlier version of this PR projected a 9% margin around short codes and required it to lie inside the image. That was a geometric check, not a test for blank pixels. It took wrong reads from 540 to 0 in a simulation of straight, sharp cuts, but missed tilted, skewed and some straight cuts, so it was removed.

**Experiment.** Time-boxed, on the same 9,000 synthetic pictures of whole and cut EAN-13/UPC-A codes. Rule set in advance by the owner: ship a setting only with 0 wrong codes, at most about 10% of real short-code reads lost and at most about 2% of EAN-13/UPC-A reads lost. Losses are measured on 7,200 pictures of each format (two sizes, two bar heights, six views) against the setting in use. "Two frames" means a short code counts only when two frames in a row read it and neither shows a longer code; the second frame moves slightly, as in a hand.

| Setting | Wrong codes in 9,000 | UPC-E/EAN-8 reads lost | EAN-13/UPC-A reads lost |
| --- | --- | --- | --- |
| `minLineCount` 2 (default) | 203 | 0% | 0% |
| `minLineCount` 3 | 114 | 0.9% | 0.6% |
| `minLineCount` 4 | 53 | 2.7% | 2.4% |
| `minLineCount` 5 | 23 | 4.4% | 4.2% |
| 2, two frames | 186 | 1.2% | 0% |
| 3, two frames | 100 | 2.9% | 0.6% |
| 4, two frames | 53 | 5.2% | 2.4% |
| 5, two frames | 23 | 7.6% | 4.2% |
| **UPC-E and EAN-8 refused (shipped)** | **0** | 100%, by decision | 0% |

- **No setting met the rule.** With a perfectly still camera, the two-frame rule changed nothing: a tilted barcode gives the same wrong code every time.
- **Line counts depend on size.** With larger barcodes the same tilt spans more lines, so 5 lines stopped even less (25 of 250 codes still wrong at 6 px per module and 35°).
- **Decode time did not depend on the setting:** about 5.5 ms for the 960 × 540 overview and 2.6 ms for the 768 × 252 crop, in Node on a server CPU. A phone will be slower and was not measured.

**What ships.** Both camera decoders, WebAssembly and the native fallback, still recognize UPC-E and EAN-8 but never return them (`cameraRead` in `productBarcode.ts`). When one is seen without a full code, the scanner shows "Short barcode: type it in instead." and keeps scanning. Typed and keyboard-scanner entry still accept short codes. A short code no longer makes a full code ambiguous, which raised correct reads in the 9,000 pictures from 1,772 to 1,800. A strongly tilted EAN-13 can briefly show the hint too; straightening it still reads the full code.

**Very small barcodes: why there is a minimum size and a second reading.** With bars barely over 1 px wide, ZXing can misread digits and still find a valid full-length code (`5919759417432` → `5919740411432`). Rule set in advance by the owner: 0 wrong codes in every set, and at most about 5% of right readings lost at about 150 px and up; start at 1.6 px per module and raise to 1.8, then 2.0, until nothing is wrong. The owner then approved 2.2 after the results below. Cells show wrong codes and right readings lost, against one reading without a minimum. The second picture moves slightly, as in a hand.

| Setting | 9,000 whole and cut (228 px) | 115–135 px | 150 px | 170 px | 230 px |
| --- | --- | --- | --- | --- | --- |
| One reading, no minimum | 0 | 405 | 2 | 10 | 0 |
| Two readings, no minimum | 0, 0% | 34, 20.4% | 0, 4.8% | 3, 1.7% | 0, 0% |
| Two readings, 1.6 px | 0, 0% | 0, 100% | 0, 9.4% | **3**, 1.7% | 0, 0% |
| Two readings, 1.8 px | 0, 0% | 0, 100% | 0, 100% | **3**, 9.1% | 0, 0% |
| Two readings, 2.0 px | 0, 0% | 0, 100% | 0, 100% | 0, 100% | 0, 0% |
| **Two readings, 2.2 px (shipped)** | **0**, 0% | **0**, 100% | **0**, 100% | **0**, 100% | **0**, 0% |

- **No step met both halves of the rule.** From 2.0 up there are no wrong codes in these sets, but every barcode at 150 and 170 px is refused. That was accepted because a refused barcode costs a "Move closer", while a wrong one can point to another product. At 230 px nothing is lost.
- **With a perfectly still camera** the second picture is the same as the first, so only the minimum helps. 2.2 still gave 0 wrong codes in all five sets.
- **In use,** a barcode must fill about 16% of a 1280 px wide frame, or 29% of a 720 px wide portrait frame.

**Why 2.2 and not 2.0.** The sets above contain nothing between 170 and 230 px. On 99,560 fresh pictures of 181 to 218 px, with more blur and tilt, a minimum of 2.0 still let 61 wrong codes through (50 of them at 190 px, about 1 in 500 accepted codes at 190–200 px). 2.2 let none through.

**Known gap: badly out-of-focus barcodes.** 2.2 was then tried on another 100,776 new pictures at 2.15 to 2.6 px per module:

| Pictures | Count | Accepted, right | Accepted, wrong |
| --- | --- | --- | --- |
| Same kinds of view as before (blur up to 2.5 px) | 62,016 | 46,476 | 0 |
| Stronger blur, mostly with tilt or skew (2.5 to 3 px) | 38,760 | 26,000 | 16 |

So about 1 in 1,600 accepted codes was wrong in the blurriest pictures. Six of the 16 were at 2.6 px, so a larger minimum alone does not solve it. It is not fixed here. The `KNOWN GAP` test in `softwareBarcode.test.ts` turns red when it is. All numbers in this entry come from synthetic pictures, not real phones; how often a phone produces such frames is for the device check to show.

No API, schema, migration, authorization, GroundCore, costing or HA add-on change. Physical iPhone and Mac camera acceptance remains with the owner.

## 2026-12-26 — Phase 4d Home visual uplift (#227)

Only session box count and root/descendant counts from already-loaded locations are displayed; no fabricated totals, full-inventory counts, weekly activity or pantry status. Preserve per-kind recents order and existing authorized, revision-matched preview handling. If no current artwork is available, a place with an exact room-gallery name may use decorative system stock art; this is not a custom photo or saved gallery choice. No new production calls, API contracts or server changes. Empty Home uses the greeting-band layout with a welcome headline and two task actions; the existing shell remains the navigation entry point. Packing chip forwards to the existing guarded resume route, and the Done sheet art change is presentational only.


## 2026-12-26 — Find empty state (part of #192)

Reuse the already account-scoped `useHomeRecents` data, per-kind/observed ordering, revision-matched authorized artwork and existing box packing-state reads. Extract presentation into RecentRecords; its before/after slots share the location image resolver with HomePlaces rather than making duplicate artwork requests. Do not invent recent searches, timestamps, counts or new storage. The Home welcome requires confirmed empty lookups, not a loading or error state. No change to shareable routes, production, APIs, schema, authorization or packing-write safeguards.


## 2026-12-28 — Cache headers for app updates and a reload prompt (#248)

**Problem.** After the Mac preview was rebuilt, Safari still ran the page of the old build. The scanner asked for `softwareBarcodeBrowser-….js`, which no longer existed, and lost its guide.

**The cause was not a missing header.** #248 assumed that the page had no `Cache-Control`. Measured on `c11d5b8`, every response already sent `no-store`, set by one app-wide hook in `services/boxtrack_local_auth/http.py`. Browsers were not allowed to reuse the page, so the old page was most likely a tab that had stayed open or that Safari had restored. No header can fix that. The reload prompt does.

**Decision: headers.** One definition, in `services/boxtrack_local_api/web_policy.py`.

| Response | Before | After |
| --- | --- | --- |
| `/` (`modern.html` or `measured.html`) | `no-store` | `no-store`, now explicit |
| `/assets/*`, content-hashed build file | `no-store` | `public, max-age=31536000, immutable` |
| `/assets/*`, any other file | `no-store` | `no-cache` (no such file today) |
| Everything else: API, `/healthz`, every error including a missing asset | `no-store` | `no-store` |

- **`no-store`, not `no-cache`, for the page.** `no-cache` lets a browser keep a copy and ask whether it is still current. The page is sent with `conditional=False`, so the server answers 200 with the whole page even when the ETag matches. Keeping a copy would save nothing.
- **What counts as hashed.** A file must be in Vite's manifest (`build.manifest`, new) *and* have a `name-hash.ext` name. The name alone is not proof: `photo-original.webp` has the same shape. The manifest leaves out files that Vite only copies. Without a manifest nothing is cached for a year. All 29 files of both builds qualify.
- **The hook needed an exception.** It runs after the route and would have overwritten the asset header. It now skips a response that carries the mark `public_build_file`, which only `apply_asset_policy` sets, on that one response. The default is still `no-store`, and an error is always a new, unmarked response.
- **Rejected:** letting routes set their own header freely (`setdefault` in the hook). Flask gives every file response `no-cache` by itself, so a future private file route would have lost `no-store` without anyone noticing.
- The Content-Security-Policy is unchanged.

**Decision: reload prompt.** "Comb was updated." with a Reload button, shown when a file of the running build is gone:

- Vite's `vite:preloadError` event, a failed import of the decoder chunk, or a 404 for the decoder's WebAssembly file. A browser that refuses WebAssembly gets no prompt, because a reload would not help it.
- The 404 check runs in the background after the decoder has failed. The scanner falls back at once, without waiting for it. The check is aborted after 3 seconds, which counts as "not gone", and failures at the same time share one check. The first version made the scanner wait, so a stalled connection could have blocked the fallback (found in the second review).
- It never reloads by itself. One prompt per page load, and it stays until it is used or dismissed.
- It is hidden while `navigationLocked` is set, while packing is busy or has an unconfirmed change, and while anything is being saved. Two counters cover saves that run without a lock:

  | | Covers | Used by |
  | --- | --- | --- |
  | `trackWrites` (`localTransport.ts`) | One write, from the request until its response body has been read | Every inventory write except recording a recent view |
  | Work in progress (`stores/workInProgress.ts`) | A whole save, with the reads and pauses between its requests | Packing with a photo, from the stock save until the photo's receipt has been read, and Retry photo |

  The photo of a packed item is sent last, after several reads, and until then exists only in the page. Counting single requests alone would have offered Reload in between and lost it (found in the second review). A piece of work ends when it succeeds, when it fails, or when its screen is left.
- Timed toasts go first, so the prompt never hides an Undo.
- The scanner keeps its fallback and its single console warning. The scanner is a modal dialog, so the prompt can be used once it is closed.

**Known limits.** A browser reports a lost connection during the chunk import the same way as a missing file, so the prompt can also appear then. An open page that never asks for a missing file gets no prompt. Service workers and offline use stay in #217.

No API, schema, migration, authorization, GroundCore, costing or HA add-on change.

## 2026-12-28 — Intended use on stock rows (#254)

Follow-up to Phase 6a, below. The item page shows each segment's intended use, but the rows did not carry it, so #256 reads the stock details of every visible row.

| Topic | Decision | Why |
| --- | --- | --- |
| Where | `purpose` (`household`, `sale` or null) at the top level of the row, next to `purchasedOn` and `purchaseStore` | `placement_record` and the `Placement` schema stay as they are: receipts and Undo compare them exactly (6a, "Receipts") |
| Which reads | Every read built by `match_records`: item placements, stock, stock by barcode, box contents, Find and the exact placement | One builder, one shape. The exact read has its own closed schema, `SegmentInformation`, so that one has the field too |
| Whose use | The segment's own, also when it is used up | `displayGroup.byPurpose` describes the whole group and must not be used to guess a row's use |
| Who gets it | Only readers with the `type_details` opt-in | The hosted contract and the paused cost candidate return the same fields as before |
| Contract | Optional in local v1 draft.40 and v2 candidate draft.5, although the server always returns it | Same pattern as 6a's fields: clients typed against the previous draft stay valid |

No migration, write path or extra query: the column is already loaded with the segment.

## 2026-12-28 — Phase 6a: Type details, barcodes and display grouping (#178)

Implements the schema and reads of Proposal v1.1. The model is described in [ASSET-STOCK-METADATA.md](ASSET-STOCK-METADATA.md).

| Topic | Decision | Why |
| --- | --- | --- |
| Purchased and Store | Two columns on `placements`, not built-in definitions | Every Type has them without a row per Type; they cannot be archived, renamed or set to split the display, and do not use up the 20 details. #241 can move them into purchase records with one migration |
| Value matches its definition | The value row repeats Type and kind, and composite foreign keys check both | The database, not only the service, refuses a value of another kind or of another Type's detail |
| At most 20 active details per Type | Service layer (`type_detail_rules.new_definition`), holding the Type's row | A check constraint cannot count other rows |
| Deleting a definition | Refused by the foreign key while a value exists; no service deletes one | Archive instead; old values keep their label |
| Barcode backfill | Exactly what the barcode reads could find before: 1 to 64 ASCII digits, no trimming, leading zeros kept | Nothing becomes scannable, or stops being scannable, because of the migration. Other text stays in `upc` |
| `upc` and `type_barcodes` | `upc` stays the stored first barcode. Saving it updates the first row of `type_barcodes` in the same flush | Create and edit still write `upc`, while lookups read `type_barcodes`. Without this, a new Type would not scan |
| Display group | Computed on every read. The key is a hash of Type, Place and splitting values, keyed by definition ID | Reordering or renaming details does not change a key, and it shows no value if it ends up in a log |
| Group total | Always the whole group, whatever the page or filter: total, split by intended use (household, sale, unassigned) | Owner, 2026-12-28: show the total and how many are assigned to each |
| Group members | Only on the exact placement read: the first 50, with `memberCount` and `membersTruncated`. Used-up segments are never members | Repeating them on every list row grew with rows × members: 103 MB for a page of 200 in a group of 6,000. 6b adds a paged read that expands a group |
| Label | Recorded values only, in position order | Owner, 2026-12-28: do not show details without a value. "Not recorded" still separates groups |
| Yes/no in a label | The detail's own name when yes, nothing when no: `Cable (Braided)` | Owner, 2026-12-28: `Cable (Yes)` means nothing to people, and nobody says `Braided: No`. The value itself stays in `details` |
| Unanswered yes/no | Assumed no for display, so it shares a row with "no" | Owner, 2026-12-28. Both read the same in a label. Merging still compares what is stored, so a recorded "no" is never lost |
| Merge guard | One function, `segment_identity.may_merge`, for every merge; splits copy every detail | A test fails when a new `placements` column is not classified there |

- **Opt-in.** `InventoryReadService` also serves the hosted contract, so the new fields and the search by every barcode need `type_details=True`, which only the HA-local app passes. The hosted contract and the paused cost candidate return the same fields and find the same rows as before.
- **Receipts.** `placement_record` is unchanged on purpose. Receipts and Undo compare it exactly, so a new field there would make every older packing action impossible to undo.
- **PostgreSQL backfill.** Forced row-level security hides all rows from the migration too. As in 0015, it is lifted for `catalogue_items` inside the migration's transaction and restored in it.

**For 6b.** Add a paged read of one group's segments. Decide what clearing `upc` means when a Type has several barcodes. Today it removes the first and keeps the others, but `upc` is then empty. Changing a value must lock the placement and advance its version, as every other segment edit does, so that Undo notices it.

Existing tests changed: the PostgreSQL RLS table count 39 → 42; one v2 HTTP assertion that compared a Type read for exact equality with its creation response, which now lists the four added fields; and one HTTP assertion that an exact placement equals its list row, which now allows for the group members.

Second review of #246, decided by the owner on 2026-12-28:

| # | Finding | Decision |
| --- | --- | --- |
| 1 | The database accepted `bad` and `[ ]` as a choice set | `choice_keys` is a JSON column; both engines check for a non-empty array. Repeated keys, order and option membership stay in the service, which refuses a repeated key |
| 2 | Group members depended on the page | Used-up segments are never members |
| 3 | Hosted and costing readers searched every barcode | Search is behind the same opt-in as the fields |
| 4 | Group members made responses grow without limit | Removed from lists, capped on the exact read. Grouping loads only the values of active splitting details |
| 5 | Cost-aware acquisition Undo ignored details | Same guard as ordinary Undo. Costing stays unmounted |
| 6 | An export made at 0037 no longer verified | Verified against the revision the archive records |

## 2026-12-28 — Phase 6b: Type detail writes, barcodes and group members (#178)

Implements the write side of Proposal v1.1 on the 6a schema. How it behaves is described in [ASSET-STOCK-METADATA.md](ASSET-STOCK-METADATA.md), the endpoints in [API-VERSIONING.md](API-VERSIONING.md).

| Topic | Decision | Why |
| --- | --- | --- |
| One new table, `segment_detail_changes` (0039) | It keeps the values that a detail change replaced | An exact Undo needs them, and they can be free text. Activity and receipts hold IDs and counts only; `packing_additions` requires a packing session, a box and one of three kinds |
| How long replaced values are kept | For 24 hours; less when Undo ran or the segment's details changed again. Then Undo is refused, and the next authorized detail write erases them; IDs and versions stay | Owner, 2026-12-28. They are old personal text, useful for one step back only |
| Erasing without a background job | Every detail write and Undo erases the household's expired values straight after authorization, before the request is validated, in its own short transaction | Owner, 2026-12-28, and second review of #257. A refused request rolls back its own transaction, and the erasing must not. Without authorization nothing is erased. The table in ASSET-STOCK-METADATA.md lists every case |
| Household export | The new table is excluded | An archive should not bring back values that someone replaced |
| Split primitive | `segment_identity.split_segment`, with `merge_back` as its reverse. It copies every column in `COMPARED`, the same list the merge guard uses | A new column cannot be forgotten in one of the two: a test fails until it is classified. Transfer, allocate and identify-one keep their own code, so their behaviour cannot change here |
| Archive and restore | A field (`archived`) of the ordinary edit | One versioned, receipt-backed operation instead of three |
| Version of a definition change | The definition's own version, not the Type's | Reads already return it. Renaming a detail does not make someone's edit of the Type's name fail |
| Version of a barcode change | The Type's version | Barcodes have none of their own, and `upc` is a column of the Type |
| Barcode writes | One PATCH with `add`, `remove` or `reorder` | A barcode never appears in a URL, so not in access logs. A stale list cannot drop a barcode it did not know |
| Key of a detail | Chosen by the client, unique for the Type including archived details | 6a's rule, confirmed by the owner, 2026-12-28. "Archive and create a new one" therefore needs another key; 409 `detail_key_used` says so |
| Archived detail | Takes no new value. Clearing its old value works | Archived means "no longer offered"; a wrong old value can still be removed without restoring the detail |
| Unused quantity | Part of a segment with the values it already has: 409 `no_change` | It would only create a twin. A whole-segment edit that changes nothing is accepted and advances the version, as other edits do |
| Who can undo | The account that made the change | Confirmed by the owner, 2026-12-28. The packing rule |
| Item history | Shows a change of Item details as `details_changed` with the number of units, and its Undo as `details_change_undone` | Owner, 2026-12-28. Never which details, a value, a segment or a person. Undo has its own kind, as for stock moves; otherwise history would show a change that no longer exists |
| Undo after the option was removed | Refused | The old value would have no label |
| Short text and Store | One line; a line break is refused | "Single-line text" in decision 5 of v1.1 |
| Receipts | A detail or barcode receipt returns IDs, versions, quantities and counts, not the values | 6a's rule. The client knows what it sent and can read the rest |
| Lock order | Segments by ID, then the Type, then the rest. Definition and barcode writers hold the Type exclusively; value writers share it. **Replaced on 2026-12-29: see "Lock order for Types and segments" below (#263)** | No option can be removed while a value that uses it is being saved, and two writers cannot both take the last of the 20 places |

- **`upc` rule.** `upc` is the first barcode, or null. Text that is no barcode stays in `upc` until someone edits `upc` itself; barcodes are kept beside it. The rule sits on the mapper, so the unmounted cost metadata service follows it too. Its code is unchanged.
- **Costing.** No costing file changed. The new service opens ordinary sessions, which already refuse a household with the costing contract; a test covers each write. The Undo guards that 6a added cover details written here.
- **History readers.** The new kinds need the same opt-in as the other detail reads, so the paused cost candidate keeps the history it had.
- **Frontend.** Eight transport methods in `localApi.ts`, because the build requires every operation of the contract to have one. No screen uses them. The item's history panel gets two labels, "Details changed" and "Details change undone", because its label list must cover every kind; showing the number of units is for 6c.

Existing tests changed: the PostgreSQL RLS table count 42 → 43; the schema head in the downgrade test; the excluded tables of the 0037 export check, which now allow for one added later; and two parameter names in the HTTP route parity check.

Second review of #257, decided by the owner on 2026-12-28:

| # | Finding | Decision |
| --- | --- | --- |
| 1 | #258 merged first and uses the same draft numbers | Main merged in; this change takes local v1 draft.41 and v2 candidate draft.6. The `purpose` field of #258 is unchanged |
| 2 | An authorized request refused by early validation did not erase expired values | Erase straight after authorization, before the request is validated, in its own transaction, for every detail write and Undo |
| 3 | The contract accepted a detail change without any change | `SetSegmentDetails` requires `details`, `purchasedOn` or `purchaseStore`. The other new request schemas had the same kind of gap: options for choice kinds, unit only for numbers, long text never splits, no repeated barcodes in a new order, one-line Store, and no empty text or malformed option key as a value |

- **Two places where the server was looser than its contract.** An edit with `options: null` is now refused. Creating a detail accepts null for `splitsDisplay` and `position`, as other creations do, and the contract now says so.
- **Why the requirement sits inside `allOf`.** With `anyOf` directly on the schema, the client generator turns the whole body into `unknown`, and 6c would get no type checking. The nested form validates the same. A type test in `localApi.test.ts` keeps it that way for both versions.

## 2026-12-29 — Household default currency (#251)

Each household has one default currency. It only prefills new money entries (screens: #240, #250). Every stored amount keeps its own currency.

| Topic | Decision | Why |
| --- | --- | --- |
| Existing households | No backfill. A household without a row in `household_settings` (0040) reads as CAD at version 1 | The inventory database has no list of households. They would have to be collected from every table, one without records would be missed, and PostgreSQL's forced row-level security would have to be lifted for it. The result for users is the same |
| First change | Adds the row at version 1 and changes it to version 2, in one transaction | `If-Match: "1"` works with and without a row, and two first changes at once cannot overwrite each other |
| Who can change it | New permission `boxtrack.household.manage`, granted to the HA-local owner | There was no owner or admin permission, only `add` and `update`, and in the hosted plan adults who are not the owner have `update` too |
| What it covers | Every action that only the household owner may do: household settings (#251, #240), turning workspaces on and off (#255), and later members and billing. New owner-only actions use it instead of adding a permission each | Owner, 2026-12-29. The name follows the existing pattern: what it is about, then the verb, as in `boxtrack.inventory.add` |
| Hosted, later | GroundCore's staged registration gets the permission before the hosted app has these actions. Proposal: guardians only. Household membership itself stays with GroundCore (DESIGN.md) | Until then a hosted caller is refused. The name is not stored in any record |
| Who can read it | Every member with access to the household | It prefills everyone's entries |
| Initial value | Provisioning takes an optional `--currency`. Without it nothing is stored, so it is CAD. This replaces the browser region hint of #251 | On HA-local an operator creates the household, without a browser |
| Two databases | The owner is in the auth database and the currency in the inventory database. The currency is saved first and the owner last | They cannot commit together. If either fails there is no owner, and running it again is safe |
| Household that already has a currency | Provisioning and import refuse another one instead of overwriting it | It can come from a restored export or from the owner |
| Region table | `currency_for_region`, for creating households in the app later. Every region gets its own currency, such as SEK for Sweden. CAD is for Canada, and for a region that is missing or unknown. Nothing calls it, and the region is never stored | Owner, 2026-12-29. The table is a copy of the current tender of 255 regions in Unicode CLDR 49.1.0, with its source, version and license, in `region_currencies.py`. It agrees with the owner's first table |
| Allowed codes | The 155 codes of ISO 4217 list one (published 2026-09-17) that people pay with. Funds, metals, units of account and test codes are left out | A fixed list, as decided. Both local OpenAPI files list the codes, and a test compares them with the server |
| Withdrawn codes | Cannot be chosen, but a saved one stays readable and importable | Codes are withdrawn over time, such as BGN in 2026. The database checks only the form: three capitals |
| Activity | `metadata_changed` on subject `household`, with the old and the new code | Codes are not personal data |

- **Import.** There is no household importer yet, only the export; it is #261. This change adds the part for this setting, `restore_household_settings`, for that importer to call. It checks the archive and the household, and restores code and version.
- **Costing.** A household with the paused costing marker refuses this read and this change, like every ordinary one.

Existing tests changed: the PostgreSQL RLS table count 43 → 44, the head revision, and the table sets of exports made before 0040.

## 2026-12-29 — One read and one write for a display group (#263)

Parts A and B of #263. A row `×N` can be several segments, and 6b's write changes one. Behaviour is described in [ASSET-STOCK-METADATA.md](ASSET-STOCK-METADATA.md), the endpoints in [API-VERSIONING.md](API-VERSIONING.md). The screen (part C) follows.

| Topic | Decision | Why |
| --- | --- | --- |
| Group token | A SHA-256 hash of the member IDs and versions, not the list itself | 200 members are more than 5 KB, which does not fit safely in a header. Nothing can be read from it. The server lists the members itself |
| Where the token is checked | Members are listed in a short transaction of their own. Then the Type is locked, then the members one by one in ID order. Then they are listed again, and that list must match the token | On MariaDB the first plain read of a transaction fixes what all later ones see. Listing and checking in one transaction would miss a segment that joined while the write waited for a lock |
| A member that was not locked | 412, even when the token matches | Switching a splitting detail off and on changes no segment version, so the first list can be too short |
| No migration | `segment_detail_changes` is reused: one row for each touched segment. The first row's ID is the change ID. Every row lists all of them in `previous_values` | That column holds what Undo needs, for as long as it needs it. Expiry, 6b's rules and the exclusion from the export apply without a change |
| Undo with a missing row | Refused with 409, whether the row was gone before or disappears while Undo waits for a segment. Without its first row a change has no ID any more: 404, as for any unknown ID | Every row is checked once it is locked, so an incomplete change is noticed and never undone in part |
| Superseded group change | A detail change of any touched segment erases the old values of all of them, also when the row of another segment is missing. If its own row is the missing one, nothing leads to the others: they are erased after 24 hours, and Undo is refused anyway | The group change can never be undone again, so there is no reason to keep them (owner rule of 2026-12-28) |
| Segments that already have the values | Counted as units, but not touched: no new version, no split, no history, not part of Undo. If nothing is left, 409 `no_change` | 6c-2's sheet does the same. Undo is then not refused because of a segment that was never changed. The write of one whole segment still accepts a change that changes nothing, as in 6b |
| Limit of 200 segments | For the read as well, with the same 409 `group_limit` | Confirmed by the owner, 2026-12-29. The sheet says so before someone fills it in, and the read stays small. Single segments of such a group can still be changed |
| Incomplete group read | Every listed member must be in the last query. If not, the whole read starts again, three tries at most, then 409 without a `reason` | Second review of #265. On PostgreSQL each query sees the latest data, so undoing a split in the middle removed a member. The read then gave the Store of the remaining one as shared by all |
| Limit and retry | A retry with the same key is answered first | A split can itself take the group over the limit |
| Archived details in the read | Included while a member has a value | Confirmed by the owner, 2026-12-29. 6b lets an archived value be cleared, and the sheet offers that today. #263 only names active details |
| "Not recorded" and a recorded "no" | Mixed, although both show as one row | The read compares what is stored, as merging does |
| Definitions in the read | Complete, with options and position | The sheet needs no second request |
| Read-only records | The values for a single unit; always the number of members that have each | #263. Never a value of one of several |
| Item history | One entry for each touched segment, so a change of 12 segments shows as 12 lines. The history read does not return the change ID | #263. The owner leaves it as it is for now, 2026-12-29 |
| Undo answer | `source` as before, the first segment for a group; `sources` lists all, only for a change of several segments | The answer for a change of one segment stays exactly the same |
| Shared code | Both writes use one function that splits, writes and records | Two versions of the same rules would drift apart. 6b's tests pass unchanged |

No costing file, hosted contract, permission or screen changed.

### Lock order for Types and segments (second review of #265)

Owner, 2026-12-29. Every write locks in this order, described in `lock_order.py`:

1. The receipt and, for packing, the session and its boxes.
2. The Type, or several by ID.
3. Segments, by ID.
4. Everything else.

| Topic | Decision | Why |
| --- | --- | --- |
| Detail writes | Hold their Type exclusively: a segment, a group, Undo, a detail of the Type, barcodes. So the detail writes of one Type follow each other | Two group writes lock different segments. With a shared Type, reds to white and whites to red could both pass the membership check and swap. Now the second one gets 412 |
| Cost of that | Accepted by the owner | Fine for a household. Other Types are not affected, and reads never wait. A detail write takes about 1.3 ms longer, a move one more statement |
| Other writes that need the Type | Share it, before their segment | A new segment, batch or asset makes the database lock the Type anyway, for the foreign key. That came after the segment, so such a write and a detail write could each wait for the other |
| Finding the Type first | Read without a lock. Detail writes do it in a transaction of their own. The others compare the version again after locking, and refuse with 412 if it moved | A segment's Type never changes. On MariaDB, later plain reads of the same transaction would otherwise be outdated |

| Write | The Type | Order before |
| --- | --- | --- |
| Details of a segment or a group, and their Undo | Exclusive | Segments first |
| Details of a Type, its barcodes, name and text | Exclusive | Never locks a segment |
| Move, all or some units | Shared | Some units: segment first, then the foreign key |
| Purpose, batch, serial number, identify one, purchase, warranty | Shared | Segment first, then the foreign key of a new segment, batch or asset |
| Production | Shared, every Type of its sources and results | Sources first, then the foreign keys |
| Add stock | Shared, by the foreign key alone | No conflict: it locks no existing segment |
| Use, and Undo of a packing action | None | No conflict: they never need the Type. They change or remove segments and add none |
| Costing services | Not changed | No conflict: they accept only households with the costing marker, and detail writes refuse those |

The test `test_every_write_locks_the_type_before_segments` runs each of these writes, except costing, while someone else holds the Type. It fails if one waits for the Type and already holds a segment.

### Lock order for settings (second review of #278)

2026-12-30. Every write of a setting locks in this order, described in `setting_values.py`. It shares nothing with the order for Types above but the receipt.

1. The receipt.
2. The settings it writes: their rows in `setting_types`, sorted by key, one by one (`lock_settings`).
3. The household's settings document, when it has one of these settings.
4. The values.

| Topic | Decision | Why |
| --- | --- | --- |
| What was wrong | A write locked only its own row, and read the other levels without a lock | A higher level could be locked between that check and the save. The value below then changed under a lock, with a receipt and a history entry, and applied after the unlock |
| Now | One transaction at a time writes a setting, at whatever level | The write below is refused with 409 `setting_locked`, or complete before the lock |
| Why the row in `setting_types` | It is there for every declared setting, also when no level has a value | A row that does not exist cannot be locked. PostgreSQL would also ask for the right to change a global value before it locks one, which a household must not have |
| Rights it needs | `UPDATE` on `setting_types`, as `SELECT … FOR UPDATE` asks on PostgreSQL. The server's account has it: it owns the tables, or has all rights on the schema. Nothing is granted, and the table has no row-level security and no household data | An installation that restricts that account must give it this right |
| Why not an advisory lock | The row lock ends with the transaction on both engines, also after an error | `GET_LOCK` of MariaDB belongs to the connection, not to the transaction. It would have to be released by hand after every commit and rollback, and a pooled connection could keep it |
| MariaDB | The lock comes before the first ordinary read of the transaction. The contract gate and the receipt before it are locking reads | The first ordinary read fixes what a transaction sees. After waiting, the check would otherwise see the values from before the wait. A test looks at the statements of every write |
| A write that forgets it | Does not run: `lock_setting` and the import check that the lock is held | So a later write cannot skip it unnoticed. Taking the settings one after the other is refused too, because the order would be lost |
| Both settings in the older contract | Locked together, also for a change of one | Its answer has both |
| Provisioning | Takes the same locks, for both settings of the document | It reads both |
| Import | Locks every declared setting, also those that the archive does not have | It restores a scope as a whole, or refuses one with other settings. Whether there are others depends on all of them. With only the archive's settings locked, an account could save another one between that check and the import (re-check of #278, finding 4). An import is rare, so that changes of settings wait for it is acceptable |
| An import below a global lock | Is possible | It restores what the household had. There it does not apply until the unlock, as every value below a lock |
| Cost | Changes of one setting wait for each other across all households. Reads never wait | They are rare and short. If a hosted instance ever needs more, writes at the last level could share the lock |

**For the importer of a whole household (#261).** There is none yet. The code notices neither mistake, so both rules have to be kept by hand.

| Rule | Why |
| --- | --- |
| Call `lock_settings` with **every declared setting before any ordinary read of any inventory table** in the transaction, not only before the first setting. `restore_household_settings` then finds them locked | On MariaDB the first ordinary read fixes what the whole transaction sees. A lock taken later still waits, but the import would then compare settings from before the wait |
| Never take these locks **inside a savepoint that can be rolled back** while the transaction goes on | PostgreSQL releases a lock that was taken after a savepoint when that savepoint is rolled back. Which settings are locked is remembered for the outer transaction, so the import would go on as if it still had them |

## 2026-12-29 — Barcode lookup: household, cache, online providers (#237)

One call per scanned barcode. The steps run in order, and the first hit ends it. The owner decisions in #237 are not repeated here. Endpoint and answer: [API-VERSIONING.md](API-VERSIONING.md). What an operator needs to know: [INTEGRATIONS.md](INTEGRATIONS.md).

| Step | Source | Runs |
| --- | --- | --- |
| 1 | The household's Types, by any of their barcodes, and their stock | Always |
| 2 | Global types: an interface with an empty answer, until #238 | Always |
| 3 | The instance-wide cache | Always |
| 4, 5 | Open Food Facts, UPCitemdb | Unless the household turned online lookup off |

| Topic | Decision | Why |
| --- | --- | --- |
| Same product, two codes | Only a 12-digit UPC-A and the same digits with a leading 0. Step 1 looks for both, exactly as stored | Settled. No other zeros are ignored. UPC-E is not expanded; see below |
| Normalised form | A 12-digit code gets a leading 0. Every other code stays as it is. It is the cache's key, and `code` in the answer | It is also how Open Food Facts stores its codes. The database refuses a 12-digit key, so one product cannot have two rows |
| What is sent online | Only a GTIN-8, -12, -13 or -14 with a correct check digit. Otherwise the online steps say `unsupported` | The camera also reads numeric Code 128, which can be a parcel, a serial or a membership number. Those are nobody else's business. It also saves requests for typing mistakes |
| Row-level security of the cache | None on `barcode_lookup_cache` (0041), as for `quantity_contract_gate` | It has no `group_id`. A policy would have to let every household in, and would only look like protection. What protects households is that the table cannot say anything about them |
| What the cache holds | Code, provider, name, brand, quantity, and the day on which the answer expires. A test lists the columns | No household, no account, no moment. The functions take no household, and run outside any household's transaction. The day tells a person with database access roughly when the answer was last fetched; no API returns it |
| How long | 180 days for a suggestion, 7 days for "nobody knows it" | #237. "Nobody knows it" is stored only when every provider has searched and found nothing, never after an error, a timeout, a skipped provider or the limit |
| What counts as "searched and found nothing" | Open Food Facts: 404 with its `product_not_found` envelope. UPCitemdb: 200 with its success code `OK` and no items. Any other answer is an `error`, also one that looks friendly | Second review, 2026-12-30. The 404 of a proxy, or an overloaded provider that sends an empty list, would otherwise hide a product for 7 days after the provider has recovered |
| A code that a provider does not take | An `error`, never stored, but no failure for the circuit breaker: UPCitemdb's `INVALID_UPC` and `NOT_FOUND`, Open Food Facts' `invalid_code` and its answer for a product of one of its other databases, such as cosmetics | The provider works. Three shampoos in a row must not switch off the lookup of food for 5 minutes |
| UPCitemdb's 404 `NOT_FOUND` | Not a miss | It is documented as "no matched item was found or wrong endpoint path", so it may mean that the address has changed, for every code. If the real service sends it for ordinary unknown products, those say `error` and are asked again at every scan. To check in the preview |
| Expired answers | Never used. Up to 20 are dropped each time an answer is stored | No background job. Each row is locked by its code first, in order. A `DELETE` with the date in its condition deadlocked on MariaDB with lookups that were storing an answer |
| Cache not available | The step says `error` and the lookup goes on | It is only a cache |
| Where the setting is | `online_lookup` in `household_settings`, true by default and without a row | Settled. The PATCH now takes one setting or both. A change of the currency alone keeps its request, receipt and history exactly |
| `canManage` in the settings answer | True when the calling account holds `boxtrack.household.manage`, otherwise false. Any member can read it | Owner, 2026-12-29. A screen can show a member the settings without the controls, instead of finding out from a 403. It grants nothing: the update authorizes every change itself |
| Where `canManage` comes from | Asked again for every answer, never stored: not in the household's row, a receipt or an export. The answer to a change has it too, and it is always true there | It is about the caller, and a permission can be taken away. A screen replaces its copy of the settings with the answer to a change, and would otherwise lose it |
| New fields in the settings answer | Optional in both contracts, although always returned | As in 6a: clients typed against the previous drafts stay valid |
| Off, but the cache knows that nobody knows it | The online steps still say `disabled` | The client can then say why there is no suggestion |
| Circuit breaker | Three failures in a row leave a provider alone for 5 minutes. Then one request, the trial, tries it; the others keep skipping it until that one succeeds. HTTP 429 counts as a failure. An answer counts only for the state in which its request was admitted, so a late one from before the circuit opened changes nothing. A trial that is not made after all is cancelled, and the next request can be the trial at once | Lookups overlap, and the quota can be used up just when a trial is due (second review, 2026-12-30). It is in this process, so it is empty after a restart, and several server processes each have their own. The cost is a few extra requests. A table would mean a write for every request |
| Limit of a provider | For the whole server, shared by all households: Open Food Facts 15 a minute, UPCitemdb 6 a minute and 100 in 24 hours. When it is used up, that provider says `rate_limited`, the next one is still asked, and the log says so once an hour | Owner, 2026-12-29. Providers count by address, and all households share the server's. The first version had 15 per household, so two households together could go over it, and Open Food Facts says that it may block such an address |
| Limit of a household | 30 online lookups in any 60 seconds. `BOXTRACK_LOOKUP_HOUSEHOLD_LIMIT` changes it | Owner, 2026-12-29. Only for fairness: one household should not use up what all of them share. It protects no provider. It matters for a hosted service, where it should be set well below the limits of the providers. With one household, those come first |
| What costs a provider's quota | A request that has begun. Everything that needs memory is set up first. Then it takes one of the provider's 4 places, then the quota. Whatever goes wrong before the request's thread has begun, both are given back, nothing is sent and the provider is not blamed | Second review and its re-check, 2026-12-30. While calls were hanging, scans used up the day without asking once. And a place that was lost while memory was short stayed lost until a restart |
| Where the limits are counted | In this process, like the circuit breaker. Answers from steps 1 to 3 do not count, nor does a provider that was skipped | A restart forgets the count of the day; UPCitemdb then answers 429, which counts as a failure. With several server processes each would allow the full number, so they need one shared count first |
| Time | 2 seconds per provider and 4 for all. Each request runs beside the lookup, at most 4 per provider | The standard library cannot limit how long finding a server's address takes, which without a network can be 10 seconds or more |
| No database transaction during a request | Step 1, the cache and the setting are read in short transactions of their own | A slow provider must not hold a connection |
| HTTP client | `urllib` from the standard library. No new dependency | One GET with a fixed form. Certificates are verified, a redirect is an error, and an answer has a size limit. It uses the server's proxy settings |
| UPCitemdb | The trial, without a key. `BOXTRACK_UPCITEMDB_KEY` switches to the paid address and to the limits of DEV, the smaller paid plan | Owner, 2026-12-29: only if it is small, and it is. The key is sent to UPCitemdb alone, never follows a redirect and never appears in a log or an error |
| Open Food Facts | API v3 | Its documentation recommends v3 for new integrations and calls v2 deprecated |
| Product without a name | A miss | A brand alone is no name for an item, and the next provider may know more |
| Text from a provider | One line, no control characters, at most 200 or 100 characters | Anyone can edit Open Food Facts |
| New outcomes in `attempts` | `circuit_open`, `rate_limited`, `unsupported` | #237 lists hit, miss, error, timeout and disabled. The screen needs to tell "try again later" from "nobody knows it" |
| Credit | `attribution` has a text, a link to the product and the licence, only for Open Food Facts | Its licence (ODbL) asks for it. Screens must show it with the suggestion |
| Size of the answer | The first 50 Types and stock rows, with how many there are | As the first page of the existing barcode reads |

- **Barcode in the address.** The endpoint has the code in its path, as #237 says, and so do the existing barcode reads in their query. An access log would contain it. The Mac preview writes none. Our own log lines never contain a barcode or a household.
- **Costing.** A household with the paused costing marker is refused before anything is asked, as in every ordinary read.
- **Not verified here.** The client of Open Food Facts follows the project's own server code and its expected test answers, that of UPCitemdb its published documentation. No request was made to the real services, in tests or by hand.

### Blocked for a hosted service (owner, 2026-12-29)

The lookup must not be mounted in a hosted service until both are settled. An HA-local install with one household is not affected. No code for this now.

| To settle | Why | A way out |
| --- | --- | --- |
| **Licences** | Open Food Facts data is under the ODbL, which asks for share alike when it is combined with other data, and a hosted cache is shared by all customers. UPCitemdb's terms allow use "for Customer's operations" and say nothing about storing answers | Ask both projects. A table for each provider would keep their data more clearly apart |
| **Scale** | All households share the server's address. 15 requests a minute, and 100 a day at UPCitemdb, do not serve many of them. The counters are also per process | A local copy of the Open Food Facts database, and a paid UPCitemdb plan. One shared count for all processes |

Details, as published: "For a service with many households" in [INTEGRATIONS.md](INTEGRATIONS.md).

### Why UPC-E is not expanded

Looked into on 2026-12-29 and left for an issue of its own. The arithmetic is small, but it is not safe:

- **The digits do not say what they are.** UPC-E and EAN-8 are both 8 digits with a check digit. Of all 2,000,000 valid UPC-E codes, 58% are valid EAN-8 codes too. When the sixth of the six middle digits is 5 to 9, all of them are. `01234565` is both: as UPC-E it is the UPC-A `012345000065`, as EAN-8 it is another product.
- **Guessing is worse than not finding.** A wrong guess suggests another product, and "nobody knows it" would be stored for the wrong code.
- **Expanding only the clear 42%** would work for some packages and not for others, for no reason that a person could see. It would also weaken the check that catches typing mistakes: about one in twenty wrong EAN-8 codes that start with 0 or 1 is a correct UPC-E.

| Today, for a typed UPC-E code | |
| --- | --- |
| The household has it, stored as typed | Found |
| It is also a valid EAN-8 | Sent as typed, and usually not found |
| Otherwise | `unsupported`; nothing is sent |

For the issue: the person can see which kind it is, so ask when both are possible, or show both answers. The camera already refuses UPC-E, so this is about typed codes only.

Existing tests changed: the exact comparisons of household settings, which now have `onlineLookup` and `canManage`; the head revision; the excluded tables of the export; the path parameters in the HTTP route parity check; and the fake server in `HouseholdCurrencySettings.test.ts`, because a change may now leave the currency out.

## 2026-12-30 — Settings registry: types, values and levels (#274 phase 1)

Settings are declared in code, stored per level, and resolved by one rule. The design is the owner's, in #274, and is not repeated here. Endpoints: [API-VERSIONING.md](API-VERSIONING.md).

| Level | Who may change it | Where the value is |
| --- | --- | --- |
| Global | `boxtrack.instance.manage` | One row for the instance, with the zero UUID as household and scope |
| Household | `boxtrack.household.manage` | One row per household |
| User | The account itself | One row per account **in a household** |
| Device | The browser | Never on the server |

| Topic | Decision | Why |
| --- | --- | --- |
| Where a setting is declared | `setting_types.py`: `SettingKey` names it, `SETTING_TYPES` says the rest | A typo in Python is an AttributeError, and in the web app a type error, because both contracts list the keys. A test walks through the code for keys that are not declared, and another compares the contracts |
| When `setting_types` is written | By `migrate.upgrade`, after the migrations and also when there was none to run. Never by the API at startup | A new setting needs no migration. That the API writes no schema or catalogue at startup is an existing rule |
| What reads `setting_types` | Nothing but the foreign key of the values. The declaration in the code counts | A second source could disagree with the first. A type that is no longer declared stays, because values may refer to it |
| Resolution | Global, household, user: the most specific level with a value wins, up to the first locked one. Without any, the default. A level that the type does not have is ignored | #274 |
| Lock | Only where the type is lockable, with a value, and with another level below. Values below a lock stay stored, do not count, and cannot be changed or reset: 409 with the reason `setting_locked`. They count again once it is unlocked | An unlock then restores what everyone had |
| Reset | `value: null`. The row stays, without a value | Its version goes on. If the row were deleted, the version would start again at 1 and an old If-Match could fit |
| No row | Reads as version 1, so the first change sends `If-Match: "1"` | As in #251: no backfill, and two first changes at once cannot overwrite each other |
| A stored value that does not fit its type, at any level of the type | An error for reading and for changing, never the default. The same for a lock without a value. A withdrawn currency still fits, as in #251 | The default would, for example, turn online lookups back on. The value has to be repaired in the database |
| JSON null | Refused by the database, with and without a lock. "Says nothing" is SQL NULL only. If one is stored nevertheless, it reads as a value that does not fit | JSON null is not SQL NULL, so it passed for the value that a lock needs, but read as "says nothing". The lock then did not count, and online lookup was on (second review, finding 2) |
| JSON null in an export or import | A household that has one stored is not exported, and nothing is imported into it. It has to be repaired first | In Python both nulls are `None`. The archive would say "reset", and the restored household would look up online again (re-check, finding 5) |
| **Old columns: dropped** | `household_settings` keeps only the household and the version | A second copy would go stale without anyone noticing. An old server that still runs now fails, instead of writing where nobody reads. Every value is read back and compared before the columns go. The way back is the backup, as for every migration |
| Version of the household settings | Stays in `household_settings`. Every change of one of its two settings advances it, through either contract | A `PATCH` of both settings counts once, which cannot be computed from the versions of the values. It is also the row that such changes lock first |
| Which households the migration touches | Those with a row in `household_settings`. Both values move, with the version of the row, also when they equal the default | A row without a change is not distinguishable from a choice. Every household keeps its answer, also if a global value is set later. A reset lets it inherit |
| Household settings and a global value | The older read returns the value that applies. `canManage` still only says who has the permission. A `PATCH` of a setting that is locked for the instance gets the 409 above, and changes nothing else either | Without a global value, nothing differs from before |
| Who administers an HA-local instance | The local owner, through the new permission `boxtrack.instance.manage` | There is exactly one account, and whoever operates the server created it. It is a permission of its own, never implied by `household.manage`, so that a hosted household owner does not get it. Confirmed by the owner, 2026-12-30 |
| Row-level security | Forced, with one policy per level. Everyone reads global rows; writing them needs a marker that only the admin's write sets. An account's rows need the household and the account | On MariaDB every statement names its scope. As with `boxtrack.group_id`, the server sets these markers, so they guard against a wrong query, not against a wrong permission check |
| User values belong to an account in a household | As `workspace_preferences` and `recent_views` | The export of a household can contain them, and no household learns anything about an account elsewhere. In a hosted app with several households, a person would choose for each. Confirmed by the owner, 2026-12-30 |
| History | Household and global changes: the key, the level, the version and the values. Of free text only the key. Changes of an account's own values: nothing | Every member may read the household's history |
| Where a global change is recorded | Receipt and history are in the household through which the admin made it. The value itself has the account and the time | Both tables belong to households. With one household this is complete. A hosted instance needs a history of its own first |
| Export | `setting_values` of the household and its accounts. Not the global ones, and not `setting_types` | They belong to the instance |
| Import | `restore_household_settings` now restores all of it. It takes older archives as the migration would. Each scope is restored as a whole, or refused when it has other settings | Account IDs are kept. An importer for other accounts has to map them (#261). An archive from before 0042 is refused after provisioning with `--currency`: provision without it before an import. An archive with one setting twice at the same level and scope is refused before the database is used (second review, finding 3) |
| Foreign key into a table that is not exported | Allowed for this one pair, by name, in the unit test | Every instance has the declared types, and the import refuses a key that is not declared |
| The two new local endpoints | Under a household, also for a global value | The session, the admission checks, receipts and history all belong to a household |

**Confirmed by the owner, 2026-12-30**

1. The local owner is the admin of an HA-local instance, through `boxtrack.instance.manage`.
2. A user value belongs to an account in a household, for now. If one value for all households of an account is needed later, that is a new level, not a change of this one.

- **After the upgrade** an older server version no longer works with the database. Stop it first, as for every migration.
- **Costing.** A household with the paused costing marker refuses these endpoints too, also for a global value.
- **Labels.** The registry names the texts by key. The texts themselves come with the generated screen (phase 2).

Existing tests changed: fixtures that wrote the two old columns, or read them; the checks of the dropped columns, now on `setting_values`; the PostgreSQL RLS table count 44 → 45; the head revision; the table sets and the foreign key rule of the export; the path parameters in the HTTP route parity check. The Mac preview's check for an empty database ignores the declared types, and nothing else that is new. No comparison of an answer, receipt or history entry of the household settings changed.

## 2026-12-31 — Store names for suggestions (#272)

`GET /stores` for the Store field. Endpoint: [API-VERSIONING.md](API-VERSIONING.md).

| Topic | Decision | Why |
| --- | --- | --- |
| Where the names come from | `asset_purchases.store` and `placements.purchase_store`, read each time | #272. No list of stores to manage, so no table and no migration |
| Where names are compared | In Python: trimmed, then `casefold`. The database only counts equal texts | One rule for both engines. `LOWER` and equality depend on the engine and its collation. MariaDB's default would make "Café" and "Cafe" one store, PostgreSQL would not |
| Counting on MariaDB | Grouped by the bytes of the text | For the same reason. The most used spelling could not be told otherwise |
| What one use is | One record: a purchase, or a stock record. An item with the same store in both counts twice, and splitting stock adds a record | It only orders suggestions |
| Used-up stock | Counts | The household has used that store |
| Equal counts | By name; between spellings by the text itself | The list does not change its order between two reads |
| `stock_acquisitions.store` | Not read | It belongs to the paused costing. To add when costing is activated |
| Opt-in | `local_store_names` in `create_read_routes`, off by default | The hosted service shares the routes and does not get this one |
| What was typed | In the address, as in every existing search | An access log would contain it. The Mac preview writes none. Our own log lines contain neither the text nor a store |

## 2027-01-01 — Generated settings screen (#287, #274 phase 2)

The settings screen consumes the generated Settings read and writes one setting
at one level with its current version. Global changes remain Administration's
scope. Household rows edit the household level, and other rows use their most
specific non-global level. The existing Scanner device preferences stay local.
The server remains authoritative for authorization and effective values.
A stale write refreshes the effective values and retains the attempted choice
for an explicit retry with a new key; uncertain writes refresh without replay.
The existing Account URL redirects to Household; sign out stays in the avatar.
Warranty policies retain their original URLs and return to Household; workspace
module groups continue through the existing slot.
