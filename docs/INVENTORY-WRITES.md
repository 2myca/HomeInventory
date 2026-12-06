# Ordinary inventory writes — first contract checkpoint

Status: proposed draft.3 contract for owner review, not an implemented or
activated write API. Read routes and database models remain unchanged.
No write routes are mounted; the existing cloud image is health-only.
The shared read blueprint must continue to reject every POST/PATCH/DELETE.

## First slice: catalogue definitions and physical locations

Both operations reuse the existing group-scoped collection paths and
the existing response entities. POST /groups/{groupId}/locations creates
a root or a child of an existing authorized location. POST
/groups/{groupId}/catalogue-items creates a reusable definition, not stock.
Server assigns a UUIDv7 and group ownership. Body cannot set id, groupId,
quantity, number, permissions or arbitrary extra fields. Trim outer
whitespace; reject blank names and supplied blank UPC/category strings.
The proposed input limits are name/category 200 characters, UPC 64.
Preserve leading zeroes and internal characters of UPC strings; no unique
UPC or unique name assumption (legitimate duplicate definitions exist).
Null or omitted optional fields normalize equivalently. No placement,
auto box allocation, parent changes, deletion or private Presents data.

## Authorization and errors

Verify the caller and selected group using the official GroundCore packages.
Check live inventory area access and app enabled state; inaccessible group
or parent is 404. Check boxtrack.inventory.add live (403 for permission
denial, 503 with Retry-After on dependency failure). Repeat authorization
even on a replay; do not replay an earlier authorized response to a caller
whose access has since been revoked. No role table or bypass in BoxTrack.
GroundCore #144 still blocks deployed writes and reads; no platform code
changes are part of this contract.

## Retry safety and database design acceptance gate

Use the shared toolkit Idempotency-Key header (max 64 characters, mandatory
for offline-queued writes, optional online). BoxTrack-owned clients will
always send a fresh stable key per logical create. Key scope is authenticated
account, group and operation. Same normalized payload + key within 24h
returns original successful 201 body (new request correlation metadata);
different payload with same scoped key returns 409. Never treat a replay
key as authorization. After the 24h window no replay guarantee exists;
the queue must not automatically retry stale creates without reconciliation.

Evaluate existing supported idempotency libraries/platform patterns before
implementation. If no suitable supported SQLAlchemy-compatible component
exists, use a small domain-specific table with a unique scoped key,
transactional insert of the inventory record and replay receipt, and
database-specific error diagnostics only at the boundary. No process-local
cache, Redis-only lock, or separate transaction for the receipt. A lost
response must be recoverable; rolled-back creates must leave no successful
receipt. Concurrent identical requests must converge to one record; concurrent
different payloads for one key must not both succeed. Plan retention/purge
for replay receipts and personal data; avoid logging key/payload. This is
a proposal, not an implemented storage mechanism.

## Next slices

1. After this contract review, implement shared creation use cases and
   transactional replay tests against both real database engines. Use a
   supported UUIDv7 implementation compatible with the HA Python runtime.
2. Introduce resource version fields, migration defaults for existing
   records, version-bearing read results and conditional updates using the
   toolkit If-Match header (428 missing, 412 stale). Do not retrofit a
   made-up version into the current read representation. Test competing
   updates and revocation on both engines.
3. Design box-number allocation without reusing old printed labels; define
   placement/packing semantics separately. Deletions and reparenting need
   referential, cycle and retention rules.
4. Only mount HTTP writes after the corresponding permission checks,
   transactional event requirements and real-stack tests pass.

## Contract tests

Pinned generator must produce the committed draft.3 YAML. Spec tests ensure
only the two POST operations are added, closed create bodies, server-owned
identifiers, shared idempotency header, documented permission and 201/409
responses. The staged gateway is path-based; its six paths remain unchanged
and are not an authorization or method gate. Existing HTTP tests still
assert POST returns 405, and deployed cloud tests assert 404 for all
inventory paths. No database or deployment changes in this slice.
