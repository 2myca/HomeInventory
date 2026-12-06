"""Generate the GroundCore-hosted BoxTrack inventory API from groundcore-spec 0.7.0.

This is a new CLOUD contract. The existing HA /api/* routes and the disposable
/api/v1/* development API are intentionally unchanged and never promoted to
production authorization.

Run: python spec/gen_boxtrack.py
Check: python spec/gen_boxtrack.py --check

Install from spec/requirements.txt (spec-v0.7.0); never edit generated YAML.
"""
from pathlib import Path

from groundcore_spec import (
    CF, NF, PAGED, PF, RL, STD, SU, PARAMETERS, body, build_document, i,
    nullable, obj, ok, op, p, page, path_id, ref,
    register_shared_components, s, schema, uid, envelope, write_document,
)

SPEC_VERSION = "1.0.0-draft.5"
OUTPUT = Path(__file__).with_name("boxtrack-cloud-openapi.yaml")
PREFIX = "/api/boxtrack/v1"

TAGS = {
    "Locations": "Household physical places, with room and sublocation structure.",
    "Containers": "Household boxes, printed numbers and their contents.",
    "Catalogue": "Reusable household item definitions, whether placed or unplaced.",
    "Search": "Search inventory within the authorized GroundCore household.",
}

register_shared_components()
GROUP = "/groups/{groupId}"
GROUP_PARAM = [path_id("groupId", "Platform-issued household selection; not proof of authorization.")]
path_id("locationId", "Opaque location identity.")
path_id("itemId", "Opaque catalogue identity.")
path_id("containerId", "Opaque BoxTrack container identity; not a printed QR number.")

# All cloud ownership is the platform-issued UUIDv7 groupId. Never accept a
# client-supplied groupId as proof of authorization; that comes from GroundCore.
schema("Location", obj({
    "id": uid(),
    "groupId": uid("GroundCore household/group that owns this location"),
    "version": i("Current revision for If-Match", minimum=1),
    "name": s(),
    "parentId": nullable(uid()),
}, ["id", "groupId", "name", "version"]))

schema("Container", obj({
    "id": uid(),
    "groupId": uid("GroundCore household/group that owns this container"),
    "number": i("Preserved legacy printed box number; not an access credential", minimum=1),
    "label": nullable(s()),
    "description": nullable(s()),
    "locationId": nullable(uid()),
    "moveStatus": nullable(s()),
}, ["id", "groupId", "number", "label", "locationId"]))

schema("CatalogueItem", obj({
    "id": uid(),
    "groupId": uid("GroundCore household/group that owns this catalogue entry"),
    "version": i("Current revision for If-Match", minimum=1),
    "name": s(),
    "upc": nullable(s()),
    "category": nullable(s()),
}, ["id", "groupId", "name", "version"]))

schema("Placement", obj({
    "id": uid(),
    "groupId": uid("GroundCore household/group that owns this placement"),
    "itemId": uid(),
    "containerId": nullable(uid()),
    "locationId": nullable(uid()),
    "locationNote": nullable(s()),
    "quantity": i(minimum=0),
    "notes": nullable(s()),
}, ["id", "groupId", "itemId", "quantity"]))

# Closed, operation-specific write bodies. IDs and household ownership are
# server-controlled; a new catalogue definition does not create a placement.
schema("CreateLocation", obj({
    "name": s("Non-blank physical location name", minLength=1, maxLength=200),
    "parentId": nullable(uid("Existing parent within the selected household; null or omitted for root")),
}, ["name"]) | {"additionalProperties": False})
schema("CreateCatalogueItem", obj({
    "name": s("Non-blank item name", minLength=1, maxLength=200),
    "upc": nullable(s("Barcode text; preserve leading zeroes", minLength=1, maxLength=64)),
    "category": nullable(s("Optional category label", minLength=1, maxLength=200)),
}, ["name"]) | {"additionalProperties": False})

schema("CreateContainer", obj({
    "label": nullable(s("Optional human-readable label", minLength=1, maxLength=200)),
    "description": nullable(s("Optional contents description", minLength=1, maxLength=2000)),
    "locationId": nullable(uid("Existing location in the selected household")),
}) | {"additionalProperties": False})

schema("UpdateLocation", obj({
    "name": s("Non-blank physical location name", minLength=1, maxLength=200),
}, ["name"]) | {"additionalProperties": False})
schema("UpdateCatalogueItem", obj({
    "name": s("Non-blank item name", minLength=1, maxLength=200),
    "upc": nullable(s("Barcode text; null clears it", minLength=1, maxLength=64)),
    "category": nullable(s("Category label; null clears it", minLength=1, maxLength=200)),
}) | {"additionalProperties": False, "minProperties": 1})

schema("SearchMatch", obj({
    "item": ref("CatalogueItem"),
    "placement": ref("Placement"),
    "container": nullable(ref("Container")),
}, ["item", "placement"]))

# Shared responses from the pinned toolkit: {data, meta}, pagination and
# RFC 9457 Problem Details, including the standard 503 Retry-After header.
ERRORS = STD + [NF, RL, SU]
op("get", GROUP + "/locations", "Locations", "List authorized locations",
   "listLocations", params=GROUP_PARAM + PAGED, resp=ok(page("Location")), errors=ERRORS)
op("get", GROUP + "/containers", "Containers", "List authorized household containers",
   "listContainers", params=GROUP_PARAM + PAGED, resp=ok(page("Container")), errors=ERRORS)
op("get", GROUP + "/containers/{containerId}", "Containers", "Get authorized container",
   "getContainer", params=GROUP_PARAM + [p("containerId")],
   resp=ok(envelope("Container")), errors=ERRORS)
