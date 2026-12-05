# Step 5b — Ordinary inventory PostgreSQL foundation

Owner approved Q1–Q3 of [issue #28](https://github.com/2myca/HomeInventory/issues/28).
The actual HTTPS origin value was not supplied; no callback or activation is
assumed. PostgreSQL is the chosen cloud datastore, not the existing HA MariaDB
or the private migration staging schema.

## Scope and security

The initial migration maps the four ordinary inventory entities in the
generated cloud API contract to the `boxtrack_inventory` schema. Each record
has a platform UUIDv7 group ID; composite keys and references ensure a box,
location, catalogue item or placement cannot link to another household.
Printed box numbers are unique within a household, not globally. Quantity
and number constraints match the current contract.

PostgreSQL row-level security is enabled and forced even for the table owner.
With no transaction-local `boxtrack.group_id`, reads reveal no rows and writes
are denied. The future application must set the value **only after** a verified
GroundCore household authorization decision, use a fresh explicit transaction,
and reset/close it at request completion. The setting itself is not
authentication, and a SQL-capable role can set it to any group. The table owner
can alter policy and truncate tables; role separation and hardened migrations
remain a production gate. Do not grant superuser or BYPASSRLS. Application
queries must still scope every operation by group. RLS is defence in depth, not
protection against arbitrary SQL execution or compromise of the service role.

No API calls the database yet. This migration is not run by the image or
Home Assistant. No real data, media, private gifts, import, domain write API,
deletion events, encryption policy or final migration runner is implemented.
Sensitive fields must be assessed against GroundCore data-key requirements
before production storage. Cyclic location-tree prevention beyond self-parent
requires future domain validation.

## Disposable verification

CI starts a fresh PostgreSQL 17 service on runner loopback only, creates a
non-superuser role and isolated schema, applies the migration as that role
and inserts two synthetic households. It tests no-scope reads/writes, scope
reset after commit, unfiltered reads, cross-tenant writes, composite foreign
keys, per-group printed numbers, quantity/UUID constraints and denial of a
separate schema. Credentials are artificial fixed CI fixtures. Never point
this test at a live database.

## GroundCore handoff

Claude Code owns GroundCore development; BoxTrack does not alter platform code.
Approved target: one service `boxtrack-cloud-api:8080`, DB schema/role and Redis
user `boxtrack_inventory`, contributor `boxtrackInventory`, five separate
internal networks per APPS.md Step 5. Platform provisioning and real
authorization/event contracts require review in GroundCore. No route mount
or contributor registration until safe implementation and live checks.
