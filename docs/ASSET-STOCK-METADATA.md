# Stock, asset and lot metadata — proposal for owner review

2026-12-08. HA-local first. This is a design proposal, not an accepted
wire contract, production schema, release or migration authorization.

## Problem and source evidence

Legacy db.py migration 10 converts item_metadata.item_id to a typed
placement_type/placement_id pair (item, box_item, room_item). Each
attachment has at most one metadata row in the intended schema. Legacy
metadata.py permits metadata on all three attachment types and calculates
manufacturer/effective warranty expiry using credit_cards extension
rules. purchase_price is DECIMAL(10,2) in MariaDB; the old API's float
conversion is not a justification to lose precision in the new model.
Legacy placement quantity may exceed one, or be zero. An item's serial
or price on a legacy attachment is not evidence about each individual
unit; the source does not declare price basis or currency.

Current catalogue definitions and integer placements are distinct.
A full transfer retains the placement ID; a partial transfer creates a
new placement and copies placement notes. Packing receipts contain exact
before/after placement snapshots; undo may remove a placement. Copying
asset attributes to a split row or cascading deletion from a placement
could duplicate a serial, invent purchase value, or lose warranty facts.

## Proposed domain boundaries

| Entity | Owns | Does not own |
| --- | --- | --- |
| Catalogue definition | Name, UPC, shared descriptive text, category; model only when established as a product property | Particular purchase, serial, expiry or warranty |
| Individual asset | Stable identity for one physical unit, optional serial/model override and instance notes; purchase/warranty reference | Location name or duplicate stock quantity |
| Lot | Stable identity of homogeneous stock with optional batch/expiry and acquisition provenance | Individual serials or independent location balance |
| Placement | Actual recorded quantity and location/container, placement notes; optional association to an asset or lot | Purchase identity or duplicate monetary totals |
| Acquisition record | Exact decimal amount, explicitly selected currency and amount basis, purchase date/store, source reference; optional warranty terms | A mutable stock balance |
| Warranty policy | Named extension rule and revision or immutable terms snapshot; no card number or payment credentials | Asset identity or proof of eligibility |

One source of truth for recorded stock: placements. No automatic double
count from asset or lot records. No requirement to create asset records
for normal counted packing. A tracked asset has at most one active
quantity-one placement; do not invent a serial uniqueness rule across
brands/households. A lot can have multiple placements, and quantity
splits retain the same lot identity. Different lots must not be silently
merged. No asset/lots created from legacy rows without reviewed mapping.
Acquisition references must preserve amount basis (total vs unit vs
unknown) and currency (unknown allowed for legacy); never divide an
ambiguous legacy total across stock or assign CAD from locale alone.
Use decimal string wire values and exact database decimal storage once
scale/range are reviewed. Purchase date and expiry are calendar dates,
not timestamps. Keep warranty terms and policy association independently
from computed expiry; legacy extension type/unit/cap and original
values preserved. Review policy revision/snapshot behavior and
calendar edge cases before implementing warranty calculations.

## Movement and undo invariants (future acceptance)

- Full transfer retains asset/lot identity and acquisition provenance.
- Partial transfer of an individual asset is invalid; homogeneous lot
  split preserves lot reference without cloning acquisition or warranty.
  Mixed/unknown provenance requires selection or explicit review.
- Existing anonymous counted stock remains supported. Adding metadata to
  an existing placement must never increment quantity or silently split
  it. An asset may be associated only with a quantity-one placement in
  the first slice, under the same transaction and expected version.
- Compensations compare relevant association/state as well as placement
  snapshot and version. Association changes advance placement version
  under the same transaction; old receipts cannot erase an associated
  asset or its metadata. A stale snapshot must reject rather than guess.
  No destructive cascade of purchase/warranty history. Version and
  receipt compatibility require both-engine and concurrency tests.
- Access always derives from live household/area authorization; references
  include household and catalogue identity. Private gift/personal records
  remain out of ordinary views. Never return metadata via activity logs,
  generic recents or unrestricted projections.

## First implementation after this proposal is reviewed

Start with an optional, explicitly assigned individual asset on an
existing quantity-one ordinary placement (stable UUIDv7, optional serial
and model; no required serial). No stock acquisition, inferred legacy
mapping, purchase/warranty arithmetic, lot, consumption or sale actions.
Design exact ownership/association constraints, local OpenAPI and
versioned write contract before coding. Use composite household/item
references, PostgreSQL forced RLS and MariaDB explicit scope. Existing
placement/receipt shapes stay compatible; keep any new association
projection local-only. Test full transfer, stale packing undo, concurrent
association, same-ID foreign household, rollback, permission and
legacy upgrade. Then expose explicit selected-asset details on the
item page using generated types; never display one asset's fields as
aggregate item facts. Next acquisition/price/warranty model, then lot
identity and date/batch controls. Review unlink/archive semantics,
retention, historical receipt compatibility and import mapping before
each contract is locked. Do not enable hosted runtime.

## Implemented in this PR: offline migration evidence

The verified SQLite rehearsal remains the offline target, not the
live shared persistence schema. The acceptance report now counts legacy
metadata attachments by catalogue, quantity-one placement, multi-unit
placement and zero-quantity placement, and counts field presence.
Every metadata row requires mapping review, even a quantity-one row.
It emits no raw identifiers, amounts, dates, serials, model names,
policy names, or notes. A tagged decimal/date remains unchanged in
the retained private payload; distinct policy reference is preserved.
Independent readback derives attachment/policy from the source rather
than trusting staging. An older catalogue item_id is a fallback
only for catalogue attachment; missing placement IDs or conflicting
catalogue references fail rather than guess. No live migration or
backfill. No source archive from the real household was accessed.
