/*
Input: arrows.js loaded through module.exports
Output: exit code 0 and "arrows.js ok" when every check passes (node:assert throws otherwise)
Processing: A small tree (folder src holds a.py and b.py; folder lib holds c.py) checks that arrow ends climb to
  the visible card, self-loops are dropped, same-pair arrows merge with a count, and direction is kept.
Run: node frontend/whiteboard/tests/arrows.test.js
Changed by: Claude Code
Date: 2026-12-21
*/
const assert = require('node:assert/strict');
const { liftTo, merge, label } = require('../arrows.js');

const parents = { src: null, lib: null, 'a.py': 'src', 'b.py': 'src', 'c.py': 'lib', 'f': 'a.py' };
const parentOf = id => parents[id] ?? null;
const top = new Set(['src', 'lib']);

// Ends climb to the nearest visible ancestor (two levels up for the function f).
assert.equal(liftTo('f', parentOf, id => top.has(id)), 'src');
assert.equal(liftTo('c.py', parentOf, id => top.has(id)), 'lib');
assert.equal(liftTo('nowhere', parentOf, id => top.has(id)), null);
// A parent loop does not hang.
assert.equal(liftTo('x', id => (id === 'x' ? 'y' : 'x'), () => false), null);

const arrows = [
  { id: 1, source: 'a.py', target: 'c.py', type: 'import' },
  { id: 2, source: 'f', target: 'c.py', type: 'import' },
  { id: 3, from: 'b.py', to: 'lib', type: 'import' },
  { id: 4, source: 'a.py', target: 'b.py', type: 'import' },   // inside src: self-loop once lifted
  { id: 5, source: 'c.py', target: 'a.py', type: 'calls' },    // other direction
  { id: 6, source: 'ghost', target: 'a.py' },                  // unknown end: dropped
];
const out = merge(arrows, parentOf, top);
assert.equal(out.length, 2);
const [fwd, back] = out;
assert.deepEqual([fwd.s, fwd.t, fwd.count], ['src', 'lib', 3]);
assert.deepEqual(fwd.arrows.map(a => a.id), [1, 2, 3]);
assert.deepEqual([back.s, back.t, back.count], ['lib', 'src', 1]);
assert.equal(label(fwd), '3 imports');
assert.equal(label(back), '');               // one arrow: no count label

// One level down (inside src) the files are visible: the arrow between them is kept.
const inSrc = merge(arrows, parentOf, id => ['a.py', 'b.py', 'lib'].includes(id));
assert.ok(inSrc.some(g => g.s === 'a.py' && g.t === 'b.py' && g.count === 1));

// API routes keep their route labels.
const api = merge([
  { source: 'a.py', target: 'c.py', type: 'api', endpoint: 'svc:POST /charge' },
  { source: 'b.py', target: 'c.py', type: 'api', endpoint: 'svc:GET /status' },
], parentOf, top);
assert.equal(label(api[0]), '2 API routes');
assert.equal(label(merge([{ source: 'a.py', target: 'c.py', type: 'api', endpoint: 'svc:POST /charge' }], parentOf, top)[0]), 'POST /charge');
assert.equal(label({ first: { type: 'calls' }, count: 2, endpoints: [] }), '2 calls');

console.log('arrows.js ok');
