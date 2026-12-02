# BoxTrack — Step 3 local versioned read API

> **Preferred setup:** from the repository root run `bash dev.sh`. It runs the entire Vue + API development environment in Docker. See [LOCAL-START.md](LOCAL-START.md). The manual steps below are retained only for debugging or contributors.

This is a **local development-only** Flask service implementing the first read operations in `spec/boxtrack-openapi.yaml`. It does **not** connect to Home Assistant, run GroundCore authentication, or expose private gift data.

## Architecture and safety

- Reads the typed domain SQLite database created in Step 2, **read-only**.
- Every query is scoped by the explicitly configured dev household context and requires `inventory.view`.
- The existing `tools/groundcore_stub.py` identity provider fails closed unless `BOXTRACK_ENV=local` or `test` **and** `BOXTRACK_USE_DEV_AUTH=1`, with configured actor and household.
- No HTTP header, query parameter, cookie or client input can select a different household. It is **not real authentication**; do not expose this API to a LAN, reverse proxy, untrusted device, or public Internet. Python development server binds only `127.0.0.1`.
- The SQLite acceptance store is not the final BoxTrack persistence engine. Target production service will require real session verification, PostgreSQL/other selected storage, role grants, item-level gift restrictions, rate limits and proper media access controls.

## Create a local test database

Use the synthetic rehearsal from [MAC-DEV.md](MAC-DEV.md):

```sh
bash deploy/dev/rehearse.sh
ls -t .local/boxtrack-rehearsal/domain-*.sqlite
```

Choose a generated `domain-*.sqlite` path; it contains only fake inventory.

## Run the local API

In a Python virtual environment:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install Flask==3.0.3

export BOXTRACK_ENV=local
export BOXTRACK_USE_DEV_AUTH=1
export BOXTRACK_DEV_HOUSEHOLD=sample-household
export BOXTRACK_DEV_ACTOR=local-developer
export BOXTRACK_DEV_PERMISSIONS=inventory.view
export BOXTRACK_DOMAIN_DB="$(ls -t "$PWD"/.local/boxtrack-rehearsal/domain-*.sqlite | head -n 1)"

python services/boxtrack_api/app.py
```

In another terminal:

```sh
curl --fail http://127.0.0.1:5051/api/v1/locations
curl --fail http://127.0.0.1:5051/api/v1/containers
curl --fail 'http://127.0.0.1:5051/api/v1/search?q=Lantern'
```

Expected: the list of fake Garage / Box #42 / Camping lantern records and their placements. No data is retrieved from your actual HA instance.

`GET /api/v1/containers/{containerId}`, `GET /api/v1/containers/{containerId}/placements`, and `GET /api/v1/catalogue-items` are also implemented. POST/PUT/DELETE are not implemented.

## Testing

```sh
python -m unittest discover -s tests -v
```

Contract smoke tests exercise missing/disabled identity, production rejection, view-only permission, explicit household tenant isolation, absent/unknown box, search and HTTP write refusal using a verified imported synthetic database.

## Next

Review the first versioned API contract and choose a production database. Then move this API behind real GroundCore (when ready), add OpenAPI-generated TypeScript types and implement the first modern responsive Vue Find → Box → Pack → Label screens. Do not place real Presents records in these generic endpoints until the private-gift authorization model is implemented.
