# Shared inventory HTTP adapter (not deployed)

The reusable Flask blueprint maps the six generated group-scoped GET paths
to InventoryReadService. It is deliberately unmounted: the production cloud
image still contains only its health application, and the legacy HA app
and preview remain unchanged. There is no configuration switch or sample
authentication mode to enable this blueprint. No actual token verification
or permission evaluation is implemented here.

Composition requires a trusted deployment authenticator which verifies
the request and returns a platform UUIDv7 principal; the application service
then checks current access before any database session. The selected
groupId is a path selector only. No household/account header override.
Invalid parameters, ambiguous repeated query keys, unsupported query keys,
non-GET methods and missing authentication cannot invoke inventory reads.
Flask's implicit HEAD is refused; CORS/OPTIONS belongs to the future gateway.

GroundCore's official 0.7.3 envelope, paged, PageRequest, ApiError and
error_body functions are used unchanged. The tagged package is installed
**only in the dedicated CI job**. Isolated tests use freshly generated
ES256 keys with the official verify_access_token and require_enrolled
helpers at the existing authenticator interface. Synthetic area/access
checks remain separate. No production verifier or adapter is mounted.
Hosted deployment requires the remaining boxtrack-service capabilities
and real-stack verification; no single 0.8.0 release is assumed.
The transport emits generic error messages, 404 for invisible or missing
inventory, 503 and Retry-After on access outage, and no-store responses.
Correlation IDs are locally generated UUIDv4 strings for this isolated
adapter; trusted gateway UUIDv7 propagation remains a deployment task.
Retry-After defaults to five seconds, a provisional implementation choice.

The dedicated CI uses the existing GROUNDCORE_READ_TOKEN to read the exact
tag, validates actual Flask response bodies against the committed OpenAPI
schemas, compares routes with the gateway, checks forged headers, invalid
IDs/queries, error sanitization, and verifies the production cloud factory
still exposes liveness only. These are isolated HTTP contract tests with real cryptographic token
verification and synthetic household access decisions, not live GroundCore integration; real-engine application tests are in
the existing shared persistence matrix. No data migration is performed.

Draft.3 documents two proposed POST operations on existing collection paths.
This read-only blueprint continues to reject POST; a separate reviewed
write implementation and platform permission gate are required. See
[INVENTORY-WRITES.md](INVENTORY-WRITES.md).
