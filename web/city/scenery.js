// Everything between the buildings: ground, streets, parks, trees, countryside, sea, cars, clouds.
import * as T from 'three';
import { Kit, rng, PAL } from './kit.js';
import { meshes, solid, glassLit } from './light.js';
import { blocks, roadAt, PITCH, N, SMALL, SHORE, piers } from './layout.js';

/* ───────── shared measures (exported for the integrator) ───────── */
export const ROAD_Y = -.12;          // top of the asphalt; put driving cars at this y
export const LANE = 1.08;            // distance from a road's centre line to the middle of a lane (drive on the right)
export const SEA_Y = -1.3;           // water surface
export const RAIL = { x: [115.2, 119], y: .34, z0: -170, z1: 88, platform: { x: 111.8, z: 65, y: .95 } }; // rail top; trains run along z
const CW = 2.15, FR = 9.7, KERB = .18, OUT = PITCH / 2 - CW, CR = OUT - FR; // half carriageway, block surface half size, kerb width, slab half size, corner radius
const X0 = -112, X1 = 124, Z0 = -112, Z1 = SHORE;   // flat city platform
const E = 104 + CW;                  // outer edge of the ring road
const BRIDGE_Z = roadAt(5), NORTH_X = roadAt(2), EAST_Z = roadAt(3); // where country roads leave the ring road

const sm = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
const mix = (a, b, t) => a + (b - a) * t;
const hash = (i, j = 0, s = 0) => { let h = Math.imul(i | 0, 374761393) ^ Math.imul(j | 0, 668265263) ^ Math.imul(s | 0, 1274126177); h = Math.imul(h ^ h >>> 13, 1274126177); return ((h ^ h >>> 16) >>> 0) / 4294967296; };
const noise = (x, z, s = 0) => { const i = Math.floor(x), j = Math.floor(z), u = sm(0, 1, x - i), v = sm(0, 1, z - j); return mix(mix(hash(i, j, s), hash(i + 1, j, s), u), mix(hash(i, j + 1, s), hash(i + 1, j + 1, s), u), v); };
const col = new T.Color, col2 = new T.Color;
const tone = (c, k) => '#' + col.set(c).multiplyScalar(k).getHexString();
const blend = (a, b, k) => '#' + col.set(a).lerp(col2.set(b), k).getHexString();

/* ───────── flat ground painter: exact tiles, side by side, so nothing can flicker ───────── */
class Ground {
  constructor() { this.p = []; this.n = []; this.c = []; }
  tri(a, b, c, color) {
    const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2], vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
    let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx; const l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l;
    col.set(color); const r = Math.min(255, col.r * 255 + .5 | 0), g = Math.min(255, col.g * 255 + .5 | 0), d = Math.min(255, col.b * 255 + .5 | 0);
    for (const q of [a, b, c]) { this.p.push(q[0], q[1], q[2]); this.n.push(nx, ny, nz); this.c.push(r, g, d); }
  }
  quad(a, b, c, d, color) { this.tri(a, b, c, color); this.tri(a, c, d, color); }
  rect(x0, z0, x1, z1, y, color) { if (x1 < x0) [x0, x1] = [x1, x0]; if (z1 < z0) [z0, z1] = [z1, z0]; if (x1 - x0 < .001 || z1 - z0 < .001) return; this.quad([x0, y, z0], [x0, y, z1], [x1, y, z1], [x1, y, z0], color); }
  /** vertical face from a to b (seen from the left-hand side of a->b looking down) */
  wall(x0, z0, x1, z1, y0, y1, color) { this.quad([x0, y1, z0], [x0, y0, z0], [x1, y0, z1], [x1, y1, z1], color); }
  into(k) { const g = new T.BufferGeometry; g.setAttribute('position', new T.BufferAttribute(new Float32Array(this.p), 3)); g.setAttribute('normal', new T.BufferAttribute(new Float32Array(this.n), 3)); g.setAttribute('color', new T.BufferAttribute(new Uint8Array(this.c), 3, true)); k.solids.push(g); }
}

/* ───────── extra low-poly primitives ───────── */
const store = new Map;
const geo = (key, make) => { if (!store.has(key)) { let g = make(); if (g.index) g = g.toNonIndexed(); g.computeVertexNormals(); for (const n of Object.keys(g.attributes)) if (n !== 'position' && n !== 'normal') g.deleteAttribute(n); store.set(key, g); } return store.get(key); };
/** lumpy faceted ball, bottom at y */
const blob = (k, r, c, x, y, z, sy = 1, det = 1, seed = 0, shade = .8) => k.put(k.solids, geo(`blob${det},${seed % 4}`, () => { const g = new T.IcosahedronGeometry(1, det), p = g.attributes.position; for (let i = 0; i < p.count; i++) { const a = p.getX(i), b = p.getY(i), d = p.getZ(i), s = .9 + .2 * hash(Math.round(a * 50), Math.round(b * 50), Math.round(d * 50) + seed % 4 * 7); p.setXYZ(i, a * s, b * s, d * s); } return g; }), c, x, y + r * sy, z, r, r * sy, r, 0, seed * 1.3, 0, shade);
/** open-ended tapered post */
const post = (k, r1, r2, h, c, x, y, z, seg = 5) => k.put(k.solids, geo(`post${(r1 / r2).toFixed(2)},${seg}`, () => new T.CylinderGeometry(r1 / r2, 1, 1, seg, 1, true)), c, x, y + h / 2, z, r2, h, r2);
/** cone without a floor */
const spire = (k, r, h, c, x, y, z, seg = 6, ry = 0, shade = .8) => k.put(k.solids, geo(`spire${seg}`, () => new T.ConeGeometry(1, 1, seg, 1, true)), c, x, y + h / 2, z, r, h, r, 0, ry, 0, shade);
/** spindle: cypress / poplar shape */
const spindle = (k, r, h, c, x, y, z, seg = 6) => k.put(k.solids, geo(`spin${seg}`, () => new T.LatheGeometry([[.02, -.5], [.8, -.34], [1, -.12], [.72, .18], [.02, .5]].map(p => new T.Vector2(...p)), seg)), c, x, y + h / 2, z, r, h, r, 0, 0, 0, .8);
const disc = (k, r, y, c, x = 0, z = 0, seg = 24, h = .1) => k.cyl(r, r, h, c, x, y - h, z, seg);

/* ───────── trees ───────── */
const TREES = {
  linden: k => { post(k, .1, .15, 1.6, '#8a5a3a', 0, 0, 0); blob(k, .84, '#6fae4e', 0, 1.25, 0, 1.12, 1, 1); blob(k, .5, '#8cc45c', .22, 2.45, .16, .9, 0, 2); },
  poplar: k => { post(k, .09, .13, .8, '#7a5238', 0, 0, 0); spindle(k, .56, 4.1, '#4d9455', 0, .6, 0); },
  pine: k => { post(k, .1, .14, .8, '#7a4a30', 0, 0, 0); spire(k, .92, 1.5, '#2f7355', 0, .6, 0, 7); spire(k, .72, 1.35, '#37805c', 0, 1.45, 0, 7, .4); spire(k, .48, 1.25, '#439066', 0, 2.3, 0, 7, .8); },
  blossom: k => { post(k, .09, .14, 1.5, '#7b4c40', 0, 0, 0); blob(k, .74, '#f0a0b4', 0, 1.25, 0, .92, 1, 3); blob(k, .44, '#f9c4cf', -.3, 2.05, .22, .9, 0, 1); blob(k, .4, '#e98aa4', .4, 1.75, -.2, .9, 0, 2); },
  maple: k => { post(k, .1, .15, 1.5, '#7a4a30', 0, 0, 0); blob(k, .76, '#e8944a', 0, 1.2, 0, 1, 1, 2); blob(k, .52, '#f2b652', .12, 2.25, -.1, .9, 0, 3); },
  palm: k => { post(k, .11, .17, 2, '#b98a5c', 0, 0, 0); post(k, .09, .11, 1.5, '#c79a68', .02, 1.9, 0); for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4 + .2, c = Math.cos(a), s = Math.sin(a), g = new Ground, u = .9 + .25 * (i % 2), w = .24, y = 3.35, P = (r, yy, o) => [.02 + c * r - s * o, yy, s * r + c * o]; const cc = i % 2 ? '#5da657' : '#4a9050';
      const A = P(.02, y, 0), B1 = P(u * .65, y + .28, -w), B2 = P(u * .65, y + .28, w), C = P(u * 1.45, y - .5, 0); g.tri(A, B2, B1, cc); g.tri(B1, B2, C, cc); g.tri(A, B1, B2, tone(cc, .7)); g.tri(B1, C, B2, tone(cc, .7)); g.into(k); } blob(k, .16, '#9a6a3c', .02, 3.1, 0, 1, 0, 1); },
  olive: k => { post(k, .1, .16, 1.1, '#8d735a', 0, 0, 0); blob(k, .62, '#9db97c', -.16, 1, .1, .85, 0, 1); blob(k, .6, '#adc88a', .28, 1.25, -.12, .85, 0, 2); blob(k, .5, '#8fae6e', .02, 1.75, .12, .8, 0, 3); },
};
const FOREST = {
  fir: k => { spire(k, 1.5, 2.7, '#2c6b50', 0, .5, 0, 6, 0, .7); spire(k, 1.05, 2.6, '#3a8260', 0, 2.1, 0, 6, .5, .75); },
  wood: k => { blob(k, 1.6, '#5d9c4c', 0, .3, 0, 1.05, 0, 1, .7); blob(k, 1.15, '#7bb556', .7, 1.6, .5, .9, 0, 2, .8); },
  bush: k => { blob(k, 1, '#5f9a4b', 0, -.2, 0, .75, 0, 3, .7); },
};
/** one tree straight into a kit (used in parks) */
const plant = (k, kind, x, z, s = 1, y = 0) => k.at(x, y, z, x * 3.1 + z, TREES[kind], s);
const mat4 = new T.Matrix4, quat = new T.Quaternion, UP = new T.Vector3(0, 1, 0);
/** InstancedMesh from a drawing function; spots are {x,y,z,ry,s,sy,c} */
function many(draw, spots, { shadow = true, name = '' } = {}) {
  const k = new Kit; draw(k); const { solid: g, glass: p } = k.build(), o = new T.Group; o.name = name;
  for (const [ge, ma] of [[g, solid], [p, glassLit]]) if (ge && spots.length) {
    const m = new T.InstancedMesh(ge, ma, spots.length); m.castShadow = shadow && ma === solid; m.receiveShadow = true;
    spots.forEach((s, i) => { quat.setFromAxisAngle(UP, s.ry || 0); m.setMatrixAt(i, mat4.compose(new T.Vector3(s.x, s.y || 0, s.z), quat, new T.Vector3(s.s || 1, (s.s || 1) * (s.sy || 1), s.s || 1))); if (ma === solid && s.c) m.setColorAt(i, col.setRGB(...s.c)); });
    m.computeBoundingSphere(); o.add(m);
  }
  return o;
}

/* ───────── the lie of the land ───────── */
const dCity = (x, z) => Math.hypot(Math.max(X0 - x, 0, x - X1), Math.max(Z0 - z, 0, z - Z1));
const riverE = z => z > -112 ? -118 - 2 * Math.sin(z * .045) * sm(-112, -80, z) : -118 - (-112 - z) * .32 - 7 * Math.sin((z + 112) * .06);
const riverW = z => z > 109 ? 52 + (z - 109) * .5 : mix(13, 50, sm(-110, 90, z)) * sm(-222, -170, z);
/** distance to the coast, positive inland */
function inland(x, z) {
  const r = Math.hypot(x, z), th = Math.atan2(z, x), coast = 233 + 13 * Math.sin(th * 3 + 1) + 7 * Math.sin(th * 8) + 4 * Math.sin(th * 17 + 2) + 24 * Math.exp(-(((th + 1.02) / .3) ** 2)) - r;
  const zs = x > X1 ? 109 - 34 * sm(X1, 162, x) + 46 * sm(168, 214, x) : x < X0 ? 109 + 30 * sm(-166, -205, x) + 6 * Math.sin(x * .11) * sm(-166, -180, x) : 109;
  const e = riverE(z), w = riverW(z), river = w < 1 ? 99 : Math.abs(x - e + w / 2) - w / 2;
  return Math.min(coast, zs - z, river);
}
const curve = pts => new T.CatmullRomCurve3(pts.map(([x, z]) => new T.Vector3(x, 0, z)), false, 'centripetal').getSpacedPoints(Math.round(pts.length * 9));
const LANES = [
  curve([[-164, BRIDGE_Z], [-176, 26], [-192, 16], [-199, -8], [-196, -36], [-183, -62], [-172, -92], [-167, -124], [-146, -142], [-118, -141], [-92, -136], [-64, -136], [-52, -126], [NORTH_X, -112]]),
  curve([[X1, EAST_Z], [136, -26], [158, -31], [180, -22], [193, 2], [196, 30], [188, 58], [176, 70]]),
];
const roadDist = (x, z) => { let m = 1e9; for (const l of LANES) for (const p of l) { const d = (p.x - x) ** 2 + (p.z - z) ** 2; if (d < m) m = d; } return Math.sqrt(m); };
const laneY = (x, z) => 1.1 * sm(0, 22, dCity(x, z));
const FARMS = [[132, -104, 226, 56], [-232, -34, -164, 104], [-88, -176, 66, -118]];
const farm = (x, z) => { let m = 0; for (const [a, b, c, d] of FARMS) m = Math.max(m, sm(-10, 8, Math.min(x - a, c - x, z - b, d - z))); return m; };
const PEAKS = [[118, -200, 25, 34], [20, -212, 30, 44], [-70, -214, 25, 36], [-205, -110, 24, 40], [190, -150, 26, 40], [-222, 60, 11, 26], [216, 82, 17, 26], [-140, -196, 20, 30], [66, -196, 17, 26]];
/** ground height anywhere outside the city platform */
export function height(x, z) {
  const s = inland(x, z), d = dCity(x, z), f = farm(x, z);
  let hills = 0; for (const [a, b, h, r] of PEAKS) hills += h * Math.exp(-((x - a) ** 2 + (z - b) ** 2) / (r * r));
  hills = hills * (.72 + .5 * noise(x * .06, z * .06, 3)) * (1 - f * .85) + 2.4 * noise(x * .045, z * .045, 5) * (1 - f * .8);
  let h = s <= 0 ? Math.max(-7, SEA_Y + s * .35) : mix(SEA_Y, .9 + hills * sm(6, 40, s), sm(0, 13, s));
  h *= sm(0, 9, d);
  if (d < 170) { const r = roadDist(x, z); if (r < 20) h = mix(laneY(x, z), h, sm(7, 19, r)); }
  if (z < Z0 && z > -171) h = mix(0, h, sm(7, 17, Math.abs(x - 117.1)));
  return h;
}
const WATERBREAK = [[120, 107], [128, 121], [129, 136], [123, 150], [111, 160]];
const breakDist = (x, z) => { let m = 1e9; for (let i = 1; i < WATERBREAK.length; i++) { const [a, b] = WATERBREAK[i - 1], [c, d] = WATERBREAK[i], t = Math.max(0, Math.min(1, ((x - a) * (c - a) + (z - b) * (d - b)) / ((c - a) ** 2 + (d - b) ** 2))); m = Math.min(m, Math.hypot(x - a - (c - a) * t, z - b - (d - b) * t)); } return m; };

