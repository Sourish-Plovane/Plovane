/**
 * Input: the whiteboard page (window.PlovaneWhiteboard) and the local server's /api/v1/whiteboard/collab/* routes
 * Output: a Share button and panel, presence avatars, live cursors and selections, change toasts, view-only mode
 * Processing: Polls collab/sync about once a second for a shared whiteboard; everything else is on demand. Cursors are
 *   sent as a level, a card and a spot inside that card (each person lays the board out for their own window), so they
 *   are drawn on that card wherever it is here. On a shared board the layout keeps the cards where they are and places
 *   only new ones (keepPlaced), so a change from someone else never reshuffles the board.
 * Changed by: Claude Code
 * Date: 2026-12-25
 */
(() => {
  // ------------------------------------------------------------------ pure parts (node-tested)

  /**
   * Input: a, b ({x,y,w,h})
   * Output: boolean
   * Processing: Whether two rectangles overlap by more than a pixel.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function overlap(a, b) { return a.x < b.x + b.w - 1 && b.x < a.x + a.w - 1 && a.y < b.y + b.h - 1 && b.y < a.y + a.h - 1 }

  /**
   * Input: values (number[]), tol (number)
   * Output: number[] sorted distinct values (within tol of each other count as one)
   * Processing: The columns or rows a set of cells sits on.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function lines(values, tol = 2) {
    const out = [];
    for (const v of [...values].sort((a, b) => a - b)) if (!out.length || v - out[out.length - 1] > tol) out.push(v);
    return out;
  }

  /**
   * Input: ids (string[]), old ({id: {x,y,w,h}}: where cards were last drawn), box ({x,y,w,h}: the room they have)
   * Output: object[] one {x,y,w,h} per id, in ids order
   * Processing: Cards drawn before stay where they were. New cards take, in reading order, the spots of cards that
   *   are gone, then free spots on the same grid (the columns and rows the cards already use), then a new row below.
   *   When a new row would leave the box, everything is scaled down together about the box's top centre, so the
   *   arrangement people already know stays as it was.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function keepPlaced(ids, old, box) {
    const out = {}, taken = [];
    for (const id of ids) if (old[id]) { out[id] = { ...old[id] }; taken.push(out[id]) }
    const fresh = ids.filter(id => !out[id]);
    if (!fresh.length) return ids.map(id => out[id]);
    const all = Object.values(old), mid = arr => { const s = [...arr].sort((a, b) => a - b); return s[Math.floor(s.length / 2)] };
    const w = mid(all.map(c => c.w)), h = mid(all.map(c => c.h));
    const cols = lines(all.map(c => c.x)), rows = lines(all.map(c => c.y));
    const step = (ls, size) => ls.length > 1 ? Math.min(...ls.slice(1).map((v, i) => v - ls[i])) : size * 1.4;
    const rowStep = step(rows, h);
    // The step between neighbours in a row (rows may be centred, so the columns of different rows interleave).
    const gaps = rows.flatMap(r => { const xs = all.filter(c => Math.abs(c.y - r) <= 2).map(c => c.x).sort((a, b) => a - b); return xs.slice(1).map((x, i) => x - xs[i]) }).filter(d => d > w * 0.5);
    const colStep = gaps.length ? Math.min(...gaps) : step(cols, w);
    const free = all.filter(c => !taken.some(t => overlap(t, c)));
    for (const r of rows) for (const c of cols) free.push({ x: c, y: r, w, h });
    // The end of each row (rows are often centred, so their cards are not on the other rows' columns).
    for (const r of rows) {
      const inRow = taken.filter(t => Math.abs(t.y - r) <= 2); if (!inRow.length) continue;
      const x = Math.max(...inRow.map(t => t.x)) + colStep;
      if (x + w <= box.x + box.w + 1) free.push({ x, y: r, w, h });
    }
    const byReading = (a, b) => a.y - b.y || a.x - b.x;
    const pick = () => {
      free.sort(byReading);
      while (free.length) { const c = free.shift(); if (!taken.some(t => overlap(t, c))) return { x: c.x, y: c.y, w, h } }
      return null;
    };
    let extraRow = rows.length ? rows[rows.length - 1] : box.y, col = 0;
    for (const id of fresh) {
      let c = pick();
      if (!c) {
        if (col === 0) extraRow += rowStep;
        const xs = cols.length ? cols : [box.x];
        c = { x: xs[col % xs.length] ?? xs[0] + col * colStep, y: extraRow, w, h };
        col = (col + 1) % Math.max(1, xs.length);
      }
      out[id] = c; taken.push(c);
    }
    const bottom = Math.max(...taken.map(c => c.y + c.h)), room = box.y + box.h;
    if (bottom > room + 1 && bottom > box.y) {
      const k = (room - box.y) / (bottom - box.y), cx = box.x + box.w / 2;
      for (const c of taken) { c.x = cx + (c.x - cx) * k; c.y = box.y + (c.y - box.y) * k; c.w *= k; c.h *= k }
    }
    return ids.map(id => out[id]);
  }

  /**
   * Input: point ({x,y}: client pixels), cards ([{id, rect:{left,top,width,height}}])
   * Output: {block, fx, fy} | null
   * Processing: The card under the point, else the nearest card; fx, fy say where in it (0..1 inside, beyond outside).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function anchorFor(point, cards) {
    let best = null, dist = Infinity, area = Infinity;
    for (const c of cards) {
      const r = c.rect; if (!r || r.width < 2 || r.height < 2) continue;
      const dx = Math.max(r.left - point.x, 0, point.x - (r.left + r.width)), dy = Math.max(r.top - point.y, 0, point.y - (r.top + r.height));
      const d = Math.hypot(dx, dy), a = r.width * r.height;
      if (d < dist || (d === dist && a < area)) { dist = d; area = a; best = c }  // inside two: the smaller (a tile on its card)
    }
    if (!best) return null;
    const r = best.rect, round = v => Math.round(v * 1000) / 1000;
    return { block: best.id, fx: round((point.x - r.left) / r.width), fy: round((point.y - r.top) / r.height) };
  }

  /**
   * Input: cursor ({level, block, fx, fy}), level (string: mine), rect ({left,top,width,height} | null: that card here)
   * Output: {x, y} client pixels, or null when it is not to be drawn
   * Processing: A cursor is drawn only on the level I am on, over the same spot of the same card.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function cursorAt(cursor, level, rect) {
    if (!cursor || cursor.level !== level || !cursor.block || !rect || rect.width < 2) return null;
    if (!Number.isFinite(cursor.fx) || !Number.isFinite(cursor.fy)) return null;
    return { x: rect.left + cursor.fx * rect.width, y: rect.top + cursor.fy * rect.height };
  }

  /**
   * Input: focus (string | null: the card I am inside), blocks ({id: {parent}})
   * Output: string: the zoom path, e.g. "services/payments" ("" at the top)
   * Processing: The focus and its parents, outermost first; two people on the same level get the same string.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function levelPath(focus, blocks) {
    const path = [], seen = new Set();
    for (let id = focus; id && !seen.has(id); id = blocks?.[id]?.parent) { seen.add(id); path.unshift(id) }
    return path.join('/');
  }

  /**
   * Input: count (number of people), shown (how many avatars fit)
   * Output: string: "+N" for the ones that do not fit, "" when all fit
   * Processing: The overflow chip's text.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function moreText(count, shown) { return count > shown ? `+${count - shown}` : '' }

  /**
   * Input: cells ({id: {x,y,w,h}}), from ({x,y,w,h}: the room they were laid out in), to ({x,y,w,h}: the room now)
   * Output: {id: {x,y,w,h}}
   * Processing: The same arrangement stretched from the old room to the new one (nothing changes when they match).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function moveRoom(cells, from, to) {
    if (!from || (from.x === to.x && from.y === to.y && from.w === to.w && from.h === to.h)) return cells;
    const sx = to.w / (from.w || 1), sy = to.h / (from.h || 1), out = {};
    for (const [id, c] of Object.entries(cells)) out[id] = { x: to.x + (c.x - from.x) * sx, y: to.y + (c.y - from.y) * sy, w: c.w * sx, h: c.h * sy };
    return out;
  }

  const core = { overlap, keepPlaced, moveRoom, anchorFor, cursorAt, levelPath, moreText };
  if (typeof module === 'object' && module.exports) module.exports = core;
  if (typeof window !== 'undefined') window.PlovaneShareCore = core;
  if (typeof document === 'undefined') return;

  // ------------------------------------------------------------------ the page

  const ROOT = location.protocol === 'file:' ? './' : '/whiteboard/';
  const API = `${window.PLOVANE_API_ORIGIN || location.origin}/api/v1/whiteboard/collab`;
  const token = () => document.querySelector('meta[name="plovane-token"]')?.content || '';  // read on use: it changes when the server is started again
  const TICK_MS = 1000;
  const AVATARS_SHOWN = 3;
  const VIEW_ONLY_HINT = 'View only — ask the owner for edit access';
  const S = { status: null, members: [], presence: [], invite: null, open: false, file: null, pointer: null,
              busy: false, error: '', joinText: '', inviteAs: { role: 'editor', days: '7' }, selected: null, returnFocus: null, blending: false, blendRun: false };
  const PINS = { file: null, list: [] };
  const $ = (q, el = document) => el.querySelector(q);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const wb = () => window.PlovaneWhiteboard;
  const nameOf = email => String(email || 'Someone').split('@')[0];
  const initials = email => nameOf(email).slice(0, 2).toUpperCase();
  const ROLE_WORDS = { owner: 'Owner', editor: 'Can edit', viewer: 'Can view' };
  const nativeFetch = window.fetch.bind(window);

  /**
   * Input: path (string), options ({method, body, keepalive})
   * Output: Promise<object> the envelope's data
   * Processing: Call a collab route for the whiteboard open now; a refusal throws with the server's sentence. A server started again wants a new token: the board fetches it (whiteboard.js renewToken) and the call is made once more. A server that does not answer is said in the board's words.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function api(path, { method = 'GET', body, keepalive = false, renewed = false } = {}) {
    const sent = token();
    const headers = { 'Content-Type': 'application/json', 'X-Plovane-Board': S.file || wb()?.plo || 'whiteboard.plo' };
    if (token()) headers.Authorization = `Bearer ${token()}`;
    let reply;
    try { reply = await nativeFetch(`${API}/${path}`, { method, headers, keepalive, body: body ? JSON.stringify(body) : undefined }) }
    catch (_) { throw new Error("Can't reach the whiteboard server. Is it still running? Start it again with: plovane open") }
    let env = null; try { env = await reply.json() } catch (_) {}
    if (env?.error?.code === 'UNAUTHENTICATED' && !renewed && !keepalive) {
      if (token() === sent) await wb()?.renewToken?.();
      if (token() !== sent) return api(path, { method, body, renewed: true });
    }
    if (!env || !env.ok) { const err = new Error(env?.error?.message || `Sharing request failed (${reply.status})`); err.code = env?.error?.code; throw err }
    return env.data;
  }

  /**
   * Input: text (string), error (boolean)
   * Output: void
   * Processing: Show a message with the whiteboard's own toast.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function say(text, error = false) { if (wb()?.toast) wb().toast(text, error) }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Tell the server I left this shared board now (sign-out, closing the tab), so my avatar and cursor go
   *   at once instead of when they time out. keepalive lets it finish while the page unloads.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function bye() {
    if (!S.status?.shared || bye.sent) return Promise.resolve();
    bye.sent = true;
    return api('bye', { method: 'POST', body: {}, keepalive: true }).catch(() => {});
  }

  /**
   * Input: none
   * Output: void
   * Processing: Watch the page's own requests: send "bye" before signing out, and show the server's refusal when a
   *   view-only person's edit slips past the hidden controls.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function watchRequests() {
    window.fetch = async function (input, init) {
      const url = String(input?.url || input || '');
      if (/\/api\/v1\/whiteboard\/auth\/logout\b/.test(url)) await Promise.race([bye(), new Promise(r => setTimeout(r, 800))]);
      const reply = await nativeFetch(input, init);
      if (reply.status === 403 && /\/api\/v1\/whiteboard\//.test(url) && !/\/collab\//.test(url)) {
        reply.clone().json().then(env => {
          if (env?.error?.code === 'FORBIDDEN' && document.body.classList.contains('collab-readonly')) say(env.error.message, true);
        }).catch(() => {});
      }
      return reply;
    };
  }

  /**
   * Input: none
   * Output: void
   * Processing: Add the stylesheet, the avatars strip, the Share button, the panel, the cursor layer and the view-only banner.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function mount() {
    const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = `${ROOT}share.css`; document.head.append(css);
    const right = $('.top-right'); if (!right) return false;
    const strip = document.createElement('div'); strip.id = 'collab-avatars'; strip.className = 'collab-avatars'; strip.setAttribute('aria-label', 'People on this whiteboard');
    const btn = document.createElement('button'); btn.id = 'collab-share'; btn.className = 'collab-share-btn'; btn.type = 'button';
    btn.innerHTML = '<span aria-hidden="true">⇪</span> Share'; btn.title = 'Share this whiteboard and see who is here';
    btn.setAttribute('aria-haspopup', 'dialog'); btn.setAttribute('aria-expanded', 'false'); btn.setAttribute('aria-controls', 'collab-panel');
    right.insertBefore(btn, right.firstChild); right.insertBefore(strip, btn);
    const panel = document.createElement('section'); panel.id = 'collab-panel'; panel.className = 'collab-panel'; panel.hidden = true;
    panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-modal', 'false'); panel.setAttribute('aria-label', 'Share this whiteboard'); panel.tabIndex = -1;
    document.body.append(panel);
    const layer = document.createElement('div'); layer.id = 'collab-cursors'; layer.className = 'collab-cursors'; layer.setAttribute('aria-hidden', 'true');
    $('#canvas-viewport')?.append(layer);
    const banner = document.createElement('span'); banner.id = 'collab-readonly'; banner.className = 'collab-readonly-pill'; banner.hidden = true;
    banner.textContent = 'View only'; banner.title = 'You can look around this shared whiteboard but not change it. Ask its owner for edit access.';
    right.insertBefore(banner, btn);
    btn.addEventListener('click', () => toggle(!S.open));
    panel.addEventListener('keydown', trapKeys);
    document.addEventListener('mousedown', e => { if (S.open && !panel.contains(e.target) && !btn.contains(e.target)) toggle(false, false) });
    panel.addEventListener('click', onPanelClick);
    panel.addEventListener('change', onPanelChange);
    panel.addEventListener('input', e => { if (e.target.id === 'collab-join-input') S.joinText = e.target.value });
    $('#canvas-viewport')?.addEventListener('mousemove', e => { S.pointer = { x: e.clientX, y: e.clientY } });
    $('#canvas-viewport')?.addEventListener('mouseleave', () => { S.pointer = null });
    // What this person has selected: the last card clicked, cleared by a click on empty board or Esc.
    $('#canvas-viewport')?.addEventListener('click', e => { const card = e.target.closest('#blocks [data-block]'); S.selected = card ? card.dataset.block : null }, true);
    document.addEventListener('keydown', e => { if (e.key === 'Escape') S.selected = null });
    addEventListener('pagehide', () => { bye() });
    addEventListener('pageshow', e => { if (e.persisted) bye.sent = false });
    return true;
  }

  /**
   * Input: none
   * Output: object[] the panel's controls a keyboard can reach, in order
   * Processing: Buttons, inputs and pickers that are shown and enabled.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function focusables() {
    return [...$('#collab-panel').querySelectorAll('button, input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])')]
      .filter(el => !el.disabled && el.offsetParent !== null);
  }

  /**
   * Input: e (KeyboardEvent) inside the panel
   * Output: void
   * Processing: Esc closes the panel (focus goes back to Share); Tab and Shift+Tab go round inside the panel.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function trapKeys(e) {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); toggle(false); return }
    if (e.key !== 'Tab') return;
    const list = focusables(); if (!list.length) { e.preventDefault(); return }
    const first = list[0], last = list[list.length - 1], at = document.activeElement;
    if (e.shiftKey && (at === first || !$('#collab-panel').contains(at))) { e.preventDefault(); last.focus() }
    else if (!e.shiftKey && (at === last || !$('#collab-panel').contains(at))) { e.preventDefault(); first.focus() }
  }

  /**
   * Input: none
   * Output: void
   * Processing: Put the panel just under the Share button, right edges lined up, kept on screen.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function placePanel() {
    const panel = $('#collab-panel'), btn = $('#collab-share'); if (!panel || !btn) return;
    const r = btn.getBoundingClientRect(), width = Math.min(380, innerWidth - 24);
    const left = Math.max(12, Math.min(innerWidth - width - 12, r.right - width));
    panel.style.left = `${Math.round(left)}px`; panel.style.right = 'auto'; panel.style.top = `${Math.round(r.bottom + 8)}px`;
    panel.style.setProperty('--collab-arrow', `${Math.round(Math.max(16, Math.min(width - 16, r.left + r.width / 2 - left)))}px`);
  }

  /**
   * Input: open (boolean), restore (boolean: give focus back to what had it)
   * Output: Promise<void>
   * Processing: Open or close the Share panel; opening places it under the button, reloads status and members and
   *   focuses its first control; closing gives focus back.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  async function toggle(open, restore = true) {
    if (open === S.open) return;
    S.open = open; const panel = $('#collab-panel'); panel.hidden = !open;
    $('#collab-share')?.setAttribute('aria-expanded', String(open));
    if (open) {
      S.returnFocus = document.activeElement && document.activeElement !== document.body ? document.activeElement : $('#collab-share');
      S.error = ''; placePanel(); draw(); focusFirst();
      await loadStatus(); if (S.status?.shared) await loadMembers(); if (S.open) { draw(); focusFirst() }
    } else if (restore) {
      const back = S.returnFocus && document.contains(S.returnFocus) ? S.returnFocus : $('#collab-share');
      back?.focus?.();
    }
  }

  /**
   * Input: none
   * Output: void
   * Processing: Focus the panel's first control unless focus is already inside it on something still there.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function focusFirst() {
    const panel = $('#collab-panel'); if (!panel || panel.hidden) return;
    if (panel.contains(document.activeElement) && document.activeElement !== panel) return;
    const list = focusables(), first = list.find(el => !el.classList.contains('collab-x')) || list[0];
    (first || panel).focus();
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Ask the server whether sharing works, who is signed in and whether this whiteboard is shared.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  async function loadStatus() {
    S.file = wb()?.plo || 'whiteboard.plo';
    try { S.status = await api('status') } catch (e) { S.status = { enabled: false, why: e.message } }
    if (S.status?.shared) bye.sent = false;
    applyRole(); applyTitle();
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Members of the shared whiteboard (the owner sees role pickers for them).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  async function loadMembers() {
    try { const d = await api('members'); S.members = d.members; if (S.status?.shared) S.status.shared.role = d.role; applyRole() }
    catch (e) { S.error = e.message }
  }

  /**
   * Input: none
   * Output: void
   * Processing: View-only mode for viewers: banner, body.collab-readonly (share.css hides rename, delete, new block,
   *   connect and the other edit controls), prompt box disabled with a hint saying why.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function applyRole() {
    const viewer = S.status?.shared?.role === 'viewer';
    document.body.classList.toggle('collab-readonly', viewer);
    const banner = $('#collab-readonly'); if (banner) banner.hidden = !viewer;
    for (const el of [$('#prompt-input'), $('#send-prompt')]) if (el) el.disabled = viewer;
    const input = $('#prompt-input');
    if (input) {
      if (viewer && input.placeholder !== VIEW_ONLY_HINT) { input.dataset.collabPlaceholder = input.placeholder; input.placeholder = VIEW_ONLY_HINT }
      else if (!viewer && input.dataset.collabPlaceholder != null) { input.placeholder = input.dataset.collabPlaceholder; delete input.dataset.collabPlaceholder }
    }
    const shared = !!S.status?.shared, btn = $('#collab-share');
    if (btn) { btn.classList.toggle('is-shared', shared); btn.innerHTML = shared ? '<span aria-hidden="true">●</span> Shared' : '<span aria-hidden="true">⇪</span> Share' }
  }

  /**
   * Input: none
   * Output: void
   * Processing: A shared board is called by its shared title, not this computer's project or file name: its tab, the
   *   level's header at the top, the focus bar, the project name and the browser tab.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function applyTitle() {
    const title = S.status?.shared?.title, file = wb()?.plo;
    if (!applyTitle.base) applyTitle.base = document.title;
    if (!title || !file || S.status?.file !== file) { if (applyTitle.set) { document.title = applyTitle.base; applyTitle.set = false } return }
    const set = (el, text) => { if (el && el.textContent !== text) el.textContent = text };
    const tab = document.querySelector(`.top-boards button[data-board="${CSS.escape(file)}"]`);
    if (tab) { set(tab, title); tab.title = `${title} (shared · ${file})` }
    set($('#board-more.on .menu-trigger b'), title);
    if (!wb()?.focus) {
      set($('#blocks > .nest-frame > header > b'), `▰ ${title}`);
      set($('.focus-name'), `▰ ${title}`);
    }
    const project = $('.project-name'); if (project) { set(project, title); project.title = `Shared whiteboard: ${title}` }
    const want = `${title} · Plovane`; if (document.title !== want) { document.title = want; applyTitle.set = true }
  }

  /**
   * Input: none
   * Output: void
   * Processing: Draw the panel for the current state: set-up message, sign-in, share, invite (with the access and time picked so far), members, join.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function draw() {
    const panel = $('#collab-panel'); if (!panel || panel.hidden) return;
    const st = S.status, parts = [];
    const keep = panel.contains(document.activeElement) ? (document.activeElement.id || document.activeElement.dataset?.collab || '') : '';
    parts.push(`<header class="collab-head"><h2>Share whiteboard</h2><button type="button" class="collab-x" data-collab="close" aria-label="Close">×</button></header>`);
    if (!st) parts.push('<p class="collab-note">Loading…</p>');
    else if (!st.enabled) parts.push(`<p class="collab-note">${esc(st.why || 'Sharing is not set up on this computer.')}</p>`);
    else if (!st.user) parts.push(`<p class="collab-note">${esc(st.why || 'Sign in to share whiteboards.')}</p>${window.PlovaneAuth?.open ? '<button type="button" class="collab-primary" data-collab="signin">Sign in</button>' : ''}`);
    else {
      parts.push(`<p class="collab-who">Signed in as <b>${esc(st.user.email || st.user.id)}</b></p>`);
      if (!st.shared) {
        parts.push(`<section class="collab-sec"><h3>${esc(st.file)}</h3><p class="collab-note">Make a shared copy that people you invite can open. Changes show up for everyone within a second.</p>
          <button type="button" class="collab-primary" data-collab="share" ${S.busy ? 'disabled' : ''}>Share this whiteboard</button></section>`);
      } else {
        const role = st.shared.role, owner = role === 'owner';
        parts.push(`<p class="collab-role">“${esc(st.shared.title || st.file)}” is shared. You: <b>${esc(ROLE_WORDS[role] || role)}</b></p>`);
        if (owner) {
          const pick = (value, now, text) => `<option value="${value}" ${value === now ? 'selected' : ''}>${text}</option>`, { role: access, days } = S.inviteAs;
          parts.push(`<section class="collab-sec"><h3>Invite someone</h3>
            <div class="collab-row"><label>Access <select id="collab-role">${pick('editor', access, 'Can edit')}${pick('viewer', access, 'Can view')}</select></label>
            <label>Link works for <select id="collab-days">${pick('1', days, '1 day')}${pick('7', days, '7 days')}${pick('30', days, '30 days')}</select></label></div>
            <button type="button" class="collab-primary" data-collab="invite" ${S.busy ? 'disabled' : ''}>Create invite link</button>
            ${S.invite ? `<div class="collab-link"><input id="collab-link" readonly value="${esc(S.invite.link)}" aria-label="Invite link"><button type="button" data-collab="copy">Copy</button></div>
            <p class="collab-small">One person, one use: ${esc(ROLE_WORDS[S.invite.role])}, until ${esc(new Date(S.invite.expires_at * 1000).toLocaleString())}.</p>` : ''}</section>`);
        }
        parts.push(`<section class="collab-sec"><h3>People (${S.members.length})</h3><ul class="collab-members">${S.members.map(m => memberRow(m, owner, st.user.id)).join('')}</ul></section>`);
        if (!owner) parts.push('<button type="button" class="collab-danger" data-collab="leave">Leave this shared whiteboard</button>');
      }
      parts.push(`<section class="collab-sec collab-join"><h3>Join a shared whiteboard</h3><div class="collab-link"><input id="collab-join-input" placeholder="Paste an invite link" value="${esc(S.joinText)}" aria-label="Invite link to join"><button type="button" data-collab="join" ${S.busy ? 'disabled' : ''}>Join</button></div></section>`);
    }
    if (S.error) parts.push(`<p class="collab-error" role="alert">${esc(S.error)}</p>`);
    panel.innerHTML = parts.join('');
    // A redraw replaces the controls: keep focus on the same one (or the first) so the keyboard is never dropped.
    const again = keep && (panel.querySelector(`#${CSS.escape(keep)}`) || panel.querySelector(`[data-collab="${CSS.escape(keep)}"]`));
    if (again && !again.disabled) again.focus(); else if (keep) focusFirst();
  }

  /**
   * Input: m (object) a member, owner (boolean) whether I own the board, me (string) my id
   * Output: string
   * Processing: One member line: colour dot, email, role (a picker and Remove for the owner).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function memberRow(m, owner, me) {
    const here = S.presence.some(p => p.user_id === m.user_id);
    const role = owner && m.role !== 'owner'
      ? `<select data-member="${esc(m.user_id)}" aria-label="Access for ${esc(m.email)}"><option value="editor" ${m.role === 'editor' ? 'selected' : ''}>Can edit</option><option value="viewer" ${m.role === 'viewer' ? 'selected' : ''}>Can view</option></select>
         <button type="button" class="collab-remove" data-remove="${esc(m.user_id)}" aria-label="Remove ${esc(m.email)}">Remove</button>`
      : `<span class="collab-role-tag">${esc(ROLE_WORDS[m.role] || m.role)}</span>`;
    return `<li><span class="collab-dot" style="--c:${esc(m.color)}">${esc(initials(m.email))}</span><span class="collab-email" title="${esc(m.email)}">${esc(m.email || m.user_id)}${m.user_id === me ? ' (you)' : ''}<small class="collab-here">${here ? 'here now' : ''}</small></span><span class="collab-ctl">${role}</span></li>`;
  }

  /**
   * Input: work (function returning a Promise)
   * Output: Promise<void>
   * Processing: Run a panel action with a busy state; show its error in the panel.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  async function act(work) {
    S.busy = true; S.error = ''; draw();
    try { await work() } catch (e) { S.error = e.message }
    S.busy = false; draw();
  }

  /**
   * Input: e (MouseEvent)
   * Output: void
   * Processing: Panel buttons: close, sign in, share, invite, copy, remove, leave, join. An invite asks for exactly what the pickers show when the button is pressed, read before the panel is drawn again. An API key pasted instead of an invite link is not sent; the code in a real link may look like one.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function onPanelClick(e) {
    const t = e.target.closest('[data-collab],[data-remove]'); if (!t) return;
    const what = t.dataset.collab;
    if (what === 'close') return toggle(false);
    if (what === 'signin') return window.PlovaneAuth.open();
    if (what === 'share') return act(async () => { await api('share', { method: 'POST', body: {} }); await loadStatus(); await loadMembers(); say('This whiteboard is shared. Create an invite link to bring people in.') });
    if (what === 'invite') {
      const body = { role: $('#collab-role').value, days: Number($('#collab-days').value) };
      return act(async () => { S.invite = await api('invite', { method: 'POST', body }) });
    }
    if (what === 'copy') { const box = $('#collab-link'); box.select(); (navigator.clipboard?.writeText(box.value) || Promise.reject()).then(() => say('Invite link copied'), () => { document.execCommand('copy'); say('Invite link copied') }); return }
    if (t.dataset.remove) { const m = S.members.find(x => x.user_id === t.dataset.remove); if (!confirm(`Remove ${m?.email || 'this person'} from the shared whiteboard? Their copy stops updating.`)) return;
      return act(async () => { await api(`members/${encodeURIComponent(t.dataset.remove)}`, { method: 'DELETE' }); await loadMembers() }) }
    if (what === 'leave') { if (!confirm('Leave this shared whiteboard? Your copy stays, but stops updating.')) return;
      return act(async () => { await api('leave', { method: 'POST', body: {} }); await loadStatus(); S.members = []; S.presence = []; drawPresence(); say('You left the shared whiteboard. Your copy stays here.') }) }
    const link = $('#collab-join-input');
    if (what === 'join' && !/[#?&]join=/.test(link.value) && window.PlovaneSecretBox?.takeFrom?.(link)) return toggle(false, false);
    if (what === 'join') return act(async () => {
      const d = await api('join', { method: 'POST', body: { link: link.value } });
      S.joinText = ''; say(`Joined “${d.title}” (${ROLE_WORDS[d.role]}).`);
      S.file = d.file; await wb()?.switchBoard?.(d.file); await loadStatus(); await loadMembers();
    });
  }

  /**
   * Input: e (Event)
   * Output: void
   * Processing: A picker changed: remember what the next invite gives and for how long, or ask the server to change that member's role.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function onPanelChange(e) {
    if (e.target.id === 'collab-role') S.inviteAs.role = e.target.value;
    if (e.target.id === 'collab-days') S.inviteAs.days = e.target.value;
    const id = e.target.dataset?.member; if (!id) return;
    act(async () => { await api(`members/${encodeURIComponent(id)}/role`, { method: 'POST', body: { role: e.target.value } }); await loadMembers(); say('Access changed') });
  }

  /**
   * Input: none
   * Output: string: the level I am looking at ("" at the top)
   * Processing: levelPath of the whiteboard's focus.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function myLevel() { return levelPath(wb()?.focus || null, wb()?.blocks?.() || {}) }

  /**
   * Input: none
   * Output: object[] [{id, el, rect}] the cards drawn now
   * Processing: Each card id once (its largest element), with its place on screen.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function cardsOnScreen() {
    const best = new Map();
    for (const el of document.querySelectorAll('#blocks [data-block]')) {
      const rect = el.getBoundingClientRect(); if (rect.width < 2) continue;
      const old = best.get(el.dataset.block);
      if (!old || rect.width * rect.height > old.rect.width * old.rect.height) best.set(el.dataset.block, { id: el.dataset.block, el, rect });
    }
    return [...best.values()];
  }

  /**
   * Input: none
   * Output: object | null: {level, block, fx, fy}
   * Processing: My pointer as a spot on a card of my level (null when the pointer is off the board or mid-zoom).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function myCursor() {
    if (!S.pointer || S.blending) return null;
    const a = anchorFor(S.pointer, cardsOnScreen()); return a ? { level: myLevel(), ...a } : null;
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: One sync round for a shared whiteboard: send cursor and selection, toast others' changes, draw presence.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  async function tick() {
    const file = wb()?.plo; if (!file) return;
    if (file !== S.file) { S.file = file; S.presence = []; S.invite = null; drawPresence(); await loadStatus(); if (S.open) { if (S.status?.shared) await loadMembers(); draw() } }
    if (!S.status?.shared) return;
    const selected = S.selected && document.querySelector(`#blocks [data-block="${CSS.escape(S.selected)}"]`) ? S.selected : null;
    let d; try { d = await api('sync', { method: 'POST', body: { cursor: myCursor(), selected } }) } catch (e) { if (e.code === 'UNAUTHENTICATED') { S.status = null; await loadStatus() } return }
    if (wb()?.plo !== file) return;  // switched while we waited
    if (d.removed) { say(d.message, true); await loadStatus(); S.presence = []; drawPresence(); return }
    for (const c of d.changes || []) say(`${nameOf(c.email)} ${c.summary}`);
    for (const o of d.overwrote || []) say(`Two people changed the same thing; the latest kept: ${o}`);
    if (d.role && S.status.shared.role !== d.role) { S.status.shared.role = d.role; applyRole(); if (S.open) draw() }
    const before = S.presence.map(p => p.user_id).sort().join();
    S.presence = d.presence || [];
    if (S.open && before !== S.presence.map(p => p.user_id).sort().join()) { await loadMembers(); draw() }
    drawPresence();
  }

  /**
   * Input: none
   * Output: void
   * Processing: Avatars of who is here (the first few, then "+N"), their cursors, and their selected card outlined.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function drawPresence() {
    const strip = $('#collab-avatars'); if (!strip) return;
    const people = [...S.presence].sort((a, b) => (b.me ? 1 : 0) - (a.me ? 1 : 0));
    const show = people.length > 1 || people.some(p => !p.me);
    const all = people.map(p => p.email + (p.me ? ' (you)' : '')).join(', ');
    strip.innerHTML = show ? people.map((p, i) =>
      `<span class="collab-avatar${p.me ? ' me' : ''}${i >= AVATARS_SHOWN ? ' collab-extra' : ''}" data-i="${i}" style="--c:${esc(p.color)}" title="${esc(p.email)}${p.me ? ' (you)' : ''} is viewing">${esc(initials(p.email))}</span>`).join('')
      + (people.length > 1 ? `<span class="collab-more" data-n="${people.length}" title="Here now: ${esc(all)}">${esc(moreText(people.length, 1))}</span>` : '')
      + (people.length > AVATARS_SHOWN ? `<span class="collab-more collab-more-wide" title="Here now: ${esc(all)}">${esc(moreText(people.length, AVATARS_SHOWN))}</span>` : '') : '';
    strip.setAttribute('aria-label', show ? `Here now: ${all}` : 'People on this whiteboard');
    document.querySelectorAll('#blocks .collab-picked').forEach(el => { el.classList.remove('collab-picked'); el.style.removeProperty('--collab-color'); el.removeAttribute('data-collab-who') });
    for (const p of S.presence) {
      if (p.me || !p.selected) continue;
      const card = document.querySelector(`#blocks [data-block="${CSS.escape(p.selected)}"]`);
      if (card) { card.classList.add('collab-picked'); card.style.setProperty('--collab-color', p.color); card.setAttribute('data-collab-who', nameOf(p.email)) }
    }
    placeCursors();
  }

  /**
   * Input: none
   * Output: void
   * Processing: Draw each other person's cursor on the card it points at, when they are on my level; hidden while a
   *   zoom between levels plays (cards are moving then).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function placeCursors() {
    const layer = $('#collab-cursors'), box = $('#canvas-viewport')?.getBoundingClientRect(); if (!layer || !box) return;
    layer.classList.toggle('is-blending', S.blending);
    const others = S.presence.filter(p => !p.me && p.cursor && p.cursor.block);
    const level = myLevel(), seen = new Set();
    for (const p of others) {
      const card = document.querySelector(`#blocks [data-block="${CSS.escape(p.cursor.block)}"]`);
      const at = cursorAt(p.cursor, level, card ? cardsOnScreen().find(c => c.id === p.cursor.block)?.rect || card.getBoundingClientRect() : null);
      let el = layer.querySelector(`[data-who="${CSS.escape(p.user_id)}"]`);
      if (!at) { el?.remove(); continue }
      seen.add(p.user_id);
      if (!el) {
        el = document.createElement('div'); el.className = 'collab-cursor'; el.dataset.who = p.user_id;
        el.innerHTML = `<svg width="16" height="20" viewBox="0 0 16 20"><path d="M1 1 L1 16 L5 12 L8 19 L11 18 L8 11 L14 11 Z" fill="var(--c)" stroke="#fff" stroke-width="1.2"/></svg><span></span>`;
        layer.append(el);
      }
      el.style.setProperty('--c', p.color); el.querySelector('span').textContent = nameOf(p.email);
      el.style.transform = `translate(${Math.round(at.x - box.left)}px,${Math.round(at.y - box.top)}px)`;
    }
    layer.querySelectorAll('.collab-cursor').forEach(el => { if (!seen.has(el.dataset.who)) el.remove() });
  }

  /**
   * Input: opts (object | undefined)
   * Output: string
   * Processing: Which kind of layout call this is (the whiteboard's levels, the architecture view...) by the options it
   *   names, not their values (gaps grow with the card count); levels are told apart by their cards' ids, and the room
   *   may change size between calls (a section widens for one more card).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function roomKey(opts) { return Object.keys(opts || {}).sort().join(',') }


  /**
   * Input: none
   * Output: void
   * Processing: The remembered card places of the board open now (kept per board in localStorage, so a reload keeps them).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function loadPins() {
    const file = wb()?.plo || ''; if (PINS.file === file) return;
    PINS.file = file; PINS.list = [];
    try { PINS.list = JSON.parse(localStorage.getItem(`plovane-collab-pins:${file}`) || '[]') } catch (_) {}
  }

  /**
   * Input: none
   * Output: void
   * Processing: Save the remembered places soon (one write for a burst of layouts).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function savePins() {
    clearTimeout(savePins.timer);
    const file = PINS.file, list = PINS.list;
    savePins.timer = setTimeout(() => { try { localStorage.setItem(`plovane-collab-pins:${file}`, JSON.stringify(list.slice(0, 40))) } catch (_) {} }, 500);
  }

  /**
   * Input: none
   * Output: void
   * Processing: On a shared board, wrap the layout (window.PlovaneLayout.place, used by the whiteboard and the
   *   architecture view): a level drawn before keeps its cards where they were and only new cards are placed
   *   (keepPlaced), so a synced change never reruns the whole layout. Other boards are laid out as before.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function pinLayout() {
    const L = window.PlovaneLayout; if (!L || L.place.collabPinned) return;
    const original = L.place;
    const place = function (ids, edges, box, opts) {
      if (!ids?.length || !box) return original.apply(this, arguments);
      // Layouts are remembered on every board (so the first change after sharing already finds them) but only kept
      // in place, and saved, on a shared one.
      const shared_ = !!S.status?.shared && S.status.file === wb()?.plo;
      loadPins();
      const key = roomKey(opts);
      let match = null, shared = 0;
      for (const p of PINS.list) if (p.key === key) { const n = ids.filter(id => p.cells[id]).length; if (n > shared) { shared = n; match = p } }
      let cells;
      if (shared_ && match && shared >= Math.max(1, Math.ceil(Math.min(ids.length, Object.keys(match.cells).length) / 2))) {
        cells = keepPlaced(ids, moveRoom(match.cells, match.box, box), box);
      } else cells = original.apply(this, arguments);
      const record = { key, box: { x: box.x, y: box.y, w: box.w, h: box.h }, cells: {} }; ids.forEach((id, i) => { if (cells[i]) record.cells[id] = { x: cells[i].x, y: cells[i].y, w: cells[i].w, h: cells[i].h } });
      if (match) PINS.list.splice(PINS.list.indexOf(match), 1);
      PINS.list.unshift(record); if (PINS.list.length > 60) PINS.list.length = 60;
      if (shared_) savePins();
      return cells;
    };
    place.collabPinned = true; L.place = place;
  }

  /**
   * Input: none
   * Output: void
   * Processing: Know when a zoom between levels plays (zoom-blend.js): wrap PlovaneBlend.run, and also read the
   *   whiteboard's .wb-blending class; cursors fade out for it and come back on the new level.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function watchBlend() {
    const B = window.PlovaneBlend; if (!B || B.run.collabWatched) return;
    const original = B.run;
    const run = function (spec) {
      S.blendRun = S.blending = true; placeCursors();
      const onEnd = spec?.onEnd;
      return original.call(this, { ...spec, onEnd() { try { onEnd?.() } finally { S.blendRun = S.blending = false; placeCursors() } } });
    };
    run.collabWatched = true; B.run = run;
  }

  /**
   * Input: none
   * Output: void
   * Processing: An invite link opened in this page (#join=...): open the panel with it filled in, ready to Join.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function handleJoinLink() {
    const m = location.hash.match(/join=([A-Za-z0-9_-]+)/); if (!m) return;
    S.joinText = location.href; history.replaceState(null, '', location.pathname + location.search);
    toggle(true).then(() => { say('You were invited to a shared whiteboard: press Join.'); $('#collab-join-input')?.focus() });
  }

  /**
   * Input: none
   * Output: void
   * Processing: Start once the whiteboard API exists: mount, read status, then sync each second and keep cursors placed.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function start() {
    if (!wb() || !$('.top-right')) return setTimeout(start, 200);
    if (!mount()) return;
    watchRequests(); pinLayout(); watchBlend();
    loadStatus().then(handleJoinLink);
    const loop = async () => { try { await tick() } finally { setTimeout(loop, TICK_MS) } };
    setTimeout(loop, TICK_MS);
    let last = '', lastAt = 0;
    const follow = now => {
      const v = wb()?.view;
      S.blending = S.blendRun || !!document.querySelector('.wb-blending');
      const key = v ? `${v.x},${v.y},${v.scale},${S.blending}` : '';
      if (key !== last || now - lastAt > 250) { last = key; lastAt = now; if (S.presence.length) placeCursors() }
      requestAnimationFrame(follow);
    };
    requestAnimationFrame(follow);
    // A redraw replaces the cards: put the coloured outlines and the shared title back on.
    const blocks = $('#blocks'); if (blocks) new MutationObserver(() => { if (S.presence.length && !blocks.querySelector('.collab-picked')) drawPresence(); applyTitle() }).observe(blocks, { childList: true });
    for (const sel of ['.top-boards', '.project-name', '#focus-bar']) { const el = $(sel); if (el) new MutationObserver(applyTitle).observe(el, { childList: true, subtree: true, characterData: true }) }
    const focusName = $('.focus-name'); if (focusName?.parentElement) new MutationObserver(applyTitle).observe(focusName.parentElement, { childList: true, subtree: true });
  }

  window.PlovaneShare = { refresh: loadStatus, bye, close: () => toggle(false), get state() { return S } };
  start();
})();
