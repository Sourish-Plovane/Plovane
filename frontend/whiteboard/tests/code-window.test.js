/*
Input: code-blocks.js loaded through module.exports, and code-view.js / code-view.css read as text
Output: exit code 0 and "code-window ok" when every check passes (node:assert throws otherwise)
Processing: Checks the reader's windowing: the flat rows (fold heads, open and closed folds, nested folds), the
  row at a scroll position, the row of a line (or none when a closed fold hides it), the window of rows to draw,
  the colour state carried over lines above the window (a /* comment or a Python docstring opened off screen),
  that scanLine gives the whole line back in order, and that the row heights in code-view.js match code-view.css.
Run: node frontend/whiteboard/tests/code-window.test.js
Changed by: Claude Code
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const CB = require('../code-blocks.js');

const H = { line: 20, head: 30 };
const rowsOf = (count, folds, open = () => true, gap = () => false) =>
  CB.readerRows(count, folds, open, n => (gap(n) ? 30 : H.line), () => H.head);
const list = rows => Array.from(rows.line, (n, r) => (rows.head[r] ? `h${n}` : n));

// -- Rows: no folds is one row a line ------------------------------------------------------------
let rows = rowsOf(5, []);
assert.deepEqual(list(rows), [1, 2, 3, 4, 5]);
assert.deepEqual(Array.from(rows.top), [0, 20, 40, 60, 80, 100]); // top[length] is the total height

// -- An open fold: its head row, then its lines; a closed one: the head only ------------------------
const setup = { kind: 'imports', start: 1, end: 3 }, block = { kind: 'block', start: 5, end: 7 };
assert.deepEqual(list(rowsOf(8, [setup, block])), ['h1', 1, 2, 3, 4, 'h5', 5, 6, 7, 8]);
rows = rowsOf(8, [setup, block], f => f !== setup);
assert.deepEqual(list(rows), ['h1', 4, 'h5', 5, 6, 7, 8]);
assert.equal(rows.top[rows.length], 30 + 20 + 30 + 4 * 20);

// -- Nested folds: a closed outer fold hides the inner ones; a closed inner one only itself -------------
const outer = { start: 2, end: 9 }, inner1 = { start: 2, end: 4 }, inner2 = { start: 6, end: 8 };
const nested = [outer, inner1, inner2]; // outer first, as the reader sorts them
assert.deepEqual(list(rowsOf(10, nested)), [1, 'h2', 'h2', 2, 3, 4, 5, 'h6', 6, 7, 8, 9, 10]);
assert.deepEqual(list(rowsOf(10, nested, f => f !== outer)), [1, 'h2', 10]);
assert.deepEqual(list(rowsOf(10, nested, f => f !== inner2)), [1, 'h2', 'h2', 2, 3, 4, 5, 'h6', 9, 10]);
assert.deepEqual(list(rowsOf(10, nested, f => f === outer)), [1, 'h2', 'h2', 5, 'h6', 9, 10]);
// A one-line fold, closed, is just its head; a fold at the very end closes cleanly.
assert.deepEqual(list(rowsOf(3, [{ start: 2, end: 2 }], () => false)), [1, 'h2', 3]);
assert.deepEqual(list(rowsOf(3, [{ start: 2, end: 3 }], () => false)), [1, 'h2']);
// head holds the fold's index + 1, so the reader finds the fold a row draws
rows = rowsOf(10, nested);
assert.deepEqual(Array.from(rows.head).filter(Boolean), [1, 2, 3]);

// -- Row heights: a top-level def with space above is taller, and the tops add up ----------------------
rows = rowsOf(4, [], () => true, n => n === 3);
assert.deepEqual(Array.from(rows.top), [0, 20, 40, 70, 90]);

// -- The row at a position, the row of a line -----------------------------------------------------------
rows = rowsOf(8, [setup, block], f => f !== setup); // h1 4 h5 5 6 7 8, tops 0 30 50 80 100 120 140
assert.equal(CB.rowAt(rows, 0), 0);
assert.equal(CB.rowAt(rows, 29.9), 0);
assert.equal(CB.rowAt(rows, 30), 1);
assert.equal(CB.rowAt(rows, 79), 2);
assert.equal(CB.rowAt(rows, -50), 0);           // above the top: the first row
assert.equal(CB.rowAt(rows, 1e9), rows.length - 1); // past the end: the last
assert.equal(CB.rowAt({ length: 0, top: [0] }, 10), -1);
assert.equal(CB.rowOfLine(rows, 4), 1);
assert.equal(CB.rowOfLine(rows, 5), 3);         // the line row, not the head of the fold that starts there
assert.equal(CB.rowOfLine(rows, 2), -1);        // hidden by the closed Setup fold
assert.equal(CB.rowOfLine(rows, 99), -1);

// -- The window: what is in view plus the overscan, clamped to the file -------------------------------
rows = rowsOf(1000, []);
assert.deepEqual(CB.windowRange(rows, 0, 200, 10), { from: 0, to: 21 });
assert.deepEqual(CB.windowRange(rows, 2000, 200, 10), { from: 90, to: 121 });
assert.deepEqual(CB.windowRange(rows, 19990, 400, 10), { from: 989, to: 1000 });
assert.deepEqual(CB.windowRange(rows, 2000, 200, 0), { from: 100, to: 111 });
assert.deepEqual(CB.windowRange({ length: 0, top: [0] }, 0, 200), { from: 0, to: 0 });
// A 60,000-line file with folds builds its rows quickly and draws about a screenful.
const big = Array.from({ length: 2000 }, (_, k) => ({ kind: 'block', start: k * 30 + 2, end: k * 30 + 25 }));
let t = performance.now();
rows = CB.readerRows(61162, big, f => f.start % 60 !== 2, () => 21, () => 37);
const built = performance.now() - t;
assert.ok(built < 200, `rows for 61,162 lines took ${built.toFixed(0)} ms`);
const win = CB.windowRange(rows, rows.top[rows.length] / 2, 900, 60);
assert.ok(win.to - win.from < 200, `${win.to - win.from} rows drawn`);

// -- Jump accuracy on random lines: the row of a line sits at its own top ------------------------------
rows = CB.readerRows(61162, big, () => true, n => (n % 97 === 0 ? 31 : 21), () => 37);
for (let k = 0; k < 200; k++) {
  const line = 1 + Math.floor(Math.random() * 61162), r = CB.rowOfLine(rows, line);
  assert.equal(rows.line[r], line);
  assert.equal(rows.head[r], 0);
  assert.equal(CB.rowAt(rows, rows.top[r] + 1), r); // just under the row's top is that row (where the sticky probe looks)
}

// -- scanLine: every character comes back, in order ------------------------------------------------------
const pieces = (line, language, state = { block: false, triple: null }) => { const out = []; CB.scanLine(line, language, state, (cls, text) => out.push([cls, text])); return out; };
for (const [line, language] of [['const a = foo("x") // done', 'javascript'], ['x = f"""doc""" + 3  # c', 'python'], ['#include <x.h>', 'cpp'], ['a /* b */ c', 'java']]) {
  assert.equal(pieces(line, language).map(p => p[1]).join(''), line);
}
assert.deepEqual(pieces('foo(bar)', 'javascript').filter(p => p[0]).map(p => p[0]), ['call', 'id']);
assert.deepEqual(pieces('#define X 1', 'objc')[0], ['kw', '#define']);
assert.deepEqual(pieces('// hi', 'python').map(p => p[0]), ['', '', '', 'id']); // '//' isn't a Python comment

