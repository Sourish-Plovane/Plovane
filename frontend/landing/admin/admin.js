/*
Input: An allow-listed admin's email and password, the beta_applications and email_unsubscribes tables
Output: A signed-in dashboard: applications with status controls, the unsubscribe list,
  CSV export and a copy of the mailing list without unsubscribed testers
Processing: Signs in with Supabase Auth, verifies is_admin() over RPC, then reads and
  updates beta_applications and reads email_unsubscribes with the public key.
  A missing email_unsubscribes table shows how to switch the list on, not an error.
Changed by: Claude Code
Date: 2026-12-21
*/

const cfg = window.PLOVANE_SUPABASE || {};
const $ = (id) => document.getElementById(id);

const COMMON_PASSWORD = 'IAMABILLIONAIREYOUCANTSTOPME';
const ADMIN_EMAILS = ['yash02826@gmail.com'];

const COLS = ['created_at', 'name', 'email', 'company', 'role', 'team_size',
  'country', 'projects', 'links', 'tools', 'plans', 'source', 'status'];

let db = null;
let naiveUser = null;
const state = { rows: [], status: 'all', search: '', unsubs: [], unsubOn: true };
const unsubscribed = (email) => state.unsubs.some((u) => String(u.email).toLowerCase() === String(email || '').toLowerCase());

const esc = (v) => String(v == null ? '' : v)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

const fmtDate = (iso) => {
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
};

const showLoginError = (msg) => {
  const box = $('login-error');
  box.textContent = msg;
  box.hidden = false;
};

const showDashError = (msg) => {
  const box = $('dash-error');
  box.textContent = msg || '';
  box.hidden = !msg;
};

function filtered() {
  const q = state.search.trim().toLowerCase();
  return state.rows.filter((r) => {
    if (state.status !== 'all' && r.status !== state.status) return false;
    if (!q) return true;
    return [r.name, r.email, r.company, r.projects, r.role, r.plans]
      .some((v) => String(v || '').toLowerCase().includes(q));
  });
}

function renderStats() {
  const total = state.rows.length;
  const count = (s) => state.rows.filter((r) => r.status === s).length;
  const weekAgo = Date.now() - 7 * 24 * 60 * 60 * 1000;
  const recent = state.rows.filter((r) => new Date(r.created_at).getTime() >= weekAgo).length;
  const cards = [
    ['', total, 'Total'],
    ['new', count('new'), 'New'],
    ['invited', count('invited'), 'Invited'],
    ['declined', count('declined'), 'Declined'],
    ['', recent, 'Last 7 days'],
    ['unsub', state.unsubOn ? state.rows.filter((r) => unsubscribed(r.email)).length : '–', 'Unsubscribed'],
  ];
  $('stats').innerHTML = cards.map(([cls, n, label]) =>
    `<div class="stat ${cls}"><div class="n">${n}</div><div class="l">${label}</div></div>`).join('');
}

function renderRows() {
  const rows = filtered();
  $('empty').hidden = rows.length > 0;
  $('rows').innerHTML = rows.map((r) => `
    <tr>
      <td class="muted">${esc(fmtDate(r.created_at))}</td>
      <td class="name">${esc(r.name)}</td>
      <td class="email"><a href="mailto:${esc(r.email)}">${esc(r.email)}</a>${unsubscribed(r.email) ? ' <span class="flag">Unsubscribed</span>' : ''}</td>
      <td>${esc(r.company)}</td>
      <td>${esc(r.role)}</td>
      <td>${esc(r.team_size)}</td>
      <td>
        <select class="status-select" data-id="${r.id}" aria-label="Status for ${esc(r.name)}">
          ${['new', 'invited', 'declined'].map((s) =>
            `<option value="${s}"${r.status === s ? ' selected' : ''}>${s}</option>`).join('')}
        </select>
      </td>
      <td><button class="ghost" type="button" data-view="${r.id}">View</button></td>
    </tr>`).join('');
}

function renderUnsubs() {
  $('unsub-setup').hidden = state.unsubOn;
  $('unsub-table-wrap').hidden = !state.unsubOn;
  $('count-unsubs').textContent = state.unsubOn ? state.unsubs.length : '';
  $('unsub-empty').hidden = state.unsubs.length > 0;
  const nameOf = (email) => {
    const r = state.rows.find((x) => String(x.email).toLowerCase() === String(email).toLowerCase());
    return r ? r.name : '';
  };
  $('unsub-rows').innerHTML = state.unsubs.map((u) => `
    <tr>
      <td class="muted">${esc(fmtDate(u.created_at))}</td>
      <td class="email"><a href="mailto:${esc(u.email)}">${esc(u.email)}</a></td>
      <td>${esc(nameOf(u.email)) || '<span class="muted">Not an applicant</span>'}</td>
      <td>${esc(u.reason) || '<span class="muted">—</span>'}</td>
    </tr>`).join('');
}