/* ───────── street lamps: one list for the posts and for their pools of light ───────── */
function lamps(grid,rings,outer) {
  const count=N+rings*2, line=i=>(i-count/2)*PITCH;
  const a = [];
  if(!outer) for (let i = 0; i <= count; i++) for (let j = 0; j < count; j++) for (const s of [-1, 1]) {
    const c = line(i), m = line(j) + PITCH / 2 + s * 4.6, o = CW + .3;
    if (!(i === 0 && s < 0) && !(i === count && s > 0)) a.push({ x: c + s * o, z: m, ry: s > 0 ? Math.PI : 0 });
    if (!(i === 0 && s < 0)) a.push({ x: m + (i === count && s > 0 ? 3 : 0), z: c + s * o, ry: s > 0 ? Math.PI / 2 : -Math.PI / 2 });
  }
  if(outer) for (const p of piers) for (const z of [8, 20, 30]) a.push({ x: p.x - 7.2, z: SHORE + z, ry: 0, y: .12, s: .8 });
  if(outer) for (const z of [48, 58, 72, 82]) a.push({ x: 110.6, z, ry: 0, y: .95, s: .8 });
  if(!outer) for (const b of grid) if (b.code === '.') for (const [x, z] of [[-8.9, -8.9], [8.9, 8.9]]) a.push({ x: b.x + x, z: b.z + z, ry: Math.atan2(z, -x), s: .85 });
  return a;
}
const lampPost = k => { k.box(.3, .22, .3, '#2f4a55'); post(k, .05, .085, 3.5, '#35525e', 0, .2, 0, 5); k.box(.95, .07, .08, '#35525e', .42, 3.62, 0); k.box(.5, .09, .26, '#2f4a55', .8, 3.68, 0); k.pane(.42, .1, .8, 3.58, 0, 0, '#ffe9b0'); };

/* ═════════ LAND ═════════ */
const SURF = {
  P: ['#e6cfa6', '#dcc094', '#efdcb8'], O: ['#b9c6cd', '#a4b4be', '#ccd6d9'], E: ['#e9b48c', '#dd9f76', '#f3cda8'], B: ['#efe6cf', '#d9c79c', '#f8f2e0'],
  A: ['#84b45c', '#78a853'], X: ['#8dbb5e', '#80ae55'], '.': ['#82b25c', '#76a652'],
  H: ['#cb9d85', '#c5967e', '#d1a58d', '#bf8f78'], L: ['#c3b196', '#bdaa8f', '#cab99f', '#b6a389'], M: ['#d6b377', '#d0ab6f', '#dcbb82', '#c9a367'],
  I: ['#f0d3a4', '#d98f63', '#f7e3c0'], T: ['#b7bbba', '#b0b5b5', '#bec1bf'], G: ['#c9c59b', '#c3bf94', '#d0cca4'], R: ['#bfb2b9', '#b9abb3', '#c6bac0'],
};
function blockTop(g, b) {
  const c = SURF[b.code], F = FR, S = (n, pick) => { const w = 2 * F / n; for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) g.rect(b.x - F + i * w, b.z - F + j * w, b.x - F + (i + 1) * w, b.z - F + (j + 1) * w, 0, pick(i, j)); };
  const h = (i, j) => hash(i + b.c * 40, j + b.r * 40, 7);
  if ('POEBI'.includes(b.code)) S(10, (i, j) => { const e = Math.min(i, j, 9 - i, 9 - j); return e === 0 ? c[1] : e === 1 && b.code !== 'P' ? c[2] : 'EIB'.includes(b.code) ? c[(e + (e > 2 ? i + j : 0)) % 2 ? 0 : 2] : (i + j) % 2 ? c[0] : h(i, j) < .3 ? c[2] : c[0]; });
  else if ('AX.'.includes(b.code)) for (let i = 0; i < 12; i++) { const w = 2 * F / 12; g.rect(b.x - F + i * w, b.z - F, b.x - F + (i + 1) * w, b.z + F, 0, c[i % 2]); }
  else if ('HLM'.includes(b.code)) { const n = 18, w = 2 * F / n, L = w * 2.4; for (let j = 0; j < n; j++) for (let i = -1, u = -F - (j % 2) * L / 2; u < F - .01; i++, u += L) g.rect(b.x + Math.max(-F, u), b.z - F + j * w, b.x + Math.min(F, u + L), b.z - F + (j + 1) * w, 0, c[h(i, j) * 4 | 0]); }
  else if (b.code === 'T') S(8, (i, j) => { const e = Math.min(i, j, 7 - i, 7 - j); return e === 0 && (i + j) % 2 ? '#efc65a' : c[h(i, j) * 3 | 0]; });
  else S(11, (i, j) => c[h(i, j) * 3 | 0]);
  // pavement frame, kerb and rounded corners
  const pv = ['#ddd5c5', '#d2c9b8'], kb = '#f0ebe0', kd = '#a9a498', In = OUT - KERB, n = 14, w = 2 * F / n;
  for (let s = 0; s < 4; s++) {
    const R = (u, v) => s === 0 ? [b.x + u, b.z + v] : s === 1 ? [b.x + v, b.z - u] : s === 2 ? [b.x - u, b.z - v] : [b.x - v, b.z + u];
    const r = (u0, v0, u1, v1, cc) => { const p = R(u0, v0), q = R(u1, v1); g.rect(p[0], p[1], q[0], q[1], 0, cc); };
    for (let i = 0; i < n; i++) r(-F + i * w, F, -F + (i + 1) * w, In, pv[i % 2]);
    r(-F, In, F, OUT, kb); { const p = R(-F, OUT), q = R(F, OUT); g.wall(...p, ...q, -.3, 0, kd); }
    for (let i = 0; i < 5; i++) { const a = i / 5 * Math.PI / 2, d = (i + 1) / 5 * Math.PI / 2, P = (q, t, y = 0) => { const [x, z] = R(F + Math.sin(t) * q, F + Math.cos(t) * q); return [x, y, z]; }, ri = CR - KERB;
      g.tri(P(0, 0), P(ri, a), P(ri, d), '#e3c88f'); g.quad(P(ri, a), P(CR, a), P(CR, d), P(ri, d), kb); g.quad(P(CR, a), P(CR, a, -.3), P(CR, d, -.3), P(CR, d), kd); }
  }
}
function streets(g, N) {
  const roadAt=i=>(i-N/2)*PITCH;
  const A = ['#59616d', '#565d69', '#5d6571'], W = '#f3f0e6', Yl = '#f2cf6b', y = ROAD_Y, J = CW + CR;
  for (let i = 0; i <= N; i++) for (let j = 0; j <= N; j++) {
    const x = roadAt(i), z = roadAt(j), arm = [i < N || j === 3, j < N, i > 0 || j === 5, j > 0 || i === 2], real = [i < N, j < N, i > 0, j > 0], c = '#535a66';
    g.rect(x - CW, z - CW, x + CW, z + CW, y, c);
    [[1, 0], [0, 1], [-1, 0], [0, -1]].forEach(([a, b], s) => { if (real[s]) a ? g.rect(x + a * CW, z - CW, x + a * J, z + CW, y, c) : g.rect(x - CW, z + b * CW, x + CW, z + b * J, y, c); });
    for (const [a, b, p, q] of [[1, 1, 0, 1], [-1, 1, 2, 1], [1, -1, 0, 3], [-1, -1, 2, 3]]) if (real[p] && real[q]) for (let t = 0; t < 5; t++) { const P = v => [x + a * (J - Math.cos(v) * CR), y, z + b * (J - Math.sin(v) * CR)], u = P(t / 5 * Math.PI / 2), v = P((t + 1) / 5 * Math.PI / 2), o = [x + a * CW, y, z + b * CW]; a * b > 0 ? g.tri(o, v, u, c) : g.tri(o, u, v, c); }
  }
  // stretches between junctions: everything tiled exactly, dashes and stripes included
  for (let i = 0; i <= N; i++) for (let j = 0; j < N; j++) for (const ns of [0, 1]) {
    const c = roadAt(i), a0 = roadAt(j) + J, a1 = roadAt(j + 1) - J, base = A[hash(i, j, ns + 3) * 3 | 0];
    const r = (u0, v0, u1, v1, cc) => ns ? g.rect(c + u0, v0, c + u1, v1, y, cc) : g.rect(v0, c + u0, v1, c + u1, y, cc);
    let lo = a0, hi = a1;
    for (const e of [0, 1]) if (hash(i * 9 + ns, j * 2 + e, 11) < .72) { const n = 11, w = 2 * CW / n, d = 1.35, v = e ? a1 - d : a0; for (let s = 0; s < n; s++) r(-CW + s * w, v, -CW + (s + 1) * w, v + d, s % 2 ? W : base); // zebra
      const q = e ? a1 - d - .55 : a0 + d; r(-CW, q, CW, q + .55, base); if (e) hi = q; else lo = q + .55; }
    const m = .075, n = Math.round((hi - lo) / 1.05) | 1, w = (hi - lo) / n, main = i === 4 || i === 3 && !ns;
    r(-CW, lo, -m, hi, base); r(m, lo, CW, hi, base);
    if (main) r(-m, lo, m, hi, Yl); else for (let s = 0; s < n; s++) r(-m, lo + s * w, m, lo + (s + 1) * w, s % 2 ? base : W);
  }
}
/** the strip between ring road and countryside, and the promenade */
function margins(g, k) {
  const pv = ['#ddd5c5', '#d2c9b8'], kb = '#f0ebe0', kd = '#a9a498', gr = ['#82b25c', '#7aaa55'], as = '#5a626d', W = '#f3f0e6';
  // north and west: lay-bys with parking bays, pavement, verge
  for (const side of [0, 1]) {
    const r = (u0, v0, u1, v1, c, y = 0) => side ? g.rect(v0, u0, v1, u1, y, c) : g.rect(u0, v0, u1, v1, y, c), J = CW + CR, exit = side ? 5 : 2;
    for (let i = 0; i <= N; i++) { const c = roadAt(i), lo = i ? c - J : -E, hi = i < N ? c + J : E; if (i === exit) { r(c - CW, -E, c + CW, X0, as, ROAD_Y); r(lo, -E, c - CW, -108.75, pv[0]); r(c + CW, -E, hi, -108.75, pv[0]); } else r(lo, -E, hi, -108.75, pv[0]); }
    for (let i = 0; i < N; i++) { const a = roadAt(i) + J, b = roadAt(i + 1) - J, n = 4, w = (b - a) / n; for (let s = 0; s < n; s++) { r(a + s * w + .06, -E, a + (s + 1) * w - .06, -108.75, '#646c77', ROAD_Y); r(a + s * w - .06, -E, a + s * w + .06, -108.75, W, ROAD_Y); } r(b - .06, -E, b, -108.75, W, ROAD_Y);
      side ? g.wall(-108.75, b, -108.75, a, -.3, 0, kd) : g.wall(a, -108.75, b, -108.75, -.3, 0, kd); }
    const cut = roadAt(exit), len = 2.6;
    for (let u = -108.75, i = 0; u < E - .01; u += len, i++) { const e = Math.min(E, u + len); for (const [a, b] of [[u, Math.min(e, cut - CW)], [Math.max(u, cut + CW), e]]) if (b > a) { r(a, -108.75, b, -110, pv[i % 2]); r(a, -110, b, -112, gr[i % 2]); } }
    r(-112, -112, -108.75, -108.75, gr[0]);
    if (!side) r(-112, -110, -108.75, -108.75, gr[1]);
  }
  // east: pavement, planted verge, railway
  for (let z = -112, i = 0; z < 108.55 - .01; z += 2.6, i++) {
    const e = Math.min(108.55, z + 2.6), st = z > 40 && z < 90, yard = z >= 89.9;
    for (const [a, b] of [[z, Math.min(e, EAST_Z - CW)], [Math.max(z, EAST_Z + CW), e]]) if (b > a) {
      const top = Math.max(a, -E); if (b > top && a < E) g.rect(E, top, 108.2, Math.min(b, E), 0, pv[i % 2]); 
      if (a >= E) g.rect(E, a, 108.2, b, 0, pv[i % 2]); else if (b > E) g.rect(E, E, 108.2, b, 0, pv[i % 2]);
      g.rect(108.2, a, 112.6, b, 0, yard ? '#b9bdbd' : st ? ['#e4d2ae', '#d8c39b'][i % 2] : gr[i % 2]);
      g.rect(112.6, a, 121.4, b, 0, yard ? ['#b9bdbd', '#aeb3b4'][i % 2] : ['#a59a8c', '#9c9184'][i % 2]); g.rect(121.4, a, 124, b, 0, yard ? '#b9bdbd' : gr[i % 2]);
    }
  }
  g.rect(E, EAST_Z - CW, X1, EAST_Z + CW, .0, as); g.rect(E, -112, 108.2, -E, 0, gr[0]);
  for (let i = 0; i <= N; i++) if (i !== 3) g.wall(E, roadAt(i) + 13, E, roadAt(i) - 13, -.3, 0, kd); else { g.wall(E, EAST_Z + 13, E, EAST_Z + CW, -.3, 0, kd); g.wall(E, EAST_Z - CW, E, EAST_Z - 13, -.3, 0, kd); }
  // promenade: herringbone-ish bands and a capstone
  for (let x = -112, i = 0; x < 124 - .01; x += 1.18, i++) { const e = Math.min(124, x + 1.18); if (x < E) { const b = Math.min(e, E); g.rect(x, E, b, E + .2, 0, kb); g.rect(x, E + .2, b, 107.4, 0, i % 4 < 2 ? '#f1dcb2' : '#e39a6b'); g.rect(x, 107.4, b, 108.55, 0, i % 4 < 2 ? '#e39a6b' : '#f1dcb2'); } if (x < 124) g.rect(x, 108.55, e, 109, 0, kb); }
  g.wall(-E, E, E, E, -.3, 0, kd);
  g.rect(-112, -E, -108.75, -E, 0, gr[0]);
  // quay wall with stone courses
  const r = rng(5); for (let row = 0; row < 3; row++) for (let x = -112 - (row % 2) * 2; x < 124; x += 4) { const a = Math.max(-112, x), b = Math.min(124, x + 4); if (b > a) g.wall(a, 109, b, 109, -.75 * (row + 1) - (row === 2 ? 2 : 0), -.75 * row, tone(['#b8ab98', '#aa9d8b', '#c3b7a4'][r() * 3 | 0], 1 - row * .1)); }
  // sheet under all joints so that hairline gaps never show the void
  g.rect(-111.9, -111.9, 123.9, 108.9, -.62, '#565d69');
}

