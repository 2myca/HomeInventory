"""Actual local HTTP composition, two disposable MariaDB services, no GroundCore."""
import json
import os
from pathlib import Path
import re
import unittest
from unittest.mock import patch
from uuid import UUID

import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from sqlalchemy.exc import OperationalError

from services.boxtrack_application.inventory_reads import InventoryAccessUnavailable, InventoryNotFound
from services.boxtrack_http.read_routes import PREFIX, V2_PREFIX
from services.boxtrack_local_api.app import create_local_inventory_app
from services.boxtrack_local_auth.database import make_local_auth_engine
from services.boxtrack_local_auth.http import COOKIE, PREFIX as AUTH
from services.boxtrack_local_auth.identity import bootstrap_owner
from services.boxtrack_local_auth.provision import upgrade_local_auth
from services.boxtrack_local_auth.sessions import ABSOLUTE_SECONDS, manage_owner_sessions
from services.boxtrack_persistence.database import inventory_session, make_engine
from services.boxtrack_persistence.migrate import upgrade
from services.boxtrack_persistence.container_numbers import initialize_number_sequence
from services.boxtrack_persistence.models import InventoryActivity
from sqlalchemy import select, func
from services.boxtrack_persistence.models import CatalogueItem, Container, Location, Placement

ROOT = Path(__file__).resolve().parents[1]
MODE = {"BOXTRACK_DEPLOYMENT": "home-assistant",
        "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "true",
        "BOXTRACK_LOCAL_AUTH_ENABLED": "true"}
ORIGIN = "https://boxtrack.example.test"
HEADERS = {"Origin": ORIGIN, "X-CSRF": "1"}
PASSWORD = "Fixture only inventory password"


def identifier(number):
    return UUID(f"018f0000-0000-7000-8000-{number:012d}")


GROUP, OTHER, ROOM, BOX, ITEM, PLACEMENT = (identifier(n) for n in range(1, 7))
BASE = f"{PREFIX}/groups/{GROUP}"


