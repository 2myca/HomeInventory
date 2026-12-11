# Unified media library

Owner direction, 2026-12-08: one logical library, no four-photo database limit,
no per-household copies of global photos, no item/room/box media silos.
Category is descriptive origin, never a permission or reuse constraint.

## Visibility

- System: stored once per installation/service; visible to authorized app
  users regardless of household. Only explicitly authorized system
  administrators may add/manage these assets. A household owner or admin
  is not automatically a system administrator. Global records use the
  reserved all-zero UUID scope, which is not a valid household ID.
  Bundled artwork is a global metadata reference to one bundled asset;
  future admin uploads are global JPEGs with thumbnails, not copies
  created for every household. No ordinary upload can set system scope.
- Household: default for ordinary uploads from a household member,
  accessible to currently authorized members of that household only.
  Reuse from another ordinary resource is a link, not another upload.
- Private: owner-only by default. Explicit private uploads on ordinary
  items, rooms or boxes are supported. Private association changes do
  not increment the shared resource version or appear in ordinary
  activity. Other members cannot infer the image from counts, titles,
  thumbnails, legacy endpoints or direct ID fetches. Private images
  cannot be used as a shared room hero. Replacement preserves privacy.

## Restricted resources: mandatory future gate

Presents/gifts and personal/private inventory must enforce their own
resource visibility before media operations. When uploaded from a
restricted record, effective media visibility must inherit that
restriction automatically; it must not default to household or become
discoverable through unrelated ordinary inventory or library views.
The intersection of resource policy and asset policy governs access.
Any authorized collaborator must have the actual applicable grant;
household administrator status alone must not bypass gift privacy.
Do not allow a private asset to be attached in a way that widens
visibility. Publishing to household/system requires a distinct,
explicit, separately authorized operation; never an ordinary edit.
Revocation must apply to lists/counts, thumbnail and full-image reads,
direct IDs, history, exports, caches and search. Do not implement a
generic gift/personal target using only ordinary inventory permissions.
See PRESENTS.md. Those restricted resource APIs and collaborator ACLs
are not mounted in this slice.

## Implementation and compatibility

Local draft.16, shared additive Alembic 0015. Global/household/private
media live in one media_assets table. Visibility and origin category
are independent. Media links use actual item/location/box foreign keys,
a globally unique image ID, and a composite asset/audience FK preventing
a private association being stored as public. Per-audience positions
are independent. PostgreSQL forced RLS restricts household and private
rows to scoped transactions and has a read-only global policy. MariaDB
uses explicit authorization and visibility predicates in every query.
No fixed count; four thumbnails are visual layout only. Paginate
metadata and thumbnails; load full JPEG only for the selected image.
One picker includes all visible entries, ranked by exact title and
room-type relevance (e.g. Garage, Bedroom); no automatic selection.

Migration copies prior normalized location/item bytes and links; old
source bytes are retained for verified migration/rollback. Built-in
location choices link to the seeded system IDs. Earlier slot/location
JPEG endpoints remain transitional compatibility projections and do
not expose owner-private or bundled artwork as JPEG. New clients use
shared media APIs. Removing a link does not delete the asset or its
other uses. Permanent deletion, retention, orphan cleanup and old
archival storage removal require separate policy and review. No
production migration is authorized.

## Outstanding gates

- Actual CI on this revision: both database engines, HTTP, Vue and
  migration/runtime checks; real-browser/device visual acceptance.
- Explicit trusted system-admin authorization and management UI/API.
  Existing global rows are seeded; household users cannot upload global
  assets. Do not infer platform admin from local household ownership.
- Inherited restricted-resource ACLs and adversarial cross-account tests
  before gifts/personal-item targets, collaborator sharing, or publishing.
- Persistent primary/reorder, HEIC, physical-device photo acceptance, legacy HA
  photo archive import and backup/retention behavior.
- Resume fast packing after ordinary shared-media review; no arbitrary
  photo-count setting unless a future product requirement establishes one.

## 2026-12-08 — Native phone capture and bounded local photo preparation

Ordinary media upload/replace, the shared room hero and quick packing's
existing media gallery offer separate JPEG/PNG file selection and native
camera input (`capture="environment"`, a browser hint, not guaranteed
hardware access). No camera stream or new permission request beyond the
native file chooser. Explicit Upload/Replace remains necessary; capture
alone does not write inventory or media. Input accepts at most 25 MiB.
Use browser decoding with source orientation, check decoded dimensions
<=60 MP, preserve aspect ratio without upscaling and render a fresh
white canvas within 1280px. Encode JPEG at bounded quality attempts
until <=1 MiB, then base64 the prepared still image; do not send original
file bytes or source metadata. Release the bitmap/object URL and canvas.
Decoder memory may be allocated before dimension validation. A missing
or failing decoder/encoder or unsupported format reports a retryable
local error, not an uncertain write. File choice is retained during
preparation failure. Existing server limits (1 MiB, 12 MP, single frame)
and independent JPEG normalization remain authoritative. Existing
resource versions, permission checks, private/household selection and
shared-room restriction remain unchanged; no schema or API change.
No HEIC decoder, animation support, external converter, automatic
stock action or production data change. Physical iOS/Android camera
selection, format, EXIF orientation, memory behavior and accessibility
require real-device acceptance. Vue regressions use mocked browser
primitives; no real-device test or local CI result claimed.

## 2026-12-09 — Cold-session Find photograph precedence (#130, local draft.36)

Read-only GET /groups/{groupId}/find-artwork derives bounded targets from
the authenticated account's current recents (three items, one location)
and active packing box. Uses the shared media visibility predicates,
explicit household/owner audience, existing PostgreSQL RLS setting,
ranked per-kind thumbnail queries (not per-card gallery requests), no
full images or arbitrary caller-selected IDs. A box's actual room or
a recent item's complete positive stock in a single known effective
room permits explicitly selected gallery fallback; no name matching or
private room photo propagation. Location card may show its own authorized
custom photo. Live Find refreshes on mount/return and relevant record
changes; clears old previews before refresh, ignores late results,
matches ID/version, uses decorative fallback on missing/revoked/error.
No persistent browser cache, new dependencies, database or hosted changes.
Synthetic both-engine, local HTTP and Vue cold/warm regressions added;
CI pending. #131 physical/manual acceptance remains deferred.


## 2026-12-11 — Unmounted costing candidate compatibility

CostSharedMediaService retains the existing account-scoped transaction
RLS and media visibility predicates via a fixed cost candidate boundary.
CostLegacyMediaService reuses only household image/room artwork methods;
private association changes still do not advance shared versions or
appear in ordinary history. No monetary data is projected and no stock
or cost rows are mutated. Both-engine regression authored; CI pending.
Existing mounted media routes, system administration and restricted
gift/personal-resource ACL release gates remain unchanged.
