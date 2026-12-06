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
