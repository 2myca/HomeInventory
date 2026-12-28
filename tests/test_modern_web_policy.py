"""The modern app's exact Content-Security-Policy (#234) and cache headers (#248)."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from services.boxtrack_local_api.web_policy import MODERN_APP_CSP, hashed_build_files
from tools.modern_mac import runtime

# Written out in full on purpose. Do not import or build this from the source:
# any change to the header must be a visible, reviewed change to this string.
EXPECTED = (
    "default-src 'self'; "
    "script-src 'self' 'wasm-unsafe-eval'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "form-action 'self'"
)
# Also written out in full: any change must be visible here.
PAGE_CACHE = "no-store"
HASHED_CACHE = "public, max-age=31536000, immutable"
PREVIEWS = (("synthetic-only", "modern.html"), ("synthetic-measured-only", "measured.html"))
LOCAL_MODE = {"BOXTRACK_DEPLOYMENT": "home-assistant", "BOXTRACK_GROUNDCORE_AUTHENTICATION_DISABLED": "true",
              "BOXTRACK_LOCAL_AUTH_ENABLED": "true"}


class ModernWebPolicyTests(unittest.TestCase):
    def test_exact_policy(self):
        self.assertEqual(MODERN_APP_CSP, EXPECTED)

    def test_webassembly_does_not_enable_javascript_eval_or_inline_script(self):
        directives = dict(part.split(" ", 1) for part in MODERN_APP_CSP.split("; "))
        self.assertEqual(directives["script-src"].split(), ["'self'", "'wasm-unsafe-eval'"])
        for name, sources in directives.items():
            self.assertNotIn("'unsafe-eval'", sources.split(), name)
            self.assertNotIn("'unsafe-inline'", sources.split(), name)
            if name != "script-src":
                self.assertNotIn("wasm", sources, name)

    def test_both_preview_pages_send_the_exact_policy(self):
        for mode, page in PREVIEWS:
            with self.subTest(page=page):
                response = self.preview(mode, page)("/")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.mimetype, "text/html")
                self.assertEqual(response.headers.getlist("Content-Security-Policy"), [EXPECTED])
                self.assertEqual(response.headers.getlist("Cache-Control"), [PAGE_CACHE])
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")

    def test_no_store_because_the_page_is_never_revalidated(self):
        # If this starts to answer 304, "no-cache" would be worth another look.
        get = self.preview(*PREVIEWS[0])
        tag = get("/").headers["ETag"]
        self.assertEqual(get("/", headers={"If-None-Match": tag}).status_code, 200)

    def test_only_hashed_build_files_are_cached_for_a_year(self):
        for mode, page in PREVIEWS:
            get = self.preview(mode, page)
            for name, expected in (
                    ("app-lb8-636L.js", HASHED_CACHE), ("decoder-bZqvldz3.js", HASHED_CACHE),
                    ("zxing_reader-DphUacma.wasm", HASHED_CACHE), ("app-B9b0GAgZ.css", HASHED_CACHE),
                    ("font-CYrqKuxd.woff2", HASHED_CACHE),
                    # Emitted by the build, but without a hash.
                    ("plain.js", "no-cache"),
                    # Looks hashed, but the build only copied it.
                    ("photo-original.webp", "no-cache")):
                with self.subTest(page=page, name=name):
                    response = get("/assets/" + name)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.headers.getlist("Cache-Control"), [expected])
                    self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                    self.assertNotIn("Set-Cookie", response.headers)

    def test_without_a_manifest_no_file_is_cached_for_a_year(self):
        get = self.preview(*PREVIEWS[0], manifest=False)
        self.assertEqual(get("/assets/app-lb8-636L.js").headers.getlist("Cache-Control"), ["no-cache"])
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(hashed_build_files(folder), frozenset())

    def test_everything_else_is_still_no_store(self):
        for mode, page in PREVIEWS:
            get = self.preview(mode, page)
            for path, status in (
                    ("/healthz", 200), ("/missing", 404),
                    # A file that an update removed. Caching this 404 would outlive the reload.
                    ("/assets/decoder-AAAAAAAA.js", 404),
                    ("/assets/../" + page, 404), ("/assets/../.vite/manifest.json", 404),
                    ("/api/local-auth/v1/session", 401)):
                with self.subTest(page=page, path=path):
                    response = get(path)
                    self.assertEqual(response.status_code, status)
                    self.assertEqual(response.headers.getlist("Cache-Control"), ["no-store"])

    def test_no_other_route_can_serve_the_page(self):
        # A new route outside the API must be added here and given a policy.
        for mode, page in PREVIEWS:
            with self.subTest(page=page):
                rules = {rule.rule for rule in self.preview(mode, page).app.url_map.iter_rules()}
                self.assertEqual({rule for rule in rules if not rule.startswith("/api/")},
                                 {"/", "/assets/<path:name>", "/healthz"})

    def preview(self, mode, page, manifest=True):
        """The real application composition and routes, over a synthetic build.

        Engines are lazy, so no database is contacted; only the readiness
        probe is replaced.
        """
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("auth-password", "inventory-password"):
            (root / name).write_text("0" * 64)
        (root / page).write_text("<!doctype html><title>Comb</title>")
        (root / "assets").mkdir()
        for name in ("app-lb8-636L.js", "decoder-bZqvldz3.js", "zxing_reader-DphUacma.wasm",
                     "app-B9b0GAgZ.css", "font-CYrqKuxd.woff2", "plain.js", "photo-original.webp"):
            (root / "assets" / name).write_bytes(b"synthetic")
        if manifest:
            (root / ".vite").mkdir()
            (root / ".vite" / "manifest.json").write_text(json.dumps({
                page: {"file": "assets/app-lb8-636L.js", "isEntry": True, "css": ["assets/app-B9b0GAgZ.css"],
                       "assets": ["assets/font-CYrqKuxd.woff2"], "dynamicImports": ["src/decoder.ts"]},
                "src/decoder.ts": {"file": "assets/decoder-bZqvldz3.js", "isDynamicEntry": True},
                "reader.wasm": {"file": "assets/zxing_reader-DphUacma.wasm"},
                "src/plain.js": {"file": "assets/plain.js"},
            }))
        for change in (patch.dict("os.environ", {**LOCAL_MODE, "BOXTRACK_MODERN_MAC": mode}, clear=True),
                       patch.object(runtime, "SECRETS", root), patch.object(runtime, "WEB", root),
                       patch.object(runtime, "check_ready")):
            change.start()
            self.addCleanup(change.stop)
        app = runtime.create_app()

        def get(path, **options):
            response = app.test_client().get(path, base_url=runtime.ORIGIN, **options)
            self.addCleanup(response.close)
            return response
        get.app = app
        return get


if __name__ == "__main__":
    unittest.main()
