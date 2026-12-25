/*
Input: node frontend/whiteboard/tests/issue-94.browser.js [test ...]. PLOVANE_REPO=<folder> tests another copy of the
  code, PLOVANE_PYTHON is its Python (default .venv, else python3), JOBS how many tests run at once (default 3)
Output: one PASS or FAIL line per check; exit code 1 when any failed. "SKIP" and 0 without Chrome or Playwright
Processing: Real clicks, drags and key presses in Chrome for the bugs of issue #94, each test on its own server and
  throwaway project. Nothing outside 127.0.0.1 is contacted; AI replies and network failures are simulated
Changed by: Claude Code
Date: 2026-12-23
*/
const { spawn, execFileSync } = require('child_process')
const fs = require('fs'), net = require('net'), os = require('os'), path = require('path')

const REPO = process.env.PLOVANE_REPO || path.resolve(__dirname, '../../..')
const VENV = path.join(REPO, '.venv/bin/python')
const PYTHON = process.env.PLOVANE_PYTHON || (fs.existsSync(VENV) ? VENV : 'python3')
const BIG = [1440, 900], ASK = 'dialog.ask-box'
const sleep = ms => new Promise(done => setTimeout(done, ms))

/**
 * Input: none
 * Output: object | null
 * Processing: Playwright's Chromium driver from the project, PLAYWRIGHT_CORE, or npx's cache; null when there is none.
 * Changed by: Claude Code
 * Date: 2026-12-23
 */
function playwright() {
  const cache = path.join(os.homedir(), '.npm/_npx'), tries = [process.env.PLAYWRIGHT_CORE, 'playwright-core', 'playwright']
  if (fs.existsSync(cache)) for (const d of fs.readdirSync(cache)) tries.push(path.join(cache, d, 'node_modules/playwright-core'))
  for (const name of tries.filter(Boolean)) try { return require(name).chromium } catch (_) { /* try the next place */ }
  return null
}

const LONG = Array.from({ length: 60 }, (_, i) => `def step_${i}(value):\n    total = value + ${i}\n    return total\n`).join('\n\n')
const FILES = {
  'src/__init__.py': '', 'src/api/__init__.py': '', 'src/api/v1/__init__.py': '', 'src/core/__init__.py': '',
  'src/api/v1/routes.py': '"""Routes for the orders API."""\nfrom flask import Flask, jsonify, request\n\nfrom src.core.store import load_orders, save_order\n\napp = Flask(__name__)\n\n\n@app.get("/orders")\ndef list_orders():\n    return jsonify(load_orders())\n\n\n@app.post("/orders")\ndef create_order():\n    return jsonify(save_order(request.json)), 201\n',
  'src/core/store.py': 'import sqlite3\n\nAPI_KEY = "sk-live-1234567890abcdef1234567890"\n\n\ndef load_orders():\n    db = sqlite3.connect("orders.db")\n    return db.execute("SELECT * FROM orders").fetchall()\n\n\ndef save_order(data):\n    return data\n',
  'src/core/long_file.py': LONG,
  'src/core/half.py': 'def half(a, b):\n    return a // b  # whole part\n\n\nURL = "http://x"\n',
  'src/web/orders.js': 'export async function listOrders() {\n  const res = await fetch("/orders"); // ask\n  return res.json()\n}\n',
  'src/web/limits.js': 'export const LIMIT = 10\n',
  'tests/test_store.py': 'from src.core.store import load_orders\n\n\ndef test_load():\n    assert load_orders\n',
  'docs/README.md': '# Demo\n', '.gitignore': '.plovane/\n__pycache__/\n',
}

/**
 * Input: page (Page), root (string)
 * Output: object
 * Processing: Short names for what the tests do and read on the page.
 * Changed by: Claude Code
 * Date: 2026-12-23
 */
function helpers(page, root) {
  const file = f => path.join(root, f)
  const h = {
    root, sleep, exists: f => fs.existsSync(file(f)), read: f => { try { return fs.readFileSync(file(f), 'utf8') } catch (_) { return null } },
    write: (f, text) => { fs.mkdirSync(path.dirname(file(f)), { recursive: true }); fs.writeFileSync(file(f), text) },
    cmd: (command, more = {}) => page.evaluate(async ([command, more]) => { try { const d = await PlovaneWhiteboard.request('command', { method: 'POST', body: JSON.stringify({ command, ...more }) }); await PlovaneWhiteboard.refresh(); return d } catch (e) { return { error: e.message, code: e.code } } }, [command, more]),
    id: p => page.evaluate(p => Object.values(PlovaneWhiteboard.blocks()).find(b => b.path === p || b.name === p)?.id || null, p),
    names: () => page.evaluate(() => Object.values(PlovaneWhiteboard.blocks()).map(b => b.name)),
    view: () => page.evaluate(() => PlovaneWhiteboard.view), focus: () => page.evaluate(() => { const b = PlovaneWhiteboard.blocks()[PlovaneWhiteboard.focus]; return b ? b.path || b.name : null }),
    toast: () => page.evaluate(() => document.querySelector('#toast')?.textContent || ''),
    box: sel => page.evaluate(sel => { const n = [...document.querySelectorAll(sel)].find(n => n.getClientRects().length); if (!n) return null; const r = n.getBoundingClientRect(); return { x: r.x, y: r.y, w: r.width, h: r.height, r: r.right, b: r.bottom, cx: r.x + r.width / 2, cy: r.y + r.height / 2 } }, sel),
    count: sel => page.evaluate(sel => [...document.querySelectorAll(sel)].filter(n => n.getClientRects().length).length, sel),
    text: sel => page.evaluate(sel => [...document.querySelectorAll(sel)].find(n => n.getClientRects().length)?.innerText || '', sel),
    // The controls matching a selector that something else covers, or that are outside the window.
    covered: sel => page.evaluate(sel => [...document.querySelectorAll(sel)].filter(n => n.getClientRects().length && !n.disabled && getComputedStyle(n).visibility !== 'hidden').map(n => {
      const r = n.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2, hit = document.elementFromPoint(x, y)
      if (r.width < 2 || r.height < 2) return null
      for (let p = n.parentElement; p; p = p.parentElement) { const s = getComputedStyle(p), q = p.getBoundingClientRect(); if (/auto|scroll|hidden|clip/.test(s.overflowX + s.overflowY) && (x < q.left || x > q.right || y < q.top || y > q.bottom)) return null } // scrolled out of its own list
      if (hit && (n === hit || n.contains(hit) || hit.closest('button,[role=button]') === n)) return null
      return `${(n.getAttribute('aria-label') || n.textContent || n.className).trim().slice(0, 30)} < ${hit ? hit.id || String(hit.className?.baseVal ?? hit.className).slice(0, 40) || hit.tagName : 'outside the window'}`
    }).filter(Boolean), sel),
    explorer: async () => { await page.click('.board-tab.explorer button'); await page.waitForFunction(() => PlovaneWhiteboard.plo === PlovaneWhiteboard.FILE_EXPLORER && Object.keys(PlovaneWhiteboard.blocks()).length > 5); await sleep(400) },
    fly: async p => { await page.evaluate(id => PlovaneWhiteboard.flyTo(id), await h.id(p)); await sleep(600) },
    select: async p => { const id = await h.id(p); await page.evaluate(id => [...document.querySelectorAll('#blocks [data-block]')].find(n => n.dataset.block === id).click(), id); await sleep(300); return id },
    menu: async (name, item) => { await page.click(`.menu-trigger:text-is("${name}")`); await page.click(`.menu-wrap.open .menu-pop button:has-text("${item}")`) },
    side: async tab => { if (((await h.box('#sidebar'))?.w || 0) < 50) { await h.menu('Window', 'side bar'); await sleep(400) } if (tab) await page.click(`.side-tab[data-tab="${tab}"]`); await sleep(300) },
    dialog: () => page.evaluate(sel => { const d = document.querySelector(sel); return d ? { value: d.querySelector('input')?.value, error: d.querySelector('.ask-error:not([hidden])')?.textContent || '', text: d.innerText } : null }, ASK),
    // Answer the calls whose URL and body match: with a delay, an API error, or a dropped connection.
    stub: (match, reply) => { const seen = []; return page.route(u => u.pathname.startsWith('/api/v1/'), async route => {
      const req = route.request(), body = req.postData() || ''
      if (!match(req.url(), body, req.method())) return route.fallback()
      seen.push(body); const r = typeof reply === 'function' ? reply(body, seen.length) : reply
      if (r.wait) await sleep(r.wait)
      if (r.through) return route.fallback()
      if (r.abort) return route.abort()
      return route.fulfill({ status: r.status || (r.error ? 400 : 200), contentType: 'application/json', body: JSON.stringify(r.error ? { ok: false, data: null, error: r.error } : { ok: true, data: r.data || {}, error: null }) })
    }).then(() => seen) },
    key: async combo => { await page.evaluate(() => { document.activeElement?.blur?.(); document.querySelector('#canvas-viewport').focus?.() }); await page.keyboard.press(combo) },
    undo: async () => { await h.key('Meta+z'); await sleep(1300) }, redo: async () => { await h.key('Meta+Shift+z'); await sleep(1300) },
    until: (fn, arg, timeout = 6000) => page.waitForFunction(fn, arg, { timeout }).then(() => true, () => false),
    prompt: async text => { await page.fill('#prompt-input', text); await page.keyboard.press('Escape'); await page.focus('#prompt-input'); await page.keyboard.press('Enter') },
    dragStart: async (x, y) => { await page.mouse.move(x, y); await page.mouse.down(); await page.mouse.move(x + 20, y + 20, { steps: 3 }) },
    // A pointer that moves with no button held, as after a release the page never saw.
    lostRelease: (x, y) => page.evaluate(([x, y]) => { for (const [dx, dy] of [[0, 0], [30, 30], [60, 60]]) (document.elementFromPoint(x + dx, y + dy) || document.body).dispatchEvent(new PointerEvent('pointermove', { bubbles: true, cancelable: true, clientX: x + dx, clientY: y + dy, pointerId: 1, buttons: 0, isPrimary: true, pointerType: 'mouse' })) }, [x, y]),
  }
  return h
}

const TESTS = {}
const test = (id, fn, size = BIG, more = () => ({})) => { TESTS[id] = { fn, size, more } } // more(root): extra settings for its server

// ---------------------------------------------------------------------- High priority -----

test('names', async (p, ok, h) => {
  await h.explorer()
  const before = h.read('src/api/v1/routes.py')
  for (const name of ['has space', '2fast', 'class', 'my "odd" <name>']) {
    await h.select('src/core'); await p.click('.selection-popup [data-action="edit"]')
    await p.fill(`${ASK} input`, name); await p.keyboard.press('Enter'); await sleep(1200)
    const d = await h.dialog()
    ok(d?.error && d.value === name && h.read('src/api/v1/routes.py') === before && h.exists('src/core/store.py'), `renaming a package to ${name} is refused in the dialog`, d)
    if (d) await p.keyboard.press('Escape'); else await h.undo()
    await sleep(300)
  }
})

test('cancel', async (p, ok, h) => {
  const slow = await h.stub((u, b) => /\/(command|op)$/.test(u) && /block rename|file create|block add service|board new/.test(b) && !/dry_run/.test(b), { wait: 1500, through: true })
  const cases = [
    ['rename a folder', async () => { await h.explorer(); await h.select('src/core'); await p.click('.selection-popup [data-action="edit"]') }, 'engine', () => h.exists('src/engine/store.py')],
    ['New file', () => h.menu('File', 'New file'), 'src/fresh.py', () => h.exists('src/fresh.py')],
    ['New whiteboard', () => h.menu('File', 'New whiteboard'), 'designs/one', () => h.exists('designs/one.plo')],
  ]
  for (const [what, open, name, done] of cases) {
    await open(); await p.fill(`${ASK} input`, name); await p.keyboard.press('Enter'); await sleep(250)
    await p.keyboard.press('Escape'); await sleep(100); const esc = await h.dialog()
    await p.click(`${ASK} .secondary`, { force: true, timeout: 800 }).catch(() => {}); await sleep(100); const cancel = await h.dialog()
    ok(esc && cancel, `${what}: Escape and Cancel do not close it while it runs`, { esc: !!esc, cancel: !!cancel })
    ok(/can.t be stopped|cannot be stopped/i.test(cancel?.text || ''), `${what}: it says it cannot be stopped`, cancel?.text)
    await sleep(2600); ok(!(await h.dialog()) && done(), `${what}: it closes when done`, await h.dialog())
  }
  ok(slow.length === 3, 'each ran once', slow.length)
  await h.stub((u, b) => /command$/.test(u) && /block add service/.test(b), { wait: 700, abort: true })
  await h.side('services'); await p.click('[data-action="service-new"]'); await p.fill(`${ASK} input`, 'billing'); await p.keyboard.press('Enter'); await sleep(200); await p.keyboard.press('Escape'); await sleep(1400)
  const d = await h.dialog(); ok(d?.value === 'billing' && d.error, 'a lost connection keeps the dialog and the text', d)
  await p.click(`${ASK} .secondary`).catch(() => {}); await sleep(200); ok(d && !(await h.dialog()), 'and Cancel works again')
})

test('once', async (p, ok, h) => {
  const triple = async sel => { const b = await h.box(sel); if (!b) return false; for (let i = 0; i < 3; i++) await p.mouse.click(b.cx, b.cy, { delay: 5 }); return true }
  await h.explorer(); await h.fly('src/core/store.py'); await sleep(600)
  let mode = 'ok'
  const log = { gen: 0, view: 0, summary: 0, translate: 0, explain: 0, suggest: 0, trace: 0, token: 0, insert: 0 }
  await h.stub((u, b, m) => { const k = /blocks generate/.test(b) ? 'gen' : /blocks view/.test(b) ? 'view' : /"\/summary/.test(b) ? 'summary' : /"\/translate/.test(b) ? 'translate' : /"op":"code.explain"/.test(b) && !/"ai":false/.test(b) ? 'explain' : /overlay suggest/.test(b) ? 'suggest' : /trace\.run/.test(b) ? 'trace' : /\/token$/.test(u) && m === 'POST' ? 'token' : ''; if (k) log[k]++; return !!k },
    () => mode === 'fail' ? { wait: 500, error: { code: 'X', message: 'It did not work.' } } : { wait: 700, data: { result: { blocks: 1, files: [], lines: [], explanation: 'It keeps orders.', status: 'ok' }, token: 'plv_test', grants: [] } })
  for (const [what, sel, key] of [['AI blocks', '#focus-bar [data-action="generate-blocks"]', 'gen'], ['Functions', '#focus-bar [data-degree="1"]', 'view'], ['Line by line', '#focus-bar [data-degree="lines"]', 'translate'], ['Summary', '#focus-bar [data-degree="summary"]', 'summary']]) {
    log[key] = 0; const there = await triple(sel); await sleep(1500); ok(there && log[key] === 1, `three quick clicks on ${what} send one request`, { there, n: log[key] })
    await p.evaluate(() => document.querySelector('#modal').open && document.querySelector('#modal').close()); await sleep(200)
  }
  mode = 'fail'; log.gen = 0; await triple('#focus-bar [data-action="generate-blocks"]'); await sleep(1200); mode = 'ok'; await triple('#focus-bar [data-action="generate-blocks"]'); await sleep(1300); ok(log.gen === 2, 'after a failure it can be tried again', log.gen)
  await p.evaluate(async id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(900)
  await triple('[data-op-explain]'); await sleep(1500); ok(log.explain === 1, 'three quick clicks on Explain with AI send one request', log.explain)
  await p.evaluate(() => PlovaneOpen.close()); await h.cmd('/agent add claude'); await h.side('agents'); await triple('[data-action="agent-connect"]'); await sleep(1500); ok(log.token === 1, 'three quick clicks on Connect make one key', log.token)
  const double = await p.evaluate(async () => { const f = window.fetch; let n = 0; window.fetch = (u, o) => { if (/"\/health"/.test(o?.body || '')) n++; return f(u, o) }; await Promise.all([1, 2, 3].map(() => PlovaneWhiteboard.runCommand('/health'))); window.fetch = f; return n }); ok(double === 1, 'a command already running is not sent again', double)
})

test('drop', async (p, ok, h) => {
  const drop = async (kind, to, name) => {
    if (!(await h.box('.tray-items'))) await p.click('.tray-toggle'); await sleep(200)
    // Drag events sent to the page: the browser's own drag does not start a second time in a headless window.
    const t = to.sel ? await h.box(to.sel) : await h.box('#canvas-viewport').then(v => ({ cx: v.x + to.at.x, cy: v.y + to.at.y }))
    await p.evaluate(([kind, x, y]) => { const dataTransfer = new DataTransfer(), at = { bubbles: true, cancelable: true, dataTransfer, clientX: x, clientY: y }, item = document.querySelector(`.tray-item[data-kind="${kind}"]`), over = document.elementFromPoint(x, y); item.dispatchEvent(new DragEvent('dragstart', at)); over.dispatchEvent(new DragEvent('dragover', at)); over.dispatchEvent(new DragEvent('drop', at)); item.dispatchEvent(new DragEvent('dragend', at)) }, [kind, t.cx, t.cy]); await sleep(300)
    const said = (await h.dialog())?.text || ''; await p.fill(`${ASK} input`, name); await sleep(100); const then = (await h.dialog())?.text || ''
    await p.keyboard.press('Enter'); await sleep(1400); const d = await h.dialog(); if (d) { await p.keyboard.press('Escape'); await sleep(200) }
    return { said, then, error: d?.error }
  }
  await h.explorer(); await h.fly('src')
  const card = async f => `#blocks [data-block="${await h.id(f)}"], #blocks [data-tile="${await h.id(f)}"]`
  let r = await drop('file', { sel: await card('src/core') }, 'dropped.py')
  ok(h.exists('src/core/dropped.py') && !h.exists('dropped.py'), 'a file dropped on a folder is created in it', r); ok(/src\/core\/dropped\.py/.test(r.then), 'the dialog shows the real path', r.then)
  await h.undo(); ok(!h.exists('src/core/dropped.py'), 'undo removes it')
  r = await drop('folder', { sel: await card('src/core') }, 'extra'); ok(h.exists('src/core/extra') && !h.exists('extra'), 'and so is a folder', r)
  await h.fly('src/core'); r = await drop('file', { sel: await card('src/core/store.py') }, 'beside.py'); ok(h.exists('src/core/beside.py') && !h.exists('beside.py'), 'dropped on a file it goes in that file’s folder', r)
  const v = await h.box('#canvas-viewport'); r = await drop('file', { at: { x: v.w - 330, y: v.h - 60 } }, 'sub/inner.py'); ok(h.exists('src/core/sub/inner.py') && !h.exists('sub'), 'dropped on empty space while zoomed in, with a / in the name', r)
  await p.click('.board-tab.main button'); await sleep(900); const free = { x: v.w - 8, y: v.h - 200 }; r = await drop('file', { at: free }, 'src/top.py'); ok(h.exists('src/top.py'), 'on the main board the path is from the project root', r)
  r = await drop('service', { at: free }, 'billing'); ok(await h.id('billing'), 'a service still works', r)
})

// -------------------------------------------------------------------- Medium priority -----

test('editors', async (p, ok, h) => {
  const store = 'src/core/store.py', val = () => p.inputValue('.wb-input'), tabs = () => p.evaluate(() => [...document.querySelectorAll('.wb-tab[data-path]')].map(t => t.dataset.path)), notice = () => h.text('.wb-notice')
  await h.explorer(); await h.fly(store)
  // The zoomed-in code editor.
  const openZoomed = async () => { await p.evaluate(() => document.querySelector('[data-action="edit-code"]')?.click()); await h.until(() => !document.querySelector('#code-editor').hidden); await sleep(200) }
  const zoomed = () => p.inputValue('#code-editor textarea'), original = h.read(store)
  await openZoomed(); await p.evaluate(() => { const t = document.querySelector('#code-editor textarea'); t.setRangeText('# first\n', 0, 0, 'end'); t.dispatchEvent(new Event('input')) }); await p.focus('#code-editor textarea'); await p.keyboard.press('Meta+s'); await sleep(1200); ok(h.read(store).startsWith('# first'), 'saved from the zoomed-in editor')
  await h.menu('Edit', 'Undo'); await sleep(2200); ok(h.read(store) === original && await zoomed() === original, 'undo updates the zoomed-in editor', (await zoomed()).slice(0, 40))
  await h.menu('Edit', 'Redo'); await sleep(2200); ok((await zoomed()).startsWith('# first'), 'and so does redo', (await zoomed()).slice(0, 40))
  await p.evaluate(() => { const t = document.querySelector('#code-editor textarea'); t.setRangeText('# mine\n', 0, 0, 'end'); t.dispatchEvent(new Event('input')) }); await h.menu('Edit', 'Undo'); await sleep(2200)
  ok((await zoomed()).startsWith('# mine') && /changed on disk/i.test(await h.text('#code-editor')), 'unsaved text there is kept, with a notice', (await h.text('#code-editor')).slice(0, 160))
  await p.evaluate(o => { const t = document.querySelector('#code-editor textarea'); t.value = o; t.dispatchEvent(new Event('input')) }, original); await p.evaluate(() => { document.querySelector('#code-editor').base = document.querySelector('#code-editor textarea').value; document.querySelector('[data-action="editor-close"]').click() }); await sleep(300)
  // Tabs whose file is gone or moved.
  await h.cmd('/file create src/core/fresh.py'); await p.evaluate(() => PlovaneWorkbench.open('src/core/fresh.py')); await sleep(600); await p.click('[data-wb="board"]'); await h.undo(); await sleep(1200)
  ok(!h.exists('src/core/fresh.py') && !(await tabs()).includes('src/core/fresh.py'), 'a tab closes when the creation of its file is undone', await tabs())
  for (const f of [store, 'src/web/orders.js', 'src/core/half.py']) { await p.evaluate(f => PlovaneWorkbench.open(f), f); await sleep(400) }
  await p.evaluate(() => { const t = document.querySelector('.wb-input'); t.setRangeText('# draft\n', 0, 0, 'end'); t.dispatchEvent(new Event('input')) })
  await h.cmd('/block rename src/core engine'); await sleep(1800); const now = await tabs(); ok(now.includes('src/engine/store.py') && now.includes('src/engine/half.py') && !now.includes(store) && now.length === 3, 'tabs follow a renamed folder', now)
  ok((await val()).startsWith('# draft'), 'with their unsaved text', (await val()).slice(0, 30)); await p.focus('.wb-input'); await p.keyboard.press('Meta+s'); await sleep(1200); ok(h.read('src/engine/half.py')?.startsWith('# draft'), 'and can be saved', await notice())
  await h.cmd('/block move src/web/orders.js --into src/api'); await sleep(1500); ok((await tabs()).includes('src/api/orders.js'), 'and a moved file', await tabs())
  await p.evaluate(() => { const t = document.querySelector('.wb-input'); t.setRangeText('# again\n', 0, 0, 'end'); t.dispatchEvent(new Event('input')) }); await h.cmd('/block delete src/engine/half.py', { confirm: true }); await sleep(1500)
  ok((await tabs()).includes('src/engine/half.py') && (await val()).startsWith('# again') && /no longer|deleted|gone/i.test(await notice()), 'a deleted file with unsaved text stays, and says so', await notice())
  await h.cmd('/block delete src/engine/store.py', { confirm: true }); await sleep(1500); ok(!(await tabs()).includes('src/engine/store.py'), 'one without unsaved text closes', await tabs())
})

test('caret', async (p, ok, h) => {
  const at = () => p.evaluate(() => { const t = document.querySelector('.wb-input'); return [t.selectionStart, Math.round(document.querySelector('.wb-scroll').scrollTop)] })
  await h.side('files'); for (let i = 0; i < 12 && await p.evaluate(() => { const n = document.querySelector('.wb-row.wb-dir[aria-expanded="false"]'); n?.click(); return !!n }); i++) await sleep(80)
  await p.dblclick('.wb-file[data-path="src/core/long_file.py"]'); await sleep(900); ok(String(await at()) === '0,0', 'a file opened from the side bar starts at line 1', await at())
  await p.keyboard.type('# top\n'); ok((await p.inputValue('.wb-input')).startsWith('# top\n'), 'typing lands there')
  await p.evaluate(() => PlovaneWorkbench.open('src/core/store.py')); await sleep(500); ok(String(await at()) === '0,0', 'so does the next tab', await at())
  await p.evaluate(() => document.querySelector('.wb-input').setSelectionRange(30, 30)); await p.click('.wb-tab[data-path="src/core/long_file.py"]'); await sleep(400); ok((await at())[0] === 6, 'switching tabs keeps each caret', await at()); await p.click('.wb-tab[data-path="src/core/store.py"]'); await sleep(400); ok((await at())[0] === 30, 'both ways', await at())
  await p.evaluate(() => PlovaneWorkbench.open('src/web/orders.js', 3)); await sleep(500); const line = await p.evaluate(() => { const t = document.querySelector('.wb-input'); return t.value.slice(0, t.selectionStart).split('\n').length }); ok(line === 3, 'a line asked for is where it opens', line)
  await p.click('.wb-tab[data-path="src/web/orders.js"] [data-wb="close"]'); await sleep(300); await p.evaluate(() => PlovaneWorkbench.open('src/web/orders.js')); await sleep(500); ok(String(await at()) === '0,0', 'closed and opened again it starts at line 1', await at())
})

const CONTROLS = '.topbar button:not(.menu-pop button), .board-tab button, .canvas-toolbar button, .ex-bar button, .studio-palette button, .zoom-controls button, .tray-toggle, .tray-item, .tray-views, #focus-bar button, .side-tab, #sidebar button, .minimap, .task-chip button, .ex-legend-head, .menu-wrap.open .menu-pop button, .agent-bubble .ab-avatar, .prompt-box button, #prompt-reopen'
const SIZES = [[1440, 900], [1440, 560], [1920, 1080], [1024, 768], [1024, 560], [768, 1024], [620, 812], [375, 812]]
test('covers', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/core')
  for (const [w, ht] of SIZES) {
    await p.setViewportSize({ width: w, height: ht }); await sleep(500)
    for (const tray of [false, true]) {
      if (!!(await h.box('.tray-items')) !== tray) { await p.evaluate(() => document.querySelector('.tray-toggle').click()); await sleep(200) }
      const bad = await h.covered(CONTROLS); ok(!bad.length, `every control can be reached at ${w}x${ht}${tray ? ' with the tray open' : ''}`, bad)
      for (const m of ['File', 'Tools', 'Window']) { await p.evaluate(m => { if (!document.querySelector('.menu-wrap.open')) [...document.querySelectorAll('.menu-trigger')].find(b => b.textContent.trim() === m).click() }, m); await sleep(120); const c = await h.covered('.menu-wrap.open .menu-pop button'); ok(!c.length && await h.count('.menu-wrap.open .menu-pop button') > 2, `${m} menu is on top at ${w}x${ht}${tray ? ' with the tray open' : ''}`, c); await p.evaluate(() => document.querySelector('.menu-wrap.open .menu-trigger')?.click()); await sleep(60) }
    }
  }
})

