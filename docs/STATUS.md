# BoxTrack — Status

Updated 2026-12-03. **Step 11 — household-scoped legacy box-number resolution boundary.**

PR #18 is merged. A second PostgreSQL connection can now independently audit committed staging data, including old printed box-number mappings.

Step 11 adds `tools/domain/legacy_box_resolver.py`, a read-only, internal resolver for existing printed numbers. It demands an explicitly verified household/source installation permission decision, strictly parses the legacy `?box=N` query form, and returns only the opaque mapped container identity. Cross-household and unauthorized lookups fail closed; malformed/unknown numbers do not reveal private data. No Flask route is added. The decision object is NOT itself an authentication implementation—GroundCore must provide trusted decisions before use.

The real HA archive previously reconciled **2,765/2,765 source records**, 26 rooms, 17 boxes, 2,567 catalogue items, 47 placements and 2 photos, with 46 distinct placed catalogue items. Source HA remains authoritative. Staging is not active production domain storage.

Remaining release gates: trusted GroundCore household permission enforcement, protected domain storage and media reads, old-hostname QR routing, independent backup restore, tested rollback, and explicit hosted cutover approval. See [LEGACY-BOX-RESOLUTION.md](LEGACY-BOX-RESOLUTION.md).
