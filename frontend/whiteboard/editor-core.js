/**
 * Input: a text and a selection (start, end), plus what the person pressed
 * Output: window.PlovaneEditorCore: pure editing commands for the code editor (workbench.js), node-tested
 * Processing: Each command returns one edit { from, to, insert, sel: [start, end] } (or null for "do nothing"), so the
 *   editor applies it with one native insertText and keeps the browser's own undo and redo: indent and outdent several
 *   lines, toggle line comments, move and duplicate lines, close brackets and quotes, step over a closing one, delete
 *   an empty pair, open a block on Enter, smart Home, find (plain, whole word, regular expression) and go to line.
 * Changed by: Claude Opus 5.5
 * Date: 2026-12-23
 */
(() => {
  const PAIRS = { '(': ')', '[': ']', '{': '}', '"': '"', "'": "'", '`': '`' };
  const CLOSERS = new Set([')', ']', '}']);
  const QUOTES = new Set(['"', "'", '`']);
  const LINE_COMMENT = { python: '#', shell: '#', yaml: '#', toml: '#', ruby: '#', text: '', markdown: '',
    javascript: '//', typescript: '//', java: '//', kotlin: '//', swift: '//', cpp: '//', objc: '//', go: '//', rust: '//', csharp: '//' };

  /**
   * Input: value (string), a (number), b (number)
   * Output: [number, number] the start of the first selected line and the end of the last one
   * Processing: A selection that ends at the start of a line does not include that line.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function lineRange(value, a, b) {
    const start = value.lastIndexOf('\n', a - 1) + 1;
    let endAt = b > a && value[b - 1] === '\n' ? b - 1 : b;
    let end = value.indexOf('\n', endAt);
    if (end < 0) end = value.length;
    return [start, end];
  }

  /**
   * Input: value, a, b, unit (string, e.g. 4 spaces), outdent (boolean)
   * Output: edit | null
   * Processing: Tab with a multi-line selection indents every line; Shift+Tab takes up to one unit off each line.
   *   A caret with Tab (no selection) inserts the unit up to the next tab stop.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function indent(value, a, b, unit, outdent = false) {
    const multi = value.slice(a, b).includes('\n');
    if (!multi && !outdent) {
      const col = a - (value.lastIndexOf('\n', a - 1) + 1);
      const pad = unit[0] === '\t' ? '\t' : ' '.repeat(unit.length - (col % unit.length) || unit.length);
      return { from: a, to: b, insert: pad, sel: [a + pad.length, a + pad.length] };
    }
    const [start, end] = lineRange(value, a, b);
    const lines = value.slice(start, end).split('\n');
    let firstDelta = 0, total = 0;
    const out = lines.map((line, i) => {
      if (outdent) {
        const drop = line.startsWith('\t') ? 1 : Math.min(unit.length, line.match(/^ */)[0].length);
        if (i === 0) firstDelta = -Math.min(drop, Math.max(0, a - start));
        total -= drop;
        return line.slice(drop);
      }
      if (!line.trim() && lines.length > 1) return line;  // blank lines stay blank
      if (i === 0) firstDelta = unit.length;
      total += unit.length;
      return unit + line;
    });
    const insert = out.join('\n');
    if (insert === value.slice(start, end)) return null;
    const keepWhole = a === start && b === end && b > a;
    return { from: start, to: end, insert, sel: keepWhole ? [start, start + insert.length] : [Math.max(start, a + firstDelta), Math.max(start, b + total)] };
  }

  /**
   * Input: value, a, b, language (string)
   * Output: edit | null
   * Processing: ⌘/ comments every selected line at the shallowest indentation, or uncomments when all are commented.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function toggleComment(value, a, b, language) {
    const mark = LINE_COMMENT[language] ?? '//';
    if (!mark) return null;
    const [start, end] = lineRange(value, a, b);
    const lines = value.slice(start, end).split('\n');
    const filled = lines.filter(l => l.trim());
    if (!filled.length) return null;
    const depth = Math.min(...filled.map(l => l.match(/^[ \t]*/)[0].length));
    const commented = filled.every(l => l.trimStart().startsWith(mark));
    const out = lines.map(l => {
      if (!l.trim()) return l;
      if (commented) { const at = l.indexOf(mark); return l.slice(0, at) + l.slice(at + mark.length + (l[at + mark.length] === ' ' ? 1 : 0)) }
      return l.slice(0, depth) + mark + ' ' + l.slice(depth);
    });
    const insert = out.join('\n');
    const delta = insert.length - (end - start);
    const firstDelta = out[0].length - lines[0].length;
    return { from: start, to: end, insert, sel: a === b ? [Math.max(start, a + firstDelta), Math.max(start, a + firstDelta)] : [start, end + delta] };
  }

  /**
   * Input: value, a, b, dir (-1 up, 1 down)
   * Output: edit | null
   * Processing: Alt+↑ / Alt+↓ move the selected lines past the line above or below; the selection moves with them.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function moveLines(value, a, b, dir) {
    const [start, end] = lineRange(value, a, b);
    const block = value.slice(start, end);
    if (dir < 0) {
      if (start === 0) return null;
      const prevStart = value.lastIndexOf('\n', start - 2) + 1;
      const prev = value.slice(prevStart, start - 1);
      const shift = prev.length + 1;
      return { from: prevStart, to: end, insert: block + '\n' + prev, sel: [a - shift, b - shift] };
    }
    if (end >= value.length) return null;
    let nextEnd = value.indexOf('\n', end + 1);
    if (nextEnd < 0) nextEnd = value.length;
    const next = value.slice(end + 1, nextEnd);
    const shift = next.length + 1;
    return { from: start, to: nextEnd, insert: next + '\n' + block, sel: [a + shift, b + shift] };
  }

  /**
   * Input: value, a, b
   * Output: edit
   * Processing: Shift+Alt+↓ copies the selected lines below themselves and selects the copy.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function duplicateLines(value, a, b) {
    const [start, end] = lineRange(value, a, b);
    const block = value.slice(start, end), shift = block.length + 1;
    return { from: end, to: end, insert: '\n' + block, sel: [a + shift, b + shift] };
  }

  /**
   * Input: value, a, b, ch (the typed character)
   * Output: edit | null
   * Processing: Typing an opener closes it (wraps a selection instead); typing a closer that is already next steps
   *   over it. Quotes close only between words' edges (not inside it's or after a letter).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function typeChar(value, a, b, ch) {
    const next = value[b] ?? '', prev = value[a - 1] ?? '';
    if (a === b && (CLOSERS.has(ch) || QUOTES.has(ch)) && next === ch) {
      if (!QUOTES.has(ch) || countBefore(value, a, ch) % 2 === 1) return { from: a, to: a, insert: '', sel: [a + 1, a + 1] };
    }
    if (!PAIRS[ch]) return null;
    if (a !== b) {
      const inner = value.slice(a, b);
      return { from: a, to: b, insert: ch + inner + PAIRS[ch], sel: [a + 1, b + 1] };
    }
    if (QUOTES.has(ch) && (/[\w\\]/.test(prev) || /\w/.test(next))) return null;
    if (!QUOTES.has(ch) && /\w/.test(next)) return null;
    if (next && !/[\s)\]},;:.]/.test(next)) return null;
    return { from: a, to: a, insert: ch + PAIRS[ch], sel: [a + 1, a + 1] };
  }

  /**
   * Input: value, a, ch
   * Output: number how many times ch appears earlier on the line
   * Processing: Tells whether the caret sits inside an open quote.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function countBefore(value, a, ch) {
    const start = value.lastIndexOf('\n', a - 1) + 1;
    let n = 0;
    for (let i = start; i < a; i++) if (value[i] === ch && value[i - 1] !== '\\') n++;
    return n;
  }

  /**
   * Input: value, a, b
   * Output: edit | null
   * Processing: Backspace between an empty pair ("()", "''") deletes both halves; in leading spaces, one indent unit.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function backspace(value, a, b, unit = '    ') {
    if (a !== b || a === 0) return null;
    const prev = value[a - 1], next = value[a];
    if (PAIRS[prev] && PAIRS[prev] === next) return { from: a - 1, to: a + 1, insert: '', sel: [a - 1, a - 1] };
    const lineStart = value.lastIndexOf('\n', a - 1) + 1, lead = value.slice(lineStart, a);
    if (unit[0] === ' ' && lead.length >= 2 && /^ +$/.test(lead)) {
      const drop = lead.length % unit.length || unit.length;
      return { from: a - drop, to: a, insert: '', sel: [a - drop, a - drop] };
    }
    return null;
  }

  /**
   * Input: value, a, b, unit
   * Output: edit
   * Processing: Enter keeps the line's indentation, goes one deeper after : { [ ( and puts a closer that follows the
   *   caret on its own line ({|} becomes three lines).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function newline(value, a, b, unit) {
    const lineStart = value.lastIndexOf('\n', a - 1) + 1;
    const before = value.slice(lineStart, a), lead = before.match(/^[ \t]*/)[0];
    const opens = /[:{[(]\s*$/.test(before);
    const next = value[b] ?? '';
    if (opens && CLOSERS.has(next) && PAIRS[before.trimEnd().slice(-1)] === next) {
      const insert = '\n' + lead + unit + '\n' + lead;
      const at = a + 1 + lead.length + unit.length;
      return { from: a, to: b, insert, sel: [at, at] };
    }
    const insert = '\n' + lead + (opens ? unit : '');
    return { from: a, to: b, insert, sel: [a + insert.length, a + insert.length] };
  }

  /**
   * Input: value, a
   * Output: number where Home goes
   * Processing: First press goes to the first non-blank character, a second press to the start of the line.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function home(value, a) {
    const start = value.lastIndexOf('\n', a - 1) + 1;
    const first = start + (value.slice(start).match(/^[ \t]*/)[0].length);
    return a === first ? start : first;
  }

  /**
   * Input: value (string), query (string), opts ({caseSensitive, wholeWord, regex}), limit (number)
   * Output: {matches: [start, end][], error: string}
   * Processing: Every match of the query; a bad regular expression returns its error instead; empty matches skipped.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function findAll(value, query, opts = {}, limit = 10000) {
    if (!query) return { matches: [], error: '' };
    let source = opts.regex ? query : query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    if (opts.wholeWord) source = `\\b(?:${source})\\b`;
    let re;
    try { re = new RegExp(source, opts.caseSensitive ? 'g' : 'gi') } catch (err) { return { matches: [], error: err.message } }
    const matches = [];
    let m;
    while ((m = re.exec(value)) && matches.length < limit) {
      if (m[0].length === 0) { re.lastIndex++; continue }
      matches.push([m.index, m.index + m[0].length]);
    }
    return { matches, error: '' };
  }

  /**
   * Input: value (string), query, replacement (string), opts, range ([start, end])
   * Output: string the replacement text for one match ($1 groups work with regex on)
   * Processing: What "Replace" puts in place of one match.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function replacementFor(value, query, replacement, opts, range) {
    if (!opts.regex) return replacement;
    const re = new RegExp(opts.wholeWord ? `\\b(?:${query})\\b` : query, opts.caseSensitive ? '' : 'i');
    return value.slice(range[0], range[1]).replace(re, replacement);
  }

  /**
   * Input: value, query, replacement, opts
   * Output: {text, count}
   * Processing: Replace every match at once (one undo step in the editor).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function replaceAll(value, query, replacement, opts = {}) {
    const { matches, error } = findAll(value, query, opts, Infinity);
    if (error || !matches.length) return { text: value, count: 0 };
    let out = '', last = 0;
    for (const range of matches) { out += value.slice(last, range[0]) + replacementFor(value, query, replacement, opts, range); last = range[1] }
    return { text: out + value.slice(last), count: matches.length };
  }

  /**
   * Input: value, line (1-based number), col (1-based number)
   * Output: number the offset of that line and column, clamped to the text
   * Processing: Go to line (⌃G).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function offsetOf(value, line, col = 1) {
    let at = 0;
    for (let n = 1; n < line; n++) { const i = value.indexOf('\n', at); if (i < 0) break; at = i + 1 }
    let end = value.indexOf('\n', at); if (end < 0) end = value.length;
    return Math.min(at + Math.max(0, col - 1), end);
  }

  /**
   * Input: value, offset
   * Output: {line, col} both 1-based
   * Processing: Where an offset sits, for the status bar and find marks.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function positionOf(value, offset) {
    const before = value.slice(0, offset);
    const line = before.split('\n').length;
    return { line, col: offset - before.lastIndexOf('\n') };
  }

  const core = { lineRange, indent, toggleComment, moveLines, duplicateLines, typeChar, backspace, newline, home,
                 findAll, replaceAll, replacementFor, offsetOf, positionOf, LINE_COMMENT };
  if (typeof module === 'object' && module.exports) module.exports = core;
  if (typeof window !== 'undefined') window.PlovaneEditorCore = core;
})();
