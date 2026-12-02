#!/usr/bin/env bash
# Synthetic-only Mac Docker rehearsal. No production Home Assistant connection.
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p .local/boxtrack-rehearsal
umask 077

echo "Starting private disposable MariaDB..."
docker compose -f deploy/dev/compose.yml up -d --wait mariadb

echo "Seeding legacy schema and validating migration archive..."
docker compose -f deploy/dev/compose.yml run --build --rm migration

dump=".local/boxtrack-rehearsal/synthetic-source-$(date -u +%Y%m%dT%H%M%SZ).sql"
if [[ -e "$dump" ]]; then
  echo "Backup exists. Refusing to overwrite: $dump" >&2
  exit 1
fi
echo "Creating SQL backup (separate from migration ZIP)..."
docker compose -f deploy/dev/compose.yml exec -T mariadb sh -c \
  'exec mariadb-dump --single-transaction --quick -u root -p"$MARIADB_ROOT_PASSWORD" box_inventory_dev' > "$dump"

echo "Restoring into a new database in the same isolated MariaDB container..."
docker compose -f deploy/dev/compose.yml exec -T mariadb sh -c \
  'exec mariadb -u root -p"$MARIADB_ROOT_PASSWORD" -e "CREATE DATABASE box_inventory_restored CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"'
docker compose -f deploy/dev/compose.yml exec -T mariadb sh -c \
  'exec mariadb -u root -p"$MARIADB_ROOT_PASSWORD" box_inventory_restored' < "$dump"

echo "Validating every restored row and auto-increment value..."
docker compose -f deploy/dev/compose.yml run --rm --entrypoint python migration tools/dev/verify_restore.py

echo "PASS: synthetic migration and SQL restore rehearsal completed."
echo "Private outputs: .local/boxtrack-rehearsal/"
