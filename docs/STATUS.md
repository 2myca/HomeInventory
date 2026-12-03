# BoxTrack — Status

Updated 2026-12-03. **Step 10 — Independent PostgreSQL staging audit** on `step-9-postgres-import-staging`.

## Actual HA migration acceptance

The owner's local report `acceptance-20261202T225321-20808.report.md` confirms **2,765/2,765 original rows preserved and independently read back**, including 26 locations, 17 containers, 2,567 catalogue records, 47 placements and 2 verified photos. Newly structured private projections cover 78 categories, 6 metadata records, 1 warranty policy, 20 sequence records, 1 wizard state, and no storage-locker records. 46 unique catalogue items have placements and 2,521 do not. The report declares **hosted import/cutover NOT APPROVED**.

The report alone does not prove category/warranty feature parity, backup restore, production authorization, live hosted import, or QR/cutover safety. Private source archive and acceptance database are kept on the owner's Mac and were not used in CI.

## This branch

The new `tools/domain/postgres_stage.py` is an **operator-only PostgreSQL staging importer** for complete verified migration archives, with explicit source installation and destination household, TLS certificate/hostname verification for remote DBs, no API endpoint, no dev-auth use, no credentials in CLI args and a loopback-only test override.

It performs source verification, deterministic mapping and link checks; writes source records, image bytes/hashes and allocator state in a single PostgreSQL transaction; reads back all records and images before commit; and rejects changed archives, household reassignment, missing relationships or corrupted stored data on replay. Existing installation IDs cannot be silently overwritten. The default operational command only creates tables when expressly passed `--initialize`.

**Important:** PostgreSQL is a *candidate staging environment*, not a user-approved production database choice or live BoxTrack domain. This step neither deploys a hosted service nor makes source data available to users. Schema is isolated under `boxtrack_migration` and contains sensitive records. See [POSTGRES-STAGING.md](POSTGRES-STAGING.md).

## Validation

GitHub Actions provisions a disposable PostgreSQL 17 service and tests atomic initial import, exact replay, conflict rejection, rollback on failed target verification, missing links, media integrity and local connection security. No real HA archive or production credentials used.

## Remaining release gates

Independently restore a source SQL/photo backup; confirm unplaced catalogue semantics; decide the production persistence architecture, media retention and GroundCore authorization; build approved production import and access-controlled APIs; independently verify hosted target data; preserve printed box/QR resolutions; rehearse rollback and obtain explicit cutover approval. HA remains authoritative.

## Step 10 update

`tools/domain/postgres_audit.py` opens a separate connection after staging
commit and verifies the full committed PostgreSQL batch in a read-only
transaction. Staging now includes a unique mapping of each printed HA box
number to its preserved container identity and household, and replay verifies
the entire map. Test fixtures cover corrupted or missing mapping, wrong
household/archive and post-commit integrity checks.

The mapping is not a public QR resolver and no inventory data is activated.
The source HA app remains authoritative. See
[POSTGRES-STAGING.md](POSTGRES-STAGING.md).
