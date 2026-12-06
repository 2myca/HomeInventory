# Step 5a — Isolated cloud service foundation

This is a disposable, **data-less** container proving the cloud process boundary.
It is not a deployed GroundCore app or a working cloud inventory API. The
only endpoint is process liveness at `/healthz`. The six cloud API routes
and all legacy/preview routes are absent and return 404 even with forged
authorization headers. Health is not a signal that inventory is ready.

## Local smoke test

From the repository root, with Docker running:

```sh
docker compose -f deploy/cloud/compose.smoke.yml up -d --build --wait
docker compose -f deploy/cloud/compose.smoke.yml ps
docker compose -f deploy/cloud/compose.smoke.yml exec -T boxtrack-cloud-api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8080/healthz').read().decode())"
docker compose -f deploy/cloud/compose.smoke.yml down
```

No ports are published; the internal smoke network is not a GroundCore
network. The image builds from only the new service folder, runs as a
non-root user, has a read-only root filesystem, drops all capabilities,
and does not mount real data or any secrets. It cannot serve HA, the
legacy development API, or an authentication-disabled inventory backend.
Existing `dev.sh`, HA add-on, migration and cloud route spec are unchanged.

CI runs Flask boundary tests, resolves the Compose configuration, builds
and starts the container, checks the runtime isolation and liveness, and
probes unavailable data paths. This is not a live-stack permission test.

## Deferred: platform provisioning and authorization

Follow GroundCore [APPS.md at packages-v0.7.3](https://github.com/2myca/GroundCore/blob/packages-v0.7.3/docs/APPS.md).
The platform half belongs in a separate reviewed GroundCore PR.
Owner approved PostgreSQL role/schema `boxtrack_inventory`, Redis user
`boxtrack_inventory`, and contributor `boxtrackInventory`, with five
separate internal networks for PostgreSQL, Redis, Identity, Groups and
gateway, analogous to the MealPlan overlay. These names and cloud PostgreSQL are approved, not provisioned resources.
See [SHARED-PERSISTENCE.md](SHARED-PERSISTENCE.md) for the MariaDB/PostgreSQL shared layer.

No gateway mount, service-client scopes, KEK, live database connection,
or Groups job contributor registration yet. In particular, do not add
a contributor that cannot process export/delete events: that would
prevent platform jobs from finishing. The next integration must validate
the real GroundCore Python package and permission contract, not implement
a local variant or reuse the dev authorization stub. Only after approved
provisioning, real household authorization, supported event handling,
and integration tests may the service be connected to the staged gateway.


The draft.2 cloud contract uses `/groups/{groupId}/...` on every staged
read route per the GroundCore #142 response. No route is served yet;
0.7.3 fixes person-token verification and the app-off area check. Other
#144 capabilities and #146 are scheduled when an app needs them, not as
a single 0.8.0 release. HA-local sign-in is the first shipping target.
Signal on #142 when BoxTrack is close to hosted service deployment. Do
not mount the route or register a contributor before the required checks.
See [GROUNDCORE-INTEGRATION.md](GROUNDCORE-INTEGRATION.md).
