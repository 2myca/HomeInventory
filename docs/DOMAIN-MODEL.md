# BoxTrack — Step 2 Domain Model and Importer

Updated 2026-12-02. **First implementation slice; not a final production persistence choice.**

## Objective

Represent inventory independently of the Home Assistant MariaDB table layout, without losing a single source row or image. During this slice, `tools/domain/import_target.py` imports a verified migration ZIP into a **new SQLite domain test datastore**. SQLite is used to make this data-conversion test runnable on a Mac or CI without another database container. The eventual BoxTrack backend will use an explicitly reviewed persistence engine (likely PostgreSQL), with an implementation of the same domain contract.

## Typed entities

| New entity | Meaning | Initial mapping |
| --- | --- | --- |
| `location` | Physical room/location, later nested | `rooms` |
| `container` | Box with permanent printed number and location | `boxes` |
| `catalogue_item` | Definition/name/UPC/category, **not stock quantity** | `items` and `categories` |
| `placement` | Specific quantity of an item in a container or location; optional precise placement note | `box_items`, `room_items` |
| `media` | Attached image content with checksum and owner | `images` + verified image files |
| `source_record` | Stable legacy ID mapping + **entire original row** and source links | Every row from all 12 recognized source tables |
| `legacy_allocator` | Next-ID state, especially unused/deleted printed box number gaps | MariaDB `AUTO_INCREMENT` |

Purchase/warranty metadata, lockers, credit-card warranty rules, wizard states, and unused category/sequence rows are all preserved in the source mapping **even before their eventual typed API models are chosen**. The mapping is a transitional audit/provenance layer, not a permanent substitute for domain modeling. Never silently omit this data on cutover.

## Isolation and authorization

All typed rows and provenance records carry an explicitly supplied destination household ID. This value is **not a substitute for authentication**: the importer is an offline operator tool; no network API or browser can access the target database in this step. GroundCore is still under development and remains stubbed in local/test only. Ordinary inventory is household-owned; the Presents workspace requires separate person-specific privacy semantics, and no private gift functionality is being enabled here.

## What is verified

- Verified archive hash and photo content before import.
- Deterministic, stable IDs and complete source-to-target mapping.
- Referential integrity of placed item, container and room IDs.
- All source records preserved with their original values, including unsupported fields.
- Typed box numbers, labels, locations, item quantities, free-text shelf notes, catalogue data, image bytes and hashes, and future box-number allocator state.
- Independent read-only connection to the destination datastore after the import transaction.
- No overwrite of existing destination database; on an import failure, remove only the newly created output.

These checks do **not** prove the production target can receive data or that the eventual new application supports all operations. The importer does not write to MariaDB, Home Assistant or GroundCore.

## API versioning

`spec/boxtrack-openapi.yaml` contains the first **draft** read-only contract for the new `/api/v1/` paths (locations, containers, placements, catalogue and search). It is intentionally different from the existing `/api/` JSON shapes. No server endpoints have been registered yet. Clients must be generated from a reviewed contract, not handwritten request types. Identity transport and write operations are deferred until platform authorization and concurrency rules are resolved.

## Acceptance and next engineering step

The Docker CI rehearsal should run: legacy schema + fixture → MariaDB full archive → deterministic staging → new typed datastore import → independent new-domain read-back → SQL backup and MariaDB restore. Unit tests must cover corruption, duplicate imports and preservation of original records. After approval, implement the real inventory service on the chosen datastore, its versioned read API, and generated TypeScript client; then introduce the new task-first Vue routes alongside the HA UI.
