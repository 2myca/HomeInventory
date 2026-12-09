# Find dashboard redesign — PR #129 continuation

Checkpoint: 2026-12-09. This is the design-specific handoff for the
currently open draft PR, not a second development roadmap.
Read [RESUME.md](../RESUME.md), [STATUS.md](../STATUS.md),
[PLAYBOOK.md](../PLAYBOOK.md), [DECISIONS.md](../DECISIONS.md),
[UI-DESIGN.md](../UI-DESIGN.md) and [visual evidence](screenshots/README.md).
GitHub live state supersedes this checkpoint. Do not trust old chat memory.

## Latest continuation — 2026-12-09 (supersedes earlier asset counts)

Verified main e829252d1247c28e987d6e572246c90d937d053c and open, mergeable draft PR #129 at 59183c29b2c6c77f077aaf729061d71678e4329c. The branch was 31 commits ahead and two behind main; no merge conflict reported. All three CI workflows at this exact head completed successfully: Python 48352484509, Vue 48352484511, modern Mac runtime 48352484529. The actual reference PNG and all four screenshots were opened and reviewed, not generated UI concepts. [Current pre-gallery artifact](https://github.com/2myca/HomeInventory/actions/runs/48352484529/artifacts/16309065629). Desktop proportions closely follow the reference; only real Storage/More chips and fixture records are shown, without fake sync status. The mobile viewport and scrolled captures show fixed six-destination bottom navigation and the final card clear of the bar. Full-page mobile capture is supplementary. Axe reports zero automated A/AA violations and 15.03:1 white-text-to-opaque-halo contrast on both viewports. The outline remains heavier than the reference; visual text is legible in these captures, but gradient/photo contrast is still an incomplete axe rule, and full manual WCAG/physical-device keyboard, safe-area and modal acceptance are not claimed.

Recovered the supplied ZIP with matching outer SHA-256 and verified all 14 manifest entries. Six more standalone native room photographs were generated, visually selected and encoded: bedroom-1, bedroom-2, bedroom-3, ensuite, garage, office. All 15 prepared WebPs are 1536x1024 and individually <150000 bytes; the total is 2139270 bytes. Reject duplicate/unrelated bedroom renders and collage tiles; only laundry-room.webp remains missing. Repeated generation attempts did not produce a valid standalone laundry photo. Do not regenerate the accepted 15 or substitute enlarged old imagery. Exact gallery IDs and filenames checked against roomGallery.ts. No room assets or production source have been committed in this continuation.

The recovery package **boxtrack-pr129-gallery-checkpoint-15of16.zip** (3093452 bytes; SHA-256 04faf02d53debef58897195cea0753da88f26087b0afdbe4bca7557b37dca41c) contains the 15 exact room WebPs in repository paths, a per-file manifest (SHA-256, Git blob SHA-1, dimensions and bytes), and the genuine 59183c2 pre-gallery screenshots/audit under evidence/<commit>/, deliberately not final screenshot paths. It is external, not committed. Recover this package, generate only one standalone laundry-room photograph (native landscape 1536x1024, >=1200 wide, front-loading washer/dryer, warm neutral/wood/sage palette, no people, text, branding or collage), encode below 150000 bytes, then deliver one complete 16-image ZIP. The connector supports base64 create_blob but available local-file interfaces have not exposed exact raw WebP bytes to its code environment; image reads yielded opaque handles, not binary data. Do not put base64 into application source or use old imagery. If no binary bridge, owner extracts only the 16 room files into a clean checkout of find-dashboard-reference and commits/pushes once. Review new CI on the actual integrated head and obtain fresh screenshots and durable audit/evidence; the current package is not final.

Cold-session photo precedence remains bounded to already-authorized reads; no new API calls, contract changes or persistent photo cache. Do not start another slice, mark ready, merge, deploy, or change GroundCore while outstanding gates remain. Owner alone squash-merges.

## Previous verified repository state (historical)

- Repository: 2myca/HomeInventory.
- Main at handoff: e829252d1247c28e987d6e572246c90d937d053c; #128 already merged.
- Existing PR: https://github.com/2myca/HomeInventory/pull/129
  (draft, open); branch find-dashboard-reference, base main.
- Last verified green code commit: 2729e02c8e2bf3550bf47294865421ec29fb2da0.
- Python tests run 48349112569: success.
- Vue frontend run 48349112466: success.
- Modern Mac runtime smoke run 48349112671: success.
- Latest screenshot/audit ZIP:
  https://github.com/2myca/HomeInventory/actions/runs/48349112671/artifacts/16306767616
  (synthetic disposable fixture, expires 2027-03-09 unless retained).
- Handoff documentation commit is subsequent to the tested code; check
  current head and any new workflows. Do not imply tests ran on docs-only
  changes if workflow path filters skip them.

## Owner's approved task and constraints

