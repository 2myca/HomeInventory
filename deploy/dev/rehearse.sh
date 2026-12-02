#!/usr/bin/env bash
# Synthetic-only Mac Docker rehearsal. No production Home Assistant connection.
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p .local/boxtrack-rehearsal
umask 077

# Each invocation uses fresh temporary volumes. Never remove older projects.
project="boxtrack-run-$(date -u +%Y%m%d%H%M%S)-$RANDOM$RANDOM"
compose=(docker compose -p "$project" -f deploy/dev/compose.yml)
cleanup() {
  result=$?
  trap - EXIT
  echo "Removing only this test project's disposable volumes: $project"
  "${compose[@]}" down --volumes --remove-orphans || true
  exit "$result"
}
trap cleanup EXIT

echo "Starting private disposable MariaDB..."
"${compose[@]}" up -d --wait mariadb

echo "Seeding legacy schema and validating migration archive..."
"${compose[@]}" run --build --rm migration

dump=".local/boxtrack-rehearsal/synthetic-source-${project}.sql"
if [[ -e "$dump" ]]; then
  echo "Backup exists. Refusing to overwrite: $dump" >&2
  exit 1
fi
echo "Creating SQL backup (separate from migration ZIP)..."
"${compose[@]}" exec -T mariadb sh -c \
  'exec mariadb-dump --single-transaction --quick -u root -p"$MARIADB_ROOT_PASSWORD" box_inventory_dev' > "$dump"

echo "Restoring into a new database in the same isolated MariaDB container..."
"${compose[@]}" exec -T mariadb sh -c \
  'exec mariadb -u root -p"$MARIADB_ROOT_PASSWORD" -e "CREATE DATABASE box_inventory_restored CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"'
"${compose[@]}" exec -T mariadb sh -c \
  'exec mariadb -u root -p"$MARIADB_ROOT_PASSWORD" box_inventory_restored' < "$dump"

echo "Validating every restored row and auto-increment value..."
"${compose[@]}" run --rm --entrypoint python migration tools/dev/verify_restore.py

# The migration container runs as root, but the next local Docker stack needs
# the generated 0600 synthetic archive and domain database to be readable by
# the invoking Mac/Linux user. Change owner, not file permissions.
# This runs before the isolated project's EXIT cleanup, while MariaDB is alive.
echo "Setting private synthetic output ownership to the invoking user..."
"${compose[@]}" run --rm --no-deps --entrypoint sh migration -c \
  "chown -R $(id -u):$(id -g) /output"

echo "PASS: synthetic migration and SQL restore rehearsal completed."
echo "Private outputs: .local/boxtrack-rehearsal/"
