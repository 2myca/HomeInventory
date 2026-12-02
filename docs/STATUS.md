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

The read-only snapshot exporter (`tools/migration/snapshot.py`) now captures all recognized source tables and image bytes into a checksum-verified archive. The staging/reconciliation CLI (`tools/migration/reconcile.py`) converts and checks every staged record, box number, future box-number allocator value, reference and placement quantity. **These are preparation tools only**: actual new-domain importer, target read-back comparison, HA deployment-specific snapshot setup and production cutover remain unimplemented. The exporter requires all application writers to be stopped and never replaces the old convenience export. See [MIGRATION-RUNBOOK.md](MIGRATION-RUNBOOK.md).

The GroundCore stub has **not** been wired into Flask, and it is not real authentication. It is only a proof of the interface and may run solely when explicitly configured in local/test. No multi-household or Presents functionality may be deployed against it.

## Validation

Source code and MariaDB table definitions were inspected. Snapshot unit scenarios were exercised in an isolated local Python environment (8 passed); the exact branch test suite is now scheduled through lightweight PR CI and must be checked before merge. No live MariaDB/HA integration test or actual restore rehearsal has been run. No production data, API routes, image storage or HA configuration changed. Keep the PR in review until test execution and reconciliation design are accepted.

## Next implementation slice

1. Test snapshot/export and SQL backup/restore with synthetic data in a disposable MariaDB container—**no second Home Assistant environment needed**. Later capture existing HA source data read-only in a controlled maintenance window.
2. Create a target domain mapping/OpenAPI from the staging graph, explicitly covering all records, identity, photos, warranties and old printed labels.
3. Run the conversion + a target importer on synthetic and representative snapshots, with zero unexplained data loss.
4. Add the first `/api/v1` compatibility adapter and generated Vue client while keeping `/api` and the HA frontend unchanged.
5. Gradually replace legacy storage only after reconciliation, real-stack tests and rollback approval.

See [PLAYBOOK.md](PLAYBOOK.md), [MIGRATION.md](MIGRATION.md), and [API-VERSIONING.md](API-VERSIONING.md).

## Environment clarification (2026-12-01)

The user has one production Home Assistant installation. Migration rehearsals must require **only disposable MariaDB/BoxTrack containers**, not a second Home Assistant. The logical migration archive is not by itself a MariaDB restore backup; maintain a separate, tested SQL backup and image copy. See [MIGRATION-RUNBOOK.md](MIGRATION-RUNBOOK.md).
