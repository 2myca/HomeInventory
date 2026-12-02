# BoxTrack — Local migration rehearsal on a Mac

This setup needs **Docker Desktop**, Git and a checkout of this repository. It does **not** need a second Home Assistant instance, an accessible Home Assistant MariaDB server, or access to your real inventory.

## Run the complete rehearsal

From the root of the HomeInventory repository:

```sh
bash deploy/dev/rehearse.sh
```

The script starts a private, unexposed MariaDB 11.4 container, initializes the **existing application schema** through `db.init_db()` and `db.migrate_db()`, and inserts a synthetic fixture (Garage, Box #42, loose item on Shelf 3, UPC, warranty, locker, photo and unfinished packing session). It then:

1. Creates a new, full-table + photo migration ZIP using `snapshot.py`.
2. Verifies checksums, source record counts, links, placements and next printed box number.
3. Uses `mariadb-dump` to make an independently restorable SQL backup.
4. Restores the SQL into `box_inventory_restored` on the isolated MariaDB container.
5. Compares **every row in all 12 tables and every next AUTO_INCREMENT value** between source and restored databases.

A passing run establishes that the synthetic fixture survives capture and SQL restore. It does **not** establish that your production inventory has migrated to the new BoxTrack model.

## Inspect results

Private synthetic archives and SQL backup are written to `.local/boxtrack-rehearsal/`, which is Git-ignored. No MariaDB port is exposed and the Compose network is isolated.

For local database inspection inside the container:

```sh
docker compose -f deploy/dev/compose.yml exec mariadb \
  sh -c 'mariadb -u root -p"$MARIADB_ROOT_PASSWORD" box_inventory_dev'
```

The database and synthetic images use named Docker volumes. The application files are mounted read-only in the migration container.

## Run again (development volumes only)

The rehearsal deliberately refuses to seed a database that already contains records. To reset the **local rehearsal only** and retry:

```sh
docker compose -f deploy/dev/compose.yml down --volumes
bash deploy/dev/rehearse.sh
```

**Warning:** `down --volumes` deletes the project's named local rehearsal databases and synthetic images. It does not remove the saved `.local/` archives, and it cannot connect to your production HA MariaDB, but never run a `down --volumes` command against an unrelated Compose project.

## How real inventory fits later

For production migration, we will first establish a SQL backup and image copy with a tested restore. With the HA BoxTrack app's writes paused, the source snapshot can be captured using a **read-only MariaDB user** and separately accessible image files. The snapshot is transformed into a redesigned domain model and imported into a new database, with read-back reconciliation. The production database is not altered by that process.

We do **not** currently provide a production HA connection command or an automatic cutover. This is intentional until the source capture, target importer and identity/security boundaries are verified.

GroundCore remains a development-only stub; no login/household integration is required for this synthetic data rehearsal. The new UI will eventually use the versioned `/api/v1` contract without changing legacy `/api` consumers.

## Troubleshooting

- **Port conflict:** none expected; the Compose file exposes no host ports.
- **Second run refuses to seed:** expected; use the local-only reset command above if the synthetic data can be discarded.
- **Docker networking or image download errors:** Docker Desktop must be running and have network access to download MariaDB and Python images and the small Python dependencies.
- **Permission errors writing `.local/`:** ensure the repository directory is writable by your Mac user and Docker Desktop has file-sharing access.
- **Failure on schema initialization:** inspect `db.py` behavior and the error; do not patch production data or bypass migrations to force the rehearsal through.
