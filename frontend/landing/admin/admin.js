/*
Input: An admin's email and the shared common password
Output: A signed-in dashboard listing applications with status controls and CSV export
Processing: Verifies credentials against the backend /v1/admin/login endpoint
  (database is the only source of truth). On success, stores a session token
  and loads beta_applications from Supabase using the public anon key.
  Session validity is re-checked on page load via /v1/admin/verify.
Changed by: Claude Code
Date: 2026-12-10
*/

const cfg = window.PLOVANE_SUPABASE || {};
const API_BASE = window.PLOVANE_ADMIN_API || 'http://127.0.0.1:8500';
const USE_LOCAL_API = window.PLOVANE_USE_LOCAL_API !== false;
const $ = (id) => document.getElementById(id);

const COLS = ['created_at', 'name', 'email', 'company', 'role', 'team_size',
  'country', 'projects', 'links', 'tools', 'plans', 'source', 'status'];

let db = null;
let sessionToken = null;
let adminEmail = null;
const state = { rows: [], status: 'all', search: '' };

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
      <td class="email"><a href="mailto:${esc(r.email)}">${esc(r.email)}</a></td>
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

function render() {
  renderStats();
  renderRows();
}

async function loadRows() {
  showDashError('');
  if (USE_LOCAL_API) {
    try {
      const res = await api('/v1/admin/applications', 'GET');
      if (!res.ok) {
        showDashError('Could not load applications: ' + (res.data.error && res.data.error.message ? res.data.error.message : 'failed'));
        return;
      }
      state.rows = res.data.data || [];
      render();
    } catch (err) {
      showDashError('Could not load applications: ' + (err && err.message ? err.message : String(err)));
    }
    return;
  }
  try {
    const { data, error } = await db
      .from('beta_applications')
      .select(COLS.join(','))
      .order('created_at', { ascending: false });
    if (error) {
      showDashError('Could not load applications: ' + error.message);
      return;
    }
    state.rows = data || [];
    render();
  } catch (err) {
    showDashError('Could not load applications: ' + (err && err.message ? err.message : String(err)));
  }
}

async function updateStatus(id, status, select) {
  const row = state.rows.find((r) => String(r.id) === String(id));
  const previous = row ? row.status : status;
  select.disabled = true;
  if (USE_LOCAL_API) {
    try {
      const res = await api(`/v1/admin/applications/${id}/status`, 'PATCH', { status });
      select.disabled = false;
      if (!res.ok) {
        select.value = previous;
        showDashError('Could not update status: ' + (res.data.error && res.data.error.message ? res.data.error.message : 'failed'));
        return;
      }
      if (row) row.status = status;
      renderStats();
    } catch (err) {
      select.disabled = false;
      select.value = previous;
      showDashError('Could not update status: ' + (err && err.message ? err.message : String(err)));
    }
    return;
  }
  try {
    const { error } = await db.from('beta_applications').update({ status }).eq('id', id);
    select.disabled = false;
    if (error) {
      select.value = previous;
      showDashError('Could not update status: ' + error.message);
      return;
    }
    if (row) row.status = status;
    renderStats();
  } catch (err) {
    select.disabled = false;
    select.value = previous;
    showDashError('Could not update status: ' + (err && err.message ? err.message : String(err)));
  }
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
    </dl>
    <div class="detail-actions">
      ${['new', 'invited', 'declined'].map((s) =>
        `<button class="ghost" type="button" data-set="${r.id}:${s}"${r.status === s ? ' disabled' : ''}>${s[0].toUpperCase() + s.slice(1)}</button>`).join('')}
    </div>`;
  $('detail').showModal();
}

async function setStatusFromDetail(id, status, button) {
  button.disabled = true;
  if (USE_LOCAL_API) {
    try {
      const res = await api(`/v1/admin/applications/${id}/status`, 'PATCH', { status });
      button.disabled = false;
      if (!res.ok) {
        showDashError('Could not update status: ' + (res.data.error && res.data.error.message ? res.data.error.message : 'failed'));
        return;
      }
      const row = state.rows.find((r) => String(r.id) === String(id));
      if (row) row.status = status;
      render();
      $('detail').close();
    } catch (err) {
      button.disabled = false;
      showDashError('Could not update status: ' + (err && err.message ? err.message : String(err)));
    }
    return;
  }
  try {
    const { error } = await db.from('beta_applications').update({ status }).eq('id', id);
    button.disabled = false;
    if (error) {
      showDashError('Could not update status: ' + error.message);
      return;
    }
    const row = state.rows.find((r) => String(r.id) === String(id));
    if (row) row.status = status;
    render();
    $('detail').close();
  } catch (err) {
    button.disabled = false;
    showDashError('Could not update status: ' + (err && err.message ? err.message : String(err)));
  }
}

function exportCsv() {
  const rows = filtered();
  const header = ['received', 'name', 'email', 'company', 'role', 'team_size',
    'country', 'projects', 'links', 'tools', 'plans', 'source', 'status'];
  const cell = (v) => '"' + String(v == null ? '' : (Array.isArray(v) ? v.join('; ') : v))
    .replace(/"/g, '""') + '"';
  const lines = rows.map((r) => [
    fmtDate(r.created_at), r.name, r.email, r.company, r.role, r.team_size,
    r.country, r.projects, r.links, r.tools, r.plans, r.source, r.status,
  ].map(cell).join(','));
  const csv = '\ufeff' + [header.join(','), ...lines].join('\r\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = `plovane-beta-applications-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

async function api(path, method, body) {
  const headers = { 'Content-Type': 'application/json' };
  if (sessionToken) headers['Authorization'] = 'Bearer ' + sessionToken;
  const res = await fetch(API_BASE + path, { method, headers,
    body: body ? JSON.stringify(body) : undefined });
  const data = await res.json().catch(() => ({}));
  return { ok: res.ok, status: res.status, data };
}

async function enterApp(email) {
  adminEmail = email;
  $('who').textContent = email || '';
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

  const { ok, status, data } = await api('/v1/admin/login', 'POST', { email, password });
  btn.disabled = false;
  btn.textContent = 'Sign in';
  if (!ok) {
    showLoginError(data.error && data.error.message ? data.error.message : 'Login failed');
    return;
  }
  $('password').value = '';
  sessionToken = data.session_token;
  localStorage.setItem('plovane_admin_token', sessionToken);
  await enterApp(data.email || email);
}

async function signOut() {
  if (sessionToken) {
    try { await api('/v1/admin/logout', 'POST'); } catch { /* ignore */ }
    sessionToken = null;
    localStorage.removeItem('plovane_admin_token');
  }
  adminEmail = null;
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

  // Restore session from localStorage and verify with the database.
  const stored = localStorage.getItem('plovane_admin_token');
  if (stored) {
    sessionToken = stored;
    const { ok, data } = await api('/v1/admin/verify', 'GET');
    if (ok) {
      await enterApp(adminEmail || 'admin');
      return;
    }
    sessionToken = null;
    localStorage.removeItem('plovane_admin_token');
  }
}

init();
