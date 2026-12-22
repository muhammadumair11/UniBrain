# Vault city

A prototype that draws a UniBrain vault as a 3D city. Click a building and it lifts off the ground
and comes apart into floors. Each floor is a furnished room, and each object in it is one record.

It is a design study. It is not connected to UniBrain, is not part of the Python package, and has
no automated tests. Every person, organization, book and note in it is invented.

## Run it

```bash
python3 -m http.server 8000 --bind 127.0.0.1 --directory prototypes/vault-city
```

Then open <http://127.0.0.1:8000>. It needs an internet connection: three.js 0.187.0 comes from
jsDelivr and the Overpass font from Google Fonts.

## Files

| File | What it does |
|---|---|
| `index.html`, `style.css` | The page and its look |
| `main.js` | Camera, clicking, opening and closing buildings, routes, search, day and night |
| `plan.js` | Which record gets a building, and what is on each floor |
| `vault.js` | The made-up vault |
| `layout.js` | Streets, blocks and route finding |
| `kit.js`, `light.js` | Shape builder, light and materials |
| `ext-a.js`, `ext-b.js` | Building exteriors |
| `rooms.js`, `things.js` | Room interiors, and the object that stands for each record type |
| `scenery.js` | Land, sea, parks, trees, cars and clouds |

## Before it could show a real vault

- `atlas()` in `src/brain/read/dashboard.py` would have to send more fields, such as confidence,
  probability, due dates and last contact.
- The dashboard works offline and only allows inline scripts, so three.js and the font would have
  to be bundled.
- The street plan has a fixed number of lots. Records beyond that number get no building.
