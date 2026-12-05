"""Regression checks for the intentionally data-less cloud service boundary."""
import json
import re
import unittest
from pathlib import Path

from services.boxtrack_cloud_api.app import create_app

ROOT = Path(__file__).resolve().parents[2]
ROUTE = ROOT / "deploy" / "gateway" / "routes" / "boxtrack.json"


class CloudFoundationTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = self.app.test_client()

    def test_health_only(self):
        self.assertEqual({rule.rule for rule in self.app.url_map.iter_rules()},
                         {"/healthz"})
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})
        self.assertEqual(self.client.post("/healthz").status_code, 405)

    def test_all_staged_inventory_paths_remain_unavailable(self):
        route = json.loads(ROUTE.read_text(encoding="utf-8"))
        for entry in route["routes"]:
            path = route["pathPrefix"] + re.sub(
                r"\{[^}]+\}", "018f0000-0000-7000-8000-000000000001", entry["path"]
            )
            for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                with self.subTest(path=path, method=method):
                    response = self.client.open(
                        path, method=method,
                        headers={"Authorization": "Bearer fake-token",
                                 "X-CSRF": "1", "X-Group-Id": "fake-group"},
                    )
                    self.assertEqual(response.status_code, 404)

    def test_no_legacy_ui_preview_or_platform_routes(self):
        for path in ("/", "/api/rooms", "/api/boxes", "/api/v1/locations",
                     "/api/platform/v1/session", "/internal/healthz", "/version",
                     "/static/test.txt"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)


if __name__ == "__main__":
    unittest.main()
