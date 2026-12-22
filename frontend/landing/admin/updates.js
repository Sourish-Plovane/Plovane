/*
Input: An allow-listed admin's email and password, and the update_contacts table
Output: A signed-in dashboard of the update list, with tag filters and a tester switch
Processing: Signs in with Supabase Auth, verifies is_admin() over RPC, then reads and
  updates update_contacts with the public key. RLS enforces access on the server.
Changed by: Claude Code
Date: 2026-12-21
*/

const cfg = window.PLOVANE_SUPABASE || {};
const $ = (id) => document.getElementById(id);

// The tag the tester switch adds and removes. Any other tag is left alone.
const TESTER = 'tester';

const COLS = ['id', 'created_at', 'name', 'email', 'tags', 'source', 'note',
  'subscribed', 'last_update_sent'];

let db = null;
const state = { rows: [], view: 'all', search: '' };

const esc = (v) => String(v == null ? '' : v)
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

const fmtDate = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
};

const fmtDay = (iso) => {
  if (!iso) return '';
  const d = new Date(iso);
  return isNaN(d) ? '' : d.toLocaleDateString(undefined, { dateStyle: 'medium' });
};

const isTester = (row) => (row.tags || []).includes(TESTER);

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
    if (state.view === 'tester' && !isTester(r)) return false;
    if (state.view === 'not-tester' && isTester(r)) return false;
    if (state.view === 'subscribed' && !r.subscribed) return false;
    if (state.view === 'unsubscribed' && r.subscribed) return false;
    if (!q) return true;
    return [r.name, r.email, r.note, r.source, (r.tags || []).join(' ')]
      .some((v) => String(v || '').toLowerCase().includes(q));
  });
}

function renderStats() {
  const total = state.rows.length;
  const testers = state.rows.filter(isTester).length;
  const subscribed = state.rows.filter((r) => r.subscribed).length;
  const cards = [
    ['', total, 'All people'],
    ['tester', testers, 'Testers'],
    ['', total - testers, 'Not testers'],
    ['subscribed', subscribed, 'Gets updates'],
    ['off', total - subscribed, 'Opted out'],
  ];
  $('stats').innerHTML = cards.map(([cls, n, label]) =>
    `<div class="stat ${cls}"><div class="n">${n}</div><div class="l">${label}</div></div>`).join('');
}

function otherTags(row) {
  const rest = (row.tags || []).filter((t) => t !== TESTER);
  return rest.length
    ? `<div class="tags">${rest.map((t) => `<span>${esc(t)}</span>`).join('')}</div>`
    : '';
}

function renderRows() {
  const rows = filtered();
  $('empty').hidden = rows.length > 0;
  $('rows').innerHTML = rows.map((r) => `
    <tr>
      <td class="muted">${esc(fmtDay(r.created_at))}</td>
      <td class="name">${esc(r.name)}${otherTags(r)}</td>
      <td class="email"><a href="mailto:${esc(r.email)}">${esc(r.email)}</a></td>
      <td>
        <label class="switch">
          <input type="checkbox" data-tester="${r.id}"${isTester(r) ? ' checked' : ''}
                 aria-label="Tester tag for ${esc(r.name)}">
          <span></span>
        </label>
      </td>
      <td>
        <label class="switch">
          <input type="checkbox" data-subscribed="${r.id}"${r.subscribed ? ' checked' : ''}
                 aria-label="Gets updates: ${esc(r.name)}">
          <span></span>
        </label>
      </td>
      <td class="muted">${esc(r.source)}</td>
      <td class="muted">${r.last_update_sent ? esc(fmtDate(r.last_update_sent)) : '<span class="muted">Never</span>'}</td>
      <td></td>
    </tr>`).join('');
}

function render() {
  renderStats();
  renderRows();
}

async function loadRows() {
  showDashError('');
  const { data, error } = await db
    .from('update_contacts')
    .select(COLS.join(','))
    .order('created_at', { ascending: false });
  if (error) {
    showDashError('Could not load the update list: ' + error.message
      + ' (has supabase/update_contacts.sql been run?)');
    return;
  }
  state.rows = data || [];
  render();
}

