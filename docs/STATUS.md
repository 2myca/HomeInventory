# BoxTrack — Status

Updated 2026-12-02. **Step 4: first responsive Vue Find → Box Details slice** on branch `step-4-vue-find-box-details`.

## Implemented in this branch

- New standalone `apps/web/` Vue 3 + Vite + TypeScript web app. It does **not** replace the Home Assistant add-on or legacy HTML/JavaScript.
- Task-first Find and Boxes navigation, responsive from Mac to phone, with actual item/UPC/box search, visible location, box details and item quantities/notes.
- All API types generated automatically from the versioned `spec/boxtrack-openapi.yaml`. Calls use typed `openapi-fetch`; no handwritten DTO definitions or direct legacy endpoint references.
- Loopback-only Vite server proxies `/api/v1` to the Step-3 Flask dev API on `127.0.0.1:5051`; browser uses the same origin. Auth remains **test/local only** and is not production-safe.
- Vue component tests for box list, search, detail, navigation and errors; TypeScript typecheck, tests and production bundle build in dedicated CI.
- [VUE-DEV.md](VUE-DEV.md) provides Mac instructions to use the existing synthetic migration test database and run the first UI locally.

## Not implemented (intentional)

- Quick Pack, quantity/item changes, QR scanning, Niimbot printing, photo streaming, household login, private Presents, native apps and offline sync.
- A production backend/database, finished write API contract, GroundCore authentication or a deployed Home Assistant preview route.
- **No real household data was accessed, migrated or modified.** The existing Home Assistant UI remains default and fully independent.

## Verification

[BoxTrack Vue frontend run 46934508193](https://github.com/Sna-ke/HomeInventory/actions/runs/46934508193) **passed**: OpenAPI code generation, TypeScript/Vue typecheck, **6 component tests**, and Vite production build. A later code change also added stale search-response suppression; the subsequent validation job should be checked before merging.

## Next steps

1. Review and merge the first read-only Vue slice.
2. Design versioned idempotent write contracts for packing and moving items, server-side household permissions and concurrency control.
3. Extend Vue to Quick Pack → QR/Label flows, then build a Home Assistant preview entry without changing default UI.
4. Replace development auth with GroundCore when its integration contracts are finalized.
