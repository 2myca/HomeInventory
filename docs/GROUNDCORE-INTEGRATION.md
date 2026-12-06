# GroundCore integration — v0.7.2 package pin and dual deployment security boundary

## Step 1 — Pinned GroundCore package version

Cloud/standalone BoxTrack targets **GroundCore packages-v0.7.2**. The shared spec toolkit separately remains **groundcore-spec 0.7.0**:
- Platform packages: `packages-v0.7.2`
- Shared OpenAPI generator toolkit: `spec-v0.7.0` (no 0.7.2 toolkit release)
- Python library: `groundcore==0.7.2` at the packages-v0.7.2 tag, when the service uses it
- Web libraries: `@2myca/groundcore-client-core@0.7.2` and `@2myca/groundcore-vue@0.7.2` when integrated
- Vue host peers: Vue `^3.5.42`, Pinia `^4.0.0`, Vue Router `^5.0.0` and `@vue/devtools-api` as described by the 0.7.0 guide/changelog
- Toolkit usage: the app API's YAML must be **generated**, never hand-edited; do not migrate the current handwritten `spec/boxtrack-openapi.yaml` to a GroundCore contract by guessing field names

References:
- [Tagged app guide](https://github.com/2myca/GroundCore/blob/packages-v0.7.2/docs/APPS.md)
- [Tagged Python package](https://github.com/2myca/GroundCore/blob/packages-v0.7.2/packages/python/groundcore/README.md)
- [Tagged Vue package](https://github.com/2myca/GroundCore/blob/packages-v0.7.2/packages/ts/vue/README.md)
- [Tagged client-core package](https://github.com/2myca/GroundCore/blob/packages-v0.7.2/packages/ts/client-core/README.md)
- [Tagged spec toolkit](https://github.com/2myca/GroundCore/blob/spec-v0.7.0/spec/README.md)

The existing local Vue preview is still a **legacy/dev-only prototype**, not a GroundCore-authenticated cloud application. Its dependencies must be upgraded as a separate tested integration slice rather than silently modifying its security behavior.

## Authentication configurations

| Runtime | `groundcore_authentication_disabled` | Behavior |
| --- | --- | --- |
| HA add-on, default | `true` | Existing single-user HA-local inventory, no GroundCore or sharing |
| HA add-on, trial requested | `false` | **3.6.9 refuses to start the legacy UI** until GroundCore gateway integration exists; no fallback |
| Cloud/standalone container, default | unset / `false` | GroundCore authentication **required**; legacy HA Flask app cannot start |
| Cloud/standalone container, attempted `true` | `true` | Legacy HA Flask app **still cannot start** because deployment is not HA |

The controlling process reads an explicit HA deployment identifier. It does not infer authentication mode from whether GroundCore can be reached, whether a cookie exists, or whether login succeeded. There is no fallback between these modes.

`groundcore_origin` is exposed as a configuration string for future integration. It has **no login behavior in 3.6.9**, and there is no supported trial login in this release. GroundCore must eventually use the official hosted sign-in/gateway route and package contracts.

## Data isolation when switching modes

Switching the HA option must not magically convert legacy single-user data into a GroundCore household. The local MariaDB/source images remain isolated and authoritative. A future authenticated mode will require an explicitly authorized household selection and an independently verified migration into separately authorized storage. Turning GroundCore off later must **never make cloud household data visible through the local UI**. No automatic shared DB reuse, implicit household defaults or backdoor routes.

The HA add-on is currently **not a multi-user application**. A trial after login requires cloud-capable application API, household-bound datastore, permissions/visibility checks, gateway registration and documented schema/Redis provisioning. Its old Flask endpoint must not be served in GroundCore mode.

## Remaining order from APPS.md

2. Generate a new app OpenAPI spec using tagged `groundcore_spec`; do not manually edit the spec.
3. Register the app with the platform (App spec and app registry).
4. Register the gateway route and audience.
5. Compose beside GroundCore with per-service DB schema/role and Redis user (depends on platform Step 12).
6. Implement platform events.
7. Run GroundCore contract testing.

Until those integrations are built and approved, **do not enable GroundCore trial mode in HA expecting a login screen**. It fails closed, and returning to local mode requires changing the option back to `true` and restarting.

## 2026-12-04 — Confirmed cloud contract choices and Step 2

The owner confirmed that GroundCore's platform-issued `groupId` (UUIDv7)
is BoxTrack's cloud household identity, and `/api/boxtrack/v1` is its
versioned gateway namespace. Home Assistant local data and cloud groups remain
separate. A client-supplied group ID can never establish permission.

The new generator `spec/gen_boxtrack.py` produces a **separate** cloud
`spec/boxtrack-cloud-openapi.yaml` with GroundCore's tagged
`groundcore_spec` 0.7.0. The earlier handwritten development contract
`spec/boxtrack-openapi.yaml` is deliberately unchanged; moving its API
to GroundCore will require a separate, authenticated implementation.

GroundCore was also transferred to `2myca/GroundCore`. The CI runner for
HomeInventory needs an explicit **read-only cross-repository Actions secret**
`GROUNDCORE_READ_TOKEN` to check out `2myca/GroundCore` at
`spec-v0.7.0`. See [spec/README.md](../spec/README.md). No copy of
GroundCore package internals is maintained in BoxTrack.

**No app registration, gateway route, hosted auth, active household database,
or cutover exists as a result of Step 2.** APPS.md Step 3 follows only
after the generated YAML has been produced and checked.

## 2026-12-04 — GroundCore 0.7.2 and approved app registration

GroundCore **packages-v0.7.2** is the first complete release from
`2myca`; npm imports and package names must use `@2myca`, not the
retired `@sna-ke` scope. Update `.npmrc` to
`@2myca:registry=https://npm.pkg.github.com` when integrating the
hosted client. The Python install source is `2myca/GroundCore` and
the NuGet feed is under `2myca`. The published
`groundcore-spec` **remains at 0.7.0**. Do not change the generator's
`spec-v0.7.0` pin or regenerate YAML with an imagined `spec-v0.7.2`.

The owner approved the Step 3 registration choices in
[HomeInventory issue #24](https://github.com/2myca/HomeInventory/issues/24).
The registration is proposed in
[GroundCore PR #141](https://github.com/2myca/GroundCore/pull/141):
app ID/audience `homeInventory`, prefix `boxtrack`, only ordinary
household `inventory` area; guardian/adult view/add/update,
teen view/add, viewer view-only. Web-only for now, with no
cross-app scopes, native callbacks or private gifts.
This is **not** a gateway service or a working login.

Note: unlike existing Home Assistant local mode, the cloud
deployment must always enforce GroundCore household membership
and permissions. No fallback to local authentication.

## Step 4 — Staged gateway route contract

The proposed BoxTrack-owned route file is
`deploy/gateway/routes/boxtrack.json`. It follows the [tagged gateway
README](https://github.com/2myca/GroundCore/blob/packages-v0.7.2/services/gateway/README.md)
and the app-owned route-file deployment pattern documented in APPS.md Step 5.
It uses the approved token audience `homeInventory` and namespace
`/api/boxtrack/v1`. Only the six paths in the generated cloud read API
are listed, with no anonymous route or wildcard catch-all.

The proposed internal service name/address is
`inventory` / `http://boxtrack-cloud-api:8080`. This is a new, future
cloud-only upstream, not the existing Flask HA or disposable preview API.
There is deliberately no Compose mount, published port, DNS entry or running
upstream in this step. The route declaration controls paths and audience,
not HTTP methods or household access: the future service must enforce
the generated GET-only contract, independently verify GroundCore tokens,
and enforce the authorized household and inventory area server-side.
No service is to be connected to this route until those controls exist.

GroundCore PR #141 remains draft. Do not activate registration or the route
until the HTTPS app origin, sign-in callback and allowed origins are agreed,
the registration is reviewed, the cloud-only service is protected, and
live-stack positive and negative authorization tests pass.
The route file can be reviewed independently without inventing a hostname.
The existing HA installation, authentication settings and data are unchanged.

## Step 5a — Isolated service image

See [CLOUD-SERVICE.md](CLOUD-SERVICE.md). The new cloud process runs
independently in a disposable internal network. No inventory endpoint
exists until the real GroundCore authorization adapter is implemented.
Do not attach the smoke project to the gateway or provision production
secrets. GroundCore PR #141 now stages its approved JSON outside the
auto-loaded registration directory because Identity requires at least
one redirect URI. The actual origin is still outstanding.

## 2026-12-05 — GroundCore Python contract handoff (#142)

[Claude Code's response](https://github.com/2myca/GroundCore/issues/142#issuecomment-7444922757)
is authoritative for the next integration slice. The cloud API now selects
an explicit household via `/api/boxtrack/v1/groups/{groupId}/...` in all
six read paths (draft.2). The UI obtains choices from getMe memberships;
no implicit default or group header. The path names a household, not an
authorization decision. For every request verify a person token for audience
homeInventory, then live Groups area access and app enabled state; denial
is 404 and dependency outage 503. No role-based permission reimplementation.

GroundCore 0.7.2 Python authentication is **not sufficient**: the handoff
identifies person-token client_id/sid handling, ES256 dependency and MFA
checks, service token/access clients, app-enabled/permission checks,
transactional outbox and fixtures in GroundCore #144. Wait for released and
verified fixes (proposed 0.7.3 and 0.8.0, not yet assumed published).
Keep the health-only service, writes disabled, no lifecycle publishing or
contributor registration. Export destination (#130) remains pending.
No GroundCore code changes are made by BoxTrack. Platform activation #143
remains separate. The existing HA and development APIs are unchanged.

The isolated HTTP contract tests now use GroundCore 0.7.2 response helpers
without using its broken token verifier. No inventory blueprint is mounted
in cloud or HA. See [INVENTORY-HTTP.md](INVENTORY-HTTP.md). Do not deploy this
adapter before the #144 releases and real-stack authorization verification.
