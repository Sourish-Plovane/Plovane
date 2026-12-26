/*
Input: secret-box.js run in a node:vm context with a fake window (no whiteboard: only its pure parts are defined)
Output: exit code 0 and "secret-box.js ok" when every check passes (node:assert throws otherwise)
Processing: The masked key field never echoes (type password, no autocomplete/spellcheck), a paste keeps the key
  without stray spaces, Enter submits the value only to onSubmit, Esc cancels and empties it, its keys never reach the
  board's shortcuts; setup requests ("set up my agents", "/atlas connect Claude", a pasted sk- key) are recognised and
  ordinary prompts, work on the project's own keys and messages to an agent are not; the cards never contain the key; the setup card explains the agents in a scrolling body;
  remove shows "Removed" at once; the AI providers button gets a key icon instead of "A".
Run: node frontend/whiteboard/tests/secret-box.test.js
Changed by: Claude Code
Date: 2026-12-25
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

// In a dialog's field a name such as sk-learn-pipelines is not a key; every key in the text is found.
assert.deepEqual([...box.typedKeys(`use ${KEY} or sk-proj-MADEUP8madeup0123456789 now`)], [KEY, 'sk-proj-MADEUP8madeup0123456789']);
assert.equal(box.typedKeys('sk-learn-pipelines and src/sk-learn-pipelines.py').length, 0);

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
  'add my API key', 'replace the deepseek key', 'hook up DeepSeek', 'help me set up my agents', 'how do I connect my Claude account?',
  'add an OpenAI API key for my agents', 'connect Claude to Plovane', 'set up my agents with DeepSeek', 'add a deepseek key',
  'connect Claude and OpenAI', 'connect Claude, OpenAI and DeepSeek', 'set up Claude and Cursor', 'connect Claude, Cursor and Codex', 'connect claude and add a key', 'add my API key and set up my agents', 'set up my agents, please',
  'please add my API key, I have it here', 'Hi! I want to connect Claude.', 'can you connect Claude, then draw the login flow?',
  "my agents don't answer, connect Claude", 'I have a key now. Add my API key', 'connect claude so I can chat', 'remove my API key.',
  'connect Claude and tell me how it works', 'Where do I add my API key?', 'I need to change the API key']) {
  assert.ok(box.wantsSetup(text), `setup: ${text}`);
}
for (const text of ['connect the Claude API', 'set up the OpenAI API', 'set up my agents with my own key', 'change my api key to a new one', 'set up my first agent',
  'I want to connect my own Claude account', 'set up Claude Code', 'set up an agent for the backend', 'set up an agent for our billing service, please', 'replace my Claude key with a different one',
  'replace my key with a new one', 'change my old API key to a new one', 'use my own API key', 'I want to use my own Claude key', 'change my api key to another', 'enter a new key', 'set up two agents', 'set up an agent for the backend with my own key', 'set-up the OpenAI API',
  'connect the Claude API to my agents', 'please set up my own agent', 'can you set up a second agent?', 'connect Claude with an API key']) {
  assert.ok(box.wantsSetup(text), `setup: ${text}`);
}
for (const text of ['connect the Claude API to the checkout page', 'set up the OpenAI API client in the backend', 'set up an agent for the backend, a queue and a database', 'set up the first agent step in the flow',
  'set up the AI with a key vault', 'change the API key to a hash', 'set up Claude Code review for the repo', 'connect the agent for payments to the database', 'draw how to set up an agent for the backend',
  'set up an AI agent for customer support', 'set up an agent for order processing', 'use the API key from the config', 'use my key for the tests', 'add a new key to the config', 'enter a new key in the table', 'replace the key with a new one in the cache',
  'connect my own service to the backend', 'set up my first endpoint', 'replace the API key with a token']) {
  assert.equal(box.wantsSetup(text), null, `not setup: ${text}`);
}
for (const text of ['draw the payment flow', 'how does a request reach the database?', 'add a retry to payments',
  '/agent add bob', 'update the user models', 'connect the frontend to the backend', '/deepseek-2 set up my agents',
  'Add API key checks to the login route', 'connect the login page to the AI service', 'Update the README with the new API key',
  'add an API key to the config', 'remove the API key from the README', 'set up the AI pipeline',
  'Add an API key, a user table and a login page to the diagram', 'draw a job to remove the API keys.',
  'connect claude, the billing service and the db with arrows', 'add a new API key and a rotate endpoint to the auth service',
  'add API keys, users and sessions to the diagram', 'write a script to rotate the API keys', 'draw a page where people add an API key.',
  'draw two services: one to add API keys, one to list them', 'Connect Claude and the billing service', 'the nightly job should rotate the API keys.',
  'add a button to remove the API key, and a dialog that asks first']) {
  assert.equal(box.wantsSetup(text), null, `not setup: ${text}`);
}
// In an agent's own tab plain words go to that agent; /atlas and a pasted key are still for Atlas.
assert.equal(box.wantsSetup('set up my agents', true), null);
assert.ok(box.wantsSetup('/atlas set up my agents', true));
assert.equal(box.wantsSetup(`use ${KEY} for the tests`, true).key, KEY);
// A key is caught in a message to any agent and in any command, whichever tab is open; ordinary commands stay free.
for (const before of ['/helper ', '@helper my key is ', '/nobody ', '@nobody ', '/ask ', '/atlas ', '/note add "', '']) {
  for (const toAgent of [false, true]) assert.equal(box.wantsSetup(before + KEY, toAgent)?.key, KEY, `key after: ${before}`);
}
for (const text of ['/block add service desk-lamp-controller', '/agent add risk-checker-for-payments', '/open src/sk-1.py', '/helper use sk-learn',
  '/file create src/sk-learn-pipelines.py', '/open sk-learn-pipelines.py', '@helper look at src/sk-learn-pipelines, please']) {
  assert.equal(box.keyIn(text), '', `no key: ${text}`);
  assert.equal(box.wantsSetup(text), null, `goes through: ${text}`);
}
// A name made of words, with a number after one or a version, is not a key, in a prompt, a command or a field.
for (const name of ['sk-learn-pipelines-v2', 'sk-learn-helpers2', 'sk-learn-pipelines', 'sk-learn-3d-plots', 'sk-learn-2024-models', 'sk-Learn-Pipelines', 'sk-learn_py311-tools', 'sk-learn-k8s-tools', 'sk-learn-ML-tools', 'sk-learn-pipelines-V2', 'sk-learn-e2e-tests', 'sk-learn-recommendationsystem']) {
  for (const text of [name, `src/${name}.py`, `/block add service ${name}`, `/block rename api ${name}`, `Work on ${name} only.`]) {
    assert.equal(box.keyIn(text), '', `no key: ${text}`);
    assert.equal(box.typedKeys(text).length, 0, `no key in a field: ${text}`);
  }
}
for (const key of ['sk-MADEUP51madeup0123456789', 'sk-ant-api03-MADEUP1madeup0123456789abcd', 'sk-proj-MADEUP8madeup0123456789wxyz', 'sk-live-1234567890abcdef1234567890', 'sk-1234567890abcdef1234567890abcdef',
  'sk-0a1b2c3d4e5f60718293a4b5c6d7e8f9', 'sk-ant-made-up-key-1', 'sk-or-v1-0123456789abcdef0123456789abcdef', 'sk-abcdefghijklmnopqrstuv12', 'sk-svcacct-Made_Up-1', 'sk-abc123-def456-ghi789', 'sk-prod-1234-abcd-5678', 'sk-made-up-key-0001']) {
  assert.equal(box.keyIn(`use ${key} now`), key, `key: ${key}`);
  assert.deepEqual([...box.typedKeys(`use ${key} now`)], [key], `key in a field: ${key}`);
}
assert.equal(box.keyIn(`src/${KEY}.py`), KEY, 'a real key in a path is still a key');
assert.equal(box.keyIn(`/open src/sk-learn-pipelines.py ${KEY}`), KEY, 'and so is one after a file name');
assert.equal(box.keyIn('/helper sk-test-not-a-real-key.'), 'sk-test-not-a-real-key', 'and one at the end of a sentence');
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
// Without an answer from the server the providers can still be chosen, and nothing is said about their keys.
const unknown = box.cardHtml({ phase: 'choose', error: 'No answer', providers: [{ provider: 'openai', label: 'OpenAI' }] });
assert.match(unknown, /data-sb-provider="openai"/);
assert.doesNotMatch(unknown, /No key yet|Key saved/);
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
