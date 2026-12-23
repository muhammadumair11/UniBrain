import {buildingIndex, TrafficIndex} from './spatial.js';
import {crowd} from './crowd.js';
import {FramePacer} from './pacing.js';
import {directory} from './directory.js';
import {connect, read, readButton, readingPath, refreshReader, closeReader} from './reader.js';
import {network, HUES} from './synapse.js';
import {names} from './names.js';
import {steering, springBack, EIGHTH} from './steer.js';
import * as T from 'three';
import {MapControls} from 'three/addons/controls/MapControls.js';
import {Kit, rng} from './kit.js';
import {stage, solid, glass, glassLit} from './light.js';
import * as L from './layout.js';
import {prepareCity,inflate} from './planner.js';
import {unpack,unpackScene,pickable} from './geometry.js';

import * as Rooms from './rooms.js';
import {thing, drawer, figure, types} from './things.js';
import * as Sc from './scenery.js';
import {kinds as kA} from './ext-a.js';
import {kinds as kB} from './ext-b.js';
const KINDS = {...kA, ...kB}, $ = i => document.getElementById(i), H = T.MathUtils, V = (x = 0, y = 0, z = 0) => new T.Vector3(x, y, z), UP = V(0, 1, 0);
async function loadShoreline() {
  if(typeof DecompressionStream==='undefined') return Sc.shoreline();
  return new Uint8Array(await inflate(__SHORE__));
}

