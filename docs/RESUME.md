# Resume BoxTrack development in a new ChatGPT session

This file is the stable entry point. Do not rely on the old conversation,
a memory summary, a previous assistant's claimed results, or the age of a
chat. GitHub and current repository documents are the durable handoff.

## Copy this prompt into a new chat

> Resume BoxTrack development in https://github.com/2myca/HomeInventory.
> Use the connected GitHub repository, not public web search or old chat
> memory, as the source of truth. Read docs/RESUME.md on main and follow
> its resume procedure, including docs/STATUS.md, docs/PLAYBOOK.md,
> docs/DECISIONS.md and the current slice's design, source and tests.
> Verify the latest main commit, open PRs, relevant merge and actual CI
> results before making changes. Continue the next unfinished approved
> slice; fix an existing failed/incomplete PR first rather than duplicating
> work. Preserve the current HA installation and its data. HA-local
> delivery first; GroundCore implementation is owned by Claude Code.
> Open a tested, reviewable BoxTrack PR, update the repository checkpoint
> and end the PR description with "Merge: squash and merge". I will
> review and squash-merge. Report actual validation and blockers. Do not
> merge, deploy, migrate production data or modify GroundCore yourself.

This prompt deliberately contains no latest PR number, branch SHA,
package release prediction or transcript. The repository and live PR/CI
state supply those details. Connect GitHub if it is unavailable; don't
guess private repository state.

## Resume procedure

1. Read this file and [STATUS.md](STATUS.md) on main, particularly its
   **Current continuation checkpoint** at the top. Read [PLAYBOOK.md](PLAYBOOK.md)
   and relevant entries in [DECISIONS.md](DECISIONS.md). Historical sections
   are evidence of earlier checkpoints, not current instructions.
   Read [UI-CONTROL-STANDARDS.md](UI-CONTROL-STANDARDS.md) for required form and selector standards. Read [MODERN-MAC.md](MODERN-MAC.md) for observed Mac failures and
   operator recovery, and [UI-DESIGN.md](UI-DESIGN.md) for the original
   mockups and deferred visual work. Use the approved #129/#132 shared design foundation;
   review the relevant original board for new screens, without restarting
   the Find redesign. Preserve the documented deferred #130/#131 gates.
2. Verify the main HEAD, open PRs, most recent relevant merged PR and
   workflow results for its actual head SHA. Read any open PR body, changed
   files, review comments and failed job logs. If a PR awaits owner merge,
   don't start a duplicate or silently stack work. Work on a failing PR's
   existing branch where appropriate; branch from verified main for the
   next independent increment. Only owner merges. Distinguish generated
   output checks, unit, real database and live deployment evidence.
3. Read the current slice's documentation, actual implementation, tests,
   workflow path filters and applicable contracts before editing. The
   checkpoint points to the minimum necessary materials; use the index
   below for wider context. Resolve discrepancies from current code,
   recorded decisions and verified GitHub state. Ask the owner only when
   a material decision cannot be recovered or inferred safely.
4. Continue in a small, reviewable increment with test-first behavior,
   readable reusable code and existing maintained libraries where suitable.
   Record proposals as proposals. Don't invent a second domain or bypass
   auth to make a preview work. Keep scope limited to the approved next
   slice, not an unrelated redesign.
5. Update the current continuation checkpoint and affected documents
   in the same PR. Include meaningful commit/PR rationale, test evidence
   or pending checks, compatibility/security consequences, and the next
   step. Open Ready for review when implementation and required generated
   artifacts are complete; CI can still be running. End the description
   exactly with `Merge: squash and merge`. Never claim an unrun check
   passed or that a test-only feature is deployed. Report the PR URL.

## Reading index

