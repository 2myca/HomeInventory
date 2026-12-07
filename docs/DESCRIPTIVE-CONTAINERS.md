# Descriptive containers and optional physical labels

A box is a physical inventory record even when the contents are unknown,
unopened or only broadly described. Quick packing, inherited items and
storage for someone else must not require fictional catalogue entries.
The existing number and UUID remain internal identities; printing or
affixing a QR label is optional, and adding one later does not renumber it.

## First backend slice — draft.8

Container retains title (label), contents summary (description), location,
number and version. Optional metadata:

- containerType: flexible type/material, e.g. cardboard box or heavy-duty
  plastic tote. Free text supports unfamiliar types without a code change.
- size: extra-small, small, medium, large, extra-large; relative, not
  standardized measurements.
- bodyColor and lidColor: separate free text fields, including multiple
  colours. Null means not recorded (or no lid).
- storedFor: descriptive custody note (e.g. Sue), not ownership transfer,
  an account linkage, sharing or permission. Ordinary household policy
  still applies. Restricted/private records are a separate design.
- qrStatus: labelled/unlabelled, null if not recorded. It describes the
  physical label, not whether a code was generated or scanned.
- contentsStatus: unknown, summary, partial, itemized; null if not yet
  assessed. User-reported cataloguing knowledge, not a stock count or
  automated assertion. Zero placements does not mean empty. A summary
  can coexist with actual item records; adding records does not
  automatically assert completeness. The UI should display "not itemized"
  rather than "empty" unless explicitly known.

All fields optional at creation; an empty request still works. Versioned
PATCH on the existing container detail path can add, revise or clear
metadata later, without moving the box or changing contents. Existing
add/update permissions, replay and concurrency rules apply. Old receipt
fingerprints remain compatible when new optional fields are absent/null;
old response snapshots gain null fields, not today's metadata.
Alembic 0007 adds nullable columns; no guessed migration values.

GET containers?q searches literal case-insensitive substrings across
title, summary, type, size, body/lid colours and stored-for note,
independently of placement rows. Existing item search stays separate.
Future universal search should combine container and item results without
fabricating stock. Filtering, recent choices, reusable visual presets,
photos and optional actual dimensions are future UI features.

## Quick-add UX direction

One screen: contents summary or title, optional location, save. Expand
physical appearance/custody details when helpful; itemization and label
printing are optional later actions. A QR-free box is selectable from
search/location lists and uses the same relocation operation. Show body
and lid colour separately (with text accessible to colour-blind users);
do not force standard brand/type lists. A photo of the outside could
help distinguish similar boxes, not infer hidden contents.

Legacy HA box_type is inventory/quick, not physical material. Preserve
that source field and map to the new cataloguing assessment only after
review; don't infer QR presence or complete contents from a legacy row.
Legacy number allocation/export rules unchanged. No production migration,
HA change or deployed routes in this slice.

## Modern Vue checkpoint

The separate local interface now implements quick-add and metadata edit
with optional expanded physical/custody/assessment fields, separate body
and lid colours, and optional QR. Initial location selection is available
on create; edits cannot change location/number. Explicit null clears a
field; unchanged fields omitted. No label printing, reusable presets or
photos yet. See VUE-DEV.md for retry/reconciliation rules.
