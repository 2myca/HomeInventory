# HA-local measured inventory — offline activation and recovery proposal

Status: **Proposed; not an executable runbook or activation authorization.**
2026-12-10. No production change is authorized by merging this document.
The current HA installation and its legacy data remain authoritative.

## Verified evidence and boundaries

| Evidence | Verified scope |
| --- | --- |
| #159, final head 104e67c | Real synthetic HTTPS and Chromium production, measured consumption and movement |
| #160, final head 0cbb231 | Both MariaDB runner architectures: separate-volume logical restore, identical schema/rows, restored auth, lineage and receipt replay |
| #161, final head ca5c2c0 | Both architectures: raw SQL writer can bypass admission; account lock denies reconnect but leaves existing session; kill rolls back its transaction; remove account, deny reconnect, exact dump reconciliation |
| Current shared migrations | Inventory through 0031, local auth through 0003; local v1 draft.37, candidate v2 draft.2 |

The latter test is evidence of the *mechanism*, not proof of fencing a
real deployment or executing a historical binary. None of these tests
activate a populated counted installation. The physical Mac, HA ingress,
mobile camera, labels and printer gates remain open. External media and
production backup lifecycle are not proved by the SQL rehearsal.

### Distinguish three installations

- **Legacy HA:** `box-inventory-tracker/config.yaml` still declares
  version 3.6.9, auto boot, ingress and direct port 5000. Its `run.sh`
  obtains Supervisor MariaDB credentials, uses `box_inventory`, runs
  legacy init/migrations, optional export and HA-area sync, then starts
  the web server. It is not the modern shared schema or local identity
  service. This is repository configuration, not an observation of the
  owner's live HA version.
- **Modern counted:** shared `boxtrack_inventory` and separate
  `boxtrack_local_auth`, verified household UUIDv7, no measured marker.
  Current modern Mac preview is synthetic only. v1 count compatibility
  must remain unchanged for unmarked households.
- **Modern measured:** same shared schemas, authoritative per-item basis
  and persistent household minimum_contract=2 marker; explicit candidate
  v2 composition and frontend. The measured Mac project seeds only a
  new empty synthetic database under exclusive gate lock. It refuses
  external DB URLs and existing-data retrofit. It is not a production
  installer.

Legacy-to-modern import/cutover and modern counted-to-measured activation
are distinct changes, with distinct evidence and owner authorization.
Do not combine them in the first migration. First establish a verified
modern counted target with complete parity. Do not point a preview at
the legacy database, reuse its credentials, or treat a passing archive
import as permission to switch applications.

## Proposed release gates (all mandatory for real activation)

| Gate | Required evidence | Status at this checkpoint |
| --- | --- | --- |
| Candidate functional compatibility | Both database engines, contract/client tests, real HTTP/browser, count preservation | Existing synthetic candidate evidence; rerun for exact release |
| Actual supported HA/Mac/device behavior | Reviewed HA runtime/ingress/TLS and secure login, scanning, mobile navigation, legacy QR, printing, privacy, actual deployment versions | Open |
| Legacy import, if applicable | Authenticated modern importer, complete source provenance/readback, printed number high-water mark, image checksum/attachment/privacy, exception sign-off; independently restorable legacy backup | Open; separate migration approval |
| Production recovery | Full backup including both modern schemas, private files and config, independent verified restore with consistent cutoff, recovery timings | Database-only synthetic evidence; production gate open |
| Obsolete writers | Inventory of all principals/builds/jobs, stopped and prevented from restarting, no sessions or reconnect under old credentials | Mechanism verified; real deployment gate open |
| Populated counted transition | Synthetic clone of populated counted fixture; count history/receipts survive activation, marker and permissions verified, interruption/recovery exercised | Open |
| Production activation operator | Reviewed offline operator with explicit source/target, identity and approval checks; no HTTP/boot/env switch; verified non-destructive failure behavior | Not implemented |
| Release authorization | Owner approves exact environment, versions, backup, change window, go/no-go and recovery policy | Not requested or granted |

