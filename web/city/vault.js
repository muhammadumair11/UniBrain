const ULID = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';
/** When the note was made: from its ULID when it has one, otherwise its created date. */
function born(data, date) {
  if (/^[0-7][0-9A-HJKMNP-TV-Z]{25}$/.test(data.id || ''))
    return [...data.id.slice(0, 10)].reduce((n, ch) => n * 32 + ULID.indexOf(ch), 0);
  return Date.parse(date) || 0;
}

// Internal keys come from visible paths, never a title or a possibly missing note ID.
export function project(graph) {
  if (graph.schema_version !== 1) throw new Error('Unsupported UniBrain graph');
  const byPath = new Map();
  const records = graph.records.map((data) => {
    const f = data.details || {};
    const type = data.type || 'untyped';
    const date = value => typeof value === 'string' ? value.slice(0, 10) : '';
    const strings = v => Array.isArray(v) ? v.filter(x => typeof x === 'string') : [];
    const r = {
      id: 'note:' + data.path, path: data.path, type, title: data.title || data.path,
      revision: data.revision || '', born: born(data, date(data.created)) || Number.MAX_SAFE_INTEGER, // undated: after everything dated
      made: Date.parse(date(data.created)) || born(data, ''),
      edited: date(data.updated || data.created), date: date(f.date || data.created),
      status: data.status || '', kind: typeof f.kind === 'string' ? f.kind : '',
      tags: strings(data.tags), links: [], edges: [],
      due: date(f.due), deadline: date(f.deadline), completedOn: date(f.completed_on),
      lastContact: date(f.last_contact), resolveBy: date(f.resolve_by), reviewOn: date(f.review_on),
      phase: f.phase, year: f.year, intensity: f.intensity, energy: f.energy,
      confidence: f.confidence, probability: f.probability, choice: f.choice,
      options: strings(f.options), facts: strings(f.facts).map(text => {
        const m = /^(\d{4}-\d\d-\d\d): (.*)/.exec(text);
        return m ? {date:m[1], text:m[2]} : {text};
      }),
    };
    if (f.unconfirmed === true && type === 'person') r.status = 'unconfirmed';
    if (byPath.has(r.path)) throw new Error('Duplicate vault path');
    byPath.set(r.path, r);
    return r;
  });
  for (const edge of graph.links) {
    const from = byPath.get(edge.src), to = byPath.get(edge.dst);
    if (!from || !to) continue;
    from.links.push(to.id);
    from.edges.push({out:true, edge, other:to});
    if (from !== to) to.edges.push({out:false, edge, other:from});
  }
  return records;
}

