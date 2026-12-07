# BoxTrack visual and interaction direction — owner feedback 2026-12-07

The owner's two supplied concept boards, **BoxTrack — Scan. Place. Find.**
and **BoxTrack Inventory App Showcase**, are the visual target, not the
disposable proof-of-concept styling. The modern build was exercised on
the owner's Mac and the owner requested closer fidelity.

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
