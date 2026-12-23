import { renderMarkdown, noteStats } from './markdown.js';

const SKIP = new Set(['id', 'title', 'type', 'sensitivity', 'use_limits']);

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
    ? 'Click a building, drag to move, scroll to zoom.'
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

// ---------- reading view ----------
const $id = id => document.getElementById(id);
let current = null;
let sequence = 0;
let largeText = false;
let wired = false;

function typeLabel(r) {
  if (!r?.type) return 'Original document';
  return r.type.replaceAll('_', ' ');
}

function humanize(field) {
  return field.replaceAll('_', ' ').replace(/^\w/, c => c.toUpperCase());
}

function formatValue(value) {
  if (Array.isArray(value)) return value.map(formatValue).join(', ');
  if (value && typeof value === 'object') {
    return Object.entries(value)
      .map(([k, v]) => humanize(k) + ': ' + formatValue(v))
      .join(' · ');
  }
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return String(value).replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, target, alias) => alias || target);
}

function renderProperties(box, properties) {
  box.replaceChildren();
  const entries = Object.entries(properties || {}).filter(
    ([field, value]) =>
      !SKIP.has(field) &&
      value != null &&
      value !== '' &&
      !(Array.isArray(value) && !value.length)
  );
  if (!entries.length) {
    box.hidden = true;
    return;
  }
  for (const [field, value] of entries) {
    const chip = element('div', '', 'readerProp');
    chip.append(element('span', humanize(field), 'readerPropKey'));
    chip.append(element('span', formatValue(value), 'readerPropValue'));
    box.append(chip);
  }
  box.hidden = false;
}

function loadingBlock() {
  const box = element('div', '', 'readerLoading');
  box.setAttribute('role', 'status');
  for (let i = 0; i < 6; i++) box.append(element('span', ''));
  box.append(element('p', 'Opening the original note from your vault…'));
  return box;
}

function setProgress(ratio) {
  const bar = $id('readerBar');
  if (bar) bar.style.width = Math.round(Math.max(0, Math.min(1, ratio)) * 100) + '%';
  const label = $id('readerProgressText');
  if (label) {
    label.hidden = ratio < 0;
    if (ratio >= 0) label.textContent = Math.round(Math.max(0, Math.min(1, ratio)) * 100) + '% read';
  }
}

function updateProgress() {
  const scroller = $id('readerScroll');
  if (!scroller) return;
  const max = scroller.scrollHeight - scroller.clientHeight;
  const ratio = max > 4 ? Math.min(1, Math.max(0, scroller.scrollTop / max)) : -1;
  const bar = $id('readerBar');
  if (bar) bar.style.width = ratio < 0 ? '0%' : Math.round(ratio * 100) + '%';
  const label = $id('readerProgressText');
  if (label) {
    label.hidden = ratio < 0;
    if (ratio >= 0) label.textContent = Math.round(ratio * 100) + '% read';
  }
  const toc = $id('readerToc');
  if (toc && !toc.hidden) {
    const line = scroller.getBoundingClientRect().top + 96;
    let active = null;
    for (const heading of $id('readerBody').querySelectorAll('.mdH')) {
      if (heading.getBoundingClientRect().top <= line) active = heading;
      else break;
    }
    for (const button of toc.querySelectorAll('button'))
      button.classList.toggle('active', button.dataset.target === active?.id);
  }
}

function buildToc(headings, stats) {
  const nav = $id('readerToc');
  const layout = $id('readerLayout');
  nav.replaceChildren();
  const items = headings.filter(h => h.level <= 3 && h.text);
  if (items.length < 2 || stats.words < 70) {
    nav.hidden = true;
    layout.classList.remove('hasToc');
    return;
  }
  nav.hidden = false;
  layout.classList.add('hasToc');
  nav.append(element('strong', 'In this note'));
  for (const heading of items) {
    const button = element('button', heading.text, 'depth-' + heading.level);
    button.type = 'button';
    button.dataset.target = heading.id;
    button.onclick = () => {
      const target = document.getElementById(heading.id);
      if (target)
        target.scrollIntoView({
          behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth',
          block: 'start',
        });
    };
    nav.append(button);
  }
}

