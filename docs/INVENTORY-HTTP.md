# Shared inventory HTTP adapter (not deployed)

The reusable Flask blueprint maps the six generated group-scoped GET paths
to InventoryReadService. It is deliberately unmounted: the production cloud
image still contains only its health application, and the legacy HA app
and preview remain unchanged. There is no configuration switch or sample
authentication mode to enable this blueprint. No actual token verification
or permission evaluation is implemented here.

Composition requires a trusted deployment authenticator which verifies
the request and returns a platform UUIDv7 principal; the application service
then checks current access before any database session. The selected
groupId is a path selector only. No household/account header override.
Invalid parameters, ambiguous repeated query keys, unsupported query keys,
non-GET methods and missing authentication cannot invoke inventory reads.
Flask's implicit HEAD is refused; CORS/OPTIONS belongs to the future gateway.

GroundCore's official 0.7.3 envelope, paged, PageRequest, ApiError and
error_body functions are used unchanged. The tagged package is installed
**only in the dedicated CI job**. Isolated tests use freshly generated
ES256 keys with the official verify_access_token and require_enrolled
helpers at the existing authenticator interface. Synthetic area/access
checks remain separate. No production verifier or adapter is mounted.
Hosted deployment requires the remaining boxtrack-service capabilities
and real-stack verification; no single 0.8.0 release is assumed.
The transport emits generic error messages, 404 for invisible or missing
inventory, 503 and Retry-After on access outage, and no-store responses.
Correlation IDs are locally generated UUIDv4 strings for this isolated
adapter; trusted gateway UUIDv7 propagation remains a deployment task.
Retry-After defaults to five seconds, a provisional implementation choice.

The dedicated CI uses the existing GROUNDCORE_READ_TOKEN to read the exact
tag, validates actual Flask response bodies against the committed OpenAPI
schemas, compares routes with the gateway, checks forged headers, invalid
IDs/queries, error sanitization, and verifies the production cloud factory
still exposes liveness only. These are isolated HTTP contract tests with real cryptographic token
verification and synthetic household access decisions, not live GroundCore integration; real-engine application tests are in
the existing shared persistence matrix. No data migration is performed.

Draft.3 documents two proposed POST operations on existing collection paths.
This read-only blueprint continues to reject POST; a separate reviewed
write implementation and platform permission gate are required. See
[INVENTORY-WRITES.md](INVENTORY-WRITES.md).


## HA-local authenticated read composition — 2026-12-06

The six routes now live in services/boxtrack_http/read_routes.py with
an explicit response protocol adapter. The hosted wrapper still uses
the official GroundCore package and unchanged generated cloud contract.
The local adapter uses the same routes and domain records without
importing GroundCore. Its separate contract is
spec/boxtrack-local-reads.openapi.json (draft.1); references to the
existing generated cloud file are limited to common domain record
schemas, not its security schemes, endpoints or errors. No generated
client or change to the hosted generator/pin in this slice.

services/boxtrack_local_api/app.py explicitly composes the existing
local HTTPS test app with LocalSessionStore and LocalIdentityStore,
plus a distinct MariaDB inventory engine. Authentication uses only the
unique host session cookie. Every request verifies the session and
the shared service independently rechecks current owner/group access.
Foreign/missing resources return the same 404, absent/invalid/revoked
sessions 401, operational store failures 503. The local read protocol
returns data/meta and RFC 9457-shaped errors with local request IDs;
origin/method errors at the existing application boundary retain its
local auth error shape. No CORS, forwarded-header trust, anonymous reads,
write routes, activity/actor exposure, startup migration, runtime mount
or deployed server. Actual HA ingress is a separate release gate.

Dedicated CI installs no GroundCore package and uses separate disposable
MariaDB auth/inventory databases. It exercises real password sign-in,
cookies, all six reads, query validation, contract schemas, forged
headers, group isolation, origin rejection, expiry/revocation/disablement
and store outages. Existing hosted HTTP/ES256 CI must also pass; no
live hosted integration claim.

## Local creation transport — 2026-12-06

