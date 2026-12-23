/**
 * Input: the whiteboard page (window.PlovaneWhiteboard) and the local server's /api/v1/whiteboard/collab/* routes
 * Output: a Share button and panel, presence avatars, live cursors and selections, change toasts, view-only mode
 * Processing: Polls collab/sync about once a second for a shared whiteboard; everything else is on demand
 * Changed by: Claude Opus 5.5
 * Date: 2026-12-22
 */
(() => {
  const ROOT = location.protocol === 'file:' ? './' : '/whiteboard/';
  const API = `${window.PLOVANE_API_ORIGIN || location.origin}/api/v1/whiteboard/collab`;
  const TOKEN = document.querySelector('meta[name="plovane-token"]')?.content || '';
  const TICK_MS = 1000;
  const S = { status: null, members: [], presence: [], invite: null, open: false, file: null, cursor: null,
              busy: false, error: '', joinText: '', selected: null };
  const $ = (q, el = document) => el.querySelector(q);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const wb = () => window.PlovaneWhiteboard;
  const nameOf = email => String(email || 'Someone').split('@')[0];
  const initials = email => nameOf(email).slice(0, 2).toUpperCase();
  const ROLE_WORDS = { owner: 'Owner', editor: 'Can edit', viewer: 'Can view' };

  /**
   * Input: path (string), options ({method, body})
   * Output: Promise<object> the envelope's data
   * Processing: Call a collab route for the whiteboard open now; a refusal throws with the server's sentence.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  async function api(path, { method = 'GET', body } = {}) {
    const headers = { 'Content-Type': 'application/json', 'X-Plovane-Board': S.file || wb()?.plo || 'whiteboard.plo' };
    if (TOKEN) headers.Authorization = `Bearer ${TOKEN}`;
    const reply = await fetch(`${API}/${path}`, { method, headers, body: body ? JSON.stringify(body) : undefined });
    let env = null; try { env = await reply.json() } catch (_) {}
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
    btn.setAttribute('aria-haspopup', 'dialog'); btn.setAttribute('aria-expanded', 'false');
    right.insertBefore(btn, right.firstChild); right.insertBefore(strip, btn);
    const panel = document.createElement('section'); panel.id = 'collab-panel'; panel.className = 'collab-panel'; panel.hidden = true;
    panel.setAttribute('role', 'dialog'); panel.setAttribute('aria-label', 'Share this whiteboard'); document.body.append(panel);
    const layer = document.createElement('div'); layer.id = 'collab-cursors'; layer.className = 'collab-cursors'; layer.setAttribute('aria-hidden', 'true');
    $('#canvas-viewport')?.append(layer);
    const banner = document.createElement('span'); banner.id = 'collab-readonly'; banner.className = 'collab-readonly-pill'; banner.hidden = true;
    banner.textContent = 'View only'; banner.title = 'You can look around this shared whiteboard but not change it. Ask its owner for edit access.';
    right.insertBefore(banner, btn);
    btn.addEventListener('click', () => toggle(!S.open));
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && S.open) toggle(false) });
    document.addEventListener('mousedown', e => { if (S.open && !panel.contains(e.target) && !btn.contains(e.target)) toggle(false) });
    panel.addEventListener('click', onPanelClick);
    panel.addEventListener('change', onPanelChange);
    panel.addEventListener('input', e => { if (e.target.id === 'collab-join-input') S.joinText = e.target.value });
    $('#canvas-viewport')?.addEventListener('mousemove', trackCursor);
    $('#canvas-viewport')?.addEventListener('mouseleave', () => { S.cursor = null });
    // What this person has selected: the last card clicked, cleared by a click on empty board or Esc.
    $('#canvas-viewport')?.addEventListener('click', e => { const card = e.target.closest('#blocks [data-block]'); S.selected = card ? card.dataset.block : null }, true);
    document.addEventListener('keydown', e => { if (e.key === 'Escape') S.selected = null });
    return true;
  }

  /**
   * Input: e (MouseEvent)
   * Output: void
   * Processing: Remember the pointer in board coordinates (independent of each person's zoom).
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function trackCursor(e) {
    const view = wb()?.view, box = $('#canvas-viewport')?.getBoundingClientRect(); if (!view || !box) return;
    S.cursor = { x: Math.round((e.clientX - box.left - view.x) / view.scale), y: Math.round((e.clientY - box.top - view.y) / view.scale) };
  }

  /**
   * Input: open (boolean)
   * Output: void
   * Processing: Open or close the Share panel; opening reloads status and members.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  async function toggle(open) {
    S.open = open; const panel = $('#collab-panel'); panel.hidden = !open;
    $('#collab-share')?.setAttribute('aria-expanded', String(open));
    if (open) { S.error = ''; draw(); await loadStatus(); if (S.status?.shared) await loadMembers(); draw() }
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
    applyRole();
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
   * Processing: View-only mode for viewers: banner, prompt box disabled, cards not draggable-looking.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function applyRole() {
    const viewer = S.status?.shared?.role === 'viewer';
    document.body.classList.toggle('collab-readonly', viewer);
    const banner = $('#collab-readonly'); if (banner) banner.hidden = !viewer;
    for (const el of [$('#prompt-input'), $('#send-prompt')]) if (el) el.disabled = viewer;
    const shared = !!S.status?.shared, btn = $('#collab-share');
    if (btn) { btn.classList.toggle('is-shared', shared); btn.innerHTML = shared ? '<span aria-hidden="true">●</span> Shared' : '<span aria-hidden="true">⇪</span> Share' }
  }

  /**
   * Input: none
   * Output: void
   * Processing: Draw the panel for the current state: set-up message, sign-in, share, invite, members, join.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function draw() {
    const panel = $('#collab-panel'); if (!panel || panel.hidden) return;
    const st = S.status, parts = [];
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
          parts.push(`<section class="collab-sec"><h3>Invite someone</h3>
            <div class="collab-row"><label>Access <select id="collab-role"><option value="editor">Can edit</option><option value="viewer">Can view</option></select></label>
            <label>Link works for <select id="collab-days"><option value="1">1 day</option><option value="7" selected>7 days</option><option value="30">30 days</option></select></label></div>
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
   * Processing: Panel buttons: close, sign in, share, invite, copy, remove, leave, join.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function onPanelClick(e) {
    const t = e.target.closest('[data-collab],[data-remove]'); if (!t) return;
    const what = t.dataset.collab;
    if (what === 'close') return toggle(false);
    if (what === 'signin') return window.PlovaneAuth.open();
    if (what === 'share') return act(async () => { await api('share', { method: 'POST', body: {} }); await loadStatus(); await loadMembers(); say('This whiteboard is shared. Create an invite link to bring people in.') });
    if (what === 'invite') return act(async () => { S.invite = await api('invite', { method: 'POST', body: { role: $('#collab-role').value, days: Number($('#collab-days').value) } }) });
    if (what === 'copy') { const box = $('#collab-link'); box.select(); (navigator.clipboard?.writeText(box.value) || Promise.reject()).then(() => say('Invite link copied'), () => { document.execCommand('copy'); say('Invite link copied') }); return }
    if (t.dataset.remove) { const m = S.members.find(x => x.user_id === t.dataset.remove); if (!confirm(`Remove ${m?.email || 'this person'} from the shared whiteboard? Their copy stops updating.`)) return;
      return act(async () => { await api(`members/${encodeURIComponent(t.dataset.remove)}`, { method: 'DELETE' }); await loadMembers() }) }
    if (what === 'leave') { if (!confirm('Leave this shared whiteboard? Your copy stays, but stops updating.')) return;
      return act(async () => { await api('leave', { method: 'POST', body: {} }); await loadStatus(); S.members = []; S.presence = []; drawPresence(); say('You left the shared whiteboard. Your copy stays here.') }) }
    if (what === 'join') return act(async () => {
      const d = await api('join', { method: 'POST', body: { link: $('#collab-join-input').value } });
      S.joinText = ''; say(`Joined “${d.title}” (${ROLE_WORDS[d.role]}).`);
      await wb()?.switchBoard?.(d.file); S.file = d.file; await loadStatus(); await loadMembers();
    });
  }

  /**
   * Input: e (Event)
   * Output: void
   * Processing: A role picker changed: ask the server to change that member's role.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function onPanelChange(e) {
    const id = e.target.dataset?.member; if (!id) return;
    act(async () => { await api(`members/${encodeURIComponent(id)}/role`, { method: 'POST', body: { role: e.target.value } }); await loadMembers(); say('Access changed') });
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
    let d; try { d = await api('sync', { method: 'POST', body: { cursor: S.cursor, selected } }) } catch (e) { if (e.code === 'UNAUTHENTICATED') { S.status = null; await loadStatus() } return }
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
   * Processing: Avatars of who is here, their cursors where they point, and their selected card outlined in their colour.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function drawPresence() {
    const strip = $('#collab-avatars'); if (!strip) return;
    const people = [...S.presence].sort((a, b) => (b.me ? 1 : 0) - (a.me ? 1 : 0));
    strip.innerHTML = people.length > 1 || people.some(p => !p.me) ? people.map(p =>
      `<span class="collab-avatar${p.me ? ' me' : ''}" style="--c:${esc(p.color)}" title="${esc(p.email)}${p.me ? ' (you)' : ''} is viewing">${esc(initials(p.email))}</span>`).join('') : '';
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
   * Processing: Put each other person's cursor at their board position under this person's zoom and pan.
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function placeCursors() {
    const layer = $('#collab-cursors'), view = wb()?.view; if (!layer || !view) return;
    const others = S.presence.filter(p => !p.me && p.cursor && Number.isFinite(p.cursor.x));
    layer.innerHTML = others.map(p => {
      const x = p.cursor.x * view.scale + view.x, y = p.cursor.y * view.scale + view.y;
      return `<div class="collab-cursor" style="--c:${esc(p.color)};transform:translate(${x}px,${y}px)"><svg width="16" height="20" viewBox="0 0 16 20"><path d="M1 1 L1 16 L5 12 L8 19 L11 18 L8 11 L14 11 Z" fill="var(--c)" stroke="#fff" stroke-width="1.2"/></svg><span>${esc(nameOf(p.email))}</span></div>`;
    }).join('');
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
   * Changed by: Claude Opus 5.5
   * Date: 2026-12-22
   */
  function start() {
    if (!wb() || !$('.top-right')) return setTimeout(start, 200);
    if (!mount()) return;
    loadStatus().then(handleJoinLink);
    const loop = async () => { try { await tick() } finally { setTimeout(loop, TICK_MS) } };
    setTimeout(loop, TICK_MS);
    let last = '';
    const follow = () => { const v = wb()?.view; const key = v ? `${v.x},${v.y},${v.scale}` : ''; if (key !== last) { last = key; placeCursors() } requestAnimationFrame(follow) };
    requestAnimationFrame(follow);
    // A redraw replaces the cards: put the coloured outlines back on.
    const blocks = $('#blocks'); if (blocks) new MutationObserver(() => { if (S.presence.length && !blocks.querySelector('.collab-picked')) drawPresence() }).observe(blocks, { childList: true });
  }

  window.PlovaneShare = { refresh: loadStatus, get state() { return S } };
  start();
})();
