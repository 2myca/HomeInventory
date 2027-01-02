# BoxTrack — Status

## Item page — Stock & places rows (#290), 2027-01-01

Candidate branch `stock-places-290`, merged main `2a3b4f4` (#289 generated settings, after #288 store suggestions). Front end only. Claude approved `809910f` with CI green; CI reruns after the main merge.

- One shared row and ActionMenu for all stock and expanded items, a chevron for groups, exact box/place routes, intended-use markers and item/places totals across stock pages. Filtered totals count matching quantities, not the whole represented group; the existing whole-group notice remains.
- Existing exact member paging and group/segment details, stock edits, movement and Undo remain authoritative. Multi-segment Move and Intended use & batch explicitly expand for an item choice rather than applying a write to an arbitrary member. No new persistence, route grammar, dependency, API or generated types.
- Component/integration regressions and synthetic desktop/mobile collapsed, expanded and menu visual checks updated. Previous head `809910f` passed CI and all six synthetic visual states; merge-head validation is tracked in PR #292. No local npm build or real-device validation claimed. Next: post-merge CI/review and owner merge, then the separately approved single Details sheet.

## UI workstream — Generated settings screen (#287), 2027-01-01

Branch `generated-settings-287`, based on verified main `9a89e0e`. Settings
rows use the registry read and versioned per-level writes, one layout and
shared controls. Labels and hints are checked against declared copy keys.
Account is hidden, warranty policies are under Household, and existing
workspace slots and local scanner feedback are preserved. Synthetic phone
and desktop Settings checks updated. Front end only; no API, generated type,
schema, dependency or deployment change. CI and visual evidence in the PR.

## UI workstream — Store suggestions (#286, #272 part 3), 2027-01-01

Shared free-text SuggestField for purchase and stock details, including group and individual edits. The existing session-bound `storeNames` read supplies up to eight names in server order via a Pinia action; no client cache or separate store list. Debounced abortable reads, keyboard and pointer selection, a new-name option and silent text fallback. Existing trimmed purchase and stock writes, versions, and receipts unchanged. Unit and integration regressions plus desktop/phone synthetic visual scenarios in `tools/visual/find-dashboard.mjs`. No server, spec, generated types, migration, dependency or deployment change. CI evidence tracked on the PR.

## Server workstream — Store names for suggestions (#272 part 3), 2026-12-31

Branch `store-names-272` on verified main `a88233c` (#278 merged).

| Part | State |
| --- | --- |
| `GET /stores`: names from purchases and stock, with a use count and a search | Done |
| Transport method `storeNames` in `localApi.ts` | Done |
| The suggestions in the Store field | Not here: ChatGPT, after this is merged |

- Local v1 draft.46, v2 candidate draft.11. No migration: the schema head stays 0042. Hosted draft.8 and auth 0003 unchanged. No new dependency, screen, costing, GroundCore, activation, deployment or production migration.
- Run locally: shared persistence on PostgreSQL 16 and MariaDB 10.11 (201 tests each), local HTTP on MariaDB 10.11 (44), unit (273), web typecheck, tests (637) and builds. CI uses PostgreSQL 17 and MariaDB 11.4; its results are in the PR.
- Decisions: "Store names for suggestions" in DECISIONS.md. Entry files: `store_names.py` in `boxtrack_application`, `store_spellings` in `boxtrack_persistence/inventory.py`.
- Next: review, the owner's merge, then the Store field.

## Server workstream — Settings registry (#274 phase 1), 2026-12-30

Branch `settings-registry-274` on verified main `5877395` (#270 merged).

| Part | State |
| --- | --- |
| Registry in code (`setting_types.py`), copied into `setting_types` by every upgrade | Done: `household.currency`, `lookup.online` |
| `setting_values`: global, household and user, with locks, versions and forced RLS (0042) | Done |
| Resolution and `get_setting(SettingKey.…, context)`; the barcode lookup uses it | Done |
| `GET /settings`, `PATCH /settings/{settingKey}/{level}` | Done |
| `household_settings.default_currency` and `online_lookup` moved, columns dropped. `/household-settings` answers as before | Done |
| Export and import of household and user values | Done. Still no command for a whole import (#261) |
| Transport methods in `localApi.ts` | Done |
| Generated screen, labels, Account hidden, policies under Household | Not here: phase 2, ChatGPT |
| Device settings | The client's, phase 2 |

- Local v1 draft.45, v2 candidate draft.10, migration 0042. Hosted draft.8 and auth 0003 unchanged. No new dependency, screen, costing, GroundCore, HA add-on, activation, deployment or production migration.
- **0042 is not compatible with an older running server.** Back up, stop the server, upgrade, start the new one.
- Run locally: shared persistence on PostgreSQL 16 and MariaDB 10.11 (196 tests each), local HTTP on MariaDB 10.11 (43), local identity (1), unit (267), web typecheck, tests (589) and builds. 82 guards were broken one at a time, and a test failed for 81. The other one, the lock on a value's own row, is a second layer behind the lock on the setting. CI uses PostgreSQL 17 and MariaDB 11.4; its results are in the PR.
- Confirmed by the owner, 2026-12-30: the local owner is the admin of the instance, and user values are per account in a household. See "Settings registry" in DECISIONS.md.
- Entry files: `setting_types.py`, `setting_values.py` and `household_settings.py` in `boxtrack_persistence`; `settings.py` in `boxtrack_application`.
- The Claude review approved `e73a75d`. The Claude review approved `2135eab` too. All five findings of ChatGPT's second review and re-check are fixed on the branch; see "Review follow-up" in the PR. The first one added an order of locks for settings, in DECISIONS.md.
- 0042 was edited in place, because it is not released. **A preview database that this branch created before the second review has to be created again.**
- For the importer (#261): two rules about locks, in "Lock order for settings" in DECISIONS.md.
- Next: ChatGPT's look at findings 4 and 5, the owner's merge, then phase 2.

## Server workstream — Barcode lookup (#237), 2026-12-29

Branch `barcode-lookup-237` on verified main `41c8412` (#266 to #269 merged).

| Part | State |
| --- | --- |
| `GET /barcodes/{code}/lookup`: household, global types (empty), cache, Open Food Facts, UPCitemdb | Done |
| Setting `onlineLookup`: read for members, change for the owner, export and import | Done |
| `canManage` in the settings answer: whether the caller may change them | Done |
| Cache of the whole instance (0041), circuit breaker, limits per provider for the whole server and per household | Done |
| Transport method `lookUpBarcode` in `localApi.ts` | Done |
| Global types (step 2) | Not here: #238. The interface is `GlobalTypes` in `barcode_lookup.py` |
| Screens: suggestion and prefilled New item, credit for Open Food Facts, the switch in Settings | Not here: a ChatGPT PR, and #240 |
| Images | Not here, by owner decision |

- Local v1 draft.44, v2 candidate draft.9, migration 0041. Hosted draft.8 and auth 0003 unchanged. No new dependency, costing, GroundCore, HA add-on, activation, deployment or production migration.
- New optional server variables `BOXTRACK_LOOKUP_CONTACT_URL`, `BOXTRACK_LOOKUP_HOUSEHOLD_LIMIT` and `BOXTRACK_UPCITEMDB_KEY`; see [INTEGRATIONS.md](INTEGRATIONS.md).
- **Blocked for a hosted service** until the providers' licences and the scale are settled; see DECISIONS.md.
- UPC-E codes are not expanded: 58% of them are valid EAN-8 codes too. Needs an issue of its own; the reasons are in DECISIONS.md.
- Run locally: shared persistence on PostgreSQL 16 and MariaDB 10.11 (174 tests each), local HTTP on MariaDB 10.11 (42), local identity (1), unit (254), web typecheck, tests (588) and builds. CI uses PostgreSQL 17 and MariaDB 11.4; its results are in the PR.
- **Not verified:** the real services. The tests use a fake server on the same machine. After merge, the owner looks up one food, one other product and one barcode that nobody knows in the preview. For the last one UPCitemdb should say `miss`; if it says `error`, its `NOT_FOUND` has to be accepted after all.
- Decisions: "Barcode lookup" in DECISIONS.md. Entry files: `barcode_lookup.py`, `barcode_providers.py`, `barcode_cache.py`.
- The Claude review approved `865cb1d`. The second review by ChatGPT asked for three changes at `5dc0ea0`, and its re-check of `1022957` for one more. All are made; see "Review follow-up" in the PR. Next: ChatGPT's look at the last one, the owner's merge, then the screens.

## UI workstream — Group detail edit sheet (#263 part C), 2026-12-29

Branch `group-details-sheet-263`, based on verified main `6cc75a7` (#265 merged).
Front end only: one group read with shared/mixed values, definitions and record counts, and one token-guarded atomic group save with a single receipt/Undo. Expanded units and individual stock-record edits still use the single-segment path. On 412, reload the group before the next save, preserving compatible field edits; on an uncertain receipt, close and refresh without replay. The read limit prevents opening the form. No server, contract, generated type, migration, costing, activation or deployment change. Regressions in `LocalSegmentDetails.test.ts`; synthetic desktop/phone runtime screenshots and request counts in `tools/visual/find-dashboard.mjs`. CI and visual artifact in the PR. Next: owner review and squash-merge #263 part C; #241 remains separate.

## Server workstream — One read and one write for a display group (#263), 2026-12-29

Branch `group-details-263` started on main `95c549b` (#260 merged), with main `bec2edd` (#264, below) merged in.

| Part | State |
| --- | --- |
| A. `GET /placements/{placementId}/group-details`: shared values or mixed, token, totals | Done |
| B. `PATCH` on the same path: the whole group or its first units, in one transaction, with one Undo | Done |
| Transport methods in `localApi.ts` | Done |
| C. The edit sheet uses both | Not here: ChatGPT, after this is merged |
| Merging equal segments on move | Not done, by owner decision |

- Local v1 draft.43, v2 candidate draft.8. No migration: the schema head stays 0040. Hosted draft.8 and auth 0003 unchanged. No costing, GroundCore, HA add-on, activation, deployment or production migration.
- Run locally: shared persistence on PostgreSQL 16 and MariaDB 10.11 (153 tests each), local HTTP on MariaDB 10.11 (41), local identity (1), unit (208), web typecheck, tests (556) and builds. CI uses PostgreSQL 17 and MariaDB 11.4; its results are in the PR.
- Decisions: "One read and one write for a display group" in DECISIONS.md, with the lock order for Types and segments. Entry files: `lock_order.py`, `set_group_details` and `undo_segment_details` in `detail_writes.py`, `group_details` in `type_details.py`.
- All four findings of the second review are fixed on the branch; see "Review follow-up" in the PR. The first one changed the lock order of every write that needs a Type, moves and production included.
- Next: the follow-up check of the reviews, then the owner's merge, then part C in `LocalSegmentDetails.vue`.

## UI workstream — Purchase & warranty overlay (#250), 2026-12-29

Branch `purchase-warranty-overlay-250` on verified main `95c549b`. Front end only: independent Purchase and Warranty tabs with a discard guard, household currency default and exact minor-unit validation, shared currency search, Type manufacturer-warranty prefill, authoritative saved estimate and lighter copy. Each tab preserves the other tab's saved fields and uses the same versioned purchase write and readback; existing frozen extension snapshots remain read-only until the #241 picker. No API, persistence, generated type, receipt, costing or deployment changes. Component and integration regressions plus six synthetic desktop/phone screenshots in `tools/visual/find-dashboard.mjs`. Actions and visual evidence are tracked in the PR; required before owner merge. Next: review #250; #241 remains separate.

## Server workstream — Household default currency (#251), 2026-12-29

Branch `household-default-currency-251`, started on main `2ac3834` (#257 merged), with main `2892e12` (#259) and `b496016` (#262), both below, merged in.

| Part | State |
| --- | --- |
| Stored setting (0040), read for members, change for the owner | Done |
| Optional currency when provisioning; region table for later | Done |
| Household export, and the import step for this setting | Done. An importer for a whole household is #261 |
| Transport methods in `localApi.ts` | Done |
| Screens | Not here: Settings → Household is #240, prefilling is #250 |

- Local v1 draft.42, v2 candidate draft.7, shared 0040; hosted draft.8 and auth 0003 unchanged. New local permission `boxtrack.household.manage`. No costing, GroundCore, HA add-on, activation, deployment or production migration.
- Run locally: shared persistence on PostgreSQL 16 and MariaDB 10.11 (128 tests each), local HTTP on MariaDB 10.11 (40), local identity (1), unit (208), web typecheck, tests (546) and builds. CI uses PostgreSQL 17 and MariaDB 11.4; its results are in the PR.
- Decisions: "Household default currency" in DECISIONS.md. The second review's finding (restore integrity) is fixed; see "Review follow-up" in the PR. Next: the owner's merge.

## UI workstream — Phase 6c-1 Type details, barcodes and category (#178), 2026-12-29

Branch `phase-6c1-type-editors`, based on verified main `2ac3834` (#257 merged, all ten triggered workflows green; no open PRs at branch start). Local v1 draft.41, v2 candidate draft.6 and migration 0039 unchanged. Candidate awaiting review: Type edit route uses existing definition and barcode transports, fixed Purchased/Store rows, all seven kinds, stable option keys, archived details, keyboard ordering, barcode-only scanner entry, and the standard SearchField category picker with household suggestions. Type reads show the full barcode list; exact scan results verify secondary codes against Type reads, retaining scope/version checks. No server, API, generated type, migration, costing, or production change.

Details and barcode writes save independently of the name/category form; on cancellation the parent still refreshes if a child write occurred. Reordering details uses versioned single-definition writes (the transport has no multi-row operation); a partial/uncertain outcome reloads current order before another write. Legacy text removal uses the ordinary versioned upc edit, preserving the barcode list. Test coverage in `LocalTypeEditors.test.ts` and real synthetic desktop/phone screenshots in `tools/visual/find-dashboard.mjs`; Actions results and screenshot artifact in the PR. Next: phase 6c-2 Item detail values/group expansion and quantity-scoped edit/Undo; do not change the costing gate.


## UI workstream — Phase 6c-2 stock row details (#178), 2026-12-29

Branch `phase-6c2-stock-details`, based on verified main `2892e12` (#259 merged; all four PR workflows successful). Front end only: uses the existing server group label/key, totals and purpose breakdown; exact group read plus explicit 50-member paging; count-limited detail changes, archived-value clearing, measured whole-row edits and receipt Undo. Filtered lists retain their existing segment-level server counts, but show whole group totals as decided in Phase 6a. A repeated key collapses within each server page; the next page can still contain that group.

An edit spanning several real segments uses distinct versioned, receipt-backed writes in the same member order as the expanded units. Mixed values stay untouched unless explicitly edited. Only the changed fields on each selected segment are sent. The existing API has no atomic multi-segment edit/Undo, so a partial or unconfirmed result stops further writes, reloads, and offers Undo for confirmed receipts only; the user may choose a particular unit instead. No server, API, generated types, migration, costing or deployment changes. Synthetic desktop/phone visual states and test results are tracked in the PR; CI is required before merge. Next: review 6c-2 and follow the approved roadmap.

## Server workstream — Phase 6b Type detail writes (#178), 2026-12-28

Branch `phase-6b-type-detail-writes`, started on main `c008ef4` (#246 merged), with main `293ad34` (#258, below) merged in. #256 (item page filters, web only) is open and shares no file with this branch.

| Part | State |
| --- | --- |
| Details of a Type: list, create, edit, archive, restore | Done |
| Details of an Item: set and clear, for all or some units (split), with Undo for 24 hours | Done |
| Item history: detail changes with the number of units | Done |
| Barcodes of a Type: list, add, remove, reorder; `upc` follows the first one | Done |
| Paged members of one display group | Done |
| Screens | Not here: 6c |
| Merging when stock moves next to an equal segment | Not done, by owner decision for 6b |

- Migration 0039 adds only `segment_detail_changes`, which Undo needs. Local v1 draft.41, v2 candidate draft.6, because #258 took draft.40 and draft.5; hosted draft.8 and auth 0003 unchanged. No costing, GroundCore, activation, deployment or production migration, and no screen: the history panel only got two labels.
- Run locally: shared persistence on PostgreSQL 16 and MariaDB 10.11 (118 tests each), local HTTP on MariaDB 10.11 (38), local identity (1), unit (196), web typecheck, tests and builds. CI uses PostgreSQL 17 and MariaDB 11.4; its results are in the PR.
- Decisions: "Phase 6b" in DECISIONS.md. Behaviour: ASSET-STOCK-METADATA.md. The owner answered the PR's four questions on 2026-12-28; the answers are in both.
- All three findings of the second review are fixed on the branch (table in DECISIONS).
- Next: the owner's merge, then 6c (screens). Entry files: `detail_writes.py`, `segment_identity.py`, `type_detail_rules.py`, the barcode mirror in `models.py`.

## Server workstream — Phase 6a Type details (#178), 2026-12-28

Branch `phase-6a-type-details` on main `b3c498a` (#253 merged). Schema and reads only: migration 0038 (`type_detail_definitions`, `placement_detail_values`, `type_barcodes` with backfill, default warranty, Purchased and Store), additive local read fields with computed display groups, barcode lookups on `type_barcodes`, one merge guard for every split and merge, and export classification. Local v1 draft.39, v2 candidate draft.4, shared 0038; hosted draft.8 and auth 0003 unchanged. No UI, no write endpoint, no activation, no production migration. All six findings of the second review are fixed on the branch (table in DECISIONS). Run locally: shared persistence on PostgreSQL 16 and MariaDB 10.11 (96 tests each), local HTTP on MariaDB 10.11 (36), local identity (1), unit (191), web typecheck, tests and builds; CI uses PostgreSQL 17 and MariaDB 11.4. Next: 6b writes (a paged read of one display group, definition CRUD, detail values through the split primitive, merge on move, barcode CRUD). Entry files: `segment_identity.py`, `type_detail_rules.py`, `stock_transfers.py`. Owner decisions needed are listed in the PR.

## Follow-up to 6a — Intended use on stock rows (#254), 2026-12-28

Branch `stock-row-purpose-254` on main `c008ef4` (#246 merged; #256 and #257 open). Read only: item placements, stock, box contents, Find and the exact placement return each segment's `purpose` with the local opt-in. Local v1 draft.40, v2 candidate draft.5; hosted draft.8 unchanged. No migration, write path, UI, costing, GroundCore or deployment change. Run locally: shared persistence on PostgreSQL 16 and MariaDB 10.11 (98 tests each), local HTTP on MariaDB 10.11 (36), unit (196), web typecheck, tests and builds; CI results are in the PR. Next: #257 takes the following draft numbers, and the item page (#256) can read `purpose` from the rows instead of one stock details request per row.

## Cache headers and reload prompt (#248), 2026-12-28

Branch `cache-headers-reload-prompt-248` (PR #253) on main `ecc66fb` (#249 merged; #246 open). Content-hashed build files are cached for a year; the page and everything else stay `no-store`. An open page whose build is gone offers "Comb was updated." with Reload, never by itself. Correction to #248: `main` already sent `no-store` everywhere, so the prompt is the fix for the report, not the headers. The app-wide `no-store` hook in `boxtrack_local_auth/http.py` has one explicit exception for public build files; the second review approved it. Its two front-end findings are fixed: the prompt waits for a whole packing photo save, and the check for a missing WebAssembly file no longer delays the scanner fallback. CSP, API, schema, migrations, authorization, costing, HA add-on and GroundCore unchanged. Run locally: Python and web unit tests, type check, both production builds, and the Chromium check against the real runtime over TLS. CI results are in the PR. After merge: the owner checks on iPhone and Mac Safari that a tab left open across a rebuild shows the prompt.

## Scanner guide and device feedback (#239, #242), 2026-12-27

Branch `scanner-aiming-feedback-239` on main `cb06887` (#236 merged). The aiming box tracks the actual centre crop with the preview's object-fit and size; detection corners are transformed from decoder pixels to camera pixels. Ambiguity and too-small readings are dashed amber, accepted ones solid green for 300 ms before the existing result flow. Device-only preferences default to no beep and vibration on; Settings placement is temporary until #240. The existing QR format, full-code minimum, two-read confirmation, short-code refusal and pass planner remain in place. #242 now waits for finished animations and stable geometry; the CI visual script repeats 20 openings, including a slowed animation. Screenshots and final-head CI evidence in the PR; physical devices still require owner acceptance. No server, API, database, CSP, costing or GroundCore change.

## Scanner fix — product barcodes under CSP (#234), 2026-12-27

Branch `fix-234-product-barcode-csp` (PR #236), main merged in at `cdd9ad8` (#235). Cause proven first: the new Chromium check failed on main's code with a `script-src` / `wasm-eval` violation. Adds only `'wasm-unsafe-eval'` to the modern app's policy, from one shared definition; a visible decoder failure; a full-resolution centre-crop pass; and synthetic UPC-A/EAN-13 regressions in unit tests and under the real policy. No API, schema, migration, authorization, HA add-on or GroundCore change.

Second review approved the policy as is. Follow-up: the barcode you aim at wins, and the decoder's MIME type is asserted. Owner decision after a time-boxed experiment: the camera refuses UPC-E and EAN-8, with a hint to type them, because part of a tilted or cut EAN-13 can look like one. Product codes now also need two matching readings and at least 2.2 px per module; smaller ones show "Move closer". **Known gap for the owner:** a badly out-of-focus barcode can rarely still be misread at any size; see the 2026-12-27 entry of DECISIONS.md. After merge: owner checks real UPC-A and EAN-13 labels, including tilted and distant ones, on iPhone Safari and Mac Safari; the aiming guide stays in #189.

## UI/UX workstream — Phase 3b-2 (#190, #215 Amendment 3), 2026-12-23

Branch `phase-3b2-multi-box-screens` on verified main `c3807b6` (#222 merged, no open PR). Multi-box screen, server area migration, separate box state/name chips, category suggestion, close/reopen/finish, outbound guarded Undo, conditional stock/per-box reads and batch polling. Session writes reconcile CAS, not receipt-backed; stock safety remains unchanged. UI only plus docs and synthetic screenshots. GitHub Actions only, no local build or tests; final results in PR. No production change or workflow edits.

## Server workstream — Phase 3b-1b (#215 Amendment 3), 2026-12-23

Branch `phase-3b1b-packing-read-fields` on main at `f4a0e71` (#221 merged, no open PR). Additive read fields, no migration, no write-path change: `itemKinds` and `countedUnits` (count units only, measured never summed) in the shared box-state projection; `containerId` and `itemCategory` (current) in the account-private additions history. Run locally: shared persistence on PostgreSQL 16 and MariaDB 10.11 (74 tests each), local HTTP on MariaDB 10.11 (35), unit (182), spec, web generation/typecheck/tests/builds; CI uses PostgreSQL 17 and MariaDB 11.4. Next: 3b-2 UI.

## Server workstream — Phase 3b-1 (#215), 2026-12-22

Branch `phase-3b1-packing-sessions-server`, based on main at `1dc459c` (#220 merged, no open PR). Multi-box packing sessions (server only): migration 0037 (session area, `packing_session_boxes`, `container_packing_states`, `transfer_out`), session endpoints, outgoing undoable moves, implicit reopen and emptied-clears-Closed, box packing state as its own reads (`packing-state`, `packing-states`; Amendment 2), strong ETag/304 on box contents and packing state, new household inventory export. Box records, legacy continuation and cost candidate unchanged. Run locally: shared persistence on PostgreSQL 16 and MariaDB 10.11 (71 tests each), local HTTP on MariaDB 10.11 (35), local identity, unit (182), spec, web typecheck/tests/builds; CI uses PostgreSQL 17 and MariaDB 11.4. `integration_inventory_http.py` runs in CI only (private GroundCore package). Next: 3b-2 UI.

## UI/UX workstream — Phase 3a-1 (#190), 2026-12-20

Branch `phase-3a1-packing-screen`, based on main at `9f87db5` (#214 merged). New packing screen on today's one-box continuation: optional area (device-local, ordering only), contents grouped per item with thumbnails and "New · add details", thumb-zone Add item / Scan / Finish, quick capture sheet (camera first, explicit stock / add another / new item rows, on-device resize), Undo toast on the existing guarded undo, ~10 s live refresh. No server changes. Continuation state moved to `stores/packing.ts`; LocalInventoryView 1263 → 1236 physical lines. Navigation lock and Switch box unchanged (3a-2). GitHub Actions only, no local build or tests; final-head results in the PR.

## UI/UX workstream — Phase 1a-2 (#202), 2026-12-13

Modern local and measured frontend visible BoxTrack copy renamed to Comb, including sign-in, search, scanner and label guidance, print titles, accessibility labels and user-facing errors. Existing technical identifiers, QR payloads, legacy preview, HA add-on and workflows are unchanged. Five visible-string assertions updated. GitHub Actions only, no local build or tests; final-head results recorded in PR. The parallel #186 workstream remains separate.

## UI/UX workstream checkpoint — 2026-12-13

Phase 1 (#188), branch `phase-1-home-navigation`, based on `2afebe6` (#210 and #211 merged, no open PRs). Home and Find separated; responsive navigation, More sheet and shared route-store lock; global Scan reuses existing scanner. Home-only recent activity state/queue extracted; LocalInventoryView 1276 → 1263 physical lines. HomeView replaces LocalFindDashboard. Existing search, packing and domain contracts preserved. Synthetic Home desktop/390px phone screenshots through the existing find-dashboard-screenshots artifact. GitHub Actions only; final run links in PR. No functional costing advancement. Next UI phase: #189; #186 0b-3 remains separate.

## Prior UI/UX checkpoint — 2026-12-13

Phase 0b-2 (#186), branch `phase-0b-search-field`, based on main
`b3b3e9704c5304589fcbc88dc0250f6154e23e43` after #208 and #209 merged
and #185 closed. Shared SearchField overlay replaces the implementation
behind LocalRecordPicker without changing domain callers, API contracts,
selection logic or production costing safeguards. Desktop flip, phone
visual-viewport sizing, keyboard/ARIA and persistent toast live-region
regression coverage added. GitHub Actions only, no local build or tests;
final-head results in PR. Next #186 slice: 0b-3 after owner squash-merge.
Find and stock search remain #188; brand/copy and functional costing
workstreams remain separate.

## Prior UI/UX checkpoint — 2026-12-13

Phase 0a-5 (final #185), branch `phase-0a-split-box-pack`, based on main with #206 and #207 merged. Box and Pack presentation extracted; LocalInventoryView 1375 → 1276 physical lines, BoxView 172, PackView 58. All orchestration, lock inputs, route resolution and child APIs remain in place. Added box edit, pending packing start/add/finish, packing switch and stale box detail navigation regressions without changing existing assertions. #185 is complete on owner squash-merge; orchestration retirement is tracked per redesign phase (#188, #189, #190, #191, #192), each reporting LocalInventoryView line count. No temporary composables. GitHub Actions only, no local build or tests; final-head run links and results in PR. Functional costing, brand and #186 workstreams remain separate.

## Prior UI/UX checkpoint — 2026-12-13

Phase 0a-4 (#185), branch `phase-0a-split-locations-items`, based on squash-merged #205 at `e864df3df2bfb7b7edd7ca155325a5ca182cccdb` with #204 merged and no open PR at recovery. Locations and Items route composition extracted: LocalInventoryView 1374 → 1375 lines, LocationsView 53 lines, ItemsView 63 lines (physical lines). Shared reference manager and all child API/state/focus implementations retained; route resolution, navigation locks and cross-workspace context stay authenticated. Added location edit, both placement task navigation locks and stale location resolution regressions; existing assertions unchanged and no tests moved. GitHub Actions only, no local build or tests; final-head run links and actual results in PR. Next UI slice: Box and Pack after 0a-4 merges. Functional costing and #202 brand workstreams remain separate.

## Prior UI/UX checkpoint — 2026-12-13

Phase 0a-3 (#185), branch `phase-0a-split-settings-labels`, based on squash-merged PR #203 at `78e76c6c8c2db6f0bc6c6bd5c75df970a0df2228` with no other open PR. Settings and Labels route views extracted: LocalInventoryView 1386 → 1374 lines, SettingsView 36 lines, LabelsView 17 lines (physical lines). Existing shared preferences, save lock, route guards and QR/warranty components retained. Added integration coverage for pending preference saves and late label responses; no existing assertions changed or moved. GitHub Actions only; no local build or tests. Final-head CI and review required before owner squash-merge; see this slice's PR for run links. Next UI slice: Locations and Items extraction, after 0a-3 is merged. Functional costing checkpoint remains separate.

## Prior UI/UX checkpoint — 2026-12-13

Phase 0a-2 (#185), branch `phase-0a-shell-home`, based on squash-merged PR #199 at `4fc415a662f738a885c4d0cb2e398c6571324b00` with no other open PR. Persistent AppShell, canonical Home route, guarded logo link and single route-derived active navigation (#195 item 1). Existing Find dashboard serves Home until #188; BoxTrack branding remains until #202. GitHub Actions only; no local build or tests. Final-head CI and review required before owner squash-merge; see this slice's PR for run links. Next UI slice: 0a-3, Settings and Labels extraction, after 0a-2 is merged. Functional costing checkpoint remains separate.

## Prior UI/UX checkpoint — 2026-12-12

Phase 0a-1 (#185), branch phase-0a-route-store, based on verified main 8c724b92a192b88c6970ee1a671108ec9a83d21c with no open PR at recovery. Pinia route extraction and regression tests passed on `0d04065`: [Vue frontend](https://github.com/2myca/HomeInventory/actions/runs/49066367429), [Modern Mac runtime](https://github.com/2myca/HomeInventory/actions/runs/49066367462), [Measured Mac acceptance](https://github.com/2myca/HomeInventory/actions/runs/49066367437), all successful. Claude approved the routing extraction and required moving Pinia installation to the local and measured entry points and shared Vitest setup; this review correction is included here. Final-head CI results are recorded in [PR #199](https://github.com/2myca/HomeInventory/pull/199). No local build or tests run. Owner squash-merge only after review and green CI. Next UI slice: 0a-2 shell/Home, after this PR is merged. The functional costing checkpoint below remains separate and is not advanced by UI work.

Updated 2026-12-10. **HA-local delivery first.** Start a new development session with [RESUME.md](RESUME.md).

## Current continuation checkpoint

**Verified base:** main `31cde57728a3f2170ed21fcb45a38b1dce3f77e5`.
#175 owner squash-merged; all seven workflows passed on 677cd30.
Actual MariaDB/PostgreSQL logs confirm lot/asset/warranty regression
(61 tests each). No open PR at recovery.

**Current candidate:** `cost-compatible-media-preferences`.
Unmounted shared media, legacy household-only media projections and
HA-local personal recent views/preferences. Fixed private cost
transaction boundary; reuse existing ACL/account RLS, resource
versions, private audience and enabled-owner lock. No monetary
projection, stock or cost mutation. Both-engine and real HA-local
regressions authored; CI pending, not locally executed. Existing
mounted admission unchanged. No schema/API/marker or deployment change.

**Next concrete slice:** asset-specific movement/acquisition and
packing parity or explicit reviewed deferral. Read COST-COMPATIBILITY.md,
ASSET-STOCK-METADATA.md, stock_transfers.py, cost_movement.py,
cost_packing.py, cost_asset_metadata.py and integration tests.
Then separate cost read/write authorization, versioned API/UI,
integrated recovery and writer exclusion. Unrestricted raw activity
remains blocked. No public costing before release gates.
Actual Mac/device, measured activation, full backups and HA migration
separate; waste/general reversal, sales, FX and MealPlanner separate.
No HA/GroundCore change. #131/#111/#75/#105 device acceptance deferred/open.
Local v1 draft.37/v2 candidate draft.2/shared 0036/auth 0003/hosted draft.8.

**Owner UX priorities:** shared typed/category/capability-driven
backend across RV, Inventory, Belongings and other workspaces where
semantics match. No cloned inventory or category-based authorization.
No quantity mutation via silent metadata changes. Preserve contextual
modals and exact replay/version/permission guards.

**Deferred after UX:** warranty expiry/reusable extension policy,
shared receipt/default currency questions in ASSET-STOCK-METADATA.md,
lots/expiry and reversible allocation (ten jars, nine sale + one
pantry, ten total same lot), asset unlink/archive, broader undo,
history retention, system media, private gift ACLs, UPC/EAN camera,
HEIC, capability-driven workspaces, HA-local release readiness.
No hosted activation or unapproved legacy mapping.

**Mac/HA boundaries:** after merge git pull and bash modern-dev.sh
preserve existing disposable data and CA. Legacy HA 3.6.9 and real
data unchanged. Verify backup/restore, migration and old QR/printed
numbers before approved cutover. No GroundCore changes,
deployment or production migration.

**Historical log below:** earlier sections preserve evidence and may contain
superseded next steps, package versions or proposed behavior. The current
checkpoint and live GitHub state take precedence.

## Current delivery priority and GroundCore integration

Home Assistant with its own local sign-in is the first shipping target. Cloud service integration is deferred until needed, following the tagged `packages-v0.7.3` APPS.md. Toolkit tag `spec-v0.7.0` is pinned in `spec/requirements.txt`. The current cloud/development API and handwritten draft API spec are **not yet** a production GroundCore implementation. The toolkit-generated app specification uses the agreed cloud household `groupId` and `/api/boxtrack/v1` namespace.

## Home Assistant compatibility and authentication security

HA add-on version **3.6.9** adds `groundcore_authentication_disabled` (default `true`) and `groundcore_origin` (currently inert). HA-local mode continues to use the existing single-user MariaDB and UI, without household sharing.

When the option is `false`, this version stops before database initialization, synchronization or web-server startup: **real GroundCore gateway sign-in is not integrated yet**. The unauthenticated Flask server separately requires an explicit HA-local deployment configuration and refuses to load in cloud/GroundCore mode. There is **no fallback** to HA access if GroundCore cannot be reached. GroundCore household data is never exposed by the local HA mode.

See [GROUNDCORE-INTEGRATION.md](GROUNDCORE-INTEGRATION.md) for pinned package contracts, configuration and outstanding integration requirements.

## Legacy printed-box resolution (Step 11, PR #19)

PR #18 is merged; a second PostgreSQL connection can independently audit committed staging data, including printed box-number mappings. PR #19 adds `tools/domain/legacy_box_resolver.py`, a private read-only lookup for existing numbers. It requires an explicit household/source-installation permission decision, strictly parses `?box=N`, and returns only the opaque mapped container identity. Wrong-household and unknown numbers reveal no private inventory; denied permissions fail closed. **No public Flask route or HTTP redirect has been added.**

The decision object is a future authorization adapter boundary, **not itself GroundCore authentication**. GroundCore must supply a verified server-side decision before it can be used in the cloud. See [LEGACY-BOX-RESOLUTION.md](LEGACY-BOX-RESOLUTION.md).

## Migration status

The verified offline full HA ZIP contains **2,765 preserved source records**, **26 rooms**, **17 boxes**, **2,567 catalogue items**, **47 placements**, **2 photos**, and private source structures. Only **46 unique catalogue items** have placements; the remainder must not be assumed lost. The original HA installation remains authoritative. PostgreSQL import and QR mapping remain isolated staging proofs, not active cloud data. No real ZIP was uploaded or production cutover approved.

## Earlier hosted next steps and release gates (deferred)

For future hosted service deployment, follow APPS.md order: generate the new BoxTrack API spec, then register the app and token-audience gateway route, provision isolated services, implement events and contract tests. Protect household and media reads; verify compatibility for old QR hostnames and independently restore backups; test rollback before any explicitly approved hosted cutover. **Do not promise a working GroundCore login until the authenticated gateway and protected domain API are available and independently verified.**

## 2026-12-04 — GroundCore Step 2 (cloud API specification)

PRs #19, #20 and #22 were squash-merged. BoxTrack and GroundCore are
now both in the `2myca` organization. The confirmed cloud contract uses
GroundCore's `groupId` (UUIDv7) and `/api/boxtrack/v1`.

The Step 2 generator and contract tests are being developed on branch
`step-2-groundcore-070-cloud-spec`, against tagged
`spec-v0.7.0`'s shared API components. The existing local/HA API specs
and data are unchanged. The `GROUNDCORE_READ_TOKEN` Actions secret is configured. The generator
checked out the private `2myca/GroundCore` `spec-v0.7.0` tag, generated
`spec/boxtrack-cloud-openapi.yaml`, and passed the generator and contract
tests. The committed output is now checked through the pull-request gate.

Cloud gateway registration, real authorization and HA GroundCore trial login
remain unimplemented. HA-local mode must remain enabled in the existing
installation; no hosted cutover is authorized.

## 2026-12-04 — GroundCore package release and app registration

GroundCore packages **0.7.2** supersede 0.7.0 (new npm scope
`@2myca`). GroundCore shared spec toolkit is **still 0.7.0**,
so the Step 2 generated cloud OpenAPI contract remains pinned to
`spec-v0.7.0`. No new user API operations were assumed.

The Step 3 app registration, approved in HomeInventory issue #24,
is in [2myca/GroundCore PR #141](https://github.com/2myca/GroundCore/pull/141).
It has ordinary household inventory permissions only. The registration
does not enable a secure cloud API, an authenticated HA trial login,
or migration cutover. The original HA installation remains authoritative.

## Step 4 — Gateway route definition (not deployed)

The app-owned `deploy/gateway/routes/boxtrack.json` proposes six explicit
cloud API paths, audience `homeInventory`, and a separate future internal
`boxtrack-cloud-api:8080` upstream. Cloud spec tests check route alignment
and the absence of anonymous or wildcard routes. The GroundCore registration
PR #141 is still draft; no origin or sign-in redirect has been guessed.
No Compose mount, live gateway route, real service, household authorization,
or HA authentication change is introduced. Step 5 provisioning and cloud
service authorization remain outstanding. The original HA data stays
authoritative, and production migration remains unapproved.

## Step 5a — Isolated cloud service foundation

PR #26 merged with both cloud specification and migration rehearsal CI
passing. GroundCore PR #141's original web-only registration failed
Identity startup because a redirect URI is required. The correction
stages the registration outside the auto-loaded app folder pending a
real origin and activation review; rerun results are not yet verified.

The new cloud-only image and disposable internal Compose project expose
only process liveness. No inventory data, secrets, published ports,
GroundCore networks or legacy code are present. See
[CLOUD-SERVICE.md](CLOUD-SERVICE.md). Production datastore, platform
overlay, authorization and event handling are still pending. No hosted
migration or HA auth change is authorized.

## Step 5b — Shared persistence checkpoint

#27 is merged to main. #29 was squash-merged to #27's development branch,
not main; its PostgreSQL design is incorporated into the new portable
SQLAlchemy/Alembic migration and real-engine CI in this slice (#30).
Owner approved PostgreSQL cloud, MariaDB on-prem, and shared code with
established libraries. See [SHARED-PERSISTENCE.md](SHARED-PERSISTENCE.md).
No API data routes, live schema application, HA changes or GroundCore code
changes. GroundCore #142 is the provisioning and auth-contract handoff.
Actual HTTPS origin still pending.

## Shared inventory read queries

PR #31 merged at 0a89fef with green dual-engine and regression CI.
The next slice adds bounded pagination and literal placement search on
the shared ORM for both deployment types, with compound tenant joins,
not-found/empty-container distinction and isolation regressions. No HTTP
routes or GroundCore authorization bypass introduced. GroundCore issue
#142 awaits Claude Code's contract handoff. HA remains authoritative.

## Cloud contract draft.2 — explicit group selection

PR #32 merged. Claude Code answered GroundCore #142: groupId is a required
path selector, not authorization; Python authentication and permissions are
blocked on GroundCore #144. The new spec and gateway route use explicit
household paths; no data endpoint is activated. See GROUNDCORE-INTEGRATION.md.
Continue shared application and HA-local work without waiting for hosted-only prerequisites.

## Shared HTTP contract adapter

PRs #33 and #34 merged with passing CI. The next slice composes an
unmounted Flask blueprint for all six draft.2 reads, using the official
GroundCore envelope/error utilities (0.7.2 test-only). Synthetic auth
and contract tests do not claim real platform access. #144 remains open
at that historical checkpoint. The 0.7.3 update below supersedes the old test pin. The deployed HA
and cloud factories remain unchanged. See [INVENTORY-HTTP.md](INVENTORY-HTTP.md).

## First inventory write contract — draft.3

PR #35 merged; the shared read HTTP adapter remains unmounted. Draft.3 adds
proposed POST contracts for physical locations and catalogue definitions,
using the toolkit Idempotency-Key and the approved add permission. Write
implementation, versioned updates, replay storage and live authorization
are outstanding. See [INVENTORY-WRITES.md](INVENTORY-WRITES.md). No routes
activated and no HA/database changes. GroundCore #144 remains the platform gate.

## Transactional creation use cases

#36 merged; draft.3 is the approved create contract. Shared creation
service, UUIDv7 generation, Alembic receipt revision and concurrent
replay/rollback tests are implemented on the next branch. No HTTP
write mounting, production migrations, local policy or platform client.
Receipt retention, lifecycle/outbox and supported GroundCore #144
packages remain activation gates. See [INVENTORY-WRITES.md](INVENTORY-WRITES.md).

## Versioned inventory updates

PR #37 merged with green dual-engine CI. Draft.4 and the next shared
service add metadata-only location/catalogue updates, revision 0003,
optimistic version counters and competing-edit tests. The shared HTTP
read adapter stays read-only; write routes are not mounted. GroundCore
#144 remains outstanding. See INVENTORY-WRITES.md.

## Container creation and printed number allocation

#38 merged with all CI passing. Draft.5 adds empty container creation and
Alembic 0004 adds explicit household sequence state. Allocation uses
transactional row locking and existing replay receipts; preserve legacy
AUTO_INCREMENT and never lower the initialized floor. No default on missing
sequence. See CONTAINER-NUMBERS.md for import/provisioning gates. HTTP
writes remain disabled; GroundCore #144 outstanding.

## Counted-stock packing and unpacking

#39 merged with passing CI. Draft.6 adds new packed stock and atomic
versioned transfers (including partial unpacking and repacking). Alembic
0005 adds placement versions. See [PACKING.md](PACKING.md). No HTTP writes
mounted; GroundCore #144 remains open.

## Whole-container relocation

#40 merged with all six checks passing. Draft.7 and Alembic 0006 add
versioned container relocation with shared replay and effective search
location. No placement rows rewritten, no HTTP writes enabled. See
[CONTAINER-RELOCATION.md](CONTAINER-RELOCATION.md). GroundCore #144 open.

## Descriptive containers

Draft.8 supports unlabelled, summary-only and unknown-content boxes with
optional physical description, relative size, body/lid colours and custody
note. Versioned metadata edits and container-level search do not require
placements. Alembic 0007 nullable fields; no legacy facts inferred. See
[DESCRIPTIVE-CONTAINERS.md](DESCRIPTIVE-CONTAINERS.md). PR #42 is squash-merged, following merged PR #41. HTTP writes remain unmounted; GroundCore gate unchanged.

## 2026-12-06 — GroundCore 0.7.3 and HA-first delivery schedule

The owner confirmed the #142/#143/#144/#145/#146 handoff. The tagged
Python 0.7.3 package fixes person tokens, ES256 and MFA enrolment; the
platform area check denies an app that is off in the group. Isolated HTTP
CI now pins packages-v0.7.3 / groundcore==0.7.3, with real ES256 test
keys and official verification/enrolment helpers. The generated API stays
draft.8, using unchanged spec-v0.7.0. No live Groups authorization is
claimed; the deployed cloud factory remains health-only and unattached.

**Next shipping path:** modern HA add-on with local sign-in, explicitly
HA-only authentication/authorization adapters, shared MariaDB inventory
services, responsive UI, migration rehearsal and verified rollback.
Existing HA data remains authoritative. Local sign-in is not yet
implemented by the new shared stack. Preserve the current legacy guard;
no cloud/local fallback or GroundCore runtime dependency in HA-local
composition.

**Hosted integration later:** no monolithic 0.8.0. #144 parts 2, 3(b),
3(c), 4, 5 and #146 are labelled boxtrack-service; request them on #142
when close to deploying as a GroundCore service. #145 approved the
existing group path convention; selector only, live checks, 404 denied,
503 Groups unavailable, 403 denied write permission. Brian approves
activation via future platform admin Apps screen (#146, separate repo)
using the #141 staged form, actual HTTPS origin and back-end key pair,
not a shared secret or manual createApp. Reviewed plumbing remains
separate. New questions consolidated in one GroundCore issue; no
GroundCore code changes by BoxTrack.

See [GROUNDCORE-INTEGRATION.md](GROUNDCORE-INTEGRATION.md) dated
2026-12-06 for the authoritative scheduling decision. Activity history
and remaining domain work can proceed in support of HA delivery; hosted
platform work is not on the local release critical path.

## Transactional activity and physical confirmation

#43 merged with both CI workflows passing; HA-local shipping remains the
priority. Alembic 0008 adds internal ordinary activity history and explicit
version-checked container location confirmation. Mutation/receipt/activity
are atomic. No invented history on import or replay; reads are not physical
sightings. Internal history only pending visibility/retention and HTTP
contract review. See [INVENTORY-ACTIVITY.md](INVENTORY-ACTIVITY.md).
Next: local sign-in and trusted HA-only composition, then API/UI slices.

## HA-local identity foundation

#44 merged with green CI. Separate HA-only MariaDB credential store,
operator-provisioned single owner, Werkzeug password verification and
live access/permission adapters are the first local sign-in checkpoint.
See [HA-LOCAL-AUTH.md](HA-LOCAL-AUTH.md). No enabled login, sessions or
legacy runtime changes. Next: session/CSRF/throttling and local API composition.

## HA-local persistent sessions

#45 merged with both CI workflows passing. Local auth Alembic 0002 adds
opaque revocable sessions and owner credential epoch, with proposed 24h
idle/7d absolute expiry, bounded active sessions and explicit operator
revocation/disable/enable commands. Real MariaDB tests cover persistence,
expiry, race and revocation. No public login or deployment wiring.
Next: secure HTTP session cookie/CSRF, throttling and recovery before
local API composition. See [HA-LOCAL-AUTH.md](HA-LOCAL-AUTH.md).

## Isolated HA-local HTTP auth

#47 merged, documentation-only. Local auth 0003 durable pre-KDF budget,
HTTPS-only test app with same-origin/CSRF, secure cookies, session and
logout endpoints. No runtime wiring. See HA-LOCAL-AUTH.md. Next recovery
and authenticated local API; ingress and release gates remain.

## Operator-controlled local recovery

#48 merged, both workflows green. Explicit owner-status and reset-password
commands use the existing local credential database and authentication
epoch; preserve owner/household IDs and enabled state. No schema/API
change; real MariaDB and boundary tests added. See HA-LOCAL-AUTH.md.
Next: authenticated local inventory read transport.

## Authenticated HA-local inventory reads

#49 merged with both workflows green. Neutral read route factory and local
protocol compose the existing login with the six real inventory reads.
Separate local read OpenAPI, two-database CI without GroundCore runtime.
No write routes or deployed runtime changes. See INVENTORY-HTTP.md.

## Parallel UI/UX checkpoint — 2026-12-13: Comb brand foundation

PR 1a-1 of #202, branch `phase-1a-brand-foundation`, based on verified main `78e76c6c8c2db6f0bc6c6bd5c75df970a0df2228` (squash-merged #203). Semantic palette/legacy aliases, contrast regression, pinned local Fredoka (wordmark only), SVG mark/mono/favicon and HTML brand metadata. The four logo selectors alone change in LocalApp.test.ts, including the two added by merged #204. Claude review approves the entry-point font imports, exact nested pointy-top SVGs and modern smoke title assertion. Both existing runtime smoke tests verify emitted brand assets over HTTPS. Prior run confirmed all 22 token tests pass; final-head CI pending. GitHub Actions only, no local build/tests; final-head run links and actual results in the PR. Header synthetic screenshot review remains distinct from tests. No views or LocalInventoryView.vue touched; #185 extraction continues independently. Next brand slice: 1a-2 visible copy rename only after #185 view extraction merges; subsequent Home/navigation in #188. Functional checkpoint above is unchanged. Owner reviews and squash-merges; no deployment or migration.

## Parallel UI/UX checkpoint — 2026-12-13 (#186, 0b-1)

Branch `phase-0b-ui-primitives`, based on main `7db8d16ca261057f6c9db6501811723a07354f06` with #205 and #207 merged. Added BottomSheet, queued Toast with Undo, and responsive ActionMenu, with component tests and existing route-lock integration coverage. AppShell mounts one ToastHost; no existing screen/picker, route, API, dependency or workflow changes. Usage rules in UI-CONTROL-STANDARDS.md. GitHub Actions only, no local build or tests; final run results in PR. Subsequent #186 picker migration waits for #185. This is a separate checkpoint from the parallel #185 and functional workstreams.


### Phase 1 polish (#213), based on #212 squash merge `8cc97af`

Search focus ring, compact mixed Home recents, explicit phone viewport and bottom screenshot evidence; no navigation, Find result, API or workflow changes. Cross-kind history limitation recorded in UI-DESIGN and DECISIONS; final CI validation in PR. Functional roadmap remains paused at individual asset acquisition, movement and packing compatibility.

### UI/UX Phase 3a-2 (#190)
Client-only row actions, completion sheet, persisted pending request recovery,
and Now packing bar. Outbound transfers use the existing ordinary transfer
contract because packingSessionId only permits transfers into the active box.
No server, schema, or workflow changes. CI validation is recorded in the PR.


### UI/UX Phase 4d (#227)
Home visual uplift on main `59d166f` (bee art #232, Done sheets #231 and box tabs #230 merged; no open PR at start). Forest greeting, conditional packing/place chips, first five root place cards with descendant counts, compact recent tiles, tinted workspace shortcuts and empty welcome. WebP characters replace placeholder Done sheet art. No server/API, data, packing safety, workflow or production changes. GitHub Actions only; final-head validation and synthetic screenshot artifact are recorded in the PR.


### UI/UX Phase 5 Find empty state (part of #192)
Small front-end slice on main `7c89946` (#233 merged; no open PRs at start). Shared RecentRecords, Find intro/scan and recent/place cards, and Home welcome lookup-state guard. LocalInventoryView remains 1,218 lines. Existing functional and wider Phase 5 roadmap is unchanged. GitHub Actions only for acceptance, with final results and links to both synthetic Find landing screenshots recorded in PR #235. No production, server, API, persistence, data, packing safety or workflow changes.
