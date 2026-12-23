import { renderMarkdown, noteStats } from './markdown.js';

// Reading a note as a thought: the note in the middle, what leads to it on the left, what it
// leads to on the right, and a thread from each neighbour to the line that mentions it.
// Neighbours are fetched ahead of time, so following a link does not wait for the server.

const HIDDEN = new Set(['id', 'title', 'type', 'sensitivity', 'use_limits', 'created', 'updated']);
const FIRST = ['status', 'summary', 'outcome', 'deadline', 'due', 'phase', 'next_actions', 'relationship', 'last_contact', 'choice', 'statement', 'author', 'year', 'date', 'tags'];
const AHEAD = 24, PATIENCE = 12000, KEEP = 240;
const $ = id => document.getElementById(id);
const calm = () => matchMedia('(prefers-reduced-motion:reduce)').matches;

let host = null, trail = [], at = -1, shown = null, large = false, wired = false, drawing = 0, threads = [], lit = null;

const element = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
};
const button = (text, cls, action) => {
  const node = element('button', text, cls);
  node.type = 'button';
  node.onclick = action;
  return node;
};
const words = field => field.replaceAll('_', ' ').replace(/^\w/, c => c.toUpperCase());
const day = value => {
  const d = /^\d{4}-\d\d-\d\d/.test(value) ? new Date(String(value).slice(0, 10) + 'T12:00') : null;
  return d && !isNaN(d) ? d.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }) : String(value);
};

// ---------- notes ----------
const notes = new Map();
class Unreadable extends Error {
  constructor(kind) { super(kind); this.kind = kind; }
}
function load(record) {
  const known = notes.get(record.path);
  if (known && record.revision && known.revision === record.revision) {
    notes.delete(record.path);
    notes.set(record.path, known);
    return known;
  }
  const entry = { revision: record.revision, data: null };
  entry.ready = (async () => {
    let reply;
    try {
      reply = await fetch('record?path=' + encodeURIComponent(record.path), { cache: 'no-store', signal: AbortSignal.timeout(PATIENCE) });
    } catch (error) {
      throw new Unreadable(error.name === 'TimeoutError' ? 'slow' : 'offline');
    }
    if (!reply.ok) throw new Unreadable({ 404: 'gone', 423: 'locked', 403: 'locked' }[reply.status] || 'busy');
    const data = await reply.json().catch(() => null);
    if (data?.path !== record.path) throw new Unreadable('busy');
    entry.data = data;
    return data;
  })();
  entry.ready.catch(() => notes.get(record.path) === entry && notes.delete(record.path));
  notes.set(record.path, entry);
  if (notes.size > KEEP) notes.delete(notes.keys().next().value);
  return entry;
}
async function fetchAhead(records, still) {
  const queue = records.slice(0, AHEAD);
  await Promise.all([0, 1, 2, 3].map(async () => {
    for (let r = queue.shift(); r && still(); r = queue.shift()) {
      const data = await load(r).ready.catch(() => null);
      if (data && still()) describe(r, data);
    }
  }));
}

