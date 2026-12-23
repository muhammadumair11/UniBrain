// Turns the vault into a city plan: which record gets a building, where it stands, and what is on each floor.
import {project} from './vault.js';
import {settle, hash, byAge} from './growth.js';
import * as L from './layout.js';
export function plan(graph) {
const records = project(graph).sort(byAge), TODAY = graph.today;
const byId = new Map(records.map(r => [r.id, r]));
const near = new Map(records.map(r => [r.id, new Set]));
for (const r of records) for (const l of [...(r.links || []), ...(r.contradicts ? [r.contradicts].flat() : [])]) if (byId.has(l) && l !== r.id) { near.get(r.id).add(l); near.get(l).add(r.id); }
const linked = id => [...(near.get(id) || [])];
const linkCount = [...near.values()].reduce((n, s) => n + s.size, 0) / 2;
const days = d => (Date.parse(TODAY) - Date.parse(d)) / 864e5;
const fresh = r => r.edited && days(r.edited) < 7 && days(r.edited) >= 0;
const freshCount = records.filter(fresh).length;
const of = (...t) => records.filter(r => t.includes(r.type));
const rank = { doing: 0, todo: 1, open: 1, done: 3, dropped: 4 };
const order = ids => ids.map(i => byId.get(i)).sort((a, b) => (rank[a.status] ?? 2) - (rank[b.status] ?? 2) || (b.edited || '').localeCompare(a.edited || ''));
const pick = (id, types, test = () => true) => order(linked(id).filter(i => types.includes(byId.get(i).type) && test(byId.get(i))));
const open = r => r.status === 'todo' || r.status === 'doing', shut = r => r.status === 'done' || r.status === 'dropped';
const fact = (parent, i, title, extra = {}) => ({ id: `${parent.id}~${i}`, type: 'fact', title, text: '', parent: parent.id, ...extra });
const F = (name, theme, items, note) => ({ name, theme, items, note });
const some = fs => { const k = fs.filter(f => f.items.length || f.keep); return k.length ? k : fs.slice(0, 1); };
const keep = f => (f.keep = true, f);
const MOMENT = ['journal', 'event', 'conversation', 'action', 'arising'], WHY = ['goal', 'value', 'aspiration', 'area'];
const plans = {
  project: r => [keep(Object.assign(F('Work', 'workshop', pick(r.id, ['task'], open), 'Tasks still to do or under way.'), { empty: r.status === 'done' ? 'Nothing left to do. This project is finished.' : 'No open tasks.' })), F('Finished', 'archive', pick(r.id, ['task'], shut), 'Tasks that are done, and ones dropped with a reason.'), keep(F('Research', 'library', pick(r.id, ['source', 'claim', 'idea', 'playbook', 'note', 'document']), 'Sources, claims, ideas and other notes linked to it.')), keep(F('People', 'lounge', pick(r.id, ['person', 'organization']), 'People and organizations linked to this project.')), F('Moments', 'cafe', pick(r.id, MOMENT), 'Days, talks and events that touched it.'), keep(F('Decisions and predictions', 'boardroom', pick(r.id, ['decision', 'prediction', 'opportunity']), 'Choices, forecasts and openings linked to this project.')), keep(F('Purpose', 'terrace', pick(r.id, WHY), 'Why this project exists.'))],
  person: r => [keep(F('Known facts', 'lobby', (r.facts || []).map((f, i) => fact(r, i, f.text, { date: f.date })), 'Only what has been written down. Nothing is guessed.')), F('Moments', 'cafe', pick(r.id, MOMENT), 'Talks, events, diary pages and feelings that mention them.'), F('Shared work', 'models', pick(r.id, ['project', 'task', 'decision', 'prediction', 'opportunity', 'idea', 'source', 'claim', 'goal']), 'Work and notes linked to this person.'), F('Their circle', 'lounge', pick(r.id, ['person', 'organization', 'area']), 'People and places they are linked to.')],
  organization: r => [keep(F('People', 'lounge', pick(r.id, ['person']), 'People you have linked to this organization.')), F('Dealings', 'embassy', pick(r.id, ['project', 'task', 'opportunity', 'decision', 'area']), 'Work and openings that involve it.'), F('Records', 'library', pick(r.id, ['source', 'claim', 'idea', 'organization', ...MOMENT]), 'Other notes linked to it.')],
  area: r => [keep(F('Projects', 'models', pick(r.id, ['project']), 'Projects that belong to this part of life.')), F('Tasks', 'workshop', pick(r.id, ['task']), 'Tasks linked to this area.'), F('Notes and people', 'studio', pick(r.id, ['idea', 'playbook', 'source', 'claim', 'decision', 'prediction', 'pattern', ...MOMENT, 'person', 'organization']), 'Notes and people linked to it.'), keep(F('What matters', 'terrace', pick(r.id, ['goal', 'value', 'aspiration']), 'Goals and values it serves.'))],
  source: r => [keep(F('Linked ideas', 'gallery', pick(r.id, ['claim', 'idea', 'playbook']), 'Claims and ideas linked to this source.')), F('Who uses it', 'models', pick(r.id, ['project', 'decision', 'prediction', 'task', 'area', 'goal']), 'Work linked to this source.'), F('Around it', 'cafe', pick(r.id, ['person', 'organization', 'source', ...MOMENT]), 'People and moments linked to it.')],
  decision: r => [keep(F('The options', 'boardroom', (r.options || []).map((o, i) => fact(r, i, o, { chosen: o === r.choice })), 'Every road considered, chosen or not.')), F('Linked evidence', 'gallery', pick(r.id, ['claim', 'source', 'idea', 'prediction']), 'Evidence linked to the choice.'), F('What it touches', 'models', pick(r.id, ['project', 'task', 'person', 'organization', 'area', 'goal', 'value', ...MOMENT]), 'Related work and people.')],
  prediction: r => [keep(F('The forecast', 'observatory', [r], 'What you expected, and how sure you were.')), F('What it is about', 'models', pick(r.id, records.map(x => x.type).filter((t, i, a) => a.indexOf(t) === i)), 'Records it was made from.')],
  opportunity: r => [F('In the hold', 'hold', pick(r.id, records.map(x => x.type).filter((t, i, a) => a.indexOf(t) === i && !['person', 'organization'].includes(t))), 'Work and evidence linked to it.'), F('On board', 'cabin', pick(r.id, ['person', 'organization']), 'Who is involved.'), keep(F('The ticket', 'dock', [r], 'What is on offer and when it sails.'))],
};
const KIND = { project: 'tower', person: 'townhouse', organization: 'campus', area: 'wardhall', source: 'library', decision: 'court', prediction: 'observatory' };
const CODE = { project: 'P', person: 'H', organization: 'O', area: 'A', source: 'L', decision: 'R', prediction: 'R' };
const LOOKS = 2520; // divisible by every style count, so all variants stay equally likely
const buildings = [];
// Long floors are split, first into storeys of 24 and then into larger ones, 80 at most.
const storeys = f => { const n = f.items.length, size = Math.max(24, Math.min(80, Math.ceil(n / 3))); return n <= 30 ? [f] : Array.from({ length: Math.ceil(n / size) }, (_, i) => ({ ...f, name: f.name + ' ' + (i + 1), items: f.items.slice(i * size, (i + 1) * size) })); };
/** A building's look comes from its own identity, never from the plot it stands on. */
const add = b => {
  b.floors = some(b.floors).flatMap(storeys);
  b.seed ??= hash(b.id) % LOOKS + 1;
  const items = b.rec ? [b.rec] : b.floors.flatMap(f => f.items).sort(byAge);
  b.born = items[0]?.born ?? 0;
  b.path = items[0]?.path ?? '';
  b.made = items.reduce((t, r) => r.made && r.made < t ? r.made : t, Infinity);
  b.lit = items.some(fresh);
  b.spec = { floors: b.floors.length, seed: b.seed, status: b.status || '' };
  buildings.push(b);
};
// links that fit no floor above go on the floor for mixed notes, so nothing linked is left out
const MIXED = { project: 'Research', person: 'Shared work', organization: 'Records', area: 'Notes and people', source: 'Around it', decision: 'What it touches' };
for (const [t, name] of Object.entries(MIXED)) { const was = plans[t]; plans[t] = r => { const fs = was(r), seen = new Set(fs.flatMap(f => f.items.map(i => i.id))), rest = linked(r.id).filter(i => !seen.has(i)); if (rest.length) fs.find(f => f.name === name).items.push(...order(rest)); return fs; }; }
for (const type of Object.keys(KIND)) for (const r of of(type))
  add({ id: r.id, rec: r, title: r.title, type, code: CODE[type], kind: KIND[type], status: r.status, floors: plans[type](r) });

// Everything else shares a building with its own kind. A group fills one building before the
// next one opens, in creation order, so growth only ever adds to the end.
function shared(rows, groupOf, size, make) {
  const groups = new Map();
  for (const r of rows) { const key = groupOf(r); if (key == null) continue; if (!groups.has(key)) groups.set(key, []); groups.get(key).push(r); }
  for (const [key, all] of groups) for (let v = 0; v * size < all.length; v++) {
    const b = make(key, order(all.slice(v * size, (v + 1) * size).map(r => r.id)), v);
    add({ ...b, id: b.id + (v ? '//' + (v + 1) : ''), title: b.title + (v ? ' ' + (v + 1) : '') });
  }
}
const plural = { note: 'Notes', document: 'Documents', claim: 'Claims' };
const kindsIn = rows => [...new Set(rows.map(r => r.type))].sort();
// Notes live in the building of their folder. A note that has a folder to itself joins the parent.
const folder = r => { const at = r.path.split('/'), file = at.pop().replace(/\.md$/, ''); if (at.length > 1 && at.at(-1) === file) at.pop(); return at.join('/'); };
const spoken = path => (path.split('/').at(-1) || 'Loose notes').replace(/^\d+[\s._-]+/, '');
shared(of('note', 'document', 'claim'), folder, 72, (key, rows) => ({ id: 'hall:' + key, title: spoken(key), type: 'note', code: 'E', kind: 'hall',
  text: key ? 'Notes kept in ' + key + '.' : 'Notes at the top of the vault.', floors: kindsIn(rows).map(t => F(plural[t], 'library', rows.filter(r => r.type === t), 'Open a record to read the original.')) }));
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
shared(of(...MOMENT), r => /^\d{4}-(?:0[1-9]|1[0-2])/.exec(r.date)?.[0] || '', 160, (key, rows) => { const mine = (...t) => rows.filter(r => t.includes(r.type)), name = key ? MONTHS[+key.slice(5) - 1] + ' ' + key.slice(0, 4) : 'Undated days';
  return { id: 'month:' + key, title: name, type: 'journal', code: 'M', kind: 'monthhouse', seed: +key.slice(5) || 12, text: `Diary pages, talks, events, actions and feelings from ${name}.`, floors: [F('Diary pages', 'scriptorium', mine('journal'), 'One page per day that was written.'), F('Talks and events', 'cafe', mine('conversation', 'event'), 'Who you met and what happened.'), F('Things done', 'yard', mine('action'), 'Actions you recorded.'), F('Feelings', 'quiet', mine('arising'), 'Feelings you noticed. They pass through; they are not you.')] }; });
const STAGE = { doing: 'Under way', todo: 'To do', done: 'Done', dropped: 'Dropped' };
shared(of('task'), r => Object.hasOwn(STAGE, r.status) ? r.status : 'todo', 120, (key, rows, v) => {
  const by = new Map(), ended = key === 'done' || key === 'dropped', themes = ended ? ['archive', 'postroom', 'library', 'gallery'] : ['workshop', 'yard', 'studio', 'models'];
  for (const t of rows) { const p = t.links.map(x => byId.get(x)).find(x => x?.type === 'project')?.id || ''; by.set(p, [...(by.get(p) || []), t]); }
  const big = [...by].filter(([p]) => p).sort((a, b) => b[1].length - a[1].length).slice(0, 3), rest = rows.filter(t => !big.some(([, l]) => l.includes(t)));
  return { id: 'depot:' + key, title: STAGE[key], type: 'task', code: 'T', kind: 'depot', seed: ['doing', 'todo', 'done', 'dropped'].indexOf(key) + 1 + v * 4, status: key, text: key === 'dropped' ? 'Tasks you chose to stop, each kept with its reason.' : `Tasks marked “${STAGE[key].toLowerCase()}”, sorted by project.`, floors: [...big.map(([p, l], i) => F(byId.get(p).title, themes[i], l, 'Tasks from this project.')), F('Everything else', themes[3], rest, 'Tasks from other projects, or none.')] }; });
shared(of('idea', 'playbook'), r => r.type === 'playbook' ? 'playbook' : r.kind || 'idea', 48, (key, rows) => ({ id: 'garden:' + key, title: key === 'playbook' ? 'Playbooks' : key[0].toUpperCase() + key.slice(1) + 's', type: 'idea', code: 'G', kind: 'greenhouse',
  text: key === 'playbook' ? 'Ways of doing things that worked before.' : 'Ideas of this kind, newest first.', floors: [F(key === 'playbook' ? 'Tool chests' : 'Seed beds', key === 'question' ? 'studio' : key === 'plan' ? 'glasshouse' : key === 'playbook' ? 'yard' : 'terrace', rows, 'Pick one to read it.')] }));
shared(of('opportunity'), () => '', 12, (key, rows, v) => ({ id: 'port', title: 'Opportunities', type: 'opportunity', code: 'W', kind: v < L.piers.length ? 'ship' : 'campus', ...(v < L.piers.length ? { ...L.piers[v], size: 18 } : {}), text: 'Opportunities by recorded deadline.',
  floors: [F('Opportunities', 'hold', rows.sort((a, b) => (a.deadline || '9').localeCompare(b.deadline || '9')), 'Select a record to see its details.')] }));
shared(of('capture'), () => '', 96, (key, rows) => ({ id: 'inbox', title: 'Inbox', type: 'capture', code: 'I', kind: 'station', text: 'Captured items by status.',
  floors: [F('New', 'dock', rows.filter(r => r.status === 'new'), 'Waiting for review.'), F('Other captures', 'postroom', rows.filter(r => r.status !== 'new'), 'Other visible captures.')] }));
const SELF = ['profile', 'portrait', 'pattern', 'goal', 'aspiration', 'value', 'constitution'];
add({ id: 'home', title: 'Home', type: 'value', code: 'X', kind: 'home', text: 'You. The city grows outward from here.', floors: [F('Portraits', 'mirrors', order(of('profile', 'portrait', 'pattern', 'constitution').map(r => r.id)), 'Who you are, in your words and in drafts you can reject.'), F('Goals', 'hall', order(of('goal').map(r => r.id)), 'What you are aiming for.'), F('Hopes', 'studio', order(of('aspiration').map(r => r.id)), 'Longer hopes, tethered but not yet landed.'), keep(F('Values', 'terrace', order(of('value').map(r => r.id)), 'The compasses you steer by. Only you can set them.'))] });
// No secret counts or placeholders. All remaining visible types live in the archive.
const housed = new Set([...Object.keys(KIND), ...Object.keys(plural), ...MOMENT, ...SELF, 'task', 'idea', 'playbook', 'opportunity', 'capture']);
shared(records.filter(r => !housed.has(r.type)), () => '', 120, (key, rows) => ({ id: 'archive', title: 'Archive', type: 'archive', code: 'B', kind: 'bank', text: 'Additional record types in your vault.',
  floors: kindsIn(rows).map(t => F(t[0].toUpperCase() + t.slice(1).replaceAll('_', ' '), 'archive', rows.filter(r => r.type === t), 'Visible records filed by type.')) }));
const growth = settle(buildings);
/** record id -> building that is its own home, or the collection building that shelves it */
const home = new Map; for (const b of buildings) { if (b.rec) home.set(b.rec.id, { b, floor: -1 }); } for (const b of buildings) if (!b.rec) b.floors.forEach((f, i) => f.items.forEach(r => { if (!home.has(r.id)) home.set(r.id, { b, floor: i }); }));
// Count primary addresses only. A link may also put a copy on a project floor.
const NAMES = { P: 'Projects', H: 'People', L: 'Sources', O: 'Organizations', A: 'Areas', M: 'Days', T: 'Tasks', R: 'Reasoning', G: 'Ideas', X: 'You', B: 'Archive', E: 'Notes', I: 'Inbox', W: 'Opportunities' };
const areas = new Map();
for (const b of buildings) { if (!areas.has(b.code)) areas.set(b.code, { code: b.code, name: NAMES[b.code], n: 0, sites: [] }); areas.get(b.code).sites.push(b); }
for (const { b } of home.values()) areas.get(b.code).n++;
const middle = (list, axis) => list.map(b => b[axis]).sort((a, b) => a - b)[list.length >> 1];
const districts = [...areas.values()].filter(d => d.n).sort((a, b) => b.n - a.n).map(({ sites, ...d }) => ({ ...d, x: middle(sites, 'x'), z: middle(sites, 'z') }));
/** every pair of buildings joined by at least one link: the city's synapses. Cars drive the ones on land. */
const joined = new Map();
for (const [a, s] of near) for (const c of s) { if (a > c) continue; const A = home.get(a).b, B = home.get(c).b; if (A === B) continue; const key = A.id < B.id ? A.id + '|' + B.id : B.id + '|' + A.id, known = joined.get(key); if (known) known.n++; else joined.set(key, { a: A, b: B, from: byId.get(a), to: byId.get(c), n: 1 }); }
const synapses = [...joined.values()], trips = synapses.filter(t => t.a.kind !== 'ship' && t.b.kind !== 'ship');
if (home.size !== records.length) throw new Error('Incomplete city layout');
return {records,TODAY,buildings,home,districts,synapses,trips,byId,near,linkCount,freshCount,growth};
}
