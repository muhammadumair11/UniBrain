// Exteriors B: library, monthhouse, depot, greenhouse, court, observatory, ship, station.
// Every kind is spec => { w, d, floorH, lift, base(k), level(k,i,n), roof(k,n) }; y is the bottom of a piece, the front door faces +z.
import { PAL as P, rng } from './kit.js';

// ---------------------------------------------------------------- helpers
const Q = Math.PI / 2, TAU = Math.PI * 2, mod = (a, n) => ((a % n) + n) % n, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const W = '#fbf6ea', GOLD = '#e9b949', DIRT = '#7d5638', SNOW = '#f7fbff', KRAFT = '#c99a62', IRON = '#39424f', SOIL = '#6e4c33';
// Triangle thrift: faces nobody can see are cut from the kit's primitives (backs of things on walls, undersides on the ground, ends of poles).
const FACE = { r: 0, l: 1, t: 2, b: 3, f: 4, k: 5 };
const cut = (g, runs) => { for (const n of Object.keys(g.attributes)) { const a = g.attributes[n], out = new a.array.constructor(runs.reduce((s, r) => s + r[1] - r[0], 0) * 9); let o = 0; for (const [i, j] of runs) { out.set(a.array.subarray(i * 9, j * 9), o); o += (j - i) * 9; } g.setAttribute(n, new a.constructor(out, 3, a.normalized)); } };
const last = k => k.solids[k.solids.length - 1];
const faces = (g, f) => cut(g, [...f].map(c => [FACE[c] * 2, FACE[c] * 2 + 2]));
const thrift = (ground, fn) => (k, ...a) => {
  const { box, cyl, pane, rod } = k;
  k.box = (w, h, d, c, x = 0, y = 0, z = 0, ry = 0, rx = 0, rz = 0) => { box.call(k, w, h, d, c, x, y, z, ry, rx, rz); const g = last(k); if (k.wall) faces(g, d > .4 ? 'rltbf' : 'rltf'); else if (ground || y > .01 && !rx && !rz) faces(g, 'rltfk'); return k; };
  k.pane = (...r) => { pane.apply(k, r); faces(k.panes[k.panes.length - 1], 'f'); return k; };
  k.rod = (...r) => { rod.apply(k, r); cut(last(k), [[0, 16]]); return k; };
  k.cyl = (r1, r2, h, c, x, y, z, seg = 14, rx = 0, ...r) => {
    const R = Math.max(r1, r2), thin = R < .2; if (thin) seg = Math.min(seg, 6);
    cyl.call(k, r1, r2, h, c, x, y, z, seg, rx, ...r); if (!r2) return k;
    const q = +(r1 / r2).toFixed(3), body = q ? 2 * seg : seg, top = q ? seg : 0, g = last(k);
    if (thin || r1 < .01) cut(g, [[0, body]]); else if (k.wall && rx === Q) cut(g, h > .13 ? [[0, body + top]] : [[body, body + top]]); else if (ground || y > .01 && !rx) cut(g, [[0, body + top]]);
    return k;
  };
  try { fn(k, ...a); } finally { delete k.box; delete k.cyl; delete k.pane; delete k.rod; k.wall = k.back = false; }
};
/** fn draws things that sit on a wall behind them (local -z) */
const onWall = (k, fn) => { const o = k.wall; k.wall = true; fn(k); k.wall = o; };
const only = (k, f, draw) => { const { box, cyl } = k; delete k.box; delete k.cyl; draw(); k.box = box; k.cyl = cyl; typeof f === 'string' ? faces(last(k), f) : cut(last(k), f); };   // draw one piece, keep just these faces
const bar = (k, ...a) => only(k, 'f', () => k.box(...a));   // glazing bar: front only
const span = (n, w) => Array.from({ length: n }, (_, i) => (i - (n - 1) / 2) * w / n);          // n centres spread over a width w
/** whatever fn draws as solid becomes window glass (for sloped, curved and round panes) */
const glassy = (k, fn) => { const n = k.solids.length; fn(k); k.panes.push(...k.solids.splice(n)); };
/** draw with a non uniform scale round x,y,z */
const stretch = (k, x, y, z, sx, sy, sz, fn) => { const o = k.m; k.m = o.clone().multiply(o.clone().makeTranslation(x, y, z)).multiply(o.clone().makeScale(sx, sy, sz)); fn(k); k.m = o; };
/** draw with x pushed sideways by s for every unit of height */
const lean = (k, x, y, z, s, fn) => { const o = k.m, m = o.clone().identity(); m.elements[4] = s; k.m = o.clone().multiply(o.clone().makeTranslation(x, y, z)).multiply(m); fn(k); k.m = o; };
/** a block with half round ends, along x; f says which faces are needed */
const pill = (k, L, R, h, c, y, f = 'tbfk') => {
  const N = 12, put = (draw, runs) => only(k, runs, draw);
  put(() => k.box(L, h, R * 2, c, 0, y, 0), [...f].map(c => [FACE[c] * 2, FACE[c] * 2 + 2]));
  for (const x of [0, 1]) { const a = x * N / 2, b = a + N / 2; put(() => k.cyl(R, R, h, c, (.5 - x) * L, y, 0, N), [f.includes('f') && [2 * a, 2 * b], f.includes('t') && [2 * N + a, 2 * N + b], f.includes('b') && [3 * N + a, 3 * N + b]].filter(Boolean)); }
};
/** the four walls of a w x d block: fn(k, side, distance to wall, wall length); local +z points outwards. side 0 = front, 1 = +x, 2 = back, 3 = -x */
const sides = (k, w, d, fn, only = [0, 1, 2, 3]) => only.forEach(s => k.at(0, 0, 0, s * Q, k => { k.back = s === 2; onWall(k, k => fn(k, s, (s % 2 ? w : d) / 2, s % 2 ? d : w)); k.back = false; }));
/** n places round a circle, local +z outwards, number 0 at the front */
const around = (k, n, fn) => { for (let j = 0; j < n; j++) k.at(0, 0, 0, j * TAU / n, k => { k.back = j / n > .3 && j / n < .7; onWall(k, k => fn(k, j)); k.back = false; }); };
const drum = (k, r, h, c, y = 0, seg = 16, r1 = r) => k.cyl(r1, r, h, c, 0, y, 0, seg, 0, Math.PI / seg);      // a flat facet looks to the front
const flat = (r, seg) => r * Math.cos(Math.PI / seg);
const disc = (k, r, t, c, x, y, z, seg = 12) => k.cyl(r, r, t, c, x, y - t / 2, z, seg, Q);                    // upright disc, y = centre
/** upper half of an upright disc: the head of an arch */
const arch = (k, r, t, c, x, y, z, seg = 12) => { const n = k.solids.length; onWall(k, k => disc(k, r, .1, c, x, y, z + (t - .1) / 2, seg)); cut(k.solids[n], [[seg / 4, seg * .75]]); };
const log = (k, r, len, c, x, y, z, seg = 8) => k.cyl(r, r, len, c, x, y - len / 2, z, seg, 0, 0, Q);         // lying along x, y = centre

/** window on a wall at z. o: f frame colour, m bars, t transom, arch, sill, shut shutters, box flowers, awn awning, hood */
const win = (k, x, y, z, w, h, o = {}) => onWall(k, k => {
  const f = o.f || W; if (k.back) o = { f: o.f, g: o.g, m: o.m ? 1 : 0, sill: o.sill };
  k.box(w + .24, h + .24, .1, f, x, y - .12, z);
  if (o.arch) { arch(k, w / 2 + .12, .08, f, x, y + h, z); glassy(k, k => arch(k, w / 2, .06, o.g || P.glass, x, y + h, z + .05)); }
  k.pane(w, h, x, y, z + .06, 0, o.g || P.glass);
  for (const b of span((o.m || 0) + 1, w).slice(1)) bar(k, .08, h + (o.arch ? w * .42 : 0), .1, f, x + b - w / (o.m + 1) / 2, y, z + .075);
  if (o.t) bar(k, w, .08, .1, f, x, y + h * (o.t === 1 ? .62 : o.t), z + .07);
  if (o.sill) k.box(w + .42, .12, .3, o.sill, x, y - .24, z + .08);
  if (o.shut) for (const s of [-1, 1]) k.box(w * .42, h + .1, .1, o.shut, x + s * (w * .71 + .13), y - .05, z + .03);
  if (o.box) { k.box(w + .1, .22, .3, o.wood || P.wood, x, y - .32, z + .2); for (const b of span(2, w)) k.ball(.17, o.box, x + b, y - .16, z + .22, 1.5, .9, 1, 5); }
  if (o.awn) k.box(w + .5, .1, .85, o.awn, x, y + h + .02, z + .42, 0, .5);
  if (o.hood) k.box(w + .5, .16, .3, o.hood, x, y + h + .14, z + .06);
});
/** a storey block: plinth band, wall, cornice and a floor coloured top, exactly H high */
const body = (k, w, d, H, c, { band = P.stone, corn = W, top = P.sand, x = 0, z = 0, out = .15 } = {}) => {
  only(k, 'rlfk', () => k.box(w, H - .2, d, c, x, .1, z)); k.box(w + .14, .3, d + .14, band, x, 0, z);
  k.box(w + out * 2, .24, d + out * 2, corn, x, H - .27, z); k.box(w - .1, .05, d - .1, top, x, H - .05, z);
};
const roundBody = (k, r, H, c, { band = P.stone, corn = W, top = P.sand, seg = 16, r1 = r, out = .15 } = {}) => {
  drum(k, r, H - .2, c, .1, seg, r1); cut(last(k), [[0, 2 * seg]]); drum(k, r + .1, .3, band, 0, seg); drum(k, r1 + out, .24, corn, H - .27, seg); drum(k, r1 - .1, .05, top, H - .05, seg); cut(last(k), [[2 * seg, 3 * seg]]);
};
const door = (k, x, z, w, h, c, o = {}) => onWall(k, k => {
  k.box(w + .32, h + .16, .2, o.f || W, x, 0, z); k.box(w, h, .12, c, x, .02, z + .07);
  if (o.two) bar(k, .06, h, .06, o.f || W, x, .02, z + .13);
  if (o.lit !== 0) for (const s of o.two ? [-1, 1] : [0]) k.pane(w * (o.two ? .3 : .55), h * .38, x + s * w / 4, h * .5, z + .12);
  bar(k, .1, .16, .1, GOLD, x + w * (o.two ? .12 : .38), h * .42, z + .13);
  if (o.hood) { k.box(w + .8, .14, .7, o.hood, x, h + .22, z + .32); }
});
const column = (k, x, z, h, r = .2, c = W, y = 0, seg = 8) => { k.cyl(r * .85, r, h - .32, c, x, y + .16, z, seg); if (r >= .2) cut(last(k), [[0, 2 * seg]]); k.box(r * 2.7, .16, r * 2.7, c, x, y, z); k.box(r * 2.6, .16, r * 2.6, c, x, y + h - .16, z); };
/** steps from height h at z down to the ground, walking towards +z */
const steps = (k, x, z, w, h, n = 3, c = P.stone, run = .34) => { for (let j = 0; j < n; j++) k.box(w, Math.max(.2, h * (n - j) / (n + 1)), run * (j + 1), c, x, 0, z + run * (j + 1) / 2); };
const flag = (k, x, y, z, h, c, c2 = c) => { k.cyl(.04, .06, h, W, x, y, z, 6); k.ball(.1, GOLD, x, y + h - .03, z, 1, 1, 1, 5); k.box(.62, .6, .05, c, x + .33, y + h - .72, z, .16); k.box(.55, .6, .05, c2, x + .88, y + h - .77, z - .03, -.2); };
const chimney = (k, x, z, h, c = P.brick, y = 0) => { k.box(.7, h, .6, c, x, y, z); k.box(.88, .16, .78, P.stone, x, y + h - .1, z); k.cyl(.13, .16, .36, P.clay, x, y + h, z, 7); };
/** pitched roof, ridge along x. o: wall (gable end colour), e eave, t, rows, snow */
const pitched = (k, w, d, h, c, o = {}) => {
  const e = o.e ?? .3, t = o.t || .16, a = Math.atan2(h, d / 2), L = Math.hypot(h, d / 2) + e;
  k.gable(w - .06, h - .04, d - .06, o.wall || W, 0, .02, 0);
  const strip = (s, from, to, lift, th, ww, col) => { const m = (from + to) / 2 * L, n = lift + th / 2; k.box(ww, th, (to - from) * L, col, 0, h - m * Math.sin(a) + n * Math.cos(a) - th / 2, s * (m * Math.cos(a) + n * Math.sin(a)), 0, s * a); };
  for (const s of [-1, 1]) { strip(s, 0, 1, 0, t, w + e * 2, c); for (let j = 1; j <= (o.rows || 0); j++) strip(s, j / (o.rows + 1) - .012, j / (o.rows + 1) + .012, t, .05, w + e * 2, o.rc || W); if (o.snow) { strip(s, 0, o.snow, t, .16, w + e * 2 - .1, SNOW); } }
  k.box(w + e * 2 + .06, .2, .3, o.snow ? SNOW : o.ridge || c, 0, h + t * .55, 0);
};
/** round roof, axis along z. o: n segments, t, c, glass, ribs (count), rc rib colour, stripe */
const vault = (k, w, h, d, o = {}) => {
  const n = o.n || 10, t = o.t || .16, pt = j => { const a = Math.PI * j / n; return [-Math.cos(a) * w / 2, Math.sin(a) * h]; };
  for (let j = 0; j < n; j++) {
    const [x0, y0] = pt(j), [x1, y1] = pt(j + 1), L = Math.hypot(x1 - x0, y1 - y0), a = Math.atan2(y1 - y0, x1 - x0), mx = (x0 + x1) / 2, my = (y0 + y1) / 2;
    const slab = (dep, th, c, z, f = 'tfk') => only(k, j && j < n - 1 ? f : f + 'rlb', () => k.box(L + th * .7, th, dep, c, mx, my - th / 2, z, 0, 0, a));
    if (o.glass && !(o.solid || []).includes(j)) glassy(k, () => slab(d - .1, t * .6, o.glass, 0, 't')); else slab(d - .1, t, o.stripe && j % 2 ? o.stripe : o.c, 0);
    for (let r = 0; r < (o.ribs || 0); r++) slab(o.rw || .22, t + .16, o.rc || W, (r / (o.ribs - 1) - .5) * (d - .2));
  }
};
/** half round wall under a vault; glass or solid */
const lunette = (k, w, h, z, c, glass) => { const f = k => stretch(k, 0, .02, z, w / 2, h, .09, k => { k.dome(1, c, 0, 0, 0, 1, 4); cut(last(k), [[0, 2], ...[0, 1, 2, 3, 4, 5, 6].map(i => [4 + i * 8, 8 + i * 8])]); }); glass ? glassy(k, f) : f(k); };
const clock = (k, x, y, z, r, hour = 10, rim = P.navy, face = P.paper) => onWall(k, k => {
  disc(k, r * 1.16, .2, rim, x, y, z, 16); disc(k, r, .1, face, x, y, z + .09, 16);
  for (let j = 0; j < 4; j++) bar(k, j % 2 ? r * .2 : r * .09, j % 2 ? r * .09 : r * .2, .05, P.ink, x + Math.sin(j * Q) * r * .8, y + Math.cos(j * Q) * r * .8 - (j % 2 ? r * .045 : r * .1), z + .14);
  for (const [a, L, c] of [[hour * TAU / 12, r * .55, P.rose], [0, r * .78, P.ink]]) bar(k, r * .11, L, .05, c, x + Math.sin(a) * L / 2, y + Math.cos(a) * L / 2 - L / 2, z + (c === P.ink ? .17 : .2), 0, 0, -a);
});
const tree = (k, x, z, s = 1, c = P.green, kind = 'round', y = .1) => k.at(x, y, z, x * 3.1 + z, k => {
  if (kind === 'pine') { k.cyl(.1, .13, .5, P.darkwood, 0, 0, 0, 5); [[.85, 1.1, .4], [.66, .95, 1], [.44, .85, 1.6]].forEach(([r, h, y], j) => k.cone(r, h, j === 2 && c === SNOW ? SNOW : j % 2 ? '#3d8059' : P.pine, 0, y, 0, 7)); if (c === SNOW) k.cone(.5, .5, SNOW, 0, 1.42, 0, 7); return; }
  if (kind === 'cypress') { k.cyl(.07, .1, .3, P.darkwood, 0, 0, 0, 5); k.ball(.36, c, 0, .2, 0, 1, 3.1, 1, 6); return; }
  k.cyl(.08, .14, 1.1, P.darkwood, 0, 0, 0, 6);
  if (kind === 'bare') { k.rod([0, .9, 0], [.5, 1.7, .1], .05, P.darkwood); k.rod([0, .8, 0], [-.45, 1.6, .2], .05, P.darkwood); k.rod([0, 1, 0], [.05, 1.9, -.3], .05, P.darkwood); k.ball(.32, SNOW, .45, 1.6, .1, 1.3, .6, 1, 5); k.ball(.29, SNOW, -.42, 1.5, .2, 1.3, .6, 1, 5); k.ball(.32, SNOW, .05, 1.8, -.25, 1.2, .6, 1, 5); return; }
  k.ball(.74, c, 0, .85, 0, 1, 1, 1, 7); k.ball(.46, c, .42, .8, .25, 1, 1, 1, 5);
}, s);
const bush = (k, x, z, r = .38, c = P.green, y = .1) => k.ball(r, c, x, y - r * .25, z, 1.15, .95, 1.1, 5);
const hedge = (k, x, z, w, d, c = P.green, h = .55) => k.box(w, h, d, c, x, .1, z);
const bench = (k, x, z, ry = 0, c = P.wood) => k.at(x, .12, z, ry, k => { k.box(1.3, .1, .4, c, 0, .32, 0); k.box(1.3, .32, .08, c, 0, .5, -.2, 0, -.15); for (const s of [-.48, .48]) k.box(.1, .34, .36, IRON, s, 0, 0); });
const lamp = (k, x, z, y = .1, h = 1.9) => { k.cyl(.05, .09, h, IRON, x, y, z, 6); k.ball(.2, P.yellow, x, y + h - .05, z, 1, 1, 1, 5); k.cone(.24, .16, IRON, x, y + h + .27, z, 6); };
const bin = (k, x, z, c = P.teal) => { k.box(.42, .62, .42, c, x, .12, z); k.box(.5, .1, .5, IRON, x, .74, z); };
const bike = (k, x, z, ry, c = P.rose) => k.at(x, .12, z, ry, k => { for (const s of [-.4, .4]) disc(k, .26, .05, IRON, s, .27, 0, 8); k.rod([-.4, .27, 0], [.25, .55, 0], .035, c); k.rod([.4, .27, 0], [.28, .72, 0], .035, c); k.box(.22, .06, .12, P.darkwood, -.16, .6, 0); k.box(.05, .05, .36, IRON, .28, .7, 0); });
const fence = (k, x0, z0, x1, z1, n, c = W, h = .55) => { const L = Math.hypot(x1 - x0, z1 - z0), a = Math.atan2(-(z1 - z0), x1 - x0); k.at((x0 + x1) / 2, .1, (z0 + z1) / 2, a, k => { k.box(L, .07, .06, c, 0, h * .7, 0); k.box(L, .07, .06, c, 0, h * .3, 0); for (let j = 0; j <= n; j++) k.box(.1, h, .1, c, (j / n - .5) * L, 0, 0); }); };
const parcel = (k, x, y, z, w, h, d, ry = 0, c = KRAFT, string = P.rose) => k.at(x, y, z, ry, k => { k.box(w, h, d, c); k.box(w + .05, h + .025, .08, string); if (w * h > .5) k.box(.08, h + .045, d + .05, string); });
const crate = (k, x, y, z, s, c = P.wood, ry = 0) => k.at(x, y, z, ry, k => { k.box(s, s, s, c); for (const j of [0, 1]) k.box(s + .08, s * .16, s + .08, P.darkwood, 0, .01 + j * s * .8, 0); });
const pallet = (k, x, z, ry, r, y = .12) => k.at(x, y, z, ry, k => { k.box(1.25, .14, 1.05, P.wood); const c = r.pick([KRAFT, P.sand, P.teal, P.clay, P.yellow]), h = r.range(.5, 1.15); k.box(1.08, h, .9, c, 0, .14, 0); k.box(1.12, .08, .94, W, 0, .14 + h * .5, 0); if (r() > .5) k.box(.6, .42, .6, KRAFT, .1, .14 + h, 0, .3); });
const container = (k, x, y, z, len, c, ry = 0) => k.at(x, y, z, ry, k => { k.box(1.9, 1.7, len, c, 0, .02, 0); for (const j of span(6, len)) k.box(1.98, 1.46, .18, c, 0, .14, j); for (const s of [-1, 1]) { k.box(2.02, .14, .14, IRON, 0, .02, s * len / 2); k.box(2.02, .14, .14, IRON, 0, 1.6, s * len / 2); } for (const s of [-.4, .4]) k.box(.07, 1.4, .06, W, s, .18, len / 2 + .02); });
const van = (k, x, z, ry, c, y = .14) => k.at(x, y, z, ry, k => { // nose to +z
  k.box(1.7, 1.5, 2.3, c, 0, .3, -.45); k.box(1.6, .75, 1.1, c, 0, .3, 1.15); k.box(1.5, .7, .7, c, 0, 1.02, .85); k.box(1.76, .2, 2.34, W, 0, .95, -.45); k.pane(1.3, .5, 0, 1.12, 1.2); k.pane(.5, .42, .74, 1.14, .85, Q); k.pane(.5, .42, -.74, 1.14, .85, -Q);
  for (const s of [-1.05, 1.05]) log(k, .3, 1.82, IRON, 0, .3, s, 8); k.box(1.62, .16, .1, IRON, 0, .34, 1.7); for (const s of [-.55, .55]) k.box(.26, .16, .06, P.yellow, s, .62, 1.71); });
