// Steering sits between a fixed camera and free flight. You can go anywhere, but everything has
// weight: movement gathers and glides out, the edge of the island gives and then draws you back,
// and a tap turns the city by exactly an eighth so the streets always line up again.

export const EIGHTH = Math.PI / 4;
const KEYS = { ArrowUp: ['ahead', 1], KeyW: ['ahead', 1], ArrowDown: ['ahead', -1], KeyS: ['ahead', -1], ArrowRight: ['aside', 1], KeyD: ['aside', 1], ArrowLeft: ['aside', -1], KeyA: ['aside', -1],
  KeyE: ['turn', 1], KeyQ: ['turn', -1], KeyR: ['tilt', 1], KeyF: ['tilt', -1], Equal: ['zoom', 1], NumpadAdd: ['zoom', 1], Minus: ['zoom', -1], NumpadSubtract: ['zoom', -1] };
// Full speed on each axis: view heights, radians or zoom steps a second.
const SPEED = { ahead: .85, aside: .85, turn: 1.5, tilt: .8, zoom: 1.3 }, TAP = 190;

/** Speeds that build up and run out. `push` holds what is being asked for, from -1 to 1. */
export class Glide {
  push = { ahead: 0, aside: 0, turn: 0, tilt: 0, zoom: 0 };
  speed = { ahead: 0, aside: 0, turn: 0, tilt: 0, zoom: 0 };
  drift = { x: 0, z: 0 }; // a throw: ground speed left over from a drag
  owed = { zoom: 0, turn: 0, tilt: 0 }; // distance still to cover from a wheel, a swipe or the dial
  get moving() { return Object.values(this.speed).some(v => v) || Object.values(this.push).some(v => v) || Object.values(this.owed).some(v => v) || !!(this.drift.x || this.drift.z); }
  stop() { this.drift.x = this.drift.z = 0; for (const k in this.speed) this.speed[k] = 0; for (const k in this.owed) this.owed[k] = 0; }
  /** How far to move on each axis in this frame. */
  step(dt, still = false) {
    const out = {};
    for (const axis in this.speed) {
      const goal = this.push[axis] * SPEED[axis], ease = still ? 1 : 1 - Math.exp(-dt * (this.push[axis] ? 7 : 4.5));
      this.speed[axis] += (goal - this.speed[axis]) * ease;
      if (!goal && Math.abs(this.speed[axis]) < .004) this.speed[axis] = 0;
      out[axis] = this.speed[axis] * dt;
      if (this.owed[axis]) {
        const part = still || Math.abs(this.owed[axis]) < 4e-4 ? this.owed[axis] : this.owed[axis] * (1 - Math.exp(-dt * 11));
        this.owed[axis] -= part;
        out[axis] += part;
      }
    }
    out.x = this.drift.x * dt; out.z = this.drift.z * dt;
    const slow = still ? 0 : Math.exp(-dt * 3.4);
    this.drift.x *= slow; this.drift.z *= slow;
    if (Math.hypot(this.drift.x, this.drift.z) < .4) this.drift.x = this.drift.z = 0;
    return out;
  }
}
/** Pull a coordinate back inside its limit, more firmly the further out it is. */
export const springBack = (value, limit, dt) => {
  const over = Math.abs(value) - limit;
  return over <= 0 ? value : Math.sign(value) * (limit + (over < .05 ? 0 : over * Math.exp(-dt * 5)));
};

