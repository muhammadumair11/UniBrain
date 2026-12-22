// Turns the vault into a city plan: which record gets a building, where it stands, and what is on each floor.
import {project} from './vault.js';
import {addresses} from './growth.js';
import * as L from './layout.js';
export function plan(graph, previous) {
const records = project(graph), TODAY = graph.today;
const land = addresses(records, previous);
const overflow = new Map();
const primary = new Set(['project','person','organization','area','source','decision','prediction','opportunity']);
for (const r of records) {
  if (primary.has(r.type)) continue;
  const limit = r.type === 'journal' ? 144 : 36;
  const n = land.index(r) - limit;
  if (n < 0) continue;
  const group = Math.floor(n/24), key = JSON.stringify([r.type,group]);
  if (!overflow.has(key)) overflow.set(key,{type:r.type,group,items:[]});
  overflow.get(key).items.push(r);
}
const extra = new Set([...overflow.values()].flatMap(g=>g.items));
const core = records.filter(r=>!extra.has(r));
const byId = new Map(records.map(r => [r.id, r]));
const near = new Map(records.map(r => [r.id, new Set]));
for (const r of records) for (const l of [...(r.links || []), ...(r.contradicts ? [r.contradicts].flat() : [])]) if (byId.has(l) && l !== r.id) { near.get(r.id).add(l); near.get(l).add(r.id); }
const linked = id => [...(near.get(id) || [])];
const linkCount = [...near.values()].reduce((n, s) => n + s.size, 0) / 2;
const days = d => (Date.parse(TODAY) - Date.parse(d)) / 864e5;
const fresh = r => r.edited && days(r.edited) < 7 && days(r.edited) >= 0;
const freshCount = records.filter(fresh).length;
const of = (...t) => core.filter(r => t.includes(r.type));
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
const KIND = { project: 'tower', person: 'townhouse', organization: 'campus', area: 'wardhall', source: 'library', decision: 'court', prediction: 'observatory', opportunity: 'ship' };
const buildings = [];
const add = (b, lot) => { b.floors = some(b.floors).flatMap(f => {
  if (f.items.length <= 80) return [f];
  return Array.from({length:Math.ceil(f.items.length/80)}, (_,i) =>
    ({...f, name:f.name+' · '+(i+1), items:f.items.slice(i*80,i*80+80)}));
}); const ids = b.floors.flatMap(f => f.items); b.lit = b.rec ? fresh(b.rec) : ids.some(fresh); Object.assign(b, { x: lot.x, z: lot.z, ry: lot.ry || 0, size: lot.size || 20, spec: { floors: b.floors.length, seed: b.seed, status: b.status || '' } }); buildings.push(b); return b; };
const lotsOf = code => L.blocks.filter(b => b.code === code).flatMap(L.lots);
const central = a => a.sort((p, q) => Math.hypot(p.x, p.z) - Math.hypot(q.x, q.z));
// links that fit no floor above go on the floor for mixed notes, so nothing linked is left out
const MIXED = { project: 'Research', person: 'Shared work', organization: 'Records', area: 'Notes and people', source: 'Around it', decision: 'What it touches' };
for (const [t, name] of Object.entries(MIXED)) { const was = plans[t]; plans[t] = r => { const fs = was(r), seen = new Set(fs.flatMap(f => f.items.map(i => i.id))), rest = linked(r.id).filter(i => !seen.has(i)); if (rest.length) fs.find(f => f.name === name).items.push(...order(rest)); return fs; }; }
// Individual landmarks continue into new blocks. The harbour groups
// twelve opportunities per ship before opening local exchanges.
function own(type, lots) {
  const ships = new Map();
  for (const r of of(type)) {
    const i = land.index(r);
    if (type === 'opportunity') {
      const n = Math.floor(i/12);
      if (!ships.has(n)) ships.set(n,[]);
      ships.get(n).push(r);
      continue;
    }
    const build = lot => add({id:r.id, rec:r, title:r.title, type, kind:KIND[type],
      seed:i+1, status:r.status, floors:plans[type](r)},lot);
    if (lots[i]) build(lots[i]);
    else land.reserve(lots[0].size===10,build);
  }
  for (const [n,items] of ships) {
    const build = lot => add({id:'port-'+n,title:'Opportunities '+(n+1),type,
      kind:lots[n]?'ship':'campus',seed:n+1,text:'Opportunities by recorded deadline.',
      floors:[F('Opportunities','hold',items.sort((a,b)=>(a.deadline||'9').localeCompare(b.deadline||'9')),'Select a record to see its details.')]},lot);
    if (lots[n]) build(lots[n]);
    else land.reserve(false,build);
  }
}
own('project', central(lotsOf('P'))); own('person', lotsOf('H')); own('organization', lotsOf('O')); own('area', lotsOf('A')); own('source', central(lotsOf('L')));
const R = lotsOf('R'); own('decision', R.slice(0, 8)); own('prediction', R.slice(8)); own('opportunity', L.piers.map(p => ({ ...p, size: 18 })));
const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'], monthLots = lotsOf('M').sort((a, b) => a.z - b.z || a.x - b.x);
MONTHS.forEach((m, i) => { const mine = t => order(core.filter(r => t.includes(r.type) && r.date && +r.date.slice(5, 7) === i + 1).map(r => r.id)); add({ id: 'month-' + (i + 1), title: m, type: 'journal', kind: 'monthhouse', seed: i + 1, text: `Diary pages, talks, events, actions and feelings from ${m} across all years.`, floors: [keep(F('Diary pages', 'scriptorium', mine(['journal']), 'One page per day that was written.')), F('Talks and events', 'cafe', mine(['conversation', 'event']), 'Who you met and what happened.'), F('Things done', 'yard', mine(['action']), 'Actions you recorded.'), F('Feelings', 'quiet', mine(['arising']), 'Feelings you noticed. They pass through; they are not you.')] }, monthLots[i]); });
const tl = lotsOf('T'); [['doing', 'Under way'], ['todo', 'To do'], ['done', 'Done'], ['dropped', 'Dropped']].forEach(([s, name], i) => {
  const all = order(of('task').filter(t => t.status === s).map(t => t.id)), by = new Map; for (const t of all) { const p = (t.links || []).map(x => byId.get(x)).find(x => x?.type === 'project'); by.set(p?.id || '', [...(by.get(p?.id || '') || []), t]); }
  const rooms = s === 'done' || s === 'dropped' ? ['archive', 'postroom', 'library', 'gallery'] : ['workshop', 'yard', 'studio', 'models'];
  const big = [...by].filter(([p]) => p).sort((a, b) => b[1].length - a[1].length).slice(0, 3), rest = all.filter(t => !big.some(([, l]) => l.includes(t)));
  add({ id: 'depot-' + s, title: name, type: 'task', kind: 'depot', seed: i + 1, status: s, text: s === 'dropped' ? 'Tasks you chose to stop, each kept with its reason.' : `Every task marked “${s === 'doing' ? 'doing' : s === 'todo' ? 'to do' : 'done'}”, sorted by project.`, floors: [...big.map(([p, l]) => F(byId.get(p).title, rooms[big.findIndex(x => x[0] === p)], l, 'Tasks from this project.')), F('Everything else', rooms[3], rest, 'Tasks from other projects, or none.')] }, tl[i]);
});
const ideas = order(of('idea').map(r=>r.id)).sort((a,b)=>a.date.localeCompare(b.date));
const gl=lotsOf('G'), per=Math.ceil(ideas.length/4);
for(let i=0;i<4;i++){
  const rows=ideas.slice(i*per,(i+1)*per);
  if(!rows.length) continue;
  add({id:'ideas-'+i,title:'Idea garden '+(i+1),type:'idea',kind:'greenhouse',seed:i+1,
    text:'Ideas grouped by their recorded kind.', floors:[...new Set(rows.map(r=>r.kind))].map(k=>
      F(k || 'Unclassified', k==='question'?'studio':k==='plan'?'glasshouse':'terrace',
        rows.filter(r=>r.kind===k),'Ideas in this collection.'))},gl[i]);
}
add({ id: 'playbooks', title: 'Playbooks', type: 'playbook', kind: 'greenhouse', seed: 5, text: 'Ways of doing things that worked before.', floors: [F('Tool chests', 'yard', order(of('playbook').map(r => r.id)), 'Each chest is one playbook.')] }, gl[4]);
const all = (...t) => order(of(...t).map(r => r.id)), one = c => lotsOf(c)[0];
add({ id: 'home', title: 'Home', type: 'value', kind: 'home', seed: 1, text: 'You. Only you can change the values and goals kept here.', floors: [F('Portraits', 'mirrors', all('portrait', 'pattern'), 'Descriptions the AI drafted from your notes. You can reject any of them in UniBrain.'), F('Goals', 'hall', all('goal'), 'What you are aiming for.'), F('Hopes', 'studio', all('aspiration'), 'Longer hopes, tethered but not yet landed.'), F('Values', 'terrace', all('value'), 'The compasses you steer by. Only you can set them.')] }, one('X'));
add({id:'notes',title:'Reading hall',type:'note',kind:'hall',seed:1,
  text:'Visible notes, documents and claims.',floors:['note','document','claim'].map(type=>
    F(type[0].toUpperCase()+type.slice(1)+'s','library',all(type),'Open a record to read the original.'))},one('E'));
add({id:'inbox',title:'Inbox',type:'capture',kind:'station',seed:1,text:'Captured items by status.',
  floors:[F('New','dock',all('capture').filter(r=>r.status==='new'),'Waiting for review.'),
  F('Other captures','postroom',all('capture').filter(r=>r.status!=='new'),'Other visible captures.')]},one('I'));
for (const {type,group,items} of overflow.values()) {
  land.reserve(true,lot=>add({id:'annex-'+type+'-'+group,
    title:type[0].toUpperCase()+type.slice(1)+' annex '+(group+1),
    type: ['task','idea','journal','capture'].includes(type)?type:
      ['claim','document','note'].includes(type)?'note':'archive',
    kind:'library',seed:group+1,text:'Neighbourhood collection',
    floors:[F('Records','library',order(items.map(r=>r.id)),'Select a record to explore its links.')]},lot));
}

// No secret counts or placeholders. All remaining visible types live in the archive.
const assigned = new Set(buildings.flatMap(b=>b.rec?[b.rec.id]:b.floors.flatMap(f=>f.items.map(r=>r.id))));
const remainder = records.filter(r=>!assigned.has(r.id));
const groups = [...new Set(remainder.map(r=>r.type))].map(type=>
  F(type,'archive',remainder.filter(r=>r.type===type),'Visible records filed by type.'));
add({id:'archive',title:'Archive',type:'archive',kind:'bank',seed:1,text:'Additional record types in your vault.',
  floors:groups.length?groups:[F('Archive','archive',[],'')]},one('B'));
const growth = land.finish(buildings);
/** record id -> building that is its own home, or the collection building that shelves it */
const home = new Map; for (const b of buildings) { if (b.rec) home.set(b.rec.id, { b, floor: -1 }); } for (const b of buildings) if (!b.rec) b.floors.forEach((f, i) => f.items.forEach(r => { if (!home.has(r.id)) home.set(r.id, { b, floor: i }); }));
// claims have no building of their own: they live with the source that taught them, or else the first building that shelves them
for (const pass of [b => b.kind === 'library', () => true]) for (const b of buildings) if (pass(b)) b.floors.forEach((f, i) => f.items.forEach(r => { if (byId.has(r.id) && !home.has(r.id)) home.set(r.id, { b, floor: i }); }));
// Count primary addresses only. A link may also put a copy on a project floor.
const counts = new Map();
for (const {b} of home.values()) {
  const type = b.type === 'prediction' ? 'decision' : b.type === 'playbook' ? 'idea' : b.type;
  counts.set(type,(counts.get(type) || 0)+1);
}
const districts = [['P', 'Projects', 'project'], ['H', 'People', 'person'], ['L', 'Sources', 'source'], ['O', 'Organizations', 'organization'], ['A', 'Areas', 'area'], ['M', 'Journal', 'journal'], ['T', 'Tasks', 'task'], ['R', 'Reasoning', 'decision'], ['G', 'Ideas', 'idea'], ['X', 'Me', 'value'], ['B', 'Archive', 'archive'], ['E', 'Reading hall', 'note'], ['I', 'Inbox', 'capture'], ['W', 'Opportunities', 'opportunity']].map(([code, name, type]) => {
  const blocks = code === 'W' ? L.piers : code === 'A' ? [L.blockAt(2,5)] : L.blocks.filter(b => b.code === code);
  const sites=buildings.filter(b=>b.type===type || (type==='decision'&&b.type==='prediction'));
  const center = axis => sites.length ? sites.reduce((sum,b)=>sum+b[axis],0)/sites.length :
    blocks.reduce((sum,p) => sum+p[axis],0) / blocks.length;
  return {code,name,x:center('x'),z:center('z'),n:counts.get(type) || 0};
});
/** links between two different buildings: these are what the cars drive */
const trips = []; { const seen = new Set; for (const [a, s] of near) for (const c of s) { const A = home.get(a)?.b, B = home.get(c)?.b; if (!A || !B || A === B || A.kind === 'ship' || B.kind === 'ship') continue; const key = [A.id, B.id].sort().join('|'); if (!seen.has(key)) { seen.add(key); trips.push({ a: A, b: B, from: byId.get(a), to: byId.get(c) }); } } }
if (home.size !== records.length) throw new Error('Incomplete city layout');
return {records,TODAY,buildings,home,districts,trips,byId,linked,linkCount,fresh,freshCount,growth};
}
