/**
 * Input: the whiteboard page (window.PlovaneWhiteboard), GET /api/v1/whiteboard/projects and the collab routes
 *   /collab/boards and /collab/open; in the desktop app, window.plovaneDesktop.connectProject and openWhiteboard
 * Output: a "Projects" button and the My projects library: each person's projects on this computer and every shared
 *   board they belong to, with Open buttons
 * Processing: Reading the library records the project open now for the signed-in person (the server keeps one list per
 *   person). Opening another project switches folders in the desktop app; in a browser it gives the command to run.
 *   Opening a shared board brings it into this project (or switches to it when it is here already).
 * Changed by: Claude Opus 5.5
 * Date: 2026-12-23
 */
(() => {
  // ------------------------------------------------------------------ pure parts (node-tested)

  /**
   * Input: then (number seconds or ISO string), now (number ms)
   * Output: string like "just now", "5 min ago", "3 h ago", "2 days ago", or a date
   * Processing: A short, human time since something happened.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function ago(then, now = Date.now()) {
    const ms = typeof then === 'number' ? then * 1000 : Date.parse(then || '');
    if (!Number.isFinite(ms) || ms <= 0) return '';
    const s = Math.max(0, (now - ms) / 1000);
    if (s < 60) return 'just now';
    if (s < 3600) return `${Math.floor(s / 60)} min ago`;
    if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
    if (s < 86400 * 14) { const d = Math.floor(s / 86400); return `${d} day${d === 1 ? '' : 's'} ago` }
    return new Date(ms).toISOString().slice(0, 10);
  }

  /**
   * Input: path (string), home (string | '')
   * Output: string
   * Processing: The folder path with the home folder shown as ~ and long middles cut, so the end (its name) stays.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function shortPath(path, home = '', max = 40) {
    let p = String(path || '');
    if (home && (p === home || p.startsWith(home + '/'))) p = '~' + p.slice(home.length);
    if (p.length <= max) return p;
    const keep = max - 1, tail = Math.ceil(keep * 0.6);
    return p.slice(0, keep - tail) + '…' + p.slice(p.length - tail);
  }

  /**
   * Input: path (string)
   * Output: string the home folder (/Users/name or /home/name) the path is under, or ''
   * Processing: Guess the home folder from a project path, for shortPath.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function homeOf(path) { const m = String(path || '').match(/^(\/(?:Users|home)\/[^/]+)(?:\/|$)/); return m ? m[1] : '' }

  /**
   * Input: rows (object[]), query (string), fields (string[])
   * Output: object[] the rows where every word of the query appears in one of the fields
   * Processing: The library's search box, case-insensitive.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function filterRows(rows, query, fields) {
    const words = String(query || '').toLowerCase().split(/\s+/).filter(Boolean);
    if (!words.length) return rows;
    return rows.filter(r => { const text = fields.map(f => String(r[f] ?? '')).join(' ').toLowerCase(); return words.every(w => text.includes(w)) });
  }

  /**
   * Input: path (string)
   * Output: string a shell command that opens the project's whiteboard
   * Processing: Quote the path for a POSIX shell.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function openCommand(path) { return `plovane open '${String(path).replace(/'/g, `'\\''`)}'` }

  /**
   * Input: project ({name, whiteboards, shared_board_ids, exists})
   * Output: string like "3 whiteboards · 1 shared"
   * Processing: The project's one-line summary.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function projectFacts(p) {
    if (!p.exists) return 'Folder not found';
    const n = p.whiteboards || 1, shared = (p.shared_board_ids || []).length;
    return [`${n} whiteboard${n === 1 ? '' : 's'}`, shared ? `${shared} shared` : ''].filter(Boolean).join(' · ');
  }

  const core = { ago, shortPath, homeOf, filterRows, openCommand, projectFacts };
  if (typeof module === 'object' && module.exports) module.exports = core;
  if (typeof window !== 'undefined') window.PlovaneProjectsCore = core;
  if (typeof document === 'undefined') return;

  // ------------------------------------------------------------------ the page

  const ROOT = location.protocol === 'file:' ? './' : '/whiteboard/';
  const API = `${window.PLOVANE_API_ORIGIN || location.origin}/api/v1/whiteboard`;
  const TOKEN = document.querySelector('meta[name="plovane-token"]')?.content || '';
  const ROLE_WORDS = { owner: 'Owner', editor: 'Can edit', viewer: 'Can view' };
  const S = { open: false, loading: false, projects: [], current: '', user: null, boards: [], boardsWhy: '', boardsCode: '',
              query: '', busy: '', error: '', returnFocus: null };
  const $ = (q, el = document) => el.querySelector(q);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const wb = () => window.PlovaneWhiteboard;
  const desktop = () => window.plovaneDesktop?.connectProject ? window.plovaneDesktop : null;

  /**
   * Input: path (string), options ({method, body})
   * Output: Promise<object> the envelope's data; a refusal throws with the server's sentence and code
   * Processing: Call a whiteboard route as the person.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function api(path, { method = 'GET', body } = {}) {
    const headers = { 'Content-Type': 'application/json', 'X-Plovane-Board': wb()?.plo || 'whiteboard.plo' };
    if (TOKEN) headers.Authorization = `Bearer ${TOKEN}`;
    const reply = await fetch(`${API}/${path}`, { method, headers, credentials: 'same-origin', body: body ? JSON.stringify(body) : undefined });
    let env = null; try { env = await reply.json() } catch (_) {}
    if (!env || !env.ok) { const err = new Error(env?.error?.message || `Request failed (${reply.status})`); err.code = env?.error?.code; throw err }
    return env.data;
  }

  /**
   * Input: text (string), error (boolean)
   * Output: void
   * Processing: Show a message with the whiteboard's own toast.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function say(text, error = false) { if (wb()?.toast) wb().toast(text, error) }

  /**
   * Input: none
   * Output: boolean whether the button and panel were added
   * Processing: Add the stylesheet, the Projects button in the top bar, a File menu entry and the panel.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function mount() {
    const right = $('.top-right'); if (!right) return false;
    const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = `${ROOT}projects.css`; document.head.append(css);
    const btn = document.createElement('button'); btn.id = 'projects-btn'; btn.type = 'button'; btn.className = 'square-btn projects-btn';
    btn.innerHTML = '<span aria-hidden="true">▤</span>'; btn.title = 'My projects'; btn.setAttribute('aria-label', 'My projects');
    btn.setAttribute('aria-haspopup', 'dialog'); btn.setAttribute('aria-expanded', 'false'); btn.setAttribute('aria-controls', 'projects-panel');
    const before = right.querySelector('[data-action="mission-control"]') || right.querySelector('[data-action="settings"]');
    right.insertBefore(btn, before || null);
    const menu = [...document.querySelectorAll('.menu-pop')].find(m => m.querySelector('[data-action="import"]'));
    if (menu) {
      const item = document.createElement('button'); item.type = 'button'; item.id = 'projects-menu-item'; item.textContent = 'My projects…';
      menu.insertBefore(item, menu.firstChild); item.addEventListener('click', () => toggle(true));
    }
    const shade = document.createElement('div'); shade.id = 'projects-shade'; shade.className = 'projects-shade'; shade.hidden = true;
    const panel = document.createElement('section'); panel.id = 'projects-panel'; panel.className = 'projects-panel';
    panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-modal', 'true'); panel.setAttribute('aria-labelledby', 'projects-title'); panel.tabIndex = -1;
    shade.append(panel); document.body.append(shade);
    btn.addEventListener('click', () => toggle(!S.open));
    shade.addEventListener('mousedown', e => { if (e.target === shade) toggle(false) });
    panel.addEventListener('click', onClick);
    panel.addEventListener('input', e => { if (e.target.id === 'projects-search') { S.query = e.target.value; drawLists() } });
    panel.addEventListener('keydown', onKeys);
    return true;
  }

  /**
   * Input: open (boolean)
   * Output: void
   * Processing: Show or hide the library; opening reloads both lists and puts focus in the search box.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function toggle(open) {
    if (open === S.open) return;
    S.open = open;
    $('#projects-shade').hidden = !open;
    $('#projects-btn')?.setAttribute('aria-expanded', String(open));
    if (open) {
      S.returnFocus = document.activeElement; S.error = ''; S.query = '';
      draw(); load();
    } else if (S.returnFocus?.focus) S.returnFocus.focus();
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Load the person's projects and shared boards together; a shared-board refusal becomes a note, not an error.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function load() {
    S.loading = true; draw();
    const [projects, boards] = await Promise.allSettled([api('projects'), api('collab/boards')]);
    S.loading = false;
    if (projects.status === 'fulfilled') {
      S.projects = projects.value.projects || []; S.current = projects.value.current || ''; S.user = projects.value.user;
    } else S.error = projects.reason.message;
    if (boards.status === 'fulfilled') { S.boards = boards.value.boards || []; S.boardsWhy = ''; S.boardsCode = '' }
    else { S.boards = []; S.boardsWhy = boards.reason.message; S.boardsCode = boards.reason.code || '' }
    draw();
    $('#projects-search')?.focus();
  }

  /**
   * Input: none
   * Output: void
   * Processing: Draw the whole panel: heading, who it belongs to, search, both lists.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function draw() {
    const panel = $('#projects-panel'); if (!panel) return;
    const who = S.user ? `Signed in as <b>${esc(S.user.email || 'you')}</b>` : 'Not signed in: these are the projects opened on this computer without an account';
    panel.innerHTML = `
      <header class="projects-head">
        <div><h2 id="projects-title">My projects</h2><p class="projects-who">${who}</p></div>
        <button type="button" class="projects-x" data-p="close" aria-label="Close">×</button>
      </header>
      <input id="projects-search" class="projects-search" type="search" placeholder="Search projects and shared boards" aria-label="Search projects and shared boards" value="${esc(S.query)}">
      ${S.error ? `<p class="projects-error" role="alert">${esc(S.error)}</p>` : ''}
      <div id="projects-lists" aria-live="polite"></div>`;
    drawLists();
  }

  /**
   * Input: none
   * Output: void
   * Processing: Draw the two lists for the search box's text.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function drawLists() {
    const box = $('#projects-lists'); if (!box) return;
    if (S.loading && !S.projects.length) { box.innerHTML = '<p class="projects-note">Loading your projects…</p>'; return }
    const home = homeOf(S.current);
    const projects = filterRows(S.projects, S.query, ['name', 'path']);
    const boards = filterRows(S.boards, S.query, ['title', 'project_name']);
    const local = projects.length ? `<ul class="projects-list">${projects.map(p => projectRow(p, home)).join('')}</ul>`
      : `<p class="projects-note">${S.query ? 'No project matches.' : 'No projects yet.'}</p>`;
    box.innerHTML = `
      <section class="projects-sec" aria-labelledby="projects-local-h">
        <h3 id="projects-local-h">On this computer <span class="projects-count">${S.projects.length}</span></h3>${local}
      </section>
      <section class="projects-sec" aria-labelledby="projects-shared-h">
        <h3 id="projects-shared-h">Shared boards <span class="projects-count">${S.boards.length}</span></h3>${sharedBlock(boards)}
      </section>`;
  }

  /**
   * Input: p (project row), home (string)
   * Output: string HTML of one project
   * Processing: Name, folder, facts, when it was last opened, and its buttons.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function projectRow(p, home) {
    const when = p.current ? '' : ago(p.opened_at);
    const facts = [projectFacts(p), when && `opened ${when}`].filter(Boolean).join(' · ');
    let action;
    if (p.current) action = '<span class="projects-here">Open now</span>';
    else if (!p.exists) action = '';
    else action = `<button type="button" class="projects-open" data-p="open-project" data-path="${esc(p.path)}" ${S.busy ? 'disabled' : ''}>${desktop() ? 'Open' : 'How to open'}</button>`;
    const forget = p.current ? '' : `<button type="button" class="projects-forget" data-p="forget" data-path="${esc(p.path)}" title="Remove from this list (the folder is not touched)" aria-label="Remove ${esc(p.name)} from this list">Remove</button>`;
    return `<li class="projects-item${p.current ? ' is-current' : ''}${p.exists ? '' : ' is-missing'}">
      <span class="projects-tile" aria-hidden="true">${esc((p.name || '?').slice(0, 2).toUpperCase())}</span>
      <span class="projects-main"><b class="projects-name">${esc(p.name)}</b><span class="projects-path" title="${esc(p.path)}">${esc(shortPath(p.path, home))}</span><span class="projects-facts">${esc(facts)}</span></span>
      <span class="projects-actions">${action}${forget}</span></li>`;
  }

  /**
   * Input: boards (shared board rows after the search)
   * Output: string HTML of the shared list, or why it is empty
   * Processing: Each board with its project, role, people and last change; a note when signed out or not set up.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function sharedBlock(boards) {
    if (S.boardsWhy) {
      const signIn = S.boardsCode === 'UNAUTHENTICATED' && $('.sign-in-btn') ? ' <a href="/auth/login.html" target="_blank" rel="noopener">Sign in</a>' : '';
      return `<p class="projects-note">${esc(S.boardsCode === 'UNAUTHENTICATED' ? 'Sign in to see the boards shared with you.' : S.boardsWhy)}${signIn}</p>`;
    }
    if (S.loading && !S.boards.length) return '<p class="projects-note">Loading shared boards…</p>';
    if (!boards.length) return `<p class="projects-note">${S.query ? 'No shared board matches.' : 'No shared boards yet. Share a whiteboard, or join one from an invite link.'}</p>`;
    return `<ul class="projects-list">${boards.map(b => {
      const facts = [b.project_name, `${b.people} ${b.people === 1 ? 'person' : 'people'}`, ago(b.updated_at) && `changed ${ago(b.updated_at)}`].filter(Boolean).join(' · ');
      const label = b.file ? 'Open' : 'Open here';
      const hint = b.file ? `Switch to ${b.file}` : 'Bring this board into the project open now';
      return `<li class="projects-item">
        <span class="projects-tile is-shared" aria-hidden="true">⇪</span>
        <span class="projects-main"><b class="projects-name">${esc(b.title || 'Untitled board')}</b><span class="projects-facts">${esc(facts)}</span></span>
        <span class="projects-actions"><span class="projects-role role-${esc(b.role)}">${esc(ROLE_WORDS[b.role] || b.role)}</span><button type="button" class="projects-open" data-p="open-board" data-id="${esc(b.board_id)}" title="${esc(hint)}" ${S.busy ? 'disabled' : ''}>${label}</button></span></li>`;
    }).join('')}</ul>`;
  }

  /**
   * Input: e (MouseEvent)
   * Output: Promise<void>
   * Processing: The panel's buttons: close, open a project, remove one from the list, open a shared board, copy.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function onClick(e) {
    const el = e.target.closest('[data-p]'); if (!el || el.disabled) return;
    const what = el.dataset.p;
    if (what === 'close') return toggle(false);
    if (what === 'copy') {
      try { await navigator.clipboard.writeText(el.dataset.text); el.textContent = 'Copied' } catch (_) { el.textContent = 'Select and copy' }
      return;
    }
    if (what === 'forget') return act(async () => {
      await api('projects/forget', { method: 'POST', body: { path: el.dataset.path } });
      S.projects = S.projects.filter(p => p.path !== el.dataset.path); say('Removed from your list. The folder was not touched.');
    });
    if (what === 'open-project') {
      const path = el.dataset.path, app = desktop();
      if (!app) return showCommand(el, path);
      return act(async () => {
        const connection = await app.connectProject(path);
        await app.openWhiteboard(connection.url);
      });
    }
    if (what === 'open-board') return act(async () => {
      const opened = await api('collab/open', { method: 'POST', body: { board_id: el.dataset.id } });
      toggle(false);
      await wb()?.switchBoard?.(opened.file);
      say(`Opened “${opened.title || 'shared board'}” (${ROLE_WORDS[opened.role] || opened.role}).`);
    });
  }

  /**
   * Input: el (button), path (string)
   * Output: void
   * Processing: In a browser this page cannot switch folders: show the command that opens that project, with Copy.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function showCommand(el, path) {
    const item = el.closest('.projects-item'); if (!item || item.querySelector('.projects-cmd')) return;
    const cmd = openCommand(path);
    const box = document.createElement('div'); box.className = 'projects-cmd';
    box.innerHTML = `<p>Run this in a terminal to open it (the desktop app switches projects with one click):</p><div class="projects-cmd-row"><code>${esc(cmd)}</code><button type="button" data-p="copy" data-text="${esc(cmd)}">Copy</button></div>`;
    item.append(box);
    box.querySelector('button').focus();
  }

  /**
   * Input: work (async function)
   * Output: Promise<void>
   * Processing: Run one action with the buttons disabled; show its refusal in the panel.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function act(work) {
    S.busy = 'yes'; S.error = ''; drawLists();
    try { await work() } catch (err) { S.error = err.message || String(err) }
    S.busy = '';
    if (S.open) draw();
  }

  /**
   * Input: e (KeyboardEvent)
   * Output: void
   * Processing: Esc closes; Tab stays inside the panel.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function onKeys(e) {
    if (e.key === 'Escape') { e.stopPropagation(); toggle(false); return }
    if (e.key !== 'Tab') return;
    const items = [...$('#projects-panel').querySelectorAll('button:not([disabled]), input, a[href]')].filter(x => x.offsetParent !== null);
    if (!items.length) return;
    const first = items[0], last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus() }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
  }

  if (location.protocol === 'file:') return;
  if (!mount()) return;
  window.PlovaneProjects = { open: () => toggle(true), close: () => toggle(false) };
})();