/** ground of a lot: kerb, ground, foundation with a tiled top that still looks finished when the house has gone */
const lot = (k, size, w, d, lift, { g = P.grass, plinth = P.stone, tile = P.sand, tile2 = W, path = 2, pz = 0, px = 0, round = 0, pc = P.pavement } = {}) => {
  k.box(size, .1, size, P.pavement); k.box(size - .4, .1, size - .4, g, 0, .03, 0);
  if (path) k.box(path, .1, size / 2 - d / 2 + .1 - pz, pc, px, .06, (size / 2 + d / 2 + pz) / 2 - .1);
  if (round) { drum(k, w / 2 + .28, lift - .12, plinth, 0, round); drum(k, w / 2 + .1, .12, tile2, lift - .12, round); const lid = [[2 * round, 3 * round]]; drum(k, w / 2 - .5, .12, tile, lift - .1, round); cut(last(k), lid); drum(k, w / 5, .12, plinth, lift - .08, round); cut(last(k), lid); return; }
  k.box(w + .5, lift - .12, d + .5, plinth); k.box(w + .2, .1, d + .2, tile2, 0, lift - .12, 0); k.box(w - .8, .1, d - .8, tile, 0, lift - .1, 0);
  for (const s of [-1, 1]) k.box((w - .8) / 4, .1, d - .8, tile2, s * (w - .8) / 4, lift - .08, 0); k.box(w - 1.6, .1, .5, plinth, 0, lift - .06, 0);
};

// ---------------------------------------------------------------- library
const LIB = { __proto__: null, book: ['stack', 'dome', 'stack', 'round'], article: ['page', 'dome', 'page', 'archive'], talk: ['hall', 'hall', 'round', 'hall'], podcast: ['cast', 'cast', 'cast', 'cast'], report: ['archive', 'page', 'archive', 'dome'], course: ['college', 'round', 'college', 'college'] };
const library = spec => {
  const { seed, status } = spec, v = mod(seed, 4), r0 = rng(seed + 11), H = 3.4, all = ['stack', 'dome', 'college', 'round', 'page', 'cast', 'hall', 'archive'];
  const shape = (LIB[status] || all)[LIB[status] ? v : mod(seed, 8)], u = mod(Math.floor(seed / 4) + v, 4);
  const blue = ['#2f72b8', '#2b8ca6', '#3b55a8', '#4a9fd0'][u], deep = ['#1f4f87', '#1f6476', '#293c7c', '#2f76a3'][u], stone = [W, '#f6ead6', '#eef1f0', '#fbe6d6'][mod(u + v, 4)], accent = [P.clay, GOLD, P.rose, P.orange][v];
  const [w, d] = { stack: [6.8, 5.6], dome: [7, 6.4], round: [7.2, 7.2], page: [6.4, 6], cast: [7.2, 5], hall: [7, 7], archive: [7, 6.4], college: [7.4, 5.4] }[shape], lift = shape === 'stack' ? .5 : .7, R = w / 2, isRound = shape === 'round' || shape === 'hall';
  const books = ['#2f72b8', P.clay, '#2f8f8b', GOLD, '#c94f6d', '#3b55a8', '#5f9e52'], bookC = i => i === 0 ? blue : books[mod(i * 2 + seed, 7)] === blue ? P.clay : books[mod(i * 2 + seed, 7)];
  const rr = i => shape === 'hall' ? R - .3 : R - .45;
  const bubble = (k, y, s) => k.at(0, y, 0, .3, k => { // a speech bubble, readable from both sides
    k.box(.95, .95, .3, blue, -.75, .02, 0, 0, 0, Math.PI / 4); k.box(.62, .62, .46, W, -.75, .3, 0, 0, 0, Math.PI / 4); k.box(3.6, 2, .3, blue, 0, .5, 0); k.box(3.9, 1.6, .28, blue, 0, .7, 0); k.box(3.3, 1.65, .5, W, 0, .68, 0);
    for (const x of [-.95, 0, .95]) for (const f of [0, Math.PI]) k.at(0, 0, 0, f, k => onWall(k, k => disc(k, .28, .1, x ? x < 0 ? accent : P.teal : blue, x, 1.5, .24, 10))); }, s);
  return {
    w, d, floorH: H, lift,
    base(k) {
      lot(k, 9.4, w, d, lift, { g: shape === 'cast' ? '#e6dcc8' : P.grass, tile: '#cfe0ea', tile2: stone, path: 2.4, round: isRound ? 16 : 0 });
      steps(k, 0, d / 2 + (isRound ? .2 : .25), 2.6, lift, 3, W, .28);
      const f = d / 2 + .75, e = 4.25;
      if (shape === 'stack') { // a book left on the lawn, a pencil as a lamp post
        k.at(-3.2, .13, 3.85, .25, k => { k.box(1.5, .1, 1, accent); k.box(1.4, .18, .9, P.paper, 0, .1, 0); k.box(1.5, .1, 1, accent, 0, .28, 0); });
        for (const s of [[3.5, 3.7]]) { k.cyl(.17, .17, 1.9, P.yellow, s[0], .1, s[1], 6); k.cone(.17, .4, P.sand, s[0], 2, s[1], 6); k.cyl(.18, .18, .2, P.pink, s[0], .1, s[1], 6); }
        tree(k, 4.05, -3.6, .9, P.green); tree(k, -4.05, -3.4, .75, P.lime);
      } else if (shape === 'hall') { for (const s of [-1, 1]) for (const j of [0, 1]) k.box(1.5 - j * .4, .22 + j * .22, .4, W, s * 3.4, .1, 4.24 - j * .42); tree(k, -4, -4, .9); tree(k, 4, -4, 1, P.lime); lamp(k, 2, 4.3); lamp(k, -2, 4.3); }
      else if (shape === 'cast') { bench(k, -2.8, 3.9); bin(k, -1.6, 3.9, blue); for (const x of [2.4, 3.7]) { k.box(1, .4, 1, W, x, .1, 3.8); bush(k, x, 3.8, .45, P.green, .5); } tree(k, 3.9, -3.9, .85, P.lime); tree(k, -4, -3.8, .8, P.green, 'cypress'); tree(k, -3, -3.9, .7, P.green, 'cypress'); }
      else { for (const s of [-1, 1]) { hedge(k, s * 3, e, 2.6, .4, P.pine, .5); lamp(k, s * 1.55, e); tree(k, s * 4.1, -3.9, .8, s > 0 ? P.green : P.lime); if (!isRound) tree(k, s * 4.2, d / 2 - .3, .75, P.pine, 'cypress'); } bench(k, 2.9, f, 0); if (!isRound) bike(k, -2.9, f, .1, accent); }
    },
    level(k, i, n) {
      const r = rng(seed * 31 + i);
      if (shape === 'stack') return k.at(0, 0, 0, i ? [.07, -.08, .04][i % 3] + (i % 2 ? Math.PI : 0) : 0, k => {
        const c = bookC(i), x = .25;
        k.box(w - .1, .3, d, c, 0, 0, 0); k.box(w - .1, .3, d, c, 0, H - .3, 0); k.box(w - .75, H - .5, d - .5, P.paper, x - .15, .25, 0);
        for (let y = .62; y < H - .4; y += .56) k.box(w - .69, .05, d - .44, '#dcc9a0', x - .15, y, 0);
        stretch(k, -w / 2 + .32, H / 2, 0, .42, 1, 1, k => { k.cyl(H / 2, H / 2, d - .02, c, 0, -(d - .02) / 2, 0, 12, Q); stretch(k, 0, 0, 0, 1, .97, 1, k => { for (const z of [-1.9, 1.9]) k.cyl(H / 2 + .05, H / 2 + .05, .2, GOLD, 0, -.1, z, 12, Q); }); k.box(.3, 1.3, 1.7, W, -H / 2 + .1, -.65, 0); k.box(.3, .2, 1.1, c, -H / 2 + .04, .15, 0); k.box(.3, .2, .8, c, -H / 2 + .04, -.25, 0); });
        const z = d / 2 - .25;
        if (!i) { door(k, .2, z, 1.5, 2.1, deep, { two: 1, hood: accent }); for (const s of [-1.8, 2.1]) win(k, s, .95, z, 1.3, 1.25, { m: 1, f: W, sill: c }); }
        else for (const s of span(4, 5.2)) win(k, s + .25, .9, z, .8, 1.5, { f: W, t: 1 });
        k.at(0, 0, 0, Math.PI, k => { for (const s of span(3, 5)) win(k, s - .25, .95, z, .9, 1.3, { f: W, t: 1 }); });
        k.at(0, 0, 0, Q, k => { for (const s of span(3, 4.4)) win(k, s, .95, w / 2 - .28, .8, 1.3, { f: W, t: 1 }); });
        k.box(.42, i ? 1.5 : 1.2, .06, i % 2 ? GOLD : accent, 2.7, H - (i ? 1.75 : 1.45), d / 2 + .04); // bookmark ribbon
      });
      if (isRound) {
        const N = 16, R1 = rr(i), a = z => flat(z, N);
        if (!i && shape === 'round') {
          drum(k, R, .22, P.stone, 0, N); drum(k, R - .95, H - .5, stone, .2, N); drum(k, R, .3, W, H - .56, N); drum(k, R + .12, .22, blue, H - .27, N); drum(k, R - .2, .05, '#cfe0ea', H - .05, N);
          around(k, 10, (k, j) => { k.at(0, 0, 0, TAU / 20, k => { k.cyl(.17, .195, H - .9, W, 0, .2, R - .38, 6); k.box(.52, .16, .52, W, 0, H - .72, R - .38); }); if (j) k.at(0, 0, 0, 0, k => win(k, 0, 1, a(R - .95), .85, 1.3, { f: blue, t: 1 })); });
          door(k, 0, a(R - .95), 1.3, 2.3, deep, { two: 1 }); return;
        }
        roundBody(k, R1, H, i % 2 ? stone : shape === 'hall' && !i ? blue : stone, { corn: i % 2 || shape === 'hall' ? blue : W, seg: N, top: '#cfe0ea', out: .22 });
        around(k, 8, (k, j) => {
          const z = a(R1);
          if (!i && j === 0) { door(k, 0, z, 1.25, 2.2, deep, { two: 1 }); k.box(3, .2, 1, accent, 0, 2.5, z + .3); for (const x of [-1.3, 1.3]) k.cyl(.07, .07, 2.4, W, x, .1, z + .65, 6); }
          else if (shape === 'hall' && !i) { k.pane(1, 2, 0, .6, z + .03); k.box(.1, 2, .1, W, 0, .6, z + .05); }
          else win(k, 0, .75, z, .85, i % 2 ? 1.3 : 1.55, { arch: 1, f: i % 2 ? blue : W, sill: i % 2 ? W : blue });
          k.at(0, 0, 0, TAU / 16, k => k.box(.26, H - .5, .16, shape === 'hall' && !i ? W : i % 2 ? W : blue, 0, .25, z + .03));
        });
        return;
      }
      if (shape === 'cast') {
        const rad = d / 2 - .1, L = w - .2 - rad * 2, s = i && i === n - 1 && n > 2 ? .9 : 1;
const pill0 = (R, h, c, y, f) => pill(k, L * s, R, h, c, y, f);
        pill0(rad * s - .1, H - .1, i % 2 ? stone : W, .05, 'fk'); pill0(rad * s, .3, i ? blue : deep, 0); pill0(rad * s + .08, .3, W, H - .33); pill0(rad * s - .15, .04, '#cfe0ea', H - .04, 't');
        glassy(k, () => pill0(rad * s - .03, 1.15, P.glass, 1.15, 'fk')); pill0(rad * s, .14, blue, 2.42); if (i) pill0(rad * s, .12, blue, .9);
        const z = rad * s;
        for (const x of [-1.05, 1.05]) k.box(.14, 1.2, .1, W, x, 1.13, z); for (const x of [-1, 0, 1]) k.box(.12, 1.2, .1, W, x, 1.13, -z);
        k.box(1.5, H - .2, .4, i ? blue : deep, 0, .1, z + .02);
        if (!i) { door(k, 0, z + .2, 1.1, 2, accent, { two: 1 }); stretch(k, 0, 2.35, z - .1, 1.5, 1, 1, k => k.cyl(1.05, 1.05, .2, W, 0, 0, 0, 14)); }
        else { disc(k, .52, .14, W, 0, 1.7, z + .25, 14); disc(k, .36, .14, accent, 0, 1.7, z + .3, 12); disc(k, .13, .14, W, 0, 1.7, z + .35, 8); }
        return;
      }
      if (shape === 'page') {
        body(k, w - .2, d - .2, H, stone, { band: blue, corn: i % 2 ? blue : W, top: '#cfe0ea' });
        sides(k, w - .2, d - .2, (k, s, z, len) => {
          const lines = (x, y, nn, ww) => { for (let j = 0; j < nn; j++) k.box(j === nn - 1 ? ww * .6 : ww, .11, .08, j ? '#a9bccb' : deep, x - (j === nn - 1 ? ww * .2 : 0), y - j * .3, z + .02); };
          if (s === 0 && !i) { door(k, 0, z, 1.4, 2.1, accent, { two: 1, hood: blue }); for (const q of [-1, 1]) win(k, q * 2.05, .8, z, 1.3, 1.6, { m: 1, t: 1, sill: blue }); }
          else { const q = (i + s) % 2 ? 1 : -1; win(k, q * len * .22, .75, z, 2, 1.75, { m: 2, t: 1, f: s % 2 ? blue : W, sill: accent }); lines(-q * len * .27, 2.35, 5, 1.7); }
        }); return;
      }
      if (shape === 'archive') {
        const g = Math.min(i, 3) * .45, ww = w - .3 - g, dd = d - .3 - g;
        body(k, ww, dd, H, i % 2 ? '#dbe7ee' : stone, { band: i ? blue : deep, corn: blue, top: '#cfe0ea' });
        sides(k, ww, dd, (k, s, z, len) => {
          if (s === 0 && !i) { door(k, 0, z, 1.5, 2.2, deep, { two: 1, hood: accent }); for (const q of [-1, 1]) { win(k, q * 2.2, .7, z, 1.4, 1.8, { m: 1, t: 1 }); column(k, q * 1.15, z + .12, H - .4, .16); } return; }
          for (const x of span(4, len - .5)) { win(k, x, .7, z, .85, i % 2 ? 1.1 : 1.7, { f: i % 2 ? blue : W }); if (i % 2) k.box(.85, .34, .1, [accent, blue, GOLD][r() * 3 | 0], x, 2.1, z + .02); }
        }); return;
      }
      if (shape === 'college') {
        const ww = w - .3, dd = d - .5; body(k, ww, dd, H, stone, { band: deep, corn: W, top: '#cfe0ea' });
        sides(k, ww, dd, (k, s, z, len) => {
          const xs = s % 2 ? span(2, len) : span(5, len);
          xs.forEach((x, j) => { if (s === 0 && j === 2) return; win(k, x, .85, z, .72, i % 2 ? 1.45 : 1.3, { arch: 1, t: .7, f: i % 2 ? blue : W, sill: deep }); });
          if (!(s % 2)) for (const x of [-len / 2 + .13, len / 2 - .13]) k.box(.3, H - .5, .34, W, x, .2, z + .05);
        });
        const z = dd / 2; k.box(1.7, H - .3, .5, blue, 0, .05, z + .02); // stair tower in front
        if (!i) door(k, 0, z + .27, 1.1, 2.1, accent, { two: 1 }); else win(k, 0, .75, z + .27, .8, 1.5, { arch: 1, m: 1 }); return;
      }
      // dome: a little temple of reading
      if (!i) {
        k.box(w, .22, d, P.stone); k.box(w - .4, H - .5, d - 1.6, stone, 0, .2, -.6); k.box(w, .34, d, W, 0, H - .6, 0); k.box(w + .24, .22, d + .24, blue, 0, H - .27, 0); k.box(w - .1, .05, d - .1, '#cfe0ea', 0, H - .05, 0);
        for (const x of [-2.9, -1.15, 1.15, 2.9]) column(k, x, d / 2 - .42, H - .82, .25, W, .22, 9);
        const z = d / 2 - 1.4; door(k, 0, z, 1.4, 2.3, deep, { two: 1 }); for (const q of [-1, 1]) win(k, q * 2.05, .95, z, .85, 1.2, { arch: 1, f: blue });
        k.at(0, 0, -.6, 0, k => sides(k, w - .4, d - 1.6, (k, s, z, len) => { for (const x of span(s === 2 ? 3 : 2, len)) win(k, x, .95, z, .9, 1.2, { arch: 1, f: s === 2 ? W : blue, sill: blue }); }, [1, 2, 3])); return;
      }
      body(k, w - .5, d - .5, H, i % 2 ? '#dfeaf0' : stone, { band: W, corn: i % 2 ? W : blue, top: '#cfe0ea' });
      sides(k, w - .5, d - .5, (k, s, z, len) => { for (const x of span(3, len)) win(k, x, .8, z, .85, i % 2 ? 1.75 : 1.4, i % 2 ? { f: blue, t: 1, hood: W } : { arch: 1, f: W, sill: blue }); for (const x of [-len / 2 + .16, len / 2 - .16]) k.box(.3, H - .5, .14, W, x, .25, z); if (i === 1 && !s) { k.box(2.4, .14, .7, W, 0, .5, z + .3); k.box(2.4, .45, .07, blue, 0, .64, z + .6); } });
    },
    roof(k, n) {
      const cupola = (y, R, sy = 1, seg = 14) => { k.dome(R, blue, 0, y, 0, sy, seg); drum(k, .5, .6, W, y + R * sy - .12, 8); around(k, 4, k => k.pane(.24, .36, 0, y + R * sy + .02, .46)); k.cone(.62, .55, deep, 0, y + R * sy + .46, 0, 8); k.ball(.14, GOLD, 0, y + R * sy + .94, 0, 1, 1, 1, 5); };
      if (shape === 'stack') {
        if (v % 4 === 0 || LIB[status] && u % 2) { drum(k, 2.3, .5, W, 0, 14); drum(k, 2.12, .5, stone, .4, 14); around(k, 7, k => k.pane(.6, .3, 0, .5, flat(2.12, 14) + .02)); cupola(.9, 2.2, .9, 16); }
        else { // an open book lies on top
          k.box(w - .5, .16, d - .3, accent, 0, 0, 0); for (const s of [-1, 1]) { k.box(2.7, .34, d - .8, P.paper, s * 1.5, .34, 0, 0, 0, s * .16); k.box(1.5, .3, d - .8, P.paper, s * .85, .52, 0, 0, 0, -s * .05); for (let j = 0; j < 5; j++) k.box(1.9, .05, .16, j ? '#a9bccb' : blue, s * 1.65, .72, -1.7 + j * .8, 0, 0, s * .16); } k.box(.36, .06, d - .1, P.rose, 0, .86, .25);
          k.box(.36, .8, .06, P.rose, 0, .1, d / 2 + .13); k.box(1.4, .5, 1.4, P.paper, -1.7, .1, 0);
        } return;
      }
      if (shape === 'round') { drum(k, R - .5, .4, W, 0, 16); drum(k, R - .75, .7, stone, .3, 16); around(k, 8, k => k.pane(.7, .4, 0, .45, flat(R - .75, 16) + .02)); drum(k, R - .55, .18, W, 1, 16); cupola(1.15, R - .75, v % 2 ? .75 : 1.02); return; }
      if (shape === 'hall') { drum(k, R - .15, .25, W, 0, 16); k.cyl(1.5, R - .25, 1.3, blue, 0, .25, 0, 16, 0, Math.PI / 16); around(k, 8, k => k.box(.12, .1, 2.35, W, 0, .92, 2.28, 0, .6)); drum(k, 1.6, .25, W, 1.5, 16); k.cyl(.1, .14, .7, IRON, 0, 1.7, 0, 6); bubble(k, 2.25, .95); return; }
      if (shape === 'cast') {
        const y = 1.5; pill(k, 3.4, 1.4, y, W, 0, 'fk'); glassy(k, () => pill(k, 3.4, 1.43, .7, P.glass, .45, 'fk')); pill(k, 3.4, 1.52, .2, blue, y, 'tfk');
        const mast = (x, s) => k.at(x, y + .2, 0, 0, k => { for (let j = 0; j < 5; j++) k.cyl(.26 - j * .045, .31 - j * .045, .95, j % 2 ? W : P.brick, 0, j * .95, 0, 6); for (const [yy, rr] of [[2.2, .75], [3.1, .55], [4, .36]]) k.cyl(rr, rr, .07, GOLD, 0, yy, 0, 10); k.ball(.2, P.brick, 0, 4.7, 0, 1, 1, 1, 5); }, s);
        const mic = (x, s) => k.at(x, y + .2, 0, .3, k => { k.cyl(.5, .6, .2, IRON, 0, 0, 0, 12); k.cyl(.1, .1, .8, IRON, 0, .2, 0, 6); k.cyl(.62, .62, 1.1, blue, 0, 1.3, 0, 12); k.dome(.62, blue, 0, 2.4, 0, 1, 10); k.cyl(.35, .62, .4, blue, 0, .92, 0, 12); for (let j = 0; j < 4; j++) { k.cyl(.65, .65, .09, W, 0, 1.42 + j * .3, 0, 12); cut(last(k), [[0, 24]]); } }, s);
        if (v % 2) { mast(0, 1); k.cyl(.7, .15, .35, W, 1.9, y + .5, .3, 12, .8, .5); k.cyl(.7, .15, .35, W, -1.9, y + .5, .3, 12, .8, -.5); for (const s of [-1.9, 1.9]) { k.cyl(.07, .1, .5, IRON, s, y + .2, .1, 6); k.ball(.13, accent, s + (s > 0 ? -.3 : .3), y + 1, .65, 1, 1, 1, 5); } } else { mic(-1.1, 1.15); mast(1.7, .75); } return;
      }
      if (shape === 'page') { k.box(w + .1, .2, d + .1, W); k.at(0, .2, 0, v % 2 ? Q : 0, k => { const a = v % 2 ? d : w, b = v % 2 ? w : d; pitched(k, a - .2, b - .2, 2, blue, { wall: P.paper, e: .32, t: .16 }); pitched(k, a - .55, b - .75, 2.1, P.paper, { wall: P.paper, e: .2, t: .34 }); k.at(0, .02, 0, 0, k => { for (const s of [-1, 1]) for (let j = 0; j < 3; j++) k.box(a * .55 - j * .5, .06, .16, j ? '#a9bccb' : deep, s * .4, 2.12 - j * .55, s * (.75 + j * .83), 0, s * Math.atan2(2.02, b / 2 - .37)); }); }); k.box(.4, .6, .1, accent, 1.6, 0, v % 2 ? 0 : d / 2 + .18); return; }
      if (shape === 'archive') {
        const g = Math.min(n - 1, 3) * .45, ww = w - .3 - g, dd = d - .3 - g; k.box(ww + .2, .3, dd + .2, W); k.box(ww - .3, .1, dd - .3, P.grass, 0, .24, 0);
        [[1.1, P.sky], [1.9, blue], [2.9, deep]].forEach(([h, c], j) => { const x = (j - 1) * ww * .29; k.box(1.35, h, 1.7, c, x, .3, -.3); k.box(1.5, .16, 1.85, W, x, .3 + h, -.3); for (let y = .7; y < h; y += .75) k.pane(.8, .36, x, y, .56); });
        for (const s of [-1, 1]) bush(k, s * ww * .36, dd * .32, .4, P.pine, .35); k.box(1.2, .1, .5, P.wood, 0, .55, dd * .36); return;
      }
      if (shape === 'college') {
        k.box(w, .16, d - .2, W); k.at(0, .16, 0, 0, k => pitched(k, w - .3, d - .5, 1.9, blue, { wall: stone, rows: 2, rc: deep, ridge: W }));
        k.at(0, .16, d / 2 - .75, Q, k => pitched(k, 1.5, 2.2, 1.35, blue, { wall: stone, e: .18 })); disc(k, .32, .1, P.glass, 0, .72, d / 2 + .04, 10);
        k.box(1.5, 1.6, 1.5, W, 0, 1.6, 0); sides(k, 1.5, 1.5, (k, s, z) => clock(k, 0, 2.62, z - .06, .42, 4, blue), [0, 1]); k.box(1.75, .16, 1.75, blue, 0, 3.2, 0);
        drum(k, .62, .6, deep, 3.36, 8); k.box(2.1, .16, 2.1, deep, 0, 3.96, 0, .4); k.ball(.12, GOLD, 0, 4.1, 0, 1, 1, 1, 6); k.rod([0, 4.16, 0], [.95, 4.16, .5], .04, GOLD); k.box(.14, .6, .14, GOLD, .98, 3.55, .55); return;
      }
      k.box(w - .2, .28, d - .2, W); if (n === 1 || v % 2) { k.at(0, .28, d / 2 - .55, Q, k => k.gable(1, 1.1, w - .6, stone)); k.at(0, .28, d / 2 - .55, 0, k => { disc(k, .3, .1, blue, 0, .42, .51, 10); }); }
      drum(k, 2.5, .3, blue, .25, 16); drum(k, 2.35, 1.1, stone, .5, 16); around(k, 8, k => { k.pane(.5, .6, 0, .75, flat(2.35, 16) + .02); k.at(0, 0, 0, TAU / 16, k => k.box(.2, .9, .16, W, 0, .6, 2.32)); }); drum(k, 2.55, .2, W, 1.55, 16); cupola(1.72, 2.35);
    },
  };
};

