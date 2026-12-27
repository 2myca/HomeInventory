# Counted-stock packing and transfers — draft.6

First ordinary counted-stock slice; not a full stock/batch/asset or
production workflow. Two operations deliberately distinguish acquisition
from relocation. Neither is mounted in a deployment.

* POST /groups/{groupId}/containers/{containerId}/placements records newly
  counted stock using existing same-household catalogue and box. Positive
  integer quantity (1..2147483647), optional notes up to 2000 characters,
  server UUIDv7 and version 1. Add permission. A distinct placement is
  created: no automatic merging of notes, purchase lots or provenance.
  Existing physical stock must use transfer, not add. No implicit stock
  destruction or quantity adjustment.
* POST /groups/{groupId}/placements/{placementId}/transfer relocates
  positive existing quantity to exactly one authorized box or loose-stock
  physical location. Supports packing loose stock, unpacking to a shelf,
  and moving stock between boxes. Requires update permission and current
  quoted If-Match; missing 428, stale 412, insufficient quantity/same
  destination 409. Full move retains ID and increments version; partial
  move decreases and versions the source, creates new version-1 placement
  for moved quantity. Return {remaining: Placement|null, destination:
  Placement}; total quantity for the item is conserved. Preserve stock
  notes; clear destination location note and redundant destination location
  when boxed. Legacy rows with both container and location retain their
  original fields until moved; container takes precedence. Zero legacy
  quantity remains readable but cannot be transferred.

Both require live area access and enabled app, explicit current
permission. Household and account come from authenticated context.
Use existing scoped 24h Idempotency-Key mechanism for both operations;
fingerprint includes path IDs, payload and source expected version on
transfer. Same-key retry returns original response after permission
recheck, before current-version comparison; changed payload conflicts.
Use fresh keys per logical action, mandatory for offline queued writes.
Do not retry an uncertain expired action without reconciliation. No
receipt, stock mutation or split is committed separately. SQLAlchemy
version_id_col checks old source revision when flushing; stale writers
roll back the entire transaction. PostgreSQL RLS remains enabled.

Alembic 0005 adds only positive version column/default 1 to placements.
No existing counts, identities or location fields are rewritten. Both
database engines test pre-version rows, cross-household references,
insufficient quantities, same destination, replay, conservation,
competing transfers, rollback after flush and permission revocation.

Decisions for review: integer counted stock only; distinct placements
instead of implicit coalescing; notes copied for a split, location note
cleared at new destination. Existing legacy metadata migration, units,
batch/serial tracking, stock adjustment/disposal, activity history,
container moves, real HTTP write adapter and GroundCore lifecycle/outbox
remain separate gates. No HA or production data change.

## Local HTTP checkpoint

Both counted-stock operations are exposed in the isolated authenticated
HA-local app (local draft.4); see INVENTORY-HTTP.md. Real MariaDB HTTP tests
cover acquisition replay, partial unpack, full repack, preserved quantity,
rollback, stale version and inaccessible destination. No deployed routes.

## Persistent packing continuation — local draft.11 (review)

A personal active packing target is distinct from recent views, a stock
acquisition, or a verified box contents status. GET/POST packing-continuation
is local-only, authenticated, account/household scoped with current owner
checks; writes require exact Origin/CSRF. Additive migration 0011 stores
one target and UUIDv7 session token, with scoped box foreign key and
PostgreSQL forced RLS. A null target explicitly finishes; changing targets
requires matching expected session token. A stale token returns 409;
refresh rather than blindly retry. Switching to a different box requires
explicit UI confirmation. Opening a box does not start packing. Start
from Add items to box; cancel the current form to pause while retaining
the active target. Dashboard resumes by loading the current box and
opening the existing protected stock acquisition form. Finish packing
clears the target only, not stock, box version or verification state.
Existing stock receipts and permission checks remain authoritative; no
new acquisition or undo semantics. This persists the active target,
not unsaved form fields, retry keys or a list of per-session additions.
Do not repeat an uncertain stock request after reload without reviewing
inventory. UPC camera, photo capture, quick item creation, keep scanning,
recent additions and undo remain separate UI/domain work. CI and browser
acceptance pending. No production migration or hosted route.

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

## Phase 3a-1 packing screen (#190, 2026-12-20)

New packing screen and quick capture on today's one-box continuation.
No server, API, migration or permission change. Every write reuses an
existing endpoint, its idempotency key and its uncertainty handling.

**Add vs move is explicit, decided by the tapped row** (owner
correction, 2026-12-13). There is no hidden default:

| Tapped result row | Save does |
|---|---|
| Stock row: `{item} · {key details} · {place path} ({qty})` | Versioned transfer of the chosen quantity from that placement into the active box (partial when less than available), with If-Match and the session token |
| Type row: `{item} · add another` | Acquisition of a new unit of that type into the active box, with the session token |
| Always last: `+ New item: {typed}` | Catalogue create, then acquisition, each with its own key (even if similar items exist) |

- Stock rows exclude the active box and zero quantities. A stock row's
  quantity is capped at that placement's quantity.
- The packing **area** ("Packing from …", optional) only orders stock
  rows (area and its descendants first). It never changes what Save
  writes. It is stored on this device per account + household + session
  in localStorage (`stores/packing.ts`), not on the server (3b).
- Packing never changes the **box's own location**.
- Box contents are grouped per catalogue item; quantities of the same
  item's placements in the box are summed (×5 + ×1 → ×6). Grouping is
  display only and never merges records.
- Photo: camera first (`capture="environment"`), Skip photo is one tap.
  Resized on the device (longest edge 2048 px, JPEG 0.85, stepping down
  to fit the existing 1 MiB upload limit). An undecodable photo (e.g.
  HEIC from the library) is reported and capture continues without it.
  The photo is linked after the stock save through the existing media
  upload; a failed upload never loses the item ("Saved without photo ·
  Retry photo"). After an uncertain upload, Retry first re-reads the
  gallery and does not upload again if its version changed.
- A create that succeeded is re-selected as "add another", so a retry
  after a definite stock failure never creates a second definition.
- Undo toast after each save uses the existing guarded undo endpoint with
  its own key. A strict-check refusal (409) shows "Changed by someone
  else. Can't undo." and refreshes; it does not weaken the check. An
  uncertain undo keeps the exact same-key retry. The session list keeps
  Undo with confirmation for older actions.
- Live refresh: about every 10 s while visible, and on focus or when the
  page becomes visible; never while a write is in flight; stale box or
  route responses are discarded. "Updated" marks changes made elsewhere.
- Navigation lock and "Switch box" confirmation are unchanged (3a-2).
- Continuation state (active box, session token, switch target) moved
  from LocalInventoryView to `stores/packing.ts` without semantic change.

## Phase 3a-2 packing flow (#190)

- Grouped contents retain the actual source placements; Move to another box
  and Set aside require a single exact placement/version and positive quantity
  capped by that placement. Set aside uses the selected area or an explicitly
  chosen location; remembering that location is opt-in. Neither changes the
  box location. The existing server only accepts packingSessionId for
  **inbound transfers to the active box**, not outbound or loose-location
  transfers. Therefore these two actions use the ordinary versioned transfer
  with a fresh receipt key; the descriptor is session-scoped on the device,
  but no personal history entry or guarded Undo is available for them.
- Done with this box reads current contents and all pages of session history
  before finishing the continuation. Summary counts distinguish current item
  types, confirmed non-undone addition actions, and new acquisition actions
  (not mixed-unit stock totals). Print, Place and Pack another reuse existing
  routes and operations; Done returns to Pack. No "closed" server state.
- Pending create, acquisition, transfer and undo requests are stored before
  dispatch (kind, path ids, exact body, key, version, label, start time);
  no closures. A late response from an unmounted screen does not clear the
  descriptor. Resume offers Retry only within the existing 23-hour safe
  window, or Review after authoritative contents/history refresh. Conflicts
  require review; no fresh key or updated version is generated on retry.
  A recovered catalogue create is not followed by an implicit acquisition:
  choose add another explicitly after reconciliation. The original photo
  draft is not persisted. Other forms' navigation locks remain.
- Session preferences and pending descriptors use account + household +
  session keys; finish/switch removes the former session and load prunes
  other sessions in the same account and household. The Now packing bar
  resumes the current continuation on other screens. A unique exact barcode
  type is preselected only when its stock query returned no stock, and
  still requires Save. No implicit transfer or acquisition is sent.

## Phase 3b-1 server: multi-box packing sessions (#215, 2026-12-22)

Server only; the UI follows in 3b-2. Implements "Proposal v1: API and
migration" as amended by "Owner decisions on Proposal v1 (2026-12-21)".
Additive: the legacy `GET`/`POST /packing-continuation` responses are
byte-for-byte unchanged, and the cost candidate (`cost_packing.py`) is not
extended.

**Session model.** A personal session is still the account's
`packing_continuations` row; `container_id` stays the **active** box. Its
open boxes are its `packing_session_boxes` rows without `closed_at_ms`,
plus the active box (a legacy-started active box has no row and is
implicitly open, so one-box sessions behave exactly as before). Rows of a
session that is no longer current (finished, or switched by the legacy
endpoint, which still mints a new session ID) are history and never count
as open. Lock order for every write: continuation → session boxes by
container ID → placements by ID → box Closed state.

**Box states** (derived; one projection, `box_states()` in
`packing_states.py`, shared by the two packing-state reads and the per-box
entries of `GET /packing-session`). Packing state is its own read, never
part of the versioned box record, because it changes without the box
version changing (#215 Amendment 2). Box detail, list, create/update and
the legacy continuation responses are unchanged.

| State | Rule | Precedence |
|---|---|---|
| `closed` | Row in `container_packing_states` | 1 |
| `packing` | Open in at least one current session; `packingBy` lists who | 2 |
| `empty` | No positive placements | 3 |
| `open` | Has contents, not closed, nobody packing | 4 |

`packingBy` is a separate list (decision 3) and is filled even when the box
is closed. `closed` is `{at, byName}` or null. Names come from a
deployment display-name adapter (HA-local: the local owner's username;
unknown accounts read as null).

| Closed-state rule (decision 2) | Where |
|---|---|
| Anyone with update permission can close any household box; already closed is a no-op | `POST …/boxes/{c}/close` |
| A write that **adds** stock to a closed box clears Closed in the same transaction, with a `packing_state` activity (`reopen`, `stock_added`, actor = writer) | acquire, transfer destination, undo restoring into a box (session or ordinary) |
| A box whose positive placements reach zero clears Closed (`reopen`, `emptied`) | transfer source, consume, undo removing stock |
| Opening a closed box into a session does **not** clear Closed; the first save does | `POST …/boxes` |

Other stock paths (placement corrections, production, the unmounted cost
candidate) do not apply the Closed rules yet.

**Endpoints** (local v1 and v2 specs, identical operations):

| Endpoint | Body | Result / rules |
|---|---|---|
| `GET /groups/{g}/packing-session` | — | `{sessionId, area, activeBoxId, boxes: [{box, openedAt, state, packingBy, closed}]}`; empty session = nulls and `[]` |
| `POST …/packing-session/boxes` | `{containerId, expectedSessionId\|null}` | Opens a box (starts a session if none) and makes it active; same session ID. Defensive bound 200 open boxes (`open_box_bound`) |
| `POST …/packing-session/active` | `{containerId, expectedSessionId}` | Switch active among open boxes (`box_not_open` otherwise); no new session ID |
| `POST …/packing-session/area` | `{locationId\|null, expectedSessionId}` | Set/clear area; same-household location (404 otherwise); deleted location reads as null |
| `POST …/packing-session/boxes/{c}/close` | `{expectedSessionId\|null}` | Writes Closed (household), removes the box from this session, next open box becomes active; closing the last open box ends the session |
| `POST …/packing-session/boxes/{c}/reopen` | `{expectedSessionId\|null}` | Clears Closed; does not add the box to a session |
| `POST …/packing-session/finish` | `{expectedSessionId\|null, closeBoxes}` | Ends the session; `closeBoxes: true` closes every open box |
| Acquire/transfer with `packingSessionId` | existing | **Into** any open box → `acquire`/`transfer`; else **out of** an open box (to a box or a loose location) → `transfer_out` with before/after snapshots; else 409 `box_not_open`; stale token 409 `session_changed` |
| Undo | existing | Allowed while the addition's box is open in the current session; all strict snapshot checks unchanged; `transfer_out` undo restores the source exactly (recorded in item history as an undone stock move) |
| `GET /groups/{g}/containers/{c}/packing-state` | — | `{containerId, state, packingBy, closed}`; strong `ETag`, `If-None-Match` → 304; 404 when missing or not in the household |
| `GET /groups/{g}/packing-states?containerId=…` | 1–100 IDs (400 otherwise) | `{data: [...]}` in request order, duplicates once; unknown or other-household IDs omitted without revealing existence |
| `GET /containers/{c}/stock` | — | Strong `ETag` over the exact page; `If-None-Match` → 304 (no body). `Cache-Control: no-store` stays, so clients send `If-None-Match` explicitly |

Session POSTs: exact Origin/CSRF, no query, `If-Match` or
`Idempotency-Key`, exact body, compare-and-set on `expectedSessionId`
(null when there is no session), live update permission. GET: live area
access (all three reads). Session conflicts keep status 409, code
`CONFLICT` and the same detail, plus an additive `reason`; every other
problem body is unchanged.

**HA-local scope.** HA-local has one account (the local owner), so two
partners there share one session. The two-account partner scenario is
covered at the service level on both engines.

**Export.** See [INVENTORY-EXPORT.md](INVENTORY-EXPORT.md): the new
household export of the inventory database includes
`container_packing_states` and excludes the session tables (decision 5).

## Phase 3b-1b: box counts and history box/category (#215 Amendment 3, 2026-12-23)

Server only; no migration and no write-path change. Additive read fields.

| Read | Field | Meaning |
|---|---|---|
| `box_states()` → `GET /packing-session` (per open box), `GET /containers/{c}/packing-state`, `GET /packing-states` | `itemKinds` | Distinct catalogue items with positive stock in the box (count and measured) |
| same | `countedUnits` | Sum of positive **count-unit** quantities in the box, decoded with the shared storage decoder (`stored_quantity`), so compat and canonical contracts agree. Measured quantities (g, mL, mm) are never summed |
| `GET /packing-continuation/{s}/additions` (account-private) | `containerId` | The addition's box: destination for `acquire`/`transfer`, source for `transfer_out` |
| same | `itemCategory` | The catalogue item's **current** category, or null |

- The three box-state reads share the one projection, so they always agree.
  The per-box ETag covers the whole record, so it changes when either count
  changes, even when `state` does not.
- History still selects only the minimized projection; receipts and
  snapshots stay internal, and account privacy (RLS on PostgreSQL, explicit
  account predicate on both engines) is unchanged.
- In both local specs, `itemKinds`/`countedUnits` are required on
  `PackingState` and `PackingSessionBox`. `containerId`/`itemCategory` are
  listed on `PackingAddition` but not required, so older responses and the
  existing typed web fixtures stay valid; servers from 3b-1b always send them.
- Unchanged by design: session POSTs still reject `Idempotency-Key` and
  `If-Match` (compare-and-set only; clients reconcile by re-reading), and
  the batch `packing-states` read has no ETag.

## Phase 3b-2 screens (#190, #215 Amendment 3)

The client uses GET /packing-session and the six session POSTs. Session
mutations serialize in the packing store, use exact CAS bodies and CSRF,
and deliberately **never** send receipt or version headers. After an
ambiguous response, re-read session state (and per-box state for close /
reopen); confirm only the intended observed result. Otherwise show a
plain retry message. The stock descriptor/replay path, safe window,
versions, quantities and strict Undo remain unchanged. The existing
legacy continuation wrappers remain for compatibility; history still uses
the legacy additions read.

Open boxes appear in non-scrolling tabs: desktop shows number, label and
itemKinds (distinct positive item types); phone shows number and count.
The active tab remains visible, with other accounts represented by an
initial and their names in the accessible label, and a lock for Closed.
Overflow becomes a +N more button opening the existing All open boxes
BottomSheet. Box lists and the sheet retain state and name pills. The plus action
offers next-number creation through the existing authorized box form or
the paged existing-box picker. No UI cap. States are independent of
versioned container records (including Closed with an active name pill).
Lists use page-local batches; a batch has 1–100 IDs, chunked only for
larger open sessions. Active stock and per-box reads retain the last
ETag for their exact resource/page; 304 retains data. The batch remains
unconditional per Amendment 3. Poll about every 10 seconds while visible,
paused during writes; changes to counts/state or contents show Updated.

Legacy device-local area is migrated once when the current server session
has no area; server area wins otherwise. After migration the device stores
only stock recovery descriptors and created-item markers. Sign-out
removes every packing session storage key scoped to that account.

Capture explicitly selects the stock/type/new row as before. Into offers
open boxes; newest non-undone inbound acquire/transfer of the same
current category suggests its destination if still open; otherwise the
active box. The chosen target and session token are used on Save; the
source cannot also be the target. A previously Closed box reopens when
stock is added, without a confirmation prompt; an informational toast
reports the observed prior Closed state. Move and Set aside include the
session token and offer guarded Undo when the confirmed history entry is
available. Done with this box first reads current contents. An empty,
non-truncated box stays open unless Close it anyway is chosen; Keep packing
and Switch to Box do not close it. Packed boxes close before the summary,
which shows kinds (a lower bound when truncated), confirmed packed and new
acquisition actions from this session, and previews the first three names.
Remaining boxes stay in session, next active. Reopen in that summary clears
Closed and opens/selects the removed box; Back to Home uses guarded
navigation. Finish packing asks whether to close all open boxes (checked
by default). Manual Reopen from the active box menu clears Closed without
changing session membership.
