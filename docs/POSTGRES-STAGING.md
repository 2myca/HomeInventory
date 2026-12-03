# BoxTrack — PostgreSQL migration staging (Step 9)

**Status: operator-only staging proof, NOT a production import or cutover.**

The complete Home Assistant ZIP format has already passed an **offline SQLite
acceptance rehearsal** using 2,765 real source rows on the owner's Mac. The
new importer adds a **separate PostgreSQL staging schema**, exercising a
transactional target with true SQL constraints, durable original IDs, image
bytes and allocator state. It does not use the existing Flask development
authentication stub, contact HA, publish a web route, activate inventory or
change an existing household.

## Security boundaries

- No public HTTP import endpoint, no deployment credentials in Git, and no
  development household headers as authorization.
- Only run as a **trusted database operator with explicit destination household
  authorization established outside this CLI**. The flags do not authenticate
  an end user or prove that household ownership is authorized.
- The database connection string (including password and TLS verification
  settings) comes **only from BOXTRACK_MIGRATION_DSN** in the operator process
  environment. Do not pass it on a command line, print it or commit it.
- Remote connections **require sslmode=verify-full** and a valid trusted
  certificate/hostname; configure PostgreSQL client root certificates normally.
  `--allow-insecure-local-test` refuses hosts other than explicit loopback
  and must never be used against a hosted target. It additionally requires
  a database named `boxtrack_test` and
  `BOXTRACK_ENABLE_INSECURE_TESTS=1`, set only in isolated CI.
- The isolated `boxtrack_migration` schema is not reachable through the
  application API. It contains private photographs and complete warranty/locker
  metadata: restrict DB access, encryption/backups and retention appropriately.
- The importer requires `--authorize-staging-import` acknowledgement but does
  **not** provide a production authorization system. A secure, audited GroundCore
  and administrative authorization integration is still required.

## Operator workflow (no real data required for CI)

The PostgreSQL staging tables are created **only when --initialize is supplied**.
The import then verifies the ZIP using the same manifest/relationship checks as
the offline importer, writes everything under a single transaction, reads every
row/image hash and allocator back, then commits.

Install Python 3.12+ and the pinned test dependency in a trusted operator
environment:

```sh
python -m pip install 'psycopg[binary]==3.2.9'
```

Set `BOXTRACK_MIGRATION_DSN` privately (e.g., via your secret manager). It must
point to a **dedicated, empty staging database** with
`sslmode=verify-full` for a remote service. Then:

```sh
python tools/domain/postgres_stage.py /private/path/full-migration.zip \
  --source original-ha-installation \
  --household approved-destination-household \
  --initialize --authorize-staging-import
```

After initialization, omit `--initialize` on future runs. The existing
source-installation/household binding is immutable: a repeat of the **same**
archive and household re-verifies stored bytes and returns
`verified-idempotent-replay`; a different household or archive is rejected.
Nothing in this importer deletes/replaces an imported batch.

Output contains only aggregate status, source-row count, photo count and
`cutover_approved: false`. Private inventory, source IDs, image filenames and
database credentials are not printed.

**This is intentionally a lower-level operator CLI, not the one-command
Mac development stack.** `bash dev.sh` remains the user's normal UI
development command. The staging CLI is for a trusted test/hosting operator
only, not for connecting the real HA ZIP to the insecure local Vue stub.

## Verification

- PostgreSQL 17 disposable integration tests exercise initial import, exact
  replay, changed-archive refusal, attempted household reassignment, data
  corruption, invalid links, empty optional tables and local-only connection
  restrictions.
- The existing offline `bash verify-import.sh` remains the safest first
  rehearsal for an actual HA archive and produces the detailed acceptance report.
- No production PostgreSQL data service, approved household identity, media
  retrieval endpoint, tenant-aware RLS, real GroundCore authorization, catalog
  feature parity, QR compatibility or rollback procedure is provided here.

## Release gates before activation

1. Independently restore a separate backup of HA SQL and photographs.
2. Confirm the 2,521 unplaced catalogue entries are expected definitions,
   not missing physical locations.
3. Decide production target database and media storage/retention strategy
   (PostgreSQL in this PR is an **evaluated staging candidate**, not a settled
   architecture decision).
4. Implement audited administrator/household authorization and import approval,
   production domain writes and media access controls.
5. Verify all records and image bytes from the final production store, old
   printed `?box=N` URL/QR behavior and rollback against a test cutover.
6. Only then explicitly authorize cutover. **Home Assistant stays authoritative.**

## Step 10 — independent committed audit and old box labels

After the staging command has **successfully committed**, use a *new* trusted
operator process and PostgreSQL connection to audit the exact same archive:

```sh
python tools/domain/postgres_audit.py /private/path/full-migration.zip \
  --source original-ha-installation \
  --household approved-destination-household
```

This operates within an explicitly **READ ONLY** PostgreSQL transaction.
It verifies all committed source rows, linked values, media bytes/hashes,
allocator counters, and the entire private `box_number_map` against the
original ZIP and household. A different ZIP, changed photo, reassigned
household, deleted row or relabeled printed box fails. Output is aggregate-only
and still says `cutover_approved: false`.

The printed box-number mapping is a **private staging lookup** only; it does
not serve an HTTP redirect, make a label scannable in BoxTrack, or authorize
anyone to see private inventory.

If Step 9 staging tables already exist from an older disposable test, rerun
the staging command with `--initialize` to create the new map table **before**
attempting a Step 10 audit. Existing staged batches without mappings are
not silently marked verified; they must be safely re-created in an isolated
test database rather than backfilled without an explicit verified migration.
Do not delete anything from a production or shared database to do so.

Independent committed read-back confirms persistent staging integrity,
**not** production schema activation, end-user authorization, safe HTTP
legacy QR compatibility or verified final cutover.
