# Warranty policy purchase association — owner review proposal

Status: **owner approved the behavioral defaults on 2026-12-08**.
PR #109 introduced named definitions. Candidate 0022 implements internal
snapshot persistence and explicit existing-purchase association; HTTP and
Vue are not exposed yet. The API design below remains to be finalized.

## Proposed default

A purchase explicitly selects a household policy. Preserve the selected
policy ID, definition version, display name and complete extension terms
as recorded at selection time. This is not proof that the policy was in
force on the purchase date; when adding historical purchases the owner
must confirm applicable terms. Editing a reusable policy affects future
selections only. Do not silently reselect its latest version on ordinary
purchase edits. Show the saved label and version even when the current
definition has changed. Allow deliberate replacement or removal of the
association without deleting the purchase or manufacturer facts.

Example: purchase 2024-02-29, manufacturer term two years, double with
one-year additional cap -> manufacturer estimate 2026-02-28 and extended
estimate 2027-02-28. If the definition later changes to six additional
months, an existing association stays at 2027-02-28; a new selection of
the new terms on the same facts would estimate 2026-08-28.

An explicitly selected total cap is measured from purchase; additional
cap from manufacturer estimate. Never shorten the manufacturer estimate.
No eligibility inference, card numbers, automatic selection, coverage
guarantee or actual expiry assertion.

## Candidate interaction

In the exact unit's existing Purchase & warranty action, add an optional
extension policy chooser. Show current saved policy terms, including
historical version, and distinct manufacturer/extended estimated dates.
No selection is the default. Ordinary purchase edits preserve the
association. Provide explicit change/remove controls, with confirmation
if replacing historical terms; warn when current definition changed.
Loading a direct link never saves. Missing dates/duration show not
calculable. When draft inputs change hide stale estimates until saved.
Use bounded paged policy lookup, not an assumed complete first page.

## Candidate persistence and API (not locked)

One nullable association per stable individual acquisition, not per
catalogue or location. Prefer a separate scoped snapshot relation with
compound group/purchase and group/policy identity and complete validated
terms, or an equivalently constrained snapshot on the purchase. Do not
couple historical calculation to a mutable live policy row. Keep raw
legacy evidence separately. Additive migration only; existing rows have
no association. No cascade of historical terms when policy retirement
is introduced. Shared receipts must later preserve per-acquisition
applicability without duplicating monetary totals.

Keep existing purchase PATCH fields compatible: omitted association
means retain, explicit null means clear, explicit policy ID plus
expected policy version means select current terms deliberately.
Alternative dedicated association endpoint remains open if the atomic
purchase form would be clearer; do not finalize field names yet.
Server derives and validates terms under live access, existing update
permission and placement lock/version. Read selected policy by scoped
ID and expected version; concurrent edit either rejects selection or
serializes on the exact selected version. No client-provided snapshot
substitution. One placement version advance and transactional minimized
history (no raw terms or payment details). Existing no-op edit/version
semantics retained. First purchase creation may establish single-unit
identity atomically using existing behavior. Grouped/zero stock still
requires explicit identification. Keep exact purchase and asset identity
when moving; no copying onto another unit. Stale packing receipts cannot
remove altered stock. No automatic retry for uncertain PATCH outcomes.

## Actual dates and legacy

Recommend separately documented actual start and/or expiry facts rather
than replacing or relabeling the purchase-based estimate. Actual-date
precedence, provenance, possible end-before-start validation and impact
on extension calculations require a separate decision. No date
overrides in the first association increment. Existing legacy fixed/add,
double and cap-month fields must be preserved in raw evidence; cap basis
cannot be inferred or silently changed and a legacy cap that shortens
manufacturer coverage must be reviewed. No automatic legacy promotion.

## Acceptance criteria before implementation

- Existing purchases and stock quantities unchanged by migration.
- No association without explicit selection; clear and replace are explicit.
- Fixed/double, both cap bases, month-end/leap-year, manufacturer floor,
  missing inputs and overflow use the existing shared calculator.
- Policy edits do not change frozen estimates; explicit correction uses
  selected current version. Renaming does not change saved historical label.