export async function start(initial) {
const ready=prepareCity(initial);
const waterData=loadShoreline();
const pacing = new FramePacer();
const wake = () => pacing.wake(performance.now());
let overlayDirty = true;
let labelsDirty = true;
const params = new URLSearchParams(location.search), calm = params.has('still') || matchMedia('(prefers-reduced-motion:reduce)').matches;
const breathe = () => new Promise(r => setTimeout(r));
await breathe();

// ---------- light, materials ----------
// Two scenes: the city, and whatever has been lifted out of it (drawn on top, with its own closer shadow).
const {R, S, time, span} = stage($('view')); span(150); R.autoClear = false; R.shadowMap.autoUpdate = false;
const solidUp = solid.clone(), glassUp = glass.clone(), litUp = glassLit.clone(), fadeS = solid.clone(), fadeG = glass.clone(); for (const m of [fadeS, fadeG]) m.transparent = true;
litUp.emissiveIntensity = .55;
const U = { value: 0 };
for (const m of [solid, glass, glassLit]) m.onBeforeCompile = s => { s.uniforms.uDim = U; s.fragmentShader = s.fragmentShader.replace('void main() {', 'uniform float uDim;\nvoid main() {').replace('#include <dithering_fragment>', '#include <dithering_fragment>\nfloat lum = dot(gl_FragColor.rgb, vec3(.3,.55,.15)); gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(.03,.075,.2) + vec3(.09,.2,.42) * lum, uDim);'); };
// city windows: each pane carries its own share of night light
const cityGlass = glassLit.clone(); cityGlass.onBeforeCompile = s => { glass.onBeforeCompile(s); s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute float glow; varying float vGlow;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvGlow = glow;'); s.fragmentShader = s.fragmentShader.replace('#include <common>', '#include <common>\nvarying float vGlow;').replace('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\ntotalEmissiveRadiance *= vGlow;'); };
const S2 = new T.Scene; S2.environment = S.environment; S2.environmentIntensity = .5; S2.add(new T.HemisphereLight('#e6f0ff', '#c49a78', 1.15)); const sun2 = new T.DirectionalLight('#ffe2b4', 2.5); sun2.castShadow = true; sun2.shadow.mapSize.set(3072, 3072); sun2.shadow.bias = -.0005; sun2.shadow.normalBias = .04; sun2.shadow.radius = 2; S2.add(sun2, sun2.target);
const draw = (k, m, shadow) => renderParts(k.build(),m,shadow);
const renderParts = ({solid:s,glass:p}, m={s:solidUp,g:glassUp}, shadow=true) => { const g = new T.Group; if (s) { const o = new T.Mesh(s, m.s); o.castShadow = o.receiveShadow = shadow; g.add(o); } if (p) { const o = new T.Mesh(p, m.g); o.receiveShadow = shadow; g.add(o); } return g; };

// ---------- the city ----------
const countryside=new T.Group();
const outerGlow=Sc.lampGlow([],0,true);
const sea = Sc.water(await waterData), sky = Sc.clouds();
let P=await ready;
countryside.add(unpackScene(P.landscape),outerGlow.group);
// These objects only change when a new grid replaces them. The countryside
// group itself stays mutable so the shoreline follows the grid.
function fixed(group) {
  group.traverse(o=>{o.updateMatrix(); o.matrixAutoUpdate=false;});
  return group;
}
S.matrixAutoUpdate = S2.matrixAutoUpdate = false;
S.add(countryside);
delete P.landscape;
await breathe();
const dimmable = m => { if (!m) return; const was = m.onBeforeCompile; m.onBeforeCompile = (s, R) => { was.call(m, s, R); s.uniforms.uDim = U; s.fragmentShader = s.fragmentShader.replace('void main() {', 'uniform float uDim;\nvoid main() {').replace('#include <dithering_fragment>', '#include <dithering_fragment>\nfloat lumD = dot(gl_FragColor.rgb, vec3(.3,.55,.15)); gl_FragColor.rgb = mix(gl_FragColor.rgb, vec3(.03,.08,.22) + vec3(.03,.09,.2) * lumD, uDim);'); }; m.needsUpdate = true; };
countryside.add(sea.mesh);
S.add(sky.group);
let streets,glow,streetKey;
function updateStreets(city,dusk) {
  const {growth,streetKey:key}=city;
  if(streetKey===key) return;
  if(streets) {
    release(streets);
    glow.group.traverse(o=>o.material?.dispose());
  }
  streetKey=key;
  countryside.scale.set(growth.scale,1,growth.scale);
  fixed(countryside);
  glow=Sc.lampGlow(growth.grid,growth.rings);
  glow.setNight(dusk);
  streets=new T.Group();
  streets.add(unpackScene(city.streets),glow.group);
  delete city.streets;
  S.add(fixed(streets));
}
updateStreets(P,1);
 sea.mesh.traverse(o => dimmable(o.material));
function release(group) {
  group.removeFromParent();
  group.traverse(m=>{m.geometry?.dispose();if(m.isInstancedMesh)m.dispose();});
}
async function construct(P, previous) {
const old = new Map(previous?.buildings.map(b=>[b.id,b]));
if(!P.grounds) {
  for (const b of P.buildings) {
    const {body,box,top,up,lift,make}=old.get(b.id);
    Object.assign(b,{body,box,top,up,lift,make});
  }
  return null;
}
const outline = [];


for (const [i, b] of P.buildings.entries()) {
  const m=b.make=KINDS[b.kind](b.spec), n=b.spec.floors;
  const prior=old.get(b.id);
  if(prior?.modelKey===b.modelKey) {
    Object.assign(b,{body:prior.body,box:prior.box,top:prior.top,up:prior.up});
  } else {
  const [solidMesh,glassMesh]=b.geometry;
  b.body=renderParts({solid:unpack(solidMesh),glass:unpack(glassMesh)}, {s:solid,g:cityGlass});
  delete b.geometry;
  b.body.children.forEach(m => {m.userData.keep = true; m.matrixAutoUpdate=false; pickable(m);}); b.box = new T.Box3().setFromObject(b.body); b.top = b.box.max.y; b.up = 0;
  }
  const { min: a, max: c } = b.box, e = [[a.x, a.z], [c.x, a.z], [c.x, c.z], [a.x, c.z]], y0 = b.lift, y1 = b.lift + n * m.floorH; e.forEach(([x, z], j) => { const [u, w] = e[(j + 1) % 4]; outline.push(x, y0, z, x, y1, z, x, y1, z, u, y1, w, x, y0, z, u, y0, w); });
  if (i % 18 === 17) { if(!previous) $('wait').textContent = `Raising buildings, ${i + 1} of ${P.buildings.length}…`; await breathe(); }
}
const base=fixed(unpackScene(P.grounds));
delete P.grounds;
const wire = new T.LineSegments(new T.BufferGeometry().setAttribute('position', new T.Float32BufferAttribute(outline, 3)), new T.LineBasicMaterial({ color: '#4fb4ff', transparent: true, opacity: 0, depthWrite: false })); wire.visible = false;
return {base,wire};
}
let {base,wire}=await construct(P);
S.add(base,wire,...P.buildings.map(b=>b.body));
const mind=network();
mind.build(P);
S.add(mind.group);

// ---------- traffic: each car drives one real link; each pedestrian is one real person ----------
let cars=[],walkers=[],trips=[],N_CARS=0;
let pedestrians, candidates;
const lanes=new TrafficIndex();
const multiDraw=R.extensions.has('WEBGL_multi_draw');
const path = (a, b) => { const p = L.route(a, b, P.growth.rings).slice(1, -1), out = []; for (let i = 1; i < p.length; i++) { const [x, z] = p[i-1], [u, w] = p[i], d = Math.hypot(u - x, w - z); if (d > .1) out.push({ x, z, dx: (u - x) / d, dz: (w - z) / d, d }); } return { legs: out, len: out.reduce((s, l) => s + l.d, 0) }; };
const carKinds = Array.from({ length: 8 }, (_, i) => { const k = new Kit; Sc.car(k, i + 1); const { solid: s, glass: g } = k.build(), n = 10, a = new T.InstancedMesh(s, solid, n), b = g && new T.InstancedMesh(g, glassLit, n); a.frustumCulled = false; S.add(a); if (b) { b.frustumCulled = false; S.add(b); } return { a, b, n: 0 }; });
function traffic() {
  candidates=buildingIndex(P.buildings);
const R1=rng(5),looks=8;
N_CARS=Math.min(80,P.trips.length);
trips=P.trips.map(t=>[R1(),t]).sort((a,b)=>a[0]-b[0]).map(t=>t[1]);
const positions=new Map(cars.map(c=>[JSON.stringify([c.trip.a.id,c.trip.b.id]),c.s]));
cars=[];
for(const k of carKinds) k.n=0;
for (let i = 0; i < N_CARS; i++) { const k = carKinds[i % looks], c = { k, i: k.n++, trip: trips[i], next: i + N_CARS, v: 5 + R1() * 3, pos: V() }; c.path = path(c.trip.a, c.trip.b); c.s = positions.get(JSON.stringify([c.trip.a.id,c.trip.b.id])) ?? R1() * c.path.len; cars.push(c); }
for (const k of carKinds) { k.a.count = k.n; if (k.b) k.b.count = k.n; }
const people=new Map(walkers.map(w=>[w.b.id,w]));
const earlier=walkers;
walkers = P.buildings.filter(b => b.type === 'person' && b.rec).map((b, i) => { const prior=people.get(b.id);
if(prior && prior.b.modelKey===b.modelKey) {people.delete(b.id);prior.b=b;return prior;}
const k = new Kit; figure(k, { seed: b.seed, pose: 'walk', status: b.status }); const g = draw(k, { s: solid, g: glass }, false), c = {
  x:(Math.floor(b.x/L.PITCH)+.5)*L.PITCH,
  z:(Math.floor(b.z/L.PITCH)+.5)*L.PITCH
};
return { b, g, c, s: R1() * 80, v: (.7 + R1() * .5) * (i % 2 ? 1 : -1) }; });

if(!pedestrians || earlier.length!==walkers.length || walkers.some((w,i)=>earlier[i]!==w)) {
  pedestrians?.dispose();
  pedestrians=crowd(walkers,multiDraw);
  S.add(pedestrians.group);
}
for(const w of people.values()) release(w.g);
}
traffic();
const dummy = new T.Object3D; dummy.rotation.order = 'YXZ';
function drive(dt) {
  lanes.update(cars);
  for (const c of cars) { c.go = (c.go ?? 1) + ((c.hold ? 0 : 1) - (c.go ?? 1)) * Math.min(1, dt * 5); c.s += c.v * dt * c.go; if (c.s >= c.path.len) { c.trip = trips[c.next % trips.length]; c.next += N_CARS; c.path = path(c.trip.a, c.trip.b); c.s = 0; } let s = c.s, l = c.path.legs[0], j = 0; while (l && s > l.d && j < c.path.legs.length - 1) { s -= l.d; l = c.path.legs[++j]; } if (!l) continue; s = Math.min(s, l.d); const nx = c.path.legs[j + 1], pv = c.path.legs[j - 1]; let dx = l.dx, dz = l.dz; const turn = (o, t) => { dx = l.dx * (1 - t) + o.dx * t; dz = l.dz * (1 - t) + o.dz * t; }; if (nx && l.d - s < 2) turn(nx, .5 * (1 - (l.d - s) / 2)); if (pv && s < 2) turn(pv, .5 * (1 - s / 2)); const q = Math.hypot(dx, dz) || 1, side = 1.15, big = Math.min(1, c.s / 2, (c.path.len - c.s) / 2); dummy.position.set(l.x + l.dx * s - dz / q * side, -.12, l.z + l.dz * s + dx / q * side); dummy.rotation.y = Math.atan2(dx, dz); dummy.scale.setScalar(Math.max(.001, big)); dummy.updateMatrix(); c.pos.copy(dummy.position); c.hx = dx / q; c.hz = dz / q; c.big = big; c.k.a.setMatrixAt(c.i, dummy.matrix); c.k.b?.setMatrixAt(c.i, dummy.matrix); } for (const k of carKinds) { k.a.instanceMatrix.needsUpdate = true; if (k.b) k.b.instanceMatrix.needsUpdate = true; } }
function walk(dt, t) { const E = 10.6, side = 2 * E; for (const w of walkers) { w.s = (w.s + w.v * dt + 8 * side) % (4 * side); const e = w.s / side | 0, f = w.s % side - E, [x, z, a] = [[f, E, 1], [E, -f, 2], [-f, -E, 3], [-E, f, 0]][e]; w.g.position.set(w.c.x + x, Math.abs(Math.sin(t * 6 + w.s)) * .07, w.c.z + z); w.g.rotation.y = a * Math.PI / 2 + (w.v < 0 ? Math.PI : 0); }  pedestrians.sync(); }

// ---------- camera ----------
const cam = new T.PerspectiveCamera(24, 1, 1, 3600), ctl = new MapControls(cam, R.domElement); Object.assign(ctl, { enableDamping: true, dampingFactor: .065, zoomToCursor: true, minDistance: 13, maxDistance: 620, minPolarAngle: .03, maxPolarAngle: 1.49, rotateSpeed: .5 });
let reading = null, growing = null, tagBoxes = [];
let tags = [], W, Hh, off = [0, 0], fly = null, mode = 'city', dimTo = 0, night = 1, nightTo = 1;
const view = () => { const d = cam.position.clone().sub(ctl.target), s = new T.Spherical().setFromVector3(d); return { t: ctl.target.clone(), d: s.radius, az: s.theta, el: Math.PI / 2 - s.phi }; };
const place = v => { ctl.target.copy(v.t); cam.position.setFromSphericalCoords(v.d, Math.PI / 2 - v.el, v.az).add(v.t); cam.lookAt(v.t); };
const setMode = m => { document.body.classList.remove('city', 'open', 'route'); document.body.classList.add(m); };
const ease = k => k < .5 ? 4 * k ** 3 : 1 - (2 - 2 * k) ** 3 / 2, out = k => 1 - (1 - k) ** 3, back = k => { const c = 1.35; return 1 + (c + 1) * (k - 1) ** 3 + c * (k - 1) ** 2; };
const turnTo = (from, to) => from + ((to - from + Math.PI) % (2 * Math.PI) + 2 * Math.PI) % (2 * Math.PI) - Math.PI;
function go(v, ms = 1300) { wake(); ctl.enableDamping = false; ctl.update(); ctl.enableDamping = true; v = { ...view(), ...v }; v.d = Math.min(v.d, ctl.maxDistance); const a = view(); v.az = turnTo(a.az, v.az); if (calm) { place(v); fly = null; return; } fly = { a, b: v, s: performance.now(), ms }; }
const AZ = .72, wide = () => W > 760, room = () => { const on = mode === 'open' && !reading, w = W - (on && wide() ? 372 : 0), top = 70, end = on && !wide() ? Hh * .56 - 8 : Hh - (mode === 'route' ? 74 : 10); return { w, h: end - top, cx: w / 2, cy: (top + end) / 2 }; };
const fit = (w, h) => { const r = room(), t = Math.tan(H.degToRad(12)); return Math.max(h * Hh / r.h, w * Hh / r.w) / 2 / t; };
/** closest view that keeps every point inside the free part of the screen */
const frameAll = (pts, az, el, min) => { const a = room(), t = Math.tan(H.degToRad(12)), ty = t * a.h / Hh, tx = t * a.w / Hh, dir = V().setFromSphericalCoords(1, Math.PI / 2 - el, az), rt = V(Math.cos(az), 0, -Math.sin(az)), up = V().crossVectors(dir, rt), c = V(); pts.forEach(p => c.add(p)); c.divideScalar(pts.length); let d = min; for (let k = 0; k < 40; k++) { let x0 = 9, x1 = -9, y0 = 9, y1 = -9; for (const p of pts) { const v = p.clone().sub(c), z = d - v.dot(dir), x = v.dot(rt) / z, y = v.dot(up) / z; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); } c.addScaledVector(rt, (x0 + x1) / 2 * d).addScaledVector(up, (y0 + y1) / 2 * d); const f = Math.max((x1 - x0) / 2 / tx, (y1 - y0) / 2 / ty); d = Math.max(min, d * (1 + (f - 1) * .7)); } return { t: c, d, az, el }; };
const extent = () => 128*P.growth.scale;
function bounds(){
  ctl.maxDistance=Math.max(1100,extent()*9);
  cam.far=ctl.maxDistance+1600;
  cam.updateProjectionMatrix();
  span(Math.max(150,extent()+10));
}
bounds();
function expandedView() {
  const size=P.growth.half;
  const frame=frameAll([-size,size].flatMap(x=>[
    V(x,0,-size),V(x,0,extent()),V(x*.72,42,-size*.82)
  ]),wide()?.65:.25,.69,400);
  frame.d*=1.06;
  return frame;
}
const overview = () => P.growth.rings ? expandedView() : W / Hh > 1.15 ? { t: V(4, 0, 12), d: fit(262, 178), az: AZ, el: .62 } : frameAll([-1, 1].flatMap(x => [V(x * 104, 0, -104), V(x * 104, 0, 128), V(x * 60, 44, -60)]), .2, .74, 200);
let atHome = true;
function size() { W = innerWidth; Hh = innerHeight; R.setSize(W, Hh, false); cam.aspect = W / Hh; cam.updateProjectionMatrix(); const m = mode; mode = 'city'; ctl.maxDistance = Math.max(1100, overview().d * 2); cam.far = ctl.maxDistance + 1800; cam.updateProjectionMatrix(); mode = m; } size();
if (matchMedia('(pointer:coarse)').matches) $('how').textContent = 'Tap a building to open it. Drag to move, pinch to zoom, twist to turn.';
addEventListener('resize', () => { size(); if (mode === 'city') { if (atHome) { fly = null; place(overview()); } } else if (open) { open.all = frameAll(open.pts, open.az, open.el, 40); focus(open.floor, true); } labelsDirty = true; tags.forEach(t => t.w = t.h = 0); });
ctl.addEventListener('start', () => { atHome = false; }); 
// ---------- steering ----------
const steer = steering(R.domElement, $('dial'), [
  [$('closer'), glide => { glide.owed.zoom += .45; }], [$('further'), glide => { glide.owed.zoom -= .45; }],
  [$('mode'), () => { steer.turns = !steer.turns; $('mode').textContent = steer.turns ? 'Turn' : 'Move'; $('mode').setAttribute('aria-pressed', steer.turns); }],
  [$('left'), () => eighth(-1)], [$('right'), () => eighth(1)],
], {
  free: () => !reading && !growing && !(fly && mode !== 'city'),
  touched() { atHome = false; fly = null; document.body.classList.add('touched'); wake(); },
  grab(x, y) { held = under(x, y)?.clone() || null; hold = [x, y]; hauled.length = 0; },
  drop() { held = hold = null; },
  /** Ground speed over the last tenth of a second of the drag. */
  thrown() {
    const now = performance.now(), last = hauled.filter(h => now - h.at < 110), sum = V();
    for (const h of last) { sum.x += h.x; sum.z += h.z; }
    sum.divideScalar(.11).clampLength(0, view().d * .9);
    return { x: sum.x, z: sum.z };
  },
  /** Turn and tilt around the spot that was taken hold of. */
  spin(az, el) {
    const v = view(), to = H.clamp(v.el + el, LOW, HIGH);
    if (held) v.t.sub(held).applyAxisAngle(UP, az).add(held);
    v.az += az; v.el = to; place(v);
  },
  eighth, home: () => mode === 'city' ? (atHome = true, go(overview(), 1100)) : open && go({ az: open.az, el: .6 }, 700),
});
/** Turn to the next direction the streets line up with. */
function eighth(way) {
  if (reading || growing) return;
  atHome = false; steer.glide.stop();
  const v = view(), at = (v.az - AZ) / EIGHTH, next = way > 0 ? Math.floor(at + .35) + 1 : Math.ceil(at - .35) - 1;
  go({ ...v, az: AZ + next * EIGHTH }, 520);
}
// The mouse is steered here. The library's controls still take care of touch.
ctl.mouseButtons = { LEFT: null, MIDDLE: null, RIGHT: null };
const FLOOR = new T.Plane(UP), POINT = V(), CAST = new T.Raycaster, hauled = [], LOW = .1, HIGH = 1.52;
let held = null, hold = null;
/** The spot of ground under a point of the screen, unless it is off towards the horizon. */
function under(x, y) {
  FLOOR.constant = -ctl.target.y;
  CAST.setFromCamera(new T.Vector2(x / W * 2 - 1, 1 - y / Hh * 2), cam);
  return CAST.ray.intersectPlane(FLOOR, POINT) && POINT.distanceTo(ctl.target) < cam.position.distanceTo(ctl.target) * 3 ? POINT : null;
}
/** How far out the camera may wander: the whole island and the water around it. */
const roam = () => extent() * 1.9;
/** Bring the ground that is being held back under the pointer. */
function haul() {
  const hand = steer.hand;
  if (!hand || !hold) return;
  const spot = held && under(hand.x, hand.y), v = view();
  let x, z;
  if (spot) { x = held.x - spot.x; z = held.z - spot.z; }
  else {
    // Looking out towards the horizon there is no ground to hold, so move by what the eye sees.
    const unit = v.d * 2 * Math.tan(H.degToRad(12)) / Hh, dx = (hold[0] - hand.x) * unit, dy = (hold[1] - hand.y) * unit * 1.6;
    x = Math.cos(v.az) * dx + Math.sin(v.az) * dy; z = -Math.sin(v.az) * dx + Math.cos(v.az) * dy;
  }
  hold = [hand.x, hand.y];
  if (!x && !z) return;
  // Well out at sea the ground gets heavier.
  const over = Math.max(0, Math.abs(ctl.target.x + x) - roam(), Math.abs(ctl.target.z + z) - roam());
  if (mode === 'city' && over) { x /= 1 + over / 60; z /= 1 + over / 60; }
  ctl.target.x += x; ctl.target.z += z; cam.position.x += x; cam.position.z += z;
  cam.updateMatrixWorld();
  if (held && over) held.copy(under(hand.x, hand.y) || held);
  hauled.push({ at: performance.now(), x, z });
  if (hauled.length > 40) hauled.shift();
}
/** Move the camera by this frame's share of the glide. */
function steerBy(dt) {
  if (!steer.glide.moving) return;
  const m = steer.glide.step(dt, calm), v = view();
  v.az += m.turn; v.el = H.clamp(v.el + m.tilt, LOW, HIGH);
  // Ahead is up the screen, whichever way the city is turned.
  const reach = v.d * .42, sin = Math.sin(v.az), cos = Math.cos(v.az);
  v.t.x += (-sin * m.ahead + cos * m.aside) * reach; v.t.z += (-cos * m.ahead - sin * m.aside) * reach;
  v.t.x += m.x; v.t.z += m.z;
  if (m.zoom) {
    const d = H.clamp(v.d * Math.exp(-m.zoom), ctl.minDistance, ctl.maxDistance), share = d / v.d;
    // Keep what is under the pointer under the pointer.
    const spot = steer.pointer && under(...steer.pointer);
    if (spot) v.t.lerp(spot, 1 - share);
    v.d = d;
  }
  place(v);
}
let faced = null;
function turnDial() {
  const v = view(), deg = Math.round((v.az - AZ) * 180 / Math.PI * 2) / 2, lean = Math.round(v.el * 100);
  if (faced === deg + ',' + lean) return;
  faced = deg + ',' + lean;
  $('needle').setAttribute('transform', `rotate(${deg} 40 40)`);
  $('ground').setAttribute('transform', `translate(40 40) scale(1 ${Math.max(.3, Math.sin(v.el)).toFixed(2)}) rotate(${deg}) translate(-40 -40)`);
  $('dial').setAttribute('aria-valuenow', ((Math.round(deg) % 360) + 360) % 360);
}

// ---------- tweens ----------
const tweens = new Set, tween = (ms, f, { delay = 0, e = ease, done } = {}) => { if (calm) { f(1); done?.(); return; } const t = { s: performance.now() + delay, ms, f, e, done }; tweens.add(t); return t; };
const tick = now => { for (const t of tweens) { const k = Math.min(1, (now - t.s) / t.ms); if (k < 0) continue; t.f(t.e(k)); if (k === 1) { tweens.delete(t); t.done?.(); } } };

// ---------- opening a building ----------
let open = null; const jobs = [];
const levelOf = r => r.confidence ?? r.probability ?? (r.intensity ? r.intensity / 5 : undefined), statusOf = r => r.type === 'fact' && r.chosen ? 'done' : r.type === 'source' ? (r.kind || r.status || '') : r.type === 'role' ? '' : r.status || '';
const ROLES = ['archiv', 'research', 'plan', 'coach', 'crit', 'guard'], seedOf = r => r.type === 'person' ? P.home.get(r.id)?.b.seed ?? 1 : r.type === 'role' ? 1 + Math.max(0, ROLES.findIndex(x => (r.id + r.title).toLowerCase().includes(x))) : [...r.id].reduce((s, c) => s * 31 + c.charCodeAt(0) >>> 0, 7) % 9973 + 1;
const drawerGeo = Object.create(null); const drawerOf = s => drawerGeo[s] ??= (() => { const k = new Kit; drawer(k, { seed: 3, status: s }); return k.build().solid; })();
function lift(b, floor = -1, id = null) {
  overlayDirty = true;
  close(true); clearWay(); $('panel').hidden = false; mode = 'open'; setMode('open'); hover(null); dimTo = 1;
  const m = b.make, n = b.floors.length, g = new T.Group; S2.add(g); b.body.visible = false; R.shadowMap.needsUpdate = true;
  // the four quarter-turns: rooms always turn their two open sides to the viewer
  const q = Math.round((view().az - Math.PI / 4) / (Math.PI / 2)) * Math.PI / 2, az = q + AZ, el = .6, right = V(Math.cos(az), 0, -Math.sin(az));
  const w = m.w, d = m.d, plate = (w + d) * .74, tall = (w + d) * .71 * Math.sin(el) + 4.4, area = room(), gapX = 2.6, gapY = 3.2;
  // floors climb in a zigzag, each one higher than the last, so the pile still reads as one building
  const c0 = Math.cos(el), lot = b.kind === 'ship' ? 17 : b.size, rise = 8 + lot * .36, foot = lot * .42, headroom = (w + d) * .355 * Math.sin(el) + 4.6; let cols = 1, best = 0;
  for (let c = 1; c <= Math.min(3, n); c++) { const s = Math.min(area.w / (c * plate + (c - 1) * gapX), area.h / ((n - 1) / c * (tall + gapY) + headroom + rise * c0 + foot)) * (c === 2 && n < 6 ? 1.4 : 1); if (s > best) { best = s; cols = c; } }
  const stepY = (tall + gapY) / c0 / cols, stepX = plate + gapX, slots = b.floors.map((_, i) => ({ x: (i % cols - (cols - 1) / 2) * stepX, y: i * stepY }));
  const ymax = (n - 1) * stepY, top = (rise + ymax) * c0 + headroom, mid = V(b.x, b.lift + (top - foot) / 2 / c0, b.z), widthAll = Math.max(cols * plate + (cols - 1) * gapX, lot * 1.42), heightAll = top + foot;
  open = { born: performance.now(), b, g, q, az, el, floor: -1, rooms: [], sel: null, all: null };
  const me = open, sr = Math.max(widthAll, heightAll) * .75; sun2.target.position.copy(mid); sun2.position.copy(mid).add(V(-.55, 1.15, .75).applyAxisAngle(UP, q).multiplyScalar(sr * 1.3)); Object.assign(sun2.shadow.camera, { left: -sr, right: sr, top: sr, bottom: -sr, near: 1, far: sr * 4 }); sun2.shadow.camera.updateProjectionMatrix();
  const base = i => V(b.x, b.lift + i * m.floorH, b.z), end = i => V(b.x, b.lift + rise + slots[i].y, b.z).addScaledVector(right, slots[i].x);
  const half = (w + d) * .3536 + .4, corner = (p, s, h) => [V(p.x, p.y + h, p.z).addScaledVector(right, s), V(p.x, p.y + h, p.z).addScaledVector(right, -s)], away = V(Math.sin(az), 0, Math.cos(az));
  open.pts = [...b.floors.flatMap((_, i) => { const e = end(i); return [...corner(e, half, 0), e.clone().addScaledVector(away, -half).add(V(0, 4.2, 0)), e.clone().addScaledVector(away, half).add(V(0, -3.4, 0))]; }), ...corner(V(b.x, 0, b.z), lot * .66, 0), V(b.x, 0, b.z).addScaledVector(away, lot * .66)]; open.all = frameAll(open.pts, az, el, 40);
  b.floors.forEach((f, i) => {
    let k = new Kit; m.level(k, i, n); const shell = draw(k, { s: fadeS, g: fadeG }); shell.rotation.y = b.ry; const r = new T.Group; r.add(shell); r.position.copy(base(i)); g.add(r); const inside = new T.Group; inside.rotation.y = q; inside.visible = false; inside.scale.setScalar(.7); r.add(inside);
    me.rooms.push({ k: 1, f, i, r, shell, inside, end: end(i), items: [], w, d }); jobs.push(() => open === me && furnish(me, me.rooms[i]));
  });
  { const k = new Kit; m.base?.(k); const plot = draw(k); plot.position.set(b.x, .02, b.z); plot.rotation.y = b.ry; g.add(plot); me.plot = plot; }
  // a small model of the building stays on its plot, so you can always see what you opened
  { const s = b.kind === 'ship' ? .42 : .36, mini = new T.Group; b.body.children.forEach((m, i) => { const o = new T.Mesh(m.geometry, i ? litUp : solidUp); o.castShadow = o.receiveShadow = true; o.userData.keep = true; mini.add(o); }); const hold = new T.Group; mini.position.set(-b.x, -b.lift, -b.z); hold.add(mini); hold.position.set(b.x, b.lift, b.z); hold.scale.setScalar(.001); g.add(hold); me.mini = hold; tween(700, e => { if (open === me) hold.scale.setScalar(Math.max(.001, s * e)); }, { delay: 1300, e: back }); }
  let k = new Kit; m.roof(k, n); const roof = draw(k, { s: fadeS, g: fadeG }); roof.rotation.y = b.ry; roof.position.copy(base(n)); g.add(roof); me.roof = roof; fadeS.opacity = fadeG.opacity = 1;
  const pts = [V(b.x, b.lift + .2, b.z), ...me.rooms.map(r => r.end)], line = new T.Line(new T.BufferGeometry().setFromPoints(pts), new T.LineDashedMaterial({ color: '#ffd978', dashSize: .7, gapSize: .5, transparent: true, opacity: 0 })); line.computeLineDistances(); g.add(line); me.line = line;
  if (calm) while (jobs.length) jobs.shift()();
  // 1 it lifts off, 2 the storeys come apart and their outsides dissolve
  tween(850, e => { for (const r of me.rooms) r.r.position.y = base(r.i).y + rise * e; roof.position.y = base(n).y + rise * e; }, { e: out });
  me.rooms.forEach(r => tween(1050, e => { const a = base(r.i); a.y += rise; r.r.position.lerpVectors(a, r.end, e); }, { delay: 800 + (n - 1 - r.i) * 70, e: back }));
  tween(900, e => { roof.position.y = base(n).y + rise + (ymax + 12) * e; }, { delay: 520 });
  tween(700, e => { fadeS.opacity = fadeG.opacity = Math.max(0, 1 - e * 1.5); const k = Math.max(0, (e - .3) / .7); me.rooms.forEach(r => { r.inside.visible = k > 0; r.inside.scale.setScalar(.7 + .3 * out(k)); }); line.material.opacity = e * .8; if (e === 1) { me.rooms.forEach(r => r.shell.visible = false); roof.visible = false; } }, { delay: 1100 });
  if (floor >= 0) { me.goal = { floor, id }; signs(); panel(); go(me.all, 900); if (calm) reach(); } else focus(-1);
}
/** after a search or a link: go on to the floor and the record, unless you have moved on by yourself */
function reach() { const me = open, g = me.goal; me.goal = null; const it = g.id && me.rooms[g.floor]?.items.find(x => x.r.id === g.id); it ? select(it) : focus(g.floor); }
function furnish(me, room) {
  const { f, i, inside, w, d } = room, cap = Math.min(f.theme === 'archive' ? 8 : 12, Rooms.capacity(w, d)), n = Math.min(cap, f.items.length), extra = Math.min(160, f.items.length - n), o = { w, d, h: 3.4, n, drawers: extra, seed: me.b.seed * 7 + i }, m = { s: solidUp, g: litUp };
  let k = new Kit; const lay = Rooms.room(k, f.theme, o); inside.add(draw(k, m)); for (let s = 0; s < 4; s++) { k = new Kit; Rooms.wall(k, f.theme, s, o); inside.add(draw(k, m)); }
  lay.spots.slice(0, n).forEach((s, j) => { const r = f.items[j], k = new Kit; thing(k, r.type, { seed: seedOf(r), status: statusOf(r), level: levelOf(r) }); const g = draw(k, m); g.position.set(s.x, s.y || 0, s.z); g.rotation.y = s.ry || 0; g.scale.setScalar(s.s || 1); inside.add(g); const it = { r, g, room, y: s.y || 0, h: new T.Box3().setFromObject(g.children[0]).getSize(V()).y }; g.userData.item = it; room.items.push(it); });
  const by = Object.create(null); f.items.slice(n, n + extra).forEach((r, j) => (by[statusOf(r)] ??= []).push([r, lay.drawers[j]]));
  for (const [s, l] of Object.entries(by)) { const a = new T.InstancedMesh(drawerOf(s), solidUp, l.length); a.castShadow = a.receiveShadow = true; a.userData.drawers = []; l.forEach((_, j) => a.setColorAt(j, WHI)); l.forEach(([r, p], j) => { if (!p) return; const it = { r, room, mesh: a, j, p, h: .3, y: p.y, pull: 0 }; pullOut(it, 0); a.userData.drawers.push(it); room.items.push(it); }); inside.add(a); }
}
function pullOut(it, e) { it.pull = e; dummy.position.set(it.p.x + Math.sin(it.p.ry) * .34 * e, it.p.y, it.p.z + Math.cos(it.p.ry) * .34 * e); dummy.rotation.y = it.p.ry; dummy.scale.setScalar(1); dummy.updateMatrix(); it.mesh.setMatrixAt(it.j, dummy.matrix); it.mesh.instanceMatrix.needsUpdate = true; it.mesh.boundingSphere = null; }
let closing = null;
function close(quick) {
  if (closing) closing.finish(); if (!open) return;
  const me = open; open = null; jobs.length = 0; hoverItem(null); mark(null); tweens.clear(); $('signs').replaceChildren(); tags = []; $('panel').hidden = true; let over = false;
  me.finish = () => { if (over) return; over = true; if (closing === me) closing = null; tweens.clear(); halo.removeFromParent(); S2.remove(me.g); const keep = new Set(Object.values(drawerGeo)); me.g.traverse(o => { if (o.isInstancedMesh) o.dispose(); if (o.geometry && !o.userData.keep && !keep.has(o.geometry)) o.geometry.dispose(); }); me.line.material.dispose(); me.b.body.visible = true; R.shadowMap.needsUpdate = true; };
  if (quick || calm) return me.finish();
  // the outsides come back, the floors slide home and the building is whole again
  closing = me; me.line.visible = false; me.roof.visible = true; const n = me.rooms.length, H0 = me.b.make.floorH, at = i => V(me.b.x, me.b.lift + i * H0, me.b.z), from = me.rooms.map(r => r.r.position.clone()), rf = me.roof.position.clone(), ms = me.mini.scale.x;
  me.rooms.forEach(r => { r.shell.visible = r.r.visible = true; r.r.scale.setScalar(1); }); const f0 = fadeS.opacity;
  tween(640, e => { const o = Math.min(1, e * 2.4); fadeS.opacity = fadeG.opacity = f0 + (1 - f0) * o; me.rooms.forEach((r, i) => { r.r.position.lerpVectors(from[i], at(r.i), e); r.inside.scale.setScalar(Math.max(.01, 1 - .4 * o)); if (o === 1) r.inside.visible = false; }); me.roof.position.lerpVectors(rf, at(n), e); me.mini.scale.setScalar(Math.max(.001, ms * (1 - o))); }, { done: me.finish });
}
function focus(i, keep) {
  overlayDirty = true;
  if (!open) return; const me = open; me.goal = null; if (i >= me.rooms.length) i = -1; me.floor = i; if (!keep) { me.sel = null; mark(null); }
  if (i < 0) go(me.all, 1500); else { const r = me.rooms[i]; go({ t: r.end.clone().add(V(0, 1, 0)), d: Math.max(30, fit((r.w + r.d) * .8, (r.w + r.d) * .47 + 4)), az: me.az, el: .66 }); }
  if (i < 0 && !calm && performance.now() - me.born < 200) { $('signs').replaceChildren(); tags = []; setTimeout(() => open === me && me.floor < 0 && signs(), 1650); } else signs();
  panel();
}
function select(it) { if (!open || !open.rooms.includes(it.room)) return; const me = open; if (me.floor !== it.room.i) focus(it.room.i); me.goal = null; me.sel = it; mark(it); signs(); panel(); }

// ---------- highlight inside rooms ----------
const halo = new T.Mesh(new T.RingGeometry(.95, 1.2, 40).rotateX(-Math.PI / 2), new T.MeshBasicMaterial({ color: '#ffc93c', transparent: true, opacity: .95, depthWrite: false })); halo.visible = false;
let marked = null, hot = null; const raise = (it, on) => { if (!it) return; overlayDirty=true; if (it.mesh) pullOut(it, on ? 1 : 0); else it.g.position.y = it.y + (on ? .22 : 0); };
const YEL = new T.Color('#ffb400'), WHI = new T.Color('#ffffff'), tint = (it, c) => { if (it?.mesh) { it.mesh.setColorAt(it.j, c); it.mesh.instanceColor.needsUpdate = true; } };
function mark(it) { if (marked !== it) { tint(marked, WHI); tint(it, YEL); } if (marked && marked !== it) raise(marked, false); marked = it; halo.visible = !!(it && !it.mesh); if (it) { raise(it, true); if (it.g) { it.g.parent.add(halo); halo.position.set(it.g.position.x, it.y + .06, it.g.position.z); halo.scale.setScalar(it.g.scale.x); } } }
function hoverItem(it) { if (it === hot) return; if (hot && hot !== marked) raise(hot, false); hot = it; if (it) raise(it, true); label(it ? itemPos(it) : null, it?.r.title); }
const itemPos = it => it.mesh ? it.mesh.parent.localToWorld(V(it.p.x, it.p.y + .5, it.p.z)) : it.g.parent.localToWorld(V(it.g.position.x, it.y + it.h + .5, it.g.position.z));

// ---------- the way back ----------
const trail = [];
function remember() { if (!open) return; const f = open.rooms[open.floor]?.f, x = open.sel?.r; trail.push({ b: open.b, floor: open.floor, id: x?.id, title: open.b.title }); if (trail.length > 30) trail.shift(); }
function goBack() { const t = trail.pop(); if (!t) return city(); lift(t.b, t.floor, t.id); }

// ---------- routes along the streets ----------
const ribbons = new T.Group; S2.add(ribbons); let way = null;
const flow = c => new T.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { c: { value: new T.Color(c) }, t: { value: 0 }, k: { value: calm ? 1 : 0 } }, vertexShader: 'attribute float s;attribute float e;varying float vs;varying float ve;void main(){vs=s;ve=e;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}', fragmentShader: 'uniform vec3 c;uniform float t;uniform float k;varying float vs;varying float ve;void main(){if(vs>k)discard;float a=smoothstep(1.,.6,abs(ve));float p=smoothstep(.7,1.,fract(vs*6.-t*.45));gl_FragColor=vec4(mix(c,vec3(1.),p*.75),a);\n#include <colorspace_fragment>\n}' });
function ribbon(a, b, width, color, y) { const p = L.route(a, b, P.growth.rings), len = p.reduce((s, q, i) => i ? s + Math.hypot(q[0] - p[i-1][0], q[1] - p[i-1][1]) : 0, 0), v = [], s = [], e = []; let at = 0; for (let i = 1; i < p.length; i++) { const [x, z] = p[i-1], [u, w] = p[i], d = Math.hypot(u - x, w - z) || 1, dx = (u - x) / d, dz = (w - z) / d, n = width / 2, c = [[x - dx * n, z - dz * n], [u + dx * n, w + dz * n]], f = at / len, g = (at + d) / len, A = [c[0][0] - dz * n, y, c[0][1] + dx * n], B = [c[0][0] + dz * n, y, c[0][1] - dx * n], C = [c[1][0] - dz * n, y, c[1][1] + dx * n], D = [c[1][0] + dz * n, y, c[1][1] - dx * n]; v.push(...A, ...C, ...B, ...B, ...C, ...D); s.push(f, g, f, f, g, g); e.push(-1, -1, 1, 1, -1, 1); at += d; } const g = new T.BufferGeometry; g.setAttribute('position', new T.Float32BufferAttribute(v, 3)); g.setAttribute('s', new T.Float32BufferAttribute(s, 1)); g.setAttribute('e', new T.Float32BufferAttribute(e, 1)); const m = new T.Mesh(g, flow(color)); m.material.side = T.DoubleSide; m.frustumCulled = false; ribbons.add(m); tween(1100, k => m.material.uniforms.k.value = k * 1.001); return m; }
const glowUp = (b, on) => b.body.children.forEach((m, i) => { m.material = on ? (i ? litUp : solidUp) : i ? cityGlass : solid; });
function clearWay() { if (!way) return; R.shadowMap.needsUpdate = true; ribbons.children.slice().forEach(m => { m.geometry.dispose(); m.material.dispose(); ribbons.remove(m); }); [way.from, ...way.stops.map(s => s.b)].forEach(b => { glowUp(b, false); S.add(b.body); }); way = null; $('route').hidden = true; }
function showWay(from, recs, at = 0) {
  const stops = []; for (const r of recs) { const h = P.home.get(r.id); if (!h || h.b === from) continue; const s = stops.find(s => s.b === h.b); s ? s.recs.push(r) : stops.push({ r, recs: [r], ...h }); } if (!stops.length) return;
  for (const s of stops) { s.name = s.recs.length === 1 ? s.r.title : `${s.b.title} (${s.recs.length})`; }
  remember(); close(true); clearWay(); mode = 'route'; setMode('route'); dimTo = 1; $('panel').hidden = true;
  R.shadowMap.needsUpdate = overlayDirty = true;
  way = { from, stops, at }; [from, ...stops.map(s => s.b)].forEach(b => { glowUp(b, true); S2.add(b.body); }); stops.forEach(s => ribbon(from, s.b, .8, '#38d6ea', .25)); stepWay(at);
  const box = new T.Box3; [from, ...stops.map(s => s.b)].forEach(b => box.union(b.box)); const c = box.getCenter(V()), s = box.getSize(V()), r = Math.hypot(s.x, s.z); c.y = 0; sun2.target.position.copy(c); sun2.position.copy(c).add(V(-80, 88, 62)); Object.assign(sun2.shadow.camera, { left: -150, right: 150, top: 150, bottom: -150, near: 1, far: 420 }); sun2.shadow.camera.updateProjectionMatrix();
  go({ t: c, d: Math.min(fit(262, 178) * 1.05, Math.max(120, fit(r * 1.02 + 24, r * .62 + 44))), az: view().az, el: .68 }, 1500);
}
function stepWay(i) {
  const w = way, n = w.stops.length; w.at = (i + n) % n; if (w.gold) { w.gold.geometry.dispose(); w.gold.material.dispose(); ribbons.remove(w.gold); } const s = w.stops[w.at]; w.gold = ribbon(w.from, s.b, 1.5, '#ffc93c', .3); w.gold.renderOrder = 3; signs();
  const el = $('route'); el.hidden = false; el.replaceChildren(btn('‹', () => stepWay(w.at - 1), 'step', 'Previous stop'), txt('span', n === 1 ? 'Route to' : `Stop ${w.at + 1} of ${n}`), btn('›', () => stepWay(w.at + 1), 'step', 'Next stop'), btn(s.name, () => openStop(s), 'to', `Open ${s.name}`), btn('×', goBack, 'step', 'Close the route'));
  if (n === 1) el.querySelectorAll('.step').forEach((b, i) => i < 2 && b.remove());
}
const openStop = s => s.recs.length > 1 ? lift(s.b) : lift(s.b, s.floor, s.r.id);
function openRecord(r, h = P.home.get(r.id)) { if (!h) return; if (open?.b === h.b) { if(h.floor===-1)return focus(-1); const it = open.rooms.flatMap(q => q.items).find(x => x.r.id === r.id); return it ? select(it) : focus(h.floor); } remember(); lift(h.b, h.floor, r.id); }
function city() { trail.length = 0; atHome = true; close(); clearWay(); mode = 'city'; setMode('city'); dimTo = 0; $('panel').hidden = true; quieten(); signs(); go(overview(), 1400); }
/** Let go of whatever was brought forward, except what is still being searched for. */
function quieten() { const found = recalled(); mind.focus(found); roofs.call(null, found); labelsDirty = true; }

