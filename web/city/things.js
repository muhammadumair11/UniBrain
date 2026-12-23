// Record objects: every record type is ONE kind of object, the same everywhere in the city.
// Each stands on y=0 at the origin, faces +z, and stays inside a disc of radius .9.
import * as T from 'three';
import {PAL as P, rng} from './kit.js';

const PI = Math.PI, BRASS = '#dba63f', OLDBRASS = '#a9772d', STEEL = '#a9bac6', TERRA = '#cf6f45', LEAF = '#4f9a55', CARD = '#c99a62', PALE = '#b4c6d9', TICK = '#3fae5a', HOT = '#e5533d';

// ---- small helpers on top of the kit ----
/** everything fn draws is moved, turned (yaw, then pitch, then roll) and scaled */
const turn = (k, { x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0, s = 1, sx = s, sy = s, sz = s }, fn) => {
  const old = k.m;
  k.m = old.clone().multiply(new T.Matrix4().compose(new T.Vector3(x, y, z), new T.Quaternion().setFromEuler(new T.Euler(rx, ry, rz, 'YXZ')), new T.Vector3(sx, sy, sz)));
  fn(k); k.m = old;
};
const up = new T.Vector3(0, 1, 0);
/** tapered rod from a to b (ra at a, rb at b), cheaper than kit.rod */
const limb = (k, a, b, ra, c, seg = 6, rb = ra) => {
  const A = new T.Vector3(...a), B = new T.Vector3(...b), L = A.distanceTo(B), e = new T.Euler().setFromQuaternion(new T.Quaternion().setFromUnitVectors(up, B.clone().sub(A).normalize()), 'YXZ'), m = A.add(B).multiplyScalar(.5);
  k.cyl(rb, ra, L, c, m.x, m.y - L / 2, m.z, seg, e.x, e.y, e.z);
};
/** disc or tube whose axis runs along z, from z0 to z0+len; y is its CENTRE */
const tubeZ = (k, r1, r2, len, c, x, y, z0, seg = 12) => k.cyl(r1, r2, len, c, x, y - len / 2, z0 + len / 2, seg, PI / 2);
/** whatever fn draws becomes glass, which lights up at night */
const glow = (k, fn) => { const s = k.solids; k.solids = k.panes; fn(k); k.solids = s; };
/** flat triangle, base w at y=0, point at y=h, thin along z */
const tri = (k, w, h, d, c, x = 0, y = 0, z = 0) => k.gable(d, h, w, c, x, y, z, PI / 2);
const flag = (k, x, y, z, w, h, c, dir = 1, d = .028) => { let px = x; for (let i = 0; i < 3; i++) { const a = (i % 2 ? -.4 : .4) * dir, s = w / 3; k.box(s + .012, h, d, c, px + dir * s * .46, y, z, a); px += dir * s * .92; } };
/** written lines on something that faces +z */
const lines = (k, x, y, z, w, n, gap, c = P.slate, h = .028) => { for (let i = 0; i < n; i++) { const l = w * [1, .86, .95, .6, .9][i % 5]; k.box(l, h, .016, c, x - (w - l) / 2, y - i * gap, z); } };
/** a tick mark facing +z; its low point sits at x,y */
const tick = (k, s, c, x, y, z, d = s * .22) => turn(k, { x, y, z, rz: -.7 }, () => { k.box(s * .24, s, d, c, 0, 0, 0); k.box(s * .5, s * .24, d * .94, c, -s * .3, 0, 0); });
/** five-pointed star facing +z, centred on x,y */
const star = (k, s, d, c, x, y, z) => { for (let i = 0; i < 5; i++) turn(k, { x, y, z, rz: i * PI * .4 }, () => tri(k, s * .78, s, d + i * .003, c)); };
const clamp = v => Math.max(0, Math.min(1, v));

// ---- people ----
const SKIN = ['#f6cfae', '#ecb98e', '#d99a6c', '#c07f50', '#9c6039', '#774528', '#59331f'];
const HAIR = ['#2a211f', '#3a2720', '#5b3a26', '#8a5a34', '#c98f4a', '#b5532f'], GREY = ['#d9d9dc', '#a9abb3', '#f1efe9'];
const TOPS = [P.brick, P.orange, P.yellow, P.teal, P.blue, P.navy, P.green, P.rose, P.plum, P.cream, P.lilac, P.pink, P.sky, P.pine];
const LEGS = [P.navy, P.slate, '#8a6a4c', P.ink, P.deepteal, '#c9ad84', '#47618c'];

export function figure(k, { seed = 1, pose = 'stand', flat = '' } = {}) {
  const r = rng(seed * 13 + 5), C = c => flat || c, base = k.solids.length;
  const room = n => k.solids.slice(base).reduce((a, g) => a + g.attributes.position.count / 3, 0) + n <= 499;
  const skin = C(r.pick(SKIN)), old = r() < .24, hair = C(r.pick(old ? GREY : HAIR));
  const top = r.pick(TOPS); let low = r.pick(LEGS); if (low === top) low = '#8a6a4c';
  const topC = C(top), lowC = C(low), acc = C(r.pick(TOPS.filter(c => c !== top))), shoe = C(r.pick([P.white, P.brick, P.darkwood, P.ink, P.yellow]));
  const outfit = r.pick(['shirt', 'shirt', 'jumper', 'coat', 'dress', 'skirt', 'tunic', 'vest', 'dungarees']), wide = r.range(.92, 1.16), tall = r.range(.93, 1.04) * (old ? .97 : 1);
  const style = r.pick(['short', 'short', 'side', 'long', 'bob', 'bun', 'afro', 'curls', 'tail', 'braids', 'bald', 'scarf', 'scarf', 'beanie', 'cap', 'sunhat']);
  const specs = r() < .3, beard = !['long', 'bob', 'bun', 'tail', 'braids', 'scarf', 'sunhat'].includes(style) && !['dress', 'skirt'].includes(outfit) && r() < .5, bag = r() < .4 ? r.pick(['back', 'satchel', 'tote']) : '', bare = r() < .4 && outfit !== 'coat';
  const sit = pose === 'sit', walk = pose === 'walk', b = sit ? .5 : .55;
  turn(k, { sx: tall * wide, sy: sit ? 1 : tall, sz: tall }, () => {
    // legs and shoes
    const gown = outfit === 'dress' || outfit === 'skirt', legC = gown ? (bare ? skin : lowC) : lowC, gownC = outfit === 'dress' ? topC : acc;
    for (const s of [-1, 1]) {
      const x = s * .085;
      if (sit) { limb(k, [x, b + .02, -.02], [x, b + .02, .3], .07, legC, 4, .062); limb(k, [x, b + .05, .29], [x, .05, .31], .06, legC, 4, .05); k.box(.115, .075, .2, shoe, x, 0, .345); }
      else { const f = walk ? s * .17 : 0; limb(k, [x, b, 0], [x, walk && s < 0 ? .1 : .05, f], .072, legC, 5, .054); turn(k, { x, y: walk && s < 0 ? .07 : 0, z: f, rx: walk ? (s < 0 ? .45 : -.0) : 0, ry: walk ? 0 : s * .22 }, () => k.box(.115, .075, .2, shoe, 0, 0, .035)); }
    }
    if (gown) sit ? k.box(.36, .15, .36, gownC, 0, b - .05, .13) : k.cyl(.15, outfit === 'dress' ? .27 : .25, outfit === 'dress' ? .42 : .3, gownC, 0, outfit === 'dress' ? .2 : .32, 0, 8);
    // body
    turn(k, { y: b - .05, sz: .78 }, () => {
      const long = outfit === 'coat' || outfit === 'tunic';
      if (long && !sit) k.cyl(.17, .215, .24, topC, 0, -.18, 0, 8);
      k.cyl(.185, .165, .42, topC, 0, 0, 0, 8); k.cyl(.075, .185, .075, topC, 0, .42, 0, 8);
      if (outfit === 'jumper') k.cyl(.197, .192, .1, acc, 0, .23, 0, 8);
      if (outfit === 'coat') k.box(.09, .39, .03, acc, 0, .02, .165);
      if (outfit === 'vest') { k.box(.12, .4, .03, C(P.paper), 0, .01, .165); k.box(.035, .26, .02, acc, 0, .13, .182); }
      if (outfit === 'dungarees') { k.box(.22, .24, .04, lowC, 0, .02, .165); if (!sit) k.cyl(.172, .172, .1, lowC, 0, -.01, 0, 8); }
      if (outfit === 'tunic') k.box(.035, .15, .025, acc, 0, .26, .168);
    });
    // arms
    const sh = b + .335, arm = (s, el, hand) => { limb(k, [s * .185, sh, 0], el, .056, topC, 4, .05); limb(k, el, hand, .046, bare ? skin : topC, 4, .04); k.ball(.052, skin, hand[0], hand[1] - .052, hand[2], 1, 1, 1, 5); };
    const rest = s => sit ? arm(s, [s * .25, b + .13, .07], [s * .12, b + .11, .25]) : walk ? arm(s, [s * .25, b + .13, -s * .09], [s * .23, b, -s * .19 + .06]) : arm(s, [s * .255, b + .13, -.01], [s * .23, b - .07, .06]);
    rest(-1);
    if (pose === 'wave') arm(1, [.33, b + .42, .03], [.37, b + .68, .06]); else if (pose === 'point') arm(1, [.24, b + .3, .17], [.25, b + .4, .4]); else rest(1);
    // head
    const hy = b + .66; turn(k, { y: hy, sx: 1 / Math.sqrt(wide) }, () => {
      k.box(.12, .1, .12, skin, 0, -.24, 0);
      k.ball(.2, skin, 0, -.21, 0, .96, 1.05, .94, 8);
      const cap = (c, s = 1, y = .075, z = -.06, tilt = -.42, n = 8) => turn(k, { y, z, rx: tilt }, () => k.ball(.212 * s, c, 0, -.212 * s, 0, 1, 1, 1, n));
      if (style === 'scarf') { cap(acc, 1.1, .035, -.055); k.cyl(.13, .235, .2, acc, 0, -.32, -.01, 8); }
      else if (style === 'bald') k.ball(.205, hair, 0, -.17, -.035, 1, .55, .95, 6);
      else if (style === 'afro') cap(hair, 1.32, .15, -.11);
      else if (style === 'beanie') { cap(acc, 1.0, .09, -.03, 0); k.cyl(.212, .22, .08, C(acc === P.cream ? P.brick : P.cream), 0, .06, -.015, 7, -.12); k.box(.09, .085, .09, C(P.cream), 0, .285, -.03, .5); }
      else if (style === 'cap') { cap(acc, 1.0, .09, -.03, 0); k.box(.25, .03, .16, acc, 0, .115, .2, 0, -.05); k.ball(.2, hair, 0, -.13, -.055, 1, .6, .9, 5); }
      else if (style === 'sunhat') { k.cyl(.3, .32, .03, C(P.sand), 0, .115, -.05, 9, -.3); k.cyl(.14, .19, .14, C(P.sand), 0, .13, -.06, 7, -.3); k.ball(.215, hair, 0, -.2, -.055, 1, .9, .92, 5); }
      else {
        cap(hair);
        if (style === 'side') k.box(.22, .075, .11, hair, .04, .125, .115, 0, .3, -.22);
        if (style === 'long') k.cyl(.17, .15, .34, hair, 0, -.36, -.095, 6);
        if (style === 'bob') { k.box(.08, .2, .17, hair, -.175, -.17, -.02); k.box(.08, .2, .17, hair, .175, -.17, -.02); k.box(.3, .2, .1, hair, 0, -.17, -.15); }
        if (style === 'bun') k.ball(.095, hair, 0, .24, -.12, 1, 1, 1, 6);
        if (style === 'tail') { limb(k, [0, .08, -.2], [0, -.24, -.3], .07, hair, 5, .03); k.box(.09, .05, .06, acc, 0, .06, -.23); }
        if (style === 'braids') for (const s of [-1, 1]) { limb(k, [s * .17, -.02, -.06], [s * .19, -.36, .05], .05, hair, 5, .03); }
        if (style === 'curls') for (const [x, y, z] of [[-.12, .15, .06], [.02, .21, .05], [.14, .14, .02]]) if (room(56)) k.ball(.085, hair, x, y - .05, z, 1, 1, 1, 5);
      }
      const ink = C('#2a211f');
      if (specs && room(72)) { for (const s of [-1, 1]) { k.box(.1, .085, .02, C(P.ink), s * .072, -.035, .163); k.box(.068, .055, .02, C('#dff1f5'), s * .072, -.02, .169); k.box(.026, .04, .02, ink, s * .07, -.014, .175); } }
      else for (const s of [-1, 1]) k.box(.032, .05, .03, ink, s * .07, -.02, .158);
      if (room(12)) k.box(.04, .05, .045, skin, 0, -.055, .18);
      if (beard && room(36)) k.ball(.13, hair, 0, -.225, .075, 1.05, .62, .8, 6);
      else if (room(12)) k.box(.07, .016, .02, C('#9c4a40'), 0, -.095, .16);
    });
    // things carried
    if (bag === 'back' && room(24)) { k.box(.27, .33, .13, acc, 0, b + .02, -.2); k.box(.2, .13, .06, C(P.darkwood), 0, b + .05, -.28); }
    if (bag === 'satchel' && room(24)) { k.box(.07, .17, .22, C(P.darkwood), .235, b - .14, -.03); k.box(.035, .5, .02, C(P.darkwood), .03, b - .06, .158, 0, 0, .62); }
    if (bag === 'tote' && !sit && !walk && room(24)) { k.box(.05, .2, .22, C(P.cream), -.25, b - .34, .06); k.box(.02, .09, .1, C(P.clay), -.25, b - .16, .06); }
    if (old && !walk && !sit && pose === 'stand' && room(32)) { limb(k, [.27, .014, .16], [.245, b - .05, .09], .018, C(P.darkwood), 4); k.box(.03, .03, .12, C(P.darkwood), .245, b - .05, .1); }
  });
}

