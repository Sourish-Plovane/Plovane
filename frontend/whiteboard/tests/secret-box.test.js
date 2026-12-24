/*
Input: secret-box.js run in a node:vm context with a fake window (no whiteboard: only its pure parts are defined)
Output: exit code 0 and "secret-box.js ok" when every check passes (node:assert throws otherwise)
Processing: The masked key field never echoes (type password, no autocomplete/spellcheck), a paste keeps the key
  without stray spaces, Enter submits the value only to onSubmit, Esc cancels and empties it, its keys never reach the
  board's shortcuts; setup requests ("set up my agents", "/atlas connect Claude", a pasted sk- key) are recognised and
  ordinary prompts are not; the cards never contain the key; the setup card explains the agents in a scrolling body;
  remove shows "Removed" at once; the AI providers button gets a key icon instead of "A".
Run: node frontend/whiteboard/tests/secret-box.test.js
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'secret-box.js'), 'utf8');
const window = {};
vm.runInContext(SRC, vm.createContext({ window }));
const box = window.PlovaneSecretBox;
assert.ok(box, 'PlovaneSecretBox is defined without a page');

const KEY = 'sk-ant-api03-FAKEfakeFAKE1234567890abcdWXYZ';

// A field like an <input>: events, attributes and a value.
class FakeInput extends EventTarget {
  constructor() { super(); this.value = ''; this.type = 'text'; this.attrs = {}; }
  setAttribute(name, value) { this.attrs[name] = String(value); }
}
// An event like the browser's, with preventDefault / stopPropagation recorded.
function event(type, extra = {}) {
  const e = new Event(type, { cancelable: true });
  Object.assign(e, extra);
  e.stopped = false;
  const stop = e.stopPropagation.bind(e);
  e.stopPropagation = () => { e.stopped = true; stop(); };
  return e;
}

// No echo: a password field the browser will not remember, correct or spell-check.
const input = new FakeInput();
const calls = { submit: [], cancel: 0 };
const field = box.attachMaskedInput(input, { onSubmit: v => calls.submit.push(v), onCancel: () => calls.cancel++ });
assert.equal(input.type, 'password');
assert.equal(input.attrs.autocomplete, 'off');
assert.equal(input.attrs.spellcheck, 'false');
assert.equal(input.attrs.autocorrect, 'off');
assert.equal(input.spellcheck, false);

// Paste works, and a key copied with a trailing newline or spaces still fits.
const paste = event('paste', { clipboardData: { getData: kind => (kind === 'text' ? `  ${KEY}\n` : '') } });
input.dispatchEvent(paste);
assert.equal(input.value, KEY);
assert.equal(paste.defaultPrevented, true);
assert.equal(field.value(), KEY);

// Typing a letter never reaches the board's shortcuts (F would go full screen).
const letter = event('keydown', { key: 'f' });
input.dispatchEvent(letter);
assert.equal(letter.stopped, true);
assert.equal(letter.defaultPrevented, false, 'ordinary typing still types');

// Enter submits the value, once, to onSubmit only.
const enter = event('keydown', { key: 'Enter' });
input.dispatchEvent(enter);
assert.deepEqual(calls.submit, [KEY]);
assert.equal(enter.defaultPrevented, true);
assert.equal(enter.stopped, true);

// Enter on an empty field does nothing.
input.value = '   ';
input.dispatchEvent(event('keydown', { key: 'Enter' }));
assert.equal(calls.submit.length, 1);

// Esc cancels and empties the field.
input.value = KEY;
input.dispatchEvent(event('keydown', { key: 'Escape' }));
assert.equal(calls.cancel, 1);
assert.equal(input.value, '');
field.clear();
assert.equal(field.value(), '');

// Setup requests are recognised; ordinary prompts and commands are not.
for (const text of ['set up my agents', 'Setup my AI', 'connect Claude', '/atlas connect openai', 'please configure the providers',
  'add my API key', 'replace the deepseek key', 'hook up DeepSeek']) {
  assert.ok(box.wantsSetup(text), `setup: ${text}`);
}
for (const text of ['draw the payment flow', 'how does a request reach the database?', 'add a retry to payments',
  '/agent add bob', 'update the user models', 'connect the frontend to the backend', '/deepseek-2 set up my agents']) {
  assert.equal(box.wantsSetup(text), null, `not setup: ${text}`);
}
assert.equal(box.wantsSetup('connect Claude').provider, 'anthropic');
assert.equal(box.wantsSetup('set up my agents').provider, '');

// A pasted key is caught (and its provider guessed) but never becomes the message.
const pasted = box.wantsSetup(`here is my key ${KEY}`);
assert.equal(pasted.key, KEY);
assert.equal(pasted.provider, 'anthropic');
assert.equal(pasted.message, '');

// The cards never contain a key: they are drawn from state that has only the masked form.
const states = [
  { phase: 'choose', providers: [{ provider: 'anthropic', label: 'Claude', configured: true, masked: '…WXYZ' }, { provider: 'openai', label: 'OpenAI', configured: false, masked: '' }] },
  { phase: 'key', provider: 'anthropic', configured: true, masked: '…WXYZ', hint: 'Starts with sk-ant-.' },
  { phase: 'saved', provider: 'anthropic', masked: '…WXYZ', where: "your Mac's keychain" },
  { phase: 'confirm-test', provider: 'anthropic' },
];
for (const state of states) {
  const html = box.cardHtml(state);
  assert.ok(html.length > 50, state.phase);
  assert.ok(!html.includes(KEY), `no key in the ${state.phase} card`);
}
assert.match(box.cardHtml(states[1]), /data-sb-slot/);
assert.match(box.cardHtml(states[2]), /Key saved for Claude \(…WXYZ\)/);
// The connection test is never run from the saved card: it only opens a confirmation that says it is a real call.
assert.match(box.cardHtml(states[2]), /data-sb="test"/);
assert.doesNotMatch(box.cardHtml(states[2]), /data-sb="run-test"/);
assert.match(box.cardHtml(states[3]), /real request/);
// Text from the server is escaped.
assert.ok(!box.cardHtml({ phase: 'key', provider: 'openai', hint: '<img src=x onerror=1>' }).includes('<img'));


// The setup card carries how the agents work (escaped), in a body that scrolls between a fixed header and actions.
const about = [{ title: 'Atlas (me)', text: 'draws the whiteboard <b>x</b>' }, { title: 'Coding agents', text: 'write code' }];
const chooseHtml = box.cardHtml({ ...states[0], about });
assert.match(chooseHtml, /<details class="sb-about" open><summary>How your agents work<\/summary>/);
assert.match(chooseHtml, /<li><b>Atlas \(me\)<\/b> draws the whiteboard &lt;b&gt;x&lt;\/b&gt;<\/li>/);
// The provider choice sits below the scrolling explanation, so it stays in view.
assert.ok(chooseHtml.indexOf('<header>') < chooseHtml.indexOf('class="sb-body"'));
assert.ok(chooseHtml.indexOf('class="sb-body"') < chooseHtml.indexOf('class="sb-foot"'));
assert.ok(chooseHtml.indexOf('class="sb-foot"') < chooseHtml.indexOf('data-sb-provider="anthropic"'));
assert.ok(!chooseHtml.slice(chooseHtml.indexOf('class="sb-body"'), chooseHtml.indexOf('class="sb-foot"')).includes('data-sb-provider'));
for (const state of states.slice(1)) {
  const html = box.cardHtml(state);
  assert.ok(html.indexOf('<header>') < html.indexOf('class="sb-body"'), `${state.phase}: header, then the scrolling body`);
  assert.ok(html.indexOf('class="sb-body"') < html.indexOf('class="sb-actions"'), `${state.phase}: actions after the body`);
}

// Remove is optimistic: the card shows "Removed" (…last 4) at once and offers the empty key box; no key anywhere.
const removed = box.removedState({ phase: 'saved', provider: 'anthropic', masked: '…WXYZ', busy: true, error: 'old', result: { ok: true } });
assert.deepEqual({ phase: removed.phase, configured: removed.configured, removed: removed.removed, masked: removed.masked, busy: removed.busy, error: removed.error, result: removed.result },
  { phase: 'key', configured: false, removed: '…WXYZ', masked: '', busy: false, error: '', result: null });
const removedHtml = box.cardHtml(removed);
assert.match(removedHtml, /✓ Removed the Claude key \(…WXYZ\)/);
assert.match(removedHtml, /Claude key removed/);
assert.match(removedHtml, /data-sb-slot/);
assert.doesNotMatch(removedHtml, /data-sb="remove"/, 'nothing left to remove');
assert.match(removedHtml, /data-sb="close"/);

// The AI providers button gets a key icon instead of the letter "A", once; its action and classes stay.
assert.match(box.iconFor('key'), /^<svg [^>]*aria-hidden="true"/);
assert.equal(box.iconFor('providers'), box.iconFor('key'));
assert.equal(box.iconFor('nope'), '');
assert.equal(box.PROVIDERS_BUTTON_CLASS, 'sb-providers-btn');
const classes = new Set(['avatar']);
const button = { innerHTML: 'A', title: '', attrs: { 'data-action': 'account' },
  classList: { add: c => classes.add(c), contains: c => classes.has(c) },
  setAttribute(name, value) { this.attrs[name] = value; } };
assert.equal(box.decorateProvidersButton(button), true);
assert.equal(button.innerHTML, box.iconFor('key'));
assert.ok(classes.has('avatar') && classes.has('sb-providers-btn'));
assert.equal(button.attrs['aria-label'], 'AI providers and API keys');
assert.equal(button.attrs['data-action'], 'account');
assert.equal(box.decorateProvidersButton(button), false, 'a second call changes nothing');
assert.equal(box.decorateProvidersButton(null), false);

console.log('secret-box.js ok');
