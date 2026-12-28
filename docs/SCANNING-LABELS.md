# BoxTrack — Scanning, QR Locations & Labels

## One scanner, typed identifiers

- Manufacturer UPC-A/UPC-E/EAN/GTIN and supported GS1 2D codes identify a product; UPC alone does **not** identify a unique purchased unit or its expiry.
- BoxTrack QR codes identify a stable box/item/location resource. Never embed mutable box path, direct HA ingress token, shared secret or unrestricted inventory payload.
- Support camera scanner, hardware/Bluetooth keyboard scanner, and manual entry; ensure web fallback on unsupported cameras or insecure contexts during legacy HA operation.
- Resolve codes through authenticated/authorized API calls. QR codes are pointers, not proof of entitlement.

## Two valid relocation sequences

1. Scan Box 42 -> scan Shelf 3 -> preview breadcrumb -> confirm movement.
2. Scan Shelf 3 -> scan Box 42, Box 37, Box 19 -> Done. Destination remains selected; each box receives its own movement/confirmation event.
3. If one QR is missing, select the item or location in the interface. Allow a free-text sublocation such as "behind decorations."
4. A location QR scan by itself opens **expected contents** and last physical confirmations. No scan magically proves all boxes are present.
5. Audit mode: scan a shelf, then its actual boxes; mark confirmed vs missing/not yet checked; provide timestamps/actor information.
6. Log `scan`, `digital_open`, `physical_confirm`, `move`, `contents_changed` as distinct events. Scanning may optionally facilitate confirmation but not silently conflate those events.

## QR hierarchy

Property -> room/locker -> shelving unit -> shelf -> bin/box -> contained asset/stock. Each addressable location gets an immutable opaque ID, optionally printed on a QR label. Renaming or moving a shelf/box must not invalidate its QR.

## Niimbot B1

Current legacy code: `box-inventory-tracker/app/static/js/labels.js`. Defined sizes: 50x30, 40x30, 40x40, 50x50, 40x60, 40x70, 50x70, 50x80 mm. Support landscape/portrait where media dimensions and printer behavior permit. Save model, roll dimensions and template defaults.

**Box label:** large box number, human-readable title, English contents summary, optional current location, scannable QR.
**Shelf label:** prominent shelf identifier, shelving unit/room path, scannable QR.
**Other labels:** food prep/use-by, craft material and batch, sellable stock SKU, durable asset ID.

Text summary is a snapshot; scanning opens live contents. Reprint can be offered when actual contents change. Auto-summarize from item names/categories, but keep summaries editable and fit to available space. QR quiet zone and contrast take priority over longer text. Actual print templates must be tested on the physical B1 for each roll/orientation.

## Printing adapters

Decouple SVG/PDF label rendering from output: browser/system print first, B1 adapter for supported native/Bluetooth transport later. Validate B1 communication on actual iOS/Android hardware before assuming direct printing works.

## Offline

Use local signed-in cache of authorized inventory and pending scan/move events; mark "pending sync" distinctly from server-confirmed changes. Idempotency keys and per-record versions prevent duplicate moves; conflict if two devices place the same box differently while disconnected. See [OFFLINE.md](OFFLINE.md).

The draft.7 relocation use case supports the server-side confirmed move
for either scan order. Scanner/QR resolution, preview, confirmation and
activity history are still pending. See [CONTAINER-RELOCATION.md](CONTAINER-RELOCATION.md).

QR labels are optional. Search or select descriptive boxes by summary,
physical appearance, stored-for note or location; the same opaque box
identity and relocation operation apply without a QR. See
[DESCRIPTIVE-CONTAINERS.md](DESCRIPTIVE-CONTAINERS.md).

Internal physical confirmation and activity are now implemented; see
[INVENTORY-ACTIVITY.md](INVENTORY-ACTIVITY.md). A confirmation is a distinct
versioned sighting, not a contents audit. Scans, digital opens, QR resolution,
public confirmation endpoints and offline observation time remain future work.