function person(k, r, { seed, status }) {
  const un = status === 'unconfirmed', [a, b] = un ? [PALE, PALE] : r.pick([[P.brick, P.cream], [P.deepteal, P.yellow], [P.plum, P.pink], [P.navy, P.sky], [P.pine, P.sand]]);
  k.cyl(.62, .64, .035, a, 0, 0, 0, 18); k.cyl(.5, .5, .02, b, 0, .035, 0, 18); k.cyl(.4, .4, .018, a, 0, .055, 0, 18);
  k.at(0, .073, 0, 0, () => figure(k, { seed, pose: r.pick(['stand', 'stand', 'wave', 'point']), flat: un ? PALE : '' }));
}

// ---- work ----
const mug = (k, x, y, z, c) => { k.cyl(.055, .05, .11, c, x, y, z, 8); k.cyl(.042, .042, .006, P.darkwood, x, y + .108, z, 8); k.box(.045, .06, .02, c, x + .07, y + .025, z); };
function desk(k, bare) {
  const w = bare ? '#a98a6c' : P.wood, d = bare ? '#7d6350' : P.darkwood;
  k.box(1.36, .07, .66, w, 0, .68, -.2);
  k.box(.38, .64, .54, d, -.44, .04, -.2); k.box(.36, .04, .5, P.ink, -.44, 0, -.2);
  for (const y of [.1, .29, .48]) { k.box(.32, .16, .03, w, -.44, y, .075); k.box(.1, .025, .025, BRASS, -.44, y + .08, .1); }
  k.box(.07, .68, .54, d, .6, 0, -.2); k.box(.8, .26, .05, d, .16, .42, -.42);
}
const stool = (k, x, z, c) => { k.cyl(.19, .17, .08, c, x, .4, z, 12); k.cyl(.03, .03, .34, STEEL, x, .06, z, 6); k.cyl(.05, .17, .06, P.ink, x, 0, z, 8); };
function lamp(k, x, y, z, on) {
  k.cyl(.09, .1, .035, HOT, x, y, z, 10); limb(k, [x, y + .03, z], [x - .08, y + .32, z - .03], .016, P.ink, 5); limb(k, [x - .08, y + .32, z - .03], [x + .13, y + .54, z + .03], .016, P.ink, 5);
  turn(k, { x: x + .16, y: y + .5, z: z + .05, rz: .45, rx: -.15 }, () => { k.cyl(.045, .14, .16, HOT, 0, -.05, 0, 10); if (on) glow(k, () => k.ball(.095, '#ffe9a0', 0, -.15, 0, 1, .9, 1, 8)); else k.cyl(.11, .11, .02, '#efe3c6', 0, -.065, 0, 10); });
}
function task(k, r, { status }) {
  const seatC = r.pick([P.teal, P.orange, P.blue, P.rose, P.green]), dropped = status === 'dropped'; desk(k, dropped); const Y = .75;
  if (!dropped) stool(k, .3, .42, seatC);
  if (status === 'doing') {
    lamp(k, -.5, Y, -.36, true);
    k.box(.46, .025, .3, STEEL, .08, Y, -.12); k.box(.4, .012, .14, P.ink, .08, Y + .025, -.16);
    turn(k, { x: .08, y: Y + .02, z: -.27, rx: -.25 }, () => { k.box(.46, .32, .025, STEEL, 0, 0, 0); k.pane(.4, .25, 0, .035, .012, 0, '#c9f0f2'); k.box(.2, .03, .02, P.teal, -.07, .21, .04); k.box(.26, .02, .02, P.slate, -.04, .155, .04); k.box(.17, .02, .02, P.slate, -.085, .11, .04); });
    [[-.38, -.02, .3], [-.3, .03, -.15], [.5, -.02, -.25]].forEach(([x, z, a], i) => { k.box(.2, .012, .27, P.paper, x, Y + i * .013, z, a); });
    k.box(.12, .008, .02, P.brick, -.31, Y + .025, -.04, -.15); k.box(.12, .008, .02, P.slate, -.3, Y + .025, .02, -.15);
    mug(k, .5, Y, -.36, P.yellow); k.box(.18, .012, .012, P.orange, .5, Y + .038, -.02, .7);
  } else if (status === 'done') {
    k.cyl(.27, .3, .06, P.cream, .02, Y, -.2, 14); turn(k, { x: .02, y: Y + .02, z: -.2 }, () => tick(k, .78, TICK, -.08, .06, 0, .17));
  } else if (dropped) {
    turn(k, { x: .02, y: Y, z: -.2, ry: .16 }, () => { k.box(.66, .4, .44, CARD, 0, 0, 0); k.box(.68, .045, .46, '#b78650', 0, .385, 0); k.box(.12, .012, .47, '#e9d9b4', 0, .426, 0); k.box(.12, .15, .014, '#e9d9b4', 0, .285, .234); k.box(.71, .03, .51, P.brick, 0, .26, 0);
      k.box(.03, .44, .495, P.brick, .2, 0, 0); turn(k, { x: .2, y: .23, z: .268, rz: .16 }, () => { k.box(.2, .25, .025, P.stone, 0, -.21, 0); k.box(.12, .025, .015, P.slate, 0, -.08, .014); k.box(.12, .025, .015, P.slate, 0, -.14, .014); }); });
  } else {
    lamp(k, -.5, Y, -.36, false); k.cyl(.06, .055, .13, P.deepteal, .54, Y, -.4, 8); [[-.02, P.yellow], [.02, P.brick]].forEach(([d, c]) => limb(k, [.54 + d / 2, Y + .06, -.4], [.54 + d * 2.4, Y + .27, -.4 + d], .014, c, 5));
    if (status === 'todo') { k.box(.46, .035, .36, P.darkwood, .08, Y, -.17); k.box(.4, .045, .3, P.paper, .08, Y + .035, -.17); k.box(.42, .02, .33, P.yellow, .08, Y + .08, -.165); k.box(.13, .02, .06, P.yellow, .2, Y + .08, -.35); k.box(.18, .012, .07, P.paper, .04, Y + .1, -.15); }
    else { k.box(.44, .035, .3, STEEL, .05, Y, -.2); k.box(.07, .008, .05, P.white, .05, Y + .035, -.2); k.box(.19, .012, .26, P.paper, .44, Y, -.1, -.2); }
  }
}

