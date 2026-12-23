# BoxTrack — Build Playbook

Adapted to the GroundCore docs/ pattern. One small, demonstrable slice per step; proposals need review before contracts or code are locked.

## Ground rules

1. **Spec-first:** versioned OpenAPI contracts govern endpoints, schemas and generated client types. Stop when the spec is missing; do not fabricate types.
2. **Test-first:** describe behavior -> failing tests -> implementation -> refactor -> CI and real-stack verification. Do not rewrite accepted tests to make code pass without approval.
3. **Human-readable code:** prefer clear modules and comments over clever abstractions or premature optimization.
4. **Platform boundary:** GroundCore owns reusable identity/household/permissions; BoxTrack owns inventory domain rules. An app never becomes a platform dependency.
5. **Migration:** existing HA app continues working until an explicitly tested replacement cutover. Maintain parity where possible.
6. **Documentation:** update DESIGN, DECISIONS, STATUS, requirements, tests and API spec in the same PR as behavior.
7. **Security:** do not use real household or gift data in samples, screenshots, prompts or fixture files.
8. **PRs:** each step has its own branch/PR and checkpoint evidence; ChatGPT work uses squash-and-merge consistent with GroundCore playbook. End PR descriptions with `Merge: squash and merge`.

## UI review gate

Read and apply [UI-CONTROL-STANDARDS.md](UI-CONTROL-STANDARDS.md) to all new or changed forms. Reuse shared controls, verify keyboard/touch and actual identity, and track remaining migration in #111. Do not use a separate filter to populate a dropdown or add scan affordances without working lookup behavior.

## Phases

| Phase | Focus | Done when |
| --- | --- | --- |
| 0 | Inventory current code, SQL migrations and routes | Verified compatibility matrix and regression fixtures |
| 1 | Preserve HA backend; introduce modular Vue UI foundation | New find/box/packing/label slice operates alongside old UI and passes tests |
| 2 | Normalize locations, shelf QR and activity | Scans in both orders, multi-box placement, last-confirmed timestamps and audit tests |
| 3 | Stabilize inventory service domain and OpenAPI | Item/stock/location/activity APIs and idempotency/role contract tests |
| 4 | GroundCore household integration | Role/tenant boundaries tested against live platform; no bypass through legacy routes |
| 5 | Offline clients and native device integration | iOS/Android/tablet scanning, local queue, sync conflicts and B1 printing tested |
| 6 | Pantry + MealPlanner transformations | Batch accounting, leftovers, spoilage and consumption integration verified |
| 7 | Crafts, Garden, Make & Sell and optional workspaces | Transformations and workspace manifests with per-module tests |
| 8 | Presents + Digital + POS and hardening | Gift privacy adversarial tests, secure offline behavior, transaction reconciliation |
| 9 | HA retirement | Export/migration parity verified; separately approved deprecation and rollback plan |

These phases suggest dependency order, not committed release dates. Presents needs a privacy proof before release; can be developed earlier on an isolated branch.

## Working cycle for a step

- Check current docs/STATUS.md, docs/DESIGN.md, docs/DECISIONS.md, relevant contracts and GroundCore compatibility.
- Define acceptance tests, edge cases, rollback and any new API permissions.
- Migration checklist: classify every new table in `services/boxtrack_persistence/inventory_export.py` (fail-closed household export).
- Checkpoint A: agree on behavior/tests. Checkpoint B: review implementation/architecture. Checkpoint C: show CI, security tests, production-style build and running UI/device evidence.
- Capture outstanding issues in GitHub; keep docs up to date, then request merge.

## First proposed engineering slice

Use existing Flask endpoints behind adapters if possible. Build responsive Vue routes for Universal Find, Location/Box detail, Quick Pack, and Label Preview. Preserve existing stored data and endpoint behavior. Add real API fixtures, not a fabricated second data model. A next slice can address shelf QR and event history. **Do not** silently replace the current HA interface.

## Library-first and repository ownership

