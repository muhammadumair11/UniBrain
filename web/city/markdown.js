// Safe Markdown renderer for note bodies. It builds DOM nodes with
// textContent only, so vault content can never inject markup.

const SAFE_LINK = /^(https?:|mailto:)/i;
const ESCAPABLE = /[\\`*_{}[\]()#+\-.!~=|>]/;

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  if (/^(p|h[1-6]|li|td|th|blockquote)$/.test(tag)) node.dir = 'auto';
  return node;
}

function findClose(text, from, delim) {
  for (let j = from; j < text.length; j++) {
    if (text[j] === '\\') {
      j++;
      continue;
    }
    if (!text.startsWith(delim, j)) continue;
    if (j === from) {
      j += delim.length - 1;
      continue;
    }
    const before = text[j - 1];
    const after = text[j + delim.length];
    if (/\s/.test(before)) continue;
    if (delim.length === 1 && delim === '_' && after && /[A-Za-z0-9]/.test(after)) continue;
    return j;
  }
  return -1;
}

/** A link to another note. Without a record behind it, it says so instead of pretending. */
function noteLink(record, label, heading, ctx) {
  const node = el(record ? 'button' : 'span', 'mdWiki' + (record ? ' link' : ' missing'), label);
  if (record) {
    node.type = 'button';
    node.dataset.to = record.path;
    node.onclick = () => ctx.activate(record, heading, node);
  } else node.title = 'This note is not in your visible vault';
  return node;
}
function sectionLink(label, heading, ctx) {
  const node = el('button', 'mdWiki link', label);
  node.type = 'button';
  node.onclick = () => ctx.section?.(heading);
  return node;
}

function readable(text) {
  try { return decodeURI(text); } catch { return text; }
}

function linkNode(url, label, parent, ctx) {
  if (SAFE_LINK.test(url)) {
    const a = el('a');
    a.href = url;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    inline(a, label, ctx);
    parent.append(a);
  } else if (url.startsWith('#')) parent.append(sectionLink(label, readable(url.slice(1)).replaceAll('-', ' '), ctx));
  else parent.append(noteLink(ctx.file?.(url), label, url.split('#')[1], ctx));
}

function inline(parent, text, ctx) {
  let plain = '';
  const flush = () => {
    if (plain) {
      parent.append(document.createTextNode(plain));
      plain = '';
    }
  };
  const apply = (tag, inner) => {
    flush();
    const node = el(tag);
    inline(node, inner, ctx);
    parent.append(node);
  };
  let i = 0;
  while (i < text.length) {
    const ch = text[i];
    if (ch === '\\' && i + 1 < text.length && ESCAPABLE.test(text[i + 1])) {
      plain += text[i + 1];
      i += 2;
      continue;
    }
    if (ch === '\n') {
      flush();
      parent.append(document.createElement('br'));
      i++;
      continue;
    }
    if (ch === '`') {
      let n = 0;
      while (text[i + n] === '`') n++;
      const mark = '`'.repeat(n);
      const end = text.indexOf(mark, i + n);
      if (end > i + n - 1) {
        flush();
        parent.append(el('code', 'mdCode', text.slice(i + n, end).replace(/^ | $/g, '')));
        i = end + n;
        continue;
      }
    }
    if (text.startsWith('![[', i)) {
      const end = text.indexOf(']]', i + 3);
      if (end > -1) {
        flush();
        parent.append(el('span', 'mdEmbed', 'Embedded: ' + text.slice(i + 3, end)));
        i = end + 2;
        continue;
      }
    }
    if (text.startsWith('[[', i)) {
      const end = text.indexOf(']]', i + 2);
      if (end > -1) {
        const raw = text.slice(i + 2, end);
        if (raw.trim()) {
          flush();
          const [target, alias] = raw.split('|').map(s => s.trim());
          const [name, heading] = target.split('#').map(s => s.trim());
          const label = alias || (name ? name.split('/').pop() : '') + (heading ? (name ? ' › ' : '') + heading.replace(/^\^/, '') : '');
          parent.append(name ? noteLink(ctx.resolve?.(name), label, heading, ctx) : sectionLink(label, heading, ctx));
          i = end + 2;
          continue;
        }
      }
    }
    if (text.startsWith('![', i)) {
      const m = /^!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/.exec(text.slice(i));
      if (m) {
        flush();
        parent.append(el('span', 'mdEmbed', 'Image' + (m[1] ? ': ' + m[1] : '')));
        i += m[0].length;
        continue;
      }
    }
    if (ch === '[') {
      const m = /^\[([^\]]+)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/.exec(text.slice(i));
      if (m) {
        flush();
        linkNode(m[2], m[1], parent, ctx);
        i += m[0].length;
        continue;
      }
    }
    if (ch === '<') {
      const m = /^<((?:https?:\/\/|mailto:)[^>\s]+)>/.exec(text.slice(i));
      if (m) {
        flush();
        const a = el('a', '', m[1]);
        a.href = m[1];
        if (!m[1].toLowerCase().startsWith('mailto:')) {
          a.target = '_blank';
          a.rel = 'noopener noreferrer';
        }
        parent.append(a);
        i += m[0].length;
        continue;
      }
    }
    if (text.startsWith('**', i) || text.startsWith('__', i)) {
      const delim = text.slice(i, i + 2);
      const end = findClose(text, i + 2, delim);
      if (end > -1 && !/\s/.test(text[i + 2])) {
        apply('strong', text.slice(i + 2, end));
        i = end + 2;
        continue;
      }
    }
    if (text.startsWith('~~', i) || text.startsWith('==', i)) {
      const delim = text.slice(i, i + 2);
      const end = findClose(text, i + 2, delim);
      if (end > -1 && !/\s/.test(text[i + 2])) {
        apply(delim === '~~' ? 'del' : 'mark', text.slice(i + 2, end));
        i = end + 2;
        continue;
      }
    }
    if (ch === '*' || ch === '_') {
      const before = i ? text[i - 1] : '';
      const startOk = !/\s/.test(text[i + 1] || '');
      const wordBoundary = ch !== '_' || !/[A-Za-z0-9]/.test(before);
      if (startOk && wordBoundary && text[i + 1] !== ch) {
        const end = findClose(text, i + 1, ch);
        if (end > i + 1) {
          apply('em', text.slice(i + 1, end));
          i = end + 1;
          continue;
        }
      }
    }
    if ((ch === 'h' || ch === 'H') && (i === 0 || !/[A-Za-z0-9]/.test(text[i - 1]))) {
      const m = /^(https?:\/\/[^\s<>"']+)/i.exec(text.slice(i));
      if (m) {
        let url = m[1];
        let trail = '';
        while (/[.,;:!?)\]]$/.test(url)) {
          trail = url.at(-1) + trail;
          url = url.slice(0, -1);
        }
        if (url.length > 10) {
          flush();
          const a = el('a', '', url);
          a.href = url;
          a.target = '_blank';
          a.rel = 'noopener noreferrer';
          parent.append(a);
          plain += trail;
          i += m[0].length;
          continue;
        }
      }
    }
    plain += ch;
    i++;
  }
  flush();
}

