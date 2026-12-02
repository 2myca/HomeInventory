# BoxTrack — Legacy Code & API Audit (Phase 0)

Updated 2026-12-01. This describes the code inspected on `main` before the proposed UI migration. It is an **initial static audit**, not a verified runtime/API test or migration plan approval.

## What exists

The deployed product is a Home Assistant add-on under `box-inventory-tracker/`. `app/server.py` initializes a single Flask application and registers blueprints. `app/db.py` initializes/migrates MariaDB; images are stored under `UPLOAD_DIR` (default `/data/images`). The UI is one large Jinja `app/templates/index.html` plus `static/js/*.js` and `static/css/main.css`. Navigation is hash/panel-based; there is no current Vue package.

The code already includes: rooms, item catalogue (UPC), boxes and box placements, unboxed room placements, categories, photos, vision and UPC lookup, search, box QR labels, a packing wizard, storage lockers, purchase/warranty metadata, dashboard, import/export and SSE.

### Actual API touchpoints for initial UI

| User task | Legacy route | Observed response/notes |
| --- | --- | --- |
| Search everything | `GET /api/search?q=...` | list with `result_type` (`box_item`, `room_item` etc), `priority`, `item_name`, room and box information; empty query returns `[]` |
| Browse rooms | `GET /api/rooms` | `id`, `name`, `box_count`, `room_item_count`, HA fields |
| Boxes in a room | `GET /api/rooms/{room_id}/boxes` | box number, label, description, counts, thumbnail |
| Loose items in room | `GET /api/rooms/{room_id}/items` | `room_item_id`, item, quantity, notes, **free-text location**, UPC, thumbnail |
| Browse boxes | `GET /api/boxes` | box number, label, description, room name, count, thumbnail/collage URLs |
| Open box | `GET /api/boxes/{box_id}` | box, `items[]`, `images[]`; item entries include `box_item_id`, `quantity`, `category`, `thumb_url` |
| Add item to box | `POST /api/boxes/{box_id}/items` | existing catalogue item/name semantics need runtime characterization |
| Find/create catalogue item | `GET/POST /api/items` | `id`, `name`, `upc`, `category` |
| Image upload | `POST /api/images/upload` | multipart `entity_type`, `entity_id`, `file`; image URL |
| UPC lookup | `GET /api/upc-lookup` | see `routes/vision.py`; provider behavior needs runtime characterization |
| Label | client `static/js/labels.js` | SVG QR and print CSS; points to `/?box=N` |
| Item metadata | `GET/PUT /api/items/{item_id}/metadata` | purchase/warranty/serial and placement-specific data |
| Room metadata | `GET/PUT /api/room-items/{id}/metadata` | per-placement details |

### Persistence

Current `init_db` creates `rooms`, `categories`, `boxes`, `items`, `box_items`, `box_number_seq`, `images`, `credit_cards`, `item_metadata`, `room_items`, `storage_lockers`, `wizard_sessions`. `migrate_db` applies backward-compatibility alterations, including `items.upc` and `room_items.location`.

**Important:** `room_items.location` already supports a descriptive shelf position for loose items. Boxes only point at a room; structured locations and scan events are not implemented. Do not introduce a second incompatible location field without a migration design.

### Compatibility/safety concerns to address before cutover

1. **Identity:** The current Flask entry point registers all legacy blueprints and does not implement GroundCore household scoping. The `CORS(app)` call enables broad CORS defaults. Do not expose this API publicly as a multi-household service. Authentication/authorization and verified tenant ownership must precede external exposure.
2. **Photos:** `routes/images.py` serves stored images by numeric ID with no household scope. Future gift photos and private belongings require server-side per-record authorization, not UI hiding.
3. **Printing:** QR bases derive from direct host URL or Home Assistant ingress assumptions. Printed labels must survive rehosting via stable opaque IDs and authenticated HTTPS deep links. Preserve old `?box=N` links through compatibility routing or lookup mapping.
4. **Operations:** `POST` item placement may increment existing quantity; idempotency behavior must be verified before offline replay.
5. **Location history:** Last digital view, QR scanned, physical confirm and move events are not separate persistent concepts. They need a new event contract and tests.
6. **Data migration:** All records currently belong to a single HA installation; introduce a controlled household assignment step, durable legacy-to-new IDs and backup/restore verification.
7. **Presentation:** `index.html` contains tightly coupled inline handlers, global functions and substantial markup; keep it intact while new Vue routes are mounted separately.
8. **Presents:** Do **not** store private gift data in generic legacy tables and search/image endpoints unless backend authorization and exclusion rules are implemented. An opt-in workspace toggle is not a security boundary.

## First migration slice design

- Freeze a minimal **legacy compatibility inventory** via a stdlib AST contract test (`tests/test_legacy_surface.py`). This detects disappearance/renaming of routes and key schema structures but **does not** validate the HTTP response body.
- Next: create representative, fake MariaDB fixtures and Flask client tests for the listed read/write routes. Capture generated JSON and edge cases (no data, image missing, duplicated UPC, box in unassigned room) as fixtures.
- Next: write `spec/boxtrack-openapi.yaml` from verified responses, generate Vue API types, and build the Find → Box Detail → Quick Pack → Label **read/write vertical slice** behind a separate route (existing HA UI remains default).
- Do not claim the UI is migrated before that slice runs against a live HA stack.

## Verification still outstanding

No real database was available for this audit; no Flask integration, HA installation, printer/device or full test suite was run. The repository's existing behavior is the ground truth for characterization.