// ---------------------------------------------------------------- monthhouse: the season is the building's coat
const monthhouse = spec => {
  const m = mod(spec.seed - 1, 12) + 1, s = m === 12 || m < 3 ? 0 : m < 6 ? 1 : m < 9 ? 2 : 3, v = mod(m, 4), H = 3.1, w = v === 2 ? 6.6 : 6, d = 5.8, lift = .45, up = v % 2 === 0;
  const wall = [['#8fb4cf', '#c8573f', '#e9ddc6'], ['#f7c7cc', '#cfe3b4', '#f9e3a8'], ['#f8cf5a', '#5fb7b2', '#f3a07a'], ['#d98a4a', '#a8503c', '#d9b25c']][s][(m + 1) % 3], alt = [W, W, W, '#f3e2c0'][s];
  const roofC = [P.navy, '#7b9f5a', '#e07b4c', '#7a3b32'][s], trim = s === 3 ? '#fff1d6' : W, doorC = [P.brick, P.teal, P.blue, '#3f6b4f'][s], leaf = [SNOW, ['#f4a3b5', '#f7bccb', '#ee8fa0'][m % 3], '#6fae4e', ['#e88a2e', '#d9622b', '#c9472f'][m % 3]][s];
  const flower = [P.brick, P.pink, P.rose, P.orange][s], timber = P.darkwood;
  return {
    w, d, floorH: H, lift,
    base(k) {
      const g = [SNOW, '#97c96a', '#86b956', '#b8a552'][s];
      lot(k, 9.4, w, d, lift, { g, path: 1.4, px: -1.3, plinth: v === 1 ? P.brick : P.stone, pc: s ? P.sand : '#dfe8ee' }); steps(k, -1.3, d / 2 + .25, 1.7, lift, 2, P.stone, .3);
      for (const [a, b] of [[-4.55, -2.2], [-.4, 4.55]]) fence(k, a, 4.5, b, 4.5, a < -1 ? 2 : 4, W);
      const kind = s === 0 ? 'bare' : 'round'; tree(k, 3.75, 3.6, 1, leaf, kind); tree(k, -3.85, -3.8, 1.05, s === 0 ? SNOW : leaf, s === 0 ? 'pine' : 'round'); tree(k, 4.05, -3.7, .85, s === 0 ? SNOW : leaf, s === 0 ? 'pine' : 'round');
      if (s === 0) { k.at(1.7, .1, 3.85, .3, k => { k.ball(.5, W, 0, 0, 0, 1, .9, 1, 7); k.ball(.34, W, 0, .75, 0, 1, 1, 1, 6); k.cyl(.2, .2, .26, IRON, 0, 1.34, 0, 8); k.cyl(.3, .3, .05, IRON, 0, 1.33, 0, 8); k.cyl(.001, .06, .3, P.orange, 0, .95, .42, 5, Q); k.box(.62, .12, .62, P.brick, 0, .76, 0); }); for (const [x, z, r] of [[-3.6, 3.7, .6], [3.95, .6, .55], [-3.95, .2, .55]]) k.ball(r, SNOW, x, -.1, z, 1.3, .6, .9, 7); }
      if (s === 1) { for (let j = 0; j < 9; j++) k.ball(.13, [P.yellow, P.pink, P.rose, W][j % 4], .2 + j * .33, .12, 3.95 + (j % 2) * .22, 1, 1.2, 1, 5); k.box(.9, .03, .9, leaf, 3.6, .135, 3.2, .4); bush(k, -3.5, 3.8, .4, P.lime); bench(k, 4.05, .5, Q, W); }
      if (s === 2) { k.cyl(.05, .05, 1.9, W, 1.9, .1, 3.8, 6); k.cone(1.05, .45, flower, 1.9, 1.75, 3.8, 10); k.cone(.55, .3, W, 1.9, 2.02, 3.8, 10); k.box(1.3, .16, .5, P.wood, 1.9, .3, 3.85); k.box(1.5, .1, .7, P.sky, -3.7, .14, 3.6); bush(k, -3.7, 2.9, .3, P.green); for (let j = 0; j < 4; j++) { k.cyl(.03, .03, .9, P.green, 4.25, .1, -1.5 + j * .7, 5); disc(k, .2, .06, P.yellow, 4.25, 1.05, -1.5 + j * .7, 7); } }
      if (s === 3) { for (const [x, z, r] of [[1.2, 3.9, .5], [-3.7, 3.7, .45], [4.1, 1, .4]]) { k.ball(r, leaf, x, 0, z, 1.4, .55, 1.1, 6); k.ball(r * .5, P.yellow, x + .3, .06, z + .25, 1.3, .6, 1, 5); } for (const [x, r] of [[-.25, .26], [-2.55, .22]]) { k.ball(r, P.orange, x, .1, 3.75, 1.2, .9, 1.2, 7); k.cyl(.03, .05, .14, P.green, x, .1 + r * 1.75, 3.75, 5); } bench(k, 2.7, 3.7, 0, P.wood); }
    },
    level(k, i, n) {
      const c = v === 0 ? (i % 2 ? wall : i ? alt : wall) : v === 2 && i ? alt : wall, ww = w - .2, dd = d - .2, a = v === 0 && i ? 'timber' : v === 1 ? 'brick' : v === 3 ? 'board' : 'render';
      body(k, ww, dd, H, c, { band: i ? trim : P.stone, corn: trim, top: P.wood, out: .1 });
      sides(k, ww, dd, (k, f, z, len) => {
        const awn = s === 2 ? (f % 2 ? 0 : flower) : 0, o = { f: trim, m: 1, t: 1, sill: s === 0 ? SNOW : trim, awn, shut: a === 'render' && f % 2 === 0 ? doorC : 0, box: s && i && !f ? flower : 0 };
        if (a === 'timber') { for (const x of [-len / 2 + .1, -len / 6, len / 6, len / 2 - .1]) k.box(.2, H - .5, .1, timber, x, .28, z + .02); k.box(len, .16, .1, timber, 0, 1.0 - .25, z + .03); }
        if (a === 'brick') for (const y of [.62, 2.6]) k.box(len + .06, .1, .1, trim, 0, y, z + .02);
        if (a === 'board') for (const y of [.5, .85, 1.2, 1.55, 1.9, 2.25, 2.6]) bar(k, len, .05, .06, trim, 0, y, z);
        if (f) { for (const x of f === 2 ? [-1.7, 1.7] : a === 'timber' ? [0] : [-1.3, 1.3]) win(k, x, 1.05, z, a === 'timber' ? 1.3 : 1, 1.2, o); return; }
        if (!i) {
          door(k, -1.3, z, 1.05, 2.05, doorC, { f: trim }); k.box(1.7, .12, .8, roofC, -1.3, 2.32, z + .4); if (s === 0) { k.box(1.7, .14, .8, SNOW, -1.3, 2.44, z + .4); disc(k, .25, .1, P.pine, -1.3, 1.55, z + .2, 8); }
          if (v === 1 || v === 3) { k.box(2, 2.3, .5, trim, 1.35, 0, z + .2); k.pane(1.6, 1.25, 1.35, .85, z + .47); for (const x of [.95, 1.75]) k.box(.09, 1.25, .1, trim, x, .85, z + .48); k.box(2.2, .16, .7, s ? roofC : SNOW, 1.35, 2.28, z + .24); } else win(k, 1.35, .85, z, 1.5, 1.4, { ...o, shut: 0, box: s ? flower : 0 });
        } else for (const x of a === 'timber' ? [0] : i % 2 ? [-1.5, 1.5] : [-1.75, 0, 1.75]) win(k, x, 1.02, z, a === 'timber' ? 1.4 : i % 2 ? 1.05 : .75, 1.25, { ...o, shut: i % 2 ? o.shut : 0 });
      });
    },
    roof(k, n) {
      const h = v === 3 ? 2.7 : 3.1; k.box(w, .14, d, trim);
      k.at(0, .14, 0, Q, k => pitched(k, d - .2, w - .2, h, roofC, { wall: v === 0 ? alt : wall, e: .3, rows: s ? 3 : 0, rc: ['', '#68894b', '#c4613a', '#93503f'][s], snow: s ? 0 : .8, ridge: trim }));
      const z = d / 2 + .02, y = 1.1; // the big calendar or clock: the month is the marked square, or where the short hand points
      if (up) clock(k, 0, y + .12, z, .92, m, doorC);
      else k.at(0, v === 3 ? .95 : 1.05, z, 0, k => { const y = 0, z = 0; k.box(2.2, 1.86, .16, P.paper, 0, y - .9, z + .05); k.box(2.3, .46, .2, P.brick, 0, y + .6, z + .05); for (const x of [-.65, .65]) k.box(.12, .3, .12, IRON, x, y + .92, z + .13); for (let j = 0; j < 12; j++) { const now = j + 1 === m; bar(k, now ? .42 : .34, now ? .36 : .27, .07, now ? P.rose : j < m ? P.sky : '#e2d6bd', -.76 + (j % 4) * .505, y + .17 - (j / 4 | 0) * .47 - (now ? .045 : 0), z + (now ? .14 : .12)); } }, v === 3 ? .8 : .9);
      win(k, 0, 2.18, z - .02, .4, .34, { f: trim }); k.at(0, 0, 0, Math.PI, k => win(k, 0, .7, z - .02, 1.1, 1, { f: trim, m: 1 }));
      k.at(1.75, .9, -1.2, 0, k => { chimney(k, 0, 0, 2.2, v === 1 ? P.sand : P.brick); if (!s) k.box(.8, .12, .7, SNOW, 0, 2.24, 0); });
      if (s === 1) { k.box(.05, .5, .05, IRON, 0, h + .3, 1.5); k.ball(.16, W, 0, h + .72, 1.5, 1.8, .8, .8, 5); }
      if (s === 2) { k.cyl(.035, .05, 1.2, W, 0, h + .2, d / 2 - .3, 6); k.box(.05, .5, .8, flower, 0, h + .85, d / 2 - .72); }
      if (s === 3) k.at(0, h + .3, 1.4, .6, k => { k.cyl(.03, .04, .6, IRON, 0, 0, 0, 5); k.box(.9, .07, .06, IRON, 0, .4, 0); k.box(.4, .3, .06, P.orange, -.1, .5, 0); k.cone(.14, .24, IRON, .5, .32, 0, 5); });
    },
  };
};