- Ordinary edits preserve association; purchase date/term changes recompute
  using the recorded terms. No fabricated eligibility or actual expiry.
- Deny missing/foreign policy, invalid version, insufficient permission,
  malformed body, zero/grouped stock; stale placement/policy rejects.
- Two real engines: compound scope, PostgreSQL forced RLS, version,
  atomic rollback, concurrent definition edits and selection, exact
  move/readback and stale undo, no extra stock or purchase duplication.
- Local HTTP spec parity, closed request, read-only estimates, 401/403/
  404/412/428 where appropriate, no mutation on GET, no hosted activation.
- Vue: shareable purchase action, paged chooser, saved historical label,
  changed-policy warning, clear/replace, cancel, direct reload, invalid
  and stale handling, no stale draft estimate, session expiry.
- Browser acceptance on disposable Mac environment; no production migration
  or GroundCore implementation.

## Owner decisions requested

1. Freeze selected policy terms, with deliberate correction (recommended),
   or dynamically apply current terms to all prior purchases?
2. Keep actual start/expiry overrides as a separate later increment
   (recommended), rather than using them in this first association?
3. Preserve ambiguous legacy policy data for explicit review rather than
   automatically applying it (recommended)?

Subsequent shared receipt allocation and household default currency
decisions are independent and remain open.


## 2026-12-08 — Approved purchase warranty snapshot foundation (0022)

Owner approved frozen selected terms, explicit actual dates as a later
separate fact, ambiguous legacy preservation/review, searchable policy
selection with contextual creation and server calendar estimates. New
purchase_warranty_snapshots relation keyed by group/purchase with
compound group/purchase and group/policy FKs, full terms/name/version,
portable CHECK constraints and forced PostgreSQL RLS. No backfill.
Internal explicit selection/replacement/clear requires an existing
individual acquisition, live access and update permission, placement
version, locked exact policy version. Historical terms independent of
policy edits; ordinary purchase edits and moves preserve snapshot.
Internal read joins placement, purchase, snapshot and current policy
version; estimate from frozen terms only. Minimized metadata activity
uses existing assetPurchase field, no raw terms. Existing HTTP and Vue
remain unchanged; next local contract and UI. No actual dates, legacy
mapping, receipt/currency changes or production deployment. Both-engine
regression authored; CI pending. No independent DB run.


## 2026-12-08 — Local purchase warranty association (draft.32)

GET/PATCH /groups/{groupId}/placements/{placementId}/warranty-policy
exposes existing frozen snapshot service. Explicit closed object
{policy:{policyId,policyVersion}} or {policy:null}; strong placement
If-Match, current policy version, existing live access/update permission,
Origin/CSRF, no-store, request limits and error mapping. No implicit
purchase creation, write on GET or retry. Return exact purchase facts,
placement version, historical policy terms/name/version/currentVersion
and nullable estimatedExtendedExpiry. Ordinary purchase GET/PATCH
unchanged; explicit existing-purchase operation preserves snapshot on
normal edits. UI must present two explicit saves for new purchases,
not pretend atomicity. Policy listing supports optional literal
case-insensitive name substring q with real filtered pagination.
Generated client methods and contract/transport regressions authored;
CI pending. No new migration, hosted/auth change, actual-date override,
legacy interpretation, dependency, deployment or GroundCore change.


## 2026-12-09 — Usable purchase warranty flow

Owner requested faster delivery and fewer tiny warranty PRs. Combine
related backend/UI work into cohesive user-visible increments while
retaining spec-first, tests and data boundaries. Existing draft.32
purchase action stays open after saving purchase facts, refreshes
exact authoritative state, and offers searchable paged policy choice.
Contextual New policy uses the same Settings editor and receipt retry;
selection/creation does not associate until separate explicit save.
Historical terms and version-change warning, deliberate replacement
or clear, both server estimates in exact unit details. Changing input
hides stale estimate; unrelated purchase edits do not replace terms.
No new migration/API/dependency or deployment; Vue CI pending.
Actual dates and legacy review remain separate backlog, not a reason
to block broader functional development. No auto legacy conversion.
