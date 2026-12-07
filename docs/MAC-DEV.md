# BoxTrack — Local migration rehearsal on a Mac

For the separate modern authenticated Mac preview, see
[MODERN-MAC.md](MODERN-MAC.md). This document is the legacy rehearsal.

> **Preferred setup:** from the repository root run `bash dev.sh`. It runs the entire Vue + API development environment in Docker. See [LOCAL-START.md](LOCAL-START.md). The manual steps below are retained only for debugging or contributors.

This setup needs **Docker Desktop**, Git and a checkout of this repository. It does **not** need a second Home Assistant instance, an accessible Home Assistant MariaDB server, or access to your real inventory.

## Run the complete rehearsal

From the root of the HomeInventory repository:

```sh
bash deploy/dev/rehearse.sh
```

The script starts a network-disabled MariaDB 11.4 container (Docker `network_mode: none`) and runs the migration container in the same isolated network namespace (via localhost, without a new subnet), initializes the **existing application schema** through `db.init_db()` and `db.migrate_db()`, and inserts a synthetic fixture (Garage, Box #42, loose item on Shelf 3, UPC, warranty, locker, photo and unfinished packing session). It then:

1. Creates a new, full-table + photo migration ZIP using `snapshot.py`.
2. Verifies checksums, source record counts, links, placements and next printed box number.
3. Imports the archive into a **new domain-shaped SQLite test database** with locations, containers, catalogue entries, placements and attached image bytes, then independently reads everything back and compares it to the source.
4. Uses `mariadb-dump` to make an independently restorable SQL backup.
5. Restores the SQL into `box_inventory_restored` on the isolated MariaDB container.
6. Compares **every row in all 12 source and restored MariaDB tables and every next AUTO_INCREMENT value**.

A passing run establishes that the synthetic fixture survives capture, a first import into the **new inventory structure**, and independent SQL restore. It does **not** establish that your actual inventory has migrated or that the eventual production database service is ready. SQLite is only the test destination for this step.

## Inspect results

Private synthetic archives, new-domain `domain-*.sqlite` test databases and SQL backup are written to `.local/boxtrack-rehearsal/`, which is Git-ignored. No MariaDB port is exposed. Docker does not create a project subnet: MariaDB has networking disabled, and the migration process shares its isolated network namespace to connect via `127.0.0.1`.

The script cleans up the ephemeral container after it completes. To inspect the database, open the generated `domain-*.sqlite` in a SQLite viewer, or run a standalone troubleshooting Compose session. An example MariaDB shell command for an active fixed-name stack (from older runs) is:

```sh
docker compose -f deploy/dev/compose.yml exec mariadb \
  sh -c 'mariadb -u root -p"$MARIADB_ROOT_PASSWORD" box_inventory_dev'
```

Each run uses disposable named Docker volumes and cleans up only its own project on exit. The application files are mounted read-only in the migration container.

## Run again safely

Just run the same command a second time:

```sh
bash deploy/dev/rehearse.sh
```

Each invocation uses a **fresh, uniquely named Compose project** with new synthetic database and image volumes. The script automatically deletes only that run's disposable containers and volumes (even if a step fails), while retaining the ZIP, new-domain SQLite database and SQL backup under `.local/boxtrack-rehearsal/`. It **does not delete** volumes created by older versions of the script. You do not need `docker compose down --volumes` to rerun.

If you previously ran the fixed-name rehearsal, those older local volumes remain unchanged. Do not prune Docker networks or volumes globally.

## How real inventory fits later

For production migration, we will first establish a SQL backup and image copy with a tested restore. With the HA BoxTrack app's writes paused, the source snapshot can be captured using a **read-only MariaDB user** and separately accessible image files. The snapshot is transformed into a redesigned domain model and imported into a new database, with read-back reconciliation. The production database is not altered by that process.

We do **not** currently provide a production HA connection command or an automatic cutover. This is intentional until the source capture, target importer and identity/security boundaries are verified.

GroundCore remains a development-only stub; no login/household integration is required for this synthetic data rehearsal. The new UI will eventually use the versioned `/api/v1` contract without changing legacy `/api` consumers.

## Troubleshooting

- **Port conflict:** none expected; the Compose file exposes no host ports.
- **Second run refuses to seed:** update to this version; new runs use isolated fresh projects, so existing earlier data is not reused.
- **Docker address pools exhausted:** this Compose setup uses `network_mode: none` for MariaDB and `network_mode: service:mariadb` for migration. It deliberately allocates **no new Docker subnet**. Do not run `docker network prune` or remove other applications' networks.
- **Image download errors:** Docker Desktop must be running and have network access to download MariaDB/Python images and Python dependencies during image build.
- **Permission errors writing `.local/`:** ensure the repository directory is writable by your Mac user and Docker Desktop has file-sharing access.
- **Failure on schema initialization:** inspect `db.py` behavior and the error; do not patch production data or bypass migrations to force the rehearsal through.

## Next modern Mac feedback milestone (not ready yet)

The existing disposable development preview remains unchanged. The next
slice after movement UI is a separate, single-command Docker environment
for the modern authenticated app: loopback HTTPS, actual local API and
separate MariaDB credential/inventory databases, synthetic fixtures only.
See STATUS.md and HA-PREVIEW.md. Do not point it at the existing HA database
or weaken cookie/origin validation; exact commands follow verified packaging.
