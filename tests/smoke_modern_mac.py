"""Hosted-runner smoke only: the actual first-run stack, no fake WSGI or DB.

The owner is provisioned interactively by the workflow, using a CI-only
fixture password. Never execute this against an operator's preview.
"""
import http.cookiejar
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

ORIGIN = "https://127.0.0.1:58443"
ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".local/boxtrack-modern"
PASSWORD = "CI synthetic preview password 123"
# Exact policy on the wire. A change here is a security decision (#234).
EXPECTED_CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; "
    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'"
)


def expected_cache_control(path, status):
    """The smokes only fetch files that the build emitted with a content hash (#248)."""
    hashed = status == 200 and path.startswith("/assets/")
    return "public, max-age=31536000, immutable" if hashed else "no-store"


def verify_all_assets_are_hashed(compose):
    """Compare every file in the image's /assets with the server's list of hashed files."""
    check = ("import os; from services.boxtrack_local_api.web_policy import hashed_build_files; "
             "from tools.modern_mac.runtime import WEB; files = set(os.listdir(WEB / 'assets')); "
             "assert files and files == hashed_build_files(WEB), files ^ hashed_build_files(WEB); print(len(files))")
    count = subprocess.check_output(compose + ["exec", "-T", "app", "python", "-c", check], cwd=ROOT, text=True)
    print(f"PASS: all {count.strip()} files under /assets are content-hashed")


def verify_brand_assets(html, fetch):
    """Check emitted asset references and real HTTPS response bodies."""
    favicon = re.search(r'<link\b[^>]*\brel="icon"[^>]*\bhref="([^"]+)"', html)
    assert favicon, "Missing built SVG favicon link"
    href = favicon.group(1)
    icon_url = urlsplit(href)
    assert not icon_url.scheme and not icon_url.netloc and not icon_url.fragment, href
    assert re.fullmatch(r'(?:\./|/)?assets/comb-favicon-[\w-]+\.svg', icon_url.path), href
    svg = fetch(urljoin("/", href))
    assert "<svg" in svg and "#1F4A2E" in svg
    styles = re.findall(r'href="((?:\./|/)?assets/[^"]+\.css)"', html)
    assert styles, "Missing emitted CSS"
    fonts = {}
    for style in styles:
        css_path = urljoin("/", style)
        css = fetch(css_path)
        for reference in re.findall(r'url\(["\']?([^)"\']*fredoka[^)"\']*\.woff2)["\']?\)', css):
            path = urljoin(css_path, reference)
            assert re.fullmatch(r'/assets/fredoka[\w-]*\.woff2', path), path
            raw = fetch(path)
            assert raw[:4] == b"wOF2", path
            fonts[path] = len(raw)
    assert fonts, "Built CSS does not reference emitted Fredoka WOFF2"
    assert any("latin-wght" in path for path in fonts), "Latin Fredoka missing"
    print(f"PASS: emitted favicon href={href}; CSS-referenced Fredoka WOFF2 assets={fonts}")