function splitRow(line) {
  let row = line.trim();
  if (row.startsWith('|')) row = row.slice(1);
  if (row.endsWith('|')) row = row.slice(0, -1);
  return row.split(/(?<!\\)\|/).map(cell => cell.replaceAll('\\|', '|').trim());
}

function isTable(lines, i) {
  if (i + 1 >= lines.length || !lines[i].includes('|')) return false;
  const head = splitRow(lines[i]);
  const sep = splitRow(lines[i + 1]);
  return (
    head.length > 0 &&
    sep.length === head.length &&
    sep.every(cell => /^:?-{2,}:?$/.test(cell.trim()))
  );
}

function listMatch(line) {
  const m = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(line);
  if (!m) return null;
  return { indent: m[1].length, ordered: /\d/.test(m[2]), number: parseInt(m[2], 10), text: m[3] };
}

function isBlockStart(lines, i) {
  const line = lines[i];
  return (
    /^ {0,3}(`{3,}(?=[^`]*$)|~{3,})/.test(line) ||
    /^ {0,3}#{1,6}\s/.test(line) ||
    /^ {0,3}([-*_])(?:\s*\1){2,}\s*$/.test(line) ||
    /^ {0,3}>/.test(line) ||
    !!listMatch(line) ||
    isTable(lines, i)
  );
}

