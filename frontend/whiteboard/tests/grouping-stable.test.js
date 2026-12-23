/*
Input: grouping.js (and naming.js) loaded through module.exports
Output: exit code 0 and "grouping-stable ok" when every check passes (node:assert throws otherwise)
Processing: A level shown before keeps its groups when another person adds a card (shared boards): a fresh call
  groups exactly as fresh() does; one added card moves no card already shown (a test file joins Tests, agent-x joins
  agent.js's group), going from 12 to 13 cards moves one card at most, many cards added one by one never put more than
  MAX_CARDS on a level, a removed card just leaves its group, and opts.previous / opts.previous = null steer it.
Run: node frontend/whiteboard/tests/grouping-stable.test.js
Changed by: Claude Code
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
globalThis.PlovaneNaming = require('../naming.js');
const { group, fresh, forget, MAX_CARDS } = require('../grouping.js');

const file = (dir, name) => ({ id: `${dir}/${name}`, name, path: `${dir}/${name}`, kind: 'file', parent: dir });
// Input: units (object[] | null), list (object[])  Output: Map id -> the chain of group keys it sits in ('' when loose)
const where = (units, list, chain = '', m = new Map()) => { for (const u of units || list) { if (u.isGroup) where(u.members, null, chain + '/' + u.key, m); else m.set(u.id, chain) } return m };
// Input: a, b (Map)  Output: number  Processing: Cards of a that sit somewhere else in b.
const moved = (a, b) => [...a].filter(([id, c]) => b.get(id) !== c).length;
const most = units => Math.max(units.length, ...units.filter(u => u.isGroup).map(u => most(u.members)));
const plain = units => JSON.stringify(units, (k, v) => k === 'hub' ? v && v.id : v);

const words = ['agent', 'board', 'cache', 'draw', 'editor', 'files', 'graph', 'hints', 'icons', 'jobs', 'keys', 'layout', 'menu', 'notes', 'outline', 'panel', 'query', 'render', 'search', 'theme'];
const level = [
  ...words.map(w => file('app', `${w}.js`)), file('app', 'agent-chat.js'), file('app', 'agent-studio.js'),
  file('app', 'board.test.js'), file('app', 'cache.test.js'), file('app', 'draw.test.js'), file('app', 'menu.test.js'),
  file('app', 'package.json'), file('app', 'tsconfig.json'), file('app', 'README.md'), file('app', 'NOTES.md'),
].sort((a, b) => a.name.localeCompare(b.name));
const edges = [['app/agent.js', 'app/board.js'], ['app/board.js', 'app/draw.js'], ['app/draw.js', 'app/render.js'], ['app/search.js', 'app/query.js']];

// 1. Nothing remembered: exactly what fresh() gives, every time (a fresh load looks as it did before).
forget();
assert.equal(plain(group(level, edges)), plain(fresh(level, edges)), 'a fresh call groups as fresh() does');
assert.equal(plain(group(level, edges)), plain(fresh(level, edges)), 'the same blocks again: the same groups');
assert.equal(plain(group(level, edges, 3, { previous: null })), plain(fresh(level, edges, 3)), 'previous: null groups afresh');

// 2. Each card of the level added in turn to the rest: no card already shown moves.
let movesBefore = 0, movesNow = 0;
for (const added of level) {
  const before = level.filter(b => b !== added), e = edges.filter(([s, t]) => s !== added.id && t !== added.id);
  const was = where(fresh(before, e), before);
  movesBefore += moved(was, where(fresh(level, edges), level));
  forget();
  const shown = where(group(before, e), before), now = group(level, edges);
  assert.ok(now.length <= MAX_CARDS && most(now) <= MAX_CARDS, `adding ${added.name}: a level shows more than ${MAX_CARDS}`);
  assert.equal(moved(shown, where(now, level)), 0, `adding ${added.name} moved cards already shown`);
  movesNow += moved(shown, where(now, level));
}
assert.ok(movesBefore > 0 && movesNow === 0, `fresh grouping moved ${movesBefore} cards over ${level.length} adds; kept grouping ${movesNow}`);

// 3. A new file joins the group it plainly belongs to.
forget();
const shown = group(level, edges);
const tests = shown.find(u => u.isGroup && u.key === 'role:tests'), agentAt = where(shown, level).get('app/agent.js');
assert.ok(tests && agentAt, 'the level has a Tests group and agent.js sits in a group');
const more = [...level, file('app', 'theme.test.js'), file('app', 'agent-tools.js')];
const after = where(group(more, edges), more);
assert.equal(after.get('app/theme.test.js'), '/role:tests', 'a new test file joins Tests');
assert.equal(after.get('app/agent-tools.js'), agentAt, 'agent-tools joins the group agent.js sits in');
// Group names stay as they were.
assert.deepEqual(group(more, edges).filter(u => u.isGroup).map(u => u.name), shown.filter(u => u.isGroup).map(u => u.name));

// 4. From 12 cards to 13: one card at most moves (into a group of two with the new card), not four.
forget();
const twelve = words.slice(0, 12).map(w => file('lib', `${w}.py`)), thirteen = [...twelve, file('lib', 'cache_store.py')];
assert.equal(group(twelve), null, '12 cards need no groups');
const g13 = group(thirteen);
assert.ok(g13.length <= MAX_CARDS, '13 cards are shown as at most 12');
assert.ok(moved(where(null, twelve), where(g13, thirteen)) <= 1, '12 -> 13 moves one card at most');
assert.ok(g13.some(u => u.isGroup && u.members.map(m => m.name).sort().join() === 'cache.py,cache_store.py'), 'the new card pairs with the card it fits best');

// 5. Thirty cards added one by one: never more than MAX_CARDS on a level, at most one card moved per add.
forget();
let list = words.slice(0, 10).map(w => file('src', `${w}.ts`)), prev = where(group(list), list);
for (let i = 0; i < 30; i++) {
  list = [...list, file('src', `${words[i % words.length]}_${i}.ts`)];
  const u = group(list) || list, now = where(u, list);
  assert.ok(most(u) <= MAX_CARDS, `add ${i}: ${most(u)} cards on a level`);
  assert.ok(moved(prev, now) <= 1, `add ${i}: ${moved(prev, now)} cards moved`);
  prev = now;
}

// 6. A removed card just leaves its group; a group left with one card shows that card where the group was.
forget();
const full = group(level, edges), gone = tests.members[0];
const fewer = level.filter(b => b !== gone), kept = where(group(fewer, edges), fewer), had = where(full, level);
had.delete(gone.id);
assert.equal(moved(had, kept), 0, 'removing a card moves no other card');

// 7. opts.previous: the level as last shown, instead of the remembered one.
forget();
const old = fresh(level, edges), next = [...level, file('app', 'agent-memory.js')];
assert.equal(where(group(next, edges, MAX_CARDS, { previous: old }), next).get('app/agent-memory.js'), agentAt);
// Too much changed (a new scan): grouped afresh.
const big = [...level, ...words.map(w => file('app', `${w}_extra.js`))];
assert.equal(plain(group(big, edges, MAX_CARDS, { previous: old })), plain(fresh(big, edges)), 'many new cards: grouped afresh');

console.log('grouping-stable ok');
