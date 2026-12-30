# Comb UI copy audit (#252, steps 1–2)

**Status:** proposal for Claude and owner review; no copy changes in this PR.
**Source:** [main at 41c8412](https://github.com/2myca/HomeInventory/commit/41c8412cd4a53f43d56867f1a0ad0d99192468ed), audited 2026-12-29 against [UI-COPY.md](UI-COPY.md) and [#252](https://github.com/2myca/HomeInventory/issues/252).

## How to read and repeat the audit

From the repository root (Node.js only; no dependency install):

~~~sh
node tools/copy/extract-strings.mjs --self-test
node tools/copy/extract-strings.mjs > /tmp/comb-copy.jsonl
~~~

The inventory scans production Vue SFCs and TypeScript recursively (122 source
files on this snapshot, excluding generated types, tests and test setup).
It carries source file, 1-based line, kind and copy/expression. It deliberately
over-collects JS literals, interpolations, visible/custom attributes and
formatter expressions: some are internal identifiers, validation messages
caught before rendering, CSS values or routes. This is a review aid, not a
Vue/TypeScript compiler or a guarantee about all possible runtime content.
The audit below filters for user-facing offenders; user-entered names, server
data (including custom detail display strings), browser-native control
rendering and arbitrary extension content cannot be enumerated statically.
No changes to generated code, payloads or server strings are proposed here.

Paths are relative to apps/web/src/; links point to the PR source at the audited lines; the commit above
preserves the reference if later edits shift them. Braced terms stand for runtime values. Multiple alternatives
generated at one location may share a row. Section numbers refer to the
voice guide. Formatting rows show representative output, not hardcoded source
text. The audit includes the early-development preview because it is in
scope, even though HA-local is the main product.

Proposals are copy-only: preserve permissions, quantities, retry/idempotency
and Undo semantics, privacy warnings, batch/group boundaries and frozen
warranty facts. In particular, never turn an unconfirmed save into a promise
that it failed, or an unverified location into a confirmed sighting. Mark
actually-required fields **Required** when removing optional markers. Keep Item, item type and Supply distinct. The owner has approved the item type
terminology; batch 14 implements the rename, including the corresponding
wording in other areas.

## Issue examples reconciled

The owner/Claude comments precede the latest item type and group work; these are
the old locations and the current findings (not counted again below).

| #252 example | Current snapshot / disposition |
| --- | --- |
| Issue body: Total purchase amount for this unit (optional) | LocalAssetPurchase.vue:471 now reads Unit purchase price. Resolved. |
| Issue body: Clear paired fields together. | Superseded by purchase/warranty overlay; no matching literal remains. |
| Issue body: For this individual unit, not the catalogue or every unit | LocalAssetPurchase.vue:487 now reads Saved for this one item. Shortening proposed below. |
| Issue body: Not calculable from recorded purchase date and warranty terms. | Superseded by the coverage hints at LocalAssetPurchase.vue:338–339; no matching literal remains. |
| Issue body: Lookup never moves or confirms anything. | LocalLabelLookup.vue:110 — still present. |
| LocalItemInformation.vue:493 — View item here (aria View stock record) | LocalItemInformation.vue:714 — visible View fixed; accessible name still internal, needs item/place context. |
| LocalItemInformation.vue:424 — Quantity here | LocalItemInformation.vue:619 — Quantity. |
| LocalItemInformation.vue:453 — Multiple units … here / No recorded unit here … | LocalItemInformation.vue:650 — still present; group-aware wording below. |
| LocalLocationContents.vue:47 — Directly assigned here … | LocalLocationContents.vue:47 — still present. |
| LocalLocationContents.vue:51 — No boxes directly assigned here. | LocalLocationContents.vue:51 — owner correction: No boxes assigned. |
| LocalStockDetails.vue:138 — recorded here … | LocalStockDetails.vue:138 — still present. |
| LocalConsumeStock.vue:137 — This action cannot be undone here. | LocalConsumeStock.vue:137 — owner correction: Cannot undo. |
| LocalLabelLookup.vue:69 — legacy URLs, UPCs … not supported here | LocalLabelLookup.vue:70 — still present (and variant line 69). |
| LocalInventoryView.vue:1160 — View item | LocalInventoryView.vue:1215 — still present. |
| BoxView.vue:174 — View item | views/BoxView.vue:174 — still present. |

Sources: [owner context rule](https://github.com/2myca/HomeInventory/issues/252#issuecomment-8158764098),
[owner corrections](https://github.com/2myca/HomeInventory/issues/252#issuecomment-8158856608),
[voice guide draft](https://github.com/2myca/HomeInventory/issues/252#issuecomment-8208373629).

## Accessible names not starting with visible text (section 4)

These are the mismatches found between rendered text and explicit accessible
names (icon-only controls and decorative icons without visible word labels
are not mismatches). Counted in the area tables, not repeated in the counts.
Cases that already start with the visible word but still lack subject/context
or use internal terms, such as View / View stock record, are also called out
in the area tables.

| File:line | Visible | Accessible name | Proposed |
| --- | --- | --- | --- |
| components/LocalItemInformation.vue:612 | View all recorded stock / View all owned copies | Back to all stock | Match the current visible branch. |
| components/ItemStockFilters.vue:154 | {filter label} × | Remove filter: {label} | {label}, remove filter |
| components/views/BoxView.vue:105 | Packing link | Open packing link | Packing link for {box} |
| components/LocalMediaGallery.vue:203 | Unavailable (missing preview only) | View photo: {title} | Unavailable — {title} |
| components/PackingBoxTabs.vue:87 | {number} {title} {count} | Box {number}, {title}, {count} kinds | Start with the visible number and title; add status and collaborators. |

The account initial in LocalApp and the icon/symbol-only scanner, stepper,
reorder, close and search controls have action names rather than visible
word labels. The module teaser and home tiles start with the module's
display name; the off state/description is supplementary.

## Relative dates and measurement formatting (section 7)

No actual displayed relative timestamp (Today, Yesterday, N days ago,
etc.) lacking hover/tap disclosure was found in this snapshot. The
Today / Next 30 days buttons in LocalStockView are date-filter
shortcuts, not timestamp displays; PackingDoneSheet's “new today” is a
count, not a date. The old preview's “months ago” is marketing prose, not a
formatted date. RecentRecords orders by recency without displaying a relative
timestamp.

Absolute date consumers that use locale-dependent or ISO wire date strings
are flagged in the area tables, so the first batch can migrate them to a
shared date component. Date-only inputs/data remain exact ISO values; do
not introduce a timezone shift. The existing en-GB UTC date-only formatter
in LocalAssetPurchase already renders the guide's date order; do not flag
it. Relative rendering, if introduced, is only for the last week and
always includes full actual-date disclosure.

For quantities the shared path is quantity.ts:76–80 formatQuantity →
packingQuantity.ts:56–74 packingAmountText / packingItemText /
quantityText / stockQuantityText. Change display spacing there, not
canonical decimal conversion, and retest callers (including group totals,
Find, box rows, packing/search/history, stock actions, production and
workspace pills). The tables include call sites and direct formatting
expressions. LocalLabelPreview.vue:29 formats label dimensions directly;
the photo size limit also has a spaced symbol. Warranty duration helpers at
LocalWarrantyPolicies.vue:158,161, LocalItemInformation.vue:644,
and LocalSegmentDetails.vue:158,200 need singular/plural handling.
LocalAssetPurchase.vue:131–132 already handles singular unit words.
Do not strip spaces from word units or change the meaning of mL, MiB, etc.
Values displayed from server-provided detail strings (detail.display) and
user-defined unit names need to be checked with synthetic examples in the
future formatter PR, without changing the API. No fixed example of a
number immediately followed by a unit word (e.g. 2years) was found.

## Copy findings by area

Only offending occurrences are listed in the area tables. Standalone
controls may need their noun; row-specific actions generally do not.

### Find

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [api.ts:19](../apps/web/src/api.ts#L19) | The local BoxTrack API is unavailable. Check that it is running on port 5051. | § 1,6 | Couldn't connect to Comb. Check the connection and retry. |
| [api.ts:22](../apps/web/src/api.ts#L22) | This development account does not have permission to view inventory. | § 1,6 | This account cannot view inventory |
| [api.ts:25](../apps/web/src/api.ts#L25) | That box was not found or is not available to this household. | § 6 | Box unavailable |
| [api.ts:27](../apps/web/src/api.ts#L27) | Inventory could not be loaded. Please try again. | § 1,6 | Couldn't load inventory. Try again. |
| [App.vue:36](../apps/web/src/App.vue#L36) | Location not assigned | § 2 | Place not assigned |
| [App.vue:50](../apps/web/src/App.vue#L50) | Unable to load inventory. | § 6 | Couldn't load inventory. Try again. |
| [App.vue:82](../apps/web/src/App.vue#L82) | Search failed. | § 6 | Couldn't search. Try again. |
| [App.vue:106](../apps/web/src/App.vue#L106) | Box could not be loaded. | § 6 | Couldn't open box. Try again. |
| [App.vue:143](../apps/web/src/App.vue#L143) | LOCAL DEVELOPMENT | § 1 | Local development |
| [App.vue:148](../apps/web/src/App.vue#L148) | WORKSPACE | § 1 | Workspace |
| [App.vue:160](../apps/web/src/App.vue#L160) | CONNECTED TO | § 1 | Connected to |
| [App.vue:161](../apps/web/src/App.vue#L161) | Local BoxTrack API | § 1 | Local preview |
| [App.vue:162](../apps/web/src/App.vue#L162) | Existing Home Assistant inventory is unchanged. | § 3 | Remove technical reassurance from the preview's navigation; retain the read-only notice. |
| [App.vue:179](../apps/web/src/App.vue#L179) | Search an item, UPC, or box name… | § 2 | Search for an item, barcode or box name… |
| [App.vue:196](../apps/web/src/App.vue#L196) | SEARCH RESULTS | § 1 | Search results |
| [App.vue:200](../apps/web/src/App.vue#L200) | Nothing matched this search. Try another item name, UPC or box label. | § 2,5,6 | No matches. Try another name, barcode or box label. |
| [App.vue:227](../apps/web/src/App.vue#L227) | No boxes available yet. Your data may not have been imported into this local test environment. | § 3,5 | No boxes available |
| [App.vue:233](../apps/web/src/App.vue#L233) | BOX | § 1 | Box |
| [components/AppShell.vue:84](../apps/web/src/components/AppShell.vue#L84) | Locations | § 2 | Places |
| [components/AppShell.vue:169](../apps/web/src/components/AppShell.vue#L169) | CONNECTED TO | § 1 | Connected to |
| [components/AppShell.vue:170](../apps/web/src/components/AppShell.vue#L170) | Authenticated local API / Authenticated interface preview | § 1 | Local preview |
| [components/AppShell.vue:193](../apps/web/src/components/AppShell.vue#L193) | Comb · Authenticated local preview | § 1 | Comb · Local preview |
| [components/BoxDetail.vue:16](../apps/web/src/components/BoxDetail.vue#L16) | Location not assigned | § 2 | Place not assigned |
| [components/BoxDetail.vue:20](../apps/web/src/components/BoxDetail.vue#L20) | Uncatalogued item | § 2 | Unknown item type |
| [components/BoxDetail.vue:30](../apps/web/src/components/BoxDetail.vue#L30) | BOX | § 1 | Box |
| [components/BoxDetail.vue:32](../apps/web/src/components/BoxDetail.vue#L32) | No description added yet. | § 5 | No description |
| [components/BoxDetail.vue:46](../apps/web/src/components/BoxDetail.vue#L46) | This box has no recorded contents. | § 2,5 | No contents recorded |
| [components/BoxDetail.vue:59](../apps/web/src/components/BoxDetail.vue#L59) | Quick Pack, QR scanning and printing will be added once write operations are available. | § 1,3 | Remove implementation roadmap from the box preview. |
| [components/LocalInventoryView.vue:512](../apps/web/src/components/LocalInventoryView.vue#L512) | Location could not be opened. It may be unavailable or inaccessible. | § 2,6 | Couldn't open place. Try again. |
| [components/LocalInventoryView.vue:539](../apps/web/src/components/LocalInventoryView.vue#L539) | Location could not be opened. It may be unavailable or inaccessible. | § 2,6 | Couldn't open place. Try again. |
| [components/LocalInventoryView.vue:584](../apps/web/src/components/LocalInventoryView.vue#L584) | Location not assigned | § 2 | Place not assigned |
| [components/LocalInventoryView.vue:612](../apps/web/src/components/LocalInventoryView.vue#L612) | Contents status not recorded | § 2 | Contents not recorded |
| [components/LocalInventoryView.vue:653](../apps/web/src/components/LocalInventoryView.vue#L653) | Some location or item names could not be loaded. Refresh the page to retry. | § 2,6 | Some place or item type names unavailable. Refresh to retry. |
| [components/LocalInventoryView.vue:1052](../apps/web/src/components/LocalInventoryView.vue#L1052) | This barcode already has matching records. Choose an existing item. | § 2 | This barcode is already used. Choose a matching item type. |
| [components/LocalInventoryView.vue:1076](../apps/web/src/components/LocalInventoryView.vue#L1076) | Creation response did not match this code. Review existing records before repeating. | § 1,2,6 | Couldn't confirm creation. Check matching item types before trying again. |
| [components/LocalInventoryView.vue:1107](../apps/web/src/components/LocalInventoryView.vue#L1107) | Box could not be opened. It may be unavailable or inaccessible. | § 6 | Couldn't open box. Try again. |
| [components/LocalInventoryView.vue:1144](../apps/web/src/components/LocalInventoryView.vue#L1144) | Scan QR to search / Scan box QR / Scan QR or product barcode | § 2 | Scan label / Scan box label / Scan label or barcode |
| [components/LocalInventoryView.vue:1181](../apps/web/src/components/LocalInventoryView.vue#L1181) | Scan box QR code / Scan QR or product barcode | § 2 | Scan box label / Scan label or barcode |
| [components/LocalInventoryView.vue:1188](../apps/web/src/components/LocalInventoryView.vue#L1188) | Retry exact lookup | § 1 | Retry lookup |
| [components/LocalInventoryView.vue:1189](../apps/web/src/components/LocalInventoryView.vue#L1189) | Some names are beyond the current lookup limit. | § 1,5 | Some names unavailable. Retry lookup. |
| [components/LocalInventoryView.vue:1204](../apps/web/src/components/LocalInventoryView.vue#L1204) | No recorded item placements matched. | § 2,5 | No matching items |
| [components/LocalInventoryView.vue:1211](../apps/web/src/components/LocalInventoryView.vue#L1211) | stockQuantityText(match.placement.quantity) → 500 g / × 4 | § 7 | 500g / ×4 |
| [components/LocalInventoryView.vue:1213](../apps/web/src/components/LocalInventoryView.vue#L1213) | Move items | § 4 | Move |
| [components/LocalInventoryView.vue:1214](../apps/web/src/components/LocalInventoryView.vue#L1214) | Edit shared product details | § 1,4 | Edit item type |
| [components/LocalInventoryView.vue:1215](../apps/web/src/components/LocalInventoryView.vue#L1215) | View item | § 4 | View |
| [components/LocalInventoryView.vue:1220](../apps/web/src/components/LocalInventoryView.vue#L1220) | Exact barcode product matches | § 1,2 | Barcode matches |
| [components/LocalInventoryView.vue:1221](../apps/web/src/components/LocalInventoryView.vue#L1221) | Matching catalogue items | § 2 | Matching item types |
| [components/LocalInventoryView.vue:1222](../apps/web/src/components/LocalInventoryView.vue#L1222) | These are shared product definitions, including items with no current stock. Open one to see all owned copies. | § 2,3 | Open an item type to see all owned items, if any. |
| [components/LocalInventoryView.vue:1223](../apps/web/src/components/LocalInventoryView.vue#L1223) | No catalogue items match this exact barcode. | § 2,5 | No item types match this barcode |
| [components/LocalInventoryView.vue:1228](../apps/web/src/components/LocalInventoryView.vue#L1228) | View all owned copies | § 4 | View |
| [components/LocalInventoryView.vue:1231](../apps/web/src/components/LocalInventoryView.vue#L1231) | Barcode product results | § 1 | Barcode matches |
| [components/LocalInventoryView.vue:1236](../apps/web/src/components/LocalInventoryView.vue#L1236) | Descriptive box results | § 1 | Box matches |
| [components/LocalInventoryView.vue:1238](../apps/web/src/components/LocalInventoryView.vue#L1238) | No descriptive boxes matched. | § 5 | No matching boxes |
| [components/LocalInventoryView.vue:1241](../apps/web/src/components/LocalInventoryView.vue#L1241) | BOX | § 1 | Box |
| [components/LocalInventoryView.vue:1255](../apps/web/src/components/LocalInventoryView.vue#L1255) | Search for an item or box to get started. Choose Move items to transfer recorded stock. | § 2,3 | Search for an item or box. |
| [components/RecentRecords.vue:126](../apps/web/src/components/RecentRecords.vue#L126) | Loading recent activity… | § 2 | Loading recent history… |
| [components/RecentRecords.vue:127](../apps/web/src/components/RecentRecords.vue#L127) | Recent activity could not be updated. | § 2,6 | Couldn't load recent history. Retry. |
| [components/RecentRecords.vue:129](../apps/web/src/components/RecentRecords.vue#L129) | Recent activity | § 2 | Recent history |
| [components/RecentRecords.vue:131](../apps/web/src/components/RecentRecords.vue#L131) | Recent records | § 2 | Recent history |

### Pack

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/LocalPackingCapture.vue:94](../apps/web/src/components/LocalPackingCapture.vue#L94) | Creation could not be confirmed. Review existing items before creating another. | § 1,6 | Couldn't confirm creation. Check existing item types before trying again. |
| [components/LocalPackingCapture.vue:280](../apps/web/src/components/LocalPackingCapture.vue#L280) | Recorded stock could not be loaded. Try again. | § 1,2,6 | Couldn't load stock. Try again. |
| [components/LocalPackingCapture.vue:329](../apps/web/src/components/LocalPackingCapture.vue#L329) | Review the active packing session. | § 1,6 | Check the current packing session. |
| [components/LocalPackingCapture.vue:334](../apps/web/src/components/LocalPackingCapture.vue#L334) | Enter an item name up to 200 characters. | § 2 | Enter a name (up to 200 characters). |
| [components/LocalPackingCapture.vue:362](../apps/web/src/components/LocalPackingCapture.vue#L362) | Choose recorded stock outside this box. | § 1,2 | Choose items outside this box. |
| [components/LocalPackingCapture.vue:366](../apps/web/src/components/LocalPackingCapture.vue#L366) | Choose recorded stock outside this box. | § 1,2 | Choose items outside this box. |
| [components/LocalPackingCapture.vue:420](../apps/web/src/components/LocalPackingCapture.vue#L420) | Creation response did not match the requested item. Review existing items. | § 1,2,6 | Couldn't confirm the new item type. Check existing item types before trying again. |
| [components/LocalPackingCapture.vue:458](../apps/web/src/components/LocalPackingCapture.vue#L458) | Enter a numeric product barcode. | § 2 | Enter a barcode. |
| [components/LocalPackingCapture.vue:487](../apps/web/src/components/LocalPackingCapture.vue#L487) | Box label could not be resolved in this inventory. | § 1,6 | Box label not found. Scan another. |
| [components/LocalPackingCapture.vue:545](../apps/web/src/components/LocalPackingCapture.vue#L545) | No matching stock in this box. / No matching stock on these box pages. | § 5 | No matching stock |
| [components/LocalPackingCapture.vue:581](../apps/web/src/components/LocalPackingCapture.vue#L581) | Up to {quantity} from there. Moved stock keeps its notes. | § 2,3 | Up to {quantity} available. Notes move with the items. |
| [components/LocalPackingCapture.vue:581](../apps/web/src/components/LocalPackingCapture.vue#L581) | packingAmountText(selected.match.placement.quantity) → 500 g | § 7 | Up to 500g |
| [components/LocalPackingCapture.vue:584](../apps/web/src/components/LocalPackingCapture.vue#L584) | Description or notes (optional) | § 3 | Description or notes |
| [components/LocalPackingCapture.vue:586](../apps/web/src/components/LocalPackingCapture.vue#L586) | Serial, purchase date and condition: tap "New · add details" on the item after saving, or open it from Items after packing. | § 1,3 | After saving, open the item’s details to add a serial number, purchase date or condition. After packing, find it under Item types. |
| [components/LocalPackingCapture.vue:592](../apps/web/src/components/LocalPackingCapture.vue#L592) | Retry same request | § 1 | Retry save |
| [components/LocalPackingCapture.vue:595](../apps/web/src/components/LocalPackingCapture.vue#L595) | Review current inventory before repeating an uncertain save. | § 1,6 | Save not confirmed. Check current inventory before retrying. |
| [components/LocalPackingItemCreate.vue:39](../apps/web/src/components/LocalPackingItemCreate.vue#L39) | The safe retry window ended. Review existing definitions before creating another. | § 1,2,6 | Check existing item types before creating another. |
| [components/LocalPackingItemCreate.vue:65](../apps/web/src/components/LocalPackingItemCreate.vue#L65) | Creation response did not match the requested definition. Review existing definitions. | § 1,2,6 | Couldn't confirm creation. Check existing item types before trying again. |
| [components/LocalPackingItemCreate.vue:75](../apps/web/src/components/LocalPackingItemCreate.vue#L75) | Creation could not be confirmed. Retry the same request or review existing definitions. | § 1,2,6 | Couldn't confirm creation. Retry or check existing item types. |
| [components/LocalPackingItemCreate.vue:78](../apps/web/src/components/LocalPackingItemCreate.vue#L78) | Unable to create item. | § 6 | Couldn't create item type. Try again. |
| [components/LocalPackingItemCreate.vue:85](../apps/web/src/components/LocalPackingItemCreate.vue#L85) | Create catalogue item | § 2 | Create item type |
| [components/LocalPackingItemCreate.vue:86](../apps/web/src/components/LocalPackingItemCreate.vue#L86) | Create a definition only. Choose an existing match instead if this item is already defined. No inventory quantity is added by creating a definition. | § 2,3 | Choose a matching item type instead. Creating a new item type doesn't add items. |
| [components/LocalPackingItemCreate.vue:91](../apps/web/src/components/LocalPackingItemCreate.vue#L91) | UPC / barcode (optional) | § 2,3 | Barcode |
| [components/LocalPackingItemCreate.vue:93](../apps/web/src/components/LocalPackingItemCreate.vue#L93) | Category (optional) | § 3 | Category |
| [components/LocalPackingItemCreate.vue:99](../apps/web/src/components/LocalPackingItemCreate.vue#L99) | Retry same creation | § 1 | Retry creation |
| [components/LocalPackingItemCreate.vue:100](../apps/web/src/components/LocalPackingItemCreate.vue#L100) | Cancel creation | § 4 | Cancel |
| [components/LocalPackingItemCreate.vue:101](../apps/web/src/components/LocalPackingItemCreate.vue#L101) | Review existing definitions | § 2 | Review existing item types |
| [components/LocalPackingItemCreate.vue:103](../apps/web/src/components/LocalPackingItemCreate.vue#L103) | Review discards the in-memory retry key. Search for the item before creating another. | § 1,2,3 | Review existing item types before trying again. |
| [components/LocalPackingRowAction.vue:104](../apps/web/src/components/LocalPackingRowAction.vue#L104) | Choose stock and a destination. | § 1,2 | Choose items and a destination. |
| [components/LocalPackingRowAction.vue:140](../apps/web/src/components/LocalPackingRowAction.vue#L140) | packingAmountText(row.placement.quantity) → 500 g | § 7 | 500g |
| [components/LocalPackingRowAction.vue:145](../apps/web/src/components/LocalPackingRowAction.vue#L145) | Set aside location | § 2 | Place to set aside |
| [components/LocalPackingRowAction.vue:163](../apps/web/src/components/LocalPackingRowAction.vue#L163) | Retry same request | § 1 | Retry move |
| [components/LocalPackingRowAction.vue:167](../apps/web/src/components/LocalPackingRowAction.vue#L167) | The safe retry window ended. Review current inventory before repeating this action. | § 1,6 | Couldn't confirm move. Check current inventory before trying again. |
| [components/LocalQuickPack.vue:202](../apps/web/src/components/LocalQuickPack.vue#L202) | Box contents unavailable. Retry to refresh. | § 1,6 | Couldn't load box contents. Retry. |
| [components/LocalQuickPack.vue:227](../apps/web/src/components/LocalQuickPack.vue#L227) | quantityText(amount, true) → 500 g | § 7 | 500g |
| [components/LocalQuickPack.vue:258](../apps/web/src/components/LocalQuickPack.vue#L258) | Packing history unavailable. Retry to refresh. | § 1,6 | Couldn't load packing history. Retry. |
| [components/LocalQuickPack.vue:262](../apps/web/src/components/LocalQuickPack.vue#L262) | row.itemName + ' × ' + row.quantity | § 7 | ×4 {name} or {name} ×4 (consistently) |
| [components/LocalQuickPack.vue:270](../apps/web/src/components/LocalQuickPack.vue#L270) | Undo could not be applied: the inventory or session changed, or the action was already undone. Review current inventory. | § 1,6 | Can't undo. Check current inventory. |
| [components/LocalQuickPack.vue:271](../apps/web/src/components/LocalQuickPack.vue#L271) | The inventory changed or the request conflicts. Review current inventory before repeating it. | § 1,6 | Inventory changed. Review before trying again. |
| [components/LocalQuickPack.vue:349](../apps/web/src/components/LocalQuickPack.vue#L349) | Destination contents unavailable. Retry review. | § 1,6 | Couldn't load destination contents. Retry. |
| [components/LocalQuickPack.vue:364](../apps/web/src/components/LocalQuickPack.vue#L364) | packingItemText(saved.amount, saved.item.name) → spaced count/measurement in save toast | § 7 | ×4 {name} / 500g · {name} |
| [components/LocalQuickPack.vue:415](../apps/web/src/components/LocalQuickPack.vue#L415) | Saved without photo. The photo was not accepted. | § 5 | Saved without photo. Photo not accepted. |
| [components/LocalQuickPack.vue:433](../apps/web/src/components/LocalQuickPack.vue#L433) | packingItemText(row.quantity, row.itemName) | § 7 | Undid ×4 {name} / Undid 500g · {name} |
| [components/LocalQuickPack.vue:441](../apps/web/src/components/LocalQuickPack.vue#L441) | Changed by someone else. Can't undo. | § 5 | Changed elsewhere. Cannot undo. |
| [components/LocalQuickPack.vue:460](../apps/web/src/components/LocalQuickPack.vue#L460) | Creation response did not match the requested item. Review existing items. | § 1,2,6 | Couldn't confirm creation. Check existing item types. |
| [components/LocalQuickPack.vue:583](../apps/web/src/components/LocalQuickPack.vue#L583) | (optional) | § 3 | Remove optional marker |
| [components/LocalQuickPack.vue:597](../apps/web/src/components/LocalQuickPack.vue#L597) | Location not assigned | § 2 | Place not assigned |
| [components/LocalQuickPack.vue:613](../apps/web/src/components/LocalQuickPack.vue#L613) | Nothing recorded in this box yet. Tap Add item. | § 2,5 | No items packed. Add an item. |
| [components/LocalQuickPack.vue:624](../apps/web/src/components/LocalQuickPack.vue#L624) | Showing the first 1,000 records in this box. | § 2 | Showing the first 1,000 rows |
| [components/LocalQuickPack.vue:629](../apps/web/src/components/LocalQuickPack.vue#L629) | Confirmed actions in this session, not current box contents. | § 1,3 | Actions this session, not current contents. |
| [components/LocalQuickPack.vue:635](../apps/web/src/components/LocalQuickPack.vue#L635) | No confirmed additions in this session yet. | § 5 | No additions this session |
| [components/LocalQuickPack.vue:640](../apps/web/src/components/LocalQuickPack.vue#L640) | new Date(row.undoneAt).toLocaleString() | § 7 | Undone 28 Dec 2027, 14:05 |
| [components/LocalQuickPack.vue:641](../apps/web/src/components/LocalQuickPack.vue#L641) | new Date(row.occurredAt).toLocaleString() | § 7 | 28 Dec 2027, 14:05 |
| [components/LocalQuickPack.vue:673](../apps/web/src/components/LocalQuickPack.vue#L673) | Stock from this area is listed first when you add items. It never changes what Save does, and this box's recorded location stays the same. | § 1,2,3 | Items in this area appear first when packing. |
| [components/LocalQuickPack.vue:703](../apps/web/src/components/LocalQuickPack.vue#L703) | Leave unchecked to keep the boxes open for later. | § 3 | Uncheck to keep a box open. |
| [components/LocalQuickPack.vue:709](../apps/web/src/components/LocalQuickPack.vue#L709) | Serial number, purchase date and condition are edited from the item in Items after you finish packing. | § 2,3 | After packing, find the item under Item types to add a serial number, purchase date or condition. |
| [components/LocalQuickPack.vue:711](../apps/web/src/components/LocalQuickPack.vue#L711) | Undo packing action | § 1 | Undo packing |
| [components/LocalQuickPack.vue:712](../apps/web/src/components/LocalQuickPack.vue#L712) | packingItemText(undoChoice.quantity, undoChoice.itemName) | § 7 | Undo ×4 {name}? / Undo 500g · {name}? |
| [components/LocalQuickPack.vue:713](../apps/web/src/components/LocalQuickPack.vue#L713) | This removes the newly recorded quantity, not the catalogue item or its photographs. / This returns the recorded quantity to its original placement without changing total stock. / Only unchanged stock can be reversed. Make sure the physical items match the correction. | § 1,2,3 | New items: removes the added quantity, not the item type or its photos; moved items: returns them to the original place. Check the physical items match. |
| [components/LocalQuickPack.vue:715](../apps/web/src/components/LocalQuickPack.vue#L715) | Confirm undo | § 4 | Undo |
| [components/LocalQuickPack.vue:716](../apps/web/src/components/LocalQuickPack.vue#L716) | Keep action | § 4 | Cancel |
| [components/PackingDoneSheet.vue:28](../apps/web/src/components/PackingDoneSheet.vue#L28) | No location | § 2 | No place |
| [components/PackingDoneSheet.vue:54](../apps/web/src/components/PackingDoneSheet.vue#L54) | Nothing has been packed in it yet. Keep it open and come back, or switch boxes. | § 5 | Nothing packed. Keep open or switch boxes. |
| [components/PackingDoneSheet.vue:55](../apps/web/src/components/PackingDoneSheet.vue#L55) | Keep packing Box | § 4 | Keep packing |
| [components/PackingDoneSheet.vue:56](../apps/web/src/components/PackingDoneSheet.vue#L56) | Switch to Box | § 4 | Switch box |
| [components/PackingDoneSheet.vue:57](../apps/web/src/components/PackingDoneSheet.vue#L57) | Close it anyway | § 4 | Close box |
| [components/PackingDoneSheet.vue:74](../apps/web/src/components/PackingDoneSheet.vue#L74) | Back to Home | § 1 | Back to home |
| [components/views/PackView.vue:49](../apps/web/src/components/views/PackView.vue#L49) | No other boxes on this page. Add a box or search. / No boxes on this page. | § 5 | No other boxes. Add a box or search. / No boxes |
| [components/views/PackView.vue:52](../apps/web/src/components/views/PackView.vue#L52) | BOX | § 1 | Box |
| [composables/usePackingWrite.ts:16](../apps/web/src/composables/usePackingWrite.ts#L16) | The outcome could not be confirmed. Retry the exact same request or review current inventory. | § 1,6 | Save not confirmed. Retry or check inventory. |
| [composables/usePackingWrite.ts:17](../apps/web/src/composables/usePackingWrite.ts#L17) | The inventory changed or the request conflicts. Review current inventory before repeating it. | § 1,6 | Inventory changed. Check before trying again. |
| [composables/usePackingWrite.ts:18](../apps/web/src/composables/usePackingWrite.ts#L18) | The safe retry window ended. Review current inventory before repeating this action. | § 1,6 | Save not confirmed. Check inventory before trying again. |
| [composables/usePackingWrite.ts:76](../apps/web/src/composables/usePackingWrite.ts#L76) | Unable to save. | § 6 | Couldn't save. Try again. |
| [packingQuantity.ts:74](../apps/web/src/packingQuantity.ts#L74) | '× ' + quantityText(amount) | § 7 | ×4 (no space after ×) |
| [packingRows.ts:64](../apps/web/src/packingRows.ts#L64) | Location not recorded | § 2 | Place not recorded |
| [packingRows.ts:121](../apps/web/src/packingRows.ts#L121) | Creates the item, then adds it to this box | § 2 | Creates the item type, then adds an item to this box |

### Items and item types

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/LocalCataloguePicker.vue:72](../apps/web/src/components/LocalCataloguePicker.vue#L72) | Unable to load item definitions. Try again. | § 1,2,6 | Couldn't load item types. Try again. |
| [components/LocalCataloguePicker.vue:127](../apps/web/src/components/LocalCataloguePicker.vue#L127) | Search name, UPC or category | § 2 | Search name, barcode or category |
| [components/LocalCataloguePicker.vue:133](../apps/web/src/components/LocalCataloguePicker.vue#L133) | No matching definitions. | § 2,5 | No matching item types |
| [components/LocalCataloguePicker.vue:136](../apps/web/src/components/LocalCataloguePicker.vue#L136) | Cached choices may be incomplete. Search or browse all items. | § 1,3 | Search or browse all item types for more matches. |
| [components/LocalCataloguePicker.vue:137](../apps/web/src/components/LocalCataloguePicker.vue#L137) | + New item · UPC {code} | § 2 | + New item type · Barcode {code} |
| [components/LocalCategoryPicker.vue:53](../apps/web/src/components/LocalCategoryPicker.vue#L53) | Category (optional) | § 3 | Category |
| [components/LocalCategoryPicker.vue:57](../apps/web/src/components/LocalCategoryPicker.vue#L57) | Categories could not be loaded. | § 6 | Couldn't load categories. Retry. |
| [components/LocalItemInformation.vue:204](../apps/web/src/components/LocalItemInformation.vue#L204) | Stock locations could not be loaded. | § 2,6 | Couldn't load places. Try again. |
| [components/LocalItemInformation.vue:254](../apps/web/src/components/LocalItemInformation.vue#L254) | Unit details unavailable or changed. Refresh to review current information. | § 2,6 | Details changed or unavailable. Refresh to review. |
| [components/LocalItemInformation.vue:261](../apps/web/src/components/LocalItemInformation.vue#L261) | Stock record could not be opened. It may be unavailable or inaccessible. | § 2,6 | Couldn't open item. Try again. |
| [components/LocalItemInformation.vue:305](../apps/web/src/components/LocalItemInformation.vue#L305) | Item information could not be loaded. | § 6 | Couldn't load item type. Retry. |
| [components/LocalItemInformation.vue:318](../apps/web/src/components/LocalItemInformation.vue#L318) | Moving requires a positive recorded quantity. | § 1,2 | No items available to move |
| [components/LocalItemInformation.vue:319](../apps/web/src/components/LocalItemInformation.vue#L319) | Identifying requires positive counted stock without a batch. / Identifying requires a positive recorded quantity. | § 1,2 | Identify an item without a batch. |
| [components/LocalItemInformation.vue:320](../apps/web/src/components/LocalItemInformation.vue#L320) | Consumption requires positive, non-asset stock. | § 1,2 | Only items without individual details can be used up. |
| [components/LocalItemInformation.vue:321](../apps/web/src/components/LocalItemInformation.vue#L321) | This action requires one counted unit without a batch. / This action requires one recorded unit. | § 1,2 | Choose one item without a batch. |
| [components/LocalItemInformation.vue:403](../apps/web/src/components/LocalItemInformation.vue#L403) | Can't undo. Changed since. | § 1,5 | Changed elsewhere. Cannot undo. |
| [components/LocalItemInformation.vue:413](../apps/web/src/components/LocalItemInformation.vue#L413) | No recorded location | § 2 | No place recorded |
| [components/LocalItemInformation.vue:584](../apps/web/src/components/LocalItemInformation.vue#L584) | Edit shared product details | § 2 | Edit item type (while viewing an individual item); Edit details (on the item type page) |
| [components/LocalItemInformation.vue:594](../apps/web/src/components/LocalItemInformation.vue#L594) | Photos are shared with the catalogue item. | § 2,3 | Photos apply to the item type. |
| [components/LocalItemInformation.vue:597](../apps/web/src/components/LocalItemInformation.vue#L597) | This item at this location / All recorded stock / All owned copies | § 1,2 | This item / All stock / All owned items |
| [components/LocalItemInformation.vue:599](../apps/web/src/components/LocalItemInformation.vue#L599) | — {quantity} recorded | § 2 | {quantity} |
| [components/LocalItemInformation.vue:600](../apps/web/src/components/LocalItemInformation.vue#L600) | — {quantity} recorded | § 2 | {quantity} |
| [components/LocalItemInformation.vue:605](../apps/web/src/components/LocalItemInformation.vue#L605) | Basis: | § 1 | Measurement |
| [components/LocalItemInformation.vue:608](../apps/web/src/components/LocalItemInformation.vue#L608) | No description recorded. | § 5 | No description |
| [components/LocalItemInformation.vue:609](../apps/web/src/components/LocalItemInformation.vue#L609) | Selected stock record | § 2 | Selected item |
| [components/LocalItemInformation.vue:612](../apps/web/src/components/LocalItemInformation.vue#L612) | View all recorded stock / View all owned copies (aria: Back to all stock) | § 1,2,4 | View all stock / View all owned items; accessible name same as visible label. |
| [components/LocalItemInformation.vue:615](../apps/web/src/components/LocalItemInformation.vue#L615) | Loading stock record… | § 2 | Loading item… |
| [components/LocalItemInformation.vue:619](../apps/web/src/components/LocalItemInformation.vue#L619) | Quantity here | § 4 | Quantity |
| [components/LocalItemInformation.vue:620](../apps/web/src/components/LocalItemInformation.vue#L620) | Location | § 2 | Place |
| [components/LocalItemInformation.vue:621](../apps/web/src/components/LocalItemInformation.vue#L621) | {quantity} recorded across all stock | § 1,2 | {quantity} |
| [components/LocalItemInformation.vue:622](../apps/web/src/components/LocalItemInformation.vue#L622) | No barcodes yet | § 5 | No barcodes |
| [components/LocalItemInformation.vue:635](../apps/web/src/components/LocalItemInformation.vue#L635) | Details for this unit | § 2 | Details for this item |
| [components/LocalItemInformation.vue:637](../apps/web/src/components/LocalItemInformation.vue#L637) | Loading unit details… | § 2 | Loading details… |
| [components/LocalItemInformation.vue:646](../apps/web/src/components/LocalItemInformation.vue#L646) | Historical terms preserved | § 1 | Saved terms |
| [components/LocalItemInformation.vue:650](../apps/web/src/components/LocalItemInformation.vue#L650) | Measured stock does not have individual serial or warranty records. / Multiple units are counted together here. Identify one item to record its serial number or individual warranty without changing the total. / No recorded unit here to attach individual details to. | § 1,2,3,4 | Supplies don't have individual serial numbers or warranties. / Choose one item for individual details. / No item available |
| [components/LocalItemInformation.vue:651](../apps/web/src/components/LocalItemInformation.vue#L651) | Stock actions | § 1 | Actions |
| [components/LocalItemInformation.vue:654](../apps/web/src/components/LocalItemInformation.vue#L654) | Move items | § 4 | Move |
| [components/LocalItemInformation.vue:655](../apps/web/src/components/LocalItemInformation.vue#L655) | Consume stock | § 2,4 | Use up |
| [components/LocalItemInformation.vue:665](../apps/web/src/components/LocalItemInformation.vue#L665) | Catalogue summary | § 2 | Item type summary |
| [components/LocalItemInformation.vue:667](../apps/web/src/components/LocalItemInformation.vue#L667) | Total recorded quantity | § 2 | Total quantity |
| [components/LocalItemInformation.vue:668](../apps/web/src/components/LocalItemInformation.vue#L668) | Stock records | § 2 | Stock |
| [components/LocalItemInformation.vue:670](../apps/web/src/components/LocalItemInformation.vue#L670) | No barcodes yet | § 5 | No barcodes |
| [components/LocalItemInformation.vue:674](../apps/web/src/components/LocalItemInformation.vue#L674) | Select an item at a location below to view or edit its individual details. | § 2,3 | Select an item below for its details. |
| [components/LocalItemInformation.vue:678](../apps/web/src/components/LocalItemInformation.vue#L678) | Recorded quantities are not a physical stock confirmation. | § 2,3 | Remove system explanation; keep explicit confirmation status where relevant. |
| [components/LocalItemInformation.vue:683](../apps/web/src/components/LocalItemInformation.vue#L683) | Stock &amp; locations | § 2 | Stock &amp; places |
| [components/LocalItemInformation.vue:687](../apps/web/src/components/LocalItemInformation.vue#L687) | Item stock locations | § 2 | Places |
| [components/LocalItemInformation.vue:697](../apps/web/src/components/LocalItemInformation.vue#L697) | Loading stock locations… | § 2 | Loading places… |
| [components/LocalItemInformation.vue:702](../apps/web/src/components/LocalItemInformation.vue#L702) | No recorded placements on this page. | § 2,5 | No items on this page |
| [components/LocalItemInformation.vue:714](../apps/web/src/components/LocalItemInformation.vue#L714) | View stock record (aria; visible View) | § 2,4 | View {item} in {place} |
| [components/LocalItemInformation.vue:718](../apps/web/src/components/LocalItemInformation.vue#L718) | Whole group · not just filter matches | § 1 | Whole group, including items hidden by filters |
| [components/LocalItemInformation.vue:725](../apps/web/src/components/LocalItemInformation.vue#L725) | Move items | § 4 | Move |
| [components/LocalItemInformation.vue:731](../apps/web/src/components/LocalItemInformation.vue#L731) | Stock records | § 2 | Stock |
| [components/LocalItemInformation.vue:733](../apps/web/src/components/LocalItemInformation.vue#L733) | Catalogue notes and history | § 2 | Notes and history |
| [components/LocalItemInformation.vue:734](../apps/web/src/components/LocalItemInformation.vue#L734) | Catalogue notes | § 2 | Notes |
| [components/LocalItemInformation.vue:736](../apps/web/src/components/LocalItemInformation.vue#L736) | No catalogue notes recorded. | § 2,5 | No notes |
| [components/LocalItemInformation.vue:739](../apps/web/src/components/LocalItemInformation.vue#L739) | Item definition details | § 2 | Item type details |
| [components/LocalItemInformation.vue:740](../apps/web/src/components/LocalItemInformation.vue#L740) | Catalogue definition | § 2 | Item type |
| [components/LocalItemInformation.vue:741](../apps/web/src/components/LocalItemInformation.vue#L741) | Item metadata applies to all recorded placements. Expiry, batch and linked items are not available in this version. | § 1,2,3 | Details apply to all items of this item type. (Remove unavailable-feature roadmap.) |
| [components/LocalItemInformation.vue:742](../apps/web/src/components/LocalItemInformation.vue#L742) | Edit catalogue definition | § 2 | Edit |
| [components/LocalItemTextForm.vue:47](../apps/web/src/components/LocalItemTextForm.vue#L47) | Save could not be confirmed or the item changed. Review the current item before editing again. | § 1,6 | Save not confirmed or item type changed. Review before editing again. |
| [components/LocalItemTextForm.vue:49](../apps/web/src/components/LocalItemTextForm.vue#L49) | The request is too large. Shorten the text and try again. | § 1,6 | Text too long. Shorten it and try again. |
| [components/LocalItemTextForm.vue:50](../apps/web/src/components/LocalItemTextForm.vue#L50) | Unable to save. | § 6 | Couldn't save. Try again. |
| [components/LocalItemTextForm.vue:63](../apps/web/src/components/LocalItemTextForm.vue#L63) | These fields are shared household information for the catalogue definition, not a specific stock record. Do not enter private or gift information. | § 1,2,3 | For {name}. Notes apply to all items of this item type. Do not enter private or gift information. |
| [components/LocalItemTextForm.vue:66](../apps/web/src/components/LocalItemTextForm.vue#L66) | Description (optional) | § 3 | Description |
| [components/LocalItemTextForm.vue:68](../apps/web/src/components/LocalItemTextForm.vue#L68) | Catalogue notes (optional) | § 2,3 | Notes |
| [components/LocalItemTextForm.vue:70](../apps/web/src/components/LocalItemTextForm.vue#L70) | Up to 500 characters per field. Clear a field to remove its text. Stock and placement notes are not changed. | § 1,2,3 | Up to 500 characters per field. Clear a field to remove its text. |
| [components/LocalReferenceManager.vue:83](../apps/web/src/components/LocalReferenceManager.vue#L83) | Storage locations / Item catalogue | § 2 | Places / Item types |
| [components/LocalReferenceManager.vue:120](../apps/web/src/components/LocalReferenceManager.vue#L120) | Records could not be loaded. Try again. | § 2,6 | Couldn't load list. Try again. |
| [components/LocalReferenceManager.vue:130](../apps/web/src/components/LocalReferenceManager.vue#L130) | Catalogue measurement basis unavailable. Refresh before editing. | § 1,2,6 | Measurement unavailable. Refresh before editing. |
| [components/LocalReferenceManager.vue:202](../apps/web/src/components/LocalReferenceManager.vue#L202) | The linked location could not be refreshed. Review current records before editing again. | § 2,6 | Couldn't refresh place. Review before editing. |
| [components/LocalReferenceManager.vue:213](../apps/web/src/components/LocalReferenceManager.vue#L213) | Review the current records before repeating an unconfirmed action. | § 1,2,6 | Save not confirmed. Check the list before trying again. |
| [components/LocalReferenceManager.vue:226](../apps/web/src/components/LocalReferenceManager.vue#L226) | Saved to Comb. | § 5 | Saved |
| [components/LocalReferenceManager.vue:238](../apps/web/src/components/LocalReferenceManager.vue#L238) | The safe retry window ended. Review existing records before creating another. | § 1,2,6 | Check the list before creating another. |
| [components/LocalReferenceManager.vue:268](../apps/web/src/components/LocalReferenceManager.vue#L268) | Use the location creation form. | § 2 | Use Add place. |
| [components/LocalReferenceManager.vue:292](../apps/web/src/components/LocalReferenceManager.vue#L292) | Saved to Comb. | § 5 | Saved |
| [components/LocalReferenceManager.vue:302](../apps/web/src/components/LocalReferenceManager.vue#L302) | Save could not be confirmed or the record changed. Review the current record before editing again. | § 1,2,6 | Save not confirmed or changed elsewhere. Review before editing. |
| [components/LocalReferenceManager.vue:304](../apps/web/src/components/LocalReferenceManager.vue#L304) | Creation could not be confirmed. Retry the same request or review existing records. | § 1,2,6 | Creation not confirmed. Retry or review the list. |
| [components/LocalReferenceManager.vue:308](../apps/web/src/components/LocalReferenceManager.vue#L308) | Unable to save. | § 6 | Couldn't save. Try again. |
| [components/LocalReferenceManager.vue:319](../apps/web/src/components/LocalReferenceManager.vue#L319) | No category or UPC | § 2 | No category or barcode |
| [components/LocalReferenceManager.vue:348](../apps/web/src/components/LocalReferenceManager.vue#L348) | + Add location / + Add catalogue item | § 2 | + Add place / + Add (accessible name: Add item type) |
| [components/LocalReferenceManager.vue:351](../apps/web/src/components/LocalReferenceManager.vue#L351) | records | § 2 | {n} results |
| [components/LocalReferenceManager.vue:352](../apps/web/src/components/LocalReferenceManager.vue#L352) | Create rooms, shelves and nested storage locations. / Define items once, then record quantities when packing. Creating a definition does not add stock. | § 2,3 | Create rooms and shelves. / Define an item type once, then add items when packing. |
| [components/LocalReferenceManager.vue:354](../apps/web/src/components/LocalReferenceManager.vue#L354) | Browse recorded stock | § 2 | Browse stock |
| [components/LocalReferenceManager.vue:357](../apps/web/src/components/LocalReferenceManager.vue#L357) | Loading records… | § 2 | Loading… |
| [components/LocalReferenceManager.vue:359](../apps/web/src/components/LocalReferenceManager.vue#L359) | Location hierarchy may be incomplete. Missing parent paths are not assumed to be top-level locations. | § 1,2,3 | Some parent places unavailable. |
| [components/LocalReferenceManager.vue:362](../apps/web/src/components/LocalReferenceManager.vue#L362) | Location hierarchy | § 2 | Places |
| [components/LocalReferenceManager.vue:363](../apps/web/src/components/LocalReferenceManager.vue#L363) | No locations recorded. | § 2,5 | No places |
| [components/LocalReferenceManager.vue:373](../apps/web/src/components/LocalReferenceManager.vue#L373) | Location details | § 2 | Place details |
| [components/LocalReferenceManager.vue:378](../apps/web/src/components/LocalReferenceManager.vue#L378) | More location photographs | § 2 | More place photos |
| [components/LocalReferenceManager.vue:383](../apps/web/src/components/LocalReferenceManager.vue#L383) | Child locations | § 2 | Places inside |
| [components/LocalReferenceManager.vue:385](../apps/web/src/components/LocalReferenceManager.vue#L385) | Child locations may be unavailable. / No recorded child locations. | § 2,5 | Some places unavailable / No places inside |
| [components/LocalReferenceManager.vue:391](../apps/web/src/components/LocalReferenceManager.vue#L391) | Select a location to view its details. | § 2 | Select a place to view its details. |
| [components/LocalReferenceManager.vue:395](../apps/web/src/components/LocalReferenceManager.vue#L395) | No records on this page. | § 2,5 | No results on this page |
| [components/LocalReferenceManager.vue:411](../apps/web/src/components/LocalReferenceManager.vue#L411) | Edit reference record | § 1,2 | Edit details |
| [components/LocalReferenceManager.vue:418](../apps/web/src/components/LocalReferenceManager.vue#L418) | Renaming does not move the location or its contents. | § 2,3 | Renaming does not move the place or its contents. |
| [components/LocalReferenceManager.vue:422](../apps/web/src/components/LocalReferenceManager.vue#L422) | Barcode (optional) | § 3 | Barcode |
| [components/LocalReferenceManager.vue:427](../apps/web/src/components/LocalReferenceManager.vue#L427) | (fixed after creation). | § 1,3 | Measurement (cannot change after creation). |
| [components/LocalReferenceManager.vue:428](../apps/web/src/components/LocalReferenceManager.vue#L428) | Changes to this item definition apply wherever the item is recorded. To change its location, use Move items. | § 2,3 | Changes apply to all items of this item type. Move items to change their place. |
| [components/LocalReferenceManager.vue:433](../apps/web/src/components/LocalReferenceManager.vue#L433) | Retry same request | § 1 | Retry save |
| [components/LocalReferenceManager.vue:435](../apps/web/src/components/LocalReferenceManager.vue#L435) | Review existing records | § 2 | Review list |
| [components/LocalReferenceManager.vue:437](../apps/web/src/components/LocalReferenceManager.vue#L437) | Leaving loses the in-memory draft and retry key. Review existing records before repeating an uncertain action. | § 1,2,3 | Check the list before retrying an unconfirmed save. |
| [components/LocalTypeBarcodes.vue:76](../apps/web/src/components/LocalTypeBarcodes.vue#L76) | Save not confirmed. Barcodes could not be reloaded. / Barcodes could not be loaded. | § 6 | Save not confirmed. Couldn't reload barcodes. Retry. / Couldn't load barcodes. Retry. |
| [components/LocalTypeBarcodes.vue:146](../apps/web/src/components/LocalTypeBarcodes.vue#L146) | No barcodes yet | § 5 | No barcodes |
| [components/LocalTypeDetails.vue:98](../apps/web/src/components/LocalTypeDetails.vue#L98) | Save not confirmed. Details could not be reloaded. / Details could not be loaded. | § 6 | Save not confirmed. Couldn't reload details. Retry. / Couldn't load details. Retry. |
| [components/LocalTypeDetails.vue:232](../apps/web/src/components/LocalTypeDetails.vue#L232) | No details yet | § 5 | No details |
| [components/LocalTypeDetails.vue:265](../apps/web/src/components/LocalTypeDetails.vue#L265) | Unit (optional) | § 3 | Unit |
| [components/LocalTypeDetails.vue:278](../apps/web/src/components/LocalTypeDetails.vue#L278) | Removing options: Cannot undo | § 5 | Cannot undo option removal |

### Places

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/LocalLocationContents.vue:38](../apps/web/src/components/LocalLocationContents.vue#L38) | Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }) | § 7 | 28 Dec 2027, 14:05 |
| [components/LocalLocationContents.vue:47](../apps/web/src/components/LocalLocationContents.vue#L47) | Directly assigned here, excluding child locations and loose stock. A recorded location is not a physical sighting. | § 2,3,4 | Boxes assigned directly to this place (not places inside it). |
| [components/LocalLocationContents.vue:51](../apps/web/src/components/LocalLocationContents.vue#L51) | No boxes directly assigned here. | § 2,4,5 | No boxes assigned |
| [components/LocalLocationContents.vue:57](../apps/web/src/components/LocalLocationContents.vue#L57) | formatTime(row.confirmation.recordedAt) (locale-dependent) | § 7 | Use shared timestamp component. |
| [components/LocalLocationContents.vue:58](../apps/web/src/components/LocalLocationContents.vue#L58) | Not physically confirmed at this location | § 2,5 | Not confirmed at this place |
| [components/LocalLocationCreate.vue:55](../apps/web/src/components/LocalLocationCreate.vue#L55) | Choose a parent location in this inventory. | § 2 | Choose a parent place. |
| [components/LocalLocationCreate.vue:62](../apps/web/src/components/LocalLocationCreate.vue#L62) | Unable to resolve this location label. Try again. | § 2,6 | Label not found. Scan another. |
| [components/LocalLocationCreate.vue:73](../apps/web/src/components/LocalLocationCreate.vue#L73) | The safe retry window ended. Review existing locations before creating another. | § 1,2,6 | Check existing places before creating another. |
| [components/LocalLocationCreate.vue:80](../apps/web/src/components/LocalLocationCreate.vue#L80) | Choose a top-level location or select its parent. | § 2 | Choose a top-level place or its parent. |
| [components/LocalLocationCreate.vue:97](../apps/web/src/components/LocalLocationCreate.vue#L97) | Creation response did not match this inventory. Review existing locations. | § 1,2,6 | Creation not confirmed. Check existing places. |
| [components/LocalLocationCreate.vue:107](../apps/web/src/components/LocalLocationCreate.vue#L107) | Creation could not be confirmed. Retry the same request or review existing locations. | § 1,2,6 | Creation not confirmed. Retry or check existing places. |
| [components/LocalLocationCreate.vue:110](../apps/web/src/components/LocalLocationCreate.vue#L110) | Unable to create location. | § 2,6 | Couldn't create place. Try again. |
| [components/LocalLocationCreate.vue:117](../apps/web/src/components/LocalLocationCreate.vue#L117) | Add location | § 2 | Add place |
| [components/LocalLocationCreate.vue:118](../apps/web/src/components/LocalLocationCreate.vue#L118) | Create location | § 2 | Create place |
| [components/LocalLocationCreate.vue:119](../apps/web/src/components/LocalLocationCreate.vue#L119) | Create a room, shelf or other physical location. Creating a location does not move or add inventory. | § 2,3 | Add a room, shelf or other place. |
| [components/LocalLocationCreate.vue:124](../apps/web/src/components/LocalLocationCreate.vue#L124) | Location hierarchy | § 2 | Place hierarchy |
| [components/LocalLocationCreate.vue:125](../apps/web/src/components/LocalLocationCreate.vue#L125) | Within another location | § 2 | Within another place |
| [components/LocalLocationCreate.vue:127](../apps/web/src/components/LocalLocationCreate.vue#L127) | Parent location | § 2 | Parent place |
| [components/LocalLocationCreate.vue:133](../apps/web/src/components/LocalLocationCreate.vue#L133) | Retry same request | § 1 | Retry save |
| [components/LocalLocationCreate.vue:135](../apps/web/src/components/LocalLocationCreate.vue#L135) | Review existing locations | § 2 | Review existing places |
| [components/LocalLocationCreate.vue:137](../apps/web/src/components/LocalLocationCreate.vue#L137) | Review discards the in-memory retry key. Search for the location before creating another. | § 1,2,3 | Check existing places before trying again. |
| [components/LocalLocationGallery.vue:172](../apps/web/src/components/LocalLocationGallery.vue#L172) | Custom location photograph | § 2 | Place photo |
| [components/LocalLocationGallery.vue:174](../apps/web/src/components/LocalLocationGallery.vue#L174) | Custom location photograph | § 2 | Place photo |
| [components/LocalLocationGallery.vue:176](../apps/web/src/components/LocalLocationGallery.vue#L176) | Selected gallery artwork unavailable. | § 5 | Selected image unavailable |
| [components/LocalLocationGallery.vue:177](../apps/web/src/components/LocalLocationGallery.vue#L177) | No room image selected. | § 5 | No room image |
| [components/LocalLocationGallery.vue:181](../apps/web/src/components/LocalLocationGallery.vue#L181) | Gallery artwork is not installed in this build. | § 1 | Gallery images unavailable |
| [components/LocalLocationGallery.vue:183](../apps/web/src/components/LocalLocationGallery.vue#L183) | Matching names appear first. Choose a system or household photo as the shared room image, or upload a new one. | § 1,3 | Choose a gallery or household photo, or upload one. |
| [components/LocalLocationGallery.vue:195](../apps/web/src/components/LocalLocationGallery.vue#L195) | JPEG or PNG up to 25 MiB. Photos are resized on this device before upload. HEIC is not supported. | § 1,3,7 | JPEG or PNG up to 25MiB. HEIC not supported. |
| [components/LocalLocationPicker.vue:28](../apps/web/src/components/LocalLocationPicker.vue#L28) | Selected location (details unavailable) | § 2 | Selected place (details unavailable) |
| [components/LocalLocationPicker.vue:66](../apps/web/src/components/LocalLocationPicker.vue#L66) | Unable to load locations. Try again. | § 2,6 | Couldn't load places. Try again. |
| [components/LocalLocationPicker.vue:142](../apps/web/src/components/LocalLocationPicker.vue#L142) | Search or select a location | § 2 | Search or select a place |
| [components/LocalLocationPicker.vue:147](../apps/web/src/components/LocalLocationPicker.vue#L147) | No eligible locations | § 2 | No eligible places |
| [components/LocalLocationPicker.vue:148](../apps/web/src/components/LocalLocationPicker.vue#L148) | Location matches | § 2 | Place matches |
| [components/LocalLocationPicker.vue:149](../apps/web/src/components/LocalLocationPicker.vue#L149) | Browse all locations | § 2 | Browse all places |
| [components/LocalLocationPicker.vue:150](../apps/web/src/components/LocalLocationPicker.vue#L150) | Cached choices may be incomplete. Search or browse all locations. | § 1,2,3 | Search or browse all places for more matches. |
| [components/LocalLocationPicker.vue:151](../apps/web/src/components/LocalLocationPicker.vue#L151) | + New location | § 2 | + New place |
| [components/LocalMediaGallery.vue:43](../apps/web/src/components/LocalMediaGallery.vue#L43) | Location photos | § 2 | Place photos |
| [components/LocalMediaGallery.vue:197](../apps/web/src/components/LocalMediaGallery.vue#L197) | No location photo available | § 2 | No place photo |
| [components/LocalMediaGallery.vue:203](../apps/web/src/components/LocalMediaGallery.vue#L203) | Unavailable (visible; aria: View photo: {title}) | § 4 | Unavailable — {photo name} when preview is absent; View photo: {name} otherwise. |
| [components/LocalMediaGallery.vue:212](../apps/web/src/components/LocalMediaGallery.vue#L212) | Take a photo or choose a JPEG or PNG up to 25 MiB. Photos are resized on this device before upload. HEIC is not supported. New uploads appear in your library; household sharing is the default. | § 1,3,7 | JPEG or PNG up to 25MiB. HEIC not supported. Photos go in your library and are shared by default. |
| [components/LocalMediaGallery.vue:232](../apps/web/src/components/LocalMediaGallery.vue#L232) | Replacing or removing affects this resource only. The original stays in the library. | § 1,3 | The original photo stays in your library. |
| [components/LocalMediaPicker.vue:74](../apps/web/src/components/LocalMediaPicker.vue#L74) | System, household and your private photographs appear together. Origin category does not restrict reuse. | § 1,3 | Choose from shared, system or private photos. |
| [components/LocalMediaPicker.vue:84](../apps/web/src/components/LocalMediaPicker.vue#L84) | Best title matches for “{query}” first. Other available photos remain in the library. | § 1,3 | Best title matches first. |
| [components/LocalMediaPicker.vue:88](../apps/web/src/components/LocalMediaPicker.vue#L88) | No photographs on this page. / No available photographs in the library. | § 5 | No photos on this page / No photos in library |
| [components/views/LocationsView.vue:39](../apps/web/src/components/views/LocationsView.vue#L39) | Locations | § 2 | Places |
| [components/views/LocationsView.vue:51](../apps/web/src/components/views/LocationsView.vue#L51) | Place boxes — location first | § 2 | Place boxes — place first |
| [locationPath.ts:13](../apps/web/src/locationPath.ts#L13) | Hierarchy unavailable | § 1 | Parent place unavailable |
| [locationPath.ts:16](../apps/web/src/locationPath.ts#L16) | Location name unavailable | § 2 | Place name unavailable |

### Boxes

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/LocalBoxActivity.vue:21](../apps/web/src/components/LocalBoxActivity.vue#L21) | Location confirmed | § 2 | Place confirmed |
| [components/LocalBoxActivity.vue:41](../apps/web/src/components/LocalBoxActivity.vue#L41) | Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }) | § 7 | 28 Dec 2027, 14:05 |
| [components/LocalBoxActivity.vue:47](../apps/web/src/components/LocalBoxActivity.vue#L47) | Box activity | § 2 | Box history |
| [components/LocalBoxActivity.vue:48](../apps/web/src/components/LocalBoxActivity.vue#L48) | Activity | § 2 | History |
| [components/LocalBoxActivity.vue:49](../apps/web/src/components/LocalBoxActivity.vue#L49) | Recorded box changes and physical confirmations. Imported history, digital views, scans and individual stock transfers are not included in this timeline. | § 1,2,3 | Box changes and confirmations. Imported history and transfers aren't included. |
| [components/LocalBoxActivity.vue:50](../apps/web/src/components/LocalBoxActivity.vue#L50) | Loading activity… | § 2 | Loading history… |
| [components/LocalBoxActivity.vue:51](../apps/web/src/components/LocalBoxActivity.vue#L51) | Activity unavailable. | § 2,6 | Couldn't load history. Retry. |
| [components/LocalBoxActivity.vue:53](../apps/web/src/components/LocalBoxActivity.vue#L53) | No recorded activity on this page. | § 2,5 | No history on this page |
| [components/LocalBoxActivity.vue:57](../apps/web/src/components/LocalBoxActivity.vue#L57) | date(event.occurredAt) (locale-dependent) | § 7 | Use shared timestamp component. |
| [components/LocalBoxActivity.vue:60](../apps/web/src/components/LocalBoxActivity.vue#L60) | Activity | § 2 | History |
| [components/LocalBoxActivity.vue:61](../apps/web/src/components/LocalBoxActivity.vue#L61) | Refresh activity | § 2 | Refresh history |
| [components/LocalConfirmationStatus.vue:45](../apps/web/src/components/LocalConfirmationStatus.vue#L45) | Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }) | § 7 | 28 Dec 2027, 14:05 |
| [components/LocalConfirmationStatus.vue:52](../apps/web/src/components/LocalConfirmationStatus.vue#L52) | Physical location confirmation | § 1,2 | Place confirmation |
| [components/LocalConfirmationStatus.vue:54](../apps/web/src/components/LocalConfirmationStatus.vue#L54) | Last physically confirmed | § 1 | Last confirmed |
| [components/LocalConfirmationStatus.vue:55](../apps/web/src/components/LocalConfirmationStatus.vue#L55) | No expected location assigned. | § 2,5 | No expected place |
| [components/LocalConfirmationStatus.vue:57](../apps/web/src/components/LocalConfirmationStatus.vue#L57) | Confirmation status unavailable. | § 5 | Confirmation unavailable |
| [components/LocalConfirmationStatus.vue:60](../apps/web/src/components/LocalConfirmationStatus.vue#L60) | formatTime(confirmation.recordedAt) (locale-dependent) | § 7 | Use shared timestamp component. |
| [components/LocalConfirmationStatus.vue:61](../apps/web/src/components/LocalConfirmationStatus.vue#L61) | · time recorded by Comb | § 1,3 | At {place} |
| [components/LocalConfirmationStatus.vue:63](../apps/web/src/components/LocalConfirmationStatus.vue#L63) | Not confirmed at the current location. | § 2,5 | Not confirmed at current place |
| [components/LocalConfirmationStatus.vue:64](../apps/web/src/components/LocalConfirmationStatus.vue#L64) | Confirmation status not loaded. | § 5 | Confirmation not loaded |
| [components/LocalConfirmationStatus.vue:65](../apps/web/src/components/LocalConfirmationStatus.vue#L65) | Location details unavailable; cannot confirm yet. | § 2,5 | Place unavailable. Cannot confirm. |
| [components/LocalConfirmationStatus.vue:66](../apps/web/src/components/LocalConfirmationStatus.vue#L66) | A sighting confirms the box location, not its contents. | § 1,2,3 | Confirm the box's place, not its contents. |
| [components/LocalConfirmationStatus.vue:71](../apps/web/src/components/LocalConfirmationStatus.vue#L71) | Confirm location | § 2 | Confirm place |
| [components/LocalContainerForm.vue:92](../apps/web/src/components/LocalContainerForm.vue#L92) | Choose a location in this inventory. | § 2 | Choose a place in this inventory. |
| [components/LocalContainerForm.vue:99](../apps/web/src/components/LocalContainerForm.vue#L99) | Unable to resolve this location label. Try again. | § 2,6 | Place label not found. Scan another. |
| [components/LocalContainerForm.vue:110](../apps/web/src/components/LocalContainerForm.vue#L110) | Creation response did not match this inventory. Review existing locations. | § 1,2,6 | Creation not confirmed. Check existing places. |
| [components/LocalContainerForm.vue:121](../apps/web/src/components/LocalContainerForm.vue#L121) | Choose a location or clear the search to leave it unassigned. | § 2 | Choose a place or clear the search. |
| [components/LocalContainerForm.vue:128](../apps/web/src/components/LocalContainerForm.vue#L128) | The safe retry window has ended. Review existing boxes before creating another. | § 1,6 | Check existing boxes before creating another. |
| [components/LocalContainerForm.vue:138](../apps/web/src/components/LocalContainerForm.vue#L138) | No metadata changes to save. | § 2,5 | No changes to save |
| [components/LocalContainerForm.vue:165](../apps/web/src/components/LocalContainerForm.vue#L165) | This box changed since you opened it. Review the current box before editing again. | § 1,6 | Box changed elsewhere. Review before editing. |
| [components/LocalContainerForm.vue:166](../apps/web/src/components/LocalContainerForm.vue#L166) | Save could not be confirmed. Review the current box before editing again. | § 1,6 | Save not confirmed. Review box before editing. |
| [components/LocalContainerForm.vue:168](../apps/web/src/components/LocalContainerForm.vue#L168) | Creation could not be confirmed. Retry the same request or review existing boxes before starting another. | § 1,6 | Creation not confirmed. Retry or check existing boxes. |
| [components/LocalContainerForm.vue:186](../apps/web/src/components/LocalContainerForm.vue#L186) | A title or short summary is enough to get started. Label setup is a separate step; no QR label or item list required. | § 1,3 | Enter a title or summary. Add a label later. |
| [components/LocalContainerForm.vue:189](../apps/web/src/components/LocalContainerForm.vue#L189) | Title (optional) | § 3 | Title |
| [components/LocalContainerForm.vue:191](../apps/web/src/components/LocalContainerForm.vue#L191) | Contents summary (optional) | § 3 | Contents summary |
| [components/LocalContainerForm.vue:194](../apps/web/src/components/LocalContainerForm.vue#L194) | Expected location | § 2 | Expected place |
| [components/LocalContainerForm.vue:198](../apps/web/src/components/LocalContainerForm.vue#L198) | Location and contents movement are separate actions. Box number stays unchanged. | § 2,3 | Move a box separately from its contents. |
| [components/LocalContainerForm.vue:200](../apps/web/src/components/LocalContainerForm.vue#L200) | Hide optional details / Add physical and contents details | § 1,3 | Hide details / Add details |
| [components/LocalContainerForm.vue:203](../apps/web/src/components/LocalContainerForm.vue#L203) | Physical type | § 1 | Box type |
| [components/LocalContainerForm.vue:213](../apps/web/src/components/LocalContainerForm.vue#L213) | A descriptive note, not an access permission. | § 1,3 | Remove system explanation; keep Stored for label. |
| [components/LocalContainerForm.vue:214](../apps/web/src/components/LocalContainerForm.vue#L214) | Contents knowledge | § 1 | Contents status |
| [components/LocalContainerForm.vue:215](../apps/web/src/components/LocalContainerForm.vue#L215) | Contents knowledge | § 1 | Contents status |
| [components/LocalContainerForm.vue:219](../apps/web/src/components/LocalContainerForm.vue#L219) | Your assessment, not a count or automatic completeness check. | § 1,3 | Choose how much of the box's contents you know. |
| [components/LocalContainerForm.vue:225](../apps/web/src/components/LocalContainerForm.vue#L225) | Retry same request / Save changes | § 1 | Retry save / Save |
| [components/LocalContainerForm.vue:229](../apps/web/src/components/LocalContainerForm.vue#L229) | Review before repeating an uncertain action. Leaving this form discards the in-memory draft and retry key. | § 1,3 | Check the box before retrying an unconfirmed save. |
| [components/LocalLabelPreview.vue:29](../apps/web/src/components/LocalLabelPreview.vue#L29) | value.replace('x', ' × ') + ' mm' | § 7 | 50 × 30mm |
| [components/LocalLabelPreview.vue:77](../apps/web/src/components/LocalLabelPreview.vue#L77) | Print QR label | § 2 | Print label |
| [components/LocalLabelPreview.vue:79](../apps/web/src/components/LocalLabelPreview.vue#L79) | Print QR label | § 2 | Print label |
| [components/LocalLabelPreview.vue:102](../apps/web/src/components/LocalLabelPreview.vue#L102) | Generating a QR does not print, attach or confirm a physical label. In system printing, select matching media, actual size (100%), no margins or headers. Long text may be clipped; scan the QR for live details. Printer calibration is not verified. | § 1,3 | Choose matching label size, actual size (100%), no margins or headers. Check text fits before printing. |
| [components/views/BoxView.vue:105](../apps/web/src/components/views/BoxView.vue#L105) | Packing link (visible; aria: Open packing link) | § 4 | Packing link (or Packing link for this box) |
| [components/views/BoxView.vue:110](../apps/web/src/components/views/BoxView.vue#L110) | This link selects a box only. Choose Add items to box to start or resume packing with your own account. | § 1,3 | Choose Add items to box to start or resume packing. |
| [components/views/BoxView.vue:113](../apps/web/src/components/views/BoxView.vue#L113) | Confirm this box's location | § 2 | Confirm this box's place |
| [components/views/BoxView.vue:114](../apps/web/src/components/views/BoxView.vue#L114) | Only confirm if you can physically see this box at its current expected location. Check the status below before opening confirmation. | § 2,3 | Confirm only if you can see the box at its expected place. |
| [components/views/BoxView.vue:128](../apps/web/src/components/views/BoxView.vue#L128) | No summary recorded. | § 5 | No summary |
| [components/views/BoxView.vue:131](../apps/web/src/components/views/BoxView.vue#L131) | Recorded box information | § 2 | Box information |
| [components/views/BoxView.vue:132](../apps/web/src/components/views/BoxView.vue#L132) | Expected location | § 2 | Expected place |
| [components/views/BoxView.vue:133](../apps/web/src/components/views/BoxView.vue#L133) | Recorded placements | § 2 | Items |
| [components/views/BoxView.vue:137](../apps/web/src/components/views/BoxView.vue#L137) | Contents knowledge | § 1 | Contents status |
| [components/views/BoxView.vue:154](../apps/web/src/components/views/BoxView.vue#L154) | Activity | § 2 | History |
| [components/views/BoxView.vue:162](../apps/web/src/components/views/BoxView.vue#L162) | Add items not yet recorded, move items between locations, or edit shared item details. | § 2,3 | Add new items, move existing items, or edit item type details. |
| [components/views/BoxView.vue:163](../apps/web/src/components/views/BoxView.vue#L163) | No recorded contents on this page. This does not establish that the box is empty. | § 1,2,5 | No contents listed on this page |
| [components/views/BoxView.vue:169](../apps/web/src/components/views/BoxView.vue#L169) | stockQuantityText(placement.quantity) → 500 g / × 4 | § 7 | 500g / ×4 |
| [components/views/BoxView.vue:172](../apps/web/src/components/views/BoxView.vue#L172) | Move items | § 4 | Move |
| [components/views/BoxView.vue:173](../apps/web/src/components/views/BoxView.vue#L173) | Edit shared product details | § 1,4 | Edit item type |
| [components/views/BoxView.vue:174](../apps/web/src/components/views/BoxView.vue#L174) | View item | § 4 | View |
| [components/views/LabelsView.vue:13](../apps/web/src/components/views/LabelsView.vue#L13) | Find an existing QR label to open its box or location. Preview and print labels from the corresponding record. | § 1,2,3 | Scan a label to open its box or place. Print from its details. |

### Stock and details

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/LocalConsumeStock.vue:73](../apps/web/src/components/LocalConsumeStock.vue#L73) | Stock details could not be loaded. | § 6 | Couldn't load stock. Retry. |
| [components/LocalConsumeStock.vue:87](../apps/web/src/components/LocalConsumeStock.vue#L87) | Retry window expired. Review current stock before any new action. | § 1,6 | Check current stock before trying again. |
| [components/LocalConsumeStock.vue:107](../apps/web/src/components/LocalConsumeStock.vue#L107) | Consumption could not be confirmed. Retry the same request or review current stock. | § 1,6 | Use not confirmed. Retry or review stock. |
| [components/LocalConsumeStock.vue:110](../apps/web/src/components/LocalConsumeStock.vue#L110) | Consumption could not be completed. Review current stock before trying again. | § 1,6 | Couldn't use up items. Check stock before trying again. |
| [components/LocalConsumeStock.vue:118](../apps/web/src/components/LocalConsumeStock.vue#L118) | Consume stock — | § 1,2 | Use up stock |
| [components/LocalConsumeStock.vue:123](../apps/web/src/components/LocalConsumeStock.vue#L123) | Consume stock | § 1 | Use up stock |
| [components/LocalConsumeStock.vue:124](../apps/web/src/components/LocalConsumeStock.vue#L124) | currently recorded in this stock record. | § 2 | {quantity} available |
| [components/LocalConsumeStock.vue:124](../apps/web/src/components/LocalConsumeStock.vue#L124) | quantityText(state.quantity) → 500 g | § 7 | 500g |
| [components/LocalConsumeStock.vue:129](../apps/web/src/components/LocalConsumeStock.vue#L129) | Quantity to consume | § 1 | Quantity to use |
| [components/LocalConsumeStock.vue:133](../apps/web/src/components/LocalConsumeStock.vue#L133) | Quantity to consume | § 1 | Quantity to use |
| [components/LocalConsumeStock.vue:134](../apps/web/src/components/LocalConsumeStock.vue#L134) | consumption quantity | § 1 | Quantity to use |
| [components/LocalConsumeStock.vue:136](../apps/web/src/components/LocalConsumeStock.vue#L136) | Remaining after consumption: | § 1 | Remaining |
| [components/LocalConsumeStock.vue:136](../apps/web/src/components/LocalConsumeStock.vue#L136) | quantityText(remaining) → 500 g | § 7 | 500g |
| [components/LocalConsumeStock.vue:137](../apps/web/src/components/LocalConsumeStock.vue#L137) | This reduces actual stock. Batch, location and intended use are retained. It does not record a sale or move. This action cannot be undone here. | § 1,2,3,4,5 | Reduces this quantity; does not move items or record a sale. Cannot undo |
| [components/LocalConsumeStock.vue:138](../apps/web/src/components/LocalConsumeStock.vue#L138) | Retry consumption / Confirm consumption | § 1,4 | Retry / Use up |
| [components/LocalConsumeStock.vue:140](../apps/web/src/components/LocalConsumeStock.vue#L140) | Only positive recorded stock without an individually identified asset can be consumed. | § 1,2,3 | Only stock without individual details can be used up. |
| [components/LocalIndividualAsset.vue:61](../apps/web/src/components/LocalIndividualAsset.vue#L61) | Individual details require positive counted stock without a batch. Review current stock. | § 1,2,6 | Choose counted items without a batch. Review stock. |
| [components/LocalIndividualAsset.vue:73](../apps/web/src/components/LocalIndividualAsset.vue#L73) | Asset details could not be loaded. | § 2,6 | Couldn't load item details. Retry. |
| [components/LocalIndividualAsset.vue:106](../apps/web/src/components/LocalIndividualAsset.vue#L106) | Save could not be confirmed or the placement changed. Review current stock before editing again. | § 1,2,6 | Save not confirmed or stock changed. Review before editing. |
| [components/LocalIndividualAsset.vue:108](../apps/web/src/components/LocalIndividualAsset.vue#L108) | Unable to save asset details. Check the fields and your permission. | § 2,6 | Couldn't save details. Check fields and try again. |
| [components/LocalIndividualAsset.vue:122](../apps/web/src/components/LocalIndividualAsset.vue#L122) | Track this particular physical unit, not every item in the catalogue. No change to total quantity or location. Ordinary household information only. | § 1,2,3 | Add details for one item, not all items of this item type. Do not enter private information. |
| [components/LocalIndividualAsset.vue:123](../apps/web/src/components/LocalIndividualAsset.vue#L123) | Loading asset details… | § 2 | Loading details… |
| [components/LocalIndividualAsset.vue:126](../apps/web/src/components/LocalIndividualAsset.vue#L126) | The recorded quantity or identity changed. Review current stock. | § 2,5 | Stock changed. Review current stock. |
| [components/LocalIndividualAsset.vue:127](../apps/web/src/components/LocalIndividualAsset.vue#L127) | Individual asset details | § 2 | Individual details |
| [components/LocalIndividualAsset.vue:128](../apps/web/src/components/LocalIndividualAsset.vue#L128) | Separate one of {quantity} units for individual details. {remaining} will remain grouped at this location; the total stays {total}. Nothing moves or is added. | § 1,2,3 | Give one of {n} items its own details. The remaining {n} stay grouped. |
| [components/LocalIndividualAsset.vue:131](../apps/web/src/components/LocalIndividualAsset.vue#L131) | Serial number (optional) | § 3 | Serial number |
| [components/LocalIndividualAsset.vue:133](../apps/web/src/components/LocalIndividualAsset.vue#L133) | Model number (optional) | § 3 | Model number |
| [components/LocalIndividualAsset.vue:135](../apps/web/src/components/LocalIndividualAsset.vue#L135) | Clearing a field does not remove the asset identity. Both fields may be blank. | § 1,2,3 | Clearing both fields keeps the item individually tracked. |
| [components/LocalIndividualAsset.vue:137](../apps/web/src/components/LocalIndividualAsset.vue#L137) | Save details for this unit | § 2,4 | Save details |
| [components/LocalItemActivity.vue:53](../apps/web/src/components/LocalItemActivity.vue#L53) | Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }) | § 7 | 28 Dec 2027, 14:05 |
| [components/LocalItemActivity.vue:60](../apps/web/src/components/LocalItemActivity.vue#L60) | Item activity | § 2 | Item type history |
| [components/LocalItemActivity.vue:61](../apps/web/src/components/LocalItemActivity.vue#L61) | Activity history | § 2 | History |
| [components/LocalItemActivity.vue:62](../apps/web/src/components/LocalItemActivity.vue#L62) | Recorded catalogue and stock actions, not current physical inventory. Private media, imported history, scans, digital views and whole-box moves are not included. | § 1,2,3 | Item type and stock changes. Imported history and whole-box moves aren't included. |
| [components/LocalItemActivity.vue:63](../apps/web/src/components/LocalItemActivity.vue#L63) | Loading activity… | § 2 | Loading history… |
| [components/LocalItemActivity.vue:64](../apps/web/src/components/LocalItemActivity.vue#L64) | Activity unavailable. | § 2,6 | Couldn't load history. Retry. |
| [components/LocalItemActivity.vue:66](../apps/web/src/components/LocalItemActivity.vue#L66) | No recorded activity on this page. | § 2,5 | No history on this page |
| [components/LocalItemActivity.vue:70](../apps/web/src/components/LocalItemActivity.vue#L70) | quantityText(event.quantity) → 500 g; date(event.occurredAt) → locale-dependent | § 7 | 500g; shared date component |
| [components/LocalItemActivity.vue:73](../apps/web/src/components/LocalItemActivity.vue#L73) | Item activity | § 2 | Item type history |
| [components/LocalItemActivity.vue:74](../apps/web/src/components/LocalItemActivity.vue#L74) | Refresh activity | § 2 | Refresh history |
| [components/LocalItemInformation.vue:599](../apps/web/src/components/LocalItemInformation.vue#L599) | quantityText(selectedStock.placement.quantity) → 500 g | § 7 | 500g |
| [components/LocalItemInformation.vue:600](../apps/web/src/components/LocalItemInformation.vue#L600) | quantityText(information.recordedQuantity, true) → 500 g | § 7 | 500g |
| [components/LocalItemInformation.vue:619](../apps/web/src/components/LocalItemInformation.vue#L619) | quantityText(selectedStock.placement.quantity) → 500 g | § 7 | 500g |
| [components/LocalItemInformation.vue:621](../apps/web/src/components/LocalItemInformation.vue#L621) | quantityText(information.recordedQuantity, true) → 500 g | § 7 | 500g |
| [components/LocalItemInformation.vue:631](../apps/web/src/components/LocalItemInformation.vue#L631) | producedOn (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalItemInformation.vue:632](../apps/web/src/components/LocalItemInformation.vue#L632) | expiresOn (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalItemInformation.vue:667](../apps/web/src/components/LocalItemInformation.vue#L667) | quantityText(information.recordedQuantity, true) → 500 g | § 7 | 500g |
| [components/LocalItemInformation.vue:707](../apps/web/src/components/LocalItemInformation.vue#L707) | quantityText(groupQuantity(row), true) → 500 g | § 7 | 500g |
| [components/LocalItemInformation.vue:712](../apps/web/src/components/LocalItemInformation.vue#L712) | stockQuantityText(row.placement.quantity) → 500 g / × 4 | § 7 | 500g / ×4 |
| [components/LocalMovementForm.vue:71](../apps/web/src/components/LocalMovementForm.vue#L71) | Confirm location | § 2 | Confirm place |
| [components/LocalMovementForm.vue:203](../apps/web/src/components/LocalMovementForm.vue#L203) | Scan a product barcode. To move stock from a box QR, use Move items from the current location. | § 2 | Scan a barcode. To move items from a box, use Move at their current place. |
| [components/LocalMovementForm.vue:219](../apps/web/src/components/LocalMovementForm.vue#L219) | Choose a different destination location in this inventory. | § 2 | Choose a different destination place. |
| [components/LocalMovementForm.vue:268](../apps/web/src/components/LocalMovementForm.vue#L268) | Creation response did not match this destination. Review existing locations. | § 1,2,6 | Creation not confirmed. Review existing places. |
| [components/LocalMovementForm.vue:284](../apps/web/src/components/LocalMovementForm.vue#L284) | Creation response did not match this inventory. Review existing definitions. | § 1,2,6 | Creation not confirmed. Review existing item types. |
| [components/LocalMovementForm.vue:304](../apps/web/src/components/LocalMovementForm.vue#L304) | Choose a different destination location. | § 2 | Choose a different destination place. |
| [components/LocalMovementForm.vue:314](../apps/web/src/components/LocalMovementForm.vue#L314) | Choose an existing catalogue item. | § 2 | Choose an existing item type. |
| [components/LocalMovementForm.vue:335](../apps/web/src/components/LocalMovementForm.vue#L335) | Choose a destination location. | § 2 | Choose a destination place. |
| [components/LocalMovementForm.vue:362](../apps/web/src/components/LocalMovementForm.vue#L362) | Choose an existing catalogue item. | § 2 | Choose an existing item type. |
| [components/LocalMovementForm.vue:369](../apps/web/src/components/LocalMovementForm.vue#L369) | Choose a destination location. | § 2 | Choose a destination place. |
| [components/LocalMovementForm.vue:388](../apps/web/src/components/LocalMovementForm.vue#L388) | The safe retry window ended. Review current inventory before repeating this action. | § 1,6 | Move not confirmed. Review inventory before trying again. |
| [components/LocalMovementForm.vue:423](../apps/web/src/components/LocalMovementForm.vue#L423) | The inventory changed or this action conflicts. Review current inventory before repeating it. | § 1,6 | Inventory changed. Review before trying again. |
| [components/LocalMovementForm.vue:425](../apps/web/src/components/LocalMovementForm.vue#L425) | The outcome could not be confirmed. Retry the exact same request or review current inventory. | § 1,6 | Move not confirmed. Retry or review inventory. |
| [components/LocalMovementForm.vue:428](../apps/web/src/components/LocalMovementForm.vue#L428) | Unable to save. | § 6 | Couldn't save. Try again. |
| [components/LocalMovementForm.vue:448](../apps/web/src/components/LocalMovementForm.vue#L448) | · Add items that are not yet recorded in your inventory. To transfer items already recorded elsewhere, use Move items from the item’s current location. | § 2,3 | Add new items. To move items you already have, use Move at their current place. |
| [components/LocalMovementForm.vue:449](../apps/web/src/components/LocalMovementForm.vue#L449) | · All recorded contents follow the box. No quantities change. | § 2,3 | All contents move with the box. |
| [components/LocalMovementForm.vue:451](../apps/web/src/components/LocalMovementForm.vue#L451) | Confirm only if you can physically see Box {number} at its expected location: | § 2,3 | Confirm only if you can see Box {n} at its expected place. |
| [components/LocalMovementForm.vue:452](../apps/web/src/components/LocalMovementForm.vue#L452) | No location assigned | § 2 | No place assigned |
| [components/LocalMovementForm.vue:453](../apps/web/src/components/LocalMovementForm.vue#L453) | This records a sighting. It does not move the box or verify its contents. | § 1,2,3 | Confirms where the box is, not its contents. |
| [components/LocalMovementForm.vue:455](../apps/web/src/components/LocalMovementForm.vue#L455) | quantityText(action.placement.quantity) → 500 g; 1 units | § 7 | 500g; use singular 1 item; count without redundant plural units. |
| [components/LocalMovementForm.vue:455](../apps/web/src/components/LocalMovementForm.vue#L455) | {quantity} units available. Choose where to move some or all of these items. The total quantity stays the same. | § 2,7 | {quantity} available. Choose a destination. |
| [components/LocalMovementForm.vue:456](../apps/web/src/components/LocalMovementForm.vue#L456) | Some location or catalogue choices may be unavailable. | § 2,5 | Some places or item types unavailable |
| [components/LocalMovementForm.vue:460](../apps/web/src/components/LocalMovementForm.vue#L460) | Item definition | § 2 | Item type |
| [components/LocalMovementForm.vue:470](../apps/web/src/components/LocalMovementForm.vue#L470) | quantityText(exactRemaining) → 500 g | § 7 | 500g |
| [components/LocalMovementForm.vue:478](../apps/web/src/components/LocalMovementForm.vue#L478) | Notes (optional) | § 3 | Notes |
| [components/LocalMovementForm.vue:484](../apps/web/src/components/LocalMovementForm.vue#L484) | Physical location (loose stock) | § 2 | Place (loose items) |
| [components/LocalMovementForm.vue:488](../apps/web/src/components/LocalMovementForm.vue#L488) | Destination location | § 2 | Destination place |
| [components/LocalMovementForm.vue:495](../apps/web/src/components/LocalMovementForm.vue#L495) | Location not assigned | § 2 | Place not assigned |
| [components/LocalMovementForm.vue:501](../apps/web/src/components/LocalMovementForm.vue#L501) | No eligible boxes on this page. | § 5 | No eligible boxes on this page |
| [components/LocalMovementForm.vue:511](../apps/web/src/components/LocalMovementForm.vue#L511) | Retry same request | § 1 | Retry move |
| [components/LocalMovementForm.vue:515](../apps/web/src/components/LocalMovementForm.vue#L515) | Leaving discards the in-memory retry key. Review current inventory before repeating an uncertain action. | § 1,3 | Check inventory before repeating an unconfirmed move. |
| [components/LocalPageNav.vue:10](../apps/web/src/components/LocalPageNav.vue#L10) | records | § 2 | {n} results |
| [components/LocalProductionCompletion.vue:53](../apps/web/src/components/LocalProductionCompletion.vue#L53) | Exact recipe revision could not be loaded. Retry or return to history. | § 1,6 | Couldn't load recipe. Retry or return to history. |
| [components/LocalProductionCompletion.vue:99](../apps/web/src/components/LocalProductionCompletion.vue#L99) | quantityText(before/remaining/used) → 500 g → 300 g (−200 g) | § 7 | 500g → 300g (−200g) |
| [components/LocalProductionCompletion.vue:100](../apps/web/src/components/LocalProductionCompletion.vue#L100) | quantityText(before/used/remaining) → 500 g before · 200 g used · 300 g remaining | § 7 | 500g before · 200g used · 300g remaining |
| [components/LocalProductionCompletion.vue:104](../apps/web/src/components/LocalProductionCompletion.vue#L104) | quantityText(amount) → 500 g | § 7 | 500g |
| [components/LocalProductionCompletion.vue:118](../apps/web/src/components/LocalProductionCompletion.vue#L118) | Choose distinct source placements and exact quantities within available stock. / Choose distinct counted source placements and enter quantities within the available stock. | § 1,2 | Choose different sources and quantities within available stock. |
| [components/LocalProductionCompletion.vue:123](../apps/web/src/components/LocalProductionCompletion.vue#L123) | Complete each output with an item, positive exact quantity, destination, intended use and valid batch dates. / Complete each output with an item, positive whole quantity, destination, intended use and valid batch dates. | § 1,2 | Choose an item type, quantity, destination and use for each output. Check batch dates. |
| [components/LocalProductionCompletion.vue:152](../apps/web/src/components/LocalProductionCompletion.vue#L152) | Safe retry window ended. Review production history and current stock. | § 1,6 | Completion not confirmed. Check history and stock. |
| [components/LocalProductionCompletion.vue:195](../apps/web/src/components/LocalProductionCompletion.vue#L195) | Completion could not be confirmed. Retry the same request or review history. | § 1,6 | Completion not confirmed. Retry or check history. |
| [components/LocalProductionCompletion.vue:198](../apps/web/src/components/LocalProductionCompletion.vue#L198) | Retry was not confirmed. Review history and current stock before starting again. / Completion was rejected. Review history and current stock before starting again. | § 1,6 | Completion not confirmed. Check history and stock before retrying. |
| [components/LocalProductionCompletion.vue:208](../apps/web/src/components/LocalProductionCompletion.vue#L208) | Record actual quantities using each item’s measurement basis. / Record actual whole-count inputs and outputs. / Plans never consume stock. Each output creates a new batch. | § 1,2,3 | Enter actual measurements or counts for each item type. Each output creates a batch. |
| [components/LocalProductionCompletion.vue:209](../apps/web/src/components/LocalProductionCompletion.vue#L209) | · exact revision. Actual quantities may differ from the plan. | § 1,3 | Recipe: {name}. Enter actual quantities. |
| [components/LocalProductionCompletion.vue:210](../apps/web/src/components/LocalProductionCompletion.vue#L210) | Ad hoc production · no recipe selected. To use a saved recipe, open its exact revision from Recipes. | § 1,3 | No recipe selected. Choose one from Recipes if needed. |
| [components/LocalProductionCompletion.vue:237](../apps/web/src/components/LocalProductionCompletion.vue#L237) | Room or location | § 2 | Place |
| [components/LocalProductionCompletion.vue:242](../apps/web/src/components/LocalProductionCompletion.vue#L242) | Expiry date (optional) | § 3 | Expiry date |
| [components/LocalProductionCompletion.vue:243](../apps/web/src/components/LocalProductionCompletion.vue#L243) | Batch code (optional) | § 3 | Batch code |
| [components/LocalProductionCompletion.vue:252](../apps/web/src/components/LocalProductionCompletion.vue#L252) | All inputs and outputs are recorded together, or none are. A recipe does not determine these quantities. | § 1,3 | All inputs and outputs save together. Check actual quantities. |
| [components/LocalProductionCompletion.vue:254](../apps/web/src/components/LocalProductionCompletion.vue#L254) | row.producedOn / row.expiresOn (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalProductionCompletion.vue:260](../apps/web/src/components/LocalProductionCompletion.vue#L260) | Leaving discards the in-memory retry key. Check history and stock before making another completion. | § 1,3 | Check history and stock before repeating an unconfirmed completion. |
| [components/LocalProductionItemPicker.vue:49](../apps/web/src/components/LocalProductionItemPicker.vue#L49) | Item lookup failed. Retry. | § 1,6 | Couldn't load item types. Retry. |
| [components/LocalProductionItemPicker.vue:75](../apps/web/src/components/LocalProductionItemPicker.vue#L75) | Enter a numeric product barcode. Box labels do not select a recipe item. | § 2 | Scan a barcode, not a box label. |
| [components/LocalProductionItemPicker.vue:93](../apps/web/src/components/LocalProductionItemPicker.vue#L93) | No matching catalogue items. | § 2,5 | No matching item types |
| [components/LocalProductionRecordPicker.vue:41](../apps/web/src/components/LocalProductionRecordPicker.vue#L41) | quantityText(details.quantity) → 500 g available | § 7 | 500g available |
| [components/LocalProductionRecordPicker.vue:42](../apps/web/src/components/LocalProductionRecordPicker.vue#L42) | Location not recorded | § 2 | Place not recorded |
| [components/LocalProductionRecordPicker.vue:76](../apps/web/src/components/LocalProductionRecordPicker.vue#L76) | Location not recorded | § 2 | Place not recorded |
| [components/LocalProductionRecordPicker.vue:122](../apps/web/src/components/LocalProductionRecordPicker.vue#L122) | Use an authorized code for this selection. | § 1,6 | Scan a matching label or barcode. |
| [components/LocalProductionRecordPicker.vue:123](../apps/web/src/components/LocalProductionRecordPicker.vue#L123) | Code could not be resolved. | § 6 | Code not found. Try another. |
| [components/LocalProductionRecordPicker.vue:138](../apps/web/src/components/LocalProductionRecordPicker.vue#L138) | No eligible records on this page. | § 2,5 | No eligible results |
| [components/LocalProductionRecordPicker.vue:144](../apps/web/src/components/LocalProductionRecordPicker.vue#L144) | · Clear box scope × | § 1 | Clear box filter × |
| [components/LocalProductionWorkspace.vue:149](../apps/web/src/components/LocalProductionWorkspace.vue#L149) | Production records could not be loaded. Retry or return to the list. | § 2,6 | Couldn't load production history. Retry or return to list. |
| [components/LocalProductionWorkspace.vue:177](../apps/web/src/components/LocalProductionWorkspace.vue#L177) | Enter a name, distinct items per direction, and positive exact quantities. / Enter a name, distinct items per direction, and positive whole quantities. | § 1,2 | Enter a name, different item types per direction and positive quantities. |
| [components/LocalProductionWorkspace.vue:190](../apps/web/src/components/LocalProductionWorkspace.vue#L190) | Safe retry window ended. Review saved recipes. | § 1,6 | Check saved recipes before trying again. |
| [components/LocalProductionWorkspace.vue:219](../apps/web/src/components/LocalProductionWorkspace.vue#L219) | Save could not be confirmed. Retry the same request or review recipes. | § 1,6 | Save not confirmed. Retry or review recipes. |
| [components/LocalProductionWorkspace.vue:222](../apps/web/src/components/LocalProductionWorkspace.vue#L222) | Review existing recipes before editing again. No new request will be sent. | § 1,3 | Review recipes before editing again. |
| [components/LocalProductionWorkspace.vue:223](../apps/web/src/components/LocalProductionWorkspace.vue#L223) | Unable to save recipe. | § 6 | Couldn't save recipe. Try again. |
| [components/LocalProductionWorkspace.vue:242](../apps/web/src/components/LocalProductionWorkspace.vue#L242) | ← Recorded stock | § 2 | Back to stock |
| [components/LocalProductionWorkspace.vue:247](../apps/web/src/components/LocalProductionWorkspace.vue#L247) | Shared household inventory. Recipe plans never change stock. History shows actual completed production. | § 1,2,3 | Recipes are plans. Completing production changes stock. |
| [components/LocalProductionWorkspace.vue:248](../apps/web/src/components/LocalProductionWorkspace.vue#L248) | Loading production records… | § 2 | Loading production history… |
| [components/LocalProductionWorkspace.vue:253](../apps/web/src/components/LocalProductionWorkspace.vue#L253) | Use exact quantities in each catalogue item’s measurement basis. / Whole counted units only. / Saving creates a recipe revision, not stock. | § 1,2,3 | Enter quantities in each item type's measurement or count. Saving a recipe doesn't change stock. |
| [components/LocalProductionWorkspace.vue:276](../apps/web/src/components/LocalProductionWorkspace.vue#L276) | Review discards the in-memory retry key. Check the current recipe before creating another revision. | § 1,3 | Check the current recipe before trying again. |
| [components/LocalProductionWorkspace.vue:282](../apps/web/src/components/LocalProductionWorkspace.vue#L282) | · Historical snapshot | § 1 | Past version |
| [components/LocalProductionWorkspace.vue:285](../apps/web/src/components/LocalProductionWorkspace.vue#L285) | stockQuantityText(row.quantity) → 500 g / × 4 | § 7 | 500g / ×4 |
| [components/LocalProductionWorkspace.vue:287](../apps/web/src/components/LocalProductionWorkspace.vue#L287) | Record production using revision | § 1 | Use this recipe |
| [components/LocalProductionWorkspace.vue:318](../apps/web/src/components/LocalProductionWorkspace.vue#L318) | new Date(event.occurredAt).toLocaleString() | § 7 | 28 Dec 2027, 14:05 |
| [components/LocalProductionWorkspace.vue:319](../apps/web/src/components/LocalProductionWorkspace.vue#L319) | Open recipe revision | § 1 | Open recipe version |
| [components/LocalProductionWorkspace.vue:320](../apps/web/src/components/LocalProductionWorkspace.vue#L320) | Ad hoc production | § 1 | Without a recipe |
| [components/LocalProductionWorkspace.vue:323](../apps/web/src/components/LocalProductionWorkspace.vue#L323) | quantityText(before/used/remaining) → spaced symbols | § 7 | 500g before · 200g used · 300g remaining |
| [components/LocalProductionWorkspace.vue:328](../apps/web/src/components/LocalProductionWorkspace.vue#L328) | stockQuantityText(row.quantity) → 500 g / × 4 | § 7 | 500g / ×4 |
| [components/LocalProductionWorkspace.vue:329](../apps/web/src/components/LocalProductionWorkspace.vue#L329) | row.producedOn / row.expiresOn (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalProductionWorkspace.vue:332](../apps/web/src/components/LocalProductionWorkspace.vue#L332) | These are historical quantities and batch facts, not current stock balances. | § 1,3 | Quantities at completion, not current stock. |
| [components/LocalProductionWorkspace.vue:335](../apps/web/src/components/LocalProductionWorkspace.vue#L335) | No recorded production event for this batch. | § 2,5 | No production history for this batch |
| [components/LocalProductionWorkspace.vue:338](../apps/web/src/components/LocalProductionWorkspace.vue#L338) | No completed production recorded. | § 2,5 | No completed production |
| [components/LocalProductionWorkspace.vue:340](../apps/web/src/components/LocalProductionWorkspace.vue#L340) | new Date(row.occurredAt).toLocaleString() | § 7 | 28 Dec 2027, 14:05 |
| [components/LocalProductionWorkspace.vue:341](../apps/web/src/components/LocalProductionWorkspace.vue#L341) | Ad hoc production | § 1 | Without a recipe |
| [components/LocalQuantityBasis.vue:13](../apps/web/src/components/LocalQuantityBasis.vue#L13) | Inventory measurement | § 1 | Measurement |
| [components/LocalQuantityBasis.vue:14](../apps/web/src/components/LocalQuantityBasis.vue#L14) | Inventory measurement | § 1 | Measurement |
| [components/LocalQuantityBasis.vue:16](../apps/web/src/components/LocalQuantityBasis.vue#L16) | Record whole units. / This basis is fixed after creation. | § 1,2 | Count whole items. Cannot change after creation. |
| [components/LocalQuantityInput.vue:13](../apps/web/src/components/LocalQuantityInput.vue#L13) | Invalid quantity. | § 6 | Enter a valid quantity. |
| [components/LocalReferenceManager.vue:319](../apps/web/src/components/LocalReferenceManager.vue#L319) | UPC {code} / Basis: {measurement} | § 2 | Barcode {code}; Measurement: {measurement} |
| [components/LocalSegmentDetails.vue:27](../apps/web/src/components/LocalSegmentDetails.vue#L27) | Too many rows to edit together. Expand the group to edit units. | § 2,6 | Too many rows. Expand the group to edit items. |
| [components/LocalSegmentDetails.vue:146](../apps/web/src/components/LocalSegmentDetails.vue#L146) | details.lot?.expiresOn (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalSegmentDetails.vue:198](../apps/web/src/components/LocalSegmentDetails.vue#L198) | records?.lot?.expiresOn (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalSegmentDetails.vue:248](../apps/web/src/components/LocalSegmentDetails.vue#L248) | Details unavailable. | § 6 | Couldn't load details. Retry. |
| [components/LocalSegmentDetails.vue:330](../apps/web/src/components/LocalSegmentDetails.vue#L330) | Nothing to change. | § 5 | No changes |
| [components/LocalSegmentDetails.vue:331](../apps/web/src/components/LocalSegmentDetails.vue#L331) | Measured stock can only be changed as a whole. | § 2 | Supplies can only be changed as a whole. |
| [components/LocalSegmentDetails.vue:335](../apps/web/src/components/LocalSegmentDetails.vue#L335) | An archived detail takes no new values. | § 1 | Archived details can't take new values. |
| [components/LocalSegmentDetails.vue:354](../apps/web/src/components/LocalSegmentDetails.vue#L354) | · Unit | § 2 | · Item |
| [components/LocalSegmentDetails.vue:359](../apps/web/src/components/LocalSegmentDetails.vue#L359) | Whole group, not just filter matches. | § 1 | Whole group, including items hidden by filters |
| [components/LocalSegmentDetails.vue:365](../apps/web/src/components/LocalSegmentDetails.vue#L365) | quantityText(groupRead?.quantity ?? member?.quantity ?? row.placement.quantity, true) → 500 g | § 7 | 500g |
| [components/LocalSegmentDetails.vue:401](../apps/web/src/components/LocalSegmentDetails.vue#L401) | Record-only details | § 2 | Individual details |
| [components/LocalSegmentDetails.vue:403](../apps/web/src/components/LocalSegmentDetails.vue#L403) | Check the entered values. | § 6 | Check values and try again. |
| [components/LocalStockDetails.vue:72](../apps/web/src/components/LocalStockDetails.vue#L72) | Stock details could not be loaded. | § 6 | Couldn't load details. Retry. |
| [components/LocalStockDetails.vue:103](../apps/web/src/components/LocalStockDetails.vue#L103) | Save could not be confirmed or stock changed. Review current stock before retrying. | § 1,6 | Save not confirmed or stock changed. Review before retrying. |
| [components/LocalStockDetails.vue:104](../apps/web/src/components/LocalStockDetails.vue#L104) | Unable to save. Check the fields and your permission. | § 6 | Couldn't save. Check fields and try again. |
| [components/LocalStockDetails.vue:118](../apps/web/src/components/LocalStockDetails.vue#L118) | An individual asset cannot be split. | § 1,2 | An individually tracked item cannot be split. |
| [components/LocalStockDetails.vue:138](../apps/web/src/components/LocalStockDetails.vue#L138) | quantityText(state.quantity) → 500 g | § 7 | 500g |
| [components/LocalStockDetails.vue:138](../apps/web/src/components/LocalStockDetails.vue#L138) | recorded here. A batch and intended use do not add or remove stock. | § 2,3,4 | {quantity} in this place. |
| [components/LocalStockDetails.vue:140](../apps/web/src/components/LocalStockDetails.vue#L140) | Correct shared batch / Record batch | § 1 | Edit batch / Add batch |
| [components/LocalStockDetails.vue:141](../apps/web/src/components/LocalStockDetails.vue#L141) | Changes to these facts apply to every placement in this batch. | § 2,3 | Changes apply to all items in this batch. |
| [components/LocalStockDetails.vue:143](../apps/web/src/components/LocalStockDetails.vue#L143) | Batch code (optional) | § 3 | Batch code |
| [components/LocalStockDetails.vue:145](../apps/web/src/components/LocalStockDetails.vue#L145) | Production date (optional) | § 3 | Production date |
| [components/LocalStockDetails.vue:147](../apps/web/src/components/LocalStockDetails.vue#L147) | Expiry date (optional) | § 3 | Expiry date |
| [components/LocalStockDetails.vue:152](../apps/web/src/components/LocalStockDetails.vue#L152) | This unit has individual asset details. Batch association is unavailable for individually tracked assets in this version. | § 1,2,3 | Individually tracked items cannot have a batch. |
| [components/LocalStockDetails.vue:156](../apps/web/src/components/LocalStockDetails.vue#L156) | Household use | § 2 | Household |
| [components/LocalStockDetails.vue:160](../apps/web/src/components/LocalStockDetails.vue#L160) | Quantity to allocate | § 1 | Quantity to change |
| [components/LocalStockDetails.vue:162](../apps/web/src/components/LocalStockDetails.vue#L162) | Remaining in original allocation: | § 1 | Remaining with original use |
| [components/LocalStockDetails.vue:162](../apps/web/src/components/LocalStockDetails.vue#L162) | quantityText(exactRemaining) → 500 g | § 7 | 500g |
| [components/LocalStockDetails.vue:165](../apps/web/src/components/LocalStockDetails.vue#L165) | Quantity to allocate | § 1 | Quantity to change |
| [components/LocalStockDetails.vue:166](../apps/web/src/components/LocalStockDetails.vue#L166) | allocation quantity | § 1 | Quantity to change |
| [components/LocalStockDetails.vue:169](../apps/web/src/components/LocalStockDetails.vue#L169) | Allocation changes intended use only. The same batch and physical location are retained. It is not a sale or consumption; move the selected stock separately if needed. | § 1,2,3 | Changes use only, not the quantity or place. |
| [components/LocalStockDetails.vue:170](../apps/web/src/components/LocalStockDetails.vue#L170) | Save allocation | § 1,4 | Save use |
| [components/LocalStockGroupUnits.vue:39](../apps/web/src/components/LocalStockGroupUnits.vue#L39) | Units unavailable. Reload to review. | § 2,6 | Items unavailable. Reload to review. |
| [components/LocalStockGroupUnits.vue:58](../apps/web/src/components/LocalStockGroupUnits.vue#L58) | Units unavailable. Reload to review. | § 2,6 | Items unavailable. Reload to review. |
| [components/LocalStockGroupUnits.vue:64](../apps/web/src/components/LocalStockGroupUnits.vue#L64) | Hide units / Show units / Hide records / Show records; matching aria labels | § 2 | Hide items / Show items (supplies: hide/show rows) |
| [components/LocalStockGroupUnits.vue:69](../apps/web/src/components/LocalStockGroupUnits.vue#L69) | Loading units… | § 2 | Loading items… |
| [components/LocalStockGroupUnits.vue:73](../apps/web/src/components/LocalStockGroupUnits.vue#L73) | Unit  | § 2 | Item {n} |
| [components/LocalStockGroupUnits.vue:73](../apps/web/src/components/LocalStockGroupUnits.vue#L73) | quantityText(unit.member.quantity) → 500 g | § 7 | 500g |
| [components/LocalStockGroupUnits.vue:75](../apps/web/src/components/LocalStockGroupUnits.vue#L75) | Edit details, {group}, unit {n} / record {n} (aria) | § 2 | Edit details, {group}, item {n} |
| [components/LocalStockGroupUnits.vue:77](../apps/web/src/components/LocalStockGroupUnits.vue#L77) | View stock record, {group}, unit {n} / record {n} (aria; visible View) | § 2,4 | View {group}, item {n} |
| [components/LocalStockView.vue:34](../apps/web/src/components/LocalStockView.vue#L34) | Recorded stock | § 2 | Stock |
| [components/LocalStockView.vue:71](../apps/web/src/components/LocalStockView.vue#L71) | Stock could not be loaded. The selected scope may be unavailable. | § 1,6 | Couldn't load stock. Retry. |
| [components/LocalStockView.vue:134](../apps/web/src/components/LocalStockView.vue#L134) | Scan an authorized box label or a numeric product barcode. | § 2 | Scan a box label or barcode. |
| [components/LocalStockView.vue:142](../apps/web/src/components/LocalStockView.vue#L142) | Box label could not be resolved. | § 6 | Box label not found. Scan another. |
| [components/LocalStockView.vue:148](../apps/web/src/components/LocalStockView.vue#L148) | Location not recorded | § 2 | Place not recorded |
| [components/LocalStockView.vue:171](../apps/web/src/components/LocalStockView.vue#L171) | Clear selected item × | § 2 | Clear item type × |
| [components/LocalStockView.vue:191](../apps/web/src/components/LocalStockView.vue#L191) | Stock records / matching placements | § 2 | Stock / {n} matches |
| [components/LocalStockView.vue:192](../apps/web/src/components/LocalStockView.vue#L192) | No positive stock matches these filters. | § 1,5 | No matching stock |
| [components/LocalStockView.vue:195](../apps/web/src/components/LocalStockView.vue#L195) | stockQuantityText(row.details.quantity) → 500 g / × 4 | § 7 | 500g / ×4 |
| [components/LocalStockView.vue:199](../apps/web/src/components/LocalStockView.vue#L199) | expiresOn (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalStockView.vue:201](../apps/web/src/components/LocalStockView.vue#L201) | producedOn (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalStockView.vue:204](../apps/web/src/components/LocalStockView.vue#L204) | View stock record | § 2,4 | View |
| [components/LocalStockView.vue:205](../apps/web/src/components/LocalStockView.vue#L205) | Batch lineage | § 1 | Batch history |
| [components/LocalStockView.vue:209](../apps/web/src/components/LocalStockView.vue#L209) | Stock records | § 2 | Stock |
| [packingQuantity.ts:57](../apps/web/src/packingQuantity.ts#L57) | packingAmountText → formatQuantity(amount) | § 7 | Use corrected formatQuantity (e.g. 500g). |
| [packingQuantity.ts:62](../apps/web/src/packingQuantity.ts#L62) | packingItemText: {quantity} × {name} / {quantity} · {name} | § 7 | Use corrected formatQuantity; count uses ×4 consistently. |
| [packingQuantity.ts:71](../apps/web/src/packingQuantity.ts#L71) | quantityText → formatQuantity(amount, amount.unit, aggregate) | § 7 | Use corrected formatQuantity. |
| [packingRows.ts:76](../apps/web/src/packingRows.ts#L76) | stockLabel → packingAmountText ({name} (500 g)) | § 7 | {name} (500g) |
| [quantity.ts:80](../apps/web/src/quantity.ts#L80) | amount + ' ' + unit | § 7 | 500g, 250mL, 1.5L, 30cm, 2kg; no space before measurement symbol (keep count path unchanged). |

### Purchase and warranty

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/LocalAssetPurchase.vue:187](../apps/web/src/components/LocalAssetPurchase.vue#L187) | Warranty policies could not be loaded. | § 6 | Couldn't load warranty policies. Retry. |
| [components/LocalAssetPurchase.vue:303](../apps/web/src/components/LocalAssetPurchase.vue#L303) | Save could not be confirmed or stock or policy changed. Review current stock before editing again. | § 1,6 | Save not confirmed or stock or policy changed. Review stock before editing. |
| [components/LocalAssetPurchase.vue:305](../apps/web/src/components/LocalAssetPurchase.vue#L305) | Unable to save. Check the fields and your permission. | § 6 | Couldn't save. Check fields and try again. |
| [components/LocalAssetPurchase.vue:328](../apps/web/src/components/LocalAssetPurchase.vue#L328) | Warranty policy saved. / Warranty policy removed. | § 5 | Warranty policy saved / Warranty policy removed |
| [components/LocalAssetPurchase.vue:368](../apps/web/src/components/LocalAssetPurchase.vue#L368) | Purchase details require exactly one counted unit without a batch. Review current stock. | § 1,2,6 | Choose one item without a batch. Review stock. |
| [components/LocalAssetPurchase.vue:387](../apps/web/src/components/LocalAssetPurchase.vue#L387) | Purchase details could not be loaded. | § 6 | Couldn't load purchase details. Retry. |
| [components/LocalAssetPurchase.vue:437](../apps/web/src/components/LocalAssetPurchase.vue#L437) | Saved. | § 5 | Saved |
| [components/LocalAssetPurchase.vue:487](../apps/web/src/components/LocalAssetPurchase.vue#L487) | Saved for this one item. | § 1,2,3 | For this item only. |
| [components/LocalAssetPurchase.vue:503](../apps/web/src/components/LocalAssetPurchase.vue#L503) | Warranty unit | § 1 | Warranty length unit |
| [components/LocalAssetPurchase.vue:518](../apps/web/src/components/LocalAssetPurchase.vue#L518) | Calendar estimates from the purchase date, not verified coverage. | § 1,3 | Estimated from purchase date; coverage not verified. |
| [components/LocalAssetPurchase.vue:527](../apps/web/src/components/LocalAssetPurchase.vue#L527) | Current policy version: {version}. Recorded terms unchanged. | § 1,2 | Current policy version: {version}. Saved terms unchanged. |
| [components/LocalAssetPurchase.vue:541](../apps/web/src/components/LocalAssetPurchase.vue#L541) | No matching policies. | § 5 | No matching policies |
| [components/LocalAssetPurchase.vue:548](../apps/web/src/components/LocalAssetPurchase.vue#L548) | · v{version} | § 1 | Version {n} |
| [components/LocalAssetPurchase.vue:549](../apps/web/src/components/LocalAssetPurchase.vue#L549) | Remove the recorded extension policy. Purchase facts remain unchanged. | § 1,2,3 | Removes the extension policy, not purchase details. |
| [components/LocalAssetPurchase.vue:550](../apps/web/src/components/LocalAssetPurchase.vue#L550) | Saving replaces the historical policy terms with the selected version. | § 1,3 | Replaces saved policy terms. |
| [components/LocalItemInformation.vue:642](../apps/web/src/components/LocalItemInformation.vue#L642) | purchaseDate (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalItemInformation.vue:643](../apps/web/src/components/LocalItemInformation.vue#L643) | currency + ' ' + amount | § 7 | $ 24.99 CAD (preserve original currency) |
| [components/LocalItemInformation.vue:644](../apps/web/src/components/LocalItemInformation.vue#L644) | warrantyDuration + ' ' + warrantyUnit → 1 years | § 7 | 1 year / 2 years |
| [components/LocalItemInformation.vue:645](../apps/web/src/components/LocalItemInformation.vue#L645) | estimatedManufacturerExpiry (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalItemInformation.vue:647](../apps/web/src/components/LocalItemInformation.vue#L647) | estimatedExtendedExpiry (YYYY-MM-DD) | § 7 | 28 Dec 2027 |
| [components/LocalSegmentDetails.vue:157](../apps/web/src/components/LocalSegmentDetails.vue#L157) | purchase.purchase.currency + ' ' + purchase.purchase.amount | § 7 | $ 24.99 CAD (original currency) |
| [components/LocalSegmentDetails.vue:158](../apps/web/src/components/LocalSegmentDetails.vue#L158) | warrantyDuration + ' ' + warrantyUnit → 1 years | § 7 | 1 year / 2 years |
| [components/LocalSegmentDetails.vue:159](../apps/web/src/components/LocalSegmentDetails.vue#L159) | estimatedManufacturerExpiry (YYYY-MM-DD) | § 7 | Est. 28 Dec 2027 |
| [components/LocalSegmentDetails.vue:160](../apps/web/src/components/LocalSegmentDetails.vue#L160) | estimatedExtendedExpiry (YYYY-MM-DD) | § 7 | Est. 28 Dec 2027 |
| [components/LocalSegmentDetails.vue:199](../apps/web/src/components/LocalSegmentDetails.vue#L199) | records.purchase.currency + ' ' + records.purchase.amount | § 7 | $ 24.99 CAD (original currency) |
| [components/LocalSegmentDetails.vue:200](../apps/web/src/components/LocalSegmentDetails.vue#L200) | warrantyDuration + ' ' + warrantyUnit → 1 years | § 7 | 1 year / 2 years |
| [components/LocalSegmentDetails.vue:201](../apps/web/src/components/LocalSegmentDetails.vue#L201) | estimatedManufacturerExpiry (YYYY-MM-DD) | § 7 | Est. 28 Dec 2027 |
| [components/LocalSegmentDetails.vue:202](../apps/web/src/components/LocalSegmentDetails.vue#L202) | estimatedExtendedExpiry (YYYY-MM-DD) | § 7 | Est. 28 Dec 2027 |
| [components/LocalWarrantyPolicies.vue:76](../apps/web/src/components/LocalWarrantyPolicies.vue#L76) | Warranty policies could not be loaded. They may be unavailable or inaccessible. | § 6 | Couldn't load policies. Retry. |
| [components/LocalWarrantyPolicies.vue:114](../apps/web/src/components/LocalWarrantyPolicies.vue#L114) | Safe retry window ended. Review existing policies before creating another. | § 1,6 | Check existing policies before creating another. |
| [components/LocalWarrantyPolicies.vue:145](../apps/web/src/components/LocalWarrantyPolicies.vue#L145) | Save could not be confirmed or the policy changed. Review the current policy before editing again. | § 1,6 | Save not confirmed or policy changed. Review policy. |
| [components/LocalWarrantyPolicies.vue:148](../apps/web/src/components/LocalWarrantyPolicies.vue#L148) | Creation could not be confirmed. Retry the same request or review existing policies. | § 1,6 | Creation not confirmed. Retry or check policies. |
| [components/LocalWarrantyPolicies.vue:151](../apps/web/src/components/LocalWarrantyPolicies.vue#L151) | Unable to save the policy. Check the terms and your permission. | § 6 | Couldn't save policy. Check terms and try again. |
| [components/LocalWarrantyPolicies.vue:158](../apps/web/src/components/LocalWarrantyPolicies.vue#L158) | Add {fixedDuration} {fixedUnit} (1 years) | § 7 | Add 1 year / Add 2 years |
| [components/LocalWarrantyPolicies.vue:161](../apps/web/src/components/LocalWarrantyPolicies.vue#L161) | Maximum {capDuration} {capUnit} (1 years) | § 7 | Maximum 1 year / Maximum 2 years |
| [components/LocalWarrantyPolicies.vue:173](../apps/web/src/components/LocalWarrantyPolicies.vue#L173) | Reusable household extension rules. A policy does not prove that a purchase qualifies. Use a descriptive name, never a card number. | § 1,3 | Reusable warranty policies. Coverage is not guaranteed. Don't enter card numbers. |
| [components/LocalWarrantyPolicies.vue:187](../apps/web/src/components/LocalWarrantyPolicies.vue#L187) | No warranty policies on this page. | § 5 | No warranty policies on this page |
| [components/LocalWarrantyPolicies.vue:200](../apps/web/src/components/LocalWarrantyPolicies.vue#L200) | Create a reusable policy with the terms that apply to this purchase. Use a descriptive name, never a card number. | § 1,3 | Enter the policy terms. Don't enter card numbers. |
| [components/LocalWarrantyPolicies.vue:225](../apps/web/src/components/LocalWarrantyPolicies.vue#L225) | Saving changes the reusable definition only. Existing purchase information is unchanged. | § 1,3 | Existing purchase terms won't change. |
| [components/LocalWarrantyPolicies.vue:226](../apps/web/src/components/LocalWarrantyPolicies.vue#L226) | Retry same creation | § 1 | Retry save |

### Settings

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/HouseholdCurrencySettings.vue:43](../apps/web/src/components/HouseholdCurrencySettings.vue#L43) | Could not load currency. | § 6 | Couldn't load currency. Retry. |
| [components/HouseholdCurrencySettings.vue:65](../apps/web/src/components/HouseholdCurrencySettings.vue#L65) | Saved. | § 5 | Saved |
| [components/HouseholdCurrencySettings.vue:76](../apps/web/src/components/HouseholdCurrencySettings.vue#L76) | Save could not be confirmed. Retry or reload. | § 1,6 | Save not confirmed. Retry or reload. |
| [components/LocalWorkspaceSettings.vue:28](../apps/web/src/components/LocalWorkspaceSettings.vue#L28) | Choose which workspaces appear on your Find dashboard. Availability depends on the features installed; these preferences never grant access. | § 1,3 | Choose which available workspaces appear on Find. |
| [components/LocalWorkspaceSettings.vue:33](../apps/web/src/components/LocalWorkspaceSettings.vue#L33) | Preview features that are not available yet. | § 1,3,5 | Preview upcoming workspaces |
| [components/LocalWorkspaceSettings.vue:35](../apps/web/src/components/LocalWorkspaceSettings.vue#L35) | Core workspace · always visible / Available / Coming later · visibility preference only | § 1 | Always visible / Available / Coming later |
| [components/views/SettingsView.vue:85](../apps/web/src/components/views/SettingsView.vue#L85) | Manage reusable warranty extension definitions shared by your household. | § 1,3 | Manage shared warranty policies. |
| [LocalApp.vue:126](../apps/web/src/LocalApp.vue#L126) | SYNTHETIC MEASURED PREVIEW | § 1 | Synthetic measured preview |
| [LocalApp.vue:127](../apps/web/src/LocalApp.vue#L127) | LOCAL PREVIEW | § 1 | Local preview |
| [LocalApp.vue:134](../apps/web/src/LocalApp.vue#L134) | SYNTHETIC MEASURED PREVIEW | § 1 | Synthetic measured preview |
| [LocalApp.vue:135](../apps/web/src/LocalApp.vue#L135) | LOCAL PREVIEW | § 1 | Local preview |
| [LocalApp.vue:146](../apps/web/src/LocalApp.vue#L146) | YOUR INVENTORY, ONE SEARCH AWAY | § 1 | Your inventory, one search away |
| [LocalApp.vue:148](../apps/web/src/LocalApp.vue#L148) | Welcome to Comb. | § 5 | Welcome to Comb |
| [LocalApp.vue:161](../apps/web/src/LocalApp.vue#L161) | Check session again | § 1 | Retry connection |
| [localTransport.ts:42](../apps/web/src/localTransport.ts#L42) | Inventory changed. Refresh and reconcile before saving. | § 1,6 | Inventory changed. Refresh and review before saving. |
| [localTransport.ts:44](../apps/web/src/localTransport.ts#L44) | Comb is temporarily unavailable. | § 6 | Comb unavailable. Try again later. |
| [localTransport.ts:45](../apps/web/src/localTransport.ts#L45) | This request conflicts with current inventory or session state. | § 1,6 | Inventory changed. Refresh and review before trying again. |
| [localTransport.ts:46](../apps/web/src/localTransport.ts#L46) | Comb could not complete the request. | § 1,6 | Couldn't complete action. Try again. |
| [workspaces.ts:46](../apps/web/src/workspaces.ts#L46) | quantityText(row.byPurpose[value.value], true) → 500 g | § 7 | 500g |
| [workspaces.ts:50](../apps/web/src/workspaces.ts#L50) | Household use | § 2 | Household |
| [workspaces.ts:58](../apps/web/src/workspaces.ts#L58) | All positive recorded stock, including unassigned stock. | § 1,2 | All stock, including items without an intended use. |
| [workspaces.ts:61](../apps/web/src/workspaces.ts#L61) | Stock explicitly allocated for household use. No food classification is inferred. | § 1,2,3 | Items marked Household. |
| [workspaces.ts:66](../apps/web/src/workspaces.ts#L66) | Make &amp; Sell | § 1 | Make &amp; sell |
| [workspaces.ts:67](../apps/web/src/workspaces.ts#L67) | Stock marked for sale. Intended use does not confirm sale eligibility or availability for a particular customer. | § 1,2,3 | Items marked For sale. |

### Scanner

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/LocalCameraScanner.vue:55](../apps/web/src/components/LocalCameraScanner.vue#L55) | Camera access requires a supported browser and HTTPS. Enter the label code manually instead. | § 1,6 | Camera unavailable. Enter the label code instead. |
| [components/LocalCameraScanner.vue:69](../apps/web/src/components/LocalCameraScanner.vue#L69) | Camera decoding is unavailable. Enter the label code manually instead. | § 1,6 | Camera unavailable. Enter the label code instead. |
| [components/LocalCameraScanner.vue:83](../apps/web/src/components/LocalCameraScanner.vue#L83) | The product barcode decoder failed to load. Using the remaining scan options. | § 1,6 | Barcode scanning unavailable. Enter the barcode instead. |
| [components/LocalCameraScanner.vue:165](../apps/web/src/components/LocalCameraScanner.vue#L165) | Unable to use the camera. Check camera permissions or enter the label code manually. | § 6 | Couldn't use camera. Check permissions or enter the label code. |
| [components/LocalCameraScanner.vue:196](../apps/web/src/components/LocalCameraScanner.vue#L196) | Line the barcode up inside the box or point at a Comb QR label. / Point the camera at a Comb QR label. / The camera stops after one valid code. | § 2,3 | Aim at a barcode or Comb label. / Aim at a Comb label. |
| [components/LocalCameraScanner.vue:198](../apps/web/src/components/LocalCameraScanner.vue#L198) | Product barcode camera decoding is not available in this browser. Enter the barcode or use a keyboard scanner below. | § 1,2,6 | Barcode scanning unavailable. Enter a barcode or use a keyboard scanner. |
| [components/LocalCodePicker.vue:20](../apps/web/src/components/LocalCodePicker.vue#L20) | Enter a Comb location QR code. / Enter a Comb box QR code. / Enter a Comb QR code or numeric product barcode. | § 2 | Enter a Comb place label / Enter a Comb box label / Enter a Comb label or barcode. |
| [components/LocalCodePicker.vue:30](../apps/web/src/components/LocalCodePicker.vue#L30) | Location QR code / Box QR code | § 2 | Place label / Box label |
| [components/LocalLabelLookup.vue:69](../apps/web/src/components/LocalLabelLookup.vue#L69) | Enter a Comb QR code or numeric product barcode. Legacy URLs and other labels are not supported. | § 2,6 | Not a Comb label or barcode. Scan a label or barcode. |
| [components/LocalLabelLookup.vue:70](../apps/web/src/components/LocalLabelLookup.vue#L70) | Enter a Comb QR code. Legacy URLs, UPCs and other labels are not supported here. | § 2,4,6 | Not a Comb label. Scan a box or place label. |
| [components/LocalLabelLookup.vue:79](../apps/web/src/components/LocalLabelLookup.vue#L79) | Scan a location label. | § 2 | Scan a place label. |
| [components/LocalLabelLookup.vue:87](../apps/web/src/components/LocalLabelLookup.vue#L87) | Label not found in this inventory. / Unable to resolve label. Try again. | § 1,6 | Label not found. Try another. / Couldn't read label. Try again. |
| [components/LocalLabelLookup.vue:96](../apps/web/src/components/LocalLabelLookup.vue#L96) | Find by QR code | § 2 | Find by label |
| [components/LocalLabelLookup.vue:98](../apps/web/src/components/LocalLabelLookup.vue#L98) | Close QR lookup | § 2 | Close lookup / Find by label |
| [components/LocalLabelLookup.vue:101](../apps/web/src/components/LocalLabelLookup.vue#L101) | Paste or scan a QR code or product barcode | § 2 | Paste or scan a label or barcode |
| [components/LocalLabelLookup.vue:110](../apps/web/src/components/LocalLabelLookup.vue#L110) | Camera, manual entry or keyboard scanner. Lookup never moves or confirms anything. | § 1,3 | Scan or enter a label code. |
| [components/LocalLabelLookup.vue:121](../apps/web/src/components/LocalLabelLookup.vue#L121) | Open location | § 2 | Open place |
| [components/LocalScanPlacement.vue:66](../apps/web/src/components/LocalScanPlacement.vue#L66) | Location not assigned | § 2 | Place not assigned |
| [components/LocalScanPlacement.vue:102](../apps/web/src/components/LocalScanPlacement.vue#L102) | Choose a record in this inventory. | § 2 | Choose a box or place. |
| [components/LocalScanPlacement.vue:111](../apps/web/src/components/LocalScanPlacement.vue#L111) | Box already at this location. No move or sighting recorded. | § 1,2,5 | Box already at this place |
| [components/LocalScanPlacement.vue:142](../apps/web/src/components/LocalScanPlacement.vue#L142) | Scan a matching location label in this inventory. | § 2 | Scan a matching place label. |
| [components/LocalScanPlacement.vue:150](../apps/web/src/components/LocalScanPlacement.vue#L150) | Unable to resolve this label. Try again. | § 1,6 | Label not found. Try another. |
| [components/LocalScanPlacement.vue:160](../apps/web/src/components/LocalScanPlacement.vue#L160) | Creation response did not match this destination. Review existing locations. | § 1,2,6 | Creation not confirmed. Review existing places. |
| [components/LocalScanPlacement.vue:171](../apps/web/src/components/LocalScanPlacement.vue#L171) | Move saved. Select the next box or finish. | § 5 | Moved. Select the next box or finish. |
| [components/LocalScanPlacement.vue:183](../apps/web/src/components/LocalScanPlacement.vue#L183) | Scan placement | § 1,2 | Move box by scan |
| [components/LocalScanPlacement.vue:185](../apps/web/src/components/LocalScanPlacement.vue#L185) | Scan or select a box and destination. Only an explicit move changes inventory; it does not record a physical sighting. | § 1,2,3 | Scan or select a box and destination, then move. |
| [components/LocalScanPlacement.vue:186](../apps/web/src/components/LocalScanPlacement.vue#L186) | Location not assigned | § 2 | Place not assigned |
| [components/LocalScanPlacement.vue:193](../apps/web/src/components/LocalScanPlacement.vue#L193) | Select a location | § 2 | Select a place |
| [components/LocalScanPlacement.vue:195](../apps/web/src/components/LocalScanPlacement.vue#L195) | Destination location | § 2 | Destination place |
| [components/LocalScanPlacement.vue:205](../apps/web/src/components/LocalScanPlacement.vue#L205) | No eligible boxes on this page. | § 5 | No eligible boxes on this page |
| [components/ui/SearchField.vue:111](../apps/web/src/components/ui/SearchField.vue#L111) | Scan item or box code | § 2 | Scan barcode or box label |
| [scanOverlay.ts:37](../apps/web/src/scanOverlay.ts#L37) | Short barcode: type it in instead. | § 1,6 | Barcode too short. Type it in instead. |

### Dialogs

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/ItemStockFilters.vue:154](../apps/web/src/components/ItemStockFilters.vue#L154) | {pill label} (visible; aria Remove filter: {pill label}) | § 4 | {pill label}, remove filter |
| [components/LocalAssetPurchase.vue:554](../apps/web/src/components/LocalAssetPurchase.vue#L554) | Confirm / Replace / Attach (aria Confirm removal / Replace warranty policy / Attach warranty policy) | § 4 | Remove / Replace / Attach; name starts with the visible verb. |
| [components/LocalModal.vue:32](../apps/web/src/components/LocalModal.vue#L32) | Finish saving, retry, or review the current record before closing. | § 2,3 | Finish saving, retry, or review before closing. |
| [components/PackingBoxTabs.vue:87](../apps/web/src/components/PackingBoxTabs.vue#L87) | Box {number}, {title}, {count} kinds (aria; visible starts with {number}) | § 4 | {number} {title}, {count} kinds, {status} |
| [components/ui/BottomSheet.vue:94](../apps/web/src/components/ui/BottomSheet.vue#L94) | Finish saving, retry, or review the current record before closing. | § 2,3 | Finish saving, retry, or review before closing. |
| [components/ui/ToastHost.vue:52](../apps/web/src/components/ui/ToastHost.vue#L52) | Could not complete the action. | § 6 | Couldn't complete action. Try again. |

### Errors

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/LocalConsumeStock.vue:31](../apps/web/src/components/LocalConsumeStock.vue#L31) | This amount cannot be represented exactly in that unit. | § 1,6 | Enter a quantity that fits this unit. |
| [components/LocalInventoryView.vue:61](../apps/web/src/components/LocalInventoryView.vue#L61) | Workspace preferences unavailable. | § 6 | Couldn't load workspace preferences. Retry. |
| [components/LocalInventoryView.vue:73](../apps/web/src/components/LocalInventoryView.vue#L73) | Save could not be confirmed. Retry or reload preferences. | § 1,6 | Save not confirmed. Retry or reload preferences. |
| [components/LocalMovementForm.vue:99](../apps/web/src/components/LocalMovementForm.vue#L99) | This quantity cannot be represented exactly in that unit. | § 1,6 | Enter a quantity that fits this unit. |
| [components/LocalPackingCapture.vue:323](../apps/web/src/components/LocalPackingCapture.vue#L323) | This quantity cannot be represented exactly in that unit. Edit the quantity before changing units. | § 1,6 | Edit the quantity before changing units. |
| [components/LocalProductionQuantity.vue:17](../apps/web/src/components/LocalProductionQuantity.vue#L17) | This amount cannot be represented exactly in the selected unit. | § 1,6 | Enter a quantity that fits the selected measurement unit. |
| [components/LocalStockDetails.vue:43](../apps/web/src/components/LocalStockDetails.vue#L43) | This quantity cannot be represented exactly in that unit. | § 1,6 | Enter a quantity that fits this unit. |
| [imageUpload.ts:10](../apps/web/src/imageUpload.ts#L10) | This photo couldn't be read (HEIC from the photo library isn't supported). Continuing without a photo. | § 1,5,6 | Couldn't read HEIC photo. Continuing without photo. |
| [imageUpload.ts:12](../apps/web/src/imageUpload.ts#L12) | Choose a JPEG or PNG up to 25 MiB. HEIC is not supported; use a JPEG camera setting or export a JPEG. | § 7 | Choose a JPEG or PNG up to 25MiB. HEIC not supported; use a JPEG setting or export a JPEG. |
| [LocalApp.vue:100](../apps/web/src/LocalApp.vue#L100) | Sign-out could not be confirmed. Check your session and try again. | § 1,6 | Sign-out not confirmed. Check connection and try again. |
| [packingQuantity.ts:30](../apps/web/src/packingQuantity.ts#L30) | Catalogue measurement basis unavailable. | § 1,2,6 | Measurement unavailable. Refresh before editing. |
| [packingRows.ts:36](../apps/web/src/packingRows.ts#L36) | Mixed quantity contracts in one box. | § 1,6 | Mixed measurements. Review box contents. |
| [quantity.ts:23](../apps/web/src/quantity.ts#L23) | Unit must match catalogue basis. | § 1,2,6 | Choose a unit that matches the item type's measurement. |
| [quantity.ts:30](../apps/web/src/quantity.ts#L30) | Enter an exact nonnegative decimal quantity. | § 1,6 | Enter a positive or zero decimal quantity. |
| [quantity.ts:66](../apps/web/src/quantity.ts#L66) | Quantity loses canonical precision. | § 1,6 | Enter a quantity with fewer decimal places. |
| [quantity.ts:70](../apps/web/src/quantity.ts#L70) | Quantity outside supported range. | § 1,6 | Enter a quantity within the allowed range. |
| [quantity.ts:72](../apps/web/src/quantity.ts#L72) | Quantity exceeds available stock or uses a different basis. | § 1,6 | Enter a quantity within available stock and use the matching unit. |
| [stores/appUpdate.ts:27](../apps/web/src/stores/appUpdate.ts#L27) | Comb was updated. | § 5 | Comb updated |

## Item → Item type

These labels refer to an item type (a specific kind of thing), or its navigation or picker, not a physical owned item. The owner has approved **Item type**, not Type on its own; batch 14 implements these wording proposals. A category is a loose grouping (e.g. Electronics); an item type belongs to one. Genuine physical items, quantities, Add item during packing, Move items, and identifying one item are not blanket-renamed. Some rows also appear above for a separate copy/formatting rule; reconcile them in batch 14 rather than making conflicting copy changes.

| File:line | Current | Rule broken (guide section) | Proposed |
| --- | --- | --- | --- |
| [components/AppShell.vue:85](../apps/web/src/components/AppShell.vue#L85) | Items | § 2 | Item types |
| [components/LocalCataloguePicker.vue:72](../apps/web/src/components/LocalCataloguePicker.vue#L72) | Unable to load item definitions. Try again. | § 2 | Couldn't load item types. Try again. |
| [components/LocalCataloguePicker.vue:134](../apps/web/src/components/LocalCataloguePicker.vue#L134) | Item matches | § 2 | Item type matches |
| [components/LocalCataloguePicker.vue:135](../apps/web/src/components/LocalCataloguePicker.vue#L135) | Browse all items | § 2 | Browse all |
| [components/LocalCataloguePicker.vue:136](../apps/web/src/components/LocalCataloguePicker.vue#L136) | Cached choices may be incomplete. Search or browse all items. | § 2 | Search or browse all item types for more matches. |
| [components/LocalCataloguePicker.vue:137](../apps/web/src/components/LocalCataloguePicker.vue#L137) | + New item | § 2 | + New item type |
| [components/LocalInventoryView.vue:606](../apps/web/src/components/LocalInventoryView.vue#L606) | Item name unavailable | § 2 | Item type name unavailable |
| [components/LocalInventoryView.vue:653](../apps/web/src/components/LocalInventoryView.vue#L653) | Some location or item names could not be loaded. | § 2 | Some place or item type names unavailable. Refresh to retry. |
| [components/LocalInventoryView.vue:1052](../apps/web/src/components/LocalInventoryView.vue#L1052) | Choose an existing item. | § 2 | This barcode is already used. Choose a matching item type. |
| [components/LocalInventoryView.vue:1221](../apps/web/src/components/LocalInventoryView.vue#L1221) | Matching catalogue items | § 2 | Matching item types |
| [components/LocalInventoryView.vue:1222](../apps/web/src/components/LocalInventoryView.vue#L1222) | including items with no current stock | § 2 | Open an item type to see all owned items, if any. |
| [components/LocalInventoryView.vue:1223](../apps/web/src/components/LocalInventoryView.vue#L1223) | No catalogue items match this exact barcode. | § 2 | No item types match this barcode |
| [components/LocalInventoryView.vue:1232](../apps/web/src/components/LocalInventoryView.vue#L1232) | + New item | § 2 | + New item type |
| [components/LocalItemActivity.vue:19](../apps/web/src/components/LocalItemActivity.vue#L19) | Item created | § 2 | Item type created |
| [components/LocalItemActivity.vue:20](../apps/web/src/components/LocalItemActivity.vue#L20) | Item details updated | § 2 | Item type details updated |
| [components/LocalItemActivity.vue:60](../apps/web/src/components/LocalItemActivity.vue#L60) | Item activity | § 2 | Item type history |
| [components/LocalItemActivity.vue:73](../apps/web/src/components/LocalItemActivity.vue#L73) | Item activity (page navigation) | § 2 | Item type history |
| [components/LocalItemInformation.vue:305](../apps/web/src/components/LocalItemInformation.vue#L305) | Item information could not be loaded. | § 2 | Couldn't load item type. Retry. |
| [components/LocalItemInformation.vue:556](../apps/web/src/components/LocalItemInformation.vue#L556) | Item information (section accessible name) | § 2 | Item type information |
| [components/LocalItemInformation.vue:557](../apps/web/src/components/LocalItemInformation.vue#L557) | Items (hidden heading) | § 2 | Item types |
| [components/LocalItemInformation.vue:582](../apps/web/src/components/LocalItemInformation.vue#L582) | Items (back label) | § 2 | Item types |
| [components/LocalItemInformation.vue:584](../apps/web/src/components/LocalItemInformation.vue#L584) | Edit item details (Type editor) | § 2 | Edit details |
| [components/LocalItemInformation.vue:594](../apps/web/src/components/LocalItemInformation.vue#L594) | Photos are shared with the catalogue item. | § 2 | Photos apply to the item type. |
| [components/LocalItemInformation.vue:682](../apps/web/src/components/LocalItemInformation.vue#L682) | Item information sections (accessible name) | § 2 | Item type sections |
| [components/LocalItemInformation.vue:687](../apps/web/src/components/LocalItemInformation.vue#L687) | Item stock locations (type-wide section) | § 2 | Places |
| [components/LocalItemInformation.vue:739](../apps/web/src/components/LocalItemInformation.vue#L739) | Item definition details | § 2 | Item type details |
| [components/LocalItemInformation.vue:741](../apps/web/src/components/LocalItemInformation.vue#L741) | Item metadata applies to all recorded placements. | § 2 | Details apply to all items of this item type. (Remove unavailable-feature roadmap.) |
| [components/LocalItemTextForm.vue:47](../apps/web/src/components/LocalItemTextForm.vue#L47) | Save could not be confirmed or the item changed. Review the current item before editing again. | § 2 | Save not confirmed or item type changed. Review before editing again. |
| [components/LocalItemTextForm.vue:76](../apps/web/src/components/LocalItemTextForm.vue#L76) | Review current item | § 2 | Review |
| [components/LocalMediaGallery.vue:43](../apps/web/src/components/LocalMediaGallery.vue#L43) | Item photos (Type-level gallery) | § 2 | Item type photos |
| [components/LocalMediaGallery.vue:197](../apps/web/src/components/LocalMediaGallery.vue#L197) | No item photo available (Type-level gallery) | § 2 | No item type photo |
| [components/LocalMovementForm.vue:314](../apps/web/src/components/LocalMovementForm.vue#L314) | Choose an existing catalogue item. | § 2 | Choose an existing item type. |
| [components/LocalMovementForm.vue:362](../apps/web/src/components/LocalMovementForm.vue#L362) | Choose an existing catalogue item. | § 2 | Choose an existing item type. |
| [components/LocalMovementForm.vue:460](../apps/web/src/components/LocalMovementForm.vue#L460) | Item definition | § 2 | Item type |
| [components/LocalPackingCapture.vue:94](../apps/web/src/components/LocalPackingCapture.vue#L94) | Creation could not be confirmed. Review existing items before creating another. | § 2 | Couldn't confirm creation. Check existing item types before trying again. |
| [components/LocalPackingCapture.vue:334](../apps/web/src/components/LocalPackingCapture.vue#L334) | Enter an item name up to 200 characters. | § 2 | Enter an item type name (up to 200 characters). |
| [components/LocalPackingCapture.vue:420](../apps/web/src/components/LocalPackingCapture.vue#L420) | Creation response did not match the requested item. Review existing items. | § 2 | Couldn't confirm the new item type. Check existing item types before trying again. |
| [components/LocalPackingCapture.vue:543](../apps/web/src/components/LocalPackingCapture.vue#L543) | Item matches (type picker) | § 2 | Item type matches |
| [components/LocalPackingCapture.vue:552](../apps/web/src/components/LocalPackingCapture.vue#L552) | Type a name to create a new item with this barcode. | § 2 | Enter a name to create a new item type with this barcode. |
| [components/LocalPackingCapture.vue:586](../apps/web/src/components/LocalPackingCapture.vue#L586) | Items (navigation) | § 2 | After saving, open the item’s details to add a serial number, purchase date or condition. After packing, find it under Item types. |
| [components/LocalPackingItemCreate.vue:44](../apps/web/src/components/LocalPackingItemCreate.vue#L44) | Enter an item name. | § 2 | Enter a name. |
| [components/LocalPackingItemCreate.vue:78](../apps/web/src/components/LocalPackingItemCreate.vue#L78) | Unable to create item. | § 2 | Couldn't create item type. Try again. |
| [components/LocalPackingItemCreate.vue:85](../apps/web/src/components/LocalPackingItemCreate.vue#L85) | Create catalogue item | § 2 | Create item type |
| [components/LocalPackingItemCreate.vue:86](../apps/web/src/components/LocalPackingItemCreate.vue#L86) | Choose an existing match instead if this item is already defined. | § 2 | Choose a matching item type instead. Creating a new item type doesn't add items. |
| [components/LocalPackingItemCreate.vue:89](../apps/web/src/components/LocalPackingItemCreate.vue#L89) | Item name | § 2 | Name |
| [components/LocalPackingItemCreate.vue:99](../apps/web/src/components/LocalPackingItemCreate.vue#L99) | Create item | § 2 | Create |
| [components/LocalPackingItemCreate.vue:103](../apps/web/src/components/LocalPackingItemCreate.vue#L103) | Search for the item before creating another. | § 2 | Review existing item types before trying again. |
| [components/LocalProductionCompletion.vue:123](../apps/web/src/components/LocalProductionCompletion.vue#L123) | Complete each output with an item | § 2 | Choose an item type, quantity, destination and use for each output. Check batch dates. |
| [components/LocalProductionCompletion.vue:208](../apps/web/src/components/LocalProductionCompletion.vue#L208) | each item’s measurement basis | § 2 | Enter actual measurements or counts for each item type. Each output creates a batch. |
| [components/LocalProductionCompletion.vue:231](../apps/web/src/components/LocalProductionCompletion.vue#L231) | Output item | § 2 | Output item type {number} |
| [components/LocalProductionItemPicker.vue:49](../apps/web/src/components/LocalProductionItemPicker.vue#L49) | Item lookup failed. Retry. | § 2 | Couldn't load item types. Retry. |
| [components/LocalProductionItemPicker.vue:75](../apps/web/src/components/LocalProductionItemPicker.vue#L75) | Box labels do not select a recipe item. | § 2 | Scan a barcode, not a box label. |
| [components/LocalProductionItemPicker.vue:93](../apps/web/src/components/LocalProductionItemPicker.vue#L93) | No matching catalogue items. | § 2 | No matching item types |
| [components/LocalProductionItemPicker.vue:95](../apps/web/src/components/LocalProductionItemPicker.vue#L95) | + New item | § 2 | + New item type |
| [components/LocalProductionWorkspace.vue:177](../apps/web/src/components/LocalProductionWorkspace.vue#L177) | distinct items per direction | § 2 | Enter a name, different item types per direction and positive quantities. |
| [components/LocalProductionWorkspace.vue:253](../apps/web/src/components/LocalProductionWorkspace.vue#L253) | each catalogue item’s measurement basis | § 2 | Enter quantities in each item type's measurement or count. Saving a recipe doesn't change stock. |
| [components/LocalQuickPack.vue:460](../apps/web/src/components/LocalQuickPack.vue#L460) | Creation response did not match the requested item. Review existing items. | § 2 | Couldn't confirm creation. Check existing item types. |
| [components/LocalQuickPack.vue:709](../apps/web/src/components/LocalQuickPack.vue#L709) | Items (navigation) | § 2 | After packing, find the item under Item types to add a serial number, purchase date or condition. |
| [components/LocalQuickPack.vue:713](../apps/web/src/components/LocalQuickPack.vue#L713) | catalogue item | § 2 | New items: removes the added quantity, not the item type or its photos. |
| [components/LocalReferenceManager.vue:83](../apps/web/src/components/LocalReferenceManager.vue#L83) | Item catalogue | § 2 | Item types |
| [components/LocalReferenceManager.vue:348](../apps/web/src/components/LocalReferenceManager.vue#L348) | + Add catalogue item | § 2 | + Add (accessible name: Add item type) |
| [components/LocalReferenceManager.vue:352](../apps/web/src/components/LocalReferenceManager.vue#L352) | Define items once | § 2 | Define an item type once, then add items when packing. |
| [components/LocalReferenceManager.vue:410](../apps/web/src/components/LocalReferenceManager.vue#L410) | Edit / Add catalogue item (dialog) | § 2 | Edit item type / Add item type |
| [components/LocalReferenceManager.vue:412](../apps/web/src/components/LocalReferenceManager.vue#L412) | Edit / Add catalogue item (heading) | § 2 | Edit item type / Add item type |
| [components/LocalReferenceManager.vue:428](../apps/web/src/components/LocalReferenceManager.vue#L428) | Changes to this item definition apply wherever the item is recorded. | § 2 | Changes apply to all items of this item type. Move items to change their place. |
| [components/LocalStockView.vue:165](../apps/web/src/components/LocalStockView.vue#L165) | Item name, batch or box | § 2 | Item type name, batch or box |
| [components/LocalStockView.vue:171](../apps/web/src/components/LocalStockView.vue#L171) | Clear selected item × | § 2 | Clear item type × |
| [packingRows.ts:106](../apps/web/src/packingRows.ts#L106) | + New item: {name} | § 2 | + New item type: {name} |
| [packingRows.ts:121](../apps/web/src/packingRows.ts#L121) | Creates the item, then adds it to this box | § 2 | Creates the item type, then adds an item to this box |

## Suggested fix batches (separate small PRs)

Start with shared date infrastructure; do not land unrelated wording or
behaviour changes in that PR. Each subsequent area gets its own PR,
retains the review workflow, updates copy assertions and synthetic visual
checks, and validates the workflows triggered by path filters.

1. **Shared date component (§7).** Use semantic &lt;time datetime="…"&gt;
   with an exact absolute date/time; relative text only for the last week.
   On pointer hover (and keyboard focus) show the actual date/time in a
   tooltip. On touch, tap toggles relative/actual and tap again returns;
   ensure keyboard operability and that assistive technology hears both
   values once without duplicate announcements. Accessible name begins
   with visible text in either state. Tests: date-only UTC without day
   shifts, timestamps in local time including midnight/week boundary,
   Yesterday, 3 days ago, older dates absolute, keyboard focus and touch
   toggle, and both date strings exposed to screen readers. No change to
   stored dates or API. Migrate the existing absolute timestamp sites
   and read-only date-only consumers.
2. **Shared quantities and formatting (§7).** Correct symbolic spacing,
   count prefix, word spacing and singular warranty units. Preserve exact
   decimal conversion, currency codes/precision, custom details, and
   input/print dimensions.
3. **Scanner.** Label/barcode vocabulary, practical camera fallback,
   error copy and scan/lookup context.
4. **Find.** Results, row actions, accessible subjects and empty states.
5. **Places.** Place vocabulary, nested-place hints, photo/unavailable
   states and directly assigned boxes.
6. **Boxes.** Row actions, box/place confirmation, label previews
   and history; retain explicit confirmation requirements.
7. **Pack.** Capture, tabs, session/done/Undo copy; preserve all write
   safety and real quantity semantics.
8. **Stock and details.** Grouped details, stock filters, movement,
   use-up and production/history copy. Review group scope and measured
   Supply wording, never change inventory writes.
9. **Purchase and warranty.** Concise labels, singular duration, historical
   snapshot and unverified coverage language; preserve price currency,
   association versions and frozen terms.
10. **Items and item types (non-rename copy).** Description, category, details,
    barcodes and help text that does not depend on the rename.
11. **Settings.** Account/household/workspaces copy and shared policies.
12. **Dialogs.** Button label-in-name, concise confirm/cancel/close copy.
13. **Errors.** Shared transport and UI failures, toasts and conflict
    messaging; distinguish unconfirmed writes from definite failures.
14. **Item → Item type.** Apply the owner-approved item type terminology
    across navigation, pickers and item type details, including the 69
    proposed replacements above. Update accessible names and copy assertions;
    leave identifiers, URLs, API and persisted data unchanged. Keep genuine
    physical-item wording unchanged; coordinate overlapping proposals with
    the other batches.

## Counts by area

Counts are table rows (one source location/rule group; alternatives may share a
row). Accessible-name/issue/formatting cross-references are not counted again
outside their area tables. The item type rename inventory is separate; an
occurrence with an independent rule may also appear in its area.

| Area | Findings |
| --- | ---: |
| Find | 59 |
| Pack | 76 |
| Items and item types | 107 |
| Places | 48 |
| Boxes | 66 |
| Stock and details | 197 |
| Purchase and warranty | 40 |
| Settings | 24 |
| Scanner | 32 |
| Dialogs | 6 |
| Errors | 18 |
| Item → Item type | 69 |
| **Area findings subtotal** | **673** |
| **Total rows including item type rename inventory** | **742** |
