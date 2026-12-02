#!/usr/bin/env bash
# Start the entire BoxTrack local preview, including safe synthetic fixture setup.
# No real Home Assistant connections or production inventory are used.
set -euo pipefail
cd "$(dirname "$0")"

compose=(docker compose -f deploy/local/compose.yml)
fixture=".local/boxtrack-dev/domain.sqlite"

case "${1:-up}" in
  down)
    "${compose[@]}" down
    echo "Stopped the BoxTrack preview. Synthetic database and reports are preserved."
    exit 0
    ;;
  up|"")
    ;;
  *)
    echo "Usage: bash dev.sh [up|down]" >&2
    exit 2
    ;;
esac

mkdir -p .local/boxtrack-dev
if [[ ! -f "$fixture" ]]; then
  echo "Creating a verified synthetic inventory fixture (first run only)..."
  # The rehearsal uses a new isolated MariaDB test project and cleans up only
  # its own containers. Never connects to Home Assistant.
  bash deploy/dev/rehearse.sh
  shopt -s nullglob
  archives=(.local/boxtrack-rehearsal/domain-*.sqlite)
  if (( ${#archives[@]} == 0 )); then
    echo "No verified synthetic domain database was produced." >&2
    exit 1
  fi
  # Pick the newest verified local fixture, never the user's HA database.
  latest="$(ls -t "${archives[@]}" | head -n 1)"
  cp "$latest" "$fixture"
  chmod 600 "$fixture"
fi

echo "Starting BoxTrack API and Vue in Docker (no host npm/Python setup)..."
"${compose[@]}" up -d --build
port="${BOXTRACK_DEV_WEB_PORT:-5173}"
echo "Checking the Vue-to-API connection..."
ready=0
for attempt in {1..90}; do
  if curl --silent --fail --max-time 2 "http://127.0.0.1:$port/api/v1/containers" | grep -q '"number":42'; then
    ready=1
    break
  fi
  sleep 2
done
if [[ "$ready" != "1" ]]; then
  echo "BoxTrack did not become ready. Container logs:" >&2
  "${compose[@]}" logs --tail=80 >&2
  exit 1
fi
echo "PASS: Vue server and versioned BoxTrack API are reachable."
echo "Open: http://127.0.0.1:$port"
echo "Logs: docker compose -f deploy/local/compose.yml logs -f"
echo "Stop: bash dev.sh down"