function terrain(g) {
  const line = (lo, a, b, hi) => { const v = []; for (let i = Math.round((a - lo) / 4.2); i > 0; i--) v.push(a - i * 4.2); const n = Math.round((b - a) / 4.2); for (let i = 0; i <= n; i++) v.push(a + (b - a) * i / n); for (let i = 1; i <= Math.round((hi - b) / 4.2); i++) v.push(b + i * 4.2); return v; };
  const xs = line(-254, X0, X1, 254), zs = line(-250, Z0, Z1, 190), P = [];
  for (let i = 0; i < xs.length; i++) { P.push([]); for (let j = 0; j < zs.length; j++) { let x = xs[i], z = zs[j]; const q = 1.5 * sm(10, 22, dCity(x, z)) * (1 - farm(x, z)) * (Math.abs(x - 117) < 17 && z < Z0 ? 0 : 1); x += (hash(i, j, 21) - .5) * 2 * q; z += (hash(i, j, 22) - .5) * 2 * q; P[i].push([x, height(x, z), z]); } }
  const grass = ['#7fae55', '#86b45a', '#8dba5f', '#95c066'], crops = [['#e6c65c', '#dcb84e'], ['#a6c45f', '#99b855'], ['#c99a62', '#bb8b55'], ['#79b05a', '#6ba34f'], ['#efd98a', '#e4cb76'], ['#b9cf7c', '#adc470'], ['#a987c4', '#9a78b6']];
  for (let i = 0; i < xs.length - 1; i++) for (let j = 0; j < zs.length - 1; j++) {
    const mx = (xs[i] + xs[i + 1]) / 2, mz = (zs[j] + zs[j + 1]) / 2; if (mx > X0 && mx < X1 && mz > Z0) continue;
    const q = [P[i][j], P[i][j + 1], P[i + 1][j + 1], P[i + 1][j]]; if (q.every(p => p[1] < SEA_Y - 2.4)) continue;
    const f = farm(mx, mz) > .93 && roadDist(mx, mz) > 7 && inland(mx, mz) > 13 && dCity(mx, mz) > 5, fi = Math.floor(i / 5), fj = Math.floor((j + (fi % 2) * 2) / 4), kind = crops[hash(fi, fj, 31) * crops.length | 0];
    const paint = (a, b, c) => { const x = (a[0] + b[0] + c[0]) / 3, y = (a[1] + b[1] + c[1]) / 3, z = (a[2] + b[2] + c[2]) / 3; let cc;
      if (f && hash(fi, fj, 33) > .12) cc = kind[(hash(fi, fj, 32) > .5 ? i : j) % 2];
      else { const lo = Math.min(a[1], b[1], c[1]), hi = Math.max(a[1], b[1], c[1]), n = noise(x * .05, z * .05, 9), h = hash(x * 7 | 0, z * 7 | 0, 8), s = inland(x, z);
        cc = y < .1 && s < 10 && dCity(x, z) > 1 ? (y < -1.1 ? '#d8c08a' : s > 7.5 ? '#cfcb86' : '#efdba6') : hi - lo > 5.2 || y > 25 + 5 * n ? ['#b9ab97', '#ab9c88', '#c6b9a5'][h * 3 | 0] : y > 13 ? ['#86ac5c', '#7a9f55', '#91b465'][h * 3 | 0] : grass[Math.min(3, (n * 3.2 + h * 1.1) | 0)];
        if (y > 31) cc = '#f4f1ea'; }
      g.tri(a, b, c, cc); };
    if ((i + j) % 2) { paint(q[0], q[1], q[2]); paint(q[0], q[2], q[3]); } else { paint(q[0], q[1], q[3]); paint(q[1], q[2], q[3]); }
  }
  return { xs, zs };
}
function countryRoads(g) {
  for (const pts of LANES) for (let i = 0; i < pts.length - 1; i++) {
    const at = (m, off, up) => { const a = pts[Math.max(0, m - 1)], b = pts[Math.min(pts.length - 1, m + 1)], dx = b.x - a.x, dz = b.z - a.z, l = Math.hypot(dx, dz), p = pts[m]; return [p.x + dz / l * off, laneY(p.x, p.z) + up, p.z - dx / l * off]; };
    const s = (o0, o1, u0, u1, c) => g.quad(at(i, o1, u1), at(i, o0, u0), at(i + 1, o0, u0), at(i + 1, o1, u1), c), up = i === 0 || i === pts.length - 2 ? .05 : .16;
    s(-2, -.09, up, up, '#616975'); s(-.09, .09, up, up, i % 2 ? '#f3f0e6' : '#616975'); s(.09, 2, up, up, '#616975'); s(-2.9, -2, -.35, up, '#d9c597'); s(2, 2.9, up, -.35, '#d9c597');
  }
}

const boat = (k, x, z, ry, c, sail) => k.at(x, SEA_Y, z, ry, () => { k.box(1.5, .7, 3.2, c, 0, -.15, 0); k.put(k.solids, geo('bow', () => { const s = new T.ConeGeometry(1, 1, 4, 1); s.rotateY(Math.PI / 4); s.rotateX(Math.PI / 2); return s; }), c, 0, .2, 2.3, 1.06, .5, 1.4); k.box(1.2, .06, 2.9, '#e8c990', 0, .52, 0);
  if (sail) { k.box(.09, 5.2, .09, '#8a5a3a', 0, .5, .5); const g = new Ground, S = (a, b, d, cc) => { g.tri(a, b, d, cc); g.tri(a, d, b, tone(cc, .92)); }; k.solids.push(...(() => { const t = new Kit; S([0, 1.1, .35], [.35, 1.1, -1.7], [0, 5.5, .4], '#fff8ea'); S([0, 1, .7], [-.25, 1, 2.6], [0, 4.6, .6], sail); g.into(t); t.solids[0].applyMatrix4(k.m); return t.solids; })()); }
  else { k.box(1.1, 1, 1.1, '#fffaf0', 0, .55, -.4); k.box(1.3, .12, 1.4, '#e07b4c', 0, 1.55, -.4); k.pane(.8, .4, 0, .95, .17); k.box(.07, 1.6, .07, '#5d6b7e', 0, 1.6, -.6); } });
const house = (k, x, z, ry, w, d, h, wall, roof, y = height(x, z)) => k.at(x, y, z, ry, () => { k.box(w, h + .8, d, wall, 0, -.8, 0); k.gable(w + .5, d * .48, d + .7, roof, 0, h, 0); k.box(.5, 1.3, .5, '#c06a4c', w * .28, h + d * .2, 0); k.box(.7, 1.3, .1, '#7a4a30', 0, 0, d / 2 + .03); for (const s of [-1, 1]) { k.pane(.6, .7, s * w * .3, .9, d / 2 + .02, 0, '#bfe0e6'); k.pane(.6, .7, w / 2 + .02, .9, s * d * .22, Math.PI / 2, '#bfe0e6'); } });

