"""Real HTTPS measured preview acceptance; disposable GitHub runners only."""
import http.cookiejar
import json
import os
from pathlib import Path
import ssl
import subprocess
import urllib.error
import urllib.request

from smoke_modern_mac import EXPECTED_CSP, expected_cache_control, verify_all_assets_are_hashed, verify_brand_assets

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".local/boxtrack-measured"
ORIGIN = "https://127.0.0.1:58443"
PASSWORD = "CI synthetic measured password 123"


def open_request():
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("CI") != "true":
        raise RuntimeError("Disposable GitHub runner only")
    assert not (ROOT / ".local/boxtrack-modern").exists()
    context = ssl.create_default_context(cafile=str(STATE / "ca.crt"))
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    jar = http.cookiejar.CookieJar()
    browser = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context),
        urllib.request.HTTPCookieProcessor(jar),
    )

    def request(path, method="GET", body=None, expected=200, headers=None):
        supplied = dict(headers or {})
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            supplied["Content-Type"] = "application/json"
        if method != "GET":
            supplied.setdefault("Origin", ORIGIN)
            supplied.setdefault("X-CSRF", "1")
        req = urllib.request.Request(ORIGIN + path, data=payload, method=method, headers=supplied)
        try:
            response = browser.open(req, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            assert response.code == expected, (method, path, response.code, expected)
            assert response.headers.get_all("Cache-Control") == [expected_cache_control(path, expected)], path
            if path == "/":
                assert response.headers.get_all("Content-Security-Policy") == [EXPECTED_CSP]
            raw = response.read()
            if response.headers.get_content_type() in ("application/json", "application/problem+json"):
                return json.loads(raw)
            if path.endswith(".woff2"):
                return raw
            return raw.decode()

    return request


def main():
    request = open_request()
    assert request("/healthz") == {"status": "ready", "mode": "synthetic-measured-mac"}
    html = request("/")
    assert "Synthetic measured preview" in html
    verify_brand_assets(html, request)
    project = "boxtrack-measured-" + (STATE / "project-id").read_text().strip()
    verify_all_assets_are_hashed(["docker", "compose", "--env-file", "/dev/null", "-p", project,
                                  "-f", "deploy/modern-mac/compose.measured.yml"])
    request("/api/local-auth/v1/session", expected=401)
    session = request("/api/local-auth/v1/login", "POST", {"username": "owner", "password": PASSWORD})
    group = session["groupId"]
    assert group == "018f0000-0000-7000-8000-000000000200"
    base = "/api/boxtrack/v2/groups/" + group
    request("/api/boxtrack/v1/groups/" + group + "/catalogue-items", expected=503)
    request("/api/boxtrack/v2/groups/018f0000-0000-7000-8000-000000000100/catalogue-items", expected=404)

    def read(path):
        return request(base + path)["data"]

    def create(path, body, key, expected=201):
        return request(base + path, "POST", body, expected, {"Idempotency-Key": key})["data"]

    items = {item["name"]: item for item in read("/catalogue-items")}
    flour, milk, bread = (items[name] for name in ("Test flour", "Test oat milk", "Test bread"))
    assert [item["quantityUnit"] for item in (flour, milk, bread)] == ["g", "mL", "count"]
    stock = read("/stock")
    sources = {row["match"]["item"]["id"]: row for row in stock}
    flour_stock, milk_stock = sources[flour["id"]], sources[milk["id"]]
    assert flour_stock["details"]["quantity"] == {"amount": "1000.000001", "unit": "g"}
    assert milk_stock["details"]["quantity"] == {"amount": "500.000000", "unit": "mL"}
    pantry = next(row for row in read("/locations") if row["name"] == "Test pantry")
    mass = {"amount": "750.000001", "unit": "g"}
    volume = {"amount": "125.500000", "unit": "mL"}
    count = {"amount": "2", "unit": "count"}
    recipe = create("/production-recipes", {"name": "CI bread", "inputs": [
        {"itemId": flour["id"], "quantity": mass}, {"itemId": milk["id"], "quantity": volume}],
        "outputs": [{"itemId": bread["id"], "quantity": count}]}, "measured-recipe")
    assert read("/placements/" + flour_stock["details"]["placementId"])["placement"]["quantity"] == flour_stock["details"]["quantity"]
    body = {"recipe": {"id": recipe["id"], "version": recipe["version"]}, "inputs": [
        {"placementId": row["details"]["placementId"], "version": row["details"]["version"], "quantity": amount}
        for row, amount in ((flour_stock, mass), (milk_stock, volume))],
        "outputs": [{"itemId": bread["id"], "quantity": count, "containerId": None, "locationId": pantry["id"],
                     "purpose": "household", "producedOn": "2026-12-10", "expiresOn": None, "batchCode": "CI-BREAD"}]}
    event = create("/production-events", body, "measured-production")
    assert create("/production-events", body, "measured-production") == event
    assert read("/production-events/" + event["id"]) == event
    assert read("/stock-lots/" + event["outputs"][0]["lotId"] + "/producer") == event
    remaining = {row["itemId"]: row["remainingQuantity"] for row in event["inputs"]}
    assert remaining == {flour["id"]: {"amount": "250.000000", "unit": "g"},
                         milk["id"]: {"amount": "374.500000", "unit": "mL"}}
    # Real stop/start with identical private state and no reseeding.
    subprocess.run(["bash", "modern-dev.sh", "--measured", "down"], cwd=ROOT, check=True)
    subprocess.run(["bash", "modern-dev.sh", "--measured"], cwd=ROOT, check=True)
    assert read("/production-events/" + event["id"]) == event
    assert read("/placements/" + flour_stock["details"]["placementId"])["placement"]["quantity"] == remaining[flour["id"]]
    request("/api/boxtrack/v1/groups/" + group + "/catalogue-items", expected=503)
    assert not (ROOT / ".local/boxtrack-modern").exists()
    print("Verified measured HTTPS, mixed production, replay, lineage, restart and legacy denial.")


if __name__ == "__main__":
    main()
