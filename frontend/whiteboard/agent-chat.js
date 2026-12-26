/*
Input: Prompts typed in the bottom panel, the board's agents, and server chat updates
Output: One tabbed chat in the bottom panel with every agent and the whiteboard AI
Processing: Routes /name and /whiteboard prompts, polls each agent's chat, and keeps tabs, roster and feed current; shrinks the panel to a one-line bar while you work on the board
Changed by: Claude Code
Date: 2026-12-25
*/

/* The bottom chat: every agent and the whiteboard AI in one place.
 *
 * The chat sits inside the bottom prompt panel, above the prompt box:
 *   - "All" shows every conversation in one feed, oldest first.
 *   - "Whiteboard" is Plovane's own AI (the prompt/run planner in whiteboard.js).
 *   - Any agent can get its own tab: right-click it (here, on the canvas or in the
 *     Agents list) and choose "Open chat in new tab", or type /NAME on its own.
 *   - The roster on the left lists every agent with what it runs on and whether it is busy.
 *   - Drag the grip (⠿) to move the chat: drop it on the left or right edge to dock it
 *     beside the whiteboard, or at the bottom to put it back in the prompt panel. Its
 *     edge resizes it. The place and size are kept per browser.
 *
 * Who a prompt goes to:
 *   /deepseek-2 add a retry to payments   that agent (also @deepseek-2 …)
 *   /atlas draw the payment flow          Atlas, the whiteboard AI (/whiteboard works too): it changes the drawing only, never code
 *   plain text                            the open tab's agent; in All, the whiteboard AI
 *   any other /command                    runs as a command, as before
 * A real command wins over an agent with the same name: use @name for that agent.
 * /agent clone NAME --count N adds copies of an agent (same AI, model, instructions and access).
 * ✦ Autopilot (top right): plain messages go to Atlas, which plans the work, splits big tasks across agents
 *   (pilot-1, pilot-2...), keeps them in step with one shared brief and handoff notes, and asks you only when
 *   something needs you. Server side: backend/whiteboard/autopilot.py.
 *
 * Server side: backend/whiteboard/agent_chat.py. Loaded after whiteboard.js and
 * agent-studio.js, whose window.PlovaneWhiteboard and window.PlovaneStudio we use.
 */