function landmarks(k, g) {
  const r = rng(71);
  /* bridge to the west */
  { const xa = -109.5, xb = -165.5, n = 16, Y = x => { const u = (x - xa) / (xb - xa); return 3.4 * (.5 - .5 * Math.cos(u * Math.PI * 2)) + u * 1.1; }, P = u => xa + (xb - xa) * u, c = '#e0653f';
    for (let i = 0; i < n; i++) { const a = P(i / n), b = P((i + 1) / n), ya = Y(a), yb = Y(b), L = Math.hypot(b - a, yb - ya), an = Math.atan2(ya - yb, a - b), m = (a + b) / 2, y = (ya + yb) / 2;
      k.put(k.solids, geo('unit', () => new T.BoxGeometry), '#d9d3c6', m, y - .3, BRIDGE_Z, L + .06, .5, 5.8, 0, 0, an); k.put(k.solids, geo('unit', () => 0), '#616975', m, y + .0, BRIDGE_Z, L + .06, .14, 4.2, 0, 0, an); if (i % 2) k.put(k.solids, geo('unit', () => 0), '#f3f0e6', m, y + .09, BRIDGE_Z, L * .6, .04, .16, 0, 0, an);
      for (const s of [-1, 1]) { k.put(k.solids, geo('unit', () => 0), c, m, y + .62, BRIDGE_Z + s * 2.8, L + .04, .09, .09, 0, 0, an); k.box(.12, .7, .12, c, a, ya - .1, BRIDGE_Z + s * 2.8); } }
    for (const u of [.28, .72]) { const x = P(u), y = Y(x); for (const s of [-1, 1]) { k.box(1.1, 23, 1, c, x, -6, BRIDGE_Z + s * 3.5); k.box(1.5, .6, 1.4, '#c4532f', x, 17, BRIDGE_Z + s * 3.5); k.pane(.5, .5, x, 17.6, BRIDGE_Z + s * 3.5, 0, '#ffd0a0');
        for (let i = 1; i < 6; i++) for (const q of [-1, 1]) { const x2 = x + q * i * 2.65; if (x2 < xa && x2 > xb) k.rod([x, 16.6 - i * .75, BRIDGE_Z + s * 3.4], [x2, Y(x2) + .1, BRIDGE_Z + s * 2.85], .055, '#ffe9cf'); } }
      for (const h of [y - 1.4, y + 6.5, 15.4]) k.box(.9, .8, 7, c, x, h, BRIDGE_Z); k.box(3, 5, 10, '#b8ab98', x, -5.6, BRIDGE_Z); } }
  /* corner bastions close the ends of the quay */
  k.cyl(4.2, 4.6, 4, '#b8ab98', X0 + .4, -4.02, 107.6, 14); k.cyl(4.4, 4.4, .3, '#f0ebe0', X0 + .4, -.1, 107.6, 14); k.cyl(3.7, 3.7, .06, '#e39a6b', X0 + .4, .2, 107.6, 14);
  k.at(X0 + .4, .26, 107.6, 0, () => { k.cyl(.9, 1.2, 3.4, '#fffaf0', 0, 0, 0, 10); k.cyl(1.25, 1.25, .2, '#2f8f8b', 0, 3.4, 0, 10); k.pane(.8, .8, 0, 3.6, 0, .3, '#ffe9b0'); k.cone(1.1, 1, '#2f8f8b', 0, 4.4, 0, 10); });
  /* piers: the deck runs beside the berth, hull space of +-4.8 around the berth stays free */
  for (const [i, p] of piers.entries()) { const x = p.x - 6.4, L = 33, z = SHORE + L / 2 - .3;
    k.box(2.6, .3, L, '#c08a58', x, -.2, z); for (let j = 0; j < 11; j++) k.box(2.64, .04, .16, '#9b6a42', x, .11, SHORE + 1.4 + j * 3); for (const s of [-1, 1]) k.box(.16, .16, L, '#8a5a3a', x + s * 1.26, .1, z);
    for (let j = 0; j < 7; j++) for (const s of [-1, 1]) { k.cyl(.2, .2, 4.6, '#7a4a30', x + s * 1.42, -4, SHORE + 2 + j * 5, 6); if (j % 2) k.cyl(.24, .24, .1, '#fffaf0', x + s * 1.42, .6, SHORE + 2 + j * 5, 6); }
    for (let j = 0; j < 3; j++) k.cyl(.26, .2, .42, '#c8573f', x + 1, .12, SHORE + 6 + j * 10, 8);
    k.box(.9, .8, .9, ['#2f8f8b', '#e07b4c', '#f0a03c'][i % 3], x - .5, .12, SHORE + 12.5 + i); k.box(.8, .7, .7, '#b67a48', x - .5, .12, SHORE + 14 + i, .3); k.cyl(.3, .3, .8, '#3f7fb5', x - .7, .12, SHORE + 25, 8); k.cyl(.3, .3, .8, '#c8573f', x - .1, .12, SHORE + 25.4, 8);
    k.box(.8, .1, 1.1, '#e8d3ae', p.x - 5.22, .27, SHORE + 17); }
  /* quay furniture */
  for (let i = 0; i < 26; i++) { const x = -104 + i * 8.6; k.cyl(.3, .22, .5, '#35525e', x, 0, 108.75, 7); k.cyl(.55, .55, .25, '#3a3f4a', x + 3, -1.05, 109.12, 9, Math.PI / 2); }
  for (const x of [-92, -40, 12, 64]) for (let s = 0; s < 6; s++) k.box(3, .26 * (6 - s), .42, '#cfc3b0', x, -1.56, 109.2 + s * .42);
  /* breakwater with lighthouse */
  for (let i = 1; i < WATERBREAK.length; i++) { const [a, b] = WATERBREAK[i - 1], [c, d] = WATERBREAK[i], L = Math.hypot(c - a, d - b), ry = Math.atan2(c - a, d - b); k.box(2.6, 3.4, L + 1, '#d2c8b6', (a + c) / 2, -2.7 + i * .012, (b + d) / 2, ry); for (const s of [-1, 1]) k.at((a + c) / 2, 0, (b + d) / 2, ry, () => k.box(.35, .45, L + .6, '#f0ebe0', s * 1.25, .7 + i * .012, 0));
    for (let q = 0; q < L * 1.5; q++) { const t = r(), s = r() < .5 ? -1 : 1, o = s * r.range(2, 3.7); blob(k, r.range(.7, 1.35), r.pick(['#a79c8d', '#978c7e', '#b8ad9d']), mix(a, c, t) + Math.cos(ry) * o, -2.5 + (3.7 - Math.abs(o)) * .55, mix(b, d, t) - Math.sin(ry) * o, .8, 0, q); } }
  k.at(...[109, 0, 161], 0, () => { k.cyl(5, 6.4, 4.4, '#b0a595', 0, -3.4, 0, 12); k.cyl(4.6, 4.6, .3, '#efe7d8', 0, 1, 0, 12); for (let i = 0; i < 16; i++) blob(k, r.range(.9, 1.6), r.pick(['#a79c8d', '#978c7e', '#b8ad9d']), Math.cos(i * .393) * 6.4, -2.6, Math.sin(i * .393) * 6.4, .8, 0, i);
    const R = h => 1.95 - h * .062; for (let i = 0; i < 6; i++) k.cyl(R(i * 2.2 + 2.2), R(i * 2.2), 2.2, i % 2 ? '#d8503c' : '#fffaf0', 0, 1.3 + i * 2.2, 0, 14); k.cyl(1.9, 1.5, .5, '#fffaf0', 0, 14.5, 0, 14); k.ring(1.85, .06, '#35525e', 0, 15.6, 0); for (let i = 0; i < 8; i++) k.box(.07, .7, .07, '#35525e', Math.cos(i * .785) * 1.8, 14.95, Math.sin(i * .785) * 1.8);
    for (let i = 0; i < 4; i++) k.pane(1.5, 1.7, 0, 15, 0, i * Math.PI / 4, '#ffe28a'); k.cone(1.45, 1.4, '#d8503c', 0, 16.7, 0, 14); k.ball(.2, '#f0a03c', 0, 18, 0, 1, 1, 1, 6); for (const h of [4, 8.5]) k.pane(.5, .9, .0, h, R(h) + .02); k.box(.9, 1.7, .3, '#2f8f8b', 0, 1.3, 1.85); k.box(3, 1.7, 2.2, '#fffaf0', -2.9, 1.3, .2); k.gable(3.3, 1, 2.7, '#d8503c', -2.9, 3, .2); k.pane(.6, .7, -3, 1.9, 1.32); });
  /* railway */
  { const { z0, z1, x: X } = RAIL; k.box(9.4, .5, Z0 - z0, '#a59a8c', 117.1, -.44, (z0 + Z0) / 2);
    for (const x of X) { for (let z = z0 + .5; z < z1; z += 1.5) if (Math.abs(z - EAST_Z) > 2.5) k.box(2.5, .14, .5, '#7a5a48', x, .05, z); for (const s of [-.72, .72]) k.box(.14, .18, z1 - z0, '#6d7683', x + s, .17, (z0 + z1) / 2); k.box(2.6, 1, .5, '#d8503c', x, .3, z1 + .1); k.box(2.8, .3, .56, '#fffaf0', x, .7, z1 + .1); k.box(.3, .9, 1.6, '#5d6b7e', x - .8, 0, z1 + 1); k.box(.3, .9, 1.6, '#5d6b7e', x + .8, 0, z1 + 1); }
    for (let z = -160; z <= 80; z += 24) { if (Math.abs(z - EAST_Z) < 5) continue; for (const x of [113.1, 121.2]) k.box(.2, 5.6, .2, '#4d6a74', x, 0, z); k.box(8.3, .2, .2, '#4d6a74', 117.15, 5.5, z); for (const x of X) k.box(.1, .7, .1, '#4d6a74', x, 4.9, z); }
    for (const x of X) k.box(.05, .05, 249, '#39474f', x, 4.9, -44.5);
    // platform with canopy
    k.box(3.2, .92, 44, '#d2c8b6', 111.9, 0, 65); k.box(3.2, .1, 44, '#efe0bd', 111.9, .9, 65); k.box(.3, .04, 44, '#f8cf5a', 113.2, 1, 65);
    for (let z = 50; z <= 80; z += 6) { k.box(.2, 3.2, .2, '#1f5f6b', 111.5, 1, z); k.box(2.8, .12, .14, '#1f5f6b', 111.9, 4.05, z); } k.box(3.6, .2, 33, '#2f8f8b', 111.9, 4.2, 65); k.box(2.2, .3, 31.6, '#f6ead3', 111.9, 4.4, 65); for (let z = 52; z < 80; z += 5) k.pane(1.6, .5, 111.9, 4.45, z, Math.PI / 2, '#ffeec0'); 
    for (const z of [53, 62, 71]) { k.box(.5, .12, 2.2, '#c8573f', 111.4, 1.42, z); k.box(.1, .55, 2.2, '#c8573f', 111.12, 1.5, z); k.box(.4, .42, .2, '#39474f', 111.4, 1, z - .8); k.box(.4, .42, .2, '#39474f', 111.4, 1, z + .8); }
    k.box(2, .3, 3, '#d2c8b6', 109.6, 0, 65); k.box(1.2, .6, 3, '#d2c8b6', 109.9, .04, 65);
    // tunnel mouth
    k.box(13, 8.2, 3.4, '#b8ab98', 117.1, -.5, -171.6); k.box(14, .8, 4, '#d9cfbe', 117.1, 7.7, -171.6); for (const x of X) { k.box(3, 4.6, .3, '#23262f', x, .1, -169.9); k.cyl(1.5, 1.5, .3, '#23262f', x, 4.55, -169.9, 16, Math.PI / 2); } for (const x of [110.4, 117.1, 123.8]) k.box(.9, 7.6, 1, '#cbbfac', x, -.2, -169.6);
    // level crossing
    for (const [x, s] of [[111.9, 1], [122.3, -1]]) { const z = EAST_Z + s * 2.75; k.box(.36, 1.2, .36, '#35525e', x, 0, z); for (let i = 0; i < 6; i++) k.box(.12, .16, .72, i % 2 ? '#fffaf0' : '#d8503c', x, .95, z - s * (.5 + i * .72)); k.box(.12, 2.6, .12, '#fffaf0', x, 0, z + s * .5); k.box(.5, .36, .12, '#2a2f3a', x, 2.1, z + s * .5); }
    // freight yard
    const cs = ['#e07b4c', '#2f8f8b', '#c8573f', '#3f7fb5', '#f0a03c', '#5f9e52']; for (let i = 0; i < 5; i++) for (let j = 0; j < 2; j++) for (let h = 0; h < 1 + (r() * 2.4 | 0); h++) { const c = r.pick(cs), z = 94.2 + i * 2.5; if (j && i > 3) continue; k.at(115 + j * 5.6, h * 2.05, z, 0, () => { k.box(5, 2, 1.95, c); for (const u of [-2.1, -1.05, 0, 1.05, 2.1]) k.box(.12, 1.9, 2.05, tone(c, .82), u, .05, 0); }); }
    k.at(110, 0, 100, 0, () => { for (const z of [-4, 4]) { k.box(.6, 9, .6, '#f0a03c', -.9, 0, z); k.box(.6, 9, .6, '#f0a03c', 12.9, 0, z); k.box(15.6, .7, .6, '#f8cf5a', 5.6, 9, z); } for (const x of [-.9, 12.9]) k.box(.5, .5, 8, '#f0a03c', x, 4, 0); k.box(2, .5, 8.8, '#d98a2c', 7, 9.7, 0); k.box(1.8, 1.4, 1.6, '#fffaf0', 7, 8.1, 2); k.pane(1.2, .7, 7, 8.4, 2.82); k.box(.06, 3.4, .06, '#39474f', 7, 5.6, 0); k.box(2.4, .2, 1.4, '#d8503c', 7, 5.5, 0); });
  }
  /* village, farms, windmill */
  const walls = ['#fffaf0', '#f6ead3', '#f3d6b0', '#e9c0a0', '#dfe6e2'], roofs = ['#c8573f', '#d9744a', '#a94a3c', '#5d6b7e', '#b5613f'];
  for (const [x, z, ry] of [[-207, -14, 1.5], [-206, -4, 1.6], [-207, 6, 1.7], [-191, -14, -1.6], [-190, -4, -1.5], [-204, -26, 1.4], [-188, -26, -1.7], [-184, 5, -1], [-190, -36, -1.8], [-202, 16, 2.2], [-176, 35, 3.14], [-186, 32, 2.8], [-181, -46, -2], [150, -40, 0], [158, -42, .1], [146, -18, 3.1], [184, 20, -1.6], [204, 14, 1.5], [206, 26, 1.5], [186, 34, -1.4], [205, 38, 1.6], [-100, -127, .1], [-78, -145, 3], [-108, -150, 3.1]]) house(k, x, z, ry + Math.PI, r.range(4, 5.6), r.range(3.4, 4.2), r.range(2.3, 3.4), r.pick(walls), r.pick(roofs));
  { const x = -214, z = -26, y = height(x, z); k.at(x, y, z, .3, () => { k.box(5, 5, 8, '#fffaf0', 0, -.6, 0); k.gable(8.4, 3, 5.6, '#5d6b7e', 0, 4.4, 0, Math.PI / 2); k.box(3.2, 10, 3.2, '#fffaf0', 0, -.6, 5.2); k.pyramid(3.8, 5, 3.8, '#2f8f8b', 0, 9.4, 5.2); for (const s of [-2, 0, 2]) k.pane(.7, 1.8, 2.52, 1.2, s, Math.PI / 2, '#f0a03c'); k.pane(.9, .9, 0, 7, 6.82, 0, '#ffe9b0'); k.box(1.1, 2, .1, '#7a4a30', 0, -.1, 6.83); }); }
  for (const [x, z, s, ry] of [[172, -52, 1.1, .8], [-218, 84, 1, .6]]) k.at(x, height(x, z) - .2, z, ry, () => { k.cyl(1.7, 2.7, 7, '#fffaf0', 0, 0, 0, 8); k.cyl(2.9, 2.9, .3, '#b67a48', 0, 2.4, 0, 8); k.cone(2.1, 2, '#c8573f', 0, 7, 0, 8); k.box(.5, .5, 1.6, '#7a4a30', 0, 7, 1.9); k.pane(.6, .8, 0, 4.4, 2.18); k.box(1, 1.8, .2, '#7a4a30', 0, 0, 2.66); for (let i = 0; i < 4; i++) { const a = i * Math.PI / 2 + .5; k.put(k.solids, geo('unit', () => 0), '#7a4a30', Math.sin(a) * -2.5, 7.25 + Math.cos(a) * 2.5, 2.6, .16, 5, .12, 0, 0, a); k.put(k.solids, geo('unit', () => 0), '#fff3d8', Math.sin(a) * -2.9 + Math.cos(a) * .45, 7.25 + Math.cos(a) * 2.9 + Math.sin(a) * .45, 2.6, .8, 3.8, .06, 0, 0, a); } }, s);
  for (const [x, z, ry] of [[160, 6, .1], [-176, 62, .5], [20, -140, 0], [208, -40, 1.2]]) k.at(x, height(x, z), z, ry, () => { k.box(8, 4.6, 5.4, '#c8573f', 0, -.6, 0); k.gable(8.6, 2.6, 6.2, '#8a5a4a', 0, 4, 0); k.box(2.2, 2.8, .12, '#fffaf0', 0, 0, 2.72); k.box(1.8, 2.5, .14, '#a94a3c', 0, 0, 2.74); k.cyl(1.4, 1.4, 6.4, '#d8d6d0', 5.9, -.4, -.6, 10); k.dome(1.4, '#5d6b7e', 5.9, 6, -.6, .8, 10); for (let i = 0; i < 4; i++) k.cyl(.7, .7, 1.1, '#f0cf6a', -6 - (i % 2) * 1.6, 0, -1 + (i >> 1) * 1.7, 8, Math.PI / 2); });
  for (let i = 0; i < 9; i++) { const x = 150 + r() * 34, z = 66 + r() * 7, h = height(x, z); if (h > -1.2 && h < .9 && inland(x, z) > 1) { k.box(.06, 1.9, .06, '#fffaf0', x, h - .1, z); k.cone(1.15, .5, r.pick(['#c8573f', '#f0a03c', '#2f8f8b', '#ee8fa0']), x, h + 1.6, z, 8); k.box(.7, .1, 1.7, r.pick(['#fffaf0', '#8ec9e0', '#f8cf5a']), x + 1.1, h + .1, z, .3); } }
  for (const [x, z, a, c, s] of [[86, 150, .6, '#fffaf0', '#e07b4c'], [150, 138, -.8, '#2f8f8b', '#f8cf5a'], [60, 176, 1.2, '#c8573f', '#8ec9e0'], [-120, 158, .3, '#fffaf0', '#ee8fa0'], [-40, 186, -.5, '#3f7fb5', '#f0a03c'], [-138, 72, .2, '#fffaf0', '#2f8f8b'], [184, 112, .4, '#e07b4c', '#fffaf0']]) boat(k, x, z, a, c, s);
  for (const [x, z, a, c] of [[112, 120, .2, '#3f7fb5'], [117, 128, -.2, '#c8573f'], [104, 117, .1, '#2f8f8b'], [-124, 88, 0, '#e07b4c'], [-150, 4, .3, '#3f7fb5']]) boat(k, x, z, a, c);
  for (const [x, z, c] of [[96, 172, '#d8503c'], [84, 164, '#5f9e52'], [-96, 160, '#f0a03c'], [20, 168, '#d8503c']]) { k.cyl(.8, .9, .7, c, x, SEA_Y - .2, z, 9); k.cyl(.18, .5, 1.6, c, x, SEA_Y + .5, z, 7); k.pane(.3, .3, x, SEA_Y + 2.1, z, 0, '#ffd0a0'); }
}
// Keep the original countryside, harbour and shoreline together outside the
// ring road. The interior always uses the same street and pavement geometry.
export function citySurface({grid,rings}) {
  const k=new Kit, g=new Ground;
  for(const b of grid) {
    blockTop(g,b);
    if(b.edge && b.code==='.') {
      const random=rng((b.c+50)*313+b.r);
      const style=hash(b.c,b.r,97);
      if(style<.22) {
        k.at(b.x,0,b.z,Math.floor(random()*4)*Math.PI/2,random.pick([PARKS.court,PARKS.pond,PARKS.playground,PARKS.garden]));
        continue;
      }
      k.at(b.x,0,b.z,0,()=>{
        if(style<.6) {
          k.box(1.8,.05,19.4,'#eadabb');
          for(const sign of [-1,1]) {
            for(let i=0;i<9;i++) k.at(sign*random.range(2.6,8.3),0,random.range(-8,8),random()*6,
              random.pick([TREES.olive,TREES.pine,TREES.linden]),random.range(.65,1.12));
            k.at(sign*1.6,0,0,-sign*Math.PI/2,bench);
          }
          return;
        }
        k.box(18,.05,1.6,'#eadabb');
        k.box(1.6,.05,18,'#eadabb');
        for(const x of [-6,-3,3,6]) for(const z of [-6,-3,3,6]){
          if(random()<.22) continue;
          const h=1.5+random()*2;
          k.cyl(.12,.2,h,'#785339',x,0,z,6);
          k.ball(1.3,random.pick(['#43865a','#a3bd55','#86ab51','#db9755']),x,h,z,1,1.5,1,7);
        }
      });
    }
  }
  streets(g,N+2*rings);
  g.into(k);
  return meshes(k);
}

export function land() {
  const o = new T.Group, k = new Kit, g = new Ground; o.name = 'land';
  margins(g, k); const { xs, zs } = terrain(g); countryRoads(g); g.into(k); landmarks(k, g); o.add(...meshes(k, { lit: true }).children);
  const r = rng(12), fir = [], wood = [], bush = [];
  for (let n = 0; n < 9000 && fir.length + wood.length < 1080; n++) { const x = r.range(-245, 245), z = r.range(-245, 135), s = inland(x, z), d = dCity(x, z), q = noise(x * .035, z * .035, 14); if (s < 9 || d < 7 || q < .5 || farm(x, z) > .25 || Math.abs(x - 117.1) < 9 && z > -178 || roadDist(x, z) < 5) continue; const y = height(x, z); if (y > 29) continue; const f = r.range(.75, 1.4), v = r.range(.8, 1.18); (noise(x * .05, z * .05, 15) + (y > 9 ? .3 : 0) > .55 ? fir : wood).push({ x, y: y - .5, z, ry: r() * 6, s: f, c: [v * r.range(.92, 1.12), v, v * .95] }); }
  // hedges between the fields, tufts on the verges
  for (let i = 0; i < xs.length; i++) for (let j = 0; j < zs.length; j++) { const fi = Math.floor(i / 5), x = xs[i], z = zs[j]; if (i % 5 && (j + (fi % 2) * 2) % 4) continue; if (farm(x, z) < .93 || roadDist(x, z) < 6 || inland(x, z) < 13 || dCity(x, z) < 5 || r() < .38) continue; const v = r.range(.8, 1.1); bush.push({ x: x + r.range(-1, 1) * (i % 5 ? 1 : .2), y: height(x, z) - .1, z: z + r.range(-1, 1) * (i % 5 ? .2 : 1), ry: r() * 6, s: r.range(.7, 1.15), c: [v, v, v] }); }
  o.add(...many(FOREST.fir, fir).children, ...many(FOREST.wood, wood).children, ...many(FOREST.bush, bush).children);
  return o;
}