// ---- books, talks, papers ----
/** open book facing +z, spine on x=0, foot of the pages at y=0 */
function book(k, w, h, t, cover, ribbon, writing) {
  k.box(.09, h + .05, .05, cover, 0, -.025, .0);
  for (const s of [-1, 1]) turn(k, { x: s * .02, ry: -s * .2 }, () => {
    k.box(w + .05, h + .06, .035, cover, s * (w / 2 + .02), -.03, .0); k.box(w, h, t, P.paper, s * w / 2, 0, t / 2 + .015); k.box(w * .9, h - .012, t * .5, '#fffdf7', s * w * .45, .006, t + .02);
    writing(k, s, t * 1.25 + .022, w * .9);
  });
  if (ribbon) { k.box(.05, h * .98, .03, ribbon, 0, .02, t * 1.25); k.box(.05, .26, .025, ribbon, 0, -.23, t * .9, 0, -.12); }
}
const SOURCES = { __proto__: null,
  podcast(k, r) {
    const c = r.pick([P.brick, P.teal, P.plum, P.blue]);
    k.cyl(.36, .4, .07, P.ink, 0, 0, 0, 16); k.cyl(.1, .16, .06, STEEL, 0, .07, 0, 10); k.cyl(.035, .035, .88, STEEL, 0, .1, 0, 8); k.cyl(.055, .055, .08, P.ink, 0, .6, 0, 8);
    k.box(.5, .05, .06, P.ink, 0, .92, 0); for (const s of [-1, 1]) k.box(.05, .42, .072, P.ink, s * .245, .94, 0);
    k.cyl(.17, .17, .34, STEEL, 0, 1.18, 0, 14); k.ball(.18, '#d6dee4', 0, 1.35, 0, 1, 1, 1, 12); k.cyl(.17, .08, .13, c, 0, 1.0, 0, 14); k.cyl(.19, .19, .06, c, 0, 1.25, 0, 14); for (const y of [1.36, 1.43]) k.cyl(.182, .182, .025, P.slate, 0, y, 0, 14);
    turn(k, { x: .42, z: .3, ry: .3 }, () => { k.box(.36, .2, .16, P.ink, 0, 0, 0); k.pane(.28, .12, 0, .04, .065, 0, '#ff9a78'); });
    limb(k, [0, .1, .1], [.3, .03, .28], .014, P.ink, 4);
  },
  talk(k, r) {
    const c = r.pick([P.teal, P.brick, P.plum]);
    k.box(1.2, .12, .95, P.sand, 0, 0, 0); k.box(1.1, .03, .85, c, 0, .12, 0);
    k.pyramid(.66, .78, .5, P.wood, 0, .15, -.02, 0, .82); k.box(.72, .06, .5, P.darkwood, 0, .15, -.02);
    turn(k, { y: .93, z: -.02, rx: .24 }, () => { k.box(.84, .07, .54, P.darkwood, 0, 0, 0); k.box(.34, .02, .3, P.paper, .06, .07, .02); k.box(.24, .008, .03, P.slate, .06, .09, -.05); k.box(.24, .008, .03, P.slate, .06, .09, .04); });
    turn(k, { y: .52, z: .235, rx: -.07 }, () => { tubeZ(k, .16, .16, .04, BRASS, 0, 0, 0, 14); tubeZ(k, .1, .1, .055, c, 0, 0, 0, 10); });
    limb(k, [-.26, .98, -.2], [-.26, 1.24, -.12], .016, P.ink, 5); limb(k, [-.26, 1.24, -.12], [-.2, 1.36, .02], .016, P.ink, 5); k.ball(.07, P.ink, -.19, 1.33, .05, 1, 1.1, 1, 8);
    k.cyl(.05, .045, .13, P.sky, .33, 1.02, -.12, 8);
  },
  article(k, r) {
    const c = r.pick([P.brick, P.teal, P.blue]);
    k.box(.96, .1, .66, P.darkwood, 0, 0, -.02);
    k.box(.9, 1.2, .06, c, 0, .1, -.3); for (const s of [-1, 1]) k.box(.05, 1.12, .52, c, s * .44, .1, -.05);
    k.box(1.02, .07, .52, P.cream, 0, 1.27, -.1, 0, .14); 
    const paper = (y, z, hot) => turn(k, { y, z, rx: -.32 }, () => { k.box(.76, .5, .07, P.paper, 0, 0, 0); k.box(.7, .08, .02, P.ink, 0, .39, .037); k.box(.32, .2, .02, hot, -.18, .14, .037); for (const i of [0, 1, 2]) k.box(.3, .028, .02, P.slate, .19, .29 - i * .07, .037); k.box(.7, .028, .02, P.slate, 0, .07, .037); });
    k.box(.84, .05, .3, P.wood, 0, .56, -.1); paper(.62, -.03, P.orange); k.box(.835, .07, .1, P.wood, 0, .56, .1);
    k.box(.84, .05, .4, P.wood, 0, .1, .06); paper(.16, .13, P.sky); k.box(.835, .09, .05, P.wood, 0, .1, .28);
  },
  course(k, r) {
    for (const s of [-1, 1]) { k.box(.08, 1.52, .08, P.wood, s * .66, .06, -.1); k.box(.1, .07, .62, P.darkwood, s * .66, 0, -.1); k.ball(.055, BRASS, s * .66, 1.57, -.1, 1, 1, 1, 6); }
    k.box(1.3, .9, .07, P.wood, 0, .56, -.1); k.box(1.18, .78, .04, '#2f6350', 0, .62, -.075); k.box(1.2, .045, .16, P.wood, 0, .5, 0);
    k.box(.5, .035, .02, P.white, -.24, 1.24, -.052); k.box(.34, .025, .02, P.yellow, -.32, 1.16, -.052);
    for (const [x, h, c] of [[-.42, .16, P.pink], [-.28, .26, P.yellow], [-.14, .36, P.sky]]) k.box(.09, h, .02, c, x, .72, -.052);
    k.box(.46, .02, .02, P.white, -.28, .69, -.052);
    turn(k, { x: .3, y: .74, z: -.052 }, () => { limb(k, [-.18, 0, 0], [0, .34, 0], .014, P.white, 4); limb(k, [0, .34, 0], [.18, 0, 0], .014, P.white, 4); limb(k, [.18, 0, 0], [-.18, 0, 0], .014, P.white, 4); });
    k.box(.1, .025, .025, P.white, -.3, .545, .02, .3); k.box(.08, .025, .025, P.pink, -.12, .545, .03, -.2); k.box(.16, .06, .07, P.slate, .34, .545, .02);
    turn(k, { x: .3, z: .5 }, () => { k.box(.36, .07, .26, P.brick, 0, 0, 0, .2); k.box(.32, .06, .23, P.yellow, 0, .07, 0, -.1); k.ball(.085, HOT, 0, .13, 0, 1, .9, 1, 8); k.box(.02, .05, .02, P.darkwood, 0, .27, 0); });
  },
};
function source(k, r, { status }) {
  if (SOURCES[status]) return SOURCES[status](k, r);
  const c = r.pick([P.brick, P.teal, P.navy, P.plum, P.pine]);
  k.box(.74, .08, .6, P.darkwood, 0, 0, -.04); k.box(.56, .07, .46, P.wood, 0, .08, -.04); k.pyramid(.3, .68, .26, P.wood, 0, .15, -.06, 0, .7); k.box(.34, .06, .3, BRASS, 0, .76, -.06);
  turn(k, { y: .84, z: .2, rx: -.98 }, () => {
    k.box(1.16, .72, .06, P.darkwood, 0, -.06, 0); k.box(1.18, .07, .16, P.wood, 0, -.1, .06);
    turn(k, { y: .02, z: .05 }, () => book(k, .5, .6, .13, c, P.orange, (k, s, z, w) => { lines(k, s * w * .52, .47, z, w * .74, s < 0 ? 5 : 2, .085); if (s > 0) { k.box(w * .7, .2, .016, P.sky, s * w * .52, .1, z); tri(k, w * .5, .13, .02, P.pine, s * w * .5, .1, z + .004); k.box(.05, .05, .02, P.yellow, s * w * .72, .22, z + .009); } }));
  });
}

function claim(k, r, { level }) {
  const known = level !== undefined && level !== null, l = known ? clamp(level) : .82, off = 1 - l, c = r.pick([P.teal, P.brick, P.blue, P.plum, P.green]), top = .52, side = 1, shift = r() * 5 | 0;
  const cols = [P.orange, P.teal, P.yellow, P.brick, P.blue], w0 = .34 + l * .28; let x = 0;
  const xs = [0, -.1, .06, .1];
  for (let i = 0; i < 4; i++) { x = xs[i] * off * 1.1; k.box(w0 - i * .035, .13, .3 - i * .012, cols[(i + shift) % 5], x, i * .13, .06, (i % 2 ? 1 : -1) * off * .35); }
  const rz = -off * .45 * side, rx = -.1, m = new T.Matrix4().compose(new T.Vector3(x * .6, top, .02), new T.Quaternion().setFromEuler(new T.Euler(rx, 0, rz, 'YXZ')), new T.Vector3(1, 1, 1)), at = (...p) => new T.Vector3(...p).applyMatrix4(m).toArray();
  turn(k, { x: x * .6, y: top, z: .02, rx, rz }, () => {
    k.box(.92, .06, .17, P.wood, 0, 0, .02); k.box(.98, .74, .06, P.darkwood, 0, .06, 0); k.box(1.02, .07, .09, BRASS, 0, .77, 0); k.box(1.02, .07, .09, BRASS, 0, .06, 0); for (const s of [-1, 1]) k.box(.07, .64, .09, BRASS, s * .475, .13, 0);
    k.box(.88, .64, .03, P.paper, 0, .13, .025); k.box(.1, .3, .02, c, -.33, .4, .038); lines(k, .09, .62, .038, .56, 3, .1, P.ink, .042); lines(k, 0, .24, .038, .7, 1, 0, c, .06);
    k.box(.1, .13, .06, P.wood, 0, .84, -.02);
  });
  limb(k, at(0, .86, -.05), [0, .014, -.62], .032, P.wood, 6); for (const s of [-1, 1]) limb(k, at(s * .36, .74, -.045), [s * .5, .014, -.2], .032, P.wood, 6);
  if (known && l < .5) { limb(k, [.68, .012, .3], at(.44, .3, .06), .02, HOT, 5); }
}

function decision(k, r, { status }) {
  const open = status === 'open', hot = r.pick([HOT, P.orange, TICK, P.blue]);
  k.cyl(.36, .42, .1, P.stone, 0, 0, 0, 10); k.cyl(.26, .32, .08, '#c4c1b8', 0, .1, 0, 10); k.cyl(.06, .075, 1.72, P.darkwood, 0, .16, 0, 8); k.cyl(.1, .08, .05, BRASS, 0, 1.88, 0, 8); k.ball(.085, BRASS, 0, 1.92, 0, 1, 1, 1, 8);
  const pick = 1 + (r() * 2 | 0), yaw = [.25, 1.0, .85, .35], dirs = [-1, 1, -1, 1];
  for (let i = 0; i < 4; i++) { const on = !open && i === pick, c = open ? P.yellow : on ? hot : '#ddd5c4', L = on ? .66 : .5, h = on ? .25 : .19, d = on ? .085 : .06;
    turn(k, { y: 1.52 - i * .29 + (on ? .015 : .03), ry: yaw[i] + (dirs[i] < 0 ? PI : 0) }, () => { k.box(L, h, d, c, L / 2 - .1, 0, .0); turn(k, { x: L - .1, y: h / 2, rz: -PI / 2 }, () => tri(k, h * 1.35, on ? .2 : .15, d * .98, c)); 
      const f = open ? P.brick : on ? P.white : '#b9b1a0'; for (const s of [-1, 1]) k.box(L * .5, .035, .012, f, L * .45, h / 2 - .017, s * (d / 2 + .003)); }); }
  // a little grass and two flowers at the foot
  for (const [x, z, c] of [[.3, .22, P.pink], [-.28, .26, P.yellow], [.05, .36, P.white]]) { k.cone(.07, .16, LEAF, x, .08, z, 5); k.ball(.045, c, x + .02, .2, z + .01, 1, 1, 1, 5); }
}

function prediction(k, r, { status, level }) {
  const done = status === 'resolved', e = done ? -.24 : .16 + (level === undefined || level === null ? .55 : clamp(level)) * 1.14, yaw = 1.72, H = 1.12;
  for (const i of [0, 1, 2]) { const a = yaw + i * PI * 2 / 3, p = [Math.sin(a) * .6, .02, Math.cos(a) * .6]; limb(k, p, [Math.sin(a) * .05, H - .14, Math.cos(a) * .05], .03, P.darkwood, 6, .045); k.cyl(.045, .06, .07, BRASS, p[0], 0, p[2], 6); limb(k, [Math.sin(a) * .33, .47, Math.cos(a) * .33], [0, .44, 0], .014, OLDBRASS, 4); }
  k.cyl(.09, .11, .1, OLDBRASS, 0, H - .2, 0, 10); k.cyl(.05, .05, .12, BRASS, 0, H - .11, 0, 8);
  turn(k, { y: H, ry: yaw, rx: -e }, () => {
    k.box(.27, .1, .1, OLDBRASS, 0, -.05, 0);
    tubeZ(k, .115, .095, .5, P.deepteal, 0, 0, -.12, 12); tubeZ(k, .135, .135, .06, BRASS, 0, 0, -.14, 12); tubeZ(k, .075, .075, .34, BRASS, 0, 0, -.46, 10); tubeZ(k, .1, .055, .1, P.ink, 0, 0, -.55, 10);
    tubeZ(k, .15, .13, .24, BRASS, 0, 0, .36, 12); tubeZ(k, .172, .172, .05, OLDBRASS, 0, 0, .6, 12); glow(k, () => tubeZ(k, .14, .14, .02, '#a9dcf0', 0, 0, .635, 12));
    tubeZ(k, .03, .03, .3, BRASS, 0, .175, -.1, 6); k.box(.03, .08, .03, OLDBRASS, 0, .1, .02);
  });
  if (done) { limb(k, [-.6, .03, -.34], [-.6, 1.98, -.34], .022, P.cream, 6); k.cyl(.08, .1, .05, P.stone, -.6, 0, -.34, 8); flag(k, -.6, 1.58, -.34, .52, .34, TICK, 1); k.ball(.04, BRASS, -.6, 1.95, -.34, 1, 1, 1, 5); }
}

