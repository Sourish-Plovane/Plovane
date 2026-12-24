/*
Input: sections.js run in a node:vm context with a fake window and document
Output: exit code 0 and "sections.js ok" when every check passes (node:assert throws otherwise)
Processing: The top of a project under the Files base (no diagram, folders below) never crashes and never loses the
  folders: top cards all grouped (the case QA hit: "Cannot read properties of undefined (reading 'height')") are opened
  into the folders they hold; a top with only services shows them as plain cards; everything hidden draws nothing.
  The code base still draws its diagram. The top of "How the code works" keeps to 12 cards when the diagram leaves less
  than two a section (proj_big: 5 + 4 x 2 = 13 before), even when grouping cannot come down to a section's quota; and a
  short wide window gets cards drawn bigger rather than a thin strip over a blank bottom; a top too tall for a short
  wide window reflows into wider rows (a smaller density) and fills it, instead of a narrow column with blank sides.
  A run of one-folder folders is folded into one named by the run; a section header's small print is worded to fit;
  a title that would be cut takes width from neighbours with room to spare. A long word in a card summary gets
  break chances at its camel-case humps and underscores. The File explorer's top keeps to 12 cards (real folders as
  lists past that) and is the same whether the tab or only the data says it is the File explorer. A long name in a
  folder list is cut in the middle (its end kept); a folder list is as tall as its list, not its row; a busy diagram
  (6+ cards, one sending 3+ arrows) has two rows where the room has height and one row in a very short wide room.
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
function load(spec, hidden = [], { plo = 'whiteboard.plo', layered = false } = {}) {
  const window = { PlovaneWhiteboard: { plo, FILE_EXPLORER: 'whiteboards/files.plo', board: { bases: { view: { spec }, hidden } } } };
  if (layered) window.PlovaneLayout = require(path.join(__dirname, '..', 'layout.js')); // the diagram laid out as in the page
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
assert.match(out.html, /data-section="section-ml"|whole-card" data-block="ml"/); // a section of only its folder is the folder's list card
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

// Quotas: an even share when every section can have two, else one each and a second for the biggest.
const S0 = load({ top: 'flow', bottom: 'parts' });
assert.deepEqual(Array.from(S0.quotas([30, 8, 10, 20], 12)), [3, 3, 3, 3]);
assert.deepEqual(Array.from(S0.quotas([30, 8, 10, 20], 7)), [2, 1, 2, 2]);
assert.deepEqual(Array.from(S0.quotas([5, 5], 1)), [1, 1]);
assert.deepEqual(Array.from(S0.quotas([], 7)), []);

// proj_big's shape: five diagram cards over four top folders. h.fit groups a list into `max` chunks, but never below two.
const fitter = (id, list, max) => { const k = Math.max(2, max), per = Math.ceil(list.length / k), out = []; for (let i = 0; i < list.length; i += per) out.push({ id: `g:${id}:${i}`, kind: 'group', name: 'g' }); return out };
const big = [...['a', 'b', 'c', 'd', 'e'].map(id => ({ id, kind: 'service', name: id, parent: null })), ...folder('backend', 30), ...folder('cli', 8), ...folder('frontend', 10), ...folder('ml', 20)];
for (const fit of [fitter, undefined]) {
  out = load({ top: 'flow', bottom: 'parts' }).layout(big.filter(b => !b.parent), FRAME, INNER, { ...helpers(big), fit }, [['a', 'b'], ['b', 'c']]);
  assert.ok(out.cards.length <= 12, `top keeps to 12 cards (fit ${fit ? 'on' : 'off'}): ${out.cards.length}`);
  for (const id of ['a', 'b', 'c', 'd', 'e']) assert.ok(out.cards.some(c => c.id === id), 'the diagram keeps every card');
  for (const f of ['backend', 'cli', 'frontend', 'ml']) assert.match(out.html, new RegExp(`data-section="section-${f}"|whole-card" data-block="${f}"`), 'every folder keeps its section (or its list card)');
}
// Without grouping, a section that cannot come down to its quota shows its folder alone.
assert.ok(out.cards.some(c => c.id === 'backend'));

// Few cards in a short wide room (qa3 js's File explorer at 1280x720: one strip of four cards over a blank bottom):
// drawn bigger to fill it, and the top still fits the room.
const few = [{ id: 'fs', kind: 'folder', name: 'fs', parent: null }, ...folder('lib', 10, 'fs'), { id: 'ga', kind: 'folder', name: 'ga', parent: null }, ...folder('src', 8, 'ga'), { id: 'boot', kind: 'file', name: 'bootstrap.js', parent: 'ga' }, { id: 'h2', kind: 'folder', name: 'h2', parent: null }, ...folder('source', 10, 'h2')];
const WIDE = { x: 0, y: 0, w: 2400, h: 800 }, WIDE_IN = { x: 0, y: 156, w: 2400, h: 644, head: 156 };
out = load(FILES, [], { plo: 'whiteboards/files.plo', layered: true }).layout(few.filter(b => !b.parent), WIDE, WIDE_IN, helpers(few), []);
assert.equal(out.cards.length, 4);
const card = out.cards.find(c => c.id === 'lib').rect;
assert.ok(card.h > 2400 * 0.058 * 1.2, `few cards drawn bigger than density 1: ${Math.round(card.h)}`);
assert.ok(out.height <= WIDE.h * 1.01, `and the top still fits the room: ${Math.round(out.height)} of ${WIDE.h}`);
assert.ok(out.height > WIDE.h * 0.75, `and fills most of it (was 514 of 800): ${Math.round(out.height)}`);

// A section's cards come in balanced rows (lengths differ by at most one), at any room shape.
const four = [...folder('click', 4), ...folder('rich', 4), ...folder('extra', 7)];
for (const h of [600, 900, 1200, 1600, 2000]) { // HEAD: 3 + 1 at 600, 5 + 2 at 900 and up
  out = load({ top: 'flow', bottom: 'parts' }).layout(four.filter(b => !b.parent), { x: 0, y: 0, w: 2000, h }, { x: 0, y: 120, w: 2000, h: h - 120, head: 120 }, helpers(four), []);
  for (const f of ['click', 'rich', 'extra']) {
    const rows = new Map();
    out.cards.filter(c => c.id.startsWith(f + '-')).forEach(c => rows.set(Math.round(c.rect.y), (rows.get(Math.round(c.rect.y)) || 0) + 1));
    const lens = [...rows.values()];
    assert.ok(Math.max(...lens) - Math.min(...lens) <= 1, `${f} at height ${h}: rows of ${lens.join(' + ')}`);
  }
}

// A top too tall for a short wide room (qa3 py's "How the code works" at 1280x720: diagram over click and rich, four
// parts each, drawn in two rows per section and shrunk to the room's height, under half the window wide): reflowed at
// a smaller density into one row per section, so it fits the room edge to edge, its cards no shorter on screen.
const py = [...['r', 'c', 'o'].map(id => ({ id, kind: 'service', name: id, parent: null })), ...folder('click', 4), ...folder('rich', 4)];
const SHORT = { x: 0, y: 0, w: 1600, h: 525 }, SHORT_IN = { x: 0, y: 83, w: 1600, h: 442, head: 83 };
out = load({ top: 'flow', bottom: 'parts' }, [], { layered: true }).layout(py.filter(b => !b.parent), SHORT, SHORT_IN, helpers(py), [['r', 'c'], ['c', 'o']]);
assert.ok(out.height <= SHORT.h * 1.01, `fits the short wide room (was 891 of 525): ${Math.round(out.height)}`);
for (const f of ['click', 'rich']) {
  const ys = new Set(out.cards.filter(c => c.id.startsWith(f + '-')).map(c => Math.round(c.rect.y)));
  assert.equal(ys.size, 1, `${f}'s four parts in one row`);
}
// On screen a card is as tall as before: 525/891 of a density-1 part card (1600 x 0.058 x 1.7 = 158 tall), 93.
const part = out.cards.find(c => c.id === 'click-f0').rect;
assert.ok(part.h * Math.min(1, SHORT.h / out.height) >= 158 * 525 / 891 * 0.94, `part card on screen: ${Math.round(part.h)}`);

// A folder card whose name needs two lines ('Output, remove & exists' on a 461 x 142 card, 28px type) drops its summary
// line, so the second title line is not drawn over it (e2e: 'exists' sat on '4 inside · ...'); a short name keeps it.
const S1 = load(FILES);
assert.equal(S1.wrapsName('Output, remove & exists', 461.5, 28.4), true);
assert.equal(S1.wrapsName('Copy & empty', 461.5, 28.4), false);
const named = [{ id: 'lib', kind: 'folder', name: 'lib', parent: null },
  { id: 'g-long', kind: 'group', name: 'Output, remove & exists and more words here', parent: 'lib' }, ...folder('k1', 3, 'g-long'),
  { id: 'g-short', kind: 'group', name: 'Copy', parent: 'lib' }, ...folder('k2', 3, 'g-short')];
out = run(S1, named);
const cardOf = id => (out.html.match(new RegExp(`<article [^>]*data-block="${id}"[^>]*>`)) || [''])[0];
assert.match(cardOf('g-long'), /section-card sc-two/, 'a two-line name drops the summary line');
assert.doesNotMatch(cardOf('g-short'), /sc-two/, 'a one-line name keeps it');

// A folder section left showing only its own folder (plv's cli, frontend, scripts: a section "cli" holding one card
// "cli") is drawn as that folder's card in the section's place, listing what is inside, with no frame around it; when
// most folder sections come to that, the one or two still showing grouped cards do too (one row of lists).
const plv = [{ id: 'svc', kind: 'service', name: 'api', parent: null }, { id: 'db', kind: 'database', name: 'db', parent: null },
  ...['backend', 'cli', 'docs', 'examples', 'frontend', 'ml', 'scripts'].flatMap((f, i) => folder(f, 6 + i * 2)), { id: 'conf', kind: 'file', name: 'conftest.py', parent: null }];
out = load({ top: 'flow', bottom: 'parts' }).layout(plv.filter(b => !b.parent), FRAME, INNER, { ...helpers(plv), fit: fitter }, [['svc', 'db']]);
for (const f of ['backend', 'cli', 'docs', 'examples', 'frontend', 'ml', 'scripts']) {
  assert.doesNotMatch(out.html, new RegExp(`data-section="section-${f}"`), `${f}: no frame around a card of its own name ${Array.from(out.html.matchAll(/data-section="([^"]+)"/g), m => m[1])}`);
}
const whole = id => (out.html.match(new RegExp(`<article [^>]*whole-card[^>]*data-block="${id}"[^>]*>[\\s\\S]*?</article>`)) || [''])[0];
assert.match(whole('cli'), /<ul class="wc-kids"><li title="f0\.py"><span class="wc-h">f0\.py<\/span><\/li>/, 'the list card shows what is inside');
assert.match(whole('ml'), /<small class="wc-count">16<\/small>/, 'and how many entries it holds');
const cliRect = out.cards.find(c => c.id === 'cli').rect;
assert.ok(cliRect.w > 2000 * 0.125 * 0.5 && cliRect.h > 0, 'a list card is at least a card wide');
assert.ok(out.cards.length <= 12);

// Cards in a row share its width by name length: a very short name gives some to a long one beside it, every other card
// keeps the even width, and the row keeps its total; a short last row may grow into its spare room.
const R = load(FILES).rowWidths;
const sum = a => Array.from(a).reduce((x, v) => x + v, 0);
let ws = R([3, 14], 100);
assert.ok(ws[0] < 100 && ws[1] > 100 && Math.abs(sum(ws) - 200) < 1e-9, `cli beside pyproject.toml: ${Array.from(ws)}`);
assert.ok(ws[0] >= 90, 'never under least (0.9 of the even width)');
assert.deepEqual(Array.from(R([7, 14, 12], 100)), [100, 100, 100], 'no very short name: the even width');
assert.deepEqual(Array.from(R([5, 5], 100)), [100, 100]);
ws = R([3, 13], 100, 150);
assert.ok(Math.abs(sum(ws) - 300) < 1e-9 && ws[1] > ws[0], 'a short row shares its grown width the same way');

// A "what each part does" card has no padding of its own (only its header has): its sentence and language line keep a
// side inset, or the text touches the card's edges.
const CSS = fs.readFileSync(path.join(__dirname, '..', 'sections.css'), 'utf8');
const rule = sel => (CSS.match(new RegExp(sel.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\s*\\{([^}]*)\\}')) || [])[1] || '';
assert.match(rule('.part-card .part-does'), /margin:\s*0 \.8em/);
assert.match(rule('.part-card > small'), /margin:\s*0 [\d.]+em [\d.]+em/);

// A run of folders that each hold only the next one is one folder, named by the run, in both views; a top-level folder
// keeps heading its section; nothing in the board changes.
{
  const S = load(FILES);
  const f = (id, parent, kind = 'folder') => ({ id, name: id.split('/').pop(), kind, parent, path: id });
  const B = {};
  for (const b of [f('android', null), f('android/src', 'android'), f('android/src/main', 'android/src'), f('android/src/main/java', 'android/src/main'),
    f('android/src/main/java/expo', 'android/src/main/java'), f('android/src/main/java/expo/modules', 'android/src/main/java/expo'),
    f('android/src/main/java/expo/modules/notifications', 'android/src/main/java/expo/modules'),
    f('android/src/main/java/expo/modules/notifications/Utils.kt', 'android/src/main/java/expo/modules/notifications', 'file'),
    f('android/src/main/java/expo/modules/notifications/service', 'android/src/main/java/expo/modules/notifications'),
    f('android/src/main/java/expo/modules/notifications/service/Svc.kt', 'android/src/main/java/expo/modules/notifications/service', 'file'),
    f('ios', null), f('ios/A.m', 'ios', 'file'), f('ios/B.m', 'ios', 'file')]) B[b.id] = b;
  const before = JSON.stringify(B);
  const { blocks, absorbed } = S.collapseChains(B);
  assert.equal(JSON.stringify(B), before, 'the board itself is not changed');
  const z = blocks['android/src/main/java/expo/modules/notifications'];
  assert.equal(z.parent, 'android', 'the run hangs where it starts');
  assert.equal(z.name, 'src/main/java/expo/modules › notifications');
  assert.deepEqual({ ...z.meta.chain, ids: z.meta.chain.ids.length }, { prefix: 'src/main/java/expo/modules', name: 'notifications', ids: 6 });
  for (const gone of ['android/src', 'android/src/main', 'android/src/main/java', 'android/src/main/java/expo', 'android/src/main/java/expo/modules']) {
    assert.equal(blocks[gone], undefined, `${gone} leaves the drawing`);
    assert.equal(absorbed.get(gone), z.id, `${gone} leads to the run`);
  }
  assert.ok(blocks.android && blocks.android.name === 'android', 'a top-level folder keeps its section name');
  assert.equal(blocks['android/src/main/java/expo/modules/notifications/service'].name, 'service', 'a folder holding a file is no run');
  const kids = id => Object.values(blocks).filter(b => b.parent === id).map(b => b.id);
  assert.deepEqual(kids('android'), [z.id], 'android shows the run, not "src · 1 inside"');
  assert.equal(S.collapseChains({ a: f('a', null), b: f('a/b', 'a'), c: f('a/b/c.py', 'a/b', 'file') }).absorbed.size, 0, 'no run of two folders: unchanged');
  // A folder left off the drawing does not count as what a folder holds.
  const hid = { a: f('a', null), b: f('a/b', 'a'), c: f('a/b/c', 'a/b'), d: f('a/b/d', 'a/b'), e: f('a/b/c/e.py', 'a/b/c', 'file'), g: f('a/b/d/g.py', 'a/b/d', 'file') };
  hid.d.status = 'missing';
  const r = S.collapseChains(Object.fromEntries(Object.values(hid).map(b => [b.id, b])), b => b.status === 'missing');
  assert.equal(r.blocks['a/b/c'].name, 'b › c');
  assert.equal(S.shortName(z), 'modules › notifications', 'a chip names the run by its last two folders');
  assert.equal(S.shortName({ name: 'x.py' }), 'x.py');
  assert.equal(S.tailPath(['a', 'b']), 'a/b');
  assert.equal(S.tailPath(['src', 'main', 'java', 'com', 'facebook', 'react', 'viewmanagers']), 'facebook/react/viewmanagers', 'a long run keeps the folders nearest the card');
  assert.equal(S.slashBreaks('a/b'), 'a/\u200bb');
}

// A long word in a card summary gets break chances at its camel-case humps and underscores (expo's Exceptions.kt
// card: "Defines ModuleNotFoundException and NotificationWasAlreadyHandledException" ran past the card); short
// words and plain prose are left as they are, and removing the breaks gives the summary back unchanged.
{
  const S = load(FILES), Z = '\u200b';
  const sum = 'Defines ModuleNotFoundException and NotificationWasAlreadyHandledException';
  const out = S.wordBreaks(sum);
  assert.equal(out.replace(/\u200b/g, ''), sum, 'only break chances are added');
  assert.ok(out.includes(`Module${Z}Not${Z}Found${Z}Exception`), out);
  assert.ok(out.includes(`Notification${Z}Was${Z}Already${Z}Handled${Z}Exception`));
  assert.ok(Math.max(...out.split(/[\s\u200b]/).map(w => w.length)) <= 12, 'no unbreakable piece longer than a short word');
  assert.equal(S.wordBreaks('Reads the config and returns it'), 'Reads the config and returns it', 'prose unchanged');
  assert.equal(S.wordBreaks('getUser and HTTPServer'), 'getUser and HTTPServer', 'words under 12 letters stay whole');
  assert.equal(S.wordBreaks('load_all_plugin_settings'), `load_${Z}all_${Z}plugin_${Z}settings`);
  assert.equal(S.wordBreaks('ReactNativeHTTPServerModule'), `React${Z}Native${Z}HTTP${Z}Server${Z}Module`, 'an acronym run stays whole');
  assert.equal(S.wordBreaks(''), '');
  assert.equal(S.wordBreaks(null), '');
}

// A section header's small print is worded to fit instead of cut: "1 part · 94 more" when the rest does not fit.
{
  const S = load(FILES);
  const parts = { title: 'android', sub: 'android', count: '1 part · 94 more', hint: 'click one to read its code' };
  assert.equal(S.headerSub(parts, 2000, 20), 'android · 1 part · 94 more · click one to read its code', 'room for all');
  assert.equal(S.headerSub(parts, 300, 20), '1 part · 94 more', 'a narrow section keeps the count');
  assert.ok(!/…|more ins/.test(S.headerSub(parts, 120, 20)), 'never a cut wording');
  assert.equal(S.headerSub(parts, 230, 20), '', 'no room even for the count: no small print');
  const narrow = S.headerSub({ ...parts, sub: 'What each part does' }, 380, 20);
  assert.ok(narrow.length * 0.3 * 20 <= 380 - 20 * 2.4 - 9 * 0.62 * 20, `fits: ${narrow}`);
}

// A title that would be cut takes width from neighbours whose titles fit with room to spare (the narrow
// "cancelAllSch…nc.ts" beside a wide group card); nothing moves when every title fits.
{
  const S = load(FILES);
  const need = S.titleNeed('cancelAllScheduledNotificationsAsync.ts', 10), spaced = S.titleNeed('Channel & badge', 10);
  assert.ok(need > spaced, 'a long one-word name needs more than a short name that wraps');
  assert.ok(S.titleNeed('notifications', 10) > S.titleNeed('Registration & token', 10), 'a name with no pieces needs all of itself');
  const ws = S.giveRoom(['Registration & token', 'Channel & badge', 'cancelAllScheduledNotificationsAsync.ts'], [200, 200, 200], 150, 10);
  assert.ok(Math.abs(sum(ws) - 600) < 1e-9, 'the row keeps its width');
  assert.ok(ws[2] > 200 && ws[0] >= 150 && ws[1] >= 150, `the long name gets width: ${Array.from(ws)}`);
  assert.deepEqual(Array.from(S.giveRoom(['a', 'b'], [200, 200], 150, 10)), [200, 200], 'all fit: unchanged');
  assert.deepEqual(Array.from(S.moveRoom([300, 0], [200, 200], [300, 190])), [210, 190], 'only what there is to spare moves');
}

// The File explorer's top is the same whichever way the page got there, and never more than 12 cards. Plovane's own
// copy drew 41 (every top folder's own entries) once the tab and the File explorer's data agreed, and 12 when the
// data was drawn while the tab still read as another board (the explorer rule was taken from the tab, not the data).
{
  // Plovane's shape: big top folders (6 to 12 entries each), two small ones and a few loose files.
  const plovane = [...folder('backend', 9), ...folder('frontend', 10), ...folder('ml', 12), ...folder('cli', 6), ...folder('docs', 7),
    ...folder('spec', 2), ...folder('supabase', 1), ...['README.md', 'conftest.py', 'Log.md', 'package.json'].map(id => ({ id, kind: 'file', name: id, parent: null }))];
  const FE = 'whiteboards/files.plo';
  // Input: plo (the tab), file (the board the data came from)  Output: the layout  Processing: The top as drawn then.
  const draw = (plo, file) => {
    const window = { PlovaneWhiteboard: { plo, FILE_EXPLORER: FE, board: { file, bases: { view: { spec: { top: 'flow', bottom: 'parts' } }, hidden: [] } } } };
    const context = { window, document: { getElementById: () => null, addEventListener() {} } };
    vm.createContext(context); vm.runInContext(SRC, context);
    return window.PlovaneSections.layout(plovane.filter(b => !b.parent), FRAME, INNER, { ...helpers(plovane), fit: fitter }, []);
  };
  const ids = o => Array.from(o.cards, c => c.id).join(',');
  const base = draw(FE, FE);
  assert.ok(base.cards.length <= 12, `File explorer top keeps to 12 cards: ${base.cards.length} (${ids(base)})`);
  for (const f of ['backend', 'frontend', 'ml', 'cli', 'docs']) assert.match(base.html, new RegExp(`data-section="section-${f}"|whole-card" data-block="${f}"`), `${f} keeps its section (or its list card)`);
  assert.ok(!base.cards.some(c => /^g:(backend|frontend|ml|cli|docs):/.test(c.id)), `real folders, not topic groups made of them: ${ids(base)}`);
  assert.equal(ids(draw(FE, FE)), ids(base), 'same top on every draw');
  // The data says which board it is: the same top while the tab still reads as the main board (the race) or before
  // the data names its board (only the tab then).
  assert.equal(ids(draw('whiteboard.plo', FE)), ids(base), 'File explorer data under a tab not yet switched draws the File explorer top');
  assert.equal(ids(draw(FE, undefined)), ids(base), 'data that does not name its board: the tab decides');
  // The main board's data under the File explorer tab is drawn by the main board's rules, as under its own tab.
  assert.equal(ids(draw(FE, 'whiteboard.plo')), ids(draw('whiteboard.plo', 'whiteboard.plo')), 'main board data keeps its own rules');
  // A small project's File explorer still shows its folders' own entries (nothing over 12 to cut).
  const small = [...folder('src', 6), ...folder('lib', 4, 'src'), { id: 'x.md', kind: 'file', name: 'x.md', parent: null }];
  const sm = load(FILES, [], { plo: FE }).layout(small.filter(b => !b.parent), FRAME, INNER, { ...helpers(small), fit: fitter }, []);
  assert.ok(sm.cards.length <= 12 && sm.cards.some(c => c.id === 'src-f0'), `a small File explorer mirrors its folders: ${ids(sm)}`);
}

// A long name in a list card is cut in the middle, not at its end (exponotif's src: "cancelAllScheduledN…"): the end
// (extension and five letters, or a folder's last five letters and "/") always shows; short names are not split.
{
  const S = load(FILES);
  assert.deepEqual(Array.from(S.keepEnds('cancelAllScheduledNotificationsAsync.ts')), ['cancelAllScheduledNotifications', 'Async.ts']);
  assert.deepEqual(Array.from(S.keepEnds('modules › notifications/')), ['modules › notifica', 'tions/']);
  assert.deepEqual(Array.from(S.keepEnds('config.py')), ['config.py', '']);
  const lst = [...plv, { id: 'long', kind: 'file', name: 'cancelAllScheduledNotificationsAsync.ts', parent: 'cli' }];
  const doc = load({ top: 'flow', bottom: 'parts' }).layout(lst.filter(b => !b.parent), FRAME, INNER, { ...helpers(lst), fit: fitter }, [['svc', 'db']]).html;
  assert.match(doc, /<span class="wc-h">cancelAllScheduledNotifications<\/span><span class="wc-t">Async\.ts<\/span>/);
}

// A folder list card is as tall as its list, not as its row: a short list beside a long one comes out shorter
// (exponotif's android, ios, plugin were 67-79% blank, stretched to the row), never taller than the row.
{
  const res = load({ top: 'flow', bottom: 'parts' }).layout(plv.filter(b => !b.parent), FRAME, INNER, { ...helpers(plv), fit: fitter }, [['svc', 'db']])
  const rectOf = id => res.cards.find(c => c.id === id)?.rect
  const short = rectOf('backend'), long = rectOf('docs'), row = res.cards.filter(c => Math.abs(c.rect.y - short.y) < 1)
  assert.ok(Math.abs(short.y - long.y) < 1, `backend and docs lists side by side: ${res.cards.map(c => c.id)}`)
  assert.ok(short.h < long.h - 10, `a 6-name list is shorter than a 10-name one beside it: ${Math.round(short.h)} vs ${Math.round(long.h)}`)
  assert.ok(row.every(c => c.rect.h <= long.h + 1), 'no list taller than its row')
  assert.ok(res.cards.length <= 12)
}

// A diagram of 6+ cards where one card sends 3+ arrows goes in two rows when the room has the height for it (exponotif
// at 1440x900: six cards in one row ran four arrows past other cards ~5px from their edges); in a short wide room
// (1280x720) where two rows would shrink everything, it stays one row.
{
  const ids = ['web', 'js', 'and', 'expo', 'ios', 'fcm']
  const diag = [...ids.map(id => ({ id, kind: 'service', name: id, parent: null })), ...folder('src', 8)]
  const es = [['js', 'web'], ['js', 'and'], ['js', 'ios'], ['js', 'expo'], ['and', 'fcm'], ['ios', 'fcm'], ['expo', 'fcm']]
  const rowsOf = (w, h) => {
    const head = Math.min(w * 0.065, h * 0.2)
    const r = load({ top: 'flow', bottom: 'folders' }, [], { layered: true }).layout(diag.filter(b => !b.parent), { x: 0, y: 0, w, h }, { x: 0, y: head, w, h: h - head, head }, { ...helpers(diag), edgesAmong: () => es }, es)
    return new Set(r.cards.filter(c => ids.includes(c.id)).map(c => Math.round(c.rect.y))).size
  }
  assert.ok(rowsOf(1600, 800) >= 2, 'busy diagram in two rows where there is height')
  assert.equal(rowsOf(1600, 420), 1, 'and one row in a very short wide room')
}

console.log('sections.js ok');
