/*
Input: sections.js run in a node:vm context with a fake window and document
Output: exit code 0 and "sections.js ok" when every check passes (node:assert throws otherwise)
Processing: The top of a project under the Files base (no diagram, folders below) never crashes and never loses the
  folders: top cards all grouped (the case QA hit: "Cannot read properties of undefined (reading 'height')") are opened
  into the folders they hold; a top with only services shows them as plain cards; everything hidden draws nothing.
  The code base still draws its diagram.
Run: node frontend/whiteboard/tests/sections.test.js
Changed by: Claude
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'sections.js'), 'utf8');

// Input: spec (the base's top/bottom), hidden (ids)  Output: window.PlovaneSections  Processing: Load sections.js on a fake page.
function load(spec, hidden = []) {
  const window = { PlovaneWhiteboard: { plo: 'whiteboard.plo', FILE_EXPLORER: 'whiteboards/files.plo', board: { bases: { view: { spec }, hidden } } } };
  const context = { window, document: { getElementById: () => null, addEventListener() {} } };
  vm.createContext(context);
  vm.runInContext(SRC, context);
  return window.PlovaneSections;
}
// Input: blocks ({id, kind, parent}[])  Output: the helpers whiteboard.js passes  Processing: Children by parent, plain HTML bits.
const helpers = blocks => ({
  childrenOf: id => blocks.filter(b => (b.parent ?? null) === id), esc: s => String(s), iconOf: () => '', summaryOf: () => '',
  badgeOf: () => '', overlayOf: () => ({ cls: '', style: '', html: '' }), cardHTML: () => '',
});
const FRAME = { x: 0, y: 0, w: 2000, h: 1100 }, INNER = { x: 0, y: 120, w: 2000, h: 980, head: 120 };
const FILES = { top: 'none', bottom: 'folders' };
const run = (S, blocks) => S.layout(blocks.filter(b => !b.parent), FRAME, INNER, helpers(blocks), []);

// A folder with n files.
const folder = (id, n, parent = null) => [{ id, kind: 'folder', name: id, parent }, ...Array.from({ length: n }, (_, i) => ({ id: `${id}-f${i}`, kind: 'file', name: `f${i}.py`, parent: id }))];

// Every top card grouped (a crowded top level): the folders inside the groups get their sections.
const grouped = [
  { id: 'g1', kind: 'group', name: 'Backend & cli', parent: null }, { id: 'g2', kind: 'group', name: 'Ml', parent: null },
  ...folder('backend', 8, 'g1'), ...folder('cli', 7, 'g1'), ...folder('ml', 6, 'g2'), { id: 'api', kind: 'service', parent: 'g2' },
];
let out = run(load(FILES), grouped);
assert.ok(out.cards.length > 0, 'grouped folders still show under the Files base');
assert.match(out.html, /data-section="section-backend"/);
assert.match(out.html, /data-section="section-ml"/);
assert.ok(!out.cards.some(c => c.id === 'api'), 'the Files base still leaves services out');
assert.ok(Number.isFinite(out.height) && out.height > 0);

// Only services at the top: shown as plain cards instead of a crash or an empty page.
out = run(load(FILES), [{ id: 's1', kind: 'service', parent: null }, { id: 's2', kind: 'database', parent: null }]);
assert.deepEqual(Array.from(out.cards, c => c.id).sort(), ['s1', 's2']); // Array.from: the vm's arrays are another realm's

// Everything hidden: nothing to draw, and no crash.
out = run(load(FILES, ['backend']), folder('backend', 8));
assert.equal(out.cards.length, 0);
assert.equal(out.html, '');
assert.ok(Number.isFinite(out.height));

// The code base keeps its diagram on top and does not open groups.
out = run(load({ top: 'flow', bottom: 'parts' }), [{ id: 'svc', kind: 'service', parent: null }, { id: 'db', kind: 'database', parent: null }, ...folder('backend', 8)]);
assert.match(out.html, /section-architecture/);
assert.ok(out.cards.some(c => c.id === 'svc'));

console.log('sections.js ok');