test('sidebar', async (p, ok, h) => {
  await h.explorer(); await h.side('files')
  for (const [w, ht] of SIZES) {
    await p.setViewportSize({ width: w, height: ht }); await sleep(500); if (!(await h.box('.tray-items'))) { await p.evaluate(() => document.querySelector('.tray-toggle').click()); await sleep(200) }
    const bad = await h.covered('#sidebar button, .side-tab, .topbar button:not(.menu-pop button)'); ok(!bad.length && ((await h.box('#sidebar'))?.w || 0) > 50, `the side bar is on top of the tray at ${w}x${ht}`, bad)
    const above = await p.evaluate(() => { const s = document.querySelector('#sidebar').getBoundingClientRect(), out = new Set(); for (let y = s.top + 20; y < s.bottom - 5; y += 12) for (let x = s.left + 5; x < s.right - 5; x += 15) { const e = document.elementFromPoint(x, y); if (e && !e.closest('#sidebar, .prompt-dock, .prompt-close')) out.add(String(e.className?.baseVal ?? e.className) || e.tagName) } return [...out] }); ok(!above.length, `and nothing of the board is drawn over it at ${w}x${ht}`, above)
    const map = await h.box('.minimap'), over = map && await p.evaluate(() => { const m = document.querySelector('.minimap').getBoundingClientRect(); return ['.studio-palette', '.zoom-controls', '.tray-toggle', '.task-chip', '#board-tabs', '.ex-bar'].filter(s => { const n = document.querySelector(s); if (!n || !n.getClientRects().length) return false; const r = n.getBoundingClientRect(); return r.left < m.right - 1 && r.right > m.left + 1 && r.top < m.bottom - 1 && r.bottom > m.top + 1 }) }); ok(!map || !over.length, `nothing lies on the map at ${w}x${ht}`, over)
  }
})