// ---------------------------------------------------------------- depot
const depot = spec => {
  const { seed, status } = spec, v = mod(seed, 4), quiet = status === 'dropped', H = 3.6, lift = .8, w = quiet ? 10.4 : 14, d = quiet ? 8 : 9.6, nd = quiet ? 3 : 4;
  const S = [{ c: '#c8573f', b: '#a8432f', t: '#f6e3c0', roof: '#5f7f93', dr: '#2f8f8b' }, { c: '#3a9a96', b: '#23707a', t: W, roof: '#f0a03c', dr: '#f8cf5a' }, { c: '#f3d9a4', b: '#d9a95a', t: W, roof: '#3f7fb5', dr: '#c8573f' }, { c: '#5a83a8', b: '#38597c', t: '#fbeed2', roof: '#c8573f', dr: '#f0a03c' }][v];
  const c = quiet ? '#d3bd98' : S.c, open = status === 'doing', shut = status === 'done' || quiet;
  const bays = span(nd, w - 1);
  return {
    w, d, floorH: H, lift,
    base(k) {
      const r = rng(seed * 7 + 3), f = d / 2 + .3;
      k.box(19, .1, 19, P.pavement); k.box(18.6, .1, 18.6, quiet ? '#a9bd80' : '#8b9099', 0, .03, 0); k.box(w + 1.2, .06, 19 / 2 - d / 2, quiet ? '#b9b8a6' : '#777d88', 0, .1, (9.3 + d / 2) / 2);
      k.box(w + .6, lift - .12, d + .6, P.concrete); k.box(w + .2, .1, d + .2, P.stone, 0, lift - .12, 0); k.box(w - .6, .1, d - .6, '#c9b48f', 0, lift - .1, 0); for (const x of bays) { k.box(.16, .1, d - 1, W, x, lift - .08, 0); }
      for (const x of bays) { for (const s of [-1.1, 1.1]) k.box(.2, .5, .16, IRON, x + s, .2, f + .06); k.box(2, .14, .1, P.yellow, x, lift - .28, f + .03); } // dock edges
      for (let j = 0; j <= nd; j++) k.box(.12, .04, 3.4, quiet ? '#d9d6c4' : W, (j - nd / 2) * (w - 1) / nd, .145, f + 2.1);
      steps(k, -w / 2 - .1 + .5, f, .9, lift, 3, P.stone, .3);
      if (quiet) {
        for (const [x, z, q] of [[-7.6, 6.9, 1.2], [7.6, -6.5, 1.5], [-7.8, -5.5, 1.3], [7.9, 7.4, 1]]) tree(k, x, z, q, r.pick([P.green, P.lime, '#79a84f'])); for (let j = 0; j < 11; j++) bush(k, r.range(-8.6, 8.6), r() > .5 ? r.range(5.4, 8.6) : r.range(-8.8, -5.6), r.range(.22, .5), r.pick([P.green, P.lime, P.pine, '#e6c84f'])); for (let j = 0; j < 8; j++) k.ball(.12, r.pick([W, P.yellow, P.pink]), r.range(-6, 6), .12, r.range(5.6, 8.8), 1, 1, 1, 5);
        container(k, 7.4, .1, 0, 4.2, '#7fb0a8'); bush(k, 7.4, .6, .6, P.green, 1.85); bush(k, 7, -1, .45, P.lime, 1.85); bench(k, -7.4, 1, Q); bike(k, -7.2, 3, 1.3, P.teal); return;
      }
      const cc = [P.brick, P.teal, P.yellow, P.blue, P.orange, P.plum], a = r() * 6 | 0;
      container(k, 8.35, .12, -6, 5.2, cc[a]); container(k, 8.35, .12, -.2, 5.2, cc[(a + 1) % 6]); container(k, 8.3, 1.86, -4.8, 5.2, cc[(a + 2) % 6], .02); if (v % 2) container(k, 8.4, 3.6, -5.6, 5.2, cc[(a + 3) % 6], -.03);
      for (const z of [-7.6, -5.9]) crate(k, -8.4, .12, z, 1.2, P.wood, r.range(-.1, .1)); crate(k, -8.4, 1.32, -6.8, 1.1, '#d49a5e', .3); for (let j = 0; j < 3; j++) k.cyl(.42, .42, 1.05, cc[(a + j) % 6], -8.5, .12, -4.1 + j * .95, 9);
      const fork = (x, z, ry) => k.at(x, .14, z, ry, k => { k.box(.9, .55, 1.3, P.yellow, 0, .22, 0); k.box(.8, .08, .8, IRON, 0, 1.5, -.1); for (const s of [-.36, .36]) { k.box(.07, .8, .07, IRON, s, .75, .2); k.box(.07, .8, .07, IRON, s, .75, -.45); k.box(.09, 1.5, .09, IRON, s * .7, .1, .75); k.box(.1, .06, .8, P.concrete, s * .7, .14, 1.15); } for (const s of [-.4, .4]) log(k, .22, 1, IRON, 0, .22, s, 8); k.box(.7, .55, .7, KRAFT, 0, .2, 1.2); });
      if (open) { [0, 2, 3].forEach((b, j) => van(k, bays[b] + .02, f + 2.2, 0, [P.yellow, W, P.teal, P.clay][(j + v) % 4])); fork(bays[1], f + 1.5, Math.PI); pallet(k, 8.3, 4.6, 0, r); pallet(k, 8.3, 6.1, 0, r); pallet(k, -8.4, 3.6, .1, r); lamp(k, -8.6, 8.6, .1, 3); }
      else if (status === 'done') { for (const x of [-6.6, -2.2, 2.2, 6.6]) { k.box(1.5, .5, .9, P.wood, x, .12, 8.5); bush(k, x - .35, 8.5, .42, P.green, .55); bush(k, x + .4, 8.5, .36, P.pink, .55); } van(k, 8.2, 5.4, Math.PI, W); tree(k, -8.3, 7.4, 1.1); tree(k, -8.3, 2.4, 1.2, P.lime); bench(k, -8.3, 5, Q); }
      else { const todo = status === 'todo'; for (let j = 0; j < (todo ? 12 : 5); j++) pallet(k, todo ? -5.8 + (j % 6) * 2.05 : bays[j % 4] + (j > 3 ? 1.4 : 0), f + (todo ? 1.7 + (j / 6 | 0) * 1.7 : 1.4), r.range(-.08, .08), r); fork(todo ? 8 : 5.2, f + (todo ? 2 : 2.7), todo ? -Q : .5); pallet(k, -8.4, 3, 0, r); if (!todo) van(k, -5.2, f + 2.3, Math.PI, P.orange); lamp(k, -8.6, 8.6, .1, 3); }
    },
    level(k, i, n) {
      const r = rng(seed * 17 + i), ww = w - .3, dd = d - .3, cc = i % 2 && v !== 1 ? (v === 2 ? '#fbeccb' : v === 0 ? '#dc7a58' : '#7fa5c4') : c, wall = quiet ? c : cc;
      body(k, ww, dd, H, wall, { band: i ? S.t : S.b, corn: quiet ? S.t : i === n - 1 ? S.t : S.b, top: P.concrete });
      sides(k, ww, dd, (k, s, z, len) => {
        if (v === 0 || v === 3) for (const x of span(s % 2 ? 4 : nd + 1, len + len / (s % 2 ? 4 : nd) - .4)) k.box(.4, H - .5, .16, v ? S.t : S.b, clamp(x, -len / 2 + .17, len / 2 - .17), .28, z + .04); // piers
        else if (v === 1) for (const y of [.55, 2.95]) k.box(len + .08, .16, .1, S.t, 0, y, z + .01);
        if (!s && !i) {
          bays.forEach((x, j) => {
            const o = open && j !== 1 || status === 'todo' && j === 1 || !status && j === 2, dw = 2.1, dh = 2.5; k.box(dw + .4, dh + .24, .14, S.t, x, .02, z + .03);
            if (o) { k.box(dw, dh, .1, '#3a2f2c', x, .04, z + .08); k.pane(dw - .3, dh - .75, x, .06, z + .12, 0, '#d9a765'); log(k, .22, dw + .1, S.dr, x, dh - .2, z + .2, 8); crate(k, x - .45, .05, z + .42, .7, P.wood); k.box(.6, .5, .5, KRAFT, x + .5, .05, z + .4); }
            else { k.box(dw, dh, .1, quiet ? '#9cb7a6' : S.dr, x, .04, z + .08); for (let y = .45; y < dh; y += .42) k.box(dw, .06, .06, quiet ? '#86a391' : S.b, x, y, z + .12); k.box(.4, .08, .1, IRON, x, .2, z + .16); }
            k.box(.8, .3, .1, S.t, x, dh + .36, z + .04); k.box(.34 * (1 + j % 2 * .5), .14, .1, S.b, x, dh + .44, z + .08); lampW(k, x + 1.3, dh + .1, z);
          });
          k.box(len - .4, .16, 1.15, quiet ? S.t : S.roof, 0, 3.05, z + .55); for (const x of span(nd + 1, len + 1)) k.rod([clamp(x, -len / 2 + .4, len / 2 - .4), 3.5, z + .05], [clamp(x, -len / 2 + .4, len / 2 - .4), 3.2, z + 1], .035, IRON); return;
        }
        if (s % 2 && !i) { door(k, len / 2 - 1.6, z, 1, 2.1, S.dr, { f: S.t }); for (const x of [-2.7, -.6]) win(k, x, 1.7, z, 1.6, .95, { m: 2, f: S.t }); if (v !== 0) k.box(len - .8, .3, .06, S.roof, 0, .75, z + .01); return; }
        const m = v === 0 ? span(s % 2 ? 3 : nd, len - (s % 2 ? 1.6 : 0)) : [0];
        if (v === 0) for (const x of m) win(k, x, .85, z, 1.7, 1.45, { arch: i % 2, m: 2, t: 1, f: S.t, sill: S.t });
        else if (v === 1) { k.box(len - .7, 1.5, .12, S.t, 0, .95, z); k.pane(len - .9, 1.3, 0, 1.05, z + .06); for (const x of span(s % 2 ? 6 : 9, len - .9).slice(1)) bar(k, .12, 1.3, .1, S.t, x - (len - .9) / (s % 2 ? 12 : 18), 1.05, z + .08); }
        else for (const x of span(s % 2 ? 3 : nd, len - .5)) win(k, x, .85, z, v === 2 ? 1.9 : 1.5, v === 2 ? 1.2 : 1.6, { m: v === 2 ? 1 : 2, t: v === 3 ? 1 : 0, f: S.t, hood: v === 2 ? S.roof : 0, sill: v === 3 ? S.b : 0 });
        if (!s && i === n - 1 && !quiet) { // hoist over a loading hatch
          k.box(1.5, 2.3, .2, S.t, 0, .4, z + .08); k.box(1.2, 2.05, .2, S.dr, 0, .5, z + .13); k.box(.24, .24, 1.7, IRON, 0, 3.02, z + .75); k.cyl(.03, .03, .9, IRON, 0, 2.15, z + 1.4, 5); crate(k, 0, 1.45, z + 1.4, .72, P.wood, .3);
        }
      });
      if (quiet) for (let j = 0; j < 8; j++) { const q = r() * 4 | 0; sides(k, ww, dd, (k, s, z, len) => k.ball(r.range(.35, .7), r.pick([P.green, P.lime, P.pine]), (r() > .5 ? 1 : -1) * (len / 2 - r.range(.2, 1)), r.range(0, i ? 1.4 : 2), z, 1, 1.3, .35, 6), [q]); }
    },
    roof(k, n) {
      const ww = w - .3, dd = d - .3; k.box(w, .2, d, S.t);
      if (status === 'done') { flag(k, -ww / 2 + .7, .2, dd / 2 - .5, 3.6, P.green, '#7dbb6c'); k.at(ww / 2 - 2, 1, dd / 2 + .3, 0, k => { disc(k, .98, .16, W, 0, 0, 0, 16); disc(k, .84, .16, P.green, 0, 0, .05, 16); onWall(k, k => { bar(k, .2, .62, .1, W, -.3, -.42, .12, 0, 0, .75); bar(k, .2, 1.05, .1, W, .14, -.5, .13, 0, 0, -.6); }); }); }
      if (quiet || v === 3) { const g = quiet ? 2 : 3, gw = ww / g; for (const x of span(g, ww)) k.at(x, .2, 0, Q, k => { pitched(k, dd - .3, gw - .3, 1.7, quiet ? '#b9826a' : S.roof, { wall: quiet ? c : S.c, e: .12, rows: 2, rc: quiet ? '#a8745d' : '#b04b36' }); for (const s of [1, -1]) k.at(0, 0, 0, s * Q, k => { k.box(.95, .8, .1, S.t, 0, .32, dd / 2 - .16); k.pane(.75, .6, 0, .42, dd / 2 - .1); k.box(.07, .6, .1, S.t, 0, .42, dd / 2 - .09); }); }); if (quiet) { bush(k, -2, 1.5, .5, P.lime, 1.4); k.cyl(.45, .35, .2, P.darkwood, 1.6, 1.85, -1, 8); k.ball(.18, W, 1.6, 1.95, -1, 1.3, 1, 1, 6); } else for (const x of [-gw / 2, gw / 2]) { k.cyl(.3, .36, 1.3, P.concrete, x, .2, -2.6, 8); k.cone(.5, .35, IRON, x, 1.55, -2.6, 8); } return; }
      if (v === 0) { const t = 4, tw = ww / t, h = 1.9; for (const x of span(t, ww)) { lean(k, x, .2, 0, tw / 2 / h - .012, k => k.gable(dd - .1, h, tw - .04, S.c, 0, 0, 0, Q)); const L = Math.hypot(tw, h); k.box(L + .1, .14, dd + .16, S.roof, x - .06, .2 + h / 2 + .01, 0, 0, 0, Math.atan2(h, tw)); k.at(0, .2, 0, 0, k => { k.pane(dd - .7, h - .55, x + tw / 2 + .01, .25, 0, Q); for (const z of span(6, dd - .7).slice(1)) k.box(.1, h - .5, .1, S.t, x + tw / 2 + .02, .22, z - (dd - .7) / 12); }); } chimney(k, -ww / 2 + .9, -dd / 2 + .8, 3.4, S.b, .2); return; }
      if (v === 1) { k.at(0, .2, 0, 0, k => { vault(k, ww, 3, dd, { n: 10, c: S.roof, t: .2, ribs: 4, rc: '#d9822b', rw: .26 }); for (const s of [0, Math.PI]) k.at(0, 0, 0, s, k => { lunette(k, ww - .3, 2.85, dd / 2 - .3, S.c, 0, 14); k.box(6, 1.3, .16, S.t, 0, .2, dd / 2 - .14); k.pane(5.7, 1.05, 0, .32, dd / 2 - .06); for (const x of span(5, 5.7).slice(1)) bar(k, .12, 1.05, .1, S.t, x - .57, .32, dd / 2 - .05); disc(k, .5, .14, S.t, 0, 2.1, dd / 2 - .16, 12); }); }); for (const z of [-2.4, 0, 2.4]) { k.cyl(.4, .48, .5, W, 0, 3.15, z, 9); k.cone(.62, .36, P.concrete, 0, 3.64, z, 9); } return; }
      k.box(ww, .45, .25, S.t, 0, .15, dd / 2 - .1); k.box(ww, .45, .25, S.t, 0, .15, -dd / 2 + .1); for (const s of [-1, 1]) k.box(.25, .42, dd - .4, S.t, s * (ww / 2 - .1), .16, 0); // flat roof with lantern, tank and solar panels
      k.box(6.5, .9, 2.6, S.c, -1.6, .2, -1.8); k.pane(6.1, .5, -1.6, .45, -.48); k.pane(6.1, .5, -1.6, .45, -3.12); for (const x of [-3.1, -1.6, -.1]) k.box(.14, .55, .1, S.t, x, .43, -.46); k.box(6.9, .16, 3, S.roof, -1.6, 1.1, -1.8);
      for (const x of span(4, 8.4)) { k.box(1.8, .08, 1.5, P.navy, x - 1.6, .62, 2.2, 0, .45); k.box(1.84, .02, .06, P.sky, x - 1.6, .71, 2.22, 0, .45); k.box(.1, .55, .1, IRON, x - 1.6, .2, 1.8); }
      for (const [x, z] of [[4.3, -2.6], [5.9, -2.6], [4.3, -1.1], [5.9, -1.1]]) k.cyl(.07, .07, 1.5, IRON, x, .2, z, 5); k.cyl(1.25, 1.25, 1.6, S.dr, 5.1, 1.7, -1.85, 12); k.cyl(1.29, 1.29, .16, W, 5.1, 2.35, -1.85, 12); k.cone(1.4, .7, S.roof, 5.1, 3.3, -1.85, 12); k.box(1.2, .6, 1, P.concrete, 5, .2, 2.4); k.cyl(.35, .35, .1, IRON, 5, .8, 2.4, 9);
    },
  };
};
const lampW = (k, x, y, z) => { k.box(.08, .08, .4, IRON, x, y, z + .2); k.cone(.2, .2, IRON, x, y - .16, z + .4, 6); };