/** Listen to keys, wheel and the dial. `camera` tells the glide what is allowed right now. */
export function steering(canvas, dial, buttons, camera) {
  const glide = new Glide, held = new Map;
  let pointer = null, turns = false; // whether a plain drag turns instead of moving
  const typing = () => /INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName) || document.querySelector('dialog[open]') || document.activeElement?.closest?.('#panel,#hits');
  const settle = () => { for (const axis in glide.push) glide.push[axis] = 0; for (const { axis, way } of held.values()) glide.push[axis] = Math.max(-1, Math.min(1, glide.push[axis] + way)); };
  addEventListener('keydown', e => {
    const key = KEYS[e.code];
    if (!key || e.metaKey || e.ctrlKey || e.altKey || typing() || !camera.free()) return;
    e.preventDefault();
    if (held.has(e.code)) return;
    held.set(e.code, { axis: key[0], way: key[1], since: performance.now() });
    // A turn waits to see whether it is a tap or a hold.
    if (key[0] === 'turn') setTimeout(() => { if (held.has(e.code)) { settle(); camera.touched(); } }, TAP);
    else { settle(); camera.touched(); }
  });
  addEventListener('keyup', e => {
    const was = held.get(e.code);
    if (!was) return;
    held.delete(e.code);
    settle();
    if (was.axis === 'turn' && performance.now() - was.since < TAP) camera.eighth(was.way);
  });
  addEventListener('blur', () => { held.clear(); settle(); });

  // Up and down zooms towards the pointer. Sideways, as on a trackpad, turns.
  // Names float over the city. They can be clicked, but must never get in the way of a hand or a
  // wheel, so both are caught here before they reach the thing under the pointer.
  const onCity = e => e.target === canvas || e.target.closest?.('#roofs,#signs');
  addEventListener('wheel', e => {
    if (!onCity(e)) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    if (!camera.free()) return;
    const unit = e.deltaMode === 1 ? 18 : e.deltaMode === 2 ? 300 : 1, x = e.deltaX * unit, y = e.deltaY * unit;
    camera.touched();
    if (Math.abs(x) > Math.abs(y) * 1.4) glide.owed.turn += Math.max(-.35, Math.min(.35, x * .0032));
    else {
      pointer = [e.clientX, e.clientY];
      glide.owed.zoom = Math.max(-1.4, Math.min(1.4, glide.owed.zoom - Math.max(-240, Math.min(240, y)) * (e.ctrlKey ? .0085 : .0017)));
    }
  }, { capture: true, passive: false });

  // Hold the ground and it stays under the pointer. Let go while moving and it glides on.
  // With Shift or the right button the same drag turns and tilts instead.
  let hand = null;
  addEventListener('pointerdown', e => {
    if (!onCity(e)) return;
    glide.stop();
    if (e.pointerType === 'touch' || !camera.free()) return;
    hand = { id: e.pointerId, x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY, turning: turns !== (e.button === 2 || e.shiftKey || e.ctrlKey), going: false, at: 0, spin: 0 };
  }, true);
  addEventListener('pointermove', e => {
    if (!hand || e.pointerId !== hand.id) return;
    if (!e.buttons) return release(e); // the button came up where we could not see it
    if (!hand.going) {
      if (Math.hypot(e.clientX - hand.sx, e.clientY - hand.sy) < 5) return;
      // From here on it is a drag, not a click on whatever it started from.
      canvas.setPointerCapture(e.pointerId);
      hand.going = true; hand.x = e.clientX; hand.y = e.clientY;
      camera.touched();
      camera.grab(hand.x, hand.y);
      return;
    }
    const now = performance.now(), dt = Math.max(4, now - hand.at) / 1000, x = e.clientX - hand.x, y = e.clientY - hand.y;
    if (hand.turning) { camera.spin(-x * .0052, y * .0036); hand.spin = hand.at ? hand.spin * .6 + -x * .0052 / dt * .4 : 0; }
    hand.x = e.clientX; hand.y = e.clientY; hand.at = now;
    camera.touched();
  }, true);
  addEventListener('contextmenu', e => { if (onCity(e)) e.preventDefault(); }, true);
  const release = e => {
    if (!hand || e.pointerId !== hand.id) return;
    const was = hand;
    hand = null;
    if (!was.going) return;
    const live = e.type === 'pointerup' && performance.now() - was.at < 70;
    if (was.turning) { if (live) glide.speed.turn = Math.max(-2.4, Math.min(2.4, was.spin)); }
    else if (live) Object.assign(glide.drift, camera.thrown());
    camera.drop();
    camera.touched();
  };
  for (const end of ['pointerup', 'pointercancel']) addEventListener(end, release, true);

  // Take the ring of the dial and the city follows it round. The middle tilts, and turns too.
  let from = null;
  const bearing = e => { const box = dial.getBoundingClientRect(), x = e.clientX - box.left - box.width / 2, y = e.clientY - box.top - box.height / 2; return { x: e.clientX, y: e.clientY, angle: Math.atan2(y, x), ring: Math.hypot(x, y) > box.width * .24 }; };
  dial.addEventListener('pointerdown', e => { if (!camera.free()) return; dial.setPointerCapture(e.pointerId); from = bearing(e); from.byRing = from.ring; dial.classList.add('held'); camera.touched(); });
  dial.addEventListener('pointermove', e => {
    if (!from) return;
    const to = bearing(e);
    to.byRing = from.byRing;
    if (from.byRing) glide.owed.turn += Math.atan2(Math.sin(to.angle - from.angle), Math.cos(to.angle - from.angle));
    else { glide.owed.turn += (to.x - from.x) * .011; glide.owed.tilt += (to.y - from.y) * .008; }
    from = to;
    camera.touched();
  });
  for (const end of ['pointerup', 'pointercancel']) dial.addEventListener(end, () => { from = null; dial.classList.remove('held'); dial.blur(); });
  dial.addEventListener('dblclick', () => camera.home());
  dial.addEventListener('keydown', e => { const way = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key]; if (way) { e.preventDefault(); e.stopPropagation(); camera.eighth(way); } if (e.key === 'Home' || e.key === 'Enter') camera.home(); });
  for (const [button, act] of buttons) button.onclick = () => { button.blur(); if (!camera.free()) return; pointer = null; camera.touched(); act(glide); };
  return { glide, get pointer() { return pointer; }, get turns() { return turns; }, set turns(v) { turns = v; }, get hand() { return hand?.going && !hand.turning ? hand : null; } };
}
