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

## Modern authenticated client checkpoint

`npm run api:generate` now generates both existing preview types and
local inventory draft.4/auth draft.1 types using the pinned existing tool.
`src/localApi.ts` is a separate typed transport for modern local UI:
same-origin browser cookies, explicit CSRF, one data/meta envelope,
version and stable caller-owned replay keys. No automatic retry or
session persistence. UI still uses the disposable preview adapter; the
next slice connects modern sign-in and find/list/detail. See HA-PREVIEW.md
for the proposed early HA feedback milestone. Existing preview remains
loopback-only and must not be exposed on HA.

## Authenticated Vue read shell

`npm run build:local` generates types, type-checks and builds a separate
`dist-local/modern.html` entry. Existing `npm run build` / `bash dev.sh`
retain the disposable preview. Serve the modern output only on an
explicitly provisioned same-origin HTTPS local API (root API paths);
this PR does not provide a deployed server or HA ingress path adapter.
The shell checks session before inventory, signs in/out, clears sensitive
view state on 401 and hides inventory after uncertain sign-out. Item
and descriptive box results are paginated separately; locations and
catalogue display names are fetched in pages of 200, capped at 100 pages
per lookup with an explicit warning on truncation. No fake empty-box
inference, no credential persistence, no write forms yet. Component tests
use the generated client against mocked HTTP responses. Real browser,
responsive device and HA ingress verification remain outstanding.

## Modern container creation/edit forms

Quick add supports optional title/summary/location with expandable physical
and custody details, QR status and contents knowledge. Metadata edits send
changed fields only and original If-Match; relocation remains separate.
Unconfirmed creates keep a frozen request/key in memory, retry explicitly
within a conservative 23h client window, and require review after conflict
or expiry. Unconfirmed/stale metadata edit requires review, not replay.
Leaving/signing out/reloading loses the draft; reconcile existing boxes
before repeating an uncertain action. No persistent offline queue yet.
Tests use mocked HTTP via the generated client. No deployed HA preview.

## Modern location and catalogue management

Separate paginated management screens support location creation with an
optional parent and versioned renaming, plus catalogue item creation and
versioned metadata edits. UPC stays text, category/UPC can be cleared,
and item definition creation does not create stock. Hierarchical location
labels show missing parents and guard cycles. After save/review, refresh
reference lookups and authoritative lists. Same in-memory 23h keyed create
retry and conditional edit review policy as boxes; no deletion, reparenting,
stock movement or offline queue. No HA deployment yet.

## Movement forms

The modern interface separates recording new counted stock from transfer
of existing placements and moving whole containers. Select a catalogue
item, positive whole quantity, or exactly one destination; box choices
are paginated and searchable by description. Original source version and
stable action key retained on uncertain retry; stale/conflicting actions
require review. After success/review re-read authoritative data, not the
historical receipt response. No offline queue. Next: real modern Mac
Docker test runtime before HA preview.

## Modern synthetic Mac runtime

Candidate `modern-dev.sh` builds `dist-local` and serves it with the
actual local API over verified loopback HTTPS. See [MODERN-MAC.md](MODERN-MAC.md)
for prerequisites, smoke gate and operator acceptance. No change to the
older disposable Vite/API workflow. No actual Mac or HA verification yet.

## First Mac interface feedback

See [UI-DESIGN.md](UI-DESIGN.md) for the owner's concept-board target.
The modern UI omits QR status from general create/edit, keeps navigation
visible and marks active destination, clarifies add/move/edit, and opens
versioned catalogue edit directly from box contents/search results. First
visual pass uses warm ivory, forest green and lime, original cube/line
icons and a compact search banner; no fake photos, activity or workspace
claims. Actual visual feedback pending revised build.

## Physical location confirmation

Local draft.5 generates confirmation read/write types. Box detail reads
last current sighting separately and shows null vs unavailable. An
explicit manual form requires a known expected location; uses original
version and stable replay key, no quantity change. Displays recordedAt
in browser-local time and reads back authoritative state after save.
No actor feed, scan telemetry, camera/print support or new schema.

## QR preview and manual lookup

Modern UI renders actual QR modules using qrcode 1.5.4 and @types/qrcode
1.5.5, no remote encoder or canvas dependency. Box detail and storage
location list expose preview; separate manual/keyboard input uses the
local generated resolver. No physical print size, camera, attachment
status or automatic movement. See SCANNING-LABELS.md. Item information
page reference is recorded separately in UI-DESIGN.md.

## 2026-12-10 — Candidate generated client and exact quantity controls

#150 owner squash-merged at 7dc9bf2; nine final PR workflows passed.
Generate candidate draft.2 OpenAPI types alongside existing v1/auth types
and a candidate-only typed wrapper from the maintained local transport.
Generation asserts exact operation and method/path parity, and shares
error, version and receipt header handling. Candidate wrapper binds to
v2 only; auth unchanged; no auto-fallback, no active UI/runtime switch.
Exact BigInt helpers validate bounded canonical per-row amounts and wider
totals, normalize approved metric entry units without rounding, reject
incompatible basis/overprecision, compare same-basis rows and support
lossless display unit conversion. Shared compact quantity stepper keeps
raw text drafts and explicit errors; plus/minus changes one display unit
only within bounds. No new dependency, schema change or activation.
Next: integrate candidate typed transport and quantity controls into
isolated catalogue/packing/search/stock/recipe/production screens, then
real HTTP/browser/device acceptance, old writer exclusion and separately
approved offline activation with backup/restore. CI pending; no local
runtime execution. No HA/GroundCore change.
