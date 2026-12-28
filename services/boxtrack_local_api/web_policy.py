"""Browser and cache policy for the modern app's files; the only definition of it.

Every HA-local server of the modern app imports this module instead of
writing its own headers, so the Mac preview and a future Home Assistant
listener cannot drift apart. See docs/HA-LOCAL-AUTH.md and docs/DECISIONS.md.
"""
import json
from pathlib import Path
import re

# 'wasm-unsafe-eval' lets same-origin script compile WebAssembly, which the
# product barcode decoder needs (#234). It does not allow eval(), Function(),
# inline script or another origin. Never widen it to 'unsafe-eval', even though
# Chromium's own violation message names that keyword.
MODERN_APP_CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; "
    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'"
)

# The page names the current build's files, so an old copy asks for files that
# an update has removed (#248). "no-cache" would let the browser keep a copy
# and check it, but the page is sent with conditional=False: the server never
# answers 304, so a kept copy saves nothing.
HTML_CACHE_CONTROL = "no-store"
# The name contains a hash of the content: a changed file gets a new name.
HASHED_ASSET_CACHE_CONTROL = "public, max-age=31536000, immutable"
# Any other file can change under the same name, so check it every time.
OTHER_ASSET_CACHE_CONTROL = "no-cache"

# Vite's default file name: name-hash.extension, with an 8-character hash.
_HASHED_NAME = re.compile(r"[\w.-]+-[\w-]{8}\.[a-z0-9]+", re.ASCII)


def hashed_build_files(web_root) -> frozenset:
    """Names under /assets that this Vite build emitted with a content hash.

    The name alone is not proof: "photo-original.webp" has the same shape. So
    the file must also be in the build's own manifest, which leaves out files
    that were only copied. Without a manifest, nothing counts as hashed.
    """
    try:
        manifest = json.loads((Path(web_root) / ".vite" / "manifest.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return frozenset()
    emitted = {path for entry in manifest.values()
               for path in (entry["file"], *entry.get("css", ()), *entry.get("assets", ()))}
    names = {path.removeprefix("assets/") for path in emitted if path.startswith("assets/")}
    return frozenset(name for name in names if _HASHED_NAME.fullmatch(name))


def apply_page_policy(response):
    """Headers for a response that is the modern app's HTML."""
    response.headers["Content-Security-Policy"] = MODERN_APP_CSP
    response.headers["Cache-Control"] = HTML_CACHE_CONTROL
    return response


def apply_asset_policy(response, name, hashed_files):
    """Headers for a build file from /assets. Never use it for anything private."""
    response.headers["Cache-Control"] = (
        HASHED_ASSET_CACHE_CONTROL if name in hashed_files else OTHER_ASSET_CACHE_CONTROL)
    # The app sets no-store on every response that does not carry this mark
    # (services/boxtrack_local_auth/http.py). This is the only place that sets it.
    response.public_build_file = True
    return response
