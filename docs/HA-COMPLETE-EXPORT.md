# Complete Home Assistant migration export

The current **Export** button downloads JSON with rooms, categories, items, boxes and box contents. It is a useful legacy compatibility export, but **not a complete migration archive**: it omits loose room placements, warranties, credit-card rules, images, lockers, wizard state and database allocation information.

**Do not rename or wrap the JSON as a ZIP.** The migration verifier correctly requires the complete archive.

For the **new** inventory database (`boxtrack_inventory`), see [INVENTORY-EXPORT.md](INVENTORY-EXPORT.md). This page covers only the legacy HA app.

## What's new

The add-on now includes `/app/full_migration_export.py`, an **operator-only command** which creates a private ZIP containing:

- All 12 recognized MariaDB tables, retaining source columns and original IDs without rounding decimals or dropping dates
- Every referenced photo's raw bytes with SHA-256 hashes
- Database `AUTO_INCREMENT` state, including the next printed box number
- A manifest, per-table row counts and a source snapshot checksum
- Verification of the archive on disk before reporting success

The file is compatible with `bash verify-import.sh /path/to/full.zip` on your Mac. The exact same archive can later be used as the input for an authenticated hosted migration importer, once that exists.

## How to create the full ZIP (Home Assistant app settings)

**No container shell is needed.** The new operator-controlled option in Home Assistant performs the complete export during add-on startup, **before the web application or Home Assistant area synchronization starts**. It is disabled by default and runs only when requested.

1. First make a normal Home Assistant backup including MariaDB and Box Inventory app data. This separate backup is essential for recovery; the migration ZIP is not a SQL restore.
2. Update the Box Inventory app to **version 3.6.7**. Stop packing/unpacking and make sure no other process or app is writing to its dedicated inventory database or image folder.
3. Open **Settings → Apps → Box Inventory Tracker → Configuration**, enable **migration_export_on_start**, save, and **restart the Box Inventory app**.
4. In the app log, confirm the entry **“Verified private migration archive”** together with row and photo counts. The startup process will create a new full ZIP in **/share/boxtrack-migration/**. The regular web service starts only after archive verification succeeds. If verification fails, startup stops and logs an error rather than running on an unverified export.
5. Use your trusted Home Assistant share-file access or administrator-controlled transfer to copy the ZIP privately to your Mac. Do not paste the archive into this chat, GitHub, or an exposed web directory.
6. **Turn migration_export_on_start OFF again** after capturing the ZIP and save the setting. Otherwise a future app restart will create another archive.

The export folder is created with mode `0700`, the ZIP with `0600`. It may still be visible to Home Assistant administrators or other privileged add-ons with share access, so protect it accordingly and delete old copies once safely backed up. The archive may contain *storage locker gate codes, warranty/purchase records and photographs*.

This startup export prevents the **Box Inventory app itself** from writing during capture. The flag does not lock external MariaDB clients. Ensure no external process is writing to the same source data, and capture the referenced image files within the same maintenance window. The ordinary legacy JSON Export button remains available and unchanged; **it is not a full migration export**.

The source has not yet been verified against an actual Home Assistant installation. Do not retire the old app or plan hosted cutover until the private ZIP passes an independent real-inventory import and reconciliation check.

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
