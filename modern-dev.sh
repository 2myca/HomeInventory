#!/usr/bin/env bash
# Modern synthetic preview only. Existing dev.sh and HA are untouched.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
state=".local/boxtrack-modern"
lock=".local/boxtrack-modern.lock"
project_prefix="boxtrack-modern"
compose_file="deploy/modern-mac/compose.yml"
preview_label="BoxTrack"
command_label="bash modern-dev.sh"
if [[ "${1:-}" == "--measured" ]]; then
  shift
  state=".local/boxtrack-measured"
  lock=".local/boxtrack-measured.lock"
  project_prefix="boxtrack-measured"
  compose_file="deploy/modern-mac/compose.measured.yml"
  preview_label="BoxTrack synthetic measured preview"
  command_label="bash modern-dev.sh --measured"
fi
origin="https://127.0.0.1:58443"
action="${1:-up}"
case "$action" in up|prepare|down|logs|status|reset-password|diagnose|repair-auth) ;; *)
  echo "Usage: bash modern-dev.sh [--measured] [up|down|logs|status|reset-password|diagnose|repair-auth]" >&2; exit 2;;
esac
command -v docker >/dev/null
docker compose version >/dev/null
# Do not send local secrets to a remote Docker daemon.
endpoint="$(docker context inspect "$(docker context show)" --format '{{.Endpoints.docker.Host}}')"
case "${DOCKER_HOST:-unix://local}" in unix://*) ;; *)
  echo "Remote DOCKER_HOST is not supported." >&2; exit 1;;
esac
case "$endpoint" in unix://*) ;; *)
  echo "Select a local Unix-socket Docker Desktop context." >&2; exit 1;;
esac
mkdir -p .local
if [[ -L .local || -L "$state" ]]; then
  echo "Refusing symlinked local state." >&2; exit 1
fi
if ! mkdir "$lock" 2>/dev/null; then
  echo "Another modern preview operation is running. Check it before removing a stale lock." >&2; exit 1
fi
tmp=""
cleanup() {
  if [[ -n "$tmp" ]]; then rm -rf "$tmp"; fi
  rmdir "$lock"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ ! -d "$state" ]]; then
  if [[ "$action" != up && "$action" != prepare ]]; then
    echo "No modern preview exists in this checkout."; exit 0
  fi
  command -v openssl >/dev/null
  tmp="$(mktemp -d ".local/$project_prefix-new.XXXXXX")"
  openssl rand -hex 8 > "$tmp/project-id"
  for name in root-password inventory-password auth-password; do
    openssl rand -hex 32 > "$tmp/$name"
  done
  # Dedicated one-time local CA; only its public certificate is retained.
  # Explicit trust installation is the operator's choice. Do not use -k.
  cat > "$tmp/ca.cnf" <<'EOF'
[req]
distinguished_name = dn
x509_extensions = ca
prompt = no
[dn]
CN = BoxTrack Mac Preview CA
[ca]
basicConstraints = critical,CA:TRUE,pathlen:0
keyUsage = critical,keyCertSign,cRLSign
subjectKeyIdentifier = hash
EOF
  cat > "$tmp/leaf.cnf" <<'EOF'
[req]
distinguished_name = dn
prompt = no
[dn]
CN = BoxTrack Mac Preview
[leaf]
basicConstraints = critical,CA:FALSE
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = IP:127.0.0.1
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid,issuer
EOF
  openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 3650 \
    -config "$tmp/ca.cnf" -keyout "$tmp/ca.key" -out "$tmp/ca.crt"
  openssl req -new -newkey rsa:2048 -nodes -sha256 -config "$tmp/leaf.cnf" \
    -keyout "$tmp/tls.key" -out "$tmp/tls.csr"
  openssl x509 -req -in "$tmp/tls.csr" -CA "$tmp/ca.crt" -CAkey "$tmp/ca.key" \
    -CAcreateserial -days 365 -sha256 -extfile "$tmp/leaf.cnf" -extensions leaf -out "$tmp/tls.crt"
  rm "$tmp/ca.key" "$tmp/tls.csr" "$tmp/ca.srl" "$tmp/ca.cnf" "$tmp/leaf.cnf"
  # Individual files must be readable by unprivileged container UIDs.
  # Host directory remains 0700; only selected files are mounted read-only.
  chmod 644 "$tmp/"*-password "$tmp/tls.key" "$tmp/tls.crt" "$tmp/ca.crt"
  mv "$tmp" "$state"
  tmp=""
fi
chmod 700 "$state"
for file in project-id root-password inventory-password auth-password tls.key tls.crt ca.crt; do
  if [[ ! -f "$state/$file" || -L "$state/$file" ]]; then
    echo "Preview state incomplete; refusing to regenerate credentials: $file" >&2; exit 1
  fi
