# BoxTrack — First Vue UI slice

> **Preferred setup:** from the repository root run `bash dev.sh`. It runs the entire Vue + API development environment in Docker. See [LOCAL-START.md](LOCAL-START.md). The manual steps below are retained only for debugging or contributors.

Updated 2026-12-02. This is a **local-only, read-only** Vue web app for Find and Box Details. It does not replace the existing Home Assistant interface and does not access real inventory unless an operator later explicitly imports it into the isolated development datastore.

## What works

- Responsive desktop, tablet and mobile task-first interface—not a dashboard
- Universal item / UPC / box search via the versioned API
- Box list, box number, physical room, status and description
- Box detail with item names, quantities and notes
- Explicit empty/error/loading states
- Development-only API proxy; no direct cross-origin access
- Typed API client generated from `spec/boxtrack-openapi.yaml` using `openapi-typescript` and `openapi-fetch`
- Vue component tests and CI typecheck/build

**Not yet available:** Create/update inventory, Quick Pack, scanning, labels, real images, user sessions, offline-first, native integrations, presents permissions. The UI indicates that pack/label actions are future work and deliberately has no fake buttons.

## Prerequisites

1. Run the Mac synthetic migration: `bash deploy/dev/rehearse.sh` (it now uses a fresh Docker project for every run after PR #7).
2. Start the local read API per [V1-API-DEV.md](V1-API-DEV.md), with the newest `domain-*.sqlite` file and the **test household** set to `sample-household`.
3. Install Node 22+, and use the commands below from the repository root.

## Run Vue

```sh
cd apps/web
npm install
npm run api:generate
npm run dev
```

Open `http://127.0.0.1:5173`. The Vite proxy forwards only `/api/v1` traffic to the local Flask development service at `127.0.0.1:5051`. Both servers are intentionally loopback-only; **do not expose them on the LAN or internet** while GroundCore is stubbed.

The UI and service are separate from Home Assistant. Old `/api` clients and physical box labels remain unchanged.

## Test

```sh
cd apps/web
npm run api:generate
npm run typecheck
npm run test
npm run build
```

Generated API definitions live under `apps/web/src/generated/` and are ignored by Git. They must **never** be handwritten or silently edited. Regenerate after every change to `spec/boxtrack-openapi.yaml`, and fix schema/client mismatches by updating the source specification and implementation.

## Next slice

- Finalize versioned write contracts for Quick Pack and item movement with idempotency and authorization.
- Add stable QR resolution and Niimbot label workflows.
- Gradually host the new Vue interface from the Home Assistant app behind a preview route; do not switch the HA default page before parity and rollback tests.
- Replace dev-only auth with production GroundCore integration when its contracts are ready.
