# BoxTrack — Safe migration snapshot and dry-run runbook

Phase 0. **This is not a production cutover.** The legacy HA add-on remains authoritative.

## Why this exists

The old `POST /api/export` convenience format omits images, loose room placements, locker records, warranties and other data. Never use it as the sole backup. The migration snapshot captures all recognized MariaDB tables **and image files**; the staging transform maps information to domain candidates, not legacy SQL tables.

## Safety prerequisites

1. Obtain a separate Home Assistant/MariaDB backup and a copy of the image volume. **Prove the backup can be restored** in a disposable environment before relying on it.
2. Use a **maintenance window with every application writer stopped**, including photo uploads/deletion and automated HA sync. Merely opening a consistent DB transaction is insufficient for image consistency. The `--writes-paused` flag is an operator assertion, not an automated lock.
3. Execute the snapshot tool in a maintenance/test container or host with read access to the MariaDB database and images volume, and Python with PyMySQL. Stopping the add-on means the CLI cannot be run *inside* that stopped process; use a separate environment.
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

Use test/synthetic records first. Do not upload real household snapshots to public CI or copy them into support chats.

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

These tests use synthetic data and do not require HA or MariaDB. A separate integration test against a disposable MariaDB install and image volume is still required.
