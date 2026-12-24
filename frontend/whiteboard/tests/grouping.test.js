/*
Input: grouping.js (and naming.js) loaded through module.exports
Output: exit code 0 and "grouping.js ok" when every check passes (node:assert throws otherwise)
Processing: Crowded levels (a 43-file tests folder, a 60-file mixed folder, 300 files, a level of 11 folders held to
  3 cards) are grouped and every level of the result, nested groups included, is checked: at most the limit, no
  group of one, every block shown exactly once, role names kept, and range/language groups named from their files.
  Also: a widely imported file does not lead a cluster, linked clusters gather into one card before name ranges,
  and tests and build folders never gather with code; CamelCase names with acronyms and vendor prefixes (RNCSafeAreaView)
  name groups by their words, and no group repeats the name of the group it sits in.
Run: node frontend/whiteboard/tests/grouping.test.js
Changed by: Claude Code
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
globalThis.PlovaneNaming = require('../naming.js');
const { group, clusters, MAX_CARDS, leafPaths } = require('../grouping.js');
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

// 8. A file the whole level imports (registry.py) does not lead a cluster it only touches: a cluster leads with
// the file most tied to the rest of it (model.py, used by mermaid, plo and overlays), and the group takes its name.
const wb = ['registry.py', 'model.py', 'overlays.py', 'mermaid.py', 'plo.py',
  'engine.py', 'agent_chat.py', 'llm_agent.py', 'server.py', 'events.py', 'presence.py', 'auth.py', 'paths.py', 'errors.py', 'logs.py'].map(n => file('wb', n));
const wbEdges = [['mermaid', 'model'], ['overlays', 'model'], ['plo', 'model'], ['plo', 'overlays'], ['model', 'registry'], ['plo', 'registry'], ['mermaid', 'registry'],
  ['engine', 'registry'], ['engine', 'agent_chat'], ['agent_chat', 'llm_agent'], ['engine', 'llm_agent'],
  ['server', 'registry'], ['server', 'events'], ['server', 'presence'], ['events', 'presence'],
].map(([x, z]) => [`wb/${x}.py`, `wb/${z}.py`]);
const wbClusters = clusters(wb, wbEdges);
const modelCluster = wbClusters.find(cl => cl.some(x => x.name === 'model.py'));
assert.ok(modelCluster.some(x => x.name === 'registry.py'), 'registry.py sits in the model cluster (the case under test)');
assert.equal(modelCluster[0].name, 'model.py', `the cluster leads with model.py, not the widely imported registry.py: ${modelCluster.map(x => x.name)}`);
assert.ok(!wbClusters.some(cl => cl[0].name === 'registry.py'), 'registry.py leads no cluster');

// 9. Clusters of clusters: two families of 30 files (ten tight trios each, every trio importing the one before) and
// 14 unrelated files. The trios (grouped by their shared first word) still leave too many cards, so trios that import
// each other gather again by arrows: no card mixes the two families, and no name range mixes a family with loose files.
const fam = [], famEdges = [];
for (const [f, letter] of [['red', 'z'], ['blue', 'a']]) {
  for (let k = 0; k < 10; k++) {
    const names = [0, 1, 2].map(i => `${letter}${f}${k}_${['core', 'io', 'calc'][i]}${i}.py`);
    names.forEach(n => fam.push(file('fam', n)));
    famEdges.push([`fam/${names[0]}`, `fam/${names[1]}`], [`fam/${names[1]}`, `fam/${names[2]}`], [`fam/${names[0]}`, `fam/${names[2]}`]);
    if (k) famEdges.push([`fam/${names[0]}`, `fam/${letter}${f}${k - 1}_core0.py`]);
  }
}
for (let i = 0; i < 14; i++) fam.push(file('fam', `${'bcdefghijklmnopq'[i]}loose${i}.py`));
const fu = grouped(fam, famEdges);
const familyOf = p => /red/.test(p) ? 'red' : /blue/.test(p) ? 'blue' : 'loose';
for (const u of fu.filter(x => x.isGroup)) {
  const kinds = new Set(leafPaths(u).map(familyOf));
  assert.equal(kinds.size, 1, `"${u.name}" mixes ${[...kinds]}`);
}
assert.ok(fu.filter(u => u.isGroup && /^family:/.test(u.key)).length >= 2, 'linked groups gather into families');
// naming.js is told the structure: each group's inner groups (as paths below the level's shared folder) and that folder.
const realNameGroups = globalThis.PlovaneNaming.nameGroups, calls = [];
globalThis.PlovaneNaming.nameGroups = (gs, avoid, context) => { calls.push({ gs, context }); return realNameGroups(gs, avoid, context) };
const fu2 = group(fam, famEdges, MAX_CARDS, { previous: null });
globalThis.PlovaneNaming.nameGroups = realNameGroups;
const top = calls[0];
assert.equal(top.context.folder, 'fam');
assert.ok(top.gs.some(g => g.nested.length >= 2 && g.nested.flat().every(p => g.paths.includes(p))), 'family groups pass their inner groups');
assert.deepEqual(JSON.stringify(fu2.map(u => u.isGroup ? leafPaths(u) : u.id)), JSON.stringify(fu.map(u => u.isGroup ? leafPaths(u) : u.id)));

// 10. Tests and build output never gather with code: a lone tests folder, a lone test file and a dist folder in a
// crowded code folder stay cards of their own (by name ranges, arrows or language they would join code groups).
const src = [];
for (let i = 0; i < 20; i++) src.push(file('src', `${'abcdefghijklmnopqrst'[i]}mod${i}.py`));
src.push(folder('src', 'tests'), file('src', 'test_amod.py'), folder('src', 'dist'));
const srcEdges = [['src/test_amod.py', 'src/amod0.py'], ['src/amod0.py', 'src/bmod1.py'], ['src/bmod1.py', 'src/cmod2.py']];
const sg = grouped(src, srcEdges);
const isTestOrBuild = p => /\/(tests|dist|test_[^/]*)$/.test(p);
for (const g of sg.filter(u => u.isGroup)) {
  const ps = leafPaths(g);
  assert.ok(ps.every(isTestOrBuild) || !ps.some(isTestOrBuild), `"${g.name}" mixes tests or build output with code: ${ps}`);
}
// Two build folders are one "Build output" group, never part of a code group.
const built = [...src.slice(0, 20), folder('src', 'dist'), folder('src', 'coverage')];
const bg = grouped(built);
assert.ok(bg.some(u => u.isGroup && u.key === 'role:build' && u.name === 'Build output') || bg.filter(u => /^(dist|coverage)$/.test(u.name || '')).length === 2, 'build folders stay together and apart from code');
for (const g of bg.filter(u => u.isGroup && u.key !== 'role:build')) assert.ok(!leafPaths(g).some(p => /\/(dist|coverage)$/.test(p)), `"${g.name}" holds a build folder`);

// Rule: an __init__.py never leads a group's subtitle while its siblings say more, and no group name runs past two
// words ("A, b & c" was cut to "A, b &…" on its card); a pair of raw file names collapses to their shared words.
const pyPkg = ['__init__.py', 'adapters.py', 'api.py', 'auth.py', 'certs.py', 'compat.py', 'cookies.py', 'exceptions.py', 'help.py',
  'hooks.py', 'models.py', 'packages.py', 'sessions.py', 'status_codes.py', 'structures.py', 'utils.py', 'version.py']
  .map(n => file('lib/requests', n));
const walkAll = units => units.flatMap(u => u.isGroup ? [u, ...walkAll(u.members)] : []);
for (const g of walkAll(group(pyPkg, [['lib/requests/__init__.py', 'lib/requests/api.py'], ['lib/requests/__init__.py', 'lib/requests/models.py'],
  ['lib/requests/__init__.py', 'lib/requests/sessions.py'], ['lib/requests/sessions.py', 'lib/requests/adapters.py']], MAX_CARDS) || [])) {
  assert.ok(!/^__init__\.py/.test(g.summary || '') || g.members.length === 1, `"${g.name}" subtitle starts with __init__.py: ${g.summary}`);
  assert.ok(!g.name.includes(', ') && g.name.split(' & ').length <= 2, `"${g.name}" has more than two words`);
}
const rn = ['DismissAllNotificationsAsync.ts', 'dismissNotificationAsync.ts', 'Badge.ts', 'Sound.ts', 'Channel.ts', 'Category.ts', 'Permissions.ts',
  'Presenting.ts', 'Scheduling.ts', 'Tokens.ts', 'Types.ts', 'Handler.ts', 'Listeners.ts', 'Environment.ts'].map(n => file('src', n));
for (const g of walkAll(group(rn, [], MAX_CARDS) || [])) assert.ok(!/Async/.test(g.name), `"${g.name}" is made of raw file names`);

// Native class files with acronym and vendor prefixes (react-native-safe-area-context's ios folder, untuned): groups
// are named by the words of the names, never a run-together stem ("Rncsafeareaview"), and a group inside never repeats
// the name of the group it sits in ("Safe area" inside "Safe area").
const ios = ['Context', 'Provider', 'ProviderManager', 'ShadowView', 'Utils', 'View', 'ViewEdgeMode', 'ViewEdges', 'ViewLocalData', 'ViewManager', 'ViewMode']
  .flatMap(s => ['h', 'm'].map(e => file('ios', `RNCSafeArea${s}.${e}`)));
const iosGroups = walkAll(group(ios, [], MAX_CARDS) || []);
assert.ok(iosGroups.length, 'the ios level is grouped');
for (const g of iosGroups) {
  assert.ok(!/rnc|safeareaview/i.test(g.name), `"${g.name}" is a run-together file name or keeps the RNC prefix`);
  assert.ok(g.name.split(' ').length <= 3, `"${g.name}" is over three words`);
}
assert.ok(iosGroups.some(g => g.name === 'Safe area view'), `RNCSafeAreaView.h/.m make "Safe area view": ${iosGroups.map(g => g.name)}`);
const repeats = (units, above) => units.flatMap(u => u.isGroup ? [...(above.includes(u.name) ? [u.name] : []), ...repeats(u.members, [...above, u.name])] : []);
assert.deepEqual(repeats(group(ios, [], MAX_CARDS), []), [], 'no group repeats the name of a group it sits in');
// Shared-word groups still take the plain word when that is all the names share, and lower-case names are unchanged.
const plain = ['agent-chat.js', 'agent-chat.css', 'agent-studio.js', 'explorer.js', 'explorer.css', 'lod.js', 'lod.css', 'tasks.js', 'tasks.css',
  'sections.js', 'sections.css', 'markdown.js', 'layout.js', 'arrows.js'].map(n => file('web', n));
const plainNames = walkAll(group(plain, [], MAX_CARDS) || []).map(g => g.name);
assert.ok(plainNames.includes('Agent'), `"Agent" in ${plainNames}`);
// HTTPServer.ts, HTTPServerOptions.ts and HTTPClient.ts share the word "http": acronyms end where the next word starts.
const http = ['HTTPServer.ts', 'HTTPServerOptions.ts', 'HTTPClient.ts', 'XMLParser.ts', 'XMLWriter.ts', 'a.ts', 'b.ts', 'c.ts', 'd.ts', 'e.ts',
  'f.ts', 'g.ts', 'h.ts', 'i.ts'].map(n => file('net', n));
const httpNames = walkAll(group(http, [], MAX_CARDS) || []).map(g => g.name);
assert.ok(httpNames.some(n => /^HTTP/.test(n)), `an HTTP group (HTTPServer was one word, httpserver): ${httpNames}`);

console.log('grouping.js ok');