/* ═════════ PARKS ═════════ */
const FLOWERS = ['#e5566d', '#f8cf5a', '#f49ab0', '#b48ad8', '#fff6e4', '#f0813c'];
const bench = k => { for (const z of [-.16, .04, .24]) k.box(1.7, .08, .16, '#c98a52', 0, .42, z); for (const y of [.62, .84]) k.box(1.7, .15, .07, '#c98a52', 0, y, -.3); for (const s of [-.7, .7]) k.box(.1, .95, .5, '#35525e', s, 0, -.06); };
const bed = (k, x, z, w, d, seed, ry = 0) => k.at(x, 0, z, ry, () => { const r = rng(seed); k.box(w, .28, d, '#efe7d8'); k.box(w - .24, .32, d - .24, '#5f9e52'); const c = [r.pick(FLOWERS), r.pick(FLOWERS)]; const nx = Math.max(1, Math.round(w / .55)), nz = Math.max(1, Math.round(d / .55)); for (let i = 0; i < nx; i++) for (let j = 0; j < nz; j++) blob(k, .2, c[(i + j) % 2], (i + .5 - nx / 2) * (w - .3) / nx, .26, (j + .5 - nz / 2) * (d - .3) / nz, .8, 0, i + j, .85); });
const folk = (k, x, z, ry, c, y = 0, sit = false) => k.at(x, y, z, ry, () => { if (!sit) k.box(.34, .6, .24, '#39474f'); else k.box(.34, .2, .6, '#39474f', 0, .5, .2); const b = sit ? .5 : .58; k.cyl(.17, .25, .55, c, 0, b, 0, 6); k.ball(.18, '#e8b48c', 0, b + .52, 0, 1, 1, 1, 6); k.box(.32, .14, .32, '#5a3a2a', 0, b + .78, -.03); });
const wateris = '#6cc3d8';
const PARKS = {
  fountain(k) {
    disc(k, 8.7, .1, '#e8c79a', 0, 0, 32); disc(k, 7, .15, '#f4e3c0', 0, 0, 32); disc(k, 5.2, .2, '#dd9a6e', 0, 0, 32); for (const a of [0, 1, 2, 3]) k.at(0, 0, 0, a * Math.PI / 2, () => k.box(2.6, .1, 2, '#e8c79a', 0, 0, 8.7));
    for (let i = 0; i < 16; i++) { const a = i * Math.PI / 8; k.box(.34, .06, 1.7, '#c97c54', Math.sin(a) * 6.1, .13, Math.cos(a) * 6.1, a); }
    k.cyl(3.7, 3.9, .75, '#efe7d8', 0, .1, 0, 20); k.cyl(3.35, 3.35, .06, wateris, 0, .83, 0, 20); k.cyl(3.0, 3.0, .04, '#9ddcea', 0, .89, 0, 20); k.cyl(2.7, 2.7, .04, wateris, 0, .92, 0, 20);
    k.cyl(.5, .8, 1.5, '#efe7d8', 0, .5, 0, 10); k.cyl(1.9, .7, .5, '#e3d8c4', 0, 1.9, 0, 14); k.cyl(1.7, 1.7, .06, '#9ddcea', 0, 2.38, 0, 14); k.cyl(.3, .45, 1.1, '#efe7d8', 0, 2.3, 0, 8); k.cyl(1, .35, .35, '#e3d8c4', 0, 3.3, 0, 12); k.cyl(.85, .85, .06, '#c8eef4', 0, 3.63, 0, 12); spire(k, .4, 1.7, '#e4f8fb', 0, 3.6, 0, 6);
    for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4 + .2; k.rod([Math.sin(a) * 1.75, 2.35, Math.cos(a) * 1.75], [Math.sin(a) * 2.25, .95, Math.cos(a) * 2.25], .07, '#d4f2f7'); blob(k, .22, '#f2fdff', Math.sin(a) * 2.3, .85, Math.cos(a) * 2.3, .6, 0, i); }
    for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4 + Math.PI / 8; k.at(Math.sin(a) * 7.7, .1, Math.cos(a) * 7.7, a + Math.PI, bench); }
    for (const [x, z] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) { bed(k, x * 7.9, z * 7.9, 2.4, 2.4, x + z * 3 + 9); plant(k, 'blossom', x * 7.9, z * 7.9, 1.15, .2); }
    folk(k, 5.6, 2, 1, '#e07b4c', .2); folk(k, 5.2, 2.9, 2.4, '#2f8f8b', .2); folk(k, -4.6, -4.2, 4, '#f8cf5a', .2); folk(k, 1.2, 6.2, 0, '#c94f6d', .15);
    k.at(-5.6, .15, 4.6, .8, () => { k.box(1.5, .8, .9, '#fffaf0', 0, .35, 0); k.box(1.56, .2, .96, '#ee8fa0', 0, .6, 0); for (const s of [-.5, .5]) k.cyl(.3, .3, .08, '#35525e', s, .05, .5, 8, Math.PI / 2); k.box(.07, 1.5, .07, '#b67a48', 0, 1.1, 0); k.cone(1.15, .5, '#ee8fa0', 0, 2.3, 0, 8); });
  },
  pond(k) {
    const R = a => 6.1 + 1.1 * Math.sin(a * 2 + .6) + .6 * Math.sin(a * 3), g = new Ground, n = 30, P = (i, o, y) => { const a = i / n * Math.PI * 2, q = R(a) + o; return [Math.cos(a) * q * 1.08, y, Math.sin(a) * q * .92]; };
    for (let i = 0; i < n; i++) { g.tri([0, .12, 0], P(i + 1, -1.3, .12), P(i, -1.3, .12), '#4fa9c4'); g.quad(P(i, -1.3, .12), P(i + 1, -1.3, .12), P(i + 1, 0, .12), P(i, 0, .12), '#7fd0dc'); g.quad(P(i, 0, .24), P(i + 1, 0, .24), P(i + 1, .4, .24), P(i, .4, .24), i % 2 ? '#d8cdb9' : '#c5b9a4'); g.quad(P(i, 0, 0), P(i + 1, 0, 0), P(i + 1, 0, .24), P(i, 0, .24), '#a89c89'); g.quad(P(i, .4, .24), P(i + 1, .4, .24), P(i + 1, .4, 0), P(i, .4, 0), '#a89c89');
      g.quad(P(i, .9, .06), P(i + 1, .9, .06), P(i + 1, 1.9, .06), P(i, 1.9, .06), i % 2 ? '#ecd5a4' : '#e6cc97'); } const t = new Kit; g.into(t); t.solids[0].applyMatrix4(k.m); k.solids.push(t.solids[0]);
    const row = (x, z, ry, c) => k.at(x, .1, z, ry, () => { k.box(.85, .34, 1.7, c); k.box(.64, .04, 1.5, '#e8c990', 0, .34, 0); k.pyramid(.85, .8, .34, c, 0, .0, 0); k.put(k.solids, geo('bow', () => { const s = new T.ConeGeometry(1, 1, 4, 1); s.rotateY(Math.PI / 4); s.rotateX(Math.PI / 2); return s; }), c, 0, .17, 1.2, .6, .24, .7); k.box(.9, .06, .22, '#b67a48', 0, .36, -.2); });
    row(-2.4, -1.6, .7, '#c8573f'); row(1.7, .9, -.9, '#2f8f8b'); row(3.9, -1.7, .1, '#f0a03c'); folk(k, -2.5, -1.8, .7, '#f8cf5a', .1, true); folk(k, 1.8, .9, -.9, '#ee8fa0', .1, true);
    k.at(-1.2, .1, 2.4, 1.2, () => { blob(k, .5, '#fffdf6', 0, 0, 0, .6, 0, 1); k.box(.13, .75, .13, '#fffdf6', 0, .3, .42); k.box(.2, .2, .34, '#fffdf6', 0, .95, .5); k.box(.1, .08, .2, '#f0813c', 0, .98, .74); });
    k.at(6.4, 0, 3.3, -1.1, () => { k.box(1.4, .14, 3.4, '#c08a58', 0, .3, -1.7); for (const z of [-3, -1]) for (const s of [-.6, .6]) k.cyl(.09, .09, .9, '#7a4a30', s, 0, z, 6); });
    k.at(7.2, 0, 6.8, -.7, () => { k.box(3, 2, 2.4, '#fffaf0', 0, 0, 0); for (let i = 0; i < 5; i++) k.box(.3, 2.02, 2.44, '#2f8f8b', -1.3 + i * .65, 0, 0); k.gable(3.5, 1.2, 3, '#c8573f', 0, 2, 0); k.pane(1, .8, 0, .8, 1.24, 0, '#ffe9b0'); k.box(1.4, .1, .5, '#b67a48', 0, .75, 1.4); });
    for (let i = 0; i < 9; i++) { const a = 2.2 + i * .13; k.cyl(.34, .34, .04, i % 3 ? '#5f9e52' : '#79b85c', Math.cos(a) * (4.1 + (i % 3) * .7), .12, Math.sin(a) * (3.4 + (i % 3) * .6), 7); if (i % 4 === 1) blob(k, .15, '#f49ab0', Math.cos(a) * (4.1 + (i % 3) * .7), .16, Math.sin(a) * (3.4 + (i % 3) * .6), .7, 0, i); }
    for (let i = 0; i < 12; i++) { const a = 3.8 + i * .06; k.box(.05, .8 + (i % 3) * .25, .05, '#6f9a45', Math.cos(a) * (5.6 + (i % 2) * .4), .1, Math.sin(a) * (4.7 + (i % 2) * .4), 0, 0, (i % 3 - 1) * .12); }
    for (const [t, x, z, s] of [['linden', -8.4, -8, 1.5], ['olive', -8.6, 7.8, 1.5], ['pine', -5.4, -8.8, 1.3], ['pine', -8.9, -4.6, 1.1], ['linden', 8.5, -8.6, 1.4], ['blossom', 3, -8.7, 1.1], ['linden', -4, 8.7, 1.2], ['poplar', 8.8, -4.6, 1.1], ['poplar', 8.9, -2.8, .95]]) plant(k, t, x, z, s);
    k.at(0, 0, 8.6, 0, bench); k.at(-8.9, 0, 1.6, Math.PI / 2, bench); folk(k, 3.6, 7.9, 3, '#7b4b7f');
  },
  playground(k) {
    const spot = (x, z, r, c, s = 1) => { k.put(k.solids, geo('unitcyl', () => new T.CylinderGeometry(1, 1, 1, 18)), c, x, .05, z, r * s, .1, r); };
    spot(-3.8, -3.6, 5, '#e98a5c'); k.box(1.8, .08, 19, '#ecd5a4', 7.6, 0, 0); spot(3.4, 3.8, 4.4, '#58b0a8'); spot(-4.6, 5.2, 3.6, '#f3c95c'); spot(3.7, -5, 3.5, '#7fb2dc');
    k.at(-4.4, .1, -4, .35, () => { for (const [x, z, h] of [[0, 0, 2.2], [3, 0, 1.5]]) { for (const a of [-.8, .8]) for (const b of [-.8, .8]) k.box(.16, h + 1.7, .16, '#3f7fb5', x + a, 0, z + b); k.box(1.8, .14, 1.8, '#c98a52', x, h, z); k.pyramid(2.4, 1.1, 2.4, x ? '#f8cf5a' : '#c94f6d', x, h + 1.6, z); for (const b of [-.85, .85]) k.box(1.6, .5, .08, x ? '#5f9e52' : '#f0a03c', x, h + .3, z + b); }
      k.box(1.5, .1, .7, '#c98a52', 1.5, 1.9, 0, 0, 0, -.45); k.put(k.solids, geo('unit', () => new T.BoxGeometry), '#f8cf5a', 0, 1.2, 2.55, 1, .1, 4, .6); for (const s of [-.5, .5]) k.put(k.solids, geo('unit', () => 0), '#f0a03c', s, 1.34, 2.55, .09, .3, 4, .6); for (let i = 0; i < 6; i++) k.box(.1, .1, .9, '#fffaf0', 4.1 + (5 - i) * .1, .25 + i * .24, 0); k.box(.08, 1.7, .08, '#fffaf0', 4.35, 0, .45, 0, 0, .33); k.box(.08, 1.7, .08, '#fffaf0', 4.35, 0, -.45, 0, 0, .33); });
    k.at(3.6, .1, -5, .1, () => { for (const x of [-2.2, 0, 2.2]) for (const s of [-1, 1]) k.rod([x, 0, s * .9], [x, 2.6, 0], .08, '#c8573f'); k.rod([-2.3, 2.6, 0], [2.3, 2.6, 0], .09, '#c8573f'); for (const [x, a] of [[-1.5, .5], [-.7, -.3], [.7, .15], [1.5, -.55]]) { const z = Math.sin(a) * 1.9, y = 2.6 - Math.cos(a) * 1.9; for (const s of [-.2, .2]) k.rod([x + s, 2.6, 0], [x + s, y, z], .025, '#fffaf0'); k.box(.5, .07, .28, '#f8cf5a', x, y - .05, z); } folk(k, -1.5, .9, 0, '#2f8f8b', .55, true); });
    k.at(3.4, .1, 3.8, 0, () => { k.cyl(1.5, 1.5, .18, '#f8cf5a', 0, .22, 0, 14); k.cyl(1.1, 1.1, .04, '#ee8fa0', 0, .4, 0, 14); k.cyl(.12, .12, 1, '#35525e', 0, 0, 0, 8); for (let i = 0; i < 4; i++) { const a = i * Math.PI / 2; k.rod([Math.cos(a) * 1.3, .4, Math.sin(a) * 1.3], [0, 1, 0], .06, '#c8573f'); } });
    k.at(5.2, .1, 6.4, .5, () => { k.box(.4, .5, .4, '#35525e'); k.box(3.4, .12, .4, '#3f7fb5', 0, .5, 0, 0, 0, .16); for (const s of [-1.4, 1.4]) k.box(.08, .4, .4, '#fffaf0', s, .62 + s * .16, 0); });
    k.at(-4.8, .1, 5.4, 0, () => { for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4; k.box(1.9, .34, .26, '#b67a48', Math.sin(a) * 2.3, 0, Math.cos(a) * 2.3, a); } k.cyl(2.25, 2.25, .2, '#f4dfa6', 0, 0, 0, 8); k.cone(.7, .5, '#ecd08c', .7, .2, -.5, 7); k.cyl(.2, .26, .3, '#c8573f', -.6, .2, .6, 7); k.box(.5, .4, .5, '#ecd08c', -.7, .2, -.6, .4); folk(k, .2, .9, 1, '#c94f6d', -.25, true); });
    for (const [x, z, c] of [[1, 1.2, '#c94f6d'], [6, 1.4, '#5f9e52'], [-.6, 7.6, '#e07b4c']]) k.at(x, .06, z, x, () => { k.cyl(.12, .16, .4, '#35525e', 0, 0, 0, 6); k.box(.3, .4, 1, c, 0, .4, 0); k.box(.26, .4, .3, c, 0, .75, .4); });
    for (let i = 0; i < 20; i++) { const u = -9.4 + i * .98; if (Math.abs(u - 7.6) > 1.1) { k.box(.72, .7, .1, ['#c8573f', '#f8cf5a', '#3f7fb5', '#5f9e52'][i % 4], u, .1, -9.45); k.box(.72, .7, .1, ['#c8573f', '#f8cf5a', '#3f7fb5', '#5f9e52'][i % 4], u, .1, 9.45); } k.box(.1, .7, .72, ['#f8cf5a', '#5f9e52', '#c8573f', '#3f7fb5'][i % 4], -9.45, .1, u); }
    for (const [t, x, z, s] of [['maple', -8.2, -8.4, 1.3], ['linden', -8.4, .8, 1.25], ['maple', -8.3, 8.4, 1.15], ['linden', 0, -8.5, 1.1], ['blossom', .8, 8.4, 1]]) plant(k, t, x, z, s); k.at(8.9, 0, -2, -Math.PI / 2, bench); k.at(8.9, 0, 3.4, -Math.PI / 2, bench); folk(k, 7.4, 4.6, 4.5, '#f0a03c'); folk(k, 7.5, -3, 4.8, '#3f7fb5');
  },
  bandstand(k) {
    disc(k, 5.6, .1, '#f0d9a8', 0, 0, 28); for (let i = 0; i < 4; i++) k.at(0, 0, 0, i * Math.PI / 2 + Math.PI / 4, () => k.box(2, .09, 7.4, '#f0d9a8', 0, 0, 8.2)); 
    k.cyl(3.3, 3.5, .8, '#c8573f', 0, .05, 0, 8); k.cyl(3.45, 3.45, .16, '#fffaf0', 0, .85, 0, 8); k.cyl(3, 3, .04, '#d9a06a', 0, 1.01, 0, 8);
    for (let i = 0; i < 8; i++) { const a = i * Math.PI / 4, x = Math.sin(a) * 2.9, z = Math.cos(a) * 2.9; k.cyl(.1, .12, 2.9, '#fffaf0', x, 1, z, 6); if (i !== 0) k.box(2.2, .1, .08, '#fffaf0', Math.sin(a + .393) * 2.68, 1.75, Math.cos(a + .393) * 2.68, a + .393); if (i && i < 7) for (const q of [-.6, 0, .6]) k.box(.06, .7, .06, '#fffaf0', Math.sin(a + .393) * 2.68 + Math.cos(a + .393) * q, 1.05, Math.cos(a + .393) * 2.68 - Math.sin(a + .393) * q); }
    k.cyl(3.5, 3.5, .22, '#fffaf0', 0, 3.85, 0, 8); k.cyl(1.4, 3.7, 1.3, '#2f8f8b', 0, 4.07, 0, 8); k.cyl(.9, 1.2, .5, '#fffaf0', 0, 5.37, 0, 8); k.cone(1.35, 1.4, '#2f8f8b', 0, 5.87, 0, 8); k.ball(.2, '#f8cf5a', 0, 7.2, 0, 1, 1, 1, 6); for (let i = 0; i < 4; i++) k.pane(.7, .4, Math.sin(i * 1.571) * .95, 5.42, Math.cos(i * 1.571) * .95, i * 1.571, '#ffe9b0');
    k.box(1.6, .5, .5, '#e3d8c4', 0, 0, 3.75); k.box(1.6, .25, .5, '#e3d8c4', 0, 0, 4.2); folk(k, -1, .4, 0, '#2a2f3a', 1.05); folk(k, .2, -.4, 0, '#c94f6d', 1.05); folk(k, 1.2, .5, -.2, '#2a2f3a', 1.05); k.cyl(.45, .45, .6, '#f0a03c', -.1, 1.05, 1.1, 9); 
    for (let row = 0; row < 3; row++) for (let i = -3 - row; i <= 3 + row; i++) { const a = i * (.2 - row * .015), q = 6 + row * 1.15; if (Math.abs(a) < .05) continue; k.at(Math.sin(a) * q, .02, Math.cos(a) * q, a + Math.PI, () => { k.box(.5, .08, .5, '#fffaf0', 0, .42, 0); k.box(.5, .5, .07, '#e07b4c', 0, .5, -.22); k.box(.4, .42, .4, '#35525e'); if (hash(row, i, 4) > .62) folk(k, 0, 0, 0, FLOWERS[(row * 3 + i + 9) % 6], 0, true); }); }
    for (const [x, z] of [[-7.4, 7.6], [7.4, 7.6], [-7.6, -7.6], [7.6, -7.6]]) { k.box(.14, 4.4, .14, '#7a4a30', x, 0, z); const W = [[x, 4.35, z], [x * .8, 3.62, z * .8], [x * .56, 3.5, z * .56], [x * .34, 3.98, z * .34]]; for (let i = 0; i < 3; i++) { k.rod(W[i], W[i + 1], .022, '#39474f'); for (const t of [.25, .75]) k.pane(.2, .2, mix(W[i][0], W[i + 1][0], t), mix(W[i][1], W[i + 1][1], t) - .2, mix(W[i][2], W[i + 1][2], t), i, ['#ffd98a', '#ffb3a0', '#ffe9b0'][i]); } }
    bed(k, -8, 0, 1.6, 5, 4); bed(k, 8, 0, 1.6, 5, 6); bed(k, 0, -8, 5, 1.6, 9); for (const [t, x, z, s] of [['linden', -4.8, -8.4, 1.3], ['linden', 4.8, -8.4, 1.35], ['maple', -8.6, -4.4, 1.15], ['blossom', 8.5, -4.4, 1.15], ['olive', -8.5, 4.6, 1.2], ['olive', 8.5, 4.6, 1.1]]) plant(k, t, x, z, s);
  },
  court(k) {
    k.box(18.8, .06, 18.8, '#d9b98a'); const W = '#fffaf0';
    k.box(8.6, .08, 16.4, '#3d8f8a', -4.7, .03, 0); k.box(6, .08, 13, '#4aa6c9', -4.7, .07, 0);
    for (const s of [-1, 1]) { k.box(.12, .03, 13, W, -4.7 + s * 3, .15, 0); k.box(.12, .03, 13, W, -4.7 + s * 2.3, .15, 0); k.box(6.12, .03, .12, W, -4.7, .15, s * 6.5); k.box(4.6, .03, .12, W, -4.7, .15, s * 3.3); k.cyl(.07, .07, 1.2, '#35525e', -4.7 + s * 3.4, .1, 0, 6); } k.box(.12, .03, 6.6, W, -4.7, .15, 0); k.box(6.8, .1, .06, W, -4.7, 1.1, 0); for (let i = 0; i < 14; i++) k.box(.03, .8, .03, '#e8eef0', -7.9 + i * .49, .3, 0); for (const y of [.45, .75]) k.box(6.8, .03, .03, '#e8eef0', -4.7, y, 0);
    k.box(7.4, .08, 12.4, '#d9683f', 4.9, .03, -1.6); k.box(6.4, .08, 11.4, '#ef9a4f', 4.9, .07, -1.6); for (const s of [-1, 1]) { k.box(2.4, .1, 2.8, '#c8573f', 4.9, .07, -1.6 + s * 4.3); k.box(.1, .03, 11.2, W, 4.9 + s * 3.1, .15, -1.6); k.box(6.3, .03, .1, W, 4.9, .15, -1.6 + s * 5.6); k.box(2.4, .03, .1, W, 4.9, .175, -1.6 + s * 2.9);
      k.at(4.9, .05, -1.6 + s * 6, s > 0 ? Math.PI : 0, () => { k.box(.18, 3.3, .18, '#35525e', 0, 0, -.3); k.box(1.6, 1.1, .1, W, 0, 2.6, .1); k.box(.6, .5, .03, '#c8573f', 0, 2.75, .17); k.ring(.28, .04, '#f0813c', 0, 2.7, .48); }); } k.box(6.3, .03, .1, W, 4.9, .15, -1.6); k.ring(1, .05, W, 4.9, .14, -1.6);
    for (let i = 0; i < 4; i++) k.box(7.4, .42 * (i + 1), .7, i % 2 ? '#5fa7c9' : '#fffaf0', 4.9, 0, 6.3 + i * .7); for (const [x, i, c] of [[2.6, 1, '#f8cf5a'], [4, 2, '#c94f6d'], [4.6, 2, '#5f9e52'], [6.6, 0, '#7b4b7f'], [7.4, 3, '#e07b4c'], [3, 3, '#3f7fb5']]) folk(k, x, 6.3 + i * .7, Math.PI, c, .42 * (i + 1) - .45, true);
    for (let i = 0; i < 9; i++) { const u = -9.2 + i * 2.3; for (const [x, z] of [[u, -9.3], [-9.3, u]]) k.box(.1, 2.7, .1, '#5f9e52', x, 0, z); } for (const y of [.9, 1.8, 2.65]) { k.box(18.5, .05, .05, '#7fb86a', 0, y, -9.3); k.box(.05, .05, 18.5, '#7fb86a', -9.3, y, 0); }
    for (const [x, z] of [[-9.1, -9.1], [9.1, -9.1], [-9.1, 9.1], [.1, -9.1]]) { k.cyl(.1, .16, 7, '#5d6b7e', x, 0, z, 6); k.at(x, 6.9, z, Math.atan2(-x, -z), () => { k.box(1.5, .7, .25, '#39474f'); for (const s of [-.4, .4]) k.pane(.6, .5, s, .1, .15, 0, '#fff0c4'); }); }
    folk(k, -5.6, -5.6, 0, '#fffaf0', .1); folk(k, -3.9, 5.4, 3.1, '#c94f6d', .1); folk(k, 4.4, -4.2, .4, '#3f7fb5', .1); folk(k, 5.8, -2.8, 3, '#f8cf5a', .1); folk(k, 3.6, .4, 3, '#3f7fb5', .1); k.ball(.18, '#f0813c', 4.6, 1.8, -3.6, 1, 1, 1, 6); k.at(.2, .06, 4, Math.PI / 2, bench); k.at(.2, .06, -4, Math.PI / 2, bench); plant(k, 'linden', .2, 8.2, 1.2);
  },
  garden(k) {
    k.box(18.9, .06, 18.9, '#f0dcb0'); const hg = '#4a8f50', hd = '#3f8049';
    for (const [sx, sz, c1, c2] of [[-1, -1, 0, 1], [1, -1, 2, 3], [-1, 1, 3, 5], [1, 1, 1, 0]]) k.at(sx * 5.1, .05, sz * 5.1, 0, () => {
      k.box(7.4, .1, 7.4, '#86ba5c'); for (const s of [-1, 1]) { k.box(7.6, .7, .6, hg, 0, 0, s * 3.6); k.box(.6, .7, 6.6, hg, s * 3.6, 0, 0); } k.box(4.6, .5, .4, hd, 0, .05, 0, Math.PI / 4); k.box(4.6, .5, .4, hd, 0, .05, 0, -Math.PI / 4);
      for (let q = 0; q < 4; q++) k.at(0, .1, 0, q * Math.PI / 2, () => { for (const [x, z] of [[0, 1.2], [-.6, 1.9], [0, 1.9], [.6, 1.9], [-1.1, 2.6], [-.4, 2.6], [.4, 2.6], [1.1, 2.6]]) blob(k, .3, FLOWERS[q % 2 ? c1 : c2], x, 0, z, .8, 0, x * 9 | 0, .85); });
      for (const a of [-1, 1]) for (const b of [-1, 1]) { k.box(.85, .9, .85, hd, a * 3.6, 0, b * 3.6); a * b > 0 ? spire(k, .5, 1.6, hg, a * 3.6, .85, b * 3.6, 8) : blob(k, .48, hg, a * 3.6, .8, b * 3.6, 1, 1, 1); } k.cyl(.55, .4, .5, '#e07b4c', 0, .05, 0, 9); plant(k, 'olive', 0, 0, .7, .45); });
    k.cyl(1.9, 2, .3, '#efe7d8', 0, .05, 0, 16); k.cyl(1.4, 1.4, .3, '#e3d8c4', 0, .35, 0, 16); k.box(1, .9, 1, '#efe7d8', 0, .6, 0); k.pyramid(.75, 4.4, .75, '#f4d9a6', 0, 1.5, 0, 0, .5); k.pyramid(.5, .6, .5, '#f0a03c', 0, 5.9, 0);
    for (const [x, z, ry] of [[0, 8.6, 0], [0, -8.6, 0], [8.6, 0, Math.PI / 2], [-8.6, 0, Math.PI / 2]]) k.at(x, .05, z, ry, () => { for (const s of [-.95, .95]) { k.box(.16, 2.5, .16, W2, s, 0, -.35); k.box(.16, 2.5, .16, W2, s, 0, .35); blob(k, .36, '#f49ab0', s, 1.4, 0, 1.5, 0, 2); } for (let i = 0; i < 5; i++) k.box(.1, .12, 1.1, W2, -1 + i * .5, 2.5, 0); blob(k, .4, '#ee8fa0', -.3, 2.45, 0, .6, 0, 1); blob(k, .3, '#f9c4cf', .5, 2.5, .1, .6, 0, 3); });
    for (const [x, z, ry] of [[1.1, 4.9, -Math.PI / 2], [-1.1, -4.9, Math.PI / 2], [4.9, -1.1, 0], [-4.9, 1.1, Math.PI]]) k.at(x, .06, z, ry, bench, .8); folk(k, .5, 3.2, .4, '#7b4b7f', .06); folk(k, -.4, 6.6, 3, '#f0a03c', .06); folk(k, 3, .3, 1.6, '#c94f6d', .06);
  },
};
const W2 = '#fffaf0';
const PARK_AT = { '5,1': 'court', '2,3': 'garden', '4,4': 'fountain', '7,5': 'pond', '3,6': 'playground', '2,7': 'bandstand' };
export function parks() { const k = new Kit; for (const b of blocks) { const p = PARK_AT[b.c + ',' + b.r]; if (b.code === '.' && p) k.at(b.x, 0, b.z, 0, PARKS[p]); } const o = meshes(k, { lit: true }); o.name = 'parks'; return o; }

