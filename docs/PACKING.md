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
