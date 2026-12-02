# BoxTrack — Status

Updated 2026-12-02. **Step 3 — local-only versioned read API**, PR pending review.

## Implemented

- `services/boxtrack_api/app.py`: Flask `/api/v1/locations`, `/api/v1/containers`, `/api/v1/containers/{id}`, `/api/v1/containers/{id}/placements`, `/api/v1/catalogue-items`, and `/api/v1/search`.
- Reads only the new domain-shaped SQLite test store from Step 2. Data is filtered by household, and `inventory.view` is required; auth relies on the explicit **test/local-only GroundCore stub**. Production mode fails closed.
- `tests/test_v1_api.py` tests HTTP responses, inventory identity/placements, search, cross-household isolation, disabled/production identity, lack of write endpoints, and no source-provenance exposure.
- [V1-API-DEV.md](V1-API-DEV.md) documents how to run and inspect the API on a Mac with **synthetic** inventory.
- Existing HA Flask app and unversioned `/api/` routes are untouched.

## Not yet production-ready

- GroundCore is not yet integrated, and local dev stub authentication is not a secure replacement.
- SQLite is a disposable acceptance store, not a final production database.
- The `/api/v1` contract is still under development; no generated frontend types or Vue application is included.
- No write methods, offline synchronization, gift privacy, real image serving, idempotent transactions or per-household production access controls are implemented.

## Validation

**Checkpoint C:** [BoxTrack Python tests run 46933949957](https://github.com/Sna-ke/HomeInventory/actions/runs/46933949957) **passed all 46 tests**, covering import, archive integrity and HTTP contract/security checks with fake inventory. No tests use real household inventory. The subsequent edits only update documentation, the OpenAPI draft and workflow trigger configuration; application and test source are unchanged.

## Next

1. Confirm review/merge of the repeatable Mac rehearsal fix separately (PR #7).
2. Review this Step-3 read API and OpenAPI contract.
3. Select the production datastore, implement the GroundCore-bound security interface when its contracts are available, and generate TypeScript API types.
4. Start the first responsive Vue Find → Box Detail slice against the dev API; keep old HA behavior running.
