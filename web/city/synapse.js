import * as T from 'three';
import { sheet } from './emblems.js';

// The city's nervous system. Every arc is a pair of buildings joined by at least one recorded
// link, and every signal runs along those links. All arcs are one draw call and all neurons
// are another, animated on the GPU, so thousands cost about as much as one building.

/** One colour per district, shared by the neurons, the search results and the reading view. */
export const HUES = { P: '#ffb347', H: '#ff7d9d', L: '#4cc2ff', O: '#a48bff', A: '#8fe36f', M: '#ffdc73', T: '#ff8f66', R: '#d3a4ff', G: '#66eebb', E: '#9fdcff', X: '#ffffff', W: '#5ce1d6', I: '#ffc2df', B: '#a9bdd8' };
const MOST = 6000, NEVER = -1e4, HOP = .95;

const shared = { uShift: { value: 1 }, uMark: { value: 0 }, uSheet: { value: null }, uKinds: { value: 1 }, uCalm: { value: 1 }, uT: { value: 0 }, uNight: { value: 0 }, uPower: { value: 1 }, uFocus: { value: 0 }, uGrown: { value: 1 }, uView: { value: new T.Vector2(1, 1) } };
const material = (vertexShader, fragmentShader) => new T.ShaderMaterial({ uniforms: shared, vertexShader, fragmentShader, transparent: true, depthWrite: false, side: T.DoubleSide,
  blending: T.CustomBlending, blendEquation: T.AddEquation, blendSrc: T.OneFactor, blendDst: T.OneMinusSrcAlphaFactor });