## Local explicit confirmation checkpoint (draft.5)

The modern local app now supports manual sighting confirmation and last
physically confirmed status, including unlabelled boxes. No QR or camera
required. Relocation is separate; viewing or scanning alone is not a
sighting. Next define typed stable QR payload and authenticated lookup,
then real label rendering and two-order scan workflows. No printing or
external label association implemented by confirmation.


## Local stable QR foundation — draft.6

Canonical ASCII format:
`boxtrack:v1:<group UUIDv7>:<container|location>:<resource UUIDv7>`.
The household is included because domain IDs are composite-scoped;
a copied code from a different household must not resolve even if the
same resource UUID exists locally. All UUIDs lowercase canonical
RFC-variant v7, fixed grammar, no whitespace, maximum 100 chars.
Version 1 identifies only boxes and locations. Never treat a label as
authentication, a URL, a redirect or a mutable name. Preserve IDs
across migration to keep these labels valid; moving to a new household
would need a separately reviewed mapping/relabel policy.

GET /groups/{groupId}/labels/resolve?code=... returns typed container
or location record only after live session/household checks. Malformed,
unknown versions/kinds, duplicate or extra parameters 400; missing
or foreign 404; unauthenticated 401. No raw code reflected in errors,
no scan/view event, no relocation, physical confirmation or label
status mutation. No legacy/UPC lookup or arbitrary URL traversal.

Modern preview uses pinned qrcode 1.5.4 with type definitions 1.5.5.
Actual encoded modules rendered as SVG, black on white, error correction
M, four-module quiet zone, readable box number/title/summary or location
name/path. Manual/keyboard code entry resolves to current record; box
open is explicit, location displays path. No camera or printing claimed.
Preview is not calibrated media output; next implement physical dimensions,
orientation, browser/system print, then verify printed B1 rolls and
camera workflows. Generating a preview never marks physical QR attached.


## Local physical label preview and system printing — 2026-12-07

The modern local UI offers all eight existing media sizes and portrait or
landscape orientation (default 50x30 landscape, per-preview only).
The layout uses millimetres, 1 mm outer padding and a QR module target of
at least 0.4 mm including the existing four-module quiet zone. QR identity
does not change with media. Text is bounded and may clip; scanning opens
live details. The print action copies only the selected label DOM into
a blank same-origin print window, with explicit CSS page size and zero
margins. It does not record print success or physical attachment. No
new API, schema, direct Bluetooth adapter or saved preferences.

Select the corresponding media in the system driver, actual size (100%),
no margins and no headers/footers. Browser/driver support for custom
page sizes varies. Test physical B1 media and orientation with a ruler
and scanner before relying on the output; CI does not certify printing.
Close the print window after use. Camera scanner and explicit two-order
placement remain next, with manual entry retained.


## Local camera lookup — 2026-12-07

Explicit Scan with camera uses HTTPS getUserMedia, rear-camera preference
and pinned jsQR 1.4.0 (Apache-2.0) for local QR decoding. No audio,
frame uploads, recording or telemetry. Frames are downscaled to at most
960 pixels on the long edge and decoded sequentially every 150 ms.
Only canonical BoxTrack codes are accepted; external URLs/UPCs are
ignored, never navigated to. One valid scan stops all tracks before
using the existing authenticated read-only resolution. Closing lookup,
manual submission, page hiding, navigation/unmount and cancellation
stop capture; late permission or decode results are discarded. Manual
and keyboard entry remain available. Camera permission and actual
Safari/iOS/Android/desktop hardware acceptance are still required.
No new routes, writes, scan history or implicit confirmation.

## Local explicit placement — 2026-12-07

Box-first and location-first use the same authenticated typed lookup and
existing relocation form. Manual location selection and paginated box
search are available. Preview source and destination breadcrumb before
explicit Move box. Location-first retains destination after a successful
move; each box requires its own confirmation and receipt. Same-location
selection is not a move or sighting. The existing movement form retains
its exact version/key for uncertain retry; conflict/review exits to fresh
inventory. No automatic physical confirmation, scan events, bulk atomic
move, offline queue or new API. Physical device acceptance pending.


