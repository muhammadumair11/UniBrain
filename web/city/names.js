import { HUES } from './synapse.js';

// The city is named the way a map is: plain words beside each building's marker, no boxes.
// The marker already shows what kind of building it is. Every name that fits without touching
// another is shown, spaced further apart the more there are to show, and it keeps its side while the camera moves. Everything fades; nothing pops.

const EVERY = 140, GAP = 4, LINE = 17, MARK = 10, LANDMARKS = 12;
const plural = (n, one, many = one + 's') => n + ' ' + (n === 1 ? one : many);

/** One short fact about a building, from the same records as its floors. */
export function fact(b, P, date) {
  const linked = b.rec ? [...P.near.get(b.rec.id)].map(id => P.byId.get(id)) : [], r = b.rec;
  const count = type => linked.filter(x => x.type === type).length;
  const total = () => b.floors.reduce((n, f) => n + f.items.length, 0);
  switch (b.code) {
    case 'P': {
      if (r.status === 'done') return 'Finished';
      const open = linked.filter(x => x.type === 'task' && x.status !== 'done' && x.status !== 'dropped').length;
      return [open && plural(open, 'open task'), r.deadline && 'due ' + date(r.deadline)].filter(Boolean).join(', ') || r.phase || 'No open tasks';
    }
    case 'H': return r.lastContact ? 'Last contact ' + date(r.lastContact) : plural(linked.length, 'link');
    case 'O': return count('person') ? plural(count('person'), 'person', 'people') : r.kind || 'Organization';
    case 'A': return count('project') ? plural(count('project'), 'project') : 'Area of life';
    case 'L': return [r.kind && r.kind[0].toUpperCase() + r.kind.slice(1), r.year].filter(Boolean).join(', ') || 'Source';
    case 'R': return r.type === 'prediction' ? (r.probability != null ? Math.round(r.probability * 100) + '% likely' : 'Prediction') : r.choice ? 'Chose ' + r.choice : 'Not decided yet';
    case 'M': return plural(total(), 'moment');
    case 'T': return plural(total(), 'task');
    case 'E': return plural(total(), 'note');
    case 'G': return plural(total(), 'idea');
    case 'W': return total() > 1 ? plural(total(), 'opportunity', 'opportunities') : b.floors[0].items[0]?.deadline ? 'Closes ' + date(b.floors[0].items[0].deadline) : '1 opportunity';
    case 'I': return plural(total(), 'capture');
    default: return plural(total(), 'record');
  }
}


