# BoxTrack — Status

Updated 2026-12-02. **Step 6: Complete HA migration archive export** on `step-6-ha-complete-migration-export`.

## What this PR fixes

The existing Home Assistant `POST /api/export` returns legacy JSON that omits images, room-level placements, warranties, locker details and other tables. It remains intentionally unchanged for backward compatibility.

Added an **operator-only full ZIP exporter**, `box-inventory-tracker/app/full_migration_export.py`. It captures every known MariaDB table, images, checksums and box-number allocator metadata, self-verifies the ZIP, does not overwrite existing exports and writes a private file in the mounted HA share. No new HTTP download endpoint was created because the legacy app does not have secure production authorization; a complete archive can contain very sensitive information.

The existing migration verifier `verify-import.sh` accepts the new full ZIP, verifies every row/photo and imports into a separate private acceptance domain database. Synthetic integration tests exercise the **actual HA add-on exporter** against MariaDB and then use the independent importer.

See [HA-COMPLETE-EXPORT.md](HA-COMPLETE-EXPORT.md). **Real user inventory has not yet been exported or migrated**. The add-on now offers **migration_export_on_start** (default false). After a normal HA backup, the administrator can enable the option, restart the add-on and retrieve the verified ZIP from the private HA share—no container shell needed. The export happens before Gunicorn and HA area synchronization resume; it is not an unauthenticated HTTP endpoint. Explicitly disable the option after export. No actual production inventory has been exported yet.

## Next acceptance steps

1. CI validates the exact HA add-on exporter and independent target importer against synthetic MariaDB and image fixtures.
2. Review and squash-merge, then update the HA add-on to version 3.6.7.
3. Take an independently restorable HA/MariaDB backup and enable migration_export_on_start in HA add-on configuration, restart, verify logged counts, transfer ZIP privately, then disable the option.
4. Verify privately on your Mac with `bash verify-import.sh /private/path/to/full.zip` and review any discrepancies. Never import real data into the local stub-authenticated UI.
5. Create secure authenticated hosted import and read-back workflow; preserve old printed QR mappings; maintain HA as source until explicit cutover.

GroundCore integration, hosted production store and authorization, write API and further Vue features remain separate work.
