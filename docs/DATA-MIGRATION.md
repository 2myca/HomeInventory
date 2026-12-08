# BoxTrack — Data migration contract (Phase 0)

Updated 2026-12-01. **The source schema is not the target schema.** This document describes how we will preserve real inventory through a clean redesign.

## Invariants

1. Every existing box, printed box number, item, room placement, quantity, category, UPC, image, warranty/purchase record, locker and relevant metadata must either migrate or appear in an explicit, reviewed exception report.
2. An import cannot be declared successful if counts or relationships differ without a documented, approved reason. In particular, "boxes exist" alone is not sufficient.
3. Migration is repeatable and idempotent: the same source record maps to the same target identity for a given source installation. Never use a display name as a durable key.
4. Historical records and photos remain available until verified; a backup is a rollback safeguard, **not** a mandate to preserve MariaDB's old table layout.
5. Old QR labels (`?box=<number>`) must continue resolving through a stable compatibility map after cutover.
6. New household ownership is assigned explicitly at migration time; source data must not silently default to another tenant.
7. Source never changes during dry run; any cutover requires a verified source snapshot, image archive, counts/reconciliation and a rollback procedure.

## First mapping (proposed, reviewed against `db.py`)

| Legacy source | New domain | Important fields/relationships |
| --- | --- | --- |
| `rooms` | `locations` | Preserve room ID/name, HA reference as optional legacy metadata; make locations nested later |
| `boxes` | `containers` | Preserve immutable ID mapping, `box_number`, room mapping, descriptions, move status; never renumber |
| `items` | `catalogue` | Names, UPC, categories; distinguish product definition from stock instance |
| `box_items` | `placements` | Quantity, notes, flagged, item-to-box relation |
| `room_items` | `placements` | Quantity, notes, **free-text shelf location**, item-to-room relation |
| `categories` | `taxonomies` | Preserve original category names/case until deliberate normalization |
| `images` + files | `media` | Verify bytes, checksum, ownership and legacy attachment mapping |
| `item_metadata` | `asset_attributes` | Preserve placement-level warranty, serial, purchase cost/date/card reference |
| `credit_cards` | `warranty_extensions` | Preserve warranty duration/cap relationships; separate sensitive payment information |
| `storage_lockers` | `properties/locations + metadata` | Preserve room association, contract fields, cost, access/security details |
| `wizard_sessions` | `legacy_workflow_state` | Migrate as archive or consciously retire only after review |
| `box_number_seq` | `legacy_number_allocator` | Preserve next-number guarantee and existing label identities |

The mapping is intentionally **not** a one-to-one SQL migration. New entities can be split or combined; identities/links must survive. Exact target fields require a versioned OpenAPI and persistence design.

## Staged conversion workflow

```mermaid
flowchart LR
  A[Legacy HA MariaDB + images] --> B[Consistent read-only snapshot]
  B --> C[Versioned mapping + stable IDs]
  C --> D[Validate links, quantities and media]
  D --> E[New-domain staging entities]
  E --> F[Dry-run reconciliation report]
  F --> G{Reviewed and approved?}
  G -->|No| C
  G -->|Yes| H[Target service import]
  H --> I[Read-back comparison + QR redirects]
  I --> J[Controlled cutover with rollback]
```

### Safety gates

- **Before export:** full SQL backup, independent image backup, checksums and a verified restore into a disposable DB; never rely on `POST /api/export` as the sole backup.
- **During export:** use a consistent DB snapshot; capture all active tables and image binaries, and note source version/migration level.
- **During transform:** reject orphaned foreign keys, duplicate source IDs, invalid quantities, contradictory mappings and missing media; no silent data drops.
- **After transform:** count by source table and target entity type, verify key lookups and every box's item+quantity total, verify room placements and photo checksums, enumerate any exceptions.
- **Before cutover:** target import into a new household with an explicit mapping; run search, box scanning, label compatibility and warranty lookup tests on migrated fixture data.
- **Cutover:** pause writes or capture/replay changes after a snapshot, perform final delta reconciliation, keep the source unchanged until accepted, document rollback.

## Non-equivalence of old export

