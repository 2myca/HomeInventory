# BoxTrack — Legacy printed box-number resolution boundary (Step 11)

The existing HA QR labels include addresses such as `?box=42`. The full
migration ZIP already preserves printed numbers; Step 10 independently
verified a private PostgreSQL number-to-container map after commit.

**Step 11 adds only a private, read-only domain function** that can resolve
such a number if an explicitly trusted, already-authorized household identity
is provided. It does not create a route, redirect, login system, user
permission grant, or production database.

## Security contract

- QR labels are pointers, **never authentication tokens**. Knowing a number
  does not establish access to household inventory.
- The strict legacy query parser accepts exactly `?box=<positive-number>`
  (with no leading zeros), and rejects duplicate keys, additional parameters,
  fragments, encoded/nonnumeric values, zero, negative and out-of-range IDs.
- A caller must pass a `VerifiedInventoryReader` decision with an explicit
  permitted household, source installations and `can_view_inventory=True`.
  This dataclass is an internal **dependency boundary**, *not* an actual
  credential or a proof of GroundCore authorization; it must never be built
  from client-supplied headers, request bodies or query parameters.
- The PostgreSQL resolver scopes the lookup to the approved household **and**
  allowed source installation, requires a verified staging batch, and checks
  that the mapped container ID belongs to a corresponding source box row.
- It returns **only an opaque container UUID** for an allowed existing
  number; it never returns item names, photos, metadata or access codes.
  Unauthorized lookups raise `LegacyBoxDenied`. Nonexistent and malformed
  values do not reveal whether another household possesses the number.
- The existing development Flask API and GroundCore login stub are **not**
  used by this resolver and no new public HTTP endpoint is mounted.

### Future production integration

GroundCore must provide a **trusted server-side context** with verified
session/user, household membership, current permissions and installation
binding. Only after that integration can the application safely pass an
authorization decision to this resolver. It should return the same not-found
response for unauthorized and missing IDs, log only non-sensitive audit
metadata, and rate-limit abuse.

Printed labels with old absolute HA hostnames require a separately planned
redirect or proxy/alias at the *original hostname*; a new BoxTrack
`?box=42` parser cannot make old URLs work by itself. Never embed a
cross-household locator token into a public redirect that reveals inventory.

The current `boxtrack_migration` PostgreSQL tables remain *private
staging*, not active BoxTrack domain records. Do not point the new resolver at
the real HA database or enable user traffic. The user should **not** upload
their complete migration ZIP to GitHub or rerun a hosted import for this PR.

## Tests

Synthetic PostgreSQL integration tests exercise an authorized lookup,
nonexistent number, forged decision rejection, missing inventory permission,
wrong household/source installation, malicious query strings, and corrupt
map-to-source relationships. No production data or external identity provider
is used.

## Still required

GroundCore-backed authorization, production database decision, protected
domain reads, legacy hostname/QR route migration, backup restore and
end-to-end cutover rehearsal remain release gates. **HA stays authoritative.**

## Modern typed QR labels

Local draft.6 adds a separate versioned scoped UUID pointer format. It
does not parse or redirect old absolute URLs or ?box=N. Existing source
number mapping and printed numbers are untouched; explicit legacy host
routing and authorized migration mapping remain release requirements.
See SCANNING-LABELS.md for the new code format and compatibility limits.
