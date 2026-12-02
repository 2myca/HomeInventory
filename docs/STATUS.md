# BoxTrack — Status

Updated 2026-12-01. **Phase 0: legacy API and storage audit started** on `phase-0-legacy-contract-audit`.

## Current work

- PR #1's docs baseline is on `main`. The existing Home Assistant add-on remains the running implementation.
- Completed initial source review of Flask app routing, legacy search, rooms, boxes, item catalogue, photos, UPC lookup, MariaDB tables/migrations and B1 label code. See [CODE-AUDIT.md](CODE-AUDIT.md).
- Added a Python standard-library AST compatibility guard in `tests/test_legacy_surface.py`, covering key endpoints and storage structures. **This is only a static surface test**: it does not establish actual response contracts, runtime behavior, HA deployment safety or migration readiness.
- No runtime application files or database migrations are changed in this slice.

## Findings affecting migration

1. `room_items.location` already stores a free-text position for loose items; boxes have only a room foreign key. Preserve this field before designing nested location entities.
2. Search and image routes have no standalone GroundCore household access layer. Public deployment or Presents data must wait for server-side authorization.
3. Current QR labels encode direct/HA-dependent URLs and box numbers. Stable opaque IDs and old-label compatibility are required before retiring HA.
4. Existing API is sufficient for the first browse/find/box UI; write semantics, UPC and image handling still need integration characterization.
5. Present workspace must not use normal inventory storage without a security policy that excludes gift data from search, activity, labels, exports and offline caches.

## Next checkpoint: Phase 0 characterization

- Prepare a disposable MariaDB fixture (no private household records) and test actual JSON responses, quantity increments, search priority/deduplication, missing images, ingestion limits and labels.
- Inventory all routes and SQL migrations, measure scope of the current UI/JS coupling, and document rollback/export.
- Author a versioned BoxTrack OpenAPI specification from verified behavior and generate typed client definitions.
- Then build the new Vue Find → Box Detail → Quick Pack → Label slice alongside the existing HA page, initially behind a separate route/feature flag.
- Test the existing UI and the new slice on a real Home Assistant instance before making the new interface the default.

## Verification

Initial static source audit complete. No MariaDB, Home Assistant runtime, native device, B1 print or GroundCore integration tests performed. The new source-inspection tests are provided for CI/local execution but are **not claimed as run** in this environment.