@unittest.skipUnless(os.getenv("BOXTRACK_LOCAL_HTTP_CI") == "1", "disposable CI only")
class LocalInventoryHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.auth = make_local_auth_engine(
            "mariadb+pymysql://boxtrack_local:ci-auth-only@127.0.0.1:55435/boxtrack_local_auth",
            environ=MODE)
        cls.inventory = make_engine(
            "mariadb+pymysql://boxtrack_inventory:ci-inventory-only@127.0.0.1:55434/boxtrack_inventory")
        cls.addClassCleanup(cls.auth.dispose)
        cls.addClassCleanup(cls.inventory.dispose)
        upgrade_local_auth(cls.auth, environ=MODE)
        upgrade(cls.inventory)
        cls.owner = bootstrap_owner(cls.auth, group_id=GROUP, username="owner",
                                    password=PASSWORD, environ=MODE)
        for group, title in ((GROUP, "Garage"), (OTHER, "Foreign secret")):
            with inventory_session(cls.inventory, authorized_group_id=group) as session:
                session.add(Location(group_id=group, id=ROOM, name=title))
                session.flush()
                session.add(Container(group_id=group, id=BOX, number=1, location_id=ROOM,
                                      label=title, description="Camping supplies",
                                      qr_status="unlabelled", contents_status="partial"))
                session.add(CatalogueItem(group_id=group, id=ITEM, name="Cable"))
                session.flush()
                session.add(Placement(group_id=group, id=PLACEMENT, item_id=ITEM,
                                      container_id=BOX, quantity=2))
        cls.app = create_local_inventory_app(cls.auth, cls.inventory, origin=ORIGIN, environ=MODE)
        local_path = ROOT / "spec/boxtrack-local-reads.openapi.json"
        cloud_path = ROOT / "spec/boxtrack-cloud-openapi.yaml"
        cls.spec = json.loads(local_path.read_text())
        cls.registry = Registry().with_resources([
            (local_path.as_uri(), Resource.from_contents(cls.spec, default_specification=DRAFT202012)),
            (cloud_path.as_uri(), Resource.from_contents(yaml.safe_load(cloud_path.read_text()),
                                                        default_specification=DRAFT202012)),
        ])
        cls.spec_uri = local_path.as_uri()
        cls.candidate_app = create_local_inventory_app(cls.auth, cls.inventory, origin=ORIGIN,
                                                        environ=MODE, enable_candidate_v2=True)
        candidate_path = ROOT / "spec/boxtrack-local-v2.openapi.json"
        quantity_path = ROOT / "spec/boxtrack-quantity-v2.schema.json"
        cls.candidate_spec = json.loads(candidate_path.read_text())
        cls.candidate_uri = candidate_path.as_uri()
        cls.candidate_registry = cls.registry.with_resources([
            (cls.candidate_uri, Resource.from_contents(cls.candidate_spec, default_specification=DRAFT202012)),
            (quantity_path.as_uri(), Resource.from_contents(json.loads(quantity_path.read_text()),
                                                            default_specification=DRAFT202012)),
        ])

    def setUp(self):
        # Each test is an independent browser scenario. The disposable
        # installation shares a real persistent login budget; reset only
        # between tests, never within a scenario or in application code.
        # Some scenarios advance the throttle clock to a synthetic future
        # timestamp; reset the entire window, not just the attempt count.
        from sqlalchemy.orm import Session
        from services.boxtrack_local_auth.models import LoginBudget
        with Session(self.auth) as session, session.begin():
            budget = session.get(LoginBudget, 1)
            self.assertIsNotNone(budget, "Migration must seed the login budget")
            budget.window_started_at = 0
            budget.attempts = 0

    def validate(self, response, path, status=200, media=None, method='get', *, candidate=False):
        self.assertEqual(response.status_code, status, response.get_data(as_text=True))
        media = media or ("application/json" if status in (200, 201) else "application/problem+json")
        self.assertEqual(response.mimetype, media)
        spec = self.candidate_spec if candidate else self.spec
        uri = self.candidate_uri if candidate else self.spec_uri
        registry = self.candidate_registry if candidate else self.registry
        contract = spec["paths"]["/groups/{groupId}" + path][method]["responses"][str(status)]
        schema = contract["content"][media]["schema"]["$ref"]
        Draft202012Validator({"$ref": uri + schema}, registry=registry,
                             format_checker=FormatChecker()).validate(response.json)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        if media == "application/problem+json" or status in (200, 201):
            request_id = response.json["meta"]["requestId"] if status in (200, 201) else response.json["requestId"]
            self.assertEqual(response.headers["X-Request-Id"], request_id)
        self.assertNotIn("Foreign secret", response.get_data(as_text=True))
        return response.json

    def test_v2_candidate_schema_validates_count_bridge_and_remains_unmounted(self):
        from services.boxtrack_application.stock_v2 import match, information
        from services.boxtrack_application.inventory_reads import InventoryReadService
        candidate = ROOT / "spec/boxtrack-local-v2.openapi.json"
        quantity = ROOT / "spec/boxtrack-quantity-v2.schema.json"
        spec = json.loads(candidate.read_text())
        registry = self.registry.with_resources([
            (candidate.as_uri(), Resource.from_contents(spec, default_specification=DRAFT202012)),
            (quantity.as_uri(), Resource.from_contents(json.loads(quantity.read_text()),
                                                        default_specification=DRAFT202012)),
        ])
        reads = InventoryReadService(self.inventory, check_access=lambda a, g: g == GROUP)
        scope = {"account_id": identifier(999), "group_id": GROUP}
        for name, data in (("SearchMatch", match(reads.placement_information(PLACEMENT, **scope))),
                           ("ItemInformation", information(reads.item_information(ITEM, **scope)))):
            Draft202012Validator({"$ref": candidate.as_uri() + "#/components/schemas/" + name},
                                 registry=registry, format_checker=FormatChecker()).validate(data)
        positive = Draft202012Validator({"$ref": candidate.as_uri() + "#/components/schemas/PositiveQuantity"},
                                        registry=registry)
        self.assertTrue(positive.is_valid({"amount": "0.000001", "unit": "g"}))
        self.assertTrue(positive.is_valid({"amount": "2147483647", "unit": "count"}))
        self.assertFalse(positive.is_valid({"amount": "0.000000", "unit": "g"}))
        self.assertFalse(positive.is_valid({"amount": "0", "unit": "count"}))
        self.assertFalse(positive.is_valid({"amount": 1, "unit": "count"}))
        from services.boxtrack_application.measured_stock_reads import CanonicalStockReadService
        canonical = CanonicalStockReadService(self.inventory, check_access=lambda a, g: g == GROUP)
        for name, data in (
            ("CatalogueItem", canonical.catalogue_items(**scope).items[0]),
            ("Placement", canonical.container_placements(BOX, **scope).items[0]),
            ("SearchMatch", canonical.placement_information(PLACEMENT, **scope)),
            ("StockViewRow", canonical.stock_view(item_id=ITEM, **scope).items[0]),
            ("StockDetailsState", canonical.stock_details(PLACEMENT, **scope)),
            ("PlacementAssetState", canonical.placement_asset(PLACEMENT, **scope)),
            ("ItemInformation", canonical.item_information(ITEM, **scope)),
        ):
            Draft202012Validator({"$ref": candidate.as_uri() + "#/components/schemas/" + name},
                                 registry=registry, format_checker=FormatChecker()).validate(data)
        self.assertFalse(any(rule.rule.startswith("/api/boxtrack/v2") for rule in self.app.url_map.iter_rules()))

    def test_opted_in_v2_route_parity_and_count_contract(self):
        # Normalize Flask variable names to the OpenAPI names without
        # assuming route declaration order. Every v1/v2 operation must match.
        def operations(prefix):
            def path(rule):
                def parameter(match):
                    first, *rest = match[1].split("_")
                    return "{" + first + "".join(part.title() for part in rest) + "}"
                return re.sub(r"<([a-z_]+)>", parameter, rule.removeprefix(prefix))
            return {(path(rule.rule), method.lower())
                    for rule in self.candidate_app.url_map.iter_rules()
                    if rule.rule.startswith(prefix) for method in rule.methods if method != "HEAD"}
        expected = {(path, method) for path, methods in self.candidate_spec["paths"].items()
                    for method in methods}
        self.assertEqual(operations(V2_PREFIX), expected)
        self.assertEqual(operations(PREFIX), expected)
        base = f"{V2_PREFIX}/groups/{GROUP}"
        browser = self.candidate_app.test_client()
        def get(suffix, template=None, status=200):
            return self.validate(browser.get(base + suffix, base_url=ORIGIN), template or suffix,
                                 status, candidate=True)
        get("/catalogue-items", status=401)
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                         json={"username": "owner", "password": PASSWORD}).status_code, 200)
        record = get(f"/placements/{PLACEMENT}", "/placements/{placementId}")["data"]
        self.assertEqual(record["placement"]["quantity"], {"amount": "2", "unit": "count"})
        self.assertEqual(record["item"]["quantityUnit"], "count")
        get("/catalogue-items")
        get(f"/containers/{BOX}/stock", "/containers/{containerId}/stock")
        get("/stock")
        get("/media")
        get("/find-artwork")
        get("/packing-continuation")
        get("/recent-views")
        get("/workspace-preferences")
        get("/production-recipes")
        get("/production-events")
        self.validate(browser.get(f"{V2_PREFIX}/groups/{OTHER}/catalogue-items", base_url=ORIGIN),
                      "/catalogue-items", 404, candidate=True)
        payload = {"name": "Not activated fixture", "quantityUnit": "g"}
        self.validate(browser.post(base + "/catalogue-items", base_url=ORIGIN, headers=HEADERS,
                                  json=payload), "/catalogue-items", 400, method="post", candidate=True)
        self.validate(browser.post(base + "/catalogue-items", base_url=ORIGIN,
                                  headers={**HEADERS, "Idempotency-Key": "v2-not-activated"},
                                  json=payload), "/catalogue-items", 503, method="post", candidate=True)
        self.assertEqual(browser.post(base + "/catalogue-items", base_url=ORIGIN,
                         headers={"Origin": ORIGIN}, json=payload).status_code, 403)
        self.assertEqual(browser.get(base + "/catalogue-items", base_url="http://boxtrack.example.test").status_code, 403)
        self.assertEqual(self.app.test_client().get(base + "/catalogue-items", base_url=ORIGIN).status_code, 404)
        legacy = self.validate(browser.get(BASE + f"/placements/{PLACEMENT}", base_url=ORIGIN),
                               "/placements/{placementId}")["data"]
        self.assertEqual(legacy["placement"]["quantity"], 2)
        self.assertNotIn("quantityUnit", legacy["item"])

    def test_marked_household_denies_cached_v1_reads_writes_and_receipts(self):
        from sqlalchemy.orm import Session
        from services.boxtrack_persistence.models import QuantityContractGate, QuantityHouseholdMode
        browser = self.app.test_client()
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                         json={"username": "owner", "password": PASSWORD}).status_code, 200)
        self.validate(browser.get(BASE + "/catalogue-items", base_url=ORIGIN), "/catalogue-items")
        path = "/catalogue-items"
        body = {"name": "Compatibility marker fixture"}
        headers = {**HEADERS, "Idempotency-Key": "quantity-admission-fixture"}
        first = self.validate(browser.post(BASE + path, base_url=ORIGIN, headers=headers, json=body),
                              path, 201, method="post")["data"]
        measured_id = None
        measured_placement = None
        try:
            with Session(self.inventory) as session, session.begin():
                session.scalar(select(QuantityContractGate.singleton).with_for_update())
                session.add(QuantityHouseholdMode(group_id=GROUP, minimum_contract=2))
            from services.boxtrack_application.measured_stock_reads import CanonicalStockReadService
            from services.boxtrack_application.stock_v2 import CanonicalStockV2Writes
            from services.boxtrack_application.recent_views import RecentViewService
            from services.boxtrack_application.packing_continuation import PackingContinuationService
            from services.boxtrack_application.workspace_preferences import WorkspacePreferenceService
            scope = {"account_id": self.owner.account_id, "group_id": GROUP}
            access = lambda a, g: a == self.owner.account_id and g == GROUP
            reads = CanonicalStockReadService(self.inventory, check_access=access)
            writes = CanonicalStockV2Writes(self.inventory, check_access=access,
                                            check_permission=lambda a, g, p: access(a, g))
            # A v2 request replays the actual pre-marker v1 receipt without
            # minting an item or changing the original stored response.
            self.assertEqual(writes.create_catalogue_item({**body, "quantityUnit": "count"},
                **scope, idempotency_key="quantity-admission-fixture"), {**first, "quantityUnit": "count"})
            self.assertTrue(reads.catalogue_items(**scope).items)
            for service in (RecentViewService, PackingContinuationService, WorkspacePreferenceService):
                self.assertIsInstance(service(self.auth, self.inventory, canonical_quantities=True).get(**scope), dict)
            denied = self.validate(browser.get(BASE + path, base_url=ORIGIN), path, 503)
            self.assertIn("upgrade required", denied["detail"])
            self.validate(browser.post(BASE + path, base_url=ORIGIN, headers=headers, json=body),
                          path, 503, method="post")
            self.validate(browser.post(BASE + path, base_url=ORIGIN,
                          headers={**HEADERS, "Idempotency-Key": "quantity-admission-new"},
                          json={"name": "Must not create"}), path, 503, method="post")
            self.validate(browser.get(f"{PREFIX}/groups/{OTHER}" + path, base_url=ORIGIN),
                          path, 404)
            v2 = self.candidate_app.test_client()
            self.assertEqual(v2.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                             json={"username": "owner", "password": PASSWORD}).status_code, 200)
            base = f"{V2_PREFIX}/groups/{GROUP}"
            def get(suffix, template=None, status=200):
                return self.validate(v2.get(base + suffix, base_url=ORIGIN), template or suffix,
                                     status, candidate=True)["data"]
            def write(suffix, template, payload, key, status=201, version=None, method="post"):
                headers = {**HEADERS, "Idempotency-Key": key} if key else dict(HEADERS)
                if version is not None:
                    headers["If-Match"] = f'"{version}"'
                result = self.validate(getattr(v2, method)(base + suffix, base_url=ORIGIN,
                    headers=headers, json=payload), template, status, method=method, candidate=True)
                return result.get("data")
            self.assertEqual(write(path, path, {**body, "quantityUnit": "count"},
                                   "quantity-admission-fixture"), {**first, "quantityUnit": "count"})
            definition = write(path, path, {"name": "V2 measured fixture", "quantityUnit": "g",
                                           "upc": "000987654"}, "v2-measured-catalogue")
            measured_id = UUID(definition["id"])
            self.assertEqual(definition["quantityUnit"], "g")
            amount = lambda value: {"amount": value, "unit": "g"}
            acquisition = f"/containers/{BOX}/placements"
            template = "/containers/{containerId}/placements"
            payload = {"itemId": str(measured_id), "quantity": amount("1.125001")}
            packed = write(acquisition, template, payload, "v2-measured-acquire")
            measured_placement = UUID(packed["id"])
            self.assertEqual(packed["quantity"], payload["quantity"])
            self.assertEqual(write(acquisition, template, payload, "v2-measured-acquire"), packed)
            # A Type read keeps every created field and adds only these (#178 phase 6a).
            self.assertEqual(get("/catalogue-items/by-barcode?q=000987654", "/catalogue-items/by-barcode")[0],
                             {**definition, "barcodes": ["000987654"], "details": [],
                              "defaultWarrantyDuration": None, "defaultWarrantyUnit": None})
            self.assertEqual(get("/stock/by-barcode?q=000987654", "/stock/by-barcode")[0]["placement"], packed)
            consume = f"/placements/{measured_placement}/consume"
            consumed = write(consume, "/placements/{placementId}/consume", {"quantity": amount("0.125001")},
                             "v2-measured-consume", status=200, version=packed["version"])
            self.assertEqual(consumed["quantity"], amount("1.000000"))
            self.assertEqual(write(consume, "/placements/{placementId}/consume", {"quantity": amount("0.125001")},
                             "v2-measured-consume", status=200, version=packed["version"]), consumed)
            self.assertEqual(get(f"/catalogue-items/{measured_id}", "/catalogue-items/{itemId}")["recordedQuantity"],
                             amount("1.000000"))
            self.assertEqual(get(f"/placements/{measured_placement}/stock-details",
                                 "/placements/{placementId}/stock-details")["quantity"], amount("1.000000"))
            self.assertEqual(get(f"/placements/{measured_placement}/asset",
                                 "/placements/{placementId}/asset")["asset"], None)
            for suffix in ("/media", "/find-artwork", "/recent-views", "/packing-continuation",
                           "/workspace-preferences", "/production-recipes", "/production-events"):
                get(suffix)
            self.validate(v2.get(BASE + path, base_url=ORIGIN), path, 503)
            self.assertEqual(v2.post(AUTH + "/logout", base_url=ORIGIN, headers=HEADERS,
                             json={}).status_code, 204)
            self.validate(v2.get(base + path, base_url=ORIGIN), path, 401, candidate=True)
        finally:
            with Session(self.inventory) as session, session.begin():
                session.scalar(select(QuantityContractGate.singleton).with_for_update())
                # Delete only this disposable measured fixture before removing
                # its marker; the measured catalogue FK prevents unsafe removal.
                from sqlalchemy import delete
                if measured_placement is not None:
                    session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP,
                        InventoryActivity.subject_id == measured_placement))
                    session.execute(delete(Placement).where(Placement.group_id == GROUP,
                        Placement.id == measured_placement))
                if measured_id is not None:
                    session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP,
                        InventoryActivity.subject_id == measured_id))
                    session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == GROUP,
                        CatalogueItem.id == measured_id))
                session.flush()
                marker = session.get(QuantityHouseholdMode, GROUP)
                if marker is not None:
                    session.delete(marker)
                # Synthetic fixture cleanup, not a runtime activation reversal.
                row = session.get(CatalogueItem, (GROUP, UUID(first["id"])))
                if row is not None:
                    session.delete(row)
        self.validate(browser.get(BASE + path, base_url=ORIGIN), path)

    def test_authenticated_reads_and_security_boundary(self):
        browser = self.app.test_client()
        get = lambda suffix, **kwargs: browser.get(BASE + suffix, base_url=ORIGIN, **kwargs)
        # Exact route parity; auth endpoints are separately documented.
        actual = {re.sub(r"<(group_id|container_id|location_id|item_id|placement_id|slot|kind|resource_id|media_id|session_id|addition_id|policy_id|recipe_id|revision|event_id|lot_id|definition_id|change_id|code|setting_key|level)>",
                         lambda m: {"group_id": "{groupId}", "container_id": "{containerId}",
                                    "location_id": "{locationId}", "item_id": "{itemId}", "placement_id": "{placementId}", "slot": "{slot}", "kind": "{kind}", "resource_id": "{resourceId}", "media_id": "{mediaId}", "session_id": "{sessionId}", "addition_id": "{additionId}", "policy_id": "{policyId}", "recipe_id": "{recipeId}", "revision": "{revision}", "event_id": "{eventId}", "lot_id": "{lotId}", "definition_id": "{definitionId}", "change_id": "{changeId}", "code": "{code}", "setting_key": "{settingKey}", "level": "{level}"}[m[1]],
                         rule.rule.removeprefix(PREFIX))
                  for rule in self.app.url_map.iter_rules() if rule.rule.startswith(PREFIX)}
        self.assertEqual(actual, set(self.spec["paths"]))
        methods = {(re.sub(r"<(group_id|container_id|location_id|item_id|placement_id|slot|kind|resource_id|media_id|session_id|addition_id|policy_id|recipe_id|revision|event_id|lot_id|definition_id|change_id|code|setting_key|level)>",
                           lambda m: {"group_id": "{groupId}", "container_id": "{containerId}",
                                      "location_id": "{locationId}", "item_id": "{itemId}", "placement_id": "{placementId}", "slot": "{slot}", "kind": "{kind}", "resource_id": "{resourceId}", "media_id": "{mediaId}", "session_id": "{sessionId}", "addition_id": "{additionId}", "policy_id": "{policyId}", "recipe_id": "{recipeId}", "revision": "{revision}", "event_id": "{eventId}", "lot_id": "{lotId}", "definition_id": "{definitionId}", "change_id": "{changeId}", "code": "{code}", "setting_key": "{settingKey}", "level": "{level}"}[m[1]],
                           rule.rule.removeprefix(PREFIX)), method.lower())
                   for rule in self.app.url_map.iter_rules() if rule.rule.startswith(PREFIX)
                   for method in rule.methods if method != "HEAD"}
        self.assertEqual(methods, {(path, method) for path, operations in self.spec["paths"].items()
                                  for method in operations})
        with patch("services.boxtrack_application.inventory_reads.inventory_session") as transaction:
            self.validate(get("/locations?page=bad", headers={"X-Account-Id": str(self.owner.account_id),
                          "Authorization": "Bearer fake"}), "/locations", 401)
            transaction.assert_not_called()
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                         json={"username": "owner", "password": PASSWORD}).status_code, 200)
        credential = browser.get_cookie(COOKIE, domain="boxtrack.example.test").value
        cases = (("/locations", "/locations", "name", "Garage"),
                 ("/containers?q=camping", "/containers", "label", "Garage"),
                 ("/catalogue-items", "/catalogue-items", "name", "Cable"),
                 (f"/containers/{BOX}/placements", "/containers/{containerId}/placements", "quantity", 2))
        for suffix, path, field, expected in cases:
            payload = self.validate(get(suffix, headers={"X-Group-Id": str(OTHER),
                                                          "X-Account-Id": str(OTHER)}), path)
            self.assertEqual(payload["data"][0][field], expected)
            self.assertEqual(payload["meta"]["totalCount"], 1)
            self.assertNotIn(credential, json.dumps(payload))
        detail = self.validate(get(f"/containers/{BOX}"), "/containers/{containerId}")
        self.assertEqual(detail["data"]["qrStatus"], "unlabelled")
        barcode = self.validate(get("/catalogue-items/by-barcode?q=000123"), "/catalogue-items/by-barcode")
        self.assertEqual(barcode["data"], [])
        for invalid in ("", "?q=", "?q=abc", "?q=123&q=123", "?q=%20123"):
            self.validate(get("/catalogue-items/by-barcode" + invalid), "/catalogue-items/by-barcode", 400)
        exact_stock = self.validate(get("/stock/by-barcode?q=000123"), "/stock/by-barcode")
        self.assertEqual(exact_stock["data"], [])
        for invalid in ("", "?q=", "?q=abc", "?q=123&q=123", "?q=%20123"):
            self.validate(get("/stock/by-barcode" + invalid), "/stock/by-barcode", 400)
        self.validate(browser.get(f"{PREFIX}/groups/{OTHER}/stock/by-barcode?q=000123", base_url=ORIGIN),
                      "/stock/by-barcode", 404)
        stock = self.validate(get(f"/containers/{BOX}/stock?pageSize=1"), "/containers/{containerId}/stock")
        self.assertEqual(stock["meta"]["totalCount"], 1)
        self.assertEqual(stock["data"][0]["placement"]["id"], str(PLACEMENT))
        self.assertEqual(stock["data"][0]["item"]["id"], str(ITEM))
        self.validate(get(f"/containers/{identifier(900)}/stock"), "/containers/{containerId}/stock", 404)
        self.validate(browser.get(f"{PREFIX}/groups/{OTHER}/containers/{BOX}/stock", base_url=ORIGIN),
                      "/containers/{containerId}/stock", 404)
        search = self.validate(get("/search?q=cable"), "/search")
        self.assertEqual(search["data"][0]["effectiveLocationId"], str(ROOM))
        for query in ("?page=0", "?pageSize=201", "?page=1&page=2", "?groupId=spoof", "?page=%C2%B2"):
            self.validate(get("/locations" + query), "/locations", 400)
        filtered = self.validate(get("/locations?q=GARAGE&pageSize=1"), "/locations")
        self.assertEqual(filtered["meta"]["totalCount"], 1)
        self.assertEqual(filtered["data"][0]["name"], "Garage")
        self.assertEqual(self.validate(get("/locations?q=%25"), "/locations")["data"], [])
        for invalid in ("?q=", "?q=%20", "?q=garage&q=garage"):
            self.validate(get("/locations" + invalid), "/locations", 400)
        self.validate(browser.get(f"{PREFIX}/groups/{OTHER}/locations?q=garage", base_url=ORIGIN),
                      "/locations", 404)
        self.validate(get("/containers?q="), "/containers", 400)
        self.validate(get("/search"), "/search", 400)
        missing = self.validate(get(f"/containers/{identifier(900)}"), "/containers/{containerId}", 404)
        with patch("services.boxtrack_application.inventory_reads.inventory_session") as transaction:
            denied = self.validate(browser.get(f"{PREFIX}/groups/{OTHER}/containers/{BOX}", base_url=ORIGIN),
                                   "/containers/{containerId}", 404)
            transaction.assert_not_called()
        self.assertEqual({k: v for k, v in missing.items() if k != "requestId"},
                         {k: v for k, v in denied.items() if k != "requestId"})
        self.validate(get("/locations", headers={"Origin": "https://other.example.test"}),
                      "/locations", 403, "application/json")
        self.assertEqual(browser.get(BASE + "/locations", base_url=ORIGIN.replace("https:", "http:"),
                         headers={"X-Forwarded-Proto": "https"}).status_code, 403)
        for method in ("HEAD", "OPTIONS", "PUT", "PATCH", "DELETE"):
            with patch("services.boxtrack_application.inventory_reads.inventory_session") as transaction:
                self.assertEqual(browser.open(BASE + "/locations", method=method, base_url=ORIGIN,
                                              headers=HEADERS).status_code, 405)
                transaction.assert_not_called()
        with patch("services.boxtrack_local_auth.sessions.Session",
                   side_effect=OperationalError("SELECT", {}, Exception("private outage"))):
            self.validate(get("/locations"), "/locations", 503)
        with patch("services.boxtrack_local_auth.identity.Session",
                   side_effect=OperationalError("SELECT", {}, Exception("private outage"))):
            self.validate(get("/locations"), "/locations", 503)
        with patch("services.boxtrack_application.inventory_reads.inventory_session",
                   side_effect=OperationalError("SELECT", {}, Exception("private outage"))):
            self.validate(get("/locations"), "/locations", 503)
        # Expiry and revocation are checked even with an existing browser cookie.
        with patch("services.boxtrack_local_auth.sessions.time", return_value=0):
            self.validate(get("/locations"), "/locations", 401)
        self.assertEqual(browser.post(AUTH + "/logout", base_url=ORIGIN, headers=HEADERS,
                                      json={}).status_code, 204)
        browser.set_cookie(COOKIE, credential, domain="boxtrack.example.test")
        self.validate(get("/locations"), "/locations", 401)
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                                      json={"username": "owner", "password": PASSWORD}).status_code, 200)
        # Disabling the account invalidates sessions rather than exposing another group.
        manage_owner_sessions(self.auth, enabled=False, environ=MODE)
        self.validate(get("/locations"), "/locations", 401)

    def test_recent_views_persist_and_do_not_mutate_inventory(self):
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        path = "/recent-views"
        def read(client=browser, status=200):
            return self.validate(client.get(BASE + path, base_url=ORIGIN), path, status)
        def record(kind, resource, status=200, headers=HEADERS, group=GROUP):
            return self.validate(browser.post(f"{PREFIX}/groups/{group}" + path,
                base_url=ORIGIN, headers=headers, json={"kind": kind, "resourceId": str(resource)}),
                path, status, method="post")
        read(status=401)
        record("container", BOX, 401)
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
            json={"username": "owner", "password": PASSWORD}).status_code, 200)
        self.assertEqual(read()["data"], {"boxes": [], "locations": [], "items": []})
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            before = session.scalar(select(func.count()).select_from(InventoryActivity).where(InventoryActivity.group_id == GROUP))
            version = session.get(Container, (GROUP, BOX)).version
            for n in range(920, 924):
                session.add(Location(group_id=GROUP, id=identifier(n), name=f"Recent fixture {n}"))
        self.assertEqual(record("container", BOX)["data"]["boxes"][0]["id"], str(BOX))
        record("catalogue", ITEM)
        from services.boxtrack_application.recent_views import RecentViewService
        canonical_recent = RecentViewService(self.auth, self.inventory, canonical_quantities=True)
        self.assertEqual(canonical_recent.get(account_id=self.owner.account_id, group_id=GROUP)["items"][0]["quantityUnit"], "count")
        self.assertNotIn("quantityUnit", read()["data"]["items"][0])
        for n in range(920, 924):
            record("location", identifier(n))
        self.assertEqual([v["id"] for v in read()["data"]["locations"]],
                         [str(identifier(n)) for n in (923, 922, 921)])
        record("location", identifier(921))
        self.assertEqual([v["id"] for v in read()["data"]["locations"]],
                         [str(identifier(n)) for n in (921, 923, 922)])
        record("unknown", BOX, 400)
        record("container", identifier(9999), 404)
        record("container", BOX, 404, group=OTHER)
        self.assertEqual(browser.post(BASE + path, base_url=ORIGIN, headers={"Origin": ORIGIN},
            json={"kind": "container", "resourceId": str(BOX)}).status_code, 403)
        self.assertEqual(browser.post(AUTH + "/logout", base_url=ORIGIN, headers=HEADERS,
            json={}).status_code, 204)
        read(status=401)
        second = self.app.test_client()
        self.assertEqual(second.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
            json={"username": "owner", "password": PASSWORD}).status_code, 200)
        self.assertEqual(read(second)["data"]["boxes"][0]["id"], str(BOX))
        artwork = "/find-artwork"
        response = second.get(BASE + artwork, base_url=ORIGIN)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        rows = self.validate(response, artwork)["data"]
        self.assertEqual({row["kind"] for row in rows}, {"item", "location"})
        self.assertEqual(next(row for row in rows if row["kind"] == "item")["id"], str(ITEM))
        self.validate(browser.get(BASE + artwork, base_url=ORIGIN), artwork, 401)
        self.validate(second.get(f"{PREFIX}/groups/{OTHER}" + artwork, base_url=ORIGIN), artwork, 404)
        self.validate(second.get(BASE + artwork + "?itemId=" + str(ITEM), base_url=ORIGIN), artwork, 400)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            from services.boxtrack_persistence.models import RecentView
            self.assertEqual(session.scalar(select(func.count()).select_from(RecentView).where(
                RecentView.group_id == GROUP, RecentView.account_id == self.owner.account_id)), 5)
            self.assertEqual(session.get(Container, (GROUP, BOX)).version, version)
            self.assertEqual(session.scalar(select(func.count()).select_from(InventoryActivity).where(
                InventoryActivity.group_id == GROUP)), before)
            # Remove disposable fixture records so other tests retain original counts.
            from sqlalchemy import delete
            session.execute(delete(RecentView).where(RecentView.group_id == GROUP))
            session.execute(delete(Location).where(Location.group_id == GROUP,
                Location.id.in_([identifier(n) for n in range(920, 924)])))

    def test_box_activity_is_scoped_and_minimized(self):
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        template = "/containers/{containerId}/activity"
        def read(box=BOX, group=GROUP, status=200, query=""):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}/containers/{box}/activity" + query,
                base_url=ORIGIN), template, status)
        read(status=401)
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
            json={"username": "owner", "password": PASSWORD}).status_code, 200)
        from services.boxtrack_application.activity import append_activity
        from sqlalchemy import delete
        ids = []
        # Separate disposable subject avoids changing existing fixture history.
        subject = identifier(950)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(Container(group_id=GROUP, id=subject, number=950, location_id=ROOM))
            session.flush()
            for kind in ("created", "move", "physical_confirm"):
                event = append_activity(session, account_id=self.owner.account_id, kind=kind,
                    subject_type="container", subject_id=subject, details={"privateFixture": "not exposed"})
                ids.append(event.id)
            event = append_activity(session, account_id=self.owner.account_id, kind="move",
                subject_type="placement", subject_id=subject, details={})
            ids.append(event.id)
        try:
            first = read(subject, query="?pageSize=2")
            self.assertEqual(first["meta"]["totalCount"], 3)
            self.assertEqual([row["kind"] for row in first["data"]], ["physical_confirm", "move"])
            self.assertTrue(all(set(row) == {"kind", "occurredAt"} for row in first["data"]))
            self.assertEqual(read(subject, query="?page=2&pageSize=2")["data"][0]["kind"], "created")
            read(subject, query="?page=0", status=400)
            read(subject, group=OTHER, status=404)
            read(identifier(9999), status=404)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP,
                    InventoryActivity.id.in_(ids)))
                session.execute(delete(Container).where(Container.group_id == GROUP, Container.id == subject))

    def test_item_activity_is_scoped_minimized_and_retains_removed_placement_events(self):
        from services.boxtrack_application.activity import append_activity
        from sqlalchemy import delete
        from uuid6 import uuid7
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        subject, unrelated, removed = (uuid7() for _ in range(3))
        template = "/catalogue-items/{itemId}/activity"
        def read(item=subject, group=GROUP, status=200, query=""):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}/catalogue-items/{item}/activity" + query,
                base_url=ORIGIN), template, status)
        read(status=401)
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
            json={"username": "owner", "password": PASSWORD}).status_code, 200)
        ids = []
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add_all([CatalogueItem(group_id=GROUP, id=subject, name="History fixture"),
                             CatalogueItem(group_id=GROUP, id=unrelated, name="Other fixture")])
            session.flush()
            for kind, subject_type, target, details in [
                ("created", "catalogueItem", subject, {}),
                ("metadata_changed", "catalogueItem", subject, {"fields": ["name"]}),
                ("contents_changed", "placement", removed, {"itemId": str(subject), "operation": "acquire"}),
                ("move", "placement", removed, {"itemId": str(subject)}),
                ("contents_changed", "placement", removed, {"itemId": str(subject), "operation": "undo_acquire"}),
                ("move", "placement", removed, {"itemId": str(unrelated)}),
                ("move", "container", removed, {"itemId": str(subject)}),
                ("contents_changed", "placement", removed, {"itemId": str(subject), "operation": "unknown"}),
            ]:
                event = append_activity(session, account_id=self.owner.account_id, kind=kind,
                    subject_type=subject_type, subject_id=target, details={**details, "privateFixture": "not exposed"})
                ids.append(event.id)
        try:
            first = read(query="?pageSize=2")
            self.assertEqual(first["meta"]["totalCount"], 5)
            self.assertEqual([row["kind"] for row in first["data"]], ["stock_addition_undone", "stock_moved"])
            self.assertTrue(all(set(row) == {"kind", "occurredAt"} for row in first["data"]))
            self.assertEqual([row["kind"] for row in read(query="?page=2&pageSize=2")["data"]], ["stock_added", "metadata_changed"])
            self.assertEqual(read(query="?page=3&pageSize=2")["data"][0]["kind"], "created")
            self.assertEqual(read(unrelated)["meta"]["totalCount"], 1)
            read(query="?page=0", status=400)
            read(group=OTHER, status=404)
            read(uuid7(), status=404)
            self.assertEqual(read()["meta"]["totalCount"], 5)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.id.in_(ids)))
                session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == GROUP, CatalogueItem.id.in_((subject, unrelated))))

    def test_workspace_preferences_persist_and_are_scoped(self):
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        path = "/workspace-preferences"
        def read(client=browser, status=200, group=GROUP):
            return self.validate(client.get(f"{PREFIX}/groups/{group}" + path,
                base_url=ORIGIN), path, status)
        def save(body, status=200, group=GROUP):
            return self.validate(browser.post(f"{PREFIX}/groups/{group}" + path,
                base_url=ORIGIN, headers=HEADERS, json=body), path, status, method="post")
        default = {"showUpcoming": True, "disabledWorkspaces": []}
        chosen = {"showUpcoming": False, "disabledWorkspaces": ["pantry"]}
        read(status=401)
        save(chosen, 401)
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
            json={"username": "owner", "password": PASSWORD}).status_code, 200)
        self.assertEqual(read()["data"], default)
        self.assertEqual(save(chosen)["data"], chosen)
        save({"showUpcoming": True, "disabledWorkspaces": ["storage"]}, 400)
        save({"showUpcoming": True, "disabledWorkspaces": ["pantry", "pantry"]}, 400)
        save({"showUpcoming": True, "disabledWorkspaces": [], "accountId": str(OTHER)}, 400)
        save(chosen, 404, group=OTHER)
        read(status=404, group=OTHER)
        self.assertEqual(browser.post(BASE + path, base_url=ORIGIN, headers={"Origin": ORIGIN},
            json=default).status_code, 403)
        self.assertEqual(browser.post(AUTH + "/logout", base_url=ORIGIN, headers=HEADERS,
            json={}).status_code, 204)
        other = self.app.test_client()
        self.assertEqual(other.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
            json={"username": "owner", "password": PASSWORD}).status_code, 200)
        self.assertEqual(read(other)["data"], chosen)

    def test_household_settings_local_contract(self):
        """The default currency (#251) on v1 and v2: one stored setting, one receipt namespace."""
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import CreationReceipt, HouseholdSettings, SettingValue
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        path, granted = "/household-settings", "services.boxtrack_local_auth.identity.OWNER_PERMISSIONS"
        version = 1
        try:
            for app, prefix, candidate in ((self.app, PREFIX, False), (self.candidate_app, V2_PREFIX, True)):
                browser = app.test_client()
                uri, registry = ((self.candidate_uri, self.candidate_registry) if candidate else (self.spec_uri, self.registry))
                accepts = Draft202012Validator({"$ref": uri + "#/components/schemas/SetHouseholdSettings"}, registry=registry).is_valid
                def read(status=200, group=GROUP, query=""):
                    return self.validate(browser.get(f"{prefix}/groups/{group}{path}{query}", base_url=ORIGIN), path, status, candidate=candidate)
                def save(body, status=200, *, expected=None, key="new", headers=HEADERS, group=GROUP, media=None, query="", valid=True):
                    self.assertEqual(accepts(body), valid, body)  # the contract and the server agree on the body
                    headers = dict(headers)
                    if key is not None:
                        headers["Idempotency-Key"] = uuid7().hex if key == "new" else key
                    if expected is not None:
                        headers["If-Match"] = expected if isinstance(expected, str) else f'"{expected}"'
                    return self.validate(browser.patch(f"{prefix}/groups/{group}{path}{query}", base_url=ORIGIN, headers=headers, json=body),
                                         path, status, media, method="patch", candidate=candidate)
                usd, eur = {"defaultCurrency": "USD"}, {"defaultCurrency": "EUR"}
                read(401)
                save(usd, 401, expected=version)
                self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                                              json={"username": "owner", "password": PASSWORD}).status_code, 200)
                start = read()["data"]
                self.assertEqual(start, {"defaultCurrency": "EUR" if candidate else "CAD", "onlineLookup": True, "canManage": True, "version": version})
                read(404, group=OTHER)
                read(400, query="?region=US")
                # Every refusal, and that none of them changed anything.
                for headers in ({"Origin": ORIGIN}, {"X-CSRF": "1"}, {**HEADERS, "Origin": "https://evil.example.test"}):
                    save(usd, 403, expected=version, headers=headers, media="application/json")
                with patch(granted, frozenset({"boxtrack.inventory.add", "boxtrack.inventory.update"})):
                    save(usd, 403, expected=version)  # add and update are not enough
                    self.assertEqual(read()["data"], {**start, "canManage": False})  # but reading needs no permission, and says so
                save(usd, 404, expected=version, group=OTHER)
                save(usd, 428)
                save(usd, 412, expected=version + 1)
                for tag in ("1", 'W/"1"', "*", '"0"', '"1","2"'):
                    save(usd, 400, expected=tag)
                save(usd, 400, expected=version, key=None)
                save(usd, 400, expected=version, key="a,b")
                save(usd, 400, expected=version, query="?region=US")
                for body in ({"defaultCurrency": "usd"}, {"defaultCurrency": "ZZZ"}, {"defaultCurrency": "BGN"}, {"defaultCurrency": None},
                             {"defaultCurrency": 840}, {}, {**usd, "region": "US"}, {**usd, "version": 9},
                             {"onlineLookup": None}, {"onlineLookup": "off"}, {"onlineLookup": 0}, {**usd, "onlineLookup": None}):
                    save(body, 400, expected=version, valid=False)
                self.assertEqual(read()["data"], start)

                key = uuid7().hex
                saved = save(usd, expected=version, key=key)["data"]
                self.assertEqual(saved, {"defaultCurrency": "USD", "onlineLookup": True, "canManage": True, "version": version + 1})
                self.assertEqual(read()["data"], saved)
                save(eur, 412, expected=version)
                self.assertEqual(save(eur, expected=version + 1)["data"], {"defaultCurrency": "EUR", "onlineLookup": True, "canManage": True, "version": version + 2})
                self.assertEqual(save(usd, expected=version, key=key)["data"], saved)  # an exact retry, after a later change
                save(eur, 409, expected=version, key=key)
                version += 2
                self.assertEqual(read()["data"], {"defaultCurrency": "EUR", "onlineLookup": True, "canManage": True, "version": version})
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                events = session.scalars(select(InventoryActivity).where(
                    InventoryActivity.group_id == GROUP, InventoryActivity.subject_type == "household")).all()
                self.assertEqual({(event.kind, event.subject_id, event.actor_id) for event in events},
                                 {("metadata_changed", GROUP, self.owner.account_id)})
                self.assertEqual(sorted((event.details["version"], event.details["previousCurrency"], event.details["defaultCurrency"])
                                        for event in events),
                                 [(2, "CAD", "USD"), (3, "USD", "EUR"), (4, "EUR", "USD"), (5, "USD", "EUR")])
            with inventory_session(self.inventory, authorized_group_id=OTHER) as session:
                self.assertIsNone(session.get(HouseholdSettings, OTHER))
        finally:  # the household is shared with the other tests
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(SettingValue).where(SettingValue.group_id == GROUP))
                session.execute(delete(HouseholdSettings).where(HouseholdSettings.group_id == GROUP))
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_type == "household"))
                session.execute(delete(CreationReceipt).where(CreationReceipt.group_id == GROUP, CreationReceipt.operation == "updateHouseholdSettings"))

    def test_settings_local_contract(self):
        """The settings registry (#274) on v1 and v2: the same values, and one receipt namespace."""
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import CreationReceipt, HouseholdSettings, SettingValue
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        path, one = "/settings", "/settings/{settingKey}/{level}"
        granted, versions = "services.boxtrack_local_auth.identity.OWNER_PERMISSIONS", {"global": 1, "household": 1}
        try:
            for app, prefix, candidate in ((self.app, PREFIX, False), (self.candidate_app, V2_PREFIX, True)):
                browser = app.test_client()
                uri, registry = ((self.candidate_uri, self.candidate_registry) if candidate else (self.spec_uri, self.registry))
                accepts = Draft202012Validator({"$ref": uri + "#/components/schemas/SetSetting"}, registry=registry).is_valid
                def read(status=200, group=GROUP, query=""):
                    return self.validate(browser.get(f"{prefix}/groups/{group}{path}{query}", base_url=ORIGIN), path, status, candidate=candidate)
                def online():
                    row, = (row for row in read()["data"]["settings"] if row["key"] == "lookup.online")
                    return row["value"], row["source"], row["locked"], [level["level"] for level in row["levels"] if level["canChange"]]
                def save(body, status=200, *, key="lookup.online", level="household", expected="current", receipt="new", headers=HEADERS,
                         group=GROUP, media=None, query="", valid=True):
                    self.assertEqual(accepts(body), valid, body)
                    headers = dict(headers)
                    if receipt is not None:
                        headers["Idempotency-Key"] = uuid7().hex if receipt == "new" else receipt
                    if expected is not None:
                        expected = versions.get(level, 1) if expected == "current" else expected
                        headers["If-Match"] = expected if isinstance(expected, str) else f'"{expected}"'
                    answer = self.validate(browser.patch(f"{prefix}/groups/{group}{path}/{key}/{level}{query}", base_url=ORIGIN, headers=headers, json=body),
                                           one, status, media, method="patch", candidate=candidate)
                    if status == 200:
                        versions[level] = max(versions[level], answer["data"]["version"])
                    return answer
                off = {"value": False}
                read(401)
                save(off, 401)
                self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                                              json={"username": "owner", "password": PASSWORD}).status_code, 200)
                start = read()["data"]
                self.assertEqual([row["key"] for row in start["settings"]], ["household.currency", "lookup.online"])
                self.assertEqual(start["settings"][1], {
                    "key": "lookup.online", "valueType": "bool", "constraints": {}, "default": True, "lockable": True, "tab": "household",
                    "group": "barcodes", "order": 20, "labelKey": "settings.lookup.online.label", "descriptionKey": "settings.lookup.online.description",
                    "value": True, "source": "default", "locked": False,
                    "levels": [{"level": level, "value": None, "locked": False, "version": versions[level], "canChange": True} for level in ("global", "household")]})
                read(404, group=OTHER)
                read(400, query="?level=global")
                # Every refusal, and that none of them changed anything.
                for headers in ({"Origin": ORIGIN}, {"X-CSRF": "1"}, {**HEADERS, "Origin": "https://evil.example.test"}):
                    save(off, 403, headers=headers, media="application/json")
                ordinary = {"boxtrack.inventory.add", "boxtrack.inventory.update"}
                for permissions, allowed in ((ordinary, []), (ordinary | {"boxtrack.household.manage"}, ["household"]),
                                             (ordinary | {"boxtrack.instance.manage"}, ["global"])):
                    with patch(granted, frozenset(permissions)):
                        self.assertEqual(online(), (True, "default", False, allowed))
                        for level in {"global", "household"} - set(allowed):
                            save(off, 403, level=level)
                save(off, 404, group=OTHER)
                save(off, 428, expected=None)
                save(off, 412, expected=versions["household"] + 1)
                for tag in ("1", 'W/"1"', "*", '"0"', '"1","2"'):
                    save(off, 400, expected=tag)
                save(off, 400, receipt=None)
                save(off, 400, query="?accountId=x")
                for key, level, field in (("lookup.offline", "household", "settingKey"), ("Lookup.online", "household", "settingKey"),
                                          ("lookup.online", "device", "level"), ("lookup.online", "user", "body")):  # it has no user level
                    self.assertEqual(save(off, 400, key=key, level=level)["errors"][0]["field"], field)
                for body, valid in (({"value": "off"}, True), ({"value": 0}, True), ({"value": False, "locked": True}, True), ({"value": []}, False),
                                    ({}, False), ({"locked": True}, False), ({**off, "locked": None}, False), ({**off, "accountId": str(GROUP)}, False)):
                    save(body, 400, valid=valid)
                self.assertEqual(read()["data"], start)

                receipt = uuid7().hex
                version = versions["household"]
                saved = save(off, receipt=receipt)["data"]
                self.assertEqual(saved, {"key": "lookup.online", "level": "household", "value": False, "locked": False, "version": version + 1})
                self.assertEqual(online(), (False, "household", False, ["global", "household"]))
                self.assertEqual(save(off, expected=version, receipt=receipt)["data"], saved)
                save({"value": True}, 409, expected=version, receipt=receipt)
                save(off, 409, level="global", expected=version, receipt=receipt)  # one receipt, one change
                # The older contract reads the same value.
                settings = "/household-settings"
                document = self.validate(browser.get(f"{prefix}/groups/{GROUP}{settings}", base_url=ORIGIN), settings, candidate=candidate)["data"]
                self.assertEqual((document["onlineLookup"], document["defaultCurrency"]), (False, "CAD"))
                # Locked for the instance, so neither contract can change it for the household, and both say why.
                save({"value": True, "locked": True}, level="global")
                self.assertEqual(online(), (True, "global", True, ["global"]))
                refused = save(off, 409)
                older = self.validate(browser.patch(f"{prefix}/groups/{GROUP}{settings}", base_url=ORIGIN, json={"onlineLookup": True}, headers={
                    **HEADERS, "Idempotency-Key": uuid7().hex, "If-Match": f'"{document["version"]}"'}), settings, 409, method="patch", candidate=candidate)
                self.assertEqual([(problem["code"], problem["reason"]) for problem in (refused, older)], [("CONFLICT", "setting_locked")] * 2)
                # Both levels say nothing again.
                save({"value": None}, level="global")
                self.assertEqual(online(), (False, "household", False, ["global", "household"]))
                save({"value": None})
                self.assertEqual(online(), (True, "default", False, ["global", "household"]))
            with inventory_session(self.inventory, authorized_group_id=OTHER) as session:
                self.assertEqual(session.scalars(select(SettingValue).where(SettingValue.group_id == OTHER)).all(), [])
        finally:  # the household is shared with the other tests
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(SettingValue))
                session.execute(delete(HouseholdSettings).where(HouseholdSettings.group_id == GROUP))
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_type == "household"))
                session.execute(delete(CreationReceipt).where(CreationReceipt.group_id == GROUP, CreationReceipt.operation.in_(("updateSetting", "updateHouseholdSettings"))))

    def test_store_names_local_contract(self):
        """Suggestions for the Store field (#272), the same on v1 and v2."""
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import AssetPurchase, IndividualAsset
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        path, marker = "/stores", "Marker-" + uuid7().hex
        item, theirs, asset = (uuid7() for _ in range(3))
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            before = session.scalar(select(func.count()).select_from(InventoryActivity).where(InventoryActivity.group_id == GROUP))
            session.add(CatalogueItem(group_id=GROUP, id=item, name="Store fixture"))
            session.flush()
            session.add(IndividualAsset(group_id=GROUP, id=asset, item_id=item))
            session.flush()
            session.add(AssetPurchase(group_id=GROUP, id=uuid7(), asset_id=asset, store="costco "))
            session.add_all([Placement(group_id=GROUP, id=uuid7(), item_id=item, quantity=1, purchase_store=store)
                             for store in ("Costco", "Costco", "50% Off_Shop", *(f"Fixture {number:02}" for number in range(55)))])
        with inventory_session(self.inventory, authorized_group_id=OTHER) as session:
            session.add(CatalogueItem(group_id=OTHER, id=theirs, name="Store fixture"))
            session.flush()
            session.add(Placement(group_id=OTHER, id=uuid7(), item_id=theirs, quantity=1, purchase_store="Foreign secret"))
        try:
            for app, prefix, candidate in ((self.app, PREFIX, False), (self.candidate_app, V2_PREFIX, True)):
                browser = app.test_client()
                def read(status=200, group=GROUP, **query):
                    return self.validate(browser.get(f"{prefix}/groups/{group}{path}", base_url=ORIGIN, query_string=query), path, status, candidate=candidate)
                read(401)
                self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                                              json={"username": "owner", "password": PASSWORD}).status_code, 200)
                top = read()["data"]
                self.assertEqual((top[0], len(top)), ({"name": "Costco", "useCount": 3}, 20))
                self.assertEqual(read(q="")["data"], top)
                self.assertEqual(read(q="  ")["data"], top)
                self.assertEqual(read(q=" OSTC ")["data"], top[:1])
                self.assertEqual([[row["name"] for row in read(q=q)["data"]] for q in ("%", "_", "foreign", "x" * 200)],
                                 [["50% Off_Shop"], ["50% Off_Shop"], [], []])
                self.assertEqual([len(read(limit=limit)["data"]) for limit in (1, 50)], [1, 50])
                for limit in ("0", "51", "-1", "", "ten", "1.5", "+5", "\u0665", "9" * 200):
                    self.assertEqual(read(400, limit=limit)["errors"][0]["field"], "limit")
                self.assertEqual(read(400, q="x" * 201)["errors"][0]["field"], "q")
                self.assertEqual(read(400, q=["a", "b"])["errors"][0]["field"], "q")
                read(400, page="1")
                read(400, group="not-a-uuid")
                read(404, group=OTHER)
                self.assertIn(browser.post(f"{prefix}/groups/{GROUP}{path}", base_url=ORIGIN, headers=HEADERS, json={}).status_code, (404, 405))
                # Neither what was typed nor what was found reaches the log or an error.
                with patch("services.boxtrack_persistence.inventory.InventoryReader.store_spellings", side_effect=RuntimeError(marker)):
                    with self.assertLogs(app.logger) as logs:
                        problem = read(500, q=marker)
                self.assertNotIn(marker, json.dumps(problem) + "".join(logs.output))
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                self.assertEqual(session.scalar(select(func.count()).select_from(InventoryActivity).where(InventoryActivity.group_id == GROUP)), before)
        finally:  # the households are shared with the other tests
            for group, fixture in ((GROUP, item), (OTHER, theirs)):
                with inventory_session(self.inventory, authorized_group_id=group) as session:
                    session.execute(delete(Placement).where(Placement.group_id == group, Placement.item_id == fixture))
                    session.execute(delete(AssetPurchase).where(AssetPurchase.group_id == group, AssetPurchase.asset_id == asset))
                    session.execute(delete(IndividualAsset).where(IndividualAsset.group_id == group, IndividualAsset.item_id == fixture))
                    session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == group, CatalogueItem.id == fixture))

    def test_barcode_lookup_local_contract(self):
        """#237 on v1 and v2: the steps, the shape of every answer, and the setting that turns providers off."""
        from random import choices
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_application.barcode_codes import is_product_code
        from services.boxtrack_application.barcode_providers import OpenFoodFacts, ProviderTimeout, Suggestion
        from services.boxtrack_persistence.models import BarcodeLookupCache, CreationReceipt, HouseholdSettings, SettingValue
        from test_barcode_lookup import FakeProvider
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        def new_code(start="4", length=13):
            body = start + "".join(choices("0123456789", k=length - len(start) - 1))
            return next(body + digit for digit in "0123456789" if is_product_code(body + digit))
        class FakeFoodFacts(FakeProvider):
            attribution = OpenFoodFacts.attribution
        first, second = FakeFoodFacts("openfoodfacts"), FakeProvider("upcitemdb")
        # Both versions in one application, as in the measured preview: they share the providers' limits.
        limit = 14  # set by the operator
        app = create_local_inventory_app(self.auth, self.inventory, origin=ORIGIN, enable_candidate_v2=True,
                                         environ={**MODE, "BOXTRACK_LOOKUP_HOUSEHOLD_LIMIT": str(limit)}, barcode_providers=(first, second))
        browser, path = app.test_client(), "/barcodes/{code}/lookup"
        def look_up(prefix, code, status=200, group=GROUP, query="", media=None):
            result = self.validate(browser.get(f"{prefix}/groups/{group}/barcodes/{code}/lookup{query}", base_url=ORIGIN),
                                   path, status, media, candidate=prefix == V2_PREFIX)
            return result["data"] if status == 200 else result
        outcomes = lambda answer: [attempt["outcome"] for attempt in answer["attempts"]]
        versions, lookups = (PREFIX, V2_PREFIX), 0
        for prefix in versions:
            look_up(prefix, new_code(), 401)
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                                      json={"username": "owner", "password": PASSWORD}).status_code, 200)
        upc, item, placement = new_code("0", 12), uuid7(), uuid7()
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(CatalogueItem(group_id=GROUP, id=item, name="Scanned"))
            session.flush()
            session.add(Placement(group_id=GROUP, id=placement, item_id=item, container_id=BOX, quantity=2))
        try:
            for prefix in versions:
                quantity = {"amount": "2", "unit": "count"} if prefix == V2_PREFIX else 2
                first.asked.clear()
                second.asked.clear()
                look_up(prefix, new_code(), 404, group=OTHER)
                for code in ("abc", "12a", "1" * 65, "%EF%BC%91", "12%0A", "%2012", "1.2", "-1"):
                    look_up(prefix, code, 400)
                look_up(prefix, new_code(), 400, query="?page=1")
                for method in ("post", "patch"):  # reading only
                    self.assertIn(getattr(browser, method)(f"{prefix}/groups/{GROUP}/barcodes/{upc}/lookup", base_url=ORIGIN, headers=HEADERS, json={}).status_code, (404, 405))
                self.assertEqual(first.asked + second.asked, [])

                # Online: a name alone, everything, and nobody. Then from the cache.
                for provider, suggestion in ((first, Suggestion("Name only")), (second, Suggestion("Ketchup", "Example", "570 g")), (second, None)):
                    first.answer = second.answer = None
                    provider.answer, code = suggestion, new_code()
                    answer = look_up(prefix, code)
                    lookups += 1
                    self.assertEqual((answer["source"], answer["cached"]), (provider.name if suggestion else "none", False))
                    self.assertEqual(answer["suggestion"], suggestion and {"name": suggestion.name, "brand": suggestion.brand, "quantity": suggestion.quantity})
                    if provider is first:
                        self.assertIn("Open Food Facts", answer["attribution"]["text"])
                        self.assertIn("ODbL", answer["attribution"]["text"])
                        self.assertEqual(answer["attribution"]["url"], "https://world.openfoodfacts.org/product/" + code)
                    else:
                        self.assertIsNone(answer["attribution"])
                    for again in versions:  # one cache for both versions
                        cached = look_up(again, code)
                        self.assertEqual({key: cached[key] for key in ("source", "suggestion", "attribution", "cached")},
                                         {**{key: answer[key] for key in ("source", "suggestion", "attribution")}, "cached": True})
                first.answer, second.answer = ProviderTimeout(), RuntimeError("private")
                with self.assertLogs("boxtrack.barcode_lookup", "WARNING") if prefix == PREFIX else self.assertNoLogs("boxtrack.barcode_lookup"):
                    self.assertEqual(outcomes(look_up(prefix, new_code()))[3:], ["timeout", "error"])
                first.answer = second.answer = None
                look_up(prefix, new_code())  # both answer again
                lookups += 2
                self.assertEqual(outcomes(look_up(prefix, "123"))[3:], ["unsupported"] * 2)

                # The household: by the other form of the code, with its stock.
                with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                    session.get(CatalogueItem, (GROUP, item)).upc = upc
                for code in (upc, "0" + upc):
                    answer = look_up(prefix, code)
                    self.assertEqual((answer["code"], answer["source"], outcomes(answer)), ("0" + upc, "household", ["hit"]))
                    self.assertEqual(([row["id"] for row in answer["household"]["types"]], answer["household"]["typeCount"]), ([str(item)], 1))
                    row, = answer["household"]["stock"]
                    self.assertEqual((row["placement"]["id"], row["placement"]["quantity"], row["container"]["id"]), (str(placement), quantity, str(BOX)))
                    self.assertEqual(answer["household"]["stockCount"], 1)

            # Off by the owner, for both versions.
            def switch(prefix, value, version):
                headers = {**HEADERS, "If-Match": f'"{version}"', "Idempotency-Key": uuid7().hex}
                return self.validate(browser.patch(f"{prefix}/groups/{GROUP}/household-settings", base_url=ORIGIN, headers=headers, json={"onlineLookup": value}),
                                     "/household-settings", method="patch", candidate=prefix == V2_PREFIX)["data"]
            self.assertEqual(switch(PREFIX, False, 1), {"defaultCurrency": "CAD", "onlineLookup": False, "canManage": True, "version": 2})
            asked = len(first.asked)
            for prefix in versions:
                self.assertEqual(outcomes(look_up(prefix, new_code()))[3:], ["disabled"] * 2)
            self.assertEqual(len(first.asked), asked)
            self.assertEqual(switch(V2_PREFIX, True, 2), {"defaultCurrency": "CAD", "onlineLookup": True, "canManage": True, "version": 3})
            # The limit is one for both versions.
            for number in range(limit - lookups):
                self.assertEqual(outcomes(look_up(versions[number % 2], new_code()))[3:], ["miss"] * 2)
            for prefix in versions:
                self.assertEqual(outcomes(look_up(prefix, new_code()))[3:], ["rate_limited"] * 2)
            # A broken database is a 503, as everywhere.
            with patch("services.boxtrack_application.barcode_lookup.BarcodeLookupService.look_up",
                       side_effect=OperationalError("private statement", {}, Exception("private host"))):
                self.assertNotIn("private", str(look_up(PREFIX, new_code(), 503)))
        finally:  # the household and the cache are shared with the other tests
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.delete(session.get(Placement, (GROUP, placement)))
                session.flush()
                session.delete(session.get(CatalogueItem, (GROUP, item)))
                session.execute(delete(BarcodeLookupCache))
                session.execute(delete(SettingValue).where(SettingValue.group_id == GROUP))
                session.execute(delete(HouseholdSettings).where(HouseholdSettings.group_id == GROUP))
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_type == "household"))
                session.execute(delete(CreationReceipt).where(CreationReceipt.group_id == GROUP, CreationReceipt.operation == "updateHouseholdSettings"))

    def test_provisioning_with_and_without_a_currency(self):
        from sqlalchemy import delete, insert
        from sqlalchemy.orm import Session
        from uuid6 import uuid7
        from services.boxtrack_application.household_settings import HouseholdSettingsService
        from services.boxtrack_local_auth.identity import AlreadyProvisioned, LocalIdentityStore
        from services.boxtrack_local_auth.models import LocalOwner
        from services.boxtrack_persistence.household_settings import HouseholdSettingsConflict, initialize_default_currency
        from services.boxtrack_persistence.models import HouseholdSettings, SettingValue
        table = LocalOwner.__table__
        def owners():
            with self.auth.connect() as connection:
                return [dict(row) for row in connection.execute(select(table)).mappings()]
        def remove():
            with Session(self.auth) as session, session.begin():
                session.execute(delete(LocalOwner))
        def stored(group):
            with inventory_session(self.inventory, authorized_group_id=group) as session:
                row = session.get(HouseholdSettings, group)
                return row and (session.scalar(select(SettingValue.value).where(
                    SettingValue.group_id == group, SettingValue.type_key == "household.currency")), row.version)
        original, = owners()
        def restore():
            remove()
            with Session(self.auth) as session, session.begin():
                session.execute(insert(table).inline().values(**original))
        self.addCleanup(restore)
        identity = LocalIdentityStore(self.auth, environ=MODE)
        settings = HouseholdSettingsService(self.inventory, check_access=identity.check_access, check_permission=identity.check_permission)
        def provision(group, currency=None, engine=self.inventory):
            return bootstrap_owner(self.auth, group_id=group, username="owner", password=PASSWORD, environ=MODE,
                                   currency=currency, inventory_engine=engine)
        plain, chosen, failed = uuid7(), uuid7(), uuid7()

        with self.assertRaises(AlreadyProvisioned):  # the existing owner wins, and nothing is stored for the new household
            provision(chosen, "USD")
        self.assertIsNone(stored(chosen))
        remove()
        for currency in ("usd", "ZZZ", ""):
            with self.assertRaises(ValueError):
                provision(chosen, currency)
        self.assertEqual((owners(), stored(chosen)), ([], None))

        # Without a currency, and without the inventory database, as before.
        owner = provision(plain, engine=None)
        scope = {"account_id": owner.account_id, "group_id": plain}
        self.assertIsNone(stored(plain))
        self.assertEqual(settings.get(**scope), {"defaultCurrency": "CAD", "onlineLookup": True, "canManage": True, "version": 1})
        remove()

        # With one. The new owner can change it, and nobody else can.
        owner = provision(chosen, "USD")
        scope = {"account_id": owner.account_id, "group_id": chosen}
        self.assertEqual(stored(chosen), ("USD", 1))
        self.assertEqual(settings.get(**scope), {"defaultCurrency": "USD", "onlineLookup": True, "canManage": True, "version": 1})
        with self.assertRaises(InventoryNotFound):
            settings.update({"defaultCurrency": "EUR"}, **{**scope, "account_id": uuid7()}, expected_version=1, idempotency_key="k")
        self.assertEqual(settings.update({"defaultCurrency": "EUR"}, **scope, expected_version=1, idempotency_key="k"),
                         {"defaultCurrency": "EUR", "onlineLookup": True, "canManage": True, "version": 2})
        remove()

        # A household that already has settings keeps them, and a refusal creates no owner.
        with self.assertRaises(HouseholdSettingsConflict):
            provision(chosen, "USD")
        self.assertEqual((owners(), stored(chosen)), ([], ("EUR", 2)))
        provision(chosen)
        self.assertEqual(stored(chosen), ("EUR", 2))
        remove()

        # No owner when the inventory database fails.
        with patch("services.boxtrack_local_auth.identity.initialize_default_currency",
                   side_effect=OperationalError("private statement", {}, Exception("private host"))):
            with self.assertRaisesRegex(InventoryAccessUnavailable, "^Inventory database unavailable$"):
                provision(failed, "USD")
        self.assertEqual((owners(), stored(failed)), ([], None))
        # When only the owner could not be saved, running it again completes it.
        with inventory_session(self.inventory, authorized_group_id=failed) as session:
            initialize_default_currency(session, "USD")
        provision(failed, "USD")
        self.assertEqual((len(owners()), stored(failed)), (1, ("USD", 1)))

    def test_packing_additions_are_persistent_and_receipt_atomic(self):
        from sqlalchemy import delete
        from services.boxtrack_persistence.models import PackingAddition, PackingContinuation
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        subject, source_id = identifier(995), identifier(996)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(CatalogueItem(group_id=GROUP, id=subject, name="Packing history fixture"))
            session.flush()
            session.add(Placement(group_id=GROUP, id=source_id, item_id=subject,
                                  location_id=ROOM, quantity=5))
        token = None
        path = "/packing-continuation"
        template = path + "/{sessionId}/additions"
        acquisition = f"/containers/{BOX}/placements"
        transfer = f"/placements/{source_id}/transfer"
        def history(status=200, client=browser, group=GROUP, suffix=""):
            return self.validate(client.get(f"{PREFIX}/groups/{group}" + path +
                f"/{token}/additions" + suffix, base_url=ORIGIN), template, status)
        def start(target, expected, client=browser):
            return self.validate(client.post(BASE + path, base_url=ORIGIN, headers=HEADERS,
                json={"containerId": str(target) if target else None, "expectedSessionId": expected}),
                path, method="post")["data"]
        def acquire(body, key, status=201):
            headers = {**HEADERS, **({"Idempotency-Key": key} if key else {})}
            return self.validate(browser.post(BASE + acquisition, base_url=ORIGIN,
                headers=headers, json=body), "/containers/{containerId}/placements", status, method="post")
        try:
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            token = start(BOX, None)["sessionId"]
            self.assertEqual(history()["data"], [])
            body = {"itemId": str(subject), "quantity": 2, "packingSessionId": token}
            acquire(body, None, 400)
            acquire({**body, "packingSessionId": str(identifier(998))}, "packing-history-stale", 409)
            first = acquire(body, "packing-history-acquire")["data"]
            self.assertEqual(acquire(body, "packing-history-acquire")["data"], first)
            move = {"containerId": str(BOX), "quantity": 3, "packingSessionId": token}
            headers = {**HEADERS, "If-Match": '"1"', "Idempotency-Key": "packing-history-transfer"}
            result = self.validate(browser.post(BASE + transfer, base_url=ORIGIN,
                headers=headers, json=move), "/placements/{placementId}/transfer", method="post")["data"]
            self.assertEqual(result["remaining"]["quantity"], 2)
            self.assertEqual(self.validate(browser.post(BASE + transfer, base_url=ORIGIN,
                headers=headers, json=move), "/placements/{placementId}/transfer", method="post")["data"], result)
            page = history(suffix="?pageSize=1")
            self.assertEqual(page["meta"]["totalCount"], 2)
            self.assertEqual(page["data"][0]["kind"], "transfer")
            self.assertEqual(page["data"][0]["quantity"], 3)
            from services.boxtrack_application.packing_continuation import PackingContinuationService
            canonical_packing = PackingContinuationService(self.auth, self.inventory, canonical_quantities=True)
            scope = {"account_id": self.owner.account_id, "group_id": GROUP}
            canonical_history = canonical_packing.additions(UUID(token), **scope, page_size=1)
            self.assertEqual(canonical_history.total_count, 2)
            self.assertEqual(canonical_history.items[0]["quantity"], {"amount": "3", "unit": "count"})
            self.assertEqual(history(suffix="?page=2&pageSize=1")["data"][0]["kind"], "acquire")
            history(404, group=OTHER)
            history(401, client=self.app.test_client())
            self.assertEqual(browser.post(AUTH + "/logout", base_url=ORIGIN, headers=HEADERS,
                json={}).status_code, 204)
            second = self.app.test_client()
            self.assertEqual(second.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            self.assertEqual(history(client=second)["meta"]["totalCount"], 2)
            addition = history(client=second)["data"][0]
            undo_path = BASE + f"/packing-additions/{addition['id']}/undo"
            undo_template = "/packing-additions/{additionId}/undo"
            undo_body = {"packingSessionId": token}
            self.validate(second.post(undo_path, base_url=ORIGIN, headers=HEADERS,
                json=undo_body), undo_template, 400, method="post")
            undo_headers = {**HEADERS, "Idempotency-Key": "packing-history-undo"}
            self.assertEqual(second.post(undo_path, base_url=ORIGIN,
                headers={"Origin": ORIGIN, "Idempotency-Key": "packing-history-undo"},
                json=undo_body).status_code, 403)
            reversed_action = self.validate(second.post(undo_path, base_url=ORIGIN,
                headers=undo_headers, json=undo_body), undo_template, method="post")["data"]
            self.assertEqual(reversed_action["additionId"], addition["id"])
            self.assertEqual(self.validate(second.post(undo_path, base_url=ORIGIN,
                headers=undo_headers, json=undo_body), undo_template, method="post")["data"], reversed_action)
            self.validate(second.post(undo_path, base_url=ORIGIN,
                headers={**HEADERS, "Idempotency-Key": "packing-history-undo-other"},
                json=undo_body), undo_template, 409, method="post")
            self.assertEqual(history(client=second)["data"][0]["undoneAt"], reversed_action["undoneAt"])
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                self.assertEqual(session.get(Placement, (GROUP, source_id)).quantity, 5)
                self.assertIsNone(session.get(Placement, (GROUP, UUID(result["destination"]["id"]))))
            start(None, token, client=second)
            self.assertEqual(self.validate(second.post(undo_path, base_url=ORIGIN,
                headers=undo_headers, json=undo_body), undo_template, method="post")["data"], reversed_action)
            history(404, client=second)
            next_token = start(BOX, None, client=second)["sessionId"]
            self.assertNotEqual(next_token, token)
            history(404, client=second)
            self.assertEqual(self.validate(second.get(BASE + path + f"/{next_token}/additions",
                base_url=ORIGIN), template)["data"], [])
            start(None, next_token, client=second)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(PackingContinuation).where(PackingContinuation.group_id == GROUP))
                session.execute(delete(PackingAddition).where(PackingAddition.group_id == GROUP,
                                                               PackingAddition.item_id == subject))
                ids = select(Placement.id).where(Placement.group_id == GROUP, Placement.item_id == subject)
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP,
                                                               InventoryActivity.subject_id.in_(ids)))
                session.execute(delete(Placement).where(Placement.group_id == GROUP, Placement.item_id == subject))
                session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == GROUP, CatalogueItem.id == subject))

    def test_cost_candidate_personal_preferences_and_recents(self):
        from sqlalchemy import delete
        from sqlalchemy.orm import Session
        from uuid6 import uuid7
        from services.boxtrack_application.recent_views import RecentViewService, CostRecentViewService
        from services.boxtrack_application.workspace_preferences import (
            WorkspacePreferenceService, CostWorkspacePreferenceService,
        )
        from services.boxtrack_application.inventory_reads import InventoryNotFound
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityContractGate, RecentView, WorkspacePreference,
        )
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        scope = {"account_id": self.owner.account_id, "group_id": GROUP}
        recent = CostRecentViewService(self.auth, self.inventory)
        prefs = CostWorkspacePreferenceService(self.auth, self.inventory)
        old_recent = RecentViewService(self.auth, self.inventory, canonical_quantities=True)
        old_prefs = WorkspacePreferenceService(self.auth, self.inventory, canonical_quantities=True)
        default = {"showUpcoming": True, "disabledWorkspaces": []}
        chosen = {"showUpcoming": False, "disabledWorkspaces": ["pantry"]}
        for service in (recent, prefs):
            with self.assertRaises(QuantityContractRequired):
                service.get(**scope)
        try:
            with Session(self.inventory) as session, session.begin():
                session.scalar(select(QuantityContractGate.singleton).with_for_update())
                session.add(CostHouseholdMode(group_id=GROUP, minimum_contract=1))
            for service in (old_recent, old_prefs):
                with self.assertRaises(QuantityContractRequired):
                    service.get(**scope)
            with _cost_candidate_session(self.inventory, authorized_group_id=GROUP) as session:
                def snapshot():
                    return (session.get(CatalogueItem, (GROUP, ITEM)).version,
                            session.get(Placement, (GROUP, PLACEMENT)).quantity,
                            session.scalar(select(func.count()).select_from(InventoryActivity).where(
                                InventoryActivity.group_id == GROUP)))
                before = snapshot()
            self.assertEqual(prefs.get(**scope), default)
            self.assertEqual(prefs.save(chosen, **scope), chosen)
            self.assertEqual(CostWorkspacePreferenceService(self.auth, self.inventory).get(**scope), chosen)
            with self.assertRaises(ValueError):
                prefs.save({"showUpcoming": True, "disabledWorkspaces": ["storage"]}, **scope)
            recorded = recent.record("catalogue", ITEM, **scope)
            self.assertEqual(recorded["items"][0]["id"], str(ITEM))
            self.assertEqual(recorded["items"][0]["quantityUnit"], "count")
            self.assertEqual(CostRecentViewService(self.auth, self.inventory).get(**scope), recorded)
            with self.assertRaises(InventoryNotFound):
                recent.record("catalogue", uuid7(), **scope)
            for service in (recent, prefs):
                with self.assertRaises(InventoryNotFound):
                    service.get(account_id=uuid7(), group_id=GROUP)
                with self.assertRaises(InventoryNotFound):
                    service.get(account_id=self.owner.account_id, group_id=OTHER)
            manage_owner_sessions(self.auth, enabled=False, environ=MODE)
            with self.assertRaises(InventoryNotFound):
                recent.record("container", BOX, **scope)
            with self.assertRaises(InventoryNotFound):
                prefs.save(default, **scope)
            manage_owner_sessions(self.auth, enabled=True, environ=MODE)
            with _cost_candidate_session(self.inventory, authorized_group_id=GROUP) as session:
                after = (session.get(CatalogueItem, (GROUP, ITEM)).version,
                         session.get(Placement, (GROUP, PLACEMENT)).quantity,
                         session.scalar(select(func.count()).select_from(InventoryActivity).where(
                             InventoryActivity.group_id == GROUP)))
                self.assertEqual(after, before)
        finally:
            manage_owner_sessions(self.auth, enabled=True, environ=MODE)
            with Session(self.inventory) as session, session.begin():
                session.scalar(select(QuantityContractGate.singleton).with_for_update())
                for model in (RecentView, WorkspacePreference):
                    session.execute(delete(model).where(model.group_id == GROUP,
                        model.account_id == self.owner.account_id))
                marker = session.get(CostHouseholdMode, GROUP)
                if marker is not None:
                    session.delete(marker)

    def test_cost_candidate_continuation_is_owner_scoped_and_nonmonetary(self):
        from sqlalchemy.orm import Session
        from uuid6 import uuid7
        from services.boxtrack_application.packing_continuation import (
            PackingContinuationService, CostPackingContinuationService,
        )
        from services.boxtrack_application.inventory_reads import InventoryNotFound
        from services.boxtrack_application.stock_quantities import StockConflict
        from services.boxtrack_persistence.database import _cost_candidate_session, QuantityContractRequired
        from services.boxtrack_persistence.models import (
            CostHouseholdMode, QuantityContractGate, PackingContinuation, PackingAddition,
        )
        from services.boxtrack_application.packing_history import record_addition
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        scope = {"account_id": self.owner.account_id, "group_id": GROUP}
        service = CostPackingContinuationService(self.auth, self.inventory)
        old = PackingContinuationService(self.auth, self.inventory, canonical_quantities=True)
        empty = {"box": None, "sessionId": None}
        previous = old.get(**scope)
        if previous["sessionId"] is not None:
            old.set(None, UUID(previous["sessionId"]), **scope)
        with self.assertRaises(QuantityContractRequired):
            service.get(**scope)
        # Reuse this disposable installation's actual local owner and lock.
        # Remove only this synthetic marker/history after the test.
        token = None
        addition_id = None
        try:
            with Session(self.inventory) as session, session.begin():
                session.scalar(select(QuantityContractGate.singleton).with_for_update())
                session.add(CostHouseholdMode(group_id=GROUP, minimum_contract=1))
            with self.assertRaises(QuantityContractRequired):
                old.get(**scope)
            self.assertEqual(service.get(**scope), empty)
            with self.assertRaises(InventoryNotFound):
                service.get(account_id=uuid7(), group_id=GROUP)
            with self.assertRaises(InventoryNotFound):
                service.get(account_id=self.owner.account_id, group_id=OTHER)
            with _cost_candidate_session(self.inventory, authorized_group_id=GROUP) as session:
                before = (session.get(Container, (GROUP, BOX)).version,
                          session.get(Placement, (GROUP, PLACEMENT)).quantity,
                          session.scalar(select(func.count()).select_from(InventoryActivity).where(
                              InventoryActivity.group_id == GROUP)))
            started = service.set(BOX, None, **scope)
            token = UUID(started["sessionId"])
            self.assertEqual(service.set(BOX, token, **scope), started)
            with self.assertRaises(StockConflict):
                service.set(None, uuid7(), **scope)
            with _cost_candidate_session(self.inventory, authorized_group_id=GROUP) as session:
                # Existing minimized packing projection deliberately excludes
                # receipt internals, regardless of the stored snapshot.
                row = record_addition(session, group_id=GROUP, account_id=self.owner.account_id,
                    session_id=token, container_id=BOX, item_id=ITEM, quantity=1,
                    kind="acquire", result={"privateFixture": "not a public field"})
                addition_id = row.id
            restarted = CostPackingContinuationService(self.auth, self.inventory)
            self.assertEqual(restarted.get(**scope), started)
            history = restarted.additions(token, **scope)
            self.assertEqual(history.total_count, 1)
            self.assertEqual(history.items[0]["quantity"], {"amount": "1", "unit": "count"})
            self.assertNotIn("privateFixture", history.items[0])
            self.assertEqual(restarted.set(None, token, **scope), empty)
            with self.assertRaises(InventoryNotFound):
                restarted.additions(token, **scope)
            with _cost_candidate_session(self.inventory, authorized_group_id=GROUP) as session:
                after = (session.get(Container, (GROUP, BOX)).version,
                         session.get(Placement, (GROUP, PLACEMENT)).quantity,
                         session.scalar(select(func.count()).select_from(InventoryActivity).where(
                             InventoryActivity.group_id == GROUP)))
                self.assertEqual(after, before)
        finally:
            with Session(self.inventory) as session, session.begin():
                session.scalar(select(QuantityContractGate.singleton).with_for_update())
                if addition_id is not None:
                    row = session.get(PackingAddition, (GROUP, addition_id))
                    if row is not None:
                        session.delete(row)
                active = session.get(PackingContinuation, (GROUP, self.owner.account_id))
                if active is not None and active.session_id == token:
                    session.delete(active)
                marker = session.get(CostHouseholdMode, GROUP)
                if marker is not None:
                    session.delete(marker)

    def test_packing_continuation_persists_without_inventory_mutation(self):
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        path = "/packing-continuation"
        def read(client=browser, status=200, group=GROUP):
            return self.validate(client.get(f"{PREFIX}/groups/{group}" + path,
                base_url=ORIGIN), path, status)
        def save(target, expected, status=200, group=GROUP, client=browser):
            return self.validate(client.post(f"{PREFIX}/groups/{group}" + path,
                base_url=ORIGIN, headers=HEADERS,
                json={"containerId": str(target) if target else None,
                      "expectedSessionId": expected}), path, status, method="post")
        empty = {"box": None, "sessionId": None}
        read(status=401)
        save(BOX, None, 401)
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
            json={"username": "owner", "password": PASSWORD}).status_code, 200)
        self.assertEqual(read()["data"], empty)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            version = session.get(Container, (GROUP, BOX)).version
            before = session.scalar(select(func.count()).select_from(InventoryActivity).where(InventoryActivity.group_id == GROUP))
        save(identifier(9999), None, 404)
        started = save(BOX, None)["data"]
        token = started["sessionId"]
        self.assertEqual(started["box"]["id"], str(BOX))
        self.assertEqual(save(BOX, token)["data"], started)
        save(None, None, 409)
        read(status=404, group=OTHER)
        save(BOX, None, 404, group=OTHER)
        self.assertEqual(browser.post(AUTH + "/logout", base_url=ORIGIN, headers=HEADERS,
            json={}).status_code, 204)
        second = self.app.test_client()
        self.assertEqual(second.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
            json={"username": "owner", "password": PASSWORD}).status_code, 200)
        self.assertEqual(read(second)["data"], started)
        self.assertEqual(save(None, token, client=second)["data"], empty)
        save(None, token, 409, client=second)
        restarted = save(BOX, None, client=second)["data"]
        self.assertNotEqual(restarted["sessionId"], token)
        save(None, token, 409, client=second)
        save(None, restarted["sessionId"], client=second)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            self.assertEqual(session.get(Container, (GROUP, BOX)).version, version)
            self.assertEqual(session.scalar(select(func.count()).select_from(InventoryActivity).where(
                InventoryActivity.group_id == GROUP)), before)

    def test_custom_location_image_is_private_versioned_and_normalized(self):
        import base64
        from io import BytesIO
        from PIL import Image
        from sqlalchemy import delete
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        subject = identifier(981)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(Location(group_id=GROUP, id=subject, name="Custom image fixture"))
        path = f"/locations/{subject}/custom-image"
        template = "/locations/{locationId}/custom-image"
        def read(status=200, group=GROUP):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}" + path, base_url=ORIGIN),
                                 template, status)
        def save(image, version, status=200, group=GROUP):
            return self.validate(browser.patch(f"{PREFIX}/groups/{group}" + path, base_url=ORIGIN,
                headers={**HEADERS, "If-Match": f'"{version}"'}, json={"image": image}),
                template, status, method="patch")
        try:
            read(401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            initial = read()["data"]
            self.assertIsNone(initial["image"])
            version = initial["version"]
            stream = BytesIO()
            Image.new("RGB", (1400, 900), "blue").save(stream, format="PNG")
            encoded = base64.b64encode(stream.getvalue()).decode("ascii")
            self.assertGreater(len(encoded), 4096)
            save("not a photo", version, 400)
            save(encoded, version, 404, OTHER)
            read(404, OTHER)
            self.assertEqual(browser.patch(BASE + path, base_url=ORIGIN,
                headers={"Origin": ORIGIN, "If-Match": f'"{version}"'},
                json={"image": encoded}).status_code, 403)
            selected = save(encoded, version)["data"]
            self.assertEqual(selected["version"], version + 1)
            with Image.open(BytesIO(base64.b64decode(selected["image"]))) as normalized:
                self.assertEqual(normalized.format, "JPEG")
                self.assertEqual(max(normalized.size), 1280)
                self.assertFalse(normalized.getexif())
            self.assertEqual(read()["data"], selected)
            save(None, version, 412)
            gallery = f"/locations/{subject}/gallery"
            chosen = self.validate(browser.patch(BASE + gallery, base_url=ORIGIN,
                headers={**HEADERS, "If-Match": f'"{version + 1}"'},
                json={"imageId": "kitchen"}), "/locations/{locationId}/gallery",
                method="patch")["data"]
            self.assertEqual(chosen["imageId"], "kitchen")
            self.assertIsNone(read()["data"]["image"])
            replaced = save(encoded, chosen["version"])["data"]
            cleared = save(None, replaced["version"])["data"]
            self.assertIsNone(cleared["image"])
            self.assertEqual(read()["data"], cleared)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_id == subject))
                session.execute(delete(Location).where(Location.group_id == GROUP, Location.id == subject))

    def test_media_library_system_relevance_and_private_upload_contract(self):
        import base64
        from io import BytesIO
        from PIL import Image
        from sqlalchemy import delete
        from services.boxtrack_persistence.models import MediaAsset, MediaLink
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        subject = identifier(994)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(CatalogueItem(group_id=GROUP, id=subject, name="Private fixture"))
        path = f"/media-links/item/{subject}"
        template = "/media-links/{kind}/{resourceId}"
        private_id = None
        try:
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            library = self.validate(browser.get(BASE + "/media?q=Garage&pageSize=200", base_url=ORIGIN), "/media")
            systems = [row for row in library["data"] if row["visibility"] == "system"]
            self.assertEqual(len(systems), 16)
            self.assertEqual(systems[0]["systemKey"], "garage")
            system = self.validate(browser.get(BASE + "/media/" + systems[0]["id"], base_url=ORIGIN),
                                   "/media/{mediaId}")["data"]
            self.assertIsNone(system["image"])
            self.assertEqual(system["systemKey"], "garage")
            bedrooms = self.validate(browser.get(BASE + "/media?q=Bedroom&pageSize=200", base_url=ORIGIN), "/media")
            self.assertIn("bedroom", bedrooms["data"][0]["systemKey"])
            stream = BytesIO()
            Image.new("RGB", (32, 32), "blue").save(stream, format="PNG")
            payload = {"action": "upload", "title": "Private fixture photo",
                       "image": base64.b64encode(stream.getvalue()).decode("ascii"),
                       "visibility": "private"}
            result = self.validate(browser.patch(BASE + path, base_url=ORIGIN,
                headers={**HEADERS, "If-Match": '"1"'}, json=payload), template, method="patch")["data"]
            private_id = UUID(result["mediaId"])
            self.assertEqual(result["version"], 1)
            gallery = self.validate(browser.get(BASE + path, base_url=ORIGIN), template)
            self.assertEqual(gallery["meta"]["totalCount"], 1)
            self.assertEqual(gallery["data"]["photos"][0]["visibility"], "private")
            legacy = self.validate(browser.get(BASE + f"/catalogue-items/{subject}/photos", base_url=ORIGIN),
                                   "/catalogue-items/{itemId}/photos")["data"]
            self.assertEqual(legacy, {"version": 1, "photos": []})
            history = self.validate(browser.get(BASE + f"/catalogue-items/{subject}/activity", base_url=ORIGIN),
                                    "/catalogue-items/{itemId}/activity")
            self.assertEqual(history["data"], [])  # private media is not ordinary history
            private = self.validate(browser.get(BASE + f"/media/{private_id}", base_url=ORIGIN),
                                    "/media/{mediaId}")["data"]
            self.assertIsNotNone(private["image"])
            self.assertIsNone(private["systemKey"])
            room_version = self.validate(browser.get(BASE + f"/locations/{ROOM}/gallery", base_url=ORIGIN),
                "/locations/{locationId}/gallery")["data"]["version"]
            self.validate(browser.patch(BASE + f"/media-links/location/{ROOM}", base_url=ORIGIN,
                headers={**HEADERS, "If-Match": f'"{room_version}"'}, json={"action": "select", "mediaId": str(private_id)}),
                template, 400, method="patch")
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(MediaLink).where(MediaLink.group_id == GROUP, MediaLink.item_id == subject))
                if private_id is not None:
                    session.execute(delete(MediaAsset).where(MediaAsset.group_id == GROUP, MediaAsset.id == private_id))
                session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == GROUP, CatalogueItem.id == subject))

    def test_shared_media_reuse_unlimited_links_and_scope(self):
        import base64
        from io import BytesIO
        from PIL import Image
        from sqlalchemy import delete
        from services.boxtrack_persistence.models import MediaAsset, MediaLink
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        item_id, room_id, box_id = (identifier(n) for n in (990, 991, 992))
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(CatalogueItem(group_id=GROUP, id=item_id, name="Shared photo fixture"))
            session.add(Location(group_id=GROUP, id=room_id, name="Shared room fixture"))
            session.add(Container(group_id=GROUP, id=box_id, number=99999, label="Shared box fixture"))
        path = "/media-links/{kind}/{resourceId}"
        def get(kind, resource, status=200, group=GROUP, query=""):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}/media-links/{kind}/{resource}" + query,
                base_url=ORIGIN), path, status)
        def change(kind, resource, body, version, status=200, group=GROUP):
            return self.validate(browser.patch(f"{PREFIX}/groups/{group}/media-links/{kind}/{resource}",
                base_url=ORIGIN, headers={**HEADERS, "If-Match": f'"{version}"'},
                json=body), path, status, method="patch")
        def library(group=GROUP, status=200):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}/media?pageSize=200", base_url=ORIGIN),
                                 "/media", status)
        def image(media_id, group=GROUP, status=200):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}/media/{media_id}", base_url=ORIGIN),
                                 "/media/{mediaId}", status)
        media_ids = []
        try:
            get("item", item_id, 401)
            library(status=401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            stream = BytesIO()
            Image.new("RGB", (1400, 900), "blue").save(stream, format="PNG")
            encoded = base64.b64encode(stream.getvalue()).decode("ascii")
            upload = {"action": "upload", "title": "Reusable fixture photo", "image": encoded}
            for version in range(1, 7):
                result = change("item", item_id, upload, version)["data"]
                media_ids.append(UUID(result["mediaId"]))
                self.assertEqual(result["version"], version + 1)
            self.assertEqual(len(set(media_ids)), 6)
            first = str(media_ids[0])
            gallery = get("item", item_id, query="?pageSize=2")
            self.assertEqual(gallery["meta"]["totalCount"], 6)
            self.assertEqual(len(gallery["data"]["photos"]), 2)
            self.assertEqual(gallery["data"]["photos"][0]["id"], first)
            self.assertNotIn("image", gallery["data"]["photos"][0])
            with Image.open(BytesIO(base64.b64decode(gallery["data"]["photos"][0]["thumbnail"]))) as thumb:
                self.assertLessEqual(max(thumb.size), 160)
            original = image(first)["data"]["image"]
            with Image.open(BytesIO(base64.b64decode(original))) as full:
                self.assertEqual(max(full.size), 1280)
            self.assertEqual(change("location", room_id, {"action": "select", "mediaId": first}, 1)["data"]["mediaId"], first)
            self.assertEqual(change("box", box_id, {"action": "attach", "mediaId": first}, 1)["data"]["mediaId"], first)
            self.assertEqual(get("location", room_id)["data"]["photos"][0]["category"], "item")
            self.assertEqual(get("box", box_id)["data"]["photos"][0]["id"], first)
            self.assertEqual(change("box", box_id, {"action": "attach", "mediaId": first}, 2)["data"]["version"], 2)
            change("item", item_id, {"action": "detach", "mediaId": first}, 6, 412)
            change("item", item_id, {"action": "detach", "mediaId": first}, 7)
            self.assertEqual(get("item", item_id)["meta"]["totalCount"], 5)
            self.assertEqual(image(first)["data"]["image"], original)
            self.assertIn(first, [entry["id"] for entry in library()["data"]])
            image(first, group=OTHER, status=404)
            library(group=OTHER, status=404)
            get("box", box_id, status=404, group=OTHER)
            change("box", box_id, {"action": "attach", "mediaId": first}, 2, 404, OTHER)
            self.assertEqual(browser.patch(BASE + f"/media-links/item/{item_id}", base_url=ORIGIN,
                headers={"Origin": ORIGIN, "If-Match": '"8"'}, json=upload).status_code, 403)
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                self.assertEqual(session.scalar(select(func.count()).select_from(MediaAsset).where(
                    MediaAsset.group_id == GROUP, MediaAsset.id.in_(media_ids))), 6)
                self.assertEqual(session.scalar(select(func.count()).select_from(MediaLink).where(
                    MediaLink.group_id == GROUP, MediaLink.media_id == media_ids[0])), 2)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(MediaLink).where(MediaLink.group_id == GROUP, MediaLink.media_id.in_(media_ids)))
                session.execute(delete(MediaAsset).where(MediaAsset.group_id == GROUP, MediaAsset.id.in_(media_ids)))
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP,
                    InventoryActivity.subject_id.in_((item_id, room_id, box_id))))
                session.execute(delete(Container).where(Container.group_id == GROUP, Container.id == box_id))
                session.execute(delete(Location).where(Location.group_id == GROUP, Location.id == room_id))
                session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == GROUP, CatalogueItem.id == item_id))

    def test_item_photos_are_private_versioned_and_independently_replaceable(self):
        import base64
        from io import BytesIO
        from PIL import Image
        from sqlalchemy import delete
        from services.boxtrack_persistence.models import ItemPhoto
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        subject = identifier(989)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(CatalogueItem(group_id=GROUP, id=subject, name="Photo fixture"))
        path = f"/catalogue-items/{subject}/photos"
        template = "/catalogue-items/{itemId}/photos"
        def read(status=200, group=GROUP):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}" + path, base_url=ORIGIN),
                                 template, status)
        def save(slot, image, version, status=200, group=GROUP):
            return self.validate(browser.patch(f"{PREFIX}/groups/{group}" + path + f"/{slot}",
                base_url=ORIGIN, headers={**HEADERS, "If-Match": f'"{version}"'},
                json={"image": image}), template + "/{slot}", status, method="patch")
        def fixture_image(color):
            stream = BytesIO()
            Image.new("RGB", (1400, 900), color).save(stream, format="PNG")
            return base64.b64encode(stream.getvalue()).decode("ascii")
        try:
            read(401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            initial = read()["data"]
            self.assertEqual(initial, {"version": 1, "photos": []})
            red, blue = fixture_image("red"), fixture_image("blue")
            save(5, red, 1, 400)
            save(1, "not an image", 1, 400)
            save(1, red, 1, 404, OTHER)
            read(404, OTHER)
            self.assertEqual(browser.patch(BASE + path + "/1", base_url=ORIGIN,
                headers={"Origin": ORIGIN, "If-Match": '"1"'}, json={"image": red}).status_code, 403)
            first = save(1, red, 1)["data"]
            self.assertEqual(first["version"], 2)
            with Image.open(BytesIO(base64.b64decode(first["photos"][0]["image"]))) as normalized:
                self.assertEqual(normalized.format, "JPEG")
                self.assertEqual(max(normalized.size), 1280)
                self.assertFalse(normalized.getexif())
            second = save(4, blue, 2)["data"]
            self.assertEqual([row["slot"] for row in second["photos"]], [1, 4])
            self.assertEqual(second["photos"][0], first["photos"][0])
            save(1, None, 2, 412)
            replaced = save(1, blue, 3)["data"]
            self.assertEqual(replaced["photos"][1], second["photos"][1])
            self.assertEqual(replaced["photos"][0]["image"], replaced["photos"][1]["image"])
            cleared = save(1, None, 4)["data"]
            self.assertEqual(cleared["photos"], [second["photos"][1]])
            self.assertEqual(read()["data"], cleared)
            info = self.validate(browser.get(BASE + f"/catalogue-items/{subject}", base_url=ORIGIN),
                                 "/catalogue-items/{itemId}")["data"]
            self.assertEqual(info["recordedQuantity"], 0)
            self.assertEqual(info["item"]["version"], 5)
            self.assertNotIn("photos", info["item"])
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(ItemPhoto).where(ItemPhoto.group_id == GROUP, ItemPhoto.item_id == subject))
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_id == subject))
                session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == GROUP, CatalogueItem.id == subject))

    def test_warranty_policy_management_contract(self):
        from sqlalchemy import delete
        from services.boxtrack_persistence.models import WarrantyPolicy
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        path = "/warranty-policies"
        body = {"name": "Fixture extension", "mode": "double", "fixedDuration": None,
                "fixedUnit": None, "capDuration": 1, "capUnit": "years", "capBasis": "additional"}
        def create(payload, status=201, headers=None):
            return self.validate(browser.post(BASE + path, base_url=ORIGIN,
                headers=headers or {**HEADERS, "Idempotency-Key": "policy-contract-fixture"}, json=payload),
                path, status, method="post")
        pid = None
        try:
            create(body, 401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            create({**body, "capBasis": None}, 400)
            saved = create(body)["data"]
            pid = UUID(saved["id"])
            self.assertEqual(saved["version"], 1)
            self.assertEqual(create(body)["data"], saved)
            create({**body, "name": "Other"}, 409)
            result = self.validate(browser.get(BASE + path + "?page=1&pageSize=1", base_url=ORIGIN), path)
            self.assertEqual(result["data"], [saved])
            self.assertEqual(self.validate(browser.get(BASE + path + "?q=EXTENSION", base_url=ORIGIN), path)["data"], [saved])
            self.assertEqual(self.validate(browser.get(BASE + path + "?q=%25", base_url=ORIGIN), path)["data"], [])
            for invalid in ("?q=", "?q=%20", "?q=x&q=y"):
                self.validate(browser.get(BASE + path + invalid, base_url=ORIGIN), path, 400)
            exact = path + "/" + str(pid)
            template = path + "/{policyId}"
            self.assertEqual(self.validate(browser.get(BASE + exact, base_url=ORIGIN), template)["data"], saved)
            self.validate(browser.get(f"{PREFIX}/groups/{OTHER}" + exact, base_url=ORIGIN), template, 404)
            self.validate(browser.get(BASE + exact + "?q=anything", base_url=ORIGIN), template, 400)
            changed = {**body, "mode": "fixed", "fixedDuration": 6, "fixedUnit": "months",
                       "capDuration": None, "capUnit": None, "capBasis": None}
            def change(version, status):
                headers = {**HEADERS}
                if version is not None:
                    headers["If-Match"] = version
                return self.validate(browser.patch(BASE + exact, base_url=ORIGIN, json=changed,
                    headers=headers), template, status, method="patch")
            change(None, 428)
            updated = change('"1"', 200)["data"]
            self.assertEqual(updated, {**saved, **changed, "version": 2})
            change('"1"', 412)
            self.assertEqual(create(body)["data"], saved)
            self.assertEqual(self.validate(browser.get(BASE + exact, base_url=ORIGIN), template)["data"], updated)
        finally:
            if pid is not None:
                from services.boxtrack_persistence.models import CreationReceipt
                with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                    session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP,
                        InventoryActivity.subject_id == pid))
                    session.execute(delete(WarrantyPolicy).where(WarrantyPolicy.group_id == GROUP, WarrantyPolicy.id == pid))
                    session.execute(delete(CreationReceipt).where(CreationReceipt.group_id == GROUP,
                        CreationReceipt.operation == "createWarrantyPolicy"))

    def test_production_recipe_and_event_contract(self):
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import (ProductionRecipe, RecipeRevision, RecipeComponent,
            ProductionEvent, ProductionInput, ProductionOutput, StockLot, CreationReceipt)
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        source, product, old_lot = uuid7(), uuid7(), uuid7()
        recipes, events = "/production-recipes", "/production-events"
        plan = {"name": "Fixture jam", "inputs": [{"itemId": str(ITEM), "quantity": 3}],
                "outputs": [{"itemId": str(product), "quantity": 10}]}
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(CatalogueItem(group_id=GROUP, id=product, name="Fixture output"))
            session.add(StockLot(group_id=GROUP, id=old_lot, item_id=ITEM))
            session.flush()
            session.add(Placement(group_id=GROUP, id=source, item_id=ITEM, quantity=5, lot_id=old_lot))
        def read(path, template=None, status=200, group=GROUP):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}" + path, base_url=ORIGIN),
                                 template or path, status)
        def write(path, body, template=None, status=201, key="production-recipe-fixture", version=None, method="post"):
            headers = dict(HEADERS)
            if key is not None:
                headers["Idempotency-Key"] = key
            if version is not None:
                headers["If-Match"] = version
            return self.validate(getattr(browser, method)(BASE + path, base_url=ORIGIN, headers=headers,
                json=body), template or path, status, method=method)
        rid = None
        try:
            read(recipes, status=401)
            write(recipes, plan, status=401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            write(recipes, plan, status=400, key=None)
            saved = write(recipes, plan)["data"]
            rid = UUID(saved["id"])
            self.assertEqual(write(recipes, plan)["data"], saved)
            write(recipes, {**plan, "name": "Other"}, status=409)
            summary = {"id": str(rid), "name": plan["name"], "version": 1}
            self.assertEqual(read(recipes + "?q=FIXTURE&pageSize=1", recipes)["data"], [summary])
            self.assertEqual(read(recipes + "?q=%25", recipes)["data"], [])
            exact, template = recipes + "/" + str(rid), recipes + "/{recipeId}"
            self.assertEqual(read(exact, template)["data"], saved)
            changed = {**plan, "name": "Revised fixture"}
            write(exact, changed, template, 428, key="revise", method="patch")
            updated = write(exact, changed, template, 200, key="revise", version='"1"', method="patch")["data"]
            self.assertEqual(updated["version"], 2)
            self.assertEqual(write(exact, changed, template, 200, key="revise", version='"1"', method="patch")["data"], updated)
            write(exact, changed, template, 412, key="other-revise", version='"1"', method="patch")
            self.assertEqual(read(exact + "/revisions/1", template + "/revisions/{revision}")["data"], saved)
            self.assertEqual(read(exact + "/revisions?pageSize=1", template + "/revisions")["meta"]["totalCount"], 2)
            read(exact + "/revisions/0", template + "/revisions/{revision}", 400)
            read(exact, template, 404, group=OTHER)
            self.assertIsNone(read("/stock-lots/" + str(old_lot) + "/producer", "/stock-lots/{lotId}/producer")["data"])
            body = {"recipe": {"id": str(rid), "version": 1},
                    "inputs": [{"placementId": str(source), "version": 1, "quantity": 3}],
                    "outputs": [{"itemId": str(product), "quantity": 10, "containerId": None,
                                 "locationId": str(ROOM), "purpose": "sale", "batchCode": "JAM",
                                 "producedOn": "2026-12-09", "expiresOn": None}]}
            write(events, body, status=400, key=None)
            write(events, body, status=400, key="make", version='"1"')
            # A valid, whitespace-padded request can exceed the old ordinary limit.
            large = browser.post(BASE + events, base_url=ORIGIN,
                headers={**HEADERS, "Idempotency-Key": "make", "Content-Type": "application/json"},
                data=json.dumps(body) + " " * 5000)
            finished = self.validate(large, events, 201, method="post")["data"]
            self.assertEqual(finished["inputs"][0]["remainingQuantity"], 2)
            self.assertEqual(write(events, body, key="make")["data"], finished)
            from services.boxtrack_application.production_events import ProductionEventService
            from services.boxtrack_application.production_recipes import ProductionRecipeService
            from services.boxtrack_application.quantity_projections import canonical_recipe_response, canonical_production_response
            scope = {"account_id": self.owner.account_id, "group_id": GROUP}
            access = lambda a, g: a == self.owner.account_id and g == GROUP
            config = dict(check_access=access, check_permission=lambda a, g, p: access(a, g),
                          canonical_quantities=True)
            candidate_recipes = ProductionRecipeService(self.inventory, **config)
            candidate_events = ProductionEventService(self.inventory, **config)
            def exact_body(value):
                return {**value, **{key: [{**line, "quantity": {"amount": str(line["quantity"]), "unit": "count"}}
                                         for line in value[key]] for key in ("inputs", "outputs")}}
            exact_recipe = candidate_recipes.create(exact_body(plan), **scope, idempotency_key="production-recipe-fixture")
            exact_event = candidate_events.complete(exact_body(body), **scope, idempotency_key="make")
            self.assertEqual(exact_recipe, canonical_recipe_response(saved))
            self.assertEqual(exact_event, canonical_production_response(finished))
            candidate = ROOT / "spec/boxtrack-local-v2.openapi.json"
            quantity = ROOT / "spec/boxtrack-quantity-v2.schema.json"
            registry = self.registry.with_resources([
                (candidate.as_uri(), Resource.from_contents(json.loads(candidate.read_text()), default_specification=DRAFT202012)),
                (quantity.as_uri(), Resource.from_contents(json.loads(quantity.read_text()), default_specification=DRAFT202012)),
            ])
            for name, value in (("ProductionRecipe", exact_recipe), ("ProductionEvent", exact_event)):
                Draft202012Validator({"$ref": candidate.as_uri() + "#/components/schemas/" + name},
                                     registry=registry, format_checker=FormatChecker()).validate(value)
            write(events, body, status=412, key="different-make")
            write(events, {**body, "outputs": [{**body["outputs"][0], "quantity": 11}]}, status=409, key="make")
            event_id, lot_id = finished["id"], finished["outputs"][0]["lotId"]
            self.assertEqual(read(events + "/" + event_id, events + "/{eventId}")["data"], finished)
            self.assertEqual(read(events + "?pageSize=1", events)["data"][0]["id"], event_id)
            self.assertEqual(read("/stock-lots/" + lot_id + "/producer", "/stock-lots/{lotId}/producer")["data"], finished)
            read("/stock-lots/" + lot_id + "/producer", "/stock-lots/{lotId}/producer", 404, group=OTHER)
            read(events + "?q=jam", events, 400)
            activity = read("/catalogue-items/" + str(product) + "/activity", "/catalogue-items/{itemId}/activity")["data"]
            self.assertEqual(activity[0]["kind"], "stock_production_output")
            oversized = browser.post(BASE + recipes, base_url=ORIGIN,
                headers={**HEADERS, "Idempotency-Key": "large", "Content-Type": "application/json"},
                data=json.dumps(plan) + " " * 262144)
            self.validate(oversized, recipes, 413, method="post")
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                scope = lambda model: model.group_id == GROUP
                output_ids = session.scalars(select(ProductionOutput.placement_id).where(scope(ProductionOutput))).all()
                event_ids = session.scalars(select(ProductionEvent.id).where(scope(ProductionEvent))).all()
                session.execute(delete(ProductionInput).where(scope(ProductionInput)))
                session.execute(delete(ProductionOutput).where(scope(ProductionOutput)))
                session.execute(delete(ProductionEvent).where(scope(ProductionEvent)))
                session.execute(delete(InventoryActivity).where(scope(InventoryActivity),
                    InventoryActivity.subject_id.in_([source, *output_ids, *event_ids] + ([rid] if rid else []))))
                session.execute(delete(Placement).where(scope(Placement), Placement.id.in_([source, *output_ids])))
                session.execute(delete(StockLot).where(scope(StockLot),
                    (StockLot.item_id == product) | (StockLot.id == old_lot)))
                session.execute(delete(RecipeComponent).where(scope(RecipeComponent)))
                session.execute(delete(RecipeRevision).where(scope(RecipeRevision)))
                session.execute(delete(ProductionRecipe).where(scope(ProductionRecipe)))
                session.execute(delete(CatalogueItem).where(scope(CatalogueItem), CatalogueItem.id == product))
                session.execute(delete(CreationReceipt).where(scope(CreationReceipt),
                    CreationReceipt.operation.in_(("createProductionRecipe", "reviseProductionRecipe", "completeProduction"))))

    def test_type_details_and_display_groups_local_contract(self):
        """Phase 6a (#178): additive reads on v1 and v2; writes and recents keep their shape."""
        from datetime import date
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_application.type_detail_rules import new_definition, value_fields
        from services.boxtrack_persistence.models import PlacementDetailValue, TypeBarcode, TypeDetailDefinition, RecentView
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        item, box, first, second = (uuid7() for _ in range(4))
        marker = "Marker-" + uuid7().hex
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add_all([CatalogueItem(group_id=GROUP, id=item, name="Detail fixture", upc="0004711"),
                             Container(group_id=GROUP, id=box, number=4711)])
            session.flush()
            session.add(TypeBarcode(group_id=GROUP, type_id=item, code="4711000", position=1))
            session.add_all([Placement(group_id=GROUP, id=pid, item_id=item, container_id=box, quantity=quantity,
                                       purpose=purpose,
                                       purchased_on=date(2021, 5, 1), purchase_store=marker) for pid, quantity, purpose in ((first, 2, None), (second, 3, "sale"))])
            session.flush()
            for position, (kind, value, fields) in enumerate((
                    ("choice_multi", ("a", "b"), {"options": [{"key": "b", "label": "Bee"}, {"key": "a", "label": "Ay"}], "splits_display": True}),
                    ("yes_no", False, {"splits_display": True}), ("number", 6, {"unit": '"', "splits_display": True}), ("choice_single", "a", {"options": [{"key": "a", "label": "Ay"}]}),
                    ("date", date(2020, 2, 29), {}), ("short_text", "Short", {}), ("long_text", marker, {}))):
                definition = new_definition(session, group_id=GROUP, type_id=item, key=kind, label=kind, kind=kind, position=position, **fields)
                for pid in (first, second):
                    session.add(PlacementDetailValue(group_id=GROUP, placement_id=pid, **value_fields(definition, value)))
        reads = {"/search?q=Detail%20fixture": "/search", f"/stock?itemId={item}": "/stock", "/stock/by-barcode?q=4711000": "/stock/by-barcode",
                 f"/containers/{box}/stock": "/containers/{containerId}/stock", f"/catalogue-items/{item}/placements": "/catalogue-items/{itemId}/placements"}
        try:
            for app, prefix, candidate in ((self.app, PREFIX, False), (self.candidate_app, V2_PREFIX, True)):
                browser, base = app.test_client(), f"{prefix}/groups/{GROUP}"
                get = lambda suffix, template: self.validate(browser.get(base + suffix, base_url=ORIGIN), template, candidate=candidate)["data"]
                self.assertEqual(browser.get(base + f"/stock?itemId={item}", base_url=ORIGIN).status_code, 401)
                self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                    json={"username": "owner", "password": PASSWORD}).status_code, 200)
                amount = (lambda n: {"amount": str(n), "unit": "count"}) if candidate else (lambda n: n)
                exact = get(f"/placements/{first}", "/placements/{placementId}")
                self.assertEqual(exact["displayGroup"]["label"], 'Detail fixture (Bee + Ay, 6")')
                self.assertEqual(exact["displayGroup"]["members"], [{"placementId": str(first), "quantity": amount(2), "purpose": None},
                                                                    {"placementId": str(second), "quantity": amount(3), "purpose": "sale"}])
                self.assertEqual((exact["displayGroup"]["memberCount"], exact["displayGroup"]["membersTruncated"]), (2, False))
                # Lists give the same record without the members; their schema is closed.
                listed = {**exact, "displayGroup": {name: exact["displayGroup"][name] for name in ("key", "label", "quantity", "byPurpose")}}
                self.assertEqual((exact["displayGroup"]["quantity"], exact["displayGroup"]["byPurpose"]),
                                 (amount(5), {"household": amount(0), "sale": amount(3), "unassigned": amount(2)}))
                sale, = get(f"/stock?itemId={item}&purpose=sale", "/stock")
                self.assertEqual(sale["match"]["displayGroup"], listed["displayGroup"])
                self.assertEqual((exact["purchasedOn"], exact["purchaseStore"]), ("2021-05-01", marker))
                self.assertEqual((exact["purpose"], sale["match"]["purpose"]), (None, "sale"))
                self.assertEqual([(d["kind"], d["value"]) for d in exact["details"]],
                                 [("choice_multi", ["a", "b"]), ("yes_no", False), ("number", "6"), ("choice_single", "a"),
                                  ("date", "2020-02-29"), ("short_text", "Short"), ("long_text", marker)])
                for suffix, template in reads.items():
                    with self.subTest(read=template, candidate=candidate):
                        rows = [row.get("match", row) for row in get(suffix, template)]
                        self.assertEqual({row["placement"]["id"] for row in rows}, {str(first), str(second)})
                        self.assertIn(listed, rows)
                        self.assertEqual({row["placement"]["id"]: row["purpose"] for row in rows}, {str(first): None, str(second): "sale"})
                types = [get(f"/catalogue-items/{item}", "/catalogue-items/{itemId}")["item"],
                         *get("/catalogue-items/by-barcode?q=4711000", "/catalogue-items/by-barcode"), *get("/catalogue-items?q=Detail", "/catalogue-items")]
                for record in types:
                    self.assertEqual((record["upc"], record["barcodes"], len(record["details"])), ("0004711", ["0004711", "4711000"], 7))
                    self.assertEqual((record["defaultWarrantyDuration"], record["defaultWarrantyUnit"]), (None, None))
                # Contents polling notices a changed detail.
                stock = f"/containers/{box}/stock"
                etag = browser.get(base + stock, base_url=ORIGIN).headers["ETag"]
                self.assertEqual(browser.get(base + stock, base_url=ORIGIN, headers={"If-None-Match": etag}).status_code, 304)
                with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                    session.get(Placement, (GROUP, first)).purchased_on = date(2021, 5, 2 if candidate else 3)
                self.assertEqual(browser.get(base + stock, base_url=ORIGIN, headers={"If-None-Match": etag}).status_code, 200)
                with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                    session.get(Placement, (GROUP, first)).purchased_on = date(2021, 5, 1)
                # Recents, plain placements and history never carry details.
                seen = browser.post(base + "/recent-views", base_url=ORIGIN, headers=HEADERS, json={"kind": "catalogue", "resourceId": str(item)})
                self.assertIn(seen.status_code, (200, 201), seen.get_data(as_text=True))
                recent = get("/recent-views", "/recent-views")
                self.assertFalse({"barcodes", "details"} & set(recent["items"][0]))
                for body in (recent, get(f"/containers/{box}/placements", "/containers/{containerId}/placements"),
                             get(f"/catalogue-items/{item}/activity", "/catalogue-items/{itemId}/activity")):
                    self.assertNotIn(marker, json.dumps(body))
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                scoped = lambda model, column, *ids: session.execute(delete(model).where(model.group_id == GROUP, column.in_(ids)))
                scoped(RecentView, RecentView.resource_id, item)
                scoped(PlacementDetailValue, PlacementDetailValue.placement_id, first, second)
                scoped(Placement, Placement.id, first, second)
                scoped(TypeDetailDefinition, TypeDetailDefinition.type_id, item)
                scoped(CatalogueItem, CatalogueItem.id, item)
                scoped(Container, Container.id, box)

    def test_type_detail_writes_local_contract(self):
        """Phase 6b (#178) on v1 and v2: details, barcodes, Item details with Undo, and group members."""
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import CreationReceipt, PlacementDetailValue, SegmentDetailChange, TypeBarcode, TypeDetailDefinition
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        item, box, marker = uuid7(), uuid7(), "Marker-" + uuid7().hex
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add_all([CatalogueItem(group_id=GROUP, id=item, name="Write fixture", upc="0004712"), Container(group_id=GROUP, id=box, number=4712)])
        ITEM_, DETAIL, CODES = "/catalogue-items/{itemId}/details", "/catalogue-items/{itemId}/details/{definitionId}", "/catalogue-items/{itemId}/barcodes"
        SEGMENT, UNDO, MEMBERS = "/placements/{placementId}/details", "/detail-changes/{changeId}/undo", "/placements/{placementId}/group-members"
        operations = {"createPackedPlacement", "createTypeDetail", "updateTypeDetail", "changeTypeBarcodes", "setSegmentDetails", "undoSegmentDetails"}
        try:
            for app, prefix, candidate in ((self.app, PREFIX, False), (self.candidate_app, V2_PREFIX, True)):
                browser, base = app.test_client(), f"{prefix}/groups/{GROUP}"
                spec, uri, registry = ((self.candidate_spec, self.candidate_uri, self.candidate_registry) if candidate
                                       else (self.spec, self.spec_uri, self.registry))
                amount = (lambda n: {"amount": str(n), "unit": "count"}) if candidate else (lambda n: n)
                def request(method, template, body=None, status=200, *, ids=(), version=None, key="new", query="", headers=HEADERS, valid=True, raw=None, group=GROUP):
                    path, headers = template, dict(headers)
                    for value in ids:
                        path = re.sub(r"\{\w+\}", str(value), path, count=1)
                    if method == "get":
                        response = browser.get(f"{prefix}/groups/{group}" + path + query, base_url=ORIGIN)
                    else:
                        if key is not None:
                            headers["Idempotency-Key"] = uuid7().hex if key == "new" else key
                        if version is not None:
                            headers["If-Match"] = f'"{version}"'
                        schema = spec["paths"]["/groups/{groupId}" + template][method]["requestBody"]["content"]["application/json"]["schema"]["$ref"]
                        accepted = Draft202012Validator({"$ref": uri + schema}, registry=registry, format_checker=FormatChecker()).is_valid(body)
                        self.assertEqual(accepted, valid, body)  # the contract and the server agree on the body
                        response = getattr(browser, method)(f"{prefix}/groups/{group}" + path + query, base_url=ORIGIN, headers=headers,
                                                            **({"data": raw, "content_type": "application/json"} if raw is not None else {"json": body}))
                    result = self.validate(response, template, status, method=method, candidate=candidate)
                    if status == 409:
                        return result.get("reason")
                    return result["data"] if status in (200, 201) else result
                name = "v2" if candidate else "v1"
                kind = {"key": f"length_{name}", "label": "Length", "kind": "number", "unit": "'", "splitsDisplay": True}
                request("post", ITEM_, kind, 401, ids=(item,))
                request("get", CODES, status=401, ids=(item,))
                self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS, json={"username": "owner", "password": PASSWORD}).status_code, 200)
                for blocked in ({"Origin": ORIGIN}, {"X-CSRF": "1"}, {"Origin": "https://evil.example.com", "X-CSRF": "1"}):
                    self.assertEqual(browser.post(base + f"/catalogue-items/{item}/details", base_url=ORIGIN, headers=blocked, json=kind).status_code, 403)
                # Definitions.
                length = request("post", ITEM_, kind, 201, ids=(item,), key=name + "-create")
                self.assertEqual(request("post", ITEM_, kind, 201, ids=(item,), key=name + "-create"), length)
                self.assertIsNone(request("post", ITEM_, {**kind, "label": "Other"}, 409, ids=(item,), key=name + "-create"))
                self.assertEqual(request("post", ITEM_, kind, 409, ids=(item,)), "detail_key_used")
                request("post", ITEM_, kind, 400, ids=(item,), key=None)
                request("post", ITEM_, {**kind, "kind": "colour"}, 400, ids=(item,), valid=False)
                request("post", ITEM_, kind, 404, ids=(uuid7(),))
                request("post", ITEM_, kind, 404, ids=(item,), group=OTHER)
                # 50 options with long labels are far over the ordinary 4096 bytes.
                many = [{"key": f"o{n}", "label": f"{n} " + "\u00e9" * 96} for n in range(50)]
                colour = request("post", ITEM_, {"key": f"colour_{name}", "label": "Colour", "kind": "choice_single", "options": many}, 201, ids=(item,))
                note = request("post", ITEM_, {"key": f"note_{name}", "label": "Note", "kind": "long_text"}, 201, ids=(item,))
                ids = (item, length["id"])
                edited = request("patch", DETAIL, {"label": "Size", "position": 7}, ids=ids, version=1, key=name + "-edit")
                self.assertEqual((edited["label"], edited["position"], edited["version"], edited["archived"]), ("Size", 7, 2, False))
                self.assertEqual(request("patch", DETAIL, {"label": "Size", "position": 7}, ids=ids, version=1, key=name + "-edit"), edited)
                request("patch", DETAIL, {"label": "X"}, 428, ids=ids)
                request("patch", DETAIL, {"label": "X"}, 412, ids=ids, version=1)
                request("patch", DETAIL, {"label": "X"}, 400, ids=ids, version=2, key=None)
                request("patch", DETAIL, {"kind": "date"}, 400, ids=ids, version=2, valid=False)
                request("patch", DETAIL, {}, 400, ids=ids, version=2, valid=False)
                request("patch", DETAIL, {"label": "X"}, 404, ids=(uuid7(), length["id"]), version=2)
                self.assertTrue(request("patch", DETAIL, {"archived": True}, ids=ids, version=2)["archived"])
                listed = request("get", ITEM_, ids=(item,), query="?pageSize=200")
                self.assertEqual([d["archived"] for d in listed if d["id"] == length["id"]], [True])
                self.assertEqual(len(request("get", ITEM_, ids=(item,), query="?page=1&pageSize=1")), 1)
                request("get", ITEM_, status=400, ids=(item,), query="?archived=true")
                request("get", ITEM_, status=404, ids=(uuid7(),))
                self.assertFalse(request("patch", DETAIL, {"archived": False}, ids=ids, version=3)["archived"])
                # Item details: some units, a retry, Undo.
                placed = browser.post(base + f"/containers/{box}/placements", base_url=ORIGIN, headers={**HEADERS, "Idempotency-Key": uuid7().hex},
                                      json={"itemId": str(item), "quantity": amount(5)})
                self.assertEqual(placed.status_code, 201, placed.get_data(as_text=True))
                source = placed.json["data"]["id"]
                values = {"details": [{"definitionId": length["id"], "value": "3.5"}, {"definitionId": colour["id"], "value": "o7"}, {"definitionId": note["id"], "value": marker + "\u4e2d" * 1900}],
                          "purchasedOn": "2021-05-01", "purchaseStore": marker}
                split = request("patch", SEGMENT, {**values, "quantity": amount(2)}, ids=(source,), version=1, key=name + "-split")
                part = split["created"]["placementId"]
                self.assertEqual((split["source"], split["created"]["quantity"]), ({"placementId": source, "version": 2, "quantity": amount(3)}, amount(2)))
                self.assertEqual(request("patch", SEGMENT, {**values, "quantity": amount(2)}, ids=(source,), version=1, key=name + "-split"), split)
                exact = request("get", "/placements/{placementId}", ids=(part,))
                self.assertEqual((exact["purchasedOn"], exact["purchaseStore"], exact["displayGroup"]["label"]), ("2021-05-01", marker, "Write fixture (3.5')"))
                self.assertEqual({d["definitionId"]: d["value"] for d in exact["details"]}, {d["definitionId"]: d["value"] for d in values["details"]})
                clear = {"purchaseStore": None}
                self.assertEqual(request("patch", SEGMENT, {**clear, "quantity": amount(3)}, ids=(source,), version=2)["created"], None)
                self.assertEqual(request("patch", SEGMENT, {**clear, "quantity": amount(1)}, 409, ids=(source,), version=3), "no_change")
                self.assertIsNone(request("patch", SEGMENT, {**clear, "quantity": amount(9)}, 409, ids=(source,), version=3))
                self.assertIsNone(request("patch", SEGMENT, clear, 409, ids=(source,), version=3, key=name + "-split"))  # another request's key
                request("patch", SEGMENT, clear, 428, ids=(source,))
                request("patch", SEGMENT, clear, 412, ids=(source,), version=2)
                request("patch", SEGMENT, clear, 400, ids=(source,), version=3, key=None)
                request("patch", SEGMENT, {**clear, "quantity": 0}, 400, ids=(source,), version=3, valid=False)
                request("patch", SEGMENT, {"details": [{"definitionId": length["id"], "value": 3}]}, 400, ids=(source,), version=3, valid=False)
                request("patch", SEGMENT, {"details": [{"definitionId": str(uuid7()), "value": None}]}, 404, ids=(source,), version=3)
                request("patch", SEGMENT, clear, 404, ids=(uuid7(),), version=1)
                request("patch", SEGMENT, clear, 404, ids=(PLACEMENT,), version=1, group=OTHER)
                request("patch", SEGMENT, clear, 413, ids=(source,), version=3, raw=json.dumps({"purchaseStore": "x" * 262144}).encode())
                duplicate = b'{"purchaseStore": null, "purchaseStore": "x"}'
                request("patch", SEGMENT, clear, 400, ids=(source,), version=3, raw=duplicate)
                change = request("patch", SEGMENT, clear, ids=(part,), version=split["created"]["version"])
                self.assertIsNone(request("post", UNDO, {}, 409, ids=(split["changeId"],)))  # the part changed since
                undone = request("post", UNDO, {}, ids=(change["changeId"],), key=name + "-undo")
                self.assertEqual((undone["changeId"], undone["source"]["placementId"], undone["source"]["quantity"]), (change["changeId"], part, amount(2)))
                self.assertEqual(request("post", UNDO, {}, ids=(change["changeId"],), key=name + "-undo"), undone)
                self.assertIsNone(request("post", UNDO, {}, 409, ids=(change["changeId"],)))
                request("post", UNDO, {}, 404, ids=(uuid7(),))
                request("post", UNDO, {}, 400, ids=(change["changeId"],), key=None)
                request("post", UNDO, {"quantity": 1}, 400, ids=(change["changeId"],), valid=False)
                self.assertEqual(request("get", "/placements/{placementId}", ids=(part,))["purchaseStore"], marker)
                # Members of the group that the part and another equal split show as.
                again = request("patch", SEGMENT, {"details": values["details"][:1], "quantity": amount(1)}, ids=(source,), version=3)["created"]
                third = again["placementId"]
                rows = [{"placementId": part, "quantity": amount(2), "purpose": None, "version": undone["source"]["version"]},
                        {"placementId": third, "quantity": amount(1), "purpose": None, "version": again["version"]}]
                self.assertEqual(request("get", MEMBERS, ids=(third,)), rows)
                self.assertEqual([request("get", MEMBERS, ids=(part,), query=f"?page={n}&pageSize=1") for n in (1, 2, 3)], [rows[:1], rows[1:], []])
                request("get", MEMBERS, status=400, ids=(part,), query="?pageSize=201")
                request("get", MEMBERS, status=404, ids=(uuid7(),))
                # Barcodes and upc.
                current = request("get", CODES, ids=(item,))
                first = current["barcodes"][0]
                added = request("patch", CODES, {"action": "add", "code": "00" + name[1]}, ids=(item,), version=current["version"], key=name + "-code")
                self.assertEqual(added, {"itemId": str(item), "version": current["version"] + 1, "barcodeCount": 2})
                self.assertEqual(request("patch", CODES, {"action": "add", "code": "00" + name[1]}, ids=(item,), version=current["version"], key=name + "-code"), added)
                self.assertEqual(request("patch", CODES, {"action": "add", "code": first}, 409, ids=(item,), version=added["version"]), "barcode_used")
                request("patch", CODES, {"action": "add", "code": "12 "}, 400, ids=(item,), version=added["version"], valid=False)
                request("patch", CODES, {"action": "add", "code": "5"}, 412, ids=(item,), version=current["version"])
                request("patch", CODES, {"action": "add", "code": "5"}, 428, ids=(item,))
                request("patch", CODES, {"action": "reorder", "barcodes": [first]}, 400, ids=(item,), version=added["version"])
                request("patch", CODES, {"action": "reorder", "barcodes": ["00" + name[1], first]}, ids=(item,), version=added["version"])
                record = request("get", "/catalogue-items/{itemId}", ids=(item,))["item"]
                self.assertEqual((record["upc"], record["barcodes"]), ("00" + name[1], ["00" + name[1], first]))
                cleared = browser.patch(base + f"/catalogue-items/{item}", base_url=ORIGIN, headers={**HEADERS, "If-Match": f'"{record["version"]}"'}, json={"upc": None})
                self.assertEqual((cleared.status_code, cleared.json["data"]["upc"]), (200, first))
                self.assertEqual(request("get", CODES, ids=(item,)), {"itemId": str(item), "version": record["version"] + 1, "barcodes": [first]})
                # History gives the number of units, never a value; 24 hours later Undo is an ordinary conflict.
                history = request("get", "/catalogue-items/{itemId}/activity", ids=(item,), query="?pageSize=200")
                self.assertEqual([row["quantity"] for row in history if row["kind"] == "details_change_undone"][0], amount(2))
                self.assertEqual([row["quantity"] for row in history if row["kind"] == "details_changed"][:4], [amount(1), amount(2), amount(3), amount(2)])
                self.assertEqual({tuple(row) for row in history if not row["kind"].startswith("details_")}, {("kind", "occurredAt")})
                late = request("patch", SEGMENT, {"purchaseStore": "Late"}, ids=(third,), version=again["version"])
                from services.boxtrack_application import detail_writes
                with patch.object(detail_writes, "_now_ms", lambda now=detail_writes._now_ms() + 24 * 60 * 60 * 1000: now):
                    self.assertIsNone(request("post", UNDO, {}, 409, ids=(late["changeId"],)))
                self.assertIsNone(request("post", UNDO, {}, 409, ids=(late["changeId"],)))  # erased by that attempt
                # The other limits stay as they were, and history carries no value.
                too_long = browser.patch(base + f"/catalogue-items/{item}/barcodes", base_url=ORIGIN, headers={**HEADERS, "If-Match": '"1"', "Idempotency-Key": "x"},
                                         json={"action": "reorder", "barcodes": ["1" * 64] * 80})
                self.assertEqual(too_long.status_code, 413)
                for template, path in (("/catalogue-items/{itemId}/activity", (item,)), ("/recent-views", ())):
                    self.assertNotIn(marker, json.dumps(request("get", template, ids=path)))
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                events = [row.details for row in session.scalars(select(InventoryActivity).where(InventoryActivity.group_id == GROUP))]
                receipts = [row.response for row in session.scalars(select(CreationReceipt).where(CreationReceipt.group_id == GROUP))]
            self.assertNotIn(marker, json.dumps([events, receipts]))
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                scoped = lambda model, column, ids: session.execute(delete(model).where(model.group_id == GROUP, column.in_(ids)))
                placements = session.scalars(select(Placement.id).where(Placement.group_id == GROUP, Placement.item_id == item)).all()
                scoped(CreationReceipt, CreationReceipt.operation, operations)
                scoped(InventoryActivity, InventoryActivity.subject_id, [item, *placements])
                scoped(SegmentDetailChange, SegmentDetailChange.placement_id, placements)
                scoped(PlacementDetailValue, PlacementDetailValue.placement_id, placements)
                scoped(Placement, Placement.id, placements)
                scoped(TypeDetailDefinition, TypeDetailDefinition.type_id, [item])
                scoped(TypeBarcode, TypeBarcode.type_id, [item])
                scoped(CatalogueItem, CatalogueItem.id, [item])
                scoped(Container, Container.id, [box])

    def test_detail_request_schemas_refuse_what_the_server_refuses(self):
        """Every new request body on v1 and v2: valid for the contract exactly when the server takes it (#257 review 3)."""
        from sqlalchemy import delete, update
        from uuid6 import uuid7
        from services.boxtrack_application.type_detail_rules import new_definition
        from services.boxtrack_persistence.models import CreationReceipt, PlacementDetailValue, TypeBarcode, TypeDetailDefinition
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        item, place, option = uuid7(), uuid7(), [{"key": "a", "label": "A"}]
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add_all([CatalogueItem(group_id=GROUP, id=item, name="Schema fixture"), Placement(group_id=GROUP, id=place, item_id=item, quantity=5)])
            session.flush()
            define = lambda key, kind, **fields: str(new_definition(session, group_id=GROUP, type_id=item, key=key, label=key, kind=kind, **fields).id)
            text_, long, many = define("text", "short_text"), define("long", "long_text"), define("many", "choice_multi", options=option + [{"key": "b", "label": "B"}])
        detail = lambda definition, value: {"details": [{"definitionId": definition, "value": value}]}
        new = lambda kind, **fields: {"key": "k" + uuid7().hex, "label": "L", "kind": kind, **fields}
        clear = {"purchaseStore": None}
        # Path and schema, then the bodies that are fine and those that are not.
        cases = lambda amount: (
            ("SetSegmentDetails", "patch", f"/placements/{place}/details",
             (clear, {"purchasedOn": None}, {"purchasedOn": "2021-05-01"}, {"purchaseStore": "Shop"}, detail(text_, "x"), detail(text_, None), detail(many, ["a"]),
              detail(long, "x" * 2000), {**detail(text_, "y"), "quantity": amount(5)}, {**clear, "quantity": amount(5)}),
             ({}, {"quantity": amount(1)}, {"details": []}, {"details": [], "quantity": amount(1)}, {"details": None}, {"details": [{}]},
              {"details": [{"definitionId": text_}]}, {"details": [{"value": "x"}]}, detail(text_, ""), detail(text_, 3), detail(long, "x" * 2001), detail(many, []),
              detail(many, ["a", "a"]), detail(many, ["No key"]), {"purchaseStore": ""}, {"purchaseStore": "a\nb"}, {"purchaseStore": "x" * 201}, {"purchasedOn": "May"},
              {**clear, "quantity": amount(0)}, {**clear, "quantity": None}, {**clear, "purpose": "sale"})),
            ("SetGroupDetails", "patch", f"/placements/{place}/group-details",
             ({"purchaseStore": "Group"}, {"purchasedOn": "2022-05-01"}, {"purchasedOn": None}, detail(text_, "group"), detail(many, ["a", "b"]), {**detail(text_, "all"), "quantity": amount(5)}),
             ({}, {"quantity": amount(1)}, {"details": []}, {"details": None}, {"details": [{"definitionId": text_}]}, detail(text_, ""), detail(text_, 3), detail(many, []), {"purchaseStore": ""},
              {"purchaseStore": "a\nb"}, {"purchasedOn": "May"}, {"purchaseStore": "X", "quantity": amount(0)}, {"purchaseStore": "X", "quantity": None}, {"purchaseStore": "X", "token": "0" * 64})),
            ("CreateTypeDetail", "post", f"/catalogue-items/{item}/details",
             (new("short_text"), new("date", unit=None, options=None), new("number", unit="cm"), new("number"), new("choice_single", options=option),
              new("choice_multi", options=option, splitsDisplay=True), new("long_text", splitsDisplay=False), new("long_text", splitsDisplay=None, position=None), new("yes_no", splitsDisplay=True, position=0)),
             ({}, {"key": "k", "label": "L"}, new("colour"), new("choice_single"), new("choice_multi", options=None), new("choice_single", options=[]), new("date", options=option),
              new("short_text", unit="cm"), new("choice_single", options=option, unit="cm"), new("long_text", splitsDisplay=True), new("date", position=-1), new("date", position=10000), new("date", splitsDisplay=1),
              new("date", archived=True), {**new("date"), "key": "Not a key"}, {**new("date"), "label": ""})),
            ("UpdateTypeDetail", "patch", f"/catalogue-items/{item}/details/{text_}",
             ({"label": "New"}, {"position": 3}, {"splitsDisplay": True}, {"unit": None}, {"archived": True}, {"archived": False, "label": "Back"}),
             ({}, {"kind": "date"}, {"key": "new"}, {"label": None}, {"label": ""}, {"options": []}, {"options": None}, {"splitsDisplay": None}, {"position": -1}, {"archived": None})),
            ("ChangeTypeBarcodes", "patch", f"/catalogue-items/{item}/barcodes",
             ({"action": "add", "code": "001"}, {"action": "add", "code": "2"}, {"action": "reorder", "barcodes": ["2", "001"]}, {"action": "remove", "code": "2"}, {"action": "remove", "code": "001"}),
             ({}, {"action": "add"}, {"action": "add", "code": ""}, {"action": "add", "code": "12a"}, {"action": "add", "code": 5}, {"action": "clear"}, {"code": "5"}, {"action": "reorder"},
              {"action": "reorder", "barcodes": ["5", "5"]}, {"action": "reorder", "barcodes": ["x"]}, {"action": "remove", "barcodes": ["5"]}, {"action": "add", "code": "5", "barcodes": []})),
            ("UndoSegmentDetails", "post", "/detail-changes/{change}/undo", ({},), ({"quantity": amount(1)}, {"changeId": str(uuid7())})))
        try:
            for app, prefix, candidate in ((self.app, PREFIX, False), (self.candidate_app, V2_PREFIX, True)):
                browser, base = app.test_client(), f"{prefix}/groups/{GROUP}"
                self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS, json={"username": "owner", "password": PASSWORD}).status_code, 200)
                uri, registry = (self.candidate_uri, self.candidate_registry) if candidate else (self.spec_uri, self.registry)
                with inventory_session(self.inventory, authorized_group_id=GROUP) as session:  # room below the limit of 20
                    session.execute(update(TypeDetailDefinition).where(TypeDetailDefinition.group_id == GROUP, TypeDetailDefinition.type_id == item,
                        TypeDetailDefinition.key.like("k%")).values(archived_at_ms=1))
                amount = (lambda n: {"amount": str(n), "unit": "count"}) if candidate else (lambda n: n)
                def version(path):
                    if "/details/" in path:
                        rows = browser.get(base + f"/catalogue-items/{item}/details?pageSize=200", base_url=ORIGIN).json["data"]
                        return next(row["version"] for row in rows if row["id"] == text_)
                    if path.endswith("/barcodes"):
                        return browser.get(base + path, base_url=ORIGIN).json["data"]["version"]
                    if path.endswith("/group-details"):
                        return browser.get(base + path, base_url=ORIGIN).json["data"]["token"]
                    return browser.get(base + f"/placements/{place}", base_url=ORIGIN).json["data"]["placement"]["version"]
                def send(method, path, body):
                    headers = {**HEADERS, "Idempotency-Key": uuid7().hex}
                    if method == "patch":
                        headers["If-Match"] = f'"{version(path)}"'
                    return getattr(browser, method)(base + path, base_url=ORIGIN, headers=headers, json=body)
                for name, method, path, right, wrong in cases(amount):
                    schema = Draft202012Validator({"$ref": f"{uri}#/components/schemas/{name}"}, registry=registry, format_checker=FormatChecker())
                    for body, valid in [(body, True) for body in right] + [(body, False) for body in wrong]:
                        with self.subTest(schema=name, candidate=candidate, body=body):
                            self.assertEqual(schema.is_valid(body), valid)
                            target = path
                            if "{change}" in path:
                                change = send("patch", f"/placements/{place}/details", clear)
                                target = path.replace("{change}", change.json["data"]["changeId"])
                            response = send(method, target, body)
                            self.assertEqual(response.status_code // 100 == 2, valid, response.get_data(as_text=True))
                            if not valid:
                                self.assertEqual(response.status_code, 400)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                scoped = lambda model, column, *ids: session.execute(delete(model).where(model.group_id == GROUP, column.in_(ids)))
                scoped(CreationReceipt, CreationReceipt.operation, "createTypeDetail", "updateTypeDetail", "changeTypeBarcodes", "setSegmentDetails", "setGroupDetails", "undoSegmentDetails")
                scoped(InventoryActivity, InventoryActivity.subject_id, item, place)
                scoped(PlacementDetailValue, PlacementDetailValue.placement_id, place)
                scoped(Placement, Placement.id, place)
                scoped(TypeDetailDefinition, TypeDetailDefinition.type_id, item)
                scoped(TypeBarcode, TypeBarcode.type_id, item)
                scoped(CatalogueItem, CatalogueItem.id, item)

    def test_group_details_local_contract(self):
        """One read and one write for a whole display group (#263), on v1 and v2."""
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_application.type_detail_rules import new_definition
        from services.boxtrack_persistence.models import CreationReceipt, IndividualAsset, PlacementDetailValue, SegmentDetailChange, TypeDetailDefinition
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        item, box, asset, marker = uuid7(), uuid7(), uuid7(), "Marker-" + uuid7().hex
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add_all([CatalogueItem(group_id=GROUP, id=item, name="Group fixture"), Container(group_id=GROUP, id=box, number=2630)])
            session.flush()
            session.add(IndividualAsset(group_id=GROUP, id=asset, item_id=item, serial_number="S-263"))
            define = lambda key, kind, **fields: str(new_definition(session, group_id=GROUP, type_id=item, key=key, label=key.title(), kind=kind, **fields).id)
            row, note, colour = define("row", "short_text", splits_display=True), define("note", "long_text"), define("colour", "choice_single", options=[{"key": "red", "label": "Red"}])
        DETAILS, UNDO = "/placements/{placementId}/group-details", "/detail-changes/{changeId}/undo"
        try:
            for app, prefix, candidate in ((self.app, PREFIX, False), (self.candidate_app, V2_PREFIX, True)):
                browser, base = app.test_client(), f"{prefix}/groups/{GROUP}"
                amount = (lambda n: {"amount": str(n), "unit": "count"}) if candidate else (lambda n: n)
                name = "v2" if candidate else "v1"
                ids = sorted(uuid7() for _ in range(3))
                with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                    session.add_all([Placement(group_id=GROUP, id=pid, item_id=item, container_id=box, quantity=2, purchase_store=marker if pid == ids[0] else None) for pid in ids])
                    session.flush()
                    session.add_all([PlacementDetailValue(group_id=GROUP, placement_id=pid, type_id=item, definition_id=UUID(row), kind="short_text", text_value=name) for pid in ids])
                def read(pid=ids[0], status=200, group=GROUP, query=""):
                    response = browser.get(f"{prefix}/groups/{group}/placements/{pid}/group-details{query}", base_url=ORIGIN)
                    return self.validate(response, DETAILS, status, candidate=candidate)
                def write(body, status=200, *, pid=ids[0], token=None, match=None, key="new", headers=HEADERS, group=GROUP, **sent):
                    headers = {**headers, **({"Idempotency-Key": uuid7().hex if key == "new" else key} if key else {})}
                    if match is None and token is not None:
                        match = f'"{token}"'
                    if match is not None:
                        headers["If-Match"] = match
                    response = browser.patch(f"{prefix}/groups/{group}/placements/{pid}/group-details", base_url=ORIGIN, headers=headers, **(sent or {"json": body}))
                    return self.validate(response, DETAILS, status, method="patch", candidate=candidate)
                store, unused = {"purchaseStore": "Shop"}, "0" * 64
                read(status=401)
                write(store, 401, token=unused)
                self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS, json={"username": "owner", "password": PASSWORD}).status_code, 200)
                for blocked in ({"Origin": ORIGIN}, {"X-CSRF": "1"}, {"Origin": "https://evil.example.com", "X-CSRF": "1"}):
                    self.assertEqual(browser.patch(base + f"/placements/{ids[0]}/group-details", base_url=ORIGIN, headers=blocked, json=store).status_code, 403)
                first = read()["data"]
                self.assertEqual((first["memberCount"], first["quantity"], first["byPurpose"], first["records"]), (3, amount(6), {"household": amount(0), "sale": amount(0), "unassigned": amount(6)}, None))
                self.assertEqual([(d["definition"]["key"], d["mixed"], d["value"], d["display"]) for d in first["details"]], [("row", False, name, name), ("note", False, None, None), ("colour", False, None, None)])
                self.assertEqual((first["purchasedOn"], first["purchaseStore"]), ({"mixed": False, "value": None}, {"mixed": True, "value": None}))
                self.assertNotIn(marker, json.dumps(first))
                read(status=400, query="?page=1")
                read(uuid7(), 404)
                read("not-an-id", 400)
                read(status=404, group=OTHER)
                # Some units: one receipt, also for a retry with an old token.
                token, body = first["token"], {"details": [{"definitionId": note, "value": marker + "\u4e2d" * 1900}, {"definitionId": colour, "value": "red"}], "purchasedOn": "2021-05-01", "quantity": amount(5)}
                saved = write(body, token=token, key=name)["data"]
                part = saved["changes"][2]["created"]["placementId"]
                version = saved["changes"][2]["created"]["version"]
                segment = lambda pid, version, quantity: {"placementId": str(pid), "version": version, "quantity": amount(quantity)}
                self.assertEqual(saved, {"changeId": saved["changeId"], "changes": [{"source": segment(ids[0], 2, 2), "created": None}, {"source": segment(ids[1], 2, 2), "created": None},
                                                                                    {"source": segment(ids[2], 2, 1), "created": segment(part, version, 1)}]})
                self.assertEqual(write(body, token=token, key=name)["data"], saved)
                self.assertNotIn("reason", write({**body, "quantity": amount(4)}, 409, token=token, key=name))
                self.assertNotIn(marker, json.dumps(saved))
                now = read(part)["data"]
                self.assertEqual((now["memberCount"], [d["mixed"] for d in now["details"]], now["purchasedOn"]["mixed"]), (4, [False, True, True], True))
                # Refusals, in the shapes of the single-segment write.
                self.assertEqual(write(store, 412, token=token)["code"], "VERSION_MISMATCH")
                self.assertEqual(write(store, 428)["code"], "PRECONDITION_REQUIRED")
                for match in (now["token"], '"1"', "*", f'W/"{now["token"]}"', f'"{now["token"]}", "{now["token"]}"', f'"{now["token"].upper()}"', '""'):
                    with self.subTest(match=match):
                        self.assertEqual(write(store, 400, match=match)["errors"][0]["field"], "If-Match")
                write(store, 400, token=now["token"], key=None)
                write(store, 404, token=now["token"], pid=uuid7())
                write(store, 404, token=now["token"], group=OTHER)
                self.assertNotIn("reason", write({**store, "quantity": amount(7)}, 409, token=now["token"]))
                write({"details": [{"definitionId": str(uuid7()), "value": None}]}, 404, token=now["token"])
                write(None, 413, token=now["token"], data=json.dumps({"purchaseStore": "x" * 262144}).encode(), content_type="application/json")
                write(None, 400, token=now["token"], data=b'{"purchaseStore": null, "purchaseStore": "x"}', content_type="application/json")
                self.assertEqual(write({"details": [{"definitionId": row, "value": name}]}, 409, token=now["token"])["reason"], "no_change")
                self.assertEqual(read(part)["data"], now)
                with patch("services.boxtrack_application.inventory_reads.MAX_GROUP_SEGMENTS", 3), patch("services.boxtrack_application.detail_writes.MAX_GROUP_SEGMENTS", 3):
                    self.assertEqual((read(status=409)["reason"], write(store, 409, token=now["token"])["reason"]), ("group_limit", "group_limit"))
                from services.boxtrack_persistence.inventory import InventoryReader
                with patch.object(InventoryReader, "segment_facts", lambda *_: ()):  # members that are gone in every try
                    self.assertNotIn("reason", read(status=409))
                # One Undo for everything.
                def undo(change, status=200, key="new"):
                    response = browser.post(base + f"/detail-changes/{change['changeId']}/undo", base_url=ORIGIN, headers={**HEADERS, "Idempotency-Key": uuid7().hex if key == "new" else key}, json={})
                    return self.validate(response, UNDO, status, method="post", candidate=candidate)
                undone = undo(saved, key=name + "-undo")["data"]
                sources = [segment(pid, 3, 2) for pid in ids]
                self.assertEqual(undone, {"changeId": saved["changeId"], "undoneAt": undone["undoneAt"], "source": sources[0], "sources": sources})
                self.assertEqual(undo(saved, key=name + "-undo")["data"], undone)
                undo(saved, 409)
                back = read()["data"]
                self.assertEqual({**back, "token": None}, {**first, "token": None})
                # Too late for the whole group.
                late = write(store, token=back["token"])["data"]
                from services.boxtrack_application import detail_writes
                with patch.object(detail_writes, "_now_ms", lambda now=detail_writes._now_ms() + 24 * 60 * 60 * 1000: now):
                    undo(late, 409)
                # A single unit shows its records.
                with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                    session.add(Placement(group_id=GROUP, id=(single := uuid7()), item_id=item, quantity=1, asset_id=asset))
                alone = read(single)["data"]
                self.assertEqual((alone["records"], alone["recordCounts"]["serialNumber"]), ({"asset": {"id": str(asset), "serialNumber": "S-263", "modelNumber": None}, "lot": None, "purchase": None, "policy": None, "estimatedExtendedExpiry": None}, 1))
                with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                    session.execute(delete(Placement).where(Placement.group_id == GROUP, Placement.id == single))
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                scoped = lambda model, column, ids: session.execute(delete(model).where(model.group_id == GROUP, column.in_(ids)))
                placements = session.scalars(select(Placement.id).where(Placement.group_id == GROUP, Placement.item_id == item)).all()
                scoped(CreationReceipt, CreationReceipt.operation, ["setGroupDetails", "undoSegmentDetails"])
                scoped(InventoryActivity, InventoryActivity.subject_id, placements)
                scoped(SegmentDetailChange, SegmentDetailChange.placement_id, placements)
                scoped(PlacementDetailValue, PlacementDetailValue.placement_id, placements)
                scoped(Placement, Placement.id, placements)
                scoped(TypeDetailDefinition, TypeDetailDefinition.type_id, [item])
                scoped(IndividualAsset, IndividualAsset.id, [asset])
                scoped(CatalogueItem, CatalogueItem.id, [item])
                scoped(Container, Container.id, [box])

    def test_consume_stock_local_contract(self):
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import CreationReceipt
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        pid = uuid7()
        template = "/placements/{placementId}/consume"
        path = f"/placements/{pid}/consume"
        key = "consume-" + str(pid)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(Placement(group_id=GROUP, id=pid, item_id=ITEM, quantity=3))
        def consume(quantity, status=200, version='"1"', receipt=key):
            headers = dict(HEADERS)
            if version is not None:
                headers["If-Match"] = version
            if receipt is not None:
                headers["Idempotency-Key"] = receipt
            return self.validate(browser.post(BASE + path, base_url=ORIGIN, headers=headers,
                json={"quantity": quantity}), template, status, method="post")
        try:
            consume(1, 401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            consume(1, 428, version=None)
            consume(1, 400, receipt=None)
            consume(4, 409)
            saved = consume(1)["data"]
            self.assertEqual(saved, {"placementId": str(pid), "itemId": str(ITEM),
                                     "quantity": 2, "version": 2})
            self.assertEqual(consume(1)["data"], saved)
            consume(2, 409)
            consume(1, 412, receipt=key + "-stale")
            self.assertEqual(consume(2, version='"2"', receipt=key + "-finish")["data"]["quantity"], 0)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP,
                    InventoryActivity.subject_id == pid))
                session.execute(delete(Placement).where(Placement.group_id == GROUP, Placement.id == pid))
                session.execute(delete(CreationReceipt).where(CreationReceipt.group_id == GROUP,
                    CreationReceipt.operation == "consumePlacement"))

    def test_stock_view_local_contract(self):
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        template = "/stock"
        self.validate(browser.get(BASE + template, base_url=ORIGIN), template, 401)
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
            json={"username": "owner", "password": PASSWORD}).status_code, 200)
        for suffix in ("", "?purpose=unassigned&pageSize=1", "?expiry=unknown", "?expiresBy=2027-06-01", "?barcode=000123"):
            result = self.validate(browser.get(BASE + template + suffix, base_url=ORIGIN), template)
            self.assertTrue(all(row["details"]["quantity"] > 0 for row in result["data"]))
        for suffix in ("?purpose=other", "?expiry=unknown&expiresBy=2027-01-01", "?expiresBy=2027-02-30",
                       "?barcode=abc", "?purpose=sale&purpose=household", "?groupId=bad"):
            self.validate(browser.get(BASE + template + suffix, base_url=ORIGIN), template, 400)
        self.validate(browser.get(f"{PREFIX}/groups/{OTHER}/stock", base_url=ORIGIN), template, 404)

    def test_stock_details_local_contract(self):
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import StockLot
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        pid = uuid7()
        path = f"/placements/{pid}/stock-details"
        template = "/placements/{placementId}/stock-details"
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(Placement(group_id=GROUP, id=pid, item_id=ITEM, quantity=10))
        body = {"action": "createLot", "batchCode": "JAM-TEST", "producedOn": "2026-12-01", "expiresOn": "2027-06-01"}
        ids = [pid]
        lot_id = None
        def change(payload, version='"1"', status=200):
            return self.validate(browser.patch(BASE + path, base_url=ORIGIN, json=payload,
                headers={**HEADERS, "If-Match": version}), template, status, method="patch")
        try:
            self.validate(browser.get(BASE + path, base_url=ORIGIN), template, 401)
            change(body, status=401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            before = self.validate(browser.get(BASE + path, base_url=ORIGIN), template)["data"]
            self.assertIsNone(before["lot"])
            self.assertEqual(before["quantity"], 10)
            change({**body, "expiresOn": "invalid"}, status=400)
            saved = change(body)["data"]
            lot_id = UUID(saved["lot"]["id"])
            self.assertEqual(saved["version"], 2)
            self.assertEqual(saved["quantity"], 10)
            change({"action": "allocate", "quantity": 11, "purpose": "sale"}, version='"2"', status=400)
            split = change({"action": "allocate", "quantity": 1, "purpose": "household"}, version='"2"')["data"]
            ids.append(UUID(split["placementId"]))
            self.assertEqual(split["lot"], saved["lot"])
            self.assertEqual(split["quantity"], 1)
            after = self.validate(browser.get(BASE + path, base_url=ORIGIN), template)["data"]
            self.assertEqual(after["quantity"], 9)
            self.assertEqual(after["lot"], split["lot"])
            change({"action": "allocate", "quantity": 1, "purpose": "sale"}, version='"2"', status=412)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_id.in_(ids)))
                session.execute(delete(Placement).where(Placement.group_id == GROUP, Placement.id.in_(ids)))
                if lot_id is not None:
                    session.execute(delete(StockLot).where(StockLot.group_id == GROUP, StockLot.id == lot_id))

    def test_purchase_warranty_local_contract(self):
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import IndividualAsset, AssetPurchase, WarrantyPolicy, PurchaseWarrantySnapshot
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        pid, policy_id = uuid7(), uuid7()
        path = f"/placements/{pid}/warranty-policy"
        template = "/placements/{placementId}/warranty-policy"
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(Placement(group_id=GROUP, id=pid, item_id=ITEM, quantity=1))
            session.add(WarrantyPolicy(group_id=GROUP, id=policy_id, name="Fixture card", mode="double",
                                       cap_duration=1, cap_unit="years", cap_basis="additional"))
        selection = {"policy": {"policyId": str(policy_id), "policyVersion": 1}}
        def read(status=200, suffix=""):
            return self.validate(browser.get(BASE + path + suffix, base_url=ORIGIN), template, status)
        def change(body, version='"1"', status=200, headers=None, media=None):
            h = dict(HEADERS if headers is None else headers)
            if version is not None:
                h["If-Match"] = version
            return self.validate(browser.patch(BASE + path, base_url=ORIGIN, json=body, headers=h),
                                 template, status, media=media, method="patch")
        purchase = {"purchaseDate": "2024-02-29", "amount": None, "currency": None,
                    "store": None, "warrantyDuration": 2, "warrantyUnit": "years"}
        try:
            read(401)
            change(selection, status=401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            empty = read()["data"]
            self.assertEqual(empty, {"placementId": str(pid), "version": 1, "assetId": None,
                                    "purchase": None, "policy": None, "estimatedExtendedExpiry": None})
            read(400, "?q=x")
            change(selection, status=400)
            change(selection, version=None, status=428)
            change(selection, status=403, headers={"Origin": ORIGIN}, media="application/json")
            self.validate(browser.get(f"{PREFIX}/groups/{OTHER}" + path, base_url=ORIGIN), template, 404)
            saved = self.validate(browser.patch(BASE + f"/placements/{pid}/purchase", base_url=ORIGIN,
                headers={**HEADERS, "If-Match": '"1"'}, json=purchase), "/placements/{placementId}/purchase",
                method="patch")["data"]
            self.assertEqual(saved["version"], 2)
            for invalid in ({}, {"policy": {}}, {"policy": {"policyId": str(policy_id), "policyVersion": None}},
                            {**selection, "estimatedExtendedExpiry": "2030-01-01"}):
                change(invalid, version='"2"', status=400)
            change({"policy": {"policyId": str(uuid7()), "policyVersion": 1}}, version='"2"', status=404)
            change({"policy": {"policyId": str(policy_id), "policyVersion": 2}}, version='"2"', status=412)
            associated = change(selection, version='"2"')["data"]
            self.assertEqual(associated["version"], 3)
            self.assertEqual(associated["purchase"], saved["purchase"])
            self.assertEqual(associated["policy"]["name"], "Fixture card")
            self.assertEqual(associated["policy"]["currentVersion"], 1)
            self.assertEqual(associated["estimatedExtendedExpiry"], "2027-02-28")
            self.assertEqual(read()["data"], associated)
            change({"policy": None}, version='"2"', status=412)
            cleared = change({"policy": None}, version='"3"')["data"]
            self.assertEqual(cleared["version"], 4)
            self.assertIsNone(cleared["policy"])
            self.assertIsNone(cleared["estimatedExtendedExpiry"])
            self.assertEqual(cleared["purchase"], saved["purchase"])
            self.assertEqual(read()["data"], cleared)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_id == pid))
                placement = session.get(Placement, (GROUP, pid))
                aid = placement.asset_id
                session.execute(delete(PurchaseWarrantySnapshot).where(PurchaseWarrantySnapshot.group_id == GROUP,
                    PurchaseWarrantySnapshot.policy_id == policy_id))
                session.delete(placement)
                session.flush()
                if aid is not None:
                    session.execute(delete(AssetPurchase).where(AssetPurchase.group_id == GROUP, AssetPurchase.asset_id == aid))
                    session.execute(delete(IndividualAsset).where(IndividualAsset.group_id == GROUP, IndividualAsset.id == aid))
                session.execute(delete(WarrantyPolicy).where(WarrantyPolicy.group_id == GROUP, WarrantyPolicy.id == policy_id))

    def test_asset_purchase_local_contract(self):
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import IndividualAsset, AssetPurchase
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        pid = uuid7()
        path = f"/placements/{pid}/purchase"
        template = "/placements/{placementId}/purchase"
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(Placement(group_id=GROUP, id=pid, item_id=ITEM, quantity=1))
        def read(status=200):
            return self.validate(browser.get(BASE + path, base_url=ORIGIN), template, status)
        def change(payload, version='"1"', status=200):
            return self.validate(browser.patch(BASE + path, base_url=ORIGIN, json=payload,
                headers={**HEADERS, "If-Match": version}), template, status, method="patch")
        payload = {"purchaseDate": "2024-02-29", "amount": "0.00", "currency": "CAD",
                   "store": None, "warrantyDuration": 1, "warrantyUnit": "years"}
        try:
            read(401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            self.assertIsNone(read()["data"]["assetId"])
            change({**payload, "currency": None}, status=400)
            self.assertIsNone(read()["data"]["assetId"])
            created = change(payload)["data"]
            self.assertIsNotNone(created["assetId"])
            self.assertEqual(created["version"], 2)
            asset = self.validate(browser.get(BASE + f"/placements/{pid}/asset", base_url=ORIGIN),
                "/placements/{placementId}/asset")["data"]
            self.assertEqual(asset["quantity"], 1)
            self.assertEqual(created["assetId"], asset["asset"]["id"])
            saved = change(payload, version='"2"')["data"]
            self.assertEqual(saved["assetId"], asset["asset"]["id"])
            self.assertEqual(saved["purchase"]["amount"], "0.0000")
            self.assertEqual(saved["purchase"]["estimatedManufacturerExpiry"], "2025-02-28")
            self.assertEqual(read()["data"], saved)
            change(payload, version='"2"', status=412)
            change({**payload, "currency": None}, version='"3"', status=400)
            change({**payload, "estimatedManufacturerExpiry": "2030-01-01"}, version='"3"', status=400)
            unknown = change({**payload, "purchaseDate": None}, version='"3"')["data"]
            self.assertIsNone(unknown["purchase"]["estimatedManufacturerExpiry"])
            self.assertEqual(read()["data"], unknown)
            overflow = change({**payload, "purchaseDate": "9999-12-31"}, version='"4"')["data"]
            self.assertEqual(overflow["purchase"]["purchaseDate"], "9999-12-31")
            self.assertIsNone(overflow["purchase"]["estimatedManufacturerExpiry"])
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_id == pid))
                placement = session.get(Placement, (GROUP, pid))
                aid = placement.asset_id
                session.delete(placement)
                session.flush()
                if aid is not None:
                    session.execute(delete(AssetPurchase).where(AssetPurchase.group_id == GROUP, AssetPurchase.asset_id == aid))
                    session.execute(delete(IndividualAsset).where(IndividualAsset.group_id == GROUP, IndividualAsset.id == aid))

    def test_identify_one_local_contract_preserves_quantity(self):
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import IndividualAsset
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        pid, item_id = uuid7(), uuid7()
        template = "/placements/{placementId}/asset"
        path = f"/placements/{pid}/asset"
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(CatalogueItem(group_id=GROUP, id=item_id, name="Grouped fixture"))
            session.flush()
            session.add(Placement(group_id=GROUP, id=pid, item_id=item_id, quantity=3))
        payload = {"serialNumber": "UNIT-01", "modelNumber": None, "identifyOne": True}
        def change(body, status=200):
            return self.validate(browser.patch(BASE + path, base_url=ORIGIN, json=body,
                headers={**HEADERS, "If-Match": '"1"'}), template, status, method="patch")
        try:
            change(payload, 401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            change({**payload, "identifyOne": False}, 400)
            saved = change(payload)["data"]
            self.assertNotEqual(saved["placementId"], str(pid))
            self.assertEqual((saved["quantity"], saved["version"]), (1, 1))
            change(payload, 412)
            source = self.validate(browser.get(BASE + path, base_url=ORIGIN), template)["data"]
            self.assertEqual((source["quantity"], source["version"], source["asset"]), (2, 2, None))
            unit = self.validate(browser.get(BASE + f"/placements/{saved['placementId']}/asset",
                base_url=ORIGIN), template)["data"]
            self.assertEqual(unit, saved)
            aggregate = self.validate(browser.get(BASE + f"/catalogue-items/{item_id}", base_url=ORIGIN),
                "/catalogue-items/{itemId}")["data"]
            self.assertEqual((aggregate["recordedQuantity"], aggregate["placementCount"]), (3, 2))
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                rows = session.scalars(select(Placement).where(Placement.group_id == GROUP,
                    Placement.item_id == item_id)).all()
                for row in rows:
                    session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP,
                        InventoryActivity.subject_id == row.id))
                    session.delete(row)
                session.flush()
                session.execute(delete(IndividualAsset).where(IndividualAsset.group_id == GROUP,
                    IndividualAsset.item_id == item_id))
                session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == GROUP,
                    CatalogueItem.id == item_id))

    def test_individual_asset_local_contract_and_access(self):
        from sqlalchemy import delete
        from uuid6 import uuid7
        from services.boxtrack_persistence.models import IndividualAsset
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        pid = uuid7()
        template = "/placements/{placementId}/asset"
        path = f"/placements/{pid}/asset"
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(Placement(group_id=GROUP, id=pid, item_id=ITEM, quantity=1))
        def read(status=200, group=GROUP):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}" + path, base_url=ORIGIN), template, status)
        def change(body, version='"1"', status=200):
            return self.validate(browser.patch(BASE + path, base_url=ORIGIN,
                headers={**HEADERS, "If-Match": version}, json=body), template, status, method="patch")
        try:
            read(401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            self.assertEqual(read()["data"], {"placementId": str(pid), "version": 1, "quantity": 1, "asset": None})
            read(404, OTHER)
            change({"serialNumber": "S"}, status=400)
            change({"serialNumber": " ", "modelNumber": None}, status=400)
            saved = change({"serialNumber": "S", "modelNumber": "M"})["data"]
            self.assertEqual(saved["version"], 2)
            change({"serialNumber": None, "modelNumber": None}, status=412)
            edited = change({"serialNumber": None, "modelNumber": None}, version='"2"')["data"]
            self.assertEqual(edited["asset"]["id"], saved["asset"]["id"])
            self.assertEqual(read()["data"], edited)
            self.assertEqual(edited["quantity"], 1)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_id == pid))
                placement = session.get(Placement, (GROUP, pid))
                aid = placement.asset_id
                session.delete(placement)
                session.flush()
                if aid is not None:
                    session.execute(delete(IndividualAsset).where(IndividualAsset.group_id == GROUP, IndividualAsset.id == aid))

    def test_item_text_uses_shared_version_and_preserves_stock_and_history_privacy(self):
        from sqlalchemy import delete
        from uuid6 import uuid7
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        item_id, placement_id = uuid7(), uuid7()
        template = "/catalogue-items/{itemId}/text"
        path = f"/catalogue-items/{item_id}"
        def change(payload, version='"1"', status=200, group=GROUP, headers=HEADERS, media=None):
            supplied = dict(headers)
            if version is not None:
                supplied["If-Match"] = version
            return self.validate(browser.patch(f"{PREFIX}/groups/{group}" + path + "/text",
                base_url=ORIGIN, headers=supplied, json=payload), template, status, media, method="patch")
        def read():
            return self.validate(browser.get(BASE + path, base_url=ORIGIN), "/catalogue-items/{itemId}")["data"]
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(CatalogueItem(group_id=GROUP, id=item_id, name="Description fixture"))
            session.flush()
            session.add(Placement(group_id=GROUP, id=placement_id, item_id=item_id, quantity=2, notes="Placement fixture"))
        try:
            change({"notes": "Fixture"}, status=401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            self.assertIsNone(read()["description"])
            change({"notes": "Fixture"}, status=403, headers={"Origin": ORIGIN}, media="application/json")
            change({"notes": "Fixture"}, version=None, status=428)
            change({"notes": "Fixture"}, group=OTHER, status=404)
            for payload in ({}, {"notes": ""}, {"description": "x" * 501}, {"serial": "not catalogue"}):
                change(payload, status=400)
            result = change({"description": "  Model overview  ", "notes": "Household reference"})["data"]
            self.assertEqual(result, {"description": "Model overview", "notes": "Household reference", "version": 2})
            change({"notes": None}, status=412)
            info = read()
            self.assertEqual((info["item"]["version"], info["description"], info["notes"], info["recordedQuantity"]),
                             (2, "Model overview", "Household reference", 2))
            with patch("services.boxtrack_application.inventory_updates.append_activity", side_effect=RuntimeError("test rollback")):
                change({"notes": None}, version='"2"', status=500)
            self.assertEqual(read(), info)
            self.assertEqual(change({"notes": None}, version='"2"')["data"],
                             {"description": "Model overview", "notes": None, "version": 3})
            history = self.validate(browser.get(BASE + path + "/activity", base_url=ORIGIN),
                                    "/catalogue-items/{itemId}/activity")
            self.assertEqual([row["kind"] for row in history["data"]], ["metadata_changed", "metadata_changed"])
            self.assertNotIn("Household reference", json.dumps(history))
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                self.assertEqual(session.get(Placement, (GROUP, placement_id)).notes, "Placement fixture")
                self.assertEqual(session.get(Placement, (GROUP, placement_id)).quantity, 2)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_id == item_id))
                session.execute(delete(Placement).where(Placement.group_id == GROUP, Placement.id == placement_id))
                session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == GROUP, CatalogueItem.id == item_id))

    def test_item_information_exact_identity_totals_and_scoping(self):
        from sqlalchemy import delete
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        subject, empty, unrelated = (identifier(n) for n in (982, 983, 984))
        rows = [identifier(n) for n in (985, 986, 987, 988)]
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add_all([CatalogueItem(group_id=GROUP, id=x, name="Same name")
                             for x in (subject, empty, unrelated)])
            session.flush()
            session.add_all([
                Placement(group_id=GROUP, id=rows[0], item_id=subject, container_id=BOX, quantity=3),
                Placement(group_id=GROUP, id=rows[1], item_id=subject, location_id=ROOM, quantity=4),
                Placement(group_id=GROUP, id=rows[2], item_id=subject, quantity=0),
                Placement(group_id=GROUP, id=rows[3], item_id=unrelated, quantity=99),
            ])
        def read(item_id=subject, suffix="", status=200, group=GROUP):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}/catalogue-items/{item_id}" + suffix,
                base_url=ORIGIN), "/catalogue-items/{itemId}" + ("/placements" if suffix else ""), status)
        try:
            read(status=401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            info = read()["data"]
            self.assertEqual(info["item"]["id"], str(subject))
            self.assertEqual(info["recordedQuantity"], 7)
            self.assertEqual(info["placementCount"], 3)
            self.assertEqual(read(empty)["data"]["recordedQuantity"], 0)
            self.assertEqual(read(empty, "/placements")["data"], [])
            # Catalogue search includes the definition with no stock and does
            # not duplicate definitions with several stock placements.
            catalogue_path = "/catalogue-items"
            result = self.validate(browser.get(BASE + catalogue_path + "?q=Same%20name&pageSize=1",
                base_url=ORIGIN), catalogue_path)
            self.assertEqual(result["meta"]["totalCount"], 3)
            self.assertEqual(result["data"][0]["id"], str(subject))
            second = self.validate(browser.get(BASE + catalogue_path + "?q=SAME%20NAME&pageSize=1&page=2",
                base_url=ORIGIN), catalogue_path)
            self.assertEqual(second["data"][0]["id"], str(empty))
            for invalid in ("?q=", "?q=a&q=b", "?q=%20%20"):
                self.validate(browser.get(BASE + catalogue_path + invalid, base_url=ORIGIN), catalogue_path, 400)
            self.validate(browser.get(f"{PREFIX}/groups/{OTHER}/catalogue-items?q=Same%20name",
                base_url=ORIGIN), catalogue_path, 404)
            page = read(suffix="/placements?page=1&pageSize=1")
            self.assertEqual(page["meta"]["totalCount"], 3)
            self.assertEqual(page["data"][0]["placement"]["id"], str(rows[0]))
            self.assertEqual(page["data"][0]["effectiveLocationId"], str(ROOM))
            page2 = read(suffix="/placements?page=2&pageSize=1")
            self.assertEqual(page2["data"][0]["placement"]["quantity"], 4)
            page3 = read(suffix="/placements?page=3&pageSize=1")
            self.assertEqual(page3["data"][0]["placement"]["quantity"], 0)
            exact_template = "/placements/{placementId}"
            for index, expected in enumerate((page, page2, page3)):
                exact = self.validate(browser.get(BASE + f"/placements/{rows[index]}", base_url=ORIGIN),
                                      exact_template)
                # The list row, plus only the group members that no list repeats; a
                # used-up segment is not one (#246 review 2 and 4).
                group, current = exact["data"]["displayGroup"], [rows[index]] if index < 2 else []
                self.assertEqual([m["placementId"] for m in group.pop("members")], [str(pid) for pid in current])
                self.assertEqual((group.pop("memberCount"), group.pop("membersTruncated")), (len(current), False))
                self.assertEqual(exact["data"], expected["data"][0])
            for path, status in ((f"/placements/{rows[0]}?page=1", 400),
                                 ("/placements/invalid", 400),
                                 (f"/placements/{identifier(9998)}", 404)):
                self.validate(browser.get(BASE + path, base_url=ORIGIN), exact_template, status)
            self.validate(browser.get(f"{PREFIX}/groups/{OTHER}/placements/{rows[0]}", base_url=ORIGIN),
                          exact_template, 404)
            self.validate(self.app.test_client().get(BASE + f"/placements/{rows[0]}", base_url=ORIGIN),
                          exact_template, 401)
            read(status=404, group=OTHER)
            read(suffix="/placements", status=404, group=OTHER)
            read(identifier(9998), status=404)
            read(identifier(9998), "/placements", status=404)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                session.execute(delete(Placement).where(Placement.group_id == GROUP, Placement.id.in_(rows)))
                session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == GROUP,
                                                            CatalogueItem.id.in_((subject, empty, unrelated))))

    def test_location_gallery_selection_is_versioned_and_scoped(self):
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        template = "/locations/{locationId}/gallery"
        subject = identifier(980)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add(Location(group_id=GROUP, id=subject, name="Gallery fixture"))
        try:
            path = f"/locations/{subject}/gallery"
            def read(status=200, group=GROUP):
                return self.validate(browser.get(f"{PREFIX}/groups/{group}" + path,
                    base_url=ORIGIN), template, status)
            def save(image, version, status=200, group=GROUP):
                return self.validate(browser.patch(f"{PREFIX}/groups/{group}" + path,
                    base_url=ORIGIN, headers={**HEADERS, "If-Match": f'"{version}"'},
                    json={"imageId": image}), template, status, method="patch")
            read(401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            initial = read()["data"]
            self.assertIsNone(initial["imageId"])
            version = initial["version"]
            save("https://example.test/room.jpg", version, 400)
            read(404, OTHER)
            save("garage", version, 404, OTHER)
            selected = save("garage", version)["data"]
            self.assertEqual(selected, {"imageId": "garage", "version": version + 1})
            self.assertEqual(read()["data"], selected)
            save("kitchen", version, 412)
            cleared = save(None, version + 1)["data"]
            self.assertEqual(cleared, {"imageId": None, "version": version + 2})
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                self.assertIsNone(session.get(Location, (GROUP, subject)).gallery_image_id)
                self.assertEqual(session.get(Container, (GROUP, BOX)).location_id, ROOM)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                from sqlalchemy import delete
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, InventoryActivity.subject_id == subject))
                session.execute(delete(Location).where(Location.group_id == GROUP, Location.id == subject))


    def test_wrong_mode_or_inventory_database_refused(self):
        with self.assertRaises(RuntimeError):
            create_local_inventory_app(self.auth, self.inventory, origin=ORIGIN, environ={})
        with self.assertRaises(ValueError):
            create_local_inventory_app(self.auth, self.auth, origin=ORIGIN, environ=MODE)


    def test_creation_with_live_permissions_and_atomic_replay(self):
        # The preceding read test disables the owner intentionally. Restore
        # only the disposable fixture; no production account is affected.
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        post = lambda path, payload, headers=HEADERS: browser.post(
            BASE + path, base_url=ORIGIN, headers=headers, json=payload)
        def check(path, payload, status=201, headers=HEADERS, media=None):
            return self.validate(post(path, payload, headers), path, status, media, method="post")
        check("/locations", {"name": "Garage annex"}, 401)
        self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                         json={"username": "owner", "password": PASSWORD}).status_code, 200)
        check("/locations", {"name": "Garage annex"}, 403, {"Origin": ORIGIN}, "application/json")
        check("/locations", {"name": "Garage annex"}, 403,
              {**HEADERS, "Origin": "https://evil.example.test"}, "application/json")
        check("/locations", {"name": "Garage annex", "groupId": str(OTHER)}, 400)
        check("/locations", {"name": ""}, 400)
        check("/locations", {"name": "Annex"}, 400, {**HEADERS, "Idempotency-Key": "a,b"})
        check("/locations", {"name": "Annex"}, 400, {**HEADERS, "If-Match": '"1"'})
        for raw in ('{"name":"one","name":"two"}', '{"name":NaN}', '[]', '{'):
            response = browser.post(BASE + "/locations", base_url=ORIGIN,
                                    headers=HEADERS, data=raw, content_type="application/json")
            self.validate(response, "/locations", 400, method="post")
        oversized = browser.post(BASE + "/locations", base_url=ORIGIN, headers=HEADERS,
                                 data='{"name":"' + "x" * 5000 + '"}', content_type="application/json")
        self.validate(oversized, "/locations", 413, method="post")
        with patch("services.boxtrack_local_auth.identity.LocalIdentityStore.check_permission", return_value=False):
            # The service captured a bound method at construction; recreate
            # composition while the permission adapter is patched.
            denied_app = create_local_inventory_app(self.auth, self.inventory, origin=ORIGIN, environ=MODE)
            denied = denied_app.test_client()
            denied.set_cookie(COOKIE, browser.get_cookie(COOKIE, domain="boxtrack.example.test").value,
                              domain="boxtrack.example.test")
            self.validate(denied.post(BASE + "/locations", base_url=ORIGIN, headers=HEADERS,
                                      json={"name": "Forbidden"}), "/locations", 403, method="post")
        foreign = browser.post(f"{PREFIX}/groups/{OTHER}/locations", base_url=ORIGIN,
                               headers=HEADERS, json={"name": "Forbidden"})
        self.validate(foreign, "/locations", 404, method="post")
        check("/containers", {}, 503)  # numbering is not inferred on demand
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            initialize_number_sequence(session, historical_next_number=10)
        key = {**HEADERS, "Idempotency-Key": "create-annex"}
        room = check("/locations", {"name": "Garage annex"}, headers=key)["data"]
        replay = check("/locations", {"name": " Garage annex "}, headers=key)["data"]
        self.assertEqual(room, replay)
        check("/locations", {"name": "Different"}, 409, key)
        item = check("/catalogue-items", {"name": "Adapter", "upc": "001234"})["data"]
        self.assertEqual(item["upc"], "001234")
        box_payload = {"description": "Sue belongings", "storedFor": "Sue",
                       "qrStatus": "unlabelled", "contentsStatus": "unknown",
                       "locationId": room["id"], "bodyColor": "black", "lidColor": "yellow"}
        box_key = {**HEADERS, "Idempotency-Key": "create-box"}
        box = check("/containers", box_payload, headers=box_key)["data"]
        self.assertEqual(box["number"], 10)
        self.assertEqual(check("/containers", box_payload, headers=box_key)["data"], box)
        check("/containers", {**box_payload, "lidColor": "red"}, 409, box_key)
        check("/containers", {"locationId": str(identifier(999))}, 404)
        with patch("services.boxtrack_application.inventory_creates.append_activity",
                   side_effect=RuntimeError("private failure")):
            check("/containers", {}, 500, {**HEADERS, "Idempotency-Key": "retry-box"})
        second = check("/containers", {}, headers={**HEADERS, "Idempotency-Key": "retry-box"})["data"]
        self.assertEqual(second["number"], 11)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(InventoryActivity).where(
                InventoryActivity.group_id == GROUP)), 4)
            self.assertEqual(session.scalar(select(func.count()).select_from(Container).where(
                Container.group_id == GROUP)), 3)
        result = browser.get(BASE + "/containers?q=Sue", base_url=ORIGIN)
        self.assertEqual(self.validate(result, "/containers")["data"], [box])
        manage_owner_sessions(self.auth, enabled=False, environ=MODE)
        check("/containers", box_payload, 401, box_key)


    def test_versioned_metadata_edits(self):
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        location = f"/locations/{ROOM}"
        item = f"/catalogue-items/{ITEM}"
        box = f"/containers/{BOX}"
        templates = {location: "/locations/{locationId}", item: "/catalogue-items/{itemId}",
                     box: "/containers/{containerId}"}

        def edit(path, payload, status=200, version='"1"', headers=HEADERS, media=None):
            supplied = dict(headers)
            if version is not None:
                supplied["If-Match"] = version
            response = browser.patch(BASE + path, base_url=ORIGIN, headers=supplied, json=payload)
            return self.validate(response, templates[path], status, media, method="patch")

        edit(box, {"label": "Renamed"}, 401)
        with patch("services.boxtrack_local_auth.throttle.time", return_value=4_000_000_000):
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
        edit(box, {"label": "Renamed"}, 403, headers={"Origin": ORIGIN}, media="application/json")
        edit(box, {"label": "Renamed"}, 403, headers={**HEADERS, "Origin": "https://evil.example.test"},
             media="application/json")
        edit(box, {"label": "Renamed"}, 428, version=None)
        for value in ("1", 'W/"1"', '*', '"1","2"', '"0"', '"01"', '"2147483648"', '""'):
            edit(box, {"label": "Renamed"}, 400, version=value)
        for payload in ({}, {"number": 99}, {"locationId": str(ROOM)}, {"label": ""}, {"groupId": str(OTHER)}):
            edit(box, payload, 400)
        edit(location, {"name": "New", "parentId": None}, 400)
        edit(item, {"name": None}, 400)
        edit(box, {"label": "Renamed"}, 400, headers={**HEADERS, "Idempotency-Key": "not-supported"})
        with patch("services.boxtrack_local_auth.identity.LocalIdentityStore.check_permission", return_value=False):
            denied_app = create_local_inventory_app(self.auth, self.inventory, origin=ORIGIN, environ=MODE)
            denied = denied_app.test_client()
            denied.set_cookie(COOKIE, browser.get_cookie(COOKIE, domain="boxtrack.example.test").value,
                              domain="boxtrack.example.test")
            self.validate(denied.patch(BASE + box, base_url=ORIGIN,
                headers={**HEADERS, "If-Match": '"1"'}, json={"label": "Forbidden"}),
                templates[box], 403, method="patch")
        foreign = browser.patch(f"{PREFIX}/groups/{OTHER}/containers/{BOX}", base_url=ORIGIN,
                                headers={**HEADERS, "If-Match": '"1"'}, json={"label": "Forbidden"})
        self.validate(foreign, templates[box], 404, method="patch")
        absent = browser.patch(BASE + f"/containers/{identifier(999)}", base_url=ORIGIN,
                               headers={**HEADERS, "If-Match": '"1"'}, json={"label": "Missing"})
        self.validate(absent, templates[box], 404, method="patch")

        renamed = edit(location, {"name": "Garage renamed"})["data"]
        self.assertEqual((renamed["version"], renamed["name"]), (2, "Garage renamed"))
        updated = edit(item, {"upc": "000123", "category": "Tools"})["data"]
        self.assertEqual((updated["version"], updated["name"], updated["upc"]), (2, "Cable", "000123"))
        cleared = edit(item, {"upc": None}, version='"2"')["data"]
        self.assertIsNone(cleared["upc"])
        self.assertEqual(cleared["category"], "Tools")
        self.assertEqual(cleared["version"], 3)

        first = edit(box, {"label": "Renamed", "bodyColor": "blue", "lidColor": "red"})["data"]
        self.assertEqual((first["number"], first["version"], first["locationId"]), (1, 2, str(ROOM)))
        edit(box, {"label": "Stale change"}, 412)
        with patch("services.boxtrack_application.inventory_updates.append_activity",
                   side_effect=RuntimeError("private failure")):
            edit(box, {"label": "Rolled back"}, 500, version='"2"')
        self.assertEqual(self.validate(browser.get(BASE + box, base_url=ORIGIN),
                                       templates[box])["data"], first)
        noop = edit(box, {"label": "Renamed"}, version='"2"')["data"]
        self.assertEqual(noop["version"], 3)
        self.assertEqual(noop["description"], "Camping supplies")
        self.assertEqual(noop["lidColor"], "red")
        self.assertEqual(self.validate(browser.get(BASE + box, base_url=ORIGIN),
                                       templates[box])["data"], noop)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            history = session.scalars(select(InventoryActivity).where(
                InventoryActivity.group_id == GROUP, InventoryActivity.kind == "metadata_changed")).all()
            self.assertEqual(len(history), 5)
            self.assertTrue(all(event.actor_id == self.owner.account_id for event in history))
            self.assertNotIn("Rolled back", str([event.details for event in history]))
            self.assertEqual(session.scalar(select(Placement.quantity).where(
                Placement.group_id == GROUP, Placement.id == PLACEMENT)), 2)
        manage_owner_sessions(self.auth, enabled=False, environ=MODE)
        edit(box, {"label": "Revoked"}, 401, version='"3"')


    def test_stock_movement_and_replay(self):
        # Separate records from the existing metadata fixture.
        first, second, box, other_box, item, foreign_room = (identifier(n) for n in range(100, 106))
        with inventory_session(self.inventory, authorized_group_id=OTHER) as session:
            session.add(Location(group_id=OTHER, id=foreign_room, name="Foreign secret"))
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add_all([Location(group_id=GROUP, id=first, name="Packing shelf"),
                             Location(group_id=GROUP, id=second, name="Storage shelf"),
                             CatalogueItem(group_id=GROUP, id=item, name="Movement fixture")])
            session.flush()
            session.add_all([Container(group_id=GROUP, id=box, number=100, location_id=first),
                             Container(group_id=GROUP, id=other_box, number=101, location_id=first)])
            before = session.scalar(select(func.count()).select_from(InventoryActivity).where(
                InventoryActivity.group_id == GROUP))
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        packed_path = f"/containers/{box}/placements"
        packed_template = "/containers/{containerId}/placements"
        move_path = f"/containers/{box}/relocate"
        move_template = "/containers/{containerId}/relocate"
        transfer_template = "/placements/{placementId}/transfer"

        def post(path, template, payload, status=200, *, version=None, key=None, headers=HEADERS, media=None):
            headers = dict(headers)
            if version is not None:
                headers["If-Match"] = version
            if key is not None:
                headers["Idempotency-Key"] = key
            response = browser.post(BASE + path, base_url=ORIGIN, headers=headers, json=payload)
            return self.validate(response, template, status, media, method="post")

        stock = {"itemId": str(item), "quantity": 5, "notes": "Fixture notes"}
        post(packed_path, packed_template, stock, 401, key="pack")
        with patch("services.boxtrack_local_auth.throttle.time", return_value=3_000_000_000):
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
        post(packed_path, packed_template, stock, 403, headers={"Origin": ORIGIN}, media="application/json")
        post(packed_path, packed_template, stock, 400, version='"1"')
        for qty in (0, -1, True, 1.5):
            post(packed_path, packed_template, {**stock, "quantity": qty}, 400)
        packed = post(packed_path, packed_template, stock, 201, key="pack")["data"]
        self.assertEqual((packed["quantity"], packed["version"], packed["containerId"]), (5, 1, str(box)))
        self.assertEqual(post(packed_path, packed_template, stock, 201, key="pack")["data"], packed)
        post(packed_path, packed_template, {**stock, "quantity": 6}, 409, key="pack")
        source = f"/placements/{packed['id']}/transfer"
        unpack = {"quantity": 2, "locationId": str(second)}
        post(source, transfer_template, unpack, 428)
        post(source, transfer_template, unpack, 400, version="1")
        post(source, transfer_template, {**unpack, "containerId": str(other_box)}, 400, version='"1"')
        post(source, transfer_template, {"quantity": 6, "locationId": str(second)}, 409, version='"1"')
        post(source, transfer_template, {"quantity": 1, "containerId": str(box)}, 409, version='"1"')
        post(source, transfer_template, {"quantity": 1, "locationId": str(foreign_room)}, 404, version='"1"')

        split = post(source, transfer_template, unpack, version='"1"', key="unpack")["data"]
        self.assertEqual((split["remaining"]["id"], split["remaining"]["quantity"],
                          split["remaining"]["version"]), (packed["id"], 3, 2))
        loose = split["destination"]
        self.assertNotEqual(loose["id"], packed["id"])
        self.assertEqual((loose["quantity"], loose["version"], loose["containerId"], loose["locationId"]),
                         (2, 1, None, str(second)))
        self.assertEqual(loose["notes"], stock["notes"])
        self.assertEqual(post(source, transfer_template, unpack, version='"1"', key="unpack")["data"], split)
        post(source, transfer_template, unpack, 412, version='"1"')
        post(source, transfer_template, {**unpack, "quantity": 1}, 409, version='"1"', key="unpack")

        destination = {"quantity": 2, "containerId": str(other_box)}
        loose_path = f"/placements/{loose['id']}/transfer"
        with patch("services.boxtrack_application.stock_transfers.append_activity",
                   side_effect=RuntimeError("private rollback")):
            post(loose_path, transfer_template, destination, 500, version='"1"', key="repack")
        repacked = post(loose_path, transfer_template, destination, version='"1"', key="repack")["data"]
        self.assertIsNone(repacked["remaining"])
        self.assertEqual((repacked["destination"]["id"], repacked["destination"]["quantity"],
                          repacked["destination"]["version"], repacked["destination"]["locationId"]),
                         (loose["id"], 2, 2, None))
        self.assertEqual(post(loose_path, transfer_template, destination, version='"1"', key="repack")["data"], repacked)

        post(move_path, move_template, {"locationId": str(first)}, 409, version='"1"')
        post(move_path, move_template, {"locationId": str(foreign_room)}, 404, version='"1"')
        moved = post(move_path, move_template, {"locationId": str(second)}, version='"1"', key="relocate")["data"]
        self.assertEqual((moved["number"], moved["version"], moved["locationId"]), (100, 2, str(second)))
        self.assertEqual(post(move_path, move_template, {"locationId": str(second)},
                              version='"1"', key="relocate")["data"], moved)
        post(move_path, move_template, {"locationId": str(first)}, 412, version='"1"')
        contents = self.validate(browser.get(BASE + packed_path, base_url=ORIGIN), packed_template)["data"]
        self.assertEqual(contents, [split["remaining"]])
        matches = self.validate(browser.get(BASE + "/search?q=Movement%20fixture", base_url=ORIGIN),
                                "/search")["data"]
        self.assertEqual(sum(match["placement"]["quantity"] for match in matches), 5)
        self.assertEqual({match["container"]["id"]: match["effectiveLocationId"] for match in matches},
                         {str(box): str(second), str(other_box): str(first)})
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(InventoryActivity).where(
                InventoryActivity.group_id == GROUP)), before + 4)
            self.assertEqual(session.scalar(select(func.sum(Placement.quantity)).where(
                Placement.group_id == GROUP, Placement.item_id == item)), 5)
        with patch("services.boxtrack_local_auth.identity.LocalIdentityStore.check_permission", return_value=False):
            denied_app = create_local_inventory_app(self.auth, self.inventory, origin=ORIGIN, environ=MODE)
            denied = denied_app.test_client()
            denied.set_cookie(COOKIE, browser.get_cookie(COOKIE, domain="boxtrack.example.test").value,
                              domain="boxtrack.example.test")
            self.validate(denied.post(BASE + move_path, base_url=ORIGIN,
                headers={**HEADERS, "If-Match": '"1"', "Idempotency-Key": "relocate"},
                json={"locationId": str(second)}), move_template, 403, method="post")
        manage_owner_sessions(self.auth, enabled=False, environ=MODE)
        post(source, transfer_template, unpack, 401, version='"1"', key="unpack")


    def test_z_physical_confirmation_is_explicit_and_invalidated_by_relocation(self):
        # Run after the original shared fixtures' count assertions. Independent
        # synthetic records; no modification of the original BOX or placement.
        box, first, second = (identifier(n) for n in range(200, 203))
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add_all([Location(group_id=GROUP, id=first, name="Confirmation shelf"),
                             Location(group_id=GROUP, id=second, name="Other shelf")])
            session.flush()
            session.add(Container(group_id=GROUP, id=box, number=300, location_id=first))
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        path = f"/containers/{box}/confirmation"
        template = "/containers/{containerId}/confirmation"
        body = {"locationId": str(first)}

        def read(status=200):
            return self.validate(browser.get(BASE + path, base_url=ORIGIN), template, status)
        def confirm(payload=body, status=200, version='"1"', key="sighting", headers=HEADERS, media=None):
            supplied = {**headers, "Idempotency-Key": key}
            if version is not None:
                supplied["If-Match"] = version
            return self.validate(browser.post(BASE + path, base_url=ORIGIN,
                                 headers=supplied, json=payload), template, status, media, method="post")

        location_template = "/locations/{locationId}/containers"
        def boxes_at(location, status=200, query="", group=GROUP):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}/locations/{location}/containers" + query,
                                 base_url=ORIGIN), location_template, status)

        boxes_at(first, 401)
        read(401)
        confirm(status=401)
        with patch("services.boxtrack_local_auth.throttle.time", return_value=5_000_000_000):
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
        self.assertEqual(read()["data"], {"confirmation": None})
        initial = boxes_at(first, query="?pageSize=1")
        self.assertEqual(initial["meta"]["totalCount"], 1)
        self.assertEqual(initial["data"][0]["container"]["id"], str(box))
        self.assertIsNone(initial["data"][0]["confirmation"])
        self.assertEqual(boxes_at(first, query="?page=2&pageSize=1")["data"], [])
        self.assertEqual(boxes_at(second)["meta"]["totalCount"], 0)
        boxes_at(identifier(9999), 404)
        boxes_at(ROOM, 404, group=OTHER)
        boxes_at(first, 400, "?page=1&page=2")
        self.validate(browser.get(BASE + path + "?actorId=spoof", base_url=ORIGIN), template, 400)
        confirm(status=403, headers={"Origin": ORIGIN}, media="application/json")
        confirm(status=428, version=None)
        confirm({"locationId": str(first), "recordedAt": "2020-01-01T00:00:00Z"}, 400)
        confirm({"locationId": str(second)}, 409)
        self.assertEqual(read()["data"], {"confirmation": None})
        foreign = browser.get(f"{PREFIX}/groups/{OTHER}/containers/{BOX}/confirmation", base_url=ORIGIN)
        self.validate(foreign, template, 404)
        foreign_post = browser.post(f"{PREFIX}/groups/{OTHER}/containers/{BOX}/confirmation",
                                    base_url=ORIGIN, headers={**HEADERS, "If-Match": '"1"'},
                                    json={"locationId": str(ROOM)})
        self.validate(foreign_post, template, 404, method="post")
        with patch("services.boxtrack_application.inventory_updates.append_activity",
                   side_effect=RuntimeError("private failure")):
            confirm(status=500)
        self.assertIsNone(read()["data"]["confirmation"])
        result = confirm()["data"]
        summary = result["confirmation"]
        self.assertEqual(set(result), {"container", "confirmation"})
        self.assertEqual(set(summary), {"locationId", "version", "recordedAt"})
        self.assertEqual((summary["locationId"], summary["version"]), (str(first), 2))
        self.assertEqual(result["container"]["version"], 2)
        self.assertEqual(result["container"]["locationId"], str(first))
        self.assertEqual(read()["data"]["confirmation"], summary)
        self.assertEqual(boxes_at(first)["data"][0]["confirmation"], summary)
        self.assertEqual(confirm()["data"], result)
        confirm(status=412, key="different-sighting")
        confirm({"locationId": str(second)}, 409)
        # Metadata revisions do not invalidate the location sighting.
        detail = f"/containers/{box}"
        self.validate(browser.patch(BASE + detail, base_url=ORIGIN,
                      headers={**HEADERS, "If-Match": '"2"'}, json={"label": "Renamed"}),
                      "/containers/{containerId}", method="patch")
        self.assertEqual(read()["data"]["confirmation"], summary)
        for version, destination in ((3, second), (4, first)):
            self.validate(browser.post(BASE + detail + "/relocate", base_url=ORIGIN,
                          headers={**HEADERS, "If-Match": f'"{version}"'},
                          json={"locationId": str(destination)}),
                          "/containers/{containerId}/relocate", method="post")
            self.assertIsNone(read()["data"]["confirmation"])
            self.assertEqual(boxes_at(destination)["data"][0]["container"]["id"], str(box))
            self.assertIsNone(boxes_at(destination)["data"][0]["confirmation"])
            self.assertEqual(boxes_at(second if destination == first else first)["data"], [])
        # Receipt is the original historical result, not a fresh confirmation.
        self.assertEqual(confirm()["data"], result)
        self.assertIsNone(read()["data"]["confirmation"])
        with patch("services.boxtrack_local_auth.identity.LocalIdentityStore.check_permission", return_value=False):
            denied_app = create_local_inventory_app(self.auth, self.inventory, origin=ORIGIN, environ=MODE)
            denied = denied_app.test_client()
            denied.set_cookie(COOKIE, browser.get_cookie(COOKIE, domain="boxtrack.example.test").value,
                              domain="boxtrack.example.test")
            self.validate(denied.post(BASE + path, base_url=ORIGIN,
                         headers={**HEADERS, "If-Match": '"1"', "Idempotency-Key": "sighting"},
                         json=body), template, 403, method="post")
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            events = session.scalars(select(InventoryActivity).where(
                InventoryActivity.group_id == GROUP, InventoryActivity.subject_id == box,
                InventoryActivity.kind == "physical_confirm")).all()
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].actor_id, self.owner.account_id)
        manage_owner_sessions(self.auth, enabled=False, environ=MODE)
        read(401)
        confirm(status=401)


    def test_zz_label_resolution_is_scoped_typed_and_read_only(self):
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        route = "/labels/resolve"
        def lookup(code, status=200, group=GROUP):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}" + route,
                base_url=ORIGIN, query_string={"code": code}), route, status)
        box_code = f"boxtrack:v1:{GROUP}:container:{BOX}"
        room_code = f"boxtrack:v1:{GROUP}:location:{ROOM}"
        lookup(box_code, 401)
        with patch("services.boxtrack_local_auth.throttle.time", return_value=6_000_000_000):
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            before = session.scalar(select(func.count()).select_from(InventoryActivity).where(
                InventoryActivity.group_id == GROUP))
        box = lookup(box_code)["data"]
        self.assertEqual(box["kind"], "container")
        self.assertEqual(box["container"]["id"], str(BOX))
        room = lookup(room_code)["data"]
        self.assertEqual(room["kind"], "location")
        self.assertEqual(room["location"]["id"], str(ROOM))
        # Same resource IDs exist in both groups. A foreign QR must not
        # resolve to the local copy even when the request path is local.
        missing = lookup(f"boxtrack:v1:{GROUP}:container:{identifier(9999)}", 404)
        foreign = lookup(f"boxtrack:v1:{OTHER}:container:{BOX}", 404)
        denied = lookup(f"boxtrack:v1:{OTHER}:container:{BOX}", 404, group=OTHER)
        for value in (missing, foreign, denied):
            value.pop("requestId", None)
        self.assertEqual(missing, foreign)
        self.assertEqual(missing, denied)
        lookup(f"boxtrack:v1:{GROUP}:location:{BOX}", 404)
        for code in ("https://legacy.invalid/?box=42", "000123", box_code + "\\n",
                     box_code.replace("v1", "v2"), box_code.upper(), "x" * 101):
            lookup(code, 400)
        for query in ("", "?code=x&code=y", "?code=x&groupId=spoof"):
            self.validate(browser.get(BASE + route + query, base_url=ORIGIN), route, 400)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(InventoryActivity).where(
                InventoryActivity.group_id == GROUP)), before)
        manage_owner_sessions(self.auth, enabled=False, environ=MODE)
        lookup(box_code, 401)

    def test_packing_session_http_contract_etag_and_transfer_out(self):
        """Phase 3b-1 (#215): session endpoints, conflict reason, ETag/304, transfer_out."""
        from sqlalchemy import delete, or_
        from services.boxtrack_persistence.models import (ContainerPackingState, PackingAddition,
                                                          PackingContinuation, PackingSessionBox)
        manage_owner_sessions(self.auth, enabled=True, environ=MODE)
        browser = self.app.test_client()
        item, first, second, aside = identifier(9301), identifier(9302), identifier(9303), identifier(9304)
        with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
            session.add_all([CatalogueItem(group_id=GROUP, id=item, name="Session fixture"),
                             Location(group_id=GROUP, id=aside, name="Sort pile"),
                             Container(group_id=GROUP, id=first, number=9302),
                             Container(group_id=GROUP, id=second, number=9303)])
        def get(status=200, group=GROUP):
            return self.validate(browser.get(f"{PREFIX}/groups/{group}/packing-session", base_url=ORIGIN),
                                 "/packing-session", status)
        def post(suffix, template, body, status=200, headers=HEADERS, group=GROUP, query=""):
            response = browser.post(f"{PREFIX}/groups/{group}/packing-session{suffix}{query}", base_url=ORIGIN,
                                    headers=headers, json=body)
            if response.status_code == 403 and headers is not HEADERS:
                return response
            return self.validate(response, "/packing-session" + template, status, method="post")
        state_template = "/containers/{containerId}/packing-state"
        def box_state(box, etag=None, status=200):
            response = browser.get(f"{BASE}/containers/{box}/packing-state", base_url=ORIGIN,
                                   headers={"If-None-Match": etag} if etag else {})
            if status == 304:
                self.assertEqual((response.status_code, response.get_data()), (304, b""))
                self.assertEqual(response.headers["ETag"], etag)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                return None, etag
            body = self.validate(response, state_template, status)
            return body["data"] if status == 200 else body, response.headers.get("ETag")
        try:
            get(401)
            self.assertEqual(browser.post(AUTH + "/login", base_url=ORIGIN, headers=HEADERS,
                json={"username": "owner", "password": PASSWORD}).status_code, 200)
            self.assertEqual(get()["data"], {"sessionId": None, "area": None, "activeBoxId": None, "boxes": []})
            open_body = {"containerId": str(first), "expectedSessionId": None}
            # Same protection as the legacy continuation POST.
            self.assertEqual(post("/boxes", "/boxes", open_body, headers={"Origin": ORIGIN}).status_code, 403)
            post("/boxes", "/boxes", open_body, 400, headers={**HEADERS, "Idempotency-Key": "no"})
            post("/boxes", "/boxes", open_body, 400, query="?x=1")
            post("/boxes", "/boxes", {"containerId": str(first)}, 400)
            post("/boxes", "/boxes", {**open_body, "containerId": str(identifier(9399))}, 404)
            before_open, empty_tag = box_state(first)
            self.assertEqual(before_open, {"containerId": str(first), "state": "empty", "packingBy": [], "closed": None,
                                           "itemKinds": 0, "countedUnits": 0})
            box_state(first, empty_tag, 304)  # no change -> 304
            box_state(identifier(9399), status=404)
            started = post("/boxes", "/boxes", open_body)["data"]
            opened, open_tag = box_state(first, empty_tag)  # open -> new ETag
            self.assertNotEqual(open_tag, empty_tag)
            self.assertEqual({"containerId": str(first), **{k: v for k, v in started["boxes"][0].items() if k not in ("box", "openedAt")}},
                             opened)  # same projection as the session read
            token = started["sessionId"]
            self.assertEqual([b["state"] for b in started["boxes"]], ["packing"])
            self.assertEqual(started["boxes"][0]["packingBy"][0]["displayName"], "owner")
            stale = post("/boxes", "/boxes", {"containerId": str(second), "expectedSessionId": None}, 409)
            self.assertEqual(stale["reason"], "session_changed")
            # The legacy continuation endpoint keeps its exact conflict body (no reason).
            legacy = browser.post(BASE + "/packing-continuation", base_url=ORIGIN, headers=HEADERS,
                                  json={"containerId": None, "expectedSessionId": None})
            self.assertEqual(legacy.status_code, 409)
            self.assertEqual(set(legacy.json), {"type", "title", "status", "detail", "code", "errors", "requestId"})
            both = post("/boxes", "/boxes", {"containerId": str(second), "expectedSessionId": token})["data"]
            self.assertEqual((both["sessionId"], both["activeBoxId"]), (token, str(second)))
            self.assertEqual(post("/active", "/active", {"containerId": str(first), "expectedSessionId": token})
                             ["data"]["activeBoxId"], str(first))
            post("/area", "/area", {"locationId": str(identifier(9398)), "expectedSessionId": token}, 404)
            self.assertEqual(post("/area", "/area", {"locationId": str(aside), "expectedSessionId": token})
                             ["data"]["area"]["name"], "Sort pile")
            # Legacy GET still shows the active box with its original shape.
            legacy_view = self.validate(browser.get(BASE + "/packing-continuation", base_url=ORIGIN),
                                        "/packing-continuation")["data"]
            self.assertEqual((set(legacy_view), legacy_view["sessionId"]), ({"box", "sessionId"}, token))
            self.assertNotIn("state", legacy_view["box"])
            # Acquire into a non-active open box, then poll its contents with ETag/304.
            added = browser.post(f"{BASE}/containers/{second}/placements", base_url=ORIGIN,
                headers={**HEADERS, "Idempotency-Key": "session-acquire"},
                json={"itemId": str(item), "quantity": 3, "packingSessionId": token})
            self.assertEqual(added.status_code, 201, added.get_data(as_text=True))
            placement = added.json["data"]
            stock_path = f"{BASE}/containers/{second}/stock"
            stock_template = "/containers/{containerId}/stock"
            initial = browser.get(stock_path, base_url=ORIGIN)
            self.validate(initial, stock_template)
            etag = initial.headers["ETag"]
            self.assertTrue(etag.startswith('"') and etag.endswith('"'))
            again = browser.get(stock_path, base_url=ORIGIN)
            self.assertEqual(again.headers["ETag"], etag)  # stable despite a new request ID
            unchanged = browser.get(stock_path, base_url=ORIGIN, headers={"If-None-Match": etag})
            self.assertEqual((unchanged.status_code, unchanged.get_data(), unchanged.headers["ETag"]), (304, b"", etag))
            self.assertEqual(unchanged.headers["Cache-Control"], "no-store")
            # Set aside part of it with the session token: transfer_out (loose location).
            moved = browser.post(f"{BASE}/placements/{placement['id']}/transfer", base_url=ORIGIN,
                headers={**HEADERS, "Idempotency-Key": "session-aside", "If-Match": f'"{placement["version"]}"'},
                json={"quantity": 1, "locationId": str(aside), "packingSessionId": token})
            self.assertEqual(moved.status_code, 200, moved.get_data(as_text=True))
            changed = browser.get(stock_path, base_url=ORIGIN, headers={"If-None-Match": etag})
            self.validate(changed, stock_template)
            self.assertNotEqual(changed.headers["ETag"], etag)
            self.assertEqual(changed.json["data"][0]["placement"]["quantity"], 2)
            history = self.validate(browser.get(f"{BASE}/packing-continuation/{token}/additions", base_url=ORIGIN),
                                    "/packing-continuation/{sessionId}/additions")["data"]
            self.assertEqual([entry["kind"] for entry in history], ["transfer_out", "acquire"])
            # Amendment 3: the addition's box (source for transfer_out) and the current category.
            self.assertEqual([(entry["containerId"], entry["itemCategory"]) for entry in history],
                             [(str(second), None), (str(second), None)])
            undone = browser.post(f"{BASE}/packing-additions/{history[0]['id']}/undo", base_url=ORIGIN,
                headers={**HEADERS, "Idempotency-Key": "undo-aside"}, json={"packingSessionId": token})
            self.assertEqual(undone.status_code, 200, undone.get_data(as_text=True))
            self.assertEqual(browser.get(stock_path, base_url=ORIGIN).json["data"][0]["placement"]["quantity"], 3)
            # Packing state ETag across close, add and empty (box version unchanged by state).
            packing, packing_tag = box_state(second)
            self.assertEqual((packing["state"], packing["itemKinds"], packing["countedUnits"]), ("packing", 1, 3))
            box_state(second, packing_tag, 304)
            # Counts change while the state stays "packing": the ETag must change too.
            more = browser.post(f"{BASE}/containers/{second}/placements", base_url=ORIGIN,
                headers={**HEADERS, "Idempotency-Key": "count-change"},
                json={"itemId": str(item), "quantity": 2, "packingSessionId": token})
            self.assertEqual(more.status_code, 201, more.get_data(as_text=True))
            recounted, recount_tag = box_state(second, packing_tag)
            self.assertEqual((recounted["state"], recounted["itemKinds"], recounted["countedUnits"]), ("packing", 1, 5))
            self.assertNotEqual(recount_tag, packing_tag)
            session_entry = next(b for b in get()["data"]["boxes"] if b["box"]["id"] == str(second))
            self.assertEqual((session_entry["itemKinds"], session_entry["countedUnits"]), (1, 5))
            packing_tag = recount_tag
            post(f"/boxes/{second}/close", "/boxes/{containerId}/close", {"expectedSessionId": token})
            closed_state, closed_tag = box_state(second, packing_tag)  # close -> new ETag
            self.assertEqual((closed_state["state"], closed_state["closed"]["byName"]), ("closed", "owner"))
            self.assertNotEqual(closed_tag, packing_tag)
            box_state(second, closed_tag, 304)
            plain_add = browser.post(f"{BASE}/containers/{second}/placements", base_url=ORIGIN,
                headers={**HEADERS, "Idempotency-Key": "plain-add"}, json={"itemId": str(item), "quantity": 1})
            self.assertEqual(plain_add.status_code, 201, plain_add.get_data(as_text=True))
            reopened, reopened_tag = box_state(second, closed_tag)  # add into a closed box -> reopened, new ETag
            self.assertEqual((reopened["state"], reopened["closed"]), ("open", None))
            for row in browser.get(stock_path, base_url=ORIGIN).json["data"]:
                emptied = browser.post(f"{BASE}/placements/{row['placement']['id']}/transfer", base_url=ORIGIN,
                    headers={**HEADERS, "Idempotency-Key": "empty-" + row["placement"]["id"],
                             "If-Match": f'"{row["placement"]["version"]}"'},
                    json={"quantity": row["placement"]["quantity"], "locationId": str(aside)})
                self.assertEqual(emptied.status_code, 200, emptied.get_data(as_text=True))
            empty_state, emptied_tag = box_state(second, reopened_tag)  # empty -> new ETag
            self.assertEqual(empty_state["state"], "empty")
            self.assertNotEqual(emptied_tag, reopened_tag)
            # Batch read for list badges: order kept, duplicates once, unknown IDs omitted.
            states_path = f"{BASE}/packing-states"
            batch = browser.get(states_path, base_url=ORIGIN, query_string=[
                ("containerId", str(second)), ("containerId", str(identifier(9397))),
                ("containerId", str(first)), ("containerId", str(second))])
            listed = self.validate(batch, "/packing-states")["data"]
            self.assertEqual(listed, [box_state(second)[0], box_state(first)[0]])
            for query in ([], [("containerId", str(first))] * 101, [("containerId", "not-a-uuid")],
                          [("containerId", str(first)), ("page", "1")]):
                self.validate(browser.get(states_path, base_url=ORIGIN, query_string=query), "/packing-states", 400)
            self.validate(browser.get(f"{PREFIX}/groups/{OTHER}/packing-states", base_url=ORIGIN,
                query_string=[("containerId", str(first))]), "/packing-states", 404)
            self.assertEqual(len(self.validate(browser.get(states_path, base_url=ORIGIN,
                query_string=[("containerId", str(first))] * 100), "/packing-states")["data"]), 1)
            # Box records themselves stay unchanged (no state fields).
            detail = self.validate(browser.get(f"{BASE}/containers/{second}", base_url=ORIGIN), "/containers/{containerId}")
            self.assertNotIn("state", detail["data"])
            # Close (household state), reopen manually, then finish closing the rest.
            closed = post(f"/boxes/{second}/close", "/boxes/{containerId}/close", {"expectedSessionId": token})["data"]
            self.assertEqual([b["box"]["id"] for b in closed["boxes"]], [str(first)])
            post(f"/boxes/{second}/reopen", "/boxes/{containerId}/reopen", {"expectedSessionId": token})
            post("/finish", "/finish", {"expectedSessionId": token, "closeBoxes": "yes"}, 400)
            finished = post("/finish", "/finish", {"expectedSessionId": token, "closeBoxes": True})["data"]
            self.assertEqual(finished, {"sessionId": None, "area": None, "activeBoxId": None, "boxes": []})
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                self.assertIsNotNone(session.get(ContainerPackingState, (GROUP, first)))
                self.assertIsNone(session.get(ContainerPackingState, (GROUP, second)))
            self.assertEqual(self.validate(browser.get(BASE + "/packing-continuation", base_url=ORIGIN),
                                           "/packing-continuation")["data"], {"box": None, "sessionId": None})
            get(404, OTHER)
            post("/boxes", "/boxes", open_body, 404, group=OTHER)
            self.validate(browser.get(f"{PREFIX}/groups/{OTHER}/containers/{first}/packing-state", base_url=ORIGIN),
                          state_template, 404)
        finally:
            with inventory_session(self.inventory, authorized_group_id=GROUP) as session:
                ids = (first, second)
                session.execute(delete(PackingAddition).where(PackingAddition.group_id == GROUP,
                                                              PackingAddition.item_id == item))
                session.execute(delete(PackingContinuation).where(PackingContinuation.group_id == GROUP,
                                                                  PackingContinuation.container_id.in_(ids)))
                session.execute(delete(PackingSessionBox).where(PackingSessionBox.group_id == GROUP,
                                                                PackingSessionBox.container_id.in_(ids)))
                session.execute(delete(ContainerPackingState).where(ContainerPackingState.group_id == GROUP,
                                                                    ContainerPackingState.container_id.in_(ids)))
                session.execute(delete(Placement).where(Placement.group_id == GROUP, Placement.item_id == item))
                session.execute(delete(InventoryActivity).where(InventoryActivity.group_id == GROUP, or_(
                    InventoryActivity.subject_id.in_(ids), InventoryActivity.details["itemId"].as_string() == str(item))))
                session.execute(delete(Container).where(Container.group_id == GROUP, Container.id.in_(ids)))
                session.execute(delete(Location).where(Location.group_id == GROUP, Location.id == aside))
                session.execute(delete(CatalogueItem).where(CatalogueItem.group_id == GROUP, CatalogueItem.id == item))
            manage_owner_sessions(self.auth, enabled=False, environ=MODE)
