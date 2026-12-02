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
echo "Local BoxTrack address: http://127.0.0.1:$port"
echo "The first Docker Node dependency install may continue after startup."
echo "Check readiness: curl -fsS http://127.0.0.1:$port/api/v1/containers"
echo "View logs: docker compose -f deploy/local/compose.yml logs -f web"
echo "Stop: bash dev.sh down"
