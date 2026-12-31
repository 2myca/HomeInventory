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
| Verified | Format, exact table set, row counts, SHA-256 per member and household of every row are checked on disk before success. The table set is that of the schema revision in the manifest |

## Archive (`boxtrack-inventory-export-v1`)

| Member | Content |
|---|---|
| `manifest.json` | Format, household, schema revision, dialect, time, per-table counts, excluded tables with reasons, SHA-256 per member |
| `tables/<name>.json` | Rows ordered by primary key; UUID, decimal, bytes (base64) and dates are typed (`{"$type": …}`) so nothing is rounded |

Media bytes live in database columns, so they are included.

## Tables

| Exported (household inventory data) |
|---|
| asset_purchases, catalogue_items, container_number_sequences, **container_packing_states**, containers, cost_household_modes, **household_settings**, individual_assets, inventory_activity, item_photos, locations, material_cost_debits, material_cost_destinations, material_cost_operations, media_assets, media_links, placement_cost_components, placement_cost_states, **placement_detail_values**, placements, production_cost_events, production_cost_outputs, production_events, production_inputs, production_outputs, production_recipes, purchase_warranty_snapshots, quantity_household_modes, recipe_components, recipe_revisions, **setting_values**, stock_acquisitions, stock_lots, **type_barcodes**, **type_detail_definitions**, warranty_policies |

| Excluded | Reason |
|---|---|
| packing_continuations, packing_session_boxes | Packing session, transient (owner decision 5) |
| packing_additions, packing_cost_additions, packing_cost_undos | Personal per-account packing history (account-private) |
| recent_views, workspace_preferences | Personal per-account navigation and preferences |
| creation_receipts | Transient 24-hour idempotency receipts |
| segment_detail_changes | Undo state of detail changes, for 24 hours. It can hold values that were replaced, which an archive should not bring back |
| quantity_contract_gate | Global schema marker, not household data |
| setting_types | Declared in the code and copied from it (#274) |
| barcode_lookup_cache | Online barcode answers of the whole instance (#237). An archive of one household must not carry what others looked up |

No exported table has a foreign key into an excluded table (unit-tested), except
`setting_values` into `setting_types`, which every instance has. `setting_values`
holds the settings of the household and of its accounts; global values belong to
the instance and are left out. A value of null in the archive is a reset. A
household with a stored JSON null, which the database refuses, is not exported.
The excluded personal and transient choices beyond decision 5 are
implementation choices for owner review.

## Verifying an older archive

`verify_archive` reads `schemaRevision` from the manifest and expects the
tables of that revision, so an archive stays verifiable after later migrations.

| Archive | Result |
|---|---|
| Made at 0037 (31 tables), at 0038 or 0039 (34), at 0040 or 0041 (35), or at 0042 or later (36) | Verified with this version |
| Made at a revision this version does not know, or without one | Refused. Use the BoxTrack version that made it, or a later one |

A migration that creates an exported table adds it to `TABLES_ADDED_AT`; a unit
test fails otherwise.

## Import

There is no importer for a whole household yet (#261); the format is designed so one
can be written without loss. One part exists, for it to call:

| Function | Restores | Rules |
|---|---|---|
| `household_settings.restore_household_settings(session, archive)` | The settings of the household and of its accounts (#251, #237, #274), with their locks and versions | Verifies the archive first. Only into the household of the archive. Refuses to overwrite other settings, and an archive that has one setting twice; then it restores nothing at all. An archive without settings changes nothing, and the household reads as the instance's values or the defaults. Archives made at 0040 or 0041 restore like the migration; one made at 0040 has online lookup on. Account IDs are kept |

It is not wired to a command or an HTTP route.

**Verify and import the same bytes.** A file can be replaced between two reads,
and then the import is not what was verified. `verify_archive` and
`restore_household_settings` both take the archive's bytes, so an importer reads
the file once and passes every step those bytes. With a path,
`restore_household_settings` reads the file once itself.
