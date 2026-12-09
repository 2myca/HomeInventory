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
In disposable CI only, BOXTRACK_VISUAL_EXERCISE_FIXTURE=1 opens existing
synthetic locations, items and boxes and starts a packing session without
adding stock. This exercises actual persisted recents before capture.
It saves find-desktop.png (1440×900), find-mobile.png (390×844), and
find-mobile-full.png (full-page mobile review).

CI captures screenshots on Ubuntu 24.04 and uploads them with the reference
as the `find-dashboard-screenshots` artifact. The first successful capture
was reviewed at desktop and mobile sizes; the next pass tightens hero height,
search width and spacing. Do not mark the PR ready until final captures are
reviewed against the original, including populated recent records.
