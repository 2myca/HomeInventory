# Run BoxTrack on your Mac — one command

**Modern authenticated preview:** see [MODERN-MAC.md](MODERN-MAC.md) for
the separate `modern-dev.sh` candidate, readiness checks and TLS trust.
The instructions below are the older disposable read-only preview.

**Prerequisite:** Docker Desktop running, and this repository checked out. No second Home Assistant, Node, Python, Flask, or MariaDB installation is required on the Mac.

From the repository root:

```bash
bash dev.sh
```

Open **http://127.0.0.1:5173**. This starts a containerized Vue app and a read-only API using synthetic inventory (Garage, Camping gear, Box #42). On the first run, it also generates a disposable MariaDB fixture and imports it into a local domain test database, exercising source snapshots, checksums, new-domain import and SQL restore. Subsequent runs reuse only the resulting **synthetic** SQLite fixture.

```bash
bash dev.sh down
```

The script does not contact your Home Assistant installation or use its MariaDB credentials. The UI and Vite assets are published only on your Mac's loopback port 5173; API traffic is proxied internally and port 5051 is not published. The containers share one network namespace and use Docker's existing bridge network, avoiding custom subnet allocation. A real production identity provider is **not** available; GroundCore authentication is intentionally local-only stubbed.

To see logs, run `docker compose -f deploy/local/compose.yml logs -f`. If port 5173 is already taken, use `BOXTRACK_DEV_WEB_PORT=5174 bash dev.sh` and open port 5174 instead.

If the page loads before dependencies are installed, give Docker a moment to initialize, then refresh. To check the real API through the UI proxy: `curl -fsS http://127.0.0.1:5173/api/v1/containers`. The JSON should include synthetic box number 42.

**Do not use this development configuration with real inventory** or expose port 5173 outside loopback. Private inventory exports and hosting migration require authenticated and access-controlled target services, not the dev stub.

## Data migration acceptance — priority next checkpoint

A complete **real HA export has already passed offline import and read-back** (2,765 original records). The new acceptance report on this branch adds aggregate per-table/domain coverage and lists data still requiring typed models. This is not a hosted or production import. Before any deployment/cutover we need a supervised, read-only export from your HA environment, a separate independently restorable SQL and image backup, a full migration ZIP (12 current tables plus media/allocator state), and a new-domain import into an isolated target. Verification must compare every source and target record, relationship, box number, image hash and exception. No cutover on missing or unexplained fields. Real-world importer acceptance will happen before we enable hosted inventory, and the same versioned archive will serve both local and hosted targets.

The hosted workflow will be: verified source archive → authenticated migration/import endpoint or controlled administrator CLI → new BoxTrack domain store → target read-back + exception report → authorized household acceptance → cutover. The import must be idempotent, support resuming/errors and avoid putting private locker or gift information in a public-facing endpoint. Home Assistant must remain authoritative until the real import is reviewed and approved.

## Verify a real HA migration archive before hosting

Once a consistent export has been captured from HA (with its image files, in an authorized maintenance window), run from the repo root:

```bash
bash verify-import.sh /private/path/to/boxtrack-migration.zip
```

This runs **offline, network-disabled Docker containers**, validates the archive, converts all source records to the new model, verifies them by reading back an isolated acceptance SQLite database, and produces **two private aggregate-only acceptance reports** (`.report.md` and `.report.json`). They summarize coverage, quantities, unplaced catalogue records and remaining release gates, without exposing raw item names, photo filenames, storage locker codes or other source values. It never uploads anything, connects to HA, or serves the converted data through the development API. Review files are stored under Git-ignored `.local/migration-acceptance/` with private permissions. **Rerun the same command after merging this PR** with the existing private ZIP. It creates a new acceptance database and report files, leaving the previous successful database untouched. Read the reported `.report.md` locally; do not upload real inventory or its source ZIP to GitHub or CI.

**Export acquisition:** The existing HA UI button still exports JSON (not a complete backup). A new [operator-only complete ZIP exporter](HA-COMPLETE-EXPORT.md) is included in the Home Assistant add-on and is requested by enabling `migration_export_on_start` (disabled by default) in the add-on configuration and restarting it during a maintenance window. Export occurs before the web service and HA area synchronization start, with no container-shell access or legacy HTTP endpoint. We cannot claim a live migration works until the ZIP has been created from your installation and passed the offline acceptance check.

Once the archive passes, importing it into a **hosted version** is the same mapping process, but must use a secure authenticated administration channel, explicit destination household, idempotent import, complete media transfer and independent target read-back. That hosted importer is **not implemented** and must be finished and tested before deployment. The new v1 read-only API is *not* an import API.

For the proposed early opt-in HA synthetic preview and feedback sequence,
see [HA-PREVIEW.md](HA-PREVIEW.md). The current Mac preview is not that
secure deployed application and must not be network-exposed.