// ---------- words ----------
const txt = (t, s, c) => { const e = document.createElement(t); e.textContent = s; if (c) e.className = c; return e; }, btn = (s, f, c, a) => { const e = txt('button', s, c); e.onclick = f; if (a) e.setAttribute('aria-label', a); return e; };
const date = d => d ? new Date(d + 'T12:00').toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: d.slice(0, 4) === P.TODAY.slice(0, 4) ? undefined : 'numeric' }) : '', cap = s => s ? s[0].toUpperCase() + s.slice(1) : '', kindName = t => types[t]?.label || cap(t);
const SAYS = { __proto__: null, podcast: 'a microphone on a stand', talk: 'a small speaker’s podium', article: 'a newspaper stand', course: 'a blackboard' }, KINDS_OF = ['organization', 'idea', 'claim', 'conversation'], QUIET = ['source', 'person', 'arising', 'journal', 'event', 'action', 'value', 'aspiration', 'role', 'rule', 'parcel', 'area', 'playbook'];
const STATE = { __proto__: null, vetoed: 'You rejected this', proposed: 'Waiting for your answer', standing: 'Accepted', named: 'Named', hypothesis: 'A guess so far', todo: 'To do', doing: 'Under way', done: 'Done', dropped: 'Dropped' }, state = r => STATE[r.status] || cap(r.status || '');
const tail = r => ['note', 'document', 'idea', 'capture'].includes(r.type) ? date(r.edited) : r.type === 'task' ? state(r) : r.status === 'vetoed' ? 'Rejected' : r.type === 'fact' ? (r.chosen ? 'Chosen' : date(r.date)) : r.type === 'claim' ? (r.confidence == null ? 'Not rated' : Math.round(r.confidence * 100) + '% sure') : r.type === 'prediction' && r.probability != null ? Math.round(r.probability * 100) + '%' : ['journal', 'event', 'conversation', 'action', 'arising'].includes(r.type) ? date(r.date) : kindName(r.type);
const list = (items, f, on) => { const u = document.createElement('ul'); u.className = 'rows'; for (const i of items) { const l = document.createElement('li'), b = btn('', () => f(i)); b.append(txt('span', i.title), txt('em', tail(i))); if (on === i) b.className = 'mark'; l.append(b); u.append(l); } return u; };
function details(r) { const d = document.createElement('dl'), row = (k, v) => { if (v !== undefined && v !== null && v !== '') d.append(txt('dt', k), txt('dd', String(v))); };
  if (r.type === 'fact' && P.byId.get(r.parent)?.type === 'decision') { const p = P.byId.get(r.parent); row('Chosen', p.status === 'open' ? 'Not decided yet' : r.chosen ? 'Yes' : 'No'); if (r.chosen) row('Because', p.reason); }
  row(KINDS_OF.includes(r.type) ? 'Kind' : 'Status', QUIET.includes(r.type) || r.type === 'fact' ? '' : KINDS_OF.includes(r.type) ? cap(r.kind) : state(r)); if (r.type === 'project' || r.type === 'goal') { row('Now', r.phase); row('Deadline', date(r.deadline)); } if (r.type === 'event') row('Where', r.place); if (r.type === 'person') { row('Who', r.relationship); row('Last contact', date(r.lastContact)); row('Interests', (r.interests || []).join(', ')); if (r.status === 'unconfirmed') row('Not confirmed', 'You have not checked who this is'); }
  if (r.type === 'source') { row('Kind', cap(r.kind)); row('By', r.author); row('Year', r.year); } if (r.type === 'claim') row('How sure', r.confidence == null ? 'You have not said' : Math.round(r.confidence * 100) + '%'); if (r.type === 'prediction') { if(r.probability != null)row('Chance', Math.round(r.probability * 100) + '%'); row('Check on', date(r.resolveBy)); row('Outcome', r.outcome == null ? '' : { true: 'It happened', false: 'It did not happen' }[String(r.outcome)] || cap(String(r.outcome))); }
  if (r.type === 'decision') { row('Chosen', r.choice); row('Because', r.reason); row('Look again', date(r.reviewOn)); } if (r.type === 'opportunity') { row('Offered by', r.provider); row('Deadline', date(r.deadline)); row('Stage', r.stage && r.stage !== r.status ? cap(r.stage) : ''); } if (r.type === 'arising') { row('Feeling', cap(r.status)); row('Strength', r.intensity && `${r.intensity} of 5`); } if (r.type === 'journal') row('Energy', r.energy && `${r.energy} of 5`);
  row('Due', date(r.due)); row('Finished', date(r.completedOn)); if (r.type === 'task') row('Reason', r.reason); row('Standard', r.standard); row('Review', r.review); if (!['person', 'source', 'area', 'value', 'role', 'rule'].includes(r.type)) row(r.type === 'fact' ? 'Noted' : 'Record date', date(r.date)); return d.children.length ? d : ''; }