export function renderMarkdown(text, options = {}) {
  const ctx = { headings: [], ...options };
  const root = document.createDocumentFragment();
  const lines = String(text ?? '')
    .replace(/\r\n?/g, '\n')
    .replace(/\t/g, '    ')
    .split('\n');

  function parseList(source, start) {
    const first = listMatch(source[start]);
    const base = first.indent;
    const list = el(first.ordered ? 'ol' : 'ul');
    if (first.ordered && first.number !== 1) list.start = first.number;
    let i = start;
    while (i < source.length) {
      const m = listMatch(source[i]);
      if (!m || m.indent !== base || m.ordered !== first.ordered) break;
      const li = el('li');
      let body = m.text;
      const task = /^\[([ xX])\]\s+(.*)$/.exec(body);
      if (task) {
        const done = task[1].toLowerCase() === 'x';
        li.className = 'task';
        const box = el('span', 'mdCheck' + (done ? ' done' : ''));
        box.setAttribute('role', 'img');
        box.setAttribute('aria-label', done ? 'Done' : 'Not done');
        li.append(box);
        body = task[2];
      }
      inline(li, body, ctx);
      i++;
      while (i < source.length) {
        const line = source[i];
        if (!line.trim()) {
          let j = i + 1;
          while (j < source.length && !source[j].trim()) j++;
          if (j < source.length) {
            const next = listMatch(source[j]);
            if (next && next.indent > base) {
              i = j;
              continue;
            }
            if (next && next.indent === base) {
              i = j;
              break;
            }
            const indent = source[j].match(/^\s*/)[0].length;
            if (indent > base) {
              i = j;
              continue;
            }
          }
          break;
        }
        const next = listMatch(line);
        if (next) {
          if (next.indent > base) {
            const sub = parseList(source, i);
            li.append(sub.node);
            i = sub.next;
            continue;
          }
          break;
        }
        const indent = line.match(/^\s*/)[0].length;
        if (indent > base) {
          li.append(document.createTextNode(' '));
          inline(li, line.trim(), ctx);
          i++;
          continue;
        }
        break;
      }
      list.append(li);
    }
    return { node: list, next: i };
  }

  function parseBlocks(source, target) {
    let i = 0;
    while (i < source.length) {
      const line = source[i];
      if (!line.trim()) {
        i++;
        continue;
      }
      // Anything after the language, such as a title, belongs to the opening line.
      const fence = /^ {0,3}(`{3,}(?=[^`]*$)|~{3,})\s*([\w+#.-]*).*$/.exec(line);
      if (fence) {
        const char = fence[1][0];
        const closing = new RegExp('^ {0,3}' + char + '{' + fence[1].length + ',}\\s*$');
        i++;
        const codeLines = [];
        while (i < source.length && !closing.test(source[i])) {
          codeLines.push(source[i]);
          i++;
        }
        if (i < source.length) i++;
        const wrap = el('div', 'codeBlock');
        if (fence[2]) wrap.append(el('span', 'codeLang', fence[2]));
        const pre = el('pre');
        pre.append(el('code', '', codeLines.join('\n')));
        wrap.append(pre);
        target.append(wrap);
        continue;
      }
      const heading = /^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line);
      if (heading) {
        const depth = heading[1].length;
        const tag = depth === 1 ? 'h2' : depth === 2 ? 'h3' : depth === 3 ? 'h4' : 'h5';
        const node = el(tag, 'mdH');
        const id = 'reader-sec-' + (ctx.headings.length + 1);
        node.id = id;
        inline(node, heading[2], ctx);
        ctx.headings.push({ id, node, level: depth, text: node.textContent.trim() });
        target.append(node);
        i++;
        continue;
      }
      if (/^ {0,3}([-*_])(?:\s*\1){2,}\s*$/.test(line)) {
        target.append(el('hr'));
        i++;
        continue;
      }
      if (isTable(source, i)) {
        const head = splitRow(source[i]);
        const sep = splitRow(source[i + 1]);
        const aligns = sep.map(cell =>
          cell.startsWith(':') && cell.endsWith(':')
            ? 'center'
            : cell.endsWith(':')
              ? 'right'
              : ''
        );
        const wrap = el('div', 'tableWrap');
        const table = el('table');
        const thead = el('thead');
        const hr = el('tr');
        head.forEach((cell, c) => {
          const th = el('th');
          if (aligns[c]) th.style.textAlign = aligns[c];
          inline(th, cell, ctx);
          hr.append(th);
        });
        thead.append(hr);
        table.append(thead);
        const tbody = el('tbody');
        i += 2;
        while (i < source.length && source[i].trim() && source[i].includes('|')) {
          const cells = splitRow(source[i]);
          const tr = el('tr');
          head.forEach((_, c) => {
            const td = el('td');
            if (aligns[c]) td.style.textAlign = aligns[c];
            inline(td, cells[c] ?? '', ctx);
            tr.append(td);
          });
          tbody.append(tr);
          i++;
        }
        table.append(tbody);
        wrap.append(table);
        target.append(wrap);
        continue;
      }
      if (/^ {0,3}>/.test(line)) {
        const quoted = [];
        while (i < source.length && /^ {0,3}>/.test(source[i])) {
          quoted.push(source[i].replace(/^ {0,3}> ?/, ''));
          i++;
        }
        const callout = /^\[!([A-Za-z0-9_-]+)\][+-]?\s*(.*)$/.exec(quoted[0] || '');
        if (callout) {
          const type = callout[1].toLowerCase().replace(/[^a-z0-9-]/g, '');
          const wrap = el('div', 'mdCallout callout-' + type);
          wrap.append(el('div', 'mdCalloutHead', callout[2].trim() || callout[1]));
          parseBlocks(quoted.slice(1), wrap);
          target.append(wrap);
        } else {
          const bq = el('blockquote');
          parseBlocks(quoted, bq);
          target.append(bq);
        }
        continue;
      }
      if (listMatch(line)) {
        const { node, next } = parseList(source, i);
        target.append(node);
        i = next;
        continue;
      }
      const buffer = [];
      while (i < source.length && source[i].trim() && !isBlockStart(source, i)) {
        buffer.push(source[i]);
        i++;
      }
      if (!buffer.length) {
        buffer.push(source[i]);
        i++;
      }
      const p = el('p');
      let textOut = '';
      let previousHard = false;
      for (const raw of buffer) {
        let trimmed = raw.trim();
        const hard = / {2,}$/.test(raw) || trimmed.endsWith('\\');
        if (trimmed.endsWith('\\')) trimmed = trimmed.slice(0, -1);
        if (textOut) textOut += previousHard ? '\n' : ' ';
        textOut += trimmed;
        previousHard = hard;
      }
      inline(p, textOut, ctx);
      target.append(p);
    }
  }

  parseBlocks(lines, root);
  return { fragment: root, headings: ctx.headings };
}

export function noteStats(text) {
  const plain = String(text ?? '')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (_, target, alias) => alias || target)
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/[#>*_`~=|]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  if (!plain) return { words: 0, minutes: 0 };
  const words = plain.split(' ').length;
  return { words, minutes: Math.max(1, Math.ceil(words / 220)) };
}