// Add or remove one tag without disturbing any other tag on the row.
async function setTester(id, on, input) {
  const row = state.rows.find((r) => String(r.id) === String(id));
  if (!row) return;
  const before = row.tags || [];
  const after = on
    ? (before.includes(TESTER) ? before : [...before, TESTER])
    : before.filter((t) => t !== TESTER);
  input.disabled = true;
  const { error } = await db.from('update_contacts').update({ tags: after }).eq('id', id);
  input.disabled = false;
  if (error) {
    input.checked = before.includes(TESTER);
    showDashError('Could not change the tester tag: ' + error.message);
    return;
  }
  row.tags = after;
  render();
}

async function setSubscribed(id, on, input) {
  const row = state.rows.find((r) => String(r.id) === String(id));
  if (!row) return;
  const before = row.subscribed;
  input.disabled = true;
  const { error } = await db.from('update_contacts').update({ subscribed: on }).eq('id', id);
  input.disabled = false;
  if (error) {
    input.checked = before;
    showDashError('Could not change who gets updates: ' + error.message);
    return;
  }
  row.subscribed = on;
  renderStats();
}

async function addPerson(event) {
  event.preventDefault();
  const box = $('add-error');
  box.hidden = true;
  const name = $('add-name').value.trim();
  const email = $('add-email').value.trim();
  if (!name || !email) {
    box.textContent = 'Name and email are both needed.';
    box.hidden = false;
    return;
  }
  const btn = $('add-save');
  btn.disabled = true;
  btn.textContent = 'Adding…';
  const { error } = await db.from('update_contacts').insert({
    name,
    email,
    tags: $('add-tester').checked ? [TESTER] : [],
    source: $('add-source').value.trim() || null,
    note: $('add-note').value.trim() || null,
  });
  btn.disabled = false;
  btn.textContent = 'Add';
  if (error) {
    box.textContent = error.code === '23505'
      ? 'That email is already on the list.'
      : 'Could not add them: ' + error.message;
    box.hidden = false;
    return;
  }
  $('add-form').reset();
  $('add-dialog').close();
  await loadRows();
}

function exportCsv() {
  const rows = filtered();
  const header = ['added', 'name', 'email', 'tester', 'tags', 'gets_updates',
    'source', 'note', 'last_update_sent'];
  const cell = (v) => '"' + String(v == null ? '' : (Array.isArray(v) ? v.join('; ') : v))
    .replace(/"/g, '""') + '"';
  const lines = rows.map((r) => [
    fmtDay(r.created_at), r.name, r.email, isTester(r) ? 'yes' : 'no', r.tags,
    r.subscribed ? 'yes' : 'no', r.source, r.note, fmtDate(r.last_update_sent),
  ].map(cell).join(','));
  const csv = '\ufeff' + [header.join(','), ...lines].join('\r\n');
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = `plovane-update-list-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

async function enterApp(user) {
  const { data, error } = await db.rpc('is_admin');
  if (error) {
    await db.auth.signOut();
    showLoginError('Could not verify access. Has supabase/admins.sql been applied? ('
      + error.message + ')');
    return;
  }
  if (data !== true) {
    await db.auth.signOut();
    showLoginError('This email is not allowed to manage the update list.');
    return;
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
  const { data, error } = await db.auth.signInWithPassword({
    email: $('email').value.trim(),
    password: $('password').value,
  });
  btn.disabled = false;
  btn.textContent = 'Sign in';
  if (error) {
    showLoginError(error.message);
    return;
  }
  $('password').value = '';
  await enterApp(data.user);
}

async function signOut() {
  if (db) await db.auth.signOut();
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
  $('view-filter').addEventListener('change', (e) => { state.view = e.target.value; render(); });
  $('add').addEventListener('click', () => {
    $('add-error').hidden = true;
    $('add-dialog').showModal();
  });
  $('add-close').addEventListener('click', () => $('add-dialog').close());
  $('add-form').addEventListener('submit', addPerson);

  $('rows').addEventListener('change', (e) => {
    const tester = e.target.closest('[data-tester]');
    if (tester) {
      setTester(tester.dataset.tester, tester.checked, tester);
      return;
    }
    const sub = e.target.closest('[data-subscribed]');
    if (sub) setSubscribed(sub.dataset.subscribed, sub.checked, sub);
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