function idea(k, r) {
  const pot = r.pick([TERRA, P.teal, P.blue, P.rose]);
  k.cyl(.38, .36, .04, P.sand, 0, 0, 0, 10); k.cyl(.31, .22, .4, pot, 0, .04, 0, 10); k.cyl(.36, .34, .1, pot, 0, .4, 0, 10); k.cyl(.3, .3, .03, '#5a3b2a', 0, .475, 0, 10); k.cyl(.295, .284, .07, P.cream, 0, .2, 0, 10);
  const pts = [[0, .49, 0], [-.05, .74, .02], [.03, .98, 0], [.0, 1.17, 0]]; for (let i = 0; i < 3; i++) limb(k, pts[i], pts[i + 1], .034, LEAF, 6);
  const leaf = (y, a, L, c) => turn(k, { y, ry: a }, () => { turn(k, { rx: .45 - PI / 2 }, () => { k.ball(.5 * L, c, 0, 0, 0, .46, 1, .15, 6); }); });
  leaf(.52, .7, .56, LEAF); leaf(.56, 2.6, .5, P.green); leaf(.6, 4.5, .56, P.lime); leaf(.78, 1.7, .34, P.lime); leaf(.84, 5.4, .32, LEAF);
  // the flower is a light bulb: screw thread, petals, glowing glass
  k.cyl(.12, .07, .06, LEAF, 0, 1.13, 0, 8); for (const [y, w] of [[1.18, .1], [1.225, .112]]) k.cyl(w, w, .035, BRASS, 0, y, 0, 10);
  for (let i = 0; i < 6; i++) turn(k, { y: 1.27, ry: i * PI / 3 + .3 }, () => turn(k, { z: .08, rx: .95 }, () => k.ball(.17, i % 2 ? P.orange : HOT, 0, -.03, 0, .6, 1, .2, 5)));
  glow(k, () => { k.cyl(.17, .09, .13, '#ffe27a', 0, 1.25, 0, 10); k.ball(.23, '#ffe27a', 0, 1.31, 0, 1, 1.04, 1, 10); });
}

function playbook(k, r) {
  const c = r.pick([HOT, P.blue, P.teal, P.orange]), dark = new T.Color(c).multiplyScalar(.72).getStyle();
  for (const x of [-.45, .45]) for (const z of [-.2, .2]) k.box(.12, .06, .12, P.ink, x, 0, z);
  k.box(1.16, .5, .6, c, 0, .06, 0); k.box(1.2, .06, .64, dark, 0, .53, 0); k.box(1.06, .04, .5, P.ink, 0, .565, 0);
  for (const y of [.11, .32]) { k.box(1.04, .17, .03, dark, 0, y, .305); k.box(.34, .035, .035, STEEL, 0, y + .085, .33); }
  k.box(.12, .14, .05, BRASS, 0, .49, .32); for (const s of [-1, 1]) k.box(.03, .07, .3, STEEL, s * .605, .3, 0);
  turn(k, { y: .59, z: -.3, rx: -.24 }, () => { // open lid with the checklist inside
    k.box(1.2, .8, .08, c, 0, 0, 0); k.box(1.08, .68, .03, dark, 0, .06, .035); k.box(.76, .66, .025, P.paper, .0, .07, .055); k.box(.3, .07, .04, STEEL, 0, .7, .07);
    for (let i = 0; i < 4; i++) { const y = .56 - i * .135; k.box(.09, .09, .02, i < 3 ? TICK : '#cfc7b4', -.27, y, .07); if (i < 3) tick(k, .1, P.white, -.275, y + .015, .082, .015); k.box([.42, .34, .4, .28][i], .035, .02, P.slate, -.14 + [.42, .34, .4, .28][i] / 2, y + .028, .07); }
  });
  // tools looking over the edge
  turn(k, { x: -.36, y: .5, z: .08, rz: .18 }, () => { k.cyl(.03, .035, .36, P.wood, 0, 0, 0, 6); k.box(.24, .09, .09, STEEL, .01, .34, 0); });
  turn(k, { x: .34, y: .5, z: .1, rz: -.2 }, () => { k.box(.06, .34, .03, STEEL, 0, 0, 0); k.box(.05, .11, .05, STEEL, -.05, .31, 0, 0, 0, .35); k.box(.05, .11, .05, STEEL, .05, .31, 0, 0, 0, -.35); });
  turn(k, { x: .06, y: .5, z: .12, rz: .06 }, () => { k.cyl(.045, .04, .2, P.yellow, 0, .12, 0, 8); k.cyl(.014, .014, .14, STEEL, 0, 0, 0, 5); });
}

function project(k, r, { status, seed }) {
  const c = r.pick([P.brick, P.teal, P.orange, P.blue, P.plum]), c2 = r.pick([P.cream, P.sand]), plan = status === 'planning', cloth = status === 'paused', done = status === 'done', Y = .6;
  k.box(1.24, .07, 1.0, P.wood, 0, Y - .07, 0); for (const x of [-.52, .52]) for (const z of [-.4, .4]) k.box(.08, .53, .08, P.darkwood, x, 0, z); k.box(1.06, .07, .82, P.darkwood, 0, .42, 0);
  if (plan) k.box(1.08, .02, .84, '#3f7fc0', 0, Y, 0); else { k.box(1.08, .05, .84, P.grass, 0, Y, 0); k.box(1.02, .02, .16, P.pavement, 0, Y + .045, .3); }
  const y = Y + .05, W = .46, D = .4, A = .74;
  if (plan) {
    for (const t of [-.4, -.2, .2, .4]) k.box(.012, .008, .8, P.sky, t * 1.2, Y + .018, 0); for (const t of [-.3, 0, .3]) k.box(1.04, .009, .012, P.sky, 0, Y + .018, t);
    turn(k, { x: -.08, y: Y + .02, z: -.08 }, () => { for (const x of [-1, 1]) for (const z of [-1, 1]) k.box(.045, A + .06, .045, HOT, x * W / 2, 0, z * D / 2); for (const h of [.24, .5, .76]) { for (const z of [-1, 1]) k.box(W, .035, .034, P.orange, 0, h, z * D / 2); for (const x of [-1, 1]) k.box(.034, .035, D, P.orange, x * W / 2, h, 0); } k.box(W - .04, .02, D - .04, '#f1dfc0', 0, .25, 0); });
    limb(k, [.4, Y, -.28], [.4, 1.72, -.28], .024, P.yellow, 4); limb(k, [.52, 1.6, -.28], [-.24, 1.6, -.14], .022, P.yellow, 4); k.box(.1, .09, .08, P.ink, .5, 1.52, -.28); limb(k, [-.16, 1.6, -.155], [-.16, 1.52, -.155], .008, P.ink, 4); k.box(.09, .035, .05, P.brick, -.16, 1.485, -.155);
    limb(k, [.05, Y + .05, .33], [.42, Y + .05, .27], .035, P.paper, 6);
  } else if (cloth) {
    const l = '#e9dfcf', l2 = '#d6c7b2';
    k.pyramid(.74, .52, .66, l, 0, y, 0, .08, .8); k.pyramid(.6, .36, .53, l, .0, y + .5, 0, .08, .86); k.pyramid(.52, .06, .46, l, 0, y + .855, 0, .08, .6);
    for (const [x, z, h, a] of [[-.33, .3, .46, .1], [.33, .27, .5, -.1], [.0, .33, .42, 0], [.36, -.02, .4, 0], [.33, -.28, .46, 0], [-.35, 0, .4, 0]]) k.cone(.1, h, l2, x, y, z, 6);
    k.box(.655, .045, .6, HOT, 0, y + .4, 0, .08); turn(k, { x: .07, y: y + .42, z: .33 }, () => { for (const s of [-1, 1]) { k.box(.13, .06, .03, HOT, s * .07, 0, .006 + s * .004, 0, 0, s * .4); k.box(.035, .17, .02, HOT, s * .04, -.16, s * .004, 0, 0, s * .22); } });
  } else {
    turn(k, { x: -.1, y, z: -.1 }, () => {
      k.box(W + .06, .05, D + .06, P.stone, 0, 0, 0); k.box(W, A, D, c, 0, .05, 0); k.box(W + .05, .05, D + .05, c2, 0, A + .05, 0); k.box(W * .5, .13, D * .55, c2, -.04, A + .1, -.02); k.gable(W * .56, .09, D * .66, P.deepteal, -.04, A + .23, -.02);
      for (const h of [.25, .43, .61]) { for (const x of [-.14, 0, .14]) k.pane(.09, .11, x, h, D / 2); for (const z of [-.1, .1]) k.pane(.1, .11, W / 2, h, z, PI / 2); }
      k.box(.13, .15, .03, P.darkwood, 0, .05, D / 2 + .01); k.box(.2, .03, .1, P.yellow, 0, .205, D / 2 + .04);
    });
    k.box(.24, .26, .3, c2, .33, y, -.16); k.gable(.28, .13, .36, P.brick, .33, y + .26, -.16); k.pane(.1, .1, .33, y + .1, -.02);
    for (const [x, z, s] of [[.42, .16, 1], [-.44, .16, .85]]) { k.cyl(.018, .022, .09, P.darkwood, x, y, z, 5); k.cone(.09 * s, .24 * s, P.pine, x, y + .07, z, 6); }
    if (done) { const a = [-.52, 1.6, .28], b = [.52, 1.6, .28], cs = [HOT, P.yellow, P.teal, P.pink, P.blue]; for (const p of [a, b]) { limb(k, [p[0], Y, p[2]], p, .02, P.cream, 5); k.ball(.04, BRASS, p[0], 1.59, p[2], 1, 1, 1, 5); }
      let last = a; for (let i = 1; i <= 6; i++) { const t = i / 6, q = [a[0] + 1.04 * t, 1.58 - .24 * 4 * t * (1 - t), .28]; limb(k, last, q, .009, P.ink, 3); if (i < 6 || 1) turn(k, { x: (last[0] + q[0]) / 2, y: (last[1] + q[1]) / 2, z: .28, rz: PI }, () => tri(k, .13, .15, .018, cs[i % 5])); last = q; } }
  }
}

