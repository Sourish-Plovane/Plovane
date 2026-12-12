/*
Input: Chat prompts, the AIs they are addressed to, and server updates
Output: Readable conversations with one or more whiteboard agents, and refreshed project state
Processing: Sends each prompt to every addressed agent, polls their replies, renders them as Markdown
Changed by: Claude Code
Date: 2026-12-02
*/

/* Chat with whiteboard agents from the prompt panel.
 *
 * "To" chips in the prompt panel's header say who a plain-English prompt goes to. With no chip,
 * prompts go to the Plovane planner (the panel's original behaviour). Add AIs with "+ Add AI", or
 * drag one in: an agent bubble from the canvas, a card from the side bar's Agents tab, or a chip
 * from the top bar. A prompt goes to every addressed AI at once; each keeps its own conversation,
 * shown as a tab above the panel. Slash commands still run directly, whoever is addressed.
 *
 * Replies render as Markdown (markdown.js): headings, lists, tables and code blocks with a copy
 * button. The steps an agent ran fold into one line you can open.
 *
 * Server side: backend/whiteboard/agent_chat.py. Loaded after whiteboard.js (request, refresh,
 * runCommand, toast) and agent-studio.js (whose bubbles announce drops on the panel).
 */
(() => {
  const wb = window.PlovaneWhiteboard;
  if (!wb) return;
  const $ = (s, r = document) => r.querySelector(s);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const markdown = text => window.PlovaneMarkdown ? window.PlovaneMarkdown.render(text) : `<p>${esc(text).replace(/\n/g, '<br>')}</p>`;
  const input = $('#prompt-input');
  const dock = $('.prompt-dock');
  const title = $('.prompt-title');
  if (!input || !dock || !title) return;
  const plannerPlaceholder = input.placeholder;

  const PROVIDERS = { anthropic: 'Claude', deepseek: 'DeepSeek', openai: 'OpenAI' };
  // Same colours and initials as the agent bubbles on the canvas (agent-studio.js), so an AI looks alike everywhere.
  const HUES = [262, 200, 152, 28, 330, 12, 182, 290];
  const hueOf = name => HUES[[...name].reduce((n, c) => n + c.charCodeAt(0), 0) % HUES.length];
  const initials = name => name.replace(/[-_]+/g, ' ').trim().split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase() || '✦';
  const avatar = name => `<i class="chat-avatar" style="--hue:${hueOf(name)}" aria-hidden="true">${esc(initials(name))}</i>`;
  const listText = names => names.length <= 2 ? names.join(' and ') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;

  const state = {
    to: [],          // agents the next prompt goes to; empty means the Plovane planner
    view: '',        // agent whose conversation is on screen
    closed: false,   // the person hid the conversations
    threads: {},     // agent name -> conversation as last polled
    openSteps: new Set(), // "agent:event id" of step groups the person opened
    drawn: '',       // what the log last showed, so polling does not redraw (and drop a text selection) for nothing
  };
  const thread = name => state.threads[name] || (state.threads[name] = {
    next: 0, running: false, timer: null, events: [], provider: '', model: '', configured: true, grants: null, unread: false, seq: 0,
  });
  const store = {
    get() {
      try {
        const saved = JSON.parse(localStorage.getItem('plovane-chat-to') || 'null');
        if (Array.isArray(saved)) return saved.filter(n => typeof n === 'string');
        const old = localStorage.getItem('plovane-chat-agent'); // the single-agent picker this replaced
        return old ? [old] : [];
      } catch (_) { return []; }
    },
    set(list) { try { localStorage.setItem('plovane-chat-to', JSON.stringify(list)); } catch (_) { /* per-viewer convenience only */ } },
  };

  const board = () => { const d = wb.board || {}; return d.board || d; };
  const agentNames = () => Object.keys(board().agents || {}).sort();

  // Input: name (string), long (boolean)
  // Output: string
  // Processing: Which AI answers for an agent, as far as this page knows.
  function viaOf(name, long = false) {
    const t = state.threads[name], record = (board().agents || {})[name] || {};
    const provider = t?.provider || (record.connection === 'api' ? record.provider : '');
    if (!provider) return long ? 'The whiteboard\'s default AI' : 'default AI';
    const label = PROVIDERS[provider] || provider;
    if (t && !t.configured) return long ? `${label}: no API key yet` : `${label} · no key`;
    return long && t?.model ? `${label} · ${t.model}` : label;
  }

  // -- "To" chips in the prompt panel's header --------------------------------------------------
  const bar = document.createElement('div');
  bar.className = 'chat-to';
  bar.setAttribute('role', 'group');
  bar.setAttribute('aria-label', 'Who your prompt goes to');
  title.append(bar);

  function renderBar() {
    const chips = state.to.length
      ? state.to.map(n => {
        const missing = state.threads[n] && !state.threads[n].configured;
        return `<span class="to-chip${state.view === n && !state.closed ? ' viewing' : ''}${missing ? ' to-missing' : ''}" style="--hue:${hueOf(n)}" data-to-view="${esc(n)}" title="${esc(n)} · ${esc(viaOf(n, true))}">${avatar(n)}<b>${esc(n)}</b><small>${esc(viaOf(n))}</small><button type="button" data-to-remove="${esc(n)}" aria-label="Stop writing to ${esc(n)}" title="Stop writing to ${esc(n)}">×</button></span>`;
      }).join('')
      : '<span class="to-chip to-planner" title="Plain-English prompts go to the Plovane planner, which proposes board changes for you to approve. Add an AI to talk to it instead."><i class="chat-avatar" aria-hidden="true">✦</i><b>Plovane planner</b></span>';
    const html = `<span class="to-label">To</span>${chips}<button type="button" class="to-add" data-to="menu" aria-haspopup="menu" title="Choose which AIs your prompt goes to">＋ Add AI</button><span class="to-hint">or drag an AI here</span>`;
    if (bar.innerHTML !== html) bar.innerHTML = html;
    dock.classList.toggle('chatting', state.to.length > 0);
    input.placeholder = state.to.length ? `Message ${listText(state.to)}…  (type / for commands)` : plannerPlaceholder;
  }

  // Input: name (string)
  // Output: void
  // Processing: Add an AI to who the next prompt goes to, and learn which model and key it has.
  function address(name) {
    if (!agentNames().includes(name)) return;
    if (!state.to.includes(name)) { state.to.push(name); store.set(state.to); }
    if (state.threads[name]?.events.length) { state.view = name; state.closed = false; }
    poll(name);
    draw();
  }

  function unaddress(name) {
    state.to = state.to.filter(n => n !== name);
    store.set(state.to);
    draw();
  }

  // -- "+ Add AI" menu ---------------------------------------------------------------------------
  function closeMenu() { $('.to-menu')?.remove(); }
  function openMenu(anchor) {
    closeMenu();
    const names = agentNames();
    const pop = document.createElement('div');
    pop.className = 'to-menu';
    pop.setAttribute('role', 'menu');
    pop.innerHTML = `<div class="to-menu-title">Write to</div>${names.length
      ? names.map(n => `<button type="button" role="menuitemcheckbox" aria-checked="${state.to.includes(n)}" data-to-toggle="${esc(n)}">${avatar(n)}<span><b>${esc(n)}</b><small>${esc(viaOf(n, true))}</small></span><span class="to-check">${state.to.includes(n) ? '✓' : ''}</span></button>`).join('')
      : '<p class="to-menu-empty">No AI agents on this board yet. Add one, give it an API key, and it shows up here.</p>'}
      <hr><button type="button" data-action="agent-new">✦ New AI agent…</button><button type="button" data-action="connections">⚙ API keys and connections…</button>${state.to.length ? '<button type="button" data-to="planner">Back to the Plovane planner</button>' : ''}`;
    dock.append(pop);
    const a = anchor.getBoundingClientRect(), d = dock.getBoundingClientRect();
    pop.style.left = `${Math.max(8, Math.min(a.left - d.left, d.width - pop.offsetWidth - 8))}px`;
    pop.style.bottom = `${d.bottom - a.top + 6}px`;
    $('button', pop)?.focus();
  }

  // -- Conversations panel (floats above the prompt panel, over the canvas) ---------------------
  const panel = document.createElement('section');
  panel.className = 'agent-chat';
  panel.hidden = true;
  panel.setAttribute('aria-label', 'AI conversations');
  panel.innerHTML = `
    <header class="agent-chat-head">
      <div class="chat-tabs" role="tablist" aria-label="Conversations"></div>
      <div class="agent-chat-actions">
        <button type="button" data-chat="clear" title="Forget this conversation and start over">New chat</button>
        <button type="button" data-chat="collapse" class="agent-chat-collapse" aria-expanded="true" title="Fold or unfold the conversation">⌄</button>
        <button type="button" data-chat="close" title="Hide conversations (they stay; click a To chip to bring them back)" aria-label="Hide conversations">×</button>
      </div>
    </header>
    <div class="chat-info"></div>
    <div class="agent-chat-log" aria-live="polite"></div>`;
  dock.append(panel);
  const log = $('.agent-chat-log', panel);

  // Conversations worth a tab: everyone addressed, and anyone already talked to.
  const shown = () => agentNames().filter(n => state.to.includes(n) || state.threads[n]?.events.length);

  function renderTabs(names) {
    const html = names.map(n => {
      const t = state.threads[n] || {};
      const mark = t.running ? '<i class="tab-state running" title="Answering"></i>' : t.unread ? '<i class="tab-state unread" title="New reply"></i>' : '';
      return `<button type="button" role="tab" aria-selected="${n === state.view}" class="chat-tab" data-chat-tab="${esc(n)}">${avatar(n)}<span>${esc(n)}</span>${mark}</button>`;
    }).join('');
    const host = $('.chat-tabs', panel);
    if (host.innerHTML !== html) host.innerHTML = html;
  }

  function renderInfo() {
    const name = state.view, t = state.threads[name];
    const host = $('.chat-info', panel);
    if (!name || !t) { host.innerHTML = ''; return; }
    const live = (t.grants || []).filter(g => g.mode !== 'none');
    const access = live.length
      ? esc(live.map(g => `${g.path === '.' || !g.path ? 'whole project' : g.path} · ${g.mode === 'read-write' ? 'can edit' : 'can read'}`).join(', '))
      : 'No access yet <button type="button" data-chat="grant">Grant access…</button>';
    const key = t.configured ? '' : ' <button type="button" class="chat-warn" data-action="connections">Add an API key</button>';
    const html = `<span><b>${esc(name)}</b> · ${esc(viaOf(name, true))}${key}</span><span class="chat-access">${access}</span>`;
    if (host.innerHTML !== html) host.innerHTML = html;
  }

  // Input: steps (object[])
  // Output: string
  // Processing: A run of commands an agent ran, folded into one line that opens to show each.
  function stepsHtml(steps) {
    const key = `${state.view}:${steps[0].id}`;
    const failed = steps.filter(s => !s.ok && !s.needs_confirmation).length;
    const waiting = steps.filter(s => s.needs_confirmation).length;
    const open = state.openSteps.has(key) || waiting > 0;
    const rows = steps.map(s => {
      const kind = s.needs_confirmation ? 'wait' : s.ok ? 'ok' : 'fail';
      const review = s.needs_confirmation ? `<button type="button" data-chat-run="${esc(s.command)}">Review &amp; run</button>` : '';
      return `<li class="step step-${kind}"><span class="step-mark">${{ ok: '✓', fail: '✕', wait: '⏸' }[kind]}</span><code>${esc(s.command)}</code>${review}${s.summary ? `<small>${esc(s.summary)}</small>` : ''}</li>`;
    }).join('');
    const label = `Ran ${steps.length} ${steps.length === 1 ? 'command' : 'commands'}`
      + (failed ? ` · <span class="step-bad">${failed} failed</span>` : '')
      + (waiting ? ` · <span class="step-wait">${waiting} waiting for you</span>` : '');
    return `<details class="msg-steps" data-steps="${esc(key)}"${open ? ' open' : ''}><summary>${label}</summary><ol>${rows}</ol></details>`;
  }

  function renderLog(force) {
    const name = state.view, t = state.threads[name];
    const key = `${name}|${t ? t.events.length : 0}|${t?.running}|${t?.seq}`;
    if (!force && key === state.drawn) return;
    state.drawn = key;
    const stick = force || log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    if (!t || (!t.events.length && !t.running)) {
      log.innerHTML = `<div class="chat-empty">${name ? `Ask <b>${esc(name)}</b> to explain, build or change something on this board. It can only touch what it has been granted.` : ''}</div>`;
      return;
    }
    const parts = [];
    let steps = [], head = true;
    const reply = () => { if (head) { parts.push(`<div class="msg-head">${avatar(name)}<b>${esc(name)}</b><small>${esc(viaOf(name))}</small></div>`); head = false; } };
    const flush = () => { if (steps.length) { reply(); parts.push(stepsHtml(steps)); steps = []; } };
    for (const e of t.events) {
      if (e.role === 'tool') { steps.push(e); continue; }
      flush();
      if (e.role === 'user') { parts.push(`<div class="msg-user">${esc(e.text).replace(/\n/g, '<br>')}</div>`); head = true; }
      else if (e.role === 'assistant') { reply(); parts.push(`<div class="msg-agent md">${markdown(e.text)}</div>`); }
      else if (e.role === 'error') parts.push(`<div class="msg-error" role="alert">${esc(e.text)}</div>`);
    }
    flush();
    if (t.running) { reply(); parts.push(`<div class="chat-working"><span></span><span></span><span></span> ${esc(name)} is working</div>`); }
    log.innerHTML = parts.join('');
    if (stick) log.scrollTop = log.scrollHeight;
  }

  // Input: force (boolean)
  // Output: void
  // Processing: Bring the chips, tabs, header and log up to date.
  function draw(force = false) {
    const names = shown();
    if (state.view && !names.includes(state.view)) state.view = '';
    if (!state.view) state.view = names.find(n => state.threads[n]?.events.length) || '';
    const t = state.threads[state.view];
    if (t) t.unread = false;
    renderBar();
    const any = names.some(n => state.threads[n]?.events.length || state.threads[n]?.running);
    panel.hidden = state.closed || !any || !state.view;
    if (panel.hidden) return;
    renderTabs(names.filter(n => state.threads[n]?.events.length || state.threads[n]?.running || n === state.view));
    renderInfo();
    renderLog(force);
  }

  // -- Server calls -------------------------------------------------------------------------------

  let refreshTimer = null;
  function refreshSoon() {
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(() => wb.refresh().then(() => draw()), 150);
  }

  function note(name, text) {
    const t = thread(name);
    t.events.push({ id: `local-${++t.seq}`, role: 'error', text });
    draw();
  }

  // Input: name (string), data (object)
  // Output: void
  // Processing: Apply one server snapshot of a conversation and keep polling while it runs.
  function apply(name, data) {
    const t = thread(name);
    if (data.next < t.next) { t.events = []; t.next = 0; poll(name); return; } // the server restarted or the chat was cleared elsewhere
    const fresh = data.events || [];
    Object.assign(t, { running: data.running, next: data.next, provider: data.provider || '', model: data.model || '', configured: data.configured !== false, grants: data.grants || [] });
    t.events.push(...fresh);
    if (fresh.length) t.seq++;
    if (fresh.some(e => e.role !== 'user') && (name !== state.view || state.closed)) t.unread = true;
    if (fresh.some(e => e.role === 'tool' && e.changed)) refreshSoon();
    clearTimeout(t.timer);
    if (t.running) t.timer = setTimeout(() => poll(name), 700);
    draw();
  }

  async function poll(name) {
    if (!name) return;
    const t = thread(name);
    try {
      apply(name, await wb.request(`agents/${encodeURIComponent(name)}/chat?since=${t.next}`));
    } catch (error) {
      if (t.running) { clearTimeout(t.timer); t.timer = setTimeout(() => poll(name), 2000); }
    }
  }

  // Input: text (string)
  // Output: Promise<void>
  // Processing: Send one prompt to every addressed AI at once.
  async function send(text) {
    const names = state.to.filter(n => agentNames().includes(n));
    if (!names.length) return;
    state.closed = false;
    panel.classList.remove('collapsed');
    if (!names.includes(state.view)) state.view = names[0];
    await Promise.all(names.map(async name => {
      const t = thread(name);
      if (t.running) { note(name, `${name} is still answering the last message. Wait for it to finish, then send again.`); return; }
      try {
        apply(name, await wb.request(`agents/${encodeURIComponent(name)}/chat`, { method: 'POST', body: JSON.stringify({ message: text }) }));
      } catch (error) {
        t.events.push({ id: `local-${++t.seq}`, role: 'user', text });
        note(name, error.message);
      }
    }));
    draw(true);
  }

  // -- Sending from the prompt box ------------------------------------------------------------------

  // Input: event (Event)
  // Output: void
  // Processing: Take over the prompt when AIs are addressed and the text is not a slash command.
  function intercept(event) {
    const text = input.value.trim();
    if (!state.to.length || !text || text.startsWith('/')) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    input.value = '';
    input.dispatchEvent(new Event('input'));
    send(text);
  }
  // Capture phase, so this runs before whiteboard.js sends the prompt to the planner.
  document.addEventListener('keydown', e => {
    if (e.target === input && e.key === 'Enter' && !e.shiftKey && !e.isComposing) intercept(e);
    if (e.key === 'Escape' && $('.to-menu')) closeMenu();
  }, true);
  document.addEventListener('click', e => { if (e.target.closest('#send-prompt')) intercept(e); }, true);

  // -- Dragging an AI onto the prompt panel ----------------------------------------------------------
  // Side bar cards and top bar chips are dragged here; canvas bubbles are dragged by agent-studio.js,
  // which sends 'plovane:address-agent' when one is dropped on the panel.
  const overDock = (x, y) => { const r = dock.getBoundingClientRect(); return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom; };
  let drag = null, dragEnded = 0;
  document.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    const source = e.target.closest('.agent-card, .agent-chip');
    if (!source || (e.target.closest('button') && !e.target.closest('.agent-chip'))) return;
    const name = source.dataset.agent || $('b', source)?.textContent;
    if (name && agentNames().includes(name)) drag = { name, x: e.clientX, y: e.clientY, ghost: null };
  }, true);
  window.addEventListener('pointermove', e => {
    if (!drag) return;
    if (!drag.ghost) {
      if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 5) return;
      drag.ghost = document.createElement('div');
      drag.ghost.className = 'to-chip to-ghost';
      drag.ghost.style.setProperty('--hue', hueOf(drag.name));
      drag.ghost.innerHTML = `${avatar(drag.name)}<b>${esc(drag.name)}</b>`;
      document.body.append(drag.ghost);
      document.body.classList.add('agent-dragging');
    }
    drag.ghost.style.transform = `translate(${e.clientX + 12}px, ${e.clientY + 10}px)`;
    document.body.classList.toggle('agent-over-dock', overDock(e.clientX, e.clientY));
  });
  const endDrag = e => {
    if (!drag) return;
    const d = drag;
    drag = null;
    if (!d.ghost) return;
    d.ghost.remove();
    document.body.classList.remove('agent-dragging', 'agent-over-dock');
    dragEnded = Date.now();
    if (e.type === 'pointerup' && overDock(e.clientX, e.clientY)) { address(d.name); input.focus(); }
  };
  window.addEventListener('pointerup', endDrag);
  window.addEventListener('pointercancel', endDrag);
  // A drag must not also count as a click on what was dragged (a top bar chip opens the Agents tab).
  document.addEventListener('click', e => {
    if (Date.now() - dragEnded < 300 && e.target.closest('.agent-card, .agent-chip')) { e.preventDefault(); e.stopImmediatePropagation(); }
  }, true);
  window.addEventListener('plovane:address-agent', e => { address(e.detail?.agent); input.focus(); });

  // -- Clicks ----------------------------------------------------------------------------------------
  log.addEventListener('toggle', e => {
    const key = e.target.dataset?.steps;
    if (key) e.target.open ? state.openSteps.add(key) : state.openSteps.delete(key);
  }, true);

  document.addEventListener('click', e => {
    const t = e.target;
    if (!t.closest('.to-menu, [data-to="menu"]')) closeMenu();
    else if (t.closest('.to-menu [data-action]')) closeMenu();

    const remove = t.closest('[data-to-remove]');
    if (remove) { unaddress(remove.dataset.toRemove); return; }
    const toggle = t.closest('[data-to-toggle]');
    if (toggle) {
      const name = toggle.dataset.toToggle;
      state.to.includes(name) ? unaddress(name) : address(name);
      openMenu($('[data-to="menu"]', bar));
      return;
    }
    const to = t.closest('[data-to]')?.dataset.to;
    if (to === 'menu') { $('.to-menu') ? closeMenu() : openMenu(t.closest('[data-to]')); return; }
    if (to === 'planner') { state.to = []; store.set([]); closeMenu(); draw(); input.focus(); return; }
    const chip = t.closest('[data-to-view]');
    if (chip) { state.view = chip.dataset.toView; state.closed = false; draw(true); return; }
    const tab = t.closest('[data-chat-tab]');
    if (tab) { state.view = tab.dataset.chatTab; draw(true); return; }

    const run = t.closest('[data-chat-run]');
    if (run) { wb.runCommand(run.dataset.chatRun); return; }
    const action = t.closest('[data-chat]')?.dataset.chat;
    if (action === 'collapse') {
      const collapsed = panel.classList.toggle('collapsed');
      $('.agent-chat-collapse', panel).setAttribute('aria-expanded', String(!collapsed));
    } else if (action === 'close') {
      state.closed = true;
      draw();
    } else if (action === 'clear' && state.view) {
      const name = state.view;
      wb.request(`agents/${encodeURIComponent(name)}/chat`, { method: 'DELETE' })
        .then(() => { const old = thread(name); Object.assign(old, { events: [], next: 0, running: false, unread: false }); old.seq++; draw(true); })
        .catch(error => note(name, error.message));
    } else if (action === 'grant' && state.view) {
      // Runs as the person, so whiteboard.js shows its "Review before applying" box first.
      wb.runCommand(`/agent grant ${wb.quoteArg ? wb.quoteArg(state.view) : state.view} . --mode read-write`);
    }
    // Clicking an agent in the side bar's Agents tab writes to it and shows its conversation.
    const card = t.closest('.agent-card');
    const name = card && !t.closest('button') && $('b', card)?.textContent;
    if (name && agentNames().includes(name)) { address(name); state.view = name; state.closed = false; draw(true); input.focus(); }
  });

  // -- Start ---------------------------------------------------------------------------------------
  // The board loads asynchronously; restore who the person was writing to once it has.
  const boot = setInterval(() => {
    if (!wb.board) return;
    clearInterval(boot);
    state.to = store.get().filter(n => agentNames().includes(n));
    state.to.forEach(poll);
    draw();
  }, 200);
  // Keep chips, models and access lines current when agents or grants change elsewhere.
  setInterval(() => {
    if (!wb.board) return;
    const names = agentNames();
    if (state.to.some(n => !names.includes(n))) { state.to = state.to.filter(n => names.includes(n)); store.set(state.to); }
    state.to.forEach(n => { if (!state.threads[n]?.running) poll(n); });
    draw();
  }, 3000);
})();
