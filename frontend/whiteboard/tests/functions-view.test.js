/*
Input: functions-view.js (and grouping.js) loaded through module.exports
Output: exit code 0 and "functions-view.js ok" when every check passes (node:assert throws otherwise)
Processing: Summaries (doc markup such as ``x`` and :func:`x` taken out) come from the Processing comment line, else the doc's first sentence, else the first
  statement's verb-object phrase, else nothing (never the name echoed); a reply
  becomes function and class cards (methods inside their class), callers before callees, entry points marked, with one
  calls arrow per pair; arrows.js merges method calls into one counted arrow at the class; a file that is one class
  shows its methods at once; Java/Objective-C first statements (new X, [self setY:], typed declarations) read as
  phrases; a file with 30 functions is
  gathered into at most 12 cards (entry points loose, the rest as Helpers of X / Shared / Private helpers); the
  store fetches once, answers children and merges blocks; function cards open the reader at their first line.
Run: node frontend/whiteboard/tests/functions-view.test.js
Changed by: Claude
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const F = require('../functions-view.js');
const { merge, label } = require('../arrows.js');

// Doc markup never reaches a card: reST ``code`` and roles, Markdown `code`, **bold** and links; dunder names stay.
assert.equal(F.plainText('Return the ``state``-th completion for ``text`` from HANDLERS.'), 'Return the state-th completion for text from HANDLERS.');
assert.equal(F.plainText('See :func:`~cli.app.main` and :class:`Foo`'), 'See main and Foo');
assert.equal(F.plainText('Uses `fetch` and **retries** ([docs](http://x))'), 'Uses fetch and retries (docs)');
assert.equal(F.plainText('Called from __init__ with *args'), 'Called from __init__ with *args');
assert.equal(F.plainText('-- Syntax colours ------------------------------'), 'Syntax colours');
assert.equal(F.plainText('a -- b'), 'a -- b');
assert.equal(F.summaryOf({ name: 'complete', lines: [1, 2], doc: 'Return the ``state``-th match. More text.' }, ['def complete(text, state):', '    pass']), 'Return the state-th match');
assert.equal(F.summaryOf({ name: 'f', lines: [2, 3] }, ['# Processing: Reads ``path`` once.', 'def f():', '    pass']), 'Reads path once.');

// A level zoomed into before its cards arrived is refitted when they come (only when that file is on screen).
assert.equal(F.refitOnReady('f1', { id: 'f1' }), true);
assert.equal(F.refitOnReady('f2', { id: 'f1' }), false);
assert.equal(F.refitOnReady(null, { id: 'f1' }), false);
assert.equal(F.refitOnReady('f1', null), false);

// Names become phrases.
assert.equal(F.phraseOf('buildLevel'), 'Build level');
assert.equal(F.phraseOf('load_file_text'), 'Load file text');
assert.equal(F.phraseOf('_private'), 'Private');
assert.equal(F.phraseOf('parseHTMLDoc'), 'Parse HTML doc');

// Summaries: Processing comment (Python, docblock, one-line JS), else doc, else name.
const py = ['# Input: x (int)', '# Output: int', '# Processing: Double a number.', '# Changed by: Claude', '# Date: 2026-12-22', 'def double(x):', '    return x * 2'];
assert.equal(F.summaryOf({ name: 'double', lines: [6, 7] }, py), 'Double a number.');
const decorated = ['# Processing: Cached lookup.', '@lru_cache', 'def find(x):', '    pass'];
assert.equal(F.summaryOf({ name: 'find', lines: [3, 4] }, decorated), 'Cached lookup.');
const js = ['/**', ' * Input: id', ' * Processing: Zoom into a card.', ' */', 'function flyInto(id) {'];
assert.equal(F.summaryOf({ name: 'flyInto', lines: [5, 9] }, js), 'Zoom into a card.');
const oneLine = ['  // Input: block (object)  Output: string  Processing: The path to open.  ', '  const pathToOpen = b => b'];
assert.equal(F.summaryOf({ name: 'pathToOpen', lines: [2, 2] }, oneLine), 'The path to open.');
const gap = ['# Processing: Belongs to something else.', 'x = 1', 'def lonely():', '    pass'];
assert.equal(F.summaryOf({ name: 'lonely', lines: [3, 4], doc: 'Stand alone. More words.' }, gap), 'Stand alone');
// No Processing line and no doc: a phrase from the first statement, else nothing; never the name echoed back.
assert.equal(F.summaryOf({ name: 'lonely', lines: [3, 4], doc: 'Input: nothing' }, gap), '');
assert.equal(F.summaryOf({ name: 'Orbit', kind: 'class', lines: [3, 4], doc: '// required if damping is on' }, null), 'required if damping is on', 'comment markers are dropped');
assert.equal(F.summaryOf({ name: 'ShoppingCart', kind: 'class', lines: [1, 2] }, null), '');
assert.equal(F.summaryOf({ name: 'read', lines: [1, 2], doc: 'Read.' }, null), '');
assert.equal(F.summaryOf({ name: 'getCachePath', lines: [1, 2], doc: 'Get cache path' }, null), '');
const reader = ['class Reader:', '    def read(self, n):', '        ', '        # pull bytes', '        return self._stream.read(n)',
  '    def close(self):', '        self.handle = None', '    def broken(self):', '        raise NotImplementedError("x")',
  '    def ok(self):', '        return True', '    def branch(self, x):', '        if x:', '            return 1', '    def items(self):', '        return list(self.data)'];
assert.equal(F.summaryOf({ name: 'read', lines: [2, 5] }, reader), 'Reads stream');
assert.equal(F.summaryOf({ name: 'close', lines: [6, 7] }, reader), 'Sets handle');
assert.equal(F.summaryOf({ name: 'broken', lines: [8, 9] }, reader), 'Raises NotImplementedError');
assert.equal(F.summaryOf({ name: 'ok', lines: [10, 11] }, reader), 'Returns True');
assert.equal(F.summaryOf({ name: 'branch', lines: [12, 14] }, reader), '');
assert.equal(F.summaryOf({ name: 'items', lines: [15, 16] }, reader), '');   // a bare list(x) names no object
assert.equal(F.summaryOf({ name: 'Reader', kind: 'class', lines: [1, 16] }, reader), '');
const jsBody = ['function putFileInCache(url, file) {', '  const cachePath = this.getCachePath(url, file);', '}',
  'const fetchIt = async (u) => { return await http.fetchJson(u) }', 'function write(data) {', '  return this.write(data)', '}'];
assert.equal(F.summaryOf({ name: 'putFileInCache', lines: [1, 3] }, jsBody), 'Gets cache path');
assert.equal(F.summaryOf({ name: 'fetchIt', lines: [4, 4] }, jsBody), 'Fetches json');
assert.equal(F.summaryOf({ name: 'write', lines: [5, 7] }, jsBody), '');   // "Writes" would only echo the name
assert.equal(F.echoesName('Get cache path', 'getCachePath'), true);
assert.equal(F.echoesName('Gets cache path', 'putFileInCache'), false);

// A reply becomes cards: top-level functions and a class holding its methods; calls are arrows with counts.
const reply = {
  file: 'shop/orders.py',
  text: py.join('\n'),
  items: [
    { name: 'double', kind: 'function', sig: 'def double(x)', lines: [6, 7] },
    { name: 'total', kind: 'function', sig: 'def total(items)', lines: [10, 12], doc: 'Sum the items.' },
    { name: 'Cart', kind: 'class', sig: 'class Cart', lines: [15, 30], members: [
      { name: 'add', kind: 'function', sig: 'def add(self, x)', lines: [17, 20] },
      { name: 'check', kind: 'function', sig: 'def check(self, x)', lines: [22, 30] }] },
  ],
  calls: [{ from: 'total', to: 'double', count: 2 }, { from: 'Cart.add', to: 'total', count: 1 },
    { from: 'Cart.check', to: 'total', count: 3 }, { from: 'Cart.add', to: 'Cart.check', count: 1 }, { from: 'ghost', to: 'total', count: 1 }],
};
const file = { id: 'file:shop/orders.py', kind: 'file', path: 'shop/orders.py' };
const level = F.buildLevel(reply, file);
const id = q => `fn:${file.id}:${q}`;
assert.deepEqual(level.kids.get(file.id), [id('Cart'), id('total'), id('double')], 'callers come before the functions they call');
assert.deepEqual(level.kids.get(id('Cart')), [id('Cart.add'), id('Cart.check')]);
const dbl = level.blocks[id('double')];
assert.equal(dbl.kind, 'function'); assert.equal(dbl.parent, file.id); assert.equal(dbl.meta.summary, 'Double a number.');
assert.ok(dbl.meta.virtual && dbl.meta.fnview); assert.deepEqual(dbl.meta.lines, [6, 7]); assert.equal(dbl.meta.file, 'shop/orders.py');
assert.equal(level.blocks[id('total')].meta.summary, 'Sum the items');
assert.equal(level.blocks[id('Cart')].kind, 'class'); assert.equal(level.blocks[id('Cart.add')].parent, id('Cart'));
assert.equal(level.arrows.length, 4, 'unknown callers are dropped');
assert.equal(level.arrows.find(a => a.source === id('total')).label, '2×');

// At the file level, both method calls to total climb to the Cart card and merge into one counted arrow.
const all = Object.assign({ [file.id]: file }, level.blocks), top = new Set(level.kids.get(file.id));
const merged = merge(level.arrows, x => all[x]?.parent ?? null, top);
const cart = merged.find(g => g.s === id('Cart') && g.t === id('total'));
assert.equal(cart.count, 2); assert.equal(label(cart), '2 calls');
assert.ok(!merged.some(g => g.s === g.t), 'calls inside the class are not drawn at the file level');

// Thirty functions are gathered into at most 12 cards, every function still reachable.
const many = { file: 'big.py', text: '', calls: [], items: Array.from({ length: 30 }, (_, i) => ({ name: `${['load', 'save', 'draw', 'test'][i % 4]}_${String.fromCharCode(97 + i % 26)}${i}`, kind: 'function', sig: '', lines: [i * 3 + 1, i * 3 + 2] })) };
const big = F.buildLevel(many, { id: 'f', path: 'big.py' });
const shown = big.kids.get('f');
assert.ok(shown.length <= 12, `${shown.length} cards at the file level`);
const leaves = new Set(), walk = ids => ids.forEach(x => (big.kids.has(x) ? walk(big.kids.get(x)) : leaves.add(x)));
walk(shown);
assert.equal(leaves.size, 30);
shown.filter(x => big.blocks[x].kind === 'group').forEach(g => big.kids.get(g).forEach(m => assert.equal(big.blocks[m].parent, g)));
// With no limit the level stays flat.
assert.equal(F.buildLevel(many, { id: 'f', path: 'big.py' }, { max: Infinity }).kids.get('f').length, 30);

// Callers first: layout.js layers when loaded, reading order among equals, cycles do not hang.
{
  const o = F.callerOrder(['a', 'b', 'c', 'd'], [['c', 'b'], ['b', 'a']]);
  assert.ok(o.indexOf('c') < o.indexOf('b') && o.indexOf('b') < o.indexOf('a'), o.join());
  const cyc = F.callerOrder(['x', 'y', 'z'], [['x', 'y'], ['y', 'x'], ['z', 'x']]);
  assert.equal(cyc.length, 3); assert.ok(cyc.indexOf('z') < cyc.indexOf('x'));
  assert.deepEqual(F.callerOrder(['p', 'q'], []), ['p', 'q']);
}

// levelOrder: callers first, no arrow pointing back and fewer crossings in rows of 4-6 than a file written bottom-up.
{
  const ids = ['clean', 'readNode', 'readGroup', 'parse', 'toBoard', 'ranks'];
  const edges = [['readNode', 'clean'], ['readGroup', 'readNode'], ['parse', 'readGroup'], ['toBoard', 'parse'], ['toBoard', 'ranks']];
  const o = F.levelOrder(ids, edges);
  for (const [a, b] of edges) assert.ok(o.indexOf(a) < o.indexOf(b), o.join());
  const total = order => [4, 5, 6].reduce((n, c) => n + F.gridCost(order, edges, c), 0);
  assert.ok(total(o) <= 3 && total(o) < total(ids), `${o.join()} costs ${total(o)}, reading order ${total(ids)}`);
  assert.equal(F.gridCost(['a', 'b', 'c'], [['a', 'b'], ['b', 'c']], 4), 0); assert.equal(F.gridCost(['c', 'b', 'a'], [['a', 'b'], ['b', 'c']], 4), 4, 'two arrows pointing back');
}

// Many entry points registered by one decorator become one "@x handlers" group; main stays loose.
{
  const items = [{ name: 'main', entry: 'run as a script', public: true }];
  for (let i = 0; i < 14; i++) items.push({ name: `_cmd${i}`, entry: 'registered by @command', public: false });
  items.push({ name: '_fmt', public: false });
  const calls = [0, 1, 2].map(i => ({ from: `_cmd${i}`, to: '_fmt', count: 1 }));
  const lv = F.buildLevel({ file: 'c.py', text: '', calls, items: items.map((it, i) => ({ kind: 'function', lines: [i + 1, i + 1], ...it })) }, { id: 'c', path: 'c.py' });
  const names = lv.kids.get('c').map(k => lv.blocks[k].name);
  assert.ok(names.includes('@command handlers') && names.includes('▶ main'), names.join());
  assert.ok(names.length <= 12);
}

// 300 exported names with no calls between them: every level still shows at most 12 cards, split into name ranges.
{
  const items = Array.from({ length: 300 }, (_, i) => ({ name: `Thing${String(i).padStart(3, '0')}`, kind: 'class', lines: [i + 1, i + 1], entry: 'exported', public: true }));
  const lv = F.buildLevel({ file: 'lib.js', text: '', calls: [], items }, { id: 'lib', path: 'lib.js' });
  assert.ok([...lv.kids.values()].every(k => k.length <= 12), 'no level over 12');
  const leaves = new Set(), walk = ids => ids.forEach(k => (lv.kids.has(k) && lv.blocks[k]?.kind === 'group' ? walk(lv.kids.get(k)) : leaves.add(k)));
  walk(lv.kids.get('lib')); assert.equal(leaves.size, 300);
  assert.ok(Object.values(lv.blocks).some(b => b.kind === 'group' && /^Thing\d+ – Thing\d+$/.test(b.name)), 'name ranges');
}

// Entry points: a ▶ before the name and the reason before the summary; entryLabel shortens the reason.
assert.equal(F.entryLabel('used by 2 other files'), 'Used by 2 files');
assert.equal(F.entryLabel('used by 1 other file'), 'Used by 1 file');
assert.equal(F.entryLabel('registered by @_command'), 'Registered by @_command');
{
  const lv = F.buildLevel({ file: 'm.py', text: py.join('\n'), calls: [], items: [
    { name: 'double', kind: 'function', lines: [6, 7], entry: 'used by 2 other files', used_by: 2, public: true },
    { name: '_helper', kind: 'function', lines: [8, 9], public: false },
    { name: 'main', kind: 'function', lines: [10, 11], entry: 'run as a script', public: true }] }, { id: 'm', path: 'm.py' });
  const b = lv.blocks['fn:m:double'];
  assert.equal(b.name, '▶ double'); assert.equal(b.meta.summary, 'Used by 2 files · Double a number.'); assert.equal(b.meta.usedBy, 2);
  assert.equal(lv.blocks['fn:m:main'].meta.summary, 'Entry point: run as a script');
  assert.equal(lv.blocks['fn:m:_helper'].name, '_helper'); assert.equal(lv.blocks['fn:m:_helper'].meta.public, false);
}

// A crowded level keeps its entry points loose and gathers the rest by who calls them.
{
  const items = [{ name: 'main', entry: 'run as a script', public: true }, { name: 'serve', entry: 'exported', public: true }];
  const calls = [];
  for (let i = 0; i < 8; i++) { items.push({ name: `_m${i}`, public: false }); calls.push({ from: 'main', to: `_m${i}`, count: 1 }) }
  for (let i = 0; i < 6; i++) { items.push({ name: `_s${i}`, public: false }); calls.push({ from: 'serve', to: `_s${i}`, count: 1 }) }
  for (let i = 0; i < 3; i++) { items.push({ name: `_both${i}`, public: false }); calls.push({ from: `_m${i}`, to: `_both${i}`, count: 1 }, { from: `_s${i}`, to: `_both${i}`, count: 1 }) }
  for (let i = 0; i < 5; i++) items.push({ name: `_lonely${i}`, public: false });
  const lv = F.buildLevel({ file: 'x.py', text: '', calls, items: items.map((it, i) => ({ kind: 'function', lines: [i * 2 + 1, i * 2 + 2], ...it })) }, { id: 'x', path: 'x.py' });
  const shown = lv.kids.get('x'), names = shown.map(k => lv.blocks[k].name);
  assert.ok(shown.length <= 12, names.join());
  assert.ok(names.includes('▶ main') && names.includes('▶ serve'), 'entry points stay loose');
  const all = new Set(), walk = ids => ids.forEach(k => (lv.kids.has(k) ? walk(lv.kids.get(k)) : all.add(k)));
  walk(shown); assert.equal(all.size, items.length, 'every function is still reachable');
  const groups = shown.filter(k => lv.blocks[k].kind === 'group').map(k => lv.blocks[k]);
  assert.ok(groups.some(g => g.name === 'Private helpers' && g.meta.count === 5), names.join());
  assert.ok(shown.indexOf('fn:x:main') < Math.min(...shown.filter(k => lv.blocks[k].kind === 'group').map(k => shown.indexOf(k))), 'callers before the groups they call');
  const helpers = groups.find(g => /^Helpers of (main|serve)$/.test(g.name));
  assert.ok(helpers && /only (main|serve) calls these/.test(helpers.meta.summary), names.join());
  // A class with many methods is gathered too, its public methods kept first.
  const methods = Array.from({ length: 20 }, (_, i) => ({ name: i < 4 ? `api${i}` : `_in${i}`, kind: 'function', lines: [i + 2, i + 2], public: i < 4 }));
  const cl = F.buildLevel({ file: 'c.js', text: '', calls: [], items: [{ name: 'Big', kind: 'class', lines: [1, 30], entry: 'exported', members: methods }, { name: 'helper', kind: 'function', lines: [31, 32] }] }, { id: 'c', path: 'c.js' });
  const inside = cl.kids.get('fn:c:Big'), inNames = inside.map(k => cl.blocks[k].name);
  assert.ok(inside.length <= 12, inNames.join()); assert.ok(['api0', 'api1', 'api2', 'api3'].every(n => inNames.includes(n)), inNames.join());
  assert.ok(inNames.includes('Private methods'), inNames.join());
}

// A file that is one class shows its methods at once (no level holding a single "N inside" card), gathered to 12
// like a class's own level, with the calls between them; calls to the class itself are dropped.
{
  const methods = Array.from({ length: 20 }, (_, i) => ({ name: i < 4 ? `api${i}` : `_in${i}`, kind: 'function', lines: [i + 2, i + 2], public: i < 4 }));
  const calls = [{ from: 'Solo.api0', to: 'Solo._in4', count: 2 }, { from: 'Solo.api1', to: 'Solo', count: 1 }];
  const lv = F.buildLevel({ file: 'Solo.java', text: '', calls, items: [{ name: 'Solo', kind: 'class', lines: [1, 30], members: methods }] }, { id: 's', path: 'Solo.java' });
  const shown = lv.kids.get('s'), names = shown.map(k => lv.blocks[k].name);
  assert.ok(shown.length > 1 && shown.length <= 12, names.join());
  assert.ok(!lv.blocks['fn:s:Solo'] && !lv.kids.has('fn:s:Solo'), 'the lone class card is gone');
  assert.ok(['api0', 'api1', 'api2', 'api3'].every(n => names.includes(n)) && names.includes('Private methods'), names.join());
  assert.equal(lv.blocks['fn:s:Solo.api0'].parent, 's');
  assert.deepEqual(lv.arrows.map(a => [a.source, a.target]), [['fn:s:Solo.api0', 'fn:s:Solo._in4']]);
  assert.deepEqual(F.codeTarget(lv.blocks['fn:s:Solo.api2']), { path: 'Solo.java', line: 4 });
  // One plain function (nothing inside) stays as it is.
  const one = F.buildLevel({ file: 'o.py', text: '', calls: [], items: [{ name: 'main', kind: 'function', lines: [1, 2] }] }, { id: 'o', path: 'o.py' });
  assert.deepEqual(one.kids.get('o'), ['fn:o:main']);
}

// Summaries fit a card: past 90 characters they end at the first sentence or a phrase boundary outside brackets.
assert.equal(F.oneLine('Short and sweet.'), 'Short and sweet.');
assert.equal(F.oneLine('Poll in the background until stopped; a failed update is reported live and watching goes on after it, always.'), 'Poll in the background until stopped');
assert.equal(F.oneLine('Project files a source file imports (Python, JavaScript, TypeScript and Go are read), with the names each import brings in.'), 'Project files a source file imports (Python, JavaScript, TypeScript and Go are read)', 'never cut inside brackets');
assert.equal(F.oneLine('Build the board: import the project from the code, then draw its main parts in one call and check them twice over.'), 'Build the board: import the project from the code', 'a dangling "then" and comma are dropped');
assert.equal(F.oneLine('Load the tasks already running. Then follow new task events every few seconds and redraw the cards that changed.'), 'Load the tasks already running');
assert.ok(F.oneLine('x'.repeat(40) + ' ' + 'y'.repeat(70)).endsWith('…'));
{
  const long = 'Clicks in the Tasks area and chip: go to a task\'s block or card, open the area, or dismiss a finished task card.';
  assert.equal(F.summaryOf({ name: 'onClick', lines: [2, 3] }, [`// Processing: ${long}`, 'function onClick(e) {', '}']), 'Clicks in the Tasks area and chip: go to a task\'s block or card, open the area');
}

// Objective-C selectors of several parts show their first part (a narrow card would cut them in the middle); an
// entry reason keeps its own casing ("exported to JavaScript as getAllAsync").
assert.equal(F.shownName('setCategoryWithId:actions:options:'), 'setCategoryWithId:…');
assert.equal(F.shownName('taskDidFinish:'), 'taskDidFinish:');
assert.equal(F.shownName('load_file'), 'load_file');
{
  const lv = F.buildLevel({ file: 'M.m', text: '', calls: [], items: [{ name: 'getAllWithResolver:reject:', kind: 'function', lines: [3, 9], entry: 'exported to JavaScript as getAllAsync' }, { name: 'init', kind: 'function', lines: [10, 12] }] }, { id: 'm', path: 'M.m' });
  const b = lv.blocks['fn:m:getAllWithResolver:reject:'];
  assert.equal(b.name, '▶ getAllWithResolver:…'); assert.equal(b.meta.fn, 'getAllWithResolver:reject:');
  assert.equal(b.meta.summary, 'Entry point: exported to JavaScript as getAllAsync');
}

// Undocumented Java, Kotlin, Objective-C and TypeScript bodies still say what they do from their first statement.
{
  const say = (src, name = 'f') => F.statementPhrase({ name, kind: 'function', lines: [1, src.length] }, src);
  assert.equal(say(['protected File uuidFile() {', '    return new File(mContext.getNoBackupFilesDir(), NAME);', '}']), 'Creates File');
  assert.equal(say(['public Bundle toBundle() {', '    Bundle result = new Bundle();', '}']), 'Creates Bundle');
  assert.equal(say(['- (void)stopObserving', '{', '  [self setIsBeingObserved:NO];', '}']), 'Sets is being observed');
  assert.equal(say(['- (void)setModuleRegistry:(EXModuleRegistry *)r', '{', '  _eventEmitter = [r getModuleImplementingProtocol:@protocol(X)];', '}']), 'Sets event emitter');
  assert.equal(say(['- (id)shadowView', '{', '  return [RNCSafeAreaShadowView new];', '}']), 'Creates RNCSafeAreaShadowView');
  assert.equal(say(['- (NSDateComponents *)components:(NSDictionary *)p', '{', '  NSString *name = [self readName:p];', '}']), 'Reads name');
  assert.equal(say(['- (void)request:(id)r', '{', '  EX_WEAKIFY(self);', '  [self requestPermissions:r];', '}']), 'Requests permissions');
  assert.equal(say(['function toast(text) {', '  if (!text) return;', '  showToast(text);', '}']), 'Shows toast');
  assert.equal(say(['def f(x):', '    if not x: return None', '    return load_rows(x)']), 'Loads rows');
  assert.equal(say(['public void setPriority(int p) {', '    mPriority = p;', '}']), 'Sets priority');
  assert.equal(say(['override fun onAttachedToWindow() {', '    super.onAttachedToWindow()', '    mProviderView = findProvider()', '}']), 'Finds provider', 'a field keeps its value\'s verb');
  assert.equal(say(['public Foo[] newArray(int size) {', '    return new Foo[size];', '}']), 'Creates Foo array');
  assert.equal(say(['override fun onPreDraw(): Boolean {', '    maybeUpdateInsets()', '}']), 'Updates insets');
  assert.equal(say(['- (NSDictionary *)serialize:(id)c', '{', '  NSMutableDictionary* out = [NSMutableDictionary dictionary];', '}']), 'Creates NSMutableDictionary');
  assert.equal(say(['- (void)go', '{', '  NSString *s = [self.class convertToken:t];', '}']), 'Converts token');
  assert.equal(say(['public int describeContents() {', '    return 0;', '}']), 'Returns 0');
  assert.equal(say(['def to_json(self):', '    return json.dumps(self.x)']), 'Dumps json');
  assert.equal(say(['function f(a) {', '  if (a > b) {', '    go()', '  }', '}']), '', 'a real branch is no summary');
  assert.equal(say(['function f() {', '  total = count + 1', '}']), '', 'a plain assignment is no summary');
}

// The reader opens a function at its first line; groups open nothing.
assert.deepEqual(F.codeTarget(level.blocks[id('Cart.check')]), { path: 'shop/orders.py', line: 22 });
assert.equal(F.codeTarget(file), null);

// The store: fetches once, says pending until ready, then answers children and merged blocks.
(async () => {
  let calls = 0, ready = 0;
  let readyArgs = null;
  const store = F.createStore({ fetch: async path => { calls++; assert.equal(path, 'shop/orders.py'); return reply }, onReady: (p, b) => { ready++; readyArgs = [p, b && b.id] } });
  assert.equal(store.pending({ id: 'n', kind: 'function' }), false, 'only files load');
  assert.equal(store.pending(file), true);
  assert.equal(store.pending(file), true);
  assert.equal(store.childrenOf(file), null);
  await new Promise(r => setTimeout(r, 10));
  assert.equal(calls, 1); assert.equal(ready, 1);
  assert.deepEqual(readyArgs, ['shop/orders.py', file.id], 'onReady names the file block, so the board can refit its level');
  assert.equal(store.pending(file), false);
  assert.equal(calls, 1, 'fresh results are not fetched again');
  assert.deepEqual(store.childrenOf(file).map(b => b.name), ['Cart', 'total', 'double']);
  const cartBlock = store.childrenOf(file)[0];
  assert.deepEqual(store.childrenOf(cartBlock).map(b => b.name), ['add', 'check']);
  assert.equal(store.childrenOf(store.childrenOf(cartBlock)[0]), null);
  assert.equal(store.childrenOf({ id: 'other', kind: 'file' }), null);
  const base = { [file.id]: file }, m1 = store.mergeInto(base);
  assert.ok(m1[id('Cart.add')] && m1[file.id]); assert.equal(store.mergeInto(base), m1, 'memoised');
  assert.equal(store.arrows().length, 4);
  // A failed fetch leaves the file showing its code.
  const failing = F.createStore({ fetch: async () => { throw new Error('down') } });
  failing.pending(file); await new Promise(r => setTimeout(r, 10));
  assert.equal(failing.pending(file), false); assert.equal(failing.childrenOf(file), null);
  assert.equal(failing.mergeInto(base), base);
  console.log('functions-view.js ok');
})().catch(e => { console.error(e); process.exit(1) });
