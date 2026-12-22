// Kit: collects coloured primitives into two merged geometries (solid + glass). y is always the BOTTOM of a piece.
import * as T from 'three';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
export const rng = seed => { let s = (seed * 2654435761 >>> 0) % 2147483646 + 1; const f = () => (s = s * 16807 % 2147483647) / 2147483647; f(); f(); f.pick = a => a[f() * a.length | 0]; f.range = (a, b) => a + f() * (b - a); return f; };
export const PAL = { cream:'#f6ead3', paper:'#fffaf0', sand:'#e8d3ae', brick:'#c8573f', clay:'#e07b4c', orange:'#f0a03c', yellow:'#f8cf5a', teal:'#2f8f8b', deepteal:'#1f5f6b', navy:'#22395c', sky:'#8ec9e0', blue:'#3f7fb5', slate:'#5d6b7e', stone:'#d8d6d0', concrete:'#bfc3c6', wood:'#b67a48', darkwood:'#7a4a30', green:'#5f9e52', lime:'#9cc35a', pine:'#2f6b4c', pink:'#ee8fa0', rose:'#c94f6d', plum:'#7b4b7f', lilac:'#b7a3d6', ink:'#2a2f3a', white:'#ffffff', glass:'#9fd0df', asphalt:'#565d68', pavement:'#d9d3c6', grass:'#8dbb63' };
const cache = new Map, C = new T.Color, V = new T.Vector3;
const geo = (key, make) => { if (!cache.has(key)) { let g = make(); if (g.index) g = g.toNonIndexed(); g.computeVertexNormals(); for (const n of Object.keys(g.attributes)) if (n !== 'position' && n !== 'normal') g.deleteAttribute(n); cache.set(key, g); } return cache.get(key); };
export class Kit {
  constructor() { this.solids = []; this.panes = []; this.m = new T.Matrix4; }
  /** run fn with everything it draws moved to x,y,z, turned by ry and scaled by s */
  at(x, y, z, ry, fn, s = 1) { const old = this.m; this.m = old.clone().multiply(new T.Matrix4().compose(new T.Vector3(x, y, z), new T.Quaternion().setFromEuler(new T.Euler(0, ry || 0, 0)), new T.Vector3(s, s, s))); fn(this); this.m = old; return this; }
  put(list, base, color, x, y, z, sx, sy, sz, rx = 0, ry = 0, rz = 0, shade = .9) {
    const g = base.clone(), p = g.attributes.position, n = p.count, col = new Uint8Array(n * 3); C.set(color);
    for (let i = 0; i < n; i++) { const k = p.getY(i) < 0 ? shade : 1; col[i*3] = Math.round(255 * Math.min(1, C.r * k)); col[i*3+1] = Math.round(255 * Math.min(1, C.g * k)); col[i*3+2] = Math.round(255 * Math.min(1, C.b * k)); }
    g.setAttribute('color', new T.BufferAttribute(col, 3, true));
    g.applyMatrix4(new T.Matrix4().compose(V.set(x, y, z).clone(), new T.Quaternion().setFromEuler(new T.Euler(rx, ry, rz, 'YXZ')), new T.Vector3(sx, sy, sz))).applyMatrix4(this.m);
    list.push(g); return this;
  }
  box(w, h, d, c, x = 0, y = 0, z = 0, ry = 0, rx = 0, rz = 0) { return this.put(this.solids, geo('box', () => new T.BoxGeometry), c, x, y + h / 2, z, w, h, d, rx, ry, rz); }
  /** r1 = top radius, r2 = bottom radius */
  cyl(r1, r2, h, c, x = 0, y = 0, z = 0, seg = 14, rx = 0, ry = 0, rz = 0) { const k = r2 || r1, q = +(r1 / k).toFixed(3); return this.put(this.solids, r2 ? geo(`c${q},${seg}`, () => new T.CylinderGeometry(q, 1, 1, seg)) : geo(`ci${seg}`, () => new T.CylinderGeometry(1, .001, 1, seg)), c, x, y + h / 2, z, k, h, k, rx, ry, rz); }
  cone(r, h, c, x = 0, y = 0, z = 0, seg = 14) { return this.cyl(0.001, r, h, c, x, y, z, seg); }
  /** ball whose bottom sits at y; sx,sy,sz squash it */
  ball(r, c, x = 0, y = 0, z = 0, sx = 1, sy = 1, sz = 1, detail = 10) { return this.put(this.solids, geo('b' + detail, () => new T.SphereGeometry(1, detail, detail * .7 | 0)), c, x, y + r * sy, z, r * sx, r * sy, r * sz); }
  /** half ball, flat side down */
  dome(r, c, x = 0, y = 0, z = 0, sy = 1, seg = 20) { return this.put(this.solids, geo('d' + seg, () => new T.SphereGeometry(1, seg, 8, 0, 7, 0, Math.PI / 2)), c, x, y, z, r, r * sy, r); }
  /** gable roof, ridge along x */
  gable(w, h, d, c, x = 0, y = 0, z = 0, ry = 0) { return this.put(this.solids, geo('gable', () => { const s = new T.Shape([new T.Vector2(-.5, -.5), new T.Vector2(.5, -.5), new T.Vector2(0, .5)]); const g = new T.ExtrudeGeometry(s, { depth: 1, bevelEnabled: false }); g.translate(0, 0, -.5); g.rotateY(Math.PI / 2); return g; }), c, x, y + h / 2, z, w, h, d, 0, ry, 0); }
  /** four-sided pyramid roof */
  pyramid(w, h, d, c, x = 0, y = 0, z = 0, ry = 0, top = 0) { return this.put(this.solids, geo('pyr' + top, () => { const g = new T.CylinderGeometry(top * Math.SQRT1_2 || .0005, Math.SQRT1_2, 1, 4, 1); g.rotateY(Math.PI / 4); return g; }), c, x, y + h / 2, z, w, h, d, 0, ry, 0); }
  ring(r, t, c, x = 0, y = 0, z = 0, rx = Math.PI / 2, ry = 0) { return this.put(this.solids, geo('r' + (t / r).toFixed(2), () => new T.TorusGeometry(1, t / r, 6, 20)), c, x, y, z, r, r, r, rx, ry, 0); }
  /** straight rod between two points */
  rod(a, b, r, c) { const A = new T.Vector3(...a), B = new T.Vector3(...b), L = A.distanceTo(B), q = new T.Quaternion().setFromUnitVectors(new T.Vector3(0, 1, 0), B.clone().sub(A).normalize()), e = new T.Euler().setFromQuaternion(q, 'YXZ'), m = A.add(B).multiplyScalar(.5); return this.put(this.solids, geo('c1,8', () => new T.CylinderGeometry(1, 1, 1, 8)), c, m.x, m.y, m.z, r, L, r, e.x, e.y, e.z, 1); }
  /** window pane: thin glass facing +z when ry=0. At night panes light up on buildings whose records changed lately */
  pane(w, h, x, y, z, ry = 0, c = PAL.glass) { return this.put(this.panes, geo('box', () => new T.BoxGeometry), c, x, y + h / 2, z, w, h, .06, 0, ry, 0, .82); }
  build() { const f = l => l.length ? mergeGeometries(l, false) : null, r = { solid: f(this.solids), glass: f(this.panes) }; this.solids = []; this.panes = []; return r; }
}
