# Costing candidate compatibility and release matrix

2026-12-11. Internal candidate only. Current v1 and candidate v2 still
reject cost-marked households at the persistent admission gate before
receipt lookup. Do not replace their transaction boundary wholesale.
Review each operation against quantity, remaining monetary value,
provenance, versions, permissions, history, receipt and recovery.
The statuses below describe implementation at this checkpoint, not
deployment approval.

| Existing surface / source | Cost candidate status | Required compatibility action |
| --- | --- | --- |
| Explicit acquisition / stock_acquisition.py | Internal implemented #167 | New lot and acquisition, explicit initial cost; no implicit merge or existing-value backfill |
| Consume / stock_transfers.py | Internal replacement #168 | Exact quantity and value debit, immutable history; never use old consume |
| Transfer / stock_transfers.py | Internal replacement #169 | Preserve full identity, partial cost split, destination evidence |
| Allocate / inventory_updates.py | Internal replacement #169 | Preserve physical position, move value; no sale accounting |
| Packed acquisition, transfer, undo / stock_transfers.py | Internal replacement #170 | Personal active target; exact snapshots and linked compensation; old undo deletes placements and is prohibited |
| Production completion / production_events.py | Internal replacement #171 | Same lineage transaction, reviewed output weights, durable input/output evidence, explicit cost on producer lots |
| Recipe create/revise/get/list/revisions / production_recipes.py | Internal verified #172 | Reuse immutable revisions, canonical quantities, current permissions and existing receipt fingerprints; no stock mutation |
| Personal packing continuation / packing_continuation.py | Internal HA-local verified #172 | Preserve enabled owner lock, session token and minimized history; no monetary evidence in generic history |
| Catalogue/location/container creation / inventory_creates.py, cost_metadata.py | Internal verified #173 | Preserve basis admission, historical numbering and receipt replay; require receipt for new candidate operations |
| Warranty policy creation/edit | Internal candidate, CI pending | Existing policy definitions and explicit frozen terms; separate purchase access for monetary responses |
| Catalogue edit and text / inventory_updates.py, cost_metadata.py | Internal verified #173 | Preserve item ID/basis, version guards, no quantity reinterpretation |
| Location/container edit, relocate, confirm / inventory_updates.py, cost_metadata.py | Internal verified #173 | Preserve placement/lot/value; box relocation updates box location only; historical packing position refers to box identity, not a copied room name; confirmation is not contents verification |
| Stock lot create/edit / cost_asset_metadata.py | Internal candidate, CI pending | Only implicit unknown non-lot stock can establish batch identity; versioned metadata edits preserve cost origin and historical facts; no relink or price edit |
| Asset identification, purchase, warranty / cost_asset_metadata.py | Internal candidate, CI pending | Existing uncosted non-lot or individual asset only; deny any recorded material state or lot including unknown/free. Require explicit trusted purchase access for purchase/warranty monetary responses. Asset-specific movement, new asset acquisition and packing remain blocked. |
| Legacy image and shared media / inventory_updates.py, shared_media.py, cost_media.py | Internal candidate, CI pending | Fixed boundary; existing household/private/system visibility, RLS, version guards and bounded artwork; legacy image projections household-only |
| Search, barcode, ordinary inventory, stock details, item/box activity summaries, labels / cost_reads.py | Internal verified #174 | Explicit canonical nonmonetary projection; available stock excludes zero, recorded placements retain zero for lineage |
| Asset details, warranty definitions, purchase/warranty reads / cost_asset_metadata.py | Internal candidate, CI pending | Separate explicit asset reader; purchase-bearing responses require live trusted purchase-access callback |
| Unrestricted activity | Blocked | Review minimized projections and privacy before admitting; media uses only existing scoped methods |
| Production event list/get/producer / cost_reads.py | Internal verified #174 | Existing immutable quantity lineage only; no monetary joins or completion method |
| Recent views, workspace preferences / recent_views.py, workspace_preferences.py | Internal HA-local candidate, CI pending | Local enabled owner lock and canonical nonmonetary projections; no permission change |
| Cost history and acquisition read | Not implemented | Separate explicit cost-read authorization proposal before public mount; account scope on personal packing cost evidence |
| Generic count bridge / stock_v2.py | Prohibited for marked households | Existing v1/v2 admission unchanged; never bypass via fallback |
| Import/export, legacy HA, migrations, jobs, raw SQL, old binaries | Deployment gate | Inventory of all writers, offline credential fencing, consistent backup/restore, explicit operator approval; no automatic marker |

## Boundary and next implementation order

All current mounted routes in services/boxtrack_http/local_creates.py,
read_routes.py, and local/hosted composition remain unchanged. Candidate
methods are internal only. No generic session injection parameter or
caller-provided admission switch. Recipe and packing continuation are
narrow subclasses with fixed canonical candidate boundaries; they
reuse existing validation, authorization, locking and projections.
Existing recipe receipts can replay without changing historical shape
because recipe revisions are non-value-mutating and the canonical
fingerprint is unchanged. Local packing continuation keeps the
separate auth-owner transaction and personal history; no generic
packing receipt read may expose cost fields.

Next: asset-specific movement/acquisition and packing parity or reviewed deferral, followed by monetary authorization. The read
candidate reuses only explicitly reviewed nonmonetary methods.
Available-stock lists exclude depleted placements; historical and
recorded-placement queries retain their exact zero balance. Never infer
contents verification from stock absence. Full raw activity is withheld;
item/box summaries retain existing minimized projections. Metadata candidate uses
an explicit method surface with no inherited stock/asset/media/warranty
writers; no generic session opt-in. Whole-box relocation leaves stock
attached to the same box and does not create a material cost event. For each explicitly decide supported or
blocked; a blocked operation must not be mounted, must not fall back
to an old service, and needs a clear user-facing explanation in the
future contract. Do not silently broaden the candidate scope.

Before public rollout: independently audit every inventory transaction
caller including local/hosted composition, import/migration utilities
and deployment jobs; confirm all required user workflows supported or
explicitly deferred, separate authorization for cost amounts and
history, versioned spec/generated client/UI, synthetic integrated
runtime, exact restore and obsolete writer exclusion. No cost marker
writer, real activation, legacy migration or GroundCore changes.
