# Modern BoxTrack control and device acceptance (#111, #75, #105)

Source audit after verified #123 (main 36e2bb9976c19b891ace4eb4c3721c7fa6d332b1).
The candidate adds shared keyboard safeguards and compact exact amount
fields. CI is not a real browser or camera acceptance result. All manual
checks below are **pending** until an owner records actual results.

## Source audit

| Control | Existing implementation |
| --- | --- |
| Fixed options | LocalChoiceButtons in box metadata, label media/orientation, packing/movement, location hierarchy, purchase and policy forms |
| Binary | Shared local-switch in workspace visibility and photo privacy |
| Integer quantity/duration | LocalNumberStepper, compact by current digit count |
| Exact facts | Date input; decimal amount and currency, barcode, serial/model stored as strings or appropriate calendar values |
| Created records | LocalRecordPicker in location/box, catalogue, scan-placement and stock workflows; contextual creation where valid |
| Photo library | Visual grid with title relevance search, actual server paging and explicit attach/save |
| Warranty | Definition editor exists; purchase association/chooser intentionally not implemented pending owner review |

Reviewed the 37 Vue SFCs under apps/web/src on the verified base:
no native select, radio, or number input remains. Source audit does
not certify layout, browser accessibility, all feature semantics or
future controls. Stock scope searches bounded batches, photo query
ranks rather than strictly filters, and no item-specific QR identity
exists yet.

## Safe preview setup

From the existing checkout, with Docker Desktop running:

    git switch main
    git pull --ff-only
    bash modern-dev.sh

Open the exact printed URL https://127.0.0.1:58443 and use the existing
owner login. Preserve the disposable data volume and dedicated CA;
trust only the local CA per MODERN-MAC.md. Do not delete the state,
reset data, expose LAN ports, disable TLS validation, connect HA data,
or run production migration. If git reports a dirty checkout or
divergence, stop and review rather than discarding changes.

Record commit, browser/version, viewport/device, result and synthetic
reproduction steps. Use invented records only, not private household
photos, credentials, real receipts, or personally identifying inventory.

## Desktop and responsive acceptance

Check desktop at approximately 1440×900, tablet 768×1024, phone
390×844 and narrow 320px width; portrait and landscape as appropriate.
Browser devtools viewport simulation is useful for layout only.

- [ ] Navigation remains visible; item, box, room and settings deep
  links reload exact authorized identity; cancel/back does not write.
- [ ] In each box, location, catalogue and stock selector, type then
  directly choose a record; select beyond the first server page;
  duplicate names include distinguishing context. No second select.
- [ ] Keyboard arrows, Enter, Escape, Tab; when asynchronous choices
  change, Enter never chooses a replacement row by old index. Test
  touch, scroll and focus visibility; Escape closes picker before modal.
- [ ] Create new room/box/catalogue definition from the relevant
  selector; cancel/review/return retains parent draft; separate save
  is necessary to add or move inventory. No implicit mutation.
- [ ] Compact +/- quantities and warranty terms accept typing and
  enforce bounds; exact amount/currency retain their entered values
  (no invented default). Static choices wrap with visible selected
  state, not-assessed distinct from unknown. Switch states are clear.
- [ ] Quick Pack existing-stock source: duplicate product in several
  locations; search by name/box/location, page and select exact stock.
  Exclude destination, no automatic selection after box scan, move
  only selected quantity and check total inventory unchanged. Test
  successful undo and review on stale operation using synthetic stock.
- [ ] Photo library: Garage ranks Garage first; search Kitchen, clear
  to restore priority, page results, choose without attaching until
  explicit Save image/Attach selected photo. Private not selectable
  as shared room hero; private upload remains private. Existing
  images reusable across kinds and replacement preserves visibility.
- [ ] Exact-unit page: two placements of one product; box and Find
  links land on correct placement. Quantity-one serial/purchase
  facts visible; explicit identify-one on grouped stock retains
  total quantity and location, does not duplicate metadata; zero
  stock cannot be tracked as an individual. Direct reload/back.
- [ ] Label size/orientation show button choices; QR identity stays
  constant; print only on explicit action. Test actual media size
  with ruler/driver separately, do not infer print/attach status.
- [ ] No horizontal page overflow, clipped controls, hidden action
  footer or unreachable choices on compact viewports. Confirm actual
  visual fidelity against owner's original mockups separately.

## Physical scanning acceptance

Use actual Mac browser and, only when a separate trusted HTTPS
environment has been reviewed, physical iOS Safari and Android Chrome.
The current Mac preview listens only on 127.0.0.1 and its certificate
is valid for that IP. A phone cannot reach it over Wi-Fi; do not
publish the preview, tunnel it or bypass HTTPS as a workaround.
Record unavailable devices as not tested rather than passed.

- [ ] Camera permission granted, denied and retried; rear camera on
  mobile; manual input available after denial and without camera.
- [ ] Real UPC-A, EAN-13 and numeric Code 128 in product-enabled Find
  and packing, also tilted and from further away; typed BoxTrack
  box/location QR.
- [ ] A real UPC-A or EAN-13 held too far away shows "Move closer" and
  accepts nothing; bringing it closer reads the right code (#234).
- [ ] Real UPC-E and EAN-8 (8 digits): the camera shows "Short barcode:
  type it in instead." and accepts nothing; typing the digits works (#234).
- [ ] Verify correct code with leading zeros and checksum on actual labels.
- [ ] UPC-A vs zero-prefixed EAN-13 ambiguity: camera currently
  prefers UPC-A; manually stored 13-digit leading-zero equivalent may
  need exact manual entry. Verify existing stored text is never
  rewritten or automatically aliased. Report mismatch as a limitation.
- [ ] Known unique product selects definition, duplicates present
  explicit choices, unknown code prefills deliberate New item only.
  No external product lookup or stock write from scan alone.
- [ ] Box QR narrows Quick Pack to actual box stock; subsequent
  product scan retains box scope; invalid/foreign labels, arbitrary
  URLs and product codes in typed label-only contexts do not navigate
  or mutate data. Move/save remains separate.
- [ ] Cancel, result, page hide and navigation stop camera tracks.
  Browser network inspection: same-origin WASM/assets, authorized
  lookup of decoded identifier only, no camera image/audio upload.
- [ ] Test scan/print loop with real BoxTrack label and physical
  printer. Manual fallback always works. No implied label attachment.

## Review gates

Keep #111, #75 and #105 open until actual acceptance evidence is recorded.
CI validates code and real isolated Linux runtime, not owner devices.
Warranty purchase association remains a distinct approval gate:
see WARRANTY-POLICY-ASSOCIATION.md. Do not add an inert selector,
infer historical eligibility, or apply a new migration without review.


## 2026-12-10 — Integrated measured browser transactions

#158 owner squash-merged at c9c644f; Python, Vue, existing modern Mac
smoke and isolated measured Mac acceptance passed on final head 3954e51.
The explicit synthetic measured preview is available for owner Mac tests.
Extended the existing trusted-TLS Chromium acceptance after the HTTP
smoke: select actual source placements and destination through visible
controls, preserve exact volume through mL/L conversion, review with
no writes, complete mixed g/mL/count production, verify exact receipt
payload and producer URL, then use a 390px viewport for fractional
consumption (reject overdraft) and a partial transfer. Independently
read actual canonical stock and immutable historical event; verify only
expected domain writes and no v1 fallback. No runtime/contract changes.
CI pending. Physical devices, backup/restore and old writer exclusion
remain separate gates; no production activation.
