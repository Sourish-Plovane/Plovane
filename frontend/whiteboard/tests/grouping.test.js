/*
Input: grouping.js (and naming.js) loaded through module.exports
Output: exit code 0 and "grouping.js ok" when every check passes (node:assert throws otherwise)
Processing: Crowded levels (a 43-file tests folder, a 60-file mixed folder, 300 files, a level of 11 folders held to
  3 cards) are grouped and every level of the result, nested groups included, is checked: at most the limit, no
  group of one, every block shown exactly once, role names kept, and range/language groups named from their files.
Run: node frontend/whiteboard/tests/grouping.test.js
Changed by: Claude Code
Date: 2026-12-21
*/
const assert = require('node:assert/strict');
globalThis.PlovaneNaming = require('../naming.js');
const { group, MAX_CARDS, leafPaths } = require('../grouping.js');
const MIN_GROUP = 4;
const ROLE_NAMES = new Set(['Tests', 'Docs', 'Settings', 'Images and fonts', 'Package files', 'Outside code']);
const leaves = u => u.isGroup ? u.members.flatMap(leaves) : [u];
// Input: name (string), paths (string[])  Output: number  Processing: How many paths carry a word of the name (first 4 letters, so plurals match).
const carried = (name, paths) => {
  const ws = name.toLowerCase().split(/, | & | /).map(w => w.replace(/[^a-z0-9]/g, '')).filter(w => w.length >= 2).map(w => w.slice(0, 4));
  return paths.filter(p => ws.some(w => p.toLowerCase().includes(w))).length;
};

const file = (dir, name) => ({ id: `${dir}/${name}`, name, path: `${dir}/${name}`, kind: 'file' });
const folder = (dir, name) => ({ id: `${dir}/${name}`, name, path: `${dir}/${name}`, kind: 'folder' });

// Input: units (object[]), max (number), path (string)  Output: string[] (the real ids)  Processing: Checks every level.
function check(units, max, where) {
  assert.ok(units.length <= max, `${where}: ${units.length} cards, more than ${max}`);
  const ids = [];
  for (const u of units) {
    if (!u.isGroup) { ids.push(u.id); continue }
    assert.ok(u.members.length >= 2, `${where}: group "${u.name}" holds one block`);
    // Small groups only when the level would be too crowded with their files loose.
    if (leaves(u).length < MIN_GROUP) assert.ok(units.length - 1 + u.members.length > max, `${where}: group "${u.name}" of ${leaves(u).length} could be loose`);
    // A level of two cards or fewer is only ever made of real blocks (no level that just leads to another level).
    if (u.members.length <= 2) assert.ok(u.members.every(x => !x.isGroup) || leaves(u).length > MAX_CARDS, `${where}: "${u.name}" shows ${u.members.length} cards, one a group`);
    // The subtitle lists what is inside, never "Around x".
    assert.ok(!/Around /.test(u.summary || ''), `${where}: "${u.name}" subtitle says ${u.summary}`);
    // A name made from words speaks for most of the files (role names, name ranges and "& more" lists aside).
    if (!/ … /.test(u.name)) assert.ok(!/& more|\.[a-z]+\b/.test(u.name) && u.name.split(/, | & /).length <= 3, `${where}: "${u.name}" is a list or a file name`);
    // Groups gathered by name or around one file speak for most of their files (name ranges of unrelated files cannot).
    if (/^(word|near):/.test(u.key)) { const ps = leafPaths(u).map(p => p.split('/').slice(-2).join('/')); assert.ok(carried(u.name, ps) * 2 > ps.length, `${where}: "${u.name}" names ${carried(u.name, ps)} of ${ps.length}: ${ps.join(', ')}`) }
    assert.ok(u.name && !/undefined/.test(u.name), `${where}: a group has no name`);
    ids.push(...check(u.members, MAX_CARDS, `${where} > ${u.name}`));
  }
  return ids;
}
// Input: list (object[]), edges, max  Output: object[]  Processing: Groups a level and checks it covers every block once.
function grouped(list, edges = [], max = MAX_CARDS) {
  const units = group(list, edges, max);
  assert.ok(units, 'a crowded level is grouped');
  const ids = check(units, max, 'top');
  assert.deepEqual(ids.slice().sort(), list.map(b => b.id).sort(), 'every block shows exactly once');
  return units;
}

