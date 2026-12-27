"""The modern app's exact Content-Security-Policy, on every page it serves (#234)."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from services.boxtrack_local_api.web_policy import MODERN_APP_CSP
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
        # The real application composition and route. Engines are lazy, so no
        # database is contacted; only the readiness probe is replaced.
        for mode, page in (("synthetic-only", "modern.html"), ("synthetic-measured-only", "measured.html")):
            with self.subTest(page=page), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                for name in ("auth-password", "inventory-password"):
                    (root / name).write_text("0" * 64)
                (root / page).write_text("<!doctype html><title>Comb</title>")
                with patch.dict("os.environ", {**LOCAL_MODE, "BOXTRACK_MODERN_MAC": mode}, clear=True), \
                        patch.object(runtime, "SECRETS", root), patch.object(runtime, "WEB", root), \
                        patch.object(runtime, "check_ready"):
                    response = runtime.create_app().test_client().get("/", base_url=runtime.ORIGIN)
                self.addCleanup(response.close)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers.getlist("Content-Security-Policy"), [EXPECTED])
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")


if __name__ == "__main__":
    unittest.main()