A failed or unknown gate is a stop condition, not a warning to waive.
Capture evidence privately. Do not place actual inventory, credentials,
database URLs, personal photos or session tokens in GitHub/CI/chat.

## Proposed offline transition sequence (modern counted target only)

1. **Preflight / inventory.** Identify exact database server, installation,
   local owner and authorized household; verify schema heads and
   build/contract compatibility. Enumerate every client with write or DDL
   access: app worker pools, legacy add-ons, supervisor restarts,
   cron/automations, area sync, importer/exporter, backup agents with
   write access, admin/migration identities, old container images, jobs
   and any external DB users. Record grants/host patterns and roles,
   network paths, secret consumers, enabled restart policies and
   container/image digests. Separate the administrative operator from
   narrowly scoped inventory and identity runtime accounts. No wildcard
   or shared Supervisor credential that lets an old app access the new
   schemas. A shared legacy principal requires an explicitly reviewed
   isolation plan, not indiscriminate rotation or revocation of HA's
   MariaDB service account. Unknown writer/principal/host => stop.
2. **Quiesce.** Enter a reviewed maintenance window, block ingress and
   direct access, disable HA boot/restart for affected writers, drain
   acknowledged/in-flight requests; resolve uncertain operations from
   receipts and current versions. Stop all writers including file
   uploads/deletion and background jobs. Do not allow either counted or
   measured app to serve while changing schemas, mode or credentials.
   Record the last acknowledged mutation/cutoff and verify no queued
   client operation can auto-replay through a different contract.
3. **Fence old access.** Lock/revoke obsolete accounts on the *target*
   instance, explicitly terminate their remaining DB sessions, verify
   rollback/zero remaining sessions, reject reconnect with old secrets
   and inventory all grants and host patterns again. Prevent obsolete
   binaries and service definitions from receiving replacement secrets;
   restrict network access and isolate secret distribution to approved
   image/build and role. Rotate distinct inventory and auth runtime
   credentials as appropriate, including any previously shared or
   exposed credentials. Keep migration/admin credentials separate,
   offline and unavailable to runtime; remove unnecessary DDL/DML
   privileges. A connection pool may outlive a credential change, and
   account lock alone is insufficient. Privileged administrators must
   also be controlled; credential fencing cannot constrain root.
4. **Consistent backup.** While all domain/file writers remain stopped,
   capture both database schemas, migration heads, number allocator,
   receipt/activity history, lot and recipe lineage, media payloads
   (including files outside SQL), private attachments, configuration and
   recoverable identity state at the same cutoff. For a legacy cutover
   additionally preserve the source SQL, HA app data/image volume and
   verified migration archive as described in MIGRATION-RUNBOOK.md.
   Protect backup and manifest with access restrictions and encryption;
   store credentials separately. Record checksums, exact engine/build
   versions, cutoff, retention and authorized restore identity. Restore
   independently into a new isolated target and compare complete rows,
   schema and file digests, reference coverage, count/quantity units,
   owner/household, printed numbering, history and receipts. Rehearse
   revoking restored sessions without recreating the owner. Measure
   restore duration and verify agreed recovery objectives. Do not use
   the migration ZIP as a SQL backup or restore over the only source.
5. **Pre-activation verification.** Check the exact approved migrations
   on both modern schemas (currently 0031 / 0003); no automatic downgrade
   or startup migration. Reconcile source counts, versions, IDs,
   immutable history, receipt payloads, number sequence, file references,
   privacy and owner. Every prior count keeps its basis and numeric
   meaning; no automatic grams/mL conversion, rounding, new lot or
   rewritten purchase facts. Confirm target is the approved populated
   counted household and has no measured marker, no measured rows and
   exactly one admission singleton. Validate recorded release digest,
   backups and fencing evidence. Do not use the synthetic seed or
   blindly retry a previous interrupted activation.
