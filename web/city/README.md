# UniBrain City

The local dashboard serves City at the token-protected /city route after onboarding.
Run `uv run unibrain dashboard open --city` from the repository root.
Use **Atlas** for the standard dashboard.

## Development

Use Node 22 or later in this directory.

```sh
npm ci
npm test
npm run build
```

Include the generated `src/brain/interfaces/vault_city.html` with source changes.
It contains Three.js, Overpass, their licenses and an empty JSON marker.
No personal data enters the build. Never save a rendered page in the repository.

The server projects visible Atlas rows and resolved links. The vault adapter uses
paths for identity. The planner gives each record a primary address and collects
overflow on shared floors. The reader fetches source notes through the dashboard's
record endpoint. The reading view renders note Markdown with DOM nodes only,
including headings, lists, quotes, tables, code and links, with no HTML injection.
The city-data endpoint checks visibility on each indexed read. The browser
sends the last visible version and receives null if the graph is unchanged.
The version includes visible file revisions, so body-only edits count.
A foreground tab checks every four seconds with backoff on failure.
Updates reuse geometry while the building model is unchanged. The in-memory
planner reuses vacant lots before extending the island grid in concentric rings.
A full reload discards addresses. No layout is written to the vault. Movement is an illustration
of relationships, not a live stream of activity.

Run the Python city and initialization tests with temporary fixtures. For an
authorized, onboarded Windows installation only, `python web/city/check_live.py`
from the root uses Playwright and Chrome to check directory navigation and source
reads. It requires the local .brain-runtime and saves no screenshots or records.

Run `python web/city/check_growth.py` with Playwright and Chrome for the synthetic
empty, add, edit, remove and growth sequence. Its screenshot in the system temporary
directory contains fictional data only.

## Rendering performance

Run `python web/city/profile_city.py` from the root with Playwright and Chrome.
The probe uses 120 fictional records. It reports frame intervals, WebGL draws and
approximate JavaScript heap usage, then checks shadow reuse during lighting changes
and after selecting a floor. Draw counts measure submitted work, not GPU time.
Compare results on the same hardware and viewport.

Interaction, camera damping and city transitions run at the browser's available
frame rate. Settled views target 30 fps in the city and 20 fps inside a building.
Reduced motion skips stationary redraws. Hidden tabs stop the rendering loop.
Mesh detail, antialiasing, pixel ratio and shadow map resolution stay unchanged.

Each scene has its own shadow pass. When a change moves a shadow caster in the
overlay, set `overlayDirty`. A change to the city uses `R.shadowMap.needsUpdate`.
Moving objects between the two scenes invalidates both.
