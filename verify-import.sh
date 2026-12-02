#!/usr/bin/env bash
# Offline acceptance check for a verified migration ZIP, not a production cutover.
# Real records must never be automatically loaded into the dev web UI.
set -euo pipefail
cd "$(dirname "$0")"

if [[ "$#" != 1 || ! -f "$1" ]]; then
  echo "Usage: bash verify-import.sh /absolute/path/to/boxtrack-migration.zip" >&2
  exit 2
fi

case "$1" in
  *.json|*.JSON)
    echo "This is the old Home Assistant JSON export, which is NOT a complete backup." >&2
    echo "It omits photographs, loose room placements, warranty/locker metadata and allocator state." >&2
    echo "Use the operator-only Complete Migration Export ZIP instead; see docs/HA-COMPLETE-EXPORT.md." >&2
    exit 2
    ;;
esac
archive="$(cd "$(dirname "$1")" && pwd -P)/$(basename "$1")"
output="$PWD/.local/migration-acceptance"
mkdir -p "$output"
chmod 700 "$output"
name="acceptance-$(date -u +%Y%m%dT%H%M%S)-$RANDOM"
target="$name.sqlite"

echo "Verifying a migration archive and importing to a new, isolated acceptance store..."
echo "This does not contact Home Assistant, GroundCore, or a hosted server."
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$PWD:/workspace:ro" \
  -v "$(dirname "$archive"):/input:ro" \
  -v "$output:/output" \
  -w /workspace python:3.12-slim \
  python tools/domain/import_target.py "/input/$(basename "$archive")" \
    --source "legacy-ha-import-review" \
    --household "offline-review-only" \
    --out "/output/$target"

echo "Generating independent, aggregate-only migration acceptance reports..."
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -v "$PWD:/workspace:ro" \
  -v "$(dirname "$archive"):/input:ro" \
  -v "$output:/output" \
  -w /workspace python:3.12-slim \
  python tools/domain/acceptance_report.py "/input/$(basename "$archive")" \
    --target "/output/$target" \
    --json "/output/$name.report.json" \
    --markdown "/output/$name.report.md"

echo "PASS: verified archive imported to an isolated store and read back."
echo "Private acceptance report: $output/$name.report.md"
echo "Machine-readable report: $output/$name.report.json"
echo "Review unplaced catalogue items and legacy-only models before approving any hosted import."
echo "Private acceptance database: $output/$target"
echo "Keep this database and the source archive secure; both may contain sensitive household data."
echo "This does NOT authorize migration to a hosted service or make the new database production-ready."