The existing `POST /api/export` JSON format currently includes rooms/categories/items/boxes/box contents, but does not include room item placements, image bytes, item metadata, lockers, credit-card warranty rules, wizard state and the box-number sequence. It remains a convenience export for the existing UI. For migration use the new **full source snapshot** in `tools/migration/snapshot.py`; it captures every recognized table and image file, retains non-integer values without precision loss, rejects unknown tables or missing images, and verifies checksums. `tools/migration/reconcile.py` verifies source-to-staged coverage and legacy box/quantity invariants. See [MIGRATION-RUNBOOK.md](MIGRATION-RUNBOOK.md).

## Initial tooling boundary

`tools/migration/transform.py` is a **pure, deterministic staging transform** for a separately captured table snapshot. It does not connect to a live DB, modify HA, populate GroundCore or silently discard unsupported fields. Each staged record carries the original row as `legacy` data for mapping review; this is a transitional safety feature, not an instruction to retain legacy storage indefinitely. A later importer will use the agreed target API contract to write to the new inventory service.

## GroundCore stub

The target service should depend on a small identity/household context interface that can be supplied from a **development-only configured test household** until GroundCore is ready. It must never be mistaken for production authentication or deployed publicly. The migration itself accepts an explicitly supplied household identifier; no household is inferred from current request identity. See `docs/DESIGN.md`.

## Open decisions

- Exact target OpenAPI models; migration of credit card warranty metadata vs keeping only warranty facts.
- Where and how to store migrated photos, with protected content for private Presents.
- MariaDB export implementation and validated restore plan in HA.
- Policy for unfinished wizard sessions and storage-locker gate codes.
- Dual-write vs short maintenance window at final cutover.

**Box numbering:** The full source snapshot also captures each table's `AUTO_INCREMENT` state. In particular, `box_number_seq` can have gaps after deletions; the future allocator must never reuse an existing or previously assigned printed box number. Stage/reconciliation records the next sequence value independently from the current `boxes` rows.

Legacy box_type (inventory/quick) is a workflow classification, not
physical type. Preserve it as source evidence; mapping to new descriptive
metadata and cataloguing assessment needs explicit review. Do not assume
QR presence, known contents or material. See DESCRIPTIVE-CONTAINERS.md.

## Catalogue text mapping checkpoint — 2026-12-08

Modern 0018 adds nullable description and notes; no corresponding direct
legacy items columns exist in db.py. Preserve box_items/room_items.notes
on their placement mapping, and item_metadata.notes with its original
attachment and other attributes in the lossless archive/staging records.
Do not infer that item-attached metadata applies to every asset, copy
notes to multiple rows, or truncate legacy text to the new editor's
500-character limit. Catalogue description/notes remain null on import
unless separately reviewed mapping establishes genuinely shared text.
Existing importer remains unchanged; production cutover still prohibited.

## 2026-12-08 — Asset/lot metadata design review

See [ASSET-STOCK-METADATA.md](ASSET-STOCK-METADATA.md) for the proposed
asset/lot/acquisition/warranty model and movement/undo invariants. Not a
locked live contract. Current implementation only strengthens offline
migration reference verification and adds aggregate attachment/field
presence counts to the private acceptance report. Legacy item metadata
is retained with exact original attachment and warranty policy; no
serial duplication, inferred price basis/currency, or production import.
Owner review gates the first individual-asset association slice. Tests
use synthetic archives; CI pending. No runtime/API/schema change.

## Individual asset tracking — 2026-12-08

See [ASSET-STOCK-METADATA.md](ASSET-STOCK-METADATA.md) for the owner
clarification, draft.22 and 0019 scope. Explicit quantity-one association
with optional serial/model; stable identity through full movement,
no new stock count and no destructive undo of associated stock. No
legacy backfill, unlink, purchase/warranty, lot or purpose allocation
implemented. Category, type, state and workspace do not create copies.
Ten jars for sale -> nine for sale + one for pantry -> ten total, with
shared batch provenance, is a future allocation acceptance test.

## Individual asset purchase facts — 2026-12-08

See [ASSET-STOCK-METADATA.md](ASSET-STOCK-METADATA.md) for draft.23,
0020, explicit exact amount/currency, calendar date and manufacturer
warranty duration/unit, no coverage calculation. Stable asset purchase
identity survives movement and stock remains unchanged. Legacy raw
purchase and warranty policy mappings remain unpromoted. Shared receipts,
default currency and policy/expiry calculation require owner review.