Finish this one presentation-only PR in modern Vue local-shell
(apps/web/src). Read the actual
[showcase reference](reference/boxtrack-showcase.png), desktop panel top
centre; compare real renders directly, not prose or newly generated UI
mockups. Owner approved the visual direction and required persistent
bottom navigation on mobile, not a top row. Desktop/tablet retain the
sidebar above 700px. At 700px and below, brand/avatar at top; same six
task controls (Find, Locations, Pack, Labels, Items, Settings) fixed at
bottom with active/disabled states, safe-area and scroll padding. Native
modals must remain usable. Do not change routes, behavior, API requests,
permissions, data model, storage, legacy preview, or GroundCore. HA-local
first; do not deploy or migrate production. Keep one PR. Owner alone merges.

Original requirements (retain when completing):
1. One tokens.css source: bg #F7F4EE, surface #FFFFFF, surface-muted
   #F3F0E9, ink #1B2A1F, muted #66705F, line #E8E3D9, forest #1F4A2E,
   forest-hover #173A24, sage-active #E4ECCF, lime #C9ED61; radii 10/14/20px;
   card shadow 0 1px 2px rgba(40,35,20,.05), 0 4px 14px rgba(40,35,20,.06).
   Eliminate conflicting modern selectors and legacy style leakage;
   self-host Inter 400/500/600/700 WOFF2 and licence, no CDN.
2. No full-width top bar in authenticated desktop shell; sidebar
   cube/wordmark, avatar menu username/sign-out. LOCAL PREVIEW,
   CONNECTED TO, authenticated preview footer and recent-view note DEV only.
3. Photographic hero >=2400x900 WebP <250 KB; shelves/plants right,
   localized <=45% darkening behind white bold title; rounded ~56px
   white search, QR/barcode icon, desktop Cmd-K keycap.
4. One scrollable chip row without visible scrollbar; enabled and
   implemented workspaces only, icons, forest active, white inactive,
   single More opens settings. Never show unimplemented workspaces as live.
5. White continuation cards, soft shadow, rounded corners, ~38% image
   column (adapt on phones); custom record photo > selected room gallery
   > decorative fallback (packing open box, item neutral shelf, location
   storage shelf). Title 15px/600, subtitle 13px muted; filled packing
   pill and forest links for others. No fabricated inventory/count/history.
   Regenerate every room image at native width >=1200px.
6. White recent cards, leading icons/thumbnails ~28px, real labels,
   chevrons, dividers except last; View all beside continuation heading.
7. Real authenticated Playwright captures 1440x900 and 390x844; compare
   reference, preserve captures durably with PR; list deviations honestly.
   Retain focus-visible, accessible names and AA contrast; keep CI green.
   Update UI-DESIGN with tokens/reference and decorative-image distinction.

## Implemented and tested; avoid redoing

- Modern tokens, consolidated styling, Inter, chrome, hero, workspace
  icons/visibility, continuation/recent cards, mobile bottom navigation,
  and dev-only labels. The hero is a 2400x1093, 166928-byte WebP resampled
  from original 1858x846 owner artwork, not a native new generation.
  Existing decorative packing art is a crop from prior owner mockup.
  Do not misrepresent provenance. New native hero is optional only if
  needed to satisfy the original requirement; no gratuitous redesign.
- Main implementation: apps/web/src/tokens.css, localStyle.css,
  LocalApp.vue, components/LocalInventoryView.vue,
  components/LocalFindDashboard.vue, components/LocalIcon.vue,
  roomGallery.ts, findArtwork.ts, findArtwork.test.ts, LocalApp.test.ts,
  LocalLocationGallery.vue and associated media components;
  apps/web/modern.html; tools/visual/find-dashboard.mjs and package.json;
  .github/workflows/modern-mac-runtime.yml.
- Artwork cache is bounded (12 records per map), per authenticated
  component instance, in-memory only and revision-aware. It consumes
  existing authorized reads and invalidates stale/deleted associations.
  Actual custom photo wins, then explicitly selected gallery, then
  generic art. Item room is inferred only from a complete, single-room
  set of already-read stock matches. Do not infer a room from a partial
  page or title, or persist sensitive photos in browser storage. Recent
  list response lacks photo and room-selection metadata on a fresh
  session; full cold-start precedence is impossible without additional
  authorized metadata. Preserve the no-new-API constraint. Document
  this limitation for owner review rather than sneak in new requests.
- Pinned Playwright and axe-core execute against real local fixture.
  Ubuntu 24.04 avoids pinned browser incompatibility on newer runners.
  Axe is evaluated through Playwright; preserve application CSP.
  Browser runner tests keyboard disclosure/Escape/focus restoration,
  Inter loading, visible search/scan, one six-button nav, fixed mobile
  scroll behavior, desktop geometry, no horizontal overflow and hero
  text-to-halo ratio. Axe zero automated A/AA violations at both sizes;
  opaque ink halo 15.03:1. Axe flags gradient background for manual
  contrast assessment, not a certified full WCAG audit. Real-device
  iOS/Android keyboard, safe-area, scroll/modal behavior unverified.
