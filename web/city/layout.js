// Street measures shared by the planner and the scenery. The plan itself is grown from the
// records in growth.js. An 8 x 8 grid is the size the surrounding landscape was modelled for;
// cities with more or fewer blocks scale that landscape around them.
export const BLOCK = 20, ROAD = 6, PITCH = 26, N = 8, HALF = PITCH * N / 2;
// P projects  H people  L sources  O organizations  A areas  M months  T tasks  R decisions and predictions
// G ideas and playbooks  X home  B archive  E notes  I inbox  . park
export const blockAt = (c, r) => ({ x: (c - N / 2 + .5) * PITCH, z: (r - N / 2 + .5) * PITCH, c, r, code: '.' });
export const blocks = Array.from({ length: N * N }, (_, i) => blockAt(i % N, Math.floor(i / N)));
// road centre lines run at x or z = -HALF + i*PITCH, i = 0..8
export const roadAt = i => -HALF + i * PITCH;
export const SMALL = new Set(['H', 'L', 'M', 'R', 'G']); // four 10x10 lots per block; the others get one 20x20 lot
export const lots = b => SMALL.has(b.code) ? [[-5, -5, Math.PI], [5, -5, Math.PI], [-5, 5, 0], [5, 5, 0]].map(([x, z, ry]) => ({ x: b.x + x, z: b.z + z, ry, size: 10 })) : [{ x: b.x, z: b.z, ry: 0, size: 20 }];
export const SHORE = HALF + 5;          // land ends here, water beyond (+z)
export const piers = Array.from({ length: 6 }, (_, i) => ({ x: roadAt(1) + i * PITCH, z: SHORE + 15, ry: 0 })); // ships moor here, bow to +z
/** corner points of a street route between two places that each have {x,z} */
export function route(a, b, rings=0) {
  const near = v => Math.max(-rings, Math.min(N+rings, Math.round((v + HALF) / PITCH))), side = p => { const i = near(p.x), j = near(p.z); return Math.abs(roadAt(i) - p.x) < Math.abs(roadAt(j) - p.z) ? { x: roadAt(i), z: p.z, v: 1 } : { x: p.x, z: roadAt(j), v: 0 }; };
  const A = side(a), B = side(b), pts = [[a.x, a.z], [A.x, A.z]];
  if (A.v && B.v) { if (A.x !== B.x) { const j = roadAt(near((A.z + B.z) / 2)); pts.push([A.x, j], [B.x, j]); } }
  else if (!A.v && !B.v) { if (A.z !== B.z) { const i = roadAt(near((A.x + B.x) / 2)); pts.push([i, A.z], [i, B.z]); } }
  else pts.push(A.v ? [A.x, B.z] : [B.x, A.z]);
  pts.push([B.x, B.z], [b.x, b.z]);
  return pts.filter((p, i) => !i || Math.hypot(p[0] - pts[i-1][0], p[1] - pts[i-1][1]) > .01);
}
