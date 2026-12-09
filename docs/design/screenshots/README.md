# Find visual verification

Compare the actual screenshots against the desktop screen at the top centre of
[BoxTrack Inventory App Showcase](../reference/boxtrack-showcase.png).
Use only the disposable modern local development fixture; never use an HA
production installation or commit screenshots containing real personal inventory.

From the repository root, with the local fixture running:

```sh
npm install --prefix tools/visual
npm exec --prefix tools/visual -- playwright install chromium
read -rs BOXTRACK_VISUAL_PASSWORD
export BOXTRACK_VISUAL_PASSWORD
npm --prefix tools/visual run find
unset BOXTRACK_VISUAL_PASSWORD
```

The runner defaults to https://127.0.0.1:58443 and username owner.
Override using BOXTRACK_VISUAL_URL (loopback only) and
BOXTRACK_VISUAL_USERNAME. It uses real fixture authentication, reads the
existing dashboard state, and makes no inventory edits or fake recent records.
It saves find-desktop.png (1440×900), find-mobile.png (390×844), and
find-mobile-full.png (full-page mobile review).

**Review gate:** screenshots have not been captured in the connector-only
development environment. Do not mark this PR ready or claim visual parity
until screenshots are captured, reviewed against the original and attached.
