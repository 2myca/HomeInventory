# Ordinary inventory activity and physical confirmation

## Internal domain checkpoint — 2026-12-06

HA-local delivery first. Alembic 0008 creates inventory_activity in the
shared datastore with a compound household/id key, actor account ID,
subject type/id, event type, server-recorded UTC milliseconds and small
operation-specific JSON details. PostgreSQL forced RLS and explicit
household predicates on both engines. No synthetic historical events
for existing/imported records. History begins at this implementation;
direct SQL/import is not a user action. The history is append-only by
application convention, not a tamper-proof audit log. Future retention,
export/deletion and DB runtime grants must be reviewed before release.

Current mutations append one event inside their own transaction:
- created: location, catalogue definition or container;
- metadata_changed: accepted metadata edits (including no-ops), field names
  and version only, not text or previous values;
- contents_changed: new counted-stock acquisition, item/container IDs,
  quantity and placement version;
- move: container relocation (from/to location IDs and version) or stock
  transfer (source/destination references, item ID and count).
- physical_confirm: explicit sighting of a box at its expected location.

Never copy free-text descriptions, notes, custody, credentials, request
bodies or replay keys into history. No private Presents events here.
The history table stores references, not snapshots of names; references
can outlive later record deletion. No cross-app data or platform event
publication. Local activity is not the GroundCore transactional outbox.
No row created when a mutation fails, and a replay returns the original
result without appending a second event. No historic backfill on replay.

## Confirmation semantics

An authorized user with update permission explicitly confirms a particular
container at its existing non-null location. Current version and matching
location are required; missing/foreign records 404, mismatch of location
conflict, stale version rejected. The box version advances once so a
competing relocation cannot validate a stale sighting. The event and
receipt commit with the version update. Return the updated container and
activity record. Same-key authorized replay is the same observation, not
a new one. The timestamp is server recording time, not device capture
time or proof of physical presence. Offline observation-time semantics
require separate review; do not claim a delayed submission was seen now.

Internal reader returns the latest physical confirmation only when
there has been no subsequent relocation (including away and back), by
ordering the move/confirm events by container version. Metadata edits
and stock changes do not invalidate a location sighting. Confirmation
does not prove contents, even if catalogued; unlabelled/unknown boxes
can be selected manually. Scanning a shelf, viewing an item or opening
a QR link is never implicit confirmation. Scan/digital_open telemetry,
missing/not-yet-checked audit sessions and contents verification remain
separate future operations.

## Access and next steps

The internal history and current-location confirmation queries use the
existing trusted live read-access interface, bounded paging for history,
and household-scoped transactions. Do not expose history/actor IDs to
shared-area viewers until actor visibility, filtering and retention have
been reviewed; no public activity/confirmation routes or generated
contract changes in this slice. Actor names are not looked up by this
service. This is ordinary inventory only. Future HA-local composition
must authenticate a local account with stable UUIDv7 and enforce its
local access policy; hosted uses GroundCore. Do not invent a second
identity model in inventory code. See GROUNDCORE-INTEGRATION.md.

Both database CI jobs exercise history ordering/paging, scope isolation,
no fake legacy events, no events for reads, receipt replay, rollback,
stock/metadata changes, physical confirmation and competing moves.
No deployed routes, production data changes or GroundCore changes.

## Local HTTP and Vue checkpoint (draft.5, 2026-12-07)

Local-only GET/POST /groups/{groupId}/containers/{containerId}/confirmation
exposes the existing explicit sighting use case to the single-owner
authenticated app. GET returns data.confirmation null or a closed
locationId/version/recordedAt projection; POST returns the updated
container and the same minimized confirmation. No actor IDs, event IDs,
raw details, group history or device observation timestamp exposed.
This is an ordinary local inventory read, and a live update-permission
write with existing exact Origin/X-CSRF, quoted If-Match and optional
online replay key. No shared-area hosted history exposure. No new schema.
A replay is historical and may no longer be current; UI always re-reads.
View opening and move never create confirmation; no expected location
means no confirmation action. Distinguish unavailable read from absent
sighting. UI checks summary version/location against displayed box,
shows server-recorded time in browser-local time, and asks for explicit
physical sighting before submitting. Retry retains exact original key
and version; no auto confirmation, contents audit or offline telemetry.
MariaDB HTTP tests and runtime smoke cover isolation, rollback, stale
version, replay, invalidation after move-away/back and persistence.
General activity and actor visibility/retention remain future review.

## Persistent personal recents — local draft.8 (review)

