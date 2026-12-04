"""Generate the GroundCore-hosted BoxTrack read API from groundcore-spec 0.7.0.

This is a new CLOUD contract. The existing HA /api/* routes and the disposable
/api/v1/* development API are intentionally unchanged and never promoted to
production authorization.

Run: python spec/gen_boxtrack.py
Check: python spec/gen_boxtrack.py --check

Install from spec/requirements.txt (spec-v0.7.0); never edit generated YAML.
"""
from pathlib import Path

from groundcore_spec import (
    NF, PAGED, RL, STD, SU, PARAMETERS, arr, build_document, i,
    nullable, obj, ok, op, p, page, path_id, ref,
    register_shared_components, s, schema, uid, envelope, write_document,
)

SPEC_VERSION = "1.0.0-draft.1"
OUTPUT = Path(__file__).with_name("boxtrack-cloud-openapi.yaml")
PREFIX = "/api/boxtrack/v1"

TAGS = {
    "Locations": "Household physical places, with room and sublocation structure.",
    "Containers": "Household boxes, printed numbers and their contents.",
    "Catalogue": "Reusable household item definitions, whether placed or unplaced.",
    "Search": "Search inventory within the authorized GroundCore household.",
}

register_shared_components()
path_id("containerId", "Opaque BoxTrack container identity; not a printed QR number.")

# All cloud ownership is the platform-issued UUIDv7 groupId. Never accept a
# client-supplied groupId as proof of authorization; that comes from GroundCore.
schema("Location", obj({
    "id": uid(),
    "groupId": uid("GroundCore household/group that owns this location"),
    "name": s(),
    "parentId": nullable(uid()),
}, ["id", "groupId", "name"]))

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
    "name": s(),
    "upc": nullable(s()),
    "category": nullable(s()),
}, ["id", "groupId", "name"]))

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

schema("SearchMatch", obj({
    "item": ref("CatalogueItem"),
    "placement": ref("Placement"),
    "container": nullable(ref("Container")),
}, ["item", "placement"]))

# Shared responses from the pinned toolkit: {data, meta}, pagination and
# RFC 9457 Problem Details, including the standard 503 Retry-After header.
ERRORS = STD + [NF, RL, SU]
op("get", "/locations", "Locations", "List authorized locations",
   "listLocations", params=PAGED, resp=ok(page("Location")), errors=ERRORS)
op("get", "/containers", "Containers", "List authorized household containers",
   "listContainers", params=PAGED, resp=ok(page("Container")), errors=ERRORS)
op("get", "/containers/{containerId}", "Containers", "Get authorized container",
   "getContainer", params=[p("containerId")],
   resp=ok(envelope("Container")), errors=ERRORS)
op("get", "/containers/{containerId}/placements", "Containers",
   "List authorized container contents", "listContainerPlacements",
   params=[p("containerId")] + PAGED,
   resp=ok(page("Placement")), errors=ERRORS)
op("get", "/catalogue-items", "Catalogue",
   "List authorized household catalogue entries",
   "listCatalogueItems", params=PAGED,
   resp=ok(page("CatalogueItem")), errors=ERRORS)

PARAMETERS["SearchQuery"] = {
    "name": "q",
    "in": "query",
    "required": True,
    "schema": s(minLength=1, maxLength=200),
    "description": "Search within the currently authorized GroundCore group.",
}
op("get", "/search", "Search", "Find authorized inventory placements",
   "searchInventory", params=[p("SearchQuery")] + PAGED,
   resp=ok(page("SearchMatch")), errors=ERRORS)

doc = build_document(
    title="BoxTrack Cloud Inventory API",
    version=SPEC_VERSION,
    base_path=PREFIX,
    tags=TAGS,
    intro=(
        "GroundCore-hosted BoxTrack reads. The platform authenticates callers "
        "and supplies household membership/permissions; only data belonging "
        "to an authorized platform groupId may be returned. No legacy HA "
        "authentication, guessed household IDs or access by QR possession. "
        "This generated specification is not a deployed/authorized API."
    ),
    security_names=["bearerAuth", "sessionCookie"],
)

if __name__ == "__main__":
    raise SystemExit(write_document(doc, OUTPUT))
