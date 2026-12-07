# BoxTrack visual and interaction direction — owner feedback 2026-12-07

The owner's two supplied concept boards, **BoxTrack — Scan. Place. Find.**
and **BoxTrack Inventory App Showcase**, are the visual target, not the
disposable proof-of-concept styling. The modern build was exercised on
the owner's Mac and the owner requested closer fidelity.

**2026-12-07 owner decision:** the revised interface still does not match
our original mockups. Continue functional development for now, return to
visual refinement later. This is a sequencing decision, not acceptance
of the current visual design. Do not describe it as final, and do not
let the current CSS become the design specification.

## Current design baseline

Warm ivory/off-white canvas and panels, near-black forest green text,
deep forest sidebar, lime active/primary accents, generous but compact
rounded panels, simple consistent line icons and a recognizable cube
BoxTrack brand. Desktop keeps navigation visible beside the content;
small screens use the same four working destinations in a compact
navigation row. Search is the central action with a wide rounded
search field. Storage workspace chip, clear content sections, explicit
contextual actions, approachable hierarchy and restrained typography.
Do not claim offline or sync readiness, show unavailable workspace
buttons, or present synthetic activity as real history.

This first styling pass uses a green gradient banner rather than the
photographic search hero, and a compact box grid and detail layout.
It is not a pixel-perfect reproduction, nor has the new styling been
visually verified on the owner's browser. Continue toward the supplied
boards, including photographic assets, actual location hierarchy/tree,
recent/resume cards from real history, details/contents/activity/location
tabs, small-screen task flows and label previews as the supporting data
and functionality become available. Do not hard-code fake recents,
unimplemented workspaces or photos in inventory records.

## Interaction feedback

- Box creation/general metadata edit does not ask if a physical QR label
  exists; omit qrStatus from the body and preserve existing stored status.
  Generating a QR code, printing it and confirming it physically attached
  are distinct actions. External-label association is a future reviewed
  workflow; no automatic labelled state.
- Persistent menu on Storage locations and Item catalogue; current
  destination visibly selected. Keep it visible but disable switching
  during an open write form (finish/cancel/review), so unresolved keys
  cannot be silently discarded.
- Say "Add items to box", "Move items", "Move box" and "Edit item details".
  Acquisition adds stock not already recorded; transfer conserves
  quantity. Editing shared item details uses existing catalogue version
  and does not modify stock. Quantity correction/disposal/placement
  metadata are separate future operations, not an implicit edit.
- Exact startup URL on its own line, no localhost alias or TLS bypass.

Keep existing legacy preview and API unchanged. Owner feedback on real
Mac browser precedes HA preview and remaining workflows.

## Preserve the original visual references for the later redesign

The supplied boards are visual concept images, not screenshots of the
running app. The original images were supplied in the owner's first Mac
feedback chat; they are not stored as image assets in this repository.
Use these notes to preserve intent, and reopen the actual boards for the
later visual fidelity pass rather than inventing a replacement design.

- **Inventory App Showcase**: warm off-white desktop, slim light sidebar
  with green active Find, wide photographic storage-room search hero and
  central rounded search field, compact workspace pills underneath;
  continuation cards with photos and three concise recent columns
  (locations, boxes, items). Workspace toggles are user choices. Tablet
  item detail has large real photo, thumbnail strip, capability chips,
  quantity/location/expiry/batch controls, contextual actions and tabs.
  Phone packing is camera-first with persistent active box, quick name/
  photo/UPC add, recent adds and keep-scanning action. Phone label screen
  has printer, size/orientation, real label preview and print action.
- **Scan. Place. Find.**: forest sidebar/lime selection on tablet, true
  location tree and right detail panel with Details/Contents/Activity/
  Location tabs. Phone relocation uses box-first and shelf-first scan
  sequences, large camera preview, step progress, destination breadcrumb,
  manual fallback and explicit confirmation. Shelf detail shows actual
  expected boxes and distinct physical confirmation vs last digital view;
  separate bulk placement and audit. Label previews have clear black QR,
  large box/shelf identifier and compact text, multiple media orientations.
- Both boards emphasize real imagery, information hierarchy, compact
  cards and task-first layouts, not a recolour of the disposable app.
  Use real available data; do not invent recents, photos, sync indicators,
  printer connectivity, or features merely to resemble the mockup.

The current forest/ivory/lime pass is a functional interim UI. Later
browser/device comparisons should assess layout, typography, photography,
information architecture and task flows against the boards, not merely
colour matching. Keep all currently working interactions and accessibility
when redesigning. Owner explicitly deferred the visual work for now.