const arcs = material(`
attribute vec3 aFrom,aTo,cFrom,cTo; attribute vec4 aInfo; attribute vec4 aFire;
uniform float uT,uGrown,uShift; uniform vec2 uView; varying vec3 vColor; varying float vAlong,vSide,vSeed,vHeavy,vFire,vWay,vHot,vShow,vRest;
vec3 at(float t){ float d=distance(aFrom,aTo); return mix(aFrom,aTo,t)+vec3(0.,1.,0.)*4.*t*(1.-t)*clamp(d*.24,7.,70.); }
void main(){
  vAlong=position.x; vSide=position.y; vSeed=aInfo.x; vHeavy=aInfo.y; vHot=mix(aFire.w,aFire.z,uShift); vFire=aFire.x; vWay=aFire.y;
  vShow=step(aInfo.z,uGrown); vRest=aInfo.w; vColor=mix(cFrom,cTo,vAlong);
  // Links that are neither resting, chosen nor firing collapse to nothing and cost no pixels.
  if(vRest<.5 && vHot<.01 && (uT<vFire || uT-vFire>3.)) { gl_Position=vec4(2.,2.,2.,1.); return; }
  vec4 a=projectionMatrix*viewMatrix*vec4(at(vAlong),1.), b=projectionMatrix*viewMatrix*vec4(at(vAlong+.02),1.);
  vec2 way=(b.xy/b.w-a.xy/a.w)*uView; way=normalize(way+vec2(1e-6)); vec2 side=vec2(-way.y,way.x);
  float lit=1.-smoothstep(0.,2.4,uT-vFire); if(uT<vFire) lit=0.;
  float px=1.7+vHeavy*1.3+vHot*2.+lit*5.;
  a.xy+=side*vSide*px/uView*2.*a.w; gl_Position=a;
}`, `
uniform float uT,uNight,uPower,uFocus,uCalm; varying vec3 vColor; varying float vAlong,vSide,vSeed,vHeavy,vFire,vWay,vHot,vShow,vRest;
void main(){
  if(vShow<.5) discard;
  float core=1.-abs(vSide), soft=core*core, ends=smoothstep(0.,.04,vAlong)*smoothstep(1.,.96,vAlong);
  // a quiet drift of light, slower and rarer on lightly linked pairs
  float beat=fract(uT*(.045+.05*vHeavy)+vSeed*7.), drift=exp(-pow((vAlong-beat*1.5+.25)*26.,2.));
  float s=vWay>0.?vAlong:1.-vAlong, head=(uT-vFire)/${HOP.toFixed(2)}, gap=head-s;
  float fire=uT<vFire?0.:step(0.,gap)*exp(-gap*3.2)*smoothstep(2.6,1.1,head)*1.5+exp(-pow(gap*22.,2.))*1.3;
  float rest=vRest*uCalm*(drift*mix(.45,.8,uNight)*(1.-.9*uFocus));
  float hot=vHot*(.75+.25*sin(uT*2.+vAlong*9.));
  float a=(rest+hot+fire)*soft*ends*uPower;
  vec3 c=mix(vColor,vec3(1.),clamp(fire*.45,0.,.85));
  gl_FragColor=vec4(c*a,min(a,1.)*mix(.55,.05,uNight));
  #include <colorspace_fragment>
}`);
const somas = material(`
attribute vec3 aAt,aColor; attribute vec4 aInfo; attribute vec3 aFire;
uniform float uT,uGrown,uShift,uMark; uniform vec2 uView; varying vec2 vP; varying vec3 vColor; varying float vLit,vHot,vRing,vShow,vSeed,vKind,vMark;
void main(){
  vP=position.xy; vColor=aColor; vHot=mix(aFire.z,aFire.y,uShift); vSeed=aInfo.x; vShow=step(aInfo.z,uGrown);
  float since=uT-aFire.x; vLit=since<0.?0.:exp(-since*1.5); vRing=since<0.||since>1.6?-1.:since/1.6;
  vec4 p=projectionMatrix*viewMatrix*vec4(aAt,1.);
  float world=aInfo.y*(1.+vLit*.9+vHot*.6), px=clamp(world*uView.y*projectionMatrix[1][1]/p.w*.5,3.+vHot*3.+vLit*4.,12.+vHot*2.+vLit*4.);
  px=mix(px,max(px,8.6+vHot*1.6+vLit*2.),uMark); // markers stay readable where names are shown
  vKind=aInfo.w; vMark=smoothstep(5.5,7.5,px);
  p.xy+=position.xy*px*3./uView*2.*p.w; gl_Position=p;
}`, `
uniform sampler2D uSheet; uniform float uT,uNight,uPower,uFocus,uKinds; varying vec2 vP; varying vec3 vColor; varying float vLit,vHot,vRing,vShow,vSeed,vKind,vMark;
void main(){
  if(vShow<.5) discard;
  float r=length(vP); if(r>1.) discard;
  float breath=.86+.14*sin(uT*1.4+vSeed*40.), dot_=smoothstep(.33,.22,r), halo=pow(1.-r,3.);
  float ring=vRing<0.?0.:smoothstep(.09,0.,abs(r-vRing*.95))*(1.-vRing);
  float level=(1.-.72*uFocus*(1.-vHot))*breath;
  float a=((dot_*mix(.75,.95,uNight)+halo*mix(.22,.4,uNight)*(1.-.65*vMark))*level+vLit*(halo*mix(1.4,.7,vMark)+dot_)+vHot*halo*mix(1.1,.5,vMark)+ring*.6)*uPower;
  // Close enough to read, the neuron carries the symbol of its building.
  vec2 at=vP/.3*.74*.5+.5; float mark=0.;
  if(vMark>0. && at.x>0. && at.x<1. && at.y>0. && at.y<1.) mark=texture2D(uSheet,vec2((vKind+at.x)/uKinds,at.y)).a;
  vec3 c=mix(vColor,vec3(1.),clamp(dot_*(.35+vLit*.6+vHot*.4)*(1.-vMark*.7),0.,1.));
  gl_FragColor=vec4(c*a,min(a,1.)*mix(mix(.35,1.,dot_),.1+dot_*.5,uNight));
  gl_FragColor=mix(gl_FragColor,vec4(mix(vColor,vec3(.02,.05,.13),mark),1.),dot_*vMark*(1.-.6*uFocus*(1.-vHot))*uPower);
  #include <colorspace_fragment>
}`);

