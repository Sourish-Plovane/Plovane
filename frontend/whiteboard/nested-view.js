/*
Input: A whiteboard block being zoomed into (flyInto in whiteboard.js); blocks drawn by /nested carry meta.nested {path, more, files, by}
Output: The inner level drawn on the board (GET diagram/nested/zoom, then POST diagram/nested/apply, once per path) and a small
  badge saying "Grouped by AI", "Grouped by folder", "Files" (a group opened to its files) or "Functions" (a file opened)
Processing: Only blocks with meta.nested.more do anything. The zoom reply says whether the nested_ai_drawing setting is on;
  when it is off (or the route is missing or refuses), the feature switches itself off and does nothing more. Each path is
  asked for once: the reply (or the failure) is cached, so zooming in again draws nothing twice.
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
(function (root) {
  'use strict';

  // Input: block (object)  Output: string|null  Processing: The group path to open when this block hides another level, else null.
  const pathToOpen = block => {
    const nested = block && block.meta && block.meta.nested;
    return nested && nested.more && typeof nested.path === 'string' && nested.path.trim() ? nested.path.trim() : null;
  };

  // Input: reply (object)  Output: string  Processing: "Files" or "Functions" for a level showing a group's files or a file's
  //   functions (no grouping involved); else "Grouped by AI" only when a model really grouped this level (as answered, or its
  //   answer repaired), else "Grouped by folder". Changed by: Claude Opus 5.5, 2026-12-22.
  const badgeText = reply => {
    if (reply && reply.kind === 'files') return 'Files';
    if (reply && reply.kind === 'functions') return 'Functions';
    return (reply && reply.mode === 'ai' && (reply.source === 'llm' || reply.source === 'repaired')) ? 'Grouped by AI' : 'Grouped by folder';
  };

  // Input: reply (object)  Output: boolean  Processing: Whether the server says the nested_ai_drawing setting is on.
  const settingOn = reply => !!(reply && reply.setting && reply.setting.on);

  /**
   * Input: options {fetch(url, init) -> Promise<Response-like>, api (string base, ".../api/v1/whiteboard"), headers() -> object,
   *   onApplied(reply, path) after a level is drawn, onShow(reply) each time a drawn level is zoomed into,
   *   onBadge(text, reply), onBusy(path) while a level is first drawn, onSkip(block) when the server would not draw it (all optional)}
   * Output: {open(block) -> Promise<object|null>|null, state()}
   * Processing: The zoom-in hook. open() answers null at once when it will not act (not a nested block, or the feature is
   *   off), so the caller zooms as usual; otherwise a promise of the level (null when the server refused, after onSkip).
   *   Each path is drawn once; zooming in again only shows it. Never throws.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function createNested(options) {
    const opts = options || {};
    const cache = new Map();   // path -> Promise<reply|null>
    let off = false;           // set once the server says the setting is off or the routes are missing
    const headers = () => Object.assign({ 'Content-Type': 'application/json' }, opts.headers ? opts.headers() : {});

    // Input: url (string), init (object)  Output: Promise<object|null>  Processing: The reply's data, or null on any failure; 404 turns the feature off.
    async function call(url, init) {
      let response;
      try { response = await opts.fetch(url, Object.assign({ headers: headers() }, init || {})); } catch (_) { return null; }
      if (!response) return null;
      if (response.status === 404 && !init) { off = true; return null; } // an older server without the routes
      let envelope = null;
      try { envelope = await response.json(); } catch (_) { return null; }
      if (!response.ok || !envelope || envelope.ok === false) return null;
      const data = envelope.data !== undefined ? envelope.data : envelope;
      return data && data.result && typeof data.result === 'object' ? data.result : data; // ops answer {changes, result}
    }

    // Input: path (string)  Output: Promise<object|null>  Processing: Ask for the level, stop when the setting is off, else draw it and show the badge.
    async function draw(path) {
      const where = encodeURIComponent(path);
      const level = await call(`${opts.api}/diagram/nested/zoom?where=${where}`);
      if (!level) return null;
      if (!settingOn(level)) { off = true; return null; }
      const applied = await call(`${opts.api}/diagram/nested/apply`, { method: 'POST', body: JSON.stringify({ where: path }) });
      if (!applied) return null;
      if (opts.onApplied) { try { await opts.onApplied(applied, path); } catch (_) { /* the drawing is done; a refresh failure is not ours to report */ } }
      return applied;
    }

    // Input: reply (object|null), block (object)  Output: object|null  Processing: Show a drawn level (fly there, badge) or hand the zoom back.
    function shown(reply, block) {
      try {
        if (!reply) { if (opts.onBusy) opts.onBusy(null); if (opts.onSkip) opts.onSkip(block); return null; }
        if (opts.onShow) opts.onShow(reply);
        if (opts.onBadge) opts.onBadge(badgeText(reply), reply);
      } catch (_) { /* showing is best effort */ }
      return reply;
    }

    // Input: block (object)  Output: Promise<object|null>  Processing: Open a nested block's inner level once per path.
    function open(block) {
      const path = pathToOpen(block);
      if (off || !path) return null;
      if (!cache.has(path)) {
        if (opts.onBusy) { try { opts.onBusy(path); } catch (_) { /* a hint only */ } }
        cache.set(path, draw(path));
      }
      return cache.get(path).then(reply => shown(reply, block));
    }

    return { open, state: () => ({ off, paths: [...cache.keys()] }) };
  }

  const exported = { pathToOpen, badgeText, settingOn, createNested };
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
  if (typeof window === 'undefined' || typeof document === 'undefined') return;

  // -- Browser wiring -------------------------------------------------------------------------------------------
  const API_ORIGIN = window.PLOVANE_API_ORIGIN || (window.location.pathname.startsWith('/whiteboard') ? window.location.origin : 'http://127.0.0.1:8700');
  const TOKEN = document.querySelector('meta[name="plovane-token"]')?.content || window.PLOVANE_TOKEN || '';

  // Input: text (string), reply (object)  Output: void  Processing: A small, calm pill at the bottom left of the canvas naming how the level was grouped.
  function showBadge(text, reply) {
    const host = document.getElementById('canvas-viewport') || document.body;
    let badge = document.getElementById('nested-badge');
    if (!badge) {
      badge = document.createElement('div');
      badge.id = 'nested-badge';
      badge.setAttribute('role', 'status');
      badge.style.cssText = 'position:absolute;left:50%;transform:translateX(-50%);bottom:12px;z-index:30;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:500;line-height:1.4;'
        + 'background:rgba(127,127,127,.12);color:inherit;opacity:.75;border:1px solid rgba(127,127,127,.25);pointer-events:none;transition:opacity .3s';
      host.append(badge);
    }
    const where = reply && reply.where ? ` · ${reply.where}` : '';
    badge.textContent = text + where;
    badge.title = text === 'Grouped by AI' ? 'The whiteboard AI grouped these files and named the groups'
      : text === 'Grouped by folder' ? 'These groups follow the project folders'
      : text === 'Files' ? 'One box per file in this group, named by the file'
      : text === 'Functions' ? 'The functions and classes in this file; arrows show where one uses another' : '';
  }

  // Input: none  Output: void  Processing: Undo what the double-click's first click did: close the details panel (a not-yet-drawn
  //   group is not enterable, so the board opens it at once) and hide the selection toolbar, which would float over the new level.
  function closePanel() {
    try { window.PlovaneOpen?.close?.(); } catch (_) { /* no panel */ }
    document.getElementById('selection-popup')?.classList.remove('show');
    document.querySelectorAll('#blocks .nest-card.selected').forEach(card => card.classList.remove('selected'));
  }

  // Input: reply (object)  Output: void  Processing: Fly into the opened group's own block, so all its inner groups fill the view
  //   and nothing is selected (flying to one inner group would select it, open its panel and crop its siblings).
  function showLevel(reply) {
    closePanel();
    const wb = window.PlovaneWhiteboard, where = reply && reply.where;
    if (!wb || !where) return;
    const hit = Object.values(wb.blocks() || {}).find(b => b && b.meta && b.meta.nested && b.meta.nested.path === where);
    if (hit) wb.flyTo(hit.id);
  }

  root.PlovaneNested = createNested({
    fetch: (url, init) => window.fetch(url, init),
    api: `${API_ORIGIN}/api/v1/whiteboard`,
    headers: () => Object.assign(window.PlovaneWhiteboard?.plo ? { 'X-Plovane-Board': window.PlovaneWhiteboard.plo } : {}, TOKEN ? { Authorization: `Bearer ${TOKEN}` } : {}),
    onApplied: () => window.PlovaneWhiteboard?.refresh?.(),
    onShow: showLevel,
    onSkip: block => block && window.PlovaneWhiteboard?.flyTo?.(block.id),
    onBadge: showBadge,
    onBusy: path => { if (path) { closePanel(); showBadge(`Opening ${path}…`, null); } else document.getElementById('nested-badge')?.remove(); },
  });
  Object.assign(root.PlovaneNested, exported);
})(typeof window !== 'undefined' ? window : globalThis);