export function names(box, { open, point }) {
  const free = [], shown = new Map(), ink = document.createElement('canvas').getContext('2d');
  let all = [], ranked = 0, count = 1, wanted = null, held = null, on = true;

  function make() {
    const e = document.createElement('button'), word = document.createElement('span');
    e.className = 'place';
    e.type = 'button';
    word.append(document.createElement('strong'), document.createElement('small'));
    e.append(word);
    e.onclick = () => e.of && open(e.of.b);
    e.onpointerenter = e.onfocus = () => e.of && point(e.of.b);
    e.onpointerleave = e.onblur = () => point(null);
    box.append(e);
    return e;
  }
  function show(s) {
    const e = free.pop() || make();
    e.of = s;
    e.style.setProperty('--hue', HUES[s.b.code]);
    e.firstChild.firstChild.textContent = s.name;
    e.firstChild.lastChild.textContent = s.fact;
    e.setAttribute('aria-label', s.name + ', ' + s.fact);
    s.e = e;
    shown.set(s.b.id, s);
    e.hidden = false;
    void e.offsetWidth; // start the fade from nothing
    e.classList.add('lit');
  }
  function hide(s) {
    const e = s.e;
    s.e = null;
    shown.delete(s.b.id);
    e.of = null;
    e.classList.remove('lit');
    setTimeout(() => { if (e.of) return; e.hidden = true; e.className = 'place'; free.push(e); }, 280);
  }
  // Right of the marker first, as on a map, then left, below and above.
  const sides = (s, r) => {
    const { x, y } = s.p, w = s.w, h = LINE;
    return { right: [x + r, y - h / 2, w, h], left: [x - r - w, y - h / 2, w, h], below: [x - w / 2, y + r - 2, w, h], above: [x - w / 2, y - r - h + 2, w, h] };
  };
  const hits = (a, b, gap) => a[0] < b[0] + b[2] + gap && a[0] + a[2] + gap > b[0] && a[1] < b[1] + b[3] + gap && a[1] + a[3] + gap > b[1];
  function rank(spot, taken, width, height, every) {
    const seen = [];
    for (const s of all) {
      s.p = s.b.body.visible && s.b.body.scale.y > .9 ? spot(s.b) : null;
      if (s.p && s.p.x > 10 && s.p.x < width - 10 && s.p.y > 76 && s.p.y < height - 10) seen.push(s);
    }
    count = seen.length;
    const rate = s => (s.b.id === held ? 1e4 : 0) + (wanted?.has(s.b.id) ? 1e3 : 0) + (s.fresh ? 500 : 0) + (s.e ? 2 : 0) + s.weight;
    seen.sort((a, b) => rate(b) - rate(a));
    const marks = seen.map(s => [s.p.x - MARK, s.p.y - MARK, MARK * 2, MARK * 2]), boxes = taken.slice(), keep = new Set;
    const room = GAP + Math.max(0, Math.min(46, (seen.length - 45) * .45));
    let plain = 0;
    seen.forEach((s, own) => {
      const called = s.b.id === held || s.fresh || wanted?.has(s.b.id);
      if (!every && !called && plain >= LANDMARKS) return;
      const at = sides(s, MARK + 3);
      let best = null, least = 99;
      for (const side of s.side ? [s.side, 'right', 'left', 'below', 'above'] : ['right', 'left', 'below', 'above']) {
        const a = at[side];
        if (a[0] < 6 || a[0] + a[2] > width - 6 || a[1] < 66 || boxes.some(b => hits(a, b, called ? GAP : room))) continue;
        const covered = marks.reduce((n, m, i) => n + (i !== own && hits(a, m, -3)), 0) - (side === s.side ? .5 : 0);
        if (covered < least) { least = covered; best = side; }
      }
      if (!best || least > 1 && !called) { if (s.b.id !== held) return; best = 'right'; }
      s.side = best;
      boxes.push(at[best]);
      keep.add(s);
      if (!called) plain++;
    });
    for (const s of [...shown.values()]) if (!keep.has(s)) hide(s);
    for (const s of keep) {
      if (!s.e) show(s);
      if (s.e.dataset.side !== s.side) s.e.dataset.side = s.side;
      s.e.classList.toggle('held', s.b.id === held);
      s.e.classList.toggle('called', !!wanted?.has(s.b.id));
      s.e.classList.toggle('new', s.fresh);
    }
    box.classList.toggle('some', !!wanted);
  }
  return {
    /** Write the names again after the city changed. */
    write(city, date, added = new Set) {
      const old = new Map(all.map(s => [s.b.id, s])), links = new Map;
      for (const { a, b, n } of city.synapses) for (const x of [a, b]) links.set(x.id, (links.get(x.id) || 0) + n);
      ink.font = '600 14px Overpass, sans-serif';
      all = city.buildings.map(b => {
        const long = b.title || 'Untitled', name = long.length > 26 ? long.slice(0, 24).trimEnd() + '…' : long, known = old.get(b.id);
        const s = { b, name, fact: fact(b, city, date), fresh: added.has(b.id), w: ink.measureText(name).width + 3, e: null, side: known?.side,
          weight: Math.sqrt(links.get(b.id) || 0) + (b.rec ? 0 : 2) + (b.code === 'X' ? 6 : 0) };
        if (known?.e && known.name === name && known.fact === s.fact) { s.e = known.e; s.e.of = s; shown.set(b.id, s); }
        else if (known?.e) hide(known);
        old.delete(b.id);
        return s;
      });
      for (const s of old.values()) if (s.e) hide(s);
      ranked = 0;
    },
    /** Bring one building and its neighbours forward. The others step back but stay readable. */
    call(id, others) { held = id ?? null; wanted = others || null; ranked = 0; },
    toggle() { on = !on; box.classList.toggle('none', !on); return on; },
    /** Whether no building at all is on screen. */
    get empty() { return !count; },
    lay(now, spot, taken, width, height, every) {
      if (now - ranked > EVERY) { ranked = now; rank(spot, taken, width, height, every); }
      for (const s of shown.values()) {
        const p = spot(s.b);
        if (p) s.e.style.transform = `translate3d(${p.x.toFixed(2)}px,${p.y.toFixed(2)}px,0)`;
      }
    },
  };
}
