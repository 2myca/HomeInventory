# Inventory database export (household)

Operator-only export of one household from the **new** inventory database
(`boxtrack_inventory`, MariaDB or PostgreSQL). Added in Phase 3b-1 (#215)
so owner decision 5 has an export to apply to.

This is separate from the [legacy HA complete export](HA-COMPLETE-EXPORT.md),
which captures the old app's 12 tables and is unchanged.

## How to run

```sh
export BOXTRACK_INVENTORY_EXPORT_DATABASE_URL='mariadb+pymysql://user:pass@db.example.com/boxtrack_inventory'
python -m services.boxtrack_persistence.inventory_export \
  --group-id 018f0000-0000-7000-8000-000000000001 --output-dir /private/exports
```

The database URL is read from the environment only, never the command line.
Not wired into the HA add-on or any HTTP route.

## Safety rules

| Rule | Behaviour |
|---|---|
| Every table classified | Any unknown or missing table stops the export. Each future migration must classify its tables in `inventory_export.py` |
| Current schema | The database must be at the migration head this code expects |
| One snapshot | Single read-only REPEATABLE READ transaction |
| Household only | Explicit `group_id` predicate on every table, plus PostgreSQL RLS |
| Private output | Directory 0700, ZIP 0600, never overwrites an existing file |
| Verified | Format, exact table set, row counts, SHA-256 per member and household of every row are checked on disk before success |

## Archive (`boxtrack-inventory-export-v1`)

| Member | Content |
|---|---|
| `manifest.json` | Format, household, schema revision, dialect, time, per-table counts, excluded tables with reasons, SHA-256 per member |
| `tables/<name>.json` | Rows ordered by primary key; UUID, decimal, bytes (base64) and dates are typed (`{"$type": …}`) so nothing is rounded |

Media bytes live in database columns, so they are included.

## Tables

| Exported (household inventory data) |
|---|
| asset_purchases, catalogue_items, container_number_sequences, **container_packing_states**, containers, cost_household_modes, individual_assets, inventory_activity, item_photos, locations, material_cost_debits, material_cost_destinations, material_cost_operations, media_assets, media_links, placement_cost_components, placement_cost_states, **placement_detail_values**, placements, production_cost_events, production_cost_outputs, production_events, production_inputs, production_outputs, production_recipes, purchase_warranty_snapshots, quantity_household_modes, recipe_components, recipe_revisions, stock_acquisitions, stock_lots, **type_barcodes**, **type_detail_definitions**, warranty_policies |

| Excluded | Reason |
|---|---|
| packing_continuations, packing_session_boxes | Packing session, transient (owner decision 5) |
| packing_additions, packing_cost_additions, packing_cost_undos | Personal per-account packing history (account-private) |
| recent_views, workspace_preferences | Personal per-account navigation and preferences |
| creation_receipts | Transient 24-hour idempotency receipts |
| quantity_contract_gate | Global schema marker, not household data |

No exported table has a foreign key into an excluded table (unit-tested).
The excluded personal and transient choices beyond decision 5 are
implementation choices for owner review.

There is no importer yet; the format is designed so one can be written
without loss.