/* ═════════ CARS ═════════ */
export const CAR_LOOKS = ['hatch', 'taxi', 'van', 'bus', 'bike', 'pickup', 'coupe', 'estate', 'truck'];
const WIN = '#2e4a5e';
export function car(k, seed, look) {
  const r = rng(seed + 17), kind = look || r.pick(['hatch', 'hatch', 'estate', 'taxi', 'van', 'coupe', 'pickup', 'hatch', 'bus', 'truck', 'bike', 'estate']), c = r.pick(['#d8503c', '#f0a03c', '#2f8f8b', '#3f7fb5', '#fffaf0', '#f8cf5a', '#7fb2dc', '#5f9e52', '#c94f6d', '#e9dcc4', '#4f7396']), dk = '#2a2f3a';
  const wheels = (w, zs, R = .34, t = .24) => { for (const z of zs) for (const s of [-1, 1]) k.cyl(R, R, t, dk, s * w, R * (kind === 'bus' ? .866 : .99) - t / 2, z, kind === 'bus' ? 6 : 7, 0, 0, Math.PI / 2); };
  const lights = (w, y, z0, z1) => { for (const s of [-1, 1]) k.pane(.34, .2, s * w, y, z1, 0, '#fff3cf'); k.box(w * 2 + .34, .14, .06, '#c8322f', 0, y + .02, z0); };
  const cab = (w, h, d, y, z, roof, top = .78) => { k.pyramid(w, h, d, WIN, 0, y, z, 0, top); k.box(w * top + .06, .1, d * top + .06, roof, 0, y + h - .02, z); };
  if (kind === 'hatch') { k.box(1.62, .52, 3.2, c, 0, .3, 0); k.box(1.66, .16, 3.32, tone(c, .6), 0, .24, 0); k.box(1.5, .1, .9, tone(c, 1.12), 0, .82, 1.1); cab(1.54, .62, 2.1, .8, -.45, c); wheels(.72, [-1.02, 1.04]); lights(.56, .5, -1.62, 1.62); }
  else if (kind === 'taxi') { k.box(1.66, .52, 4, '#f8c93e', 0, .32, 0); k.box(1.7, .16, 4.1, dk, 0, .24, 0); k.box(1.7, .12, 3, '#fffaf0', 0, .6, 0); cab(1.56, .62, 2.3, .84, -.2, '#f8c93e'); k.box(.7, .2, .3, '#fffaf0', 0, 1.54, -.2); wheels(.74, [-1.25, 1.28]); lights(.58, .52, -2.02, 2.02); }
  else if (kind === 'estate') { k.box(1.66, .54, 4, c, 0, .32, 0); k.box(1.7, .16, 4.08, tone(c, .6), 0, .24, 0); cab(1.58, .6, 2.9, .86, -.45, c, .86); k.box(.1, .1, 2.2, '#e8e2d4', -.55, 1.54, -.45); k.box(.1, .1, 2.2, '#e8e2d4', .55, 1.54, -.45); k.box(.7, .22, 1.2, r.pick(['#b67a48', '#c8573f', '#35525e']), 0, 1.56, -.5); wheels(.74, [-1.25, 1.25]); lights(.58, .54, -2.02, 2.02); }
  else if (kind === 'coupe') { k.box(1.64, .4, 3.8, c, 0, .28, 0); k.box(1.68, .14, 3.9, dk, 0, .2, 0); k.box(.34, .03, 3.7, '#fffaf0', 0, .68, 0); cab(1.46, .48, 1.9, .67, -.3, c, .7); k.box(1.5, .08, .3, dk, 0, .86, -1.75); for (const s of [-.5, .5]) k.box(.08, .2, .1, dk, s, .68, -1.75); wheels(.72, [-1.2, 1.2], .33, .28); lights(.56, .4, -1.92, 1.92); }
  else if (kind === 'pickup') { k.box(1.7, .5, 4.1, c, 0, .4, 0); k.box(1.74, .16, 4.18, dk, 0, .32, 0); cab(1.58, .66, 1.5, .9, .35, c, .84); for (const s of [-1, 1]) k.box(.12, .32, 1.7, c, s * .78, .9, -1.2); k.box(1.66, .32, .12, c, 0, .9, -2); k.box(.7, .5, .7, '#b67a48', -.3, .9, -1.3); wheels(.76, [-1.3, 1.3], .4, .28); lights(.6, .6, -2.06, 2.06); }
  else if (kind === 'van') { const b = r.pick(['#fffaf0', '#f0a03c', '#7fb2dc', '#f6ead3']), a = r.pick(['#c8573f', '#2f8f8b', '#3f7fb5']); k.box(1.76, 1.5, 2.9, b, 0, .36, -.6); k.box(1.72, .8, 1.2, b, 0, .36, 1.42); k.box(1.8, .3, 2.7, a, 0, .85, -.6); k.pyramid(1.7, .72, 1.5, WIN, 0, 1.14, 1.2, 0, .8); k.box(1.4, .08, .9, b, 0, 1.84, 1.05); k.box(1.8, .16, 4.1, dk, 0, .26, 0); k.box(1, .16, 1, a, 0, 1.86, -.8); wheels(.78, [-1.25, 1.3], .37); lights(.6, .56, -2.07, 2.04); }
  else if (kind === 'truck') { k.box(1.8, 1.7, 2.6, c, 0, .7, -.72); for (const z of [-1.6, -.72, .16]) k.box(1.86, 1.6, .1, tone(c, .8), 0, .75, z); k.box(1.7, 1.1, 1.2, '#fffaf0', 0, .5, 1.42); k.pyramid(1.64, .66, 1.16, WIN, 0, 1.3, 1.42, 0, .86); k.box(1.46, .1, 1, '#fffaf0', 0, 1.95, 1.4); k.box(1.5, .22, 4.1, dk, 0, .42, 0); wheels(.76, [-1.3, 1.3], .42, .3); lights(.6, .62, -2.06, 2.04); }
  else if (kind === 'bus') { const b = r.pick(['#d8503c', '#2f8f8b', '#f0a03c']); k.box(2, 1.1, 6.9, b, 0, .4, 0); k.box(1.9, .8, 6.8, WIN, 0, 1.5, 0); k.box(2, .3, 6.9, '#fffaf0', 0, 2.3, 0); k.box(1.2, .22, 2, '#d8d6d0', 0, 2.6, -1.2); k.box(2.05, .14, 6.8, '#fffaf0', 0, 1.05, 0); for (const s of [-1, 1]) { k.pane(6.2, .62, s * .94, 1.58, -.1, Math.PI / 2, '#ffe3a0'); } for (const z of [-1.7, 0, 1.7]) k.box(2.02, .82, .16, b, 0, 1.5, z); wheels(.88, [-2.2, 2.3], .44, .26); lights(.7, .6, -3.45, 3.45); }
  else { const y = .34; for (const z of [-.58, .58]) { k.cyl(.36, .36, .06, dk, 0, .33, z, 8, 0, 0, Math.PI / 2); k.cyl(.27, .27, .08, '#e9dcc4', 0, .32, z, 5, 0, 0, Math.PI / 2); } k.box(.07, .07, .95, c, 0, .72, .06); k.box(.07, .6, .07, c, 0, .3, -.12, 0, -.2); k.box(.07, .75, .07, c, 0, .34, .52, 0, -.15); k.box(.55, .06, .06, dk, 0, 1.02, .42); k.box(.3, .5, .4, '#39474f', 0, .62, -.08); k.box(.36, .62, .26, r.pick(['#f0a03c', '#c94f6d', '#2f8f8b', '#3f7fb5']), 0, 1.02, -.12, 0, .25); k.box(.12, .1, .5, '#e8b48c', .2, 1.24, .2, 0, .4); k.box(.12, .1, .5, '#e8b48c', -.2, 1.24, .2, 0, .4); k.ball(.18, '#e8b48c', 0, 1.6, .06, 1, 1, 1, 5); k.cyl(.1, .2, .16, r.pick(['#d8503c', '#f8cf5a', '#fffaf0']), 0, 1.82, .05, 6); k.pane(.14, .12, 0, .84, .64, 0, '#fff3cf'); }
  return k;
}

