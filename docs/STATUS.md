# BoxTrack — Status

Updated 2026-12-02. **Step 7 — Private migration acceptance reporting**, on `step-7-private-migration-acceptance-report`.

## Real-data checkpoint

A local, offline import of a full Home Assistant export has been verified with **2,765 source records**, 26 locations, 17 containers, 2,567 catalogue entries, 47 placements and 2 photos. The source ZIP and imported private acceptance database remain on the user's Mac and have **not** been uploaded to GitHub, this chat or CI.

These observations are from a prior successful offline import; this branch's new acceptance report has **not yet been executed against the private real archive**. The tool cannot report the exact number of unplaced catalogue entries until it is run locally.

## Implemented in this PR

- `tools/domain/acceptance_report.py`: independently verifies the exact source archive and target SQLite datastore, checking manifest hash, every source row, typed projections, placement links/quantities, photos, and legacy allocation. Creates **aggregate-only** Markdown and JSON reports using private 0600 permissions. No inventory names, original IDs, photo filenames or private field values included.
- Coverage explicitly separates six tables materialized into dedicated domain entities from six tables whose original records are preserved but still need full typed models (categories, item metadata, credit cards, lockers, wizard sessions and box-number-sequence source rows).
- Counts distinct placed catalogue items, catalogue entries without placements, box/room quantity totals, and next printed box number.
- `bash verify-import.sh /private/path/full-export.zip` now automatically outputs both reports beside the isolated acceptance database. Existing files are never overwritten.
- Unit tests use only synthetic data and test integrity failures, wrong-archive rejection and confidentiality of report output.

## Important limitations

Passing offline import means **no lost source rows in the preserved audit layer**, not that all old features work in the new app. The report does **not** authorize production/hosted cutover. The current HA instance remains authoritative. A real, separately restored SQL/media backup, secure hosted service importer, private typed models, old QR redirects and target functional checks remain gates.

## Next steps

1. Run CI and review PR #14 without merging it automatically.
2. Squash-merge, then re-run the **same** `bash verify-import.sh /private/path/to/full-export.zip` command already used successfully. It will create a fresh target with a private .report.md and .report.json alongside it.
3. Review the locally generated *aggregate* coverage; check whether the high catalogue/unplaced ratio is expected. Keep the ZIP private.
4. After acceptance, implement the secure and idempotent hosted importer, production datastore read-back, real authentication and QR-preserving cutover/rollback plan.
