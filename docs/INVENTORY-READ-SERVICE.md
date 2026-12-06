# Shared ordinary inventory read use cases

This application layer is shared by the eventual HA and hosted HTTP adapters.
It composes the existing SQLAlchemy reader and transaction boundary; there
is no new ORM, routing framework or GroundCore substitute.

The deployment authenticates the caller first and supplies a required trusted
access-check callable. Each of the six service methods receives the verified
account ID and selected group ID. The callable must check current membership,
app enabled state and ordinary inventory area access in cloud mode; local
mode will have a separate explicitly configured single-user policy. Only
literal true opens a database session. No default, cached decision, implicit
household or fallback. Denial and missing resource raise the same application
not-found error; an adapter may raise InventoryAccessUnavailable on known
dependency failure, and unexpected errors propagate. HTTP error handling
and authentication are not implemented here.

The methods return JSON-compatible field dictionaries and existing internal
Page results, materialized inside the scoped transaction. No ORM instances
escape into the transport. Keys follow generated OpenAPI entity properties;
requestId and GroundCore envelopes remain the official package's responsibility.
All queries and paging are reused from the shared reader. This layer does not
serve routes or choose authentication based on database dialect.

The unit tests verify access-before-database, strict true, invalid identifiers,
and fail-closed outage handling for synthetic adapters. The existing real
database matrix checks every read's plain field mapping, household visibility,
and rechecking after revocation. No test claims live platform authentication.
GroundCore #142/#144 block real cloud access until supported packages are
released and verified. No HA-local policy or HTTP adapter is shipped here;
no database migration or production data accessed.

The shared HTTP adapter is described in [INVENTORY-HTTP.md](INVENTORY-HTTP.md).
It is intentionally not mounted until the approved deployment composition
and supported platform authorization clients exist.
