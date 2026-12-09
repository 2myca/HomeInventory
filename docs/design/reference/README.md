# BoxTrack visual references

Concept boards are the visual target for layout, colour, type and spacing.
They are NOT feature claims: offline sync, printer connectivity, UPC lookup,
audit and activity history must only appear when actually implemented.

| File | Screens | Governs |
|---|---|---|
| boxtrack-showcase.png | Desktop Find dashboard · Workspaces · Packing Box 42 · Item detail (tablet) · Print Label | App shell, sidebar, dashboard, packing, item detail, label printing |
| boxtrack-scan-place-find.png | Move a Box · Place Boxes Here · Shelf 3 · Locations tree (tablet) · Label preview | Scan/move/place flows, location tree, activity timeline, shelf detail |

## Decisions where the boards conflict
1. **Sidebar:** light (cream background, pale sage active pill) as in boxtrack-showcase.png.
   Ignore the dark forest sidebar in boxtrack-scan-place-find.png.
2. **Accent colours:** forest green = primary buttons and active chips;
   lime = scan/confirm actions only ("Keep scanning", "Place boxes here", "Print").
3. **Imagery:** decorative photos (hero, room gallery, generic card images) are allowed.
   Fabricated inventory data, counts or history are not.
4. Design tokens live in apps/web/src/tokens.css; that file wins over any hex value in older CSS.
