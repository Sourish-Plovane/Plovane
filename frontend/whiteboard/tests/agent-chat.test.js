/*
Input: agent-chat.js, run in node:vm with the prompt panel of index.html in a small stand-in page (no browser, no layout)
Output: exit code 0 and "agent-chat.js ok" when every check passes (node:assert throws otherwise)
Processing: The column beside the chat: which chats and active agents it lists, in what order and state (chatRows); how
  tall the conversation is, folded, open and in a low window (chatHeight). Then the page itself: the old bar is gone, the
  column holds its buttons and the live status, a chat opens, switches and closes from it, ⌃ shows and hides the
  conversation and opens the panel from the one-line bar, Side moves only the conversation, a narrow panel is marked.
Run: node frontend/whiteboard/tests/agent-chat.test.js
Changed by: Claude Code
Date: 2026-12-26
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const dir = path.join(__dirname, '..');
const SRC = fs.readFileSync(path.join(dir, 'agent-chat.js'), 'utf8');
const HTML = fs.readFileSync(path.join(dir, 'index.html'), 'utf8');
const CSS = ['agent-chat.css', 'whiteboard.css'].map(f => fs.readFileSync(path.join(dir, f), 'utf8')).join('\n');

// --- what the column lists, and the conversation's height ---

const bare = {};
vm.runInContext(SRC, vm.createContext({ window: bare }));
const { rows, height } = bare.PlovaneChatPanel;
const plain = v => JSON.parse(JSON.stringify(v));
const keys = list => plain(list).map(r => r.key);

const on = { online: true, busy: false }, busy = { online: true, busy: true }, seen = { online: false, busy: false };
let list = rows({ tabs: [], agents: [] });
assert.deepEqual(keys(list.chats), ['all', 'whiteboard'], 'All and Atlas are always there');
assert.deepEqual(plain(list.active), [], 'no agents, none active');

const live = { ann: on, bob: seen, cat: busy, dan: on };
list = rows({ tabs: ['dan', 'bob'], agents: ['ann', 'bob', 'cat', 'dan', 'eve', 'fay'], live: n => live[n], running: n => n === 'fay' });
assert.deepEqual(keys(list.chats), ['all', 'whiteboard', 'dan', 'bob'], 'open chats keep the order they were opened in');
assert.deepEqual(keys(list.active), ['cat', 'fay', 'ann'], 'working agents first, then connected ones; idle agents and those with an open chat are left out');
assert.deepEqual(plain(list.active).map(r => r.working), [true, true, false]);
assert.deepEqual(plain(list.chats).map(r => r.online), [false, false, true, false], 'an open chat says whether its agent is connected');

list = rows({ tabs: [], agents: ['plovane'], live: () => busy });
assert.deepEqual(keys(list.active), [], 'the agent called plovane is Atlas, not a second line');
assert.equal(list.chats[1].working, true, 'and its work shows on the Atlas line');

const h = (o = {}) => height({ open: true, want: 230, free: 480, tall: 900, ...o });
assert.equal(h({ open: false }), 0, 'folded, it takes no height');
assert.equal(h(), 230, 'open, the height last chosen');
assert.equal(h({ want: 900 }), 480, 'never more than is free');
assert.equal(h({ want: 900, free: 800 }), 540, 'nor than 60% of the window');
assert.equal(h({ want: 10 }), 80, 'and never too little to read in');
assert.equal(h({ free: 79 }), 0, 'a window too low for it shows none');

// --- a stand-in page: elements, attributes, simple selectors, events ---

const VOID = /^(img|input|br|hr|link|meta)$/, decode = s => s.replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
class Target {
  constructor() { this.on = {}; }
  addEventListener(kind, f) { (this.on[kind] ||= []).push(f); }
  removeEventListener(kind, f) { this.on[kind] = (this.on[kind] || []).filter(g => g !== f); }
  dispatchEvent(e) { e.target ||= this; for (let n = this; n && !e.stopped; n = n.parentNode) for (const f of n.on?.[e.type] || []) { e.currentTarget = n; f(e); } return true; }
}
class Style { constructor() { this.v = {}; } setProperty(k, v) { this.v[k] = v; } removeProperty(k) { delete this.v[k]; } getPropertyValue(k) { return this.v[k] || ''; } }
class El extends Target {
  constructor(tag) { super(); Object.assign(this, { tag, attrs: {}, childNodes: [], parentNode: null, style: new Style(), value: '', offsetHeight: 0, offsetWidth: 0 }); }
  get children() { return this.childNodes.filter(n => n instanceof El); }
  get className() { return this.attrs.class || ''; } set className(v) { this.attrs.class = v; }
  get id() { return this.attrs.id || ''; }
  get hidden() { return 'hidden' in this.attrs; } set hidden(v) { if (v) this.attrs.hidden = ''; else delete this.attrs.hidden; }
  get classList() {
    const all = () => this.className.split(/\s+/).filter(Boolean), put = a => { this.className = a.join(' '); };
    return { contains: c => all().includes(c), add: c => put([...new Set([...all(), c])]), remove: c => put(all().filter(x => x !== c)), toggle(c, want = !all().includes(c)) { this[want ? 'add' : 'remove'](c); return want; } };
  }
  get dataset() { const name = k => 'data-' + k.replace(/[A-Z]/g, c => '-' + c.toLowerCase()); return new Proxy(this.attrs, { get: (a, k) => a[name(k)], set: (a, k, v) => { a[name(k)] = String(v); return true; } }); }
  setAttribute(k, v) { this.attrs[k] = String(v); } getAttribute(k) { return this.attrs[k] ?? null; }
  get title() { return this.attrs.title || ''; } set title(v) { this.attrs.title = v; }
  get textContent() { return this.childNodes.map(n => typeof n === 'string' ? n : n.textContent).join(''); } set textContent(v) { this.childNodes = [String(v)]; }
  get innerHTML() { return ''; } set innerHTML(v) { this.childNodes = []; if (this.tag === 'template') { this.content = new El('fragment'); this.content.append(...parse(v)); } else this.append(...parse(v)); }
  get firstElementChild() { return this.children[0] || null; }
  insertAdjacentHTML(where, v) { assert.equal(where, 'afterbegin'); const had = this.childNodes; this.childNodes = []; this.append(...parse(v)); this.childNodes.push(...had); }
  insertBefore(n, ref) { n.remove?.(); const at = ref ? this.childNodes.indexOf(ref) : this.childNodes.length; assert.ok(at >= 0, 'insertBefore: the reference is a child'); this.childNodes.splice(at, 0, n); if (n instanceof El) n.parentNode = this; return n; }
  append(...nodes) { nodes.forEach(n => this.insertBefore(n, null)); } prepend(n) { this.insertBefore(n, this.childNodes[0]); }
  remove() { if (this.parentNode) { this.parentNode.childNodes = this.parentNode.childNodes.filter(n => n !== this); this.parentNode = null; } }
  contains(n) { for (; n; n = n.parentNode) if (n === this) return true; return false; }
  matches(sel) { return sel.split(',').some(s => { const parts = s.trim().split(/\s+/); let n = this; if (!fits(n, parts.pop())) return false; while (parts.length) { const p = parts.pop(); do n = n.parentNode; while (n && !fits(n, p)); if (!n) return false; } return true; }); }
  closest(sel) { for (let n = this; n instanceof El; n = n.parentNode) if (n.matches(sel)) return n; return null; }
  querySelectorAll(sel) { return this.children.flatMap(c => [...(c.matches(sel) ? [c] : []), ...c.querySelectorAll(sel)]); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0, x: 0, y: 0 }; }
  setSelectionRange() {} setPointerCapture() {} blur() {}
  focus() { this.dispatchEvent({ type: 'focusin' }); }
  click() { this.dispatchEvent({ type: 'pointerdown' }); this.dispatchEvent({ type: 'click', detail: 1, stopPropagation() { this.stopped = true; }, preventDefault() {} }); }
}
// Input: n (El), s (string: one simple selector)  Output: boolean
function fits(n, s) {
  if (!(n instanceof El)) return false;
  s = s.replace(/:not\(([^)]*)\)/g, (_, inner) => fits(n, inner) ? '.\0none' : '');
  const bits = s.match(/[.#]?[\w\0-]+|\[[^\]]+\]/g) || [];
  assert.equal(bits.join(''), s, `the stand-in page knows the selector ${s}`);
  return bits.every(b => b[0] === '.' ? n.classList.contains(b.slice(1)) : b[0] === '#' ? n.id === b.slice(1)
    : b[0] === '[' ? (([, k, v]) => k in n.attrs && (v === undefined || n.attrs[k] === v))(b.match(/^\[([\w-]+)(?:="([^"]*)")?\]$/)) : n.tag === b);
}
// Input: html (string)  Output: (El | string)[]
function parse(html) {
  const top = new El('top'); let at = top;
  for (const [, close, tag, attrs, text] of html.replace(/<!--[\s\S]*?-->|<script>[\s\S]*?<\/script>/g, '').matchAll(/<(\/?)([a-z][\w-]*)((?:\s+[\w-]+(?:="[^"]*")?)*)\s*>|([^<]+)/g)) {
    if (text !== undefined) { if (text.trim()) at.append(decode(text)); continue; }
    if (close) { assert.equal(at.tag, tag, `</${tag}> closes <${at.tag}>`); at = at.parentNode; continue; }
    const el = new El(tag);
    for (const [, k, v = ''] of attrs.matchAll(/([\w-]+)(?:="([^"]*)")?/g)) el.attrs[k] = decode(v);
    at.append(el); if (!VOID.test(tag)) at = el;
  }
  assert.equal(at, top, 'every element is closed');
  const out = top.childNodes; out.forEach(n => { if (n instanceof El) n.parentNode = null; }); return out;
}

/**
 * Input: o ({wide, tall (numbers: the window's size), panel (number: the height the prompt's part was given), saved (object: what this browser kept), agents (object), live (object: name -> presence)})
 * Output: object: the page and what a test needs of it
 * Processing: Start agent-chat.js in a stand-in page made of index.html's prompt panel, with a board that has these agents.
 * Changed by: Claude Code
 * Date: 2026-12-26
 */