// ---- places ----
function organization(k, r) {
  const c = r.pick([P.navy, P.brick, P.pine, P.plum, P.teal]), w = P.sand;
  k.box(1.5, .06, .72, P.stone, 0, 0, -.08); k.box(.36, .025, .42, P.pavement, 0, .06, .1);
  for (const s of [-1, 1]) { k.box(.36, .82, .42, w, s * .46, .06, -.1); k.box(.42, .07, .48, P.cream, s * .46, .84, -.1); k.box(.4, .1, .46, '#d2b98f', s * .46, .06, -.1); k.pyramid(.46, .36, .52, c, s * .46, .91, -.1); k.pane(.11, .2, s * .46, .44, .1); k.pane(.11, .2, .64, .44, -.1, PI / 2); k.ball(.035, BRASS, s * .46, 1.25, -.1, 1, 1, 1, 5); }
  k.box(.6, .3, .34, w, 0, .62, -.1); k.box(.66, .06, .4, P.cream, 0, .92, -.1); for (const x of [-.24, -.08, .08, .24]) k.box(.09, .09, .4, P.cream, x, .975, -.1);
  k.box(.5, .52, .05, '#4a3527', 0, .07, -.18); tubeZ(k, .25, .25, .05, '#4a3527', 0, .58, -.2, 12); for (const x of [-.15, 0, .15]) k.box(.025, .6, .03, BRASS, x, .07, -.13);
  tubeZ(k, .1, .1, .04, c, 0, .8, .07, 10); k.box(.055, .055, .03, P.yellow, 0, .775, .1, 0, 0, PI / 4);
  k.cyl(.02, .025, 1.3, P.white, 0, .98, -.1, 6); k.ball(.045, BRASS, 0, 2.26, -.1, 1, 1, 1, 6); flag(k, .01, 1.76, -.1, .66, .42, c, 1); flag(k, .004, 1.92, -.1, .675, .1, P.yellow, 1, .045);
}
function area(k, r) {
  const c = r.pick([P.teal, P.blue, P.brick, P.pine]);
  k.cyl(.74, .78, .1, P.brick, 0, 0, 0, 14); k.cyl(.68, .68, .03, '#6b4630', 0, .085, 0, 14);
  k.cyl(.09, .13, .2, P.ink, -.32, .1, -.14, 8); k.cyl(.035, .05, 1.5, P.ink, -.32, .28, -.14, 8); k.cyl(.07, .05, .05, P.ink, -.32, 1.7, -.14, 8); k.box(.3, .035, .035, P.ink, -.32, 1.52, -.14);
  glow(k, () => k.cyl(.15, .1, .26, '#ffeeb0', -.32, 1.75, -.14, 6)); k.cyl(.05, .19, .13, P.ink, -.32, 2.01, -.14, 6); k.ball(.04, BRASS, -.32, 2.12, -.14, 1, 1, 1, 5);
  for (const x of [-.12, .56]) { k.box(.06, 1.02, .06, P.cream, x, .1, .02); k.ball(.045, P.cream, x, 1.11, .02, 1, 1, 1, 5); }
  k.box(.8, .46, .06, c, .22, .56, .04); k.box(.66, .38, .02, P.cream, .22, .6, .075); // sign: a house, a tree
  k.box(.16, .13, .02, P.brick, .11, .66, .088); tri(k, .23, .1, .022, c, .11, .79, .088); k.box(.03, .1, .02, P.darkwood, .37, .66, .083); tubeZ(k, .075, .075, .02, P.green, .37, .81, .08, 8); 
  const cs = [P.pink, P.yellow, P.white, HOT, P.lilac, P.orange]; for (let i = 0; i < 9; i++) { const a = -.95 + i * .42 , R = i % 2 ? .56 : .42, x = Math.sin(a) * R, z = Math.cos(a) * R, h = r.range(.1, .2); k.cone(.075, h + .06, i % 2 ? LEAF : P.lime, x, .1, z, 5); k.ball(.06, cs[(i + 3) % 6], x, .12 + h, z, 1, .8, 1, 5); }
}
function goal(k, r) {
  const f = r.pick([HOT, P.orange, P.blue, P.plum]), H = 1.3, R = .72, rock = '#8c86a3';
  k.cyl(.84, .87, .07, P.grass, 0, 0, 0, 16);
  const snow = (R, H, x, z, seg, t) => { k.cone(R, H, rock, x, .06, z, seg); k.cone(R * t + .025, H * t + .03, P.white, x, .06 + H * (1 - t) , z, seg); };
  snow(R, H, -.04, -.08, 7, .36); snow(.36, .7, .48, -.16, 6, .3); snow(.36, .56, -.46, .16, 6, 0.28);
  k.cone(.25, .24, P.green, .42, .06, .4, 7); k.cone(.24, .22, P.lime, -.2, .06, .56, 7);
  // the path up zigzags inside the one flat face of the main peak that looks forward
  const on = (t, a) => { const f = PI / 7, rr = R * (1 - t) * Math.cos(f) / Math.cos(a - f) + .006; return [-.04 + Math.sin(a) * rr, .06 + H * t, -.08 + Math.cos(a) * rr]; };
  let was = on(.16, .3); [[.3, .74], [.43, .14], [.55, .74], [.66, .16], [.76, .7], [.86, .3]].forEach(([t, a]) => { const q = on(t, a); limb(k, was, q, .034, P.yellow, 4); was = q; });
  for (const [x, z, s] of [[.7, .22, 1], [-.62, .46, .9], [-.72, .1, .7], [.42, .62, .8]]) { k.cyl(.02, .025, .08, P.darkwood, x, .06, z, 5); k.cone(.085 * s, .26 * s, P.pine, x, .11, z, 6); }
  limb(k, [-.04, .06 + H - .08, -.08], [-.04, 1.94, -.08], .02, P.darkwood, 6); flag(k, -.03, 1.62, -.08, .46, .29, f, 1); k.ball(.04, BRASS, -.04, 1.92, -.08, 1, 1, 1, 5);
}
function value(k, r) {
  const e = r.pick(['sun', 'heart', 'star', 'leaf']), face = r.pick([P.teal, P.blue, HOT, P.plum]), s = '#f6ead3', d = '#e0c79c';
  k.cyl(.72, .76, .1, P.grass, 0, 0, 0, 16); k.cyl(.46, .5, .12, d, 0, .1, 0, 14); k.cyl(.27, .34, .72, s, 0, .2, 0, 12); k.cyl(.42, .3, .14, d, 0, .92, 0, 14); // a round column
  for (let i = 0; i < 7; i++) { const a = i * .9 + .3; k.ball(.07, [P.pink, P.yellow, P.white, P.lilac][i % 4], Math.sin(a) * .6, .1, Math.cos(a) * .6, 1, .8, 1, 5); }
  turn(k, { y: 1.42, z: .06, rx: -.5, sx: 2.35, sy: 2.35 }, () => { tubeZ(k, .232, .232, .05, BRASS, 0, 0, -.05, 18); tubeZ(k, .2, .2, .05, face, 0, 0, -.03, 18); // the compass, tipped towards the viewer
    if (e === 'sun') { tubeZ(k, .08, .08, .05, BRASS, 0, 0, 0, 12); for (let i = 0; i < 8; i++) turn(k, { rz: i * PI / 4 }, () => k.box(.028, .06, .04, BRASS, 0, .1, .02)); }
    if (e === 'heart') { for (const q of [-1, 1]) tubeZ(k, .062, .062, .054, BRASS, q * .05, .035, 0, 10); k.box(.115, .115, .05, BRASS, 0, -.065, .0255, 0, 0, PI / 4); }
    if (e === 'star') star(k, .15, .045, BRASS, 0, 0, .024);
    if (e === 'leaf') { for (const q of [-1, 1]) turn(k, { y: -.13, z: .03, rz: q * -.62 }, () => k.ball(.125, BRASS, 0, 0, 0, .46, 1, .22, 6)); k.box(.025, .12, .04, BRASS, 0, -.16, .015); } });
  for (let i = 0; i < 4; i++) turn(k, { y: 1.42, z: .06, rx: -.5, rz: i * PI / 2, sx: 2.35, sy: 2.35 }, () => k.box(.035, .05, .05, BRASS, 0, .215, -.03));
}
function aspiration(k, r) {
  const [a, b, c] = r.pick([[HOT, P.cream, P.yellow], [P.teal, P.cream, P.orange], [P.blue, P.yellow, P.cream], [P.plum, P.pink, P.cream], [P.orange, P.cream, P.teal]]);
  const prof = [[1.08, .13], [1.24, .29], [1.42, .43], [1.62, .52], [1.84, .54], [2.04, .46], [2.2, .31], [2.3, .13]];
  for (let i = 0; i < 7; i++) k.cyl(prof[i + 1][1], prof[i][1], prof[i + 1][0] - prof[i][0], [a, b, a, c, a, b, a][i], 0, prof[i][0], 0, 12); k.cyl(.08, .13, .04, c, 0, 2.3, 0, 8);
  k.box(.3, .2, .3, P.wood, 0, .56, 0); k.box(.35, .05, .35, P.darkwood, 0, .75, 0); k.box(.32, .035, .32, '#d79a62', 0, .64, 0); for (const x of [-1, 1]) for (const z of [-1, 1]) limb(k, [x * .14, .78, z * .14], [x * .1, 1.12, z * .1], .012, P.darkwood, 4);
  glow(k, () => k.cone(.055, .15, '#ffd36b', 0, .93, 0, 6)); k.cyl(.05, .06, .05, STEEL, 0, .88, 0, 6);
  for (const [x, z] of [[.17, .06], [-.06, .17], [-.17, -.04]]) k.ball(.05, P.sand, x * 1.1, .6, z * 1.1, .9, 1.3, .9, 5);
  for (let i = 0; i < 3; i++) { const t = i * PI * 2 / 3 + .5, x = Math.sin(t) * .62, z = Math.cos(t) * .62; limb(k, [x, .1, z], [Math.sin(t) * .15, .58, Math.cos(t) * .15], .014, P.cream, 4); k.cyl(.035, .05, .14, P.brick, x, 0, z, 6); k.cyl(.085, .1, .03, P.stone, x, 0, z, 8); }
  k.cyl(.34, .36, .03, a, 0, 0, 0, 10); k.cyl(.2, .2, .02, b, 0, .025, 0, 8);
}
function journal(k, r) {
  const c = r.pick([P.rose, P.blue, P.pine, P.plum, P.orange]);
  for (const s of [-1, 1]) { k.box(.08, .72, .08, P.darkwood, s * .56, 0, -.38); k.box(.08, .5, .08, P.darkwood, s * .56, 0, .26); k.box(.05, .07, .6, P.darkwood, s * .56, .16, -.06); } k.box(1.06, .07, .05, P.darkwood, 0, .16, -.06);
  k.box(1.22, .14, .18, P.wood, 0, .7, -.42); k.box(1.18, .16, .62, P.wood, 0, .42, -.06);
  turn(k, { y: .56, z: .32, rx: -1.2 }, () => { k.box(1.28, .76, .07, P.wood, 0, -.02, 0); k.box(1.31, .05, .14, P.darkwood, 0, -.05, .04);
    turn(k, { y: .06, z: .055 }, () => book(k, .53, .6, .08, c, HOT, (k, s, z, w) => { if (s < 0) { k.box(.17, .15, .016, c, -w * .74, .4, z); k.box(.17, .04, .02, P.ink, -w * .74, .52, z + .002); lines(k, -w * .32, .5, z, w * .38, 2, .08); lines(k, -w * .5, .3, z, w * .78, 3, .08); } else { lines(k, w * .5, .5, z, w * .78, 3, .08); k.ball(.055, P.yellow, w * .72, .1, z, 1, 1, .25, 6); tri(k, .2, .14, .016, P.sky, w * .38, .08, z); } })); });
  k.cyl(.07, .08, .1, P.navy, .44, .84, -.42, 8); k.cyl(.045, .045, .04, BRASS, .44, .93, -.42, 8); limb(k, [.44, .94, -.42], [.5, 1.16, -.46], .012, P.darkwood, 4); turn(k, { x: .52, y: 1.1, z: -.47, rz: -.3 }, () => k.ball(.17, P.white, 0, 0, 0, .3, 1, .12, 6));
  k.cyl(.05, .05, .12, P.paper, -.44, .84, -.42, 8); k.cyl(.07, .08, .025, BRASS, -.44, .835, -.42, 8); glow(k, () => k.cone(.028, .09, '#ffd36b', -.44, .965, -.42, 5));
  k.box(.36, .07, .26, P.teal, -.1, .84, -.42, .1); k.box(.32, .06, .24, P.yellow, -.09, .91, -.42, -.08);
}
function event(k, r) {
  const [a, b] = r.pick([[HOT, P.cream], [P.teal, P.cream], [P.blue, P.yellow], [P.plum, P.cream], [P.orange, P.paper]]), N = 12, R = .66, side = 2 * R * Math.tan(PI / N) + .012, wall = .58, H = .74, R2 = R + .09, s2 = 2 * R2 * Math.tan(PI / N) + .012, slant = Math.hypot(R2, H), lean = Math.atan2(R2, H);
  k.cyl(.8, .84, .05, P.sand, 0, 0, 0, 14); k.cyl(.6, .6, wall, '#4c2f35', 0, .05, 0, 12);
  for (let i = 0; i < N; i++) k.at(0, 0, 0, i * 2 * PI / N, () => { const c = i % 2 ? b : a;
    if (i) k.box(side, wall, .04, c, 0, .05, R - .02); turn(k, { y: .05 + wall + (i % 2) * .008, z: R2, rx: -lean }, () => tri(k, s2, slant, .035, c)); turn(k, { y: .05 + wall + .02 + (i % 2) * .008, z: R2 + .005 + (i % 2) * .006, rx: PI }, () => tri(k, s2, .15, .03, i % 2 ? a : b)); });
  k.cyl(.52, .52, .02, '#5e3a3f', 0, .045, 0, 12);
  for (const s of [-1, 1]) turn(k, { x: s * .16, y: .05, z: R + .02, ry: s * .5, rz: s * .1 }, () => k.box(.13, .52, .035, a, 0, 0, 0)); // door flaps held open
  k.pane(.27, .44, 0, .06, .585, 0, '#ffd98a'); // warm light inside the door
  limb(k, [0, 1.3, 0], [0, 1.78, 0], .02, P.darkwood, 5); flag(k, .01, 1.56, 0, .34, .2, P.yellow, 1); k.ball(.04, BRASS, 0, 1.76, 0, 1, 1, 1, 5);
}
function chair(k, c) { for (const x of [-.14, .14]) for (const z of [-.14, .14]) k.box(.045, .36, .045, P.darkwood, x, 0, z); k.box(.38, .1, .38, c, 0, .36, 0); k.box(.38, .52, .07, c, 0, .44, -.17, 0, -.09); k.box(.2, .1, .012, P.cream, 0, .72, -.155, 0, -.09); }
function conversation(k, r) {
  const [a, b] = r.pick([[P.orange, P.teal], [P.rose, P.blue], [P.yellow, P.plum], [P.brick, P.deepteal]]);
  k.cyl(.86, .88, .025, P.sand, 0, 0, 0, 18); k.cyl(.76, .76, .018, P.cream, 0, .018, 0, 18);
  k.at(-.55, .036, -.06, PI / 2, () => chair(k, a), 1.08); k.at(.55, .036, -.06, -PI / 2, () => chair(k, b), 1.08);
  k.cyl(.27, .27, .05, P.wood, 0, .6, .04, 14); k.cyl(.04, .05, .56, P.darkwood, 0, .05, .04, 8); k.cyl(.06, .18, .05, P.darkwood, 0, .036, .04, 10);
  mug(k, -.13, .65, .08, a); mug(k, .11, .65, .02, b); k.cyl(.035, .05, .13, P.sky, 0, .65, -.1, 8); for (const [x, z, c] of [[-.03, 0, P.pink], [.04, .01, P.yellow], [0, -.04, HOT]]) { limb(k, [0, .74, -.1], [x, .9, -.1 + z], .008, LEAF, 3); k.ball(.045, c, x, .88, -.1 + z, 1, 1, 1, 5); }
  // two speech bubbles, one for each side
  for (const [x, y, c, s] of [[-.34, 1.2, a, -1], [.3, 1.42, b, 1]]) turn(k, { x, y, z: -.1 }, () => { k.box(.46, .26, .1, c, 0, 0, 0); k.box(.36, .33, .085, c, 0, -.035, 0); turn(k, { x: s * .12, y: .0, rz: PI + s * .3 }, () => tri(k, .15, .17, .09, c)); for (const q of [-.11, 0, .11]) k.box(.055, .055, .02, P.white, q, .1, .052); });
}
function action(k, r) {
  const c = r.pick([HOT, P.teal, P.blue, P.orange, P.rose]), y = .36, X = .47, t = .045;
  for (const s of [-1, 1]) { k.ring(.3, t, P.ink, s * X, y, 0, 0); k.box(.08, .08, .14, STEEL, s * X, y - .04, 0); for (let i = 0; i < 3; i++) k.box(.56, .016, .016 + i * .008, '#e8edf0', s * X, y - .008, 0, 0, 0, i * PI / 3 + .3); }
  const p = { b: [-.1, .36], s: [-.19, .84], h: [.29, .88] }, f = .036;
  limb(k, [...p.b, 0], [...p.s, 0], f, c, 4); limb(k, [...p.b, 0], [.31, .8, 0], f + .008, c, 4); limb(k, [-.175, .77, 0], [.29, .85, 0], f, c, 4); limb(k, [.33, .76, 0], [.25, 1.04, 0], f, c, 4);
  for (const s of [-1, 1]) { limb(k, [X, y, s * .062], [.32, .8, s * .035], .02, c, 3); limb(k, [-X, y, s * .062], [-.1, .36, s * .04], .02, c, 3); } limb(k, [-X, y, .062], [-.18, .74, .03], .02, c, 3); limb(k, [-X, y, -.062], [-.18, .74, -.03], .02, c, 3);
  limb(k, [-.19, .82, 0], [-.205, .93, 0], .02, STEEL, 5); k.box(.27, .06, .15, P.darkwood, -.22, .92, 0); k.box(.12, .055, .07, P.darkwood, -.06, .922, 0);
  limb(k, [.25, 1.03, -.25], [.25, 1.03, .25], .02, STEEL, 4); for (const s of [-1, 1]) k.box(.12, .045, .045, P.brick, .205, 1.01, s * .24);
  tubeZ(k, .09, .09, .03, STEEL, -.1, .36, .05, 6); k.box(.12, .035, .1, P.ink, -.05, .25, .12);
  k.box(.2, .17, .26, P.wood, .47, .82, 0); k.box(.23, .035, .29, P.sand, .47, .98, 0); for (const [z, q] of [[0, P.yellow]]) k.ball(.085, q, .47, .98, z, 1, 1, 1, 5);
  limb(k, [-.1, .34, -.05], [-.16, .018, -.24], .018, STEEL, 4);
}