function renderDocument(data, state) {
  const props = data.properties && typeof data.properties === 'object' ? data.properties : {};
  $id('readerTitle').textContent = String(state.r.title || props.title || 'Untitled');
  $id('readerPath').textContent = data.path || state.path;
  $id('readerKind').textContent = typeLabel(state.r);
  const stats = noteStats(data.text);
  const meta = $id('readerMeta');
  meta.replaceChildren();
  meta.append(element('span', stats.words ? stats.words.toLocaleString() + ' words' : 'Empty note'));
  if (stats.minutes) meta.append(element('span', stats.minutes + ' min read'));
  const progress = element('span', '', 'readerProgressText');
  progress.id = 'readerProgressText';
  progress.hidden = true;
  meta.append(progress);

  renderProperties($id('readerProps'), props);
  const body = $id('readerBody');
  body.replaceChildren();
  body.removeAttribute('aria-busy');
  const markdown = renderMarkdown(data.text || '', {
    resolve: name => state.resolve?.(name) ?? null,
    activate: record => {
      closeReader();
      state.open?.(record);
    },
  });
  body.append(markdown.fragment);
  if (!String(data.text || '').trim()) {
    const empty = element('div', '', 'readerEmpty');
    empty.append(
      element('strong', 'No written sections yet'),
      element('p', 'This record has properties but no note body.')
    );
    body.append(empty);
  }
  buildToc(markdown.headings, stats);
  $id('readerFoot').textContent = 'Read-only copy from your UniBrain vault';

  const scroller = $id('readerScroll');
  const target = state.keepScroll ?? 0;
  state.keepScroll = null;
  scroller.scrollTop = 0;
  requestAnimationFrame(() => {
    if (current !== state) return;
    scroller.scrollTop = Math.min(target, scroller.scrollHeight);
    updateProgress();
  });
}

function renderError(state) {
  const body = $id('readerBody');
  body.removeAttribute('aria-busy');
  const box = element('div', '', 'readerError');
  box.setAttribute('role', 'alert');
  box.append(
    element('strong', 'This note could not be opened'),
    element('p', 'It may have moved, or become unavailable while your vault changed.')
  );
  const retry = element('button', 'Try again', 'readerRetry');
  retry.type = 'button';
  retry.onclick = () => {
    body.setAttribute('aria-busy', 'true');
    body.replaceChildren(loadingBlock());
    $id('readerFoot').textContent = 'Opening the original note from your vault…';
    requestDocument(state);
  };
  box.append(retry);
  body.replaceChildren(box);
  $id('readerProps').hidden = true;
  $id('readerToc').hidden = true;
  $id('readerLayout').classList.remove('hasToc');
  setProgress(-1);
  const foot = $id('readerFoot');
  foot.textContent = 'Could not read this record';
}

async function requestDocument(state) {
  const request = ++state.request;
  try {
    const reply = await fetch('record?path=' + encodeURIComponent(state.path), { cache: 'no-store' });
    if (!reply.ok) throw Error('Unavailable');
    const data = await reply.json();
    if (data?.path !== state.path) throw Error('Mismatch');
    if (current !== state || state.request !== request || !$id('reader').open) return;
    renderDocument(data, state);
  } catch {
    if (current !== state || state.request !== request || !$id('reader').open) return;
    renderError(state);
  }
}