function start({ wide = 1440, tall = 900, panel = 190, saved = {}, agents = {}, live = {} } = {}) {
  const document = new El('document'), body = new El('body'), html = new El('html'); document.append(html); html.append(body); document.body = body; document.documentElement = html;
  body.append(...parse('<header class="topbar"></header><main class="workspace"><aside class="sidebar" id="sidebar"></aside><section class="canvas-area"></section></main><aside class="side-nav" id="side-nav"></aside>'));
  const from = HTML.indexOf('  <section class="prompt-dock"'), to = HTML.indexOf('  <!-- Shown while the prompt panel is closed');
  assert.ok(from > 0 && to > from, 'index.html has the prompt panel'); body.append(...parse(HTML.slice(from, to)));
  body.querySelector('.topbar').offsetHeight = 58; body.querySelector('#side-nav').offsetWidth = 240;
  html.style.setProperty('--prompt-height', '190px');
  document.createElement = tag => new El(tag);
  const store = { ...Object.fromEntries(Object.entries(saved).map(([k, v]) => [k, JSON.stringify(v)])) }, toasts = [], frames = [];
  const window = new Target();
  Object.assign(window, {
    PlovaneWhiteboard: { board: { board: { agents, blocks: {} } }, commands: [], providers: [], toast: t => toasts.push(t), request: () => new Promise(() => {}), refresh: () => Promise.resolve(), quoteArg: v => v, bottomPanel: { full: 190, height: panel } },
    PlovaneStudio: { hueOf: () => 1, initials: n => n[0].toUpperCase(), liveOf: n => live[n] || null, newAgent: () => toasts.push('new agent') },
  });
  const page = { document, body, html, window, store, toasts, live };
  const context = vm.createContext({
    window, document, console, HTMLElement: El,
    localStorage: { getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
    CustomEvent: class { constructor(type, o = {}) { this.type = type; this.detail = o.detail; } }, Event: class { constructor(type) { this.type = type; } },
    MutationObserver: class { observe() {} }, ResizeObserver: class { observe() {} },
    getComputedStyle: n => n.style, innerWidth: wide, innerHeight: tall, addEventListener: (k, f) => window.addEventListener(k, f), removeEventListener() {},
    setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {}, requestAnimationFrame: f => { frames.push(f); return 0; }, performance, AbortController,
  });
  vm.runInContext(SRC, context, { filename: 'agent-chat.js' });
  const $ = s => { const n = body.querySelector(s); assert.ok(n, `the page has ${s}`); return n; };
  return Object.assign(page, {
    $, all: s => body.querySelectorAll(s), draw: () => { while (frames.length) frames.shift()(); }, chatH: () => html.style.getPropertyValue('--chat-h'), chatW: () => html.style.getPropertyValue('--chat-w'),
    names: s => body.querySelectorAll(s).map(n => n.querySelector('b').textContent), slim: () => body.classList.contains('dock-slim'), shows: () => $('.dc-toggle').getAttribute('aria-expanded') === 'true',
  });
}

// --- the page ---

// One bar: the old one and the list beside the conversation are gone, and nothing styles them any more.
for (const gone of ['dc-bar', 'dc-tabs', 'dc-roster', 'dc-body', 'dock-wake', 'prompt-top']) assert.ok(!new RegExp(`${gone}\\b`).test(SRC + HTML + CSS), `nothing is left of .${gone}`);

const agents = { ann: { name: 'ann', provider: 'anthropic', connection: 'api' }, bob: { name: 'bob' }, cat: { name: 'cat' } };
const p = start({ agents, live: { ann: on, cat: busy } });
const dock = p.$('.prompt-dock'), column = p.$('.dc-controls'), chat = p.$('.dock-chat');
for (const s of ['[data-dc="autopilot"]', '[data-dc="clear"]', '[data-dc="place"]', '[data-dc="toggle"]', '[data-dc="add-tab"]', '.dc-grip', '.dc-chats', '.dc-agents', '#live-status', '#token-count', '#change-count', '[data-action="history"]', '.dock-pin']) assert.ok(column.querySelector(s), `the column has ${s}`);
assert.equal(column.parentNode, dock, 'the column is part of the bottom panel');
assert.ok(!chat.querySelector('[data-dc="toggle"]') && chat.querySelector('.dc-log') && chat.querySelector('.dc-head'), 'the conversation holds only its heading and messages');
assert.equal(p.$('.chat-hint').textContent, '^ shows or hides the conversation');
assert.ok(dock.querySelector('.prompt-footer').contains(p.$('.chat-hint')), 'the hint is in the line under the box');
assert.deepEqual(p.names('.dc-tab'), ['All', 'Atlas']);
assert.deepEqual(p.names('.dc-member'), ['cat', 'ann'], 'active agents, the working one first; bob is idle');
assert.deepEqual(p.all('.dc-member small').map(n => n.textContent), ['Working…', 'Claude'], 'each with its state');
assert.equal(p.chatH(), '0px', 'folded, the conversation takes no height');

// In the one-line bar a press on the column does its work without opening the panel under the pointer.
assert.ok(p.slim(), 'the panel starts as one line');
p.$('.dc-autopilot').click(); assert.ok(p.slim() && p.$('.dc-autopilot').classList.contains('on'), 'Autopilot turns on from the bar'); p.$('.dc-autopilot').click();
assert.ok(!p.shows(), '⌃ says the conversation is hidden'); p.$('.dc-toggle').click();
assert.ok(p.slim() && p.shows() && chat.classList.contains('side') && p.$('.workspace').contains(chat) && p.chatW() === '380px', '⌃ shows it beside the board: the bar has no room for it');
p.$('#prompt-input').focus(); assert.ok(!p.slim() && p.shows() && p.chatH() === '230px' && dock.classList.contains('talking') && chat.parentNode === dock, 'open, the panel has the conversation in it');
assert.equal(dock.children.indexOf(p.$('.prompt-box')), dock.children.indexOf(chat) + 1, 'the conversation is right above the prompt box');
p.$('.dc-toggle').click(); assert.ok(!p.slim() && !p.shows() && p.chatH() === '0px' && chat.classList.contains('collapsed'), 'and again hides the conversation only');
assert.equal(p.store['plovane-chat-open'], 'false', 'which is remembered');

// Chats open, switch and close from the column.
p.$('.dc-member[data-agent="ann"]').click();
assert.deepEqual([p.names('.dc-tab'), p.names('.dc-member')], [['All', 'Atlas', 'ann'], ['cat']], 'an active agent moves up to the chats when its chat opens');
assert.ok(p.$('.dc-tab[data-tab="ann"]').classList.contains('active') && p.shows(), 'its conversation shows');
p.$('.dc-tab[data-tab="whiteboard"]').click(); assert.equal(p.$('.dc-tab.active').getAttribute('data-tab'), 'whiteboard');
p.$('.dc-add').click(); const menu = p.$('.dc-menu'); assert.deepEqual(menu.querySelectorAll('[data-open]').map(n => n.dataset.open), ['bob', 'cat'], '＋ offers the agents without an open chat, idle ones too');
menu.querySelector('[data-open="bob"]').click(); assert.deepEqual(p.names('.dc-tab'), ['All', 'Atlas', 'ann', 'bob']); assert.ok(menu.hidden);
p.$('[data-dc-close="ann"]').click(); assert.deepEqual([p.names('.dc-tab'), p.names('.dc-member')], [['All', 'Atlas', 'bob'], ['cat', 'ann']], '× closes a chat; the agent is still active');
p.$('[data-dc-close="bob"]').click(); assert.equal(p.$('.dc-tab.active').getAttribute('data-tab'), 'all', 'closing the open chat goes back to All');

// Presence changes redraw the lists.
delete p.live.cat; p.live.bob = on; p.document.dispatchEvent({ type: 'plovane:presence' }); p.draw(); assert.deepEqual(p.names('.dc-member'), ['ann', 'bob'], 'an agent that went away leaves the list, one that came online joins it');
for (const n of Object.keys(p.live)) delete p.live[n]; p.document.dispatchEvent({ type: 'plovane:presence' }); p.draw(); assert.match(p.$('.dc-agents').textContent, /No agent is active right now/);

// Side moves the conversation; the column stays.
p.$('[data-dc="place"]').click();
assert.ok(p.$('.workspace').contains(chat) && column.parentNode === dock && chat.classList.contains('side'), 'Side moves only the conversation');
assert.deepEqual([p.chatH(), p.chatW(), dock.classList.contains('talking')], ['0px', '380px', false]);
p.$('.dc-toggle').click(); assert.deepEqual([p.chatW(), p.shows()], ['0px', false], '⌃ hides it there too'); p.$('.dc-toggle').click(); assert.deepEqual([p.chatW(), p.shows()], ['380px', true]);
assert.match(p.$('[data-dc="place"]').textContent, /Bottom/); p.$('[data-dc="place"]').click(); assert.equal(chat.parentNode, dock, 'and Bottom brings it back');
assert.equal(dock.children.indexOf(p.$('.prompt-box')), dock.children.indexOf(chat) + 1);

// A window too low for the conversation in the panel has it beside the board. With no room there either it says so instead of doing nothing.
const beside = start({ tall: 480 }); beside.$('#prompt-input').focus(); beside.$('.dc-toggle').click();
assert.ok(beside.chatH() === '0px' && beside.chatW() === '380px' && beside.shows() && beside.$('.dock-chat').classList.contains('side') && !beside.toasts.length, 'a low window shows it at the side');
const low = start({ tall: 480, wide: 700 }); low.$('#prompt-input').focus(); low.$('.dc-toggle').click();
assert.ok(low.chatH() === '0px' && !low.shows() && /too low/.test(low.toasts.at(-1)), 'a low window says why nothing shows');

// The column becomes a row when the panel is narrow, the side nav counted.
for (const [wide, narrow] of [[1440, false], [1000, false], [999, true], [400, true]]) assert.equal(start({ wide }).body.classList.contains('chat-narrow'), narrow, `${wide} px wide`);

// What was open last time is open again.
const again = start({ agents, saved: { 'plovane-chat-tabs': ['bob'], 'plovane-chat-active': 'bob', 'plovane-chat-open': true, 'plovane-chat-height': 300 } });
again.$('#prompt-input').focus(); assert.deepEqual([again.names('.dc-tab'), again.$('.dc-tab.active').getAttribute('data-tab'), again.chatH()], [['All', 'Atlas', 'bob'], 'bob', '300px']);


// Where it is: in the panel while that has room for it, else beside the board.
const { place } = p.window.PlovaneChatPanel;
for (const [chosen, side, besides, below, want] of [['bottom', 'right', true, true, 'bottom'], ['bottom', 'right', true, false, 'right'], ['bottom', 'left', true, false, 'left'], ['left', 'left', true, true, 'left'], ['right', 'right', false, true, 'bottom'], ['bottom', 'right', false, false, 'bottom']]) assert.equal(place({ chosen, side, beside: besides, below }), want);
const placeOf = o => start({ agents, ...o, saved: { 'plovane-dock-mode': 'full', 'plovane-chat-open': true, ...o.saved } }).$('.dock-chat').dataset.place;
assert.equal(placeOf({}), 'bottom'); assert.equal(placeOf({ saved: { 'plovane-dock-mode': 'auto' } }), 'right', 'the one-line bar has no room for it');
assert.equal(placeOf({ saved: { 'plovane-chat-place': 'left' } }), 'left', 'where it stood is kept'); assert.equal(placeOf({ panel: 269, saved: { 'plovane-chat-place': 'left' } }), 'left');
assert.equal(placeOf({ panel: 270, saved: { 'plovane-chat-place': 'left' } }), 'bottom', 'a panel left tall enough gets it'); assert.equal(placeOf({ wide: 790, saved: { 'plovane-chat-place': 'right' } }), 'bottom', 'a narrow window has no room beside the board');

console.log('agent-chat.js ok');