Prefer established, maintained open-source libraries when they fit; review
compatibility, licence, security and maintainability before adding a dependency.
Do not recreate ORM, migration, routing or platform capabilities. Maintain
one shared domain and persistence path for MariaDB and PostgreSQL, and test
both actual engines. Claude Code owns GroundCore implementation; raise issues
or proposals there, never modify its code/branches/PRs. Each commit needs a
meaningful subject and body describing changes, rationale, scope and actual
validation (or pending checks); PR descriptions must include implementation,
security/compatibility impact and merge prerequisites, not attribution alone.

## Review handoff

When a slice is implemented and ready for owner review, open its PR as
Ready for review (not draft), even if CI is queued or running. Report CI
status separately; the owner reviews and squash-merges after checks pass.
Use drafts only for genuinely incomplete work, including when generated
artifacts are still missing. Never mark unverified checks as passed.

## Delivery sequencing — 2026-12-06

Ship the Home Assistant add-on with local sign-in first. Keep identity,
area access and write permission checks behind explicit deployment
interfaces; share inventory code, not credential stores or trust between
deployments. No GroundCore runtime dependency for HA-local mode. The
cloud factory remains health-only and unattached until the supported
platform prerequisites and activation review pass. Under GroundCore's
platform focus rule, request remaining boxtrack-service work on #142
only when close to hosted service deployment. Consolidate new platform
questions in one issue; Claude Code implements GroundCore. See the dated
section of GROUNDCORE-INTEGRATION.md for the approved sequence.


## Cross-session continuation

The stable new-chat prompt and reading order live in [RESUME.md](RESUME.md).
Every development PR updates the single Current continuation checkpoint
at the top of [STATUS.md](STATUS.md), with verified base, current candidate,
actual/pending validation, exact next task, entry files/tests and unresolved
gates. Preserve historical entries, but never treat stale entries or a chat
summary as current state. New sessions verify main, open PRs and actual CI
before editing. The owner merges; the next development PR records the
verified merge without a separate housekeeping PR. Provide the reusable
resume prompt whenever the owner requests a new session handoff.

## Owner review summary preference — 2026-12-08

End development handoffs with a compact milestone progress checklist:
verified merged slices, current PR (link/number and actual CI), next
unfinished slice and later release readiness. Distinguish merged, open
review and future work; do not mark merely implemented or queued checks
as complete. Include actual validation/blockers and explicit owner merge
instruction. The owner prefers this format to an isolated PR summary.

## Owner design collaboration — 2026-12-08

Owner explicitly welcomes design questions. Surface meaningful product
and data-model tradeoffs, alternatives and a recommended default before
locking uncertain behavior. Continue independent approved work; don't
block on routine implementation details. Record answers and unresolved
choices in the checkpoint and design docs, distinguish proposals from
accepted contracts, and ask before irreversible or ambiguous mapping.

## All functions addressable and shared domain — 2026-12-08

For every new meaningful function/workspace, include a stable
shareable authorized URL and direct-entry/reload/navigation tests.
A link selects a safe view or action context, never performs a write
or transfers a user's session, draft or retry key. Reuse existing
common backend services and record identities across workspace
views where semantics match; model specific domain relationships
when necessary, not a separate inventory database by default.
Owner testing local preview while development proceeds; preserve
existing disposable data/CA and record reported issues in checkpoint.

## Render visibility regression — 2026-12-08

Do not assume green component text/query assertions or HTTP runtime
smoke establish browser visibility. After modal/conditional template
changes, verify actual rendered DOM does not contain native inert
HTML template wrappers; test visible headings/actions and stock
rows attached to document, plus close and reload. A Vue template
with v-if/v-for/slot is different from a plain nested HTML template.
Record full browser acceptance separately from jsdom; consider
real-browser smoke for the subsequent detail redesign. Owner's
blank item regression takes priority over new stock routing.


## Delivery cadence (owner feedback 2026-12-09)

Prefer a cohesive, demonstrable user-facing feature in one reviewable
PR over a sequence of tiny persistence/API/UI PRs. Reuse existing
services, tests and controls; retain spec-first contracts, real-engine
checks when persistence changes, and owner-only merge/deployment.
Do not let optional edge-case enhancements block unrelated core
functionality; keep deferred work explicit in STATUS/issues.
