# UniBrain City

UniBrain City is the local dashboard, served at a token-protected address after onboarding.
Run `uv run unibrain dashboard open` from the repository root.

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

The server projects visible records and resolved links. The vault adapter uses
paths for identity.

### How the city grows

`plan.js` turns records into buildings and `growth.js` gives each one a place. The
layout is a pure function of the records and nothing about it is stored. Buildings
are placed in creation order, taken from the ULID in each record id or else its created
date, and each looks only at what was there before it. So a new record never moves
an existing building, in an open page or after a reload. Ships are the exception: they follow
the shoreline when the city needs more land. Deleting a record can move
some of the buildings that came after it, a few in a hundred on average and occasionally many
more, and so can a record that is given an older creation time. Buildings shared by many
records have their own land, so ticking off a task or refiling a note leaves people,
projects and the rest where they are. Districts are lobes that reserve land outward from
the home in the middle. A building's look comes from a hash of its record.
The landscape around the city, the building styles and the six piers are modelled by hand.

Projects, people, organizations, areas, sources, decisions and predictions have
their own buildings. Notes share a building with their folder, days with their month,
tasks with their status and ideas with their kind.

### The living network

`synapse.js` draws one neuron per building and one arc per pair of linked buildings,
each in a single draw call. At rest there are no lines, only sparks that cross each building's strongest link. Every
signal follows recorded links: a record the city recalls, one that is opened, or the
matches for a search. It illustrates relationships, not a live stream of activity.

### Names

`names.js` names the city like a map: plain words beside each building's marker, which
carries a symbol for its kind (`emblems.js`). Every name that fits is shown, spaced further
apart the more buildings are in view. From far above a large city the districts are named
instead, with a few landmarks. Pointing at a building adds one current fact and brings its
neighbours forward. Text and lights ease between states, and the pointer has to rest on a
building for a moment first, so sweeping across the city does not make it flicker.

### Steering

`steer.js` holds the camera between fixed and free. Dragging holds the ground under the
pointer and a throw glides on. A drag may start anywhere, also on a name. Shift-drag, right-drag, a sideways swipe or the dial turn and
tilt, and so does a plain drag while the Move button is set to Turn. The wheel zooms towards the pointer. W A S D or the arrows glide, Q and E turn, R and F
tilt, + and - zoom. A tap on Q or E, or the buttons beside the dial, turn an eighth, so that
the streets line up again. Double-clicking the dial shows the whole city. The edge of the
island pulls back gently, so the city cannot be lost.

### Reading

`reader.js` puts the note between the records that lead to it and the records it
leads to. Neighbours are fetched ahead through the record endpoint and kept in memory
until their revision changes. Following a link stays in the reader, with a trail and
scroll positions for going back. The text is rendered with DOM nodes only, with no
HTML injection.

The city-data endpoint checks visibility on each indexed read. The browser
sends the last visible version and receives null if the graph is unchanged.
The version includes visible file revisions, so body-only edits count.
A foreground tab checks every four seconds with backoff on failure.
Updates reuse geometry while the building model is unchanged. No layout is written
to the vault.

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
frame rate. Settled views target 60 fps in the city and 30 fps inside a building.
Reduced motion skips stationary redraws. Hidden tabs stop the rendering loop.
Mesh detail, antialiasing, pixel ratio and shadow map resolution stay unchanged.

Each scene has its own shadow pass. When a change moves a shadow caster in the
overlay, set `overlayDirty`. A change to the city uses `R.shadowMap.needsUpdate`.
Moving objects between the two scenes invalidates both.