op("get", GROUP + "/containers/{containerId}/placements", "Containers",
   "List authorized container contents", "listContainerPlacements",
   params=GROUP_PARAM + [p("containerId")] + PAGED,
   resp=ok(page("Placement")), errors=ERRORS)
op("get", GROUP + "/catalogue-items", "Catalogue",
   "List authorized household catalogue entries",
   "listCatalogueItems", params=GROUP_PARAM + PAGED,
   resp=ok(page("CatalogueItem")), errors=ERRORS)

PARAMETERS["SearchQuery"] = {
    "name": "q",
    "in": "query",
    "required": True,
    "schema": s(minLength=1, maxLength=200),
    "description": "Search within the currently authorized GroundCore group.",
}
op("get", GROUP + "/search", "Search", "Find authorized inventory placements",
   "searchInventory", params=GROUP_PARAM + [p("SearchQuery")] + PAGED,
   resp=ok(page("SearchMatch")), errors=ERRORS)

# First write slice: new definitions only. Do not enable HTTP handlers or
# gateway traffic before live platform authorization and replay tests pass.
# The shared header is optional for online clients and mandatory for offline
# writes; BoxTrack clients will send it on every create.
CREATE_ERRORS = ERRORS + [CF]
CREATE_PARAMS = GROUP_PARAM + [p("IdempotencyKey")]
CREATE_RULES = (
    "Requires live inventory area access and boxtrack.inventory.add permission. "
    "An inaccessible household or parent is indistinguishable from a missing one (404); "
    "denied add permission returns 403 and dependency outage returns 503. "
    "The server derives ownership from the authorized path and assigns a UUIDv7 ID. "
    "An Idempotency-Key is required for offline-queued writes and recommended for every create. "
    "Within 24 hours, the same key and normalized input for the same account, household "
    "and operation return the original 201 result after rechecking authorization; "
    "a reused key with different input returns 409. "
    "Names must be non-blank after trimming."
)
op("post", GROUP + "/locations", "Locations", "Create a physical location",
   "createLocation", params=CREATE_PARAMS, req=body(ref("CreateLocation")),
   resp=ok(envelope("Location"), "201", "Created"), errors=CREATE_ERRORS,
   desc=CREATE_RULES + " Omitted or null parentId creates a root location; otherwise "
        "the parent must already exist in the selected household. No reparenting.")
op("post", GROUP + "/catalogue-items", "Catalogue", "Create a catalogue definition",
   "createCatalogueItem", params=CREATE_PARAMS, req=body(ref("CreateCatalogueItem")),
   resp=ok(envelope("CatalogueItem"), "201", "Created"), errors=CREATE_ERRORS,
   desc=CREATE_RULES + " Optional UPC/category may be omitted or null; non-null "
        "values must be non-blank after trimming. UPC is text, not a unique key. "
        "This does not create stock or a placement.")

op("post", GROUP + "/containers", "Containers", "Create an empty numbered container",
   "createContainer", params=CREATE_PARAMS, req=body(ref("CreateContainer")),
   resp=ok(envelope("Container"), "201", "Created"), errors=CREATE_ERRORS,
   desc=CREATE_RULES + " The server allocates an immutable printed number from the household's "
        "initialized sequence; never reuse a committed number. An empty object is valid. "
        "No initial contents or move status. Optional strings must be non-blank after trimming. "
        "An uninitialized allocator returns 503; exhausted numbering returns 409.")

UPDATE_RULES = (
    "Requires live inventory area access and boxtrack.inventory.update permission. "
    "Missing or inaccessible resource returns 404; denied update permission returns 403. "
    "Supply the current quoted positive integer version in If-Match. "
    "Missing If-Match returns 428, malformed returns 400, stale returns 412. "
    "Each accepted update advances version once, even when values are unchanged. "
    "After a lost response, refresh the resource before retrying; stale writes never overwrite. "
    "Ownership and identity cannot change. Names must be non-blank after trimming."
)
op("patch", GROUP + "/locations/{locationId}", "Locations", "Rename a location",
   "updateLocation", params=GROUP_PARAM + [p("locationId"), p("IfMatch")],
   req=body(ref("UpdateLocation")), resp=ok(envelope("Location")), errors=ERRORS + [PF],
   desc=UPDATE_RULES + " Reparenting is not supported.")
op("patch", GROUP + "/catalogue-items/{itemId}", "Catalogue", "Update catalogue metadata",
   "updateCatalogueItem", params=GROUP_PARAM + [p("itemId"), p("IfMatch")],
   req=body(ref("UpdateCatalogueItem")), resp=ok(envelope("CatalogueItem")), errors=ERRORS + [PF],
   desc=UPDATE_RULES + " Omitted fields remain unchanged; null clears UPC or category. "
        "No stock, placement or quantity changes.")

doc = build_document(
    title="BoxTrack Cloud Inventory API",
    version=SPEC_VERSION,
    base_path=PREFIX,
    tags=TAGS,
    intro=(
        "GroundCore-hosted BoxTrack inventory. The platform authenticates callers "
        "and supplies household membership/permissions. Every path selects a "
        "platform-issued groupId; the service must verify live area access "
        "and app enabled state before returning data or writing, plus explicit "
        "permission checks for writes. No legacy HA "
        "authentication, guessed household IDs or access by QR possession. "
        "This generated specification is not a deployed/authorized API."
    ),
    security_names=["bearerAuth", "sessionCookie"],
)

if __name__ == "__main__":
    raise SystemExit(write_document(doc, OUTPUT))
