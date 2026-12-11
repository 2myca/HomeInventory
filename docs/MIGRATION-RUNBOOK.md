# BoxTrack — Safe migration snapshot and dry-run runbook

Phase 0. **This is not a production cutover.** The legacy HA add-on remains authoritative.

## Why this exists

The old `POST /api/export` convenience format omits images, loose room placements, locker records, warranties and other data. Never use it as the sole backup. The migration snapshot captures all recognized MariaDB tables **and image files**; the staging transform maps information to domain candidates, not legacy SQL tables.

## Safety prerequisites

1. Obtain a backup of the existing MariaDB database and a copy of the image volume. **No second Home Assistant installation is required.** Rehearse database recovery in a disposable MariaDB container, and separately verify the image archive. A SQL-native backup is still needed for restoring the old application; the new migration ZIP is a staging snapshot, not a SQL restore file.
2. Use a **maintenance window with every application writer stopped**, including photo uploads/deletion and automated HA sync. Merely opening a consistent DB transaction is insufficient for image consistency. The `--writes-paused` flag is an operator assertion, not an automated lock.
3. Execute the snapshot tool in a separate maintenance container or trusted host with read access to the MariaDB database and images volume, and Python with PyMySQL. This is not a second Home Assistant environment. Stopping the add-on means the CLI cannot be run *inside* that stopped process; use a separate environment.
4. Provide DB connection credentials as environment variables: `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`. Prefer a **read-only** DB user. Do not paste credentials into a shell command, issue or log.
5. Choose a new output path on secured storage. The archive contains sensitive locker access codes, asset values, warranties and possibly private photos; a ZIP is **not encrypted**. Keep it off GitHub and cloud-sync/public folders unless separately encrypted.

## Capture and verify

Run from repository root in the prepared maintenance environment:

```sh
python tools/migration/snapshot.py export \
  --images /path/to/legacy/image-volume \
  --out /secure/offline/boxtrack-source-2026-12-01.zip \
  --writes-paused

python tools/migration/snapshot.py verify \
  /secure/offline/boxtrack-source-2026-12-01.zip
```

The exporter writes **a new archive only** (never overwrites), and fails if database tables change unexpectedly, referenced media is missing, image filenames are unsafe, or archived hashes do not verify. The verifier rereads the archive and confirms every declared record/image entry and its SHA-256 digest.

The ZIP records a typed JSON snapshot, image payloads, the source AUTO_INCREMENT allocator state (including the next printed box number), and a checksum/count manifest. This allows the new model to be designed independently while retaining the original values.

## Dry-run staging and reconciliation

After verification, use an explicit stable source-installation ID and explicit test household identifier:

```sh
python tools/migration/reconcile.py \
  /secure/offline/boxtrack-source-2026-12-01.zip \
  --source legacy-ha-installation-1 \
  --household test-household \
  --out /secure/offline/boxtrack-staging.json
```

The tool performs a **read-only** conversion and checks record coverage, relationships, box numbers, placement quantities and retained original fields. It cannot write to HA or the future BoxTrack database.

Use synthetic fixtures in a temporary MariaDB container first. Once backup and restore have been validated, perform a controlled read-only production capture during a short maintenance window. Do not upload real household snapshots to public CI or copy them into support chats.

## Required before any actual cutover

- Target versioned OpenAPI contract and target inventory service/datastore.
- Target importer with per-record ID mapping, idempotency and real read-back comparison.
- Verify every source box number, box content quantity, loose placement, photo checksum, category, UPC, warranty, locker and all exceptional fields against target.
- Verify old printed labels remain usable via authenticated QR compatibility mapping.
- Repeat final snapshot after pausing writes (or implement safe change capture), then compare; retain untouched source until approved.
- Document target restore and rollback steps and rehearse on a disposable installation.

**Do not interpret a passing staging report as successful migration of your existing inventory.**

## Tests

```sh
python -m unittest discover -s tests -v
```

These tests use synthetic data and do not require HA or MariaDB. A separate integration test against a disposable MariaDB container and image volume is still required. No second HA installation is needed. The MariaDB backup/restore test must use a SQL-compatible backup, not an attempt to load the migration ZIP directly into MariaDB.

## Test topology without a second Home Assistant

1. Build a small, **synthetic** source schema in disposable MariaDB using the existing `db.py` setup logic (or an equivalent checked-in SQL fixture) and synthetic image files. Test the snapshot/export/verify flow.
2. Exercise SQL backup and restoration of that disposable MariaDB database separately from staging conversion.
3. Test the staging converter and reconciliation against the archive; later test a new-domain importer in a second disposable *database container*, not another HA instance.
4. When ready, pause writes briefly on your existing HA add-on, capture a real full snapshot, and check it without modifying source rows. Keep private snapshots offline or encrypted.
5. At final cutover, require a new target read-back, box-number/QR compatibility checks and an independently restorable production SQL backup.

**Known limitation:** the present migration ZIP is a validated *logical staging archive*, not a full MariaDB physical/SQL restore mechanism. A production restore drill requires a separate SQL backup and disposable MariaDB instance. Also, the capture tool's writes-paused flag only records the operator's assertion; it cannot itself stop other writers.

## Number allocator cutover gate

Before enabling new container creation, preserve the final snapshot's
box_number_seq AUTO_INCREMENT plus historical issued-label evidence. Run
the explicit scoped initializer described in [CONTAINER-NUMBERS.md](CONTAINER-NUMBERS.md)
after the target importer finishes and before allowing writers. A restored
older target backup likewise needs reconciliation of subsequent issued
numbers. No automatic HA migration or activation is introduced.


## Measured inventory activation is a separate change

See [MEASURED-ACTIVATION.md](MEASURED-ACTIVATION.md) for the proposed offline
activation, fencing, backup and recovery gates after a verified modern
counted target exists. Do not combine initial legacy import/cutover with
measured activation, use the Mac synthetic seed on existing data, or treat
a migration archive as a complete restorable SQL backup. This is a proposal,
not approval to migrate, change credentials or activate production.
