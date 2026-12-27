"""Browser policy for the modern app's HTML; the only definition of it.

Every HA-local server of the modern app imports this constant instead of
writing its own header, so the Mac preview and a future Home Assistant
listener cannot drift apart. See docs/HA-LOCAL-AUTH.md and docs/DECISIONS.md.
"""

# 'wasm-unsafe-eval' lets same-origin script compile WebAssembly, which the
# product barcode decoder needs (#234). It does not allow eval(), Function(),
# inline script or another origin. Never widen it to 'unsafe-eval', even though
# Chromium's own violation message names that keyword.
MODERN_APP_CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; "
    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'"
)