done
id="$(cat "$state/project-id")"
if [[ ! "$id" =~ ^[a-f0-9]{16}$ ]]; then
  echo "Invalid isolated project identity." >&2; exit 1
fi
compose=(docker compose --env-file /dev/null --project-name "$project_prefix-$id" -f "$compose_file")
operator=(python -m tools.modern_mac.provision)
case "$action" in
  down) "${compose[@]}" down; echo "Stopped; test inventory, owner and TLS state retained."; exit 0;;
  logs) rmdir "$lock"; trap - EXIT; "${compose[@]}" logs -f; exit 0;;
  repair-auth)
    # Explicit operator recovery for the isolated project's database user.
    # Never recreate/start a missing database here.
    "${compose[@]}" stop app
    repair_mode=repair
    if [[ -f "$state/initialized" ]]; then repair_mode=repair-existing; fi
    "${compose[@]}" exec -T db bash -s -- "$repair_mode" < deploy/modern-mac/init-auth.sh
    echo "Authentication database account repaired using the saved preview credential."
    echo "Resume with: $command_label"
    exit 0;;
  diagnose)
    # Read-only probes against the existing running project. No build, start or migrate.
    "${compose[@]}" run --rm --no-deps -T app "${operator[@]}" diagnose; exit $?;;
  status|reset-password)
    "${compose[@]}" run --rm --no-deps app "${operator[@]}" "$action"; exit 0;;
esac
openssl verify -CAfile "$state/ca.crt" "$state/tls.crt" >/dev/null
openssl x509 -in "$state/tls.crt" -checkend 0 -noout >/dev/null
# No migrations while the app is serving.
"${compose[@]}" stop app
# Fail before starting a newly-created volume if a previously initialized
# installation has lost its database volume.
if [[ -f "$state/initialized" ]]; then
  docker volume inspect "$project_prefix-${id}_modern-db" >/dev/null || {
    echo "Existing test database volume is missing; refusing to recreate it." >&2; exit 1;
  }
fi
"${compose[@]}" build app
"${compose[@]}" up -d --wait --wait-timeout 180 db
# Explicit first-start schema/account setup, independent of host-mounted
# script execute bits. Established installations are not changed here.
if [[ ! -f "$state/initialized" ]]; then
  "${compose[@]}" exec -T db bash -s -- prepare < deploy/modern-mac/init-auth.sh
fi
prepare_args=(prepare)
if [[ -f "$state/initialized" ]]; then prepare_args+=(--existing); fi
rc=0
"${compose[@]}" run --rm --no-deps -T app "${operator[@]}" "${prepare_args[@]}" || rc=$?
if [[ "$rc" != 0 && "$rc" != 3 ]]; then
  echo "Read-only database checks: ${command_label} diagnose" >&2
  echo "If MariaDB rejects boxtrack_local (1045), see docs/MODERN-MAC.md for explicit repair-auth." >&2
  exit "$rc"
fi
if [[ "$action" == prepare ]]; then
  # CI/diagnostic preparation only: never publish a running web app.
  exit 0
fi
if [[ "$rc" == 3 ]]; then
  if [[ ! -t 0 ]]; then
    echo "First start needs an interactive terminal to choose a password." >&2; exit 1
  fi
  echo "Create the synthetic preview login: owner (choose a 15–128 character password)."
  "${compose[@]}" run --rm --no-deps app "${operator[@]}" bootstrap
fi
"${compose[@]}" run --rm --no-deps -T app "${operator[@]}" status
touch "$state/initialized"
"${compose[@]}" up -d app
ready=0
for attempt in {1..60}; do
  if curl --silent --fail --max-time 3 --noproxy '*' --cacert "$state/ca.crt" "$origin/healthz" | grep -q '"status":"ready"'; then
    ready=1; break
  fi
  sleep 2
done
if [[ "$ready" != 1 ]]; then
  echo "Modern preview did not become ready. Inspect: $command_label logs" >&2
  "${compose[@]}" logs --tail=40 app >&2
  exit 1
fi
printf '\n==============================================\n'
echo "$preview_label is ready — open this exact URL:"
printf '\n  %s/\n\n' "$origin"
echo "Use 127.0.0.1, not localhost (HTTPS certificate and origin are exact)."
echo "Login: owner (your chosen password)."
echo "=============================================="
echo "First use: trust ONLY the dedicated CA at $PWD/$state/ca.crt in your Mac/browser keychain (see docs/MODERN-MAC.md)."
if [[ "$project_prefix" == boxtrack-measured ]]; then
  echo "Synthetic data only. Stop: bash modern-dev.sh --measured down | Logs: bash modern-dev.sh --measured logs"
else
  echo "Stop: bash modern-dev.sh down | Logs: bash modern-dev.sh logs"
fi