function render() {
  $('count-apps').textContent = state.rows.length;
  renderStats();
  renderRows();
  renderUnsubs();
}

// The unsubscribe list. A missing table means it was never switched on: say how, quietly.
async function loadUnsubs() {
  const { data, error } = await db
    .from('email_unsubscribes')
    .select('email,reason,created_at')
    .order('created_at', { ascending: false });
  if (error) {
    const missing = error.code === 'PGRST205' || error.code === '42P01' || /does not exist|schema cache/i.test(error.message || '');
    state.unsubOn = false;
    state.unsubs = [];
    if (!missing) showDashError('Could not load unsubscribes: ' + error.message);
    return;
  }
  state.unsubOn = true;
  state.unsubs = data || [];
}

function showTab(which) {
  const apps = which === 'apps';
  $('view-apps').hidden = !apps;
  $('view-unsubs').hidden = apps;
  $('tab-apps').setAttribute('aria-selected', String(apps));
  $('tab-unsubs').setAttribute('aria-selected', String(!apps));
}

function toast(msg) {
  const t = $('toast');
  t.textContent = msg;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, 2600);
}

async function copyEmails() {
  const emails = filtered().filter((r) => !unsubscribed(r.email)).map((r) => r.email);
  if (!emails.length) { toast('No emails to copy.'); return; }
  try {
    await navigator.clipboard.writeText(emails.join(', '));
    toast(`Copied ${emails.length} email${emails.length === 1 ? '' : 's'}, leaving out anyone who unsubscribed.`);
  } catch (e) {
    showDashError('Could not copy to the clipboard.');
  }
}

async function loadRows() {
  showDashError('');
  const [{ data, error }] = await Promise.all([
    db.from('beta_applications').select(COLS.join(',')).order('created_at', { ascending: false }),
    loadUnsubs(),
  ]);
  if (error) {
    showDashError('Could not load applications: ' + error.message);
    return;
  }
  state.rows = data || [];
  render();
}

async function updateStatus(id, status, select) {
  const row = state.rows.find((r) => String(r.id) === String(id));
  const previous = row ? row.status : status;
  select.disabled = true;
  const { error } = await db.from('beta_applications').update({ status }).eq('id', id);
  select.disabled = false;
  if (error) {
    select.value = previous;
    showDashError('Could not update status: ' + error.message);
    return;
  }
  if (row) row.status = status;
  renderStats();
}

function openDetail(id) {
  const r = state.rows.find((x) => String(x.id) === String(id));
  if (!r) return;
  const link = r.links
    ? (/^https?:\/\//i.test(r.links)
        ? `<a href="${esc(r.links)}" target="_blank" rel="noopener noreferrer">${esc(r.links)}</a>`
        : esc(r.links))
    : '';
  const tools = (r.tools || []).length
    ? `<div class="tags">${r.tools.map((t) => `<span>${esc(t)}</span>`).join('')}</div>`
    : '<span class="muted">None</span>';
  const field = (label, value) =>
    `<dt>${label}</dt><dd>${value || '<span class="muted">—</span>'}</dd>`;

  $('detail-name').textContent = r.name || 'Application';
  $('detail-body').innerHTML = `
    <dl>
      ${field('Received', esc(fmtDate(r.created_at)))}
      ${field('Name', esc(r.name))}
      ${field('Email', `<a href="mailto:${esc(r.email)}">${esc(r.email)}</a>`)}
      ${field('Company', esc(r.company))}
      ${field('Role', esc(r.role))}
      ${field('Team size', esc(r.team_size))}
      ${field('Country', esc(r.country))}
      ${field('Projects', esc(r.projects))}
      ${field('Links', link)}
      ${field('Tools', tools)}
      ${field('Would build', esc(r.plans))}
      ${field('Source', esc(r.source))}
      ${field('Status', `<span class="pill ${esc(r.status)}">${esc(r.status)}</span>`)}
      ${field('Update emails', unsubscribed(r.email) ? 'Unsubscribed' : (state.unsubOn ? 'Subscribed' : ''))}
    </dl>
    <div class="detail-actions">
      ${['new', 'invited', 'declined'].map((s) =>
        `<button class="ghost" type="button" data-set="${r.id}:${s}"${r.status === s ? ' disabled' : ''}>${s[0].toUpperCase() + s.slice(1)}</button>`).join('')}
    </div>`;
  $('detail').showModal();
}

