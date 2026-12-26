/*
Input: memory-board.js run in a node:vm context with a fake window (no whiteboard: only its text merge is defined)
Output: exit code 0 and "memory-board.js merge ok" when every check passes (node:assert throws otherwise)
Processing: Two edits of one .plc text end up in one: changes in different places are all kept, additions at one place
  are kept mine first, the same change made twice counts once, and where both changed a line mine wins and theirs is
  named. Random edits check the rules that always hold, and that in a .plc file every memory ends up in the context or
  shared block it was saved in, or is named in the question.
Run: node frontend/whiteboard/tests/memory-merge.test.js
Changed by: Claude Code
Date: 2026-12-25
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const window = {};
vm.runInContext(fs.readFileSync(path.join(__dirname, '..', 'memory-board.js'), 'utf8'), vm.createContext({ window }));
const { changedLines, mergeTexts, ownComments } = window.PlovaneMemoryMerge;
const merge = (...texts) => { const r = mergeTexts(...texts.map(t => t.split(' ').join('\n'))); return [r.text.split('\n').join(' '), [...r.clashes].join(' ')]; };

assert.deepEqual(merge('a b c', 'a B c', 'a b c d'), ['a B c d', ''], 'an edit and an addition');
assert.deepEqual(merge('a b c', 'a b C', 'a b c d'), ['a b C d', ''], 'an addition right after the edited line');
assert.deepEqual(merge('a b c', 'a b c mine', 'a b c theirs'), ['a b c mine theirs', ''], 'both added at the end');
assert.deepEqual(merge('a b c', 'a b c new', 'x b c new'), ['x b c new', ''], 'the same addition counts once');
assert.deepEqual(merge('a b c', 'a c', 'a b c d'), ['a c d', ''], 'a removal and an addition');
assert.deepEqual(merge('a b c', 'a mine c', 'a theirs c d'), ['a mine c d', 'theirs'], 'both changed one line');
assert.deepEqual(merge('a b c', 'a mine c', 'a c'), ['a mine c', '(removed there)'], 'one changed what the other removed');
assert.deepEqual(merge('a b c', 'a c', 'a theirs c'), ['a c', 'theirs'], 'and the other way round');

let seed = 7;
const random = n => { seed = (seed * 1103515245 + 12345) % 2147483648; return Math.floor(seed / 2147483648 * n); };
const edit = lines => { const out = [...lines]; for (let i = random(4); i >= 0; i--) out.splice(random(out.length + 1), random(3), ...Array.from({ length: random(3) }, () => 'abcdef'[random(6)])); return out; };
for (let i = 0; i < 3000; i++) {
  const base = Array.from({ length: random(9) }, () => 'abcdef'[random(6)]), mine = edit(base), theirs = edit(base), [b, m, t] = [base, mine, theirs].map(x => x.join('\n'));
  const lines = x => x.split('\n'), made = lines(b);
  for (const [from, to, a, z] of [...changedLines(lines(b), lines(m))].reverse()) made.splice(from, to - from, ...lines(m).slice(a, z));
  assert.equal(made.join('\n'), m, 'the changes turn one text into the other');
  assert.equal(mergeTexts(b, m, b).text, m, 'only mine changed');
  assert.equal(mergeTexts(b, b, t).text, t, 'only theirs changed');
  const both = mergeTexts(b, m, m);
  assert.deepEqual([both.text, both.clashes.length], [m, 0], 'both made the same changes');
}

// A .plc file: planes with their contexts and memories, then shared blocks. A memory's place is its context or shared block.
const plc = (planes, shared = []) => ['plc 1', '# Agent memory, kept by Atlas.', ...planes.flatMap(p => ['', `plane ${p.id}`, ...p.contexts.flatMap(c => [`  context ${c.id} area ${c.area || '2,3 to 9,10'}`, '    partition structure permanent priority 1', ...c.memory.map(m => `    memory "${m}"`)])]), ...shared.flatMap(s => ['', `shared ${s.between.join(' and ')}`, ...s.memory.map(m => `  memory "${m}"`)]), '', 'show memory, sends', ''].join('\n');
const places = text => { const all = {}; let at = null; for (const line of text.split('\n')) { const block = line.match(/^ *(context \S+|shared \S+ and \S+)/), memory = line.match(/^ +memory "(.*)"/); if (block) at = block[1]; else if (/^\S/.test(line)) at = null; if (memory) (all[memory[1]] ||= []).push(at); } return all; };
const planeOf = text => { const all = {}; let at = null; for (const line of text.split('\n')) { if (/^\S/.test(line)) at = line.match(/^plane (\S+)/)?.[1] || null; const c = line.match(/^ +context (\S+)/); if (c) all[c[1]] = at; } return all; };
const file = (notes, more = [], planes = [], shared) => plc([{ id: 'main', contexts: [{ id: 'project', memory: ['p one'] }, { id: 'notes', memory: notes }, ...more] }, ...planes], shared);
const saved = (what, base, mine, theirs, wanted, asks = []) => { const r = mergeTexts(base, mine, theirs), now = places(r.text); for (const [memory, place] of Object.entries(wanted)) assert.deepEqual(now[memory], place && [place], `${what}: ${memory}`); assert.deepEqual([...r.clashes].map(l => l.trim()), asks, what); return r.text; };
const two = file(['one', 'two']), late = file(['one', 'two', 'late']);
saved('a new context under the last one', two, file(['one', 'two'], [{ id: 'fresh', memory: ['mine'] }]), late, { late: 'context notes', mine: 'context fresh' });
saved('a changed last memory and a new context', two, file(['one', 'two mine'], [{ id: 'fresh', memory: ['mine'] }]), late, { late: 'context notes', 'two mine': 'context notes', mine: 'context fresh' });
const planes = saved('a new plane here, a new context there', two, file(['one', 'two'], [], [{ id: 'other', contexts: [{ id: 'fresh', memory: ['mine'] }] }]), file(['one', 'two', 'late'], [{ id: 'theirs', memory: ['more'] }]), { late: 'context notes', more: 'context theirs', mine: 'context fresh' });
assert.deepEqual({ ...planeOf(planes) }, { project: 'main', notes: 'main', theirs: 'main', fresh: 'other' }, 'and every context is in its own plane');
const block = memory => ({ between: ['notes', 'project'], memory });
saved('a memory at the end of a shared block', file(['one'], [], [], [block(['s one'])]), file(['one'], [], [], [block(['s one']), { between: ['fresh', 'project'], memory: ['s mine'] }]), file(['one'], [], [], [block(['s one', 's late'])]), { 's late': 'shared notes and project', 's mine': 'shared fresh and project' });
saved('a context cut in two', two, two.replace('    memory "two"', '  context fresh area 2,3 to 9,10\n    memory "two"'), late, { one: 'context notes', late: 'context notes', two: 'context fresh' });
saved('a context with another name', two, two.replace('context notes', 'context log'), late, { one: 'context log', late: 'context log' });
saved('a context that is gone', two, plc([{ id: 'main', contexts: [{ id: 'project', memory: ['p one'] }] }]), late, { late: undefined, one: undefined }, ['memory "late"']);
{
  const gone = plc([{ id: 'main', contexts: [{ id: 'project', memory: ['p one'] }] }]), strays = (...texts) => [...(mergeTexts(...texts).strays || [])].map(l => l.trim());
  assert.deepEqual(strays(two, late, gone), ['memory "late"'], 'mine, in a context that was deleted there: the person is asked');
  saved('mine at the start of a context that was deleted there', two, file(['late', 'one', 'two']), gone, { late: 'context notes' }, ['(removed there)']);
  assert.deepEqual(strays(two, gone, late), [], 'theirs, in a context I deleted, is a clash and not one of mine');
  assert.deepEqual(strays(two, late, file(['one', 'two', 'more'])), [], 'with the context still there nothing is asked');
  assert.deepEqual(strays(two, two, gone), [], 'nor when I changed nothing');
}
saved('a line both changed, and one more', two, file(['one', 'two mine']), file(['one', 'two theirs', 'late']), { late: 'context notes', 'two mine': 'context notes', 'two theirs': undefined }, ['memory "two theirs"']);

const pick = list => list[random(list.length)];
/**
 * Input: base (object: planes [{id, contexts [{id, uid, area, memory (string[])}]}] and shared [{between, uid, memory}]), who (string: a mark for what it adds)
 * Output: object (a changed copy)
 * Processing: One to four random changes: memories added, changed, moved and removed; contexts added, renamed, resized and removed; planes and shared blocks added.
 * Changed by: Claude Code
 * Date: 2026-12-25
 */
