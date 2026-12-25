/*
Input: editor-core.js run in a node:vm context with a fake window
Output: exit code 0 and "editor-core.js ok" when every check passes (node:assert throws otherwise)
Processing: Applies each editing command to a text and checks the result and the new selection: indent/outdent of
  several lines, comment toggling per language, moving and duplicating lines, closing pairs, stepping over closers,
  pair-aware backspace, Enter between brackets, smart Home, find with options, replace all, go to line.
Run: node frontend/whiteboard/tests/editor-core.test.js
Changed by: Claude Opus 5.5
Date: 2026-12-23
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const window = {};
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'editor-core.js'), 'utf8'), vm.createContext({ window }));
const E = window.PlovaneEditorCore;
const json = v => JSON.parse(JSON.stringify(v));

// Apply an edit to a text the way the editor does; return the text and selection.
function apply(value, edit) {
  if (!edit) return { text: value, sel: null };
  return { text: value.slice(0, edit.from) + edit.insert + value.slice(edit.to), sel: json(edit.sel) };
}
const at = (text, marker = '|') => [text.replace(marker, ''), text.indexOf(marker)];

// Indent and outdent
{
  const v = 'def f():\nreturn 1\nx = 2';
  const r = apply(v, E.indent(v, 9, 19, '    '));               // lines 2-3 selected
  assert.equal(r.text, 'def f():\n    return 1\n    x = 2');
  const back = apply(r.text, E.indent(r.text, r.sel[0], r.sel[1], '    ', true));
  assert.equal(back.text, v);
  const caret = apply('ab', E.indent('ab', 1, 1, '    '));      // a caret pads to the next tab stop
  assert.equal(caret.text, 'a   b'); assert.deepEqual(caret.sel, [4, 4]);
  const blank = apply('a\n\nb', E.indent('a\n\nb', 0, 4, '  '));
  assert.equal(blank.text, '  a\n\n  b');                        // blank lines stay blank
  const partial = apply('  x', E.indent('  x', 3, 3, '    ', true));
  assert.equal(partial.text, 'x');
  assert.equal(E.indent('x', 0, 0, '    ', true), null);          // nothing to take off
}

// Comments
{
  const v = '  a = 1\n  b = 2';
  const on = apply(v, E.toggleComment(v, 0, v.length, 'python'));
  assert.equal(on.text, '  # a = 1\n  # b = 2');
  const off = apply(on.text, E.toggleComment(on.text, 0, on.text.length, 'python'));
  assert.equal(off.text, v);
  const js = apply('if (x) {\n  go()\n}', E.toggleComment('if (x) {\n  go()\n}', 10, 10, 'javascript'));
  assert.equal(js.text, 'if (x) {\n  // go()\n}');
  const mixed = '# a\nb';
  assert.equal(apply(mixed, E.toggleComment(mixed, 0, 5, 'python')).text, '# # a\n# b');  // not all commented: comment all
  assert.equal(E.toggleComment('x', 0, 0, 'text'), null);
}

// Move and duplicate lines
{
  const v = 'one\ntwo\nthree';
  const down = apply(v, E.moveLines(v, 0, 0, 1));
  assert.equal(down.text, 'two\none\nthree'); assert.deepEqual(down.sel, [4, 4]);
  const up = apply(v, E.moveLines(v, 9, 9, -1));
  assert.equal(up.text, 'one\nthree\ntwo'); assert.deepEqual(up.sel, [5, 5]);
  assert.equal(E.moveLines(v, 0, 0, -1), null);
  assert.equal(E.moveLines(v, 9, 9, 1), null);
  const dup = apply(v, E.duplicateLines(v, 4, 4));
  assert.equal(dup.text, 'one\ntwo\ntwo\nthree'); assert.deepEqual(dup.sel, [8, 8]);
}

// Pairs
{
  let [v, a] = at('f|');
  let r = apply(v, E.typeChar(v, a, a, '('));
  assert.equal(r.text, 'f()'); assert.deepEqual(r.sel, [2, 2]);
  r = apply(r.text, E.typeChar(r.text, 2, 2, ')'));                 // step over the closer
  assert.equal(r.text, 'f()'); assert.deepEqual(r.sel, [3, 3]);
  [v, a] = at('x = |');
  r = apply(v, E.typeChar(v, a, a, '"'));
  assert.equal(r.text, 'x = ""');
  assert.equal(E.typeChar("it|s".replace('|', ''), 2, 2, "'"), null);  // apostrophe inside a word
  assert.equal(E.typeChar('fo|o'.replace('|', ''), 2, 2, '('), null);   // before a word
  r = apply('name', E.typeChar('name', 0, 4, '['));                  // wrap a selection
  assert.equal(r.text, '[name]'); assert.deepEqual(r.sel, [1, 5]);
  r = apply('()', E.backspace('()', 1, 1));
  assert.equal(r.text, '');
  r = apply('        x', E.backspace('        x', 8, 8, '    '));
  assert.equal(r.text, '    x');
  assert.equal(E.backspace('ab', 1, 1), null);
}

// Enter
{
  let [v, a] = at('if x {|}');
  let r = apply(v, E.newline(v, a, a, '  '));
  assert.equal(r.text, 'if x {\n  \n}'); assert.deepEqual(r.sel, [9, 9]);
  [v, a] = at('    def f(self):|');
  r = apply(v, E.newline(v, a, a, '    '));
  assert.equal(r.text, '    def f(self):\n        ');
  [v, a] = at('  x = 1|');
  assert.equal(apply(v, E.newline(v, a, a, '  ')).text, '  x = 1\n  ');
}

// Home, find, replace, go to line
{
  assert.equal(E.home('a\n    b', 7), 6);
  assert.equal(E.home('a\n    b', 6), 2);
  const text = 'Cat cat catalog\ncat';
  assert.deepEqual(json(E.findAll(text, 'cat').matches), [[0, 3], [4, 7], [8, 11], [16, 19]]);
  assert.equal(E.findAll(text, 'cat', { caseSensitive: true }).matches.length, 3);
  assert.equal(E.findAll(text, 'cat', { wholeWord: true }).matches.length, 3);
  assert.deepEqual(json(E.findAll(text, 'c.t$', { regex: true }).matches), [[16, 19]]);
  assert.ok(E.findAll(text, '(', { regex: true }).error);
  assert.deepEqual(json(E.findAll(text, '').matches), []);
  assert.deepEqual(json(E.replaceAll('a1 b2', '([a-z])(\\d)', '$2$1', { regex: true })), { text: '1a 2b', count: 2 });
  assert.deepEqual(json(E.replaceAll('x.x', '.', '-')), { text: 'x-x', count: 1 });
  assert.equal(E.offsetOf('ab\ncd\nef', 2), 3);
  assert.equal(E.offsetOf('ab\ncd\nef', 3, 9), 8);
  assert.equal(E.offsetOf('ab\ncd', 50), 3);  // past the end: the last line
  assert.deepEqual(json(E.positionOf('ab\ncd', 4)), { line: 2, col: 2 });
}
console.log('editor-core.js ok');
