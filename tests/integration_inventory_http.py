"""Isolated HTTP contract tests; never import a production authenticator.

The official GroundCore 0.7.3 package is installed by the dedicated workflow.
HTTP token-boundary tests use real, ephemeral ES256 keys. Other contract tests
use synthetic access decisions; no live GroundCore authorization is claimed.
"""
import datetime as dt
import json
import re
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import UUID

import jwt
import yaml
from cryptography.hazmat.primitives.asymmetric import ec
from flask import Flask
from groundcore.auth import TokenOptions, require_enrolled, verify_access_token
from groundcore.errors import ApiError, ErrorCode
from jsonschema import Draft202012Validator, FormatChecker

from services.boxtrack_application.inventory_reads import (
    InventoryAccessUnavailable, InventoryNotFound, InventoryReadService,
)
from services.boxtrack_http.inventory_reads import PREFIX, create_inventory_read_blueprint
from services.boxtrack_persistence.inventory import Page
from services.boxtrack_application.records import CONTAINER_DETAIL_FIELDS

ROOT = Path(__file__).resolve().parents[1]
ACCOUNT = UUID("018f0000-0000-7000-8000-000000000001")
GROUP = UUID("018f0000-0000-7000-8000-000000000002")
OTHER = UUID("018f0000-0000-7000-8000-000000000003")
BOX = UUID("018f0000-0000-7000-8000-000000000004")
ITEM = UUID("018f0000-0000-7000-8000-000000000005")
PLACE = UUID("018f0000-0000-7000-8000-000000000006")
BASE = f"{PREFIX}/groups/{GROUP}"
LOCATION = {"id": str(PLACE), "groupId": str(GROUP), "name": "Garage", "parentId": None, "version": 1}
CONTAINER = {"id": str(BOX), "groupId": str(GROUP), "number": 1, "label": None,
             "locationId": str(PLACE), "description": None, "moveStatus": None, "version": 1,
             **dict.fromkeys(CONTAINER_DETAIL_FIELDS)}
CATALOGUE = {"id": str(ITEM), "groupId": str(GROUP), "name": "Cable", "upc": None, "category": None, "version": 1}
PLACEMENT = {"id": str(PLACE), "groupId": str(GROUP), "itemId": str(ITEM), "quantity": 2,
             "containerId": str(BOX), "locationId": None, "locationNote": None, "notes": None, "version": 1}
MATCH = {"item": CATALOGUE, "placement": PLACEMENT, "container": CONTAINER,
         "effectiveLocationId": str(PLACE)}


class HttpContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = yaml.safe_load((ROOT / "spec/boxtrack-cloud-openapi.yaml").read_text())
        cls.route = json.loads((ROOT / "deploy/gateway/routes/boxtrack.json").read_text())

    def setUp(self):
        self.service = Mock(spec=InventoryReadService)
        self.authenticate = Mock(return_value=ACCOUNT)
        self.app = Flask(__name__, static_folder=None)
        self.app.register_blueprint(create_inventory_read_blueprint(
            self.service, authenticate=self.authenticate))
        self.client = self.app.test_client()
        self.scope = {"account_id": ACCOUNT, "group_id": GROUP}

    def validate(self, response, path, status=200):
        operation = self.spec["paths"][path]["get"]
        expected = operation["responses"][str(status)]
        if "$ref" in expected:
            expected = self.spec["components"]["responses"][expected["$ref"].rsplit("/", 1)[-1]]
        media = "application/json" if status == 200 else "application/problem+json"
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.mimetype, media)
        schema = expected["content"][media]["schema"]
        Draft202012Validator(
            {**schema, "components": self.spec["components"]},
            format_checker=FormatChecker(),
        ).validate(response.get_json())
        body = response.get_json()
        request_id = body["meta"]["requestId"] if status == 200 else body["requestId"]
        self.assertEqual(response.headers["X-Request-Id"], request_id)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        return body

    def test_route_set_matches_generated_spec_and_staged_gateway(self):
        actual = {re.sub(r"<(group_id|container_id)>",
                         lambda match: {"group_id": "{groupId}", "container_id": "{containerId}"}[match[1]],
                         rule.rule.removeprefix(PREFIX))
                  for rule in self.app.url_map.iter_rules()}
        self.assertEqual(actual, {path for path, methods in self.spec["paths"].items() if "get" in methods})
        self.assertEqual(set(self.spec["paths"]), {entry["path"] for entry in self.route["routes"]})
        for suffix in (f"/locations/{PLACE}", f"/catalogue-items/{ITEM}"):
            self.assertEqual(self.client.patch(BASE + suffix).status_code, 404)
        self.assertEqual(self.client.post(BASE + f"/placements/{PLACE}/transfer").status_code, 404)
        self.assertEqual(self.client.post(BASE + f"/containers/{BOX}/relocate").status_code, 404)
        self.assertEqual(self.client.post(BASE + f"/containers/{BOX}/placements").status_code, 405)
        self.assertEqual(self.client.get(PREFIX + "/locations").status_code, 404)

    def test_optional_container_search_without_placements(self):
        record = {**CONTAINER, "storedFor": "Sue", "qrStatus": "unlabelled",
                  "contentsStatus": "unknown"}
        self.service.containers.return_value = Page((record,), 1, 1, 50)
        response = self.client.get(BASE + "/containers?q=Sue")
        self.assertEqual(self.validate(response, "/groups/{groupId}/containers")["data"], [record])
        self.service.containers.assert_called_once_with(**self.scope, page=1, page_size=50, query="Sue")
        for suffix in ("?q=", "?q=%20", "?q=a&q=b", "?q=" + "x" * 201):
            self.validate(self.client.get(BASE + "/containers" + suffix), "/groups/{groupId}/containers", 400)
        self.assertEqual(self.service.containers.call_count, 1)
        self.assertEqual(self.client.patch(BASE + f"/containers/{BOX}").status_code, 405)

    def test_all_six_operations_match_schema_and_forward_selected_scope(self):
        cases = (
            ("locations", "/locations", "/locations", LOCATION),
            ("containers", "/containers", "/containers", CONTAINER),
            ("catalogue_items", "/catalogue-items", "/catalogue-items", CATALOGUE),
            ("container_placements", f"/containers/{BOX}/placements",
             "/containers/{containerId}/placements", PLACEMENT),
            ("search", "/search?q=cable", "/search", MATCH),
        )
        for method, suffix, template, value in cases:
            mock = getattr(self.service, method)
            mock.return_value = Page((value,), 3, 2, 1)
            separator = "&" if "?" in suffix else "?"
            response = self.client.get(BASE + suffix + separator + "page=2&pageSize=1")
            body = self.validate(response, "/groups/{groupId}" + template)
            self.assertEqual(body["data"], [value])
            self.assertEqual(body["meta"]["totalCount"], 3)
            args = (BOX,) if method == "container_placements" else ("cable",) if method == "search" else ()
            mock.assert_called_once_with(*args, **self.scope, page=2, page_size=1)
        self.service.container.return_value = CONTAINER
        response = self.client.get(BASE + f"/containers/{BOX}")
        self.assertEqual(self.validate(response, "/groups/{groupId}/containers/{containerId}")["data"],
                         CONTAINER)
        self.service.container.assert_called_once_with(BOX, **self.scope)
        self.assertEqual(self.authenticate.call_count, 6)

    def test_default_page_and_no_header_household_or_account_override(self):
        self.service.locations.return_value = Page((), 0, 1, 50)
        response = self.client.get(BASE + "/locations", headers={
            "X-Group-Id": str(OTHER), "X-Account-Id": str(OTHER), "X-Request-Id": "client-supplied",
        })
        body = self.validate(response, "/groups/{groupId}/locations")
        self.assertNotEqual(body["meta"]["requestId"], "client-supplied")
        self.service.locations.assert_called_once_with(**self.scope, page=1, page_size=50)

    def test_authentication_precedes_validation_and_data_access(self):
        # Invalid return from the injected authenticator still fails closed.
        self.authenticate.return_value = None
        self.validate(self.client.get(BASE + "/locations"), "/groups/{groupId}/locations", 401)
        self.service.locations.assert_not_called()

    def test_validation_never_calls_service(self):
        path = "/groups/{groupId}/locations"
        for query in ("page=0", "page=", "page=2&page=3", "pageSize=201", "pageSize=0",
                      "page=%C2%B2", "page=1.5", f"groupId={OTHER}", "householdId=spoof"):
            with self.subTest(query=query):
                response = self.client.get(BASE + "/locations?" + query)
                self.assertEqual(self.validate(response, path, 400)["code"], "VALIDATION_FAILED")
        self.validate(self.client.get(PREFIX + "/groups/not-an-id/locations"), path, 400)
        self.service.locations.assert_not_called()
        for query in ("", "?q=", "?q=%20%20", "?q=a&q=b", "?q=" + "x" * 201):
            self.validate(self.client.get(BASE + "/search" + query), "/groups/{groupId}/search", 400)
        self.service.search.assert_not_called()

    def test_denied_missing_and_outage_errors_have_contract_shape(self):
        path = "/groups/{groupId}/containers/{containerId}"
        url = BASE + f"/containers/{BOX}"
        self.service.container.side_effect = InventoryNotFound("private missing reason")
        missing = self.validate(self.client.get(url), path, 404)
        self.service.container.side_effect = InventoryNotFound("private denied reason")
        denied = self.validate(self.client.get(url), path, 404)
        self.assertEqual({k: v for k, v in missing.items() if k != "requestId"},
                         {k: v for k, v in denied.items() if k != "requestId"})
        self.service.container.side_effect = InventoryAccessUnavailable("private backend reason")
        response = self.client.get(url)
        self.assertEqual(self.validate(response, path, 503)["code"], "SERVICE_UNAVAILABLE")
        self.assertEqual(response.headers["Retry-After"], "5")
        self.service.container.side_effect = RuntimeError("secret database details")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.get_json()["code"], "INTERNAL")
        self.assertNotIn("secret database details", response.get_data(as_text=True))

    def test_non_get_methods_never_read(self):
        for method in ("HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"):
            self.assertEqual(self.client.open(BASE + "/locations", method=method).status_code, 405)
        self.service.locations.assert_not_called()
        self.authenticate.assert_not_called()

    def test_real_application_denies_before_transaction(self):
        check = Mock(return_value=False)
        app = Flask("denied", static_folder=None)
        service = InventoryReadService(Mock(), check_access=check)
        app.register_blueprint(create_inventory_read_blueprint(service, authenticate=self.authenticate))
        with patch("services.boxtrack_application.inventory_reads.inventory_session") as session:
            response = app.test_client().get(BASE + "/locations")
            self.assertEqual(response.status_code, 404)
            check.assert_called_once_with(ACCOUNT, GROUP)
            session.assert_not_called()

    def test_factory_has_no_default_authentication(self):
        with self.assertRaises(TypeError):
            create_inventory_read_blueprint(self.service, authenticate=None)