- 2729e02 added rendered-component photo precedence regression and
  updated checkpoint; all three workflows subsequently passed.

## Critical external asset handoff (not yet committed)

The owner should attach `boxtrack-pr129-asset-handoff.zip` in the new
chat. This ZIP is 2229367 bytes; SHA-256:
`6ab1f71d00ddf1a17f78428a23266d3472266f8d7b95c293400e132bee107390`.
It contains HANDOFF-README.txt and HANDOFF-MANIFEST.json with per-file
checksums/dimensions, verified before handoff. There are 9 native
1536x1024 WebPs <150000 bytes and 4 genuine synthetic fixture screenshots
plus JSON audit from be3b1a1. It does NOT contain all 16 room assets and
is NOT committed to GitHub. Do not assume a previous chat sandbox link
is accessible. Ask for the attached ZIP only if it cannot be recovered
from current conversation or file library.

Existing gallery filenames/IDs are stable, all in
`apps/web/src/assets/rooms/`. Replace only exact named assets.
Prepared: living-room, primary-bedroom, bathroom, kitchen,
storage-room, basement, kids-room-1, kids-room-2, kids-room-3.
Missing: bedroom-1, bedroom-2, bedroom-3, ensuite, garage, office,
laundry-room. All names end in .webp. Do not generate a collage, UI
mockup or enlarge the old 384x256 room images and call them regenerated.
Generate seven separate realistic landscape room photos at native
1536x1024 (>=1200px width), consistent warm ivory/wood/sage palette,
natural light, no people, no captions, no branding; distinguish bedrooms
by furnishings and palette. Ensuite with double vanity/walk-in shower;
garage with workbench/shelves/tools/bins; office with desk/chair and
bookshelves; laundry with washer/dryer and storage. Avoid repetitive
children's bedrooms or generated screen renders. Inspect actual image
content before counting. Convert to WebP <=150000 bytes target without
upsampling. Preserve original image IDs, gallery ordering, selection,
privacy and database/API behavior.

Binary delivery: GitHub connector supports base64 blob creation, but
previous sessions lacked a working bridge from local generated binary
files to the connector. Recheck available capabilities; do not claim
upload success until fetching committed assets and validating dimensions.
If no bridge, prepare a single complete ZIP, containing the 16 files
and manifest with exact relative repo paths, for the owner to extract
onto a clean checkout of the existing branch and commit/push. Never
embed binary as base64 source code in the app or add a runtime decoder
just to bypass the tooling. No separate PR. Do not stage root handoff
metadata or unrelated files. Do not instruct owner to merge to main.
The partial ZIP's evidence is older than the latest green code; after
integration use current CI captures, not the old screenshots, for final
review.

## Completion procedure

1. Verify main, PR #129 state, actual branch SHA, open PRs, checks and
   failed job logs; inspect latest actual screenshot artifact and
   original reference. Resume existing branch; do not duplicate it.
2. Recover and validate nine assets from ZIP; generate remaining seven
   genuine room photos; commit all 16 exact files or provide complete
   ZIP and explicit owner push instructions if binary transfer blocked.
   Inspect actual committed assets and file dimensions; update provenance.
3. Re-run all three workflows on final code/assets. Verify actual
   job conclusions, capture latest fixture desktop/mobile/scrolled
   screenshots, compare at both sizes to reference. Do not substitute
   generated UI designs. Record any remaining visual differences.
4. Check manual photographic contrast; do not treat zero axe violations
   as full AA. Physical-device acceptance requires real devices;
   document exact owner testing if unavailable. Keep cold-session
   limitation explicit; do not expand scope without owner approval.
5. Commit final synthetic screenshots and audit under
   docs/design/screenshots/ or attach durably to existing PR; original
   reference already committed. Link exact evidence with tested commit,
   do not claim expiring artifact is permanent. Full-page mobile capture
   is supplementary since fixed tab bar may appear mid-image.
6. Update PR body, STATUS, UI-DESIGN and visual evidence notes as
   appropriate. Preserve required last line: Merge: squash and merge.
   Mark Ready for review only when required work and verified checks
   are complete, or owner explicitly accepts a stated remaining
   limitation. If there is a blocker, say exactly what is missing and
   actionable owner step, keep draft. Never self-merge, deploy or modify
   production/HA or GroundCore. Tell owner clearly when PR #129 is
   actually ready for review and squash merge.

After owner merges and actual main merge/CI is verified, resume normal
feature development from STATUS: purpose/expiry filtering in stock and
workspace views (Pantry/Make & Sell), then explicit consumption and
production lineage, with shared inventory and stock conservation.