The isolated HA-local app now registers POST locations, catalogue-items and
containers, using the existing creation service and its live add permission,
numbering, atomic activity and replay receipts. Local inventory contract
`spec/boxtrack-local-reads.openapi.json` advances to draft.2 (filename retained
for stable links); shared domain schemas reference hosted draft.8 unchanged.
Exact HTTPS origin and X-CSRF on every write. JSON object only, duplicate
members/nonfinite numbers rejected, 4096-byte limit, no query or If-Match,
optional ASCII no-comma Idempotency-Key (required for offline queued writes).
Numbering must be initialized by trusted provisioning. Replay returns original
201 snapshot; conflicts 409, denied permission 403, foreign/missing 404,
unavailable 503. Existing write rules and no production deployment remain.

## Local conditional metadata edits — 2026-12-06

Local inventory draft.3 exposes PATCH locations/{locationId},
catalogue-items/{itemId}, containers/{containerId}. Existing shared update
service owns permission, version checks and transactional activity. Reuse
the local mutation blueprint, JSON size/duplicate guards and exact HTTPS
Origin/X-CSRF. Require a single strong quoted positive integer If-Match
in 1..2147483647; missing 428, stale 412, malformed 400, exhausted version
409. No Idempotency-Key on metadata PATCH, no query, no ownership or
location/quantity change. Accepted no-op increments version; reconcile lost
responses. Existing GET/POST contracts unchanged. Isolated app only.

## Local stock movement transport — 2026-12-06

Local draft.4 adds POST containers/{containerId}/placements (201 new
counted stock), placements/{placementId}/transfer and containers/{containerId}/relocate
(200). Existing local mutation guards and domain services; no new schema.
Acquisition requires add permission and no If-Match; the other operations
require update permission and quoted version. All accept optional online
Idempotency-Key (required offline); authorized retries return the original
snapshot within 24h. Movement state/quantity conflict 409, stale 412,
missing version 428, inaccessible 404. No implicit stock merging, disposal,
physical confirmation or scan-triggered mutation. Isolated composition only.

## Local physical confirmation transport — draft.5

GET and POST containers/{containerId}/confirmation share the ordinary
local auth/read/write boundary. GET data.confirmation is null or a closed
locationId/version/recordedAt summary. POST requires matching current
locationId and quoted If-Match; optional Idempotency-Key with existing
24h semantics. Returns updated container and same minimized confirmation.
No raw history/actor IDs or change to hosted routes; errors use existing
local Problem and boundary formats. See INVENTORY-ACTIVITY.md.

## Local QR resolution — draft.6

GET groups/{groupId}/labels/resolve accepts exactly one code query
parameter with canonical typed UUIDv7 grammar. Returns a discriminated
LabelResolution union in the standard envelope. Live household access,
no-store, 400 malformed or unsupported, 404 inaccessible or absent.
No authorization by QR, legacy redirects, scan log or writes. Hosted
spec/routes unchanged; see SCANNING-LABELS.md.

## Local direct location boxes — draft.7

GET groups/{groupId}/locations/{locationId}/containers returns a bounded
page of directly assigned containers and their current minimized explicit
physical confirmation (nullable). Same live local auth, UUIDv7 path and
paging validation, no-store and 404 for inaccessible/missing location.
No descendant aggregation, loose stock, actor IDs or raw activity. Current
confirmation uses the existing version-ordered sighting semantics; moves
invalidate sightings even after returning. Read only; no new schema or
hosted route. The initial implementation reads at most 200 confirmations
per page in the same scoped transaction; query optimization remains a
future performance review. Vue displays direct expected boxes, count,
server-recorded sighting times and distinct unavailable/empty states.

## Local item activity — draft.20

Read-only GET groups/{groupId}/catalogue-items/{itemId}/activity uses the
existing local-item-information opt-in, strict UUIDv7 and pagination,
no-store and live local household access. Closed ItemActivityPage
projects only kind and occurredAt. See INVENTORY-ACTIVITY.md for the
allowed event mapping and privacy boundary. No hosted route, migration
or write changes. Types generated from the local OpenAPI in Vue CI.

## Local catalogue text — draft.21

Exact item information adds nullable description and notes. PATCH
catalogue-items/{itemId}/text returns closed ItemTextState (both fields
and version) in the existing detail envelope. Same strong If-Match,
Origin/CSRF, live permission, 4096-byte cap, no-store and error mapping
as ordinary metadata updates. Omitted fields unchanged, null clears.
No changes to list/create/old PATCH/hosted contract or receipts.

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
