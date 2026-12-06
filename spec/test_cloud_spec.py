"""Contract checks for the generated GroundCore 0.7.0 BoxTrack API.

Run against the generated spec, using only artificial schemas and no data.
No Flask API, HA route or production GroundCore service is started.
"""
import json
import unittest
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent
DOC = ROOT / "boxtrack-cloud-openapi.yaml"
LEGACY = ROOT / "boxtrack-openapi.yaml"
GATEWAY_ROUTE = ROOT.parent / "deploy" / "gateway" / "routes" / "boxtrack.json"


class CloudSpecContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = yaml.safe_load(DOC.read_text(encoding="utf-8"))

    def test_separate_cloud_namespace(self):
        self.assertEqual(self.spec["openapi"], "3.1.0")
        self.assertEqual(self.spec["servers"][0]["url"],
                         "https://apps.example.com/api/boxtrack/v1")
        self.assertEqual(
            set(self.spec["paths"]),
            {"/groups/{groupId}/locations", "/groups/{groupId}/containers",
             "/groups/{groupId}/containers/{containerId}",
             "/groups/{groupId}/containers/{containerId}/placements",
             "/groups/{groupId}/catalogue-items", "/groups/{groupId}/search",
             "/groups/{groupId}/locations/{locationId}",
             "/groups/{groupId}/catalogue-items/{itemId}",
             "/groups/{groupId}/placements/{placementId}/transfer",
             "/groups/{groupId}/containers/{containerId}/relocate"},
        )
        self.assertTrue(LEGACY.is_file())
        self.assertIn("/api/v1/locations", LEGACY.read_text())
        self.assertNotIn("boxtrack-cloud-openapi", LEGACY.read_text())

    def test_gateway_routes_match_cloud_contract_and_require_app_token(self):
        route = json.loads(GATEWAY_ROUTE.read_text(encoding="utf-8"))
        self.assertEqual(set(route),
                         {"app", "audience", "pathPrefix", "services", "routes"})
        self.assertEqual(route["app"], "boxtrack")
        self.assertEqual(route["audience"], "homeInventory")
        self.assertEqual(route["pathPrefix"], "/api/boxtrack/v1")
        self.assertTrue(self.spec["servers"][0]["url"].endswith(route["pathPrefix"]))
        self.assertEqual(route["services"],
                         {"inventory": "http://boxtrack-cloud-api:8080"})
        paths = [entry["path"] for entry in route["routes"]]
        self.assertEqual(len(paths), len(set(paths)))
        self.assertEqual(set(paths), set(self.spec["paths"]))
        for entry in route["routes"]:
            with self.subTest(path=entry["path"]):
                # No anonymous flag, catch-all, or undeclared upstream.
                self.assertEqual(set(entry), {"path", "service"})
                self.assertEqual(entry["service"], "inventory")
                self.assertNotIn("*", entry["path"])
                self.assertNotIn("..", entry["path"])

    def test_group_id_is_groundcore_issued_uuid_not_local_household_string(self):
        schemas = self.spec["components"]["schemas"]
        for name in ("Location", "Container", "CatalogueItem", "Placement"):
            with self.subTest(name=name):
                entity = schemas[name]
                self.assertIn("groupId", entity["required"])
                self.assertEqual(entity["properties"]["groupId"]["format"], "uuid")
                self.assertNotIn("householdId", entity["properties"])
                self.assertNotIn("householdId", str(entity))
        self.assertNotIn("householdId", str(self.spec))

    def test_all_six_reads_have_groundcore_envelopes_and_errors(self):
        for path, methods in self.spec["paths"].items():
            with self.subTest(path=path):
                if "get" not in methods:
                    self.assertEqual(set(methods), {"post"} if path.endswith(("/transfer", "/relocate")) else {"patch"})
                    continue
                allowed = {"get", "post"} if path.endswith(("/locations", "/catalogue-items", "/containers", "/placements")) else {"get"}
                if path.endswith("/containers/{containerId}"):
                    allowed = {"get", "patch"}
                self.assertEqual(set(methods), allowed)
                operation = methods["get"]
                responses = operation["responses"]
                self.assertEqual(set(("200", "400", "401", "403", "404",
                                      "429", "503")) - set(responses), set())
                content = responses["200"]["content"]["application/json"]["schema"]
                self.assertTrue(content["$ref"].endswith(("Envelope", "Page")))
                for error_status in ("401", "403", "404", "429", "503"):
                    error_ref = responses[error_status]["$ref"]
                    self.assertTrue(error_ref.startswith("#/components/responses/"))
        self.assertIn("ProblemDetails", self.spec["components"]["schemas"])
        self.assertIn("Meta", self.spec["components"]["schemas"])
        self.assertIn("PageMeta", self.spec["components"]["schemas"])

    def test_group_selection_is_required_in_path_only_and_never_public(self):
        self.assertEqual(self.spec["security"], [{"bearerAuth": []}])
        self.assertEqual(self.spec["info"]["version"], "1.0.0-draft.8")
        for path, methods in self.spec["paths"].items():
            self.assertTrue(path.startswith("/groups/{groupId}/"))
            for operation in methods.values():
                self.assertNotEqual(operation.get("security"), [])
                selectors = []
                for parameter in operation.get("parameters", []):
                    target = parameter.get("$ref")
                    if target:
                        component = target.rsplit("/", 1)[-1]
                        definition = self.spec["components"]["parameters"][component]
                    else:
                        definition = parameter
                    self.assertNotIn(definition["name"], ("householdId", "authDisabled"))
                    if definition["name"] == "groupId":
                        selectors.append(definition)
                self.assertEqual(len(selectors), 1)
                selector = selectors[0]
                self.assertEqual(selector["in"], "path")
                self.assertIs(selector["required"], True)
                self.assertEqual(selector["schema"]["format"], "uuid")

    def test_create_contract_is_closed_and_uses_shared_idempotency(self):
        expected = {
            "/groups/{groupId}/containers": ("CreateContainer", "ContainerEnvelope",
                                             {"label", "description", "locationId", "containerType", "size", "bodyColor",
                                              "lidColor", "storedFor", "qrStatus", "contentsStatus"}),
            "/groups/{groupId}/locations": ("CreateLocation", "LocationEnvelope",
                                            {"name", "parentId"}),
            "/groups/{groupId}/catalogue-items": ("CreateCatalogueItem", "CatalogueItemEnvelope",
                                                  {"name", "upc", "category"}),
        }
        actual = {path for path, methods in self.spec["paths"].items()
                  if "post" in methods and not path.endswith(("/placements", "/transfer", "/relocate"))}
        self.assertEqual(actual, set(expected))
        parameters = self.spec["components"]["parameters"]
        header = parameters["IdempotencyKey"]
        self.assertEqual(header["in"], "header")
        self.assertEqual(header["name"], "Idempotency-Key")
        self.assertEqual(header["schema"]["maxLength"], 64)
        self.assertFalse(header["required"])  # mandatory for offline queue per toolkit
        for path, (request_name, response_name, fields) in expected.items():
            with self.subTest(path=path):
                operation = self.spec["paths"][path]["post"]
                self.assertIn({"$ref": "#/components/parameters/IdempotencyKey"},
                              operation["parameters"])
                self.assertIn("boxtrack.inventory.add", operation["description"])
                self.assertIn("24 hours", operation["description"])
                self.assertIn("rechecking authorization", operation["description"])
                request = operation["requestBody"]
                self.assertTrue(request["required"])
                self.assertEqual(request["content"]["application/json"]["schema"]["$ref"],
                                 f"#/components/schemas/{request_name}")
                schema = self.spec["components"]["schemas"][request_name]
                self.assertIs(schema["additionalProperties"], False)
                self.assertEqual(set(schema["properties"]), fields)
                if request_name == "CreateContainer":
                    self.assertEqual(schema.get("required", []), [])
                    self.assertIn("never reuse", operation["description"])
                    self.assertNotIn("number", schema["properties"])
                else:
                    self.assertEqual(schema["required"], ["name"])
                    self.assertEqual(schema["properties"]["name"]["minLength"], 1)
                    self.assertEqual(schema["properties"]["name"]["maxLength"], 200)
                responses = operation["responses"]
                self.assertTrue({"201", "400", "401", "403", "404", "409", "429", "503"}
                                <= set(responses))
                self.assertEqual(responses["201"]["content"]["application/json"]["schema"]["$ref"],
                                 f"#/components/schemas/{response_name}")
        upc = self.spec["components"]["schemas"]["CreateCatalogueItem"]["properties"]["upc"]
        self.assertEqual(upc["oneOf"][0]["type"], "string")

    def test_versioned_updates_use_shared_preconditions_and_closed_bodies(self):
        expected = {
            "/groups/{groupId}/containers/{containerId}": ("UpdateContainerDetails", "Container",
                {"label", "description", "containerType", "size", "bodyColor", "lidColor",
                 "storedFor", "qrStatus", "contentsStatus"}),
            "/groups/{groupId}/locations/{locationId}": ("UpdateLocation", "Location", {"name"}),
            "/groups/{groupId}/catalogue-items/{itemId}": ("UpdateCatalogueItem", "CatalogueItem",
                                                         {"name", "upc", "category"}),
        }
        self.assertEqual({path for path, methods in self.spec["paths"].items() if "patch" in methods},
                         set(expected))
        components = self.spec["components"]
        header = components["parameters"]["IfMatch"]
        self.assertEqual((header["name"], header["in"], header["required"]), ("If-Match", "header", True))
        for path, (request_name, resource, fields) in expected.items():
            operation = self.spec["paths"][path]["patch"]
            self.assertIn({"$ref": "#/components/parameters/IfMatch"}, operation["parameters"])
            self.assertIn("boxtrack.inventory.update", operation["description"])
            self.assertTrue({"200", "400", "401", "403", "404", "412", "428", "429", "503"}
                            <= set(operation["responses"]))
            self.assertEqual(operation["requestBody"]["content"]["application/json"]["schema"]["$ref"],
                             f"#/components/schemas/{request_name}")
            schema = components["schemas"][request_name]
            self.assertFalse(schema["additionalProperties"])
            self.assertEqual(set(schema["properties"]), fields)
            entity = components["schemas"][resource]
            self.assertIn("version", entity["required"])
            self.assertEqual(entity["properties"]["version"]["minimum"], 1)
        self.assertEqual(components["schemas"]["UpdateCatalogueItem"]["minProperties"], 1)

    def test_stock_operations_are_distinct_and_versioned(self):
        paths = self.spec["paths"]
        components = self.spec["components"]["schemas"]
        packed = paths["/groups/{groupId}/containers/{containerId}/placements"]["post"]
        transfer = paths["/groups/{groupId}/placements/{placementId}/transfer"]["post"]
        self.assertIn("boxtrack.inventory.add", packed["description"])
        self.assertIn("boxtrack.inventory.update", transfer["description"])
        self.assertIn({"$ref": "#/components/parameters/IfMatch"}, transfer["parameters"])
        for operation in (packed, transfer):
            self.assertIn({"$ref": "#/components/parameters/IdempotencyKey"}, operation["parameters"])
        self.assertTrue({"200", "400", "401", "403", "404", "409", "412", "428", "429", "503"}
                        <= set(transfer["responses"]))
        self.assertIn("201", packed["responses"])
        self.assertFalse(components["CreatePackedPlacement"]["additionalProperties"])
        self.assertFalse(components["TransferPlacement"]["additionalProperties"])
        self.assertEqual(components["CreatePackedPlacement"]["required"], ["itemId", "quantity"])
        self.assertEqual(components["TransferPlacement"]["properties"]["quantity"]["minimum"], 1)
        self.assertEqual(len(components["TransferPlacement"]["oneOf"]), 2)
        self.assertIn("version", components["Placement"]["required"])
        self.assertEqual(components["PlacementTransferResult"]["required"], ["remaining", "destination"])

    def test_relocation_uses_version_and_retry_contract(self):
        operation = self.spec["paths"]["/groups/{groupId}/containers/{containerId}/relocate"]["post"]
        for name in ("IfMatch", "IdempotencyKey", "containerId"):
            self.assertIn({"$ref": f"#/components/parameters/{name}"}, operation["parameters"])
        self.assertIn("boxtrack.inventory.update", operation["description"])
        self.assertTrue({"200", "400", "401", "403", "404", "409", "412", "428", "429", "503"}
                        <= set(operation["responses"]))
        schemas = self.spec["components"]["schemas"]
        self.assertIn("version", schemas["Container"]["required"])
        self.assertIn("effectiveLocationId", schemas["SearchMatch"]["required"])
        self.assertEqual(schemas["RelocateContainer"]["required"], ["locationId"])
        self.assertEqual(set(schemas["RelocateContainer"]["properties"]), {"locationId"})
        self.assertFalse(schemas["RelocateContainer"]["additionalProperties"])
        self.assertEqual(operation["requestBody"]["content"]["application/json"]["schema"]["$ref"],
                         "#/components/schemas/RelocateContainer")
        self.assertEqual(operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"],
                         "#/components/schemas/ContainerEnvelope")

    def test_descriptive_containers_do_not_require_qr_or_placements(self):
        components = self.spec["components"]
        schemas = components["schemas"]
        create = schemas["CreateContainer"]
        self.assertEqual(create.get("required", []), [])
        self.assertFalse(create["additionalProperties"])
        for name in ("containerType", "size", "bodyColor", "lidColor", "storedFor",
                     "qrStatus", "contentsStatus"):
            self.assertIn(name, schemas["Container"]["required"])
            self.assertIn(name, create["properties"])
            self.assertIn(name, schemas["UpdateContainerDetails"]["properties"])
        self.assertNotIn("number", schemas["UpdateContainerDetails"]["properties"])
        self.assertNotIn("locationId", schemas["UpdateContainerDetails"]["properties"])
        operation = self.spec["paths"]["/groups/{groupId}/containers"]["get"]
        self.assertIn({"$ref": "#/components/parameters/ContainerQuery"}, operation["parameters"])
        query = components["parameters"]["ContainerQuery"]
        self.assertEqual((query["name"], query["in"], query["required"]), ("q", "query", False))

    def test_shared_retry_after_for_unavailable_and_rate_limit(self):
        responses = self.spec["components"]["responses"]
        for name in ("ServiceUnavailable", "RateLimited"):
            self.assertIn("Retry-After", responses[name]["headers"])
            self.assertIn("application/problem+json", responses[name]["content"])


if __name__ == "__main__":
    unittest.main()
