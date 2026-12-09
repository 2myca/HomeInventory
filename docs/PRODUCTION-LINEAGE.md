# Production and recipe lineage

2026-12-09. Shared domain, HA-local first. This document distinguishes the
internal recipe foundation under review from proposed completed production
behavior. It is not a new HTTP contract or a production deployment decision.

## Requirements and boundaries

Food, crafts, Garden and Make & Sell reuse the existing catalogue, placements,
lots and intended use. A saved or scheduled recipe does not move, acquire or
consume stock. Completed production explicitly records actual inputs and outputs.
Leftovers/byproducts can become inputs to another event, retaining lineage.
Allocation or physical movement of the output must not clone the production
event or the lot. Gift/private inventory is not part of this ordinary household
slice. No GroundCore implementation or MealPlanner integration yet.

## Internal foundation — 0024

- Stable household recipe ID; version is the current revision pointer. Every
  create or edit appends a complete immutable name and terms snapshot. No delete,
  archive or in-place historical revision edit. No recipe name uniqueness
  assumption. Explicit read by exact historical revision or current head.
- Components point to existing catalogue IDs through compound household
  foreign keys; direction input/output and positive integer quantity.
  One occurrence of each item per direction; the same item may appear in both
  directions (for example, material rework). Component order is nonsemantic.
  Both directions require 1–50 distinct rows, each count <= 2147483647.
  These limits are provisional implementation choices for review.
- Recipe units are only the existing counted inventory units (one jar, one
  packet, one portion as separately defined by the catalogue). Do not interpret
  a count as grams, millilitres, currency, or a conversion. Fractional/measured
  inventory requires explicit units and exact arithmetic in a later contract.
- Use live ordinary add permission on create, update on revise, household read
  access on get. A current expected recipe version and a row lock serialize edits.
  Both writes require the existing scoped receipt (24 hours). Exact authorized
  replay returns the original snapshot, not the latest revision. No stock
  mutation; minimized activity only records recipe identity and version.
- Append-only service behavior; no public mutation or deletion route. Shared
  MariaDB and PostgreSQL schema, explicit scoped queries plus forced RLS.
  New tables only; no existing record changed, no inferred historical data.

## Proposed next increment: completed production

A completion records one stable event with an optional explicit recipe ID and
exact immutable revision. Recipe terms are planned quantities, not a claim of
what happened. Actual inputs identify exact non-asset positive placements,
current versions and actual positive whole counts; reject duplicate source
IDs, stale/insufficient/foreign stock, and individually tracked assets.
Actual output lines identify existing catalogue IDs, quantities, explicit
destination and purpose, batch facts (production date, optional expiry/code).
Never assume purpose from a workspace or infer expiry. New output stock uses
ordinary placements and new lot IDs, not a parallel inventory ledger.

One scoped transaction: live add **and** update permission, required receipt
claim, validate/lock all source placements in deterministic ID order, verify
versions and scoped catalogue/destinations, reduce source quantities once,
advance versions, create output lots and placements, append immutable actual
input/output lineage and activity, return exact identifiers. Rollback all on
any failure. Zero input placements remain for provenance. Store source lot
identity and actual consumed count, not a mutable join to current quantity.
A later split, allocation, transfer or consumption keeps the output lot's
provenance. Never replay after receipt expiry without checking current state.

Conservation is per item/unit: previous balance minus its actual inputs plus
its actual outputs. Do not compare numeric totals across different products
or units (three ingredient packets may produce ten jars). A plan alone changes
no balance. Output may subsequently become an input; the chronological directed
event graph must not invent cyclic historical lineage. No silent sale, disposal,
spoilage, undo, waste, conversion, cost or automated recipe scaling in this
initial whole-count completion proposal.

Acceptance: 5 ingredient units -> use 3 -> 2 remain and 10 new jars;
one atomic completion, exact replay without double decrement; changed receipt
conflict; stale competing completion fails; no partial write on output or
activity error; historical recipe revision still resolves after edits; allocate
one of 10 jars to household (9 sale + 1 household) then consume it (9 remain);
all 10 share original production lineage. Test cross-household/permission,
both engines, concurrent updates, replay, subsequent output-as-input and
rollback before exposing a local spec and UI. Explicit separate review for
measured quantities, waste, corrections/reversal, expiry propagation, cost
basis and recipe import/integration.
