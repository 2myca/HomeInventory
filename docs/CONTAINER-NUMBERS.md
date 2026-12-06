# Printed container numbering — draft.5

The old HA implementation uses box_number_seq AUTO_INCREMENT, not the
maximum of remaining boxes. The full export records AUTO_INCREMENT
independently from rows; see DATA-MIGRATION.md. Deletion and rolled-back
legacy allocations may leave gaps. Never renumber old labels or derive
historical next number only from existing containers.

## New shared allocator

Alembic 0004 adds container_number_sequences, one row per household, with
a bounded next_number (the sentinel 2147483648 means exhausted). PostgreSQL
forces household RLS, both engines use explicit group predicates. The
migration does not infer or populate sequence rows. Trusted provisioning
calls initialize_number_sequence within an explicitly scoped transaction.
For a verified never-used household, use 1. For an imported household,
freeze legacy writers, reconcile the final export's box_number_seq
AUTO_INCREMENT and all historical issued labels, preserve box IDs/numbers,
and initialize from that verified next number. The helper takes the
maximum of the supplied historical floor, current highest box + 1 and
any already initialized next_number. It cannot lower the sequence.
Uninitialized groups fail closed (503); no guessing a default in user
requests. Importers must finish and seed before enabling creates, and
must not insert containers concurrently outside the allocator protocol.
Actual source-to-production import and lifecycle provisioning remain gates.

A scoped row lock serializes allocation across processes; the number,
container and optional creation receipt commit in one transaction. Rollback
can reuse an uncommitted number because no label is issued before commit.
Committed numbers are not reused even if a row is later removed. The
existing composite unique constraint remains a second line of defense.
Per-household numbering is independent, not globally unique or a credential.
Restoring an old backup can lose newer allocations: before enabling writes
reconcile the maximum issued number from newer backups/labels; no promise
that a stale backup alone can preserve historical numbering.

## Contract

POST /groups/{groupId}/containers (existing staged path) creates an empty
container. Optional label (200 chars), description (2000), locationId
(authorized existing location or null); empty object allowed. No client
number, identity, move status, quantity or contents. UUIDv7 and printed
number assigned by server. Add permission and area access checked on every
request including replay. Shared Idempotency-Key behavior, 409 on payload
conflict or exhaustion, 503 if sequence is not initialized. Printed QR
mapping, actual label printing and allocation during migration are future
steps. No HTTP writes mounted, no deployment migration.

## Acceptance tests

Both real engines test imported high-water floor larger than current max,
independent households, no number reuse after deletion, concurrent
distinct and identical requests, permission revocation, cross-group
location rejection, rollback and exhaustion. Existing migrations and
read regressions must continue passing. No production data.

Draft.7 adds container versions and whole-container relocation; printed
numbers and identities are unchanged. Old create receipts replay version 1.
