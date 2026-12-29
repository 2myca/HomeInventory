# HA-local identity foundation — 2026-12-06

Home Assistant local sign-in ships first. The legacy 3.6.9 add-on relies
on its existing single-user guard; direct port access is not an independent
login. Keep the old application/data authoritative and unchanged until a
reviewed migration/cutover. This is an isolated backend checkpoint, not
an enabled sign-in page or a security retrofit of the old server.

## Proposed first release identity model

Explicitly provision one local owner with an immutable UUIDv7 account ID
and a verified UUIDv7 local household ID. That household ID must be the
same authorized target used by the migration and number-sequence
initializer, not inferred from source data, a header, a GroundCore
membership or a default. Owner can read ordinary inventory and use the
two approved add/update capabilities. Unknown capabilities are denied.
No self-registration, default credentials, automatic login, role
translation or private Presents access. Additional accounts, role
administration and recovery are separate reviewed steps.

Use SQLAlchemy/PyMySQL and Alembic already in the repository; reuse
Werkzeug's documented generate_password_hash/check_password_hash with
scrypt:32768:8:3, salted hashes and a 15–128-character password policy.
No custom cryptographic implementation. Test actual memory/time cost
on supported HA hardware before enabling network sign-in. Usernames
are ASCII case-insensitive. Unknown account, disabled owner and wrong
password use the same error; a dummy hash prevents an immediate
unknown-account KDF bypass. This is not a timing side-channel proof.
No password text, hash or credential URL in logs or inventory records.

Local credential schema boxtrack_local_auth is a separate MariaDB
database, independent of legacy box_inventory and shared
boxtrack_inventory. It uses its own Alembic lineage. Do not include
these credential tables in hosted migrations or migrate local password
hashes to GroundCore. Provision a narrowly scoped DB user; runtime
versus operator migration credentials and actual HA Supervisor
provisioning need review. Backup and restore both local identity and
inventory consistently; never recreate the owner/household as an
implicit recovery mechanism.

## Explicit operator-only test/provisioning boundary

All three flags must be exact:
BOXTRACK_DEPLOYMENT=home-assistant,
BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED=true,
BOXTRACK_LOCAL_AUTH_ENABLED=true (new modern-only opt-in; not set by
legacy startup). An explicitly supplied MariaDB URL must select
boxtrack_local_auth using mariadb+pymysql. No fallback to another
database/provider. No GroundCore package or service needed.

In an explicitly provisioned disposable environment, with the URL
securely injected into BOXTRACK_LOCAL_AUTH_DATABASE_URL:
`python -m services.boxtrack_local_auth.provision migrate`
then `python -m services.boxtrack_local_auth.provision bootstrap-owner --group-id <verified-local-uuidv7> --username <owner>`
from an interactive terminal. Password is prompted twice, never an
argument or default. Bootstrap is one-time (singleton primary key);
re-running cannot replace identity or passwords. No automatic migrations
at startup. Do not run against the current HA installation yet.

