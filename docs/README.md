# BoxTrack documentation

BoxTrack is the next evolution of the HomeInventory / Box Inventory Tracker repository. The application **continues to run as a Home Assistant app during the transition**. The first shipping target is the modern Home Assistant add-on with local sign-in; a standalone web/native app using GroundCore for identity, household, roles and sharing is a later milestone. The present Flask/MariaDB implementation is the migration source, not something to discard abruptly.

## Start here

| File | Purpose |
| --- | --- |
| [RESUME.md](RESUME.md) | Stable new-chat prompt and verified continuation procedure |
| [ARCHITECTURE.md](ARCHITECTURE.md) | **Binding** system boundaries, data flow, API contracts and directory rules for AI workers |
| [DESIGN.md](DESIGN.md) | Current architectural direction, data model and boundaries |
| [DECISIONS.md](DECISIONS.md) | Decisions, rationale, and clearly marked proposals |
| [STATUS.md](STATUS.md) | What exists, next work, risks, and verification |
| [PLAYBOOK.md](PLAYBOOK.md) | GroundCore-style, test-first implementation sequence and checkpoints |
| [REVIEW-WORKFLOW.md](REVIEW-WORKFLOW.md) | Who reviews what, how findings are posted and answered (owner rule, required) |
| [REQUIREMENTS.md](REQUIREMENTS.md) | Functional and nonfunctional requirements |
| [UX.md](UX.md) | Task-first responsive UI and adaptive item presentation |
| [UI-COPY.md](UI-COPY.md) | Comb voice guide and copy checklist |
| [UI-COPY-AUDIT.md](UI-COPY-AUDIT.md) | App-wide copy audit and proposed fix batches (#252) |
| [UI-DESIGN.md](UI-DESIGN.md) | Original mockup direction, owner feedback, deferred visual redesign |
| [MODERN-MAC.md](MODERN-MAC.md) | Actual modern Mac testing, observed startup gotchas and safe recovery |
| [SCANNING-LABELS.md](SCANNING-LABELS.md) | UPC/QR workflows, Niimbot B1, shelf labels and audits |
| [OFFLINE.md](OFFLINE.md) | Offline-first native/mobile sync and conflict rules |
| [INTEGRATIONS.md](INTEGRATIONS.md) | MealPlanner, Square, online barcode providers, workspaces and transformations |
| [PRESENTS.md](PRESENTS.md) | Gift lifecycle, confidential visibility and audience rules |
| [MIGRATION.md](MIGRATION.md) | From the existing HA app toward GroundCore |
| [DATA-MIGRATION.md](DATA-MIGRATION.md) | New domain mapping, reconciliation and loss-prevention gates |
| [MIGRATION-RUNBOOK.md](MIGRATION-RUNBOOK.md) | Full-fidelity source archive, verification and dry-run operations |
| [MAC-DEV.md](MAC-DEV.md) | Disposable Mac Docker migration rehearsal without Home Assistant |
| [DOMAIN-MODEL.md](DOMAIN-MODEL.md) | Step 2 clean domain entities, test importer, and v1 draft contract |
| [V1-API-DEV.md](V1-API-DEV.md) | Step 3 runnable local-only v1 API and security boundaries |
| [VUE-DEV.md](VUE-DEV.md) | Step 4 responsive Vue Find and Box Detail development setup |
| [LOCAL-START.md](LOCAL-START.md) | One-command Docker development and real archive acceptance |
| [HA-COMPLETE-EXPORT.md](HA-COMPLETE-EXPORT.md) | Complete HA ZIP export with legacy JSON compatibility |
| [POSTGRES-STAGING.md](POSTGRES-STAGING.md) | Isolated PostgreSQL import-staging proof and security limitations |
| [LEGACY-BOX-RESOLUTION.md](LEGACY-BOX-RESOLUTION.md) | Household-scoped private legacy label lookup and authentication limits |
| [API-VERSIONING.md](API-VERSIONING.md) | Legacy /api compatibility and future /api/v1 contract |

## Documentation rules

- A **decision** is a confirmed direction. An **open proposal** must not be implemented as settled policy without review.
- API shapes are governed by a separately versioned OpenAPI specification when introduced; do not invent fields in clients.
- Update DESIGN, DECISIONS, STATUS, and relevant specs/tests in the same PR as a behavioral change.
- Keep readable code, test-first changes, migration safety, and regular working slices.
- Don't put credentials, real household details, private gift information or test data from production into documentation.
- See [GroundCore docs](https://github.com/2myca/GroundCore/tree/main/docs) for cross-app identity/security conventions.
