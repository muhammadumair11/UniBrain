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
record endpoint. The city-data endpoint checks visibility on each indexed read. The browser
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