// -- Colour state over lines above the window ------------------------------------------------------------
const js = ['let a = 1', '/* opens', '   still inside', '   closes */ let b = 2', 'let c = 3'];
let cache = CB.lineStates.create(js.length);
assert.deepEqual(CB.lineStates(cache, js, 'javascript', 2), { block: true, triple: null });  // line 3 starts inside the comment
assert.deepEqual(CB.lineStates(cache, js, 'javascript', 4), { block: false, triple: null });
assert.deepEqual(CB.lineStates(cache, js, 'javascript', 1), { block: false, triple: null }); // earlier lines from the cache
assert.equal(cache.done, 4);
const py = ['def f():', '    """Doc', '    more', '    """', '    return 1'];
cache = CB.lineStates.create(py.length);
assert.deepEqual(CB.lineStates(cache, py, 'python', 2), { block: false, triple: '"""' });
assert.deepEqual(CB.lineStates(cache, py, 'python', 4), { block: false, triple: null });
// A line drawn without colours (clipped) doesn't move the state.
cache = CB.lineStates.create(js.length);
assert.deepEqual(CB.lineStates(cache, js, 'javascript', 3, t => !t.includes('opens')), { block: false, triple: null });
// Carrying the state is the same as colouring every line before it.
const lines = fs.readFileSync(path.join(__dirname, '..', 'code-view.js'), 'utf8').split('\n');
cache = CB.lineStates.create(lines.length);
const state = { block: false, triple: null };
for (let k = 0; k < lines.length; k += 37) {
  for (let j = Math.max(0, k - 37); j < k; j++) CB.scanLine(lines[j], 'javascript', state, () => {});
  assert.deepEqual(CB.lineStates(cache, lines, 'javascript', k), state);
}
// Fast enough to run before a draw: 60,000 lines of JavaScript.
const many = Array.from({ length: 60000 }, (_, k) => (k % 50 === 0 ? '/** doc' : k % 50 === 3 ? ' */' : `  const v${k} = call(a, "s", 12) // n`));
t = performance.now();
CB.lineStates(CB.lineStates.create(many.length), many, 'javascript', many.length);
const scanned = performance.now() - t;
assert.ok(scanned < 1000, `state over 60,000 lines took ${scanned.toFixed(0)} ms`);

// -- The heights code-view.js counts on are the heights code-view.css draws ------------------------------
const view = fs.readFileSync(path.join(__dirname, '..', 'code-view.js'), 'utf8');
const css = fs.readFileSync(path.join(__dirname, '..', 'code-view.css'), 'utf8');
const ROW_H = Function(`return ${/const ROW_H = (\{[^}]*\})/.exec(view)[1]}`)();
assert.match(css, new RegExp(`\\.cv-code \\{[^}]*font:13px/${ROW_H.line}px`));                      // a line row
assert.equal(ROW_H.def - ROW_H.line, +/\.cv-line\.cv-gap \{ padding-top:(\d+)px/.exec(css)[1]);  // a def with space above
assert.equal(+/const JUMP_H = (\d+)/.exec(view)[1], +/\.cv-jump \{ height:(\d+)px/.exec(css)[1]); // a jump-list entry
assert.ok(!/\.cv-line \{[^}]*overflow:hidden/.test(css)); // hidden would stop the line numbers sticking when scrolled sideways

console.log('code-window ok');