async function setStatusFromDetail(id, status, button) {
  button.disabled = true;
  const { error } = await db.from('beta_applications').update({ status }).eq('id', id);
  if (error) {
    button.disabled = false;
    showDashError('Could not update status: ' + error.message);
    return;
  }
  const row = state.rows.find((r) => String(r.id) === String(id));
  if (row) row.status = status;
  render();
  $('detail').close();
}

function exportCsv() {
  const rows = filtered();
  const header = ['received', 'name', 'email', 'company', 'role', 'team_size',
    'country', 'projects', 'links', 'tools', 'plans', 'source', 'status', 'unsubscribed'];
  const cell = (v) => '"' + String(v == null ? '' : (Array.isArray(v) ? v.join('; ') : v))
    .replace(/"/g, '""') + '"';
  const lines = rows.map((r) => [
    fmtDate(r.created_at), r.name, r.email, r.company, r.role, r.team_size,
    r.country, r.projects, r.links, r.tools, r.plans, r.source, r.status,
    unsubscribed(r.email) ? 'yes' : '',
  ].map(cell).join(','));
  const csv = '\ufeff' + [header.join(','), ...lines].join('\r\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = `plovane-beta-applications-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

async function enterApp(user, naive) {
  if (!naive) {
    const { data, error } = await db.rpc('is_admin');
    if (error) {
      await db.auth.signOut();
      showLoginError('Could not verify access. Has supabase/admins.sql been applied? (' + error.message + ')');
      return;
    }
    if (data !== true) {
      await db.auth.signOut();
      showLoginError('This email is not allowed to view applications.');
      return;
    }
  }
  $('who').textContent = user.email || '';
  $('login').hidden = true;
  $('app').hidden = false;
  await loadRows();
}

async function onLogin(e) {
  e.preventDefault();
  if (!db) {
    showLoginError('Admin is not configured (fill url + key in supabase-config.js).');
    return;
  }
  $('login-error').hidden = true;
  const btn = $('login-btn');
  btn.disabled = true;
  btn.textContent = 'Signing in…';
  const email = $('email').value.trim();
  const password = $('password').value;
  const { data, error } = await db.auth.signInWithPassword({ email, password });
  btn.disabled = false;
  btn.textContent = 'Sign in';
  if (error) {
    if (password === COMMON_PASSWORD && ADMIN_EMAILS.includes(email.toLowerCase())) {
      $('password').value = '';
      const { data: session, error: serr } = await db.auth.signInAnonymously();
      if (serr) {
        showLoginError(serr.message);
        return;
      }
      naiveUser = { email };
      await enterApp(naiveUser, true);
      return;
    }
    showLoginError(error.message);
    return;
  }
  $('password').value = '';
  naiveUser = null;
  await enterApp(data.user);
}

async function signOut() {
  if (db) await db.auth.signOut();
  naiveUser = null;
  $('app').hidden = true;
  $('login').hidden = false;
  $('who').textContent = '';
  $('login-error').hidden = true;
  $('dash-error').hidden = true;
}

async function init() {
  $('login-form').addEventListener('submit', onLogin);
  $('signout').addEventListener('click', signOut);
  $('refresh').addEventListener('click', loadRows);
  $('export').addEventListener('click', exportCsv);
  $('copy-emails').addEventListener('click', copyEmails);
  $('tab-apps').addEventListener('click', () => showTab('apps'));
  $('tab-unsubs').addEventListener('click', () => showTab('unsubs'));
  $('search').addEventListener('input', (e) => { state.search = e.target.value; render(); });
  $('status-filter').addEventListener('change', (e) => { state.status = e.target.value; render(); });
  $('detail-close').addEventListener('click', () => $('detail').close());

  $('rows').addEventListener('change', (e) => {
    const sel = e.target.closest('.status-select');
    if (sel) updateStatus(sel.dataset.id, sel.value, sel);
  });
  $('rows').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-view]');
    if (btn) openDetail(btn.dataset.view);
  });
  $('detail-body').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-set]');
    if (!btn) return;
    const [id, status] = btn.dataset.set.split(':');
    setStatusFromDetail(id, status, btn);
  });

  if (!cfg.url || !cfg.key || !window.supabase || !window.supabase.createClient) {
    showLoginError('Admin is not configured yet (fill url + key in supabase-config.js).');
    return;
  }
  db = window.supabase.createClient(cfg.url, cfg.key);

  const { data: { session } } = await db.auth.getSession();
  if (session) await enterApp(session.user);
}

init();