GET/POST /groups/{groupId}/recent-views use authenticated cookie and
live local owner membership; POST requires exact Origin/X-CSRF and
closed kind/resourceId body. GET has no navigation write. Retain at
most three distinct references per kind (container/location/catalogue)
per account and household, with server-monotonic ordering, no name
snapshots or client-supplied time. Join current household records on
read, exclude deleted records. Existing owner row lock serializes local
writes; additive shared migration 0009 adds household RLS in PostgreSQL.
No physical confirmation, version advance, ordinary activity event or
scan telemetry. Repeated opens update recency, not historical counts.
Count-only retention is deliberate for resume; time expiry, user clear
and account removal cleanup need separate release review. No hosted
route. Actual CI pending; no production migrations.

## Local box activity — draft.9 (review)

GET /groups/{groupId}/containers/{containerId}/activity returns existing
container-subject created, metadata_changed, move and physical_confirm
events in descending server timestamp/id order, bounded pages. Live local
owner access and current box existence required; missing/foreign 404.
Projection is exactly kind and occurredAt. No actors, event identifiers,
raw details, free text, stock placement events, digital views or scans.
No backfill or new activity on read. The Activity panel loads on demand,
shows local formatted time and separates physical confirmation from move.
It does not show historical location names or claim current confirmation;
that remains the separate confirmation read. No migration or hosted route.
CI pending; full retention, export/deletion and richer timeline privacy
review remain release gates.

## 2026-12-08 — Ordinary item activity (local draft.20)

Local-only GET /groups/{groupId}/catalogue-items/{itemId}/activity
requires live authenticated local access and a current catalogue record.
Missing/foreign item is 404. Existing strict UUIDv7/query guards and
no-store envelope apply. Use existing ordinary activity rows, scoped
explicitly to the household (and PostgreSQL RLS). Catalogue subjects
allow created and metadata_changed. Placement subjects match the
recorded itemId in controlled event details and allow move or
contents_changed with acquire/undo_acquire/undo_transfer only. Match
the recorded ID, not current placement rows, so undo/deleted placements
retain historical events. Newest server time/id first, bounded SQL page
and count. Project exactly kind and occurredAt; stock events map to
stock_added, stock_moved, stock_addition_undone or stock_move_undone.
No actor/event/placement identifiers, quantities, location names,
free text, raw details, private media, personal session receipts or
inferred whole-box moves. Unknown kinds/operations are excluded.
No history backfill, mutation or new table. Ordinary compensation is
already a shared stock event, not a disclosure of the personal session.

The existing item information page adds on-demand Notes & history
alongside Stock & locations and Details, with actual timestamps in
device-local format, bounded paging, refresh, empty/error/retry and
session expiry. No invented item notes or history. The selected stock
tab remains the initial view; visual redesign is still deferred.
Both-engine tests exercise actual create/transfer/undo, scope and
paging; real local HTTP tests exercise minimized contract, historical
removed placement references, excluded unrelated/unknown events and
private media; Vue tests exercise on-demand paging and retry. CI pending,
no local/device acceptance. History retention, actor visibility and
JSON predicate performance/indexing remain review gates. No changes
to hosted routes, production deployment, migrations or GroundCore.

## Same-location identification (draft.27)

Explicit identify-one partitions counted stock without an acquisition
or move. The transaction records two metadata_changed events: source
fields quantity/identifyOne with advanced version; new unit fields
asset/identifyOne with initial version. No raw serial, model, notes or
request values. Packing receipts remain immutable and their current
state check rejects undo of the modified source. No automatic undo of
individual identification in this slice.

## Changes of Item details in the item's history (#178, local draft.41)

| Event | Kind in `GET /catalogue-items/{itemId}/activity` | Fields |
| --- | --- | --- |
| Details set or cleared, for all or some units | `details_changed` | `occurredAt`, `quantity` |
| That change undone | `details_change_undone` | `occurredAt`, `quantity` |

- `quantity` is the number of units that the change applied to.
- The answer never says which details changed, their values, the segment, the change ID or the person. The stored event has IDs and counts, and no value either.
- Every other kind keeps exactly `kind` and `occurredAt`. Other segment edits, such as intended use or serial number, still do not appear.
- Only readers that opted in to the Type details return these kinds.

## Household settings (#251, local draft.42)

A change of the default currency is a `metadata_changed` event on the subject
`household`, whose ID is the household's. It has the old and the new code and
the version. No HTTP read returns it yet.

Turning online barcode lookup on or off (#237, local draft.44) is the same kind of
event, with the old and the new choice. Looking up a barcode is not recorded.

## Settings registry (#274, local draft.45)

A change through `PATCH /settings/{settingKey}/{level}` is the same kind of event on
the same subject.

| Level | Recorded |
| --- | --- |
| Household | `fields` (the key), `level`, `version`, `previousValue`, `value`, and `previousLocked` and `locked` when there is or was a lock. Null: the level says nothing |
| Global | The same, in the household through which the admin made the change |
| User | Nothing: every member may read the household's history |

Of a setting with free text, only the key and the version are recorded. A change
through `PATCH /household-settings` keeps its event from above.
