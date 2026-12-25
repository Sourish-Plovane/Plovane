/**
 * Input: projects.html, window.PlovaneProjectsCore (projects.js), the local server's /projects, /collab and /github
 *   routes; in the desktop app, window.plovaneDesktop.connectProject and openWhiteboard
 * Output: the projects library page: a card per project with its branch and GitHub state, a details drawer (save to
 *   GitHub, pull, branches, autosave, connect), the shared boards, and the GitHub account chip
 * Processing: Loads the person's projects and shared boards, then each project's GitHub state four at a time.
 *   Every action calls the server, shows its answer as a toast and reloads that one card.
 * Changed by: Claude Opus 5.5
 * Date: 2026-12-23
 */
(() => {
  'use strict';
  const P = window.PlovaneProjectsCore;
  const API = `${location.origin}/api/v1/whiteboard`;
  const TOKEN = document.querySelector('meta[name="plovane-token"]')?.content || '';
  const ROLE_WORDS = { owner: 'Owner', editor: 'Can edit', viewer: 'Can view' };
  const AUTOSAVE_MINUTES = [5, 10, 15, 30, 60];
  const TOKEN_URL = 'https://github.com/settings/personal-access-tokens/new';
  const S = { projects: [], current: '', user: null, boards: [], boardsWhy: '', boardsCode: '', git: {}, account: null,
              filter: 'all', query: '', sort: 'recent', open: null, busy: new Set(), loaded: false, error: '' };
  const $ = (q, el = document) => el.querySelector(q);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const desktop = () => window.plovaneDesktop?.connectProject ? window.plovaneDesktop : null;
  const plural = (n, word, many = word + 's') => `${n} ${n === 1 ? word : many}`;

  document.body.dataset.theme = document.documentElement.dataset.theme || 'light';

  /**
   * Input: path (string), options ({method, body, query})
   * Output: Promise<object> the envelope's data; a refusal throws an Error with code and detail
   * Processing: Call a whiteboard route as the person.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function api(path, { method = 'GET', body, query } = {}) {
    const headers = { 'Content-Type': 'application/json' };
    if (TOKEN) headers.Authorization = `Bearer ${TOKEN}`;
    const qs = query ? '?' + new URLSearchParams(query) : '';
    let reply;
    try { reply = await fetch(`${API}/${path}${qs}`, { method, headers, credentials: 'same-origin', body: body ? JSON.stringify(body) : undefined }) }
    catch (_) { const err = new Error('Plovane is not running on this computer, or the connection dropped.'); err.code = 'OFFLINE'; throw err }
    let env = null; try { env = await reply.json() } catch (_) {}
    if (!env || !env.ok) {
      const err = new Error(env?.error?.message || `Request failed (${reply.status})`);
      err.code = env?.error?.code; err.detail = env?.error?.detail; throw err;
    }
    return env.data;
  }

  /**
   * Input: text (string), kind ('' | 'error' | 'ok'), link ({href, text} | null)
   * Output: void
   * Processing: One toast at the bottom, gone after a few seconds (errors stay longer).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function toast(text, kind = '', link = null) {
    const el = $('#pl-toast');
    el.className = `pl-toast ${kind}`;
    el.innerHTML = esc(text) + (link ? ` <a href="${esc(link.href)}" target="_blank" rel="noopener">${esc(link.text)}</a>` : '');
    el.hidden = false;
    clearTimeout(toast.timer);
    toast.timer = setTimeout(() => { el.hidden = true }, kind === 'error' ? 9000 : 4500);
  }

  // ------------------------------------------------------------------ loading

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Projects, shared boards and the GitHub account together; then each project's git state.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function loadAll() {
    const [projects, boards, account] = await Promise.allSettled([api('projects'), api('collab/boards'), api('github/account')]);
    if (projects.status === 'fulfilled') {
      S.projects = projects.value.projects || []; S.current = projects.value.current || ''; S.user = projects.value.user;
    } else S.error = projects.reason.message;
    if (boards.status === 'fulfilled') { S.boards = boards.value.boards || []; S.boardsWhy = '' }
    else { S.boards = []; S.boardsWhy = boards.reason.message; S.boardsCode = boards.reason.code || '' }
    S.account = account.status === 'fulfilled' ? account.value : { connected: false };
    S.loaded = true;
    drawAll();
    const wanted = location.hash.match(/(?:^#|&)open=([^&]+)/);  // the whiteboard's "Put it on GitHub" link
    if (wanted) {
      history.replaceState(null, '', location.pathname);
      const path = wanted[1] === 'current' ? S.current : decodeURIComponent(wanted[1]);
      if (S.projects.some(p => p.path === path)) openDrawer(path);
    }
    await pool(S.projects.filter(p => p.exists).map(p => () => loadGit(p.path)), 4);
  }

  /**
   * Input: tasks (Array<() => Promise>), size (number)
   * Output: Promise<void>
   * Processing: Run the tasks with at most size at once.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function pool(tasks, size) {
    const queue = [...tasks];
    await Promise.all(Array.from({ length: Math.min(size, queue.length) }, async () => { while (queue.length) await queue.shift()() }));
  }

  /**
   * Input: path (string)
   * Output: Promise<void>
   * Processing: One project's GitHub state; redraw its card (and the drawer when it shows that project).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function loadGit(path) {
    try { S.git[path] = await api('github/status', { query: { path } }) }
    catch (err) { S.git[path] = { error: err.message } }
    drawCard(path);
    if (S.open === path) drawDrawer();
  }

  // ------------------------------------------------------------------ pure-ish view helpers

  /**
   * Input: g (git status | undefined)
   * Output: {text, tone} one line about the project's GitHub state
   * Processing: The most useful thing to say: not a repo, not on GitHub, unsaved changes, to push, behind, up to date.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function gitLine(g) {
    if (!g) return { text: 'Checking GitHub…', tone: 'muted' };
    if (g.error) return { text: g.error, tone: 'bad' };
    if (!g.repo) return { text: 'Not on GitHub yet', tone: 'muted' };
    if (!g.remote) return { text: 'Git only on this computer', tone: 'muted' };
    const parts = [];
    if (g.changed) parts.push(plural(g.changed, 'unsaved change'));
    if (g.ahead) parts.push(`${g.ahead} to push`);
    if (g.behind) parts.push(`${g.behind} new on GitHub`);
    if (!g.upstream && g.branch) parts.push('branch not on GitHub yet');
    if (!parts.length) return { text: 'Saved to GitHub', tone: 'good' };
    return { text: parts.join(' · '), tone: g.behind ? 'warn' : 'pending' };
  }

  /**
   * Input: p (project)
   * Output: boolean
   * Processing: Whether the project passes the filter tabs.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function passes(p) {
    const g = S.git[p.path];
    if (S.filter === 'github') return !!g?.remote?.github;
    if (S.filter === 'local') return !g?.remote?.github;
    if (S.filter === 'unsaved') return !!(g?.changed || g?.ahead);
    return true;
  }

  /**
   * Input: none
   * Output: object[] the projects to show, filtered, searched and sorted (the open one first when sorted by recent)
   * Processing: Search covers name, folder, branch and the GitHub repo name.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function visible() {
    const rows = S.projects.map(p => ({ ...p, branch: S.git[p.path]?.branch || '', repo: S.git[p.path]?.remote?.github?.full_name || '' }));
    const found = P.filterRows(rows, S.query, ['name', 'path', 'branch', 'repo']).filter(passes);
    if (S.sort === 'name') return found.sort((a, b) => a.name.localeCompare(b.name));
    return found.sort((a, b) => (b.current - a.current) || (b.opened_at - a.opened_at));
  }

  // ------------------------------------------------------------------ drawing

  /**
   * Input: none
   * Output: void
   * Processing: Header chips, the project grid and the shared boards.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function drawAll() {
    $('#pl-who').innerHTML = S.user ? `Signed in as <b>${esc(S.user.email)}</b>` : 'Not signed in';
    drawAccount();
    drawGrid();
    drawShared();
  }

  /**
   * Input: none
   * Output: void
   * Processing: The GitHub chip: Connect GitHub, or the account with a menu to disconnect.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function drawAccount() {
    const a = S.account, box = $('#pl-github');
    if (!a) { box.innerHTML = ''; return }
    if (!a.connected) {
      box.innerHTML = `<button class="pl-btn pl-btn-github" data-a="connect-account">${GH_ICON} Connect GitHub</button>${a.problem ? `<span class="pl-warn-dot" title="${esc(a.problem)}">!</span>` : ''}`;
      return;
    }
    const me = a.account || {};
    box.innerHTML = `<button class="pl-account" data-a="account-menu" aria-haspopup="menu" aria-expanded="false">${me.avatar_url ? `<img src="${esc(me.avatar_url)}" alt="" width="22" height="22">` : GH_ICON}<span>@${esc(me.login)}</span></button>`;
  }

  /**
   * Input: none
   * Output: void
   * Processing: The project table, or a loading or empty state.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function drawGrid() {
    const grid = $('#pl-grid');
    grid.setAttribute('aria-busy', String(!S.loaded));
    const head = `<div class="pl-tr pl-thead" role="row"><span role="columnheader">Project</span><span role="columnheader">Branch</span><span role="columnheader">Status</span><span role="columnheader">Last commit</span><span role="columnheader"><span class="pl-visually-hidden">Actions</span></span></div>`;
    if (!S.loaded) { grid.innerHTML = head + Array.from({ length: 4 }, () => '<div class="pl-tr pl-skeleton" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div>').join(''); return }
    if (S.error) { grid.innerHTML = `<div class="pl-empty pl-bad">${esc(S.error)}</div>`; return }
    const rows = visible();
    $('#pl-count').textContent = S.projects.length;
    $('#pl-sub').textContent = S.projects.length ? `${plural(S.projects.length, 'project')} on this computer${S.boards.length ? ` · ${plural(S.boards.length, 'shared board')}` : ''}`
      : 'Projects you open in Plovane show up here.';
    if (!rows.length) {
      grid.innerHTML = `<div class="pl-empty">${S.query || S.filter !== 'all' ? 'No projects match. <button class="pl-link" data-a="clear">Clear filters</button>' : 'No projects yet. Open a folder in Plovane and it shows up here.'}</div>`;
      return;
    }
    grid.innerHTML = head + rows.map(cardHTML).join('');
  }

  /**
   * Input: path (string)
   * Output: void
   * Processing: Redraw one row in place (after its git state arrives or an action finishes).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function drawCard(path) {
    const old = document.querySelector(`.pl-row[data-path="${CSS.escape(path)}"]`);
    const p = S.projects.find(x => x.path === path);
    if (!p) return;
    if (!old || !passes(p)) { drawGrid(); return }
    const wrap = document.createElement('div'); wrap.innerHTML = cardHTML(p);
    old.replaceWith(wrap.firstElementChild);
  }

  /**
   * Input: p (project)
   * Output: string HTML of one project row
   * Processing: Name and folder, branch, GitHub status and repository, last commit, and the row's buttons.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function cardHTML(p) {
    const g = S.git[p.path], line = p.exists ? gitLine(g) : { text: 'Folder not found', tone: 'muted' }, busy = S.busy.has(p.path);
    const home = P.homeOf(S.current);
    const repo = g?.remote?.github;
    const branch = g?.branch ? `<span class="pl-branch" title="${esc(g.branch)}">${BRANCH_ICON}<span>${esc(g.branch)}</span></span>` : g?.detached ? '<span class="pl-branch">detached</span>' : '<span class="pl-dim">—</span>';
    const last = g?.last_commit ? `<span class="pl-last" title="${esc(g.last_commit.subject)}">${esc(g.last_commit.subject)}</span><span class="pl-dim">${esc(P.ago(g.last_commit.when))}${g.last_commit.author ? ` by ${esc(g.last_commit.author)}` : ''}</span>` : `<span class="pl-dim">${p.exists ? '—' : ''}</span>`;
    let primary = '';
    if (p.exists && g?.repo && g.remote && (g.changed || g.ahead || !g.upstream)) primary = `<button class="pl-btn pl-btn-primary pl-btn-sm" data-a="save" data-path="${esc(p.path)}" ${busy ? 'disabled' : ''}>${busy ? 'Saving…' : 'Commit & push'}</button>`;
    else if (p.exists && g && !g.error && !g.remote) primary = `<button class="pl-btn pl-btn-sm" data-a="details" data-path="${esc(p.path)}">Publish</button>`;
    const open = p.current ? '<span class="pl-badge pl-badge-current">Current</span>'
      : p.exists ? `<button class="pl-btn pl-btn-sm" data-a="open" data-path="${esc(p.path)}">Open</button>` : '';
    const meta = [p.exists ? P.projectFacts(p) : '', p.current ? '' : `opened ${P.ago(p.opened_at)}`, p.settings?.autosave?.on ? `autosave ${p.settings.autosave.minutes} min` : ''].filter(Boolean).join(' · ');
    return `<div class="pl-tr pl-row${p.current ? ' is-current' : ''}${p.exists ? '' : ' is-missing'}" role="row" data-path="${esc(p.path)}">
      <button class="pl-row-hit" data-a="details" data-path="${esc(p.path)}" aria-label="Details for ${esc(p.name)}"></button>
      <span class="pl-cell pl-c-name" role="cell">${FOLDER_ICON}<span class="pl-name-wrap"><span class="pl-name">${esc(p.name)}</span><span class="pl-path" title="${esc(p.path)}">${esc(P.shortPath(p.path, home, 44))}</span></span></span>
      <span class="pl-cell" role="cell">${branch}</span>
      <span class="pl-cell pl-c-status" role="cell"><span class="pl-state tone-${line.tone}"><i aria-hidden="true"></i>${esc(line.text)}</span>${repo ? `<a href="${esc(repo.html_url)}" target="_blank" rel="noopener" class="pl-repo">${GH_ICON}${esc(repo.full_name)}</a>` : `<span class="pl-dim pl-small-meta">${esc(meta)}</span>`}</span>
      <span class="pl-cell pl-c-last" role="cell">${last}</span>
      <span class="pl-cell pl-c-actions" role="cell">${primary}${open}<button class="pl-icon-btn" data-a="details" data-path="${esc(p.path)}" aria-label="More for ${esc(p.name)}" title="Details">${MORE_ICON}</button></span>
    </div>`;
  }

  /**
   * Input: none
   * Output: void
   * Processing: The shared boards table, or why there are none.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function drawShared() {
    const box = $('#pl-shared');
    $('#pl-shared-count').textContent = S.boards.length || '';
    if (!S.loaded) { box.innerHTML = ''; return }
    if (S.boardsWhy) {
      box.innerHTML = `<div class="pl-empty">${esc(S.boardsCode === 'UNAUTHENTICATED' ? 'Sign in to see the boards people share with you.' : S.boardsWhy)}</div>`;
      return;
    }
    const rows = P.filterRows(S.boards, S.query, ['title', 'project_name']);
    if (!rows.length) { box.innerHTML = `<div class="pl-empty">${S.query ? 'No shared boards match.' : 'No shared boards yet. Use Share on a whiteboard to invite people.'}</div>`; return }
    box.innerHTML = `<div class="pl-tr pl-thead pl-shared-tr" role="row"><span role="columnheader">Board</span><span role="columnheader">Role</span><span role="columnheader">People</span><span role="columnheader">Updated</span><span role="columnheader"><span class="pl-visually-hidden">Actions</span></span></div>` +
      rows.map(b => `<div class="pl-tr pl-shared-tr" role="row">
        <span class="pl-cell pl-c-name" role="cell">${BOARD_ICON}<span class="pl-name-wrap"><span class="pl-name">${esc(b.title || 'Untitled board')}</span><span class="pl-path">${esc(b.project_name || '')}</span></span></span>
        <span class="pl-cell" role="cell"><span class="pl-badge role-${esc(b.role)}">${esc(ROLE_WORDS[b.role] || b.role)}</span></span>
        <span class="pl-cell pl-dim" role="cell">${esc(String(b.people))}</span>
        <span class="pl-cell pl-dim" role="cell">${esc(P.ago(b.updated_at) || '—')}</span>
        <span class="pl-cell pl-c-actions" role="cell"><a class="pl-btn pl-btn-sm" href="/whiteboard#board=${encodeURIComponent(b.board_id)}">${b.file ? 'Open' : 'Open here'}</a></span>
      </div>`).join('');
  }

  // ------------------------------------------------------------------ the details drawer

  /**
   * Input: path (string | null)
   * Output: void
   * Processing: Open (or close) the drawer for one project and load its git state fresh.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function openDrawer(path) {
    S.open = path;
    const drawer = $('#pl-drawer');
    drawer.hidden = !path;
    document.body.classList.toggle('pl-drawer-open', !!path);
    if (!path) { S.returnFocus?.focus?.(); return }
    S.returnFocus = document.activeElement;
    drawDrawer();
    drawer.querySelector('.pl-x')?.focus();
    if (S.projects.find(p => p.path === path)?.exists) loadGit(path);
  }

  /**
   * Input: none
   * Output: void
   * Processing: The drawer: GitHub state and actions, branches, autosave, changed files, connect form, remove.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function drawDrawer() {
    const drawer = $('#pl-drawer'), p = S.projects.find(x => x.path === S.open);
    if (!p) { openDrawer(null); return }
    const g = S.git[p.path], busy = S.busy.has(p.path), dis = busy ? 'disabled' : '';
    const auto = p.settings?.autosave || { on: false, minutes: 10 };
    let body;
    if (!p.exists) body = '<p class="pl-note">This folder was moved or deleted. Remove it from the list, or open it from its new place.</p>';
    else if (!g) body = '<p class="pl-note">Checking GitHub…</p>';
    else if (g.error) body = `<p class="pl-note pl-bad">${esc(g.error)}</p>`;
    else if (!g.repo || !g.remote) body = connectHTML(p, g, dis);
    else body = repoHTML(p, g, dis, auto);
    drawer.innerHTML = `<header class="pl-drawer-head"><div><h2 id="pl-drawer-title">${esc(p.name)}</h2><span class="pl-path">${esc(p.path)}</span></div>
        <button class="pl-x" data-a="close-drawer" aria-label="Close">×</button></header>
      <div class="pl-drawer-body">${body}
        <section class="pl-sec"><h3>On this computer</h3><div class="pl-row-buttons">
          ${p.current ? '<span class="pl-here">Open now</span>' : p.exists ? `<button class="pl-btn" data-a="open" data-path="${esc(p.path)}">Open project</button>` : ''}
          ${p.current ? '' : `<button class="pl-btn pl-btn-danger-ghost" data-a="forget" data-path="${esc(p.path)}">Remove from list</button>`}</div>
          <p class="pl-small">Removing only takes it off this list. The folder and its files are not touched.</p></section>
      </div>`;
  }

  /**
   * Input: p (project), g (git status), dis (string), auto ({on, minutes})
   * Output: string HTML for a project on GitHub
   * Processing: Save box, pull, branch switcher, autosave, and the changed files.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function repoHTML(p, g, dis, auto) {
    const repo = g.remote.github, line = gitLine(g);
    const branchOptions = (g.branches || []).map(b => `<option value="${esc(b)}" ${b === g.branch ? 'selected' : ''}>${esc(b)}</option>`).join('');
    const changes = (g.changes || []).slice(0, 60).map(c => `<li><span class="pl-chg chg-${esc(c.state)}">${esc(c.state[0].toUpperCase())}</span><span title="${esc(c.path)}">${esc(c.path)}</span></li>`).join('');
    return `<section class="pl-sec">
        <div class="pl-state tone-${line.tone}"><i aria-hidden="true"></i>${esc(line.text)}</div>
        <p class="pl-small">${repo ? `<a href="${esc(repo.html_url)}${g.branch ? `/tree/${encodeURIComponent(g.branch)}` : ''}" target="_blank" rel="noopener">${GH_ICON} ${esc(repo.full_name)}</a>` : esc(g.remote.url)}
          ${g.last_commit ? ` · last saved “${esc(g.last_commit.subject)}” ${esc(P.ago(g.last_commit.when))}` : ''}</p>
      </section>
      <section class="pl-sec"><h3>Save to GitHub</h3>
        <form class="pl-save" data-path="${esc(p.path)}">
          <label class="pl-label" for="pl-msg">What changed? <span>(optional)</span></label>
          <input id="pl-msg" name="message" maxlength="500" placeholder="e.g. Add the login page" autocomplete="off">
          <div class="pl-row-buttons"><button class="pl-btn pl-btn-primary" type="submit" ${dis}>${S.busy.has(p.path) ? 'Saving…' : `Save ${g.changed ? plural(g.changed, 'change') : ''} to ${esc(g.branch || 'GitHub')}`}</button>
          <button class="pl-btn" type="button" data-a="pull" data-path="${esc(p.path)}" ${dis}>Get updates${g.behind ? ` (${g.behind})` : ''}</button></div>
          <p class="pl-small">Commits every change on this branch and pushes it. Files that look like secrets (.env, keys) are never saved.</p>
        </form></section>
      <section class="pl-sec"><h3>Branch</h3>
        <div class="pl-row-buttons"><label class="pl-visually-hidden" for="pl-branch">Switch branch</label>
          <select id="pl-branch" data-a="switch" data-path="${esc(p.path)}" ${dis}>${branchOptions}</select>
          <button class="pl-btn" data-a="new-branch" data-path="${esc(p.path)}" ${dis}>New branch</button></div>
        <p class="pl-small">Switching needs every change saved first, so nothing is lost.</p></section>
      <section class="pl-sec"><h3>Autosave</h3>
        <div class="pl-row-buttons"><label class="pl-switch"><input type="checkbox" data-a="autosave" data-path="${esc(p.path)}" ${auto.on ? 'checked' : ''}><span>Save to GitHub every</span></label>
          <select data-a="autosave-minutes" data-path="${esc(p.path)}" aria-label="Minutes between saves">${AUTOSAVE_MINUTES.map(m => `<option value="${m}" ${m === auto.minutes ? 'selected' : ''}>${m} minutes</option>`).join('')}</select></div>
        <p class="pl-small">While this project is open in Plovane, changes are saved and pushed on this timer. Off by default.</p></section>
      <section class="pl-sec"><h3>Unsaved changes <span class="pl-count">${g.changed}</span></h3>
        ${g.changed ? `<ul class="pl-changes">${changes}</ul>${g.changed > 60 ? `<p class="pl-small">and ${g.changed - 60} more</p>` : ''}` : '<p class="pl-small">Nothing to save.</p>'}</section>`;
  }

  /**
   * Input: p (project), g (git status), dis (string)
   * Output: string HTML to put a project on GitHub
   * Processing: A new private (or public) repo, or a link to one that exists; asks to connect GitHub first if needed.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function connectHTML(p, g, dis) {
    const name = (p.name || 'project').replace(/[^A-Za-z0-9._-]+/g, '-').replace(/^-+|-+$/g, '') || 'project';
    const needs = !S.account?.connected;
    return `<section class="pl-sec"><div class="pl-state tone-muted"><i aria-hidden="true"></i>${g.repo ? 'Git only on this computer' : 'Not on GitHub yet'}</div>
      ${needs ? `<p class="pl-note">Connect your GitHub account to make a repository for this project. <button class="pl-btn pl-btn-github" data-a="connect-account">${GH_ICON} Connect GitHub</button></p>` : ''}
      <form class="pl-connect" data-path="${esc(p.path)}">
        <h3>Put this project on GitHub</h3>
        <label class="pl-label" for="pl-repo">Repository name</label>
        <div class="pl-input-prefix"><span>${esc(S.account?.account?.login || 'you')}/</span><input id="pl-repo" name="name" value="${esc(name)}" pattern="[A-Za-z0-9._\\-]{1,100}" required ${needs ? 'disabled' : ''}></div>
        <fieldset class="pl-radio" ${needs ? 'disabled' : ''}><legend class="pl-visually-hidden">Who can see it</legend>
          <label><input type="radio" name="private" value="1" checked> Private <span>only you and people you invite</span></label>
          <label><input type="radio" name="private" value="0"> Public <span>anyone can see it</span></label></fieldset>
        <button class="pl-btn pl-btn-primary" type="submit" ${dis} ${needs ? 'disabled' : ''}>Create repository and save</button>
      </form>
      <details class="pl-more"><summary>Use a repository you already have</summary>
        <form class="pl-link-repo" data-path="${esc(p.path)}"><label class="pl-label" for="pl-url">Repository link</label>
          <input id="pl-url" name="url" placeholder="https://github.com/you/project" required>
          <button class="pl-btn" type="submit" ${dis}>Connect and save</button></form></details>
      <p class="pl-small">Everything in the folder is committed except what .gitignore leaves out. Files that look like secrets stop the save.</p></section>`;
  }

  // ------------------------------------------------------------------ dialogs

  /**
   * Input: html (string), onSubmit (async (FormData) => void)
   * Output: void
   * Processing: A small modal with one form; Esc or the shade closes it; errors show inside it.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function dialog(html, onSubmit) {
    const shade = $('#pl-dialog-shade'), box = $('#pl-dialog'), back = document.activeElement;
    box.innerHTML = html;
    shade.hidden = false;
    const close = () => { shade.hidden = true; box.innerHTML = ''; back?.focus?.() };
    box.querySelector('input, button')?.focus();
    box.onclick = e => { if (e.target.closest('[data-a="close-dialog"]')) close() };
    shade.onmousedown = e => { if (e.target === shade) close() };
    box.onkeydown = e => { if (e.key === 'Escape') close() };
    box.querySelector('form').onsubmit = async e => {
      e.preventDefault();
      const button = box.querySelector('[type="submit"]'), err = box.querySelector('.pl-dialog-error');
      button.disabled = true; err.hidden = true;
      try { await onSubmit(new FormData(e.target)); close() }
      catch (error) { err.textContent = error.message; err.hidden = false; button.disabled = false }
    };
  }

  /**
   * Input: none
   * Output: void
   * Processing: Ask for a GitHub token, check it with GitHub through the server, and keep it in the keychain.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function connectAccount() {
    dialog(`<h2 id="pl-dialog-title">${GH_ICON} Connect GitHub</h2>
      <p>Plovane saves your projects to GitHub with a token you make once. It stays in this computer's keychain and is only sent to GitHub.</p>
      <ol class="pl-steps"><li><a href="${TOKEN_URL}" target="_blank" rel="noopener">Make a fine-grained token on GitHub</a> (it opens in a new tab).</li>
        <li>Repository access: <b>All repositories</b>, or the ones Plovane should use.</li>
        <li>Permissions: <b>Contents</b> read and write (to save), <b>Administration</b> read and write (to create repos).</li>
        <li>Generate it and paste it here.</li></ol>
      <form><label class="pl-label" for="pl-token">Token</label>
        <input id="pl-token" name="token" type="password" autocomplete="off" spellcheck="false" placeholder="github_pat_…" required>
        <p class="pl-dialog-error pl-bad" role="alert" hidden></p>
        <div class="pl-row-buttons pl-end"><button type="button" class="pl-btn pl-btn-ghost" data-a="close-dialog">Cancel</button><button type="submit" class="pl-btn pl-btn-primary">Connect</button></div></form>`,
    async form => {
      S.account = await api('github/account', { method: 'PUT', body: { token: String(form.get('token') || '').trim() } });
      drawAccount(); if (S.open) drawDrawer();
      toast(`Connected to GitHub as @${S.account.account.login}.`, 'ok');
    });
  }

  /**
   * Input: path (string)
   * Output: void
   * Processing: Ask for a branch name and make it from the current branch.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function newBranch(path) {
    dialog(`<h2 id="pl-dialog-title">New branch</h2><p>Starts from <b>${esc(S.git[path]?.branch || 'this branch')}</b>, with your unsaved changes carried over.</p>
      <form><label class="pl-label" for="pl-bname">Branch name</label><input id="pl-bname" name="name" placeholder="feature/login" required autocomplete="off">
        <p class="pl-dialog-error pl-bad" role="alert" hidden></p>
        <div class="pl-row-buttons pl-end"><button type="button" class="pl-btn pl-btn-ghost" data-a="close-dialog">Cancel</button><button type="submit" class="pl-btn pl-btn-primary">Make branch</button></div></form>`,
    async form => {
      const done = await api('github/branch', { method: 'POST', body: { path, action: 'create', name: String(form.get('name') || '').trim() } });
      toast(`Now on ${done.branch}.`, 'ok'); await loadGit(path);
    });
  }

  // ------------------------------------------------------------------ actions

  /**
   * Input: path (string), work (async () => void)
   * Output: Promise<void>
   * Processing: Run one action for a project with its buttons disabled; errors become a toast; reload its state.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function busy(path, work) {
    if (S.busy.has(path)) return;
    S.busy.add(path); drawCard(path); if (S.open === path) drawDrawer();
    try { await work() }
    catch (err) {
      const files = err.detail?.files?.map(f => f.path).join(', ');
      toast(err.code === 'SECRETS' && files ? `Not saved: ${files} look like secrets. Add them to .gitignore, then save again.` : err.message, 'error');
    }
    S.busy.delete(path);
    await loadGit(path);
  }

  /**
   * Input: path (string), message (string)
   * Output: Promise<void>
   * Processing: Save (commit and push) one project and say where it went.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function save(path, message = '') {
    return busy(path, async () => {
      const done = await api('github/save', { method: 'POST', body: { path, message } });
      if (!done.pushed) toast(done.message || 'Saved on this computer.', 'ok');
      else toast(done.committed ? `Saved to GitHub on ${done.branch}.` : `Nothing new to commit; ${done.branch} is pushed.`, 'ok', done.url ? { href: done.url, text: 'View on GitHub' } : null);
    });
  }

  /**
   * Input: e (MouseEvent)
   * Output: Promise<void>
   * Processing: Every button on the page.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function onClick(e) {
    const el = e.target.closest('[data-a]'); if (!el || el.disabled || el.tagName === 'SELECT' || el.type === 'checkbox') return;
    const a = el.dataset.a, path = el.dataset.path;
    if (a === 'details') return openDrawer(path);
    if (a === 'close-drawer') return openDrawer(null);
    if (a === 'clear') { S.query = ''; S.filter = 'all'; $('#pl-search').value = ''; syncFilters(); return drawGrid() }
    if (a === 'connect-account') return connectAccount();
    if (a === 'account-menu') return accountMenu(el);
    if (a === 'disconnect') {
      await api('github/account', { method: 'DELETE' }).catch(err => toast(err.message, 'error'));
      S.account = { connected: false }; drawAccount(); closeMenu(); if (S.open) drawDrawer(); return toast('GitHub disconnected. The token was removed from this computer.');
    }
    if (a === 'save') return save(path);
    if (a === 'pull') return busy(path, async () => { const d = await api('github/pull', { method: 'POST', body: { path } }); toast(d.before === d.after ? 'Already up to date.' : 'Got the latest from GitHub.', 'ok') });
    if (a === 'new-branch') return newBranch(path);
    if (a === 'open') return openProject(path);
    if (a === 'forget') {
      if (!confirm('Remove this project from your list? The folder is not touched.')) return;
      try { await api('projects/forget', { method: 'POST', body: { path } }) } catch (err) { return toast(err.message, 'error') }
      S.projects = S.projects.filter(p => p.path !== path); openDrawer(null); drawGrid(); toast('Removed from your list.');
    }
  }

  /**
   * Input: e (Event)
   * Output: Promise<void>
   * Processing: Selects and switches: switch branch, autosave on/off and its interval.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function onChange(e) {
    const el = e.target, a = el.dataset.a, path = el.dataset.path;
    if (a === 'switch') return busy(path, async () => { await api('github/branch', { method: 'POST', body: { path, action: 'switch', name: el.value } }); toast(`Now on ${el.value}.`, 'ok') });
    if (a === 'autosave' || a === 'autosave-minutes') {
      const box = el.closest('.pl-sec');
      const on = box.querySelector('[data-a="autosave"]').checked, minutes = Number(box.querySelector('[data-a="autosave-minutes"]').value);
      try {
        const done = await api('github/autosave', { method: 'POST', body: { path, on, minutes } });
        const p = S.projects.find(x => x.path === path); if (p) p.settings = { ...(p.settings || {}), autosave: done.autosave };
        drawCard(path); toast(on ? `Autosave on: every ${minutes} minutes while the project is open.` : 'Autosave off.');
      } catch (err) { toast(err.message, 'error'); drawDrawer() }
    }
  }

  /**
   * Input: e (SubmitEvent)
   * Output: Promise<void>
   * Processing: The drawer's forms: save with a message, create a repo, link an existing one.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function onSubmit(e) {
    const form = e.target.closest('form'); if (!form || form.closest('#pl-dialog')) return;
    e.preventDefault();
    const path = form.dataset.path, data = new FormData(form);
    if (form.classList.contains('pl-save')) return save(path, String(data.get('message') || ''));
    if (form.classList.contains('pl-connect') || form.classList.contains('pl-link-repo')) {
      const body = form.classList.contains('pl-connect') ? { path, name: String(data.get('name') || '').trim(), private: data.get('private') !== '0' } : { path, url: String(data.get('url') || '').trim() };
      return busy(path, async () => {
        const done = await api('github/connect', { method: 'POST', body });
        toast(done.created ? `Made ${done.repo.full_name} and saved the project to it.` : `Connected to ${done.repo.full_name} and saved.`, 'ok', { href: done.repo.html_url, text: 'Open on GitHub' });
      });
    }
  }

  /**
   * Input: path (string)
   * Output: Promise<void>
   * Processing: The desktop app switches to the folder; a browser shows the command to run.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  async function openProject(path) {
    const app = desktop();
    if (app) {
      try { const c = await app.connectProject(path); await app.openWhiteboard(c.url) } catch (err) { toast(err.message, 'error') }
      return;
    }
    const cmd = P.openCommand(path);
    dialog(`<h2 id="pl-dialog-title">Open this project</h2><p>A browser tab cannot switch folders. Run this in a terminal (the desktop app opens it with one click):</p>
      <form><div class="pl-cmd"><code>${esc(cmd)}</code></div><p class="pl-dialog-error" hidden></p>
      <div class="pl-row-buttons pl-end"><button type="button" class="pl-btn pl-btn-ghost" data-a="close-dialog">Close</button><button type="submit" class="pl-btn pl-btn-primary">Copy command</button></div></form>`,
    async () => { await navigator.clipboard.writeText(cmd); toast('Command copied.') });
  }

  /**
   * Input: anchor (HTMLElement)
   * Output: void
   * Processing: A small menu under the account chip: view on GitHub, disconnect.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function accountMenu(anchor) {
    closeMenu();
    const me = S.account?.account || {};
    const menu = document.createElement('div'); menu.className = 'pl-menu'; menu.setAttribute('role', 'menu'); menu.id = 'pl-menu';
    menu.innerHTML = `<div class="pl-menu-head">${esc(me.name || me.login)}<span>@${esc(me.login)}</span></div>
      <a role="menuitem" href="${esc(me.html_url)}" target="_blank" rel="noopener">Your GitHub profile</a>
      <button role="menuitem" data-a="disconnect">Disconnect GitHub</button>`;
    anchor.after(menu); anchor.setAttribute('aria-expanded', 'true');
    menu.querySelector('a, button').focus();
    setTimeout(() => document.addEventListener('mousedown', closeMenuOutside), 0);
  }

  /**
   * Input: e (MouseEvent)
   * Output: void
   * Processing: Close the account menu on a click outside it.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function closeMenuOutside(e) { if (!e.target.closest('#pl-menu, [data-a="account-menu"]')) closeMenu() }

  /**
   * Input: none
   * Output: void
   * Processing: Remove the account menu.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function closeMenu() {
    $('#pl-menu')?.remove(); $('[data-a="account-menu"]')?.setAttribute('aria-expanded', 'false');
    document.removeEventListener('mousedown', closeMenuOutside);
  }

  /**
   * Input: none
   * Output: void
   * Processing: Mark the selected filter tab.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-23
   */
  function syncFilters() { document.querySelectorAll('[data-filter]').forEach(b => b.setAttribute('aria-selected', String(b.dataset.filter === S.filter))) }

  const GH_ICON = '<svg class="pl-gh" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>';
  const FOLDER_ICON = '<svg class="pl-ico" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M1.75 1A1.75 1.75 0 000 2.75v10.5C0 14.216.784 15 1.75 15h12.5A1.75 1.75 0 0016 13.25v-8.5A1.75 1.75 0 0014.25 3H7.5a.25.25 0 01-.2-.1l-.9-1.2C6.07 1.26 5.55 1 5 1H1.75zM1.5 2.75a.25.25 0 01.25-.25H5a.25.25 0 01.2.1l.9 1.2c.33.44.85.7 1.4.7h6.75a.25.25 0 01.25.25v8.5a.25.25 0 01-.25.25H1.75a.25.25 0 01-.25-.25V2.75z"/></svg>';
  const BOARD_ICON = '<svg class="pl-ico" viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M2 1.75C2 .784 2.784 0 3.75 0h8.5C13.216 0 14 .784 14 1.75v12.5A1.75 1.75 0 0112.25 16h-8.5A1.75 1.75 0 012 14.25V1.75zm1.75-.25a.25.25 0 00-.25.25v12.5c0 .138.112.25.25.25h8.5a.25.25 0 00.25-.25V1.75a.25.25 0 00-.25-.25h-8.5zM5 4.75A.75.75 0 015.75 4h4.5a.75.75 0 010 1.5h-4.5A.75.75 0 015 4.75zM5.75 7a.75.75 0 000 1.5h4.5a.75.75 0 000-1.5h-4.5zM5 11.25a.75.75 0 01.75-.75h2.5a.75.75 0 010 1.5h-2.5a.75.75 0 01-.75-.75z"/></svg>';
  const MORE_ICON = '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M8 9a1.5 1.5 0 100-3 1.5 1.5 0 000 3zM1.5 9a1.5 1.5 0 100-3 1.5 1.5 0 000 3zm13 0a1.5 1.5 0 100-3 1.5 1.5 0 000 3z"/></svg>';
  const BRANCH_ICON = '<svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path fill="currentColor" d="M5 3.25a.75.75 0 11-1.5 0 .75.75 0 011.5 0zm0 2.122a2.25 2.25 0 10-1.5 0v5.256a2.251 2.251 0 101.5 0V9.25h4.5A2.25 2.25 0 0012 7V5.372a2.25 2.25 0 10-1.5 0V7a.75.75 0 01-.75.75H5V5.372zM4.25 12a.75.75 0 100 1.5.75.75 0 000-1.5zm7-8.75a.75.75 0 100 1.5.75.75 0 000-1.5z"/></svg>';

  document.addEventListener('click', onClick);
  document.addEventListener('change', onChange);
  document.addEventListener('submit', onSubmit);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && $('#pl-dialog-shade').hidden) { if ($('#pl-menu')) closeMenu(); else if (S.open) openDrawer(null) }
    if (e.key === '/' && !e.target.closest('input, textarea, select')) { e.preventDefault(); $('#pl-search').focus() }
  });
  $('#pl-search').addEventListener('input', e => { S.query = e.target.value; drawGrid(); drawShared() });
  $('#pl-sort').addEventListener('change', e => { S.sort = e.target.value; drawGrid() });
  document.querySelectorAll('[data-filter]').forEach(b => b.addEventListener('click', () => { S.filter = b.dataset.filter; syncFilters(); drawGrid() }));
  let lastRefresh = Date.now();
  addEventListener('focus', () => {  // back from a terminal or GitHub: refresh, at most every 15 s
    if (!S.loaded || Date.now() - lastRefresh < 15000) return;
    lastRefresh = Date.now();
    pool(S.projects.filter(p => p.exists).map(p => () => loadGit(p.path)), 4);
  });
  window.PlovaneProjectsPage = { gitLine, state: S };
  drawGrid();
  loadAll();
})();