`bootstrap-owner` also takes an optional default currency for the household (#251):

| Option | Result |
| --- | --- |
| None | Nothing is stored: the household has CAD, or what a restored export says. The inventory database is not needed |
| `--currency USD` | Stored in the inventory database. Needs `BOXTRACK_INVENTORY_DATABASE_URL` and a migrated `boxtrack_inventory` (0040) |
| An unknown or lowercase code | Refused before the password prompt |
| Another code than the household already has | Refused, and no owner is created. Run it again without `--currency` |

The owner also has `boxtrack.household.manage`, for every action that only the
household owner may do. Today that is the default currency (#251). Household
settings (#240), turning workspaces on and off (#255), and later members and
billing use the same permission.

The local adapter implements check_access(account_id, group_id) and
check_permission(account_id, group_id, permission) already consumed by
inventory. Both read current enabled owner state; wrong household or
account fails closed, outage is InventoryAccessUnavailable. The account
ID returned by password verification is trusted only after authentication;
future HTTP composition must supply an authenticated session principal.
The cloud factory has no imports/routes for local auth and stays health-only.

## Before activation

Implement reviewed browser session issuance, expiration and revocation
using established libraries, CSRF, login throttling, secure ingress/
direct access and operator recovery. Do not expose verify_credentials
to an unthrottled HTTP endpoint. Test cookie path/HA ingress and TLS
behavior, session revocation and concurrent attempts. Do not infer that
a forwarded header, client account ID or a QR is proof of identity.
Add local API transport without a GroundCore runtime dependency. Review
multiple household users, actor visibility and retention before broader
access. No public endpoints, actual HA provisioning, deployment switch,
migration or UI in this slice.

Real MariaDB CI validates explicit migration, no default owner,
one-time bootstrap, hash storage, persistent identity, invalid/disabled
credentials, wrong household/account, limited permissions and outage.
Shared domain CI remains separate; no cloud or GroundCore changes.

## Persistent sessions — 2026-12-06

Local Alembic 0002 adds an owner authentication epoch and server-side
session table. Existing owners retain their IDs and password hashes.
Use Python's standard secrets.token_urlsafe(32) (256 random bits) and
SHA-256 for opaque bearer-token digests, SQLAlchemy transactions and
the existing identity verifier. No new dependency, JWT or home-grown
cryptographic primitive. A generic cookie/session extension alone
would not provide the owner-epoch/revocation and bounded idle/absolute
semantics required here; browser integration remains a separate slice.

Proposed initial policy: 24-hour idle timeout (slide on successful
authentication), seven-day absolute maximum, at most 20 live sessions
per owner. No automatic eviction of a valid session. New sign-in creates
a fresh token; store only its digest, stable session UUID, owner ID,
epoch and UTC epoch-second timestamps. Never log a token or put it in a
URL. Token is excluded from IssuedSession repr, but the transport must
still keep it secret and never serialize the object indiscriminately.
Every authentication checks current owner enablement, epoch, expiry
and the opaque token. A backwards clock fails closed for a session
whose last use is in the future. NTP/clock stability is a deployment
requirement. Idle expiry cannot exceed absolute expiry.

Sign-out deletes the current session (idempotent). Sign-out-all
requires a live session and invalidates the owner epoch plus all
sessions. Operator commands revoke-sessions, disable-owner and
enable-owner also invalidate all sessions, so re-enabling never
resurrects a previous token. They require the existing explicit HA
mode and local credential database, and are never HTTP endpoints.
Always acquire the owner lock before session writes. Verify password
outside the lock and recheck verified epoch under lock before issuance,
so a racing disable/revoke cannot issue a stale session. Future
password reset/change must use that same lock and invalidate the epoch
atomically; direct SQL credential/enablement edits are unsupported.
Expired/invalid rows are purged on successful new sign-in, while
revoked rows are deleted immediately. Operator revoke-sessions clears
them all; a future retention job can handle expired rows when no one
signs in. Backup restoration must revoke all sessions before serving
requests, as a stale backup may resurrect revoked credentials.

No HTTP routes, cookie handling, browser storage or login throttling
are enabled in this increment. Cookie flags, same-origin/CSRF policy,
HA ingress/TLS, logout failure handling, login throttling before KDF
and account recovery are required before exposing network login.
Existing live inventory checks still apply after session authentication.
Revocation stops subsequent requests, not inventory operations already
authorized and in flight. No cloud/session trust or GroundCore code
changes.

## Isolated HTTP authentication — 2026-12-06

The local-only test factory in services/boxtrack_local_auth/http.py uses
Flask/Werkzeug's existing request, JSON and cookie helpers. It is not
mounted in either deployed application. The current hosted OpenAPI
and generator pins are unchanged. The provisional separate local
contract is:

| Method | Path (under /api/local-auth/v1) | Result |
| --- | --- | --- |
| POST | /login | JSON username/password; 200 public session fields plus secure cookie |
| GET | /session | 200 current session principal and expiry, or 401 |
| POST | /logout | Empty JSON object; 204, revoke current cookie |
| POST | /logout-all | Empty JSON object; 204, revoke all; requires live session |

Response session fields are accountId, groupId, username, idleExpiresAt
and absoluteExpiresAt (UTC epoch seconds). Errors use code/message,
400 malformed, 401 invalid credentials/session, 403 origin/CSRF,
409 active cookie or session capacity, 429 with Retry-After, 503
local store failure. No token or credential in JSON, URL or errors.
All responses no-store; no CORS grant; automatic OPTIONS and HEAD
access are denied. Request size capped at 4096 bytes. Only the exact
configured HTTPS scheme/host/port is accepted from the trusted WSGI
environment; no forwarded-header trust. Every POST requires exact
Origin and X-CSRF: 1 (custom header + same-origin, including login).
Strict SameSite, HttpOnly, Secure, host-only __Host-boxtrack-local
cookie at /, with absolute max-age; server expiry remains authoritative.
Reject multiple same-name cookies as authentication credentials.
A live existing cookie must sign out before a new sign-in; fresh
tokens prevent session fixation. Current logout is idempotent, all
logout requires a live token. Failed logout on store outage returns
503 without clearing a credential that may remain valid.

Local Alembic 0003 seeds one durable installation-wide login budget.
Reserve under SELECT FOR UPDATE and commit before invoking the KDF.
Initial proposed limit five syntactically valid attempts per 60-second
fixed window, regardless of username or outcome. No reset on success,
no IP/forwarded-header trust or unbounded attacker-selected keys.
Missing row, database outage or backwards clock fails closed. This
bounds attempts across workers and restarts, not a perfect sliding
window or a memory/concurrency semaphore. An attacker with network
access can exhaust the shared budget; protect the eventual ingress
and benchmark scrypt on HA hardware (including burst load). Consider
a reviewed edge limiter and concurrent-KDF cap before deployment.
No custom crypto or new dependencies.

Real MariaDB tests exercise concurrent budget reservations, restart
persistence, deadline, rejection before KDF, cookie issuance and
revocation, Origin/CSRF, outage and no token disclosure. This is
dedicated HTTPS-origin test composition only: HA ingress shares an
origin and uses a path prefix; root __Host cookies and ingress routing
require explicit security review, not automatic trust of proxy headers
or an insecure-cookie fallback. Do not expose port 5000 or change the
legacy app. Password recovery, local authenticated inventory transport,
formal local API spec/client generation, actual ingress/TLS and
hardware testing remain prerequisites. No deployment activation.

## Operator-controlled account recovery — 2026-12-06

No network password reset, email recovery, default credential or
self-registration. The trusted local operator uses the already provisioned
local credential database and explicit HA-only configuration. In the
isolated modern runtime's operator terminal (not the legacy HA app):

    python -m services.boxtrack_local_auth.provision owner-status
    python -m services.boxtrack_local_auth.provision reset-password --account-id <verified-account-uuidv7>

The status command prints only account ID, household ID, username and
enabled state; no hashes, tokens or credential URL. Verify the expected
account and database before reset. Password is prompted twice, never
a command argument/environment value. Refuse noninteractive input and
getpass echo fallback, including during bootstrap. On failure report a
generic message without secrets. Keep DB credentials injected securely.

The reset replaces the existing salted Werkzeug scrypt hash, increments
the existing authentication epoch and deletes all local sessions in one
transaction under the same owner lock as sign-in issuance. Account and
household IDs, username, enablement and inventory records stay unchanged.
Wrong account or missing owner fails; recovery never provisions a new
owner. A disabled owner remains disabled; explicitly enable only if
intended, using the existing enable-owner command. Existing revoke-sessions,
disable-owner and enable-owner commands still work. Do not clear the
persistent login budget as part of reset. A new browser login follows
the normal throttle and password verification. Do not treat password
recovery as a bypass for an unavailable or corrupt database; use the
reviewed backup/restore path, and revoke restored sessions before serving.

Real MariaDB tests cover stable identity, changed hash, old password
rejection, new password sign-in, rollback after deletion/flush, stale
verified-password issuance, prior token invalidation, disabled-owner
preservation, no reset HTTP route and store outages. Unit tests cover
explicit mode/UUID checks, interactive prompts and sanitized CLI output.
No schema change; local revision remains 0003. No local operator command
has been run against the real installation. Self-service change-password
UI, additional users, delegated administration, actual HA ingress/TLS
and hardware resource limits remain separately reviewed work.


## Authenticated local inventory reads

The isolated modern local composition now mounts the six shared read
routes behind the existing local session cookie and live owner/group
policy; see [INVENTORY-HTTP.md](INVENTORY-HTTP.md). The legacy runtime
and hosted factory remain unchanged. No new schema or package pin.
The dedicated-origin HTTPS test boundary is not yet an HA ingress
configuration; no network exposure or production cutover is approved.

## Proposed HA Ingress identity option — 2026-12-06

Owner suggested using existing HA sign-in and optionally requiring more
BoxTrack authentication. HA officially authenticates Ingress sessions and
Supervisor can supply X-Remote-User-Id, Name and Display-Name. See
https://developers.home-assistant.io/docs/apps/presentation/#ingress and
https://contributors.home-assistant.io/apps/guides/ingress/. Treat identity
headers as trusted only on a dedicated ingress listener restricted to the
actual Supervisor peer (documented 172.30.32.2), never a published direct
port, arbitrary forwarded IP or mere LAN access. Missing user identity
fails closed. Verify installed Supervisor behavior, proxy stripping and
peer isolation with real HA before use. Map stable HA user IDs to explicit
local account UUIDv7 and permissions; never infer membership/owner from
names or HA authentication alone. Proposed modes: HA Ingress identity,
independent local BoxTrack sign-in, future GroundCore; optional additional
BoxTrack authentication in Ingress requires reviewed identity binding and
shared-origin/path CSRF/cookie design. No implicit provider fallback or
anonymous mode. Keep existing dedicated HTTPS cookie flow and shared domain
services; no Ingress implementation or config change in this slice.

## Browser policy for the modern app — 2026-12-27 (#234)

`MODERN_APP_CSP` in `services/boxtrack_local_api/web_policy.py` is the only
definition of the modern app's Content-Security-Policy:

    default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self';
    img-src 'self' data:; connect-src 'self'; frame-ancestors 'none';
    object-src 'none'; base-uri 'none'; form-action 'self'

- **Every server of the modern HTML must send this constant.** Today that is
  only `tools/modern_mac/runtime.py`. A future HA-local listener must import it,
  not copy it. The legacy add-on page is separate and unchanged.
- `'wasm-unsafe-eval'` allows WebAssembly compilation for the product barcode
  decoder. It does not allow JavaScript `eval`. Do not add `'unsafe-eval'` or
  `'unsafe-inline'`.
- **Open question for HA Ingress:** Home Assistant shows Ingress apps in a
  frame, which `frame-ancestors 'none'` blocks. Changing that belongs to the
  Ingress security review above, not to a barcode or UI change.
- Tests: `tests/test_modern_web_policy.py` (exact string and both pages), both
  Mac smokes (exact header over real TLS) and
  `tools/visual/product-barcode.mjs` (Chromium enforcing it).
- The decoder file must be served from the same origin as `application/wasm`.
  A wrong type still loads by a slower path, so the ordinary Mac smoke and the
  browser check both assert the type of the emitted file.

See the 2026-12-27 entry in [DECISIONS.md](DECISIONS.md) for the reasons.

### Cache headers — 2026-12-28 (#248)

The same module sets the cache headers, so a future HA-local listener reuses
them too:

| Helper | Use it for | `Cache-Control` |
| --- | --- | --- |
| `apply_page_policy(response)` | Every route that serves the modern HTML. Also sets the policy above. | `no-store` |
| `apply_asset_policy(response, name, hashed_files)` | Vite build files under `/assets` only. `hashed_files` comes from `hashed_build_files(web_root)`. | `public, max-age=31536000, immutable` for a content-hashed file, otherwise `no-cache` |

- **Never use `apply_asset_policy` for household data.** It marks the response
  as public. Every response without that mark is `no-store`, set by the hook in
  `services/boxtrack_local_auth/http.py`.
- `tests/test_modern_web_policy.py` fails when a new route outside `/api/` is
  added to the preview, so that it gets a policy on purpose.
