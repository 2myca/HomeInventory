# Sourced (not executable) by the official MariaDB entrypoint, once per
# fresh volume. docker_process_sql is its documented initialization helper.
boxtrack_create_auth_database() {
    local auth_password
    auth_password="$(cat /run/secrets/auth-password)"
    if [[ ! "$auth_password" =~ ^[a-f0-9]{64}$ ]]; then
        echo "Invalid synthetic authentication database secret" >&2
        return 1
    fi
    docker_process_sql <<SQL
CREATE DATABASE boxtrack_local_auth CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'boxtrack_local'@'%' IDENTIFIED BY '$auth_password';
GRANT ALL PRIVILEGES ON boxtrack_local_auth.* TO 'boxtrack_local'@'%';
SQL
}
boxtrack_create_auth_database
unset -f boxtrack_create_auth_database
