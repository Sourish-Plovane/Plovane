/*
Input: fetch() and EventSource calls the whiteboard and CLI make to /api/v1/whiteboard/*
Output: Replies in the backend's {ok, data, error} envelope, with no server running
Processing: Replays replies recorded from the real Plovane server (fixtures.js), and applies the
  common board edits (/block add, /connect, /sketch, /block rename, /block delete, undo/redo,
  plain-English prompts) to an in-memory copy of the board so the demo feels alive.
Changed by: Claude Code
Date: 2026-12-03
*/

(() => {
  // The CLI runs in an iframe. When it can reach the whiteboard page, it shares that page's board.
  try {
    if (window.parent !== window && window.parent.PlovaneDemo) {
      window.PlovaneDemo = window.parent.PlovaneDemo;
      install(window.PlovaneDemo);
      return;
    }
  } catch (_) { /* file:// iframes cannot see the parent; fall through to a local copy */ }

  const F = window.PLOVANE_FIXTURES || {};
  const clone = v => JSON.parse(JSON.stringify(v));
  const base = clone((F['GET board'] || {}).data || {});
  const demo = {
    data: base,
    undo: [],
    redo: [],
    seq: base.seq || 1,
    listeners: new Set(),
    files: {},
    plans: {},
    chats: {},
    handle,
  };
  window.PlovaneDemo = demo;
  install(demo);

  // ---- helpers -------------------------------------------------------------

  // Python's json.dumps(sort_keys=True) layout, so request bodies match the recorded keys.
  function pyJson(v) {
    if (v === null || typeof v !== 'object') return JSON.stringify(v);
    if (Array.isArray(v)) return `[${v.map(pyJson).join(', ')}]`;
    return `{${Object.keys(v).sort().map(k => `${JSON.stringify(k)}: ${pyJson(v[k])}`).join(', ')}}`;
  }
  const ok = data => ({ ok: true, data, error: null });
  const fail = (code, message) => ({ ok: false, data: null, error: { code, message } });
  const slug = s => String(s).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'block';
  const blocks = () => demo.data.board.blocks;
  const empty = () => ({ added: [], changed: [], removed: [] });

  function snapshot() {
    demo.undo.push(clone(demo.data));
    if (demo.undo.length > 50) demo.undo.shift();
    demo.redo = [];
  }

  function emit(type, payload) {
    demo.seq += 1;
    demo.data.seq = demo.seq;
    for (const fn of demo.listeners) {
      try { fn(type, payload); } catch (_) { /* a closed page */ }
    }
  }

  function findBlock(ref) {
    if (!ref) return null;
    const r = String(ref).replace(/^["']|["']$/g, '');
    const all = blocks();
    if (all[r]) return all[r];
    if (all[slug(r)]) return all[slug(r)];
    return Object.values(all).find(b => b.name.toLowerCase() === r.toLowerCase()) || null;
  }

  // Place a new top-level block to the right of the others on its layer.
  function placeFor(layer, w, h) {
    const same = Object.values(blocks()).filter(b => b.layer === layer && !b.parent);
    const maxX = same.reduce((m, b) => Math.max(m, b.x + b.w), 0);
    const y = same.length ? Math.min(...same.map(b => b.y)) : 230;
    return { x: maxX + 40, y, w, h };
  }

  const KIND_LAYER = { agent: 0, service: 1, server: 1, database: 1, external: 1, queue: 1, endpoint: 1, folder: 2, file: 3, function: 4, note: 1 };
  const KIND_PRESET = { service: { fill: '#E8F0FE', border: '#1A73E8', icon: 'server', radius: 12 }, database: { fill: '#E6F4EA', border: '#188038', icon: 'database', radius: 12 }, external: { fill: '#FEF7E0', border: '#F9AB00', icon: 'globe', radius: 12 } };

  function addBlock(kind, name, extra = {}) {
    let id = slug(name);
    while (blocks()[id]) id += '-2';
    const layer = extra.layer ?? KIND_LAYER[kind] ?? 1;
    const pos = placeFor(layer, 200, 100);
    const block = { id, kind, name, layer, parent: null, path: null, preset: kind, status: 'planned', style: {}, symbol: null, meta: { sketch: true, demo: true }, ...pos, ...extra };
    blocks()[id] = block;
    demo.data.absolute[id] = [block.x, block.y];
    demo.data.block_styles[id] = KIND_PRESET[kind] || KIND_PRESET.service;
    return block;
  }

  function addArrow(from, to, type = 'calls', label = null, endpoint = null) {
    const id = `${from.id}-to-${to.id}`;
    const style = label ? { label } : {};
    demo.data.board.arrows[id] = { id, source: from.id, target: to.id, type, status: 'planned', endpoint, meta: { demo: true }, style };
    demo.data.arrows = demo.data.arrows.filter(a => a.id !== id);
    demo.data.arrows.push({ id, from: from.id, to: to.id, type, status: 'planned', endpoint, meta: { demo: true }, style: { color: '#7C4DFF', curve: 'straight', dash: 0, head: 'open', width: 1.5, ...style } });
    return id;
  }

  function removeBlock(b) {
    delete blocks()[b.id];
    delete demo.data.absolute[b.id];
    for (const [id, a] of Object.entries(demo.data.board.arrows)) if (a.source === b.id || a.target === b.id) delete demo.data.board.arrows[id];
    demo.data.arrows = demo.data.arrows.filter(a => a.from !== b.id && a.to !== b.id);
    for (const child of Object.values(blocks())) if (child.parent === b.id) removeBlock(child);
  }

  // Split a command into words, keeping "quoted phrases" together.
  function words(text) {
    return (text.match(/"[^"]*"|'[^']*'|\S+/g) || []).map(w => w.replace(/^["']|["']$/g, ''));
  }

  // ---- slash commands that change the board ----------------------------------

  function runCommand(command) {
    const text = command.trim();
    const recorded = F[`POST command ${pyJson({ command: text })}`];
    if (recorded) return clone(recorded);

    const w = words(text);
    const head = `${w[0] || ''} ${w[1] || ''}`.trim();
    const changes = { blocks: empty(), arrows: empty() };

    if (head === '/block add' || head === '/block put') {
      const kind = w[2] || 'service', name = w[3] || `New ${kind}`;
      snapshot();
      const b = addBlock(kind, name);
      changes.blocks.added.push(b.id);
      return ok({ changes, result: { block: b.id, kind, name } });
    }
    if (w[0] === '/connect' || head === '/arrow put') {
      const arrowAt = w.indexOf('->');
      const from = findBlock(w.slice(w[0] === '/connect' ? 1 : 2, arrowAt).join(' '));
      const toEnd = w.findIndex((x, i) => i > arrowAt && x.startsWith('--'));
      const to = findBlock(w.slice(arrowAt + 1, toEnd < 0 ? undefined : toEnd).join(' '));
      if (!from || !to) return fail('NOT_FOUND', 'no such block. Try a name from the board, like "Payments API".');
      const type = w[w.indexOf('--type') + 1] && w.includes('--type') ? w[w.indexOf('--type') + 1] : 'calls';
      const endpoint = w.includes('--endpoint') ? w[w.indexOf('--endpoint') + 1] : null;
      snapshot();
      changes.arrows.added.push(addArrow(from, to, type, endpoint, endpoint));
      return ok({ changes, result: { from: from.id, to: to.id, type } });
    }
    if (w[0] === '/sketch') {
      snapshot();
      for (const part of text.slice(7).split(';').map(s => s.trim()).filter(Boolean)) {
        const pw = words(part);
        if (pw.includes('->')) {
          const i = pw.indexOf('->');
          const from = findBlock(pw.slice(0, i).join(' ')), to = findBlock(pw[i + 1]);
          if (from && to) changes.arrows.added.push(addArrow(from, to, 'calls', pw[i + 2] || null));
        } else if (pw.length >= 2) {
          const existing = findBlock(pw.slice(1).join(' '));
          if (!existing) changes.blocks.added.push(addBlock(pw[0], pw.slice(1).join(' ')).id);
        }
      }
      return ok({ changes, result: { sketched: changes.blocks.added.length + changes.arrows.added.length } });
    }
    if (head === '/block rename') {
      const b = findBlock(w[2]);
      if (!b) return fail('NOT_FOUND', `no block called ${w[2]}`);
      snapshot();
      b.name = w[3] || b.name;
      changes.blocks.changed.push(b.id);
      return ok({ changes, result: { block: b.id, name: b.name } });
    }
    if (head === '/block delete') {
      const b = findBlock(w.slice(2).join(' '));
      if (!b) return fail('NOT_FOUND', `no block called ${w.slice(2).join(' ')}`);
      snapshot();
      removeBlock(b);
      changes.blocks.removed.push(b.id);
      return ok({ changes, result: { deleted: b.id } });
    }
    if (head === '/agent add') {
      const name = w[2] || 'helper';
      snapshot();
      const b = addBlock('agent', name, { id: `agent-${slug(name)}`, layer: 0 });
      demo.data.board.agents[name] = { name, grants: [], kind: 'agent' };
      changes.blocks.added.push(b.id);
      return ok({ changes, notes: [`${name} added. Grant it a folder with /agent grant ${name} src/ --mode read`], result: { agent: name } });
    }
    if (head === '/project describe') {
      demo.data.about = w.slice(2).join(' ');
      demo.data.board.view.about = demo.data.about;
      return ok({ changes: {}, result: { about: demo.data.about } });
    }
    if (w[0] === '/undo' || w[0] === '/redo') return history(w[0].slice(1));
    if (w[0] === '/snapshot') return ok({ changes: {}, result: { saved: slug(w[1] || 'snapshot'), path: `.plovane/snapshots/${slug(w[1] || 'snapshot')}.json` } });
    if (w[0] === '/open') {
      const path = w[1];
      if (demo.files[path] != null) return ok({ changes: {}, result: { path, content: demo.files[path] } });
    }
    if (w[0] === '/rank' || w[0] === '/find' || w[0] === '/suggest') {
      return ok({ changes: {}, result: { query: w.slice(1).join(' '), results: LIBRARY_HITS } });
    }

    // Anything else: a friendly, clearly-labelled demo reply.
    return ok({ changes: {}, notes: ['Demo mode: this command was not run because there is no backend. It works in the real app.'], result: { command: text, demo: true } });
  }

  const LIBRARY_HITS = [
    { block_id: 'psf_requests:retry_session', name: 'retry_session', language: 'python', score: 0.94, comments: 'A requests.Session that retries 5xx with exponential back-off.' },
    { block_id: 'pallets_flask:rate_limit', name: 'rate_limit', language: 'python', score: 0.91, comments: 'Token-bucket limiter as a Flask decorator.' },
    { block_id: 'stripe_python:idempotency_key', name: 'idempotency_key', language: 'python', score: 0.88, comments: 'Adds an idempotency key so a retried charge is never billed twice.' },
  ];

  function history(which) {
    const from = which === 'undo' ? demo.undo : demo.redo;
    const to = which === 'undo' ? demo.redo : demo.undo;
    if (!from.length) return fail('CONFLICT', `nothing to ${which}`);
    to.push(clone(demo.data));
    demo.data = from.pop();
    return ok({ changes: { blocks: { added: [], changed: Object.keys(blocks()), removed: [] } }, result: { [which]: true } });
  }

  // ---- plain-English prompts --------------------------------------------------

  function planFor(prompt) {
    const p = prompt.trim();
    const m = p.match(/\b(?:add|create|build|make|wire up|set up|need)\s+(?:a|an|the|some)?\s*(.+?)(?:\s+(?:to|for|in|on|into|between|that|which)\b(.*))?$/i);
    const thing = (m ? m[1] : p).replace(/[.!?]$/, '').slice(0, 40).trim();
    const name = thing.replace(/\b\w/g, c => c.toUpperCase());
    const target = (m && m[2] && findBlock(m[2].replace(/^(the|a)\s+/i, '').trim())) || findBlock('payments-api') || Object.values(blocks()).find(b => b.kind === 'service');
    const kind = /db|database|store|cache|redis|postgres|ledger/i.test(thing) ? 'database' : /stripe|paypal|twilio|external|third.party/i.test(thing) ? 'external' : /agent|bot/i.test(thing) ? 'agent' : 'service';
    const commands = [`/block add ${kind} "${name}"`];
    if (target && kind !== 'agent') commands.push(`/connect "${target.name}" -> "${name}" --type calls`);
    return {
      plan_id: `plan_${Math.random().toString(36).slice(2, 10)}`,
      summary: `Add ${name} as a ${kind}${target && kind !== 'agent' ? ` and wire it to ${target.name}` : ''}. Two verified library blocks look reusable.`,
      commands,
      provider: 'anthropic',
      preview: { changes: { blocks: { added: [slug(name)], changed: [], removed: [] } } },
      library_candidates: LIBRARY_HITS.slice(0, 2),
      tokens: { input: 1840 + p.length * 3, output: 212 },
    };
  }

  // ---- agent chat ---------------------------------------------------------------

  function chatFor(agent) {
    demo.chats[agent] = demo.chats[agent] || { events: [], running: false };
    return demo.chats[agent];
  }
  function chatSnapshot(agent, since = 0) {
    const c = chatFor(agent);
    const grants = (demo.data.board.agents[agent] || {}).grants || [];
    return { agent, exists: true, grants, model: 'claude-demo', running: c.running, events: c.events.slice(since), next: c.events.length };
  }
  function chatSend(agent, message) {
    const c = chatFor(agent);
    const since = c.events.length;
    const push = (role, fields) => c.events.push({ id: c.events.length, role, at: new Date().toISOString(), ...fields });
    push('user', { text: message });
    c.running = true;
    const steps = [
      [700, () => push('assistant', { text: `On it. Reading \`src/payments\` first so I match the existing style.` })],
      [1500, () => push('tool', { command: '/find "charge_card"', ok: true, summary: '3 matches in billing.py and routes.py' })],
      [2300, () => push('tool', { command: '/rank "retry failed card charges" --k 3', ok: true, summary: 'Best match: psf_requests:retry_session (0.94)' })],
      [3200, () => { push('assistant', { text: `Done looking. My plan for **${message.slice(0, 60)}**:\n1. Reuse the verified \`retry_session\` block.\n2. Wrap \`charge_card\` with an idempotency key.\n3. Add a test in \`tests/\`.\n\nThis is a demo, so nothing was written.` }); c.running = false; }],
    ];
    steps.forEach(([ms, fn]) => setTimeout(fn, ms));
    return chatSnapshot(agent, since);
  }

  // ---- router ---------------------------------------------------------------------

  function handle(method, path, body) {
    const [route, query = ''] = path.split('?');
    const params = new URLSearchParams(query);
    const key = `${method} ${route}${body && Object.keys(body).length ? ' ' + pyJson(Object.fromEntries(Object.entries(body).filter(([k]) => k !== 'confirm'))) : ''}`;

    if (method === 'GET' && route === 'board') return ok(demo.data);
    if (method === 'GET' && route === 'board/file') return ok({ name: 'nebula-pay.plo', file: JSON.stringify({ plovane: 1, board: demo.data.board }, null, 2) });
    if (route === 'undo' || route === 'redo') return history(route);
    if (route === 'command') {
      const reply = runCommand(body.command || '');
      if (reply.ok && Object.keys(reply.data.changes || {}).length) emit('change', { actor: 'user', command: body.command, changes: reply.data.changes });
      return reply;
    }
    if (route === 'op') {
      if (body.op === 'file.save') {
        demo.files[body.args.path] = body.args.content;
        return ok({ changes: { files: [body.args.path] }, result: { changed: true, path: body.args.path } });
      }
      if (body.op === 'board.new') return ok({ changes: {}, result: { created: body.args.path } });
      if (F[key]) return clone(F[key]);
      if (body.op === 'code.open') {
        const recorded = F[`POST op ${pyJson({ args: { target: body.args?.target }, op: 'code.open' })}`];
        if (recorded) return clone(recorded);
      }
      return ok({ changes: {}, result: { demo: true } });
    }
    if (route === 'prompt/plan') {
      const plan = planFor(body.prompt || '');
      demo.plans[plan.plan_id] = plan;
      return ok(plan);
    }
    if (route === 'prompt/apply') {
      const plan = demo.plans[body.plan_id];
      if (!plan) return fail('NOT_FOUND', 'prompt plan expired or not found');
      const changes = { blocks: empty(), arrows: empty() };
      for (const c of plan.commands) {
        const r = runCommand(c);
        for (const part of ['blocks', 'arrows']) changes[part].added.push(...(r.data?.changes?.[part]?.added || []));
      }
      delete demo.plans[body.plan_id];
      emit('change', { actor: 'user', command: plan.commands.join(' ; '), changes });
      return ok({ changes, result: { commands: plan.commands } });
    }
    let m;
    if ((m = route.match(/^agents\/([^/]+)\/chat$/))) {
      const agent = decodeURIComponent(m[1]);
      if (method === 'GET') return ok(chatSnapshot(agent, +params.get('since') || 0));
      if (method === 'POST') return ok(chatSend(agent, body.message || ''));
      delete demo.chats[agent];
      return ok({ agent, reset: true });
    }
    if ((m = route.match(/^agents\/([^/]+)\/token$/))) return ok({ agent: decodeURIComponent(m[1]), token: 'plv_demo_not_a_real_token' });
    if (route === 'agent/run') {
      const id = `run_${Math.random().toString(36).slice(2, 8)}`;
      const name = body.agent || 'claude';
      setTimeout(() => emit('agent', { kind: 'agent', actor: name, run: id, type: 'started', provider: 'anthropic', model: 'claude-demo', prompt: body.prompt }), 300);
      setTimeout(() => emit('agent', { kind: 'agent', actor: name, run: id, type: 'step', command: '/find "charge"', ok: true }), 1400);
      setTimeout(() => emit('agent', { kind: 'agent', actor: name, run: id, type: 'finished', status: 'done', summary: 'Demo run finished. In the real app the agent edits the board live.' }), 3200);
      return ok({ id, agent: name, provider: 'anthropic', model: 'claude-demo', prompt: body.prompt, status: 'running', steps: [] });
    }
    if ((m = route.match(/^agent\/runs\/([^/]+)\/stop$/))) return ok({ id: m[1], status: 'stopped' });
    if ((m = route.match(/^providers\/([^/]+)\/key$/))) return ok({ provider: m[1], configured: true });
    if (route === 'traffic') return ok({ recorded: 1 });
    if (F[key]) return clone(F[key]);
    if (F[`${method} ${route}`]) return clone(F[`${method} ${route}`]);
    return ok({ demo: true });
  }

  // ---- wiring: fetch and EventSource ------------------------------------------------

  function install(api) {
    const realFetch = window.fetch.bind(window);
    window.fetch = async (input, init = {}) => {
      const url = typeof input === 'string' ? input : input.url;
      const at = url.indexOf('/api/v1/whiteboard/');
      if (at < 0) return realFetch(input, init);
      const path = url.slice(at + '/api/v1/whiteboard/'.length);
      const method = (init.method || 'GET').toUpperCase();
      let body = {};
      try { body = init.body ? JSON.parse(init.body) : {}; } catch (_) { body = {}; }
      // A short, varied pause so loading states and animations get a moment to show.
      await new Promise(r => setTimeout(r, method === 'GET' ? 60 : 180 + Math.random() * 220));
      const reply = api.handle(method, path, body);
      return new Response(JSON.stringify(reply), { status: reply.ok ? 200 : 400, headers: { 'Content-Type': 'application/json' } });
    };

    const RealES = window.EventSource;
    class DemoEventSource {
      constructor(url) {
        if (!String(url).includes('/api/v1/whiteboard/events')) return new RealES(url);
        this.url = url;
        this.readyState = 1;
        this.handlers = {};
        this.onerror = null;
        this.onmessage = null;
        this.listener = (type, payload) => this.fire(type, payload);
        api.listeners.add(this.listener);
        setTimeout(() => this.fire('hello', { demo: true }), 250);
      }
      addEventListener(type, fn) { (this.handlers[type] = this.handlers[type] || []).push(fn); }
      removeEventListener(type, fn) { this.handlers[type] = (this.handlers[type] || []).filter(f => f !== fn); }
      fire(type, payload) {
        const ev = { type, data: JSON.stringify({ at: new Date().toISOString(), board: 'whiteboard.plo', ...payload }) };
        (this.handlers[type] || []).forEach(fn => fn(ev));
        if (type === 'message' && this.onmessage) this.onmessage(ev);
      }
      close() { this.readyState = 2; api.listeners.delete(this.listener); }
    }
    window.EventSource = DemoEventSource;
  }
})();
