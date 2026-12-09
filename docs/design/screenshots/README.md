# Find visual verification

## Integrated evidence — tested application `f96e5260428cec2c558e2c5194dae83d3c8f056b`

Integrated application revision `f96e5260428cec2c558e2c5194dae83d3c8f056b`: [Python](https://github.com/2myca/HomeInventory/actions/runs/48363142395), [Vue](https://github.com/2myca/HomeInventory/actions/runs/48363142193) and [modern Mac runtime](https://github.com/2myca/HomeInventory/actions/runs/48363142945) all completed successfully. Job steps confirm Python inventory/migration/API tests, Vue generated types/typecheck/component tests/both builds and ARM/x64 real local runtime smoke; x64 alone executed and uploaded authenticated visual captures. Existing component tests cover QR modal cancel and focus restoration, explicit camera start, and custom/room/decorative photo precedence. These are component tests, not physical-device/browser-modal interaction tests.

Downloaded genuine synthetic-fixture artifact [16313653401](https://github.com/2myca/HomeInventory/actions/runs/48363142945/artifacts/16313653401), verified archive SHA-256 `878506eb60853e420bb6d9bc91ebe27c42194037f2b78f656c290c96120cc20f`, and compared all four captures against the repository showcase PNG (matching Git blob `ce803f3a204f534298334127c54afcb12563acf8`). Desktop 1440x900: proportionate sidebar, brand, 212px photographic hero, wide search, real workspace chips, three continuation/recent columns. Mobile 390x844 and scrolled 390x844: compact header, stacked cards, persistent bottom six-tab navigation, clear last card, no horizontal overflow; full-page 390x1474 capture places the fixed bar at its initial viewport position, not a layout defect. The mobile placeholder is clipped inside the search field. Only Storage/More and actual authorized fixture data are shown; no invented workspace, offline/sync badge or record imagery. The integrated storage-room photograph is visible. Hero outline is heavier than the mockup but visibly legible. No further wholesale redesign indicated.

Fresh audit: zero automated WCAG 2.0/2.1 A/AA violations in each viewport, 15.026:1 computed white text-to-opaque-halo contrast (2px stroke, stroke paint order). Both retain the incomplete color-contrast rule for h1 and subtitle on gradient/photo. Manual visual inspection finds visible separation on both tested backgrounds; not a complete WCAG conformance audit. Runtime checks verified keyboard account disclosure, Escape and focus restoration, visible account focus, accessible search/scan names, single nav landmark, active state and scroll/clearance. Full keyboard traversal and real browser scanner modal interaction are not established by the screenshot runner; no physical iOS/Android test performed.

Owner decision still required: explicitly accept deferring cold-session photograph precedence (generic artwork until existing authorized reads supply metadata; no new requests or persistent cache) or approve a separate functional scope. Also explicitly accept deferring outstanding manual/physical-device accessibility checks, or complete them: on iOS Safari and Android Chrome with the disposable fixture, confirm safe area and bottom tabs in portrait/landscape; focus search, type, dismiss keyboard and confirm no covered controls or jump; open scanner, check manual field and camera permission/cancel, focus return and dialog above navigation; keyboard Tab/Shift+Tab navigation and visible focus, Escape dismissal; check text legibility with device font scaling. Automated checks alone do not satisfy these limitations. Owner approval of visual direction is not acceptance of these deferrals.

Keep PR #129 draft until explicit owner decisions and any remaining gates are satisfied. The evidence-only follow-up commit does not change application source, API calls, permissions, data, gallery IDs, legacy preview, HA or GroundCore. No production deployment/migration. Owner alone squash-merges.

Exact original files (Git blob SHA-1 validated against downloaded bytes before tree creation):

- [find-accessibility.json](f96e526/find-accessibility.json) — `d1e1c37269e4b6c76fc14caf493a9b7a2ad430fe`
- [find-desktop.png](f96e526/find-desktop.png) — `713fbaad0ace78c10a80056ff897badf1d2ccbc6`
- [find-mobile-full.png](f96e526/find-mobile-full.png) — `fdcc95f283614f50f0bea95380a244329efac1aa`
- [find-mobile-scrolled.png](f96e526/find-mobile-scrolled.png) — `657e0ee83f71c4f5ff5255a78d7a24abc8e748dc`
- [find-mobile.png](f96e526/find-mobile.png) — `875bf7cefbee124fae2aaaf1b2834fa844a64904`

The subsequent documentation/evidence commit is distinct from the tested application revision. Historical captures below are not final evidence.


Compare the actual screenshots against the desktop screen at the top centre of
[BoxTrack Inventory App Showcase](../reference/boxtrack-showcase.png).
Use only the disposable modern local development fixture; never use an HA
production installation or commit screenshots containing real personal inventory.

From the repository root, with the local fixture running:

```sh
npm install --prefix tools/visual
npm exec --prefix tools/visual -- playwright install chromium
read -rs BOXTRACK_VISUAL_PASSWORD
export BOXTRACK_VISUAL_PASSWORD
npm --prefix tools/visual run find
unset BOXTRACK_VISUAL_PASSWORD
```

The runner defaults to https://127.0.0.1:58443 and username owner.
Override using BOXTRACK_VISUAL_URL (loopback only) and
BOXTRACK_VISUAL_USERNAME. It uses real fixture authentication, reads the
existing dashboard state, and makes no inventory edits or fake recent records.
In disposable CI only, BOXTRACK_VISUAL_EXERCISE_FIXTURE=1 opens existing
synthetic locations, items and boxes and starts a packing session without
adding stock. This exercises actual persisted recents before capture.
It saves find-desktop.png (1440×900), find-mobile.png (390×844), and
find-mobile-full.png (full-page mobile review).

CI captures screenshots on Ubuntu 24.04 and uploads them with the reference
as the `find-dashboard-screenshots` artifact. The populated capture at c803c6d passed all three workflows and was reviewed
at both sizes against the original (run 48330465129, artifact 16298726391).
Desktop proportions are close: hero 212px high, search approximately 78%
of the hero width, with three horizontal continuation and recent columns.
Only the implemented Storage workspace is shown plus More; no fake sync
or inventory data is added. Mobile uses stacked cards and horizontal
navigation; the follow-up puts the avatar beside the brand, widens card
artwork and strengthens the localized photographic text halo. The runner
now also checks keyboard account disclosure, Escape/focus restoration and
search/scan accessible names. The c21cf57 capture (run 48332740422, artifact 16300521998) was reviewed
at both sizes: the avatar is aligned with the wordmark, the cards have
more usable mobile imagery, and all three workflows passed. The remaining
visual follow-up softens the heavy text outline and uses a separate
neutral-shelf crop for the generic item instead of repeating storage-room
artwork. The runner now saves an axe-core WCAG 2.0/2.1 A/AA report for each
viewport and fails on automated violations; incomplete rules, photographic
contrast and other manual accessibility checks are not a full AA sign-off.
The workflow retains synthetic visual evidence for 90 days, including
failed audits. This is not a permanent screenshot attachment.

The b1574b4 capture (run 48338195675, artifact 16302681015) passed both
viewports with zero automated axe violations; manual checks identified
generic-div ARIA labels and hero photographic contrast. The owner
requested persistent bottom navigation on phones. The follow-up moves
the existing six task controls, without duplication, into a safe-area-aware
fixed bottom bar at <=700px, reserves scroll space, fixes the generic-div
ARIA labels, and tests navigation geometry, scroll persistence and the
unobscured dashboard end. Desktop navigation remains in the sidebar.
The f3aa2a0 capture (run 48339095536, artifact 16303131094) passed all
three workflows and was visually reviewed. The mobile header is compact
and the six tab buttons are persistent at the viewport bottom. The desktop
sidebar and card layout are unchanged. Axe found zero violations on either
viewport; generic-div ARIA labels are resolved, leaving the photographic
text contrast check. The follow-up supplies an opaque 2px dark text stroke
(painted under the fill, leaving a 1px exterior halo), tests the computed
halo/text contrast at 4.5:1 or greater, enables modern-only viewport-fit
cover with matching top/side/bottom inset padding, and records a scrolled
mobile viewport screenshot. The full-page image is supplementary: a fixed
tab bar can appear mid-image in a full-page capture. Real-device and manual
visual acceptance remain required; the computed halo check complements axe
rather than certifying every UI state as WCAG compliant.

## Reviewed acceptance evidence

The final visual implementation at be3b1a1 passed all three workflows
(run 48339983917, artifact 16302133655). The exact synthetic fixture
screenshots include desktop 1440x900, mobile 390x844, mobile scrolled
390x844, a supplementary full-page mobile capture and the JSON audit.
Both viewports reported zero automated axe violations. The computed white
text / opaque ink halo contrast was 15.03:1; axe still reports its manual
gradient-background check. Real-device and full manual WCAG acceptance
remain separate. Use the exact artifact rather than generated mockups.
For durable evidence, retain these files under this directory when the
binary handoff is available; do not add real household screenshots.

## Decorative image provenance

`find-storage.webp` was exported from the original owner-provided generated
storage-nook image (1858×846), resampled with Lanczos to 2400×1093, WebP
166,928 bytes. This replaces the earlier 600×273 derivative. `find-packing.webp`
is a decorative crop of the open-box scene in the owner's earlier BoxTrack
Dashboard with QR Scanner mockup; resampled to 552×488. Neither image is
associated with a real inventory record. Existing room gallery imagery remains
low resolution and requires a genuine new high-resolution generation pass.

## Handoff checkpoint — 2026-12-09

All three workflows passed on 2729e02c8e2bf3550bf47294865421ec29fb2da0,
including the rendered photo precedence regression. Latest fixture artifact:
[run 48349112671 / artifact 16306767616](https://github.com/2myca/HomeInventory/actions/runs/48349112671/artifacts/16306767616).
The earlier asset ZIP contains be3b1a1 screenshots; these are genuine but
must not be described as final after the gallery changes. See
[Find redesign handoff](../FIND-DASHBOARD-HANDOFF.md) for exact asset recovery,
constraints, acceptance criteria and outstanding work.

## Latest pre-gallery review — 59183c2

[Run 48352484529 / artifact 16309065629](https://github.com/2myca/HomeInventory/actions/runs/48352484529/artifacts/16309065629) at 59183c29b2c6c77f077aaf729061d71678e4329c was retrieved and all four real captures reviewed alongside the repository reference. All three workflows succeeded. The fixed navigation remains at the bottom on the viewport and scrolled capture; last Recent items card is clear of it. Full-page capture places the fixed bar mid-image, as expected. Zero automated A/AA violations, computed 15.03:1 halo contrast; manual gradient contrast and physical-device testing remain open. These are **pre-gallery** screenshots; do not treat them as final. Fifteen validated room replacements remain external; laundry-room is missing. Recover the updated external package documented in the design handoff. After integration retain fresh evidence, never real inventory.

## Complete gallery integration — 2026-12-09

The 16 room replacements are now in the PR branch (all native 1536x1024 WebP, each <150000 bytes, exact Git blobs verified). Earlier screenshot links above remain historical pre-gallery evidence. CI on the integrated revision, fresh actual screenshot review, durable capture retention and manual acceptance are outstanding. The binary transfer blocker is resolved: export a local CSV of ordered base64 chunks, read exact line ranges from the conversation file, create binary Git blobs, compare returned SHA-1 to local Git blob hashes, and reference those verified blobs in a tree. Never store the transport CSV in the repository. Use synthetic fixture evidence only.