// ---------------------------------------------------------------- greenhouse
const greenhouse = spec => {
  const { seed } = spec, v = mod(seed, 4), H = 3.2, lift = .4, round = v === 1 || v === 2, seg = v === 1 ? 10 : 8, w = round ? 7 : v ? 5.6 : 7.2, d = round ? 7 : v ? 7 : 5.4;
  const rib = [W, W, '#e4f1e6', W][v], knee = ['#f3ead8', '#3f7a6b', '#e07b4c', '#b9523c'][v], g = ['#bfe4e2', '#a9dcd6', '#c9e8cf', '#b7dfea'][v], greens = [P.green, P.lime, P.pine, '#79b64f'], blooms = [P.pink, P.orange, P.yellow, P.rose, P.lilac];
  const dim = i => { const s = 1 - Math.min(i, 5) * .13; return [(w - .3) * s, (d - .3) * s]; };
  // planting behind a clear bay, and the big leafy mass in the middle of a storey
  const plants = (k, x, z, r, y0) => { const h = r.range(1.1, 1.75); k.ball(h * .46, r.pick(greens), x + r.range(-.12, .12), y0, z, 1, 1.12, .85, 5); if (r() > .5) k.ball(.19, r.pick(blooms), x + r.range(-.35, .35), y0 + r.range(.35, .9), z + .5, 1, 1, 1, 5); };
  const mass = (k, x, z, rx, rz, y0, top, c) => { const q = (top - y0) / 2; k.ball(q, c, x, y0, z, rx / q, 1, rz / q, 6); };
  const bed = (k, x, z, wd, dp, r, along) => { // one kind of vegetable per bed
    k.box(wd, .26, dp, P.wood, x, .1, z); k.box(wd - .16, .28, dp - .16, SOIL, x, .11, z); const n = Math.round((along ? dp : wd) / .56), t = r() * 4 | 0;
    for (let j = 0; j < n; j++) { const q = (j - (n - 1) / 2) * .53, X = along ? x : x + q, Z = along ? z + q : z; if (t === 0) k.cone(.25, .3, P.lime, X, .38, Z, 6); else if (t === 1) for (const e of [-.18, .18]) k.cone(.13, .48, P.green, X + (along ? e : 0), .38, Z + (along ? 0 : e), 5); else if (t === 2) { k.ball(.19, P.orange, X, .32, Z, 1.1, .9, 1.1, 5); k.cone(.12, .2, P.green, X, .58, Z, 4); } else { k.cone(.12, .5, P.green, X, .38, Z, 4); k.cone(.17, -.2, blooms[j % 5], X, 1.02, Z, 5); } }
  };
  return {
    w, d, floorH: H, lift,
    base(k) {
      const r = rng(seed + 90); lot(k, 9.4, w, d, lift, { g: '#93c065', plinth: P.stone, tile: SOIL, tile2: '#8a6142', path: 1.5, pc: '#e2c79a', round: round ? seg : 0 }); steps(k, 0, d / 2 + .2, 1.6, lift, 2, P.stone, .28);
      const e = 4.08; bed(k, -2.6, e, 2.9, .75, r); bed(k, 2.6, e, 2.9, .75, r);
      if (v === 3) { bed(k, 3.95, .9, .85, 4, r, 1); bush(k, -4, -1.5, .45, P.lime); bush(k, -4, .4, .38, P.green); } else if (!v) { bed(k, -1.8, -3.9, 4.6, .8, r); bush(k, 3, -3.95, .5, P.lime); }
      if (round) for (const [x, z] of [[-4, -4], [4, -4], [-4.1, 2.6], [4.1, 2.6]]) z < 0 && x > 0 ? tree(k, x, z, .8, r.pick(greens)) : bush(k, x, z, .4, r.pick(greens));
      k.cyl(.38, .32, .62, '#4d88a8', 4.25, .1, 4.35 - (v === 3 ? 1.2 : .9), 9); k.at(-3.72, .12, 3.3, .75, k => { k.box(.7, .3, .5, P.teal, 0, .25, 0); disc(k, .17, .08, IRON, .5, .17, 0, 7); for (const s of [-.2, .2]) k.rod([-.3, .4, s], [-.95, .55, s], .03, P.wood); k.box(.6, .08, .4, SOIL, 0, .53, 0); });
      for (const x of [-1, 1]) { k.cyl(.26, .2, .4, P.clay, x * 1.15, .1, 3.62, 6); bush(k, x * 1.15, 3.62, .3, P.pine, .55); }
    },
    level(k, i, n) {
      const r = rng(seed * 13 + i), [ww, dd] = dim(i), kn = i ? .45 : .7, hh = H - .3 - kn;
      const clear = j => j % 3 !== 1, y0 = kn + .12, top = H - .4;
      const bay = (k, x, z, bw, j, dr) => { // every third bay is pale glass with green showing low down, the others are so clean that the planting is in full view
        if (dr) { k.box(bw - .05, H - .5, .14, rib, x, .2, z + .02); k.pane(bw - .35, H - 1.35, x, .85, z + .08, 0, g); bar(k, .08, H - .7, .1, rib, x, .3, z + .08); bar(k, .1, .16, .1, GOLD, x + .16, 1.1, z + .1); return; }
        k.pane(bw, hh * .26, x, H - .25 - hh * .26, z - .05, 0, g); bar(k, bw, .09, .1, rib, x, H - .3 - hh * .26, z - .01);
        if (clear(j)) { bar(k, .06, hh * .74, .06, rib, x, y0, z - .03); return; }
        k.pane(bw, hh * .34, x, y0 + .06, z - .05, 0, ['#74b266', '#8cc36c', '#5fa56a'][(j + i) % 3]); k.pane(bw, hh * .35, x, y0 + .06 + hh * .34, z - .05, 0, '#c4e6d2'); bar(k, .07, hh * .72, .1, rib, x, y0 + .06, z - .01); bar(k, bw, .07, .1, rib, x, y0 + .03 + hh * .34, z - .01);
      };
      if (round) {
        const R = ww / 2, fl = flat(R, seg), bw = 2 * R * Math.sin(Math.PI / seg);
        drum(k, R + .1, .2, P.stone, 0, seg); drum(k, R - .04, kn, knee, .15, seg); cut(last(k), [[0, 2 * seg]]); drum(k, R + .08, .1, rib, kn + .12, seg); drum(k, R - .3, .05, '#6d9a4a', kn + .19, seg); cut(last(k), [[2 * seg, 3 * seg]]); drum(k, R + .16, .24, rib, H - .27, seg); drum(k, R + .02, .08, i % 2 ? knee : g, H - .08, seg); cut(last(k), [[2 * seg, 3 * seg]]);
        around(k, seg, (k, j) => { bay(k, 0, fl, bw - .1, j, !i && j === 0); k.at(0, 0, 0, Math.PI / seg, k => k.box(.18, H - .4, .22, rib, 0, .15, R - .07)); if (clear(j) && !k.back && j < 7 && (i || j)) plants(k, 0, fl - .85, r, y0); });
        mass(k, 0, 0, R * .6, R * .6, y0, top, greens[(seed + i) % 4]);
        return;
      }
      k.box(ww + .22, .2, dd + .22, P.stone); only(k, 'rlfk', () => k.box(ww - .08, kn, dd - .08, knee, 0, .15, 0)); k.box(ww + .14, .1, dd + .14, rib, 0, kn + .12, 0); only(k, 't', () => k.box(ww - .5, .05, dd - .5, '#6d9a4a', 0, kn + .19, 0)); k.box(ww + .3, .2, dd + .3, rib, 0, H - .27, 0); k.box(ww + .06, .08, dd + .06, i % 2 ? knee : g, 0, H - .08, 0);
      sides(k, ww, dd, (k, s, z, len) => { const m = Math.max(3, Math.round(len / 1.75) | 1), bw = len / m, e = m === 3 ? 1 : 0, mid = (m - 1) / 2; span(m, len).forEach((x, j) => { bay(k, x, z, bw, j + e, !i && !s && j === mid); if (j) k.box(.13, H - .4, .2, rib, x - bw / 2, .15, z - .02); if (clear(j + e) && s < 2 && (j % 2 === 0 || m === 3) && (i || s || j !== mid)) plants(k, x, z - .8, r, y0); }); k.box(.3, H - .3, .3, rib, len / 2 - .08, .1, z - .08); });
      for (const q of [-1, 1]) mass(k, ww > dd ? q * ww * .19 : 0, ww > dd ? 0 : q * dd * .19, ww * (ww > dd ? .2 : .3), dd * (ww > dd ? .3 : .2), y0, top, greens[(seed + i + q + 1) % 4]);
    },
    roof(k, n) {
      const [ww, dd] = dim(n - 1), finial = y => { k.cyl(.04, .07, .5, GOLD, 0, y, 0, 6); k.ball(.13, GOLD, 0, y + .4, 0, 1, 1, 1, 5); };
      if (round) {
        const R = ww / 2; drum(k, R + .1, .16, rib, 0, seg);
        if (v === 1) { const sy = n === 1 ? .8 : .95, D = R - .05; glassy(k, () => k.at(0, .16, 0, 0, k => k.dome(D, g, 0, 0, 0, sy, 10))); around(k, 10, k => { for (let j = 0; j < 3; j++) { const a = (j + .5) * Q / 3 * .94, y = Math.sin(a) * D * sy, z = Math.cos(a) * D, t = Math.atan2(D * Math.sin(a), D * sy * Math.cos(a)); only(k, 'rlf', () => k.box(.1, D * .55, .16, rib, 0, .16 + y - D * .275, z - .03, 0, -t)); } }); const y = .16 + D * sy; k.cyl(.75, .85, .16, rib, 0, y - .18, 0, 12); glassy(k, () => k.cyl(.6, .6, .55, g, 0, y - .02, 0, 8)); k.cone(.8, .6, knee, 0, y + .5, 0, 8); finial(y + 1); return; }
        const h = 1.7; glassy(k, () => drum(k, R - .02, h, g, .16, seg, 1.5)); const L = Math.hypot(R - 1.5, h); around(k, seg, k => k.at(0, 0, 0, Math.PI / seg, k => k.box(.14, L, .16, rib, 0, .16 + h / 2 - L / 2, (R + 1.5) / 2, 0, -Math.atan2(R - 1.5, h)))); drum(k, 1.65, .16, rib, .1 + h, seg); glassy(k, () => drum(k, 1.35, .7, g, .2 + h, seg)); around(k, seg, k => k.at(0, 0, 0, Math.PI / seg, k => k.box(.12, .7, .14, rib, 0, .24 + h, 1.33))); drum(k, 1.6, .14, rib, .9 + h, seg); k.cyl(.02, 1.55, 1, knee, 0, 1.03 + h, 0, seg, 0, Math.PI / seg); finial(1.95 + h); return;
      }
      k.box(ww + .1, .16, dd + .1, rib);
      if (v === 3) { const h = 2.2; k.at(0, .16, 0, 0, k => { vault(k, ww, h, dd, { n: 8, t: .14, glass: g, ribs: 4, rc: rib, rw: .13 }); for (const s of [0, Math.PI]) k.at(0, 0, 0, s, k => { lunette(k, ww - .1, h, dd / 2 - .12, g, 1, 14); for (const x of [-ww * .27, 0, ww * .27]) bar(k, .12, h * Math.sqrt(Math.max(.02, 1 - (2 * x / ww) ** 2)) - .05, .12, rib, x, 0, dd / 2 - .02); k.box(ww - .5, .1, .12, rib, 0, .8, dd / 2 - .01); }); k.box(.4, .2, dd + .1, rib, 0, h, 0); for (const z of [-dd / 2, 0, dd / 2]) k.cone(.14, .5, GOLD, 0, h + .18, z * .92, 6); }); chimney(k, -ww * .28, -dd / 2 + .55, 2.9, knee, .1); return; }
      const h = 1.9, a = Math.atan2(h, dd / 2), L = Math.hypot(h, dd / 2); // glass gable with a raised lantern
      glassy(k, () => k.gable(ww - .04, h, dd - .04, g, 0, .16, 0)); for (const s of [-1, 1]) { for (const x of span(7, ww * 7 / 6 - .1)) only(k, 'rlt', () => k.box(.12, .14, L, rib, x, .16 + h / 2 - .06, s * dd / 4, 0, s * a)); k.box(ww, .1, .1, rib, 0, .16 + h / 2 - .02, s * (dd / 4 + .02)); }
      for (const s of [0, Math.PI]) k.at(0, 0, 0, s + Q, k => { for (const x of [-1, 0, 1]) k.box(.1, h - Math.abs(x) * h / (dd / 2), .1, rib, x, .16, ww / 2); }); const lw = ww * .5; k.box(lw, .4, 1.3, rib, 0, h - .22, 0); k.pane(lw - .2, .45, 0, h + .2, .56, 0, g); k.pane(lw - .2, .45, 0, h + .2, -.56, 0, g); for (const x of span(5, lw * 1.25 - .1)) k.box(.12, .5, 1.3, rib, x, h + .16, 0); k.at(0, h + .64, 0, 0, k => pitched(k, lw, 1.3, .55, knee === '#f3ead8' ? '#5fae9b' : knee, { wall: rib, e: .15, t: .1 })); for (const x of [-lw / 2, lw / 2]) k.cone(.12, .5, GOLD, x, h + 1.25, 0, 6);
    },
  };
};

