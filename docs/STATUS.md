# BoxTrack — Status

Updated 2026-12-02. **Step 8 — private structural domain projections**, branch `step-8-preserve-legacy-domain-details`.

## Basis for this milestone

The latest private real-data acceptance report verified **2,765/2,765 source records**, including 26 rooms, 17 boxes, 2,567 catalogue entries, 39 box placements, 8 loose-room placements, 2 photos, 78 categories, 6 item metadata rows, one credit-card warranty policy, one wizard session and 20 historical sequence rows. It reported **46 unique placed** and **2,521 unplaced catalogue entries**; unplaced does not necessarily mean data loss. There are no storage locker rows in this particular archive.

## What's implemented in this PR

The isolated SQLite **acceptance datastore** now contains separate, household-scoped private structural projections for every previously source-only table:

- `category` — category identity and name, independent of the flattened catalogue name
- `warranty_policy` — warranty/card rule identity, name and complete private row
- `item_attribute` — item/placement attachment, related warranty policy, serial and complete private row
- `storage_locker` — locker identity, optional room relationship and private complete row
- `workflow_state` — wizard context, phase and complete private row
- `legacy_sequence_row` — historical sequence entries, in addition to the existing next-number allocator

Each projection preserves stable source-linked IDs, explicit household assignment and the original private payload. The importer performs **independent SQL read-back of every projection field, relationship and private payload**, not merely the source audit record. It fails on mismatches or bad foreign keys.

The acceptance report now distinguishes **public-facing typed inventory**, **private structured projections with unfinished functionality**, and plain source provenance. Neither the public `/api/v1` routes nor the Vue frontend exposes any of these private records.

## Still unimplemented

These are structural migration projections, **not finished user features**: category management, warranty calculations, secure locker access policies, wizard resume behavior, production sequence allocation and sensitive metadata APIs require separate design and tests. SQLite is still test-only storage; this is not an authenticated hosted importer or production persistence design.

## Verification and next

CI tests synthetic import, cross-table references, tampering and report coverage. Run a full offline import against the private real HA ZIP only after squash-merge, and inspect the new aggregate report locally. Keep HA authoritative and preserve its recoverable backups. Next milestones are independently restorable source SQL/media backup, production datastore plus secure import, full functionality testing and legacy box/QR URL compatibility.
