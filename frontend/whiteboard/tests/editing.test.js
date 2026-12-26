/*
Input: editing.js loaded through module.exports
Output: exit code 0 and "editing.js ok" when every check passes (node:assert throws otherwise)
Processing: Which files may be edited, the indentation of a file, and what Tab and Shift+Tab do to selected lines
Run: node frontend/whiteboard/tests/editing.test.js
Changed by: Claude Code
Date: 2026-12-24
*/
const assert = require('node:assert/strict')
const { isText, indentUnit, shiftLines } = require('../editing.js')

// Only text that can be written back byte for byte may be edited; accents, emoji and a byte order mark can.
for (const good of ['', 'a\n', 'caf\u00e9 \u{1F600}\n', '\uFEFFa\n']) assert.equal(isText(good), true)
for (const bad of ['caf\uFFFD', '\0PNG', undefined, null]) assert.equal(isText(bad), false)

// A Makefile always uses tabs; other files use what their lines use, else the usual for the language.
assert.equal(indentUnit('Makefile'), '\t')
assert.equal(indentUnit('sub/GNUmakefile', '  a\n  b\n'), '\t')
assert.equal(indentUnit('rules.mk'), '\t')
assert.equal(indentUnit('main.go'), '\t')
assert.equal(indentUnit('a.js', 'if (a) {\n\tb()\n\tc()\n}\n'), '\t')
assert.equal(indentUnit('a.js', 'if (a) {\n    b()\n    if (c) {\n        d()\n    }\n}\n'), '    ')
assert.equal(indentUnit('a.js', '/**\n * a comment is no indentation\n */\nx\n'), '  ')
assert.equal(indentUnit('a.py', 'x = 1\n'), '    ')
assert.equal(indentUnit('a.js'), '  ')
// Python: only the lines of a block count, not a docstring's own indentation, nor a line that goes on inside brackets, a text or after a backslash.
const DOCSTRING = 'def pay(a):\n    """Pay.\n\n    Args:\n      a: the order\n      b: the rest\n\n    Returns:\n      nothing\n\n    Raises:\n      an error\n    """\n    return a\n'
assert.equal(indentUnit('a.py', DOCSTRING), '    ')
assert.equal(indentUnit('a.py', 'COMMANDS = [\n        Command(1),\n]\nOTHER = {\n        1: 2,\n}\n\ndef run(a,\n        b):\n    return a\n'), '    ')
assert.equal(indentUnit('a.py', 'total = one + \\\n        two\nmore = one + \\\n        two\nif total:\n    more = 2\n'), '    ')
assert.equal(indentUnit('a.py', 'def a():\n  if b:\n    return 1\n  return "a:"  # note:\n'), '  ', 'a file with two spaces keeps them')
assert.equal(indentUnit('a.py', "TEXT = '''\na:\n        b\n'''\ndef a():\n  return 1\n"), '  ')
assert.equal(indentUnit('a.py', 'def a():\n  return pay(1,\n\ndef b():\n  if c:\n    return 1\n'), '  ', 'a bracket that is not closed yet hides nothing after it')
assert.equal(indentUnit('a.py', 'def a():\n\treturn 1\n'), '\t')
assert.equal(indentUnit('a.py', 'x = [\n  1,\n]\n'), '    ', 'no block yet: the usual')
{
  const fs = require('node:fs'), path = require('node:path'), root = path.join(__dirname, '..', '..', '..')
  for (const f of ['backend/whiteboard/commands.py', 'backend/whiteboard/engine.py', 'backend/whiteboard/store.py']) assert.equal(indentUnit(f, fs.readFileSync(path.join(root, f), 'utf8')), '    ', f)
}

// Input: text with the selection between [ and ]  Output: the same after Tab (or Shift+Tab)
const press = (marked, unit, back = false) => {
  const a = marked.indexOf('['), b = marked.indexOf(']') - 1, value = marked.replace(/[[\]]/g, ''), r = shiftLines(value, a, b, unit, back)
  if (!r) return marked
  const next = value.slice(0, r.from) + r.text + value.slice(r.to)
  return `${next.slice(0, r.a)}[${next.slice(r.a, r.b)}]${next.slice(r.b)}`
}
assert.equal(press('a[]b\n', '  '), 'a  []b\n')
assert.equal(press('a[b]c\n', '  '), 'a  []c\n')
assert.equal(press('[abc]\nd\n', '  '), '[  abc]\nd\n')
assert.equal(press('[a\n\nb\n]c\n', '    '), '[    a\n\n    b\n]c\n')
assert.equal(press('x\n  a[a\n  b]b\n', '  '), 'x\n    a[a\n    b]b\n')
assert.equal(press('[a\nb]', '\t'), '[\ta\n\tb]')
assert.equal(press('[    a\n  b\n\tc\n]', '    ', true), '[a\nb\nc\n]')
assert.equal(press('    ab[]c\n', '  ', true), '  ab[]c\n')
assert.equal(press('  []\n', '  ', true), '[]\n')
assert.equal(press(' [ ]  a\n', '    ', true), '[]a\n')
assert.equal(press('a[]b\n', '  ', true), 'a[]b\n')
assert.equal(press('\t\ta[]\n', '\t', true), '\ta[]\n')

console.log('editing.js ok')