const resolveRecord = name => {
  const key = String(name || '').trim().toLowerCase();
  if (!key) return null;
  return P.records.find(r =>
    r.title.toLowerCase() === key || r.path.toLowerCase() === key ||
    r.path.toLowerCase() === key + '.md') || null;
};
function panel() {
  const p = $('panel'), me = open, had = p.contains(document.activeElement); p.hidden = !me; if (!me) return; const b = me.b, r = b.rec; p.replaceChildren(); if (had) queueMicrotask(() => p.querySelector('.back')?.focus()); p.scrollTop = 0; const add = (...x) => p.append(...x.filter(Boolean));
  if (trail.length) add(btn('‹ Back to ' + trail.at(-1).title, goBack, 'back trail'));
  const kind = r ? `${kindName(r.type)}${QUIET.includes(r.type) ? '' : r.status ? ', ' + state(r).toLowerCase() : ''}` : '';
  if (me.sel) { const x = me.sel.r, h = P.home.get(x.id), more = [...(P.near.get(x.id)||[])].map(i => P.byId.get(i)).filter(y => y.id !== r?.id); add(btn('‹ ' + me.rooms[me.floor].f.name, () => focus(me.floor), 'back'), txt('div', x.type === 'fact' && P.byId.get(x.parent)?.type === 'decision' ? 'Option' : kindName(x.type), 'what'), txt('h2', x.title), x.text && txt('p', x.text), details(x),readButton(x)); const a = txt('div', '', 'acts'); if (h && h.b !== b) a.append(btn('Go to its building', () => showWay(b, [x]), 'pill')); if (a.children.length) add(a); if (me.sel.mesh) add(txt('p', 'Filed in a drawer, because this floor is full.', 'what')); else if (types[x.type]?.says) add(txt('p', `In this room: ${(x.type === 'source' ? SAYS[x.status] || 'a thick open book on a stand' : types[x.type].says[0].toLowerCase() + types[x.type].says.slice(1)).replace(/\.$/, '')}.`, 'what')); if (more.length) add(txt('h3', 'Linked to'), list(more, y => { const it = me.rooms.flatMap(q => q.items).find(q => q.r.id === y.id); it ? select(it) : openRecord(y); }, null)); return; }
  if (me.floor >= 0) { const { f } = me.rooms[me.floor], far = f.items.filter(i => { const h = P.home.get(i.id); return h && h.b !== b; }); add(btn('‹ ' + b.title, () => focus(-1), 'back'), txt('h2', `${f.name}`), txt('p', f.items.length ? f.note : b.sealed ? b.text : f.empty || 'Nothing here yet.')); { const a = txt('div', '', 'acts'), up = me.rooms[me.floor + 1], dn = me.rooms[me.floor - 1]; if (far.length) a.append(btn('Show routes', () => showWay(b, far), 'pill')); if (up) a.append(btn('↑ ' + up.f.name, () => focus(up.i), 'pill alt', `Up to ${up.f.name}`)); if (dn) a.append(btn('↓ ' + dn.f.name, () => focus(dn.i), 'pill alt', `Down to ${dn.f.name}`)); if (a.children.length) add(a); } if (f.items.length) add(list(f.items, i => { const it = me.rooms[me.floor].items.find(x => x.r === i); if (it) select(it); })); return; }
  add(btn('‹ Whole city', city, 'back'), kind && txt('div', kind, 'what'), txt('h2', b.title), !r && txt('p', b.text), r && details(r), readButton(r), txt('h3', b.floors.length > 1 ? 'Floors, top to bottom' : 'Inside'));
  const u = document.createElement('ul'); u.className = 'rows'; [...me.rooms].reverse().forEach(({ f, i }) => { const l = document.createElement('li'), x = btn('', () => focus(i)); x.append(txt('span', f.name), txt('em', b.sealed ? 'Sealed' : f.items.length ? f.items.length : 'Empty')); l.append(x); u.append(l); }); add(u);
}