/* ═════════ STREET LIFE ═════════ */
export function streetLife(grid=blocks,rings=0,outer=false) {
  const LAMPS=lamps(grid,rings,outer);
  const o = new T.Group, k = new Kit, r = rng(33), spots = Object.fromEntries(Object.keys(TREES).map(n => [n, []])), benches = [], bins = [], hydrants = [], bollards = [], taken = [...LAMPS];
  o.name = 'streetLife';
  const free = (x, z, d) => { for (const t of taken) if (Math.hypot(t.x - x, t.z - z) < d) return false; taken.push({ x, z }); return true; };
  // each district has its own street tree, with strays
  const own = { P: 'linden', O: 'poplar', L: 'maple', G: 'olive', H: 'blossom', A: 'linden', X: 'blossom', E: 'poplar', B: 'pine', R: 'maple', M: 'olive', T: 'pine', I: 'poplar', '.': 'linden' }, all = Object.keys(TREES).filter(n => n !== 'palm');
  const tree = (x, z, kind, s = 1, y = 0, room = 9) => { const v = r.range(.84, 1.14), want = s * r.range(.82, 1.12), fit = Math.min(want, room / wide[kind]); spots[kind].push({ x, y, z, ry: r() * 6.28, s: fit, sy: r.range(.92, 1.14) * Math.sqrt(want / fit), c: [v * r.range(.94, 1.1), v, v * r.range(.9, 1.05)] }); };
  // shelters and kiosks first so that trees keep away from them
  const LOOK = { bus: [[0, 1], [2, 1], [3, 3], [5, 3], [6, 5], [1, 5], [4, 6], [6, 6], [0, 7], [3, 7]] };
  if(!outer) for (const [c, w] of LOOK.bus) { const b = blocks[w * N + c], x = b.x + 10.22, z = b.z + 2.2; free(x, z, 0); free(x, z - 1.3, 0); free(x, z + 1.3, 0); k.at(x, 0, z, Math.PI / 2, () => { k.box(3, .1, .95, '#2f8f8b', 0, 2.3, 0); k.box(3.04, .06, .99, '#fffaf0', 0, 2.24, 0); for (const s of [-1.4, 1.4]) { k.box(.08, 2.3, .08, '#35525e', s, 0, -.36); k.box(.08, 2.3, .08, '#35525e', s, 0, .36); } k.pane(2.7, 1.5, 0, .5, -.38, 0, '#bfe6ea'); k.box(1.9, .08, .34, '#c98a52', 0, .48, -.14); k.box(.08, .48, .3, '#35525e', -.7, 0, -.14); k.box(.08, .48, .3, '#35525e', .7, 0, -.14); k.box(.08, 2.7, .08, '#35525e', 1.9, 0, .3); k.box(.5, .5, .08, '#f0a03c', 1.9, 2.4, .3); }); }
  const kiosk = (x, z, ry, c, i) => { free(x, z, 0); k.at(x, 0, z, ry, () => { k.box(1.9, .8, 1.15, c); k.box(1.8, 1.1, 1.05, '#fffaf0', 0, .8, 0); k.pane(1.4, .8, 0, .95, .54, 0, '#ffe9b0'); k.box(2.1, .08, .4, '#b67a48', 0, .8, .68); k.box(2.1, .16, 1.35, c, 0, 1.9, 0); for (let s = 0; s < 6; s++) k.box(.35, .06, .62, s % 2 ? '#fffaf0' : c, -.875 + s * .35, 1.78, .84, 0, .35); i % 2 ? k.ball(.36, '#f49ab0', 0, 2.06, 0, 1, 1, 1, 7) : k.box(.8, .5, .2, '#f8cf5a', 0, 2.06, 0); }); };
  for (let i = 0; i < 7; i++) kiosk(-84 + i * 28, 107.35, 0, ['#c8573f', '#2f8f8b', '#ee8fa0', '#3f7fb5'][i % 4], i);
  if(outer) {
    kiosk(109.7, 50, -Math.PI / 2, '#c8573f', 0);
    kiosk(109.7, 80, -Math.PI / 2, '#2f8f8b', 1);
  }
  // trees on the pavements; south and east sides are thinned out so that doors stay in view
  const line = OUT - .4, wide = Object.fromEntries(Object.keys(TREES).map(n => { const q = new Kit; TREES[n](q); let m = 0; for (const g of q.solids) { const a = g.attributes.position; for (let i = 0; i < a.count; i++) m = Math.max(m, Math.hypot(a.getX(i), a.getZ(i))); } return [n, m]; })); // canopy radius per species, so that crowns stay off the lots
  if(!outer) for (const b of grid) { const small = SMALL.has(b.code), doors = small ? [-5, 5] : [0], put = (u, side, keep) => { if (r() > keep) return; if (side < 2 && doors.some(d => Math.abs(d - u) < (small ? 2.4 : 4))) return; const [x, z] = side === 0 ? [u, line] : side === 1 ? [u, -line] : side === 2 ? [line, u] : [-line, u]; if (free(b.x + x, b.z + z, 1.7)) tree(b.x + x, b.z + z, r() < .78 ? own[b.code] : r.pick(all), side === 0 || side === 2 ? .85 : 1, 0, line - (small ? 9.72 : 9.52)); };
    for (const u of [-8.6, 0, 8.6]) put(u, 0, small ? .8 : .7); for (const u of [-8.6, -6.2, 0, 6.2, 8.6]) put(u, 1, .75); for (const u of [-8, -2.6, 8]) put(u, 2, .45); for (const u of [-8.4, -5, -1.6, 1.8, 5.2, 8.6]) put(u, 3, .62);
    // small furniture
    for (let s = 0; s < 2; s++) { const u = r.pick([-7.4, -2.4, 2.4, 7.4]), z = s ? -10.05 : 10.05; if (free(b.x + u, b.z + z, 1.5)) benches.push({ x: b.x + u, z: b.z + z, ry: s ? Math.PI : 0, s: .82 }); }
    for (const [u, z] of [[r.range(-9, -8), 10.35], [10.35, r.range(4, 9)], [-10.35, r.range(-9, 9)]]) if (r() < .6 && free(b.x + u, b.z + z, .8)) bins.push({ x: b.x + u, z: b.z + z, ry: r() * 6 });
    if (r() < .62) { const x = b.x + r.pick([9.2, -9.2]), z = b.z + 10.4; if (free(x, z, .6)) hydrants.push({ x, z }); }
    for (const [x, z] of [[1, 1], [1, -1], [-1, 1], [-1, -1]]) for (const a of [.35, 1.22]) bollards.push({ x: b.x + x * (FR + Math.sin(a) * .78), z: b.z + z * (FR + Math.cos(a) * .78) });
  }
  if(outer) {
  // promenade
  for (let x = -106; x < 107; x += 5.2) if (free(x, 107.9, 1.9)) tree(x, 107.9, 'palm', 1.12); for (let x = -100; x < 106; x += 7.3) if (free(x, 108.1, 1.4)) benches.push({ x, z: 108.05, ry: 0, s: .95 }); for (let x = -97; x < 106; x += 14.6) if (free(x, 107, .8)) bins.push({ x, z: 107 });
  // ring road verges
  for (let u = -108; u < 107; u += 4.4) { if (Math.abs(u - NORTH_X) > 4 && r() < .85) tree(u + r.range(-.8, .8), -111, r.pick(['linden', 'poplar', 'pine', 'linden']), 1.15); if (Math.abs(u - BRIDGE_Z) > 5 && r() < .85 && u > -106) tree(-111, u + r.range(-.8, .8), r.pick(['linden', 'maple', 'olive', 'linden']), 1.15); if (Math.abs(u - EAST_Z) > 4 && (u < 40) && r() < .8) tree(110.4, u, r.pick(['pine', 'poplar', 'poplar']), 1.05); if (Math.abs(u - EAST_Z) > 4 && u < 84 && r() < .7) tree(122.9, u, r.pick(['linden', 'maple', 'pine']), 1.2); }
  // parked cars in the lay-bys, a taxi rank by the station, lorries in the yard
  const park = (x, z, ry, look, i) => { const q = new Kit; q.at(x, ROAD_Y, z, ry, () => car(q, i * 7 + 3, look)); k.solids.push(...q.solids, ...q.panes); }, looks = ['hatch', 'estate', 'coupe', 'van', 'pickup', 'hatch', 'taxi', 'truck'];
  let n = 0; for (let i = 0; i < N; i++) for (let s = 0; s < 4; s++) { const u = roadAt(i) + CW + CR + (s + .5) * 19.4 / 4; if (r() < .56) park(u, -107.45, Math.PI / 2 * (r() < .5 ? 1 : -1), looks[n++ % 8], n); if (r() < .56) park(-107.45, u, r() < .5 ? 0 : Math.PI, looks[(n++ + 3) % 8], n); }
  for (const [x, z, a, l] of [[109.6, 91.5, 0, 'truck'], [109.8, 105.5, .1, 'truck'], [172, 74, .4, 'hatch'], [178, 73, .4, 'estate'], [-203, 2, 1.6, 'pickup']]) { const q = new Kit; q.at(x, x > 120 || x < -120 ? height(x, z) + .1 : 0, z, a, () => car(q, n++ * 5, l)); k.solids.push(...q.solids, ...q.panes); }
  }
  o.add(...meshes(k, { lit: true }).children);
  for (const n of Object.keys(TREES)) if(spots[n].length) o.add(...many(TREES[n], spots[n]).children);
  o.add(...many(lampPost, LAMPS).children, ...many(bench, benches).children);
  o.add(...many(q => { q.cyl(.2, .17, .62, '#2f8f8b', 0, .06, 0, 6); q.cyl(.23, .23, .1, '#f8cf5a', 0, .66, 0, 6); }, bins).children, ...many(q => { q.cyl(.12, .15, .42, '#d8503c', 0, 0, 0, 6); q.cyl(.05, .14, .14, '#f0a03c', 0, .42, 0, 6); q.box(.42, .11, .11, '#f0a03c', 0, .22, 0); }, hydrants, { shadow: false }).children, ...many(q => { post(q, .055, .065, .52, '#35525e', 0, 0, 0, 5); q.box(.11, .08, .11, '#fffaf0', 0, .5, 0); }, bollards, { shadow: false }).children);
  return o;
}

