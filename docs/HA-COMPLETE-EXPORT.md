# Complete Home Assistant migration export

The current **Export** button downloads JSON with rooms, categories, items, boxes and box contents. It is a useful legacy compatibility export, but **not a complete migration archive**: it omits loose room placements, warranties, credit-card rules, images, lockers, wizard state and database allocation information.

**Do not rename or wrap the JSON as a ZIP.** The migration verifier correctly requires the complete archive.

## What's new

The add-on now includes `/app/full_migration_export.py`, an **operator-only command** which creates a private ZIP containing:

- All 12 recognized MariaDB tables, retaining source columns and original IDs without rounding decimals or dropping dates
- Every referenced photo's raw bytes with SHA-256 hashes
- Database `AUTO_INCREMENT` state, including the next printed box number
- A manifest, per-table row counts and a source snapshot checksum
- Verification of the archive on disk before reporting success

The file is compatible with `bash verify-import.sh /path/to/full.zip` on your Mac. The exact same archive can later be used as the input for an authenticated hosted migration importer, once that exists.

## How to create the full ZIP

**This is not yet a UI button.** The existing Flask app exposes legacy APIs without trustworthy household authentication, and the complete archive may include *locker gate codes, purchase records and private photographs*. Adding a public HTTP download route would be unsafe.

The full export command ships **inside the Home Assistant Box Inventory add-on**, not the general HA Terminal environment. Before running it:

1. Make a normal Home Assistant backup, including the MariaDB add-on and Box Inventory storage. Keep that as your separate rollback/recovery copy; a migration ZIP is not a SQL restore.
2. Schedule a maintenance period and ensure **all inventory writes are paused**: nobody packing/unpacking, adding images or changing rooms, and no startup HA area sync. The CLI flag is an assertion, not a process lock.
3. Open a trusted shell **inside the running Box Inventory add-on container**, using Home Assistant host administrator/console facilities. Do not assume that the ordinary Home Assistant Terminal & SSH add-on can access another add-on's files. Do not enable public SSH solely to obtain this ZIP.
4. Within the Box Inventory add-on container run:

```sh
cd /app
python3 full_migration_export.py --writes-paused
```

The tool will report a file under `/share/boxtrack-migration/` and its row/photo counts. The add-on now mounts the Home Assistant shared directory; the export directory is created with mode `0700`, the ZIP with mode `0600`. Transfer this file **privately** to your Mac using an administrator-controlled method; do not place it in an unprotected web folder, attach it to GitHub or upload it to this chat.

**If you do not have access to the add-on's container shell, do not improvise with an HTTP export or run SQL commands on the live database.** The follow-up should implement a secure supported operator export action for HA that does not expose the data through the legacy unprotected API. The export mechanism itself is now testable independently.

## Verify on your Mac

Once the full ZIP is copied into a private folder on your Mac, from the repository root run:

```sh
bash verify-import.sh /private/path/to/boxtrack-full-XXXXXXXX.zip
```

This runs a network-disabled offline importer, validates every archived table, reference, photo checksum and box-number allocation, creates a new private domain acceptance database, and reads it back. **It does not connect to Home Assistant, upload the archive or replace the synthetic development fixture.**

The output database contains the full source provenance, including potentially sensitive metadata, so protect it as carefully as the original ZIP.

## Remaining release gates

A successful archive export and offline import is strong evidence that source data maps without silent loss, but does not yet prove that your hosted BoxTrack service can import it. Prior to a cutover we will build a production authenticated importer, enforce destination household ownership, copy photos to protected media storage, independently read everything back, resolve old `?box=N` QR codes and rehearse rollback.

Only after a successful **real source** dry run and explicit acceptance should your old HA inventory stop being authoritative.