def verify_decoder_asset(html, request):
    """Follow the built page to its barcode decoder and check how it is served (#234)."""
    entry = re.search(r'<script\b[^>]*\bsrc="([^"]+\.js)"', html)
    assert entry, "Missing built entry script"
    path = urljoin("/", entry.group(1))
    for name in (r"softwareBarcodeBrowser-[\w-]+\.js", r"zxing_reader-[\w-]+\.wasm"):
        reference = re.search(name, request(path)[0])
        assert reference, (path, name)
        path = urljoin(path, reference.group())
    assert re.fullmatch(r"/assets/zxing_reader-[\w-]+\.wasm", path), path
    raw, headers = request(path)
    assert headers.get_all("Content-Type") == ["application/wasm"], headers.get_all("Content-Type")
    assert raw[:4] == b"\0asm", path
    print(f"PASS: {path} is application/wasm, {len(raw)} bytes")


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("CI") != "true":
        raise RuntimeError("Disposable GitHub runner only")
    # No system-wide certificate installation, no certificate validation bypass.
    context = ssl.create_default_context(cafile=str(STATE / "ca.crt"))
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    assert not (STATE / "ca.key").exists()
    jar = http.cookiejar.CookieJar()
    browser = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context),
        urllib.request.HTTPCookieProcessor(jar),
    )

    def request(path, method="GET", body=None, expected=200, headers=None, csrf=True):
        supplied = dict(headers or {})
        payload = None
        if body is not None:
            payload = json.dumps(body).encode("utf-8")
            supplied["Content-Type"] = "application/json"
        if method in ("POST", "PATCH") and csrf:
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
            raw = response.read()
            if response.headers.get_content_type() in ("application/json", "application/problem+json"):
                value = json.loads(raw)
            elif path.endswith((".woff2", ".wasm")):
                value = raw
            else:
                value = raw.decode("utf-8")
            return value, response.headers

    ready, _ = request("/healthz")
    assert ready == {"status": "ready", "mode": "synthetic-mac"}
    html, headers = request("/")
    assert "<title>Comb" in html
    assert headers.get_all("Content-Security-Policy") == [EXPECTED_CSP], headers.get_all("Content-Security-Policy")
    verify_brand_assets(html, lambda path: request(path)[0])
    verify_decoder_asset(html, request)
    assets = re.findall(r'(?:src|href)="(?:\./|/)?(assets/[^"]+)"', html)
    assert any(asset.endswith(".js") for asset in assets)
    assert any(asset.endswith(".css") for asset in assets)
    for asset in assets:
        raw, _ = request("/" + asset)
        assert len(raw) > 100
    # A file that an update removed: the 404 must not be cached.
    request("/assets/softwareBarcodeBrowser-AAAAAAAA.js", expected=404)
    request("/api/local-auth/v1/session", expected=401)
    request("/api/v1/containers", expected=404)  # no disposable API fallback
    login = {"username": "owner", "password": PASSWORD}
    request("/api/local-auth/v1/login", "POST", login, 403, csrf=False)
    request("/api/local-auth/v1/login", "POST", login, 403, {"Origin": "https://evil.invalid"})
    session, headers = request("/api/local-auth/v1/login", "POST", login)
    cookie = headers["Set-Cookie"]
    assert all(flag in cookie for flag in ("__Host-boxtrack-local=", "Secure", "HttpOnly", "SameSite=Strict", "Path=/"))
    assert "Domain=" not in cookie
    assert len(list(jar)) == 1 and list(jar)[0].secure
    assert list(jar)[0].value not in json.dumps(session)
    group = session["groupId"]
    base = "/api/boxtrack/v1/groups/" + group

    def read(path):
        return request(base + path)[0]["data"]

    def create(path, body, key, status=201):
        return request(base + path, "POST", body, status, {"Idempotency-Key": key})[0]["data"]

    def move(path, body, version, key, status=200):
        return request(base + path, "POST", body, status,
                       {"Idempotency-Key": key, "If-Match": f'"{version}"'})[0]

    boxes = read("/containers")
    assert sorted(box["number"] for box in boxes) == [42, 43, 44]
    assert any(box["contentsStatus"] == "unknown" for box in boxes)
    rooms = read("/locations")
    parent = next(room for room in rooms if room["name"] == "Garage")
    shelf = create("/locations", {"name": "CI persistent shelf", "parentId": parent["id"]}, "smoke-room")
    item = create("/catalogue-items", {"name": "CI counted item", "upc": "000123"}, "smoke-item")
    assert item["upc"] == "000123"
    box_body = {"label": "CI persistent box", "locationId": shelf["id"], "qrStatus": "unlabelled"}
    box = create("/containers", box_body, "smoke-box")
    assert box["number"] == 45
    assert create("/containers", box_body, "smoke-box") == box
    box_path = "/containers/" + box["id"]
    box_code = f"boxtrack:v1:{group}:container:{box['id']}"
    shelf_code = f"boxtrack:v1:{group}:location:{shelf['id']}"
    assert read("/labels/resolve?code=" + box_code) == {"kind": "container", "container": box}
    assert read("/labels/resolve?code=" + shelf_code) == {"kind": "location", "location": shelf}
    updated, _ = request(base + box_path, "PATCH", {"lidColor": "yellow"}, 200,
                         {"If-Match": '"1"'})
    assert updated["data"]["version"] == 2
    request(base + box_path, "PATCH", {"lidColor": "red"}, 412, {"If-Match": '"1"'})
    placement = create(box_path + "/placements", {"itemId": item["id"], "quantity": 5}, "smoke-pack")
    transfer_path = "/placements/" + placement["id"] + "/transfer"
    transfer_body = {"quantity": 2, "locationId": parent["id"]}
    split = move(transfer_path, transfer_body, 1, "smoke-unpack")["data"]
    assert split["remaining"]["quantity"] == 3 and split["destination"]["quantity"] == 2
    assert move(transfer_path, transfer_body, 1, "smoke-unpack")["data"] == split
    move(transfer_path, transfer_body, 1, "smoke-unpack-new", 412)
    relocated = move(box_path + "/relocate", {"locationId": parent["id"]}, 2, "smoke-move")["data"]
    assert relocated["locationId"] == parent["id"] and relocated["version"] == 3
    assert read(box_path + "/confirmation") == {"confirmation": None}
    sighting = move(box_path + "/confirmation", {"locationId": parent["id"]}, 3, "smoke-confirm")["data"]
    assert sighting["container"]["version"] == 4
    assert set(sighting["confirmation"]) == {"locationId", "version", "recordedAt"}
    assert read(box_path + "/confirmation") == {"confirmation": sighting["confirmation"]}
    assert move(box_path + "/confirmation", {"locationId": parent["id"]}, 3, "smoke-confirm")["data"] == sighting
    relocated = sighting["container"]
    assert read(box_path + "/placements")[0]["quantity"] == 3
    matches = read("/search?q=CI%20counted%20item")
    assert sum(match["placement"]["quantity"] for match in matches) == 5
    request("/api/boxtrack/v1/groups/018f0000-0000-7000-8000-000000009999/locations", expected=404)
    request(base + "/locations", expected=403, headers={"Origin": "https://evil.invalid"})
    # Inspect real network and image architecture, not only Compose config.
    project = "boxtrack-modern-" + (STATE / "project-id").read_text().strip()
    compose = ["docker", "compose", "--env-file", "/dev/null", "-p", project,
               "-f", "deploy/modern-mac/compose.yml"]
    verify_all_assets_are_hashed(compose)
    db = subprocess.check_output(compose + ["ps", "-q", "db"], cwd=ROOT, text=True).strip()
    app = subprocess.check_output(compose + ["ps", "-q", "app"], cwd=ROOT, text=True).strip()
    info = json.loads(subprocess.check_output(["docker", "inspect", db, app], text=True))
    bindings = info[0]["HostConfig"]["PortBindings"]
    assert bindings == {"58443/tcp": [{"HostIp": "127.0.0.1", "HostPort": "58443"}]}
    assert not info[1]["HostConfig"]["PortBindings"]
    assert info[1]["HostConfig"]["ReadonlyRootfs"]
    assert info[1]["Config"]["User"] == "10001:10001"
    # Read-only operator diagnostic uses the real one-off container network
    # and the same two credentials as provisioning. It must not reset data.
    diagnostic = subprocess.check_output(["bash", "modern-dev.sh", "diagnose"], cwd=ROOT, text=True)
    assert "Authentication database: authenticated TCP connection OK." in diagnostic
    assert "Inventory database: authenticated TCP connection OK." in diagnostic
    assert diagnostic.count("migration version table present.") == 2
    assert read(box_path) == relocated
    assert read("/labels/resolve?code=" + box_code) == {"kind": "container", "container": relocated}
    # Simulate mismatched saved authentication DB credential on a disposable
    # runner. Explicit repair must preserve owner, sessions and inventory.
    # Write in place to preserve the existing bind-mount inode.
    credential = STATE / "auth-password"
    previous = credential.read_text().strip()
    replacement = ("a" if previous[0] != "a" else "b") + previous[1:]
    credential.write_text(replacement + "\n")
    mismatch = subprocess.run(["bash", "modern-dev.sh", "diagnose"], cwd=ROOT,
                              text=True, capture_output=True)
    assert mismatch.returncode != 0
    assert "MariaDB code 1045" in mismatch.stdout
    assert "Inventory database: authenticated TCP connection OK." in mismatch.stdout
    assert previous not in mismatch.stdout + mismatch.stderr
    assert replacement not in mismatch.stdout + mismatch.stderr
    subprocess.run(["bash", "modern-dev.sh", "repair-auth"], cwd=ROOT, check=True)
    repaired = subprocess.check_output(["bash", "modern-dev.sh", "diagnose"], cwd=ROOT, text=True)
    assert "Authentication database: authenticated TCP connection OK." in repaired
    assert "Inventory database: authenticated TCP connection OK." in repaired
    # Down preserves the volume and credentials; start the exact owner command
    # without a terminal to prove it does not re-prompt or reseed.
    subprocess.run(["bash", "modern-dev.sh", "down"], cwd=ROOT, check=True)
    subprocess.run(["bash", "modern-dev.sh"], cwd=ROOT, check=True, stdin=subprocess.DEVNULL)
    resumed, _ = request("/api/local-auth/v1/session")
    assert resumed["accountId"] == session["accountId"] and resumed["groupId"] == group
    assert read(box_path) == relocated
    assert read(box_path + "/placements")[0]["quantity"] == 3
    assert read(box_path + "/confirmation") == {"confirmation": sighting["confirmation"]}
    assert len(read("/containers")) == 4
    next_box = create("/containers", {"label": "After restart"}, "smoke-next")
    assert next_box["number"] == 46
    assert create("/containers", box_body, "smoke-box") == box
    request("/api/local-auth/v1/logout", "POST", {}, 204)
    request(base + "/locations", expected=401)
    print("PASS: actual HTTPS application, session, inventory mutations, replay and persistent restart")


if __name__ == "__main__":
    main()
