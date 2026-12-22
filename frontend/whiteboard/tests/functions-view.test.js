/*
Input: functions-view.js (and grouping.js) loaded through module.exports
Output: exit code 0 and "functions-view.js ok" when every check passes (node:assert throws otherwise)
Processing: Summaries (doc markup such as ``x`` and :func:`x` taken out) come from the Processing comment line, else the doc's first sentence, else the first
  statement's verb-object phrase, else nothing (never the name echoed); a reply
  becomes function and class cards (methods inside their class) with one calls arrow per pair; arrows.js merges
  method calls into one counted arrow at the class; a file with 30 functions is gathered into at most 12 cards; the
  store fetches once, answers children and merges blocks; function cards open the reader at their first line.
Run: node frontend/whiteboard/tests/functions-view.test.js
Changed by: Claude
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const F = require('../functions-view.js');
const { group } = require('../grouping.js');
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
const level = F.buildLevel(reply, file, { group });
const id = q => `fn:${file.id}:${q}`;
assert.deepEqual(level.kids.get(file.id), [id('double'), id('total'), id('Cart')]);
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
const big = F.buildLevel(many, { id: 'f', path: 'big.py' }, { group });
const shown = big.kids.get('f');
assert.ok(shown.length <= 12, `${shown.length} cards at the file level`);
const leaves = new Set(), walk = ids => ids.forEach(x => (big.kids.has(x) ? walk(big.kids.get(x)) : leaves.add(x)));
walk(shown);
assert.equal(leaves.size, 30);
shown.filter(x => big.blocks[x].kind === 'group').forEach(g => big.kids.get(g).forEach(m => assert.equal(big.blocks[m].parent, g)));
// Without a group function the level stays flat.
assert.equal(F.buildLevel(many, { id: 'f', path: 'big.py' }).kids.get('f').length, 30);

// The reader opens a function at its first line; groups open nothing.
assert.deepEqual(F.codeTarget(level.blocks[id('Cart.check')]), { path: 'shop/orders.py', line: 22 });
assert.equal(F.codeTarget(file), null);

// The store: fetches once, says pending until ready, then answers children and merged blocks.
(async () => {
  let calls = 0, ready = 0;
  let readyArgs = null;
  const store = F.createStore({ fetch: async path => { calls++; assert.equal(path, 'shop/orders.py'); return reply }, group, onReady: (p, b) => { ready++; readyArgs = [p, b && b.id] } });
  assert.equal(store.pending({ id: 'n', kind: 'function' }), false, 'only files load');
  assert.equal(store.pending(file), true);
  assert.equal(store.pending(file), true);
  assert.equal(store.childrenOf(file), null);
  await new Promise(r => setTimeout(r, 10));
  assert.equal(calls, 1); assert.equal(ready, 1);
  assert.deepEqual(readyArgs, ['shop/orders.py', file.id], 'onReady names the file block, so the board can refit its level');
  assert.equal(store.pending(file), false);
  assert.equal(calls, 1, 'fresh results are not fetched again');
  assert.deepEqual(store.childrenOf(file).map(b => b.name), ['double', 'total', 'Cart']);
  const cartBlock = store.childrenOf(file)[2];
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