(() => {
  const wb = window.PlovaneWhiteboard;
  if (!wb) return;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const input = $('#prompt-input');
  const dock = $('.prompt-dock');
  if (!input || !dock) return;

  const WHITEBOARD = 'whiteboard';
  const ALL = 'all';
  const LOCAL_ROOTS = ['filetree', 'whiteboards'];  // commands whiteboard.js handles itself
  const PROVIDERS = { anthropic: 'Claude', deepseek: 'DeepSeek', openai: 'OpenAI' };
  const placeholder = input.placeholder;
  const studio = () => window.PlovaneStudio || {};
  const hueOf = name => (studio().hueOf ? studio().hueOf(name) : 260);
  const initials = name => (studio().initials ? studio().initials(name) : name.slice(0, 2).toUpperCase());

  const saved = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch (_) { return fallback; } };
  const save = (key, value) => { try { localStorage.setItem(key, JSON.stringify(value)); } catch (_) { /* per-viewer convenience only */ } };

  const ui = {
    tabs: saved('plovane-chat-tabs', []).filter(t => typeof t === 'string'),  // agent tabs, in order
    active: saved('plovane-chat-active', ALL),
    open: saved('plovane-chat-open', null),  // null: open once there is a conversation to show
    place: ['bottom', 'left', 'right'].includes(saved('plovane-chat-place', 'bottom')) ? saved('plovane-chat-place', 'bottom') : 'bottom',
    height: saved('plovane-chat-height', 230),  // at the bottom
    width: saved('plovane-chat-width', 380),    // at a side
  };
  // Input: none
  // Output: boolean
  // Processing: Whether the chat panel is open: as the person last left it, or, before they choose, once any conversation has messages, so a new board gets the room.
  const isOpen = () => ui.open ?? [...convos.values()].some(c => c.events && c.events.length);
  const BAR = 40;  // the tab bar's height, all that shows of a collapsed chat at the bottom
  // One conversation per agent, plus the whiteboard AI's (kept in this browser).
  const convos = new Map();
  const whiteboard = convo(WHITEBOARD);
  whiteboard.events = saved('plovane-chat-whiteboard', []).slice(-80);
  whiteboard.next = whiteboard.events.length;
  let refreshTimer = null;
  // Autopilot: plain messages go to Atlas, which plans, splits the work across agents and coordinates them.
  const pilot = { on: saved('plovane-autopilot', false), job: null, timer: null };

  // -- Markup -------------------------------------------------------------------
  const root = document.createElement('section');
  root.className = 'dock-chat';
  root.setAttribute('aria-label', 'Chat with Atlas and your agents');
  root.innerHTML = `
    <div class="dc-resize" title="Drag to resize" aria-hidden="true"></div>
    <div class="dc-bar">
      <button type="button" class="dc-grip" title="Drag to move the chat beside the whiteboard or back to the bottom" aria-label="Move the chat">⠿</button>
      <div class="dc-tabs" role="tablist"></div>
      <button type="button" class="dc-add" data-dc="add-tab" title="Open a chat with an agent in a new tab" aria-label="Open a chat in a new tab">＋</button>
      <div class="dc-actions">
        <button type="button" data-dc="autopilot" class="dc-autopilot" title="Autopilot: talk only to Atlas. It plans the work, splits it across agents and asks you only when something needs you." aria-pressed="false">✦ Autopilot</button>
        <button type="button" data-dc="clear" title="Forget this conversation">New chat</button>
        <button type="button" data-dc="place" class="dc-place" title="Move the chat"></button>
        <button type="button" data-dc="toggle" class="dc-toggle" title="Hide or show the chat" aria-expanded="true">⌄</button>
      </div>
    </div>
    <div class="dc-body">
      <aside class="dc-roster" aria-label="Agents"></aside>
      <div class="dc-main">
        <div class="dc-head"></div>
        <div class="dc-log" aria-live="polite"></div>
      </div>
    </div>`;
  const zones = document.createElement('div');
  zones.className = 'dc-zones';
  zones.hidden = true;
  zones.innerHTML = '<div class="dc-zone" data-zone="left"><span>Dock left</span></div><div class="dc-zone" data-zone="right"><span>Dock right</span></div><div class="dc-zone" data-zone="bottom"><span>Dock at the bottom</span></div>';
  document.body.append(zones);
  const to = document.createElement('span');
  to.className = 'dc-to';
  $('.prompt-box').prepend(to);
  const menu = document.createElement('div');
  menu.className = 'dc-menu';
  menu.hidden = true;
  menu.setAttribute('role', 'menu');
  document.body.append(menu);
  const log = $('.dc-log', root);

  // -- State helpers ------------------------------------------------------------

  // Input: name (string)
  // Output: object
  // Processing: The conversation record for an agent (or the whiteboard AI), made on first use.
  function convo(name) {
    if (!convos.has(name)) convos.set(name, { name, next: 0, running: false, events: [], grants: [], provider: '', model: '', timer: null, loaded: false });
    return convos.get(name);
  }

  // Input: none
  // Output: object
  // Processing: The board's agents by name.
  function agentMap() {
    return wb.board?.board?.agents || {};
  }

  // Input: none
  // Output: string[]
  // Processing: The agents on the board right now, sorted.
  function agentNames() {
    return Object.keys(agentMap()).sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
  }

  // Input: word (string)
  // Output: string
  // Processing: The agent called word, or '': spelled the same if there is one, else in any case.
  // Changed by: Claude Code
  // Date: 2026-12-24
  function findAgent(word) {
    const low = word.toLowerCase(), names = agentNames();
    return names.find(n => n === word) || names.find(n => n.toLowerCase() === low) || '';
  }

  // Input: word (string)
  // Output: boolean
  // Processing: True when /word starts a real command, so it is not read as an agent's name.
  function isCommand(word) {
    const low = word.toLowerCase();
    if (LOCAL_ROOTS.includes(low)) return true;
    return (wb.commands || []).some(c => String(c.command || '').slice(1).split(' ')[0].toLowerCase() === low);
  }

  // Input: none
  // Output: string
  // Processing: Who a plain prompt goes to from the open tab.
  function tabTarget() {
    return ui.active === ALL ? WHITEBOARD : ui.active;
  }

  // Input: text (string)
  // Output: object | null
  // Processing: Who a prompt is for and what to send: {to, text, prefixed}, or null when it is a command.
  function route(text) {
    const match = text.match(/^([/@])([^\s/]+)(?:\s+([\s\S]*))?$/);
    if (match) {
      const [, sign, word] = match;
      const rest = (match[3] || '').trim();
      if ([WHITEBOARD, 'atlas'].includes(word.toLowerCase())) return { to: WHITEBOARD, text: rest, prefixed: true };
      const agent = findAgent(word);
      if (agent && (sign === '@' || !isCommand(word))) return { to: agent, text: rest, prefixed: true };
      if (sign === '/') return null;
      return { to: '', text: rest, prefixed: true, unknown: word };
    }
    if (text.startsWith('/')) return null;
    return { to: tabTarget(), text, prefixed: false };
  }

  // -- Rendering ----------------------------------------------------------------

  // Input: text (string)
  // Output: string
  // Processing: Escape text, then allow `code`, **bold** and line breaks.
  function format(text) {
    return esc(text)
      .replace(/`([^`\n]+)`/g, '<code>$1</code>')
      .replace(/\*\*([^*\n]+)\*\*/g, '<b>$1</b>')
      .replace(/\n/g, '<br>');
  }

  // Input: name (string)
  // Output: string
  // Processing: A small avatar: ✦ for the whiteboard AI, coloured initials for an agent.
  function avatar(name) {
    if (name === WHITEBOARD) return '<span class="dc-avatar dc-avatar-wb" aria-hidden="true">✦</span>';
    return `<span class="dc-avatar" style="--hue:${hueOf(name)}" aria-hidden="true">${esc(initials(name))}</span>`;
  }

  // Input: name (string)
  // Output: string
  // Processing: What an agent runs on, in a few words.
  function runsOn(name) {
    if (name === WHITEBOARD) return `Draws the board · ${PROVIDERS[$('#provider-select')?.value] || 'Claude'}`;
    const agent = agentMap()[name] || {};
    const c = convo(name);
    const provider = PROVIDERS[agent.provider || c.provider] || '';
    const model = agent.model || c.model || '';
    return [provider, model].filter(Boolean).join(' · ') || 'Default AI';
  }

  // Input: text (string)
  // Output: string
  // Processing: Say what to do about an agent's error instead of showing the raw exception.
  function plainError(text) {
    const module = String(text).match(/No module named '([\w.]+)'/);
    if (module) return `The AI can't run yet: the Python package \`${module[1]}\` is missing. Install it with \`pip install ${module[1]}\` where Plovane runs, then start Plovane again.`;
    return String(text).replace(/\b[A-Z]\w*(?:Error|Exception): /, '');
  }

  // Input: error (Error)
  // Output: boolean
  // Processing: Whether a request was refused because an AI key is missing or not accepted; a key that reached its limit is neither.
  // Changed by: Claude Code
  // Date: 2026-12-24
  const noKey = error => error.code === 'LLM_UNAVAILABLE' && /\bno (API )?key\b|\bkey was refused\b|_KEY\b/i.test(error.message);

  // Input: name (string)
  // Output: boolean
  // Processing: Whether Plovane runs this agent with a provider that has no key yet.
  function needsKey(name) {
    const agent = agentMap()[name] || {};
    const provider = (wb.providers || []).find(p => p.provider === agent.provider);
    return agent.connection === 'api' && Boolean(provider) && !provider.configured;
  }

  // Input: name (string), event (object), labelled (boolean)
  // Output: string
  // Processing: One chat event as HTML; in All, each line says who it is from or for.
  function eventHtml(name, event, labelled) {
    const who = labelled ? `<span class="dc-who">${event.role === 'user' ? `You → ${esc(name)}` : esc(name)}</span>` : '';
    if (event.role === 'user') return `<div class="chat-msg chat-user">${who}${format(event.text)}</div>`;
    if (event.role === 'assistant') {
      const list = (event.commands || []).length
        ? `<details class="dc-commands"><summary>${event.commands.length} command${event.commands.length === 1 ? '' : 's'}</summary><pre>${esc(event.commands.join('\n'))}</pre></details>` : '';
      return `<div class="dc-row">${labelled ? avatar(name) : ''}<div class="chat-msg chat-agent">${who}${window.PlovaneMarkdown ? `<div class="dc-md">${window.PlovaneMarkdown.render(event.text)}</div>` : format(event.text)}${list}</div></div>`;
    }
    if (event.role === 'error') return `<div class="chat-note chat-error">${who}${format(plainError(event.text))}${event.key ? ' <button type="button" class="dc-key" data-dc="keys">Add a key…</button>' : ''}</div>`;
    if (event.role === 'tool') {
      const state = event.needs_confirmation ? 'wait' : event.ok ? 'ok' : 'fail';
      const mark = { ok: '✓', fail: '✕', wait: '⏸' }[state];
      const detail = event.summary ? `<small>${esc(event.summary)}</small>` : '';
      let review = '';
      if (event.needs_confirmation && event.run_id) review = `<button type="button" data-dc-plan="${esc(event.run_id)}">Confirm</button>`;
      else if (event.needs_confirmation) review = `<button type="button" data-dc-run="${esc(event.command)}">Review &amp; run</button>`;
      return `<div class="chat-tool chat-tool-${state}">${labelled ? `<span class="dc-who">${esc(name)}</span>` : ''}<span class="chat-tool-mark">${mark}</span><code>${esc(event.command)}</code>${review}${detail}</div>`;
    }
    return '';
  }

  // What each part of the chat shows now, so a redraw touches only what changed: replacing the rest would drop the
  // reader's selected text, close an opened command list and lose the keyboard focus.
  const drawn = new Map();

  // Input: node (Element), html (string)
  // Output: void
  // Processing: Set a part's HTML, unless it shows that already.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function fill(node, html) {
    if (drawn.get(node) === html) return;
    drawn.set(node, html);
    node.innerHTML = html;
  }

  // Input: pieces (string[]: the HTML of each line of the log, one element each)
  // Output: void
  // Processing: Bring the log up to date: lines it shows already stay as they are, also when the oldest have gone, and only the others are removed or added.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function fillLog(pieces) {
    const old = drawn.get(log) || [], lines = [...log.children];
    let at = 0;  // the first line of before that is not dealt with yet
    drawn.set(log, pieces);
    for (const html of pieces) {
      const same = old.indexOf(html, at);
      if (same < 0) {
        const line = document.createElement('template');
        line.innerHTML = html;
        log.insertBefore(line.content.firstElementChild, lines[at] || null);
      } else {
        while (at < same) lines[at++].remove();
        at++;
      }
    }
    lines.slice(at).forEach(n => n.remove());
  }

  // Input: none
  // Output: void
  // Processing: Draw the tab strip: All, Whiteboard, then each open agent tab.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function renderTabs() {
    const tab = (key, label, closable) => {
      const busy = key !== ALL && convo(key).running ? '<i class="dc-busy" title="Working"></i>' : '';
      return `<span class="dc-tabwrap"><button type="button" role="tab" class="dc-tab${ui.active === key ? ' active' : ''}" data-tab="${esc(key)}"${key !== ALL ? ` data-agent="${esc(key)}"` : ''} aria-selected="${ui.active === key}">
        ${key === ALL ? '' : avatar(key)}<span>${esc(label)}</span>${busy}</button>${closable ? `<button type="button" class="dc-close" data-dc-close="${esc(key)}" title="Close tab" aria-label="Close ${esc(label)}">×</button>` : ''}</span>`;
    };
    fill($('.dc-tabs', root), tab(ALL, 'All', false) + tab(WHITEBOARD, 'Atlas', false) +
      ui.tabs.map(name => tab(name, name, true)).join(''));
  }

  // Input: none
  // Output: void
  // Processing: Draw the roster: the whiteboard AI and every agent, with what it runs on and whether it is busy.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function renderRoster() {
    const row = name => {
      const c = convo(name);
      const agent = agentMap()[name];
      const state = c.running ? 'Working…' : name !== WHITEBOARD && agent && !agent.connection ? 'Not set up' : runsOn(name);
      return `<button type="button" class="dc-member${tabTarget() === name ? ' current' : ''}${c.running ? ' busy' : ''}" data-agent="${esc(name)}" title="Click to message · double-click for its own tab · right-click for more">
        ${avatar(name)}<span class="dc-member-text"><b>${esc(name === WHITEBOARD ? 'Atlas' : name)}</b><small>${esc(state)}</small></span></button>`;
    };
    const names = agentNames();
    fill($('.dc-roster', root), `<div class="dc-roster-head">In this chat <small>${names.length + 1}</small></div>` +
      row(WHITEBOARD) + names.map(row).join('') +
      (names.length ? '' : '<p class="dc-roster-empty">No agents yet. <button type="button" data-dc="new-agent">Add one</button></p>'));
  }

  // Input: none
  // Output: void
  // Processing: The line above the log: how to address agents, or the open agent's access.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function renderHead() {
    const head = $('.dc-head', root);
    if (ui.active === ALL) {
      fill(head, '<span>Every conversation. Type <code>/name</code> to talk to one agent, <code>/atlas</code> to change the drawing, <code>/agent clone name</code> to copy one.</span>');
      return;
    }
    if (ui.active === WHITEBOARD) {
      fill(head, `${avatar(WHITEBOARD)}<b>Whiteboard AI</b><span>${esc(runsOn(WHITEBOARD))} · changes the drawing only (agents write code) · ⌘Z undoes</span>`);
      return;
    }
    const c = convo(ui.active);
    const live = (c.grants || []).filter(g => g.mode !== 'none');
    const access = live.length ? esc(live.map(g => `${g.path || '.'} · ${g.mode}`).join(', '))
      : 'No access yet <button type="button" data-dc="grant">Grant access…</button>';
    fill(head, `${avatar(ui.active)}<b>${esc(ui.active)}</b><span>${esc(runsOn(ui.active))} · ${access}</span>`);
  }

  // Input: none
  // Output: object[]
  // Processing: The events the open tab shows, as [name, event] pairs; All merges every conversation by time.
  function visibleEvents() {
    if (ui.active !== ALL) return convo(ui.active).events.map(e => [ui.active, e]);
    const all = [];
    for (const [name, c] of convos) {
      if (name === WHITEBOARD || agentMap()[name]) c.events.forEach(e => all.push([name, e]));
    }
    return all.sort((a, b) => String(a[1].at || '').localeCompare(String(b[1].at || '')));
  }

  // Whether the log stays at its newest line: until the person scrolls up, and again once they send something. Only
  // scrolling counts, so a chat that opened, shrank or grew with a full log in it still shows the answer that comes.
  let following = true;
  log.addEventListener('scroll', () => { if (log.clientHeight) following = log.scrollHeight - log.scrollTop - log.clientHeight < 40; });
  new ResizeObserver(() => { if (following) log.scrollTop = log.scrollHeight; }).observe(log);

  // Input: none
  // Output: void
  // Processing: Bring the log up to date for the open tab, keeping the reader at the bottom when they were there (following) and what did not change as it is.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function renderLog() {
    const atlas = ui.active === ALL || ui.active === WHITEBOARD;
    const pieces = visibleEvents().map(([name, e]) => eventHtml(name, e, ui.active === ALL)).filter(Boolean);
    if (pilot.job && atlas) pieces.push(pilotHtml(pilot.job));
    const busy = (ui.active === ALL ? [...convos.values()] : [convo(ui.active)]).filter(c => c.running && (c.name === WHITEBOARD || agentMap()[c.name]));
    pieces.push(...busy.map(({ name }) => `<div class="chat-working">${esc(name === WHITEBOARD ? 'Atlas' : name)} is working<span>…</span></div>`));
    if (!pieces.length && pilot.on && atlas) {
      pieces.push('<div class="chat-empty"><b>Autopilot is on.</b> Describe what you want built. Atlas plans it, splits big tasks across agents, keeps them in step, and asks you only when something needs you.</div>');
    }
    if (!pieces.length) {
      pieces.push(atlas
        ? '<div class="chat-empty">Describe what you want to see on the board and Atlas redraws it. To write code, type /name to ask one of your agents.</div>'
        : `<div class="chat-empty">Ask ${esc(ui.active)} to write or change code. It can only touch what it has been granted, and the whiteboard redraws from its code.</div>`);
    }
    fillLog(pieces);
    const seconds = $('[data-ap-seconds]', log);  // on its own, so the card with its Stop button is not replaced every second
    if (seconds) seconds.textContent = pilot.job.seconds;
    if (log.dataset.tab !== ui.active) following = true;
    if (following) log.scrollTop = log.scrollHeight;
    log.dataset.tab = ui.active;
  }

  // Input: routed (object: route's answer)
  // Output: boolean
  // Processing: Whether a prompt goes to Autopilot: with /atlas in front it changes the drawing, unless Autopilot itself gave it back that way because another tab was open (pilot.back).
  // Changed by: Claude Code
  // Date: 2026-12-25
  function forPilot(routed) { return pilot.on && routed.to === WHITEBOARD && (!routed.prefixed || Boolean(pilot.back)); }

  // Input: none
  // Output: void
  // Processing: Show who the prompt in the box goes to, and the AI picker only when the whiteboard AI gets it.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function renderTarget() {
    const text = input.value.trim();
    const routed = text ? route(text) : { to: tabTarget() };
    const target = routed ? routed.to : '';
    to.hidden = !routed;
    if (routed && routed.unknown) {
      to.className = 'dc-to dc-to-unknown';
      to.textContent = `No agent ${routed.unknown}`;
    } else if (routed) {
      const piloting = forPilot(routed);
      to.className = piloting ? 'dc-to dc-to-pilot' : 'dc-to';
      to.title = piloting ? 'Autopilot is on: Atlas plans what you describe and your agents build it' : '';
      to.innerHTML = `${avatar(target)}<span>${piloting ? 'Autopilot' : esc(target === WHITEBOARD ? 'Atlas' : target)}</span>`;
    }
    const select = $('#provider-select');
    if (select) select.hidden = Boolean(routed && target && target !== WHITEBOARD);
    input.placeholder = tabTarget() !== WHITEBOARD ? `Message ${tabTarget()}…  (/atlas or /name to switch, / for commands)`
      : pilot.on ? 'Describe what to build. Atlas plans it and your agents build it…' : placeholder;
  }

  // Input: none
  // Output: void
  // Processing: Redraw everything and size the panel.
  function render() {
    renderTabs();
    renderRoster();
    renderHead();
    renderLog();
    renderTarget();
    root.classList.toggle('collapsed', !isOpen());
    const auto = $('.dc-autopilot', root);
    auto.setAttribute('aria-pressed', String(pilot.on));
    auto.classList.toggle('on', pilot.on);
    $('.dc-toggle', root).setAttribute('aria-expanded', String(isOpen()));
    $('.dc-toggle', root).textContent = ui.place === 'bottom' ? '⌄' : ui.place === 'left' ? '‹' : '›';
    const place = $('.dc-place', root);
    place.textContent = ui.place === 'bottom' ? '◧ Side' : '⬓ Bottom';
    place.title = ui.place === 'bottom' ? 'Move the chat beside the whiteboard' : 'Move the chat back to the bottom';
    size();
  }

  // -- Where the chat sits ------------------------------------------------------

  // Input: none
  // Output: void
  // Processing: Put the chat in the bottom panel or beside the whiteboard, as ui.place says.
  function mount() {
    root.dataset.place = ui.place;
    root.classList.toggle('side', ui.place !== 'bottom');
    if (ui.place === 'bottom') dock.insertBefore(root, $('.prompt-top', dock));
    else {
      const workspace = $('.workspace');
      if (ui.place === 'left') workspace.insertBefore(root, $('.canvas-area', workspace));
      else workspace.append(root);
    }
    dock.classList.toggle('has-chat', ui.place === 'bottom');
    document.dispatchEvent(new CustomEvent('plovane:chatplace')); // whiteboard.js applyLayout: how tall the prompt's part is
    size();
  }

  // How much room the chat takes, and the least the things around it keep.
  const MIN_BOARD = 170; // px of whiteboard always left above the chat and prompt, not counting the bars over it
  const MIN_CHAT = 140; // px of an open chat at the bottom
  const MIN_CLI = 150; // px the open CLI keeps, as in --cli-height (whiteboard.css)
  // Input: none
  // Output: number (px)
  // Processing: How tall the chat may be at the bottom now: the board, the bars over it, the prompt and an open CLI keep their room; only its tab bar when that leaves too little to read.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function tallest() {
    // The prompt box must always stay on screen: the chat history gives up height first in a short window.
    const prompt = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--prompt-height')) || 190;
    const bars = ['.canvas-toolbar', '.ex-bar:not([hidden])', '.wb-tabs:not([hidden])'].reduce((n, s) => n + ($(s)?.offsetHeight || 0), 0);
    const cli = dock.classList.contains('cli-open') ? MIN_CLI : 0;
    const room = innerHeight - ($('.topbar')?.offsetHeight || 58) - prompt - bars - cli - MIN_BOARD;
    return room < 110 ? BAR : Math.round(Math.min(innerHeight * 0.6, room));
  }

  // Input: none
  // Output: void
  // Processing: Tell the page how much room the chat takes: its height in the bottom panel, or its width at a side.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function size() {
    const style = document.documentElement.style;
    const closed = dock.classList.contains('closed');
    const height = Math.round(Math.max(Math.min(ui.height, tallest()), BAR));
    const width = Math.round(Math.min(Math.max(ui.width, 280), innerWidth * 0.5));
    style.setProperty('--chat-h', ui.place === 'bottom' && !closed ? `${isOpen() ? height : BAR}px` : '0px');
    style.setProperty('--chat-w', `${isOpen() ? width : 52}px`);
  }

  // Input: place (string)
  // Output: void
  // Processing: Move the chat and remember where.
  function moveTo(place) {
    ui.place = place;
    ui.open = true;
    save('plovane-chat-place', place);
    save('plovane-chat-open', true);
    mount();
    render();
  }

  // Input: x (number), y (number)
  // Output: string
  // Processing: Which dock a pointer is over: the bottom band, else the nearer side.
  function zoneAt(x, y) {
    const bottom = innerHeight - dock.getBoundingClientRect().height - 60;
    if (y > Math.max(bottom, innerHeight * 0.62)) return 'bottom';
    return x < innerWidth / 2 ? 'left' : 'right';
  }

  // Input: handle (Element), event (PointerEvent), onMove (Function), onEnd ((lost: boolean) => void)
  // Output: void
  // Processing: Follow one pointer drag on a handle until it is let go, or lost: a move with no button held because the page never saw the release, a cancelled pointer, the window losing focus.
  // Changed by: Claude Code
  // Date: 2026-12-24
  function drag(handle, event, onMove, onEnd) {
    event.preventDefault();
    handle.setPointerCapture(event.pointerId);
    // The page listens, not the handle: once the release is missed the handle has lost the pointer, and moves go to
    // whatever is under it.
    const stop = lost => {
      removeEventListener('pointermove', move, true);
      removeEventListener('pointerup', up, true);
      removeEventListener('pointercancel', drop, true);
      removeEventListener('blur', drop);
      onEnd(lost);
    };
    const up = () => stop(false), drop = () => stop(true);
    const move = ev => ev.buttons & 1 ? onMove(ev) : drop();
    addEventListener('pointermove', move, true);
    addEventListener('pointerup', up, true);
    addEventListener('pointercancel', drop, true);
    addEventListener('blur', drop);
  }

  // Drag the grip to move the chat; the target dock lights up while you drag.
  $('.dc-grip', root).addEventListener('pointerdown', e => {
    const start = { x: e.clientX, y: e.clientY };
    let moved = false;
    let zone = ui.place;
    drag(e.currentTarget, e, ev => {
      if (!moved && Math.hypot(ev.clientX - start.x, ev.clientY - start.y) < 6) return;
      moved = true;
      zones.hidden = false;
      document.body.classList.add('dc-dragging');
      zone = zoneAt(ev.clientX, ev.clientY);
      $$('.dc-zone', zones).forEach(z => z.classList.toggle('on', z.dataset.zone === zone));
    }, lost => {
      zones.hidden = true;
      document.body.classList.remove('dc-dragging');
      if (moved && !lost && zone !== ui.place) moveTo(zone);
    });
  });

  // Input: event (PointerEvent on the edge being dragged)
  // Output: void
  // Processing: Resize the chat by its own edge, or at the bottom by the panel's top edge: the edge stays under the mouse from the size on screen. At the bottom, pulled nearly shut it folds to its tabs, and pulled up from there it opens again. What is seen when the mouse is let go is what is kept.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function resizeChat(event) {
    if (event.button !== 0) return;
    const style = getComputedStyle(document.documentElement), start = { x: event.clientX, y: event.clientY, height: parseFloat(style.getPropertyValue('--chat-h')) || BAR, width: parseFloat(style.getPropertyValue('--chat-w')) || ui.width };
    let moved = false;
    document.body.classList.add('dc-resizing');
    drag(event.currentTarget, event, ev => {
      moved = true;
      const was = isOpen();
      if (ui.place === 'bottom') {
        if (tallest() <= BAR) return; // no room in this window: keep the size chosen in a taller one
        const want = start.height + start.y - ev.clientY;
        ui.open = want >= 90;
        if (ui.open) ui.height = Math.round(Math.max(MIN_CHAT, Math.min(want, tallest())));
      } else {
        ui.open = true;
        ui.width = Math.round(Math.max(280, Math.min(start.width + (ui.place === 'right' ? start.x - ev.clientX : ev.clientX - start.x), innerWidth * 0.5)));
      }
      if (was === isOpen()) size(); else render();
      clearDock();
    }, () => {
      document.body.classList.remove('dc-resizing');
      if (!moved) return;
      save('plovane-chat-height', ui.height);
      save('plovane-chat-width', ui.width);
      save('plovane-chat-open', ui.open);
      render();
      clearDock();
    });
  }
  $('.dc-resize', root).addEventListener('pointerdown', resizeChat);
  // With the chat in the bottom panel, the panel's own top edge is the chat's: it goes here before whiteboard.js, which
  // would only make the prompt's part taller.
  $('#bottom-resize').addEventListener('pointerdown', e => { if (ui.place !== 'bottom') return; e.stopImmediatePropagation(); resizeChat(e); }, true);
  // The bottom panel can be closed; the chat's room there goes with it.
  new MutationObserver(size).observe(dock, { attributes: true, attributeFilter: ['class'] });
  addEventListener('resize', size);

  // -- One line while you work on the board -------------------------------------
  // By default ('auto') the board keeps the window's height down to a one-line prompt bar: the whole panel
  // (chat, status, tools) opens over the board's bottom when you click or focus the prompt, type "/", or a
  // reply arrives, and shrinks back when you go back to the board with the prompt empty. 'full' keeps the
  // panel open as before. The choice is remembered (agent-chat.css: body.dock-auto, body.dock-slim).
  const slim = { mode: saved('plovane-dock-mode', 'auto') === 'full' ? 'full' : 'auto', awake: false };
  const pin = document.createElement('button');
  pin.type = 'button';
  pin.className = 'dock-pin';
  $('.prompt-meta')?.append(pin);
  const wake = document.createElement('button');
  wake.type = 'button';
  wake.className = 'dock-wake';
  wake.textContent = '⌃';
  wake.title = 'Show the whole prompt panel: chat, status and tools';
  wake.setAttribute('aria-label', 'Show the whole prompt panel');
  $('.prompt-box')?.append(wake);

  // Input: none
  // Output: void
  // Processing: While the panel is open over the board, hide the board's controls it would cover (half a zoom button
  //   showed above it), let the agents move clear of it, and end the side bar and the detail panel above it.
  const COVERED = '.zoom-controls, #minimap, .tray-toggle, .tray-items, .studio-palette, .task-chip, .ex-legend, .canvas-hint';
  function clearDock() {
    const over = document.body.classList.contains('dock-auto') && !document.body.classList.contains('dock-slim');
    const top = over ? dock.getBoundingClientRect().top : Infinity;
    for (const n of document.querySelectorAll(COVERED)) n.classList.toggle('under-dock', n.getBoundingClientRect().bottom > top + 1);
    // The side bar and the detail panel stay in sight: they end above it.
    for (const n of document.querySelectorAll('.sidebar, .op-panel')) {
      n.style.removeProperty('--dock-over');
      const under = over && n.offsetWidth ? Math.ceil(n.getBoundingClientRect().bottom - top) : 0;
      if (under > 1) n.style.setProperty('--dock-over', `${under}px`);
    }
    document.dispatchEvent(new CustomEvent('plovane:dock'));
  }
  addEventListener('resize', () => { clearDock(); clearTimeout(slim.settling); slim.settling = setTimeout(clearDock, 240); });
  document.addEventListener('plovane:bars', clearDock);
  // Input: none
  // Output: void
  // Processing: Set body.dock-auto (the panel opens over the board, which keeps the room) and body.dock-slim (shrunk
  //   to the bar): auto needs the 'auto' choice, the panel shown and the CLI closed; slim also needs it asleep. What is
  //   typed stays in the bar. Labels the keep-open button for the current choice.
  function slimSync() {
    const auto = slim.mode === 'auto' && !dock.classList.contains('closed') && !dock.classList.contains('cli-open');
    document.body.classList.toggle('dock-auto', auto);
    document.body.classList.toggle('dock-slim', auto && !slim.awake);
    clearDock();
    clearTimeout(slim.settling);
    slim.settling = setTimeout(clearDock, 240);  // once it has slid to its place
    pin.textContent = slim.mode === 'auto' ? 'Keep open' : 'Shrink to one line';
    pin.title = slim.mode === 'auto' ? 'Keep the prompt panel open while you work on the board' : 'Shrink the prompt panel to one line while you work on the board (it opens when you type)';
  }
  // Input: on (boolean)
  // Output: void
  // Processing: Open (true) or shrink (false) the panel in 'auto'.
  function setAwake(on) {
    if (slim.awake === on) return;
    slim.awake = on;
    slimSync();
  }
  slimSync();
  new MutationObserver(slimSync).observe(dock, { attributes: true, attributeFilter: ['class'] });
  dock.addEventListener('focusin', () => setAwake(true));
  dock.addEventListener('pointerdown', () => setAwake(true));
  input.addEventListener('input', () => { if (input.value.trim()) setAwake(true); });  // also text another part of the page puts there
  input.addEventListener('keydown', e => { if (e.key === 'Escape' && slim.mode === 'auto') { setAwake(false); input.blur(); } });
  // On press, not click: the panel opens under the pointer, so the button is gone before the click would land.
  wake.addEventListener('pointerdown', e => { e.preventDefault(); e.stopPropagation(); setAwake(true); input.focus(); });
  pin.addEventListener('click', () => {
    slim.mode = slim.mode === 'auto' ? 'full' : 'auto';
    save('plovane-dock-mode', slim.mode);
    slim.awake = slim.mode === 'auto' ? false : slim.awake;
    slimSync();
  });
  // Back to the board (a press on the canvas, the side panels or the bars) shrinks it again; what was typed stays in the bar.
  // The side bar and the detail panel end above the panel, so what is in them moves when it shrinks: there it waits until
  // the press is over, and stays open when that gave the prompt the keyboard.
  document.addEventListener('pointerdown', e => {
    const t = e.target;
    if (!slim.awake || !t?.closest || dock.contains(t) || t.closest('.dock-chat, .dc-menu, .dc-zones, dialog, .autocomplete')) return;
    if (!t.closest('.workspace, .topbar')) return;
    if (!t.closest('.sidebar, .op-panel')) { setAwake(false); return; }
    let back = false;
    const again = () => { back = true; }, over = () => {
      for (const kind of ['pointerup', 'pointercancel']) removeEventListener(kind, over, true);
      setTimeout(() => { dock.removeEventListener('focusin', again); if (!back) setAwake(false); });  // after its click
    };
    dock.addEventListener('focusin', again);
    for (const kind of ['pointerup', 'pointercancel']) addEventListener(kind, over, true);
  }, true);

  // -- Tabs ---------------------------------------------------------------------

  // Input: key (string)
  // Output: void
  // Processing: Show a tab, opening an agent's tab first when it has none.
  function show(key) {
    if (key !== ALL && key !== WHITEBOARD && !ui.tabs.includes(key)) ui.tabs.push(key);
    ui.active = key;
    ui.open = true;
    save('plovane-chat-tabs', ui.tabs);
    save('plovane-chat-active', ui.active);
    save('plovane-chat-open', true);
    if (key !== ALL && key !== WHITEBOARD) poll(key);
    render();
  }

  // Input: key (string)
  // Output: void
  // Processing: Close an agent's tab; the conversation stays in All.
  function close(key) {
    ui.tabs = ui.tabs.filter(t => t !== key);
    if (ui.active === key) ui.active = ALL;
    save('plovane-chat-tabs', ui.tabs);
    save('plovane-chat-active', ui.active);
    render();
  }

  // Input: name (string)
  // Output: void
  // Processing: Start a prompt to one agent from the All tab by writing /name in the box.
  function address(name) {
    if (ui.active !== ALL && ui.active !== name) { show(name); input.focus(); return; }
    const rest = input.value.replace(/^[/@][^\s/]+\s*/, '');
    input.value = name === tabTarget() ? rest : `/${name} ${rest}`;
    input.dispatchEvent(new Event('input'));
    input.focus();
    input.setSelectionRange(input.value.length, input.value.length);
    $('#autocomplete').hidden = true;  // the agent is chosen already
  }

  // Input: name (string)
  // Output: void
  // Processing: A double-click in the roster: open the agent's own tab, and take back the /name its first click wrote (the tab already says who it is for).
  // Changed by: Claude Code
  // Date: 2026-12-23
  function openFromRoster(name) {
    const start = `/${name} `;
    if (input.value.startsWith(start)) input.value = input.value.slice(start.length);
    show(name);
    input.dispatchEvent(new Event('input'));
    input.focus();
  }

  // -- Server -------------------------------------------------------------------

  // Input: name (string)
  // Output: void
  // Processing: Redraw after a change, at most once per animation frame.
  let drawQueued = false;
  function redraw() {
    if (drawQueued) return;
    drawQueued = true;
    requestAnimationFrame(() => { drawQueued = false; render(); });
  }

  // Input: none
  // Output: void
  // Processing: Redraw the board soon, once, after an agent changes it.
  function refreshSoon() {
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(() => wb.refresh().then(redraw), 150);
  }

  // Input: c (object: a conversation), data (object: a server snapshot)
  // Output: boolean
  // Processing: Whether the chat was cleared in another window since the last look, and perhaps started again: it is shorter now, or has another event where the last one shown here was.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function startedOver(c, data) {
    const last = c.events.filter(e => e.id != null).pop();
    const now = last && (data.events || []).find(e => e.id === last.id);
    return data.next < c.next || Boolean(now && now.at !== last.at);
  }

  // Input: name (string), data (object)
  // Output: void
  // Processing: Apply one server snapshot for an agent: new events, grants, model and whether it is still working. A chat that was started again elsewhere is fetched from its beginning. When the turn it was working on ends in an error, what was typed goes back in the box.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function apply(name, data) {
    const c = convo(name);
    if (startedOver(c, data)) { c.events = []; c.next = 0; poll(name); return; }
    const fresh = (data.events || []).filter(e => e.id == null || e.id >= c.next);
    const failed = c.typed && !data.running && fresh.filter(e => e.role && e.role !== 'user').pop();
    if (failed && failed.role === 'error' && restore(c.typed, name)) failed.text = backInBox(failed.text);
    if (!data.running && (failed || !c.posting)) c.typed = '';  // a look at the chat while it is being sent says nothing about it yet
    if (c.loaded && fresh.some(e => e.role && e.role !== 'user')) setAwake(true);  // a reply opens the panel (not the history loaded with the page)
    c.events.push(...fresh);
    c.next = data.next;
    c.running = data.running;
    c.grants = data.grants || [];
    c.provider = data.provider || '';
    c.model = data.model || '';
    c.loaded = true;
    c.left = false;
    clearTimeout(c.timer);
    if (c.running) c.timer = setTimeout(() => poll(name), 700);
    if (fresh.some(e => e.role === 'tool' && e.changed)) refreshSoon();
    if (fresh.length || name === ui.active || ui.active === ALL) redraw();
  }

  // Input: name (string)
  // Output: Promise<void>
  // Processing: Fetch an agent's events from the last one seen, which shows whether it is still the same chat. An agent taken off the board while it works is no longer followed; sync looks at it again if it comes back.
  // Changed by: Claude Code
  // Date: 2026-12-25
  async function poll(name) {
    if (name === WHITEBOARD) return;
    const c = convo(name);
    if (!agentMap()[name]) {
      if (c.running) { c.running = false; c.left = true; redraw(); }
      return;
    }
    const since = c.events.length && c.next ? c.next - 1 : 0;
    try {
      apply(name, await wb.request(`agents/${encodeURIComponent(name)}/chat?since=${since}`));
    } catch (error) {
      if (c.running) { clearTimeout(c.timer); c.timer = setTimeout(() => poll(name), 2000); }
    }
  }

  // Input: name (string), text (string), typed (string)
  // Output: Promise<void>
  // Processing: Send what was typed to an agent; when it cannot answer now, or the message does not arrive, say why and leave the text in the box.
  async function deliver(name, text, typed) {
    const c = convo(name);
    if (c.running || c.sending) { note(name, `${name} is still answering. Your message is still in the box; send it when it finishes.`); return; }
    c.sending = following = true;
    try {
      if (needsKey(name)) await wb.loadProviders();  // it may have been added elsewhere
      if (needsKey(name)) { restore(typed, name); note(name, `${name} can't answer yet: it has no ${PROVIDERS[agentMap()[name].provider] || 'AI'} key.`, { key: true }); return; }
      if (input.value.trim() === typed) { input.value = ''; input.dispatchEvent(new Event('input')); }
      await sendTo(name, text, typed);
    } finally { c.sending = false; }
  }

  // Input: typed (string), name (string)
  // Output: string
  // Processing: What was typed to someone, as it has to be written now: with their name in front when another tab is open, since the open tab says who a plain message goes to.
  // Changed by: Claude Code
  // Date: 2026-12-24
  function addressed(typed, name) {
    const to = route(typed.trim());
    return !to || to.to === name ? typed : `/${name === WHITEBOARD ? 'atlas' : name} ${typed}`;
  }

  // Input: typed (string), name (string: who it was for)
  // Output: boolean
  // Processing: Put text that was not answered back in the prompt box, still for the same agent, unless something newer was typed there; whether it is there now.
  // Changed by: Claude Code
  // Date: 2026-12-24
  function restore(typed, name) {
    const text = addressed(typed, name);
    if (input.value.trim()) return input.value.trim() === text.trim();
    input.value = text;
    input.dispatchEvent(new Event('input'));
    $('#autocomplete').hidden = true;
    return true;
  }

  // Input: text (string)
  // Output: string
  // Processing: A reason with the news that the message can be sent again from the box.
  // Changed by: Claude Code
  // Date: 2026-12-24
  function backInBox(text) { return `${text}${/[.!?]$/.test(text) ? '' : '.'} Your message is back in the box.`; }

  // Input: typed (string), name (string: who it was for), reason (string)
  // Output: string
  // Processing: Put text that was not answered back in the box; the reason to show, which says so only when it is there.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function giveBack(typed, name, reason) { return restore(typed, name) ? backInBox(reason) : reason; }

  // Input: name (string), text (string), typed (string: the whole line, with the agent's name)
  // Output: Promise<boolean>
  // Processing: Send one agent a message and start polling for its reply; false when it did not arrive, and then what was typed goes back in the box and the chat says so. A missing key is flagged, so the chat offers to add one.
  // Changed by: Claude Code
  // Date: 2026-12-25
  async function sendTo(name, text, typed) {
    const c = convo(name);
    await poll(name);  // what was said in another window comes before this message
    c.typed = typed;
    c.posting = true;
    try {
      const answer = await wb.request(`agents/${encodeURIComponent(name)}/chat`, { method: 'POST', body: JSON.stringify({ message: text }) });
      c.posting = false;
      apply(name, answer);
      return true;
    } catch (error) {
      c.posting = false;
      c.events.push({ role: 'user', text, at: new Date().toISOString() });
      c.typed = '';
      note(name, giveBack(typed, name, error.message), { key: noKey(error) });
      return false;
    }
  }

  // Input: name (string), text (string)
  // Output: void
  // Processing: Show an error line in one conversation (kept only in this browser).
  function note(name, text, extra = {}) {
    convo(name).events.push({ role: 'error', text, at: new Date().toISOString(), ...extra });
    redraw();
  }

  // Input: name (string)
  // Output: Promise<void>
  // Processing: Forget a conversation, on the server for an agent.
  async function clear(name) {
    if (name === WHITEBOARD) {
      whiteboard.events = [];
      whiteboard.next = 0;
      save('plovane-chat-whiteboard', []);
      redraw();
      return;
    }
    try {
      await wb.request(`agents/${encodeURIComponent(name)}/chat`, { method: 'DELETE' });
      Object.assign(convo(name), { events: [], next: 0 });
      redraw();
    } catch (error) { note(name, error.message); }
  }

  // The whiteboard AI's turns come from whiteboard.js as "plovane:prompt" events.
  document.addEventListener('plovane:prompt', ({ detail }) => {
    const at = new Date().toISOString();
    const add = event => whiteboard.events.push({ at, ...event });
    // Confirmed in the dialog or here: the other Confirm button goes away.
    if (detail.status === 'done' && detail.run_id) whiteboard.events.forEach(e => { if (e.run_id === detail.run_id) Object.assign(e, { needs_confirmation: false, ok: true, run_id: null }); });
    if (detail.status === 'sent') { add({ role: 'user', text: detail.prompt }); whiteboard.running = true; }
    else if (detail.status === 'done') { add({ role: 'assistant', text: detail.text, commands: detail.commands }); whiteboard.running = false; }
    else if (detail.status === 'needs_confirmation') {
      add({ role: 'assistant', text: detail.text });
      add({ role: 'tool', needs_confirmation: true, command: (detail.commands || []).join('; '), run_id: detail.run_id });
      whiteboard.running = false;
    } else if (detail.status === 'error') {
      add({ role: 'error', text: detail.text, key: !!detail.key });
      whiteboard.running = false;
      if (detail.key) ui.open = true;  // so the "Add a key…" button is on screen
    }
    if (detail.status !== 'sent') setAwake(true);  // the answer opens the panel
    whiteboard.events = whiteboard.events.slice(-80);
    whiteboard.next = whiteboard.events.length;
    save('plovane-chat-whiteboard', whiteboard.events.filter(e => !e.run_id));
    redraw();
  });

  // -- Autopilot ----------------------------------------------------------------

  const PILOT_STATES = { planning: 'Planning', running: 'Working', needs_you: 'Needs you', done: 'Done', failed: 'Stopped by an error', stopped: 'Stopped' };
  const WORKER_STATES = { waiting: '○ waiting', working: '◐ working', done: '● done', blocked: '⚠ blocked' };

  // Input: job (object)
  // Output: string
  // Processing: The autopilot card: the task, each agent with what it owns and its state, Atlas's messages, and the question waiting for the person, with where to answer it. renderLog fills in the seconds.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function pilotHtml(job) {
    const live = job.state === 'planning' || job.state === 'running';
    const workers = (job.workers || []).map(w => `<li class="ap-${esc(w.state)}"><b>${esc(w.name)}</b><span>${esc(WORKER_STATES[w.state] || w.state)}</span>
      <small>${esc(w.goal)} · ${esc((w.paths || []).map(p => p || 'whole project').join(', '))}${w.after && w.after.length ? ` · after ${esc(w.after.map(a => job.workers[a] && job.workers[a].name).join(', '))}` : ''}</small></li>`).join('');
    const said = (job.messages || []).slice(-6).map(m => `<p>${format(m.text)}</p>`).join('');
    const ask = job.state === 'needs_you' && job.question ? `<div class="ap-ask">Atlas asks: ${format(job.question.text)}<small>${pilot.on ? 'Type your answer below.' : 'Turn ✦ Autopilot on to answer.'}</small></div>` : '';
    return `<div class="ap-card ap-${esc(job.state)}"><header>${avatar(WHITEBOARD)}<b>Atlas · Autopilot</b><span>${esc(PILOT_STATES[job.state] || job.state)} · <span data-ap-seconds></span> s</span>
      ${live || job.state === 'needs_you' ? '<button type="button" data-ap-stop>Stop</button>' : ''}</header>
      <div class="ap-task">${esc(job.task)}</div>${workers ? `<ul class="ap-workers">${workers}</ul>` : ''}${said}${ask}</div>`;
  }

  // Input: error (Error)
  // Output: string
  // Processing: Why Autopilot refused something. When the job shown here is no longer the server's (Plovane was started again, or another window answered or started one), it is dropped and the server's latest is fetched.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function pilotRefused(error) {
    if (error.code !== 'NOT_FOUND' && error.code !== 'CONFLICT') return error.message;
    pilot.job = null;
    pilotPoll();
    return error.code === 'CONFLICT' ? error.message : 'Autopilot no longer has that job, because Plovane was started again since. Describe the task again to start a new one.';
  }

  // Input: text (string), typed (string)
  // Output: Promise<void>
  // Processing: A message while autopilot is on: the answer to Atlas's question, or a new job. One that does not arrive stays in the chat with the reason, and comes back to the box as it was typed.
  // Changed by: Claude Code
  // Date: 2026-12-25
  async function pilotSend(text, typed = text) {
    try {
      const job = pilot.job;
      const data = job && job.state === 'needs_you'
        ? await wb.request(`autopilot/${job.id}/answer`, { method: 'POST', body: JSON.stringify({ text }) })
        : await wb.request('autopilot', { method: 'POST', body: JSON.stringify({ task: text }) });
      pilot.job = data;
      pilotPoll();
    } catch (error) {
      whiteboard.events.push({ role: 'user', text, at: new Date().toISOString() });
      note(WHITEBOARD, giveBack(typed, WHITEBOARD, pilotRefused(error)), { key: noKey(error) });
      pilot.back = input.value.trim() === addressed(typed, WHITEBOARD).trim();
    }
    redraw();
  }

  // Input: action (string)
  // Output: Promise<void>
  // Processing: Stop the running job.
  // Changed by: Claude Code
  // Date: 2026-12-25
  async function pilotAct(action) {
    if (!pilot.job) return;
    try { pilot.job = await wb.request(`autopilot/${pilot.job.id}/${action}`, { method: 'POST', body: '{}' }); }
    catch (error) { note(WHITEBOARD, pilotRefused(error)); }
    redraw();
  }

  // Input: none
  // Output: Promise<void>
  // Processing: Fetch the latest job and keep polling while it is planning or running. A job the server no longer has is dropped with a word about it, unless it had ended.
  // Changed by: Claude Code
  // Date: 2026-12-25
  async function pilotPoll() {
    clearTimeout(pilot.timer);
    const job = pilot.job;
    try {
      const data = await wb.request(job ? `autopilot/${job.id}` : 'autopilot');
      if (pilot.job !== job) return;  // answered, stopped or replaced meanwhile
      if (data) pilot.job = data;
    } catch (error) {
      const open = job && pilot.job === job && ['planning', 'running', 'needs_you'].includes(job.state);
      if (open && error.code === 'NOT_FOUND') note(WHITEBOARD, pilotRefused(error));  // after other errors the next poll tries again
    }
    redraw();
    if (pilot.job && (pilot.job.state === 'planning' || pilot.job.state === 'running')) pilot.timer = setTimeout(pilotPoll, 1200);
  }
  if (pilot.on) setTimeout(pilotPoll, 0);

  // -- Sending ------------------------------------------------------------------

  // Input: event (Event)
  // Output: void
  // Processing: Take the prompt when it is for an agent or starts with /whiteboard; leave commands and plain whiteboard prompts to whiteboard.js.
  function intercept(event) {
    const text = input.value.trim();
    if (!text) return;
    if (event.type === 'keydown' && $('#autocomplete .active') && !$('#autocomplete').hidden) return;  // Enter picks the highlighted suggestion
    const routed = route(text);
    if (routed && routed.text && forPilot(routed)) {
      event.preventDefault();
      event.stopImmediatePropagation();
      $('#autocomplete').hidden = true;
      input.value = '';
      input.dispatchEvent(new Event('input'));
      ui.open = true;
      pilotSend(routed.text, text);
      render();
      return;
    }
    if (!routed || (routed.to === WHITEBOARD && !routed.prefixed)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    $('#autocomplete').hidden = true;
    if (routed.unknown) { note(ui.active === ALL ? WHITEBOARD : ui.active, `No agent called ${routed.unknown}. /agent add ${routed.unknown} places one.`); return; }
    if (routed.text && routed.to !== WHITEBOARD) { ui.open = true; deliver(routed.to, routed.text, text); render(); return; }
    if (routed.text && wb.planning) { note(WHITEBOARD, 'The whiteboard AI is still working. Your message is still in the box; send it when it finishes.'); return; }
    input.value = '';
    input.dispatchEvent(new Event('input'));
    if (!routed.text) { show(routed.to); input.focus(); return; }  // "/name" alone opens its tab
    ui.open = true;
    wb.plan(routed.text, text);  // a request that fails comes back to the box as it was typed
    render();
  }
  // Capture phase, so this runs before whiteboard.js treats the text as a command or a planner prompt.
  document.addEventListener('keydown', e => {
    if (e.target === input && e.key === 'Enter' && !e.shiftKey && !e.isComposing) intercept(e);
  }, true);
  document.addEventListener('click', e => { if (e.target.closest('#send-prompt')) intercept(e); }, true);

  // Agents in the "/" suggestions, above the commands.
  input.addEventListener('input', () => {
    if (pilot.back && !(route(input.value.trim()) || {}).prefixed) pilot.back = false;  // written anew: /atlas means the drawing again
    renderTarget();
    const match = input.value.match(/^([/@])([^\s/]*)$/);
    const box = $('#autocomplete');
    if (!match || !box) return;
    const q = match[2].toLowerCase();
    const names = [WHITEBOARD, ...agentNames()].filter(n => n.toLowerCase().startsWith(q)).slice(0, 6);
    if (!names.length) return;
    $$('.dc-suggest', box).forEach(n => n.remove());
    box.insertAdjacentHTML('afterbegin', names.map(n => `<button class="dc-suggest" data-example="/${esc(n)} "><span>/${esc(n)} <small>${n === WHITEBOARD ? 'Change the drawing' : `Talk to ${esc(n)} · ${esc(runsOn(n))}`}</small></span><small>↵</small></button>`).join(''));
    $$('.dc-suggest', box).forEach(b => { b.onclick = e => { e.stopPropagation(); input.value = b.dataset.example; box.hidden = true; renderTarget(); input.focus(); }; });
    box.hidden = false;
  });

  // -- Right-click menu ---------------------------------------------------------

  // Input: target (Element)
  // Output: string
  // Processing: The agent a right-clicked element stands for: a bubble, card, canvas block, roster row or tab.
  function agentAt(target) {
    const tagged = target.closest('[data-agent]');
    if (tagged && (tagged.closest('.dock-chat') || tagged.classList.contains('agent-bubble'))) return tagged.dataset.agent;
    const card = target.closest('.agent-card');
    if (card) return findAgent($('b', card)?.textContent || '');
    const block = target.closest('#blocks [data-block]');
    if (block) return Object.values(agentMap()).find(a => a.block === block.dataset.block)?.name || '';
    return '';
  }

  // Input: name (string), x (number), y (number)
  // Output: void
  // Processing: Open the menu for one agent (or the whiteboard AI) at the pointer.
  function openMenu(name, x, y) {
    const item = (action, label, hint = '') => `<button type="button" role="menuitem" data-menu="${action}">${label}${hint ? `<small>${hint}</small>` : ''}</button>`;
    const wbItems = item('tab', 'Open chat in new tab') + item('clear', 'New chat', 'forget this conversation');
    const agentItems = item('tab', 'Open chat in new tab') + item('address', 'Message in All', `/${esc(name)}`) +
      '<hr>' + item('clone', 'Duplicate agent', 'same AI, model and access') + item('permissions', 'Permissions…') +
      item('clear', 'New chat', 'forget this conversation');
    menu.innerHTML = `<div class="dc-menu-head">${avatar(name)}<b>${esc(name === WHITEBOARD ? 'Whiteboard AI' : name)}</b></div>${name === WHITEBOARD ? wbItems : agentItems}`;
    menu.dataset.agent = name;
    menu.hidden = false;
    const { width, height } = menu.getBoundingClientRect();
    menu.style.left = `${Math.min(x, innerWidth - width - 8)}px`;
    menu.style.top = `${Math.min(y, innerHeight - height - 8)}px`;
    $('button', menu)?.focus();
  }

  document.addEventListener('contextmenu', e => {
    const name = agentAt(e.target);
    if (!name || (name !== WHITEBOARD && !agentMap()[name])) return;
    e.preventDefault();
    e.stopPropagation();
    openMenu(name, e.clientX, e.clientY);
  }, true);

  menu.addEventListener('click', e => {
    const action = e.target.closest('[data-menu]')?.dataset.menu;
    const name = menu.dataset.agent;
    menu.hidden = true;
    if (action === 'tab') show(name);
    else if (action === 'address') { show(ALL); address(name); }
    else if (action === 'clone') wb.runCommand(`/agent clone ${wb.quoteArg(name)}`);
    else if (action === 'permissions' && studio().permissions) studio().permissions(name);
    else if (action === 'clear') clear(name);
  });
  document.addEventListener('pointerdown', e => { if (!menu.hidden && !menu.contains(e.target)) menu.hidden = true; }, true);

  // -- Clicks inside the chat ---------------------------------------------------

  root.addEventListener('click', e => {
    const closeTab = e.target.closest('[data-dc-close]');
    if (closeTab) { e.stopPropagation(); close(closeTab.dataset.dcClose); return; }
    const tab = e.target.closest('.dc-tab');  // not [data-tab]: the log has one too, and its buttons must keep working
    if (tab) { show(tab.dataset.tab); return; }
    const member = e.target.closest('.dc-member');
    if (member) {
      // The first click can redraw the roster, and then the browser sends no dblclick here, so count the clicks instead.
      if (e.detail > 1) { openFromRoster(member.dataset.agent); return; }
      if (!isOpen()) { ui.open = true; render(); }
      address(member.dataset.agent);
      return;
    }
    const run = e.target.closest('[data-dc-run]');
    if (run) { wb.runCommand(run.dataset.dcRun); return; }
    const plan = e.target.closest('[data-dc-plan]');
    if (plan) { wb.applyPlan(plan.dataset.dcPlan, true); return; }
    if (e.target.closest('[data-ap-stop]')) { pilotAct('stop'); return; }
    const action = e.target.closest('[data-dc]')?.dataset.dc;
    if (action === 'autopilot') {
      pilot.on = !pilot.on;
      save('plovane-autopilot', pilot.on);
      if (pilot.on) { if (ui.active !== ALL && ui.active !== WHITEBOARD) show(WHITEBOARD); pilotPoll(); }
      wb.toast(pilot.on ? 'Autopilot on: describe what to build, and Atlas plans it for your agents.' : 'Autopilot off: messages go to Atlas, which only draws.');
      render();
      return;
    }
    if (action === 'toggle') { ui.open = !isOpen(); save('plovane-chat-open', ui.open); render(); }
    else if (action === 'place') moveTo(ui.place === 'bottom' ? 'right' : 'bottom');
    else if (action === 'clear') clear(ui.active === ALL ? WHITEBOARD : ui.active);
    else if (action === 'grant') wb.runCommand(`/agent grant ${wb.quoteArg(ui.active)} . --mode read-write`);
    else if (action === 'keys') wb.showConnections();
    else if (action === 'new-agent' && studio().newAgent) studio().newAgent();
    else if (action === 'add-tab') {
      const box = e.target.closest('[data-dc]').getBoundingClientRect();
      const names = agentNames().filter(n => !ui.tabs.includes(n));
      if (!names.length) { if (agentNames().length || !studio().newAgent) wb.toast('Every agent already has a tab.'); else studio().newAgent(); return; }
      menu.innerHTML = '<div class="dc-menu-head"><b>Open a chat with</b></div>' +
        names.map(n => `<button type="button" role="menuitem" data-open="${esc(n)}">${avatar(n)}${esc(n)}<small>${esc(runsOn(n))}</small></button>`).join('');
      menu.hidden = false;
      menu.style.left = `${box.left}px`;
      menu.style.top = `${Math.max(8, box.top - menu.getBoundingClientRect().height - 6)}px`;
    }
  });
  menu.addEventListener('click', e => {
    const open = e.target.closest('[data-open]');
    if (open) { menu.hidden = true; show(open.dataset.open); }
  });
  // Clicking an agent in the side bar's Agents list opens its tab.
  document.addEventListener('click', e => {
    const card = e.target.closest('.agent-card');
    if (!card || e.target.closest('button')) return;
    const name = findAgent($('b', card)?.textContent || '');
    if (name) show(name);
  });
  $('#provider-select')?.addEventListener('change', redraw);
  // An agent's bubble dropped on the prompt panel (agent-studio.js): write to that agent.
  window.addEventListener('plovane:address-agent', ({ detail }) => { if (agentMap()[detail.agent]) address(detail.agent); });

  // -- Keeping current ----------------------------------------------------------

  // Input: none
  // Output: void
  // Processing: Drop removed tabs and poll only the active conversation (or every conversation in All), and an agent that was working when it left the board and is back. What was being typed to an agent that is gone keeps its name in front, so it does not go to Atlas instead.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function sync() {
    if (!wb.board) return;
    const names = agentNames();
    const before = ui.tabs.length;
    ui.tabs = ui.tabs.filter(n => names.includes(n));
    if (ui.active !== ALL && ui.active !== WHITEBOARD && !names.includes(ui.active)) {
      const lead = `@${ui.active} `, written = route(input.value.trim());
      ui.active = ALL;
      if (written && written.text && !written.prefixed) {
        const at = [input.selectionStart, input.selectionEnd].map(n => n + lead.length);
        input.value = lead + input.value;
        input.setSelectionRange(...at);
      }
    }
    if (ui.tabs.length !== before) save('plovane-chat-tabs', ui.tabs);
    names.forEach(n => { const c = convo(n); if (!c.running && (c.left || ui.active === ALL || ui.active === n)) poll(n); });
    redraw();
  }

  mount();
  render();
  const boot = setInterval(() => { if (!wb.board) return; clearInterval(boot); sync(); }, 200);
  // Live events say when an agent did something; the slow check covers what they miss. Hidden tabs stay quiet.
  let soon = null;
  document.addEventListener('plovane:event', ({ detail }) => { if (detail.kind !== 'agent') return; clearTimeout(soon); soon = setTimeout(sync, 400); });
  // An agent placed or gone with an undo, or deleted on the board, raises no event of its own.
  let shown = '';
  document.addEventListener('plovane:board', () => { const now = agentNames().join('\n'); if (now !== shown) { shown = now; sync(); } });
  let ticks = 0;
  setInterval(() => { if (!document.hidden && (!wb.live || ++ticks % 5 === 0)) sync(); }, 3000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) sync(); });
  document.addEventListener('plovane:bars', size);
  // For whiteboard.js, which sends Atlas's messages, and secret-box.js, which answers requests to set up the AI.
  window.PlovaneChat = { addressed: typed => addressed(typed, WHITEBOARD), giveBack: (typed, reason) => giveBack(typed, WHITEBOARD, reason), get toAgent() { return tabTarget() !== WHITEBOARD; } };
})();