function ensureReader() {
  const dialog = $id('reader');
  if (!dialog) return null;
  if (!wired) {
    wired = true;
    dialog.addEventListener('close', () => {
      current = null;
      $id('readerBody').replaceChildren();
      $id('readerBody').removeAttribute('aria-busy');
      $id('readerProps').replaceChildren();
      $id('readerProps').hidden = true;
      $id('readerToc').replaceChildren();
      $id('readerToc').hidden = true;
      $id('readerMeta').replaceChildren();
      $id('readerTitle').textContent = '';
      $id('readerPath').textContent = '';
      $id('readerKind').textContent = '';
      $id('readerLayout').classList.remove('hasToc');
      $id('readerFoot').textContent = '';
      setProgress(-1);
    });
    dialog.addEventListener('click', e => {
      if (e.target === dialog) dialog.close();
    });
    $id('readerClose').onclick = () => dialog.close();
    $id('readerSize').onclick = () => {
      largeText = !largeText;
      $id('readerSheet').classList.toggle('large', largeText);
      $id('readerSize').setAttribute('aria-pressed', String(largeText));
    };
    dialog.addEventListener('cancel', e => {
      e.preventDefault();
      dialog.close();
    });
    $id('readerScroll').addEventListener('scroll', updateProgress, { passive: true });
  }
  return dialog;
}

function openReader(r, open, resolve) {
  const dialog = ensureReader();
  if (!dialog || !r?.path) return;
  const state = { path: r.path, r, open, resolve, request: 0, keepScroll: null, id: ++sequence };
  current = state;
  $id('readerKind').textContent = typeLabel(r);
  $id('readerPath').textContent = r.path;
  $id('readerTitle').textContent = r.title || 'Untitled';
  $id('readerMeta').replaceChildren();
  $id('readerProps').replaceChildren();
  $id('readerProps').hidden = true;
  $id('readerToc').replaceChildren();
  $id('readerToc').hidden = true;
  $id('readerLayout').classList.remove('hasToc');
  $id('readerSheet').classList.toggle('large', largeText);
  $id('readerSize').setAttribute('aria-pressed', String(largeText));
  const body = $id('readerBody');
  body.setAttribute('aria-busy', 'true');
  body.replaceChildren(loadingBlock());
  $id('readerFoot').textContent = 'Opening the original note from your vault…';
  setProgress(-1);
  if (!dialog.open) {
    body.replaceChildren(loadingBlock());
    dialog.showModal();
  }
  $id('readerScroll').scrollTop = 0;
  requestDocument(state);
}

export function readingPath() {
  const dialog = document.getElementById('reader');
  return dialog?.open && current ? current.path : null;
}

export function refreshReader() {
  const dialog = $id('reader');
  if (!dialog?.open || !current) return;
  current.keepScroll = $id('readerScroll').scrollTop;
  requestDocument(current);
}

export function closeReader() {
  const dialog = document.getElementById('reader');
  if (dialog?.open) dialog.close();
}

export function reader(r, open, resolve) {
  if (!r?.path) return '';
  ensureReader();
  const box = element('div', '', 'sourceRead');
  const trigger = element('button', '', 'readerOpen');
  trigger.type = 'button';
  trigger.setAttribute('aria-label', 'Read original document: ' + r.title);
  const glyph = element('span', 'Aa', 'readerGlyph');
  glyph.setAttribute('aria-hidden', 'true');
  const text = element('span', '', 'readerOpenText');
  text.append(element('strong', 'Read original document'), element('small', r.path));
  const arrow = element('span', '→', 'readerArrow');
  arrow.setAttribute('aria-hidden', 'true');
  trigger.append(glyph, text, arrow);
  trigger.onclick = () => openReader(r, open, resolve);
  box.append(trigger);
  if (r.edges?.length) {
    const links = element('details', '', 'linkDetails');
    links.append(
      element('summary', r.edges.length + (r.edges.length === 1 ? ' recorded link' : ' recorded links'))
    );
    for (const { out, edge, other } of r.edges) {
      const caption = [
        out ? '→' : '←',
        edge.relation,
        edge.field,
        edge.heading,
        edge.line ? 'line ' + edge.line : '',
      ]
        .filter(Boolean)
        .join(' · ');
      links.append(row(other, caption, open));
    }
    box.append(links);
  }
  return box;
}
