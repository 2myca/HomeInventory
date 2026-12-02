# Run BoxTrack on your Mac — one command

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

The current synthetic export/import checks are successful, but *real existing inventory has not been tested*. Before any deployment/cutover we need a supervised, read-only export from your HA environment, a separate independently restorable SQL and image backup, a full migration ZIP (12 current tables plus media/allocator state), and a new-domain import into an isolated target. Verification must compare every source and target record, relationship, box number, image hash and exception. No cutover on missing or unexplained fields. Real-world importer acceptance will happen before we enable hosted inventory, and the same versioned archive will serve both local and hosted targets.

The hosted workflow will be: verified source archive → authenticated migration/import endpoint or controlled administrator CLI → new BoxTrack domain store → target read-back + exception report → authorized household acceptance → cutover. The import must be idempotent, support resuming/errors and avoid putting private locker or gift information in a public-facing endpoint. Home Assistant must remain authoritative until the real import is reviewed and approved.
