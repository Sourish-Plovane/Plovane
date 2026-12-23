/*
Input: nested-view.js loaded through module.exports, with a fake fetch
Output: exit code 0 and "nested-view.js ok" when every check passes (node:assert throws otherwise)
Processing: Only blocks with meta.nested.more open anything (others get null at once); each path is asked for and applied once,
  then only shown again; with the
  nested_ai_drawing setting off nothing is applied and later zooms make no calls; 404 turns the feature off; 400 and
  failed applies draw nothing; the badge says "Grouped by AI" only for a real model grouping, "Files" or "Functions" for those levels;
  the hover note counts the links a busy level did not draw.
Run: node frontend/whiteboard/tests/nested-view.test.js
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const { pathToOpen, badgeText, hiddenText, hiddenCount, createNested } = require('../nested-view.js');

const API = 'http://x/api/v1/whiteboard';
const level = (where, on = true, extra = {}) => ({ where, source: 'fallback', mode: 'folders', groups: [], stubs: [], edges: [], sketch: [], setting: { name: 'nested_ai_drawing', on }, ...extra });
const ok = result => ({ ok: true, status: 200, json: async () => ({ ok: true, data: { changes: {}, result } }) }); // as the server answers an op
const fail = (status, code) => ({ ok: false, status, json: async () => ({ ok: false, error: { code, message: 'no' } }) });

// Input: answer(url, init) -> response  Output: {calls, nested, applied, badges}  Processing: A hook wired to a fake fetch that records every call.
function harness(answer) {
  const calls = [], applied = [], badges = [], shown = [], skipped = [], busy = [];
  const nested = createNested({
    api: API, headers: () => ({ 'X-Plovane-Board': 'main' }),
    fetch: async (url, init) => { calls.push({ url, method: init.method || 'GET', body: init.body, headers: init.headers }); return answer(url, init); },
    onApplied: (reply, path) => applied.push(path), onBadge: text => badges.push(text),
    onShow: reply => shown.push(reply.where), onSkip: b => skipped.push(b.id),
    onBusy: path => busy.push(path),
  });
  return { calls, nested, applied, badges, shown, skipped, busy };
}
const block = (path, more = true) => ({ id: path, meta: { nested: { path, more, files: 3, by: 'folders' } } });

(async () => {
  // Which blocks open a level.
  assert.equal(pathToOpen(block('api')), 'api');
  assert.equal(pathToOpen(block('api', false)), null);
  assert.equal(pathToOpen({ id: 'x' }), null);
  assert.equal(pathToOpen(undefined), null);
  assert.equal(badgeText({ mode: 'ai', source: 'llm' }), 'Grouped by AI');
  assert.equal(badgeText({ mode: 'ai', source: 'repaired' }), 'Grouped by AI');
  assert.equal(badgeText({ mode: 'ai', source: 'fallback' }), 'Grouped by folder');
  assert.equal(badgeText({ mode: 'folders', source: 'fallback' }), 'Grouped by folder');
  assert.equal(badgeText({ mode: 'ai', source: 'files', kind: 'files' }), 'Files');           // a group opened to its files
  assert.equal(badgeText({ mode: 'folders', source: 'functions', kind: 'functions' }), 'Functions');
  assert.equal(badgeText({ mode: 'ai', source: 'llm', kind: 'groups' }), 'Grouped by AI');

  // Hover note for links a busy level did not draw as arrows.
  assert.equal(hiddenText({ path: 'a', more: true }), '');
  assert.equal(hiddenText(undefined), '');
  assert.equal(hiddenText({ hidden: { out: 2, out_count: 5, in: 1, in_count: 1, unit: 'imports' } }), 'Not drawn: 2 links out (5 imports), 1 link in (1 import)');
  assert.equal(hiddenText({ hidden: { out: 0, out_count: 0, in: 3, in_count: 4, unit: 'calls' } }), 'Not drawn: 3 links in (4 calls)');
  assert.equal(hiddenText({ hidden: { out: 0, in: 0 } }), '');
  assert.equal(hiddenCount({ hidden_edges: [{ from: 'a', to: 'b', count: 2 }] }), 1);
  assert.equal(hiddenCount({ edges: [] }), 0);
  assert.equal(hiddenCount(null), 0);

  // On: zoom then apply, once per path, with the badge.
  {
    const h = harness((url, init) => init.method === 'POST' ? ok(level(JSON.parse(init.body).where, true, { changes: ['added'] })) : ok(level(new URL(url).searchParams.get('where'))));
    const reply = await h.nested.open(block('api/routes'));
    assert.equal(reply.where, 'api/routes');
    assert.deepEqual(h.calls.map(c => c.method + ' ' + c.url), [`GET ${API}/diagram/nested/zoom?where=api%2Froutes`, `POST ${API}/diagram/nested/apply`]);
    assert.equal(JSON.parse(h.calls[1].body).where, 'api/routes');
    assert.equal(h.calls[0].headers['X-Plovane-Board'], 'main');
    assert.deepEqual(h.applied, ['api/routes']);
    assert.deepEqual(h.badges, ['Grouped by folder']);
    assert.deepEqual(h.shown, ['api/routes']);
    assert.deepEqual(h.busy, ['api/routes']);                         // "Opening ..." while it is drawn the first time
    assert.equal((await h.nested.open(block('api/routes'))).where, 'api/routes');  // cached: shown again, no more calls
    assert.equal(h.calls.length, 2);
    assert.deepEqual(h.applied, ['api/routes']);
    assert.deepEqual(h.shown, ['api/routes', 'api/routes']);
    assert.deepEqual(h.badges, ['Grouped by folder', 'Grouped by folder']); // the badge comes back on a second zoom
    await h.nested.open(block('web'));                               // another path is its own level
    assert.equal(h.calls.length, 4);
    assert.equal(h.nested.open(block('docs', false)), null);          // nothing more inside: null at once, the caller zooms as usual
    assert.equal(h.nested.open({ id: 'plain' }), null);
    assert.equal(h.nested.open(undefined), null);
    assert.equal(h.calls.length, 4);
  }

  // Two quick zooms into one path share one request.
  {
    const h = harness((url, init) => ok(level('a')));
    await Promise.all([h.nested.open(block('a')), h.nested.open(block('a'))]);
    assert.equal(h.calls.length, 2);
  }

  // AI grouping names the badge.
  {
    const h = harness(() => ok(level('a', true, { mode: 'ai', source: 'llm' })));
    await h.nested.open(block('a'));
    assert.deepEqual(h.badges, ['Grouped by AI']);
  }

  // Off: one cheap check, nothing applied, no badge, and no calls afterwards.
  {
    const h = harness(() => ok(level('a', false)));
    assert.equal(await h.nested.open(block('a')), null);
    assert.equal(h.calls.length, 1);
    assert.equal(h.calls[0].method, 'GET');
    assert.deepEqual(h.skipped, ['a']);                              // the zoom is handed back
    assert.deepEqual(h.busy, ['a', null]);                           // the busy hint is cleared
    assert.equal(h.nested.open(block('b')), null);                   // known off: null at once, no call
    assert.equal(h.calls.length, 1);
    assert.deepEqual(h.applied, []);
    assert.deepEqual(h.badges, []);
    assert.equal(h.nested.state().off, true);
  }

  // 404 (an older server): the feature turns off.
  {
    const h = harness(() => fail(404, 'NOT_FOUND'));
    assert.equal(await h.nested.open(block('a')), null);
    await h.nested.open(block('b'));
    assert.equal(h.calls.length, 1);
    assert.deepEqual(h.applied, []);
  }

  // 400 on zoom: nothing drawn for that path, not asked again, other paths still work.
  {
    const h = harness((url, init) => url.includes('where=bad') ? fail(400, 'INVALID_ARGS') : ok(level('good')));
    assert.equal(await h.nested.open(block('bad')), null);
    assert.equal(await h.nested.open(block('bad')), null);
    assert.equal(h.calls.length, 1);
    assert.deepEqual(h.skipped, ['bad', 'bad']);
    assert.ok(await h.nested.open(block('good')));
    assert.deepEqual(h.applied, ['good']);
  }

  // Apply refused (400) or the network is down: no badge, never throws.
  {
    const h = harness((url, init) => init.method === 'POST' ? fail(400, 'INVALID_ARGS') : ok(level('a')));
    assert.equal(await h.nested.open(block('a')), null);
    assert.deepEqual(h.badges, []);
    const down = harness(() => { throw new Error('offline'); });
    assert.equal(await down.nested.open(block('a')), null);
    const junk = harness(() => ({ ok: true, status: 200, json: async () => { throw new Error('not json'); } }));
    assert.equal(await junk.nested.open(block('a')), null);
  }

  console.log('nested-view.js ok');
})().catch(err => { console.error(err); process.exit(1); });
