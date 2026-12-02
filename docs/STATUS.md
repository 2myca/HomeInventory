# BoxTrack — Status

Updated 2026-12-01. Phase 0 — data-model staging and API compatibility groundwork.

## Current branch

`phase-0-lossless-backup-groundcore-stub` (separate PR; do not merge until review).

- Confirmed PR #2 is merged into main.
- Audited current export and import: `POST /api/export` does **not** include loose room placements, image binaries, warranty metadata, storage lockers and other tables, so it is not suitable as a full migration source.
- Documented a new **information-preserving**, not schema-preserving, migration in [DATA-MIGRATION.md](DATA-MIGRATION.md).
- Added a deterministic, read-only staging graph transform in `tools/migration/transform.py`, with proposed mapping and legacy source IDs; no target DB or production state is changed.
- Added migration tests `tests/test_migration_transform.py` and a **local/test-only**, fail-closed GroundCore household identity stub in `tools/groundcore_stub.py` and its tests.
- Documented parallel API versioning in [API-VERSIONING.md](API-VERSIONING.md): legacy unversioned HA routes, new `/api/v1` contract behind an adapter; no `v1` runtime routes or spec published yet.

## Important boundary

The transform accepts a separately obtained JSON table snapshot; **the source snapshot exporter, media archive/checksum validation, actual new-domain importer, read-back reconciliation and cutover tooling are not implemented yet**. Do not use the current JSON export as a complete backup. Existing HA data remains authoritative.

The GroundCore stub has **not** been wired into Flask, and it is not real authentication. It is only a proof of the interface and may run solely when explicitly configured in local/test. No multi-household or Presents functionality may be deployed against it.

## Validation

Source code and MariaDB table definitions were inspected. Unit tests were authored but **not executed** in a local or CI runtime in this session. No production data, API routes, image storage or HA configuration changed. Keep the PR in review until test execution and reconciliation design are accepted.

## Next implementation slice

1. Capture a complete, consistent read-only database snapshot plus image files in a test deployment and validate a restore (never touch real inventory first).
2. Create a target domain mapping/OpenAPI from the staging graph, explicitly covering all records, identity, photos, warranties and old printed labels.
3. Run the conversion + a target importer on synthetic and representative snapshots, with zero unexplained data loss.
4. Add the first `/api/v1` compatibility adapter and generated Vue client while keeping `/api` and the HA frontend unchanged.
5. Gradually replace legacy storage only after reconciliation, real-stack tests and rollback approval.

See [PLAYBOOK.md](PLAYBOOK.md), [MIGRATION.md](MIGRATION.md), and [API-VERSIONING.md](API-VERSIONING.md).