| Concern | Read |
| --- | --- |
| Binding architecture and directory rules (read first) | [ARCHITECTURE.md](ARCHITECTURE.md) |
| Current state, next step, blockers | [STATUS.md](STATUS.md), live PRs and CI |
| Working rules and decisions | [PLAYBOOK.md](PLAYBOOK.md), [DECISIONS.md](DECISIONS.md) |
| Product and UX | [DESIGN.md](DESIGN.md), [REQUIREMENTS.md](REQUIREMENTS.md), [UX.md](UX.md), [DESCRIPTIVE-CONTAINERS.md](DESCRIPTIVE-CONTAINERS.md) |
| Local auth and security | [HA-LOCAL-AUTH.md](HA-LOCAL-AUTH.md), `services/boxtrack_local_auth/`, `tests/integration_local_identity.py`, `tests/test_local_identity.py`, `.github/workflows/local-identity.yml` |
| Measured quantity proposal | [MEASURED-INVENTORY.md](MEASURED-INVENTORY.md), test-only arithmetic oracle, and [MEASURED-ACTIVATION.md](MEASURED-ACTIVATION.md) (offline activation/recovery proposal; separate owner approval) |
| Production and recipe lineage | [PRODUCTION-LINEAGE.md](PRODUCTION-LINEAGE.md), `services/boxtrack_application/production_recipes.py`, migrations 0023/0024 and production regressions |
| Production material costing | [PRODUCTION-COSTING.md](PRODUCTION-COSTING.md), [COST-COMPATIBILITY.md](COST-COMPATIBILITY.md), test-only arithmetic oracle and release gates |
| Shared inventory | [SHARED-PERSISTENCE.md](SHARED-PERSISTENCE.md), [INVENTORY-WRITES.md](INVENTORY-WRITES.md), [PACKING.md](PACKING.md), [CONTAINER-RELOCATION.md](CONTAINER-RELOCATION.md), [INVENTORY-ACTIVITY.md](INVENTORY-ACTIVITY.md), `services/boxtrack_application/`, `services/boxtrack_persistence/`, `tests/integration_shared_persistence.py` |
| Shared system/household/private media | [MEDIA-LIBRARY.md](MEDIA-LIBRARY.md), [PRESENTS.md](PRESENTS.md), `services/boxtrack_application/shared_media.py`, migration 0015 and both-engine/HTTP/Vue regressions |
| HTTP and API contracts | [INVENTORY-HTTP.md](INVENTORY-HTTP.md), [API-VERSIONING.md](API-VERSIONING.md), `services/boxtrack_http/`, `spec/gen_boxtrack.py`, `spec/boxtrack-cloud-openapi.yaml`, `spec/test_cloud_spec.py`, `tests/integration_inventory_http.py` |
| Modern Mac testing and UI design | [MODERN-MAC.md](MODERN-MAC.md), [UI-DESIGN.md](UI-DESIGN.md), [VUE-DEV.md](VUE-DEV.md), `apps/web/`, `modern-dev.sh` |
| Legacy/disposable Mac development | [LOCAL-START.md](LOCAL-START.md), [MAC-DEV.md](MAC-DEV.md), `dev.sh` |
| Migration and labels | [MIGRATION-RUNBOOK.md](MIGRATION-RUNBOOK.md), [DATA-MIGRATION.md](DATA-MIGRATION.md), [HA-COMPLETE-EXPORT.md](HA-COMPLETE-EXPORT.md), [CONTAINER-NUMBERS.md](CONTAINER-NUMBERS.md), [LEGACY-BOX-RESOLUTION.md](LEGACY-BOX-RESOLUTION.md), [SCANNING-LABELS.md](SCANNING-LABELS.md) |
| Hosted platform (deferred) | [GROUNDCORE-INTEGRATION.md](GROUNDCORE-INTEGRATION.md), especially 2026-12-06 scheduling section; [CLOUD-SERVICE.md](CLOUD-SERVICE.md); tagged GroundCore APPS.md in the integration guide |

## Non-negotiable boundaries

- Canonical repo: `2myca/HomeInventory`; platform: `2myca/GroundCore`.
  ChatGPT develops BoxTrack, Claude Code develops GroundCore. Read
  platform contracts/issues when needed; consolidate new questions in
  one issue. Never edit GroundCore files, branches or PRs.
- HA-local first, with local identity/access/permission adapters; no
  GroundCore runtime dependency. Shared inventory code and SQLAlchemy
  lineage for MariaDB/PostgreSQL, distinct local credential schema.
  Cloud health-only/unattached until approved. No auth fallback.
- Existing HA installation and inventory remain authoritative. User has
  no second HA installation; use disposable Docker on Mac and actual
  database CI. No production migration/cutover, real-data exposure,
  credential logging, or destructive operations without separate review.
  Preserve printed numbers and old QR mappings, all archive data and
  photos; don't infer empty contents from zero placements or QR status
  from internal box number. Keep gifts/private inventory out of ordinary
  shared surfaces.
- Generate the cloud YAML with the pinned toolkit in the repository,
  never hand edit. Verify current pins rather than assuming a new
  GroundCore version. As of the Dec 6 handoff the toolkit remains
  spec-v0.7.0 and Python test package packages-v0.7.3; no single 0.8.0
  platform release. The hosted prerequisites in #144/#146 are deferred
  until near service deployment, then signal #142.
- Test real engines for persistence and use synthetic fixtures. Use
  spec-first contracts and generated client types. Never silently
  rewrite accepted tests, invent validation evidence, or claim a
  prototype is production-ready.

## Checkpoint maintenance

`docs/STATUS.md` has one replaceable **Current continuation checkpoint**,
not a new resume file per PR. Each development PR updates it with:

- checkpoint date and last **verified merged** PR(s) and CI results;
- what this PR implements, its branch or number if known, and what is
  still disabled or unverified (don't predict the eventual merge SHA);
- current contract/migration/package revisions when relevant;
- next concrete slice, exact entry files, acceptance tests and release gates;
- unresolved decisions, blockers and operator actions, if any.

When writing before PR creation, use the branch and mark the candidate
as awaiting review. On the next session, live GitHub resolves merge and
CI status; update the checkpoint in the next PR rather than creating a
documentation-only PR merely to mark a merge. Keep historic evidence
below the checkpoint. No secrets, raw personal inventories or transcript
dumps. When the owner asks for a fresh-session prompt, provide the stable
prompt above plus any uncommitted or open-PR caveats verified at that time.
