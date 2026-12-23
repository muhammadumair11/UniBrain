function element(tag, text, cls) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  node.textContent = text;
  return node;
}
function row(r, caption, open) {
  const b = element('button', r.title, 'edgeButton');
  b.append(element('small', caption));
  b.onclick = () => open(r);
  return b;
}
export function directory(open, records, connections) {
  const $ = id => document.getElementById(id);
  $('count').textContent =
    records.length +
    (records.length === 1 ? ' record' : ' records') +
    ' · ' +
    connections +
    (connections === 1 ? ' link' : ' links');
  $('how').textContent = records.length
    ? 'Drag to move, Shift-drag to turn, scroll to zoom.'
    : 'Waiting for visible records.';
  $('refresh').onclick = () => location.reload();
  const dialog = $('library'),
    query = $('query'),
    kind = $('kind'),
    shelf = $('shelf');
  const filter = kind.value;
  kind.replaceChildren(new Option('All types', ''));
  for (const type of [...new Set(records.map(r => r.type))].sort())
    kind.add(new Option(type, type));
  kind.value = filter;
  if (kind.selectedIndex < 0) kind.selectedIndex = 0;
  function search() {
    const terms = query.value.trim().toLowerCase().split(/\s+/);
    const matches = records.filter(
      r =>
        (!kind.value || r.type === kind.value) &&
        terms.every(w => (r.path + ' ' + r.title + ' ' + r.tags.join(' ')).toLowerCase().includes(w))
    );
    shelf.replaceChildren(element('small', matches.length + ' visible records'));
    shelf.scrollTop = 0;
    for (const r of matches)
      shelf.append(
        row(r, r.type + ' · ' + r.path, () => {
          dialog.close();
          open(r);
        })
      );
  }
  if (dialog.open) {
    const offset = shelf.scrollTop;
    search();
    shelf.scrollTop = offset;
  } else shelf.replaceChildren();
  query.oninput = kind.onchange = search;
  dialog.onkeydown = e => e.stopPropagation();
  $('dismiss').onclick = () => dialog.close();
  $('directory').onclick = () => {
    search();
    dialog.showModal();
    query.focus();
  };
}