// ---------- signs in the scene ----------
const tip = txt('div', '', 'sign name'); tip.hidden = true; let tipAt = null; $('signs').after(tip);
const roofs = names($('roofs'), { open: b => { remember(); lift(b); }, point: b => { lastMove = null; aimAt(b); wake(); } });
function label(pos, s) { tipAt = pos; tip.hidden = !pos; if (pos) tip.textContent = s; }
const tag = (s, n, pos, f, c = '') => { const e = btn(s, f, 'sign ' + c); if (n != null) e.append(txt('b', n)); $('signs').append(e); tags.push({ e, pos, w: 0, must: c.includes('on') }); return e; };
function signs() {
  labelsDirty = true; wake();
  $('signs').replaceChildren(); tags = []; label(null);
  // Districts are named only while the city is too far away to name its buildings.
  if (mode === 'city') for (const d of P.districts.slice(0, 8)) { const e = tag(d.name, d.n, () => V(d.x, d.h ??= Math.max(...P.buildings.filter(b => b.code === d.code && Math.hypot(b.x - d.x, b.z - d.z) < 30).map(b => b.top), 12) + 7, d.z), () => { atHome = false; const v = view(); go({ t: V(d.x, 0, d.z), d: Math.max(120, Math.min(v.d * .5, 190)) }); }); e.style.setProperty('--hue', HUES[d.code]); }
  else if (way) { tag('Start', null, () => V(way.from.x, way.from.top + 3, way.from.z), goBack); const s = way.stops[way.at]; tag(s.name, null, () => V(s.b.x, s.b.top + 6, s.b.z), () => openStop(s), 'on'); way.stops.forEach((s, i) => i !== way.at && tag(s.name, null, () => V(s.b.x, s.b.top + 2.5, s.b.z), () => stepWay(i), 'go thing')); }
  else if (open) { const me = open; if (me.floor < 0) me.rooms.forEach(r => tag(r.f.name, me.b.sealed ? null : r.f.items.length, () => r.r.position.clone().add(V(0, -2.2, 0)).add(V((r.w + r.d) * .24, 0, (r.w + r.d) * .24).applyAxisAngle(UP, me.q)), () => focus(r.i))); else me.rooms[me.floor].items.filter(i => i === me.sel || !i.mesh && wide()).sort((a, b) => (b === me.sel) - (a === me.sel)).forEach(i => tag(i.r.title, null, () => itemPos(i), () => select(i), i === me.sel ? 'thing on' : 'thing')); }
}
const P3 = V(); function project(v) { P3.copy(v).project(cam); return P3.z < 1 ? [(P3.x + 1) / 2 * W, (1 - P3.y) / 2 * Hh] : null; }
const priorView = new T.Matrix4(), priorProjection = new T.Matrix4();
/** Near enough to name every building: when a house is at least a finger wide on screen. */
let near = false;
function closeUp() { if (P.buildings.length <= 60) return near = true; const house = 10 * Hh * cam.projectionMatrix.elements[5] / 2 / cam.position.distanceTo(ctl.target); return near = house > (near ? 24 : 27); }
function layTags() {
  if (!labelsDirty && !tipAt && priorView.equals(cam.matrixWorldInverse)
      && priorProjection.equals(cam.projectionMatrix)) return;
  labelsDirty = false;
  priorView.copy(cam.matrixWorldInverse);
  priorProjection.copy(cam.projectionMatrix);
  // Read sizes in one pass before writing any CSS transforms.
  for (const t of tags) { t.w ||= t.e.offsetWidth; t.h ||= t.e.offsetHeight; }
  const used = tagBoxes = [], edge = room().w;
  const named = mode === 'city' && closeUp();
  for (const t of tags) { const p = project(t.pos()); let ok = false; if (p && p[0] > -40 && p[0] < edge + 40) { const x = H.clamp(p[0] - t.w / 2, 6, edge - t.w - 6); for (const dy of [0, -t.h - 4, t.h + 4, -2 * t.h - 8, 2 * t.h + 8]) { const y = p[1] - t.h / 2 + dy; if (y > 62 && y < Hh - 20 && !used.some(u => x < u[0] + u[2] + 3 && x + t.w + 3 > u[0] && y < u[1] + u[3] + 3 && y + t.h + 3 > u[1]) || t.must) { used.push([x, y, t.w, t.h]); t.e.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`; ok = true; break; } } } t.e.style.visibility = ok ? '' : 'hidden'; if (mode === 'city') { t.e.style.opacity = named ? 0 : 1; t.e.style.pointerEvents = named ? 'none' : ''; } }
  if (tipAt) { const p = project(typeof tipAt === 'function' ? tipAt() : tipAt); if (p) tip.style.transform = `translate(${p[0]}px,${p[1]}px) translate(-50%,-110%)`; }
}

// ---------- pointing ----------
const ray = new T.Raycaster, mouse = new T.Vector2; let over = null, press = null, lastMove = null, multi = false; const down = new Set;
const aim = e => { mouse.set(e.clientX / W * 2 - 1, 1 - e.clientY / Hh * 2); ray.setFromCamera(mouse, cam); };
const building = (from) => { let best = null, bd = 1e9; for (const b of from || candidates(ray.ray)) { if (!from || ray.ray.intersectsBox(b.box)) { const h = ray.intersectObject(b.body, true)[0]; if (h && h.distance < bd) { bd = h.distance; best = b; } } } building.d = bd; return best; };
const item = () => { if (!open) return null; const low = hot && hot !== marked ? hot : null; if (low) { raise(low, false); low.g?.updateMatrixWorld(true); } try { return itemAt(); } finally { if (low) { raise(low, true); low.g?.updateMatrixWorld(true); } } };
const itemAt = () => { const me = open, rooms = me.floor >= 0 ? [me.rooms[me.floor]] : me.rooms, h = ray.intersectObjects(rooms.map(r => r.inside), true)[0]; if (!h) return null; let o = h.object; if (o.userData.drawers) return { it: o.userData.drawers[h.instanceId] }; while (o && !o.userData.item) { o = o.parent; if (o === me.g) break; } if (o?.userData.item) return { it: o.userData.item }; const r = me.rooms.find(r => { let q = h.object; while (q && q !== r.inside) q = q.parent; return !!q; }); if (r && r.i === me.floor) { const p = r.inside.worldToLocal(h.point.clone()); let near = null, nd = 1; for (const it of r.items) if (it.g) { const q = Math.hypot(it.g.position.x - p.x, it.g.position.z - p.z); if (q < nd) { nd = q; near = it; } } if (near) return { it: near }; const line = ray.ray; nd = .55; for (const it of r.items) if (it.g) { const q = line.distanceToPoint(it.g.parent.localToWorld(V(it.g.position.x, it.y + it.h * .5, it.g.position.z))); if (q < nd) { nd = q; near = it; } } if (near) return { it: near }; } return { room: r }; };
const deep = p => P3.copy(p).sub(ray.ray.origin).dot(ray.ray.direction);
/** the car or person under the pointer, unless a building stands in front */
const mover = () => { const wall = building.d; let best = null, bd = 1; for (const w of walkers) { const d = ray.ray.distanceToPoint(P3.copy(w.g.position).setY(.8)); if (d < Math.min(bd, .9) && deep(w.g.position) < wall) { bd = d; best = { w }; } } if (!best) { bd = 1.2; for (const c of cars) { if (c.big < .9) continue; const d = ray.ray.distanceToPoint(P3.copy(c.pos).setY(.6)); if (d < bd && deep(c.pos) < wall) { bd = d; best = { c }; } } } return best; };
// The pointer has to rest on something for a moment before the city turns to it, and to be gone
// for a moment before it turns away. Sweeping across buildings does not set anything off.
let aimed = null, aimedAt = 0;
function aimAt(b) { b ||= null; if (b === aimed) return; aimed = b; aimedAt = performance.now(); }
function settle(now) { if (aimed !== over && now - aimedAt > (aimed ? over ? 110 : 70 : 200)) hover(aimed); }
function hover(b) { aimed = b; if (b === over) return; over = b; if (mode === 'city' && !reading) { const found = recalled(); const near = b ? new Set([b.id, ...mind.neighbours(b.id)]) : found; labelsDirty = true; mind.focus(near, b?.id); roofs.call(b?.id, near); }
  if (mode === 'city') return label(null); label(b ? V(b.x, b.top + 2.6, b.z) : null, b?.title); }
R.domElement.addEventListener('pointermove', e => { lastMove = e.pointerType === 'mouse' && !e.buttons ? e : null; }); R.domElement.addEventListener('pointerleave', () => { lastMove = null; mode === 'city' ? aimAt(null) : hover(null); hoverItem(null); });
function look() { if (!lastMove || fly) return; const e = lastMove; lastMove = null; aim(e); let hand = false; if (mode === 'open') { const h = item(); hoverItem(h?.it || null); hand = !!(h?.it || h?.room && open.floor < 0); } else if (mode === 'city') { const b = building(); aimAt(b); hand = !!b; } else if (mode === 'route') { const b = building([way.from, ...way.stops.map(s => s.b)]); hover(b); hand = !!b; } R.domElement.style.cursor = hand ? 'pointer' : 'grab'; }
R.domElement.addEventListener('pointercancel', e => { down.delete(e.pointerId); press = null; });
R.domElement.addEventListener('pointerdown', e => { document.body.classList.add('touched'); down.add(e.pointerId); multi = down.size > 1; press = multi ? null : [e.clientX, e.clientY, e.button]; fly = mode === 'city' ? null : fly; $('hits').hidden = true; });
R.domElement.addEventListener('pointerup', e => { down.delete(e.pointerId); if (multi) { press = null; return; } if (!press || press[2] || Math.hypot(e.clientX - press[0], e.clientY - press[1]) > 6) return; press = null; aim(e);
  if (mode === 'open') { if (open.floor < 0 && performance.now() - open.born < 1900 && !calm) return; const h = item(); if (h?.it) h.it === open.sel && h.it.r.path ? read(h.it.r) : select(h.it); else if (h?.room) focus(h.room.i); else if (open.sel) focus(open.floor); else if (open.floor >= 0) focus(-1); else if (!ray.intersectObject(open.plot, true)[0]) city(); }
  else if (mode === 'route') { const b = building([way.from, ...way.stops.map(s => s.b)]), i = way.stops.findIndex(s => s.b === b); if (i >= 0) i === way.at ? openStop(way.stops[i]) : stepWay(i); else if (b) goBack(); }
  else { const b = building(), m = cam.position.distanceToSquared(ctl.target) < 260*260 && mover(); if (m?.w) lift(m.w.b); else if (m?.c) showWay(m.c.trip.a, [m.c.trip.b.rec || m.c.trip.to]); else if (b) lift(b); } });
addEventListener('keydown', e => { if (e.key !== 'Escape' || document.querySelector('dialog[open]')) return; if (!$('hits').hidden) { $('hits').hidden = true; return; } if (mode === 'route') goBack(); else if (open?.sel) focus(open.floor); else if (open?.floor >= 0) focus(-1); else if (open) city(); else go(overview()); });
// search
const ALSO = { P: 'projects', H: 'people person contacts', L: 'sources books articles podcasts', O: 'organizations companies', A: 'areas of life', M: 'journal diary days months events conversations feelings actions', T: 'tasks to-do', R: 'reasoning decisions predictions', G: 'ideas playbooks', X: 'me home values goals hopes portraits', B: 'archive', E: 'reading hall notes documents claims', I: 'inbox unsorted', W: 'opportunities ships deadlines' };
const flyTo = d => { const only = P.buildings.filter(b => b.code === d.code); if (only.length === 1) { remember(); return lift(only[0]); } city(); atHome = false; go({ t: V(d.x, 0, d.z), d: 170, az: AZ, el: .62 }); };
const q = $('q'), hits = $('hits'); const makePool = () => [...P.districts.map(d => ({ title: d.name, more: ALSO[d.code], sub: 'District', rank: -1, run: () => flyTo(d) })), ...P.buildings.filter(b => !b.rec && !P.districts.some(d => d.name === b.title)).map(b => ({ title: b.title, more: '', sub: 'Building', rank: 0, run: () => { remember(); lift(b); } })), ...P.records.map(r => ({ title: r.title, more: r.path+' '+r.tags.join(' '), sub: kindName(r.type), rank: P.home.get(r.id)?.floor === -1 ? 0 : 1, record: r, run: () => openRecord(r) })), ...P.buildings.filter(b => b.type === 'person' && b.rec).flatMap(b => b.floors[0].items.filter(i => i.type === 'fact').map(f => ({ title: f.title, more: '', sub: `Known about ${b.title}`, rank: 2, run: () => openRecord(f, { b, floor: 0 }) })))]; let pool=makePool(), hi = 0;
/** Buildings that hold a match for what is typed: they light up in the city while you search. */
function recalled() { const s = q.value.trim().toLowerCase(); return s.length < 2 ? null : new Set(P.records.filter(r => (r.title + ' ' + r.path + ' ' + r.tags.join(' ')).toLowerCase().includes(s)).map(r => P.home.get(r.id).b.id)); }
function find() { const s = q.value.trim().toLowerCase(); hits.hidden = !s; hits.replaceChildren(); if (mode === 'city' && !reading) { const found = recalled(); mind.focus(found); roofs.call(null, found); labelsDirty = true; } if (!s) return; const got = pool.map(p => { const t = p.title.toLowerCase(), i = t.indexOf(s), more = p.more.toLowerCase(); return [i === 0 || p.rank < 0 && more.split(' ').some(w => w.startsWith(s)) ? 0 : i > 0 ? 1 : more.includes(s) ? 2 : 9, p.rank, p]; }).filter(x => x[0] < 9).sort((a, b) => a[0] - b[0] || a[1] - b[1]).slice(0, 12); hi = 0; hits.append(...got.map(([, , p], i) => { const b = btn('', () => { hits.hidden = true; hits.replaceChildren(); q.value = ''; q.blur(); p.run(); }, i ? '' : 'on'); b.read = p.record; b.style.setProperty('--hue', p.record ? hue(p.record) : 'transparent'); b.append(p.title, txt('small', p.sub)); return b; })); if (got.some(g => g[2].record)) hits.append(txt('small', 'Enter reads it. Click visits it in the city.', 'tip')); if (!got.length) hits.append(txt('small', 'No match. Try a name or a word from the title.')); }
q.addEventListener('input', find); q.addEventListener('keydown', e => { if (hits.hidden) return; const b = [...hits.querySelectorAll('button')]; if (!b.length) return; if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); b[hi].className = ''; hi = (hi + (e.key === 'ArrowDown' ? 1 : -1) + b.length) % b.length; b[hi].className = 'on'; b[hi].scrollIntoView({ block: 'nearest' }); } if (e.key === 'Enter') { const r = b[hi].read; if (!r) return b[hi].click(); q.value = ''; hits.hidden = true; q.blur(); mind.focus(null); read(r); } });
addEventListener('keydown', e => { if ((e.key === 'k' && (e.metaKey || e.ctrlKey)) || (e.key === '/' && !/INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName))) { e.preventDefault(); if (!$('library').open && !readingPath()) { q.focus(); q.select(); } } });
const setNight = n => { nightTo = n ? 1 : 0; $('night').setAttribute('aria-pressed', !!n); $('night').textContent = n ? 'Day' : 'Night'; document.body.classList.toggle('dark', !!n); if (calm) { night = nightTo; } }; $('night').onclick = () => setNight(!nightTo);

// ---------- loop ----------
let last = performance.now(), clock = 0, lastNight = -1; const SKY = new T.Color('#0a1a3c');
let settling = false;
function frame(now) {
  if (document.hidden) return;
  const animating = fly || growing || steer.glide.moving || mind.moving || aimed !== over || down.size || tweens.size || jobs.length || open?.goal ||
    settling || Math.abs(nightTo-night) > .001 || Math.abs(dimTo-U.value) > .001;
  if (!pacing.due(now, animating, !!open, calm)) return;
  settling = false;
  if (jobs.length || tweens.size) overlayDirty = true;
  const dt = Math.max(0, Math.min(.1, (now - last) / 1000)); last = now; if (!calm) clock += dt; const k = calm ? 1 : 1 - Math.exp(-dt * 4);
  if (jobs.length) { jobs.shift()(); if (!jobs.length && open?.floor >= 0) signs(); } tick(now); if (open?.goal && !jobs.length && now - open.born > 1750) reach();
  ctl.enabled = !(fly && mode !== 'city');
  if (open) { const me = open, all = me.floor < 0; for (const r of me.rooms) { const to = all || r.i === me.floor ? 1 : 0; if (r.k !== to) { settling = overlayDirty = true; r.k += (to - r.k) * Math.min(1, k * 2); if (Math.abs(r.k - to) < .01) r.k = to; r.r.scale.setScalar(Math.max(.001, r.k)); r.r.visible = r.k > .02; } } me.plot.visible = me.mini.visible = me.line.visible = all; } if (!calm) { drive(dt); walk(dt, clock); }
  U.value += (dimTo - U.value) * k; night += (nightTo - night) * k; if (Math.abs(nightTo-night)<.001) night=nightTo;
  if (night !== lastNight) {
    glow.setNight(night); outerGlow.setNight(night); lastNight = night;
  }
  time(night); S.background.lerp(SKY, U.value); S.fog.color.copy(S.background); { const d = cam.position.distanceTo(ctl.target); S.fog.near = Math.max(400, d * 1.05); S.fog.far = S.fog.near + 520; } wire.visible = U.value > .02; wire.material.opacity = U.value * .42; const dusk = Math.max(night, U.value * .9); sea.update(clock, night); sky.update(clock, dusk, Math.atan2(cam.position.x-ctl.target.x,cam.position.z-ctl.target.z)); cityGlass.emissiveIntensity = glassLit.emissiveIntensity; sky.group.visible = U.value < .5; document.body.style.background = S.background.getStyle();
  if (!fly && !reading && !growing) { haul(); steerBy(dt); }
  turnDial();
  if (fly) { const e = Math.min(1, (now - fly.s) / fly.ms), f = ease(e), { a, b } = fly; place({ t: a.t.clone().lerp(b.t, f), d: Math.exp(H.lerp(Math.log(a.d), Math.log(b.d), f)), az: H.lerp(a.az, b.az, f), el: H.lerp(a.el, b.el, f) }); if (e === 1) fly = null; } else ctl.update();
  if (mode === 'city' && !reading) { if (!down.size && !fly) { const x = springBack(ctl.target.x, roam(), dt), z = springBack(ctl.target.z, roam(), dt); cam.position.x += x - ctl.target.x; cam.position.z += z - ctl.target.z; ctl.target.x = x; ctl.target.z = z; } ctl.target.y *= 1 - k; }
  const free = room(), o = [W / 2 - free.cx, Hh / 2 - free.cy]; off[0] += (o[0] - off[0]) * k; off[1] += (o[1] - off[1]) * k; if (!cam.view || cam.view.fullWidth!==W || cam.view.fullHeight!==Hh ||
      cam.view.offsetX!==off[0] || cam.view.offsetY!==off[1]) {
    cam.setViewOffset(W, Hh, off[0], off[1], W, Hh);
  }
  if (mode === 'city' && !reading) settle(now);
  if (growing) raiseCity(now);
  if (reading && !fly && !calm) { const v = view(); place({ ...v, az: v.az + dt * .018 }); }
  think();
  mind.update(clock, Math.max(night, U.value), mode === 'route' ? .15 : open && !reading ? .5 : 1, W, Hh, calm);
  mind.marks(near && mode === 'city' && !reading);
  ribbons.children.forEach(m => m.material.uniforms.t.value = clock); look();
  // The renderer shares a dirty flag between scenes. Only update the
  // second depth map after changing an object, floor or overlay light.
  R.clear();
  R.render(S, cam);
  if ((open || way || closing) && !reading) {
    R.clearDepth();
    R.shadowMap.needsUpdate = overlayDirty;
    R.render(S2, cam);
    if (overlayDirty) labelsDirty = true;
    overlayDirty = false;
  }
  layTags();
  $('return').hidden = mode !== 'city' || !!reading || !!growing || !!fly || !roofs.empty;
  if (mode === 'city' && !reading) roofs.lay(now, spot, [...(near ? [] : tagBoxes), [0, Hh - 76, 340, 76], [W / 2 - 200, Hh - 76, 400, 76], [W - 250, Hh - 118, 250, 118]], W, Hh, near);
}

// ---------- the mind of the city ----------
const hue = r => HUES[P.home.get(r.id)?.b.code] || '#ffffff';
/** While a note is open the city goes quiet around the buildings it is linked to. */
function visit(r) {
  const b = P.home.get(r.id)?.b;
  if (!b) return;
  if (!reading) {
    reading = { v: view(), mode };
    document.body.classList.add('reading');
    hover(null);
  }
  if (open) { open.b.body.visible = true; R.shadowMap.needsUpdate = true; }
  dimTo = .8;
  const near = mind.neighbours(b.id).map(id => P.buildings.find(x => x.id === id));
  mind.focus(new Set([b.id, ...near.map(x => x.id)]), b.id);
  if (!calm) mind.fire(b, { hops: 3, width: 40 });
  const reach = Math.max(60, ...near.slice(0, 12).map(x => Math.hypot(x.x - b.x, x.z - b.z)));
  go({ t: V(b.x, 8, b.z), d: H.clamp(reach * 3.1, 230, 620), el: .52 }, 1100);
}
function leave() {
  if (!reading) return;
  const { v, mode: before } = reading;
  reading = null;
  document.body.classList.remove('reading');
  if (open) { open.b.body.visible = false; R.shadowMap.needsUpdate = true; }
  // The building it was opened from may have closed meanwhile.
  dimTo = mode === 'city' ? 0 : 1; overlayDirty = true;
  quieten();
  go(mode === before ? v : overview(), 800); signs();
}
connect({ visit, leave, hue, kind: r => kindName(r.type), find: resolveRecord, goTo: r => openRecord(r) });

// ---------- names ----------
const SPOT = V();
/** Where a building's marker is on screen. */
function spot(b) {
  SPOT.set(b.x, b.top + 3.2, b.z).project(cam);
  if (SPOT.z >= 1) return null;
  return { x: (SPOT.x + 1) / 2 * W, y: (1 - SPOT.y) / 2 * Hh };
}
roofs.write(P, date);
$('return').onclick = () => { atHome = true; go(overview(), 1100); };
$('names').onclick = () => { $('names').setAttribute('aria-pressed', roofs.toggle()); wake(); };

// Now and then the city recalls something: a real record, sent out along its real links.
// Records edited lately and records with many links come back more often.
let nextThought = 4;
function think() {
  const chip = $('thought');
  if (calm || !P.records.length || mode !== 'city' || reading || growing || q.value) { chip.hidden = true; nextThought = Math.max(nextThought, clock + 1.5); return; }
  if (clock < nextThought) return;
  nextThought = clock + 6.5;
  let best = null, top = 0;
  for (let i = 0; i < 12; i++) {
    const r = P.records[Math.random() * P.records.length | 0], score = Math.random() * (1 + Math.sqrt(P.near.get(r.id).size) + (r.edited > recent ? 3 : 0));
    if (P.near.get(r.id).size && score > top) { top = score; best = r; }
  }
  if (!best) return;
  mind.fire(P.home.get(best.id).b, { hops: 1, width: 5 });
  chip.style.setProperty('--hue', hue(best));
  chip.replaceChildren(txt('em', 'Recalling'), txt('span', best.title));
  chip.hidden = true; void chip.offsetWidth; chip.hidden = false;
  chip.onclick = () => read(best);
}
const recent = new Date(Date.parse(P.TODAY) - 6048e5).toISOString().slice(0, 10);

/** Raise the city again in the order its records were written. */
function grow(ms, caption) {
  if (calm || P.buildings.length < 2) return;
  const order = P.buildings.slice().sort((a, b) => a.made - b.made), births = P.records.map(r => r.made).sort((a, b) => a - b);
  growing = { start: performance.now(), ms, order, births, caption, shown: 0 };
  document.body.classList.add('growing');
  $('era').hidden = !caption;
  raiseCity(growing.start);
}
function raiseCity(now) {
  const g = growing, n = g.order.length, k = (now - g.start) / g.ms, span = Math.max(3, n * .07), front = k * (n + span);
  g.order.forEach((b, i) => { const p = H.clamp((front - i) / span, 0, 1); b.body.visible = p > 0; b.body.scale.y = Math.max(.01, back(p)); });
  mind.grown(Math.min(1, Math.max(0, front - span * .6) / n));
  if (now - g.shown > 60 || k >= 1) { R.shadowMap.needsUpdate = true; g.shown = now; }
  if (g.caption) {
    const born = Math.min(Date.parse(P.TODAY), g.order[Math.min(n - 1, front | 0)].made), count = g.births.findLastIndex(t => t <= born) + 1;
    $('era').replaceChildren(new Date(born).toLocaleDateString('en-GB', { month: 'long', year: 'numeric' }), txt('small', count.toLocaleString() + (count === 1 ? ' record' : ' records')));
  }
  if (k < 1) return;
  for (const b of g.order) { b.body.visible = b !== open?.b; b.body.scale.y = 1; }
  mind.grown(1);
  growing = null;
  document.body.classList.remove('growing');
  setTimeout(() => { if (!growing) $('era').hidden = true; }, 1400);
  signs();
}
$('grow').onclick = () => { city(); atHome = true; grow(H.clamp(P.buildings.length * 60, 6000, 14000), true); };
$('grow').hidden = calm;
setNight(1);

directory(openRecord,P.records,initial.links.length);
place(overview()); drive(0); walk(0, 0); R.shadowMap.needsUpdate = true;
ctl.addEventListener('change',wake);
for(const event of ['pointermove','pointerleave','pointerdown','pointerup','wheel']) {
  R.domElement.addEventListener(event,wake,{passive:true});
}
for(const event of ['click','keydown','resize','pageshow']) addEventListener(event,wake,true);
document.fonts.ready.then(()=>{
  tags.forEach(t=>t.w=t.h=0);
  labelsDirty=true;
  wake();
});
function visibility() {
  last=performance.now();
  wake();
  R.setAnimationLoop(document.hidden ? null : frame);
}
$('wait').textContent='Waking up the city…';
await R.compileAsync(S,cam);
// Create the labels after compilation so their first paint uses the final
// transforms instead of compositing layers rasterized at the origin.
signs();
document.addEventListener('visibilitychange',visibility);
visibility();
frame(performance.now());
grow(2600, false);
$('wait').style.opacity = 0;
setTimeout(() => $('wait').remove(), calm ? 0 : 700);

function contents(b) {
  if(!b) return '';
  return JSON.stringify([b.modelKey,b.title,b.floors.map(f=>[f.name,f.items.map(r=>[r.id,r.title,r.status])])]);
}
function notice(delta, growth) {
  const news=$('news');
  const target=P.records.find(r=>r.path===delta.paths[0]);
  clearTimeout(notice.timer);
  notice.timer=setTimeout(()=>{news.hidden=true;},18000);
  const summary=delta.summary.slice();
  if(growth>0) summary.push('+'+growth+(growth===1?' block':' blocks'));
  news.hidden=!summary.length;
  news.textContent=summary.join(' · ')+(target?'  ›  '+target.title:'');
  news.title=target?'Visit '+target.title:'Dismiss';
  news.onclick=()=>{
    news.hidden=true;
    if(target) openRecord(target);
  };
  if(!target) return;
  const b=P.home.get(target.id).b;
  const ring=new T.Mesh(new T.RingGeometry(.88,1,48).rotateX(-Math.PI/2),
    new T.MeshBasicMaterial({color:'#ffb72e',transparent:true,depthWrite:false}));
  ring.position.set(b.x,.28,b.z);
  S.add(ring);
  const born=performance.now();
  function pulse(now) {
    const p=(now-born)/6500;
    if(p>=1||P.home.get(target.id)?.b!==b) {
      release(ring);ring.material.dispose();wake();return;
    }
    if (!calm) wake();
    ring.scale.setScalar(b.size*(calm?.7:.6+.36*((p*4)%1)));
    ring.material.opacity=calm?1:1-p;
    requestAnimationFrame(pulse);
  }
  requestAnimationFrame(pulse);
}
return async function update(graph,delta) {
  // Prepare replacements alongside the visible scene. Commit between frames.
  const next=await prepareCity(graph,P);
  const built=await construct(next,P);
  const replacements=new Map(next.buildings.map(b=>[b.id,b]));
  const origin=open?.b, replacement=replacements.get(origin?.id);
  const selected=open?.sel?.r.id ?? open?.goal?.id;
  const floor=open?.goal?.floor ?? open?.floor;
  const path=readingPath(), place_=reading;
  if(reading) { reading=null; if(open) open.b.body.visible=false; }
  if(growing) { growing.start=-1e9; raiseCity(performance.now()); }
  const scroll=$('panel').scrollTop;
  const involved=origin && new Set([origin.rec,...origin.floors.flatMap(f=>f.items)].filter(Boolean).flatMap(r=>[r.path,...(r.edges||[]).map(e=>e.other.path)]));
  const changed=origin && (contents(origin)!==contents(replacement) ||
    delta.paths.some(path=>involved.has(path)) ||
    delta.summary.some(s=>s.includes('link')||s.includes('no longer visible')));
  if(changed || closing) close(true);
  const route=way && {start:replacements.get(way.from.id),at:way.at,
    records:way.stops.flatMap(s=>s.recs.map(r=>next.byId.get(r.id))).filter(Boolean)};
  clearWay();
  $('route').replaceChildren();
  if(!open) $('panel').replaceChildren();
  if(!P.records.length || !next.records.length) trail.length=0;
  if(open) open.b=replacement;
  hover(null); lastMove=null;
  for(const entry of trail) entry.b=replacements.get(entry.b.id);
  for(let i=trail.length-1;i>=0;i--) if(!trail[i].b) trail.splice(i,1);
  const extra=next.growth.blocks.size-P.growth.blocks.size;
  const bodies=new Set(P.buildings.map(b=>b.body));
  for(const b of P.buildings) if(replacements.get(b.id)?.body!==b.body) release(b.body);
  if(built) {
    release(base);release(wire);wire.material.dispose();
    ({base,wire}=built);
    S.add(base,wire);
  }
  updateStreets(next,night);
  P=next;
  mind.build(P);
  // New buildings, and ones that took something in, wear a bright sign for a while.
  roofs.write(P,date,new Set(delta.paths.map(path=>P.records.find(r=>r.path===path)).filter(Boolean).map(r=>P.home.get(r.id).b.id)));
  clearTimeout(update.fade);
  update.fade=setTimeout(()=>{roofs.write(P,date);wake();},20000);
  for(const b of P.buildings) if(!bodies.has(b.body)) {
    S.add(b.body);
    if(!calm && !origin && !route) {
      const born=performance.now();
      function rise(now) {
        wake();
        const p=Math.min(1,(now-born)/1050);
        b.body.scale.y=.02+.98*out(p);
        if(p<1) requestAnimationFrame(rise);
        else R.shadowMap.needsUpdate=true;
      }
      rise(born);
    }
  }
  bounds();traffic();drive(0);walk(0,clock);
  R.shadowMap.needsUpdate=overlayDirty=true;
  pool=makePool();
  find();
  directory(openRecord,P.records,graph.links.length);
  if(changed || route) {
    mode='city';setMode('city');dimTo=0;
    if(route?.start && route.records.length) {
      showWay(route.start,route.records,route.at);
      if(!way) city();
    }
    else if(selected && P.home.has(selected)) {
      const local=replacement?.floors.findIndex(f=>f.items.some(r=>r.id===selected));
      const h=local>=0 ? {b:replacement,floor:local} : P.home.get(selected);
      lift(h.b,h.floor,selected);
    } else if(replacement) lift(replacement,Math.min(floor,replacement.floors.length-1));
    else city();
    if(open) {
      const current=open;
      const restore=()=>{ if(open!==current) return; if(open.goal) requestAnimationFrame(restore); else $('panel').scrollTop=scroll; };
      restore();
    }
  } else if(atHome && !open && extra) go(overview());
  if(path) {
    const now=P.records.find(r=>r.path===path);
    // Stay on the page, and remember the place in the city it was opened from.
    reading=place_;
    if(now) { visit(now); refreshReader(p=>P.records.find(r=>r.path===p)); }
    else closeReader();
  }
  signs();
  notice(delta,extra);
};
}