// ---------------------------------------------------------------- court
const court = spec => {
  const { seed, status } = spec, v = mod(seed, 4), H = 3.4, lift = .65, [w, d] = [[7, 6], [7.4, 5.4], [6, 6], [7, 5.6]][v];
  const A = ['#fbf3e2', '#f3e7cf', '#fbe3a6', '#fbf3e2'][v], B = ['#c9564a', '#2f8f8b', '#e88f4a', '#2c4a72'][v], trim = W, roofC = ['#3d7f78', '#22395c', '#c8573f', '#7b4b7f'][v], dc = ['#22395c', '#c8573f', '#2f6b7b', '#e9a23c'][v];
  const st = side => status === 'open' ? 'open' : status === 'decided' || status === 'reviewed' ? (side < 0 ? 'brick' : 'open') : 'shut', dx = v === 1 ? 2.25 : v === 2 ? 1.25 : 1.65, tilt = status === 'open' ? 0 : status === 'decided' || status === 'reviewed' ? -.2 : .08;
  const gate = (k, x, z, s) => onWall(k, k => { // one of the two doors
    const m = st(s), dw = 1.15, dh = 2.15; k.box(dw + .4, dh + .22, .18, trim, x, 0, z); k.box(dw + .62, .16, .32, B, x, dh + .24, z + .06);
    if (m === 'brick') { for (let j = 0; j < 6; j++) for (const q of j % 2 ? [-.29, .29] : [-.43, 0, .43]) bar(k, j % 2 ? .54 : q ? .25 : .54, .32, .1, (j + (q > 0)) % 3 ? '#c8573f' : '#dd7a5a', x + q, .03 + j * .355, z + .09); bar(k, dw, dh, .06, '#ecd9bb', x, .01, z + .09); }
    else if (m === 'open') { k.pane(dw - .02, dh, x, .02, z + .09, 0, '#ffd88a'); for (const q of [-1, 1]) k.box(.08, dh - .06, .56, dc, x + q * (dw / 2 + .06), .03, z + .32, q * .35); k.box(.9, .05, .5, P.brick, x, .005, z + .35); }
    else { k.box(dw, dh, .1, dc, x, .02, z + .08); bar(k, .05, dh, .06, trim, x, .02, z + .12); bar(k, .34, .07, .08, GOLD, x, .95, z + .13); }
  });
  const scales = (k, x, y, z, s, a = tilt) => k.at(x, y, z, 0, k => { k.cyl(.35, .45, .16, GOLD, 0, 0, 0, 10); k.cyl(.07, .1, 1.9, GOLD, 0, .1, 0, 7); k.ball(.16, GOLD, 0, 1.92, 0, 1, 1, 1, 5); const c = Math.cos(a) * 1.15, t = Math.sin(a) * 1.15; k.rod([-c, 1.95 - t, 0], [c, 1.95 + t, 0], .07, GOLD); for (const q of [-1, 1]) { const X = q * c, Y = 1.95 + q * t; for (const e of [-.36, .36]) k.rod([X, Y, 0], [X + e, Y - .85, 0], .025, IRON); k.cyl(.46, .2, .2, q < 0 ? '#c9564a' : '#2f8f8b', X, Y - 1.02, 0, 8); } }, s);
  const vane = (k, x, y, z) => k.at(x, y, z, .5, k => { k.cyl(.04, .06, 1.5, IRON, 0, 0, 0, 6); k.box(1, .05, .05, IRON, 0, .7, 0); k.box(.05, .05, 1, IRON, 0, .7, 0); k.box(1.1, .08, .07, P.brick, 0, 1.4, 0); k.box(.4, .36, .07, P.brick, -.42, 1.27, 0); k.cyl(.001, .2, .36, P.brick, .66, 1.26, 0, 4, 0, 0, -Q); k.box(.34, .3, .06, GOLD, .02, 1.48, 0); k.box(.14, .3, .06, GOLD, .18, 1.7, 0); });
  return {
    w, d, floorH: H, lift,
    base(k) {
      lot(k, 9.4, w, d, lift, { path: 0, tile: v % 2 ? '#e9c79c' : '#cbd9d6', plinth: v === 3 ? '#cdbfae' : P.stone, g: v === 1 ? '#e2d5bd' : P.grass });
      for (const s of [-1, 1]) { steps(k, s * dx, d / 2 + .25, 1.7, lift, 3, trim, .28); k.box(1.25, .11, 4.6 - d / 2 - .8, st(s) === 'brick' ? '#cbd3a0' : P.sand, s * dx, .07, (4.6 + d / 2 + .8) / 2); tree(k, s * 4.15, -3.9, .85, s < 0 ? B === '#c9564a' ? '#e39a55' : P.lime : P.green); }
      k.at(0, .1, 4.1, 0, k => { k.cyl(.05, .07, 2, P.wood, 0, 0, 0, 6); k.box(.95, .28, .08, B, -.4, 1.62, .08, 0, 0, .06); k.box(.95, .28, .08, dc, .42, 1.25, .08, 0, 0, -.06); }); // fork in the path, a finger post
      if (st(-1) === 'brick') { bush(k, -dx - .3, 4.1, .34, P.green); bush(k, -dx + .4, 4.25, .26, P.lime); } hedge(k, 3.6, 4.25, 1.3, .4, P.pine); hedge(k, -3.6, 4.25, 1.3, .4, P.pine);
      if (w < 7) { bench(k, 4, .4, Q); lamp(k, -4.1, .8); } else for (const s of [-1, 1]) bush(k, s * 4.35, 1.6, .28, s > 0 ? P.pink : P.lime);
    },
    level(k, i, n) {
      const o = { f: trim, sill: B, t: 1 };
      if (v === 1) { // two halves, two colours, one bridge
        const tw = 2.8, x = w / 2 - tw / 2 - .1, dd = d - .3; k.box(w, .22, d, P.stone); k.box(w + .16, .2, d + .16, trim, 0, H - .25, 0); k.box(w - .2, .05, d - .2, P.sand, 0, H - .05, 0);
        for (const s of [-1, 1]) k.at(s * x, 0, 0, 0, k => { const c = s < 0 ? A : B; k.box(tw, H - .4, dd, c, 0, .2, 0); k.box(tw + .1, .3, dd + .1, s < 0 ? B : A, 0, .2, 0);
          sides(k, tw, dd, (k, f, z, len) => { if (!f && !i) return gate(k, 0, z, s); if (f === (s < 0 ? 1 : 3)) return; for (const q of f % 2 ? [-1.4, 0, 1.4] : s < 0 ? [0] : [-.65, .65]) win(k, q, .95, z, f % 2 ? .75 : s < 0 ? 1.3 : .7, 1.3, { ...o, m: s < 0 && !(f % 2) ? 1 : 0, sill: s < 0 ? B : A, arch: s < 0 && i % 2 }); }); });
        if (i) { k.box(1.6, H - .5, 2, trim, 0, .24, .6); k.pane(1.3, 1.5, 0, .9, 1.63); k.pane(1.3, 1.5, 0, .9, -.43); k.box(.1, 1.5, .1, trim, 0, .9, 1.64); k.box(1.5, .5, .1, dc, 0, .3, 1.62); if (i > 1) k.box(1.5, .1, .7, B, 0, 2.6, 1.95, 0, .3); }
        else { k.box(1.5, .3, .5, trim, 0, 2.7, dd / 2 - .2); disc(k, .3, .14, GOLD, 0, 2.55, dd / 2 + .08, 10); k.box(1.4, .06, dd, P.brick, 0, .2, 0); k.box(1.5, 2.9, .3, A, 0, .2, -dd / 2 + .3); k.pane(.8, 1.4, 0, .9, -dd / 2 + .47); }
        return;
      }
      if (v === 2) { // belvedere: arcades round a warm core
        const wd = w - .2; if (i === n - 1 && i) { k.box(wd, .24, wd, trim); k.box(wd - 1.6, H - .6, wd - 1.6, A, 0, .2, 0); k.box(wd + .2, .3, wd + .2, trim, 0, H - .35, 0); k.box(wd, .05, wd, P.sand, 0, H - .05, 0); sides(k, wd, wd, (k, s, z) => { for (const x of [-1, -.36, .36]) column(k, x * (wd / 2 - .2), z - .2, H - .55, .17, trim, .22, 6); for (const y of [.6, .95]) k.box(wd - .3, .1, .1, B, 0, y, z - .1); for (const x of [-1, 1]) win(k, x * 1, .7, z - .8, .9, 1.35, { arch: 1, f: B }); }); return; }
        body(k, wd - .1, wd - .1, H, i % 2 ? '#fff1cf' : A, { band: B, corn: trim }); sides(k, wd - .1, wd - .1, (k, s, z, len) => { if (!s && !i) { gate(k, -dx, z, -1); gate(k, dx, z, 1); disc(k, .3, .12, GOLD, 0, 2.6, z + .02, 10); return; } for (const x of span(3, len)) win(k, x, .8, z, .95, 1.45, { arch: 1, m: 1, f: trim, sill: B }); for (const x of [-1, 1]) k.box(.2, H - .5, .14, B, x * len / 6 * 1, .25, z + .01); }); return;
      }
      if (v === 3) { // a house painted half and half
        const dd = d - .3, hw = (w - .3) / 2; k.box(hw, H - .2, dd, A, -hw / 2, .1, 0); k.box(hw, H - .2, dd + .12, B, hw / 2, .1, 0); k.box(w - .1, .28, d, P.stone); k.box(w + .1, .24, d + .1, trim, 0, H - .28, 0); k.box(w - .4, .06, d - .4, P.sand, 0, H - .06, 0);
        for (const [s, z] of [[0, dd / 2], [Math.PI, dd / 2]]) k.at(0, 0, 0, s, k => { const f = s ? -1 : 1; k.box(.3, H - .4, .3, trim, 0, .2, z + .02); if (!s && !i) { gate(k, -dx, z + .1, -1); gate(k, dx, z + .12, 1); return; } win(k, -f * hw / 2, .85, z + (s ? .06 : 0) * 0 + (s ? .0 : 0), 1.7, 1.5, { ...o, m: 2, sill: s ? A : B }); for (const x of [-.75, .75]) win(k, f * hw / 2 + x, .85, z + .06, .75, 1.35, { arch: 1, f: trim, sill: dc }); });
        for (const s of [-1, 1]) k.at(0, 0, 0, s * Q, k => { for (const x of span(s < 0 ? 2 : 3, dd)) win(k, x, .85, hw, s < 0 ? 1.3 : .75, 1.4, s < 0 ? { ...o, m: 1 } : { arch: 1, f: trim, sill: dc }); }); return;
      }
      if (!i) { const z = d / 2 - 1.1; k.box(w, .22, d, P.stone); k.box(w - .3, H - .5, d - 1.3, B, 0, .2, -.45); k.box(w, .34, d, trim, 0, H - .6, 0); k.box(w + .24, .22, d + .24, roofC, 0, H - .27, 0); k.box(w - .1, .05, d - .1, P.sand, 0, H - .05, 0); for (const x of [-3.1, 0, 3.1]) column(k, x, d / 2 - .36, H - .82, .25, trim, .22, 9); k.at(0, .2, 0, 0, k => { gate(k, -dx, z, -1); gate(k, dx, z, 1); }); k.at(0, 0, -.45, 0, k => sides(k, w - .3, d - 1.3, (k, s, z, len) => { for (const x of span(s === 2 ? 4 : 3, len)) win(k, x, .95, z, .8, 1.4, o); }, [1, 2, 3])); return; }
      body(k, w - .5, d - .5, H, i % 2 ? A : B, { band: trim, corn: i % 2 ? roofC : trim }); sides(k, w - .5, d - .5, (k, s, z, len) => { for (const x of span(4, len)) win(k, x, .85, z, .75, i % 2 ? 1.6 : 1.2, i % 2 ? { ...o, hood: B } : { arch: 1, f: trim, sill: trim }); for (const x of [-len / 2 + .2, 0, len / 2 - .2]) k.box(.24, H - .5, .14, i % 2 ? B : A, x, .25, z + .01); });
    },
    roof(k, n) {
      const rev = status === 'reviewed';
      if (v === 1) { const x = w / 2 - 1.5; k.box(w, .2, d, trim); k.at(-x, .2, 0, 0, k => { drum(k, 1.3, .5, A, 0, 12); drum(k, 1.42, .14, B, .45, 12); k.dome(1.3, roofC, 0, .58, 0, 1, 12); k.ball(.15, GOLD, 0, 1.85, 0, 1, 1, 1, 5); }); k.at(x, .2, 0, Q, k => pitched(k, d - .4, 2.7, 1.8, dc, { wall: B, e: .15, rows: 2, rc: '#a8432f' })); disc(k, .36, .1, trim, x, .85, d / 2 - .18, 10); scales(k, 0, .2, .9, .85); if (rev) vane(k, x, 2.1, -.6); return; }
      if (v === 2) { const y = .3; k.box(w, y, w, trim); k.pyramid(w - .2, 1.1, w - .2, roofC, 0, y, 0, 0, .52); k.box(3.3, .16, 3.3, trim, 0, y + 1.05, 0); for (const a of [-1, 1]) for (const b of [-1, 1]) column(k, a * 1.35, b * 1.35, 2.2, .15, trim, y + 1.2, 7); scales(k, 0, y + 1.2, 0, .82); k.box(3.4, .2, 3.4, trim, 0, y + 3.4, 0); k.pyramid(3.5, 1.1, 3.5, B, 0, y + 3.6, 0, 0, 0); rev ? vane(k, 0, y + 4.5, 0) : k.ball(.18, GOLD, 0, y + 4.6, 0, 1, 1, 1, 7); return; }
      if (v === 3) { const dd = d - .3, h = 2, L = Math.hypot(h, dd / 2) + .25; k.box(w, .18, d, trim); k.at(0, .18, 0, 0, k => { for (const s of [-1, 1]) k.at(s * (w / 4 - .04), 0, 0, 0, k => pitched(k, w / 2 - .2, dd, s < 0 ? h : h * 1.02, s < 0 ? B : dc, { wall: s < 0 ? A : B, e: .1, rows: 2, rc: s < 0 ? '#3f6596' : '#c97f24' })); }); k.box(1.5, 2.2, 1.5, trim, 0, .6, 0); k.box(1.75, .2, 1.75, roofC, 0, 2.75, 0); sides(k, 1.5, 1.5, (k, s, z) => k.pane(.7, .5, 0, 2.1, z + .01), [0, 1, 2, 3]); scales(k, 0, 2.95, 0, .95); if (rev) vane(k, -w / 2 + .9, 2.1, 0); chimney(k, w / 2 - .9, -1.4, 2.4, P.brick, .2); return; }
      k.box(w - .2, .25, d - .2, trim); k.at(0, .25, 0, Q, k => pitched(k, d - .5, w - .5, 1.5, roofC, { wall: A, e: .2, rows: 2, rc: '#2f665f', ridge: trim })); k.at(0, .25, d / 2 - .22, 0, k => { disc(k, .45, .1, GOLD, 0, .58, 0, 12); disc(k, .32, .1, B, 0, .58, .04, 12); });
      k.box(1.5, .9, 1.5, trim, 0, 1.2, .9); k.box(1.75, .16, 1.75, B, 0, 2.1, .9); scales(k, 0, 2.26, .9, 1.1); if (rev) vane(k, 0, 1.85, -1.7); else k.ball(.2, GOLD, 0, 1.85, -2.3, 1, 1, 1, 6);
    },
  };
};

