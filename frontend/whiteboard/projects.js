/**
 * Input: the whiteboard page (window.PlovaneWhiteboard) and the local server's /projects, /github and /collab routes
 * Output: the shared helpers of the projects library (window.PlovaneProjectsCore, also used by projects-page.js);
 *   on the whiteboard: a Projects button and File menu entry that open the library page, a branch chip with Save to
 *   GitHub and Get updates, the autosave timer, and opening a shared board sent from the library (#board=<id>)
 * Processing: The chip reads /github/status for the project open now; autosave saves on the person's chosen timer
 *   only while this page is open and only when something changed.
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

  const API = `${window.PLOVANE_API_ORIGIN || location.origin}/api/v1/whiteboard`;
  const LIBRARY = '/whiteboard/projects';
  const BRANCH_SVG = '<svg class="git-ico" viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><path fill="currentColor" d="M5 3.25a.75.75 0 11-1.5 0 .75.75 0 011.5 0zm0 2.122a2.25 2.25 0 10-1.5 0v5.256a2.251 2.251 0 101.5 0V9.25h4.5A2.25 2.25 0 0012 7V5.372a2.25 2.25 0 10-1.5 0V7a.75.75 0 01-.75.75H5V5.372zM4.25 12a.75.75 0 100 1.5.75.75 0 000-1.5zm7-8.75a.75.75 0 100 1.5.75.75 0 000-1.5z"/></svg>';
  const TOKEN = document.querySelector('meta[name="plovane-token"]')?.content || '';
  const S = { git: null, open: false, busy: false, timer: 0, lastAutosave: 0, autosaveError: '' };
  const $ = (q, el = document) => el.querySelector(q);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const wb = () => window.PlovaneWhiteboard;
  const say = (text, error = false) => wb()?.toast?.(text, error);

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
    if (!env || !env.ok) { const err = new Error(env?.error?.message || `Request failed (${reply.status})`); err.code = env?.error?.code; err.detail = env?.error?.detail; throw err }
    return env.data;
  }

  /**
   * Input: none
   * Output: boolean whether the controls were added
   * Processing: Add the stylesheet, the Projects button, the File menu entry, the branch chip and its popover.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function mount() {
    const right = $('.top-right'); if (!right) return false;
    const css = document.createElement('link'); css.rel = 'stylesheet'; css.href = `${ROOT}projects.css`; document.head.append(css);
    const btn = document.createElement('a'); btn.id = 'projects-btn'; btn.className = 'square-btn projects-btn'; btn.href = LIBRARY;
    btn.innerHTML = '<span aria-hidden="true">▤</span>'; btn.title = 'Your projects (all projects, branches and GitHub)'; btn.setAttribute('aria-label', 'Your projects');
    const links = $('.top-links') || right, before = links.querySelector('[data-action="mission-control"]') || links.querySelector('[data-action="settings"]');
    links.insertBefore(btn, before || null);
    const chip = document.createElement('button'); chip.type = 'button'; chip.id = 'git-chip'; chip.className = 'git-chip'; chip.hidden = true;
    chip.setAttribute('aria-haspopup', 'dialog'); chip.setAttribute('aria-expanded', 'false'); chip.setAttribute('aria-controls', 'git-pop');
    right.insertBefore(chip, right.querySelector('.project-name')?.nextSibling || null);
    const pop = document.createElement('section'); pop.id = 'git-pop'; pop.className = 'git-pop'; pop.hidden = true;
    pop.setAttribute('role', 'dialog'); pop.setAttribute('aria-label', 'GitHub for this project');
    document.body.append(pop);
    const menu = [...document.querySelectorAll('.menu-pop')].find(m => m.querySelector('[data-action="import"]'));
    if (menu) {
      const item = document.createElement('button'); item.type = 'button'; item.id = 'projects-menu-item'; item.textContent = 'Your projects…';
      menu.insertBefore(item, menu.firstChild); item.addEventListener('click', () => { location.href = LIBRARY });
    }
    chip.addEventListener('click', () => toggle(!S.open));
    const name = $('.project-name'); if (name) new MutationObserver(drawChip).observe(name, { childList: true, characterData: true, subtree: true });
    pop.addEventListener('click', onClick);
    pop.addEventListener('submit', e => { e.preventDefault(); save(String(new FormData(e.target).get('message') || '')) });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && S.open) toggle(false) });
    document.addEventListener('mousedown', e => { if (S.open && !pop.contains(e.target) && !chip.contains(e.target)) toggle(false) });
    return true;
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Read this project's GitHub state, redraw the chip, and (re)start the autosave timer.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function refresh() {
    try { S.git = await api('github/status') } catch (err) { S.git = { error: err.message } }
    drawChip(); if (S.open) drawPop();
    schedule();
  }

  /**
   * Input: none
   * Output: string
   * Processing: The project's name as the first line of the chip's hint, since the bar itself does not show it; empty while it is not known.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function projectLine() { const name = $('.project-name')?.textContent.trim(); return name && name !== 'Connecting…' ? `Project ${name}\n` : '' }

  /**
   * Input: none
   * Output: void
   * Processing: The chip: the branch and how many changes are unsaved, with the project's name in its hint; hidden when the folder is not a repository.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function drawChip() {
    const chip = $('#git-chip'), g = S.git;
    if (!chip) return;
    if (!g || g.error) { chip.hidden = true; return }
    chip.hidden = false;
    if (!g.repo) { chip.innerHTML = `${BRANCH_SVG}<span>Not on GitHub</span>`; chip.title = `${projectLine()}Put this project on GitHub`; chip.className = 'git-chip is-off'; return }
    const pending = (g.changed || 0) + (g.ahead || 0);
    chip.className = `git-chip${pending ? ' is-pending' : g.remote ? ' is-saved' : ''}`;
    chip.innerHTML = `${BRANCH_SVG}<span class="git-name">${esc(g.branch || 'detached')}</span>${pending ? `<b>${pending}</b>` : g.remote ? '<span class="git-ok" aria-hidden="true">✓</span>' : ''}`;
    chip.title = `${projectLine()}Branch ${g.branch || '(detached)'}${g.changed ? `, ${g.changed} unsaved change${g.changed === 1 ? '' : 's'}` : ''}${g.ahead ? `, ${g.ahead} to push` : ''}${g.behind ? `, ${g.behind} new on GitHub` : ''}`;
    chip.setAttribute('aria-label', chip.title);
  }

  /**
   * Input: open (boolean)
   * Output: void
   * Processing: Show or hide the popover under the chip, fresh each time it opens.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function toggle(open) {
    S.open = open;
    $('#git-pop').hidden = !open;
    $('#git-chip').setAttribute('aria-expanded', String(open));
    if (!open) return;
    const r = $('#git-chip').getBoundingClientRect();
    Object.assign($('#git-pop').style, { top: `${r.bottom + 8}px`, right: `${Math.max(8, innerWidth - r.right)}px` });
    drawPop(); refresh();
    $('#git-pop input, #git-pop button')?.focus();
  }

  /**
   * Input: none
   * Output: void
   * Processing: The popover: state, a save box with a message, Get updates, and a link to the library.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function drawPop() {
    const pop = $('#git-pop'), g = S.git || {};
    const repo = g.remote?.github;
    let body;
    if (!g.repo || !g.remote) {
      body = `<p class="git-note">${g.repo ? 'This project uses git, but it is not on GitHub yet.' : 'This project is not on GitHub yet.'}</p>
        <a class="git-btn git-primary" href="${LIBRARY}#open=current">Put it on GitHub</a>`;
    } else {
      const parts = [g.changed ? `${g.changed} unsaved change${g.changed === 1 ? '' : 's'}` : '', g.ahead ? `${g.ahead} to push` : '', g.behind ? `${g.behind} new on GitHub` : ''].filter(Boolean);
      body = `<p class="git-state ${parts.length ? 'pending' : 'good'}">${esc(parts.join(' · ') || 'Everything is saved to GitHub')}</p>
        ${repo ? `<a class="git-repo" href="${esc(repo.html_url)}/tree/${encodeURIComponent(g.branch || '')}" target="_blank" rel="noopener">${esc(repo.full_name)} · ${esc(g.branch || '')} ↗</a>` : ''}
        <form class="git-save"><label for="git-msg">What changed? <span>(optional)</span></label>
          <input id="git-msg" name="message" maxlength="500" placeholder="e.g. Add the login page" autocomplete="off">
          <div class="git-row"><button class="git-btn git-primary" type="submit" ${S.busy ? 'disabled' : ''}>${S.busy ? 'Saving…' : 'Save to GitHub'}</button>
          <button class="git-btn" type="button" data-g="pull" ${S.busy ? 'disabled' : ''}>Get updates</button></div></form>
        ${g.autosave?.on ? `<p class="git-small">Autosave is on: every ${g.autosave.minutes} minutes while this page is open.${S.autosaveError ? ` Last try: ${esc(S.autosaveError)}` : ''}</p>` : ''}`;
    }
    pop.innerHTML = `<header><b>${esc(g.branch ? `On ${g.branch}` : 'GitHub')}</b><button type="button" class="git-x" data-g="close" aria-label="Close">×</button></header>${body}
      <a class="git-more" href="${LIBRARY}">All your projects and branches →</a>`;
  }

  /**
   * Input: message (string), auto (boolean)
   * Output: Promise<void>
   * Processing: Commit and push this project; secrets and conflicts come back as a sentence to act on.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function save(message, auto = false) {
    if (S.busy) return;
    S.busy = true; if (S.open) drawPop();
    try {
      const done = await api('github/save', { method: 'POST', body: { message } });
      S.autosaveError = '';
      if (!auto) say(done.pushed ? (done.committed ? `Saved to GitHub on ${done.branch}.` : `Nothing new to commit; ${done.branch} is pushed.`) : (done.message || 'Saved on this computer.'));
    } catch (err) {
      const files = err.detail?.files?.map(f => f.path).join(', ');
      const text = err.code === 'SECRETS' && files ? `Not saved: ${files} look like secrets. Add them to .gitignore, then save again.` : err.message;
      if (auto) { if (text !== S.autosaveError) say(`Autosave: ${text}`, true); S.autosaveError = text } else say(text, true);
    }
    S.busy = false;
    await refresh();
  }

  /**
   * Input: e (MouseEvent)
   * Output: Promise<void>
   * Processing: Popover buttons: close, get updates.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function onClick(e) {
    const el = e.target.closest('[data-g]'); if (!el || el.disabled) return;
    if (el.dataset.g === 'close') return toggle(false);
    if (el.dataset.g === 'pull') {
      S.busy = true; drawPop();
      try { const d = await api('github/pull', { method: 'POST', body: {} }); say(d.before === d.after ? 'Already up to date.' : 'Got the latest from GitHub.') }
      catch (err) { say(err.message, true) }
      S.busy = false; await refresh(); wb()?.refresh?.();
    }
  }

  /**
   * Input: none
   * Output: void
   * Processing: When autosave is on, check once a minute and save when the chosen time has passed and something changed.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function schedule() {
    const auto = S.git?.autosave;
    if (!auto?.on || !S.git?.remote) { clearInterval(S.timer); S.timer = 0; return }
    if (S.timer) return;
    S.lastAutosave = Date.now();
    S.timer = setInterval(async () => {
      const every = (S.git?.autosave?.minutes || 10) * 60000;
      if (Date.now() - S.lastAutosave < every || S.busy || document.hidden) return;
      S.lastAutosave = Date.now();
      try { S.git = await api('github/status') } catch (_) { return }
      if (S.git.changed || S.git.ahead) save(`Autosave from Plovane (${new Date().toISOString().slice(0, 16).replace('T', ' ')})`, true);
    }, 60000);
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: The library sent a shared board (#board=<id>): open it in this project and switch to it.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function openSharedFromHash() {
    const m = location.hash.match(/(?:^#|&)board=([A-Za-z0-9-]{1,64})/); if (!m) return;
    history.replaceState(null, '', location.pathname + location.search);
    try {
      const opened = await api('collab/open', { method: 'POST', body: { board_id: m[1] } });
      for (let i = 0; i < 40 && !wb()?.switchBoard; i++) await new Promise(r => setTimeout(r, 100));
      await wb()?.switchBoard?.(opened.file);
      say(`Opened “${opened.title || 'shared board'}”.`);
    } catch (err) { say(err.message, true) }
  }

  const ROOT = location.protocol === 'file:' ? './' : '/whiteboard/';
  if (location.protocol === 'file:' || !document.querySelector('.top-right')) return;  // the library page uses only the helpers
  if (!mount()) return;
  refresh();
  openSharedFromHash();
  addEventListener('focus', () => { if (!S.busy) refresh() });
  addEventListener('plovane-file-saved', () => refresh());
  window.PlovaneProjects = { refresh, save };
})();
