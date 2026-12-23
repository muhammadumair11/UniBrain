import {blockAt, lots, HALF, N, PITCH, SMALL} from './layout.js';

// The city is a pure function of its records: nothing about the layout is stored. Buildings are
// placed in the order their records were created, and each one only looks at what was already
// there. A new record therefore never moves an existing building, in an open page or after a
// reload. Lots are found by hashing, so removing a record disturbs a short chain, not a street.

const CORE = {c: 3, r: 4};
// Every district is a lobe that grows outward from the core in its own direction (degrees, 90 = harbour).
const LOBES = {P:-112, O:-150, G:-68, R:-30, L:2, B:30, T:52, I:76, W:90, E:108, M:136, A:160, H:-178};

// Buildings that many records share change whenever a task is ticked off or a note is filed
// elsewhere. They have their own third of the blocks, so that never moves anyone's home.
const SHARED = new Set(['T', 'E', 'M', 'G', 'I', 'B', 'W']);

export function hash(text, salt = 0) {
  let h = 2166136261 ^ Math.imul(salt + 1, 374761393);
  for (let i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
  return mix(h);
}
function mix(h) {
  h = Math.imul(h ^ h >>> 15, 2246822519);
  h = Math.imul(h ^ h >>> 13, 3266489917);
  return (h ^ h >>> 16) >>> 0;
}

/** Creation order. Record ids are ULIDs, so they carry the real time a note was made. */
export function byAge(a, b) {
  return a.born - b.born || (a.path < b.path ? -1 : a.path > b.path ? 1 : 0);
}

// The best blocks for a district, nearest first. Cells beyond the searched radius always score
// worse than the ones returned, so a wider search never reorders an earlier answer.
function* frontier(code) {
  const angle = LOBES[code] * Math.PI / 180;
  let done = 0;
  for (let reach = 5; ; reach += Math.ceil(reach / 2)) {
    const found = [];
    for (let r = -reach; r <= reach; r++) for (let c = -reach; c <= reach; c++) {
      // Between a circle and a square: districts fill the corners of the grid too.
      if (SHARED.has(code) !== (hash('land' + c + ',' + r) % 3 === 0)) continue;
      const distance = (c ** 4 + r ** 4) ** .25;
      if (!distance || distance > reach) continue;
      const turn = Math.abs(Math.atan2(Math.sin(Math.atan2(r, c) - angle), Math.cos(Math.atan2(r, c) - angle))) / Math.PI;
      const score = distance * (1 + .25 * turn * turn) + hash(code + c + ',' + r) / 4294967296 * .5;
      if (score < reach && score >= done) found.push([score, CORE.c + c, CORE.r + r]);
    }
    found.sort((a, b) => a[0] - b[0]);
    for (const [, c, r] of found) yield [c, r];
    done = reach;
  }
}

/** Give every building its place. Each needs {id, code, born, path}; ships keep their pier. */
export function settle(buildings) {
  const taken = new Set([CORE.c + ',' + CORE.r]), used = new Map(), lobes = new Map();
  function develop(cell, code) {
    const key = cell[0] + ',' + cell[1];
    if (!used.has(key)) used.set(key, Object.assign(blockAt(cell[0], cell[1]), {code}));
    return used.get(key);
  }
  function lobe(code) {
    if (!lobes.has(code)) lobes.set(code, {next: frontier(code), tiers: [], per: SMALL.has(code) ? 4 : 1, built: 0, room: 0});
    return lobes.get(code);
  }
  // Districts reserve land a ring at a time, when four fifths of what they have is built on.
  // Reserved blocks stay parks until someone moves in.
  function reserve(area) {
    const count = Math.max(1, Math.round((area.per === 4 ? 1 : 2) * 1.35 ** area.tiers.length)), cells = [];
    while (cells.length < count) {
      const cell = area.next.next().value, key = cell[0] + ',' + cell[1];
      if (!taken.has(key)) { taken.add(key); cells.push(Object.assign(cell, {seed: hash(key), full: 0})); }
    }
    area.tiers.push({cells, free: count * area.per});
    area.room += count * area.per;
  }
  // Each building ranks blocks by its own hash with them. If a block changes hands, only the
  // buildings that preferred that block are affected, not the whole ring.
  function pick(id, tier, per, choices) {
    const ranked = [];
    for (const cell of tier.cells) {
      const rank = mix(id ^ cell.seed);
      let i = ranked.length;
      while (i && ranked[i - 1].rank < rank) i--;
      if (i < choices) { ranked.splice(i, 0, {rank, cell}); ranked.length = Math.min(ranked.length, choices); }
    }
    for (const {rank, cell} of ranked) for (let n = 0; n < per; n++) {
      const lot = (rank + n) % per;
      if (!(cell.full & 1 << lot)) return {tier, cell, lot};
    }
  }
  function house(b) {
    const area = lobe(b.code), id = hash(b.id);
    if (area.built >= area.room * .8) reserve(area);
    let spot;
    for (const tier of area.tiers) if (tier.free && (spot = pick(id, tier, area.per, area.per === 4 ? 2 : 3))) break;
    spot ||= pick(id, area.tiers.findLast(t => t.free), area.per, Infinity);
    spot.cell.full |= 1 << spot.lot;
    spot.tier.free--;
    area.built++;
    Object.assign(b, lots(develop(spot.cell, b.code))[spot.lot]);
  }
  for (const b of buildings.slice().sort(byAge)) {
    if (b.code === 'X') Object.assign(b, lots(develop([CORE.c, CORE.r], 'X'))[0]);
    else if (b.kind !== 'ship') house(b);
  }
  let rings = -2;
  for (const {c, r} of used.values()) rings = Math.max(rings, -c, -r, c + 1 - N, r + 1 - N);
  const grid = [];
  for (let r = -rings; r < N + rings; r++) for (let c = -rings; c < N + rings; c++)
    grid.push(used.get(c + ',' + r) || blockAt(c, r));
  const half = HALF + rings * PITCH, scale = (half + 2.15) / (HALF + 2.15);
  for (const ship of buildings) if (ship.kind === 'ship') {
    ship.x = (ship.x - 6.4) * scale + 6.4;
    ship.z *= scale;
  }
  return {grid, rings, half, scale, blocks: used};
}