6. **Offline marker transaction (future operator, not yet implemented).**
   Only a separately reviewed, explicitly authorized administrative
   operation may enter the scoped transaction, acquire exclusive lock
   on singleton 1, recheck exact owner/household, schema and preconditions,
   and create the minimum_contract=2 marker for that household. All
   readers/writers remain stopped and old credentials fenced. Record
   durable result and independently read back marker, counts and history
   after commit; if result is uncertain, inspect persisted state before
   taking another action. No marker deletion/reset, fallback, public
   endpoint, automatic migration, boot setting or SQL instructions for
   a live environment. Other households must not be activated; HA-local
   first is a single verified household. Shared database deployments
   require separate installation-wide fencing and tenant review.
7. **Controlled verification / release.** Launch only the verified v2
   server/frontend with replacement credentials and intended TLS/
   ingress settings; keep public access blocked. Confirm marker/readiness
   fail closed if absent/wrong, correct owner/login and household scope,
   v1 reads/writes denied for marked household, no fallback, exact
   counted readback, historical receipt/lot identity, old credential
   rejection and file/QR/label parity. Use read-only production
   verification before opening writes; perform mutating checks on the
   separate rehearsal clone, never inject disposable sample records into
   real inventory. Require explicit operator/owner go decision before
   reopening access. Record first post-cutoff acknowledged write.
   Monitor failures, stock/receipt reconciliation, login and permission
   errors without logging sensitive payloads.

## Failure and recovery policy (proposal)

| Point of failure | Response |
| --- | --- |
| Before marker commit | Keep writers fenced and access closed. Verify whether marker was committed; if definitely absent and schema/data verified compatible, owner-approved resumption of counted build with newly controlled credentials is possible. Otherwise use independently restored compatible backup. |
| Unknown commit or after marker commit but before writes reopen | Stay offline. Treat marker presence/uncertainty as activated; investigate with read-only evidence, repair forward using compatible build or restore complete pre-activation backup to a separate environment. Never delete marker or toggle v1. |
| After any v2 write or uncertain acknowledgement | Stop all writers, preserve a new protected post-failure snapshot and logs/receipt identifiers. Prefer forward repair preserving measured data. A pre-activation restore would lose post-cutoff acknowledged operations; quantify and reconcile them explicitly with owner approval before switching to a restored target. |
| Restore missing/inconsistent/incompatible | Do not reopen either app against that state. Preserve original volumes and recoverable evidence, investigate and repeat isolated restore. No destructive downgrade, rounding, manual unit conversion, receipt rewriting or silent dual writing. |

Production recovery must explicitly decide whether to revoke all restored
sessions (recommended default), invalidate old tokens/caches and require
fresh sign-in. Preserve account and household IDs, password hashes and
auth schema; session retention in CI is only a fidelity probe. Keep
pre/post-cutoff snapshots and a private change/acknowledgement ledger
until the owner accepts reconciled state. Never discard new writes merely
to return to an earlier build.

## Required synthetic transition rehearsal before an operator implementation

Separate from the already-passing fresh measured and restored-measured
tests. Use an isolated *populated counted* modern fixture with real
counted stock, old receipt payloads, versions, lot/revision history,
number allocation, identity and media associations. Compare all relevant
rows and API snapshots across the marker transition (only expected
marker/control changes); prove old v1 admission rejection, v2 counted
readback/replay compatibility, canonical measured creation and production
on that clone, then simulate interruption before/after commit and
restore both pre/post-cutoff backups without overwriting source.
Prove old writer exclusion and credential separation, not merely v1
HTTP denial. Exercise missing/unknown marker, wrong group, existing
marker, wrong schema and missing backup/fencing evidence. Test on both
MariaDB runner architectures. PostgreSQL deployment fencing and hosted
activation remain separate, with GroundCore owned by Claude Code.

## Decision and parallel development

Merging this proposal only records the approach. Owner approval is
required separately for the synthetic populated-transition operator
design and for any real HA migration, credential changes or activation.
The existing HA installation continues unchanged. Independent work can
proceed in the synthetic candidate while these release gates remain
open, starting with production cost basis design in
PRODUCTION-LINEAGE.md: exact acquisition cost facts and currency,
source/lot basis, partial-use allocation and immutable event costing,
unknown cost versus explicit zero, no silent inventory mutation or
assumed prices. Review financial semantics before schema/contracts;
waste, spoilage, reversal and MealPlanner remain separate.