// ---------------------------------------------------------------- observatory
const observatory = spec => {
  const { seed, status } = spec, v = mod(seed, 4), H = 3.3, lift = .7, seg = v % 2 ? 8 : 16, w = [6.8, 6.6, 7, 6.4][v], R0 = w / 2 - .15, open = status !== 'resolved';
  const c = [W, '#c8573f', '#f3dcb4', '#5b7fa6'][v], b = ['#2f8f8b', '#f6e3c0', '#7b4b7f', W][v], D = ['#4fae9c', '#2b4d7e', '#d98a3d', '#e9c052'][v], D2 = ['#2f7f74', '#1c3357', '#b0672a', '#c4962f'][v], dc = [P.brick, P.navy, P.teal, P.rose][v];
  const rad = i => v === 2 ? R0 - Math.min(i, 5) * .38 : v === 0 ? R0 - .25 : R0 - Math.min(i, 5) * .12;
  return {
    w, d: w, floorH: H, lift,
    base(k) {
      lot(k, 9.4, w, w, lift, { round: seg, plinth: v === 1 ? '#b9a88e' : P.stone, tile: '#3d5a86', tile2: W, path: 1.8, g: v === 3 ? '#7fb06a' : P.grass }); steps(k, 0, w / 2 + .12, 2, lift, 2, W, .4);
      for (const s of [-1, 1]) { tree(k, s * 4, -3.95, .85, s > 0 ? P.pine : P.green, s > 0 ? 'pine' : 'round'); k.box(.5, .45, .5, W, s * 1.6, .1, 4.2); k.ball(.24, s > 0 ? '#e9c052' : '#7bb3d6', s * 1.6, .55, 4.2, 1, 1, 1, 5); }
      k.at(3.75, .1, 3.75, .4, k => { k.cyl(.5, .62, .55, W, 0, 0, 0, 8); k.box(.05, .4, .6, GOLD, 0, .55, 0, 0, .5); }); // sundial
      k.at(-3.75, .1, 3.75, -.4, k => { for (const a of [0, 2.1, 4.2]) k.rod([0, 1, 0], [Math.sin(a) * .35, 0, Math.cos(a) * .35], .035, P.darkwood); k.cyl(.1, .14, .95, P.brick, 0, .75, .05, 8, .9); });
    },
    level(k, i, n) {
      const R = rad(i), R1 = v === 2 ? R - .25 : R, z = flat(R, seg), lean2 = v === 2 ? .13 : 0, col = v === 0 && i % 2 ? '#d5ebe6' : v === 3 && i % 2 ? '#7f9fc0' : v === 1 && i % 2 ? '#d9765a' : c;
      roundBody(k, R, H, col, { band: i ? b : P.stone, corn: i % 2 ? W : b, seg, r1: R1, top: P.sand, out: .2 });
      if (v === 1) for (const y of [.75, 2.6]) drum(k, R + .05, .12, b, y, seg);
      around(k, 8, (k, j) => {
        k.at(0, 0, 0, TAU / 16, k => k.box(.28, H - .5, .24, v === 3 ? W : b, 0, .24, (seg === 8 ? R - .06 : z) - lean2, 0, -lean2 * .6));
        if (!i && !j) { door(k, 0, z, 1.3, 2.2, dc, { two: 1 }); k.box(2, .18, .8, D, 0, 2.45, z + .3); disc(k, .26, .1, GOLD, 0, 2.86, z + .05, 8); return; }
        if (i && !j && i === n - 1 && n > 1) { win(k, 0, .4, z - lean2, 1, 1.9, { arch: 0, m: 1, f: W }); k.box(2.1, .14, .8, W, 0, .16, z + .3); for (const y of [.45, .75]) k.box(2.1, .06, .06, D2, 0, y, z + .66); for (const x of [-1, 0, 1]) k.box(.07, .6, .07, D2, x, .28, z + .66); return; }
        if (v === 0 && i % 2) { disc(k, .6, .1, W, 0, 1.6, z, 12); glassy(k, k => disc(k, .46, .08, P.glass, 0, 1.6, z + .04, 12)); bar(k, .08, .9, .1, W, 0, 1.15, z + .06); return; }
        win(k, 0, .9, z - lean2, v === 3 ? 1 : .8, 1.25, { arch: v !== 3, f: W, t: v === 3 ? 1 : 0, m: v === 3 ? 1 : 0, sill: v === 3 ? D : b });
      });
    },
    roof(k, n) {
      const R = Math.min(v === 2 ? rad(n - 1) - .25 : rad(n - 1), 3.2), r = R - .25, y = .75, sy = 1; drum(k, R + .15, .2, W, 0, seg); drum(k, r + .02, .5, b === W ? c : b, .15, 16); cut(last(k), [[0, 32]]); drum(k, r + .14, .16, D2, .6, 16); around(k, 8, k => bar(k, .3, .3, .1, GOLD, 0, .24, r));
      around(k, seg === 8 ? 8 : 0, k => { k.at(0, 0, 0, Math.PI / 8, k => k.box(.12, .55, .12, W, 0, .2, R)); k.box(2 * R * Math.sin(Math.PI / 8), .08, .08, W, 0, .68, flat(R, 8)); });
      k.at(0, 0, 0, v === 2 ? .5 : v === 1 ? .25 : 0, k => {
        k.dome(r, D, 0, y, 0, sy, 14);
        const arc = (x, wd, th, col, a0, a1, m, out = 0) => { for (let j = 0; j < m; j++) { const a = a0 + (j + .5) * (a1 - a0) / m, L = (a1 - a0) / m * r + .1, e = r + out; only(k, j && j < m - 1 ? 'rlt' : 'rltfk', () => k.box(wd, th, L, col, x, y + Math.sin(a) * e - th / 2, Math.cos(a) * e, 0, Q - a)); } };
        const sw = r * .24; for (const s of [-1, 1]) arc(s * (sw + .1), .16, .3, D2, .06, 1.95, 5, -.02);
        if (open) { arc(0, sw * 2, .12, '#1b2440', .16, 1.8, 5, -.03); arc(0, sw * 2 + .5, .14, D2, 1.8, 2.5, 4, .02); // telescope looks out of the slot
          k.at(0, y + .55, .35, 0, k => { const q = .82, T = (len, r1, r2, col, at) => { k.cyl(r1, r2, len, col, 0, Math.cos(q) * at - len / 2, Math.sin(q) * at, 9, q); if (r1 >= .2) cut(last(k), [[0, 27]]); }; T(r * 1.35, .34, .34, W, r * .75); T(.3, .4, .4, GOLD, r * .95); T(.5, .47, .47, W, r * 1.42); T(.12, .5, .5, dc, r * 1.62); glassy(k, () => T(.1, .4, .4, P.sky, r * 1.67)); T(r * .5, .1, .1, GOLD, r * 1.05); k.cyl(.09, .09, r * .55, GOLD, .42, Math.cos(q) * r * 1.2 - r * .275, Math.sin(q) * r * 1.2, 7, q); });
        } else { arc(0, sw * 2, .16, W, .1, 1.7, 5, -.02); for (const a of [.4, .8, 1.2]) arc(0, sw * 2 + .02, .2, D2, a, a + .05, 1, 0); flag(k, 0, y + r - .05, 0, 2.2, dc, dc); }
        for (const s of [-1, 1]) k.at(0, 0, 0, s * Q, k => arc(0, .1, .12, D2, .02, 1.2, 3, .01));
      });
    },
  };
};

// ---------------------------------------------------------------- ship: bow to +z, hull stays in the water
const ship = spec => {
  const { seed } = spec, v = mod(seed, 4), H = 2.8, lift = 2.2, kind = ['research', 'ferry', 'steamer', 'sail'][v], w = { ferry: 5, steamer: 4.6, sail: 4.6, research: 4.6 }[kind], d = { ferry: 9.6, steamer: 9, sail: 8.4, research: 8.4 }[kind];
  const hull = { ferry: '#2f7fb8', steamer: '#26303f', sail: '#9a5f38', research: '#e8762f' }[kind], boot = { ferry: '#c8573f', steamer: '#b8402f', sail: '#2f8f8b', research: '#22395c' }[kind], line = { ferry: P.yellow, steamer: GOLD, sail: '#e9c98f', research: W }[kind], wall = { ferry: W, steamer: '#fbf0d9', sail: '#f0dcb2', research: W }[kind], acc = { ferry: '#2f7fb8', steamer: '#c8573f', sail: '#2f8f8b', research: '#e8762f' }[kind];
  const dim = i => [(w - .1) * (1 - Math.min(i, 6) * .06), (d - .1) * (1 - Math.min(i, 6) * .1)], W0 = y => 5.1 + (y + .6) * .32;
  const layer = (k, y0, y1, c, grow = 0) => { const a = W0(y0) + grow, t = (W0(y1) + grow) / a, h = y1 - y0, L = 11.2; stretch(k, 0, y0, -1.75, 1, 1, L / a, k => k.pyramid(a, h, a, c, 0, 0, 0, 0, t)); stretch(k, 0, y0, 3.7, 1, 1, 4 / (a / 2), k => k.pyramid(a * Math.SQRT1_2, h, a * Math.SQRT1_2, c, 0, 0, 0, Math.PI / 4, t)); };
  const sail = (k, y, z, sw, sh, c = P.paper) => { k.cyl(.07, .07, sw + .5, P.wood, 0, y + sh - (sw + .5) / 2, z + .14, 6, 0, 0, Q); const B = [.12, .5, .56, .16]; for (let q = 0; q < 3; q++) { const e = B[q + 1] - B[q], h = sh / 3, L = Math.hypot(e, h) + .03; k.box(sw - q * .12, L, .07, c, 0, y + (q + .5) * h - L / 2, z + (B[q] + B[q + 1]) / 2, 0, Math.atan2(e, h)); } k.box(sw * .22, sh / 3, .09, acc, 0, y + sh / 3, z + .555, 0, Math.atan2(.06, sh / 3)); };
  const boat = (k, x, y, z) => { k.at(x, y, z, 0, k => { stretch(k, 0, 0, 0, .42, .42, 1.05, k => k.ball(1, W, 0, 0, 0, 1, 1, 1, 6)); k.box(.62, .12, 1.5, P.orange, 0, .56, 0); for (const q of [-.6, .6]) { k.box(.07, 1.15, .07, IRON, -Math.sign(x) * .42, 0, q); k.box(.5, .07, .07, IRON, -Math.sign(x) * .2, 1.1, q); } }); };
  const funnel = (k, x, y, z, r, h, c, rake = -.12) => { k.cyl(r * .92, r, h, c, x, y, z, 12, rake); k.cyl(r * .98, r * 1.0, h * .16, W, x, y + h * .6, z - h * .1 * -rake * 0 + Math.sin(rake) * h * .18, 12, rake); k.cyl(r * 1.02, r * 1.02, h * .2, IRON, x, y + h * .84, z + Math.sin(rake) * h * .44, 12, rake); };
  const rail = (k, ww, dd, y, h = .55, c = W, gap = 0) => sides(k, ww, dd, (k, s, z, len) => { k.box(len, .06, .06, c, 0, y + h, z); k.box(len, .05, .05, c, 0, y + h * .5, z); const m = Math.round(len / 1.5); for (let j = 0; j < m; j++) k.box(.06, h, .06, c, (j / m - .5) * len, y, z); });
  return {
    w, d, floorH: H, lift,
    base(k) {
      layer(k, -.6, .3, boot, .02); layer(k, .3, 1.75, hull); layer(k, 1.75, 1.95, line, .1); layer(k, 1.95, 2.18, kind === 'steamer' ? W : hull, 0);
      const wt = W0(2.18); stretch(k, 0, 2.11, -1.75, 1, 1, 11 / wt, k => k.box(wt - .3, .1, wt, kind === 'ferry' ? '#6fa58a' : P.sand)); stretch(k, 0, 2.11, 3.7, 1, 1, 3.8 / (wt / 2 - .15), k => k.box((wt - .3) * Math.SQRT1_2, .1, (wt - .3) * Math.SQRT1_2, kind === 'ferry' ? '#6fa58a' : P.sand, 0, 0, 0, Math.PI / 4));
      const hw = wt / 2 - .06, L = Math.hypot(hw, 4.15), a = Math.atan2(hw, 4.15); for (const s of [-1, 1]) { k.box(.14, .55, L, hull, s * hw / 2, 2.12, 3.7 + 2.08, -s * a); k.box(.24, .1, L + .1, line, s * hw / 2, 2.66, 3.7 + 2.08, -s * a); k.box(.14, .4, 11.3, hull, s * hw, 2.12, -1.85); k.box(.22, .08, 11.3, line, s * hw, 2.5, -1.85); for (const z of kind === 'sail' ? [-5, -2.5, 0, 2.5] : [-6.2, -4.7, -3.2, -1.7, -.2, 1.3, 2.8]) k.at(s * (W0(1.15) / 2 + .01), 1.15, z, s * Q, k => { onWall(k, k => { disc(k, .3, .12, line, 0, 0, 0, 8); glassy(k, k => disc(k, .2, .12, P.glass, 0, 0, .04, 8)); }); }); k.cyl(.12, .2, .55, IRON, s * 1.55, 1.05, 6.15, 6, 0, 0, s * .1); }
      k.box(wt - .1, .4, .14, hull, 0, 2.12, -7.52); k.box(wt, .08, .22, line, 0, 2.5, -7.52);
      k.box(w - .3, .03, d - .3, P.wood, 0, 2.215, 0); for (const z of span(6, d - .4)) k.box(w - .4, .02, .08, P.darkwood, 0, 2.245, z); // deck under the lifted houses
      if (kind !== 'research') { k.cyl(.22, .22, .3, IRON, 0, 2.2, 6.4, 8); log(k, .17, 1, IRON, 0, 2.45, 5.6, 8); } for (const s of [-1, 1]) k.cyl(.12, .15, .32, IRON, s * 1.9, 2.2, -6.9, 7);
      if (kind === 'ferry') { k.box(3.6, .14, 1.5, P.concrete, 0, 2.3, -7.9 + .3, 0, -.5); for (const x of [-1.3, 0, 1.3]) k.box(.14, .1, 1.7, P.yellow, x, 2.2, -6); flag(k, 0, 2.2, 7, 1.8, P.yellow, P.orange); k.box(1.4, .4, .7, P.orange, 0, 2.2, 5); }
      if (kind === 'steamer') { k.cyl(.09, .15, 6.8, P.wood, 0, 2.2, 5.6, 7); k.cyl(.09, .15, 5.6, P.wood, 0, 2.2, -6, 7); k.cyl(.4, .3, .45, P.wood, 0, 7, 5.6, 8); k.rod([0, 8.9, 5.6], [0, 2.7, 7.8], .025, IRON); k.box(1.5, .4, 1.1, P.wood, 0, 2.2, 5); flag(k, 0, 2.3, -7.35, 1.6, '#c8573f', W); for (let j = 1; j < 8; j++) k.cone(.16, -.34, [P.brick, P.yellow, P.teal, W][j % 4], 0, 8.9 - j * .775, 5.6 + j * .275, 4); }
      if (kind === 'sail') { k.rod([0, 2.35, 6.9], [0, 3.6, 8.9 - .95], .11, P.wood); for (const [z, h] of [[5.2, 9], [-5.9, 7.6]]) { k.cyl(.1, .19, h, P.wood, 0, 2.2, z, 8); sail(k, 4.1, z, 4.4, 2.3); sail(k, 6.7, z, 3.4, 1.8); if (h > 8) { sail(k, 8.8, z, 2.4, 1.3); } k.box(.7, .35, .05, acc, .38, 2 + h, z); for (const s of [-1, 1]) k.rod([0, h, z], [s * 2.6, 2.5, z - .6], .03, P.darkwood); } for (const [x, z] of [[-1, 4.7], [1.1, 4.8]]) k.cyl(.32, .32, .7, P.wood, x, 2.2, z, 8); crate(k, 1.4, 2.2, -6.7, .7); crate(k, -1.3, 2.2, -6.8, .8, '#d49a5e', .2); }
      if (kind === 'research') { for (const s of [-1, 1]) k.rod([s * 1.7, 2.2, -6.6], [s * 1.25, 5, -7.4], .13, P.yellow); k.box(2.8, .28, .28, P.yellow, 0, 4.95, -7.4); k.cyl(.03, .03, 1.2, IRON, 0, 3.75, -7.4, 5); k.at(0, 2.9, -7.4, 0, k => { k.ball(.5, P.yellow, 0, 0, 0, 1, .8, 1.3, 8); }); k.cyl(1.5, 1.5, .12, '#3f8f7f', 0, 2.24, 5.2, 14); k.cyl(1.2, 1.2, .04, W, 0, 2.35, 5.2, 14); cut(last(k), [[28, 42]]); k.cyl(1.05, 1.05, .04, '#3f8f7f', 0, 2.37, 5.2, 14); cut(last(k), [[28, 42]]); for (const x of [-.35, .35]) k.box(.16, .03, 1, W, x, 2.405, 5.2); k.box(.6, .03, .16, W, 0, 2.415, 5.2); k.cyl(.28, .34, 1.1, W, 1.7, 2.2, -5.4, 8); k.rod([1.7, 3.3, -5.4], [.3, 4.9, -6.4], .12, P.orange); k.box(1.2, .7, .9, P.teal, -1.3, 2.2, -5.3); }
    },
    level(k, i, n) {
      const [ww, dd] = dim(i), bw = ww - .7, bd = dd - .7, wood = kind === 'sail', c = wood && i % 2 ? '#c98d55' : i % 2 && kind === 'steamer' ? W : wall;
      k.box(bw, H - .25, bd, c, 0, .1, 0); k.box(bw + .08, .4, bd + .08, i && kind !== 'ferry' ? W : acc, 0, 0, 0); k.box(ww, .18, dd, kind === 'ferry' && i % 2 ? acc : W, 0, H - .22, 0); k.box(ww - .15, .05, dd - .15, kind === 'research' ? '#5f9c8f' : P.wood, 0, H - .05, 0);
      sides(k, ww, dd, (k, s, z, len) => { for (const x of s % 2 ? span(4, len * 1.3) : [-len / 2 + .1, len / 2 - .1]) k.box(.09, H - .25, .09, W, clamp(x, -len / 2 + .1, len / 2 - .1), 0, z - .06); if (i) { k.box(len - .1, .06, .06, wood ? P.wood : W, 0, .6, z - .06); k.box(len - .1, .06, .06, wood ? P.wood : W, 0, .32, z - .06); } });
      if (kind === 'ferry') { sides(k, bw, bd, (k, s, z, len) => { if (!i && !(s % 2)) { k.box(len - 1, 2, .2, '#33475c', 0, .15, z); k.box(len - .8, .2, .3, P.yellow, 0, 2.15, z); if (s === 2) for (const x of [-.8, .8]) { k.box(1.1, .55, .3, x > 0 ? P.brick : P.teal, x, .35, z + .06); k.pane(.8, .35, x, .9, z + .12); } else door(k, 0, z + .08, 1, 1.9, P.yellow, { f: W }); return; } k.pane(len - .4, 1.05, 0, .95, z); for (const x of span(Math.round(len / 1.1), len - .4).slice(1)) k.box(.13, 1.05, .12, W, x - (len - .4) / Math.round(len / 1.1) / 2, .95, z); }); if (i === 1) for (const s of [-1, 1]) boat(k, s * (ww / 2 + .16), .9, -1.4); return; }
      sides(k, bw, bd, (k, s, z, len) => {
        if (s % 2 === 0) { if (!i && !s) door(k, 0, z, .95, 1.95, acc, { f: W }); for (const x of i || s ? [-1, 0, 1] : [-1.3, 1.3]) win(k, x * bw * (i || s ? .28 : .26), 1, z, .65, .8, { f: wood ? P.wood : W }); return; }
        if (kind === 'steamer' && !i) for (const x of span(5, len)) { disc(k, .4, .1, GOLD, x, 1.35, z, 10); glassy(k, k => disc(k, .28, .1, P.glass, x, 1.35, z + .03, 10)); }
        else if (kind === 'research') { k.box(len, .22, .08, acc, 0, 2.05, z + .01); for (const x of span(4, len)) win(k, x, .85, z, 1.05, .85, { f: '#cfd8dc' }); }
        else for (const x of span(wood ? 4 : 5, len)) win(k, x, .85, z, wood ? .7 : .8, wood ? .85 : 1.1, { f: wood ? P.wood : acc, m: wood ? 1 : 0 });
        if (kind === 'steamer' && i === Math.min(1, n - 1) && i) for (const x of [-1.7, 1.7]) k.at(x, .75, z + .55, Q, k => boat(k, .001, 0, 0));
      });
    },
    roof(k, n) {
      const [ww, dd] = dim(n - 1); k.box(ww - .05, .06, dd - .05, kind === 'research' ? '#5f9c8f' : kind === 'ferry' ? '#dfe7ea' : '#c98d55'); rail(k, ww - .2, dd - .2, 0, .5, kind === 'sail' ? P.wood : W);
      const bridge = (z, bw, bd, c, wing) => { k.box(bw, 2.1, bd, c, 0, 0, z); k.pane(bw - .3, .75, 0, .95, z + bd / 2 + .01); for (const s of [-1, 1]) k.pane(bd - .4, .75, s * (bw / 2 + .01), .95, z, Q); for (const x of [-1, 0, 1]) k.box(.1, .75, .12, c, x * bw * .24, .95, z + bd / 2 + .02); k.box(bw + (wing || .4), .18, bd + .5, acc, 0, 2.1, z + .08); if (wing) k.box(bw + wing, .5, .8, c, 0, .02, z + .2); };
      const mast = (z, h) => { k.cyl(.07, .11, h, W, 0, 2.2, z, 7); k.box(1.5, .09, .09, W, 0, 2.2 + h * .6, z); k.box(1, .22, .16, IRON, 0, 2.2 + h * .78, z + .1, .4); k.ball(.13, P.brick, 0, 2.15 + h, z, 1, 1, 1, 5); };
      if (kind === 'ferry') { bridge(dd * .24, 3.2, 2, W, 1.1); mast(dd * .2, 1.9); for (const s of [-1, 1]) funnel(k, s * .95, 0, -dd * .26, .5, 2.5, '#2f7fb8'); k.box(1.2, .5, 1.4, W, 0, 0, -.6); for (const s of [-1, 1]) for (const z of [.2, .9]) k.box(.9, .3, .35, P.orange, s * 1.2, .08, -z - .1); bunting(k, [0, 4, dd * .2], [0, 2.4, -dd * .3], 7); }
      if (kind === 'steamer') { bridge(dd * .32, 2.8, 1.5, '#fbf0d9', .7); for (const z of n > 4 ? [-.6] : [.3, -dd * .27]) funnel(k, 0, 0, z, .62, 4.4, '#c8573f'); mast(dd * .3, 1.3); for (const s of [-1, 1]) { k.cyl(.12, .12, .5, W, s * 1.2, 0, -.6, 6); k.ball(.25, W, s * 1.2, .4, -.55, 1, 1, 1, 5); } bunting(k, [0, 3.6, dd * .3], [0, .8, -dd / 2 + .2], 9); }
      if (kind === 'sail') { k.cyl(.12, .2, 8.4, P.wood, 0, 0, 0, 8); sail(k, 2.4, 0, 4.4, 2.3); sail(k, 5, 0, 3.4, 1.9); k.cyl(.45, .32, .4, P.wood, 0, 7.2, 0, 8); k.box(.05, .5, .95, acc, 0, 7.85, -.5); k.box(1.9, 1.5, 1.6, '#c98d55', 0, 0, -dd * .3); k.pane(1.4, .6, 0, .6, -dd * .3 - .81); for (const s of [-1, 1]) k.pane(1, .6, s * .96, .6, -dd * .3, Q); k.at(0, 1.5, -dd * .3, 0, k => pitched(k, 1.9, 1.6, .5, acc, { wall: '#c98d55', e: .15, t: .1 })); disc(k, .5, .1, P.darkwood, 0, .95, dd * .36, 10); disc(k, .36, .12, P.sand, 0, .95, dd * .36, 10); k.box(.12, .6, .12, P.darkwood, 0, 0, dd * .36 - .1); for (const s of [-1, 1]) k.rod([0, 6.6, 0], [s * (ww / 2 - .15), .5, -.5], .03, P.darkwood); }
      if (kind === 'research') { bridge(dd * .22, 3.2, 1.9, W, .8); mast(dd * .16, 2.1); k.cyl(.45, .5, .7, W, 0, 0, -dd * .12, 9); k.ball(.85, W, 0, .55, -dd * .12, 1, 1, 1, 9); k.cyl(.5, .5, .1, acc, 0, .62, -dd * .12, 9); funnel(k, 1.05, 0, -dd * .33, .42, 1.9, '#e8762f'); k.at(-1.05, 0, -dd * .34, .8, k => { k.cyl(.06, .1, .9, IRON, 0, 0, 0, 6); k.cyl(.7, .14, .35, W, 0, .85, .1, 11, .8); k.ball(.1, P.brick, 0, 1.25, .5, 1, 1, 1, 5); }); }
    },
  };
};
const bunting = (k, a, b, n) => { const at = t => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t - Math.sin(Math.PI * t) * .35, a[2] + (b[2] - a[2]) * t]; for (let j = 0; j < 3; j++) k.rod(at(j / 3), at((j + 1) / 3), .02, IRON); for (let j = 1; j < n; j++) { const [x, y, z] = at(j / n); k.box(.05, .34, .3, [P.brick, P.yellow, P.teal, W, P.orange][j % 5], x, y - .36, z); } };