// 1. A tests folder: 42 test files and a helper. All of them are tests, so they group by what they test, not into one "Tests" card holding 42.
const words = ['agent', 'board', 'overlay', 'sketch', 'whiteboard', 'mermaid', 'plc', 'presence', 'route', 'trace', 'tasks', 'logs', 'diagram', 'explorer', 'legibility', 'bases', 'autopilot', 'queue', 'model', 'outline', 'refactor'];
const tests = [];
for (let i = 0; i < 42; i++) tests.push(file('tests', `test_${words[i % words.length]}_${['engine', 'view', 'rules'][i % 3]}${i}.py`));
tests.push(file('tests', 'helpers.py'));
const t = grouped(tests);
assert.ok(!t.some(u => u.isGroup && u.name === 'Tests' && u.members.length > MAX_CARDS), 'no single Tests card holding everything');

// 2. A mixed folder of 60: tests, docs, settings, related css/js pairs and plain modules that import each other.
const mixed = [];
for (let i = 0; i < 14; i++) mixed.push(file('app', `test_part${i}.py`));
for (let i = 0; i < 4; i++) mixed.push(file('app', `notes${i}.md`));
for (let i = 0; i < 3; i++) mixed.push(file('app', `conf${i}.yaml`));
for (const w of ['auth', 'billing', 'search', 'upload']) mixed.push(file('app', `${w}.js`), file('app', `${w}.css`));
for (let i = 0; i < 31; i++) mixed.push(file('app', `module${String.fromCharCode(97 + (i % 26))}${i}.py`));
const edges = [];
for (let i = 21; i < 40; i++) edges.push([mixed[i].id, mixed[i + 1].id]);
const m = grouped(mixed, edges);
for (const role of ['Tests', 'Docs']) assert.ok(m.some(u => u.isGroup && u.name === role), `role group ${role} keeps its name`);
// Three settings files are too few for a level of their own while the top has room: they show loose.
assert.ok(m.some(u => u.isGroup && u.name === 'Settings') || m.filter(u => /^conf/.test(u.name || '')).length === 3, 'settings files are grouped or loose at the top');

// 3. Very crowded: 300 files of one language, which only name ranges can split. Nested groups appear and still fit.
const many = [];
for (let i = 0; i < 300; i++) many.push(file('big', `${['alpha', 'beta', 'gamma', 'delta', 'omega'][i % 5]}${i}_${['reader', 'writer', 'cache'][i % 3]}.py`));
const b = grouped(many);
assert.ok(b.some(u => u.isGroup && u.members.some(x => x.isGroup)), 'groups nest when one level is not enough');
assert.ok(b.filter(u => u.isGroup && !/ … /.test(u.name)).length > b.length / 2, 'most range groups get names from their files (naming.js), not "a … b"');

// 4. An overview that holds each section to 3 cards: 11 folders become at most 3 cards, groups inside back at the usual limit.
const backend = ['cloud_server', 'credits', 'library_access', 'library_db', 'local_backend', 'mcp_server', 'ingestion', 'unverified_db', 'validator', 'whiteboard'].map(n => folder('backend', n));
backend.push(file('backend', '__init__.py'));
grouped(backend, [], 3);

// 5. A real folder: frontend/whiteboard's files with their imports. Pairs like explorer.js + explorer.css stay loose
// where the level has room, and no level is two cards leading to another level.
const fs = require('node:fs'), pathMod = require('node:path');
const dir = pathMod.join(__dirname, '..');
const real = fs.readdirSync(dir).filter(n => fs.statSync(pathMod.join(dir, n)).isFile()).map(n => file('frontend/whiteboard', n));
const r = grouped(real);
const depthOf = u => u.isGroup ? 1 + Math.max(...u.members.map(depthOf)) : 0;
assert.ok(Math.max(...r.map(depthOf)) <= 2, 'a folder of about 60 files needs at most two levels of groups');

// 6. A group made of two pairs (app.py + theme.py, config.py + credentials.py) opens into one level of four files.
const cli = ['app.py', 'theme.py', 'config.py', 'credentials.py', 'commands.py', 'render.py', 'repl.py', 'auth.py', 'http.py', 'jobs.py', 'state.py', 'paths.py', 'logs.py', 'errors.py'].map(n => file('cli', n));
const cliEdges = [['cli/app.py', 'cli/theme.py'], ['cli/config.py', 'cli/credentials.py'], ['cli/app.py', 'cli/config.py']];
const c = grouped(cli, cliEdges);
assert.ok(!c.some(u => u.isGroup && u.name === 'Theme'), 'no "Theme" group holding app.py');

// 7. A level that already fits is left alone.
assert.equal(group(tests.slice(0, MAX_CARDS)), null);

console.log('grouping.js ok');