// ---------- neighbours ----------
/** Records linked to this one, once each, in the order the note mentions them. */
function neighbours(record) {
  const into = new Map(), from = new Map();
  for (const { out, edge, other } of record.edges) {
    if (other === record) continue;
    const side = out ? from : into;
    if (!side.has(other)) side.set(other, []);
    side.get(other).push(edge);
  }
  for (const other of from.keys()) if (into.has(other)) { from.get(other).both = true; into.delete(other); }
  const newest = (a, b) => (b[0].edited || '').localeCompare(a[0].edited || '');
  return { into: [...into].sort(newest), from: [...from].sort((a, b) => (a[1][0].line ?? 0) - (b[1][0].line ?? 0)) };
}
function neuron(record, edges, side) {
  const card = button(null, 'neuron', () => follow(record, null, card)), why = edges.find(e => e.field)?.field || edges.find(e => e.heading)?.heading;
  card.style.setProperty('--hue', host.hue(record));
  card.dataset.path = record.path;
  card.dataset.side = side;
  card.append(element('i'), element('strong', record.title), element('small', [host.kind(record), why && words(why).toLowerCase(), edges.both && 'linked both ways'].filter(Boolean).join(', ')), element('p', ''));
  card.firstChild.setAttribute('aria-hidden', 'true');
  card.children[1].dir = card.lastChild.dir = 'auto';
  card.onpointerenter = card.onfocus = () => light(record.path);
  card.onpointerleave = card.onblur = () => light(null);
  return card;
}
/** The first words of a neighbour, once they have arrived. */
function describe(record, data) {
  const text = String(data.text || '').replace(/```[\s\S]*?```/g, ' ').replace(/^\s*(#+ .*|---+)$/gm, ' ').replace(/^\s*(>\s*)?(\[![^\]]*\][+-]?|[-*+]\s+(\[.\]\s)?|>)/gm, ' ')
    .replace(/!?\[\[([^\]|]+\|)?([^\]]+)\]\]/g, '$2').replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[*_`#|]/g, '').replace(/\s+/g, ' ').trim();
  for (const card of document.querySelectorAll('#reader .neuron')) if (card.dataset.path === record.path) card.lastChild.textContent = text.slice(0, 130) || 'No text yet';
  redraw();
}
function showNeighbours(record) {
  const { into, from } = neighbours(record);
  for (const [id, list, side] of [['readerIn', into, 'in'], ['readerOut', from, 'out']]) {
    const box = $(id).lastElementChild;
    box.replaceChildren(...list.map(([other, edges], i) => {
      const card = neuron(other, edges, side);
      card.style.setProperty('--i', Math.min(i, 9));
      return card;
    }));
    box.scrollTop = 0;
    $(id).firstElementChild.textContent = (side === 'in' ? 'Leads here' : 'Leads to') + ' ' + list.length;
    $(id).hidden = !list.length;
  }
  // Nearest first on both sides, so the visible cards fill in together.
  return Array.from({ length: Math.max(from.length, into.length) }, (_, i) => [from[i]?.[0], into[i]?.[0]]).flat().filter(Boolean);
}

// ---------- threads ----------
function light(path) {
  if (lit === path) return;
  lit = path;
  for (const node of document.querySelectorAll('#reader .neuron, #readerBody .mdWiki.link')) node.classList.toggle('lit', !!path && (node.dataset.path || node.dataset.to) === path);
  redraw();
}
const redraw = () => { drawing ||= requestAnimationFrame(draw); };
function draw() {
  drawing = 0;
  const dialog = $('reader'), svg = $('threads');
  if (!dialog.open || !shown) return;
  const sheet = $('readerSheet').getBoundingClientRect(), mentions = new Map();
  for (const node of $('readerBody').querySelectorAll('.mdWiki.link[data-to]')) {
    const box = node.getBoundingClientRect(), seen = box.top > sheet.top + 4 && box.bottom < sheet.bottom - 4;
    if (!mentions.has(node.dataset.to) || seen && !mentions.get(node.dataset.to).seen) mentions.set(node.dataset.to, { box, seen });
  }
  const next = [], bundled = { in: 0, out: 0 };
  for (const card of dialog.querySelectorAll('.neuron')) {
    const box = card.firstChild.getBoundingClientRect(), frame = card.parentNode.getBoundingClientRect();
    if (!box.width || box.top < frame.top - 6 || box.bottom > frame.bottom + 6) continue;
    const left = card.dataset.side === 'in', x = box.left + box.width / 2, y = box.top + box.height / 2, mention = mentions.get(card.dataset.path);
    const u = left ? sheet.left : sheet.right;
    let v;
    if (mention?.seen) v = mention.box.top + mention.box.height / 2;
    // Mentions out of sight gather at the edge they scrolled past.
    else if (mention) v = mention.box.top < sheet.top + 60 ? sheet.top + 24 + 6 * bundled[card.dataset.side]++ : sheet.bottom - 24 - 6 * bundled[card.dataset.side]++;
    else v = Math.max(sheet.top + 60, Math.min(sheet.bottom - 60, sheet.top + 90 + (y - sheet.top) * .3));
    const bend = Math.max(36, Math.abs(u - x) * .5) * (left ? 1 : -1);
    next.push({ d: `M${x.toFixed(1)} ${y.toFixed(1)}C${(x + bend).toFixed(1)} ${y.toFixed(1)} ${(u - bend).toFixed(1)} ${v.toFixed(1)} ${u.toFixed(1)} ${v.toFixed(1)}`,
      hue: card.style.getPropertyValue('--hue'), cls: (mention?.seen ? 'near' : '') + (lit === card.dataset.path ? ' lit' : '') });
  }
  while (threads.length < next.length) { const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); svg.append(p); threads.push(p); }
  threads.forEach((p, i) => {
    const t = next[i];
    p.style.display = t ? '' : 'none';
    if (t) { p.setAttribute('d', t.d); p.style.stroke = t.hue; p.setAttribute('class', t.cls); }
  });
}

// ---------- the page ----------
/** Links in the text resolve the way the vault resolved them, before any guess by title. */
function resolver(record) {
  const known = new Map(record.edges.filter(e => e.out && e.edge.target).map(e => [e.edge.target.split('#')[0].trim().toLowerCase(), e.other]));
  return name => known.get(name.toLowerCase()) || host.find(name);
}
function byFile(record) {
  return url => {
    let path;
    try { path = decodeURIComponent(url.split('#')[0]); } catch { return null; }
    const parts = path.startsWith('/') ? [] : record.path.split('/').slice(0, -1);
    for (const part of path.split('/')) if (part === '..') parts.pop(); else if (part && part !== '.') parts.push(part);
    return host.find(parts.join('/')) || host.find(path);
  };
}
function valueNode(value, ctx) {
  const node = element('span'), list = Array.isArray(value) ? value : [value];
  node.dir = 'auto';
  list.forEach((item, i) => {
    if (i) node.append(', ');
    if (item && typeof item === 'object') { node.append(Object.entries(item).map(([k, v]) => words(k) + ': ' + (Array.isArray(v) ? v.join(', ') : v)).join(', ')); return; }
    if (typeof item === 'boolean') { node.append(item ? 'Yes' : 'No'); return; }
    const text = String(item);
    if (/^\d{4}-\d\d-\d\d(T.*)?$/.test(text)) node.append(day(text));
    else node.append(...[...renderMarkdown(text.replace(/\n+/g, ' '), ctx).fragment.childNodes].flatMap(p => [...p.childNodes]));
  });
  return node;
}
function showProperties(properties, ctx, entry) {
  const box = $('readerProps');
  const rows = Object.entries(properties).filter(([field, v]) => !HIDDEN.has(field) && v != null && v !== '' && !(Array.isArray(v) && !v.length));
  const rank = ([field]) => (FIRST.indexOf(field) + 1 || 99);
  rows.sort((a, b) => rank(a) - rank(b));
  const list = element('dl');
  const fill = all => list.replaceChildren(...rows.slice(0, all ? rows.length : 4).flatMap(([field, value]) => {
    const dd = element('dd');
    dd.append(valueNode(value, ctx));
    return [element('dt', words(field)), dd];
  }));
  const label = open => open ? 'Show fewer details' : 'Show all ' + rows.length + ' details';
  fill(entry.details);
  box.replaceChildren(list);
  if (rows.length > 4) {
    const more = button(label(entry.details), 'readerMore', () => {
      const open = entry.details = !entry.details;
      more.setAttribute('aria-expanded', open);
      more.textContent = label(open);
      fill(open);
      redraw();
    });
    more.setAttribute('aria-expanded', !!entry.details);
    box.append(more);
  }
  box.hidden = !rows.length;
}
function goToSection(name) {
  const wanted = String(name || '').trim().toLowerCase(), found = shown?.headings || [], hit = wanted && (found.find(h => h.text.toLowerCase() === wanted) || found.find(h => h.text.toLowerCase().includes(wanted)));
  hit?.node.scrollIntoView({ behavior: calm() ? 'auto' : 'smooth', block: 'start' });
}
function showSpine(headings) {
  const spine = $('readerSpine'), tidy = headings.length > 14 ? headings.filter(h => h.level <= 2) : headings.filter(h => h.level <= 3);
  spine.hidden = tidy.length < 2;
  spine.replaceChildren(...(spine.hidden ? [] : tidy.map(h => {
    const tick = button(null, 'level-' + h.level, () => goToSection(h.text));
    tick.append(element('span', h.text));
    tick.onclick = () => h.node.scrollIntoView({ behavior: calm() ? 'auto' : 'smooth', block: 'start' });
    tick.dataset.target = h.id;
    return tick;
  })));
}
function showNote(entry, data, scrollTo) {
  const { record } = entry, properties = data.properties && typeof data.properties === 'object' ? data.properties : {};
  const ctx = { resolve: resolver(record), file: byFile(record), activate: (to, heading, from) => follow(to, heading, from), section: goToSection };
  const stats = noteStats(data.text), made = properties.created && day(properties.created), edited = properties.updated && day(properties.updated);
  $('readerMeta').replaceChildren(...[stats.words ? stats.words.toLocaleString() + (stats.words === 1 ? ' word' : ' words') : '', stats.minutes > 1 ? stats.minutes + ' min read' : '', edited && edited !== made ? 'Edited ' + edited : made ? 'Written ' + made : ''].filter(Boolean).map(text => element('span', text)));
  showProperties(properties, ctx, entry);
  const body = $('readerBody'), page = renderMarkdown(data.text || '', ctx);
  // The title is already at the top of the page.
  if (page.headings[0]?.level === 1 && page.fragment.firstChild === page.headings[0].node && page.headings[0].text.toLowerCase() === record.title.trim().toLowerCase()) page.headings.shift().node.remove();
  body.replaceChildren(page.fragment);
  body.removeAttribute('aria-busy');
  if (!body.childNodes.length) body.append(element('p', record.edges.length ? 'Nothing is written here yet. What it connects to is around it.' : 'Nothing is written here yet.', 'readerEmpty'));
  for (const node of body.querySelectorAll('.mdWiki.link[data-to]')) {
    node.onpointerenter = node.onfocus = () => light(node.dataset.to);
    node.onpointerleave = node.onblur = () => light(null);
  }
  entry.headings = page.headings;
  showSpine(page.headings);
  $('readerFoot').textContent = record.path;
  $('readerScroll').scrollTop = scrollTo || 0;
  if (entry.heading) { goToSection(entry.heading); entry.heading = null; }
  progress();
}
/** Show a note, or say so if something in it cannot be displayed. */
function present(entry, data, scrollTo) {
  try { showNote(entry, data, scrollTo); } catch (error) { console.error(error); showTrouble(entry, 'odd'); }
}
const TROUBLE = {
  odd: ['This note could not be displayed', 'Something in its text is not understood here. You can still open it in Obsidian.'],
  gone: ['This note is no longer here', 'It was moved, deleted or made private since the city last looked.'],
  locked: ['Your vault is locked', 'Unlock UniBrain, then try again.'],
  slow: ['The vault is taking too long', 'Your note is safe. The reply did not arrive in time.'],
  offline: ['UniBrain is not answering', 'Check that the dashboard is still running, then try again.'],
  busy: ['The vault could not be read just now', 'It may be updating. Trying again usually works.'],
};
function showTrouble(entry, kind) {
  const [title, text] = TROUBLE[kind] || TROUBLE.busy, box = element('div', null, 'readerTrouble'), again = button('Try again', '', () => show(entry, { quiet: true }));
  box.setAttribute('role', 'alert');
  box.append(element('strong', title), element('p', text), again);
  $('readerBody').replaceChildren(box);
  $('readerBody').removeAttribute('aria-busy');
  $('readerProps').hidden = $('readerSpine').hidden = true;
  $('readerMeta').textContent = '';
  again.focus();
}
function progress() {
  const scroll = $('readerScroll'), room = scroll.scrollHeight - scroll.clientHeight;
  $('readerProgress').style.transform = `scaleX(${room > 8 ? Math.min(1, scroll.scrollTop / room) : 0})`;
  const line = scroll.getBoundingClientRect().top + 120;
  let active = null;
  for (const h of shown?.headings || []) if (h.node.getBoundingClientRect().top <= line) active = h.id; else break;
  for (const tick of $('readerSpine').children) tick.classList.toggle('active', tick.dataset.target === active);
  redraw();
}
function showTrail() {
  $('readerBack').disabled = at <= 0;
  $('readerForward').disabled = at >= trail.length - 1;
  $('readerTrail').replaceChildren(...trail.slice(Math.max(0, at - 3), at).map((entry, i, list) => button(entry.record.title, '', () => jump(at - list.length + i))));
}

/** Put an entry of the trail on the page. `from` is the element the reader followed to get here. */
async function show(entry, { from, scrollTo = 0, quiet } = {}) {
  shown = entry;
  const { record } = entry, stillHere = () => shown === entry && $('reader').open, dialog = $('reader');
  const start = from?.getBoundingClientRect();
  dialog.style.setProperty('--hue', host.hue(record));
  $('readerKind').textContent = host.kind(record);
  $('readerTitle').textContent = record.title;
  $('readerSheet').classList.toggle('large', large);
  if (!quiet) lit = null;
  const around = showNeighbours(record);
  showTrail();
  const note = load(record);
  if (!note.data) {
    $('readerBody').setAttribute('aria-busy', 'true');
    $('readerBody').replaceChildren(...[88, 97, 92, 64].map(w => { const line = element('span', null, 'readerWait'); line.style.width = w + '%'; return line; }));
    $('readerMeta').textContent = 'Opening…';
    $('readerProps').hidden = $('readerSpine').hidden = true;
    $('readerFoot').textContent = '';
    entry.headings = [];
  } else present(entry, note.data, scrollTo);
  if (!quiet) { host.visit(record); arrive(start); $('readerScroll').focus({ preventScroll: true }); }
  if (!note.data) {
    try {
      const data = await note.ready;
      if (stillHere()) present(entry, data, scrollTo);
    } catch (error) {
      if (stillHere()) showTrouble(entry, error.kind);
    }
  }
  // Replacing the text may have removed whatever had the keyboard.
  if (stillHere() && !dialog.contains(document.activeElement)) $('readerScroll').focus({ preventScroll: true });
  redraw();
  if (stillHere()) fetchAhead(around, stillHere);
}
/** The followed neighbour opens up into the page. */
function arrive(start) {
  if (calm()) return;
  const sheet = $('readerSheet'), end = sheet.getBoundingClientRect(), easing = 'cubic-bezier(.2,.8,.2,1)';
  const first = start?.width ? `translate(${start.left - end.left}px,${start.top - end.top}px) scale(${Math.max(.08, start.width / end.width)},${Math.max(.05, start.height / end.height)})` : 'translateY(26px) scale(.965)';
  sheet.animate([{ transform: first, opacity: start ? .5 : 0 }, { transform: 'none', opacity: 1 }], { duration: 380, easing }).onfinish = redraw;
  // Threads start and end on moving things: draw them again once everything has landed.
  setTimeout(redraw, 800);
  $('threads').animate([{ opacity: 0 }, { opacity: 0, offset: .7 }, { opacity: 1 }], { duration: 900 });
  for (const card of $('reader').querySelectorAll('.neuron')) card.animate([{ opacity: 0, transform: `translateX(${card.dataset.side === 'in' ? -30 : 30}px)` }, { opacity: 1, transform: 'none' }], { duration: 360, easing, delay: 90 + 32 * card.style.getPropertyValue('--i'), fill: 'backwards' });
}
const remember = () => { if (trail[at]) trail[at].scroll = $('readerScroll').scrollTop; };
function follow(record, heading, from) {
  if (record === shown?.record) { if (heading) goToSection(heading); return; }
  remember();
  trail.splice(at + 1);
  trail.push({ record, heading, scroll: 0 });
  at = trail.length - 1;
  show(trail[at], { from });
}
function jump(to) {
  if (to < 0 || to >= trail.length || to === at) return;
  remember();
  at = to;
  show(trail[at], { scrollTo: trail[at].scroll });
}

function wire() {
  if (wired) return;
  wired = true;
  const dialog = $('reader'), scroll = $('readerScroll');
  dialog.addEventListener('cancel', e => { e.preventDefault(); closeReader(); });
  // The browser reports a close late, possibly after another note was opened.
  dialog.addEventListener('close', () => { if (!dialog.open && shown) tidy(); });
  // Keys pressed while reading must not also move the city underneath.
  dialog.addEventListener('keydown', e => {
    e.stopPropagation();
    if (e.metaKey || e.ctrlKey || e.target.closest('pre')) return;
    if (e.key === 'ArrowLeft') { e.preventDefault(); jump(at - 1); }
    if (e.key === 'ArrowRight') { e.preventDefault(); jump(at + 1); }
  });
  dialog.addEventListener('click', e => { if (e.target === dialog) closeReader(); });
  $('readerClose').onclick = closeReader;
  $('readerBack').onclick = () => jump(at - 1);
  $('readerForward').onclick = () => jump(at + 1);
  $('readerVisit').onclick = () => { const { record } = shown; closeReader(); host.goTo(record); };
  $('readerSize').onclick = () => {
    large = !large;
    $('readerSheet').classList.toggle('large', large);
    $('readerSize').setAttribute('aria-pressed', String(large));
    progress();
  };
  scroll.addEventListener('scroll', progress, { passive: true });
  for (const side of dialog.querySelectorAll('.neurons')) side.addEventListener('scroll', redraw, { passive: true });
  addEventListener('resize', redraw);
}

/** The city lends the reader its colours, names, camera and signals. */
export function connect(city) { host = city; wire(); }
export function read(record) {
  if (!record?.path || !host) return;
  trail = [{ record, scroll: 0 }];
  at = 0;
  if (!$('reader').open) $('reader').showModal();
  show(trail[0]);
}
export function readingPath() { return $('reader').open && shown ? shown.record.path : null; }
function tidy() {
  shown = null; trail = []; at = -1; lit = null;
  for (const id of ['readerBody', 'readerProps', 'readerSpine', 'readerTrail']) $(id).replaceChildren();
  for (const id of ['readerIn', 'readerOut']) $(id).lastElementChild.replaceChildren();
  for (const id of ['readerTitle', 'readerMeta', 'readerKind', 'readerFoot']) $(id).textContent = '';
  host.leave();
}
export function closeReader() {
  if (!$('reader').open) return;
  $('reader').close();
  tidy();
}
/** After a vault update: same page, same place, new text. */
export function refreshReader(find) {
  if (!shown) return;
  remember();
  trail = trail.map(entry => ({ ...entry, record: find(entry.record.path), same: entry === trail[at] })).filter(entry => entry.record);
  at = trail.findIndex(entry => entry.same);
  if (at < 0) return closeReader();
  const entry = trail[at], note = load(entry.record);
  shown = entry;
  note.ready.then(() => { if (shown === entry) show(entry, { quiet: true, scrollTo: $('readerScroll').scrollTop }); }, error => { if (shown === entry) showTrouble(entry, error.kind); });
}

/** The card in the side panel that opens a note. */
export function readButton(record) {
  if (!record?.path) return '';
  const box = element('div', null, 'sourceRead'), open = button(null, 'readerOpen', () => read(record)), text = element('span', null, 'readerOpenText');
  open.setAttribute('aria-label', 'Read ' + record.title);
  open.style.setProperty('--hue', host.hue(record));
  text.append(element('strong', 'Read'), element('small', record.path));
  open.append(element('i'), text, element('b', '→'));
  box.append(open);
  open.onpointerenter = open.onfocus = () => load(record).ready.catch(() => {});
  return box;
}