// ---------------------------------------------------------------- station
const station = spec => {
  const { seed } = spec, v = mod(seed, 4), H = 3.7, lift = .75, w = 13, d = [8.6, 8, 8.6, 7.6][v];
  const S = [{ c: '#f6e2b8', b: '#c8573f', t: W, r: '#2f8f8b' }, { c: '#c8573f', b: '#8e3a2c', t: '#fbe9c8', r: '#3d6f8e' }, { c: '#8cc3bd', b: '#22566b', t: W, r: '#e07b4c' }, { c: '#fbf3e2', b: '#22395c', t: '#e9c07a', r: '#c8573f' }][v];
  return {
    w, d, floorH: H, lift,
    base(k) {
      const r = rng(seed + 40), f = d / 2, top = .75;
      k.box(19, .1, 19, P.pavement); k.box(18.6, .1, 18.6, '#dccdb0', 0, .03, 0);
      k.box(w + .5, lift - .12, d + .5, P.stone); k.box(w + .2, .1, d + .2, S.t, 0, lift - .12, 0); k.box(w - .7, .1, d - .7, '#e3c9a0', 0, lift - .1, 0); for (const x of span(5, w)) k.box(1.1, .1, d - 1, S.r, x, lift - .08, 0); k.box(w - 1.2, .1, .8, S.t, 0, lift - .06, 0);
      // track with a small train down the +x side, platform between it and the house
      k.box(2.3, .1, 18.9, '#8f8a83', 8.3, .09, 0); for (let z = -8.8; z <= 9; z += 1.6) k.box(1.9, .08, .36, P.darkwood, 8.3, .17, z); for (const s of [-.6, .6]) k.box(.12, .12, 19, IRON, 8.3 + s, .23, 0);
      k.at(8.3, .34, 0, 0, k => { const car = (z, c) => { k.box(1.65, 1.35, 4.4, c, 0, .4, z); k.box(1.7, .16, 4.44, W, 0, 1.1 - .32, z); k.box(1.75, .2, 4.5, IRON, 0, .3, z); for (const s of [-1, 1]) for (const q of [-1.5, -.5, .5, 1.5]) k.pane(.65, .5, s * .83, 1.06, z + q, Q); vaultLid(k, z, S.r); for (const q of [-1.4, 1.4]) log(k, .27, 1.4, IRON, 0, .2, z + q, 8); }; car(-6.6, S.b); car(-1.8, S.b);
        k.cyl(.62, .62, 2.6, P.pine, 0, .35, 3.6 + .3, 12, Q); k.cyl(.68, .68, .14, GOLD, 0, 1.5, 4.4, 12, Q); k.cyl(.68, .68, .14, GOLD, 0, 1.5, 3.2, 12, Q); k.cyl(.5, .5, .1, IRON, 0, 1.62, 5.22, 12, Q); k.box(1.7, 1.9, 1.3, P.pine, 0, .4, 2); k.box(1.9, .16, 1.6, P.brick, 0, 2.3, 2); for (const s of [-1, 1]) k.pane(.6, .6, s * .86, 1.35, 2, Q); k.cyl(.3, .17, .9, IRON, 0, 2.1, 4.75, 9); k.ball(.28, GOLD, 0, 1.95, 3.7, 1, 1, 1, 6); k.box(1.78, .3, 3.9, IRON, 0, .3, 3.4); k.box(1.5, .3, .3, P.brick, 0, .15, 5.4, 0, .4); for (const z of [2, 3.3, 4.5]) log(k, .36, 1.7, P.brick, 0, .3, z, 9); });
      k.box(12.6, top - .1, 3.6, P.stone, 0, .02, f + 2.05); k.box(12.8, .12, 3.8, P.pavement, 0, top - .14, f + 2.05); k.box(12.6, .04, .28, P.yellow, 0, top - .02, f + 3.6); steps(k, 0, f + 3.85, 4, top, 2, P.stone, .3); // front platform
      const y = top - .02, C = [KRAFT, '#d9ad74', '#b98549', '#e0bb86'], T = [P.rose, P.teal, W, P.blue]; // the pile nobody has sorted yet
      const pile = (x, z, sc, m) => k.at(x, y, z, .15, k => { const L = [[-.9, 0, 0, 1.1, .8, .9], [.25, 0, .1, .95, .65, .95], [1.25, 0, -.1, .8, .9, .8], [-.45, 0, -.95, 1.2, 1, .7], [.75, 0, -.9, .9, .7, .8], [-.45, .8, .1, .9, .6, .7], [.55, .66, 0, .75, .55, .75], [.1, 1, -.85, 1, .55, .6], [.05, 1.3, -.05, .6, .5, .55], [-1.7, 0, .3, .6, .5, .6], [1.95, 0, .4, .55, .4, .7], [.2, 0, .95, .7, .35, .5]]; L.slice(0, m).forEach(([a, b, c, ww, hh, dd], j) => parcel(k, a, b, c, ww, hh, dd, r.range(-.25, .25), C[j % 4], T[j * 3 % 4])); }, sc);
      pile(3.7, f + 2, 1.1, 12); pile(-4.4, f + 1.9, .95, 8);
      k.at(-1.9, y, f + 2.5, .3, k => { k.box(1.5, .1, .8, P.wood, 0, .3, 0); for (const s of [-.5, .5]) k.cyl(.16, .16, .85, IRON, s, .3 - .16 - .425 + .02, 0, 7, Q); k.box(.08, .8, .7, IRON, -.72, .36, 0); parcel(k, .1, .4, 0, .8, .55, .6, .1); });
      k.at(1.35, y, f + 2.9, 0, k => { k.cyl(.08, .14, 2.6, S.b, 0, 0, 0, 8); k.box(.5, .2, .4, S.b, 0, 2.5, 0); clock(k, 0, 3.2, .02, .55, 9, S.b); k.at(0, 0, 0, Math.PI, k => clock(k, 0, 3.2, .02, .55, 9, S.b)); }); // platform clock
      bench(k, -8.2, 5, Q); bench(k, -8.2, 2.4, Q); tree(k, -8.2, 7.8, 1.2); tree(k, -8.3, -1, 1.3, P.lime); tree(k, -8.1, -7.8, 1.25); hedge(k, -8.2, -4.4, .7, 4.4, P.pine); lamp(k, -7.2, 8.7, .1, 2.6); lamp(k, 6.8, 8.6, .1, 2.6); for (const x of [-4.5, -1.5, 1.5, 4.5]) bush(k, x, -8.4, .55, P.green); k.box(12, .3, 1.4, P.grass, 0, .1, -8.4); bike(k, -5, -6.6, 0, P.teal);
    },
    level(k, i, n) {
      const ww = w - .4, dd = d - .4, c = i % 2 ? (v === 1 ? '#dd8262' : v === 2 ? '#b9ded6' : v === 3 ? '#f2dfb6' : '#fbf0d6') : S.c;
      body(k, ww, dd, H, c, { band: S.b, corn: S.t, top: '#e3c9a0', out: .2 }); if (i < n - 1) k.box(ww + .1, .14, dd + .1, S.b, 0, H - .42, 0);
      sides(k, ww, dd, (k, s, z, len) => {
        const m = s % 2 ? 3 : 5, xs = span(m, len), bw = len / m;
        for (let j = 0; j <= m; j++) k.box(.42, H - .6, .24, i % 2 ? S.b : S.t, clamp((j / m - .5) * len, -len / 2 + .2, len / 2 - .2), .26, z + .02);
        xs.forEach((x, j) => {
          if (!i) { // arcade: big arches, doors in the middle
            const aw = bw * .62, mid = !s && j === 2; arch(k, aw / 2 + .18, .2, S.t, x, 1.95, z, 16); k.box(aw + .36, 1.9, .2, S.t, x, .06, z); glassy(k, k => arch(k, aw / 2, .1, P.glass, x, 1.95, z + .08, 16)); k.pane(aw, 1.9, x, .08, z + .1); bar(k, aw, .12, .12, S.t, x, 1.9, z + .11); bar(k, .1, aw / 2, .1, S.t, x, 1.95, z + .11); if (mid || s) bar(k, .1, 1.8, .1, S.t, x, .1, z + .11); if (!s) for (const q of [-1, 1]) k.box(aw * .4, .75, .08, mid ? S.b : S.r, x + q * aw * .23, .1, z + .15);
          } else if (i % 2) win(k, x, .9, z, bw * .5, 1.55, { m: 1, t: 1, f: S.t, sill: S.b, hood: S.b }); else win(k, x, .85, z, bw * .5, 1.05, { arch: 1, m: 1, f: S.t, sill: S.b });
        });
        if (!i && (!s || s === 1)) { const hh = 3.02; k.box(len + (s ? 0 : .6), .12, 1.5, S.r, 0, hh, z + .72, 0, .1); k.box(len + (s ? 0 : .6), .26, .08, S.t, 0, hh - .2, z + 1.46); } // platform awning
      });
    },
    roof(k, n) {
      const g = '#b5dbe2', shed = (x, sw, h, dd, o = {}) => k.at(x, .2, 0, 0, k => {
        vault(k, sw, h, dd, { n: o.n || 10, c: S.r, glass: o.solid ? 0 : g, solid: o.edge || [0, 1, 8, 9], ribs: o.ribs || 5, rc: S.t, t: .18, rw: .2 }); k.box(sw * .22, .24, dd - .6, S.r, 0, h + .02, 0); k.box(sw * .16, .3, dd - 1, S.t, 0, h + .2, 0); k.box(sw * .24, .12, dd - .5, S.r, 0, h + .48, 0);
        for (const s of [0, Math.PI]) k.at(0, 0, 0, s, k => { const z = dd / 2 - .22; lunette(k, sw - .1, h - .02, z, g, 1, 16); const m = o.bars || 7; for (let j = 1; j < m; j++) { const q = (j / m - .5) * sw; k.box(.14, h * Math.sqrt(1 - (2 * q / sw) ** 2) - .08, .14, S.t, q, 0, z + .1); } k.box(sw * .9, .14, .16, S.t, 0, h * .36, z + .1); k.box(sw, .22, .3, S.b, 0, 0, z + .08); if (!s && o.clock !== 0) clock(k, 0, h * .6, z + .16, o.clock || .8, 9, S.b); }); });
      k.box(w + .1, .2, d + .1, S.t);
      if (v === 0) { shed(0, w - .3, 4.2, d - .2, { clock: .95 }); for (const s of [-1, 1]) { k.box(1.1, 1.5, 1.1, S.c, s * (w / 2 - .55), .15, d / 2 - .53); k.box(1.3, .16, 1.3, S.t, s * (w / 2 - .55), 1.6, d / 2 - .5); k.pyramid(1.25, .9, 1.25, S.r, s * (w / 2 - .55), 1.76, d / 2 - .5); } flag(k, 0, 4.9, 0, 1.9, S.b, P.yellow); return; }
      if (v === 1) { for (const x of [-1, 1]) shed(x * (w / 4 - .02), w / 2 - .3, 2.9, d - .2, { ribs: 5, n: 8, edge: [0, 7], bars: 5, clock: x < 0 ? .62 : 0 }); k.box(1.3, 3.4, 1, S.c, 0, .2, d / 2 - .5); k.box(1.55, .2, 1.25, S.t, 0, 3.6, d / 2 - .5); k.pyramid(1.5, 1.2, 1.2, S.r, 0, 3.8, d / 2 - .5); disc(k, .4, .1, S.t, 0, 2.7, d / 2 + .03, 12); flag(k, w / 4, 3.8, 0, 1.4, P.yellow, P.orange); return; }
      if (v === 2) { for (const [x, sw, h] of [[0, 6.2, 3.8], [-4.75, 3.2, 1.9], [4.75, 3.2, 1.9]]) shed(x, sw, h, d - .2, { ribs: x ? 4 : 5, n: x ? 6 : 8, edge: x ? [0, 5] : [0, 7], bars: x ? 3 : 5, clock: x ? 0 : .8 }); for (const s of [-1, 1]) k.box(.4, 1.9, d - .5, S.c, s * 3.12, .1, 0); return; }
      shed(-2.1, 8.2, 3.2, d - .2, { ribs: 5, bars: 6, clock: 0 }); k.at(4.35, .2, .2, 0, k => { // clock tower beside the shed
        k.box(3, 4.6, 3, S.c, 0, 0, 0); k.box(3.2, .3, 3.2, S.b, 0, 0, 0); k.box(3.3, .24, 3.3, S.t, 0, 2.3, 0); sides(k, 3, 3, (k, s, z) => { for (const x of [-.65, .65]) win(k, x, .75, z, .55, .9, { arch: 1, f: S.t }); if (s < 2) clock(k, 0, 3.5, z, .8, 9, S.b); else disc(k, .8, .1, S.b, 0, 3.5, z, 12); }); k.box(3.4, .26, 3.4, S.t, 0, 4.55, 0); k.pyramid(3.2, 2.2, 3.2, S.r, 0, 4.8, 0); k.ball(.18, GOLD, 0, 6.9, 0, 1, 1, 1, 6); }); k.box(3.2, .5, 1.6, S.r, 4.35, .15, -2.4 - .4);
    },
  };
};
const vaultLid = (k, z, c) => { k.box(1.5, .14, 4.48, c, 0, 1.72, z); k.box(1, .12, 4.3, c, 0, 1.84, z); };

const all = { library, monthhouse, depot, greenhouse, court, observatory, ship, station };
export const kinds = Object.fromEntries(Object.entries(all).map(([name, make]) => [name, spec => { const b = make(spec); return { ...b, base: thrift(true, b.base), level: thrift(false, b.level), roof: thrift(false, b.roof) }; }]));
