# BoxTrack — Status

Updated 2026-12-02. **Step 2: new domain data import and draft API contract** on `step-2-domain-importer-api-contract`.

## Delivered in this branch

- `tools/domain/import_target.py`: isolated new-domain SQLite test datastore with typed locations, containers, catalogue items, placements and media, plus complete legacy mapping. Imports only from a verified migration archive; does not touch source.
- Independent destination read-back, photo SHA-256 checks, box numbers, placement relationship and quantity checks, and source row audit coverage.
- `tests/test_domain_import.py`: synthetic tests for successful round trip, unchanged existing destination, missing reference, tamper detection and explicit household requirement.
- `spec/boxtrack-openapi.yaml`: first **draft** `/api/v1/` read contract. No live API, generated client or GroundCore integration yet.
- Expanded Mac Docker rehearsal to run the importer against real synthetic MariaDB-generated archives and check the resulting domain datastore. Existing SQL source restore rehearsal remains unchanged.
- [DOMAIN-MODEL.md](DOMAIN-MODEL.md): scope, preservation rules, and why SQLite is a rehearsal target rather than an architecture commitment.

## Safety and limitations

Home Assistant deployment, unversioned `/api/` endpoints and existing MariaDB records are **unchanged**. The new datastore accepts explicitly supplied household ownership but implements **no production authentication or private gift access**. It is not safe to publish as a service. The production datastore/API security, media serving policy, stable QR redirect and final migration of all auxiliary source fields to typed domain models remain separate requirements.

## Validation

**Checkpoint C evidence (synthetic data, December 2, 2026):** [Python tests run 46931312214](https://github.com/Sna-ke/HomeInventory/actions/runs/46931312214) **passed 35 tests**; [Docker domain-import rehearsal run 46931314882](https://github.com/Sna-ke/HomeInventory/actions/runs/46931314882) **passed**, including legacy MariaDB fixture, verified snapshot, new-domain typed import and read-back, independent source SQL backup and restore. The CI-tested code is unchanged by subsequent workflow-trigger cleanup and documentation commits. A successful synthetic rehearsal is **not** a read of real inventory or acceptance of a production cutover.

## Next

1. Approve the first domain model and draft API shape.
2. Decide final persistence engine and implement the service with GroundCore integration seam and strict household authorization.
3. Implement `/api/v1/` read endpoints and generated TypeScript types from OpenAPI, keeping legacy HA paths untouched.
4. Add idempotent stock/placement writes, migration mapping and verified legacy `?box=N` resolution.
5. Create the task-first Vue Find → Box → Pack → Label slice alongside the old frontend.
