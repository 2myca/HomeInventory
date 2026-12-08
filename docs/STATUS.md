# BoxTrack — Status

Updated 2026-12-08. **HA-local delivery first.** Start a new development session with [RESUME.md](RESUME.md).

## Current continuation checkpoint

**Verified base:** PR #96 squash-merged at
`bc960c7436d96228dc2151bccbede7a62f5f0df0`. Both workflows passed
on head `5af72e23e1708a7855773775d3b2ff097c3cfbf5`:
[Vue](https://github.com/2myca/HomeInventory/actions/runs/48131373954),
[Mac runtime](https://github.com/2myca/HomeInventory/actions/runs/48131373773).
No open PR at start. Owner said continue; full owner-browser retest of
the blank-page correction has not been reported. Keep that acceptance
open, do not infer it from CI or owner merge.

**Current candidate:** `local-exact-stock-read`. Local draft.24 adds
GET placements/{placementId} under existing authenticated local read
composition, closed PlacementInformationEnvelope with existing
SearchMatch projection (item, placement, nullable container,
effectiveLocationId). One exact group-scoped query and composite
same-household joins; fresh live access, UUIDv7, no paging/query,
no-store and existing minimized missing/denied errors. Hosted
draft.8 unchanged; shared schema Alembic 0020/auth 0003 unchanged.
No new metadata, mutation or backfill. Tests cover both engines,
identical IDs in different groups, zero stock, boxed/loose location,
live access, exact HTTP read/schema, invalid/foreign/missing input.
New UI route
`#/groups/{groupId}/items/{itemId}/stock/{placementId}` selects
one actual placement from item stock list or direct entry/reload.
Exact read independent of current page, verify item/placement/group
and optional container identities. Visible selected stock panel
distinguishes placement quantity from catalogue aggregate, current
location, optional notes and supported existing move/asset/purchase
actions, refresh exact record after changes. No automatic write.
Return to all stock goes to parent item URL. Missing/mismatched
record shows error, no actionable substitute. Existing modal write
guards remain. Selected stock action-specific suffixes are NOT
implemented yet; other existing action entry points unchanged.
Test-first real-engine/HTTP/Vue regressions authored; CI pending,
no local execution or physical browser acceptance claimed.

**Owner UX priorities:** every meaningful function addressable;
shared typed/category/capability-driven domain across Inventory,
RV, Belongings etc. wherever semantics match. No cloned quantity or
authorization by category. Preserve modal context and retry/version
guards. Pause warranty calculation for UX. Existing workspace,
resource, packing, placement, box/location/catalogue action URLs
remain. See DESIGN.md, UX.md, UI-DESIGN.md.

**Next concrete slice:** add exact selected-stock action intents
for move, individual asset and purchase/warranty via the new
placement information read. Read localRoutes.ts/tests,
LocalItemInformation.vue, LocalReferenceManager.vue,
LocalInventoryView.vue, localApi.ts, LocalIndividualAsset.vue,
LocalAssetPurchase.vue, LocalMovementForm.vue, local draft.24,
and LocalApp.test.ts. Direct links must open the correct authorized
placement with current eligibility/version; no action on entry,
no draft/retry/session data. Restore originating item/stock/box/
Find context on close, preserve unresolved guard, no arbitrary
first-page selection. Include box and Find stock actions where
appropriate in a reviewable increment. Then remaining functional
entries and catalogue/selected-instance/box visual redesign toward
owner's tomato sauce mockup; actual photos, real fields/actions,
no fabricated lot or expiry. Browser visibility checks, owner
acceptance and real-browser smoke consideration remain important.
Ask owner on meaningful design tradeoffs.

**Deferred after UX:** warranty expiry and reusable extension
policies, shared receipt/default currency questions in
ASSET-STOCK-METADATA.md; then lots/expiry and reversible allocation
(ten jars for sale -> nine sale + one pantry, ten total same lot).
Asset unlink/archive, broader undo, history retention, system media,
private gift ACLs, UPC/EAN camera, HEIC, capability-driven
workspaces and HA-local release readiness outstanding.
No hosted activation or unapproved legacy mapping.

**Mac/HA boundaries:** after merge git pull and bash modern-dev.sh
preserve disposable data and CA. Legacy HA 3.6.9 and real data
unchanged. Verify backup/restore, migration and old QR/printed
numbers before approved cutover. No GroundCore changes, deployment
or production migration.

**Historical log below:** earlier sections preserve evidence and may contain
superseded next steps, package versions or proposed behavior. The current
checkpoint and live GitHub state take precedence.

## Current delivery priority and GroundCore integration

Home Assistant with its own local sign-in is the first shipping target. Cloud service integration is deferred until needed, following the tagged `packages-v0.7.3` APPS.md. Toolkit tag `spec-v0.7.0` is pinned in `spec/requirements.txt`. The current cloud/development API and handwritten draft API spec are **not yet** a production GroundCore implementation. The toolkit-generated app specification uses the agreed cloud household `groupId` and `/api/boxtrack/v1` namespace.

## Home Assistant compatibility and authentication security

HA add-on version **3.6.9** adds `groundcore_authentication_disabled` (default `true`) and `groundcore_origin` (currently inert). HA-local mode continues to use the existing single-user MariaDB and UI, without household sharing.

When the option is `false`, this version stops before database initialization, synchronization or web-server startup: **real GroundCore gateway sign-in is not integrated yet**. The unauthenticated Flask server separately requires an explicit HA-local deployment configuration and refuses to load in cloud/GroundCore mode. There is **no fallback** to HA access if GroundCore cannot be reached. GroundCore household data is never exposed by the local HA mode.

See [GROUNDCORE-INTEGRATION.md](GROUNDCORE-INTEGRATION.md) for pinned package contracts, configuration and outstanding integration requirements.

## Legacy printed-box resolution (Step 11, PR #19)

PR #18 is merged; a second PostgreSQL connection can independently audit committed staging data, including printed box-number mappings. PR #19 adds `tools/domain/legacy_box_resolver.py`, a private read-only lookup for existing numbers. It requires an explicit household/source-installation permission decision, strictly parses `?box=N`, and returns only the opaque mapped container identity. Wrong-household and unknown numbers reveal no private inventory; denied permissions fail closed. **No public Flask route or HTTP redirect has been added.**

The decision object is a future authorization adapter boundary, **not itself GroundCore authentication**. GroundCore must supply a verified server-side decision before it can be used in the cloud. See [LEGACY-BOX-RESOLUTION.md](LEGACY-BOX-RESOLUTION.md).

## Migration status

The verified offline full HA ZIP contains **2,765 preserved source records**, **26 rooms**, **17 boxes**, **2,567 catalogue items**, **47 placements**, **2 photos**, and private source structures. Only **46 unique catalogue items** have placements; the remainder must not be assumed lost. The original HA installation remains authoritative. PostgreSQL import and QR mapping remain isolated staging proofs, not active cloud data. No real ZIP was uploaded or production cutover approved.

## Earlier hosted next steps and release gates (deferred)

For future hosted service deployment, follow APPS.md order: generate the new BoxTrack API spec, then register the app and token-audience gateway route, provision isolated services, implement events and contract tests. Protect household and media reads; verify compatibility for old QR hostnames and independently restore backups; test rollback before any explicitly approved hosted cutover. **Do not promise a working GroundCore login until the authenticated gateway and protected domain API are available and independently verified.**

## 2026-12-04 — GroundCore Step 2 (cloud API specification)

PRs #19, #20 and #22 were squash-merged. BoxTrack and GroundCore are
now both in the `2myca` organization. The confirmed cloud contract uses
GroundCore's `groupId` (UUIDv7) and `/api/boxtrack/v1`.

The Step 2 generator and contract tests are being developed on branch
`step-2-groundcore-070-cloud-spec`, against tagged
`spec-v0.7.0`'s shared API components. The existing local/HA API specs
and data are unchanged. The `GROUNDCORE_READ_TOKEN` Actions secret is configured. The generator
checked out the private `2myca/GroundCore` `spec-v0.7.0` tag, generated
`spec/boxtrack-cloud-openapi.yaml`, and passed the generator and contract
tests. The committed output is now checked through the pull-request gate.

Cloud gateway registration, real authorization and HA GroundCore trial login
remain unimplemented. HA-local mode must remain enabled in the existing
installation; no hosted cutover is authorized.

## 2026-12-04 — GroundCore package release and app registration

GroundCore packages **0.7.2** supersede 0.7.0 (new npm scope
`@2myca`). GroundCore shared spec toolkit is **still 0.7.0**,
so the Step 2 generated cloud OpenAPI contract remains pinned to
`spec-v0.7.0`. No new user API operations were assumed.

The Step 3 app registration, approved in HomeInventory issue #24,
is in [2myca/GroundCore PR #141](https://github.com/2myca/GroundCore/pull/141).
It has ordinary household inventory permissions only. The registration
does not enable a secure cloud API, an authenticated HA trial login,
or migration cutover. The original HA installation remains authoritative.

## Step 4 — Gateway route definition (not deployed)

The app-owned `deploy/gateway/routes/boxtrack.json` proposes six explicit
cloud API paths, audience `homeInventory`, and a separate future internal
`boxtrack-cloud-api:8080` upstream. Cloud spec tests check route alignment
and the absence of anonymous or wildcard routes. The GroundCore registration
PR #141 is still draft; no origin or sign-in redirect has been guessed.
No Compose mount, live gateway route, real service, household authorization,
or HA authentication change is introduced. Step 5 provisioning and cloud
service authorization remain outstanding. The original HA data stays
authoritative, and production migration remains unapproved.

## Step 5a — Isolated cloud service foundation

PR #26 merged with both cloud specification and migration rehearsal CI
passing. GroundCore PR #141's original web-only registration failed
Identity startup because a redirect URI is required. The correction
stages the registration outside the auto-loaded app folder pending a
real origin and activation review; rerun results are not yet verified.

The new cloud-only image and disposable internal Compose project expose
only process liveness. No inventory data, secrets, published ports,
GroundCore networks or legacy code are present. See
[CLOUD-SERVICE.md](CLOUD-SERVICE.md). Production datastore, platform
overlay, authorization and event handling are still pending. No hosted
migration or HA auth change is authorized.

## Step 5b — Shared persistence checkpoint

#27 is merged to main. #29 was squash-merged to #27's development branch,
not main; its PostgreSQL design is incorporated into the new portable
SQLAlchemy/Alembic migration and real-engine CI in this slice (#30).
Owner approved PostgreSQL cloud, MariaDB on-prem, and shared code with
established libraries. See [SHARED-PERSISTENCE.md](SHARED-PERSISTENCE.md).
No API data routes, live schema application, HA changes or GroundCore code
changes. GroundCore #142 is the provisioning and auth-contract handoff.
Actual HTTPS origin still pending.

## Shared inventory read queries

PR #31 merged at 0a89fef with green dual-engine and regression CI.
The next slice adds bounded pagination and literal placement search on
the shared ORM for both deployment types, with compound tenant joins,
not-found/empty-container distinction and isolation regressions. No HTTP
routes or GroundCore authorization bypass introduced. GroundCore issue
#142 awaits Claude Code's contract handoff. HA remains authoritative.

## Cloud contract draft.2 — explicit group selection

PR #32 merged. Claude Code answered GroundCore #142: groupId is a required
path selector, not authorization; Python authentication and permissions are
blocked on GroundCore #144. The new spec and gateway route use explicit
household paths; no data endpoint is activated. See GROUNDCORE-INTEGRATION.md.
Continue shared application and HA-local work without waiting for hosted-only prerequisites.

## Shared HTTP contract adapter

PRs #33 and #34 merged with passing CI. The next slice composes an
unmounted Flask blueprint for all six draft.2 reads, using the official
GroundCore envelope/error utilities (0.7.2 test-only). Synthetic auth
and contract tests do not claim real platform access. #144 remains open
at that historical checkpoint. The 0.7.3 update below supersedes the old test pin. The deployed HA
and cloud factories remain unchanged. See [INVENTORY-HTTP.md](INVENTORY-HTTP.md).

## First inventory write contract — draft.3

PR #35 merged; the shared read HTTP adapter remains unmounted. Draft.3 adds
proposed POST contracts for physical locations and catalogue definitions,
using the toolkit Idempotency-Key and the approved add permission. Write
implementation, versioned updates, replay storage and live authorization
are outstanding. See [INVENTORY-WRITES.md](INVENTORY-WRITES.md). No routes
activated and no HA/database changes. GroundCore #144 remains the platform gate.

## Transactional creation use cases

#36 merged; draft.3 is the approved create contract. Shared creation
service, UUIDv7 generation, Alembic receipt revision and concurrent
replay/rollback tests are implemented on the next branch. No HTTP
write mounting, production migrations, local policy or platform client.
Receipt retention, lifecycle/outbox and supported GroundCore #144
packages remain activation gates. See [INVENTORY-WRITES.md](INVENTORY-WRITES.md).

## Versioned inventory updates

PR #37 merged with green dual-engine CI. Draft.4 and the next shared
service add metadata-only location/catalogue updates, revision 0003,
optimistic version counters and competing-edit tests. The shared HTTP
read adapter stays read-only; write routes are not mounted. GroundCore
#144 remains outstanding. See INVENTORY-WRITES.md.

## Container creation and printed number allocation

#38 merged with all CI passing. Draft.5 adds empty container creation and
Alembic 0004 adds explicit household sequence state. Allocation uses
transactional row locking and existing replay receipts; preserve legacy
AUTO_INCREMENT and never lower the initialized floor. No default on missing
sequence. See CONTAINER-NUMBERS.md for import/provisioning gates. HTTP
writes remain disabled; GroundCore #144 outstanding.

## Counted-stock packing and unpacking

#39 merged with passing CI. Draft.6 adds new packed stock and atomic
versioned transfers (including partial unpacking and repacking). Alembic
0005 adds placement versions. See [PACKING.md](PACKING.md). No HTTP writes
mounted; GroundCore #144 remains open.

## Whole-container relocation

#40 merged with all six checks passing. Draft.7 and Alembic 0006 add
versioned container relocation with shared replay and effective search
location. No placement rows rewritten, no HTTP writes enabled. See
[CONTAINER-RELOCATION.md](CONTAINER-RELOCATION.md). GroundCore #144 open.

## Descriptive containers

Draft.8 supports unlabelled, summary-only and unknown-content boxes with
optional physical description, relative size, body/lid colours and custody
note. Versioned metadata edits and container-level search do not require
placements. Alembic 0007 nullable fields; no legacy facts inferred. See
[DESCRIPTIVE-CONTAINERS.md](DESCRIPTIVE-CONTAINERS.md). PR #42 is squash-merged, following merged PR #41. HTTP writes remain unmounted; GroundCore gate unchanged.

## 2026-12-06 — GroundCore 0.7.3 and HA-first delivery schedule

The owner confirmed the #142/#143/#144/#145/#146 handoff. The tagged
Python 0.7.3 package fixes person tokens, ES256 and MFA enrolment; the
platform area check denies an app that is off in the group. Isolated HTTP
CI now pins packages-v0.7.3 / groundcore==0.7.3, with real ES256 test
keys and official verification/enrolment helpers. The generated API stays
draft.8, using unchanged spec-v0.7.0. No live Groups authorization is
claimed; the deployed cloud factory remains health-only and unattached.

**Next shipping path:** modern HA add-on with local sign-in, explicitly
HA-only authentication/authorization adapters, shared MariaDB inventory
services, responsive UI, migration rehearsal and verified rollback.
Existing HA data remains authoritative. Local sign-in is not yet
implemented by the new shared stack. Preserve the current legacy guard;
no cloud/local fallback or GroundCore runtime dependency in HA-local
composition.

**Hosted integration later:** no monolithic 0.8.0. #144 parts 2, 3(b),
3(c), 4, 5 and #146 are labelled boxtrack-service; request them on #142
when close to deploying as a GroundCore service. #145 approved the
existing group path convention; selector only, live checks, 404 denied,
503 Groups unavailable, 403 denied write permission. Brian approves
activation via future platform admin Apps screen (#146, separate repo)
using the #141 staged form, actual HTTPS origin and back-end key pair,
not a shared secret or manual createApp. Reviewed plumbing remains
separate. New questions consolidated in one GroundCore issue; no
GroundCore code changes by BoxTrack.

See [GROUNDCORE-INTEGRATION.md](GROUNDCORE-INTEGRATION.md) dated
2026-12-06 for the authoritative scheduling decision. Activity history
and remaining domain work can proceed in support of HA delivery; hosted
platform work is not on the local release critical path.

## Transactional activity and physical confirmation

#43 merged with both CI workflows passing; HA-local shipping remains the
priority. Alembic 0008 adds internal ordinary activity history and explicit
version-checked container location confirmation. Mutation/receipt/activity
are atomic. No invented history on import or replay; reads are not physical
sightings. Internal history only pending visibility/retention and HTTP
contract review. See [INVENTORY-ACTIVITY.md](INVENTORY-ACTIVITY.md).
Next: local sign-in and trusted HA-only composition, then API/UI slices.

## HA-local identity foundation

#44 merged with green CI. Separate HA-only MariaDB credential store,
operator-provisioned single owner, Werkzeug password verification and
live access/permission adapters are the first local sign-in checkpoint.
See [HA-LOCAL-AUTH.md](HA-LOCAL-AUTH.md). No enabled login, sessions or
legacy runtime changes. Next: session/CSRF/throttling and local API composition.

## HA-local persistent sessions

#45 merged with both CI workflows passing. Local auth Alembic 0002 adds
opaque revocable sessions and owner credential epoch, with proposed 24h
idle/7d absolute expiry, bounded active sessions and explicit operator
revocation/disable/enable commands. Real MariaDB tests cover persistence,
expiry, race and revocation. No public login or deployment wiring.
Next: secure HTTP session cookie/CSRF, throttling and recovery before
local API composition. See [HA-LOCAL-AUTH.md](HA-LOCAL-AUTH.md).

## Isolated HA-local HTTP auth

#47 merged, documentation-only. Local auth 0003 durable pre-KDF budget,
HTTPS-only test app with same-origin/CSRF, secure cookies, session and
logout endpoints. No runtime wiring. See HA-LOCAL-AUTH.md. Next recovery
and authenticated local API; ingress and release gates remain.

## Operator-controlled local recovery

#48 merged, both workflows green. Explicit owner-status and reset-password
commands use the existing local credential database and authentication
epoch; preserve owner/household IDs and enabled state. No schema/API
change; real MariaDB and boundary tests added. See HA-LOCAL-AUTH.md.
Next: authenticated local inventory read transport.

## Authenticated HA-local inventory reads

#49 merged with both workflows green. Neutral read route factory and local
protocol compose the existing login with the six real inventory reads.
Separate local read OpenAPI, two-database CI without GroundCore runtime.
No write routes or deployed runtime changes. See INVENTORY-HTTP.md.
