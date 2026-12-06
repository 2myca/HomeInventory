# Whole-container relocation — draft.7

The two scan sequences in SCANNING-LABELS.md converge on a confirmed
relocation of one container to one existing physical location. No scanning
client, QR resolver, breadcrumb preview, physical confirmation or audit
history is implemented here. No automatic movement from a scan.

POST /groups/{groupId}/containers/{containerId}/relocate accepts only
locationId (non-null UUIDv7). Requires live area access and the existing
boxtrack.inventory.update permission. Require If-Match (428 missing, 400
malformed, 412 stale). Unknown/foreign destination or container returns
404; same destination returns 409 (confirmation is a separate future
operation). Moving from an unknown location is allowed. No clearing
location, renumbering, status transition, label change or nested containers.
Every accepted relocation advances container version exactly once.
Existing boxes begin at version 1 through additive Alembic 0006; creation
receipts from draft.5 retain their original snapshot with version 1.

Reuse SQLAlchemy version_id_col and transactional replay receipts.
Fingerprint includes container, destination and expected version.
Authorized same-key retries return the original result within 24h,
including after subsequent moves. Changed payload returns conflict.
Competing moves with the same version cannot both succeed. No implicit
retry against a new version. Stock quantities, IDs, notes, and placement
versions are untouched; box number and move status are preserved.
Location is resolved through the current container when boxed, even if
legacy placement fields contain another location. SearchMatch now exposes
effectiveLocationId (nullable). Loose stock uses its own location; a
container with unknown location returns null rather than guessing from a
legacy placement. Search text matching itself is unchanged. Existing
placement raw fields remain available for migration provenance.

Tests exercise prior-revision rows and receipts, permission denial before
database access, full box movement, unchanged contents, effective search
locations, stale edits, concurrent moves and rollback. Both actual engines
run the same tests. HTTP write handlers remain unmounted, gateway route
is staged only. Activity history (move vs physical confirmation vs scan),
QR resolution, location filtering/breadcrumbs, frontend and GroundCore
lifecycle/outbox are later slices. No production migration or deployment.

## Local HTTP checkpoint

Relocation now has a local draft.4 authenticated route in the isolated app.
The same version and receipt semantics apply; MariaDB HTTP tests verify
contents unchanged and effective search location updated. No physical
confirmation route, real HA deployment or hosted activation.
