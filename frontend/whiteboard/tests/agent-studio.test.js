/*
Input: agent-studio.js run in a node:vm context with a fake window (no whiteboard: only its presence poller is defined)
Output: exit code 0 and "agent-studio.js ok" when every check passes (node:assert throws otherwise)
Processing: The agents' presence poll asks once at a time, every 4 s; leaving or reloading the page (pagehide ->
  stop) cancels the request in flight through its AbortSignal and schedules no new one, so the page's last poll ends
  as a deliberate cancel (the "aborted agents/presence request" seen on reload) instead of a call cut off by the
  browser; a cancelled or failed poll keeps the last answer and shows nothing; start again (pageshow from the
  back/forward cache) polls again, and an answer to a stopped run is dropped.
Run: node frontend/whiteboard/tests/agent-studio.test.js
Changed by: Claude
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'agent-studio.js'), 'utf8');
const window = {};
vm.runInContext(SRC, vm.createContext({ window, AbortController }));
const poller = window.PlovaneStudioPoller;
assert.equal(typeof poller, 'function');

// Fake timers: the pending callback and its delay; run() fires it.
function fakeTimers() {
  const t = { pending: null, delay: null, cleared: 0 };
  t.setTimeout = (fn, ms) => { t.pending = fn; t.delay = ms; return 1; };
  t.clearTimeout = () => { t.pending = null; t.cleared++; };
  t.run = () => { const f = t.pending; t.pending = null; return f && f(); };
  return t;
}
// A request that waits until answered or aborted, as fetch does.
function fakeServer() {
  const s = { calls: [], answer(d) { s.calls.at(-1).resolve(d); }, fail() { s.calls.at(-1).reject(new Error('offline')); } };
  s.get = signal => new Promise((resolve, reject) => {
    const call = { signal, resolve, reject, aborted: false };
    if (signal) signal.addEventListener('abort', () => { call.aborted = true; reject(new Error('aborted')); });
    s.calls.push(call);
  });
  return s;
}
const flush = () => new Promise(r => setImmediate(r));

(async () => {
  // Polls once at a time, every 4 s, and hands each answer on.
  {
    const T = fakeTimers(), S = fakeServer(), seen = [];
    const p = poller({ get: S.get, onData: d => seen.push(d), timers: T });
    p.start();
    assert.equal(S.calls.length, 1, 'start asks at once');
    assert.ok(S.calls[0].signal, 'each request carries an AbortSignal');
    assert.equal(T.pending, null, 'no next poll while one is out');
    S.answer({ n: 1 }); await flush();
    assert.deepEqual(seen, [{ n: 1 }]);
    assert.equal(T.delay, 4000);
    T.run(); assert.equal(S.calls.length, 2, 'next poll after 4 s');
    S.fail(); await flush();
    assert.deepEqual(seen, [{ n: 1 }], 'a failed poll keeps the last answer, shows nothing');
    assert.ok(T.pending, 'and polls again later');
    p.stop();
  }
  // Leaving the page mid-request (pagehide): the request in flight is cancelled by the page and nothing new starts.
  {
    const T = fakeTimers(), S = fakeServer(), seen = [];
    const p = poller({ get: S.get, onData: d => seen.push(d), timers: T });
    p.start();
    p.stop();
    assert.equal(S.calls[0].aborted, true, 'the poll in flight is aborted by the page');
    await flush();
    assert.equal(T.pending, null, 'no poll scheduled after leaving');
    assert.equal(S.calls.length, 1, 'no new request');
    assert.deepEqual(seen, []);
    assert.equal(p.running(), false);
  }
  // Stopped between polls: the timer is cleared, nothing is aborted.
  {
    const T = fakeTimers(), S = fakeServer();
    const p = poller({ get: S.get, onData: () => {}, timers: T });
    p.start(); S.answer({}); await flush();
    assert.ok(T.pending);
    p.stop();
    assert.equal(T.pending, null); assert.equal(T.cleared, 1); assert.equal(S.calls[0].aborted, false);
  }
  // Back from the back/forward cache (pageshow persisted -> start): polls again, one run only; an answer to the
  // stopped run never reaches the page.
  {
    const T = fakeTimers(), seen = [], calls = [];
    const get = signal => new Promise(resolve => calls.push({ resolve, signal })); // ignores abort: a late answer
    const p = poller({ get, onData: d => seen.push(d), timers: T });
    p.start(); p.stop(); p.start();
    assert.equal(calls.length, 2);
    calls[0].resolve('stale'); calls[1].resolve('fresh'); await flush();
    assert.deepEqual(seen, ['fresh'], 'the stopped run\'s answer is dropped');
    assert.ok(T.pending, 'one poll scheduled'); T.run(); assert.equal(calls.length, 3);
    p.start(); assert.equal(calls.length, 3, 'start while running does not double the poll');
  }
  // A hidden tab skips asking but keeps the schedule.
  {
    const T = fakeTimers(), S = fakeServer();
    const p = poller({ get: S.get, onData: () => {}, hidden: () => true, timers: T });
    p.start(); await flush();
    assert.equal(S.calls.length, 0); assert.ok(T.pending);
    p.stop();
  }
  console.log('agent-studio.js ok');
})().catch(e => { console.error(e); process.exit(1); });
