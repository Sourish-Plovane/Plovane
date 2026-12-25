/*
Input: projects.js run in a node:vm context with a fake window and no document (only its pure parts are defined)
Output: exit code 0 and "projects.js ok" when every check passes (node:assert throws otherwise)
Processing: ago turns times into short words; shortPath shows the home folder as ~ and keeps a long path's end;
  homeOf finds the home folder; filterRows matches every word; openCommand quotes the path; projectFacts sums a project.
Run: node frontend/whiteboard/tests/projects.test.js
Changed by: Claude Opus 5.5
Date: 2026-12-23
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'projects.js'), 'utf8');
const window = {};
vm.runInContext(SRC, vm.createContext({ window }));
const P = window.PlovaneProjectsCore;
const json = v => JSON.parse(JSON.stringify(v));

const now = Date.parse('2026-12-23T12:00:00Z');
assert.equal(P.ago(now / 1000 - 5, now), 'just now');
assert.equal(P.ago(now / 1000 - 300, now), '5 min ago');
assert.equal(P.ago(now / 1000 - 3 * 3600, now), '3 h ago');
assert.equal(P.ago(now / 1000 - 86400, now), '1 day ago');
assert.equal(P.ago('2026-12-20T12:00:00+00:00', now), '3 days ago');
assert.equal(P.ago('2026-01-02T00:00:00Z', now), '2026-01-02');
assert.equal(P.ago('', now), '');
assert.equal(P.ago(0, now), '');

assert.equal(P.homeOf('/Users/ann/code/app'), '/Users/ann');
assert.equal(P.homeOf('/home/bo'), '/home/bo');
assert.equal(P.homeOf('/srv/app'), '');
assert.equal(P.shortPath('/Users/ann/code/app', '/Users/ann'), '~/code/app');
assert.equal(P.shortPath('/Users/annie/x', '/Users/ann'), '/Users/annie/x');
const long = P.shortPath('/Users/ann/' + 'deep/'.repeat(20) + 'my-project', '/Users/ann', 40);
assert.equal(long.length, 40);
assert.ok(long.startsWith('~/deep') && long.endsWith('/my-project') && long.includes('…'));

const rows = [{ name: 'Shop API', path: '/a/shop' }, { name: 'Blog', path: '/a/blog' }, { name: 'Shop web', path: '/b/web' }];
assert.deepEqual(json(P.filterRows(rows, 'shop', ['name', 'path']).map(r => r.name)), ['Shop API', 'Shop web']);
assert.deepEqual(json(P.filterRows(rows, 'SHOP  web', ['name', 'path']).map(r => r.name)), ['Shop web']);
assert.deepEqual(json(P.filterRows(rows, '/a/', ['name', 'path']).map(r => r.name)), ['Shop API', 'Blog']);
assert.equal(P.filterRows(rows, '  ', ['name']).length, 3);

assert.equal(P.openCommand('/Users/ann/my app'), "plovane open '/Users/ann/my app'");
assert.equal(P.openCommand("/tmp/it's"), "plovane open '/tmp/it'\\''s'");

assert.equal(P.projectFacts({ exists: true, whiteboards: 1, shared_board_ids: [] }), '1 whiteboard');
assert.equal(P.projectFacts({ exists: true, whiteboards: 3, shared_board_ids: ['x'] }), '3 whiteboards · 1 shared');
assert.equal(P.projectFacts({ exists: false, whiteboards: 0 }), 'Folder not found');

console.log('projects.js ok');