function change(base, who) {
  const now = JSON.parse(JSON.stringify(base)), contexts = () => now.planes.flatMap(p => p.contexts), blocks = () => [...contexts(), ...now.shared];
  for (let n = 1 + random(4), k = 0; k < n; k++) {
    const name = `${who}${k}`, b = pick(blocks()), at = b && random(b.memory.length + 1), kind = random(12);
    if (kind < 3 && b) b.memory.push(`new ${name}`);
    else if (kind === 3 && b) b.memory.splice(at, 0, `new ${name}`);
    else if (kind === 4 && b?.memory[at]) b.memory[at] += ` ${name}`;
    else if (kind === 5 && b) b.memory.splice(at, 1);
    else if (kind === 6 && b?.memory.length) pick(blocks()).memory.push(b.memory.pop());
    else if (kind === 7) { const p = pick(now.planes); p.contexts.splice(random(2) ? p.contexts.length : random(p.contexts.length + 1), 0, { id: `c${name}`, uid: `c${name}`, memory: [`in ${name}`] }); }
    else if (kind === 8) now.planes.push({ id: `p${name}`, contexts: [{ id: `c${name}`, uid: `c${name}`, memory: [`in ${name}`] }] });
    else if (kind === 9 && contexts().length) now.shared.push({ between: [contexts()[0].id, `s${name}`], uid: `s${name}`, memory: [`in ${name}`] });
    else if (kind === 10 && contexts().length) { const c = pick(contexts()); if (random(2)) c.area = `2,3 to 1${random(9)},1${k}`; else if (!now.shared.some(s => s.between.includes(c.id))) c.id += who; }
    else if (kind === 11 && contexts().length) { const p = pick(now.planes); p.contexts.splice(random(p.contexts.length + 1), 1); }
  }
  return now;
}
const homes = model => Object.fromEntries([...model.planes.flatMap(p => p.contexts), ...model.shared].flatMap(b => b.memory.map(m => [m, b.uid])));
const names = model => Object.fromEntries([...model.planes.flatMap(p => p.contexts.map(c => [`context ${c.id}`, c.uid])), ...model.shared.map(s => [`shared ${s.between.join(' and ')}`, s.uid])]);
let kept = 0, asked = 0;
for (let i = 0; i < 6000; i++) {
  const base = { planes: ['main', 'side'].slice(0, 1 + random(2)).map(id => ({ id, contexts: Array.from({ length: 1 + random(3) }, (_, c) => ({ id: `${id}${c}`, uid: `${id}${c}`, memory: Array.from({ length: random(4) }, (_, m) => `${id}${c} ${m}`) })) })), shared: [] };
  if (random(2)) base.shared.push({ between: ['main0', 'main1'], uid: 'both', memory: ['s 0', 's 1'].slice(random(2)) });
  const mine = change(base, 'M'), theirs = change(base, 'T'), [b, m, t] = [base, mine, theirs].map(x => plc(x.planes, x.shared)), r = mergeTexts(b, m, t);
  assert.equal(mergeTexts(b, m, b).text, m, 'only mine changed');
  assert.equal(mergeTexts(b, b, t).text, t, 'only theirs changed');
  const [was, here, there] = [homes(base), homes(mine), homes(theirs)], uid = { ...names(base), ...names(theirs), ...names(mine) }, now = places(r.text);
  for (const memory of new Set([...Object.keys(here), ...Object.keys(there), ...Object.keys(now)])) {
    const wanted = here[memory] === was[memory] || !here[memory] && there[memory] !== was[memory] ? there[memory] : here[memory],  // one I removed that they moved stays there
      found = (now[memory] || []).map(p => uid[p] || p);
    const both = here[memory] !== was[memory] && there[memory] !== was[memory] && here[memory] && there[memory];  // each put it somewhere: a copy in both
    if (found.length === 1 && found[0] === wanted || !found.length && !wanted || both && found.join() === [here[memory], there[memory]].sort((a, b) => found.indexOf(a) - found.indexOf(b)).join()) kept++;
    else if (r.clashes.length || r.strays?.length) asked++;  // the person sees a question before anything is saved
    else assert.fail(`${memory}: in ${found}, not in ${wanted}, and no question\n--- base\n${b}\n--- mine\n${m}\n--- theirs\n${t}\n--- merged\n${r.text}`);
  }
}
assert.ok(kept > 20 * asked, `nearly every memory needs no question: ${kept} kept, ${asked} asked`);

assert.deepEqual([...ownComments('plc 1  # mine\n# server\n  memory "a # b" by x#y\n#two', 'plc 1\n# server')], ['# mine', '#two'], 'the comments of the person: not the server’s, nor a # in a text');
console.log('memory-board.js merge ok');
