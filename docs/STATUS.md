# BoxTrack — Status

Updated 2026-12-02. **Step 1: Mac Docker migration rehearsal** on branch `step-1-mac-docker-migration-rehearsal`.

## Current work

PR #3 has been squash-merged. The migration snapshot, deterministic staging graph, reconciliation and GroundCore development-only stub are now on main. The next acceptance goal is to test those against **the existing MariaDB schema**, not merely in-memory synthetic dictionaries, without a second Home Assistant installation.

- Added `deploy/dev/compose.yml` with private Docker network, no database host ports, a disposable MariaDB container and isolated Python migration service.
- Added `tools/dev/rehearse.py` to initialize the legacy schema and migrations, populate synthetic Box #42, loose shelf placement, photo, warranty, locker and packing state, then execute a full archive and staging reconciliation.
- Added `deploy/dev/rehearse.sh` to generate a separate SQL backup, restore it into `box_inventory_restored` and invoke `tools/dev/verify_restore.py` to compare every source/restore table row and next auto-increment value.
- Added [MAC-DEV.md](MAC-DEV.md) with Mac Docker usage, local-only reset, and scope boundaries.
- Added a targeted Docker integration workflow to execute the rehearsal on a pull request. **Checkpoint C:** [Docker rehearsal run 46835171530](https://github.com/Sna-ke/HomeInventory/actions/runs/46835171530) **passed**; Python unit tests [run 46835171234](https://github.com/Sna-ke/HomeInventory/actions/runs/46835171234) **passed**. These test only synthetic data and an isolated Docker database.

## Constraints

**No production data was accessed or modified.** Neither the old HA UI/API nor MariaDB schema/production add-on configuration was changed. No new BoxTrack domain database or importer is claimed yet. GroundCore remains development-only stubbed, not a production authentication mechanism.

The rehearsal uses entirely fake fixture data. Even a passing SQL restore and staging reconciliation is *not* a demonstration of a successful new-domain migration or a live production backup/restore. Those are separate phases.

## Next after CI/review

1. Check Docker integration workflow against the actual legacy schema and correct any discrepancies.
2. Define clean BoxTrack inventory domain/first `/api/v1` OpenAPI contract based on the normalized target entities and stable legacy mapping.
3. Implement idempotent target importer, read-back reconciliation, photo checksum validation and `?box=N` legacy QR compatibility against a separate test database.
4. Build Vue task-first Find → Box Detail → Quick Pack → Label slice against generated API types, leaving HA's original UI available.
5. Rehearse real inventory capture with independently restorable SQL backup and no production writes at a later approved checkpoint.