const MOODS = { joy: '#ffc928', calm: '#5cc4d6', worry: '#9a6bd0', sadness: '#3f74d8', anger: '#ee4530', relief: '#63c46a' };
function arising(k, r, { status, level }) {
  const c = MOODS[status] || '#f59ab0', l = level === undefined || level === null ? .55 : clamp(level), R = .13 + l * .27, y = .5;
  const pale = new T.Color(c).lerp(new T.Color('#ffffff'), .55).getStyle();
  k.cyl(.36, .4, .08, P.darkwood, 0, 0, 0, 14); k.cyl(.2, .3, .16, BRASS, 0, .08, 0, 12); k.cyl(.09, .13, .14, OLDBRASS, 0, .24, 0, 10); k.cyl(.27, .15, .1, BRASS, 0, .38, 0, 12);
  // brass frame that never changes, so the size of the light inside it can be read
  for (let i = 0; i < 4; i++) { const a = i * PI / 2 + .35, s = Math.sin(a), q = Math.cos(a), pts = [[.22, .47], [.47, .78], [.47, 1.12], [.12, 1.45]]; for (let j = 0; j < 3; j++) limb(k, [s * pts[j][0], pts[j][1], q * pts[j][0]], [s * pts[j + 1][0], pts[j + 1][1], q * pts[j + 1][0]], .018, BRASS, 4); }
  glow(k, () => k.cyl(.12, .17, .035, pale, 0, .48, 0, 10));
  k.ball(R, c, 0, y, 0, 1, 1, 1, 12); // the light: grows with intensity, always resting on the burner
  k.cyl(.15, .17, .05, BRASS, 0, 1.43, 0, 12); 
  turn(k, { y: 1.47, s: 1.3 }, () => { // weather on top, so the feeling is told by shape as well as colour
    if (status === 'joy') { limb(k, [0, 0, 0], [0, .1, 0], .02, BRASS, 5); k.ball(.095, c, 0, .1, 0, 1, 1, 1, 8); for (let i = 0; i < 8; i++) turn(k, { y: .195, rz: i * PI / 4 }, () => tri(k, .06, .09, .04, P.orange, 0, .1, 0)); }
    else if (status === 'anger') turn(k, { sz: .7 }, () => { const z = [[.07, .36], [-.045, .19], [.06, .2], [-.03, 0]]; for (let i = 0; i < 3; i++) limb(k, [...z[i], 0], [...z[i + 1], 0], i === 2 ? .04 : .045, P.yellow, 4, i === 2 ? .006 : .045); });
    else if (status === 'calm') { limb(k, [0, 0, 0], [0, .1, 0], .02, BRASS, 5); for (let i = 0; i < 7; i++) { const a = .5 + i * .72; turn(k, { y: .24, rz: a }, () => k.box(.075, .02 + .065 * Math.sin((i + .5) / 7 * PI), .06, '#fff1b8', 0, .115 - .0325 * Math.sin((i + .5) / 7 * PI), 0)); } }
    else if (status === 'relief') { limb(k, [0, 0, 0], [0, .14, 0], .018, LEAF, 5); for (const s of [-1, 1]) turn(k, { y: .12, rz: s * -.75 }, () => k.ball(.13, s < 0 ? P.lime : LEAF, 0, 0, 0, .45, 1, .22, 6)); }
    else if (status === 'worry' || status === 'sadness') { const g = status === 'worry' ? '#8d93ad' : '#a9bfe0'; limb(k, [0, 0, 0], [0, .14, 0], .02, BRASS, 5); for (const [x, q, h] of [[-.12, .08, .14], [0, .12, .13], [.13, .085, .14]]) k.ball(q, g, x, h, 0, 1, .9, .8, 6); if (status === 'sadness') for (const [x, h] of [[-.13, .02], [.12, .0], [.05, .07]]) k.cyl(.005, .03, .09, MOODS.sadness, x, h, .06, 5); }
    else k.ball(.07, BRASS, 0, -.01, 0, 1, 1, 1, 8);
  });
}
function pattern(k, r) {
  const [a, b] = r.pick([[HOT, P.orange], [P.teal, P.lime], [P.plum, P.pink], [P.blue, P.sky]]), N = 11, R = .6;
  k.cyl(.84, .87, .08, P.darkwood, 0, 0, 0, 16); k.cyl(.8, .82, .3, P.cream, 0, .08, 0, 16); k.cyl(.86, .86, .06, P.wood, 0, .38, 0, 16); k.cyl(.3, .32, .03, a, 0, .435, 0, 10);
  for (let i = 0; i < 4; i++) k.at(0, 0, 0, i * PI / 2 + PI / 16, () => { k.box(.22, .06, .03, a, -.03, .195, .79); turn(k, { x: .07, y: .225, z: .79, rz: -PI / 2 }, () => tri(k, .17, .13, .032, a)); });
  // a wave runs round the ring: each falling domino (coloured) leans on the next (white) one
  for (let i = 0; i < N; i++) { const t = i / N, lean = .62 * Math.pow(Math.max(0, Math.sin(t * 2 * PI + .35)), .7), c = lean > .05 ? (i % 2 ? a : b) : P.paper; k.at(0, 0, 0, t * 2 * PI + 3.6, () => turn(k, { x: R, y: .435, z: -.04, rx: lean }, () => { k.box(.31, .58, .1, c, 0, 0, 0); k.box(.24, .022, .115, P.ink, 0, .28, 0); k.box(.075, .075, .115, P.ink, 0, .11, 0); k.box(.075, .075, .115, P.ink, i % 2 ? .07 : 0, .4, 0); })); }
}
function portrait(k, r, { status, seed }) {
  const away = status === 'vetoed', bg = r.pick([P.teal, P.orange, P.blue, P.plum, P.yellow]), skin = r.pick(SKIN), hair = r.pick(HAIR), top = r.pick([P.brick, P.navy, P.cream, P.rose]);
  k.at(0, 0, 0, away ? PI : 0, () => {
    for (const s of [-1, 1]) limb(k, [s * .5, .012, .24], [s * .09, 1.86, -.17], .034, P.wood, 6); limb(k, [0, .014, -.62], [0, 1.72, -.18], .034, P.darkwood, 6); k.box(.26, .09, .07, P.wood, 0, 1.76, -.16);
    k.box(.98, .06, .2, P.wood, 0, .46, .2); limb(k, [-.42, .28, .17], [.42, .28, .17], .025, P.wood, 5);
    turn(k, { y: .52, z: .2, rx: -.2 }, () => {
      k.box(.86, 1.08, .05, '#e7dcc6', 0, 0, 0);
      if (away) { k.box(.08, 1.08, .05, P.wood, -.39, 0, -.045); k.box(.08, 1.08, .05, P.wood, .39, 0, -.045); for (const y of [0, .5, 1]) k.box(.72, .08, .03, P.wood, 0, y, -.045); turn(k, { y: .3, z: -.075 }, () => { k.box(.34, .34, .012, P.brick, 0, -.02, 0, 0, 0, 0); k.box(.4, .06, .02, P.white, 0, .12, 0, 0, 0, .78); k.box(.4, .06, .03, P.white, 0, .12, 0, 0, 0, -.78); }); }
      k.box(.42, 1.04, .02, bg, -.215, .02, .03); // painted half
      turn(k, { z: .036 }, () => { k.pyramid(.62, .32, .03, top, 0, .03, .002, 0, .42); k.box(.12, .16, .03, skin, 0, .34, .004); tubeZ(k, .245, .245, .03, hair, 0, .68, -.006, 14); turn(k, { y: .6, sy: 1.15 }, () => tubeZ(k, .19, .19, .04, skin, 0, 0, -.004, 14)); k.box(.045, .06, .02, P.ink, -.085, .6, .034); k.box(.09, .02, .02, hair, -.085, .69, .034); k.box(.07, .02, .02, '#a4483c', -.035, .48, .034); });
      k.box(.43, 1.07, .07, P.paper, .216, .005, .05); // the half still blank, with pencil lines
      const g = '#a7a39b', zz = .09; for (const [x, y, x2, y2] of [[.02, .92, .15, .87], [.15, .87, .22, .74], [.22, .74, .2, .54], [.2, .54, .1, .4], [.07, .36, .08, .28], [.08, .28, .26, .22], [.26, .22, .33, .06]]) limb(k, [x, y, zz], [x2, y2, zz], .008, g, 3); k.box(.05, .012, .01, g, .09, .62, zz); limb(k, [.02, .48, zz], [.07, .5, zz], .007, g, 3);
    });
  });
  if (!away) { k.box(.03, .02, .3, P.wood, -.3, .53, .26, 1.3); k.box(.03, .024, .08, P.brick, -.44, .528, .3, 1.3); turn(k, { x: .5, z: .5, y: 0 }, () => { k.cyl(.17, .15, .05, P.wood, 0, .27, 0, 10); k.cyl(.12, .14, .27, P.darkwood, 0, 0, 0, 8); [[-.08, .04, P.yellow], [.03, .09, HOT], [.08, -.03, P.blue], [-.03, -.08, P.white]].forEach(([x, z, c]) => k.cyl(.035, .04, .025, c, x, .32, z, 6)); }); }
}
function opportunity(k, r) {
  const cs = r.pick([[P.brick, P.teal, P.yellow], [P.navy, P.orange, P.teal], [P.pine, P.yellow, P.rose], [P.plum, P.sky, P.orange]]);
  const kase = (w, h, d, c, strap) => { k.box(w, h, d, c, 0, 0, 0); k.box(w + .025, .035, d + .025, P.darkwood, 0, h * .55, 0); for (const s of [-1, 1]) { k.box(.07, h + .025, d + .035, strap, s * w * .3, -.005, 0); k.box(.085, .06, .02, BRASS, s * w * .3, h * .5, d / 2 + .022); for (const q of [0, h - .08]) k.box(.09, .085, .09, P.sand, s * (w / 2 - .035), q - .004 + (q ? .01 : 0), d / 2 - .035); } k.box(.24, .035, .05, P.darkwood, 0, h * .62, d / 2 + .055); for (const s of [-1, 1]) k.box(.03, .022, .06, BRASS, s * .11, h * .62 + .006, d / 2 + .03); };
  k.at(0, .015, 0, .06, () => { kase(1.2, .36, .7, cs[0], P.sand); });
  k.at(.04, .4, -.02, -.12, () => { kase(1.0, .31, .6, cs[1], P.darkwood); tubeZ(k, .075, .075, .02, P.yellow, -.13, .1, .295, 8); });
  k.at(-.05, .735, -.03, .14, () => { kase(.76, .26, .48, cs[2], P.brick); });
  turn(k, { x: .0, y: 1.03, z: -.04, rz: -.14, ry: .2, rx: -.15, s: 1.25 }, () => { // the ticket
    k.box(.66, .32, .03, P.paper, 0, 0, 0); k.box(.17, .32, .034, P.orange, -.245, 0, 0); for (let i = 0; i < 4; i++) k.box(.018, .04, .038, P.slate, -.145, .03 + i * .075, 0); lines(k, .1, .22, .02, .34, 2, .07, P.navy, .032); k.box(.2, .045, .02, HOT, .03, .06, .018); turn(k, { x: -.245, y: .16, z: .02, rz: -PI / 2 }, () => tri(k, .12, .13, .02, P.white, 0, -.06, 0)); });
}
const ROLES = [P.plum, P.teal, P.blue, P.orange, P.rose, P.pine];
function role(k, r, { seed }) {
  const i = (((seed | 0) - 1) % 6 + 6) % 6, c = ROLES[i], body = P.cream;
  k.box(1.1, .07, .42, P.darkwood, 0, 0, .4); k.box(1.0, .4, .3, c, 0, .07, .4); turn(k, { y: .47, z: .4, rx: .28 }, () => { k.box(1.1, .06, .42, P.cream, 0, -.01, 0); k.pane(.3, .03, -.3, .045, 0, 0, '#bfeef0'); [HOT, P.yellow, TICK].forEach((q, j) => k.box(.07, .04, .07, q, -.02 + j * .11, .045, .06)); k.box(.3, .02, .06, P.slate, .09, .045, -.07); k.cyl(.05, .06, .06, P.ink, .42, .045, 0, 8); });
  for (const s of [-.3, 0, .3]) k.box(.2, .2, .02, P.cream, s, .16, .553); k.box(.1, .1, .02, c, -.3, .21, .565); k.box(.1, .1, .02, c, 0, .21, .565); k.box(.1, .1, .02, c, .3, .21, .565);
  turn(k, { z: -.24 }, () => {
    k.cyl(.2, .27, .14, P.ink, 0, 0, 0, 10); k.cyl(.07, .07, .16, STEEL, 0, .14, 0, 8); k.box(.5, .5, .36, body, 0, .3, 0); k.box(.54, .1, .4, c, 0, .4, 0); k.box(.4, .06, .28, body, 0, .8, 0);
    k.cyl(.07, .07, .08, STEEL, 0, .84, 0, 8); k.box(.56, .4, .4, body, 0, .92, 0); k.box(.48, .06, .34, c, 0, 1.32, 0); k.pane(.44, .27, 0, .985, .185, 0, '#c8f3f2'); for (const s of [-1, 1]) { k.box(.07, .11, .03, P.ink, s * .1, 1.08, .212); k.cyl(.075, .075, .07, c, s * .31, 1.085, 0, 8, 0, 0, PI / 2); } k.box(.12, .025, .03, P.ink, 0, 1.03, .212);
    k.cyl(.012, .015, .14, STEEL, -.14, 1.37, 0, 5); k.ball(.05, HOT, -.14, 1.48, 0, 1, 1, 1, 6);
    limb(k, [-.27, .68, 0], [-.4, .5, .14], .05, c, 6); limb(k, [-.4, .5, .14], [-.3, .56, .4], .04, STEEL, 6); k.ball(.06, body, -.3, .52, .42, 1, 1, 1, 6);
    limb(k, [.27, .68, 0], [.46, .6, .06], .05, c, 6); limb(k, [.46, .6, .06], [.5, .86, .16], .04, STEEL, 6); k.ball(.065, body, .5, .83, .17, 1, 1, 1, 6);
    turn(k, { x: .52, y: .9, z: .2, rz: -.12 }, () => [
      () => { k.box(.36, .22, .26, P.wood, 0, 0, 0); k.box(.14, .07, .02, P.paper, 0, .1, .135); [P.yellow, P.teal, HOT].forEach((q, j) => { k.box(.3, .3 + j * .035, .03, q, 0, .03, .07 - j * .07); k.box(.1, .05, .03, q, -.08 + j * .08, .33 + j * .035, .07 - j * .07); }); },
      () => { limb(k, [0, -.12, 0], [0, .17, 0], .035, P.darkwood, 6); tubeZ(k, .21, .21, .06, BRASS, 0, .36, -.03, 14); glow(k, () => tubeZ(k, .165, .165, .08, '#c4ecf5', 0, .36, -.04, 14)); },
      () => { k.box(.42, .44, .05, P.paper, 0, .02, 0); k.box(.44, .1, .065, HOT, 0, .37, 0); for (const s of [-.1, .1]) k.box(.03, .09, .08, P.ink, s, .42, 0); for (let j = 0; j < 6; j++) k.box(.075, .075, .02, j === 4 ? TICK : P.sky, -.12 + (j % 3) * .12, .22 - (j / 3 | 0) * .13, .027); },
      () => { turn(k, { y: .24, x: -.04, ry: 2.05, rx: -.55 }, () => { tubeZ(k, .19, .06, .32, HOT, 0, 0, -.1, 12); tubeZ(k, .205, .205, .04, P.cream, 0, 0, .2, 12); tubeZ(k, .165, .165, .02, P.ink, 0, 0, .225, 10); tubeZ(k, .075, .07, .1, P.cream, 0, 0, -.19, 8); }); k.box(.05, .22, .06, P.ink, 0, 0, 0); },
      () => { k.cyl(.075, .075, .42, HOT, 0, .02, 0, 6); k.cyl(.078, .078, .05, BRASS, 0, -.03, 0, 6); k.cyl(.075, .07, .08, P.pink, 0, -.11, 0, 6); k.cyl(.03, .075, .11, P.sand, 0, .44, 0, 6); k.cone(.03, .05, P.ink, 0, .55, 0, 6); },
      () => { k.box(.4, .24, .07, c, 0, .22, 0); turn(k, { y: .22, rz: PI }, () => tri(k, .4, .27, .069, c)); k.box(.44, .05, .09, BRASS, 0, .44, 0); star(k, .13, .03, P.yellow, 0, .24, .04); },
    ][i]());
  });
}
function fact(k, r) {
  const c = r.pick([HOT, P.blue, P.teal, P.orange]);
  k.cyl(.3, .34, .06, P.darkwood, 0, 0, 0, 14); k.cyl(.13, .25, .07, BRASS, 0, .06, 0, 12); k.cyl(.035, .045, .52, BRASS, 0, .12, 0, 8); k.ball(.075, BRASS, 0, .36, 0, 1, .8, 1, 8); k.box(.66, .06, .16, BRASS, 0, .62, .02); for (const s of [-1, 1]) { k.box(.06, .15, .18, BRASS, s * .335, .615, .02); }
  limb(k, [0, .62, -.05], [0, .98, -.2], .02, OLDBRASS, 5);
  turn(k, { y: .67, z: .02, rx: -.2 }, () => { k.box(.98, .64, .04, P.paper, 0, 0, 0); k.box(1.0, .13, .052, c, 0, .52, 0); lines(k, -.0, .4, .021, .8, 4, .1, P.slate, .034); tubeZ(k, .035, .035, .02, P.white, 0, .58, .012, 8); });
  turn(k, { y: .67, z: -.045, rx: -.24, rz: .07 }, () => k.box(.94, .6, .03, '#e3c79a', .02, .03, 0));
}
function secret(k, r) {
  const c = r.pick([P.deepteal, P.navy, '#4b5a4a', '#5d3d57']), lite = new T.Color(c).lerp(new T.Color('#ffffff'), .16).getStyle();
  k.box(1.04, .1, .86, P.wood, 0, .05, -.02); for (const x of [-.4, .4]) k.box(.12, .06, .8, P.darkwood, x, 0, -.02);
  for (const x of [-.36, .36]) for (const z of [-.3, .26]) k.cyl(.06, .05, .08, BRASS, x, .15, z, 6);
  k.box(.92, .94, .76, c, 0, .23, -.02); k.box(.97, .06, .81, lite, 0, 1.15, -.02); k.box(.97, .06, .81, lite, 0, .21, -.02);
  k.box(.74, .78, .06, P.ink, 0, .32, .36); k.box(.68, .72, .07, lite, 0, .35, .385); k.box(.58, .62, .02, c, 0, .4, .42); for (const y of [.42, .86]) k.cyl(.035, .035, .16, BRASS, -.385, y, .4, 8);
  tubeZ(k, .15, .16, .05, BRASS, -.06, .8, .425, 14); tubeZ(k, .1, .11, .05, P.cream, -.06, .8, .47, 12); k.box(.025, .1, .02, HOT, -.06, .8, .525); 
  tubeZ(k, .045, .045, .12, STEEL, .02, .54, .425, 8); for (let i = 0; i < 3; i++) turn(k, { x: .02, y: .54, z: .53, rz: i * PI * 2 / 3 }, () => { k.box(.035, .16, .03 + i * .008, STEEL, 0, 0, 0); k.ball(.035, BRASS, 0, .14, 0, 1, 1, 1, 5); });
  k.box(.1, .13, .03, BRASS, .22, .66, .43); k.box(.03, .06, .02, P.ink, .22, .69, .445);
}
function parcel(k, r) {
  const s = r.pick([HOT, P.teal, P.blue]), p = '#c08d57', w = .98, h = .58, d = .68;
  k.box(w, h, d, p, 0, 0, 0); k.box(w * .5, .016, d + .012, '#d0a06a', -.06, h - .002, 0); for (const q of [-1, 1]) { tri(k, .4, .2, .02, '#d0a06a', 0, 0, 0); }
  for (const q of [-1, 1]) turn(k, { x: q * (w / 2 + .004), y: h, ry: q * PI / 2, rx: 0, rz: PI }, () => tri(k, d * .92, h * .62, .02, '#a87643'));
  k.box(.05, h + .045, d + .045, s, -.2, -.0, 0); k.box(w + .045, h + .035, .05, s, 0, 0, .04); 
  turn(k, { x: -.2, y: h + .03, z: .04 }, () => { for (const q of [-1, 1]) { turn(k, { rz: q * -.9, ry: .5 }, () => k.ball(.11, s, 0, 0, 0, .55, 1, .35, 6)); turn(k, { rz: q * -1.55, ry: -.5 }, () => k.box(.03, .22, .02, s, 0, 0, 0)); } k.ball(.05, s, 0, -.02, 0, 1, 1, 1, 6); });
  // the question tag, standing up from the knot
  turn(k, { x: .18, y: h - .0, z: .04, rz: -.12, rx: -.12 }, () => { k.box(.5, .56, .04, P.yellow, 0, .06, 0); turn(k, { y: .62 }, () => k.pyramid(.5, .12, .04, P.yellow, 0, 0, 0, 0, .5)); tubeZ(k, .04, .04, .05, P.white, 0, .67, -.025, 8);
    let n = 0; const q = (x, y, w, h) => k.box(w, h, .025 + n++ % 2 * .008, P.ink, x, y, .022); q(0, .5, .2, .06); q(.1, .36, .06, .16); q(-.1, .43, .06, .09); q(.05, .32, .14, .06); q(0, .24, .06, .1); q(0, .13, .065, .065); });
  limb(k, [-.18, h + .06, .04], [.24, h + .67, -.03], .01, s, 4);
}
function note(k, r) {
  const c = r.pick([P.teal, P.blue, HOT, P.plum, P.pine, P.orange]), band = r.pick([P.yellow, P.cream]);
  k.cyl(.42, .5, .1, P.darkwood, 0, 0, 0, 12); k.cyl(.07, .09, .62, P.wood, 0, .1, 0, 8);
  // an open notebook on a reading stand, with written lines and a ribbon
  turn(k, { y: .74, z: .02, rx: .62 }, () => {
    k.box(1.36, .05, .96, c, 0, 0, 0);
    for (const q of [-1, 1]) turn(k, { x: q * .33, y: .05, rz: q * .07 }, () => {
      k.box(.6, .07, .86, P.paper, 0, 0, 0);
      const lines = 4 + (r() * 3 | 0); for (let i = 0; i < lines; i++) k.box(r.range(.24, .46), .008, .035, i ? '#8fa0bb' : c, -.02, .07, -.32 + i * .11);
    });
    k.box(.05, .012, 1.06, band, .1, .14, .06);
  });
  limb(k, [.62, .92, -.1], [.78, 1.3, -.2], .022, band, 6); k.cyl(.022, .003, .08, P.ink, .612, .845, -.075, 6);
}
function rule(k, r) {
  const [a, b] = r.pick([[HOT, P.white], [P.blue, P.white], [P.pine, P.yellow]]);
  k.box(1.6, .025, .2, b, 0, 0, .0); for (let i = 0; i < 4; i++) k.box(.2, .036, .22, a, -.6 + i * .4, 0, 0);
  k.cyl(.24, .3, .12, P.stone, -.25, 0, 0, 10); for (let i = 0; i < 5; i++) k.cyl(.15 - i * .004, .154 - i * .004, .25, i % 2 ? b : a, -.25, .12 + i * .25, 0, 10); k.cyl(.17, .17, .06, P.ink, -.25, 1.37, 0, 10); k.cyl(.03, .16, .14, a, -.25, 1.43, 0, 10); k.ball(.055, BRASS, -.25, 1.54, 0, 1, 1, 1, 6);
  turn(k, { x: -.25, y: .98, z: .14 }, () => { tubeZ(k, .24, .24, .05, P.white, 0, 0, 0, 14); tubeZ(k, .2, .2, .07, a, 0, 0, 0, 14); k.box(.25, .07, .02, P.white, 0, -.035, .075); });
  k.cyl(.15, .19, .08, P.stone, .58, 0, 0, 8); for (let i = 0; i < 3; i++) k.cyl(.085, .088, .2, i % 2 ? b : a, .58, .08 + i * .2, 0, 10); k.ball(.095, BRASS, .58, .66, 0, 1, .9, 1, 8);
  let l = [-.12, .76, 0]; for (let i = 1; i <= 6; i++) { const t = i / 6, q = [-.12 + .64 * t, .76 - .16 * t - .2 * 4 * t * (1 - t) * .8, 0]; limb(k, l, q, .024, i % 2 ? BRASS : P.ink, 4); l = q; }
}