## 2026-12-08 — Shared product barcode software decoder (#75)

Owner moved #75 forward. Candidate zxing-wasm 3.1.8 from the active
ZXing-C++ WASM wrapper, not the older JavaScript port. barcode-detector
uses the same reader plus a browser API shim; direct reader avoids that
extra abstraction and allows our existing camera lifecycle. Keep jsQR
for typed BoxTrack QR; lazy reader for product-enabled contexts only.
The wrapper is MIT, upstream ZXing-C++ Apache-2.0 (writer uses Zint,
BSD-3-Clause). Use matching local Vite WASM asset, never CDN. Native
BarcodeDetector optional fallback on initialization failure. UPC-A/E,
EAN-8/13 checksum, numeric Code128; preserve decoder text/leading zeros
and exact stored lookup. UPC-A vs zero-prefixed EAN-13 may be reported
by a decoder in a different valid symbology; no automatic alias or
catalogue mutation. Unknown codes explicit creation only; arbitrary
QR URLs/text ignored. Existing typed box/location contexts reject
product codes, because UPC does not identify a unique box or location.
No outbound product lookup. Real encoded pixel tests, CI dependency/
lock evidence, same-origin build and actual iOS/Android/Desktop
camera acceptance required. Local npm DNS EAI_AGAIN; no fabricated
package lock. No schema, API, hosted or deployment changes.


## #119 CI correction — 2026-12-08

Initial head 98c052112bfac72c1051820dc56e363b23ba14b3: Mac runtime
passed; Vue dependency install, generated lock and typecheck passed,
151/156 tests passed, five encoded-symbol tests returned null. Verified
upstream tag v3.1.8: writer.symbol is one-channel luminance, not RGBA;
reader expects width * height * 4. Rasterize actual symbol modules
with quiet zones/scale/bar height; assert rendered PNG and RGBA decode,
reject malformed buffers instead of masking decoder errors. ZXing-C++
normalizes UPC-E to GTIN-13; validate extra.UPCE against expanded GTIN.
Camera-only policy prefers 12-digit UPC-A for indistinguishable zero-
prefixed EAN-13; no other leading zero removal, alias lookup or stored
barcode mutation. Manual exact entry remains. Initial CI lock artifact
16242437918 downloaded and SHA256 verified; resolved MIT zxing-wasm
3.1.8 and @types/emscripten 1.41.6. Local registry still EAI_AGAIN.
Replacement CI pending; full lock remains CI artifact, not committed.
Real browser/device acceptance remains outstanding. No server decoding,
API/schema, HA deployment or GroundCore changes.


## Short barcodes and the camera — 2026-12-27 (#234)

The camera accepts UPC-A, EAN-13 and numeric Code 128. It recognizes UPC-E
and EAN-8 but refuses them and shows "Short barcode: type it in instead.",
because part of a tilted or cut EAN-13 can read as either one. Typed and
keyboard-scanner entry accept all of them. This replaces the camera support
for UPC-E and EAN-8 described above.

A product code also needs two matching readings, and a UPC-A or EAN-13 must
be at least 2.2 px per module (207 px) wide in the decoded picture. Smaller
ones show "Move closer". Comb QR labels still need one reading. See the 2026-12-27 entry in
[DECISIONS.md](DECISIONS.md) for the experiment.


## Owner camera acceptance after #123

See [UI-ACCEPTANCE.md](UI-ACCEPTANCE.md) for real UPC-A/E, EAN-8/13,
numeric Code 128, typed QR, leading zero and manual-fallback checks.
CI encoded pixel fixtures and runtime smoke do not establish camera
acceptance. The Mac preview is loopback-only; phone hardware testing
requires separately reviewed trusted HTTPS access, not a TLS bypass.