/* ═════════ WATER ═════════ */
const shoreSize=448, shoreRadius=300;
export function shoreline() {
  const S = shoreSize, H = shoreRadius, data = new Uint8Array(S * S);
  for (let j = 0; j < S; j++) for (let i = 0; i < S; i++) { const x = -H + (i + .5) * 2 * H / S, z = -H + (j + .5) * 2 * H / S, city = dCity(x, z); let d = city; if (d > 0 && !(x > X0 && x < X1 && z > Z1)) { const s = inland(x, z); d = Math.min(city, s < -14 ? -s : s > 12 ? -4 : Math.max(-4, -s, (SEA_Y - height(x, z)) / .35)); } else if (z > Z1) d = z - Z1; else d = -4; if (z > 95) d = Math.min(d, breakDist(x, z) - 3.4, Math.hypot(x - 109, z - 161) - 6.6); data[j * S + i] = Math.round(Math.max(0, Math.min(1, (d + 4) / 44)) * 255); }
  return data;
}
export function water(data=shoreline()) {
  const H=shoreRadius;
  const tex = new T.DataTexture(data, shoreSize, shoreSize, T.RedFormat); tex.magFilter = tex.minFilter = T.LinearFilter; tex.needsUpdate = true;
  const U = { uShore: { value: tex }, uT: { value: 0 }, uN: { value: 0 }, cA: { value: new T.Color('#7fdccf') }, cB: { value: new T.Color('#3fa9bd') }, cC: { value: new T.Color('#2b7fa6') } };
  const mat = new T.MeshStandardMaterial({ color: '#ffffff', roughness: .4, metalness: 0, envMapIntensity: .5, transparent: true });
  mat.onBeforeCompile = s => { Object.assign(s.uniforms, U);
    s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nvarying vec3 vW;').replace('#include <project_vertex>', '#include <project_vertex>\nvW=transformed;');
    s.fragmentShader = s.fragmentShader.replace('#include <common>', `#include <common>
varying vec3 vW;uniform sampler2D uShore;uniform float uT,uN;uniform vec3 cA,cB,cC;
float h2(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h2(i),h2(i+vec2(1,0)),f.x),mix(h2(i+vec2(0,1)),h2(i+vec2(1,1)),f.x),f.y);}
float wav(vec2 p){return vn(p*.16+vec2(uT*.10,uT*.06))+.55*vn(p*.37+vec2(-uT*.13,uT*.11));}`)
      .replace('#include <color_fragment>', `#include <color_fragment>
vec2 P=vW.xz;float R=length(P);float sd=texture2D(uShore,clamp((P+${H}.)/${2 * H}.,.002,.998)).r*44.-4.;if(max(abs(P.x),abs(P.y))>${H}.)sd=40.;
float px=max(fwidth(P.x),fwidth(P.y)),fine=1.-smoothstep(.5,2.2,px);
float nA=vn(P*.05+uT*.02),nB=vn(P*.55+vec2(uT*.25,-uT*.18));
vec3 wc=mix(cA,cB,smoothstep(0.,10.,sd+nA*3.));wc=mix(wc,cC,smoothstep(8.,38.,sd+nA*12.-4.));
float q=wav(P*vec2(.75,1.25));wc*=.93+.12*q;
float ln=vn(P*vec2(.30,1.9)+vec2(uT*.15,uT*.2)),line=smoothstep(.82,.90+1.5*fwidth(ln),ln)*smoothstep(.42,.8,vn(P*.045-uT*.03));wc=mix(wc,vec3(.80,.95,.96),line*.42*(1.-.5*uN)*(1.-smoothstep(.14,.55,px)));
float edge=smoothstep(1.5,.7,sd+(nB-.5)*1.4);
float ph=sd*.55+uT*.55+nA*5.;float roll=smoothstep(.86,.97,sin(ph)*.5+.5+(nB-.5)*.12)*smoothstep(9.,2.,sd);
float foam=clamp(max(edge,roll*.75),0.,1.);wc=mix(wc,vec3(.97,.99,.97),foam*.9);
wc=mix(wc,wc*vec3(.36,.48,.78),uN);
diffuseColor.rgb=wc;diffuseColor.a*=1.-smoothstep(285.,415.,R);`)
      .replace('#include <normal_fragment_maps>', `#include <normal_fragment_maps>
{vec2 G=vec2(wav(P+vec2(.6,0.))-wav(P-vec2(.6,0.)),wav(P+vec2(0.,.6))-wav(P-vec2(0.,.6)));normal=normalize(normal-(viewMatrix*vec4(G.x,0.,G.y,0.)).xyz*.55*fine);}`)
      .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>
{float dz=P.y-${SHORE}.,wob=(vn(vec2(P.x*.3,P.y*1.1-uT*.9))-.5)*(.7+dz*.05),u=mod(P.x+104.,26.),x2=mod(P.x+wob*2.4+85.2+13.,26.)-13.;float a=u+wob*2.4-8.4,b=u+wob*2.4-17.6,w=1.2+dz*.05;
float st=(exp(-a*a/(w*w))+exp(-b*b/(w*w)))*smoothstep(26.,0.,dz)*step(0.,dz)*step(abs(P.x),103.)+.8*exp(-x2*x2/3.)*smoothstep(44.,34.,dz)*step(4.,dz)*step(-84.,P.x)*step(P.x,58.);
st*=.35+.65*smoothstep(.3,.62,vn(vec2(P.x*.5,P.y*2.1-uT*1.1)));st=min(st,1.)*uN;diffuseColor.rgb*=1.-.85*st;totalEmissiveRadiance+=vec3(1.,.47,.1)*st*.5;}`); };
  const g = new T.CircleGeometry(420, 48); g.rotateX(-Math.PI / 2); g.boundingBox = new T.Box3(new T.Vector3(-250, SEA_Y, -250), new T.Vector3(250, 0, 250)); // the far rim is only haze, keep it out of framing maths
  const mesh = new T.Mesh(g, mat); mesh.position.y = SEA_Y; mesh.receiveShadow = true; mesh.renderOrder = -1; mesh.name = 'water'; mesh.frustumCulled = false;
  return { mesh, update(t, night = 0) { U.uT.value = t; U.uN.value = night; } };
}

/* ═════════ CLOUDS ═════════ */
export function clouds() {
  const group = new T.Group; group.name = 'clouds'; const r = rng(8), list = [], n = 6;
  const HEAP = [[0, 0, 0, 7.4], [-7.6, 0, 1.2, 5.6], [7.8, 0, -.6, 5.8], [-13, 0, -.4, 3.6], [13.4, 0, .8, 3.8], [2.4, 2.6, -3, 6], [-3.4, .2, 4.6, 5], [4.6, .1, 4.4, 4.8]];
  for (let i = 0; i < n; i++) { const S = r.range(.85, 1.3); list.push({ a: i / n * 6.283 + r() * .5, R: r.range(188, 222), y: r.range(60, 76), v: r.range(.0035, .006), ry: r() * 6, puffs: HEAP.map(([x, y, z, s]) => ({ x: (x + r.range(-1, 1)) * S, y: y * S, z: (z + r.range(-1, 1)) * S, s: s * S * r.range(.88, 1.1), ry: r() * 6 })) }); }
  const g = new T.IcosahedronGeometry(1, 1); for (let i = 0, p = g.attributes.position; i < p.count; i++) { if (p.getY(i) < -.25) p.setY(i, -.25); } g.setAttribute('normal', g.attributes.position.clone()); g.normalizeNormals(); // smooth, so they read as soft
  const mat = new T.MeshStandardMaterial({ color: '#ffffff', roughness: 1, emissive: '#cfe0ee', emissiveIntensity: .28 }), m = new T.InstancedMesh(g, mat, n * HEAP.length); m.frustumCulled = false; group.add(m);
  const e = new T.Object3D;
  const update = (t, night = 0, az = .72) => { let i = 0; list.forEach((c, j) => { const a = c.a + t * c.v, near = Math.abs(Math.atan2(Math.sin(a - Math.PI / 2 + az), Math.cos(a - Math.PI / 2 + az))), k = (j % 2 ? 1 - sm(.3, .9, night) : 1 - .25 * night) * sm(1.35, 1.75, near), x = Math.cos(a) * c.R, z = Math.sin(a) * c.R, cs = Math.cos(c.ry), sn = Math.sin(c.ry); for (const p of c.puffs) { e.position.set(x + (p.x * cs + p.z * sn) * k, c.y + p.y * k, z + (p.z * cs - p.x * sn) * k); e.rotation.y = p.ry; e.scale.set(p.s * k + 1e-4, p.s * .62 * k + 1e-4, p.s * k + 1e-4); e.updateMatrix(); m.setMatrixAt(i++, e.matrix); } }); m.instanceMatrix.needsUpdate = true; mat.emissiveIntensity = .28 * (1 - night * .8); mat.color.setRGB(1 - .55 * night, 1 - .5 * night, 1 - .3 * night); };
  update(0, 0); return { group, update };
}

/* ═════════ LAMP GLOW ═════════ */
export function lampGlow(grid=blocks,rings=0,outer=false) {
  const LAMPS=lamps(grid,rings,outer);
  const group = new T.Group; group.name = 'lampGlow'; group.visible = false;
  const g = new T.PlaneGeometry(2, 2); g.rotateX(-Math.PI / 2);
  const mat = new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -8, fog: true, uniforms: T.UniformsUtils.merge([T.UniformsLib.fog, { uN: { value: 0 } }]),
    vertexShader: `varying vec2 vP;\n#include <fog_pars_vertex>\nvoid main(){vP=position.xz;vec4 mvPosition=modelViewMatrix*instanceMatrix*vec4(position,1.);gl_Position=projectionMatrix*mvPosition;\n#include <fog_vertex>\n}`,
    fragmentShader: `uniform float uN;varying vec2 vP;\n#include <common>\n#include <fog_pars_fragment>\nvoid main(){float d=1.-min(1.,length(vP));float a=d*d*(.5+.6*d*d)*uN;\n#ifdef USE_FOG\na*=1.-smoothstep(fogNear,fogFar,vFogDepth);\n#endif\ngl_FragColor=vec4(vec3(1.,.62,.24)*a,1.);}` });
  const m = new T.InstancedMesh(g, mat, LAMPS.length); m.renderOrder = 2; LAMPS.forEach((l, i) => { const s = l.s || 1, R = 4.4 * s; m.setMatrixAt(i, mat4.compose(new T.Vector3(l.x + Math.cos(l.ry) * .8 * s, (l.y || 0) + .06, l.z - Math.sin(l.ry) * .8 * s), quat.identity(), new T.Vector3(R, 1, R))); });
  m.computeBoundingSphere(); group.add(m);
  return { group, setNight(n) { mat.uniforms.uN.value = n; group.visible = n > .02; } };
}

/* ═════════ DEMO ═════════  ?scenery=1 [&only=land,parks,street,water,clouds,glow | cars | trees | park:<name>] [&t=seconds] */
export function demo() {
  const t0 = performance.now(), root = new T.Group, q = new URLSearchParams(typeof location === 'undefined' ? '' : location.search), night = +(q.get('night') || 0), t = +(q.get('t') || 3), only = q.get('only'), has = n => !only || only.split(',').includes(n), o = new T.Group; root.add(o); o.position.set(-(q.get('cx') || 0), 0, -(q.get('cz') || 0)); // cx, cz: look at another spot
  if (only === 'cars') { const k = new Kit; CAR_LOOKS.forEach((l, i) => { for (let v = 0; v < 2; v++) k.at((i - 4) * 3, 0, v * 8, .0, () => { const a = k.solids.length, b = k.panes.length; car(k, i * 3 + v * 40 + 1, l); const n = [...k.solids.slice(a), ...k.panes.slice(b)].reduce((s, g) => s + g.attributes.position.count / 3, 0); if (!v) { const bb = new T.Box3, q = new Kit; car(q, i * 3 + 1, l); for (const g of [...q.solids, ...q.panes]) { g.computeBoundingBox(); bb.union(g.boundingBox); } console.log(l, n, 'tris, length', (bb.max.z - bb.min.z).toFixed(2), 'floor', bb.min.y.toFixed(2), 'off centre', ((bb.max.z + bb.min.z) / 2).toFixed(2)); } }); }); k.box(30, .1, 20, '#59616d', 0, -.1, 4); o.add(meshes(k, { lit: true })); return root; }
  if (only === 'trees') { const k = new Kit; Object.keys(TREES).forEach((n, i) => { plant(k, n, (i - 3) * 3, 0); const p = new Kit; TREES[n](p); console.log(n, p.solids.reduce((s, g) => s + g.attributes.position.count / 3, 0)); }); [...Object.values(FOREST), lampPost, bench].forEach((f, i) => k.at((i - 2) * 4, 0, 5, 0, f)); k.box(24, .1, 12, '#8cc063', 0, -.1, 2); o.add(meshes(k, { lit: true })); return root; }
  if (only?.startsWith('park:')) { const k = new Kit, g = new Ground, n = only.slice(5), key = Object.keys(PARK_AT).find(a => PARK_AT[a] === n), b = { ...blocks.find(b => b.c + ',' + b.r === key), x: 0, z: 0 }; blockTop(g, b); g.into(k); PARKS[n](k); o.add(meshes(k, { lit: true })); }
  else {
    if (has('land')) o.add(land(),citySurface({grid:blocks,rings:0})); if (has('parks')) o.add(parks()); if (has('street')) o.add(streetLife());
    if (has('water')) { const w = water(); w.update(t, night); o.add(w.mesh); } if (has('clouds')) { const c = clouds(); c.update(t, night); o.add(c.group); } if (has('glow')) { const l = lampGlow(); l.setNight(night); o.add(l.group); }
  }
  let tris = 0, draws = 0; for (const p of o.children) { let a = 0, d = 0; p.traverse(m => { if (m.isMesh) { const g = m.geometry; a += (g.index ? g.index.count : g.attributes.position.count) / 3 * (m.isInstancedMesh ? m.count : 1); d++; } }); tris += a; draws += d; console.log((p.name || 'part') + ' ' + a + ' triangles ' + d + ' draws'); }
  console.log('TOTAL ' + tris + ' triangles, ' + draws + ' draws, built in ' + Math.round(performance.now() - t0) + ' ms'); return root;
}
