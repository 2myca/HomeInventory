#!/usr/bin/env bash
# Explicit operator provisioning inside the isolated MariaDB container.
# Invoked through stdin by modern-dev.sh after database readiness, not
# sourced by the Docker entrypoint (host executable bits vary on macOS).
set -euo pipefail
set +x
umask 077
mode="${1:-}"
case "$mode" in prepare|repair|repair-existing) ;; *) exit 2;; esac
root_password="$(cat /run/secrets/root-password)"
auth_password="$(cat /run/secrets/auth-password)"
if [[ ! "$root_password" =~ ^[a-f0-9]{64}$ || ! "$auth_password" =~ ^[a-f0-9]{64}$ ]]; then
    echo "Invalid synthetic database credentials; no changes made." >&2
    exit 1
fi
options="$(mktemp /tmp/boxtrack-db-client.XXXXXX)"
trap 'rm -f "$options"' EXIT
printf '[client]\nuser=root\npassword=%s\nprotocol=socket\nsocket=/run/mysqld/mysqld.sock\n' "$root_password" > "$options"
unset root_password
sql=(mariadb --defaults-extra-file="$options" --batch --skip-column-names)
if ! "${sql[@]}" -e 'SELECT 1' >/dev/null 2>&1; then
    echo "Cannot authenticate to the isolated MariaDB administration socket; no changes made." >&2
    exit 1
fi
if [[ "$mode" == repair-existing ]]; then
    count="$("${sql[@]}" -e "SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name='boxtrack_local_auth'" 2>/dev/null)" || {
        echo "Cannot inspect authentication database; no changes made." >&2; exit 1;
    }
    if [[ "$count" != 1 ]]; then
        echo "Existing authentication database missing; refusing to create a replacement." >&2
        exit 1
    fi
fi
# The explicit loopback TCP account takes precedence over the old wildcard
# account. Do not touch the inventory user, existing owner, tables or volume.
# Normal first-start creates only missing schema/account; only explicit
# repair changes an existing loopback account's password.
if ! {
    if [[ "$mode" != repair-existing ]]; then
        printf '%s\n' 'CREATE DATABASE IF NOT EXISTS boxtrack_local_auth CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;'
    fi
    printf "CREATE USER IF NOT EXISTS 'boxtrack_local'@'127.0.0.1' IDENTIFIED BY '%s';\n" "$auth_password"
    if [[ "$mode" != prepare ]]; then
        printf "ALTER USER 'boxtrack_local'@'127.0.0.1' IDENTIFIED BY '%s';\n" "$auth_password"
    fi
    printf "%s\n" "GRANT ALL PRIVILEGES ON boxtrack_local_auth.* TO 'boxtrack_local'@'127.0.0.1';"
} | "${sql[@]}" >/dev/null 2>&1; then
    echo "Authentication database account setup failed; inspect the isolated project. No reset performed." >&2
    exit 1
fi
unset auth_password
echo "Synthetic authentication database loopback account configured."