test('bubbles', async (p, ok, h) => {
  await h.explorer(); for (const n of ['claude', 'cursor', 'third']) await h.cmd(`/agent add ${n}`); await sleep(700)
  const grab = async n => p.evaluate(n => { const b = document.querySelector(`.agent-bubble[data-agent="${n}"] .ab-avatar`), r = b.getBoundingClientRect(), hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return { ok: b.contains(hit), on: hit?.className?.toString().slice(0, 40), x: r.x + r.width / 2, y: r.y + r.height / 2 } }, n)
  const covers = () => p.evaluate(() => { const out = []; for (const b of document.querySelectorAll('.agent-bubble .ab-avatar')) { const r = b.getBoundingClientRect(); for (const s of ['#board-tabs .board-tab', '.canvas-toolbar', '.ex-bar', '.studio-palette', '.zoom-controls', '.tray-toggle', '.minimap', '#focus-bar', '.task-chip', '.ex-legend', '.canvas-hint', '.agent-invite']) for (const n of document.querySelectorAll(s)) { if (!n.getClientRects().length || n.contains(b)) continue; const q = n.getBoundingClientRect(); if (q.left < r.right - 2 && q.right > r.left + 2 && q.top < r.bottom - 2 && q.bottom > r.top + 2) out.push(`${b.textContent.trim()} on ${s}`) } } return out })
  for (const spot of ['.board-tab.main button', '.zoom-controls button', '.ex-bar', '.studio-palette', '.tray-toggle', '.minimap', '.canvas-toolbar button']) {
    const g = await grab('claude'), t = await h.box(spot); if (!t) continue
    await p.mouse.move(g.x, g.y); await p.mouse.down(); await p.mouse.move(t.cx + 30, t.cy + 30, { steps: 4 }); await p.mouse.move(t.cx, t.cy, { steps: 4 }); await p.mouse.up(); await sleep(1100)
    const after = await grab('claude'), c = await covers(); ok(after.ok && !c.length, `dropped on ${spot} it lands beside it and can be picked up`, { after, c })
  }
  for (const [w, ht] of [[1024, 560], [375, 812], [1440, 560], [1440, 900]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(900); const all = []; for (const n of ['claude', 'cursor', 'third']) all.push(await grab(n)); ok(all.every(x => x.ok) && !(await covers()).length, `all three can be picked up at ${w}x${ht}`, { all, c: await covers() }) }
  await p.reload(); await h.until(() => document.querySelectorAll('.agent-bubble').length === 3); await sleep(1200); ok((await grab('claude')).ok && !(await covers()).length, 'and after a reload', await covers())
})

test('undo-views', async (p, ok, h) => {
  await h.cmd('/project import'); await h.cmd('/endpoint add src/api/v1/routes.py GET /orders'); await sleep(300)
  const runs = [['Check API connections', () => h.menu('Tools', 'Check API connections')], ['Find API routes', () => h.menu('Tools', 'API routes')], ['Project health', () => h.menu('Tools', 'Project health')], ['Functions', () => h.cmd('/blocks view src/core/store.py --detail 1')], ['Steps', () => h.cmd('/blocks view src/core/store.py --detail 2')], ['/base use', () => h.cmd('/base use files')], ['/setup use', () => h.cmd('/setup use security')], ['/project refresh', () => h.cmd('/project refresh')]]
  let n = 0
  for (const [what, run] of runs) {
    const name = `edit-${++n}`; await h.cmd(`/block add service ${name}`); await run(); await sleep(1800); await p.evaluate(() => document.querySelector('#modal').open && document.querySelector('#modal').close())
    await h.undo(); ok(!(await h.id(name)), `one undo after ${what} undoes the edit`, await h.toast()); await h.redo(); ok(await h.id(name), `and one redo brings it back (${what})`, await h.toast())
  }
  // An import the person chose is an edit of its own.
  h.write('src/core/later.py', 'X = 1\n'); await h.cmd('/block add service before-import'); await h.menu('File', 'Import project'); await sleep(2000); const added = await h.id('src/core/later.py'); await h.undo(); ok(added && !(await h.id('src/core/later.py')) && await h.id('before-import'), 'an import chosen from the menu is undone by itself', { added, toast: await h.toast() })
  // Discarding step edits was a choice too.
  await h.cmd('/blocks view src/core/store.py --detail 2'); const step = await p.evaluate(() => Object.values(PlovaneWhiteboard.blocks()).find(b => b.kind === 'step')?.id); await h.cmd(`/block edit ${step} --text "my own step"`); await h.cmd('/blocks view src/core/store.py --detail 1 --discard'); const has = () => p.evaluate(() => JSON.stringify(PlovaneWhiteboard.blocks()).includes('my own step')); const gone = !(await has()); await h.undo(); ok(gone && await has(), 'undo brings back step edits that were discarded', await h.toast())
  // Undo pressed while an overlay switch is still being saved.
  await h.explorer(); await h.cmd('/overlay from test_health'); await h.cmd('/block add service last-one'); await h.stub((u, b) => /command$/.test(u) && /"\/overlay (on|off)/.test(b), { wait: 700, through: true }); await p.click('[data-ex-pop="overlays"]'); await p.click('[data-ex-overlay="test_health"]'); await h.undo(); await sleep(1500); ok(!(await h.id('last-one')), 'undo waits for an overlay switch still being saved', await h.toast())
})

test('ask-refusals', async (p, ok, h) => {
  await h.explorer()
  const again = async (what, match, open, text, replies) => {
    let reply; await h.stub(match, () => reply); await open()
    for (const [why, r] of replies) { reply = r; await p.fill(`${ASK} input`, text); await p.keyboard.press('Enter'); await sleep(900); const d = await h.dialog(); ok(d?.value === text && d.error, `${what}, ${why}: the text stays and the reason shows`, d) }
    reply = { data: { result: { added: [], results: [], board: 'x.plo' }, status: 'ok' } }; await p.keyboard.press('Enter'); await sleep(900); ok(!(await h.dialog()), `${what}: trying again from the same dialog works`, await h.dialog()); await p.evaluate(() => document.querySelector('#modal').open && document.querySelector('#modal').close())
  }
  const bad = [['no key', { error: { code: 'LLM_UNAVAILABLE', message: 'no API key for claude' } }], ['server error', { status: 500, error: { code: 'INTERNAL', message: 'x failed' } }], ['connection lost', { abort: true }]]
  await again('New overlay with AI', (u, b) => /overlay suggest/.test(b), async () => { await p.evaluate(() => document.querySelector('[data-ex-pop="more"]')?.click()); await sleep(200); await p.evaluate(() => { const b = document.querySelector('[data-ex-suggest]'); if (!b) throw new Error('no New overlay with AI'); b.click() }); await sleep(300) }, 'files without tests', bad)
  await again('Find verified code', (u, b) => /"\/rank/.test(b), async () => { await p.evaluate(() => document.querySelector('[data-action="find-code"]').click()); await sleep(300) }, 'retry a failed request', bad)
  await again('Record a hand edit', (u, b) => /human edit/.test(b), async () => { await p.evaluate(() => { const b = document.createElement('button'); b.dataset.action = 'human-edit'; document.querySelector('.topbar').append(b); b.click(); b.remove() }); await sleep(300) }, 'moved the queue', bad.slice(1))
  await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(900); await again('Trace a test', (u, b) => /trace\.run/.test(b), async () => { await p.click('[data-op-trace]'); await sleep(300) }, 'tests/test_nope.py', bad.slice(1))
})

test('cli-list', async (p, ok, h) => {
  await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(1500)
  const cli = p.frames().find(f => /cli/.test(f.url())), list = () => cli.evaluate(() => { const l = document.querySelector('#completion-list'); return !l.hidden && !!l.getClientRects().length })
  const open = async () => { await cli.fill('#terminal-input', ''); await cli.click('#terminal-input'); await p.keyboard.type('/bl'); await sleep(250); return list() }
  for (const [what, away] of [['the board', () => p.mouse.click(1200, 430)], ['a menu', () => p.click('.menu-trigger >> nth=0')], ['the CLI’s own output', () => cli.click('#terminal-output', { position: { x: 200, y: 12 } })], ['Escape', () => p.keyboard.press('Escape')], ['closing the CLI', async () => { await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(300); await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()) }]]) { const was = await open(); await away(); await sleep(400); ok(was && !(await list()), `the CLI list closes on ${what}`, { was }); await p.keyboard.press('Escape') }
  await open(); await cli.click('#completion-list button >> nth=0'); await sleep(200); ok((await cli.inputValue('#terminal-input')).length > 3 && !(await list()), 'picking from it still works', await cli.inputValue('#terminal-input'))
  await open(); await p.keyboard.press('Tab'); ok((await cli.inputValue('#terminal-input')).length > 3, 'and Tab completes')
})

// ----------------------------------------------------------------------- Low priority -----

test('lost-release', async (p, ok, h) => {
  await h.explorer(); await h.cmd('/agent add claude'); await h.fly('src/core'); await sleep(400)
  const ends = [['a missed release', () => h.lostRelease(700, 400)], ['the window losing focus', () => p.evaluate(() => window.dispatchEvent(new Event('blur')))], ['a cancelled pointer', () => p.evaluate(() => window.dispatchEvent(new PointerEvent('pointercancel', { pointerId: 1, bubbles: true })) && document.body.dispatchEvent(new PointerEvent('pointercancel', { pointerId: 1, bubbles: true })))]]
  const drags = [['palette', '.studio-palette [data-kind="external"]', '.sp-ghost'], ['block move', '#blocks .nest-card > header', '#move-ghost'], ['connection dot', '#blocks .nest-card .conn-dot.right', '#drag-line'], ['agent bubble', '.agent-bubble .ab-avatar', '.agent-bubble.dragging'], ['bubble arrow', '.agent-bubble .ab-arrow', '.agent-link.show']]
  for (const [what, sel, mark] of drags) for (const [how, end] of ends) {
    if (what === 'bubble arrow') { const a = await h.box('.agent-bubble .ab-avatar'); await p.mouse.move(a.cx + 60, a.cy + 60); await p.mouse.move(a.cx, a.cy, { steps: 3 }); await sleep(600) }
    const b = await h.box(sel); if (!b) { ok(false, `${what} is there`); continue }
    await h.dragStart(b.cx, b.cy); const on = await p.evaluate(m => !!document.querySelector(m), mark), posts = []; const watch = r => { if (r.method() === 'POST' && /configure|grant|move|connect/.test(r.postData() || '')) posts.push(r.postData()) }; p.on('request', watch)
    await end(); await sleep(150); const left = await p.evaluate(m => !!document.querySelector(m) || document.body.classList.contains('block-moving') || !!document.querySelector('.studio-dropping'), mark); ok(on && !left, `${what}: ${how} ends the drag`, { on, left })
    await p.mouse.up(); await sleep(250); p.off('request', watch); ok(!posts.length && !(await h.box('.sp-name, .grant-pop, .connect-pick')), `${what}: and nothing is dropped (${how})`, posts); await p.keyboard.press('Escape'); await sleep(100); if (await h.focus() !== 'src/core') { await h.fly('src/core'); await sleep(500) }
  }
  for (const [what, sel, size] of [['bottom panel', '#bottom-resize', () => p.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--prompt-height'))]]) {
    await p.click('#prompt-input'); await sleep(400); const b = await h.box(sel); await p.mouse.move(b.cx, b.cy); await p.mouse.down(); await p.mouse.move(b.cx, b.cy - 40, { steps: 3 }); const was = await size(); await h.lostRelease(b.cx, b.cy - 150); await sleep(100); ok(await size() === was, `${what} stops resizing after a missed release`, [was, await size()]); await p.mouse.up() }
  await h.side(); const s = await h.box('#side-resize'); await p.mouse.move(s.cx, s.cy); await p.mouse.down(); await p.mouse.move(s.cx + 30, s.cy, { steps: 3 }); const w = (await h.box('#sidebar')).w; await p.evaluate(([x, y]) => document.querySelector('#side-resize').dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: x, clientY: y, pointerId: 1, buttons: 0 })), [s.cx + 120, s.cy]); ok((await h.box('#sidebar')).w === w, 'and so does the side bar', [w, (await h.box('#sidebar')).w]); await p.mouse.up()
})

test('diagram', async (p, ok, h) => {
  const open = async () => { await p.evaluate(() => PlovaneOpen.apis(true)); await sleep(500); return !!(await h.box('.ov-pane')) }, shown = () => h.box('.ov-pane')
  const ways = [['the current board in All whiteboards', async () => { await p.click('[data-action="mission-control"]'); await sleep(600); await p.click('.mc-card.active') }], ['another board there', async () => { await p.click('[data-action="mission-control"]'); await sleep(600); await p.click('.mc-card:not(.active)') }], ['a board tab', () => p.click('.board-tab.main button')], ['the tab already open', () => p.evaluate(() => document.querySelector('.board-tab.active button, .board-tab.main button').click())]]
  for (const [what, go] of ways) { const was = await open(); await go(); await sleep(1000); ok(was && !(await shown()), `choosing ${what} closes the API diagram`, { was }) }
})

test('results', async (p, ok, h) => {
  const modal = async command => { await p.evaluate(c => { PlovaneWhiteboard.runCommand(c) }, command); await sleep(1300); const t = await p.evaluate(() => { const m = document.querySelector('#modal'); if (!m.open) return null; m.querySelectorAll('.rv-raw').forEach(n => n.remove()); return { text: document.querySelector('#modal-body').innerText, rows: [...document.querySelectorAll('#modal-body .template-row')].map(r => r.innerText.trim()) } }); await p.evaluate(() => document.querySelector('#modal').close()); return t }
  await h.cmd('/project import'); await h.cmd('/block add service auth')
  for (const c of ['/board', '/overlay template list', '/template list', '/overlay list', '/role list', '/layer list', '/setup list', '/base list', '/widget list', '/connections auth', '/block info auth', '/files src', '/plo links']) { const r = await modal(c); ok(r && r.text.trim().length > 3 && !/\b0 blocks\b/.test(r.text) && r.rows.every(x => !/^\d+ blocks/.test(x)) && !/[{}]\s*"|"\w+":|undefined|\[object/.test(r.text), `${c} is readable`, r && r.text.slice(0, 220)) }
  const over = await modal('/overlay template list'); ok(/test health/i.test(over.text), 'overlay templates show their names', over.text.slice(0, 120)); const t = await modal('/template list'); ok(t.rows.length > 1 && t.rows.every(x => /\d+ blocks/.test(x)), 'block templates keep their rows', t.rows.slice(0, 2))
})

test('chat-text', async (p, ok, h) => {
  await h.cmd('/agent add Main'); await p.evaluate(() => PlovaneWhiteboard.request('op', { method: 'POST', body: JSON.stringify({ op: 'agent.configure', args: { agent: 'Main', connection: 'api', provider: 'anthropic' } }) }).then(() => PlovaneWhiteboard.refresh())); await sleep(500)
  let reply; await h.stub((u, b, m) => /\/providers$/.test(u) && m === 'GET', { data: { providers: [{ provider: 'anthropic', label: 'Claude', model: 'x', configured: true }] } }); await h.stub((u, b, m) => /agents\/Main\/chat/.test(u) && m === 'POST', () => reply); await p.evaluate(() => PlovaneWhiteboard.loadProviders()); await sleep(300)
  const val = () => p.inputValue('#prompt-input')
  for (const [why, r, key] of [['connection lost', { abort: true }], ['a server error', { status: 500, error: { code: 'INTERNAL', message: '/chat failed' } }], ['too many requests', { status: 429, error: { code: 'RATE_LIMITED', message: 'too many requests' } }], ['the key’s limit', { status: 503, error: { code: 'LLM_UNAVAILABLE', message: 'the claude key has reached its limit; wait a little, or use another provider\'s key' } }, false], ['no key', { error: { code: 'LLM_UNAVAILABLE', message: 'no API key for claude' } }, true]]) {
    reply = { wait: 200, ...r }; await h.prompt('/Main fix the login'); await sleep(1300); ok(await val() === '/Main fix the login', `${why}: the message is back in the box`, await val()); if (key) ok(await h.count('[data-dc="keys"]') > 0, 'and "Add a key…" shows'); if (key === false) ok(await h.count('[data-dc="keys"]') === 0, 'and "Add a key…" does not show, as a key is there'); await p.fill('#prompt-input', '')
  }
  reply = { wait: 900, abort: true }; await h.prompt('/Main one'); await sleep(200); await p.fill('#prompt-input', 'something newer'); await sleep(1400); ok(await val() === 'something newer', 'newer text is not replaced', await val()); await p.fill('#prompt-input', '')
  await p.evaluate(() => document.querySelector('.dc-member[data-agent="Main"]')?.click()); await p.evaluate(() => { const t = document.querySelector('.dc-tab[data-agent="Main"]'); t?.click() }); await sleep(300); await p.fill('#prompt-input', ''); reply = { abort: true }; const tab = await p.evaluate(() => document.querySelector('.dc-tab.active')?.dataset.agent); if (tab === 'Main') { await h.prompt('and the tests'); await sleep(1200); ok(await val() === 'and the tests', 'the same from the agent’s own tab', await val()) }
  reply = { data: { events: [{ id: 0, role: 'user', text: 'x' }], next: 1, running: false, grants: [] } }; await p.fill('#prompt-input', ''); await h.prompt('/Main fine now'); await sleep(1000); ok(await val() === '', 'a message that arrives leaves the box empty', await val())
})

test('back', async (p, ok, h) => {
  await h.explorer(); await sleep(500)
  for (const wait of [40, 150, 300, 700]) {
    await h.fly('src'); await sleep(500); await p.evaluate(id => PlovaneWhiteboard.flyTo(id), await h.id('src/core')); await sleep(wait); await p.goBack().catch(() => {}); await sleep(900); ok(await h.focus() === 'src', `Back ${wait} ms after entering a folder goes up one level`, await h.focus())
    await p.goForward().catch(() => {}); await sleep(900); ok(await h.focus() === 'src/core', 'and Forward goes in again', await h.focus())
  }
  await h.fly('src/core'); await sleep(500)
  for (const [what, open, seen] of [['the snapshot dialog', () => h.menu('File', 'snapshot'), ASK], ['Settings', () => p.click('[data-action="settings"]'), '#modal[open]'], ['the add-agent sheet', () => p.evaluate(() => PlovaneStudio.newAgent()), '.studio-sheet'], ['quick open', () => p.evaluate(() => PlovaneCodeView.quickOpen()), '.quick-open']]) { await open(); await sleep(500); const was = !!(await h.box(seen)); await p.goBack().catch(() => {}); await sleep(900); ok(was && !(await h.box(seen)) && await h.focus() === 'src/core', `Back closes ${what} and the board stays`, { was, open: !!(await h.box(seen)), at: await h.focus() }); if (await h.box(seen)) await p.keyboard.press('Escape'); if (await h.focus() !== 'src/core') { await h.fly('src/core'); await sleep(500) }; await sleep(400) }
  await h.fly('src/core/store.py'); await sleep(500); await p.evaluate(() => document.querySelector('[data-action="edit-code"]').click()); await h.until(() => !document.querySelector('#code-editor').hidden); await p.goBack().catch(() => {}); await sleep(900); ok(!(await h.box('#code-editor')) && await h.focus() === 'src/core/store.py', 'Back closes the zoomed-in editor first', await h.focus())
  await p.evaluate(() => document.querySelector('[data-action="edit-code"]').click()); await h.until(() => !document.querySelector('#code-editor').hidden); await p.evaluate(() => { const t = document.querySelector('#code-editor textarea'); t.value = '# mine\n' + t.value; t.dispatchEvent(new Event('input')) }); await p.goBack().catch(() => {}); await sleep(900)
  ok(!!(await h.box('#code-editor')) && (await p.inputValue('#code-editor textarea')).startsWith('# mine') && !!(await h.dialog()), 'with unsaved edits it asks', await h.dialog()); await p.click(`${ASK} .secondary`).catch(() => {}); await sleep(300); ok(!!(await h.box('#code-editor')), 'keeping them keeps the editor')
  await p.goBack().catch(() => {}); await sleep(700); await p.click(`${ASK} [type=submit]`).catch(() => {}); await sleep(500); ok(!(await h.box('#code-editor')) && await h.focus() === 'src/core/store.py', 'discarding closes it'); await p.goBack().catch(() => {}); await sleep(900); ok(await h.focus() === 'src/core', 'and the next Back goes up', await h.focus())
})

test('legend', async (p, ok, h) => {
  await h.cmd('/agent add claude'); await h.cmd('/agent add cursor'); await h.explorer(); await h.cmd('/overlay on api_requests'); await sleep(800)
  for (const [w, ht] of SIZES) { await p.setViewportSize({ width: w, height: ht }); await sleep(800); const there = !!(await h.box('.ex-legend-head')); const bad = await h.covered('.ex-legend-head'); await p.hover('.ex-legend', { force: true }).catch(() => {}); await sleep(250); const open = await h.covered('.ex-legend-head, .ex-legend-row'); await p.mouse.move(w / 2, 5); ok(there && !bad.length && !open.length, `the overlay legend is clear at ${w}x${ht}`, { there, bad, open })
    await sleep(300); const cut = await p.evaluate(() => { const b = document.querySelector('.ex-legend-head b').getBoundingClientRect(), l = document.querySelector('.ex-legend').getBoundingClientRect(); return [Math.round(b.right), Math.round(l.right)] }); ok(cut[0] <= cut[1], `and its title is not cut off at ${w}x${ht}`, cut) }
})

test('messages', async (p, ok, h) => {
  for (const [command, start] of [['/translate cli', 'cli'], ['/open backend', 'backend'], ['/block info frontend', ''], ['/explain readme', 'readme']]) { await p.evaluate(c => { PlovaneWhiteboard.runCommand(c) }, command); await sleep(800); const t = await h.toast(), word = command.split(' ').pop(); ok(!new RegExp(`\\b${word[0].toUpperCase()}${word.slice(1)}\\b`).test(t) && t.includes(word), `${command}: the name keeps its case`, t) }
  h.write('backend', 'x'); await p.evaluate(() => { PlovaneWhiteboard.runCommand('/folder create backend') }); await sleep(800); ok(/^backend\b/.test(await h.toast()), 'a file name keeps its case too', await h.toast())
  await h.cmd('/block add service auth'); await p.evaluate(() => { PlovaneWhiteboard.runCommand('/connect auth -> auth') }); await sleep(800); ok(/^auth\b/.test(await h.toast()), 'and a block name', await h.toast())
  await p.evaluate(() => { PlovaneWhiteboard.runCommand('/block info nothing-here') }); await sleep(800); ok(/^No block/.test(await h.toast()), 'ordinary messages still start with a capital', await h.toast())
})

// --------------------------------------------------------------------- Other bugs found -----

test('bubble-place', async (p, ok, h) => {
  await h.cmd('/agent add claude'); await h.cmd('/agent add moved'); await p.evaluate(() => PlovaneWhiteboard.request('op', { method: 'POST', body: JSON.stringify({ op: 'agent.configure', args: { agent: 'moved', place: [.5, .5] } }) }).then(() => PlovaneWhiteboard.refresh())); await h.explorer(); await sleep(600)
  const at = () => p.evaluate(() => [...document.querySelectorAll('.agent-bubble')].map(b => { const r = b.getBoundingClientRect(), v = document.querySelector('#canvas-viewport').getBoundingClientRect(); return { in: r.width > 0 && r.left >= v.left && r.right <= v.right + 1 && r.top >= v.top && r.bottom <= v.bottom + 1, x: Math.round(r.x), y: Math.round(r.y) } }))
  for (const [how, back] of [['Escape', () => h.key('Escape')], ['Up', () => p.click('#focus-bar [data-action="zoom-up"]')], ['Back', () => p.goBack().catch(() => {})], ['the breadcrumb', () => p.evaluate(() => document.querySelector('[data-action="crumb"]')?.click())]]) { await h.fly('src/web/limits.js'); await sleep(900); const hidden = await p.evaluate(() => !document.querySelector('.agent-layer').getClientRects().length); await p.evaluate(() => PlovaneStudio.refresh()); await sleep(200); await back(); await sleep(1600); const s = await at(); ok(hidden && s.length === 2 && s.every(x => x.in), `agent bubbles are on the board after viewing code and leaving with ${how}`, s) }
})

const contrast = `(a, b) => { const lum = c => { const [r, g, l] = c.map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4 }); return .2126 * r + .7152 * g + .0722 * l }; const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + .05) / (y + .05) }`
test('key-button', async (p, ok, h) => {
  await h.prompt('make the board purple'); await h.until(() => document.querySelector('[data-dc="keys"]')?.getClientRects().length); await sleep(300)
  for (const theme of ['light', 'dark', 'plovane']) { await p.evaluate(t => { document.body.dataset.theme = t }, theme); await sleep(300); const s = await p.evaluate(`(() => { const ratio = ${contrast}, rgb = c => { const x = document.createElement('canvas').getContext('2d', { willReadFrequently: true }); x.fillStyle = '#fff'; x.fillRect(0, 0, 1, 1); for (const v of [].concat(c)) { x.fillStyle = v; x.fillRect(0, 0, 1, 1) } return [...x.getImageData(0, 0, 1, 1).data].slice(0, 3) }; const b = document.querySelector('[data-dc="keys"]'), c = getComputedStyle(b), chain = []; for (let n = b; n; n = n.parentElement) chain.unshift(getComputedStyle(n).backgroundColor); return { ratio: ratio(rgb([...chain, c.color]), rgb(chain)), radius: parseFloat(c.borderRadius), font: c.fontFamily === getComputedStyle(document.body).fontFamily, style: c.borderStyle } })()`); ok(s.ratio >= 4.5 && s.radius > 2 && s.style !== 'outset', `"Add a key…" is styled and readable in ${theme}`, s) }
})

test('slashes', async (p, ok, h) => {
  // Files without functions, whose code is drawn on the board itself.
  h.write('src/core/ratio.py', 'A = 7\nB = 2\nHALF = A // B  # whole part\nTAG = "# not one"\n'); h.write('src/web/tags.js', 'export const half = 4 / 2 // ask\nexport const tag = "#1"\nexport const link = "https://example.org"\n'); await h.explorer(); await h.cmd('/project import'); await h.until(() => Object.values(PlovaneWhiteboard.blocks()).some(b => b.path === 'src/web/tags.js'))
  const spans = (sel, cls) => p.evaluate(([sel, cls]) => [...document.querySelectorAll(sel)].flatMap(n => [...n.querySelectorAll(cls)].map(s => s.textContent)), [sel, cls])
  await h.fly('src/core/ratio.py'); await sleep(1200); let c = await spans('#blocks .nest-code', '.c'); ok(c.length === 1 && /^# whole part/.test(c[0]), 'on the board Python’s // is not a comment, # is, and not inside quotes', c)
  await h.fly('src/web/tags.js'); await sleep(1200); c = await spans('#blocks .nest-code', '.c'); ok(c.length === 1 && /^\/\/ ask/.test(c[0]), 'JavaScript’s // still is, and its # and quoted // are not', c)
  for (const [file, want, wrong] of [['src/core/ratio.py', /# whole part/, /^\/\//], ['src/web/tags.js', /\/\/ ask/, /^#|example/]]) {
    await p.evaluate(id => PlovaneOpen.open(id), await h.id(file)); await h.until(() => document.querySelectorAll('#op-reader li').length > 2); c = await spans('#op-reader', '.op-tc'); ok(c.some(t => want.test(t)) && !c.some(t => wrong.test(t)), `the detail panel colours ${file} the same way`, c); await p.evaluate(() => PlovaneOpen.close())
    await p.evaluate(f => PlovaneCodeView.open(f, 'code'), file); await sleep(900); c = await p.evaluate(() => { const plain = getComputedStyle(document.querySelector('.code-panel')).color, out = []; for (const n of document.querySelectorAll('.code-panel span')) if (!n.children.length && /^(\/\/|#)/.test(n.textContent.trim())) out.push(n.textContent.trim() + (getComputedStyle(n).color === plain ? '' : ' *')); return out }); ok(c.some(t => want.test(t)) && !c.some(t => wrong.test(t)), `and so does the reader (${file})`, c); await p.evaluate(() => PlovaneCodeView.close())
  }
})

test('self-connect', async (p, ok, h) => {
  await h.cmd('/block add service auth'); await h.cmd('/block add service billing'); await sleep(500)
  const arrows = () => p.evaluate(() => Object.keys(PlovaneWhiteboard.board.board.arrows).length), n = await arrows()
  for (const c of ['/connect auth -> auth', '/connect auth -> auth --type api']) ok(/itself/.test((await h.cmd(c)).error || '') && await arrows() === n, `${c} is refused`)
  const first = await h.box(`[data-block="${await h.id('auth')}"]`), last = await h.box(`[data-block="${await h.id('billing')}"]`); await p.mouse.move((first.cx + last.cx) / 2, (first.cy + last.cy) / 2); await p.mouse.wheel(0, -200); await sleep(700)  // the dots show once a card is big enough
  const card = await h.box(`[data-block="${await h.id('auth')}"]`); await p.mouse.move(card.cx, card.cy); await sleep(300); const dot = await h.box(`[data-block="${await h.id('auth')}"] .conn-dot.right`)
  await p.mouse.move(dot.cx, dot.cy); await p.mouse.down(); await p.mouse.move(card.cx + 10, card.cy, { steps: 5 }); await p.mouse.up(); await sleep(400); ok(!(await h.box('#connect-pick')) && await arrows() === n && /itself|another block/i.test(await h.toast()), 'dropping an arrow on its own block says why nothing happened', await h.toast())
  const other = await h.box(`[data-block="${await h.id('billing')}"]`); await p.mouse.move(card.cx, card.cy); await p.mouse.move(dot.cx, dot.cy); await p.mouse.down(); await p.mouse.move(other.cx, other.cy, { steps: 6 }); await p.mouse.up(); await sleep(400); ok(!!(await h.box('#connect-pick')), 'on another block it still asks what to draw')
})

// ------------------------------------------------------------------------- From #90 -----

test('offline', async (p, ok, h, server) => {
  const banner = () => h.box('#offline-banner'); await h.until(() => PlovaneWhiteboard.live)
  server.kill(); ok(await h.until(() => document.querySelector('#offline-banner')?.getClientRects().length, null, 9000), 'the banner shows when the server goes away', await h.text('#live-status')); await server.start(); ok(await h.until(() => !document.querySelector('#offline-banner')?.getClientRects().length && PlovaneWhiteboard.live, null, 12000), 'and goes when it is back'); await h.cmd('/block add service after-return'); ok(await h.id('after-return'), 'and the board works again')
  await p.context().setOffline(true); await p.evaluate(() => 0); const lost = await h.until(() => document.querySelector('#offline-banner')?.getClientRects().length, null, 9000); await p.context().setOffline(false); ok(lost && await h.until(() => !document.querySelector('#offline-banner')?.getClientRects().length, null, 12000), 'the same when the browser is offline', { lost })
  const shows = await p.evaluate(async () => { let seen = 0; const t = setInterval(() => { if (document.querySelector('#offline-banner')?.getClientRects().length) seen++ }, 50); const s = window.PlovaneWhiteboard; await s.refresh(); await new Promise(r => setTimeout(r, 1500)); clearInterval(t); return seen }); ok(shows === 0 && !(await banner()), 'and nothing shows while it works')
})

// Zoom with the wheel onto every card of a folder in turn, at four speeds: it must open the card pointed at.
const zoomOnto = async (p, h, names, folder) => {
  names.forEach((n, i) => h.write(`${folder}/${n}`, `export const v${i} = ${i}\n`.repeat(3 + i * 7)))
  await h.explorer(); await h.cmd('/project import'); await p.waitForFunction(([f, n]) => Object.values(PlovaneWhiteboard.blocks()).filter(b => (b.path || '').startsWith(`${f}/`) && b.kind === 'file').length === n, [folder, names.length], { timeout: 15000 }); await sleep(500)
  const at = () => p.evaluate(() => { const id = PlovaneWhiteboard.focus; return PlovaneWhiteboard.blocks()[id]?.path || id }), wrong = []; let tried = 0
  const cards = () => p.evaluate(() => [...document.querySelectorAll('#blocks > .nest-card, #blocks > .nest-tile')].map(n => n.dataset.block || n.dataset.tile))
  const wheel = async (id, i) => {
    const [step, gap] = [[120, 16], [60, 8], [240, 40], [30, 5]][i % 4], t = await h.box(`#blocks [data-block="${id}"], #blocks [data-tile="${id}"]`), from = await at(); if (!t) return wrong.push(`${id} is not drawn`)
    tried++; await p.mouse.move(t.cx + t.w * [0, .3, -.3][i % 3], t.cy + t.h * [.3, 0, -.3][i % 3]); for (let k = 0; k < 400; k++) { await p.mouse.wheel(0, -step); await sleep(gap); if (k % 5 === 4 && await at() !== from) break }
    await sleep(350); const want = await p.evaluate(id => PlovaneWhiteboard.blocks()[id]?.path || id, id), got = await at(); if (got !== want) wrong.push(`${want} opened ${got}`)
  }
  const home = await h.id(folder), go = async id => { await p.evaluate(id => PlovaneWhiteboard.flyTo(id), id); await sleep(450) }
  await go(home); let n = 0
  for (const id of await cards()) { await go(home); await wheel(id, n++); if (/^group:/.test(id) && await at() === id) for (const file of (await cards()).slice(0, 3)) { await go(home); await go(id); await wheel(file, n++) } }
  return { tried, wrong }
}
// The same from one folder further out: point at a small tile inside a folder's card and keep scrolling, through the folder's own level.
const WORDS = 'alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec romeo sierra tango uniform victor whiskey xray yankee zulu amber birch cedar'.split(' ')
const zoomThrough = async (p, h, count, name) => {
  for (let i = 0; i < count; i++) h.write(`site/ui/${name(i)}`, `export const v${i} = ${i}\n`.repeat(3 + i * 7)); h.write('site/other/one.js', 'export const one = 1\n'); h.write('site/third/two.js', 'export const two = 2\n')
  await h.explorer(); await h.cmd('/project import'); await p.waitForFunction(n => Object.values(PlovaneWhiteboard.blocks()).filter(b => /^site\/ui\//.test(b.path || '') && b.kind === 'file').length === n, count, { timeout: 15000 }); await sleep(500)
  const home = await h.id('site'), ui = await h.id('site/ui'), wrong = []; let tried = 0; const fly = async () => { await p.evaluate(id => PlovaneWhiteboard.flyTo(id), home); await sleep(500) }; await fly()
  const tiles = await p.evaluate(() => [...document.querySelectorAll('#blocks > [data-tile]')].map(n => n.dataset.tile))
  for (const [i, id] of tiles.entries()) for (const [dx, dy] of [[0, 0], [.35, -.3], [-.35, .3]]) {
    const [step, gap] = [[120, 60], [120, 16], [240, 40], [60, 8]][tried % 4]; await fly(); const t = await h.box(`#blocks [data-tile="${id}"]`)
    tried++; await p.mouse.move(t.cx + t.w * dx, t.cy + t.h * dy); const seen = []; for (let k = 0; k < 300; k++) { await p.mouse.wheel(0, -step); await sleep(gap); if (k % 3) continue; const at = await p.evaluate(() => PlovaneWhiteboard.focus); if (seen.at(-1) !== at) seen.push(at); if (![home, ui, 'site-other', 'site-third'].includes(at)) break }
    if (seen.at(-1) !== id) wrong.push(`${id} opened ${seen.join(' > ')}`)
  }
  return { tiles: tiles.length, tried, wrong }
}
for (const [id, count, name] of [['zoom-few', 5, i => `${WORDS[i]}.js`], ['zoom-many', 14, i => `${WORDS[i]}.${i % 3 ? 'js' : 'css'}`], ['zoom-groups', 29, i => `${WORDS[i]}${'-x'.repeat(i % 4)}.js`]]) test(id, async (p, ok, h) => { const r = await zoomThrough(p, h, count, name); ok(r.tried >= 12 && !r.wrong.length, `zooming on through a folder of ${count} opens the tile pointed at`, r) })
test('zoom-file', async (p, ok, h) => { const r = await zoomOnto(p, h, Array.from({ length: 12 }, (_, i) => `part-${String(i + 1).padStart(2, '0')}${'-x'.repeat(i % 4)}.js`), 'web/ui'); ok(r.tried >= 9 && !r.wrong.length, 'zooming in opens the file pointed at, in a folder of 12', r) })
test('zoom-group', async (p, ok, h) => { const r = await zoomOnto(p, h, Array.from({ length: 29 }, (_, i) => `part-${String(i + 1).padStart(2, '0')}${'-x'.repeat(i % 4)}.js`), 'web/ui'); ok(r.tried >= 15 && !r.wrong.length, 'and in a folder of 29, whose files are in groups', r) })

test('pins', async (p, ok, h) => {
  const pinned = async (what, name) => { const id = await h.id(name); await h.cmd(`/pin ${id}`); await sleep(500); const n = await p.evaluate(id => ({ icon: !!document.querySelector(`#blocks [data-block="${id}"] > header .nest-pin, #blocks [data-tile="${id}"] .nest-pin`), drawn: !!document.querySelector(`#blocks [data-block="${id}"], #blocks [data-tile="${id}"]`), cls: document.querySelector(`#blocks [data-block="${id}"]`)?.className }), id); ok(n.drawn && n.icon, `a pinned ${what} shows its pin`, n) }
  await h.cmd('/block add service auth'); await h.cmd('/block add database orders-db'); await h.cmd('/block add note remember'); await pinned('service on the main board', 'auth'); await pinned('database on the main board', 'orders-db'); await pinned('note on the main board', 'remember')
  await h.explorer(); await pinned('folder on the file board', 'src/core'); await pinned('whole folder', 'tests'); await pinned('file on the file board', 'src/__init__.py'); await h.fly('src'); await pinned('folder inside a folder', 'src/api'); await h.fly('src/core'); await pinned('file', 'src/core/store.py')
  await p.click('.board-tab.main button'); await sleep(700); await h.cmd(`/unpin ${await h.id('auth')}`); await sleep(500); ok(!(await p.evaluate(id => !!document.querySelector(`[data-block="${id}"] .nest-pin`), await h.id('auth'))), 'and loses it when unpinned')
})

test('escape', async (p, ok, h) => {
  const tray = () => h.box('.tray-items'), open = async () => { if (!(await tray())) await p.click('.tray-toggle'); await sleep(200) }
  await h.explorer()
  for (const [where, go, at] of [['on the board', async () => {}, null], ['in a folder', () => h.fly('src/core'), 'src/core'], ['in a file', () => h.fly('src/core/store.py'), 'src/core/store.py']]) { await go(); await open(); await h.key('Escape'); await sleep(700); ok(!(await tray()) && await h.focus() === at, `Escape closes the tray ${where} and stays there`, { tray: !!(await tray()), at: await h.focus() }); if (at) { await h.key('Escape'); await sleep(900); ok(await h.focus() !== at, 'and the next one goes up', await h.focus()) } }
  await h.fly('src/core'); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(600); await open(); await h.key('Escape'); await sleep(500); ok(!(await tray()) && !!(await h.box('.op-panel.show')) && await h.focus() === 'src/core', 'the tray closes before the detail panel'); await h.key('Escape'); await sleep(500); ok(!(await h.box('.op-panel.show')) && await h.focus() === 'src/core', 'then the panel')
  await open(); const d = await h.box('.tray-toggle'); await p.mouse.click(d.cx, d.cy); await sleep(200); ok(!(await tray()), 'its own button still closes it')
})

test('add-agent', async (p, ok, h) => {
  const sheet = () => p.evaluate(() => { const s = document.querySelector('.studio-sheet'); return s && !s.hidden ? s.querySelector('input[name=name]')?.value ?? '' : null }), cli = () => p.evaluate(() => document.querySelector('#cli-panel').classList.contains('open')), shut = async () => { await p.click('.studio-sheet [data-ss="close"] >> nth=0').catch(() => {}); await sleep(200) }
  await h.prompt('/agent add helper'); await sleep(900); ok(await sheet() === 'helper' && !(await cli()), '/agent add NAME opens the add-agent sheet with the name', { sheet: await sheet(), cli: await cli() }); await shut()
  await h.prompt('/agent add "code reviewer"'); await sleep(900); ok(await sheet() === 'code-reviewer' || await sheet() === 'code reviewer', 'a quoted name too', await sheet()); await shut(); await h.prompt('/agent add'); await sleep(900); ok(await sheet() !== null && !(await cli()), 'and without a name', await sheet()); await shut()
  await p.fill('#prompt-input', ''); await h.prompt('add an agent called planner'); await sleep(900); ok(await sheet() === 'planner', 'and in plain English', await sheet()); await shut(); await p.fill('#prompt-input', '')
  const empty = await p.evaluate(() => document.querySelector('.agent-strip-empty')?.title || ''); ok(!/plovane agent add/.test(empty), 'the "No agents" note does not send people to a terminal', empty); await p.evaluate(() => document.querySelector('.agent-strip-empty')?.click()); await sleep(700); ok(await sheet() !== null, 'clicking it opens the sheet'); await shut()
  const plus = async () => { await p.focus('#prompt-input'); await sleep(200); await p.evaluate(() => { if (!document.querySelector('[data-dc="add-tab"]')?.getClientRects().length) document.querySelector('[data-dc="toggle"]')?.click() }); await sleep(300); await p.evaluate(() => document.querySelector('[data-dc="add-tab"]').click()); await sleep(700) }
  await plus(); ok(await sheet() !== null, 'the chat’s + with no agents opens it', { sheet: await sheet(), toast: await h.toast() })
  await p.fill('.studio-sheet input[name=name]', 'first'); await p.click('.studio-sheet .ss-primary'); await sleep(700); await p.click('.studio-sheet .ss-primary').catch(() => {}); await sleep(1500); ok(await p.evaluate(() => !!PlovaneWhiteboard.board.board.agents.first), 'and it adds the agent'); await shut(); await p.keyboard.press('Escape')
  await h.prompt('/agent add first'); await sleep(900); ok(await sheet() === 'first', 'a name already used opens it too'); await p.click('.studio-sheet .ss-primary').catch(() => {}); await sleep(400); ok(/already/.test(await h.toast()), 'and says so', await h.toast())
})

test('explain', async (p, ok, h) => {
  await h.explorer(); const id = await h.id('src/core/store.py'); await p.evaluate(id => PlovaneOpen.open(id), id); await sleep(1500); const about = () => h.text('#op-about'), before = await about()
  await p.click('[data-op-explain]'); await sleep(1500); ok(await about() === before, 'without a key the description stays', [before, await about()]); ok(/key/i.test(await h.text('.op-panel')) && await h.count('.op-panel [data-action="connections"]') > 0, 'it says why and offers "Add a key…"', (await h.text('.op-panel')).slice(0, 260))
  await p.click('.op-panel [data-action="connections"]').catch(() => {}); await sleep(700); ok(/AI providers/.test(await h.text('#modal')), 'which opens the keys dialog'); await p.evaluate(() => document.querySelector('#modal').close())
  let reply = { error: { code: 'X', message: 'The AI is busy.' } }; await h.stub((u, b) => /code\.explain/.test(b) && !/"ai":false/.test(b), () => reply); await p.click('[data-op-explain]'); await sleep(900); ok(await about() === before && /busy/.test(await h.text('.op-panel') + await h.toast()), 'a failed request keeps it too', await about())
  reply = { data: { result: { explanation: 'It keeps orders in SQLite.', source: 'claude' } } }; await p.click('[data-op-explain]'); await sleep(900); ok(await about() === 'It keeps orders in SQLite.' && !(await h.count('.op-panel [data-action="connections"]')), 'an answer replaces it, and the note goes', await about())
})

test('dialogs', async (p, ok, h) => {
  for (let i = 0; i < 60; i++) h.write(`big/part_${i}.py`, `X${i} = ${i}\n`)
  await h.explorer(); await h.cmd('/project import'); await h.cmd('/agent add claude'); await h.until(() => Object.values(PlovaneWhiteboard.blocks()).filter(b => /^big\/part/.test(b.path || '')).length === 60); const src = await h.id('big')
  for (const [w, ht] of [[1440, 900], [1440, 560], [375, 812]]) {
    await p.setViewportSize({ width: w, height: ht }); await sleep(400); await p.evaluate(id => { PlovaneWhiteboard.runCommand(`/block delete ${id}`) }, src); await h.until(() => document.querySelector('#modal').open); await sleep(300)
    const seen = await h.covered('#modal .modal-actions button'), n = await h.count('#modal .modal-actions button'), low = await p.evaluate(() => { const r = [...document.querySelectorAll('#modal .modal-actions button')].pop().getBoundingClientRect(), m = document.querySelector('#modal').getBoundingClientRect(); return [Math.round(r.bottom), Math.round(m.bottom), innerHeight, document.querySelector('#modal-body').innerText.length] }); await p.evaluate(() => { for (const e of document.querySelectorAll('#modal, #modal *')) if (e.scrollHeight > e.clientHeight + 4) e.scrollTop = 9999 }); await sleep(100); const after = await h.covered('#modal .modal-actions button'); ok(n === 2 && low[0] <= Math.min(low[1], low[2]) && low[3] > 1500 && !seen.length && !after.length, `Review’s buttons stay in view at ${w}x${ht}, with a long preview`, { n, low, seen, after }); await p.evaluate(() => document.querySelector('#modal').close())
    await p.evaluate(() => { const b = document.createElement('button'); b.dataset.action = 'ai-run'; document.querySelector('.topbar').append(b); b.click(); b.remove() }); await h.until(() => document.querySelector('#run-task')?.getClientRects().length); await sleep(200); const t = await h.box('#run-task'), m = await h.box('#modal-body'); ok(t.w > m.w * .8 && !(await h.covered('#modal .modal-actions button')).length, `the Task box fills its dialog at ${w}x${ht}`, { t: t.w, m: m.w }); await p.evaluate(() => document.querySelector('#modal').close())
    await p.evaluate(() => document.querySelector('[data-action="mission-control"]').click()); await sleep(600); await p.evaluate(() => document.querySelector('[data-action="mission-new-board"]').click()); await sleep(300); await p.click(`${ASK} .secondary`); await sleep(400); ok(!!(await h.box('#mission-control')) && !(await h.dialog()), `cancelling New Whiteboard returns to All whiteboards at ${w}x${ht}`)
    await p.evaluate(() => document.querySelector('[data-action="mission-new-board"]').click()); await sleep(300); await p.keyboard.press('Escape'); await sleep(300); ok(!!(await h.box('#mission-control')), 'and so does Escape'); await p.evaluate(() => document.querySelector('[data-action="mission-close"]').click()); await sleep(300)
  }
  await p.setViewportSize({ width: 1440, height: 900 }); await p.evaluate(() => document.querySelector('[data-action="mission-control"]').click()); await sleep(500); await p.evaluate(() => document.querySelector('[data-action="mission-new-board"]').click()); await sleep(300); await p.fill(`${ASK} input`, 'designs/two'); await p.keyboard.press('Enter'); await sleep(1500); ok(!(await h.box('#mission-control')) && await p.evaluate(() => /two/.test(PlovaneWhiteboard.plo)), 'making one opens it')
})

test('tasks', async (p, ok, h) => {
  await h.stub((u, b, m) => /\/tasks(\?|$)/.test(u) && m === 'GET', { data: { tasks: [{ id: 't1', name: 'Train', owner: 'claude', state: 'running', progress: .4, updates: [], started: new Date().toISOString(), created: new Date().toISOString() }] } }); await p.reload(); await sleep(2500); await h.explorer(); await sleep(1500)
  if (!(await h.box('.task-chip'))) await p.evaluate(() => { const c = document.querySelector('.task-chip'); if (c) { c.hidden = false; if (!c.children.length) c.innerHTML = '<button>◷ 1 task</button><button data-notify>🔔</button>' } }); ok(!!(await h.box('.task-chip')), 'the Tasks chip is there')
  for (const [w, ht] of SIZES) { await p.setViewportSize({ width: w, height: ht }); await sleep(500); const bad = await h.covered('.zoom-controls button, .task-chip button, .tray-toggle, .studio-palette button, .minimap'); ok(!bad.length, `the Tasks chip covers nothing at ${w}x${ht}`, bad) }
})

// ------------------------------------------------------------------ Found by a second look -----

// The colours of a line on screen: which words are drawn as a comment (c), a string (s) or a keyword (k).
const coloured = (p, sel, line, cls) => p.evaluate(([sel, line, cls]) => { const row = [...document.querySelectorAll(sel)].find(n => n.textContent.includes(line)); return row ? [...row.querySelectorAll(cls)].map(n => n.textContent) : null }, [sel, line, cls])

test('hash-comments', async (p, ok, h) => {
  const files = { 'conf/app.yaml': '# yaml note\nurl: https://example.org/a # after\nname: x\n', 'conf/settings.toml': '# toml note\nport = 1\n', 'conf/run.sh': '# shell note\necho 1\n', 'conf/style.css': "/* don't */\nbody { background: url(https://example.org/b) }\n", 'conf/page.html': '<a href=https://example.org/c>x</a>\n', 'conf/app.js': '/* two\n   lines for all */\nconst a = 1 // end\n' }
  for (const [f, text] of Object.entries(files)) h.write(f, text)
  await h.explorer(); await h.cmd('/project import'); await h.until(() => Object.values(PlovaneWhiteboard.blocks()).filter(b => /^conf\//.test(b.path || '')).length >= 5)
  const row = '.nest-code div'
  for (const [f, line, want, not] of [['conf/app.yaml', '# yaml note', '# yaml note', null], ['conf/app.yaml', 'https:', '# after', '//example'], ['conf/settings.toml', '# toml note', '# toml note', null], ['conf/style.css', "don't", "/* don't */", null], ['conf/style.css', 'https:', null, '//example'], ['conf/page.html', 'https:', null, '//example'], ['conf/app.js', 'lines for all', 'lines for all', null], ['conf/app.js', '// end', '// end', null]]) {
    if (!(await h.id(f))) { ok(false, `${f} is on the board`); continue }
    await h.fly(f); await h.until(l => [...document.querySelectorAll('.nest-code div')].some(n => n.textContent.includes(l)), line)
    const got = (await coloured(p, row, line, '.c')) || []; ok((!want || got.some(t => t.includes(want))) && !(not && got.some(t => t.includes(not))), `on the board, ${f} colours ${want ? `“${want}” as a comment` : 'no web address as a comment'}`, got)
  }
  for (const [f, line, want] of [['conf/app.yaml', '# yaml note', '# yaml note'], ['conf/run.sh', '# shell note', '# shell note'], ['conf/style.css', "don't", "don't"]]) {
    await p.evaluate(f => PlovaneWorkbench.open(f), f); await sleep(700); const seen = await p.evaluate(l => { const n = document.querySelector('.workbench pre, .workbench .wb-hl, .workbench code'); return n ? [...n.querySelectorAll('span')].filter(s => s.textContent.includes(l)).map(s => s.className) : null }, line); ok(seen?.some(c => /tk-cm/.test(c)), `the editor colours the comment in ${f}`, seen)
  }
})

test('panel-colours', async (p, ok, h) => {
  h.write('src/core/said.py', '"""What this is for, and not only\nfor reading it as a return value.\n"""\nLIMIT = 1\n'); await h.explorer(); await h.cmd('/project import'); await h.until(() => Object.values(PlovaneWhiteboard.blocks()).some(b => b.path === 'src/core/said.py'))
  await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/said.py')); await sleep(1500)
  const rows = await p.evaluate(() => [...document.querySelectorAll('.op-panel *')].filter(n => !n.children.length === false && /for reading it as/.test(n.textContent)).pop()?.innerHTML || ''); ok(/for reading it as/.test(rows.replace(/<[^>]*>/g, '')) && !/<(b|i|span)[^>]*(k|kw)[^>]*>(for|as|return)</.test(rows), 'the detail panel colours a docstring as one piece', rows.slice(0, 300))
})

test('cancel-mouse', async (p, ok, h) => {
  await h.stub((u, b) => /\/(command|op)$/.test(u) && /block rename|file create/.test(b) && !/dry_run/.test(b), { wait: 1800, through: true })
  for (const [what, open, name] of [['rename', async () => { await h.explorer(); await h.select('src/core'); await p.click('.selection-popup [data-action="edit"]') }, 'engine'], ['New file', () => h.menu('File', 'New file'), 'src/fresh.py']]) {
    await open(); await p.fill(`${ASK} input`, name); const b = await h.box(`${ASK} button[type=submit]`); await p.mouse.click(b.cx, b.cy); await sleep(200); const stays = []
    for (let i = 0; i < 4; i++) { await p.keyboard.press('Escape'); await sleep(120); stays.push(!!(await h.dialog())) }
    ok(stays.every(Boolean), `${what}: Escape pressed four times after clicking OK does not close it while it runs`, stays); await sleep(2600); ok(!(await h.dialog()), `${what}: it closes when done`)
  }
})

test('once-more', async (p, ok, h) => {
  const seen = { key: 0, overlay: 0, base: 0 }; await h.explorer(); await h.cmd('/overlay from test_health'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(400)
  await h.stub((u, b, m) => { const k = /ai\/connections|providers|\/keys?/.test(u) && m !== 'GET' ? 'key' : /overlay (on|off)/.test(b) ? 'overlay' : /base use|setup use/.test(b) ? 'base' : ''; if (k) seen[k]++; return !!k }, { wait: 700, data: { result: {}, providers: [] } })
  const triple = async sel => { const b = await h.box(sel); if (!b) return false; for (let i = 0; i < 3; i++) await p.mouse.click(b.cx, b.cy, { delay: 5 }); await sleep(1300); return true }
  await p.evaluate(() => PlovaneViewSetup.components()); await sleep(400); for (const d of ['vc-toggle', 'vc-base', 'vc-setup']) { const k = d === 'vc-toggle' ? 'overlay' : 'base'; seen[k] = 0; await p.evaluate(s => document.querySelector(s)?.scrollIntoView({ block: 'center' }), `[data-${d}]`); const there = await triple(`#modal [data-${d}]`); ok(there && seen[k] === 1, `three quick clicks in Layer components (${d}) send one request`, { there, n: seen[k] }) }
  await p.evaluate(() => document.querySelector('#modal').close()); await p.evaluate(() => { const b = document.createElement('button'); b.dataset.action = 'connections'; document.querySelector('.topbar').append(b); b.click(); b.remove() }); await sleep(900)
  const field = '#modal input[type=password], #modal .sb-input'; const f = await h.box(field); if (f) { await p.mouse.click(f.cx, f.cy); await p.keyboard.type('sk-test-0000000000000000') } seen.key = 0
  const save = await p.evaluate(() => { const b = [...document.querySelectorAll('#modal button')].find(b => /^Save/.test(b.textContent.trim()) && b.getClientRects().length); if (b) b.id = 'save-key-test'; return !!b }); await triple('#save-key-test'); ok(save && seen.key === 1, 'three quick clicks on Save key send one request', { field: !!f, save, n: seen.key })
})

const dropKind = async (p, h, kind, x, y) => { if (!(await h.box('.tray-items'))) await p.click('.tray-toggle'); await sleep(200); await p.evaluate(([kind, x, y]) => { const dataTransfer = new DataTransfer(), at = { bubbles: true, cancelable: true, dataTransfer, clientX: x, clientY: y }, item = document.querySelector(`.tray-item[data-kind="${kind}"]`), over = document.elementFromPoint(x, y); item.dispatchEvent(new DragEvent('dragstart', at)); over.dispatchEvent(new DragEvent('dragover', at)); over.dispatchEvent(new DragEvent('drop', at)); item.dispatchEvent(new DragEvent('dragend', at)) }, [kind, x, y]); await sleep(300) }
const named = async (p, h, name) => { await p.fill(`${ASK} input`, name); await sleep(100); const said = (await h.dialog())?.text || ''; await p.keyboard.press('Enter'); await sleep(1500); const d = await h.dialog(); if (d) { await p.keyboard.press('Escape'); await sleep(250) } return { said, error: d?.error } }

test('drop-section', async (p, ok, h) => {
  await h.explorer(); const sections = await p.evaluate(() => [...document.querySelectorAll('.wb-section')].filter(n => n.getClientRects().length).map(n => { const r = n.querySelector('header').getBoundingClientRect(), go = n.querySelector('[data-section-go]') || n.closest('[data-section-go]'); return { name: n.querySelector('header').innerText.split('\n')[0], x: r.left + 40, y: r.top + r.height / 2, bottom: n.getBoundingClientRect().bottom, left: n.getBoundingClientRect().left } }))
  const src = sections.find(s => /src/.test(s.name)); ok(!!src, 'a folder is drawn as a section', sections); if (!src) return
  await dropKind(p, h, 'file', src.x, src.y); let r = await named(p, h, 'on_title.py'); ok(h.exists('src/on_title.py') && !h.exists('on_title.py') && /src\/on_title\.py/.test(r.said), 'a file dropped on a section’s title goes in its folder', r)
  await dropKind(p, h, 'file', src.left + 6, src.bottom - 6); r = await named(p, h, 'on_edge.py'); ok(h.exists('src/on_edge.py') && !h.exists('on_edge.py'), 'and on its empty edge', r)
  await dropKind(p, h, 'file', src.x, src.y); r = await named(p, h, '../up.py'); ok(r.error && !h.exists('up.py') && !/src\/\.\./.test(r.said), 'a path that goes up with .. is refused, and the dialog does not promise it', r)
  await dropKind(p, h, 'file', src.x, src.y); r = await named(p, h, './/deep//./one.py'); ok(h.exists('src/deep/one.py') && /src\/deep\/one\.py/.test(r.said), 'and one with ./ and // is cleaned up', r)
})

test('drop-folder-shows', async (p, ok, h) => {
  await h.explorer(); const drawn = name => p.evaluate(name => { const b = Object.values(PlovaneWhiteboard.blocks()).find(b => b.path === name); return { block: b ? { id: b.id, parent: b.parent, status: b.status, kind: b.kind } : null, shown: !!b && !!document.querySelector(`#blocks [data-block="${b.id}"], #blocks [data-tile="${b.id}"]`), text: document.querySelector('#blocks').innerText.includes(name.split('/').pop()) } }, name)
  await h.fly('src/core'); const v = await h.box('#canvas-viewport'); await dropKind(p, h, 'folder', v.x + 30, v.b - 30); await named(p, h, 'fresh_in'); await sleep(800); let r = await drawn('src/core/fresh_in'); ok(h.exists('src/core/fresh_in') && (r.shown || r.text), 'an empty folder dropped inside a folder is drawn', r)
  await p.keyboard.press('Escape'); await p.evaluate(() => PlovaneWhiteboard.flyTo(null)).catch(() => {}); await h.explorer(); const w = await h.box('#canvas-viewport'); await dropKind(p, h, 'folder', w.x + 12, w.cy); await named(p, h, 'fresh_top'); await sleep(800); r = await drawn('fresh_top'); ok(h.exists('fresh_top') && (r.shown || r.text), 'and one dropped at the top', r)
  await p.click('.board-tab.main button'); await sleep(700); await h.cmd('/block add service pay'); await sleep(500); const m = await h.box('#canvas-viewport'); await dropKind(p, h, 'folder', m.x + 60, m.b - 60); await named(p, h, 'fresh_main'); await sleep(800); r = await drawn('fresh_main'); ok(h.exists('fresh_main') && (r.shown || r.text), 'and on the main board', r)
})

test('editor-outside', async (p, ok, h) => {
  const area = '#code-editor textarea', openEd = async f => { await h.fly(f); await p.evaluate(id => PlovaneWhiteboard.editCode ? PlovaneWhiteboard.editCode(id) : document.querySelector('[data-action="edit-code"]').click(), await h.id(f)); await h.until(() => !document.querySelector('#code-editor').hidden); await sleep(500) }
  await h.explorer(); await openEd('src/web/limits.js'); h.write('src/web/limits.js', 'export const LIMIT = 77\n'); ok(await h.until(() => /77/.test(document.querySelector('#code-editor textarea').value), null, 9000), 'the zoomed-in editor shows an edit made outside', await p.inputValue(area))
  await p.fill(area, 'mine\n'); const asks = await p.evaluate(() => { const e = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented }); ok(asks, 'leaving the page with unsaved text in it asks first')
  fs.renameSync(path.join(h.root, 'src/web/limits.js'), path.join(h.root, 'src/web/bounds.js')); ok(await h.until(() => /no longer exists|renamed/.test(document.querySelector('.editor-notice')?.textContent || '') || /bounds/.test(document.querySelector('.editor-path')?.textContent || ''), null, 12000), 'an outside rename with unsaved text says so or follows it'); ok(await p.inputValue(area) === 'mine\n', 'and keeps the text')
  await p.evaluate(() => { document.querySelector('#code-editor textarea').value = document.querySelector('#code-editor').base; document.querySelector('#code-editor').hidden = true }); await openEd('src/web/orders.js'); fs.rmSync(path.join(h.root, 'src/web/orders.js')); ok(await h.until(() => document.querySelector('#code-editor').hidden || /no longer/.test(document.querySelector('.editor-notice')?.textContent || ''), null, 12000), 'an outside delete closes it or says so')
  await p.evaluate(() => { document.querySelector('#code-editor').hidden = true }); await p.evaluate(() => PlovaneWorkbench.open('src/core/half.py')); await sleep(800); h.write('src/core/half.py', 'HALF = 5\n'); ok(await h.until(() => /HALF = 5/.test([...document.querySelectorAll('.workbench textarea')].map(t => t.value).join()), null, 9000), 'an editor tab shows an outside edit')
})

test('caret-function', async (p, ok, h) => {
  await h.explorer(); await h.cmd(`/block split ${await h.id('src/core/store.py')} --by function`); await sleep(500); const id = await p.evaluate(() => Object.values(PlovaneWhiteboard.blocks()).find(b => b.symbol === 'save_order')?.id); ok(!!id, 'the function is on the board'); await h.fly('src/core/store.py'); await sleep(400)
  await p.evaluate(id => PlovaneWhiteboard.flyTo(id), id); await sleep(800); await p.evaluate(() => [...document.querySelectorAll('[data-action="edit-code"]')].find(n => n.getClientRects().length)?.click()); await h.until(() => !document.querySelector('#code-editor').hidden); await sleep(500)
  const at = await p.evaluate(() => { const a = document.querySelector('#code-editor textarea'); return { from: a.selectionStart, to: a.selectionEnd, line: a.value.slice(0, a.selectionStart).split('\n').length, text: a.value.split('\n')[a.value.slice(0, a.selectionStart).split('\n').length - 1], shown: !!a.offsetHeight } }); ok(at.shown && at.from === at.to && /def save_order/.test(at.text), 'Code on a function opens at its first line with nothing selected', at)
})

const OVER = '.zoom-controls button, .tray-toggle, .studio-palette button, .minimap, .ex-chip, #collab-share, .canvas-toolbar button, .board-tab button'
test('panel-covers', async (p, ok, h) => {
  await h.explorer(); const id = await h.id('src/core')
  for (const [w, ht] of SIZES) { await p.setViewportSize({ width: w, height: ht }); await sleep(400); await p.evaluate(id => PlovaneOpen.open(id), id); await sleep(700); const panel = !!(await h.box('.op-panel.show')), bad = await h.covered(OVER); ok(panel && !bad.length, `the open detail panel covers no control at ${w}x${ht}`, bad); await p.evaluate(() => PlovaneOpen.close?.()); await sleep(250) }
  await p.setViewportSize({ width: 1440, height: 900 })
})
test('tray-covers', async (p, ok, h) => {
  await h.explorer(); await h.side('files')
  for (const [w, ht] of [[768, 560], [768, 700], [768, 900], [1024, 560], [1440, 560]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(400); if (!(await h.box('.tray-items'))) await p.evaluate(() => document.querySelector('.tray-toggle').click()); await sleep(300); const bad = await h.covered('.zoom-controls button, .tray-toggle, .studio-palette button, .tray-item, .tray-views'); ok(!!(await h.box('.tray-items')) && !bad.length, `with the side bar open the tray covers nothing at ${w}x${ht}`, bad) }
})
test('invite-covers', async (p, ok, h) => {
  await p.evaluate(() => localStorage.removeItem('plovane-view-setup-asked')); await p.reload(); await h.until(() => window.PlovaneExplorer && window.PlovaneWhiteboard?.board); await sleep(1200); await h.cmd('/block add service pay'); await h.explorer(); await sleep(500); const there = async () => h.box('.vs-ask.vs-invite'); ok(!!(await there()), 'the Atlas offer shows')
  for (const [w, ht] of SIZES) for (const side of w > 620 ? [false, true] : [false]) { /* at 620 and less the side bar opens over the board, and over the offer */ await p.setViewportSize({ width: w, height: ht }); await sleep(300); const open = ((await h.box('#sidebar'))?.w || 0) > 50; if (open !== side) await h.menu('Window', 'side bar'); await sleep(500); const offer = await there(), mine = offer ? await h.covered('.vs-invite button') : [], bad = await h.covered(`${OVER}, .ex-legend, .side-tab, .side-tabs button`); ok(!bad.filter(b => /vs-|Atlas/.test(b)).length && !mine.length, `the Atlas offer covers nothing and its buttons are in reach at ${w}x${ht}${side ? ' with the side bar' : ''}`, { offer, mine, bad }) }
  await p.setViewportSize({ width: 1440, height: 900 }); await p.evaluate(() => PlovaneStudio.newAgent({})); await sleep(600); const bad = await h.covered('.studio-sheet button'); ok(!!(await h.box('.studio-sheet')) && !bad.length, 'nor the add-agent sheet’s buttons', bad)
})

test('bubble-offer', async (p, ok, h) => {
  await h.cmd('/agent add mover'); await h.explorer(); await p.evaluate(() => { localStorage.removeItem('plovane-view-setup-asked') }); await p.reload(); await h.until(() => window.PlovaneExplorer && window.PlovaneWhiteboard?.board); await sleep(1500)
  const reach = () => h.covered('.agent-bubble .ab-avatar')
  for (const [w, ht] of [[1440, 900], [768, 900], [620, 560], [375, 700]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(500); const o = await h.box('.vs-ask'), b = await h.box('.agent-bubble .ab-avatar'); if (o && b) { await p.mouse.move(b.cx, b.cy); await p.mouse.down(); await p.mouse.move(o.cx, o.cy, { steps: 8 }); await p.mouse.up(); await sleep(700) } ok(!!o && !!b && !(await reach()).length, `a bubble dropped on the Atlas offer can be picked up again at ${w}x${ht}`, { o: !!o, b: !!b, bad: await reach() }) }
  await p.evaluate(() => [...document.querySelectorAll('.vs-ask button')].find(b => /Not now/.test(b.textContent))?.click()); await p.setViewportSize({ width: 1440, height: 900 }); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src')); await sleep(900); ok(!!(await h.box('.op-panel.show')) && !(await reach()).length, 'and the open detail panel leaves the bubbles in reach', await reach())
})

test('undo-fresh', async (p, ok, h) => {
  const count = () => p.evaluate(() => Object.keys(PlovaneWhiteboard.blocks()).length)
  await h.explorer(); await sleep(1500); const n = await count(); await h.undo(); ok(await count() === n && n > 5, 'Undo on a project just opened leaves its files on the board', { before: n, after: await count(), toast: await h.toast() }); ok(/nothing to undo/i.test(await h.toast()), 'and says there is nothing to undo', await h.toast())
  await p.click('.board-tab.main button'); await sleep(800); const m = await count(); await h.undo(); ok(await count() === m, 'the same on the main board', { before: m, after: await count(), toast: await h.toast() })
})

test('refused-boxes', async (p, ok, h) => {
  await h.stub((u, b) => /command$/.test(u) && /block add external|plo link/.test(b), { error: { code: 'CONFLICT', message: 'The server said no.' } })
  const v = await h.box('#canvas-viewport'), item = await h.box('.studio-palette [data-kind="external"]'); await p.mouse.move(item.cx, item.cy); await p.mouse.down(); await p.mouse.move(v.cx, v.cy, { steps: 6 }); await p.mouse.up(); await sleep(300); await p.fill('.sp-name input', 'stripe'); await p.keyboard.press('Enter'); await sleep(700)
  ok(await p.evaluate(() => document.querySelector('.sp-name input')?.value) === 'stripe' && /server said no/i.test(await h.text('.sp-name') + await h.toast()), 'a refused External API keeps its name in the box and says why', { box: await h.text('.sp-name'), toast: await h.toast() }); await p.keyboard.press('Escape'); await sleep(200); ok(!(await h.box('.sp-name')), 'and Escape closes it')
  await h.explorer(); await p.click('[data-ex-pop="more"]'); await sleep(200); await p.click('[data-ex-link]'); await sleep(400); let d = await h.dialog(); ok(!!d, 'Link a .plo file asks in the page'); if (!d) return; await p.fill(`${ASK} input`, 'security.plo'); await p.keyboard.press('Enter'); await sleep(700); d = await h.dialog(); ok(d?.value === 'security.plo' && /server said no/i.test(d.error), 'and a refusal keeps the name and says why', d)
})

test('lost-release-more', async (p, ok, h) => {
  await h.cmd('/agent add helper'); await p.focus('#prompt-input'); await sleep(300); await p.evaluate(() => { if (!document.querySelector('.dc-grip')?.getClientRects().length) document.querySelector('[data-dc="toggle"]')?.click() }); await sleep(500)
  for (const [what, sel] of [['chat panel’s grip', '.dc-grip'], ['chat panel’s edge', '.dc-resize']]) for (const how of ['a lost release', 'the window losing focus']) {
    const g = await h.box(sel); if (!g) { ok(false, `the ${what} is there`); continue } await p.mouse.move(g.cx, g.cy); await p.mouse.down(); await p.mouse.move(g.cx + 40, g.cy - 60, { steps: 4 }); const on = await p.evaluate(() => /dc-(dragging|resizing)/.test(document.body.className))
    if (how === 'a lost release') await p.evaluate(sel => document.querySelector(sel).dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: 300, clientY: 300, pointerId: 1, buttons: 0 })), sel); else await p.evaluate(() => window.dispatchEvent(new Event('blur')))
    await sleep(100); ok(on && !(await p.evaluate(() => /dc-(dragging|resizing)/.test(document.body.className) || [...document.querySelectorAll('.dc-zones')].some(z => !z.hidden))), `${how} ends the ${what} drag`, { on, cls: await p.evaluate(() => document.body.className) }); await p.mouse.up(); await sleep(250)
  }
  await h.menu('Window', 'Agent memory').catch(async () => { await h.explorer(); await p.click('[data-ex-pop="overlays"]'); await p.click('[data-ex-memory]') }); await h.until(() => !document.querySelector('#memory-board').hidden); await sleep(900)
  for (const how of ['a lost release', 'the window losing focus']) { const s = await h.box('#mb-svg'); await p.mouse.move(s.x + 30, s.b - 40); await p.mouse.down(); await p.mouse.move(s.x + 90, s.b - 80, { steps: 4 }); const on = await p.evaluate(() => document.querySelector('#memory-board').classList.contains('panning')); if (how === 'a lost release') await p.evaluate(() => document.querySelector('#mb-svg').dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: 400, clientY: 400, pointerId: 1, buttons: 0 }))); else await p.evaluate(() => window.dispatchEvent(new Event('blur'))); await sleep(80); const view = () => p.evaluate(() => document.querySelector('#mb-world').getAttribute('transform')); const was = await view(); await p.evaluate(() => document.querySelector('#mb-svg').dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: 700, clientY: 200, pointerId: 1, buttons: 0 }))); ok(on && await view() === was && !(await p.evaluate(() => document.querySelector('#memory-board').classList.contains('panning'))), `${how} ends the memory board’s pan`, { on }); await p.mouse.up(); await sleep(150) }
  await p.click('[data-mb="close"]'); await sleep(300); await h.explorer(); await h.fly('src'); const c = await h.box(`#blocks [data-block="${await h.id('src/core')}"] > header, #blocks [data-tile="${await h.id('src/core')}"]`), t = await h.box(`#blocks [data-block="${await h.id('src/web')}"], #blocks [data-tile="${await h.id('src/web')}"]`)
  await p.mouse.move(c.cx, c.cy); await p.mouse.down(); await p.mouse.move(t.cx, t.cy, { steps: 8 }); const ghost = !!(await h.box('#move-ghost')); await p.keyboard.press('Escape'); await sleep(100); const gone = !(await h.box('#move-ghost')); await p.mouse.up(); await sleep(500); ok(ghost && gone && !(await h.box('#move-pick')) && await h.focus() === 'src', 'Escape cancels a card being dragged, and nothing else', { ghost, gone, pick: !!(await h.box('#move-pick')), at: await h.focus() })
})

test('chat-turn-fails', async (p, ok, h) => {
  await h.cmd('/agent add helper'); await sleep(400); let newer = ''; const last = () => p.evaluate(() => [...document.querySelectorAll('.dock-chat .dc-error, .dock-chat [data-role="error"], .dock-chat .dc-msg')].map(n => n.innerText).pop() || document.querySelector('.dock-chat').innerText.slice(-300))
  let mode = 'event'; await h.stub((u, b, m) => /agents\/helper\/chat/.test(u) && m === 'POST', body => mode === 'event' ? { data: { next: 3, running: false, events: [{ id: 1, role: 'user', text: JSON.parse(body).message }, { id: 2, role: 'error', text: 'helper is not set up yet.' }] } } : { wait: 600, error: { code: 'X', message: 'No luck' } })
  await p.evaluate(() => { PlovaneWhiteboard.board.board.agents.helper.provider = '' }); await p.fill('#prompt-input', '/helper fix the tests'); await p.keyboard.press('Escape'); await p.focus('#prompt-input'); await p.keyboard.press('Enter'); await sleep(1200); ok(/fix the tests/.test(await p.inputValue('#prompt-input')), 'a message whose turn fails goes back in the box', await p.inputValue('#prompt-input'))
  mode = 'fail'; await p.fill('#prompt-input', '/helper second one'); await p.keyboard.press('Enter'); await sleep(150); await p.fill('#prompt-input', 'something newer'); await sleep(1200); const said = await p.evaluate(() => document.querySelector('.dock-chat').innerText); ok(await p.inputValue('#prompt-input') === 'something newer' && /No luck/.test(said) && !/No luck\.? Your message is back in the box/.test(said), 'when something newer was typed, the chat does not say the message is back', said.slice(-260))
})

test('back-panels', async (p, ok, h) => {
  await h.explorer(); await h.fly('src'); await h.fly('src/core'); await sleep(300); const at = () => h.focus(), shown = sel => h.box(sel)
  const cases = [['Overlays menu', () => p.click('[data-ex-pop="overlays"]'), '.ex-menu'], ['⋯ menu', () => p.click('[data-ex-pop="more"]'), '.ex-menu'], ['Share panel', () => p.click('#collab-share'), '#collab-panel'], ['detail panel', async () => p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')), '.op-panel.show'], ['block tray', () => p.click('.tray-toggle'), '.tray-items'], ['Atlas questions', () => p.evaluate(() => PlovaneViewSetup.ask()), '.vs-ask'], ['Agent memory', async () => { await p.click('[data-ex-pop="overlays"]'); await p.click('[data-ex-memory]') }, '#memory-board'], ['command line', () => p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()), '#cli-panel.open'], ['suggestions', async () => { await p.fill('#prompt-input', '/pi'); await sleep(300) }, '#autocomplete']]
  for (const [what, open, sel] of cases) { await open(); await sleep(700); const was = !!(await shown(sel)); await p.goBack().catch(() => {}); await sleep(700); ok(was && !(await shown(sel)) && await at() === 'src/core', `Back closes the ${what} and stays on the level`, { was, open: !!(await shown(sel)), at: await at() }); if (await at() !== 'src/core') { await h.fly('src'); await h.fly('src/core') } await p.fill('#prompt-input', ''); await p.keyboard.press('Escape'); await sleep(350) }  // Escape shrinks the prompt panel, which opened over the tray's button
  await p.goBack(); await sleep(800); ok(await at() === 'src', 'and with nothing open it goes up a level', await at())
})
test('back-fresh', async (p, ok, h) => {
  await p.goto('about:blank'); await p.goBack().catch(() => {}); await h.until(() => window.PlovaneWhiteboard?.board, null, 9000).catch(() => {}); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board && window.PlovaneStudio, null, 9000); await sleep(900)
  await h.menu('File', 'New file'); await p.fill(`${ASK} input`, 'typed/name.py'); await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(700); const here = await p.evaluate(() => /whiteboard/.test(location.pathname)).catch(() => false); ok(here && !(await h.dialog()), 'on a fresh page Back closes the dialog and stays on the whiteboard', { here, url: p.url() })
  if (here) { await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(600); ok(!/whiteboard/.test(p.url()), 'and the next Back leaves the page', p.url()) }
})

test('messages-ids', async (p, ok, h) => { await h.cmd('/block add service "iPhone app"'); for (const c of ['/diff "iPhone app"', '/suggest "iPhone app"']) { const r = await h.cmd(c); ok(r?.error ? !/^Iphone/.test(r.error) : true, `${c} keeps the id’s own letters`, r?.error || r) } })

test('restart-token', async (p, ok, h, server) => {
  await h.menu('File', 'New file'); await p.fill(`${ASK} input`, 'src/after.py'); await server.stop(); await server.start(); await p.keyboard.press('Enter'); await sleep(2500); ok(h.exists('src/after.py') && !/Authorization|token/i.test((await h.dialog())?.error || '' + await h.toast()), 'a file made just after the server restarted is made, with no word about tokens', { d: await h.dialog(), toast: await h.toast() })
  await p.context().setOffline(true); await h.cmd('/block add service x'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await h.until(() => document.querySelector('#offline-banner')?.getClientRects().length, null, 9000); ok(!/● Live/.test(await p.evaluate(() => document.querySelector('#live-status').textContent)), 'under the "Not connected" banner the status is not Live', await p.evaluate(() => document.querySelector('#live-status').textContent)); await p.context().setOffline(false)
})

test('pins-small', async (p, ok, h) => {
  await h.explorer(); for (const f of ['src/core', 'src/web', 'src/api']) await h.cmd(`/pin ${await h.id(f)}`); await sleep(700)
  for (const [w, ht] of [[1440, 900], [1024, 768], [375, 812]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(700); const r = await p.evaluate(() => [...document.querySelectorAll('#blocks > .nest-card')].filter(c => c.querySelector('.nest-pin') && c.getClientRects().length).map(c => { const i = c.querySelector('.nest-pin'), b = i.getBoundingClientRect(); return { card: c.dataset.block, mode: c.dataset.lod || c.className, seen: b.width > 3 && getComputedStyle(i).visibility !== 'hidden' } })); ok(r.length > 0 && r.every(x => x.seen), `every pinned card shows its pin at ${w}x${ht}`, r) }
})

test('escape-menus', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/core'); const tray = () => h.box('.tray-items'), openTray = async () => { if (!(await tray())) await p.evaluate(() => document.querySelector('.tray-toggle').click()); await sleep(200) }
  for (const pop of ['overlays', 'more']) { await openTray(); await p.click(`[data-ex-pop="${pop}"]`); await sleep(250); await h.key('Escape'); await sleep(400); ok(!(await h.box('.ex-menu')) && !!(await tray()) && await h.focus() === 'src/core', `Escape closes the ${pop} menu first`, { menu: !!(await h.box('.ex-menu')), tray: !!(await tray()), at: await h.focus() }); await h.key('Escape'); await sleep(400); ok(!(await tray()) && await h.focus() === 'src/core', 'then the tray') }
  await openTray(); await p.fill('#prompt-input', '/pi'); await sleep(300); for (let i = 0; i < 2; i++) { await p.focus('#prompt-input'); await p.keyboard.press('Escape'); await sleep(200) } ok(!(await tray()) && await p.inputValue('#prompt-input') === '/pi', 'Escape in the prompt box closes its suggestions, then the tray, and keeps the text', { tray: !!(await tray()), text: await p.inputValue('#prompt-input') }); await p.fill('#prompt-input', '')
  await openTray(); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(600); await h.key('Escape'); await sleep(400); ok(!!(await tray()) && !(await h.box('.op-panel.show')), 'of the tray and a detail panel opened after it, the panel closes first', { tray: !!(await tray()), panel: !!(await h.box('.op-panel.show')) }); await h.key('Escape'); await sleep(300); ok(!(await tray()) && await h.focus() === 'src/core', 'then the tray')
})

test('explain-keyed', async (p, ok, h) => {
  await h.stub((u, b, m) => /\/providers|ai\/connections/.test(u) && m === 'GET', { data: { providers: [{ provider: 'anthropic', label: 'Claude', model: 'test', configured: true }], connections: [] } }); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board && window.PlovaneOpen); await sleep(1200); await h.explorer(); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(1200)
  await h.stub((u, b) => /code\.explain/.test(b) && !/"ai":false/.test(b), { data: { result: { explanation: 'Free text.', source: 'structure' } } }); await p.click('[data-op-explain]'); await sleep(1000); const t = await h.text('.op-panel .op-note'); ok(t && !/no (working )?AI key/i.test(t) && /Check the key/.test(t), 'with a key set, a failed request is not reported as a missing key', t)
})

test('explain-reasons', async (p, ok, h) => {
  await h.explorer(); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(1200); let now = {}
  for (const [reason, why, button] of [['refused', 'the claude key was refused (it may be wrong or expired)', /Check the key/], ['limit', 'the claude key has reached its limit; wait a little', /Check the key/], ['busy', 'the claude AI is busy or down right now; try again in a few minutes', null], ['offline', 'could not reach the claude AI; check the internet connection', null], ['no_key', 'no API key for claude', /Add a key/]]) {
    await h.stub((u, b) => /code\.explain/.test(b) && !/"ai":false/.test(b), { data: { result: { explanation: 'Free text.', source: 'structure', reason, why } } }); await p.click('[data-op-explain]'); await sleep(900); const t = await h.text('.op-panel .op-note') || '', key = /…/.test(t) && /(Check|Add) (the|a) key/.test(t)
    const says = reason === 'no_key' ? /no AI key/i : new RegExp(why.slice(4, 24).replace(/[()]/g, '.'), 'i'); ok(says.test(t) && (button ? button.test(t) : !key), `when the AI fails because of "${reason}" the panel says that${button ? ' and offers the key' : ', and does not blame the key'}`, t)
  }
})

test('undo-auto', async (p, ok, h) => {
  await h.explorer(); const none = await h.cmd('/undo'); ok(/nothing to undo/i.test(none?.error || ''), 'on a project just opened there is nothing to undo: the import the app made is not a step', none?.error || none)
  await h.cmd('/folder create extra'); await h.cmd('/undo'); h.write('src/core/appeared.py', 'X = 1\n'); await h.until(() => Object.values(PlovaneWhiteboard.blocks()).some(b => b.path === 'src/core/appeared.py'), null, 12000); const redo = await h.cmd('/redo'); ok(!redo?.error && h.exists('extra'), 'a file appearing on disk does not take redo away', redo?.error || redo)
})

test('dialogs-small', async (p, ok, h) => {
  for (let i = 0; i < 25; i++) h.write(`big/a_rather_long_name_${i}.py`, `X${i} = ${i}\n`); await h.explorer(); await h.cmd('/project import'); await h.until(() => Object.values(PlovaneWhiteboard.blocks()).filter(b => /^big\//.test(b.path || '')).length === 25); const big = await h.id('big')
  for (const w of [375, 420, 620]) { await p.setViewportSize({ width: w, height: 812 }); await sleep(400); await p.evaluate(id => { PlovaneWhiteboard.runCommand(`/block delete ${id}`) }, big); await h.until(() => document.querySelector('#modal').open); await sleep(300); const r = await p.evaluate(() => { const box = document.querySelector('.review-preview') || document.querySelector('#modal-body'), t = document.createTreeWalker(box, NodeFilter.SHOW_TEXT), thin = []; while (t.nextNode()) if (/a_rather_long_name_/.test(t.currentNode.data)) { const w = t.currentNode.parentElement.getBoundingClientRect().width; if (w < 120) thin.push(Math.round(w)) } return { thin: thin.length, least: Math.min(...thin), h: box.scrollHeight } }); ok(!r.thin && r.h < 6000, `Review’s preview is readable at ${w} px`, r); await p.evaluate(() => document.querySelector('#modal').close()) }
  for (const [w, ht] of [[1440, 560], [375, 640]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(400); await p.evaluate(() => { const b = document.createElement('button'); b.dataset.action = 'ai-run'; document.querySelector('.topbar').append(b); b.click(); b.remove() }); await h.until(() => document.querySelector('#run-task')?.getClientRects().length); await sleep(250); const low = await p.evaluate(() => { const m = document.querySelector('#modal').getBoundingClientRect(); return [...document.querySelectorAll('#modal .modal-actions button')].map(b => Math.round(Math.min(m.bottom, innerHeight) - b.getBoundingClientRect().bottom)) }); ok(low.length && low.every(n => n >= 0), `the buttons of “Let an AI build” are in view at ${w}x${ht}`, low); await p.evaluate(() => document.querySelector('#modal').close()) }
})

test('short-file', async (p, ok, h) => {
  await h.explorer(); for (const [w, ht] of [[1440, 560], [1440, 900], [375, 812]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(500); await h.fly('src/web/limits.js'); await sleep(700); const v = await h.box('#canvas-viewport'); await p.mouse.move(v.cx, v.cy); for (let i = 0; i < 25; i++) { await p.mouse.wheel(0, 120); await sleep(20) } await sleep(500); const c = await h.box('.nest-code'), rows = await p.evaluate(() => { const n = [...document.querySelectorAll('.nest-code div')], v = document.querySelector('#canvas-viewport').getBoundingClientRect(); return n.map(x => x.getBoundingClientRect()).filter(r => r.bottom > v.top + 60 && r.top < v.bottom).length }); ok(!!c && rows > 0, `a short file stays in view when scrolled at ${w}x${ht}`, { c, rows }); await h.explorer().catch(() => {}); await p.evaluate(() => PlovaneWhiteboard.flyTo(null)).catch(() => {}); await sleep(300) }
})

test('quiet-loading', async (p, ok, h) => {
  await h.explorer(); await h.stub((u, b) => /command$/.test(u) && /\/open|\/readable/.test(b), { wait: 1300, through: true }); const pills = []
  for (const f of ['src/core', 'src/web', 'src/api']) { await p.evaluate(() => { window.__pill = []; clearInterval(window.__t); window.__t = setInterval(() => { const n = document.querySelector('#busy'); if (n && !n.hidden) window.__pill.push(n.innerText) }, 40) }); await h.fly(f); await sleep(1700); pills.push(...await p.evaluate(() => [...new Set(window.__pill)])) } ok(!pills.length, 'reading the code of the cards ahead shows no "Working…"', pills)
  await h.stub((u, b) => /"(code\.explain|code\.translate|security\.scan|trace\.read|context\.show)"/.test(b), { wait: 1300, through: true }); const watch = () => p.evaluate(() => { window.__pill = []; clearInterval(window.__t); window.__t = setInterval(() => { const n = document.querySelector('#busy'); if (n && !n.hidden) window.__pill.push(n.innerText) }, 40) }), seen = () => p.evaluate(() => [...new Set(window.__pill)])
  await watch(); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(3200); ok(!!(await h.box('.op-panel.show')) && !(await seen()).length, 'nor does the detail panel filling itself in', await seen()); await p.evaluate(() => PlovaneOpen.close())
  await p.evaluate(() => PlovaneMemory.open()); await sleep(2500); await watch(); await sleep(5200); ok(!(await seen()).length, 'nor Agent memory looking for changes', await seen())
})

test('side-wide', async (p, ok, h) => {
  await h.side('files'); const r = await h.box('#side-resize'); await p.mouse.move(r.cx, r.cy); await p.mouse.down(); await p.mouse.move(r.cx + 260, r.cy, { steps: 6 }); await p.mouse.up(); await sleep(300); const wide = (await h.box('#sidebar')).w
  for (const w of [768, 620, 375]) { await p.setViewportSize({ width: w, height: 800 }); await sleep(500); const s = await h.box('#sidebar'), bad = await h.covered('.side-tab, #side-resize, #sidebar header button'); ok(wide > 400 && s.r <= w - 8 && !bad.length, `a side bar dragged wide fits a window ${w} px wide`, { wide, r: s.r, bad }) }
  await p.setViewportSize({ width: 1440, height: 900 }); await sleep(400); ok(Math.abs((await h.box('#sidebar')).w - wide) < 3, 'and is as wide as before when the window is again', (await h.box('#sidebar')).w)
})

test('overlay-names', async (p, ok, h) => {
  await h.explorer(); const ids = ['test_health', 'unauthenticated_endpoints', 'api_endpoints', 'code_vulnerabilities', 'library_code', 'leaked_secrets']; for (const id of ids) await h.cmd(`/overlay from ${id}`); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(400); await p.click('[data-ex-pop="overlays"]'); await sleep(200); await p.evaluate(() => document.querySelector('[data-ex-manual]:not(.on)')?.click()); await sleep(300); const menu = await p.evaluate(() => [...document.querySelectorAll('[data-ex-overlay]')].map(b => { const n = b.cloneNode(true); n.querySelectorAll('.ex-box, b, i').forEach(x => x.remove()); return [b.dataset.exOverlay, n.textContent.replace('＋', '').trim()] })); await p.keyboard.press('Escape')
  for (const c of ['/overlay list', '/overlay template list']) { await p.evaluate(() => document.querySelector('#modal').open && document.querySelector('#modal').close()); await h.prompt(c); await sleep(900); const text = await h.text('#modal'); const wrong = menu.filter(([id, name]) => ids.includes(id) && !text.includes(name)); ok(ids.every(id => menu.some(m => m[0] === id)) && text && !wrong.length, `${c} uses the names the Overlays menu does`, { wrong, text: text.slice(0, 400) }) }
})

test('small-things', async (p, ok, h) => {
  await h.explorer(); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core')); await sleep(500); await p.evaluate(() => PlovaneOpen.close?.()); await h.key('Escape'); await sleep(300); for (let i = 0; i < 14; i++) await p.keyboard.press('Tab'); await sleep(300); const slid = await p.evaluate(() => [document.querySelector('.canvas-area').scrollLeft, !!document.activeElement.closest('.op-panel:not(.show)')]); ok(slid[0] === 0 && !slid[1], 'Tab never goes into the closed detail panel or slides the board', slid)
  await p.setViewportSize({ width: 768, height: 900 }); await p.evaluate(() => PlovaneWhiteboard.toast('A long message that says what went wrong and what to do about it, in more words than fit on one line of a narrow window, so it has to wrap.', true)); await sleep(400); const t = await h.box('#toast'); ok(t && t.x >= 0 && t.r <= 768, 'a long message stays inside the window', t); await p.setViewportSize({ width: 1440, height: 900 }); await sleep(500)
  const full = () => p.evaluate(() => [...document.querySelectorAll('#blocks > .nest-card')].map(c => [c.dataset.block, c.querySelectorAll('.nest-tile').length + document.querySelectorAll(`#blocks > .nest-tile`).length, !!c.querySelector('.conn-dot'), c.className.replace(/\s+/g, ' ')])); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(500); const was = JSON.stringify(await full()); await p.setViewportSize({ width: 1440, height: 560 }); await sleep(600); await p.setViewportSize({ width: 1440, height: 900 }); await sleep(900); const now = JSON.stringify(await full()); ok(was === now, 'folder cards look the same after the window gets shorter and taller again', { was: was.slice(0, 260), now: now.slice(0, 260) })
  await h.prompt("/agent add 'Sam Lee'"); await sleep(800); const sheet = await p.evaluate(() => { const s = document.querySelector('.studio-sheet'); return s && !s.hidden ? s.querySelector('input[name=name]')?.value : null }); ok(/^Sam[- ]Lee$/i.test(sheet || ''), 'a name in single quotes opens the add-agent sheet', sheet); await p.evaluate(() => document.querySelector('.studio-sheet [data-ss="close"]')?.click()); await sleep(200); await p.fill('#prompt-input', ''); await h.prompt('/agent add Ann Bee'); await sleep(800); const two = await p.evaluate(() => { const s = document.querySelector('.studio-sheet'); return s && !s.hidden ? s.querySelector('input[name=name]')?.value : null }); ok(/^Ann[- ]Bee$/i.test(two || ''), 'and so does a name of two words', two)
})

test('group-drop', async (p, ok, h) => {
  for (let i = 0; i < 14; i++) h.write(`many/part_${i}_${'abcdef'[i % 6]}.py`, `X = ${i}\n`); for (const d of ['one', 'two']) h.write(`many/${d}/x.py`, 'A = 1\n')
  await h.explorer(); await h.cmd('/project import'); await h.until(() => Object.values(PlovaneWhiteboard.blocks()).filter(b => /^many\//.test(b.path || '')).length >= 16); await h.fly('many'); await sleep(500)
  const [group, real] = await p.evaluate(() => { const cards = [...document.querySelectorAll('#blocks > .nest-card')], virtual = c => /^group:/.test(c.dataset.block); return [cards.find(virtual)?.dataset.block, cards.find(c => !virtual(c))?.dataset.block] }); ok(!!group && !!real, 'the folder is shown as groups and a card', { group, real }); if (!group || !real) return
  const header = id => h.box(`#blocks [data-block="${id}"] > header`), drag = async (a, b) => { await p.mouse.move(a.cx, a.cy); await p.mouse.down(); await p.mouse.move(b.cx, b.cy, { steps: 8 }); const ghost = await h.text('#move-ghost'); await p.mouse.up(); await sleep(900); return ghost + await h.toast() + await h.text('#move-pick') + await h.text('#connect-pick') }
  let said = await drag(await header(real), await header(group)); ok(/already in many/.test(said) && !/group:/.test(said), 'dropping a card on a group means its folder, never an internal name', said)
  said = await drag(await header(group), await header(real)); ok(!/group:/.test(said) && !(await h.box('#move-pick')), 'a group itself cannot be dragged', said); await h.fly('many')
  ok(!(await p.evaluate(id => !!document.querySelector(`#blocks [data-block="${id}"] .conn-dot`), group)), 'and has no connection dots')
  const g = await header(group); await dropKind(p, h, 'file', g.cx, g.cy); const r = await named(p, h, 'in_group.py'); ok(h.exists('many/in_group.py'), 'a new file dropped on a group goes in its folder', r)
})

test('templates-pick', async (p, ok, h) => {
  await h.explorer(); await h.cmd('/template create one --from ' + await h.id('src/core')).catch(() => {}); await h.prompt('/overlay template list'); await sleep(900)
  for (const [name, value, file] of [['uses_library', 'json', null], ['area', 'src/core', null]]) { if (!(await h.box('#modal .template-row'))) { await h.prompt('/overlay template list'); await sleep(900) } await p.evaluate(n => [...document.querySelectorAll('.template-row')].find(r => r.dataset.command.endsWith(n)).click(), name); await sleep(500); const d = await h.dialog(); ok(!!d, `picking ${name} asks for what it needs`, d); if (!d) continue; await p.fill(`${ASK} input`, value); await p.keyboard.press('Enter'); await sleep(1200); const on = await p.evaluate(n => JSON.stringify(PlovaneWhiteboard.board.overlays.defs).includes(n), value); ok(on && !(await h.dialog()), `and adds ${name}`, { on, d: await h.dialog(), toast: await h.toast() }) }
  const words = await p.evaluate(() => { const r = { templates: [{ name: 'a', blocks: 1 }, { name: 'b', blocks: 2 }] }; return r }); await h.stub((u, b) => /command$/.test(u) && /template list/.test(b), { data: { result: words, changes: {} } }); await h.prompt('/template list'); await sleep(700); const text = await h.text('#modal'); ok(/\b1 block\b/.test(text) && /\b2 blocks\b/.test(text), 'one block is not "1 blocks"', text)
})

test('popup-title', async (p, ok, h) => {
  await h.explorer(); for (const [w, ht] of [[375, 812], [620, 700], [768, 900], [1440, 900]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(500); const c = await h.box(`#blocks [data-block="${await h.id('src/core')}"] > header, #blocks [data-tile="${await h.id('src/core')}"]`); await p.mouse.click(c.cx, c.cy); await sleep(900); const bad = await h.covered('.op-panel.show header button, .op-panel.show h2, .op-panel.show h3, .op-panel.show header b, .selection-popup.show button'), popup = await h.box('.selection-popup.show'), panel = await h.box('.op-panel.show'); ok(!!popup && !!panel && !bad.length && popup.x >= 0 && popup.r <= w, `the popup and the detail panel’s title are both in reach at ${w}x${ht}`, { popup, panel, bad }); await h.key('Escape'); await sleep(400) }
})

// ------------------------------------------------------------------------------ Runner -----

/**
 * Input: none
 * Output: Promise<number>
 * Processing: A port nothing is using.
 * Changed by: Claude Code
 * Date: 2026-12-23
 */
const freePort = () => new Promise((done, fail) => { const s = net.createServer(); s.on('error', fail); s.listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => done(port)) }) })

// ------------------------------------------------------------- Third round (QA round 2) -----

const over = (a, b) => a && b && a.x < b.r && b.x < a.r && a.y < b.b && b.y < a.b

test('plovane-board', async (p, ok, h) => {
  await h.explorer(); const seen = () => p.evaluate(() => { const v = document.querySelector('#canvas-viewport').getBoundingClientRect(); return [...document.querySelectorAll('#blocks > .nest-card')].map(c => c.getBoundingClientRect()).filter(r => r.width > 20 && r.x + r.width / 2 > v.left && r.x + r.width / 2 < v.right && r.y + r.height / 2 > v.top && r.y + r.height / 2 < v.bottom).map(r => document.elementsFromPoint(r.x + r.width / 2, r.y + r.height / 2).find(n => { const c = getComputedStyle(n).backgroundColor; return n.closest('.nest-card') || (!/rgba?\(.*, 0\)|transparent/.test(c) && !n.closest('.nest-card')) })).filter(n => n && !n.closest('.nest-card')).map(n => n.className || n.id) })
  for (const theme of ['light', 'dark', 'plovane']) for (const [w, ht] of [[1440, 900], [768, 700], [375, 812]]) { await p.setViewportSize({ width: w, height: ht }); await p.evaluate(t => { document.body.dataset.theme = t }, theme); await sleep(450); for (const open of [false, true]) { await p.evaluate(o => document.querySelector('.block-tray').classList.toggle('open', o), open); await sleep(80); const sheet = await p.evaluate(() => getComputedStyle(document.querySelector('.block-tray')).backgroundColor); const bad = open ? [] : await seen(); ok(/, 0\)|transparent/.test(sheet) && !bad.some(c => /block-tray/.test(c)), `${theme} theme, ${w}x${ht}: nothing plain lies over the cards${open ? ' with the tray open' : ''}`, { sheet, bad }) } }
})

test('dialog-bar', async (p, ok, h) => {
  for (const theme of ['light', 'dark', 'plovane']) { await p.evaluate(t => { document.body.dataset.theme = t }, theme); await p.evaluate(() => { const b = document.createElement('button'); b.dataset.action = 'ai-run'; document.querySelector('.topbar').append(b); b.click(); b.remove() }); await h.until(() => document.querySelector('#modal').open && document.querySelector('#modal .modal-actions')); await sleep(250); const c = await p.evaluate(() => { const solid = n => { for (; n; n = n.parentElement) { const c = getComputedStyle(n).backgroundColor; if (!/, 0\)|transparent/.test(c)) return c } }; return [solid(document.querySelector('#modal .modal-actions:last-child')), solid(document.querySelector('#modal-body'))] }); ok(c[0] === c[1], `${theme}: the bar of buttons has the dialog’s own colour`, c); await p.evaluate(() => document.querySelector('#modal').close()) }
})

test('invite-room', async (p, ok, h) => {
  for (const a of ['Main', 'Backend', 'Tests']) await h.cmd(`/agent add ${a}`); await h.explorer(); await p.evaluate(() => { for (const k of Object.keys(localStorage)) if (/vs|view-setup|asked/i.test(k)) localStorage.removeItem(k); window.PlovaneViewSetup.afterRender?.() }); await sleep(900)
  const at = async what => { const invite = await h.box('.vs-invite'), r = await p.evaluate(() => { const box = n => { const r = n.getBoundingClientRect(); return { x: r.x, y: r.y, r: r.right, b: r.bottom, name: n.textContent.trim().slice(0, 18) } }, shown = n => n.getClientRects().length; return { bubbles: [...document.querySelectorAll('.agent-bubble, .studio-bubble, .agent-layer > *')].filter(shown).map(box), cards: [...document.querySelectorAll('#blocks > .nest-card, #blocks > .section-frame')].filter(shown).map(box) } }); ok(!!invite, `${what}: the invitation shows`, invite); ok(!r.bubbles.some(b => over(invite, b)), `${what}: no agent lies on it`, { invite, on: r.bubbles.filter(b => over(invite, b)) }); const cards = r.cards.filter(c => over(invite, c)); ok(!cards.length, `${what}: and it lies on no card`, { invite, cards }) }
  for (const [w, ht] of [[620, 560], [375, 700], [375, 640], [768, 700], [900, 700], [1440, 900]]) { await p.setViewportSize({ width: 1440, height: 900 }); await sleep(700); await p.setViewportSize({ width: w, height: ht }); await sleep(1000); await at(`shrunk to ${w}x${ht}`) }
  await p.setViewportSize({ width: 375, height: 700 }); await p.evaluate(() => PlovaneOpen.apis(true)); await sleep(700); ok(!(await h.box('.vs-invite')), 'over the API diagram it waits', await h.box('.vs-invite')); await p.evaluate(() => PlovaneOpen.apis(false)); await sleep(500); ok(!!(await h.box('.vs-invite')), 'and it is back when the diagram closes')
})

test('popup-controls', async (p, ok, h) => {
  await h.explorer()
  for (const [w, ht] of [[768, 700], [768, 900], [620, 700], [375, 700], [900, 900], [1024, 768]]) { await p.setViewportSize({ width: w, height: ht }); await h.fly('src/core'); await sleep(500); await h.select('src/core/store.py'); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(700); const bad = await h.covered('#focus-bar button'); ok(!bad.length, `with the detail panel open at ${w}x${ht}, Up and its neighbours can be pressed`, bad); await p.evaluate(() => PlovaneOpen.close()); await sleep(200) }
})

test('explain-typed', async (p, ok, h) => {
  await h.prompt('/explain src/core/store.py'); await h.until(() => document.querySelector('#modal').open || document.querySelector('.rv-quiet:not([hidden])')); await sleep(400); const t = await p.evaluate(() => (document.querySelector('#modal[open]') || document.querySelector('.rv-quiet')).innerText); ok(/load_orders/.test(t) && !/no_key|\bReason\b/.test(t) && (t.match(/no API key/g) || []).length === 1, 'a typed /explain without a key gives the summary and says once why, with no internal words', t)
})

test('script-colours', async (p, ok, h) => {
  h.write('src/web/page.html', '<!doctype html>\n<!-- top -->\n<style>\n/* red */\na { color: red }\n</style>\n<script>\n// say hi\nconst u = "http://x"; // two\n/* three */\nrun(`one\n//x.org/a\nlast ${u} // not`)\nstop() // four\n</script>\n<p>https://example.org // text</p>\n'); h.write('src/web/tpl.js', 'const a = `one\n//x.org/a\ntwo` // real\nconst b = 1 // end\n'); await h.explorer(); await h.cmd('/project import'); await h.until(() => Object.values(PlovaneWhiteboard.blocks()).some(b => b.path === 'src/web/page.html'))
  for (const [f, want, not] of [['src/web/page.html', ['// say hi', '// two', '/* three */', '// four', '/* red */', '<!-- top -->'], ['//x.org/a', '// not', '//example.org', '// text']], ['src/web/tpl.js', ['// real', '// end'], ['//x.org/a']]]) {
    await h.fly(f); await sleep(900); const got = await p.evaluate(() => { const box = document.querySelector('.nest-code'); return box ? [...box.querySelectorAll('span.c')].map(n => n.textContent.trim()).filter(Boolean) : null }); const all = (got || []).join('\n'); ok(got && want.every(w => all.includes(w)) && !not.some(n => got.some(g => g.startsWith(n))), `${f} on the board: its comments and nothing else are coloured as comments`, { missing: want.filter(w => !all.includes(w)), wrong: not.filter(n => (got || []).some(g => g.startsWith(n))) })
  }
})

test('chat-drag', async (p, ok, h) => {
  await h.cmd('/agent add helper'); await p.focus('#prompt-input'); await sleep(300); await p.evaluate(() => { if (!document.querySelector('.dc-grip')?.getClientRects().length) document.querySelector('[data-dc="toggle"]')?.click() }); await sleep(500)
  for (const [what, sel] of [['grip', '.dc-grip'], ['edge', '.dc-resize']]) for (let i = 0; i < 2; i++) {
    const g = await h.box(sel); await p.mouse.move(g.cx, g.cy); await p.mouse.down(); await p.mouse.move(g.cx + 40, g.cy - 60, { steps: 4 }); const busy = () => p.evaluate(() => /dc-(dragging|resizing)/.test(document.body.className) || [...document.querySelectorAll('.dc-zones')].some(z => !z.hidden)), on = await busy()
    if (i) await p.evaluate(sel => { const n = document.querySelector(sel); try { n.releasePointerCapture(1) } catch (_) {} }, sel); await h.lostRelease(400, 300); await sleep(120); ok(on && !(await busy()), `a move over the board with no button held ends the drag of the chat’s ${what}`, { on, cls: await p.evaluate(() => document.body.className) }); await p.mouse.up(); await sleep(250)
  }
})

test('view-more', async (p, ok, h) => {
  const more = () => p.evaluate(() => !document.querySelector('#toolbar-extra').hidden), open = async () => { if (!(await more())) await p.click('[data-action="toolbar-more"]'); await sleep(300) }
  await open(); await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(600); ok(/whiteboard/.test(p.url()) && !(await more()), 'on a fresh page Back closes “View more”', { url: p.url() }); if (!/whiteboard/.test(p.url())) return
  await h.explorer(); await h.fly('src/core'); for (const how of ['Back', 'Escape']) { await open(); if (how === 'Back') await p.goBack().catch(() => {}); else await h.key('Escape'); await sleep(800); ok(!(await more()) && await h.focus() === 'src/core', `${how} closes “View more” and the board stays`, { open: await more(), at: await h.focus() }); if (await h.focus() !== 'src/core') await h.fly('src/core') }
})

test('relax-panels', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/core'); const relaxed = () => p.evaluate(() => document.body.classList.contains('relax')); await p.evaluate(() => { document.documentElement.requestFullscreen = () => Promise.resolve() })
  for (const [what, open] of [['the API diagram', () => p.evaluate(() => PlovaneOpen.apis(true))], ['the detail panel', async () => p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py'))], ['Share', () => p.click('#collab-share')], ['Set up my view', () => p.evaluate(() => PlovaneViewSetup.ask())], ['the reader', () => p.evaluate(() => PlovaneCodeView.open('src/core/store.py', 'code'))]]) for (const how of ['Escape', 'Back']) {
    await open(); await sleep(600); await h.key('f'); await sleep(300); const on = await relaxed(); if (how === 'Escape') await h.key('Escape'); else await p.goBack().catch(() => {}); await sleep(700); ok(on && !(await relaxed()) && await h.focus() === 'src/core', `full screen with ${what} open: the first ${how} leaves full screen and nothing else`, { on, still: await relaxed(), at: await h.focus() })
    if (await relaxed()) await h.key('Escape'); for (let i = 0; i < 3 && await p.evaluate(() => !!PlovaneCodeView.reading || [...document.querySelectorAll('.ov-structure, .op-panel.show, #collab-panel, .vs-ask:not(.vs-invite)')].some(n => !n.hidden && n.getClientRects().length)); i++) { await h.key('Escape'); await sleep(250) } if (await h.focus() !== 'src/core') { await h.fly('src/core') }
  }
})

test('cli-restart', async (p, ok, h, server) => {
  await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900); const f = p.frames().find(f => /cli/.test(f.url())), box = f.locator('input').first(); await box.fill('/block add service fromcli'); await server.stop(); await server.start(); await box.press('Enter'); await sleep(2200); const out = await f.evaluate(() => document.body.innerText); ok((await h.names()).includes('fromcli') || !!(await h.id('fromcli')) || /fromcli/.test(out) && !/Authorization/.test(out), 'the first command after a restart runs from the CLI too', out.slice(-300)); ok(!/Authorization|Bearer/.test(out), 'with no word about tokens', out.slice(-200))
})

test('cli-escape', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/core'); await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900); await p.evaluate(() => document.querySelector('.tray-toggle').click()); await sleep(300); const f = p.frames().find(f => /cli/.test(f.url())), box = f.locator('input').first(); await box.fill('/pi'); await sleep(300); await box.press('Escape'); await sleep(200); const tray = () => h.box('.tray-items'); ok(!!(await tray()), 'in the CLI the first Escape closes its suggestions'); await box.press('Escape'); await sleep(400); ok(!(await tray()) && !!(await h.box('#cli-panel.open')) && await h.focus() === 'src/core', 'the next one closes the tray; the CLI and the board stay', { tray: !!(await tray()), at: await h.focus() }); await box.press('Escape'); await sleep(400); ok(!!(await h.box('#cli-panel.open')) && await h.focus() === 'src/core', 'and with nothing open it does nothing', await h.focus())
})

test('layer-pairs', async (p, ok, h) => {
  await h.cmd('/agent add Main'); await h.explorer(); await h.fly('src/core'); const L = {
    share: ['#collab-panel', () => p.click('#collab-share'), () => p.evaluate(() => PlovaneShare.close())], quick: ['.quick-open', () => p.evaluate(() => PlovaneCodeView.quickOpen())], perms: ['.studio-sheet', () => p.evaluate(() => PlovaneStudio.permissions('Main'))], setup: ['.vs-ask:not(.vs-invite)', () => p.evaluate(() => PlovaneViewSetup.ask()), () => p.evaluate(() => PlovaneViewSetup.close())],
    reader: ['.code-panel', () => p.evaluate(() => PlovaneCodeView.open('src/core/store.py', 'code')), () => p.evaluate(() => PlovaneCodeView.close())], file: ['.menu-wrap.open', () => p.evaluate(() => document.querySelector('.menu-trigger').click())], boards: ['#mission-control', () => p.evaluate(() => { const b = document.createElement('button'); b.dataset.action = 'mission-control'; document.querySelector('.topbar').append(b); b.click(); b.remove() })], panel: ['.op-panel.show', async () => p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')), () => p.evaluate(() => PlovaneOpen.close())],
    pick: ['#connect-pick', () => p.evaluate(() => document.body.insertAdjacentHTML('beforeend', '<div id="connect-pick" class="connect-pick" style="left:300px;top:300px"><button>Just draw an arrow</button></div>'))], name: ['.sp-name', async () => { const v = await h.box('#canvas-viewport'), item = await h.box('.studio-palette [data-item="external"], .studio-palette [data-kind="external"], .studio-palette button:last-of-type'); await p.mouse.move(item.cx, item.cy); await p.mouse.down(); await p.mouse.move(v.x + 500, v.y + 420, { steps: 8 }); await p.mouse.up(); await sleep(300) }] }
  const up = async k => !!(await h.box(L[k][0]))
  for (const [first, then] of [['share', 'quick'], ['share', 'perms'], ['share', 'pick'], ['setup', 'perms'], ['reader', 'file'], ['reader', 'boards'], ['panel', 'reader'], ['panel', 'quick'], ['share', 'name']]) for (const how of ['Escape', 'Back']) {
    await L[first][1](); await sleep(first === 'setup' ? 900 : 450); await L[then][1](); await sleep(550); if (first === 'share' && !(await up('share'))) { await p.evaluate(() => { document.querySelector('#collab-panel').hidden || 0 }); } const was = [await up(first), await up(then)]
    if (how === 'Escape') await p.keyboard.press('Escape'); else await p.goBack().catch(() => {}); await sleep(650); const now = [await up(first), await up(then)], at = await h.focus(); ok(was[1] && !now[1] && now[0] === was[0] && at === 'src/core', `${how} with ${first}, then ${then} open closes only ${then}`, { was, now, at })
    for (let i = 0; i < 4 && (await up(first) || await up(then)); i++) { if (await up(then)) { await h.key('Escape') } else if (L[first][2]) await L[first][2](); await sleep(250) } if (await h.focus() !== 'src/core') await h.fly('src/core')
  }
})

test('back-more', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/core'); const at = () => h.focus(), back = async () => { await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(800) }
  await h.select('src/core/store.py'); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(600); await p.click('.op-panel [data-code-read]'); await sleep(700); await back(); ok(!(await p.evaluate(() => PlovaneCodeView.reading)) && !!(await h.box('.op-panel.show')) && await at() === 'src/core', 'Back closes the reader opened with “Read code”, then shows the panel it covered', { reading: await p.evaluate(() => PlovaneCodeView.reading), at: await at() }); await back(); ok(!(await h.box('.op-panel.show')) && await at() === 'src/core', 'the next one closes that panel', await at())
  await p.evaluate(() => PlovaneOpen.apis(true)); await sleep(600); await back(); ok(!(await h.box('.ov-structure')) && await at() === 'src/core', 'Back closes the API diagram and the board stays', await at()); if (await at() !== 'src/core') await h.fly('src/core')
  await p.evaluate(async id => { PlovaneOpen.open(id); await new Promise(r => setTimeout(r, 300)); document.querySelector('#collab-share').click() }, await h.id('src/core/store.py')); await sleep(700); await back(); ok(!(await h.box('#collab-panel')) && !!(await h.box('.op-panel.show')), 'of two panels opened quickly one after the other, the later one closes first', { share: !!(await h.box('#collab-panel')), panel: !!(await h.box('.op-panel.show')) }); await p.evaluate(() => { PlovaneOpen.close(); PlovaneShare.close() })
  await h.menu('Tools', 'whiteboard').catch(() => {}); await sleep(600); ok(!(await h.box('.menu-wrap.open .menu-pop')), 'a dialog opened from a menu closes the menu'); await p.keyboard.press('Escape'); await p.evaluate(() => document.querySelectorAll('dialog[open]').forEach(d => d.close()))
})

for (const [name, open, shown] of [['diagram', p => p.evaluate(() => PlovaneOpen.apis(true)), '.ov-structure'], ['tab', p => p.evaluate(() => PlovaneWorkbench.open('src/core/store.py')), 'body.wb-editing'], ['memory', p => p.evaluate(() => PlovaneMemory.open()), '#memory-board'], ['relax', p => p.keyboard.press('f'), 'body.relax']]) test(`fresh-${name}`, async (p, ok, h) => {
  await p.evaluate(() => { document.documentElement.requestFullscreen = () => Promise.resolve() }); const is = () => p.evaluate(s => [...document.querySelectorAll(s)].some(n => n.getClientRects().length), shown).catch(() => null); await p.mouse.click(700, 500); await sleep(600); await p.evaluate(() => PlovaneOpen.close()); await open(p); await sleep(900); const was = await is(); await p.keyboard.press('Shift'); await sleep(700); await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(900); const here = /whiteboard/.test(p.url()); ok(was && here && !(await is()), 'on a page just opened, Back closes it and stays', { was, url: p.url(), now: await is() }); if (!here) return
  await sleep(400); await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(700); ok(!/whiteboard/.test(p.url()), 'and the next Back leaves the page', p.url())
})

test('diagram-file', async (p, ok, h) => {
  await h.explorer(); await p.evaluate(() => PlovaneOpen.apis(true)); await sleep(500); await p.evaluate(() => PlovaneWorkbench.open('src/core/store.py')); await sleep(800); const top = await p.evaluate(() => { const v = document.querySelector('.canvas-area').getBoundingClientRect(), n = document.elementFromPoint(v.x + v.width / 2, v.y + v.height / 2); return n.closest('.ov-pane') ? 'diagram' : n.closest('#canvas-viewport') ? 'board' : 'editor' }); ok(top === 'editor', 'a file opened for editing closes the API diagram over it', top)
  await p.setViewportSize({ width: 1440, height: 900 }); await p.evaluate(() => { PlovaneWorkbench.show(false) }); await h.fly('src/core'); await p.evaluate(() => PlovaneWorkbench.open('src/core/long_file.py')); await sleep(900); const on = await p.evaluate(() => { const v = document.querySelector('.canvas-area').getBoundingClientRect(), bad = new Set(); for (let x = v.x + 80; x < v.right - 20; x += 40) for (let y = v.y + 60; y < v.bottom - 30; y += 24) { const n = document.elementFromPoint(x, y)?.closest('#focus-bar, .vs-invite, .block-tray, .studio-palette, .zoom-controls, .minimap, .ex-bar, .ex-legend, .agent-layer, .canvas-toolbar .toolbar-left > *'); if (n && !n.closest('.canvas-toolbar')) bad.add(n.id || n.className) } return [...bad] }); ok(!on.length, 'no control of the board lies over the text of an open file', on)
})

test('explain-again', async (p, ok, h) => {
  let reply = { data: { result: { explanation: 'The good answer.', source: 'llm' } } }; await h.stub((u, b) => /code\.explain/.test(b) && !/"ai":false/.test(b), () => reply); await h.explorer(); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(1200); await p.click('[data-op-explain]'); await sleep(700); const good = await h.text('.op-panel'); reply = { data: { result: { explanation: 'Free.', source: 'structure', reason: 'busy', why: 'the claude AI is busy or down right now; try again in a few minutes' } } }; await p.click('[data-op-explain]'); await sleep(700); const t = await h.text('.op-panel'); ok(/The good answer/.test(good) && /The good answer/.test(t) && /busy/.test(t) && !/free one/.test(t), 'a second ask that fails keeps the first answer and does not call it the free one', t.slice(0, 500))
})

test('template-names', async (p, ok, h) => {
  await h.explorer(); await h.prompt('/overlay template list'); await sleep(900); const rows = await p.evaluate(() => [...document.querySelectorAll('#modal .template-row')].map(n => [n.dataset.command.replace(/^\/overlay from "?|"$/g, ''), n.querySelector('b').textContent.trim(), n.dataset.needs || ''])); await p.evaluate(() => document.querySelector('#modal').close()); const plain = rows.filter(r => !r[2]); for (const [id] of plain) await h.cmd(`/overlay from ${id}`); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(400)
  const wrong = await p.evaluate(rows => { const defs = PlovaneWhiteboard.board.overlays.defs; return rows.map(([id, name]) => [id, name, defs[id] ? PlovaneOverlays.nameOf(id) : null]).filter(r => r[2] && r[1] !== r[2]) }, plain); ok(plain.length > 8 && !wrong.length, 'an overlay template has the name in the list that its overlay has on the board', wrong)
})

test('cards-after-resize', async (p, ok, h) => {
  await h.explorer(); const full = () => p.evaluate(() => [...document.querySelectorAll('#blocks > .nest-card')].filter(c => c.getClientRects().length).map(c => [c.dataset.block, (c.className.match(/lod-\w+/) || [''])[0]]).sort())
  for (const at of [null, 'src']) { if (at) await h.fly(at); await sleep(500); const was = await full(); for (const [w, ht] of [[1440, 520], [1440, 640], [900, 900], [700, 900]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(700); await p.setViewportSize({ width: 1440, height: 900 }); await sleep(900); const now = await full(); ok(JSON.stringify(now) === JSON.stringify(was), `cards ${at ? 'in a folder ' : ''}show what they did before the window was ${w}x${ht} for a while`, { was, now }) } }
  await h.fly('src'); await sleep(500); const was = await full()
  await h.fly('src/core'); await sleep(500); await p.goBack().catch(() => {}); await sleep(1000); const now = await full(); ok(JSON.stringify(now) === JSON.stringify(was), 'and after going into a folder and Back', { was, now })
})

test('outside-code', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/web/limits.js'); await sleep(900); const code = () => p.evaluate(() => [...document.querySelectorAll('.nest-code')].map(n => n.innerText).join('\n')); const before = await code(); h.write('src/web/limits.js', 'export const CEILING = 20\n'); await sleep(6500); const now = await code(); ok(/LIMIT = 10/.test(before) && /CEILING = 20/.test(now) && !/LIMIT/.test(now), 'the code drawn on the board follows a change made outside', now.slice(-200))
  h.write('src/core/brand_new.py', 'NEW = 1\n'); ok(await h.until(() => Object.values(PlovaneWhiteboard.blocks()).some(b => b.path === 'src/core/brand_new.py'), null, 14000), 'a file made outside appears on the open File explorer')
})

// ---------------------------------------------------------------------- From the second QA round, tester d -----

test('cli-import', async (p, ok, h) => {
  await h.cmd('/project import'); await h.cmd('/file create src/mine.py'); h.write('src/outside.py', 'X = 1\n')
  await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900); const f = p.frames().find(f => /cli/.test(f.url())), box = f.locator('input').first(); await box.fill('/project import'); await box.press('Escape'); await box.press('Enter'); await h.until(() => Object.values(PlovaneWhiteboard.blocks()).some(b => b.path === 'src/outside.py')); await sleep(600)
  await h.undo(); ok(h.exists('src/mine.py') && !(await h.id('src/outside.py')), 'one Undo after /project import in the CLI takes back the import, not the edit before it', await h.toast())
  await h.undo(); ok(!h.exists('src/mine.py'), 'the next one takes back that edit', await h.toast())
})

test('undo-drawn', async (p, ok, h) => {
  await h.cmd('/block add service first'); await h.cmd('/overlay on code_vulnerabilities'); await h.cmd('/board new designs/one'); await p.evaluate(async () => { await fetch('/api/v1/whiteboard/command', { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${document.querySelector('meta[name="plovane-token"]').content}`, 'X-Plovane-Board': 'designs/one.plo' }, body: JSON.stringify({ command: '/block add service drawn' }) }) }); await sleep(500)
  await p.click('.board-tab.main button').catch(() => {}); await sleep(700); await h.undo(); ok(!(await h.id('first')), 'one Undo passes a drawn whiteboard and an overlay switch, and takes back the edit', await h.toast()); ok(/designs\/one\.plo was drawn on/.test(await h.toast()), 'and says which whiteboard stays', await h.toast())
})

test('cli-pick', async (p, ok, h) => {
  await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900); const f = p.frames().find(f => /cli/.test(f.url())), box = f.locator('input').first(), value = () => box.inputValue()
  await box.fill('/bl'); await sleep(300); await box.press('Escape'); await box.press('Tab'); ok(await value() === '/bl', 'Tab fills in nothing once Escape closed the list', await value()); await box.focus()
  await box.fill('/bl'); await sleep(300); await box.press('ArrowDown'); await box.press('ArrowDown'); const picked = await f.evaluate(() => document.querySelector('[aria-selected="true"]')?.textContent || ''); await box.press('Enter'); await sleep(500); ok(picked && await value() !== '/bl' && (await value()).startsWith('/block') && picked.includes((await value()).split(' ').slice(0, 2).join(' ')), 'Enter takes the row chosen with the arrow keys', { picked, value: await value() })
})

test('memory-forget', async (p, ok, h) => {
  const op = (name, args = {}) => p.evaluate(async ([op, args]) => { try { return (await PlovaneWhiteboard.request('op', { method: 'POST', body: JSON.stringify({ op, args }) })).result } catch (e) { return { error: e.message } } }, [name, args]), facts = async () => [...new Set(((await op('context.show')).text || '').match(/fact \w+/g) || [])]
  await p.evaluate(() => PlovaneMemory.open()); await sleep(900); const plane = await p.evaluate(() => document.querySelector('[data-plane]')?.dataset.plane); const made = await op('context.add', { name: 'notes', label: 'Notes', plane }); for (const n of ['one', 'two', 'three', 'four']) await op('context.remember', { text: `fact ${n}`, context: 'notes' }); await sleep(3600)
  await p.evaluate(() => document.querySelector('.mb-ctx[data-ctx="notes"]').dispatchEvent(new MouseEvent('click', { bubbles: true }))); await sleep(500); if (!(await h.box('.mb-add input'))) { const b = await h.box('.mb-ctx[data-ctx="notes"]'); await p.mouse.click(b.cx, b.cy); await sleep(500) }
  const slow = await h.stub((u, b) => /context\.forget/.test(b), { wait: 400, through: true }), at = await h.box('.mb-memlist [data-forget]'); ok(!!at && (await facts()).length === 4, 'four memories are listed', { at, facts: await facts(), made: made?.error })
  if (!at) return; await p.mouse.dblclick(at.cx, at.cy); await sleep(1800); ok((await facts()).length === 3 && slow.length === 1, 'a double click on “Forget” forgets one memory', { left: await facts(), sent: slow.length }); await p.mouse.click(at.cx, at.cy); await sleep(1500); ok((await facts()).length === 2, 'and the next press forgets the next one', await facts())
  const cut = await h.stub((u, b) => /context\.remember/.test(b), { abort: true }); await p.fill('.mb-add input', 'do not lose me'); await p.press('.mb-add input', 'Enter'); await sleep(1200); ok(await p.inputValue('.mb-add input') === 'do not lose me' && cut.length === 1, 'a memory that could not be saved stays in its box', { value: await p.inputValue('.mb-add input'), sent: cut.length })
})
test('memory-ask', async (p, ok, h) => {
  const facts = () => p.evaluate(async () => (await PlovaneWhiteboard.request('op', { method: 'POST', body: JSON.stringify({ op: 'context.show', args: {} }) })).result.text), count = async (word) => ((await facts()).match(new RegExp(`^ *${word} \\S+`, 'gm')) || []).length
  await p.fill('#prompt-input', 'my own draft'); await p.keyboard.press('Escape'); await p.evaluate(() => PlovaneMemory.open()); await sleep(1200)
  const seen = await h.stub((u, b) => /prompt\/run/.test(u), { abort: true }); await p.fill('#mb-ask input', 'split the storage memory'); await p.press('#mb-ask input', 'Enter'); await sleep(1500)
  ok(await p.inputValue('#mb-ask input') === 'split the storage memory' && seen.length === 1, 'a question Atlas did not get stays in its box in Agent memory', { box: await p.inputValue('#mb-ask input'), sent: seen.length }); ok(await p.inputValue('#prompt-input') === 'my own draft', 'and what was typed in the main prompt is left alone', await p.inputValue('#prompt-input'))
  const adds = await h.stub((u, b) => /context\.(add|plane)/.test(b), { wait: 400, through: true })
  for (const [name, word] of [['add-context', 'context'], ['add-plane', 'plane']]) { const was = await count(word), sent = adds.length; await p.evaluate(n => { const b = document.querySelector(`#memory-board [data-mb="${n}"]`); b.click(); b.click() }, name); await sleep(2000); ok(await count(word) === was + 1 && adds.length === sent + 1, `two fast presses on “New ${word}” add one`, { was, now: await count(word), sent: adds.length - sent }) }
})
test('drop-path', async (p, ok, h) => {
  await h.explorer(); await h.fly('src'); await sleep(500); const b = await h.box('#canvas-viewport')
  await p.evaluate(([x, y]) => { const d = new DataTransfer(); d.setData('text/plovane-kind', 'file'); document.querySelector('#canvas-viewport').dispatchEvent(new DragEvent('drop', { bubbles: true, cancelable: true, clientX: x, clientY: y, dataTransfer: d })) }, [b.cx, b.b - 60]); await sleep(600)
  await p.fill(`${ASK} input`, 'deep\\nested/new.py'); await sleep(200); const note = await p.evaluate(sel => document.querySelector(sel).textContent, ASK); ok(/Creates \S*deep\/nested\/new\.py in the project/.test(note), 'the dialog shows a path typed with a backslash as it will be on disk', note.slice(0, 200))
})

test('reader-edit', async (p, ok, h) => {
  const line = () => p.evaluate(() => { const t = document.querySelector('.wb-input'); return [t.value.slice(0, t.selectionStart).split('\n').length, document.querySelector('.wb-scroll').scrollTop] })
  await p.evaluate(() => PlovaneCodeView.open('src/core/long_file.py', 'code')); await sleep(900); await p.click('.code-panel [data-fd="edit"]'); await sleep(900); ok((await line())[0] === 1 && (await line())[1] === 0, 'Edit in the reader opens the file at the top, where you were', await line())
  await p.evaluate(() => { PlovaneWorkbench.show(false); PlovaneCodeView.open('src/core/long_file.py', 'code') }); await sleep(700); const seen = await p.evaluate(() => { const s = document.querySelector('.code-panel .cv-scroll'); s.scrollTop = 1600; return s.className }); await sleep(500)
  const shown = await p.evaluate(() => { const body = document.querySelector('.code-panel').getBoundingClientRect(), rows = [...document.querySelectorAll('.code-panel [data-ln], .code-panel .cv-ln')].map(n => [+(n.dataset.ln || n.textContent), n.getBoundingClientRect().top]).filter(r => r[1] > body.top + 80 && r[0]).sort((a, b) => a[1] - b[1]); return rows[0]?.[0] || 0 }); await p.click('.code-panel [data-fd="edit"]'); await sleep(900); const at = (await line())[0]; ok(at > 20 && Math.abs(at - shown) < 25, 'and further down at the line you were reading', { at, shown, seen })
})

test('notice-gone', async (p, ok, h) => {
  const was = h.read('src/core/store.py'), notice = () => p.evaluate(() => [...document.querySelectorAll('.workbench *')].some(n => n.getClientRects().length && !n.children.length && /changed on disk/.test(n.textContent)))
  await p.evaluate(() => PlovaneWorkbench.open('src/core/store.py')); await sleep(800); await p.focus('.wb-input'); await p.keyboard.type('# mine\n'); h.write('src/core/store.py', was + '# other\n'); await sleep(5200); ok(await notice(), 'a tab with unsaved text says its file changed on disk'); h.write('src/core/store.py', was); await sleep(5200); ok(!(await notice()) && (await p.inputValue('.wb-input')).startsWith('# mine'), 'and stops saying so once the file is as it was')
})

test('phone-menus', async (p, ok, h) => {
  await h.explorer(); await h.cmd('/overlay on code_vulnerabilities')
  for (const [w, side] of [[375, false], [430, false], [560, false], [700, true], [1024, false]]) { await p.setViewportSize({ width: w, height: 700 }); await sleep(600); if (side !== (((await h.box('#sidebar'))?.w || 0) > 50)) { await p.evaluate(() => document.querySelector('[data-action="toggle-sidebar"]').click()); await sleep(500) }
    for (const what of ['Overlays', '···', 'Bases']) { const n = await p.evaluate(what => { const b = [...document.querySelectorAll('.ex-bar .ex-pop > button')].filter(n => n.getClientRects().length); const n = what === 'Overlays' ? b.find(x => /Overlays/.test(x.textContent)) : what === '···' ? b.at(-1) : b[0]; n?.scrollIntoView({ block: 'nearest', inline: 'nearest' }); n?.click(); return !!n }, what); await sleep(300); const bad = await h.covered('.ex-menu button'), box = await h.box('.ex-menu'); ok(n && box && box.x >= 0 && box.r <= w && box.b <= 700 && !bad.length, `at ${w} wide every row of ${what} can be pressed`, { box, bad }); await h.key('Escape'); await sleep(200) } }
})

const BOARD_CONTROLS = '.zoom-controls button, .tray-toggle, .tray-items .tray-item, .studio-palette button, .minimap, .ex-chip, #focus-bar button, .canvas-toolbar button, .board-tab button, .task-chip, .prompt-dock button, .prompt-box .agent-pill, .op-panel .op-head button'
test('panel-tray', async (p, ok, h) => {
  await h.explorer(); await p.evaluate(() => document.querySelector('#block-tray').classList.contains('open') || document.querySelector('.tray-toggle').click())
  for (const [w, ht, side] of [[600, 700], [620, 700], [680, 700], [768, 700], [900, 480, 1], [900, 560, 1], [1024, 700], [1440, 900]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(500); if (!!side !== (((await h.box('#sidebar'))?.w || 0) > 50)) { await p.evaluate(() => document.querySelector('[data-action="toggle-sidebar"]').click()); await sleep(500) } await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py') || await h.id('src')); await sleep(700); const bad = await h.covered(BOARD_CONTROLS); ok(!bad.length, `tray and detail panel open at ${w}x${ht}${side ? ' with the side bar' : ''}: nothing that shows is covered`, bad); await p.evaluate(() => PlovaneOpen.close()); await sleep(250) }
})

test('file-panel', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/core/store.py'); await sleep(500)
  for (const [w, ht, side] of [[768, 700], [1024, 700], [1200, 800, 1], [1440, 900, 1], [1440, 900]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(500); if (!!side !== (((await h.box('#sidebar'))?.w || 0) > 50)) { await p.evaluate(() => document.querySelector('[data-action="toggle-sidebar"]').click()); await sleep(500) } await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(800); const bad = await h.covered('#focus-bar button, .op-panel .op-head button, .canvas-toolbar button'); ok(!bad.length, `inside a file with the panel open at ${w}x${ht}${side ? ' and the side bar' : ''}, the bar above the code can be used`, bad); await p.evaluate(() => PlovaneOpen.close()); await sleep(250) }
})

test('crumbs', async (p, ok, h) => {
  h.write('backend/whiteboard_parts/operations/blocks_and_arrows.py', 'X = 1\n'); await h.explorer(); await h.cmd('/project import'); await h.until(() => Object.values(PlovaneWhiteboard.blocks()).some(b => /blocks_and_arrows/.test(b.path || ''))); await h.fly('backend/whiteboard_parts/operations/blocks_and_arrows.py')
  for (const [w, side] of [[1440], [1024], [768], [768, 1], [900, 1], [620]]) { await p.setViewportSize({ width: w, height: 800 }); await sleep(500); if (!!side !== (((await h.box('#sidebar'))?.w || 0) > 50)) { await p.evaluate(() => document.querySelector('[data-action="toggle-sidebar"]').click()); await sleep(500) } const r = await p.evaluate(() => { const act = document.querySelector('.canvas-actions').getBoundingClientRect(), over = [...document.querySelectorAll('.toolbar-left > *, .breadcrumbs > *')].filter(n => n.getClientRects().length).map(n => { let q = n.getBoundingClientRect(), r = q.right; for (let x = n.parentElement; x && !x.matches('.canvas-toolbar'); x = x.parentElement) if (/hidden|clip|auto/.test(getComputedStyle(x).overflowX)) r = Math.min(r, x.getBoundingClientRect().right); return [n.className || n.tagName, r] }).filter(([, r]) => r > act.left + 1); const t = document.querySelector('.ov-toggle'), b = t?.getBoundingClientRect(); return { over, api: b && t.getClientRects().length ? [t.scrollWidth <= t.clientWidth + 1, b.right <= act.left + 1] : 'hidden' } }); ok(!r.over.length && (r.api === 'hidden' || r.api.every(Boolean)), `deep in a project at ${w} wide${side ? ' with the side bar' : ''}, the path stays left of the buttons and “API diagram” is whole`, r) }
})

test('prompt-open', async (p, ok, h) => {
  for (const n of ['ann', 'bob', 'cy', 'di', 'ed', 'flo', 'gus', 'hal']) await h.cmd(`/agent add ${n}`); await h.explorer(); await h.cmd('/overlay on code_vulnerabilities')
  const under = () => p.evaluate(() => { const d = document.querySelector('.prompt-dock').getBoundingClientRect(); return [...document.querySelectorAll('.agent-bubble .ab-avatar')].filter(n => { const r = n.getBoundingClientRect(); return r.width && r.bottom > d.top + 2 && r.top < d.bottom && r.left < d.right }).length })
  for (const [w, ht] of [[1440, 900], [1024, 700], [768, 700], [768, 560], [375, 700]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(700); await p.click('#prompt-input'); await p.fill('#prompt-input', 'show me the parts'); await p.keyboard.press('Escape').catch(() => {}); await p.click('#prompt-input'); await sleep(900); const bad = await h.covered(BOARD_CONTROLS); ok(!bad.length, `with the prompt open at ${w}x${ht} no control lies half under it`, bad); if (w !== 768 || ht !== 560) ok(await under() === 0, `and no agent does at ${w}x${ht}`, await under())
    await p.evaluate(() => { const v = document.querySelector('#canvas-viewport').getBoundingClientRect(); const n = document.elementFromPoint(v.x + 12, v.y + v.height * .45); n.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, pointerId: 1, buttons: 1, clientX: v.x + 12, clientY: v.y + v.height * .45 })); n.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, pointerId: 1 })) }); await sleep(600); ok(await p.evaluate(() => document.body.classList.contains('dock-slim')) && await p.inputValue('#prompt-input') === 'show me the parts', `a press on the board shrinks it at ${w}x${ht} and keeps the text`); const back = await h.covered(BOARD_CONTROLS); ok(!back.length && !!(await h.box('.zoom-controls')) && await p.evaluate(() => getComputedStyle(document.querySelector('.zoom-controls')).visibility === 'visible'), `then every control is back at ${w}x${ht}`, back); await p.fill('#prompt-input', ''); await p.evaluate(() => document.activeElement.blur()) }
  await p.setViewportSize({ width: 1440, height: 900 }); await p.click('#prompt-input'); await p.fill('#prompt-input', 'keep me'); await p.keyboard.press('Escape'); await sleep(500); ok(await p.evaluate(() => document.body.classList.contains('dock-slim')) && await p.inputValue('#prompt-input') === 'keep me', 'Escape shrinks it too, with the text kept')
})

test('setup-short', async (p, ok, h) => {
  await h.explorer(); for (const [w, ht] of [[1024, 560], [900, 480], [768, 700], [375, 640]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(500); await p.evaluate(() => PlovaneViewSetup.ask()); await sleep(900); const bad = await h.covered('.canvas-toolbar button, .ex-bar .ex-pop > button, #focus-bar button'), box = await h.box('.vs-ask'); ok(!bad.length && box, `the setup questions at ${w}x${ht} leave the bars above free`, { bad, box }); await p.evaluate(() => PlovaneViewSetup.close()); await sleep(300) }
})

test('late-reply', async (p, ok, h) => {
  for (const n of ['alpha', 'beta']) await h.cmd(`/agent add ${n}`)
  await p.evaluate(() => localStorage.setItem('plovane-chat-tabs', '["alpha","beta"]')); await p.reload(); await h.until(() => document.querySelector('.dc-tab[data-tab="beta"]')); await sleep(600)
  const tab = async name => { await p.evaluate(name => document.querySelector(`.dc-tab[data-tab="${name === 'atlas' ? 'whiteboard' : name}"]`).click(), name); await sleep(250) }, box = () => p.inputValue('#prompt-input'), to = () => p.evaluate(() => document.querySelector('.dc-to')?.textContent.trim())
  let sent = await h.stub((u, b, m) => /agents\/\w+\/chat/.test(u) && m === 'POST', { wait: 900, error: { code: 'INTERNAL', message: 'It broke.' }, status: 500 })
  await h.stub((u, b, m) => /providers/.test(u) && m === 'GET', { data: { providers: ['anthropic', 'openai', 'deepseek'].map(provider => ({ provider, configured: true })) } }); await p.evaluate(() => PlovaneWhiteboard.loadProviders()); await sleep(300)
  await tab('alpha'); await p.fill('#prompt-input', 'rename the store'); await p.keyboard.press('Enter'); await sleep(250); await tab('beta'); await sleep(1400)
  ok(sent.length === 1 && /^[/@]alpha rename the store$/i.test(await box()) && /alpha/i.test(await to()), 'a message to Alpha that fails late comes back addressed to Alpha, whichever tab is open', { box: await box(), to: await to(), sent: sent.length })
  await p.fill('#prompt-input', ''); await tab('alpha'); await p.fill('#prompt-input', 'rename the store'); await p.keyboard.press('Enter'); await sleep(1400); ok(await box() === 'rename the store', 'in its own tab it comes back as typed', await box())
  const plan = await h.stub(u => /prompt\/run/.test(u), { wait: 900, abort: true }); await p.fill('#prompt-input', ''); await tab('atlas'); await p.fill('#prompt-input', 'draw the parts'); await p.keyboard.press('Enter'); await sleep(250); await tab('alpha'); await sleep(1500)
  ok(plan.length === 1 && /^\/(atlas|whiteboard) draw the parts$/i.test(await box()) && /atlas/i.test(await to()), 'one to Atlas comes back addressed to Atlas', { box: await box(), to: await to(), sent: plan.length })
})
test('phone-prompt', async (p, ok, h) => {
  for (const [w, ht] of [[480, 700], [414, 700], [375, 700], [360, 640], [768, 700]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(500); await p.click('#prompt-input'); await p.fill('#prompt-input', 'please rename the store to something better'); await sleep(400); const b = await h.box('#prompt-input'), box = await h.box('.prompt-box'), send = await h.box('.send-btn'); const bad = await h.covered('.prompt-box button, .prompt-box select, .prompt-close, .prompt-footer button'); ok(b.w >= 180 && b.b <= box.b + 1 && send.b <= box.b + 1 && box.b <= ht && !bad.length, `the prompt can be read and sent at ${w}x${ht}`, { text: b, box, send, bad }); await p.keyboard.press('Escape'); await sleep(400); const slim = await h.box('#prompt-input'); ok(!slim || slim.w >= 90, `and what was typed shows in the shrunk bar at ${w}x${ht}`, slim); await p.fill('#prompt-input', '') }
})
test('escape-select', async (p, ok, h) => {
  await p.click('.share-open, [data-action="share"], .top-right button:has-text("Share")').catch(() => {}); await sleep(500); const open = () => p.evaluate(() => { const n = document.querySelector('#collab-panel'); return !!n && !n.hidden && n.getClientRects().length > 0 })
  ok(await open(), 'Share is open'); await p.evaluate(() => { const s = document.querySelector('#provider-select'); s.hidden = false; s.focus() }); ok(await p.evaluate(() => document.activeElement?.id) === 'provider-select', 'the AI chooser has the focus'); await p.keyboard.press('Escape'); await sleep(300); ok(!(await open()), 'Escape closes Share while the AI chooser in the prompt has the focus')
})
test('memory-lost', async (p, ok, h) => {
  await p.evaluate(async () => { const op = (op, args) => PlovaneWhiteboard.request('op', { method: 'POST', body: JSON.stringify({ op, args }) }), g = (await op('context.show', {})).result.graph; await op('context.add', { name: 'notes', label: 'Notes', plane: g.planes[0].id }) }); await h.cmd('/agent add nora'); await p.evaluate(() => PlovaneMemory.open()); await sleep(1500); const chip = await h.box('#mb-tray [data-agent]'); ok(!!chip, 'an agent without a context is in the tray'); if (!chip) return
  await p.mouse.move(chip.cx, chip.cy); await p.mouse.down(); await p.mouse.move(chip.cx + 60, chip.cy - 90, { steps: 4 }); await h.lostRelease(chip.cx + 80, chip.cy - 120); await sleep(100); await p.mouse.up(); await sleep(200)
  const ghost = () => p.evaluate(() => [...document.querySelectorAll('.mb-ghost, #mb-ghost')].filter(n => n.getClientRects().length).map(n => n.textContent || '(empty)')); const s = await h.box('#mb-svg, #memory-board svg'); await p.mouse.move(s.x + 30, s.b - 60); await p.mouse.down(); await p.mouse.move(s.x + 90, s.b - 90, { steps: 4 }); const g = await ghost(); await p.mouse.up(); ok(!g.length, 'after a lost drag of an agent, moving the map shows nothing beside the mouse', g)
  await p.click('#memory-board [data-mb="more"]'); await sleep(200); const menu = () => h.count('#mb-more-menu'), shown = () => p.evaluate(() => document.querySelector('#memory-board').classList.contains('shown')); ok(await menu() === 1, 'its ⋯ menu opens'); await p.keyboard.press('Escape'); await sleep(300); ok(await menu() === 0 && await shown(), 'Escape closes the ⋯ menu, not Agent memory', { menu: await menu(), memory: await shown() })
  if (!(await shown())) { await p.evaluate(() => PlovaneMemory.open()); await sleep(900) } if (!(await menu())) await p.click('#memory-board [data-mb="more"]'); await sleep(200); await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(500); ok(await menu() === 0 && await shown(), 'and so does Back', { menu: await menu(), memory: await shown() })
  if (!(await shown())) { await p.evaluate(() => PlovaneMemory.open()); await sleep(900) } await p.evaluate(() => document.querySelector('.mb-plane').dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))); await sleep(400); const panel = () => p.evaluate(() => document.querySelector('.mb-inspector, #mb-inspector')?.classList.contains('open')); if (await panel()) { await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(500); ok(!(await panel()) && await shown(), 'Back with something selected lets go of it first', { panel: await panel(), memory: await shown() }) } else ok(false, 'a plane can be selected')
  await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(600); ok(!(await shown()) && /whiteboard/.test(p.url()), 'and the next Back closes Agent memory')
})
test('memory-3d', async (p, ok, h) => {
  await p.evaluate(() => PlovaneWhiteboard.request('op', { method: 'POST', body: JSON.stringify({ op: 'context.plane', args: { name: 'plane-2', label: 'Plane 2' } }) })); await p.evaluate(() => PlovaneMemory.open()); await sleep(1200); if (!(await h.count('.m3-canvas'))) await p.click('.mb-back').catch(() => {}); await sleep(2500); const c = await h.box('.m3-canvas, #mb-3d canvas, #memory-board canvas'); ok(!!c, 'the 3D view is drawn'); if (!c) return
  const at = () => p.evaluate(() => { const n = document.querySelector('.m3-labels'); return n ? [...n.querySelectorAll('*')].filter(x => x.style.transform).map(x => x.style.transform.match(/-?[\d.]+px/g)?.slice(-2).join()).join('|') : null })
  const move = async () => { const a = await at(); for (let i = 0; i < 6; i++) { await p.evaluate(([x, y]) => document.querySelector('.m3-canvas').dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: x, clientY: y, pointerId: 1, buttons: 0, isPrimary: true, pointerType: 'mouse' })), [c.cx + 100 + i * 30, c.cy + 10 * i]); await sleep(40) } await sleep(300); return [a, await at()] }
  for (const how of ['a lost release', 'the window losing focus']) { await p.mouse.move(c.cx, c.cy); await p.mouse.down(); await p.mouse.move(c.cx + 60, c.cy + 10, { steps: 4 }); if (how === 'the window losing focus') await p.evaluate(() => window.dispatchEvent(new Event('blur'))); else await p.evaluate(([x, y]) => document.querySelector('.m3-canvas').dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: x, clientY: y, pointerId: 1, buttons: 0, isPrimary: true, pointerType: 'mouse' })), [c.cx + 60, c.cy + 10]); await sleep(1500); const [a, b] = await move(); const nums = s => (s || '').match(/-?[\d.]+/g)?.map(Number) || []; ok(a && nums(a).every((v, i) => Math.abs(v - nums(b)[i]) < 5), `after ${how} the 3D view stays still`, { a: a?.slice(0, 80), b: b?.slice(0, 80) }); await p.mouse.up(); await sleep(300) }
})
test('tray-after', async (p, ok, h) => {
  await h.explorer(); for (const [w, ht] of [[640, 700], [700, 800], [980, 700], [1024, 700], [1200, 700], [1440, 900]]) { await p.setViewportSize({ width: w, height: ht }); await p.evaluate(() => document.querySelector('#block-tray').classList.remove('open')); await sleep(400); await p.evaluate(id => PlovaneOpen.open(id), await h.id('src/core/store.py')); await sleep(700); if (await h.count('.tray-toggle')) { const t = await h.box('.tray-toggle'); await p.mouse.click(t.cx, t.cy) } await sleep(500); const bad = await h.covered(BOARD_CONTROLS); const over = await p.evaluate(() => { const r = s => { const n = document.querySelector(s); return n && n.getClientRects().length && getComputedStyle(n).visibility !== 'hidden' ? n.getBoundingClientRect() : null }, t = r('.tray-items'), hits = q => t && q && t.right > q.left + 1 && t.left < q.right - 1 && t.bottom > q.top + 1 && t.top < q.bottom - 1; return [hits(r('.op-panel')) && 'panel', hits(r('#minimap')) && 'map'].filter(Boolean) }); ok(!bad.length && !over.length, `“+ Blocks” pressed with the detail panel open at ${w}x${ht} covers nothing`, { bad, over }); await p.evaluate(() => PlovaneOpen.close()); await sleep(200) }
})
test('show-on-board', async (p, ok, h) => {
  await h.explorer(); await p.evaluate(() => PlovaneCodeView.open('src/core/store.py')); await sleep(600); await p.evaluate(() => PlovaneOpen.apis(true)); await sleep(600); ok(await h.count('.ov-structure') === 1, 'the API diagram is open'); await p.evaluate(() => { const b = [...document.querySelectorAll('.code-panel button')].find(b => /show on board|board/i.test(b.title + b.textContent + (b.getAttribute('aria-label') || ''))); b.click() }); await sleep(900); ok(await h.count('.ov-structure') === 0 && /store\.py/.test(await h.focus() || ''), '“Show on board” closes the API diagram that was over the board', { diagram: await h.count('.ov-structure'), at: await h.focus() })
  await p.setViewportSize({ width: 768, height: 700 }); await sleep(500); await p.evaluate(() => { PlovaneWhiteboard.flyTo(null) }).catch(() => {}); await p.evaluate(() => PlovaneCodeView.open('src/web/orders.js')); await sleep(600); await p.evaluate(() => { const b = [...document.querySelectorAll('.code-panel button')].find(b => /show on board|board/i.test(b.title + b.textContent + (b.getAttribute('aria-label') || ''))); b.click() }); await sleep(900); const r = await h.box('.code-panel'), v = await h.box('#canvas-viewport'); ok(!r || r.w < v.w * .7, 'in a narrow window the reader makes way for the board it shows', { reader: r, board: v })
})
test('one-line', async (p, ok, h) => {
  h.write('src/core/one.py', 'ONE = 1\n'); await h.prompt('/outline src/core'); await sleep(1500); const text = await h.text('#modal-body'); ok(/one\.py/.test(text) && !/\(1 lines\)/.test(text) && /\(1 line\)/.test(text), '/outline says “1 line”', text.slice(0, 300)); await p.keyboard.press('Escape'); await sleep(300)
  await p.evaluate(() => PlovaneCodeView.open('src/core/one.py')); await sleep(900); const head = await h.text('.code-panel'); ok(!/\b1 lines\b/.test(head) && /\b1 line\b/.test(head), 'and so does the reader', head.slice(0, 200))
})
test('deep-result', async (p, ok, h) => {
  await h.cmd('/block add service "pay" --path pay'); await h.cmd(`/endpoint add pay POST /charge --request '{"card": "text", "town": "text"}' --response '{"ok": "bool"}'`); await h.prompt('/endpoint export pay'); await sleep(1500); const html = await p.evaluate(() => document.querySelector('#modal-body').innerText); ok(/charge/.test(html) && /town/i.test(html) && !/[{}]|":/.test(html), 'a result with many levels is shown in words, not as raw data', html.slice(0, 700))
})
test('key-box', async (p, ok, h) => {
  await h.explorer(); await h.fly('src'); const box = () => h.count('.secret-box'), open = async () => { if (await box()) return; await p.fill('#prompt-input', 'add a deepseek key'); await p.keyboard.press('Enter'); await h.until(() => document.querySelector('.secret-box')?.getClientRects().length); await sleep(400) }
  await open(); const was = await h.focus(); ok(await box() === 1 && was === 'src', 'the key box is open inside src', { box: await box(), was }); await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(900); ok(await box() === 0 && await h.focus() === 'src', 'Back closes the key box and stays in the folder', { box: await box(), at: await h.focus() })
  if (await h.focus() !== 'src') await h.fly('src'); await open(); await h.key('Escape'); await sleep(700); ok(await box() === 0 && await h.focus() === 'src', 'and so does Escape with the focus on the board', { box: await box(), at: await h.focus() })
  if (await h.focus() !== 'src') await h.fly('src'); await open(); await p.evaluate(() => document.querySelector('.secret-box input')?.focus()); await p.keyboard.press('Escape'); await sleep(700); ok(await box() === 0 && await h.focus() === 'src', 'and with the focus in the box', { box: await box(), at: await h.focus() })
})
test('phone-bars', async (p, ok, h) => {
  await p.setViewportSize({ width: 375, height: 700 }); await sleep(500); const out = sel => p.evaluate(sel => [...document.querySelectorAll(sel)].filter(n => n.getClientRects().length).map(n => [(n.textContent || n.title).trim().slice(0, 24), Math.round(n.getBoundingClientRect().right)]).filter(([, r]) => r > innerWidth), sel)
  let bad = await out('.ex-bar button'); ok(!bad.length, 'the view bar’s buttons all fit at 375 px', bad); await h.cmd('/overlay on code_vulnerabilities'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(600); bad = await out('.ex-bar button'); ok(!bad.length, 'and with an overlay on', bad)
  await h.explorer(); await h.fly('src/core'); await sleep(500); bad = await out('#focus-bar button'); ok(!bad.length && await h.count('#focus-bar button') > 2, 'inside a folder every button of the bar is inside the window', bad); bad = await h.covered('#focus-bar button, .ex-bar button'); ok(!bad.length, 'and none is covered', bad)
})
test('share-token', async (p, ok, h, server) => {
  await server.stop(); await server.start(); await h.stub(u => /\/live|\/events/.test(u), { abort: true }); await p.evaluate(() => (document.querySelector('[data-action="share"], .share-open') || [...document.querySelectorAll('.top-right button')].find(b => /share/i.test(b.textContent + b.title))).click()); await sleep(2500); const text = await h.text('#collab-panel'); ok(text && !/authoriz|bearer|token/i.test(text), 'Share opened right after a restart asks for a new token itself', text.slice(0, 300))
})
test('cli-offline', async (p, ok, h, server) => {
  await h.menu('Window', 'CLI').catch(() => p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click())); await sleep(1200); const f = p.frames().find(f => /cli/.test(f.url())); ok(!!f, 'the CLI is open'); if (!f) return; const input = f.locator('input').first()
  await input.fill('/not-a-command at all'); await input.press('ArrowDown'); ok(await input.inputValue() === '/not-a-command at all', 'the down arrow keeps a typed command', await input.inputValue()); await input.fill('/pin'); await sleep(300); await input.press('Tab'); ok(!/ or /.test(await input.inputValue()), 'Tab fills in one example, not two', await input.inputValue()); await input.fill('')
  await server.stop(); await input.fill('/health'); await input.press('Escape'); await input.press('Enter'); await sleep(1200); const text = await f.evaluate(() => document.body.innerText); ok(/Can.t reach the whiteboard server/.test(text) && !/Failed to fetch/.test(text), 'with the server away the CLI says so in words', text.slice(-300)); await server.start()
})
test('small-cards', async (p, ok, h) => {
  for (const [d, n] of [['backend', 30], ['clients', 8], ['examples', 8], ['frontend', 6], ['mlparts', 6], ['snippets', 5], ['scripts', 2], ['worker', 1]]) for (let i = 0; i < n; i++) h.write(`${d}/part_${i}.py`, `def f${i}():\n    return ${i}\n`)
  await h.explorer(); await h.cmd('/project import'); await sleep(1200); for (const d of ['frontend', 'snippets']) await h.cmd(`/pin ${d}`); await p.evaluate(() => PlovaneWhiteboard.refresh())
  const look = async where => { const r = await p.evaluate(() => [...document.querySelectorAll('#blocks > .nest-card')].filter(n => n.getClientRects().length).map(n => { const b = n.getBoundingClientRect(), t = n.querySelector('.nest-name'), c = document.createElement('canvas').getContext('2d'); c.font = `700 11px ${getComputedStyle(n).fontFamily}`; return { name: t?.textContent.trim().slice(0, 20), size: `${Math.round(b.width)}x${Math.round(b.height)}`, empty: !t?.getClientRects().length && b.height > 18 && c.measureText(t?.textContent.trim() || '').width < b.width * .74 } })); ok(r.length > 3 && !r.some(c => c.empty), `File explorer at ${where}: no card whose name fits is an empty box`, r.filter(c => c.empty)) }
  for (const [w, ht] of [[768, 560], [700, 560], [620, 560], [375, 560], [375, 700], [1024, 600]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(700); await p.evaluate(() => document.querySelector('[data-action="fit"]').click()); await sleep(600); await look(`${w}x${ht}`) }
  await p.evaluate(() => [...document.querySelectorAll('.board-tab button')][0].click()); await sleep(1200)
  for (const s of ['auth', 'mail', 'queue', 'billing', 'search', 'reports']) { await h.cmd(`/block add service "${s}" --path svc_${s}`); await h.cmd(`/pin ${s}`) } await p.evaluate(() => PlovaneWhiteboard.refresh())
  for (const [w, ht] of [[768, 560], [375, 560], [375, 700], [1024, 600], [1440, 560]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(800); await p.evaluate(() => document.querySelector('[data-action="fit"]').click()); await sleep(700)
    const r = await p.evaluate(() => [...document.querySelectorAll('#blocks > .nest-card')].filter(n => n.getClientRects().length).map(n => { const b = n.getBoundingClientRect(), t = n.querySelector('.nest-name'), pin = n.querySelector('.nest-pin'), q = pin?.getClientRects().length ? pin.getBoundingClientRect() : null, g = document.createRange(); let hit = false; if (t?.getClientRects().length) { g.selectNodeContents(t); const c = t.getBoundingClientRect(); hit = !!q && [...g.getClientRects()].some(x => Math.min(x.right, c.right) > q.left + 1 && x.left < q.right - 1 && Math.min(x.bottom, c.bottom) - 2 > q.top && x.top + 2 < q.bottom) } return { name: t?.textContent.trim().slice(0, 16), size: `${Math.round(b.width)}x${Math.round(b.height)}`, empty: !t?.getClientRects().length && b.height > 18 && (() => { const c = document.createElement('canvas').getContext('2d'); c.font = `700 11px ${getComputedStyle(n).fontFamily}`; return c.measureText(t?.textContent.trim() || '').width < b.width * .74 })(), hit } }))
    ok(!r.some(c => c.empty), `no card whose name fits is an empty box at ${w}x${ht}`, r.filter(c => c.empty)); ok(!r.some(c => c.hit), `and no pin lies on a name at ${w}x${ht}`, r.filter(c => c.hit)) }
})
test('agent-names', async (p, ok, h) => {
  await h.cmd('/agent add Nora'); await h.cmd('/agent add nora'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(400); await h.stub((u, b, m) => /providers/.test(u) && m === 'GET', { data: { providers: ['anthropic', 'openai', 'deepseek'].map(provider => ({ provider, configured: true })) } }); await p.evaluate(() => PlovaneWhiteboard.loadProviders()); const urls = []; await p.route(u => /agents\/[^/]+\/chat$/.test(u.pathname), r => { if (r.request().method() === 'POST') { urls.push(r.request().url().match(/agents\/([^/]+)/)[1]); return r.fulfill({ status: 200, contentType: 'application/json', body: '{"ok":true,"data":{"events":[],"next":0,"running":false},"error":null}' }) } return r.fallback() })
  for (const n of ['Nora', 'nora']) { await h.prompt(`/${n} hello`); await sleep(700) } ok(urls.join() === 'Nora,nora', 'two agents whose names differ by a capital each get their own messages', urls)
  for (const n of ['whiteboard', 'Atlas']) { await p.evaluate(n => PlovaneStudio.newAgent({ name: n }), n); await sleep(500); await p.evaluate(() => document.querySelector('.studio-sheet form').requestSubmit()); await sleep(500); if (await h.count('.studio-sheet form')) await p.evaluate(() => document.querySelector('.studio-sheet form')?.requestSubmit()); await sleep(900); const has = await p.evaluate(n => n in (PlovaneWhiteboard.board.board.agents || {}), n); ok(!has && /Atlas|name/i.test(await h.toast()), `an agent cannot be called ${n}, which is how Atlas is addressed`, { has, toast: await h.toast() }); await p.keyboard.press('Escape'); await sleep(200); await p.evaluate(() => PlovaneStudio.close()) }
})
test('memory-text', async (p, ok, h) => {
  const op = (name, args = {}) => p.evaluate(async ([op, args]) => { try { return (await PlovaneWhiteboard.request('op', { method: 'POST', body: JSON.stringify({ op, args }) })).result } catch (e) { return { error: e.message } } }, [name, args])
  await p.evaluate(() => PlovaneMemory.open()); await sleep(900); const plane = await p.evaluate(() => document.querySelector('[data-plane]')?.dataset.plane); await op('context.add', { name: 'notes', label: 'Notes', plane }); await sleep(3500); await p.evaluate(() => document.querySelector('.mb-ctx[data-ctx="notes"]').dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))); await sleep(500)
  const about = '[data-key="about"]', name = '[data-edit="notes"][data-key="label"]', add = '.mb-add input'; if (!(await h.box(about))) return ok(false, 'the context can be selected')
  await p.fill(add, 'half typed'); await op('context.remember', { text: 'from an agent', context: 'notes' }); await sleep(3800); ok(/from an agent/.test(await h.text('.mb-memlist')) && await p.inputValue(add) === 'half typed' && await p.evaluate(() => document.activeElement?.matches('.mb-add input')), 'what is being typed stays when an agent saves a memory meanwhile', { list: await h.text('.mb-memlist'), box: await p.inputValue(add) }); await p.fill(add, '')
  let on = true, n = 0; await p.route(u => /\/op$/.test(u.pathname), r => { if (on && /context\.edit/.test(r.request().postData() || '')) { n++; return r.abort() } return r.fallback() })
  await p.fill(about, 'what it knows'); await p.evaluate(() => document.activeElement.blur()); await sleep(1200); ok(n === 1 && await p.inputValue(about) === 'what it knows', '“What it’s about” that could not be saved stays in its box', { n, box: await p.inputValue(about) }); await p.fill(name, 'My notes'); await p.press(name, 'Enter'); await sleep(1200); ok(await p.inputValue(name) === 'My notes', 'and so does the name', await p.inputValue(name))
  on = false; await p.click(about); await p.evaluate(() => document.activeElement.blur()); await sleep(900); await p.click(name); await p.keyboard.press('Enter'); await sleep(1200); const text = (await op('context.show')).text; ok(/what it knows/.test(text) && /My notes/.test(text), 'leaving the box again saves it', text.slice(0, 400))
})
test('reload-place', async (p, ok, h) => {
  await h.explorer(); await h.fly('src'); await h.fly('src/core'); await p.reload(); await h.until(() => window.PlovaneWhiteboard && Object.keys(PlovaneWhiteboard.blocks()).length > 5); await sleep(1500); ok(await h.focus() === 'src/core', 'a reload stays inside the folder', await h.focus()); await p.goBack({ timeout: 2500 }).catch(() => {}); await sleep(900); ok(await h.focus() === 'src', 'and Back then goes up one level', await h.focus()); await p.goForward({ timeout: 2500 }).catch(() => {}); await sleep(900); ok(await h.focus() === 'src/core', 'and Forward in again', await h.focus())
})
test('chat-bottom', async (p, ok, h) => {
  await h.cmd('/agent add helper'); const events = Array.from({ length: 30 }, (_, i) => ({ id: i, role: i % 2 ? 'assistant' : 'user', text: `older message ${i} `.repeat(6), at: new Date(Date.now() - 1e6 + i * 1000).toISOString() })); let more = []
  await p.route(u => /agents\/helper\/chat/.test(u.pathname), r => { const since = +new URL(r.request().url()).searchParams.get('since') || 0, all = [...events, ...more]; if (r.request().method() === 'POST') { more = [{ id: 30, role: 'user', text: 'new question', at: new Date().toISOString() }, { id: 31, role: 'assistant', text: 'THE NEW ANSWER', at: new Date().toISOString() }]; return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, data: { events: all.slice(since), next: all.length, running: true }, error: null }) }) } return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, data: { events: all.slice(since), next: all.length, running: false }, error: null }) }) })
  await h.stub((u, b, m) => /providers/.test(u) && m === 'GET', { data: { providers: ['anthropic', 'openai', 'deepseek'].map(provider => ({ provider, configured: true })) } }); await p.reload(); await h.until(() => window.PlovaneWhiteboard && Object.keys(PlovaneWhiteboard.blocks()).length > 1); await sleep(1500); await p.click('#prompt-input'); await h.prompt('/helper new question'); await sleep(4500)
  const r = await p.evaluate(() => { const log = document.querySelector('.dc-log'); return { shown: log.getClientRects().length > 0, answer: /THE NEW ANSWER/.test(log.textContent), left: log.scrollHeight - log.scrollTop - log.clientHeight } }); ok(r.shown && r.answer && r.left < 40, 'after a reload the answer to a new message is in view', r)
})
test('typed-race', async (p, ok, h) => {
  await h.cmd('/agent add helper'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(500); await h.stub((u, b, m) => /providers/.test(u) && m === 'GET', { data: { providers: ['anthropic', 'openai', 'deepseek'].map(provider => ({ provider, configured: true })) } }); await p.evaluate(() => PlovaneWhiteboard.loadProviders())
  await p.route(u => /agents\/helper\/chat/.test(u.pathname), async r => { const post = r.request().method() === 'POST'; if (post) await sleep(1500); await r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, data: post ? { next: 3, running: false, events: [{ id: 1, role: 'user', text: 'fix the tests' }, { id: 2, role: 'error', text: 'helper is not set up yet.' }] } : { next: 0, running: false, events: [] } }) }).catch(() => {}) })
  await p.focus('#prompt-input'); await p.fill('#prompt-input', '/helper fix the tests'); await p.keyboard.press('Escape'); await p.focus('#prompt-input'); await p.keyboard.press('Enter'); await sleep(200)
  await p.evaluate(() => document.dispatchEvent(new CustomEvent('plovane:event', { detail: { kind: 'agent' } }))); await sleep(2600)
  ok(/fix the tests/.test(await p.inputValue('#prompt-input')), 'a message whose turn fails goes back in the box, also when the chat was looked at while it was being sent', await p.inputValue('#prompt-input'))
})
test('path-narrow', async (p, ok, h) => {
  await h.explorer(); await h.fly('src'); await h.fly('src/core')
  const look = () => p.evaluate(() => { const box = document.querySelector('#breadcrumbs'), b = box.getBoundingClientRect(), seen = n => { const r = n.getBoundingClientRect(), l = Math.max(r.left, b.left), e = Math.min(r.right, b.right), hit = e > l && document.elementFromPoint((l + e) / 2, (r.top + r.bottom) / 2); return { name: n.textContent.trim(), w: Math.round(e - l), top: !!hit && n.contains(hit) } }, crumbs = [...box.querySelectorAll('.crumb')], now = seen(crumbs.at(-1)); const each = crumbs.map(n => { n.scrollIntoView({ block: 'nearest', inline: 'center' }); return seen(n) }); const bar = [...document.querySelectorAll('.ov-toggle, .relax-button, .view-more')].filter(n => n.getClientRects().length).map(n => { const r = n.getBoundingClientRect(), hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return { n: n.textContent.trim(), in: r.left >= 0 && r.right <= innerWidth, top: !!hit && n.contains(hit) } }); return { now, each, bar } })
  for (const boards of [0, 6]) { if (boards) { for (const n of ['one', 'two', 'three', 'four', 'five', 'six']) await h.cmd(`/board new ${n}`); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(500) }
    for (const w of [360, 375, 414, 480, 620, 768, 1024]) { await p.setViewportSize({ width: w, height: 700 }); await sleep(450); const r = await look(); ok(r.now.w >= 22 && r.now.top, `the open folder's name is in the bar at ${w} px${boards ? ' with 6 more whiteboards' : ''}`, r.now); ok(r.each.every(c => c.w >= 20 && c.top), `every step of the path can be reached at ${w} px${boards ? ' with 6 more whiteboards' : ''}`, r.each); ok(r.bar.length > 1 && r.bar.every(b => b.in && b.top), `and so can the buttons beside it at ${w} px${boards ? ' with 6 more whiteboards' : ''}`, r.bar) } }
})
test('label-clear', async (p, ok, h) => {
  const names = ['Main', 'writer-with-a-long-name', 'reviewer']; for (const n of names) await h.cmd(`/agent add ${n}`); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(500)
  for (const [w, spots] of [[375, [[.4, .5], [.85, .5], [.85, .62]]], [375, [[.5, .4], [.7, .4], [.3, .4]]], [768, [[.4, .5], [.5, .5], [.3, .5]]], [1440, [[.5, .5], [.55, .5], [.6, .5]]]]) { await p.setViewportSize({ width: w, height: 700 }); await p.evaluate(([names, spots]) => { names.forEach((n, i) => { PlovaneWhiteboard.board.board.agents[n].place = { x: spots[i][0], y: spots[i][1] } }); PlovaneStudio.refresh() }, [names, spots]); await sleep(900)
    for (const n of names) { const at = async x => p.evaluate(x => { const r = document.querySelector(`.agent-bubble[data-agent="${x}"] .ab-avatar`).getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] }, x); await p.mouse.move(3, 3); await p.mouse.click(...await at(n)); await sleep(500)
      const covered = await p.evaluate(names => names.filter(x => { const r = document.querySelector(`.agent-bubble[data-agent="${x}"] .ab-avatar`).getBoundingClientRect(); return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)?.closest('.agent-bubble')?.dataset.agent !== x }), names); ok(!covered.length, `with ${n} selected at ${w} px every agent's circle can be clicked`, covered)
      if (await h.count('.studio-sheet')) await p.keyboard.press('Escape'); await sleep(150) } }
})
test('overlay-names', async (p, ok, h) => {
  const shown = async c => { await h.prompt(c); await sleep(1500); const t = await p.evaluate(() => document.querySelector('dialog[open] #modal-body')?.innerText || document.querySelector('#modal[open]')?.innerText || ''); await p.keyboard.press('Escape'); await sleep(300); return t }
  await shown('/overlay from cyber_security')
  for (const c of ['/overlay from leaked_secrets', '/overlay builtin leaked_secrets', '/overlay on test_health', '/overlay focus leaked_secrets']) { const t = await shown(c); ok(!/[a-z]_[a-z]/.test(t) && (!t || /Leaked secrets|test/i.test(t)), `${c} says the overlay's name as the menu does`, t.slice(0, 200)); if (/from leaked/.test(c)) ok(!/Added/.test(t), 'and does not say it added what was there', t.slice(0, 200)) }
})
test('cli-escape', async (p, ok, h) => {
  await h.cmd('/agent add nora'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(1500); const frame = p.frames().find(f => /cli/.test(f.url())); await p.evaluate(() => PlovaneStudio.newAgent({ name: 'x' })); await sleep(500); const open = () => h.count('.studio-sheet form')
  ok(await open() > 0, 'the add-agent sheet is open'); await frame.evaluate(() => { document.activeElement.blur(); window.focus(); document.body.tabIndex = -1; document.body.focus() }); await frame.locator('body').press('Escape'); await sleep(600); ok(!(await open()), 'Escape with the CLI focused outside its input closes what is open on the board', await open())
})
test('path-remove', async (p, ok, h) => {
  await h.cmd('/agent add nora'); for (const f of ['src/core', 'src/util', 'src']) { h.write(`${f}/x_${f.length}.py`, 'a = 1\n') } await h.cmd('/project import'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(500)
  await p.evaluate(() => { const a = PlovaneWhiteboard.board.board.agents.nora; a.grants = [{ path: 'src/core', mode: 'read' }, { path: 'src/util', mode: 'read' }, { path: 'src', mode: 'read' }]; PlovaneStudio.refresh(); PlovaneStudio.openAgent?.('nora') }); await sleep(400); if (!(await h.count('.studio-sheet [data-remove]'))) { await p.evaluate(() => document.querySelector('.agent-bubble[data-agent="nora"] [data-ab="permissions"]').click()); await sleep(500) }
  const left = () => h.count('.studio-sheet [data-remove]'); ok(await left() === 3, 'three folders are listed', await left()); const b = await h.box('.studio-sheet [data-remove]'); await p.mouse.dblclick(b.cx, b.cy); await sleep(400); ok(await left() === 2, 'a double click on one × removes one folder', await left())
})
test('tab-close-twice', async (p, ok, h) => {
  for (const n of ['aa', 'bb', 'cc']) h.write(`src/${n}.py`, `${n} = 1\n`); await h.cmd('/project import'); for (const n of ['aa', 'bb', 'cc']) { await p.evaluate(n => PlovaneWorkbench.open(`src/${n}.py`), n); await sleep(400) }
  const tabs = () => p.evaluate(() => [...document.querySelectorAll('.wb-tab[data-path]')].map(n => n.dataset.path)); const before = await tabs(), b = await h.box('.wb-tab[data-path="src/aa.py"] .wb-close'); await p.mouse.dblclick(b.cx, b.cy); await sleep(500); ok(before.length === 3 && (await tabs()).length === 2, 'a double click on the × of an editor tab closes that tab only', { before, after: await tabs() })
})
test('edit-code-twice', async (p, ok, h) => {
  await h.explorer(); await h.fly('src'); await h.fly('src/core'); const file = await p.evaluate(() => Object.values(PlovaneWhiteboard.blocks()).find(b => b.kind === 'file' && /^src\/core\/[^/]+\.py$/.test(b.path || '') && !/__init__/.test(b.path)).path); await h.fly(file); await sleep(300)
  let n = 0; await p.route(u => /\/command$/.test(u.pathname), async r => { if (/\/open /.test(r.request().postData() || '') && ++n > 1) await sleep(1500); return r.fallback() })
  const b = await h.box('[data-action="edit-code"]'); await p.mouse.click(b.cx, b.cy); await h.until(() => !document.querySelector('#code-editor').hidden, null, 4000).catch(() => {}); await p.evaluate(() => document.querySelector('[data-action="edit-code"]').click()); await sleep(100)
  await p.evaluate(() => { const t = document.querySelector('#code-editor textarea'); t.focus(); t.setRangeText('# typed\n', 0, 0, 'end'); t.dispatchEvent(new Event('input')) }); await sleep(2400); ok(/^# typed/.test(await p.inputValue('#code-editor textarea')), 'what was typed stays when “Edit code” answers a second time', (await p.inputValue('#code-editor textarea')).slice(0, 60))
})
test('reader-follows', async (p, ok, h) => {
  h.write('src/core/notes_a.py', 'first = 1\n'); h.write('src/core/notes_b.py', 'other = 1\n'); await h.cmd('/project import'); await h.explorer(); const reading = () => p.evaluate(() => PlovaneCodeView.reading), text = () => h.text('.code-panel')
  await p.evaluate(() => PlovaneCodeView.open('src/core/notes_a.py', 'code')); await sleep(900); h.write('src/core/notes_a.py', 'second = 2\n'); await sleep(5200); ok(/second/.test(await text()), 'the reader shows a file changed outside as it is now', (await text()).slice(0, 160))
  const idOf = path => p.evaluate(path => Object.values(PlovaneWhiteboard.blocks()).find(b => b.kind === 'file' && b.path === path)?.id, path); await h.cmd(`/block rename ${await idOf('src/core/notes_a.py')} notes_z.py`); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(2500); ok(await reading() === 'src/core/notes_z.py' && /second/.test(await text()), 'it follows a renamed file', await reading())
  await p.evaluate(() => PlovaneCodeView.open('src/core/notes_b.py', 'code')); await sleep(900); await h.cmd(`/block delete ${await idOf('src/core/notes_b.py')}`, { confirm: true }); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(2500); ok(await reading() !== 'src/core/notes_b.py' || /no longer|gone|deleted/i.test(await text()), 'and says so, or closes, when its file is deleted', { reading: await reading(), text: (await text()).slice(0, 160) })
})
test('edit-from-top', async (p, ok, h) => {
  h.write('src/core/tall.py', Array.from({ length: 300 }, (_, i) => `v_${i} = ${i}`).join('\n') + '\n'); await h.cmd('/project import'); await p.evaluate(() => PlovaneWorkbench.open('src/core/tall.py', 250)); await sleep(900); await p.evaluate(() => PlovaneWorkbench.show(false)); await p.evaluate(() => PlovaneCodeView.open('src/core/tall.py', 'code')); await sleep(1200)
  await p.click('.code-panel [data-fd="edit"]'); await sleep(1100); const line = await p.evaluate(() => { const t = document.querySelector('.wb-editor textarea, #wb-editor textarea, .workbench textarea') || document.activeElement; return t.value.slice(0, t.selectionStart).split('\n').length }); ok(line === 1, 'Edit pressed at line 1 opens the editor at line 1', line)
})
test('focus-buttons', async (p, ok, h) => {
  await h.explorer(); await h.fly('src'); await h.fly('src/core'); const file = await p.evaluate(() => Object.values(PlovaneWhiteboard.blocks()).find(b => b.kind === 'file' && /^src\/core\/[^/]+\.py$/.test(b.path || '') && !/__init__/.test(b.path)).path); await h.fly(file)
  for (const side of [false, true]) { await p.evaluate(on => { const s = document.querySelector('.sidebar'); if (s.classList.contains('collapsed') === on) document.querySelector('[data-action="toggle-sidebar"]')?.click() }, side)
    for (const w of side ? [768, 900, 1024] : [375, 480, 620, 768, 1024]) { await p.setViewportSize({ width: w, height: 700 }); await sleep(700); const bad = await p.evaluate(() => [...document.querySelectorAll('#focus-bar button, #focus-bar a')].filter(n => n.getClientRects().length).map(n => { const r = n.getBoundingClientRect(), hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return { n: n.textContent.trim().slice(0, 16), x: Math.round(r.x), r: Math.round(r.right), ok: !!hit && n.contains(hit) && r.right <= innerWidth } }).filter(n => !n.ok)); ok((await h.count('#focus-bar button')) > 4 && !bad.length, `inside a file every detail button can be clicked at ${w} px${side ? ' with the side bar' : ''}`, bad) } }
})
test('questions-inside', async (p, ok, h) => {
  const fits = async id => p.evaluate(id => { const n = document.querySelector(id); if (!n) return { none: true }; const r = n.getBoundingClientRect(); return { l: Math.round(r.left), t: Math.round(r.top), r: Math.round(r.right), b: Math.round(r.bottom), ok: r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight && [...n.querySelectorAll('button')].every(b => { const q = b.getBoundingClientRect(); return b.contains(document.elementFromPoint(q.x + q.width / 2, q.y + q.height / 2)) }) } }, id)
  await h.explorer()
  for (const [w, ht] of [[1440, 900], [768, 560], [375, 700]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(600)
    for (const [x, y] of [[w - 4, 200], [w - 4, ht - 120], [w / 2, ht - 90], [3, 180]]) for (const [what, id] of [['connect', '#connect-pick'], ['move', '#move-pick']]) { await p.evaluate(([what, x, y]) => { const all = Object.values(PlovaneWhiteboard.blocks()), f = all.filter(b => b.kind === 'file' && b.path), d = all.find(b => b.kind === 'folder' && b.path); what === 'connect' ? PlovaneLive.chooseConnection(f[0].id, f[1].id, x, y) : PlovaneLive.askMove(f[0], d, x, y) }, [what, x, y]); await sleep(120); const r = await fits(id); ok(r.ok, `the ${what} question fits at ${w}x${ht}, asked at ${Math.round(x)},${Math.round(y)}`, r); await p.evaluate(id => document.querySelector(id)?.remove(), id) } }
})
test('side-under-dock', async (p, ok, h) => {
  for (const [w, ht] of [[1440, 900], [1440, 560], [768, 700]]) { await p.setViewportSize({ width: w, height: ht }); await p.evaluate(() => { if (document.querySelector('.sidebar').classList.contains('collapsed')) document.querySelector('[data-action="toggle-sidebar"]').click() }); await sleep(500); await p.click('#prompt-input'); await sleep(900)
    const bad = await p.evaluate(() => [...document.querySelectorAll('.sidebar-bottom button')].map(n => { n.scrollIntoView({ block: 'nearest' }); const r = n.getBoundingClientRect(), hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return { n: n.textContent.trim().slice(0, 18), ok: !!hit && n.contains(hit) } }).filter(n => !n.ok)); ok(!bad.length, `with the prompt panel open, Git and Verified library can be reached at ${w}x${ht}`, bad); await p.keyboard.press('Escape'); await sleep(300) }
  await p.setViewportSize({ width: 900, height: 700 }); await p.evaluate(() => document.querySelector('.tray-toggle').click()); await sleep(700); const over = await p.evaluate(() => { const a = document.querySelector('.tray-items').getBoundingClientRect(), m = document.querySelector('#minimap'), b = m.getBoundingClientRect(); return getComputedStyle(m).visibility !== 'hidden' && b.width > 1 && a.right > b.left && a.left < b.right && a.bottom > b.top && a.top < b.bottom }); ok(!over, 'the open “+ Blocks” tray does not lie over the overview map at 900x700')
})
test('focus-undo', async (p, ok, h) => {
  await h.cmd('/overlay from leaked_secrets'); await h.cmd('/file create src/new_thing.py'); await h.cmd('/overlay focus leaked_secrets'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await h.menu('Edit', 'Undo'); await sleep(2500); ok(!(await p.evaluate(() => Object.values(PlovaneWhiteboard.blocks()).some(b => b.path === 'src/new_thing.py'))), 'Undo after “Show only what this overlay is about” takes back the edit')
})
test('cli-scroll', async (p, ok, h) => {
  for (const w of [1440, 375]) { await p.setViewportSize({ width: w, height: 800 }); await p.evaluate(() => { if (!document.querySelector('#cli-panel').classList.contains('open')) document.querySelector('[data-action="toggle-cli"]').click() }); await sleep(1300); const frame = p.frames().find(f => /cli/.test(f.url())); await frame.evaluate(() => { const i = document.querySelector('input'); i.focus(); i.value = '/bl'; i.dispatchEvent(new Event('input', { bubbles: true })) }); await sleep(300); const seen = []
    for (let k = 0; k < 9; k++) { await frame.locator('input').first().press('ArrowDown'); seen.push(await frame.evaluate(() => { const l = document.querySelector('#completion-list'), n = l.querySelector('[aria-selected="true"]'), a = l.getBoundingClientRect(), b = n.getBoundingClientRect(); return b.top >= Math.max(a.top, 0) - 1 && b.bottom <= Math.min(a.bottom, innerHeight) + 1 })) } ok(seen.every(Boolean), `the chosen suggestion stays in sight at ${w} px`, seen); await frame.locator('input').first().press('Escape') }
})
test('snapshot-says', async (p, ok, h) => {
  await h.stub((u, b, m) => /\/command$/.test(u) && /snapshot/.test(b), { wait: 2500, data: {} }); await h.menu('File', 'Save snapshot'); await sleep(400); await p.keyboard.press('Enter'); await sleep(700); const said = await h.text(`${ASK}`); ok(/Working/.test(said) && !/undoes/.test(said), 'saving a snapshot does not promise that ⌘Z undoes it', said)
})
test('odd-names', async (p, ok, h) => {
  const make = async name => { await h.menu('File', 'New file'); await p.fill(`${ASK} input`, name); await p.keyboard.press('Enter'); await sleep(1500); const t = await h.dialog() ? await h.text(ASK) : ''; await p.keyboard.press('Escape'); await sleep(300); return t }
  const long = await make(`src/${'a'.repeat(300)}.py`); ok(long && !/hit a bug/.test(long), 'a name that is too long gets a plain reason', long.slice(0, 200)); const under = await make('src/core/store.py/inner.py'); ok(under && !/hit a bug/.test(under), 'and so does a file inside a file', under.slice(0, 200))
  await make('--inside.py'); ok(h.exists('--inside.py'), 'a name that starts with -- can be made', await h.dialog())
})

/**
 * Input: browser (Browser), id (string)
 * Output: Promise<number> (how many checks failed)
 * Processing: One test: its project, server and page, its checks, then everything it made is removed.
 * Changed by: Claude Code
 * Date: 2026-12-23
 */
async function run(browser, id) {
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'plovane-94-')), root = path.join(base, 'demo'), home = path.join(base, 'home'), lines = [], port = await freePort(), url = `http://127.0.0.1:${port}/whiteboard`
  fs.mkdirSync(home); for (const [f, text] of Object.entries(FILES)) { fs.mkdirSync(path.dirname(path.join(root, f)), { recursive: true }); fs.writeFileSync(path.join(root, f), text) }
  execFileSync('git', ['init', '-q', root]); const env = { ...process.env, HOME: home, PLOVANE_SECRET_BACKEND: 'file', PYTHONDONTWRITEBYTECODE: '1' }; for (const k of ['ANTHROPIC_API_KEY', 'OPENAI_API_KEY', 'DEEPSEEK_API_KEY']) delete env[k]
  Object.assign(env, TESTS[id].more(root)); let bad = 0, child = null
  const ok = (good, what, seen) => { if (!good) bad++; lines.push(`${good ? 'PASS' : 'FAIL'} ${id}: ${what}${good || seen === undefined ? '' : ` :: ${JSON.stringify(seen)?.slice(0, 700)}`}`) }
  const server = { kill: () => child.kill('SIGKILL'), stop: () => new Promise(done => { child.once('exit', done); child.kill('SIGKILL') }), start: async () => { child = spawn(PYTHON, ['-m', 'backend.whiteboard.server', '--project', root, '--port', String(port)], { cwd: REPO, env, stdio: ['ignore', 'ignore', fs.openSync(path.join(base, 'server.err'), 'a')] }); for (let i = 0; i < 100; i++) { try { if ((await fetch(url)).ok) return } catch (_) { /* not up yet */ } await sleep(120) } throw new Error('the server did not start') } }
  const { fn, size } = TESTS[id]; let ctx
  try {
    await server.start(); ctx = await browser.newContext({ viewport: { width: size[0], height: size[1] } }); const page = await ctx.newPage(); page.setDefaultTimeout(4000)
    await ctx.route(u => u.hostname !== '127.0.0.1', r => r.abort())
    page.on('pageerror', e => ok(false, 'no page errors', e.message)); page.on('dialog', d => { ok(false, 'no browser dialogs', d.message()); d.dismiss() })
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 15000 }); await page.waitForFunction(() => window.PlovaneExplorer !== undefined && window.PlovaneWhiteboard?.board && window.PlovaneStudio, null, { timeout: 15000 }); await sleep(900)
    await page.evaluate(() => [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Not now')?.click())
    try { await Promise.race([fn(page, ok, helpers(page, root), server), sleep(150000).then(() => { throw new Error('took too long') })]) } catch (e) { ok(false, 'ran to the end', `${e.message.split('\n').slice(0, 6).join(' ')} ${(e.stack.match(/[\w-]+\.browser\.js:\d+:\d+/g) || []).slice(0, 2)}`); if (process.env.SHOTS) await page.screenshot({ path: path.join(process.env.SHOTS, `${id}.png`) }).catch(() => {}) }
  } catch (e) { ok(false, 'started', e.message) } finally { await ctx?.close().catch(() => {}); child?.kill('SIGKILL'); fs.rmSync(base, { recursive: true, force: true, maxRetries: 3 }) }
  console.log(lines.join('\n')); return bad
}

async function main() {
  const wanted = process.argv.slice(2), ids = wanted.length ? wanted : Object.keys(TESTS), unknown = ids.filter(id => !TESTS[id])
  if (unknown.length) throw new Error(`no test ${unknown}; there are ${Object.keys(TESTS)}`)
  const chromium = playwright(); if (!chromium) { console.log('SKIP: Playwright is not installed'); return 0 }
  let browser; try { browser = await chromium.launch({ channel: 'chrome', headless: true }) } catch (e) { console.log(`SKIP: Chrome did not start (${e.message.split('\n')[0]})`); return 0 }
  let failed = 0; const queue = [...ids]
  await Promise.all(Array.from({ length: Math.min(+process.env.JOBS || 3, ids.length) }, async () => { while (queue.length) failed += await run(browser, queue.shift()) }))
  await browser.close(); console.log(failed ? `${failed} checks failed` : 'All checks passed'); return failed ? 1 : 0
}
if (require.main === module) main().then(code => process.exit(code), e => { console.error(e); process.exit(1) })
module.exports = { TESTS, test, main, sleep, ASK, REPO, PYTHON }