const draw = { note, document: note, person, task, source, claim, decision, prediction, idea, playbook, project, organization, area, goal, value, aspiration, journal, event, conversation, action, arising, pattern, portrait, opportunity, role, fact, secret, parcel, rule };
export function thing(k, type, { seed = 1, status = '', level } = {}) { (Object.hasOwn(draw,type) ? draw[type] : parcel)(k, rng(seed), { seed, status, level }); }

export const types = {
  person: { label: 'Person', plural: 'People', says: 'A person standing on a small round rug' },
  task: { label: 'Task', plural: 'Tasks', says: 'A desk with the work laid out on it' },
  source: { label: 'Source', plural: 'Sources', says: 'A thick open book on a reading stand, or a microphone, podium, newspaper stand or blackboard' },
  claim: { label: 'Claim', plural: 'Claims', says: 'A framed statement held up by a stack of blocks; the surer it is, the straighter it stands' },
  decision: { label: 'Decision', plural: 'Decisions', says: 'A signpost whose bright arm is the way that was chosen' },
  prediction: { label: 'Prediction', plural: 'Predictions', says: 'A brass telescope; the likelier the prediction, the higher it points' },
  idea: { label: 'Idea', plural: 'Ideas', says: 'A potted plant whose flower is a glowing light bulb' },
  playbook: { label: 'Playbook', plural: 'Playbooks', says: 'A tool chest with a checklist inside its lid' },
  project: { label: 'Project', plural: 'Projects', says: 'A model building on a table' },
  organization: { label: 'Organization', plural: 'Organizations', says: 'A small gatehouse flying its flag' },
  area: { label: 'Area', plural: 'Areas', says: 'A street lamp and a neighbourhood sign in a flower bed' },
  goal: { label: 'Goal', plural: 'Goals', says: 'A small mountain with a path up to the flag on top' },
  value: { label: 'Value', plural: 'Values', says: 'A brass compass on a round column' },
  aspiration: { label: 'Aspiration', plural: 'Aspirations', says: 'A hot-air balloon tied to the floor, ready to rise' },
  journal: { label: 'Journal entry', plural: 'Journal entries', says: 'A big open diary on a writing desk, with a ribbon to keep the place' },
  event: { label: 'Event', plural: 'Events', says: 'A tiny striped tent with its door open' },
  conversation: { label: 'Conversation', plural: 'Conversations', says: 'Two chairs facing each other over two cups' },
  action: { label: 'Action', plural: 'Actions', says: 'A bicycle ready to go' },
  arising: { label: 'Feeling', plural: 'Feelings', says: 'A weather lamp; its colour is the feeling and its size is how strong it was' },
  pattern: { label: 'Pattern', plural: 'Patterns', says: 'A ring of dominoes, each one tipping the next' },
  portrait: { label: 'Portrait', plural: 'Portraits', says: 'A portrait on an easel, only half painted so far' },
  opportunity: { label: 'Opportunity', plural: 'Opportunities', says: 'A stack of suitcases with a ticket on top' },
  role: { label: 'Role', plural: 'Roles', says: 'A friendly robot at its console, holding the tool of its trade' },
  fact: { label: 'Fact', plural: 'Facts', says: 'An index card on a small brass stand' },
  secret: { label: 'Secret', plural: 'Secrets', says: 'A small safe, shut and locked' },
  note: { label: 'Note', plural: 'Notes', says: 'An open notebook on a reading stand' },
  document: { label: 'Document', plural: 'Documents', says: 'An open notebook on a reading stand' },
  parcel: { label: 'Inbox item', plural: 'Inbox items', says: 'A brown paper parcel nobody has opened yet, with a question on its tag' },
  rule: { label: 'Rule', plural: 'Rules', says: 'A painted boundary post that marks a line' },
};

/** one card-catalogue drawer: front face at z=0, body behind it; exactly 60 triangles */
export function drawer(k, { seed = 1, status = '' } = {}) {
  const r = rng(seed + 11), front = r.pick(['#c98d58', '#c08350', '#d29a66', '#b97b49']), tab = { done: TICK, dropped: '#9aa3ab', todo: P.yellow, doing: '#f07f26' }[status] || '#f3e6cb';
  k.box(.55, .28, .45, P.darkwood, 0, .03, -.265);
  k.box(.6, .34, .045, front, 0, .01, -.0225);
  k.box(.28, .12, .02, P.paper, .075, .185, .003);
  k.box(.13, .045, .05, BRASS, .075, .085, .02);
  k.box(.13, .3, .03, tab, -.21, .03, .004);
}