class ES256HttpBoundaryTests(unittest.TestCase):
    """Exercise the package, not a local token implementation or deployed adapter."""

    @classmethod
    def setUpClass(cls):
        cls.spec = yaml.safe_load((ROOT / "spec/boxtrack-cloud-openapi.yaml").read_text())
        cls.key = ec.generate_private_key(ec.SECP256R1())
        cls.wrong_key = ec.generate_private_key(ec.SECP256R1())
        cls.issuer = "https://signin.example.test/"
        cls.session_id = UUID("018f0000-0000-7000-8000-000000000007")
        cls.options = TokenOptions(
            keys=[cls.key.public_key()], algorithms=["ES256"],
            issuer=cls.issuer, audience="homeInventory",
        )

    validate = HttpContractTests.validate

    def token(self, *, key=None, service=False, lifetime=dt.timedelta(minutes=15), **overrides):
        now = dt.datetime.now(dt.timezone.utc)
        claims = {"sub": str(ACCOUNT), "iss": self.issuer, "aud": "homeInventory",
                  "iat": now, "exp": now + lifetime,
                  "client_id": "homeInventory", "sid": str(self.session_id)}
        if service:
            claims.pop("sid")
            claims["client_id"] = "homeInventory.service"
            claims["sub"] = "homeInventory.service"
        claims.update(overrides)
        return jwt.encode(claims, key or self.key, algorithm="ES256")

    def signed_client(self, service):
        # This is test-only composition. Authentication is injected through
        # the same callable interface as a future HA-local authenticator.
        def authenticate(request):
            auth = request.authorization
            if auth is None or auth.type != "bearer" or not auth.token:
                raise ApiError(ErrorCode.UNAUTHORIZED, "Sign in to continue.")
            claims = verify_access_token(auth.token, self.options)
            require_enrolled(claims)
            return claims.account_id
        app = Flask("es256-boundary", static_folder=None)
        app.register_blueprint(create_inventory_read_blueprint(service, authenticate=authenticate))
        return app.test_client()

    def test_real_person_token_and_principal(self):
        service = Mock(spec=InventoryReadService)
        service.locations.return_value = Page((), 0, 1, 50)
        token = self.token()
        claims = verify_access_token(token, self.options)
        self.assertEqual((claims.account_id, claims.session_id), (ACCOUNT, self.session_id))
        self.assertFalse(claims.mfa_enrolment_pending)
        response = self.signed_client(service).get(BASE + "/locations", headers={
            "Authorization": "Bearer " + token, "X-Account-Id": str(OTHER),
            "X-Group-Id": str(OTHER),
        })
        self.validate(response, "/groups/{groupId}/locations")
        service.locations.assert_called_once_with(account_id=ACCOUNT, group_id=GROUP,
                                                  page=1, page_size=50)

    def test_real_tokens_denied_before_validation_or_inventory(self):
        service = Mock(spec=InventoryReadService)
        client = self.signed_client(service)
        cases = (
            (None, 401, "UNAUTHORIZED"),
            ("not-a-token", 401, "UNAUTHORIZED"),
            (self.token(service=True), 401, "UNAUTHORIZED"),
            (self.token(key=self.wrong_key), 401, "UNAUTHORIZED"),
            (self.token(aud="mealPlan"), 401, "UNAUTHORIZED"),
            (self.token(iss=self.issuer.rstrip("/")), 401, "UNAUTHORIZED"),
            (self.token(lifetime=dt.timedelta(minutes=-5)), 401, "TOKEN_EXPIRED"),
            (self.token(mfaEnrolmentPending="true"), 403, "MFA_REQUIRED"),
        )
        for token, status, code in cases:
            headers = {} if token is None else {"Authorization": "Bearer " + token}
            with self.subTest(code=code, status=status):
                response = client.get(BASE + "/locations?page=bad", headers=headers)
                body = self.validate(response, "/groups/{groupId}/locations", status)
                self.assertEqual(body["code"], code)
                if token:
                    self.assertNotIn(token, response.get_data(as_text=True))
        service.locations.assert_not_called()

    def test_real_token_does_not_bypass_live_access_interface(self):
        check = Mock(return_value=False)
        service = InventoryReadService(Mock(), check_access=check)
        client = self.signed_client(service)
        headers = {"Authorization": "Bearer " + self.token()}
        with patch("services.boxtrack_application.inventory_reads.inventory_session") as session:
            self.validate(client.get(BASE + "/locations", headers=headers),
                          "/groups/{groupId}/locations", 404)
            check.assert_called_once_with(ACCOUNT, GROUP)
            check.side_effect = InventoryAccessUnavailable("synthetic Groups outage")
            self.validate(client.get(BASE + "/locations", headers=headers),
                          "/groups/{groupId}/locations", 503)
            self.assertEqual(check.call_count, 2)
            session.assert_not_called()


if __name__ == "__main__":
    unittest.main()
