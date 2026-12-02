# BoxTrack — Status

Updated 2026-12-02. **Step 5 — one-command Docker preview and real-migration acceptance priority.**

## New branch

`step-5-one-command-docker-dev` changes the preferred local developer workflow to `bash dev.sh` from the repo root. It starts the frontend and API in Docker, initializes/reuses an isolated *synthetic* domain fixture, reports readiness only after an actual proxied API call, and provides `bash dev.sh down`. See [LOCAL-START.md](LOCAL-START.md).

A separate `bash verify-import.sh /path/to/full-migration-archive.zip` verifies an export and imports it to an **offline private acceptance datastore** with independent read-back. It does not upload real data or expose it via the development UI.

**Unresolved priority:** produce the authorized complete export from the *actual* Home Assistant database with matching image files, verify independently restorable SQL/photo backups and perform a no-loss conversion/reconciliation. A hosted importer with authentication, explicit household assignment, resumable/idempotent processing and target read-back is not yet implemented. This must be done **before hosting production inventory or retiring HA**, rather than after the remaining UI features.

## Verified so far

Previous migrations and source-schema rehearsals succeeded on synthetic data. The first Vue slice and versioned read-only Flask API are available on `main`. No real data has been accessed or migrated. Check the new local-stack CI run before merging this PR.

## Next engineering order

1. One-command local Docker preview validation.
2. Read-only production HA export capture with images and restore rehearsal; test the actual migration archive through `verify-import.sh`.
3. Hosted import architecture with secure administrative channel and read-back reconciliation.
4. Versioned write operations, Quick Pack, scanning and labels, with eventual GroundCore authentication.