const strip = (() => {
  const n = 26, p = [], index = [];
  for (let i = 0; i <= n; i++) p.push(i / n, -1, 0, i / n, 1, 0);
  for (let i = 0; i < n; i++) index.push(i * 2, i * 2 + 1, i * 2 + 2, i * 2 + 2, i * 2 + 1, i * 2 + 3);
  return { p: new T.Float32BufferAttribute(p, 3), index };
})();
const instanced = (position, index, count, fields) => {
  const g = new T.InstancedBufferGeometry;
  g.setAttribute('position', position); g.setIndex(index); g.instanceCount = count;
  for (const [name, [array, size]] of Object.entries(fields)) g.setAttribute(name, new T.InstancedBufferAttribute(array, size));
  return g;
};

export function network() {
  const group = new T.Group, quad = new T.Float32BufferAttribute([-1, -1, 0, 1, -1, 0, 1, 1, 0, -1, 1, 0], 3);
  const { canvas, codes } = sheet();
  shared.uSheet.value = new T.CanvasTexture(canvas); shared.uKinds.value = codes.length;
  let lines, cells, around = new Map, place = new Map, time = 0, focused = 0, shift = 1, marked = 0, before = 0;
  /** Where a building's neuron floats. */
  const above = b => [b.x, b.top + 3.2, b.z];

  function build(P) {
    for (const m of [lines, cells]) if (m) { m.removeFromParent(); m.geometry.dispose(); }
    const links = P.synapses.length > MOST ? P.synapses.slice().sort((a, b) => b.n - a.n).slice(0, MOST) : P.synapses;
    const n = links.length, color = new T.Color, degree = new Map;
    const births = P.buildings.slice().sort((a, b) => a.made - b.made), age = new Map(births.map((b, i) => [b.id, births.length > 1 ? i / (births.length - 1) : 0]));
    const f = { aFrom: [new Float32Array(n * 3), 3], aTo: [new Float32Array(n * 3), 3], cFrom: [new Float32Array(n * 3), 3], cTo: [new Float32Array(n * 3), 3], aInfo: [new Float32Array(n * 4), 4], aFire: [new Float32Array(n * 4), 4] };
    // At rest there are no lines, only sparks that now and then cross a building's strongest
    // link. Lines appear when a signal runs along them or a building is pointed at.
    const strongest = new Map, resting = new Set;
    links.forEach((l, i) => { for (const b of [l.a, l.b]) { if (!strongest.has(b.id)) strongest.set(b.id, []); strongest.get(b.id).push(i); } });
    for (const list of strongest.values()) for (const i of list.sort((x, y) => links[y].n - links[x].n || x - y).slice(0, 1)) resting.add(i);
    shared.uCalm.value = .6 * Math.min(1, (45 / Math.max(1, resting.size)) ** .6);
    around = new Map(P.buildings.map(b => [b.id, []]));
    links.forEach(({ a, b, n: weight }, i) => {
      f.aFrom[0].set(above(a), i * 3); f.aTo[0].set(above(b), i * 3);
      color.set(HUES[a.code]).toArray(f.cFrom[0], i * 3); color.set(HUES[b.code]).toArray(f.cTo[0], i * 3);
      f.aInfo[0].set([i * .6180339 % 1, Math.min(1, Math.log2(weight + 1) / 4), Math.max(age.get(a.id), age.get(b.id)), resting.has(i) ? 1 : 0], i * 4);
      f.aFire[0].set([NEVER, 1, 0, 0], i * 4);
      around.get(a.id).push({ i, to: b, way: 1 }); around.get(b.id).push({ i, to: a, way: -1 });
      for (const x of [a, b]) degree.set(x.id, (degree.get(x.id) || 0) + weight);
    });
    lines = new T.Mesh(instanced(strip.p, strip.index, n, f), arcs);
    const m = P.buildings.length, c = { aAt: [new Float32Array(m * 3), 3], aColor: [new Float32Array(m * 3), 3], aInfo: [new Float32Array(m * 4), 4], aFire: [new Float32Array(m * 3), 3] };
    place = new Map;
    P.buildings.forEach((b, i) => {
      place.set(b.id, i);
      c.aAt[0].set(above(b), i * 3); color.set(HUES[b.code]).toArray(c.aColor[0], i * 3);
      c.aInfo[0].set([i * .6180339 % 1, .75 + Math.min(2.2, Math.sqrt(degree.get(b.id) || 0) * .28), age.get(b.id), codes.indexOf(b.code)], i * 4);
      c.aFire[0].set([NEVER, 0, 0], i * 3);
    });
    somas.depthTest = false;
    cells = new T.Mesh(instanced(quad, [0, 1, 2, 0, 2, 3], m, c), somas);
    for (const [mesh, order] of [[lines, 4], [cells, 5]]) { mesh.frustumCulled = false; mesh.renderOrder = order; group.add(mesh); }
  }
  const touch = (...names) => names.forEach(([m, k]) => { m.geometry.attributes[k].needsUpdate = true; });

  return {
    group, build,
    /** Send a signal out from a building and on through its links, one hop at a time. */
    fire(start, { hops = 2, width = 14 } = {}) {
      if (!lines || !place.has(start.id)) return;
      const line = lines.geometry.attributes.aFire, cell = cells.geometry.attributes.aFire, seen = new Set([start.id]);
      let front = [start];
      cell.setX(place.get(start.id), time);
      for (let hop = 0; hop < hops && front.length; hop++) {
        const next = [];
        for (const b of front) for (const { i, to, way } of around.get(b.id).slice(0, hop ? 4 : width)) {
          if (seen.has(to.id)) continue;
          seen.add(to.id); next.push(to);
          line.setX(i, time + hop * HOP); line.setY(i, way);
          cell.setX(place.get(to.id), time + (hop + 1) * HOP);
        }
        front = next;
      }
      touch([lines, 'aFire'], [cells, 'aFire']);
    },
    /** Hold some buildings lit and quieten the rest. With `threads`, the links of one of them too. */
    focus(ids, threads) {
      if (!lines) return;
      const line = lines.geometry.attributes.aFire, cell = cells.geometry.attributes.aFire;
      // Each light sets off from where it is now, and all arrive together a moment later.
      const k = shared.uShift.value;
      for (let i = 0; i < line.count; i++) { line.setW(i, line.getW(i) + (line.getZ(i) - line.getW(i)) * k); line.setZ(i, 0); }
      for (const [id, i] of place) { cell.setZ(i, cell.getZ(i) + (cell.getY(i) - cell.getZ(i)) * k); cell.setY(i, ids?.has(id) ? 1 : 0); }
      if (threads) for (const { i } of around.get(threads) || []) line.setZ(i, .8);
      focused = ids ? 1 : 0; shift = 0;
      touch([lines, 'aFire'], [cells, 'aFire']);
    },
    linked: id => (around.get(id) || []).length,
    neighbours: id => (around.get(id) || []).map(l => l.to.id),
    grown(k) { shared.uGrown.value = k; },
    /** With `marks`, neurons are large enough to carry their symbol beside a name. */
    marks(v) { marked = v ? 1 : 0; },
    get moving() { return shift < 1 || Math.abs(shared.uMark.value - marked) > .01; },
    update(t, night, power, w, h, still) {
      const now = performance.now(), dt = still ? 1 : Math.min(.1, (now - before) / 1000), ease = 1 - Math.exp(-dt * 9); before = now;
      shift = Math.min(1, shift + dt / .28); shared.uShift.value = shift * shift * (3 - 2 * shift);
      shared.uFocus.value += (focused - shared.uFocus.value) * ease; shared.uMark.value += (marked - shared.uMark.value) * ease;
 time = shared.uT.value = t; shared.uNight.value = night; shared.uPower.value = power;
      // Light adds up softly at night, and covers what is behind it by day.
      arcs.blendDst = night > .5 ? T.OneMinusSrcColorFactor : T.OneMinusSrcAlphaFactor; shared.uView.value.set(w, h); group.visible = power > .01; },
  };
}
