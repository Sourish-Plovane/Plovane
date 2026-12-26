/*
Input: node frontend/whiteboard/tests/whiteboard-bugs.browser.js [test ...]; the same settings as issue-94.browser.js
Output: one PASS or FAIL line per check; exit code 1 when any failed. "SKIP" and 0 without Chrome or Playwright
Processing: Real clicks, drags and key presses in Chrome for whiteboard bugs found after issue #94, one test per bug,
  on the servers, throwaway projects and helpers of issue-94.browser.js
Changed by: Claude Code
Date: 2026-12-24
*/
const { TESTS, test, main, sleep, ASK, REPO, PYTHON } = require('./issue-94.browser.js')
for (const id of Object.keys(TESTS)) delete TESTS[id] // only this file's tests run here

const { execFileSync } = require('child_process'), fs = require('fs'), path = require('path')

// --- tests ---

/**
 * Input: p (Page), path (string: a block's path or name)
 * Output: Promise<{x, y} | null>
 * Processing: A point on that block's card or tile that nothing covers, so a test can press it as a person would.
 * Changed by: Claude Code
 * Date: 2026-12-24
 */
const spotOn = (p, path) => p.evaluate(path => {
  const all = PlovaneWhiteboard.blocks()
  for (const n of document.querySelectorAll('#blocks [data-block], #blocks [data-tile]')) {
    const b = all[n.dataset.block || n.dataset.tile]; if (!b || (b.path !== path && b.name !== path)) continue
    const r = n.getBoundingClientRect()
    for (const fy of [.08, .15, .3, .5, .7, .9]) for (const fx of [.5, .2, .1, .8, .9]) { const x = r.x + r.width * fx, y = r.y + r.height * fy, t = document.elementFromPoint(x, y); if (t && n.contains(t) && !t.closest('button,.conn-dot')) return { x, y } }
  }
  return null
}, path)
const press = async (p, path, times = 1) => { const at = await spotOn(p, path); if (!at) throw new Error(`nothing to press for ${path}`); await p.mouse.click(at.x, at.y, { clickCount: times }); await sleep(times > 1 ? 1400 : 700) }
const level = p => p.evaluate(() => { const all = PlovaneWhiteboard.blocks(), name = id => all[id]?.path || all[id]?.name || null; return { focus: name(PlovaneWhiteboard.focus), trail: document.querySelector('#breadcrumbs').innerText.replace(/\s+/g, ' ').trim(), cards: [...document.querySelectorAll('#blocks .nest-card')].map(n => name(n.dataset.block)), toast: document.querySelector('#toast')?.textContent } })
const bar = (p, action) => p.click(`#focus-bar [data-action="${action}"]`).then(() => sleep(1300))
const subOf = async (p, h, path) => { await h.explorer(); await h.fly(path); await bar(p, 'make-subboard') }
const popupAt = p => p.evaluate(() => { const q = document.querySelector('#selection-popup'), r = q.getBoundingClientRect(); return q.classList.contains('show') ? { x: r.x, y: r.y, b: r.bottom } : null })
const panelShown = p => p.evaluate(() => { const o = document.querySelector('.op-panel'); return o.classList.contains('show') ? o.querySelector('h3')?.innerText : null })

// --- levels and sub-whiteboards ---

// A sub-whiteboard turned into the whole project after a resize, opening the side bar or a reload, and stayed that way.
test('a1-sub-stays', async (p, ok, h) => {
  await subOf(p, h, 'src'); const same = l => l.focus === 'src' && !l.cards.includes('tests') && l.cards.includes('src/core')
  const first = await level(p); ok(same(first), 'the sub-whiteboard shows its folder', first)
  await p.setViewportSize({ width: 1300, height: 840 }); await sleep(900); let l = await level(p); ok(same(l), 'after a window resize', l)
  await h.side(); await sleep(600); l = await level(p); ok(same(l), 'after opening the side bar', l)
  await p.reload(); await p.waitForFunction(() => document.querySelectorAll('#blocks .nest-card').length); await sleep(1800); l = await level(p); ok(same(l), 'after a reload', l)
  await bar(p, 'zoom-up'); l = await level(p); ok(l.focus === 'src' || l.focus === null, 'Up leaves it', l)
  await h.fly('src'); await bar(p, 'open-subboard'); l = await level(p); ok(same(l) && /▦ src$/.test(l.trail), 'opened again', l)
}, [1440, 900])

// A view saved with the whole project under a sub-whiteboard's name kept that sub-whiteboard unusable for good.
test('a1-sub-repaired', async (p, ok, h) => {
  await subOf(p, h, 'src'); await bar(p, 'zoom-up')
  await p.evaluate(() => { const key = Object.keys(localStorage).find(k => k.startsWith('plovane-boards:')), b = JSON.parse(localStorage.getItem(key)), id = b.list.find(x => x.root).id; b.views[id] = { stack: [{ id: null, w: 1600, h: 900 }], scale: .5, x: 0, y: 0 }; localStorage.setItem(key, JSON.stringify(b)) })
  await p.reload(); await p.waitForFunction(() => document.querySelectorAll('#blocks .nest-card').length); await sleep(1500)
  await h.fly('src'); await bar(p, 'open-subboard'); const l = await level(p); ok(l.focus === 'src' && !l.cards.includes('tests'), 'a broken saved view is put right', l)
  await p.click('.board-tab.explorer button'); await sleep(1200); const t = await level(p); ok(t.focus === null && t.cards.includes('tests') && !t.trail, 'its own tab leads out of a sub-whiteboard', t)
})

// After following a link in the panel, the bar named the new file while its buttons acted on the one clicked before.
test('a2-bar-acts-on-shown', async (p, ok, h) => {
  const asked = await h.stub((u, b) => /blocks generate/.test(b), { error: { code: 'X', message: 'no' } })
  await h.explorer(); await h.fly('src/core'); await press(p, 'src/core/store.py')
  await p.click('.op-panel [data-op-go]:has-text("routes.py")'); await sleep(1300); await p.click('.op-panel [data-op-close]'); await sleep(300)
  const name = await h.text('#focus-bar .crumb.current'); await bar(p, 'generate-blocks'); ok(/routes\.py/.test(name) && /src\/api\/v1\/routes\.py/.test(asked[0] || ''), 'AI blocks asks for the file shown', { name, asked })
  await bar(p, 'edit-code'); const path = await h.text('#code-editor .editor-path'); ok(path === 'src/api/v1/routes.py', 'Edit code opens the file shown', path)
  await p.keyboard.type('# mine\n'); await p.click('[data-action="editor-save"]'); await sleep(1300)
  ok(/^# mine/.test(h.read('src/api/v1/routes.py')) && !/# mine/.test(h.read('src/core/store.py')), 'what is typed is saved in the file shown', h.read('src/core/store.py').slice(0, 30))
})

// Inside a sub-whiteboard, choosing a file in the panel left the board where it was; one outside it could not be reached.
test('a4-sub-go-to', async (p, ok, h) => {
  await subOf(p, h, 'src'); await press(p, 'src/core'); await p.click('.op-panel [data-op-go]:has-text("half.py")'); await sleep(1300)
  let l = await level(p); ok(l.focus === 'src/core/half.py' && /▦ src › .*core › half\.py/.test(l.trail), 'a file inside is gone to', l)
  await p.click('.op-panel [data-op-zoom]'); await sleep(1200); l = await level(p); ok(l.focus === 'src/core/half.py', 'Zoom in in its panel', l)
  await h.fly('src/core'); await press(p, 'src/core/store.py'); await p.click('.op-panel [data-op-go]:has-text("routes.py")'); await sleep(1300)
  l = await level(p); ok(l.focus === 'src/api/v1/routes.py', 'a link to another folder of it', l)
  await h.fly('src'); l = await level(p); ok(l.focus === 'src' && /▦ src$/.test(l.trail), 'its own folder is its top', l)
  await h.fly('tests/test_store.py'); l = await level(p); ok(l.focus === 'tests/test_store.py' && !/▦ src/.test(l.trail) && /Back to File explorer/.test(l.toast), 'a file outside it is shown on the whiteboard around it', l)
})

// Deleting the folder of the open sub-whiteboard said the project had no files.
test('a12-sub-folder-gone', async (p, ok, h) => {
  await subOf(p, h, 'src'); await press(p, 'src/web', 2); await bar(p, 'make-subboard')
  await h.cmd('/block delete src/web', { confirm: true }); await sleep(1500)
  let l = await level(p); ok(!h.exists('src/web/orders.js') && l.cards.includes('src/core') && !(await h.count('#blocks .nest-empty.big')) && /▦ src$/.test(l.trail), 'the whiteboard around it is shown', l)
  await h.key('Control+Shift+Space'); await sleep(900); const cards = await p.evaluate(() => [...document.querySelectorAll('#mc-grid .mc-card')].map(n => n.getAttribute('aria-label'))); ok(cards.includes('Open src') && !cards.includes('Open web'), 'it is not offered any more', cards)
  await p.keyboard.press('Escape'); await sleep(300); await h.undo(); await h.fly('src/web'); await bar(p, 'open-subboard'); l = await level(p); ok(l.focus === 'src/web' && l.cards.includes('src/web/orders.js'), 'undo brings it back', l)
  await h.cmd('/block delete src', { confirm: true }); await sleep(1500); l = await level(p); ok(l.focus === null && l.cards.includes('tests'), 'when the folders around it go too, the whole project is shown', l)
})

// Deleting the open sub-whiteboard in the overview left its folder on screen as if it were the whole project.
test('a12-sub-deleted', async (p, ok, h) => {
  await subOf(p, h, 'src'); await p.evaluate(() => { window.confirm = () => true }); await h.key('Control+Shift+Space'); await sleep(900)
  await p.click('#mc-grid .mc-del'); await sleep(900); await p.keyboard.press('Escape'); await sleep(600)
  const l = await level(p); ok(l.focus === 'src' && !/▦/.test(l.trail), 'the board it was made from is shown', l)
  await bar(p, 'zoom-up'); const up = await level(p); ok(up.cards.includes('tests'), 'and Up goes on from there', up)
})

// A sub-whiteboard offered to open itself, and called the File explorer "Main whiteboard".
test('a13-sub-names', async (p, ok, h) => {
  await subOf(p, h, 'src'); const l = await level(p)
  ok(!(await h.count('#focus-bar [data-action="open-subboard"], #focus-bar [data-action="make-subboard"]')), 'no button for the whiteboard already open', await h.text('#focus-bar'))
  ok(/▦ File explorer › ▦ src$/.test(l.trail), 'the trail names the board it came from', l.trail)
  await bar(p, 'zoom-up'); const t = await h.toast(); ok(/Back to File explorer/.test(t), 'and so does the message', t)
  ok(await h.count('#focus-bar [data-action="open-subboard"]'), 'outside it the button is there')
})

// --- the selected block ---

// The actions and the panel of a deleted block stayed open with buttons that did nothing.
test('a5-gone-block', async (p, ok, h) => {
  await h.cmd('/block add service alpha'); await press(p, 'alpha'); ok(await popupAt(p) && await panelShown(p) === 'alpha', 'clicked: both are open')
  await h.cmd('/block delete alpha', { confirm: true }); ok(!await popupAt(p), 'deleted: the actions close', await popupAt(p)); ok(await h.until(() => !document.querySelector('.op-panel.show'), null, 3000), 'and so does the panel')
  await h.cmd('/block add service beta'); await press(p, 'beta'); await h.undo(); ok(!await popupAt(p) && await h.until(() => !document.querySelector('.op-panel.show'), null, 3000), 'the same when undo takes the block away', await panelShown(p))
  await h.explorer(); await h.fly('src'); await press(p, 'src/web'); require('fs').rmSync(`${h.root}/src/web`, { recursive: true })
  ok(await h.until(() => !document.querySelector('.op-panel.show') && !document.querySelector('#selection-popup.show'), null, 12000), 'and when its folder is deleted on disk', [await popupAt(p), await panelShown(p)])
})

// The actions stayed where they were when their block moved, right above another block.
test('a6-popup-follows', async (p, ok, h) => {
  const near = async (name, what) => { const q = await popupAt(p), id = await h.id(name), c = await h.box(`#blocks [data-block="${id}"]`); ok(!q || (Math.abs(q.x - Math.max(8, c.x)) < 60 && q.b <= c.y + 14 && c.y - q.b < 30), what, { q, c }); return q }
  await h.cmd('/block add service alpha'); await h.cmd('/block add service beta'); await press(p, 'beta')
  for (const n of ['gamma', 'delta', 'eps', 'zeta']) await h.cmd(`/block add service ${n}`)
  await sleep(500); ok(await near('beta', 'blocks added: the actions are above their block'), 'and still open')
  await h.explorer(); await h.fly('src'); await press(p, 'src/core'); const at = await spotOn(p, 'src/core'); await p.mouse.move(at.x, at.y)
  for (let i = 0; i < 3; i++) { await p.mouse.wheel(0, 100); await sleep(150) }
  await sleep(700); await near('src/core', 'zoomed out: above the card')
  await h.fly('src/core'); ok(!await popupAt(p), 'closed on another level')
})

// A change that came while the mouse was over the panel was never shown there.
test('a11-panel-catches-up', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/core'); await press(p, 'src/core/half.py'); const o = await h.box('.op-panel'); await p.mouse.move(o.cx, o.y + 60)
  await h.cmd(`/block rename ${await h.id('src/core/half.py')} third.py`); await sleep(2000); ok(/half/.test(await panelShown(p)), 'not redrawn under the mouse', await panelShown(p))
  await p.mouse.move(400, 500); ok(await h.until(() => /third/.test(document.querySelector('.op-panel.show h3')?.innerText || ''), null, 3500), 'redrawn once the mouse has left', await panelShown(p))
})

// The clicked block lost its outline a moment later at the top of a board.
test('a9a-outline-stays', async (p, ok, h) => {
  const marked = () => p.evaluate(() => [...document.querySelectorAll('#blocks .nest-card.selected')].map(n => PlovaneWhiteboard.blocks()[n.dataset.block]?.name))
  await h.cmd('/block add service alpha'); await h.cmd('/block add service beta'); await press(p, 'alpha'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(500); let m = await marked(); ok(m.join() === 'alpha', 'on the main board', m)
  const v = await h.box('#canvas-viewport'); await p.mouse.click(v.x + 6, v.cy); await sleep(400); m = await marked(); ok(!m.length, 'a click beside it takes the outline away', m)
  await h.explorer(); const card = await p.evaluate(() => { const n = document.querySelector('#blocks .nest-card'); return PlovaneWhiteboard.blocks()[n.dataset.block].path }); await press(p, card); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(500); m = await marked(); ok(m.length === 1, 'at the top of the File explorer', { card, m })
})

// --- code and camera ---

// "Line by line" showed no line of a file that has functions; the English stayed beside code that had changed.
test('a7-line-by-line', async (p, ok, h) => {
  const seen = () => p.evaluate(() => ({ boxes: document.querySelectorAll('#blocks .nest-code').length, cards: document.querySelectorAll('#blocks .nest-card').length, en: [...document.querySelectorAll('#blocks .nest-code .en')].filter(n => n.textContent).length }))
  const degree = d => p.click(`#focus-bar [data-degree="${d}"]`).then(() => sleep(1800))
  for (const path of ['src/core/store.py', 'src/web/orders.js']) {
    await h.explorer(); await h.fly(path); await h.until(() => document.querySelectorAll('#blocks .nest-card').length); await degree('lines'); const s = await seen(); ok(s.boxes === 1 && s.en > 2 && !s.cards, `${path}: English beside its lines`, s)
    const box = await h.box('#blocks .nest-code'), frame = await h.box('#canvas-viewport'); ok(box.x >= frame.x && box.r <= frame.r + 1 && box.b <= frame.b, 'and it fits the window', { box, frame })
  }
  await degree(1); let s = await seen(); ok(s.cards && !s.boxes, 'Functions shows the functions again', s)
  await degree('lines'); await p.click('#focus-bar [data-action="split-functions"]'); await sleep(1800); s = await seen(); ok(s.cards && !s.boxes, 'so does the ƒ Functions button', s)
})

// English that takes two lines pushed the end of the file out of reach.
test('a7-line-by-line-end', async (p, ok, h) => {
  const code = h.read('src/core/long_file.py').split('\n').slice(0, -1), said = 'A sentence the AI wrote about this line. '.repeat(5)
  await h.stub((u, b) => /translate/.test(b), { data: { result: { lines: code.map((c, i) => ({ line: i + 1, code: c, english: c.trim() ? said : null, source: c.trim() ? 'cache' : 'blank' })) } } })
  await h.explorer(); await h.fly('src/core/long_file.py'); await p.click('#focus-bar [data-degree="lines"]'); await sleep(2500); const v = await h.box('#canvas-viewport'); await p.mouse.move(v.cx, v.cy)
  for (let i = 0; i < 12; i++) { await p.mouse.wheel(0, 3000); await sleep(40) }
  await sleep(400); const rows = await p.evaluate(() => { const h = [...document.querySelectorAll('#blocks .nest-code > div')].map(n => n.offsetHeight), one = Math.min(...h); return h.filter(x => x > one * 1.5).length }), last = await p.evaluate(() => { const n = [...document.querySelectorAll('#blocks .nest-code > div')].pop(), r = n.getBoundingClientRect(); return { text: n.innerText, b: r.bottom, h: r.height } }); await p.screenshot({ path: `${process.env.SHOTS}/a7-end.png` })
  ok(rows > 30, 'some lines take two rows', rows); ok(last.b <= v.b + 1, 'the last line can be scrolled to', { last, v })
})

// The English of the old lines stayed beside the new ones after the file changed.
test('a8-lines-follow-code', async (p, ok, h) => {
  const rows = () => p.evaluate(() => [...document.querySelectorAll('#blocks .nest-code > div')].map(n => [n.querySelector('.code-text')?.textContent || n.textContent, n.querySelector('.en')?.textContent || '']))
  await h.explorer(); await h.fly('src/web/limits.js'); await p.click('#focus-bar [data-degree="lines"]'); await sleep(1500); let r = await rows(); ok(/LIMIT/.test(r[0]?.[1]), 'English beside the line', r)
  h.write('src/web/limits.js', '// only a comment\nexport const TOP = 3\n'); await h.until(() => /only a comment/.test(document.querySelector('#blocks .nest-code')?.innerText || ''), null, 12000); await sleep(1200)
  r = await rows(); ok(!/LIMIT/.test(r.map(x => x[1]).join()) && /TOP/.test(r[1]?.[1]), 'changed on disk: the English is of the new lines', r)
  await bar(p, 'edit-code'); await p.fill('#code-editor textarea', 'export const LAST = 9\n'); await p.click('[data-action="editor-save"]'); await sleep(2000); r = await rows(); ok(/LAST/.test(r[0]?.[1]), 'saved on the board: the same', r)
})

// A zoom made with + was lost when the side bar opened.
test('a9b-zoom-kept', async (p, ok, h) => {
  await h.explorer(); await h.fly('src'); for (let i = 0; i < 2; i++) { await p.click('.zoom-controls [data-action="zoom-in"]'); await sleep(500) }
  const was = (await h.view()).scale; await h.menu('Window', 'side bar'); await sleep(900); const now = (await h.view()).scale; ok(Math.abs(now - was) < .01, 'the zoom stays', { was, now })
})

// With "Space + drag", dragging from a block picked the block up, and Space stuck after switching windows.
test('a10-space-drag', async (p, ok, h) => {
  await p.evaluate(() => localStorage.setItem('plovane-whiteboard-preferences', JSON.stringify({ panMode: 'space' }))); await p.reload(); await sleep(1500)
  await h.explorer(); await h.fly('src')
  const drag = async at => { const a = await h.view(); await p.mouse.move(at.x, at.y); await p.mouse.down(); await p.mouse.move(at.x + 50, at.y + 50, { steps: 4 }); const ghost = await h.count('#move-ghost, #drag-line'); await p.mouse.move(at.x + 100, at.y + 60, { steps: 4 }); await p.mouse.up(); await sleep(400); const b = await h.view(); return { dx: Math.round(b.x - a.x), ghost } }
  await p.evaluate(() => document.activeElement?.blur?.()); await p.keyboard.down('Space'); let d = await drag(await spotOn(p, 'src/core')); ok(d.dx === 100 && !d.ghost, 'Space + drag on a block moves the board', d)
  await p.evaluate(() => dispatchEvent(new Event('blur'))); const v = await h.box('#canvas-viewport'); d = await drag({ x: v.x + 6, y: v.cy }); ok(d.dx === 0, 'Space let go in another window is not held any more', d); await p.keyboard.up('Space')
  d = await drag(await spotOn(p, 'src/core')); ok(d.dx === 0 && d.ghost, 'without Space a drag still picks the block up', d); await p.keyboard.press('Escape')
  await p.click('.board-tab.main button'); await sleep(900); await h.cmd('/block add service alpha'); const at = await spotOn(p, 'alpha'); await p.mouse.move(at.x, at.y); await p.mouse.wheel(0, -200); await sleep(700)  // the dots show once a card is big enough
  const dot = await h.box(`#blocks [data-block="${await h.id('alpha')}"] .conn-dot.bottom`); await p.keyboard.down('Space'); d = await drag({ x: dot.cx, y: dot.cy }); await p.keyboard.up('Space'); ok(d.dx === 100 && !d.ghost, 'Space + drag from a connector dot moves the board too', d)
})

// ---------------------------------------------------------- Reading and editing code (round 1, scout B) -----

const BOX = '.wb-input', ZOOMED = '#code-editor textarea', STORE = 'src/core/store.py', LIMITS = 'src/web/limits.js', HALF = 'src/core/half.py'

/**
 * Input: p (Page), h (object: helpers), f (string: a file), clicks (number: 1 reads it, 2 edits it), wait (number: ms)
 * Output: Promise<void>
 * Processing: Open a file as a person does: its folders and then its row in the Files side bar.
 * Changed by: Claude Code
 * Date: 2026-12-24
 */
async function openFile(p, h, f, clicks = 2, wait = 700) {
  await h.side('files')
  for (const d of f.split('/').slice(0, -1).map((_, i, a) => a.slice(0, i + 1).join('/'))) { const row = `.wb-row.wb-dir[data-path="${d}"]`; await p.waitForSelector(row); if (await p.getAttribute(row, 'aria-expanded') !== 'true') { await p.click(row); await sleep(120) } }
  await p.click(`.wb-file[data-path="${f}"]`, { clickCount: clicks }); await sleep(wait)
}

/**
 * Input: p (Page), h (object: helpers), f (string: a file)
 * Output: Promise<void>
 * Processing: Zoom to a file on the File explorer board and press its Edit code button.
 * Changed by: Claude Code
 * Date: 2026-12-24
 */
async function openZoomed(p, h, f) {
  await h.fly(f); await p.locator('[data-action="edit-code"]:visible').first().click()
  await h.until(() => !document.querySelector('#code-editor').hidden); await sleep(300); await p.focus(ZOOMED)
}

const toTop = async (p, box = BOX) => { await p.focus(box); await p.keyboard.press('Meta+ArrowUp') }
const toEnd = async (p, box = BOX) => { await p.focus(box); await p.keyboard.press('Meta+ArrowDown') }
const tabClick = (p, f) => p.click(`.wb-tab[data-path="${f}"] > span:nth-of-type(2)`)
const tabsOpen = p => p.evaluate(() => [...document.querySelectorAll('.wb-tab[data-path]')].map(n => n.dataset.path))
const place = p => p.evaluate(() => { const t = document.querySelector('.wb-input'); return [t.selectionStart, t.selectionEnd, Math.round(document.querySelector('.wb-scroll').scrollTop)] })
const status = h => h.text('.wb-status')
const answer = (p, yes) => { const asked = []; p.removeAllListeners('dialog'); p.on('dialog', d => { asked.push(d.message()); yes ? d.accept() : d.dismiss() }); return asked }

// A file that could not be read opened as an empty page that could be typed in, and saving that replaced the whole file.
test('b1-not-read', async (p, ok, h, server) => {
  await openFile(p, h, STORE, 1, 900); const was = h.read(STORE); await server.stop(); await p.click('.code-panel [data-fd="edit"]'); await sleep(900)
  ok(/Can.t reach/.test(await h.text('.wb-notice')) && !/No changes|Saved/.test(await status(h)), 'the tab says the file could not be read', [await h.text('.wb-notice'), await status(h)])
  await p.click(BOX, { position: { x: 60, y: 15 } }); await p.keyboard.type('# note\n'); await p.keyboard.press('Tab'); await p.keyboard.press('Meta+s'); ok(await p.inputValue(BOX) === '', 'and nothing can be typed in it', await p.inputValue(BOX))
  await server.start(); ok(await h.until(() => /load_orders/.test(document.querySelector('.wb-input').value), null, 12000), 'the text comes by itself when the server is back'); ok(!(await h.text('.wb-notice')), 'and the notice goes'); ok(h.read(STORE) === was, 'the file is as it was')
  await toTop(p); await p.keyboard.type('# note\n'); await p.keyboard.press('Meta+s'); await sleep(900); ok(h.read(STORE) === '# note\n' + was, 'then it can be edited and saved', h.read(STORE)?.slice(0, 40))
})

// The same with one lost reply; "Reload from disk" and a second double-click read the file too.
test('b1-try-again', async (p, ok, h) => {
  const was = h.read(LIMITS); await h.stub((u, b) => /"code.open"/.test(b), (b, n) => n < 2 ? { abort: true } : { through: true }); await openFile(p, h, LIMITS, 2, 300)
  ok(await p.inputValue(BOX) === '' && await p.$eval(BOX, n => n.readOnly), 'a lost reply leaves the tab closed to typing'); await p.click('.wb-notice [data-wb="reload"]'); await sleep(500); ok(await p.inputValue(BOX) === was && !(await p.$eval(BOX, n => n.readOnly)) && !(await h.text('.wb-notice')), 'Reload from disk reads it', await p.inputValue(BOX))
  await p.unrouteAll(); let n = 0; await h.stub((u, b) => /"code.open"/.test(b) && b.includes('half') && n++ < 1, { abort: true }); await openFile(p, h, HALF, 2, 300); await openFile(p, h, HALF, 2, 500); ok(await p.inputValue(BOX) === h.read(HALF), 'so does opening it again')
})

// Text typed while a save ran was marked as saved, and closing the tab then lost it without a question.
test('b2-typed-while-saving', async (p, ok, h) => {
  await openFile(p, h, LIMITS); await toTop(p); await h.stub((u, b) => /"file.save"/.test(b), { wait: 700, through: true }); await p.keyboard.type('// first\n'); await p.keyboard.press('Meta+s'); await p.keyboard.type('// second\n', { delay: 20 }); await sleep(1300)
  ok(/Unsaved/.test(await status(h)) && !h.read(LIMITS).includes('second'), 'text typed after ⌘S is unsaved', await status(h)); await sleep(4500); ok(/Unsaved/.test(await status(h)) && !(await h.text('.wb-notice')), 'and stays so, with no false notice', [await status(h), await h.text('.wb-notice')])
  const asked = answer(p, false); await p.click('.wb-tab.active .wb-close'); await sleep(300); ok(asked.length === 1 && (await tabsOpen(p)).length === 1, 'closing the tab asks first', asked)
  await p.focus(BOX); await p.keyboard.press('Meta+s'); await sleep(1300); ok(h.read(LIMITS).startsWith('// first\n// second\n') && /Saved/.test(await status(h)), 'a second ⌘S saves it', h.read(LIMITS))
})

// ⌘S pressed again while the first save ran was refused as "changed on disk", though nobody else had changed the file.
test('b2-save-twice', async (p, ok, h) => {
  await openFile(p, h, LIMITS); await toTop(p); await h.stub((u, b) => /"file.save"/.test(b), { wait: 600, through: true }); await p.keyboard.type('// one\n'); await p.keyboard.press('Meta+s'); await p.keyboard.type('// two\n'); await p.keyboard.press('Meta+s'); await sleep(2200)
  ok(h.read(LIMITS).startsWith('// one\n// two\n') && /✓ Saved/.test(await status(h)) && !(await h.text('.wb-notice')), '⌘S twice saves what was typed in between', { disk: h.read(LIMITS), status: await status(h), notice: await h.text('.wb-notice') })
})

// Saving a file in another encoding, or an image, replaced every byte the editor could not show.
test('b3-not-utf8', async (p, ok, h) => {
  const latin = Buffer.from('# Menu du caf\xe9\nDISH = "cr\xe8me"\n', 'latin1'), png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64')
  const files = { 'src/core/menu.py': latin, 'docs/logo.png': png }, bytes = f => fs.readFileSync(path.join(h.root, f)); for (const [f, b] of Object.entries(files)) fs.writeFileSync(path.join(h.root, f), b)
  await h.explorer(); await h.cmd('/project import')
  for (const [f, was] of Object.entries(files)) {
    await openFile(p, h, f); await toEnd(p); await p.keyboard.type('X = 1\n'); await p.keyboard.press('Tab'); await p.focus(BOX); await p.keyboard.press('Meta+s'); await sleep(700)
    ok(bytes(f).equals(was), `${f} keeps its bytes`, bytes(f).toString('hex').slice(0, 80)); ok(/not plain UTF-8/.test(await h.text('.wb-notice')) && /Read only/.test(await status(h)) && !/UTF-8/.test(await status(h)), `and the editor says why ${f} cannot be edited`, [await h.text('.wb-notice'), await status(h)])
  }
  await tabClick(p, 'src/core/menu.py'); await sleep(200); const asked = answer(p, true); await p.click('.wb-notice [data-wb="reload"]'); await sleep(500); ok(/not plain UTF-8/.test(await h.text('.wb-notice')) && await p.$eval(BOX, n => n.readOnly), 'reading it again changes nothing'); await p.click('.wb-tab.active .wb-close'); await sleep(200); ok(!asked.length, 'closing it does not ask', asked)
  await p.click('.wb-tab.wb-board'); await openZoomed(p, h, 'src/core/menu.py'); await toEnd(p, ZOOMED); await p.keyboard.type('T = 1\n'); await p.keyboard.press('Meta+s'); await sleep(900); ok(bytes('src/core/menu.py').equals(latin), 'the zoomed-in editor keeps the bytes too', bytes('src/core/menu.py').toString('hex').slice(0, 80)); await sleep(4500); ok(/not plain UTF-8/.test(await h.text('#code-editor .editor-notice')), 'and goes on saying why', await h.text('#code-editor .editor-notice'))
})

// A file open in a tab that another program rewrote in another encoding could be edited and damaged as well.
test('b3-becomes-binary', async (p, ok, h) => {
  const f = path.join(h.root, LIMITS), latin = Buffer.from('// caf\xe9\n', 'latin1'); await openFile(p, h, LIMITS); fs.writeFileSync(f, latin); ok(await h.until(() => document.querySelector('.wb-input').readOnly, null, 9000), 'the open tab becomes read-only'); await toEnd(p); await p.keyboard.type('x'); await p.keyboard.press('Meta+s'); await sleep(500); ok(fs.readFileSync(f).equals(latin), 'and the bytes stay')
  h.write(LIMITS, 'export const LIMIT = 12\n'); ok(await h.until(() => !document.querySelector('.wb-input').readOnly && /12/.test(document.querySelector('.wb-input').value), null, 9000) && !(await h.text('.wb-notice')), 'as text again it can be edited', await h.text('.wb-notice'))
})

// Tab with lines selected deleted the lines; in the zoomed-in editor not even ⌘Z brought them back.
test('b4-tab-on-lines', async (p, ok, h) => {
  await h.explorer(); const was = h.read(HALF), after = '    def half(a, b):\n        return a // b  # whole part\n\n\nURL = "http://x"\n'
  for (const [where, box, open] of [['the tabs editor', BOX, () => openFile(p, h, HALF)], ['the zoomed-in editor', ZOOMED, async () => { await p.click('.wb-tab.wb-board'); await openZoomed(p, h, HALF) }]]) {
    await open(); const val = () => p.inputValue(box); await toTop(p, box); for (let i = 0; i < 4; i++) await p.keyboard.press('Shift+ArrowDown'); await p.keyboard.press('Tab'); ok(await val() === after, `Tab indents the selected lines in ${where}`, await val())
    await p.keyboard.press('Shift+Tab'); ok(await val() === was, 'Shift+Tab takes that back', await val()); await p.keyboard.press('Tab'); await p.keyboard.press('Meta+z'); ok(await val() === was, 'and so does ⌘Z', await val())
    await p.fill(box, '    a\n    b\n\tc\n'); await toTop(p, box); for (let i = 0; i < 3; i++) await p.keyboard.press('Shift+ArrowDown'); await p.keyboard.press('Shift+Tab'); ok(await val() === 'a\nb\nc\n', 'Shift+Tab moves every selected line, one with a tab character too', await val())
    await p.fill(box, 'ab\n'); await toTop(p, box); await p.keyboard.type('x'); await p.keyboard.press('Tab'); await p.keyboard.type('y'); ok(/^x +yab\n$/.test(await val()), 'Tab at the caret still types spaces', await val()); const back = []; for (let i = 0; i < 3 && back.at(-1) !== 'ab\n'; i++) { await p.keyboard.press('Meta+z'); back.push(await val()) } ok(back.at(-1) === 'ab\n', '⌘Z after it goes back cleanly', back)
    await p.fill(box, was); await sleep(200)
  }
})

// The same over a whole big file, which must not hold the page up either.
test('b4-tab-on-many-lines', async (p, ok, h) => {
  const was = Array.from({ length: 6000 }, (_, i) => `value_${i} = ${i}`).join('\n') + '\n'; h.write('src/core/big.py', was); await h.explorer(); await h.cmd('/project import'); await openFile(p, h, 'src/core/big.py', 2, 1200); await toEnd(p); await p.keyboard.type('end = 1'); await p.keyboard.press('Meta+a'); const from = Date.now(); await p.keyboard.press('Tab'); const took = Date.now() - from; ok(await p.inputValue(BOX) === (was + 'end = 1').split('\n').map(l => '    ' + l).join('\n') && took < 2000, 'every line is indented at once', took)
  await p.keyboard.press('Meta+z'); ok(await p.inputValue(BOX) === was + 'end = 1', '⌘Z takes that back'); await p.evaluate(() => { document.querySelector('.wb-scroll').scrollTop = 0 }); await p.keyboard.press('Meta+z'); ok(await p.inputValue(BOX) === was && (await place(p))[2] > 100000, 'and then the typing, and goes to where that was', await place(p))
})

// Looking at a tab while its file loaded left it blank and "Unsaved", and saving then emptied the file.
test('b5-tab-while-loading', async (p, ok, h) => {
  await openFile(p, h, LIMITS); const slow = await h.stub((u, b) => /"code.open"/.test(b) && b.includes('store.py'), { wait: 1500, through: true }); await openFile(p, h, STORE, 2, 250)
  ok(/Loading/.test(await status(h)) && (await tabsOpen(p)).includes(STORE), 'the tab shows at once and says it is loading', await status(h)); await p.keyboard.type('#'); await tabClick(p, LIMITS); await sleep(200); await tabClick(p, STORE); await sleep(100); await tabClick(p, LIMITS); await sleep(1900)
  ok(await p.inputValue(BOX) === h.read(LIMITS), 'the tab looked at since stays on screen'); await tabClick(p, STORE); await sleep(300); ok(await p.inputValue(BOX) === h.read(STORE) && /No changes/.test(await status(h)), 'the text is there once it arrived', [(await p.inputValue(BOX)).slice(0, 30), await status(h)]); ok(slow.length >= 1, 'it was slow')
})
test('b5-close-while-loading', async (p, ok, h) => {
  const asked = answer(p, true), shown = () => h.box('.workbench'); await openFile(p, h, LIMITS); let n = 0; await h.stub((u, b) => /"code.open"/.test(b) && b.includes('store.py'), () => ({ wait: n++ ? 0 : 1500, through: true })); await openFile(p, h, STORE, 2, 200); await p.dblclick(`.wb-file[data-path="${STORE}"]`); await sleep(200)
  await p.click('.wb-tab.active .wb-close'); await sleep(200); await p.click('.wb-tab.wb-board'); await sleep(2000); ok(!asked.length && String(await tabsOpen(p)) === LIMITS && !(await shown()), 'a tab closed while it loads asks nothing and stays closed', { asked, tabs: await tabsOpen(p), shown: !!(await shown()) })
  n = 0; await openFile(p, h, STORE, 2, 250); await p.click('.wb-tab.wb-board'); await sleep(1800); ok(!(await shown()), 'and nobody is brought back from the whiteboard'); await tabClick(p, STORE); await sleep(300); ok(await p.inputValue(BOX) === h.read(STORE), 'where the tab has its text')
})

// ⌘S and ⌘Z act on the open file only from its text: from the reader, they must not change the file hidden behind it.
test('b6-reader-leaves-file-alone', async (p, ok, h) => {
  await openFile(p, h, LIMITS); const disk = h.read(LIMITS); await toEnd(p); await p.keyboard.type('// my work'); const typed = await p.inputValue(BOX)
  await openFile(p, h, STORE, 1); await p.keyboard.press('Meta+z'); await sleep(300); ok(await p.inputValue(BOX) === typed, '⌘Z in the reader leaves the file behind it as it is', await p.inputValue(BOX))
  await p.keyboard.press('Meta+s'); await sleep(700); ok(h.read(LIMITS) === disk, 'and ⌘S there does not save it', h.read(LIMITS))
  await tabClick(p, LIMITS); await sleep(300); await p.focus(BOX); await p.keyboard.press('Meta+z'); ok(await p.inputValue(BOX) === disk, '⌘Z in the text still takes back the typing', await p.inputValue(BOX))
  await p.keyboard.type('// kept'); await p.keyboard.press('Meta+s'); await sleep(700); ok(h.read(LIMITS).includes('// kept'), 'and ⌘S in the text still saves', h.read(LIMITS))
})

// A look at the whiteboard lost the caret and the scroll position, so the next typing went into line 1.
test('b9-place-kept', async (p, ok, h) => {
  const f = 'src/core/long_file.py'; await openFile(p, h, LIMITS); await openFile(p, h, f); await toTop(p); for (let i = 0; i < 90; i++) await p.keyboard.press('ArrowDown'); await sleep(200); const was = await place(p)
  await p.click('.wb-tab.wb-board'); await sleep(300); await tabClick(p, f); await sleep(300); ok(was[0] > 500 && String(await place(p)) === String(was), 'a look at the whiteboard keeps the caret and the scroll position', [was, await place(p)])
  await p.click('.wb-tab.wb-board'); await sleep(300); await tabClick(p, LIMITS); await sleep(300); await tabClick(p, f); await sleep(300); ok(String(await place(p)) === String(was), 'also by way of another tab', [was, await place(p)]); await tabClick(p, f); await sleep(200); ok(String(await place(p)) === String(was), 'and a click on the tab already open')
  const lines = await p.evaluate(() => { const g = document.querySelector('.wb-gutter'), s = document.querySelector('.wb-scroll'); return [g.scrollTop, s.scrollTop] }); ok(Math.abs(lines[0] - lines[1]) < 1, 'the line numbers stay beside their lines', lines)
})

// A save that failed was reported on the tab looked at meanwhile, and one that worked wiped that tab's own notice.
test('b10-notice-own-tab', async (p, ok, h) => {
  await openFile(p, h, LIMITS); await openFile(p, h, STORE); await toTop(p); let fail = true; await h.stub((u, b) => /"file.save"/.test(b), () => fail ? { wait: 700, status: 500, error: { code: 'INTERNAL', message: 'OSError: [Errno 28] No space left on device' } } : { wait: 700, through: true })
  await p.keyboard.type('# a\n'); await p.keyboard.press('Meta+s'); await sleep(100); await tabClick(p, LIMITS); await sleep(1200); ok(!(await h.text('.wb-notice')), 'a failed save is not shown on another tab', await h.text('.wb-notice')); await tabClick(p, STORE); await sleep(200); ok(!!(await h.text('.wb-notice')) && /Unsaved/.test(await status(h)), 'it is on its own', await h.text('.wb-notice'))
  await tabClick(p, LIMITS); await p.focus(BOX); await p.keyboard.type('// mine\n'); h.write(LIMITS, 'export const LIMIT = 11\n'); await h.until(() => /changed on disk/.test(document.querySelector('.wb-notice').textContent), null, 9000); fail = false; await tabClick(p, STORE); await p.focus(BOX); await p.keyboard.press('Meta+s'); await sleep(100); await tabClick(p, LIMITS); const seen = []; for (let i = 0; i < 26; i++) { seen.push(await h.text('.wb-notice')); await sleep(50) } ok(seen.every(t => /changed on disk/.test(t)), 'a save that works leaves the notice of another tab', seen.filter(t => !/changed on disk/.test(t)).length)
})

// ⌘Z did nothing for the edits made in a tab before another tab was looked at.
test('b11-undo-each-tab', async (p, ok, h) => {
  const val = () => p.inputValue(BOX), was = h.read(LIMITS), other = h.read(STORE); await openFile(p, h, LIMITS); await toTop(p); await p.keyboard.type('// mine'); await p.keyboard.press('Enter'); await p.keyboard.type('// two 😀é'); await openFile(p, h, STORE); await toTop(p); await p.keyboard.type('# store'); await tabClick(p, LIMITS); await sleep(200)
  await p.keyboard.press('Meta+z'); ok(await val() === '// mine' + was, '⌘Z after looking at another tab takes back the last typing', await val()); for (let i = 0; i < 4; i++) await p.keyboard.press('Meta+z'); ok(await val() === was && /No changes/.test(await status(h)), 'and then the rest, back to the file as it was', [await val(), await status(h)])
  for (let i = 0; i < 4; i++) await p.keyboard.press('Meta+Shift+z'); ok(await val() === '// mine\n// two 😀é' + was, '⇧⌘Z does it again', await val()); await tabClick(p, STORE); await sleep(200); ok(await val() === '# store' + other, 'the other tab was not touched'); await p.click('.wb-tab.wb-board'); await sleep(200); await tabClick(p, STORE); await p.keyboard.press('Meta+z'); ok(await val() === other, 'a look at the whiteboard keeps its history too', (await val()).slice(0, 40))
  await p.keyboard.type('a'); await p.keyboard.press('Backspace'); await p.keyboard.press('Backspace'); await p.keyboard.press('Meta+a'); await p.keyboard.type('gone'); for (let i = 0; i < 4; i++) await p.keyboard.press('Meta+z'); ok(await val() === other, 'deleting and typing over everything can be taken back', (await val()).slice(0, 60))
  await toEnd(p); await p.keyboard.type('END'); await p.evaluate(() => { document.querySelector('.wb-scroll').scrollTop = 0 }); await p.keyboard.press('Meta+a'); await p.keyboard.press('Meta+x'); ok(await val() === '', 'everything cut'); await p.keyboard.press('Meta+z'); ok(await val() === other + 'END', 'comes back', (await val()).slice(-40))
})

// Every key, Tab too, stayed in the editor, so it could not be left with the keyboard.
test('b12-leave-with-keys', async (p, ok, h) => {
  const inside = () => p.evaluate(() => document.activeElement.className === 'wb-input'), where = () => p.evaluate(() => document.activeElement.outerHTML.slice(0, 90)); await openFile(p, h, LIMITS); await p.focus(BOX); const was = await p.inputValue(BOX)
  await p.keyboard.press('Escape'); ok(/Tab/.test(await status(h)) && await inside(), 'Escape says that Tab leaves', await status(h)); await p.keyboard.press('Tab'); ok(!(await inside()) && await p.inputValue(BOX) === was && await where() !== '<body', 'and it does, typing nothing', await where()); await p.focus(BOX); await p.keyboard.press('Escape'); await p.keyboard.press('Shift+Tab'); ok(!(await inside()) && await p.inputValue(BOX) === was, 'Shift+Tab goes the other way', await where())
  await p.focus(BOX); await p.keyboard.press('Escape'); await p.keyboard.press('ArrowRight'); ok(!/leave/.test(await status(h)), 'another key ends that'); await p.keyboard.press('Tab'); ok(await inside() && await p.inputValue(BOX) !== was, 'and Tab indents again')
})

// Tab in a Makefile typed spaces, so the saved Makefile did not work.
test('b13-tab-in-makefile', async (p, ok, h) => {
  h.write('Makefile', 'one:\n\techo one\n'); h.write('src/web/tabbed.js', 'if (a) {\n\tb()\n}\n'); await h.explorer(); await h.cmd('/project import'); await openFile(p, h, 'Makefile'); await toEnd(p); await p.keyboard.type('two:'); await p.keyboard.press('Enter'); await p.keyboard.type('echo two'); await p.keyboard.press('Meta+s'); await sleep(700)
  ok(h.read('Makefile').endsWith('two:\n\techo two') && /Tabs/.test(await status(h)), 'Enter after a target indents with a tab', [h.read('Makefile'), await status(h)]); await p.keyboard.press('Meta+a'); await p.keyboard.type('x:\n'.trim()); await p.keyboard.press('Home'); await p.keyboard.press('Tab'); ok(await p.inputValue(BOX) === '\tx:', 'and so does Tab', await p.inputValue(BOX))
  await openFile(p, h, 'src/web/tabbed.js'); await toTop(p); await p.keyboard.press('Tab'); ok((await p.inputValue(BOX)).startsWith('\tif'), 'a file indented with tabs goes on with tabs'); await openFile(p, h, LIMITS); await toTop(p); await p.keyboard.press('Tab'); ok((await p.inputValue(BOX)).startsWith('  export') && /Spaces: 2/.test(await status(h)), 'other files keep their spaces', await status(h))
  await p.click('.wb-tab.wb-board'); for (const [f, unit] of [['src/web/tabbed.js', '\t'], [LIMITS, '  ']]) { await openZoomed(p, h, f); await toTop(p, ZOOMED); await p.keyboard.press('Tab'); ok(await p.inputValue(ZOOMED) === unit + h.read(f), `the zoomed-in editor does the same in ${f}`, await p.inputValue(ZOOMED)); await p.keyboard.press('Meta+z'); await p.evaluate(() => { document.querySelector('#code-editor').hidden = true }) }
})

/**
 * Input: p (Page), h (object: helpers), f (string: a file)
 * Output: Promise<object> ({ about, lines, risks })
 * Processing: Click a file's card on the board and read what the panel then says.
 * Changed by: Claude Code
 * Date: 2026-12-24
 */
async function panelOf(p, h, f) {
  const id = await h.id(f), at = await p.evaluate(id => { const r = [...document.querySelectorAll('#blocks [data-block]')].find(n => n.dataset.block === id && n.getClientRects().length).getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + Math.min(12, r.height / 2) } }, id)
  await p.mouse.click(at.x, at.y); await h.until(() => document.querySelector('.op-panel.show')); await sleep(1500); return panelSays(p)
}
const panelSays = p => p.evaluate(() => ({ about: document.querySelector('#op-about')?.innerText || '', lines: document.querySelector('#op-reader')?.innerText || '', risks: [...document.querySelectorAll('.op-panel .op-risk')].map(n => n.innerText).join(' | ') }))
const cardNames = p => p.evaluate(() => [...document.querySelectorAll('#blocks .nest-card')].filter(n => n.getClientRects().length).map(n => n.innerText.split('\n').join(' ')).join(' | '))

// The panel of a file showed its old lines and old risks for the rest of the session.
test('b7-panel-follows', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/web'); const first = await panelOf(p, h, LIMITS); ok(/LIMIT = 10/.test(first.lines), 'the panel shows the file', first); await p.click('.op-panel [data-op-close]')
  await openFile(p, h, LIMITS); await p.focus(BOX); await p.keyboard.press('Meta+a'); await p.keyboard.type('export const CEILING = 99'); await p.keyboard.press('Meta+s'); await sleep(900); await p.click('.wb-tab.wb-board'); await sleep(500); const now = await panelOf(p, h, LIMITS); ok(/CEILING = 99/.test(now.lines) && !/LIMIT/.test(now.lines + now.about), 'opened again it shows what was saved', now)
  h.write(LIMITS, 'export const ROOF = 7\nconst password = "abcdef1234567890"\n'); ok(await h.until(() => /ROOF = 7/.test(document.querySelector('#op-reader')?.innerText || '') && document.querySelectorAll('.op-panel .op-risk').length === 1, null, 9000), 'while it is open it follows an edit made outside, with its new risk', await panelSays(p))
})
test('b7-risk-gone', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/core'); const first = await panelOf(p, h, STORE); ok(/ecret/.test(first.risks), 'the secret is listed', first.risks); await p.click('.op-panel [data-op-close]'); h.write(STORE, h.read(STORE).replace(/API_KEY = .*\n/, '')); await sleep(800); const now = await panelOf(p, h, STORE); ok(!/ecret/.test(now.risks) && !/API_KEY/.test(now.lines), 'a secret taken out of the file is gone from the panel', now); await p.click('.op-panel [data-op-close]')
  await p.evaluate(() => PlovaneOpen.apis(true)); await sleep(1200); await p.evaluate(() => PlovaneOpen.apis(false)); h.write(STORE, h.read(STORE) + 'token = "abcdef1234567890"\n'); await sleep(800); const again = await panelOf(p, h, STORE); ok(/ecret/.test(again.risks), 'a new one is found after the whole project was scanned too', again)
})

// The function cards inside a file stayed as they were when the file changed, and opened the wrong lines.
test('b8-cards-follow', async (p, ok, h) => {
  const f = 'src/api/v1/routes.py'; await h.explorer(); await h.fly(f); await h.until(() => /create.order/i.test(document.querySelector('#blocks').innerText)); await sleep(500); ok(!/brand.new/i.test(await cardNames(p)), 'two cards at first', await cardNames(p))
  h.write(f, h.read(f).replace('@app.get', 'def brand_new():\n    return 1\n\n\n@app.get')); ok(await h.until(() => /brand.new/i.test(document.querySelector('#blocks').innerText), null, 9000), 'a function added outside gets its card', await cardNames(p))
  const at = await p.evaluate(() => { const r = [...document.querySelectorAll('#blocks .nest-card')].find(n => /create.order/i.test(n.innerText)).getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }); await p.mouse.dblclick(at.x, at.y); await sleep(1300); const top = await p.evaluate(() => document.querySelector('.code-panel .cv-line.target, .code-panel .cv-target, .code-panel .cv-flash')?.innerText || ''); const line = await p.evaluate(() => Object.values(PlovaneWhiteboard.blocks()).find(b => b.meta?.fn === 'create_order').meta.lines[0]); ok(/def create_order/.test(h.read(f).split('\n')[line - 1]) || /app.post/.test(h.read(f).split('\n')[line - 1]), 'and the other cards point at their own lines', { line, top }); await p.keyboard.press('Escape'); await sleep(300)
  await openFile(p, h, f); await toEnd(p); await p.keyboard.type('\n\ndef saved_here():\nreturn 2'); await p.keyboard.press('Meta+s'); await sleep(700); await p.click('.wb-tab.wb-board'); ok(await h.until(() => /saved.here/i.test(document.querySelector('#blocks').innerText), null, 3000), 'and so does one saved in the editor', await cardNames(p))
})

// Find in the reader marked the wrong letters after a letter such as İ.
test('b15-find-marks', async (p, ok, h) => {
  h.write('src/core/title.py', 'TITLE = "İİİ Needle"\nplain = "needle"\n'); await h.explorer(); await h.cmd('/project import'); await openFile(p, h, 'src/core/title.py', 1, 900); await p.keyboard.press('Meta+f'); await p.keyboard.type('needle'); await sleep(400)
  const marks = () => p.evaluate(() => [...document.querySelectorAll('.code-panel .cv-match')].map(n => n.textContent)); ok(String(await marks()) === 'Needle,needle', 'the word itself is marked in both lines', await marks()); await p.fill('.cv-find-input', 'İ n'); await sleep(300); ok(String(await marks()) === 'İ N', 'and İ can be found', await marks())
})

/**
 * Input: p (Page), h (object: the helpers), name (string), s ({events?, running?, works?})
 * Output: Promise<void> (s gets posts: the messages sent)
 * Processing: Add an agent whose chat is simulated with the server's reply shape: events from `since` on, `next` their
 *   number. A message starts a turn unless works is false. Every AI provider has a key.
 * Changed by: Claude Code
 * Date: 2026-12-25
 */
const chatWith = async (p, h, name, s) => {
  s.posts = []; s.events = s.events || []
  await h.stub((u, b, m) => /\/providers$/.test(u) && m === 'GET', { data: { providers: ['anthropic', 'openai', 'deepseek'].map(provider => ({ provider, label: provider, model: 'x', configured: true })) } }); await p.evaluate(() => PlovaneWhiteboard.loadProviders())
  await p.route(u => u.pathname.endsWith(`/agents/${name}/chat`), r => {
    const q = r.request(), post = q.method() === 'POST'; let from = +new URL(q.url()).searchParams.get('since') || 0
    if (post) { from = s.events.length; const text = JSON.parse(q.postData()).message; s.posts.push(text); s.events.push(line(from, 'user', text)); s.running = s.works !== false }
    return r.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ ok: true, error: null, data: { agent: name, exists: true, grants: [], provider: 'anthropic', model: 'x', configured: true, running: !!s.running, events: s.events.slice(from), next: s.events.length } }) })
  })
  await h.cmd(`/agent add ${name}`); await sleep(500)
}
const line = (id, role, text, more = {}) => ({ id, role, text, at: new Date(Date.now() - 1e5 + id * 1000).toISOString(), ...more })
const chatLog = p => p.evaluate(() => document.querySelector('.dc-log').innerText)
const chatTab = async (p, name) => { await p.click('#prompt-input'); await sleep(300); await p.click(`.dc-tab:has-text("${name}")`); await sleep(500) }
const say = async (p, text) => { await p.click('#prompt-input'); await p.fill('#prompt-input', ''); await p.keyboard.type(text); await p.keyboard.press('Enter') }

// "Add API key checks to the login route", written to an agent, opened the key setup card and never reached the agent.
test('c3-words-about-keys', async (p, ok, h) => {
  const s = { works: false }; await chatWith(p, h, 'helper', s); const run = await h.stub(u => /prompt\/run$/.test(u), { data: { status: 'unchanged', summary: 'Fine.', commands: [], tokens: {} } }), card = () => h.count('.secret-box'), shut = () => p.evaluate(() => PlovaneSecretBox.close())
  await say(p, '/helper '); await sleep(600)
  for (const text of ['Add API key checks to the login route', 'connect the login page to the AI service', 'set up the agents page']) { await say(p, text); await sleep(700); ok(s.posts.at(-1) === text && !(await card()), `in an agent's tab "${text}" reaches the agent`, { posts: s.posts, card: await card() }); await shut() }
  await say(p, 'my key is sk-test-not-a-real-key-wxyz'); await h.until(() => document.querySelector('.secret-box')?.getClientRects().length); ok(await card() && !s.posts.some(t => /sk-test/.test(t)) && !/sk-test/.test(await chatLog(p)) && await p.inputValue('#prompt-input') === '', 'a pasted key is still caught there', { posts: s.posts, card: await card() }); await shut()
  await say(p, '/atlas set up my agents'); ok(await h.until(() => document.querySelector('.secret-box')?.getClientRects().length), 'and /atlas set up my agents still opens the card'); await shut()
  await chatTab(p, 'Atlas'); await say(p, 'connect the login page to the AI service'); await sleep(900); ok(run.length === 1 && !(await card()), "in Atlas's tab such a message is drawn", { run, card: await card() }); await shut()
  await say(p, 'use sk-test-not-a-real-key-wxyz'); ok(await h.until(() => document.querySelector('.secret-box')?.getClientRects().length) && !run.some(b => /sk-test/.test(b)), 'and a pasted key is caught', run); await shut()
  await say(p, 'set up my agents'); ok(await h.until(() => document.querySelector('.secret-box')?.getClientRects().length), 'and a setup request opens the card')
})

// Code in a numbered step was cut at its first empty lines, Copy copied the wrong text, and no code block had a box.
test('c4-code-in-steps', async (p, ok, h) => {
  const code = 'import os\n\n\ndef first():\n    return "one"  # a line that is much too long for the chat, so it has to scroll inside its own box and not push the reply out of the panel, however narrow it is\n\n\ndef second():\n    return 2'
  await chatWith(p, h, 'helper', { events: [line(0, 'user', 'how?'), line(1, 'assistant', `Do this:\n\n1. Create \`app.py\`:\n\n   \`\`\`python\n${code.split('\n').map(l => l && `   ${l}`).join('\n')}\n   \`\`\`\n\n2. Run the tests.`)] })
  await say(p, '/helper '); await sleep(900); await p.evaluate(() => { window.copied = ''; navigator.clipboard.writeText = async text => { window.copied = text } })
  const got = await p.evaluate(() => ({ codes: [...document.querySelectorAll('.dc-log pre code')].map(c => c.textContent), li: document.querySelectorAll('.dc-log li').length })); ok(got.codes.length === 1 && got.codes[0] === code && got.li === 2, 'the code is one block, inside its step', got)
  await p.evaluate(() => document.querySelector('.md-copy').scrollIntoView({ block: 'center' })); await p.click('.md-copy'); await sleep(200); ok(await p.evaluate(() => window.copied) === code, 'Copy copies all of it', await p.evaluate(() => window.copied))
  for (const theme of ['light', 'dark', 'plovane']) {
    await p.evaluate(t => { document.body.dataset.theme = t }, theme); await sleep(300)
    const look = await p.evaluate(() => {
      const x = document.createElement('canvas').getContext('2d', { willReadFrequently: true })
      const rgb = colours => { x.fillStyle = '#fff'; x.fillRect(0, 0, 1, 1); for (const c of colours) { x.fillStyle = c; x.fillRect(0, 0, 1, 1) } return [...x.getImageData(0, 0, 1, 1).data].slice(0, 3) }
      const light = c => { const [r, g, b] = c.map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4 }); return .2126 * r + .7152 * g + .0722 * b }
      const contrast = n => { const under = []; for (let q = n; q; q = q.parentElement) under.unshift(getComputedStyle(q).backgroundColor); const a = light(rgb(under)), b = light(rgb([...under, getComputedStyle(n).color])); return (Math.max(a, b) + .05) / (Math.min(a, b) + .05) }
      const box = document.querySelector('.md-code'), s = getComputedStyle(box), inner = getComputedStyle(box.querySelector('pre code')), copy = getComputedStyle(box.querySelector('.md-copy')), log = document.querySelector('.dc-log')
      return { border: s.borderTopStyle, box: rgb([getComputedStyle(box.closest('.chat-msg')).backgroundColor]).join() !== rgb([s.backgroundColor]).join(), chip: inner.backgroundColor, copy: copy.borderTopStyle, wide: log.scrollWidth - log.clientWidth, out: box.closest('.chat-msg').getBoundingClientRect().right > log.getBoundingClientRect().right, low: [...box.querySelectorAll('.md-code-head span, .md-copy, pre code, pre code span')].map(n => [n.textContent.slice(0, 20), +contrast(n).toFixed(1)]).filter(r => r[1] < 4.5) }
    })
    ok(look.border === 'solid' && look.box && look.chip === 'rgba(0, 0, 0, 0)' && look.copy !== 'outset' && look.wide <= 0 && !look.out && !look.low.length, `in ${theme} it has its own box, readable, and long lines stay in it`, look); if (process.env.SHOTS) await p.screenshot({ path: `${process.env.SHOTS}/c4-${theme}.png` })
  }
})

// An agent undone off the board while it worked said "is working…" for good, and refused messages when it was back.
test('c5-agent-gone-and-back', async (p, ok, h) => {
  const s = {}; await chatWith(p, h, 'helper', s); await chatTab(p, 'All'); await say(p, '/helper write a test'); await sleep(1200); const on = await chatLog(p)
  await h.undo(); await sleep(1200); const gone = await chatLog(p); ok(/helper is working/.test(on) && !/is working/.test(gone), 'no "working" for an agent that is gone', { on: on.slice(-80), gone: gone.slice(-80) })
  await chatTab(p, 'Atlas'); await h.redo(); s.events.push(line(1, 'assistant', 'all done')); s.running = false; await p.evaluate(() => document.dispatchEvent(new CustomEvent('plovane:event', { detail: { kind: 'agent' } }))); await sleep(1500)
  await p.evaluate(() => document.querySelector('.dc-tab').click()); await sleep(300); const back = await chatLog(p); ok(/all done/.test(back) && !/is working/.test(back), 'back on the board, its reply shows', back.slice(-160))
  await say(p, '/helper and another'); await sleep(900); ok(s.posts.at(-1) === 'and another', 'and it takes messages', { posts: s.posts, log: (await chatLog(p)).slice(-160) })
})

// After a restart every message went to the lost job and failed; a refused task was lost; the card asked for an answer that went elsewhere.
test('c6-autopilot-lost-job', async (p, ok, h) => {
  const job = o => ({ id: 'ab12cd34', task: 'add password reset', state: 'needs_you', messages: [], question: { text: 'Which database?' }, seconds: 3, workers: [], ...o }), calls = []; let there = job(), refuse = null
  await h.stub((u, b, m) => /\/providers$/.test(u) && m === 'GET', { data: { providers: [{ provider: 'anthropic', label: 'Claude', model: 'x', configured: true }] } })
  await p.route(u => /\/autopilot/.test(u.pathname), async r => {
    const q = r.request(), path = new URL(q.url()).pathname.split('/whiteboard/')[1], [, id, act] = path.split('/'); calls.push(`${q.method()} ${path}`)
    let data = there, error = null; if (refuse && q.method() === 'POST') { await sleep(refuse.wait || 0); error = refuse } else if (id && there?.id !== id) error = { code: 'NOT_FOUND', message: `no autopilot job '${id}'` }; else if (act === 'stop') data = there = job({ state: 'stopped', question: null }); else if (q.method() === 'POST' && !id) data = there = job({ id: 'new', state: 'running', question: null, task: JSON.parse(q.postData()).task })
    return r.fulfill({ status: error ? 404 : 200, contentType: 'application/json', body: JSON.stringify({ ok: !error, data: error ? null : data, error }) })
  })
  const run = await h.stub(u => /prompt\/run$/.test(u), { data: { status: 'unchanged', summary: 'Fine.', commands: [], tokens: {} } }), val = () => p.inputValue('#prompt-input')
  await chatTab(p, 'Atlas'); await p.click('.dc-autopilot'); await h.until(() => /Which database/.test(document.querySelector('.dc-log').innerText)); ok(/Type your answer below/.test(await chatLog(p)), 'with Autopilot on the card asks for an answer')
  await p.click('.dc-autopilot'); await sleep(300); let l = await chatLog(p); ok(/Which database/.test(l) && !/Type your answer below/.test(l) && /Turn ✦ Autopilot on/.test(l), 'with it off the card says how to answer', l.slice(-160)); await p.click('.dc-autopilot'); await sleep(400)
  there = null; await say(p, 'Postgres'); await sleep(900); l = await chatLog(p); ok(/no longer has that job/.test(l) && !/Needs you/.test(l) && await val() === 'Postgres', 'after a restart the lost job goes, and the answer is back in the box', { l: l.slice(-260), box: await val() })
  calls.length = 0; await say(p, 'write docs'); await sleep(900); l = await chatLog(p); ok(calls[0] === 'POST autopilot' && /write docs/.test(l) && /Working/.test(l), 'and a new task starts a new job', { calls, l: l.slice(-160) })
  there = null; await sleep(1600); l = await chatLog(p); ok(!/· Working|Working ·/.test(l) && /no longer has that job/.test(l.slice(-200)), 'a running job that is lost goes by itself', l.slice(-260))
  there = job(); await p.click('.dc-autopilot'); await p.click('.dc-autopilot'); await h.until(() => document.querySelector('[data-ap-stop]')); there = null; await p.click('[data-ap-stop]'); await sleep(600); ok(!(await h.count('.ap-card')), 'Stop on a lost job clears the card', (await chatLog(p)).slice(-160))
  refuse = { wait: 900, code: 'CONFLICT', message: 'autopilot is already running a job; wait for it or stop it' }; await say(p, 'write a changelog'); await sleep(200); await p.keyboard.type('next idea'); await sleep(1400); l = await chatLog(p); ok(await val() === 'next idea' && /write a changelog/.test(l) && !/back in the box/.test(l.slice(-120)), 'a refused task stays in the chat when something newer is in the box', { box: await val(), l: l.slice(-220) })
  ok(!run.length, 'nothing went to the drawing AI', run)
})

// An opened command list closed, and selected text was dropped, every few seconds with nothing happening.
test('c10-reading-the-chat', async (p, ok, h) => {
  const s = { events: [line(0, 'user', 'hi'), line(1, 'assistant', 'Set the timeout to 30 seconds in the config file.', { commands: ['/block add service a', '/block add service b'] })] }; await chatWith(p, h, 'helper', s); await say(p, '/helper '); await sleep(700)
  const look = () => p.evaluate(() => { document.dispatchEvent(new CustomEvent('plovane:event', { detail: { kind: 'agent' } })) }).then(() => sleep(1000)), state = () => p.evaluate(() => ({ open: !!document.querySelector('.dc-log .dc-commands')?.open, selected: getSelection().toString(), focus: document.activeElement.tagName }))
  const read = async () => { await p.evaluate(() => { document.querySelector('.dc-log .dc-commands').open = false }); await p.click('.dc-log .dc-commands summary'); const b = await h.box('.dc-log .dc-md p'); await p.mouse.move(b.x + 4, b.cy); await p.mouse.down(); await p.mouse.move(b.x + 160, b.cy, { steps: 6 }); await p.mouse.up(); await p.evaluate(() => document.querySelector('.dc-log .dc-commands summary').focus({ preventScroll: true })); return state() }
  for (const tab of ['helper', 'All']) {
    await chatTab(p, tab); const before = await read(); await look(); const after = await state(); ok(before.open && before.selected && after.open && after.selected === before.selected && after.focus === 'SUMMARY', `in ${tab} the list stays open, the text selected and the focus in place`, { before, after })
    s.events.push(line(s.events.length, 'assistant', `more ${tab}`)); await look(); const more = await state(), l = await chatLog(p); ok(more.open && more.selected === before.selected && l.trim().endsWith(`more ${tab}`), 'also when a new line comes', { more, l: l.slice(-80) })
  }
})

// Closing the key box during a test or a save brought it back, as "Key saved for ()".
test('c13-closed-key-box', async (p, ok, h) => {
  const saved = { data: { provider: 'openai', masked: '…wxyz', where: 'file' } }; let put = saved, test = { wait: 900, data: { ok: true, message: 'OpenAI accepted the key (…wxyz).' } }
  await h.stub((u, b, m) => /secrets\/openai$/.test(u) && m === 'PUT', () => put); await h.stub(u => /secrets\/openai\/test$/.test(u), () => test)
  const card = () => h.text('.secret-box'), open = async () => { await say(p, 'connect openai'); await h.until(() => document.querySelector('.sb-input')?.getClientRects().length); await p.click('.sb-input'); await p.keyboard.type('sk-test-not-a-real-key-wxyz'); await p.keyboard.press('Enter') }, x = async () => { await sleep(150); await p.click('.secret-box .sb-x'); await sleep(1400) }
  await open(); await p.click('[data-sb="test"]'); await p.click('[data-sb="run-test"]'); await x(); ok(!(await card()) && /OpenAI accepted the key/.test(await chatLog(p)), 'closed during a test it stays closed, and the chat says how the test ended', { card: await card(), l: (await chatLog(p)).slice(-160) })
  test = { wait: 900, error: { code: 'X', message: 'No luck.' } }; await open(); await p.click('[data-sb="test"]'); await p.click('[data-sb="run-test"]'); await x(); ok(!(await card()) && /No luck/.test(await chatLog(p)), 'the same when the test fails', { card: await card(), l: (await chatLog(p)).slice(-160) })
  put = { wait: 900, ...saved }; await open(); await x(); ok(!(await card()) && /Key saved for OpenAI/.test((await chatLog(p)).slice(-200)), 'closed during a save it stays closed, and the chat says the key was saved', { card: await card() })
  put = { wait: 900, error: { code: 'X', message: 'The keychain is locked.' } }; await open(); await x(); ok(!(await card()) && /keychain is locked/.test(await chatLog(p)), 'and says so when it was not', { card: await card(), l: (await chatLog(p)).slice(-160) })
})

// With the server away, a pasted key was "moved into the secure box" though no box opened, and a setup request was lost.
test('c14-setup-offline', async (p, ok, h, server) => {
  await h.until(() => PlovaneWhiteboard.live); await server.stop(); await sleep(300); const shown = () => p.evaluate(() => { const f = document.querySelector('.sb-input'); return { card: [...document.querySelectorAll('.secret-box')].find(n => n.getClientRects().length)?.innerText || '', key: f ? f.value.length : 0, type: f?.type } })
  await say(p, 'my key is sk-test-not-a-real-key-wxyz'); await sleep(1200); let r = await shown(); ok(/OpenAI/.test(r.card) && /reach the whiteboard server/.test(r.card) && !/sk-test/.test(await chatLog(p)), 'the box is there, with the reason', r)
  await p.click('[data-sb-provider="openai"]').catch(() => {}); await sleep(900); r = await shown(); ok(r.key === 27 && r.type === 'password' && /reach the whiteboard server/.test(r.card), 'and the key waits in it, hidden', r); await p.evaluate(() => PlovaneSecretBox.close())
  await say(p, 'set up my agents'); await sleep(1200); const l = await chatLog(p); ok(await p.inputValue('#prompt-input') === 'set up my agents' && /reach the whiteboard server/.test(l) && /back in the box/.test(l), 'a setup request that failed is back in the box, and the chat says why', { box: await p.inputValue('#prompt-input'), l: l.slice(-260) })
  await server.start(); await h.until(() => PlovaneWhiteboard.live, null, 12000); await p.click('#prompt-input'); await p.keyboard.press('Enter'); ok(await h.until(() => document.querySelector('.secret-box')?.getClientRects().length), 'and works once the server is back')
})

// A chat cleared and started again in another window stayed empty here, or showed only its later part.
test('c16-chat-started-again', async (p, ok, h) => {
  const s = { events: ['a', 'b', 'c', 'd'].map((t, i) => line(i, i % 2 ? 'assistant' : 'user', `old ${t}`)) }; await chatWith(p, h, 'helper', s); await say(p, '/helper '); await sleep(700); const first = await chatLog(p)
  const look = async () => { await p.evaluate(() => document.dispatchEvent(new CustomEvent('plovane:event', { detail: { kind: 'agent' } }))); await sleep(1100); return chatLog(p) }, again = (n, word) => Array.from({ length: n }, (_, i) => line(i + 50, i % 2 ? 'assistant' : 'user', `${word} ${i}`)).map((e, i) => ({ ...e, id: i }))
  s.events = again(2, 'new'); let l = await look(); ok(/old d/.test(first) && /new 0[\s\S]*new 1/.test(l) && !/old/.test(l), 'the new chat shows', l)
  s.events.push(line(2, 'user', 'third'), line(3, 'assistant', 'fourth')); l = await look(); ok(/new 0[\s\S]*new 1[\s\S]*third[\s\S]*fourth/.test(l), 'and goes on', l)
  s.events = again(7, 'longer').map(e => ({ ...e, at: new Date(Date.parse(e.at) + 5000).toISOString() })); l = await look(); ok(/longer 0[\s\S]*longer 6/.test(l) && !/new|third/.test(l), 'also when it is longer by now than the old one', l)
  s.events = []; l = await look(); ok(!/longer/.test(l), 'and a cleared chat is empty', l)
})

// What an agent may touch, on the server, in one order; "" is the whole project. Its permissions sheet and the rows it shows.
const access = (p, name) => p.evaluate(async name => { const d = await PlovaneWhiteboard.request('board', { headers: { 'X-Plovane-Board': PlovaneWhiteboard.MAIN_BOARD } }); return (d.board.agents[name]?.grants || []).map(g => `${g.path || '.'}:${g.mode}`).sort() }, name)
const sheetOf = async (p, name) => { await p.evaluate(name => document.querySelector(`.agent-bubble[data-agent="${name}"] [data-ab="permissions"]`).click(), name); await p.waitForSelector('.studio-sheet:not([hidden]) .ss-perm'); await sleep(250) }
const sheetRows = p => p.evaluate(() => [...document.querySelectorAll('.ss-grants li')].map(l => `${l.querySelector('code').textContent.replace('Whole project', '.')}:${({ 'Can read': 'read', 'Can edit': 'read-write', Blocked: 'none' })[l.querySelector('.ss-seg .on')?.textContent]}`).sort())
const sheetSave = async (p, h) => { await p.click('.studio-sheet .ss-primary'); await h.until(() => document.querySelector('.studio-sheet').hidden || !document.querySelector('.studio-sheet .ss-primary').disabled); await sleep(300) }
const helperWith = async (p, h, grants) => { await h.cmd('/agent add helper'); for (const [path, mode] of grants) await h.cmd(`/agent grant helper ${path} --mode ${mode}`, { confirm: true }); await p.evaluate(() => PlovaneStudio.refresh()); await sleep(300) }
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

// Removing a folder in an agent's permissions blocked it instead, and a Blocked row could never be removed.
const exact = (id, grants, change, wanted, before = null) => test(id, async (p, ok, h) => {
  await helperWith(p, h, grants); const first = await access(p, 'helper'); await before?.(p, h)
  await sheetOf(p, 'helper'); await change(p, h); const shown = await sheetRows(p); await sheetSave(p, h)
  const saved = await access(p, 'helper'); ok(same(shown, wanted) && same(saved, wanted), 'the server has exactly the rows the sheet showed', { first, shown, saved, toast: await h.toast() })
  await sheetOf(p, 'helper'); ok(same(await sheetRows(p), wanted), 'and so does the sheet, opened again', await sheetRows(p)); await p.keyboard.press('Escape'); await sleep(200)
  if (await p.evaluate(() => PlovaneWhiteboard.plo !== PlovaneWhiteboard.MAIN_BOARD)) await p.evaluate(() => PlovaneWhiteboard.switchBoard(PlovaneWhiteboard.MAIN_BOARD)); await sleep(800)
  await h.undo(); ok(same(await access(p, 'helper'), first), 'one undo brings back what it was', { now: await access(p, 'helper'), first })
})
const drop = path => p => p.click(`.ss-x[aria-label="Remove ${path}"]`), set = (path, label) => p => p.click(`.ss-grants li:has(.ss-x[aria-label="Remove ${path}"]) button:text-is("${label}")`)
const all = (...steps) => async p => { for (const s of steps) await s(p) }
const add = path => async p => { await p.click('[data-ss="pick"]'); await p.fill('.ss-picker input', path === '.' ? '' : path); await p.click(`[data-pick="${path}"]`) }
exact('c2-under-whole', [['.', 'read-write'], ['src/core', 'none'], ['docs', 'read']], all(drop('src/core'), drop('docs')), ['.:read-write'])
exact('c2-whole-last', [['docs', 'read'], ['src/core', 'none'], ['.', 'read-write']], all(drop('docs'), drop('src/core')), ['.:read-write'])
exact('c2-nested', [['src/api/v1', 'none'], ['src/api', 'read-write'], ['src', 'read'], ['src/core', 'none']], all(drop('src/api'), drop('src/core')), ['src/api/v1:none', 'src:read'])
exact('c2-widest-gone', [['.', 'read-write'], ['docs', 'read'], ['src/api', 'none']], drop('.'), ['docs:read', 'src/api:none'])
exact('c2-all-gone', [['.', 'read-write'], ['docs', 'none'], ['src', 'read']], all(drop('.'), drop('docs'), drop('src')), [])
exact('c2-mixed', [['src', 'read-write'], ['src/api', 'read'], ['docs', 'read']], all(drop('src/api'), set('src', 'Can read'), set('docs', 'Blocked'), add('tests'), set('tests', 'Can edit')), ['docs:none', 'src:read', 'tests:read-write'])
exact('c2-slash', [['/', 'read-write'], ['docs', 'read']], drop('docs'), ['.:read-write'])
exact('c2-other-board', [['.', 'read-write'], ['docs', 'read']], drop('docs'), ['.:read-write'], (p, h) => h.explorer())
exact('c2-folder-gone', [['.', 'read'], ['docs', 'none'], ['tests', 'read-write']], drop('tests'), ['.:read', 'docs:none'], async (p, h) => { require('fs').rmSync(`${h.root}/docs`, { recursive: true }) })
test('c2-agent-held', async (p, ok, h) => {
  await helperWith(p, h, [['.', 'read-write'], ['docs', 'none'], ['src/core', 'read']]); await h.cmd('/agent region helper --area 0,0,500,400 --mode read', { confirm: true }); await sheetOf(p, 'helper'); await drop('.')(p); await drop('docs')(p); await sheetSave(p, h)
  const areas = await p.evaluate(() => PlovaneWhiteboard.board.board.agents.helper.regions); ok(areas?.length === 1 && areas[0].area.join() === '0,0,500,400', 'access given by area on the board stays', areas)
  const token = await p.evaluate(async () => (await PlovaneWhiteboard.request('agents/helper/token', { method: 'POST', body: '{}' })).token), lists = path => p.evaluate(([path, token]) => PlovaneWhiteboard.request('command', { method: 'POST', headers: { Authorization: `Bearer ${token}` }, body: JSON.stringify({ command: `/files ${path}` }) }).then(() => 'yes', e => e.message), [path, token])
  const seen = { core: await lists('src/core'), docs: await lists('docs'), api: await lists('src/api') }; ok(seen.core === 'yes' && /no read access/.test(seen.docs) && /no read access/.test(seen.api), 'the agent itself reaches only the rows left', seen)
})

// After a Save that failed half way no later Save worked, and the agent was left with less than either list.
test('c7-save-again', async (p, ok, h) => {
  await helperWith(p, h, [['src/core', 'read-write']]); await sheetOf(p, 'helper'); await drop('src/core')(p); await add('docs')(p)
  let lost = 'before'; await p.route(u => u.pathname.endsWith('/whiteboard/op'), async route => {
    if (!lost || !/agent\.(grant|put)/.test(route.request().postData() || '')) return route.fallback()
    if (lost === 'after') await route.fetch(); lost = ''; return route.abort()
  })
  await sheetSave(p, h); ok(same(await access(p, 'helper'), ['src/core:read-write']) && await h.count('.ss-perm') === 1, 'a Save that never arrived changes nothing and the sheet stays', { now: await access(p, 'helper'), toast: await h.toast() })
  await sheetSave(p, h); ok(same(await access(p, 'helper'), ['docs:read']) && !(await h.count('.ss-perm')), 'the next Save works', { now: await access(p, 'helper'), toast: await h.toast() })
  await sheetOf(p, 'helper'); await drop('docs')(p); await add('tests')(p); lost = 'after'
  await sheetSave(p, h); ok(await h.count('.ss-perm') === 1, 'a lost answer keeps the sheet open', await h.toast())
  await sheetSave(p, h); ok(same(await access(p, 'helper'), ['tests:read']) && !(await h.count('.ss-perm')), 'and Save again finishes', { now: await access(p, 'helper'), toast: await h.toast() })
})
// A folder blocked in another window while the sheet was open must not be opened again by saving the sheet.
test('c7-changed-elsewhere', async (p, ok, h) => {
  await helperWith(p, h, [['.', 'read-write']]); await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', 'Be careful.'); await add('docs')(p)
  await p.evaluate(() => PlovaneWhiteboard.request('command', { method: 'POST', body: JSON.stringify({ command: '/agent grant helper src/core --mode none', confirm: true }) }))
  await sheetSave(p, h); const both = ['.:read-write', 'docs:read', 'src/core:none']
  ok(same(await sheetRows(p), both) && /changed somewhere else/.test(await h.toast()) && (await access(p, 'helper')).includes('src/core:none'), 'the sheet shows both changes before it saves', { shown: await sheetRows(p), toast: await h.toast(), now: await access(p, 'helper') })
  await sheetSave(p, h); ok(same(await access(p, 'helper'), both) && await p.evaluate(() => PlovaneWhiteboard.board.board.agents.helper.instructions) === 'Be careful.', 'then Save saves what it shows', await access(p, 'helper'))
})
// A file made after the first time the sheet was opened could not be found in it, and a list that failed to load stayed empty.
test('c7-fresh-files', async (p, ok, h) => {
  await helperWith(p, h, []); let off = true; await h.stub((u, b) => off && /"file\.list"/.test(b), { abort: true }); const found = async () => { await sheetOf(p, 'helper'); await p.click('[data-ss="pick"]'); await p.keyboard.type('part'); await sleep(200); const t = await h.text('.ss-options'); await p.click('.studio-sheet .ss-close'); return t }
  await found(); ok(/reach/.test(await h.toast()), 'a list that cannot be read says so', await h.toast()); off = false
  h.write('src/part_one.py', 'a = 1\n'); ok((await found()).includes('part_one'), 'and it is read again the next time'); h.write('src/part_two.py', 'a = 1\n'); const t = await found(); ok(t.includes('part_two'), 'a file made since can be picked', t)
})

// Cancel while an agent was being added closed the sheet; the agent came anyway and its permissions opened by themselves.
test('c9-cancel-add', async (p, ok, h) => {
  await h.stub((u, b, m) => /\/providers$/.test(u) && m === 'GET', { data: { providers: [{ provider: 'anthropic', label: 'Claude', model: 'x', configured: true, base_url: '' }] } })
  let fail = true; await h.stub((u, b) => /agent add oops/.test(b), () => fail ? { wait: 900, abort: true } : { wait: 1500, through: true })
  const at = () => p.evaluate(() => document.querySelector('.studio-sheet:not([hidden]) .ss-card')?.getAttribute('aria-label') || '')
  await p.evaluate(() => PlovaneStudio.newAgent({ name: 'oops' })); await p.waitForSelector('.ss-new'); await p.click('.ss-new .ss-primary'); await sleep(1500)
  ok(await at() === 'Add an AI agent' && await p.evaluate(() => !document.querySelector('.ss-new [inert], .ss-new button:disabled') && document.querySelector('.ss-new input[name=name]').value === 'oops'), 'after a failure the sheet works again', await at()); fail = false
  await p.click('.ss-new .ss-primary'); await sleep(200); const b = await h.box('.ss-new .ss-ghost'), x = await h.box('.ss-new .ss-close')
  await p.mouse.click(b.cx, b.cy); await p.mouse.click(x.cx, x.cy); await p.mouse.click(8, 400); await p.keyboard.press('Escape'); await p.keyboard.press('Tab'); await sleep(150)
  ok(await at() === 'Add an AI agent' && /can.t be stopped/.test(await h.text('.ss-new')), 'it says adding can’t be stopped, and stays', { at: await at(), text: await h.text('.ss-new footer') })
  await h.until(() => document.querySelector('.ss-perm')); ok(await at() === 'oops permissions', 'then the new agent’s permissions open', await at())
  await p.keyboard.press('Escape'); await sleep(200); ok(!(await at()), 'which close as usual', await at())
})
// The same Cancel while permissions were being saved: they were saved anyway.
test('c9-cancel-save', async (p, ok, h) => {
  await helperWith(p, h, []); await sheetOf(p, 'helper'); await add('docs')(p); await h.stub((u, b) => /agent\.(configure|put|grant)/.test(b), { wait: 1200, through: true }); await p.click('.studio-sheet .ss-primary'); await sleep(200)
  const b = await h.box('.ss-perm .ss-ghost'); await p.mouse.click(b.cx, b.cy); await p.keyboard.press('Escape'); await p.goBack({ timeout: 400 }).catch(() => {}); await sleep(100); ok(await h.count('.ss-perm') === 1 && /can.t be stopped/.test(await h.text('.ss-perm footer')), 'the sheet stays while it saves', await h.text('.ss-perm footer'))
  await p.screenshot({ path: `${process.env.SHOTS || require('os').tmpdir()}/c9-saving.png` }); await sleep(3500); ok(!(await h.count('.ss-perm')) && same(await access(p, 'helper'), ['docs:read']), 'and closes when it is saved', await access(p, 'helper'))
})
// After a very long wait the sheet can be closed, and it does not come back over other work.
test('c9-long-wait', async (p, ok, h) => {
  await h.stub((u, b, m) => /\/providers$/.test(u) && m === 'GET', { data: { providers: [{ provider: 'anthropic', label: 'Claude', model: 'x', configured: true, base_url: '' }] } }); await h.stub((u, b) => /agent add oops/.test(b), { wait: 17000, through: true })
  await p.evaluate(() => PlovaneStudio.newAgent({ name: 'oops' })); await p.waitForSelector('.ss-new'); await p.click('.ss-new .ss-primary'); await sleep(15500); await p.click('.ss-new .ss-ghost'); ok(!(await h.count('.studio-sheet .ss-card')), 'it can be closed after 15 seconds')
  await sleep(4000); ok(!(await h.count('.studio-sheet .ss-card')) && await p.evaluate(() => !!PlovaneWhiteboard.board.board.agents.oops) && /oops was added/.test(await h.toast()), 'the agent is added without a sheet opening by itself', await h.toast())
})

// A teammate typed without pressing Enter was dropped by Save, which said "permissions saved".
test('c15-typed-teammate', async (p, ok, h) => {
  const people = () => p.evaluate(() => PlovaneWhiteboard.board.board.agents.helper.approvers); await helperWith(p, h, []); await sheetOf(p, 'helper'); await p.click('.ss-radio input[value="team"]'); await p.click('.ss-people input'); await p.keyboard.type('maya@example.com')
  await p.click('.ss-chip'); ok(await p.inputValue('.ss-people input') === 'maya@example.com', 'the name stays in the field while something else in the sheet is used', await p.inputValue('.ss-people input'))
  await sheetSave(p, h); ok(same(await people(), ['maya@example.com']), 'a teammate typed without Enter is saved', { people: await people(), toast: await h.toast() })
  await sheetOf(p, 'helper'); ok(await p.isChecked('.ss-radio input[value="team"]'), 'and still there'); await p.click('.ss-people input'); await p.keyboard.type('MAYA@example.com'); await p.keyboard.press('Enter'); await p.keyboard.type('tom'); await p.keyboard.press('Enter'); await sheetSave(p, h); ok(same(await people(), ['maya@example.com', 'tom']), 'Enter works as before, and nobody is listed twice', await people())
})

// The agent memory as the server has it, what another window or an agent does to it, and its .plc file view.
const memOp = (p, op, args = {}) => p.evaluate(async ([op, args]) => { try { return (await PlovaneWhiteboard.request('op', { method: 'POST', body: JSON.stringify({ op, args }) })).result } catch (e) { return { error: e.message } } }, [op, args])
const memNotes = async (p, facts) => { const plane = (await memOp(p, 'context.show')).graph.planes[0].id; await memOp(p, 'context.add', { name: 'notes', label: 'Notes', plane }); for (const f of facts) await memOp(p, 'context.remember', { text: `fact ${f}`, context: 'notes' }) }
const facts = async p => [...new Set(((await memOp(p, 'context.show')).text || '').match(/fact \w+/g) || [])]
const plcFile = async p => { await p.evaluate(() => PlovaneMemory.open()); await sleep(900); await p.click('.mb-more'); await p.click('#mb-more-menu [data-mode="file"]'); await sleep(300) }
const typeAfter = async (p, word, more) => { await p.click('#mb-text'); await p.evaluate(w => { const t = document.querySelector('#mb-text'), i = t.value.indexOf(w) + w.length; t.setSelectionRange(i, i) }, word); await p.keyboard.type(more) }
const boxText = p => p.inputValue('#mb-text')

// Saving the .plc file erased what agents had saved since it was opened, and said "Saved".
test('c1-save-keeps-both', async (p, ok, h) => {
  await memNotes(p, ['one', 'two']); await plcFile(p); await typeAfter(p, 'fact one', ' of mine'); await memOp(p, 'context.remember', { text: 'fact three', context: 'notes' }); await sleep(3800)
  ok((await boxText(p)).includes('fact one of mine') && /not saved.*changed meanwhile/.test(await h.text('#mb-file-state')), 'the box keeps the typed text and says the file changed', await h.text('#mb-file-state'))
  await p.keyboard.press('Meta+s'); await sleep(900); const text = (await memOp(p, 'context.show')).text
  ok(/fact one of mine/.test(text) && /fact three/.test(text) && /fact two/.test(text), 'Save keeps the edit and the memory saved meanwhile', { text: text.slice(-500), toast: await h.toast() }); ok(await boxText(p) === text && /^saved/.test(await h.text('#mb-file-state')), 'and the box shows both', await h.text('#mb-file-state'))
  await typeAfter(p, 'fact three"', ''); await p.keyboard.press('End'); await p.keyboard.press('Enter'); await p.keyboard.type('    memory "fact four"'); await memOp(p, 'context.remember', { text: 'fact five', context: 'notes' }); await p.click('[data-mb="save-file"]'); await sleep(900); ok((await facts(p)).join() === 'fact one,fact two,fact three,fact four,fact five', 'also when both added one at the same place, straight away', await facts(p))
})
// When both changed the same memory, one of the two has to go: the person decides.
test('c1-same-line', async (p, ok, h) => {
  await memNotes(p, ['one', 'two']); await plcFile(p); await typeAfter(p, 'fact one', ' of mine'); const text = (await memOp(p, 'context.show')).text; await memOp(p, 'context.save', { text: text.replace('fact one', 'fact one of theirs') })
  await p.click('[data-mb="save-file"]'); await sleep(700); ok(/fact one of theirs/.test(await h.text(ASK)), 'Save asks and shows what would go', await h.text(ASK)); await p.click(`${ASK} .secondary`); await sleep(500)
  ok(/of theirs/.test((await memOp(p, 'context.show')).text) && /of mine/.test(await boxText(p)), 'Keep editing changes nothing'); await p.click('[data-mb="save-file"]'); await sleep(700); await p.click(`${ASK} button[type=submit]`); await sleep(900); const after = (await memOp(p, 'context.show')).text; ok(/of mine/.test(after) && !/of theirs/.test(after) && /fact two/.test(after), 'Save mine saves it', after.slice(-400))
})
// Text typed in the .plc file was gone after a click outside it, or after a look at the map.
test('c1-draft-stays', async (p, ok, h) => {
  await memNotes(p, ['one']); await plcFile(p); await typeAfter(p, 'fact one', ' of mine'); await p.click('#mb-heading'); await memOp(p, 'context.remember', { text: 'fact two', context: 'notes' }); await sleep(3800); ok(/of mine/.test(await boxText(p)), 'it stays when an agent saves while the caret is elsewhere')
  await p.click('.mb-back'); await sleep(600); ok(/not saved/.test(await h.toast()), 'leaving the file says it is not saved', await h.toast()); await p.click('.mb-close'); await sleep(400); await plcFile(p); ok(/of mine/.test(await boxText(p)) && /not saved/.test(await h.text('#mb-file-state')), 'and it is still there', await h.text('#mb-file-state'))
  await p.click('[data-mb="drop-draft"]'); await sleep(200); ok(!/of mine/.test(await boxText(p)) && /fact two/.test(await boxText(p)) && !(await h.count('[data-mb="drop-draft"]')), 'Discard changes shows the file as it is', await h.text('#mb-file-state'))
  await typeAfter(p, 'fact one', ''); const caret = () => p.evaluate(() => { const t = document.querySelector('#mb-text'); return t.value.slice(0, t.selectionStart).split('\n').pop() }), was = await caret(); await memOp(p, 'context.add', { name: 'aaa', label: 'Another' }); await sleep(3800); ok(/Another/.test(await boxText(p)) && await caret() === was, 'without changes the file follows, and the caret keeps its line', { was, now: await caret() })
})
// What is typed while a slow Save is out, and a Save that fails.
test('c1-slow-save', async (p, ok, h) => {
  await memNotes(p, ['one']); await plcFile(p); let how = { wait: 1500, through: true }; await h.stub((u, b) => /context\.save/.test(b), () => how); await typeAfter(p, 'fact one', ' of mine'); await p.keyboard.press('Meta+s'); await sleep(500); await p.keyboard.type(' too'); await sleep(2200)
  ok(/fact one of mine too/.test(await boxText(p)) && /not saved/.test(await h.text('#mb-file-state')) && /fact one of mine"/.test((await memOp(p, 'context.show')).text), 'text typed while it saves stays, and counts as not saved', await h.text('#mb-file-state'))
  how = { wait: 50, abort: true }; await p.keyboard.press('Meta+s'); await sleep(700); ok(/reach/.test(await h.text('#mb-file-error')) && /mine too/.test(await boxText(p)), 'a lost connection keeps it and says why'); await sleep(3200); ok(/reach/.test(await h.text('#mb-file-error')), 'and the reason stays'); how = { through: true }; await p.keyboard.press('Meta+s'); await sleep(900); ok(/mine too"/.test((await memOp(p, 'context.show')).text) && !(await h.text('#mb-file-error')), 'the next Save works', await h.text('#mb-file-error'))
  await typeAfter(p, 'plc 1', '\nnonsense here'); await p.keyboard.press('Meta+s'); await sleep(700); ok(/line/i.test(await h.text('#mb-file-error')) && /nonsense/.test(await boxText(p)), 'a mistake is shown with its line', await h.text('#mb-file-error'))
})

// Delete in Agent memory forgot another memory than the one shown, when the list had changed somewhere else.
test('c11-forget-the-shown', async (p, ok, h) => {
  await memNotes(p, ['one', 'two', 'three', 'four', 'five', 'six']); await p.evaluate(() => PlovaneMemory.open()); await sleep(1500)
  const pick = async text => { await p.evaluate(() => document.querySelector('.mb-ctx[data-ctx="notes"]').dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))); await sleep(300); await p.click(`.mb-memlist li:has(p:text-is("${text}")) p`); await sleep(300) }, elsewhere = async text => { const c = (await memOp(p, 'context.show')).graph.contexts.find(c => c.id === 'notes'); return memOp(p, 'context.forget', { source: 'notes', index: c.memory.findIndex(m => m.text === text) }) }
  await pick('fact two'); await elsewhere('fact one'); await p.keyboard.press('Delete'); await sleep(1200); ok((await facts(p)).join() === 'fact three,fact four,fact five,fact six', 'Delete straight after a change elsewhere forgets the one shown', await facts(p))
  await pick('fact four'); await elsewhere('fact three'); await sleep(3800); ok(/fact four/.test(await h.text('#mb-inspector .mb-quote')), 'the panel keeps showing the selected memory', await h.text('#mb-inspector')); await p.click('[data-forget-sel]'); await sleep(1200); ok((await facts(p)).join() === 'fact five,fact six', '“Forget this” forgets it', await facts(p))
  await pick('fact five'); await elsewhere('fact five'); await p.keyboard.press('Delete'); await sleep(1200); ok((await facts(p)).join() === 'fact six' && /not there any more/.test(await h.toast()), 'one that is gone already takes no other with it', { left: await facts(p), toast: await h.toast() })
})
// The × in the list and "Move to" name a memory by its place too.
test('c11-list-and-move', async (p, ok, h) => {
  await memNotes(p, ['one', 'two', 'three', 'four']); await memOp(p, 'context.add', { name: 'other', label: 'Other' }); await p.evaluate(() => PlovaneMemory.open()); await sleep(1500); await p.evaluate(() => document.querySelector('.mb-ctx[data-ctx="notes"]').dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))); await sleep(300)
  const elsewhere = async text => { const c = (await memOp(p, 'context.show')).graph.contexts.find(c => c.id === 'notes'); await memOp(p, 'context.forget', { source: 'notes', index: c.memory.findIndex(m => m.text === text) }) }
  await elsewhere('fact one'); await p.click('.mb-memlist li:has(p:text-is("fact two")) [data-forget]'); await sleep(1200); ok((await facts(p)).join() === 'fact three,fact four', 'the × forgets its own memory', await facts(p))
  await memOp(p, 'context.remember', { text: 'fact five', context: 'notes' }); await sleep(3500); await p.click('.mb-memlist li:has(p:text-is("fact four")) p'); await sleep(300); await elsewhere('fact three'); await p.selectOption('[data-move]', 'other'); await sleep(1200); const g = (await memOp(p, 'context.show')).graph.contexts, of = id => g.find(c => c.id === id).memory.map(m => m.text).filter(t => /^fact/.test(t)).join(); ok(of('other') === 'fact four' && of('notes') === 'fact five', '“Move to” moves the memory shown', { other: of('other'), notes: of('notes') })
  for (const t of ['six', 'seven']) await memOp(p, 'context.remember', { text: `fact ${t}`, context: 'notes' }); await sleep(3500); await p.keyboard.press('0'); await sleep(900)
  const at = await p.evaluate(() => PlovaneMemory.graph.contexts.find(c => c.id === 'notes').memory.findIndex(m => m.text === 'fact six')), tile = await h.box(`.mb-mem[data-owner="notes"][data-index="${at}"] rect`), to = await h.box('.mb-ctx[data-ctx="other"] .mb-sq')
  await p.mouse.move(tile.cx, tile.cy); await p.mouse.down(); await p.mouse.move(to.cx - 30, to.cy, { steps: 5 }); await elsewhere('fact five'); await p.mouse.move(to.cx, to.cy, { steps: 3 }); await p.mouse.up(); await sleep(1200)
  const after = (await memOp(p, 'context.show')).graph.contexts, now = id => after.find(c => c.id === id).memory.map(m => m.text).filter(t => /^fact/.test(t)).join(); ok(now('other') === 'fact four,fact six' && now('notes') === 'fact seven', 'and so does dragging it onto another context', { other: now('other'), notes: now('notes'), toast: await h.toast() })
})

// Agent memory opened while the server was away: an empty page, "+ New context" failed without a word, and later the wrong view.
test('c12-opened-offline', async (p, ok, h, server) => {
  await server.stop(); await sleep(400); await p.evaluate(() => PlovaneMemory.open()); await sleep(1200); ok(/can.t be read right now/.test(await h.text('#mb-wait')), 'the page says the memory can’t be read', await h.text('#mb-stage'))
  for (const what of ['add-context', 'add-plane']) { await p.click('.mb-more'); await p.click(`#mb-more-menu [data-mb="${what}"]`); await sleep(700); ok(/reach/.test(await h.toast()), `${what} says why it can’t`, await h.toast()) }
  await p.click('.mb-more'); await p.click('#mb-more-menu [data-mode="file"]'); await sleep(200); await p.click('.mb-back'); await sleep(300); ok(await h.count('#mb-wait') === 1, 'a look at the file and back is fine')
  await server.start(); ok(await h.until(() => document.querySelector('.mb-plane')?.getClientRects().length && !document.querySelector('#mb-wait').getClientRects().length, null, 12000), 'once the server is back the map shows by itself', await p.evaluate(() => ({ heading: document.querySelector('#mb-heading').textContent, flat: document.querySelector('#mb-3d').hidden })))
  await p.click('.mb-more'); await p.click('#mb-more-menu [data-mb="add-context"]'); await sleep(1200); ok((await memOp(p, 'context.show')).graph.contexts.length === 2, 'and “+ New context” works')
})

// A timer stood still until something else changed on the board, and the widgets that act as buttons ignored the keyboard.
test('c8-timer-counts', async (p, ok, h) => {
  const time = id => p.evaluate(id => [...document.querySelectorAll(`.widget-strip [data-timer="${id}"], .widget-strip .wg-timer`)].find(n => (n.closest('.wg').title || '').startsWith(id))?.closest('.wg').innerText.replace(/\s+/g, ' ') || '', id)
  const secs = t => +(t.match(/(\d+)s(?! left)/) || [])[1], left = t => +(t.match(/(\d+)s left/) || [])[1]
  await h.cmd('/widget put plain --kind timer --label plain'); await h.cmd('/task start Import --estimate 50s'); await h.cmd('/widget put task --kind timer --label task --track task:Import'); await sleep(500)
  const [a, b] = [await time('plain'), await time('task')]; await sleep(5000); const [c, d] = [await time('plain'), await time('task')]; ok(secs(c) - secs(a) >= 4 && secs(c) - secs(a) <= 6, 'a timer counts by itself on an idle board', { a, c }); ok(secs(d) - secs(b) >= 4 && left(b) - left(d) >= 4, 'one that follows a task counts both ways', { b, d })
  await h.cmd('/task done Import'); await sleep(500); const e = await time('task'); await sleep(3200); ok(await time('task') === e && /\d+s/.test(e), 'and stands still when the task is done', { e, now: await time('task') })
  const real = await p.evaluate(async () => (await PlovaneWhiteboard.request('board')).widgets.find(w => w.id === 'plain').elapsed), shown = secs(await time('plain')); ok(Math.abs(real - shown) <= 1, 'the time shown is the server’s', { real, shown }); await h.cmd('/widget remove plain'); await sleep(300); ok(await time('plain') === '', 'a removed timer is gone')
})
test('c8-widget-keys', async (p, ok, h) => {
  await h.explorer(); const id = await h.id('src'); await h.cmd(`/widget put w3 --kind status --label Tests --on ${id}`); await h.cmd('/widget put w4 --kind timer --label Clock'); await sleep(500); const from = await h.focus()
  await p.focus('.widget-strip [data-widget-on]'); await h.cmd('/widget put w5 --kind note --label Note --text hi'); await sleep(500); ok(await p.evaluate(() => !!document.activeElement.closest('[data-widget-on]')), 'the keyboard stays on a widget when the board changes')
  await p.keyboard.press('Enter'); await sleep(1300); ok(await h.focus() === 'src' && from !== 'src', 'Enter on a widget goes to its block', { from, now: await h.focus() })
  await h.key('Escape'); await sleep(1300); const back = await h.focus(); await p.focus('.widget-strip [data-widget-on]'); await p.keyboard.press('Space'); await sleep(1300); ok(back !== 'src' && await h.focus() === 'src', 'and so does Space', { back, now: await h.focus() })
})

// Whose context each memory is in, as the server has it; and the question that is open.
const factsOf = async p => Object.fromEntries((await memOp(p, 'context.show')).graph.contexts.map(c => [c.id, c.memory.map(m => m.text).filter(t => /^fact/.test(t)).join()]))
const swapText = async (p, from, to) => memOp(p, 'context.save', { text: (await memOp(p, 'context.show')).text.replace(from, to) })

// A memory an agent saved while "The same lines were changed" was on the screen was gone after "Save mine".
test('c1a-saved-while-asked', async (p, ok, h) => {
  await memNotes(p, ['one', 'two']); await plcFile(p); await typeAfter(p, 'fact one', ' mine'); await swapText(p, 'fact one', 'fact one theirs'); await p.click('[data-mb="save-file"]'); await sleep(700); ok(/fact one theirs/.test(await h.text(ASK)), 'the question is open', await h.text(ASK))
  await memOp(p, 'context.remember', { text: 'fact late', context: 'notes' }); await p.click(`${ASK} button[type=submit]`); await sleep(1200); let now = await factsOf(p); ok(now.notes === 'fact one mine,fact two,fact late' && !(await h.count(ASK)), 'the memory saved meanwhile stays, without a second question', { now, toast: await h.toast() })
  await typeAfter(p, 'fact two', ' mine'); await swapText(p, 'fact two', 'fact two theirs'); await p.click('[data-mb="save-file"]'); await sleep(700); await swapText(p, 'fact two theirs', 'fact two again'); await p.click(`${ASK} button[type=submit]`); await sleep(900)
  ok(/fact two again/.test(await h.text(ASK)), 'a line changed once more is asked about once more', await h.text(ASK)); await p.click(`${ASK} button[type=submit]`); await sleep(1000); now = await factsOf(p); ok(now.notes === 'fact one mine,fact two mine,fact late', 'and then mine is saved', now)
})
// A memory an agent saved in the last context ended up in the new context typed under it.
test('c1b-own-context', async (p, ok, h) => {
  await memNotes(p, ['one', 'two']); await plcFile(p); await typeAfter(p, 'fact two', ''); await p.keyboard.press('End'); await p.keyboard.type('\n  context fresh area 21,3 to 28,10\n    memory "fact of fresh"'); await memOp(p, 'context.remember', { text: 'fact late', context: 'notes' }); await p.click('[data-mb="save-file"]'); await sleep(1200)
  const now = await factsOf(p); ok(now.notes === 'fact one,fact two,fact late' && now.fresh === 'fact of fresh', 'each memory is in its own context', { now, error: await h.text('#mb-file-error'), ask: await h.text(ASK) })
  const text = (await memOp(p, 'context.show')).text, lines = text.split('\n'), i = lines.findIndex(l => /context notes/.test(l)), j = lines.findIndex(l => /context fresh/.test(l)); await p.fill('#mb-text', [...lines.slice(0, i), ...lines.slice(j)].join('\n')); await memOp(p, 'context.remember', { text: 'fact last', context: 'notes' }); await p.click('[data-mb="save-file"]'); await sleep(800)
  ok(/fact last/.test(await h.text(ASK)), 'one saved in a context I removed is asked about', await h.text(ASK)); await p.click(`${ASK} .secondary`); await sleep(400); ok((await factsOf(p)).notes === 'fact one,fact two,fact late,fact last', 'and Keep editing changes nothing', await factsOf(p))
})
// A comment typed in the .plc file was dropped by Save, which said "Saved".
test('o7-comments', async (p, ok, h) => {
  await memNotes(p, ['one']); await plcFile(p); await typeAfter(p, 'plc 1', '\n# my note'); await typeAfter(p, 'fact one', ' # not a comment'); await p.keyboard.press('Meta+s'); await sleep(800); const asked = await h.text(ASK); ok(/no comments/.test(asked) && /# my note/.test(asked) && !/not a comment/.test(asked) && !/kept by Atlas/.test(asked), 'Save says which comments would go', asked)
  await p.click(`${ASK} .secondary`); await sleep(400); ok(/# my note/.test(await boxText(p)) && /not saved/.test(await h.text('#mb-file-state')) && !/not a comment/.test((await memOp(p, 'context.show')).text), 'Keep editing keeps them and saves nothing', await h.text('#mb-file-state'))
  await p.click('[data-mb="save-file"]'); await sleep(800); await p.screenshot({ path: `${process.env.SHOTS || require('os').tmpdir()}/o7-asked.png` }); await p.click(`${ASK} button[type=submit]`); await sleep(1000); ok(!/# my note/.test(await boxText(p)) && /fact one # not a comment/.test((await memOp(p, 'context.show')).text) && /^saved/.test(await h.text('#mb-file-state')), 'Save without them saves the rest', await h.text('#mb-file-state'))
  await typeAfter(p, 'fact one', ' more'); await p.keyboard.press('Meta+s'); await sleep(900); ok(!(await h.count(ASK)) && /fact one more/.test((await memOp(p, 'context.show')).text), 'without comments it asks nothing', await h.text(ASK))
})

const reaches = async (p, name, paths) => { const token = await p.evaluate(async name => (await PlovaneWhiteboard.request(`agents/${name}/token`, { method: 'POST', body: '{}' })).token, name), out = {}; for (const path of paths) out[path] = await p.evaluate(([path, token]) => PlovaneWhiteboard.request('command', { method: 'POST', headers: { Authorization: `Bearer ${token}` }, body: JSON.stringify({ command: `/files ${path}` }) }).then(() => 'yes', e => e.message), [path, token]); return out }
const elsewhere = (p, command) => p.evaluate(command => PlovaneWhiteboard.request('command', { method: 'POST', body: JSON.stringify({ command, confirm: true }) }).then(() => 'ok', e => e.message), command)
const rowOrder = p => p.evaluate(() => [...document.querySelectorAll('.ss-grants code')].map(c => c.textContent))

// "Blocked" on a folder with a one-letter name did not block it while the agent could edit the whole project.
test('o1-one-letter-folder', async (p, ok, h) => {
  h.write('a/one.py', 'x = 1\n'); h.write('b/two.py', 'x = 1\n'); await helperWith(p, h, [['.', 'read-write'], ['docs', 'read']]); await sheetOf(p, 'helper'); await add('a')(p); await set('a', 'Blocked')(p); const shown = await rowOrder(p); await sheetSave(p, h)
  let r = await reaches(p, 'helper', ['a', 'docs', 'src']); ok(/no read access/.test(r.a) && r.docs === 'yes' && r.src === 'yes', 'the agent itself is refused', { r, saved: await access(p, 'helper') }); await sheetOf(p, 'helper'); ok(same(await rowOrder(p), shown) && same(shown, ['Whole project', 'docs', 'a']), 'the rows keep their order', { shown, now: await rowOrder(p) }); await p.keyboard.press('Escape'); await sleep(200)
  await h.cmd('/agent add other'); for (const [path, mode] of [['.', 'read-write'], ['b', 'none']]) await elsewhere(p, `/agent grant other ${path} --mode ${mode}`); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(300); await sheetOf(p, 'other'); await sheetSave(p, h); r = await reaches(p, 'other', ['b', 'src']); ok(/no read access/.test(r.b) && r.src === 'yes', 'Save puts it right for one blocked with a command', { r, toast: await h.toast() })
  await sheetOf(p, 'other'); await set('.', 'Blocked')(p); await set('b', 'Can read')(p); await sheetSave(p, h); r = await reaches(p, 'other', ['b', 'src']); ok(r.b === 'yes' && /no read access/.test(r.src), 'and the other way round', r)
})
// With access given by area only, the sheet said the agent can't read or change any file.
test('o2-access-by-area', async (p, ok, h) => {
  await helperWith(p, h, [['docs', 'read']]); await elsewhere(p, '/agent region helper --area 0,0,500,400 --mode read-write'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(300); await sheetOf(p, 'helper'); const part = async () => (await h.text('.ss-perm')).split('Who can give')[0]
  ok(/area 0,0,500,400: read-write/.test(await part()), 'the sheet shows it', await part()); await drop('docs')(p); ok(/area 0,0,500,400: read-write/.test(await part()) && !/Nothing yet/.test(await part()), 'also when no folder is left', await part()); await sheetSave(p, h)
  const areas = await p.evaluate(() => PlovaneWhiteboard.board.board.agents.helper.regions); ok(areas.length === 1 && areas[0].mode === 'read-write', 'and Save leaves it', areas); ok(/area 0,0,500,400/.test(await p.evaluate(() => document.querySelector('.agent-bubble[data-agent="helper"] .ab-avatar').getAttribute('aria-label'))), 'its bubble names it too')
})
// Instructions and teammates set somewhere else while the sheet was open were overwritten without a word.
test('o3-changed-elsewhere', async (p, ok, h) => {
  const agent = () => p.evaluate(async () => { const a = (await PlovaneWhiteboard.request('board', { headers: { 'X-Plovane-Board': PlovaneWhiteboard.MAIN_BOARD } })).board.agents.helper; return { instructions: a.instructions, approvers: a.approvers, grants: a.grants.map(g => g.path) } }), box = () => p.inputValue('.ss-perm textarea')
  await helperWith(p, h, []); await sheetOf(p, 'helper'); await add('docs')(p); await elsewhere(p, '/agent configure helper --instructions "Set elsewhere" --approvers maya'); await sheetSave(p, h); let a = await agent()
  ok(await h.count('.ss-perm') === 1 && await box() === 'Set elsewhere' && /maya/.test(await h.text('.ss-people')) && /instructions and approvers were changed somewhere else/.test(await h.toast()) && a.instructions === 'Set elsewhere' && !a.grants.length, 'the sheet shows them before it saves', { a, box: await box(), toast: await h.toast() }); await sheetSave(p, h); a = await agent(); ok(!(await h.count('.ss-perm')) && a.instructions === 'Set elsewhere' && same(a.approvers, ['maya']) && same(a.grants, ['docs']), 'then Save keeps all of it', a)
  await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', 'My own words'); await elsewhere(p, '/agent configure helper --instructions "Their words"'); await sheetSave(p, h); ok(await box() === 'My own words\nTheir words' && (await agent()).instructions === 'Their words', 'when both changed them, both are shown', await box()); await p.fill('.ss-perm textarea', 'My own words'); await sheetSave(p, h); ok((await agent()).instructions === 'My own words', 'and the person decides', await agent())
  await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', 'First'); let lost = true; await p.route(u => u.pathname.endsWith('/whiteboard/op'), async route => { if (!lost || !/agent\.configure/.test(route.request().postData() || '')) return route.fallback(); lost = false; await route.fetch(); return route.abort() }); await sheetSave(p, h); await p.fill('.ss-perm textarea', 'Second'); await sheetSave(p, h); ok(!(await h.count('.ss-perm')) && (await agent()).instructions === 'Second', 'a Save whose answer was lost does not count as somebody else', { a: await agent(), toast: await h.toast() })
})
// Enter in "Search folders and files" saved and closed the sheet, and the folder was not added.
test('o4-enter-in-search', async (p, ok, h) => {
  h.write('a_docs/x.md', 'x\n'); await helperWith(p, h, []); await sheetOf(p, 'helper'); const find = async text => { await p.click('[data-ss="pick"]'); await p.keyboard.type(text); await p.keyboard.press('Enter'); await sleep(300) }
  await find('docs'); ok(await h.count('.ss-perm') === 1 && same(await rowOrder(p), ['docs']) && !(await access(p, 'helper')).length, 'Enter adds the folder of that name and saves nothing', { rows: await rowOrder(p), toast: await h.toast() })
  await find('zzz'); ok(await h.count('.ss-perm') === 1 && await p.inputValue('.ss-picker input') === 'zzz' && same(await rowOrder(p), ['docs']), 'with nothing found it does nothing', await rowOrder(p)); await p.fill('.ss-picker input', ''); await p.keyboard.press('Enter'); await sleep(200); ok(same(await rowOrder(p), ['docs']) && await h.count('.ss-picker') === 1, 'nor with nothing typed', await rowOrder(p))
  await p.keyboard.type('half'); await p.keyboard.press('Enter'); await sleep(200); ok(same(await rowOrder(p), ['docs', 'src/core/half.py']), 'and it finds a file', await rowOrder(p)); await sheetSave(p, h); ok(same(await access(p, 'helper'), ['docs:read', 'src/core/half.py:read']), 'Save saves both', await access(p, 'helper'))
})
// In a narrow window the access rows did not show which folder they are for.
test('o5-narrow-rows', async (p, ok, h) => {
  await helperWith(p, h, [['.', 'read'], ['src/core/long_file.py', 'none']]); await p.evaluate(() => PlovaneStudio.permissions('helper')); await p.waitForSelector('.ss-perm'); await sleep(300)
  for (const width of [375, 320, 480]) { await p.setViewportSize({ width, height: 700 }); await sleep(300); const seen = await p.evaluate(() => [...document.querySelectorAll('.ss-grants li')].map(li => { const c = li.querySelector('code'), all = li.getBoundingClientRect(); return { name: c.textContent, whole: c.clientWidth > 30 && c.scrollWidth <= c.clientWidth + 1, inside: [...li.children].every(n => n.getBoundingClientRect().right <= all.right + 1) && all.right <= innerWidth } })); ok(seen.length === 2 && seen.every(x => x.whole && x.inside), `at ${width} px each row shows its name`, seen); await p.screenshot({ path: `${process.env.SHOTS || require('os').tmpdir()}/o5-${width}.png` }) }
})
// A removed timer came back with Undo as "–" and did not count.
test('o6-timer-back', async (p, ok, h) => {
  const time = () => p.evaluate(() => document.querySelector('.widget-strip .wg-timer .wg-num')?.textContent || ''); await h.cmd('/widget put t1 --kind timer --label One'); await sleep(2500); await h.cmd('/widget remove t1'); await sleep(1500); ok(await time() === '', 'the timer is gone', await time())
  await h.undo(); const a = await time(); await sleep(3000); const b = await time(); ok(parseInt(a) >= 4 && parseInt(b) - parseInt(a) >= 2, 'Undo brings it back with its time, and it counts', { a, b }); await p.reload(); await h.until(() => document.querySelector('.widget-strip .wg-timer')); await sleep(500); const c = await time(); ok(parseInt(c) >= parseInt(b), 'also after a reload', { b, c })
  await h.cmd('/widget remove t1'); await h.cmd('/widget put t1 --kind timer --label One'); await sleep(1200); ok(parseInt(await time()) <= 3, 'a new timer of that name starts again', await time())
})

// --- sharing ---

const shareStore = root => path.join(path.dirname(root), 'shared.json')
const sharing = root => ({ PLOVANE_COLLAB_STORE: `file:${shareStore(root)}`, PLOVANE_COLLAB_USER: 'me:me@example.com' }) // the server's own file store
/**
 * Input: root (string), links (string[])
 * Output: string[]
 * Processing: What each invite link really gives: another person opens each one, through the server's own code.
 * Changed by: Claude Code
 * Date: 2026-12-25
 */
const accept = (root, links) => JSON.parse(execFileSync(PYTHON, ['-c', `import json, sys
from backend.whiteboard.collab import FileStore, token_from
store = FileStore(sys.argv[1])
print(json.dumps([store.accept_invite({"id": f"guest{i}", "email": f"guest{i}@example.com", "jwt": None}, token_from(link))["role"] for i, link in enumerate(sys.argv[2:])]))`, shareStore(root), ...links], { cwd: REPO, env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' } }).toString())
const invites = root => Object.values(JSON.parse(fs.readFileSync(shareStore(root), 'utf8')).invites || {})
const picked = p => p.evaluate(() => [document.querySelector('#collab-role').value, document.querySelector('#collab-days').value].join())

// "Can view, 1 day" was picked, and the link gave edit rights for 7 days.
test('d1-invite-as-picked', async (p, ok, h) => {
  await p.click('#collab-share'); await p.click('[data-collab="share"]'); await p.waitForSelector('#collab-role'); await sleep(600)
  ok(await picked(p) === 'editor,7', 'the pickers start at Can edit and 7 days', await picked(p))
  const links = [], want = []
  for (const role of ['viewer', 'editor']) for (const days of ['1', '7', '30']) {
    await p.selectOption('#collab-role', role); await p.selectOption('#collab-days', days); const old = links.at(-1) || ''
    await p.click('[data-collab="invite"]'); await h.until(old => { const n = document.querySelector('#collab-link'); return n && n.value !== old && !document.querySelector('[data-collab="invite"]').disabled }, old)
    links.push(await p.inputValue('#collab-link')); want.push(role)
    const kept = invites(h.root), last = kept.at(-1), left = (last.expires_at - Date.now() / 1000) / 86400
    ok(kept.length === links.length && last.role === role && Math.abs(left - days) < .01, `${role}, ${days} days: the server keeps exactly that`, { role: last.role, days: left })
    ok(await picked(p) === `${role},${days}` && (await h.text('.collab-small')).includes(role === 'viewer' ? 'Can view' : 'Can edit'), 'the pickers keep the choice and the line under the link says it', { picked: await picked(p), line: await h.text('.collab-small') })
  }
  const got = accept(h.root, links); ok(got.join() === want.join(), 'each person who opens a link gets the access that was picked', { got, want })
}, [1440, 900], sharing)
// The same with the keyboard, and with somebody joining between the choice and the press.
test('d1-invite-other-ways', async (p, ok, h) => {
  await p.click('#collab-share'); await p.click('[data-collab="share"]'); await p.waitForSelector('#collab-role'); await sleep(600)
  await p.focus('#collab-role'); await p.keyboard.type('Can v'); await p.focus('#collab-days'); await p.keyboard.type('30'); await sleep(200); ok(await picked(p) === 'viewer,30', 'picked with the keyboard', await picked(p))
  let joined = false; await p.route(/collab\/sync/, async r => { const reply = await r.fetch(), env = await reply.json(); env.data.presence = [...env.data.presence || [], { user_id: 'guest9', email: 'g@example.com', color: '#123456' }]; joined = true; return r.fulfill({ response: reply, json: env }) }); await sleep(2500)
  ok(joined && await picked(p) === 'viewer,30', 'the choice stays when somebody joins', await picked(p)); await p.unroute(/collab\/sync/)
  await p.focus('[data-collab="invite"]'); await p.keyboard.press('Enter'); await p.waitForSelector('#collab-link'); ok(accept(h.root, [await p.inputValue('#collab-link')]).join() === 'viewer', 'the person who opens it can only view')
  await p.click('.collab-x'); await p.click('#collab-share'); await sleep(900); ok(await picked(p) === 'viewer,30', 'it is still there when Share is opened again', await picked(p))
  const before = invites(h.root).length; for (const id of ['#collab-role', '#collab-days']) { await p.evaluate(id => { const n = document.querySelector(id); n.dataset.was = n.value; n.selectedIndex = -1 }, id); await p.click('[data-collab="invite"]'); await sleep(900); ok(invites(h.root).length === before && await h.count('.collab-error') === 1, `with no value in ${id} no link is made`, { invites: invites(h.root).slice(before), said: await h.text('.collab-error') }) }
}, [1440, 900], sharing)
// The Share panel said "Failed to fetch" while the server was away.
test('d26-share-offline', async (p, ok, h, server) => {
  const says = () => h.text('#collab-panel')
  await server.stop(); await p.click('#collab-share'); await sleep(900); ok(/Can.t reach the whiteboard server/.test(await says()) && !/Failed to fetch/.test(await says()), 'Share says the server cannot be reached', await says())
  await p.click('.collab-x'); await server.start(); await h.until(() => /Live/.test(document.querySelector('#live-status').textContent), null, 20000); await p.click('#collab-share'); await sleep(1200); ok(!/Can.t reach/.test(await says()), 'and works when it is back', await says())
  await p.click('[data-collab="share"]'); await p.waitForSelector('#collab-role'); await server.stop(); await p.click('[data-collab="invite"]'); await sleep(700); ok(/Can.t reach the whiteboard server/.test(await h.text('.collab-error')), 'so does a button in the panel', await h.text('.collab-error'))
}, [1440, 900], sharing)

// --- the verified library, quick open and the file list ---

const ENTRIES = ['alpha', 'beta', 'gamma'].map((name, i) => ({ block_id: `b${i}`, name, description: `${name} thing`, repo: 'r', category: 'testing', signature: `${name}()`, language: i ? 'python' : 'javascript', license: 'MIT' }))
/**
 * Input: h (helpers), code (() => reply: what the server says when one function's code is asked for)
 * Output: Promise<string[]>
 * Processing: A library of three functions without the model's weights; gives the code requests it saw.
 * Changed by: Claude Code
 * Date: 2026-12-25
 */
const library = async (h, code = () => ({})) => {
  await h.stub((u, b) => /library\.browse/.test(b), { data: { result: { entries: ENTRIES, total: 3, languages: { python: 2, javascript: 1 }, categories: { testing: 3 } } } })
  return h.stub((u, b) => /library\.show/.test(b), b => { const e = ENTRIES.find(e => b.includes(`"${e.block_id}"`)); return { data: { result: { ...e, code: `def ${e.name}():\n    pass\n`, source_permalink: 'http://127.0.0.1/x' } }, ...code(e) } })
}
const SEARCH = '.lib-search input', INTO = '.lib-detail input[name=into]', row = n => `.lib-row >> nth=${n}`
const focused = p => p.evaluate(() => document.activeElement.id || document.activeElement.className || document.activeElement.tagName)
const clearToast = p => p.evaluate(() => { document.querySelector('#toast').textContent = '' })

// After a search without a match, the first function showed "Pick a function to see its code" however often it was pressed.
test('d3-code-after-no-match', async (p, ok, h) => {
  const asked = await library(h); await p.keyboard.press('Meta+k'); await sleep(500)
  await p.fill(SEARCH, 'zzzz'); await sleep(250); ok(/Pick a function/.test(await h.text('.lib-detail')), 'nothing matches: no function is shown'); await p.fill(SEARCH, ''); await sleep(400); ok(/def alpha/.test(await h.text('.lib-code')), 'the first function is back with its code', await h.text('.lib-detail'))
  await p.fill(SEARCH, 'zzzz'); await sleep(250); await p.fill(SEARCH, 'alp'); await sleep(300); ok(/def alpha/.test(await h.text('.lib-code')), 'also when the search leaves only that one'); const n = asked.length; await p.keyboard.type('ha', { delay: 120 }); await sleep(250); ok(asked.length === n, 'typing on does not load the same code again', asked.length - n)
})
// "Insert into" still named the folder the board had been in before, and the code went there.
test('d4-insert-into-here', async (p, ok, h) => {
  await library(h); const into = () => p.inputValue(INTO), at = async f => { if (f) await h.fly(f); await p.keyboard.press('Meta+k'); await sleep(400); return into() }
  ok(await at() === 'lib', 'at the top it suggests lib'); await p.keyboard.press('Escape'); await h.explorer()
  ok(await at('src/web') === 'src/web', 'in src/web it suggests that', await into()); await p.keyboard.press('Escape'); ok(await at('src/core') === 'src/core', 'and in src/core that', await into())
  await p.fill(INTO, 'src/mine'); await p.click(row(1)); await sleep(300); ok(await into() === 'src/mine', 'a typed folder stays for the next function', await into())
  const sent = await h.stub((u, b) => /library\.insert/.test(b), { data: { result: { file: 'src/mine/beta.py' } } }); await p.click('[data-lib="insert"]'); await sleep(500); ok(sent.length === 1 && /"into":"src\/mine"/.test(sent[0]), 'and the code goes there', sent)
  ok(await at() === 'src/core', 'the next time it suggests the folder the board is at', await into())
})
// Words typed while "Search by meaning" was thinking got the answer to the old words.
test('d5-meaning-of-old-words', async (p, ok, h) => {
  await library(h); let reply = { wait: 1200, data: { result: { recommendations: [{ block_id: 'b2', name: 'gamma', score: .9 }] } } }; const asked = await h.stub((u, b) => /library\.rank/.test(b), () => reply)
  const ask = async () => { await p.fill(SEARCH, 'chunk a list'); await sleep(150); await p.locator('[data-lib="meaning"]').first().click(); await sleep(150) }, list = async () => (await p.locator('.lib-row b').allInnerTexts()).join()
  await p.keyboard.press('Meta+k'); await sleep(500); await ask(); ok(/Asking/.test(await h.text('.lib-count')), 'it says it is asking'); await p.fill(SEARCH, 'alpha'); await sleep(1700); ok(await list() === 'alpha' && /1 of 3/.test(await h.text('.lib-count')), 'the list is about the words in the box', { list: await list(), count: await h.text('.lib-count') })
  await ask(); await p.fill(SEARCH, 'beta'); await sleep(150); await p.click('[data-lib="meaning"]'); await sleep(200); ok(asked.length === 3 && /"beta"/.test(asked[2]), 'the new words can be asked about at once', asked); await sleep(1500); ok(await list() === 'gamma' && /1 closest/.test(await h.text('.lib-count')), 'and get their answer', await list())
  await p.fill(SEARCH, ''); await sleep(150); await ask(); await p.click('[data-language="javascript"]'); await sleep(1600); ok(!/closest/.test(await h.text('.lib-count')), 'a language chosen meanwhile drops the answer too', await h.text('.lib-count')); await p.click('[data-language=""]')
  await ask(); await p.click('[data-category="testing"]'); await sleep(150); ok(/Asking/.test(await h.text('.lib-count')), 'another kind keeps asking', await h.text('.lib-count')); await sleep(1500); ok(await list() === 'gamma', 'and shows the answer'); await p.click('[data-lib="clear-meaning"]'); await p.fill(SEARCH, ''); await sleep(200); ok(/All 3/.test(await h.text('.lib-count')) || await list() === 'alpha,beta,gamma', 'Back to all works', await list())
  reply = { wait: 300, error: { code: 'X', message: 'No model here' } }; await ask(); await sleep(600); ok(/No model here/.test(await h.toast()) && !/Asking/.test(await h.text('.lib-count')), 'an error ends the asking and is shown', await h.toast())
})
// Code that could not be loaded stayed away, and Copy did nothing and said nothing.
test('d19-code-tried-again', async (p, ok, h) => {
  let bad = { status: 500, data: undefined, error: { code: 'X', message: 'Could not read it' } }; const asked = await library(h, () => bad); await p.keyboard.press('Meta+k'); await sleep(500); ok(/Could not read it/.test(await h.text('.lib-code')), 'it says why there is no code')
  await p.click('[data-lib="copy"]'); await sleep(200); ok(/Could not read it/.test(await h.toast()), 'Copy says why it cannot', await h.toast()); await p.fill(SEARCH, 'al'); await sleep(200); await p.fill(SEARCH, ''); await sleep(1200); ok(asked.length === 1, 'it is not asked for again by itself', asked.length)
  bad = {}; await p.click(row(0)); await sleep(400); ok(/def alpha/.test(await h.text('.lib-code')), 'pressing the function again loads it', await h.text('.lib-code'))
  bad = { status: 500, data: undefined, error: { code: 'X', message: 'Could not read it' } }; await p.click(row(1)); await sleep(300); await p.keyboard.press('Meta+k'); await sleep(200); bad = {}; await p.keyboard.press('Meta+k'); await sleep(400); ok(/def beta/.test(await h.text('.lib-code')), 'so does opening the library again', await h.text('.lib-code'))
  bad = { wait: 700 }; await p.click(row(2)); await p.click('[data-lib="copy"]'); await sleep(150); ok(/still loading/.test(await h.toast()), 'Copy too early says the code is loading', await h.toast()); await p.click(row(0)); await p.click(row(2)); await sleep(1600); ok(await p.locator('.lib-detail dt:text-is("Source")').count() === 1, 'going to and fro does not show the source twice')
})
// ↓ in "Insert into" went to the next function and threw the typed folder away.
test('d20-arrows-in-folder', async (p, ok, h) => {
  await library(h); const at = () => h.text('.lib-row.sel b'); await p.keyboard.press('Meta+k'); await sleep(500); await p.click(INTO); await p.fill(INTO, 'src/mine'); await p.keyboard.press('ArrowDown'); await sleep(150); await p.keyboard.press('ArrowUp'); await sleep(150)
  ok(await at() === 'alpha' && await p.inputValue(INTO) === 'src/mine' && await p.evaluate(() => document.activeElement.name) === 'into', 'the folder, the function and the focus stay', { at: await at(), into: await p.inputValue(INTO), focus: await focused(p) }); await p.focus(SEARCH); await p.keyboard.press('ArrowDown'); await sleep(150); ok(await at() === 'beta', 'in the search box ↓ still moves in the list', await at())
})
// While one function was being inserted, Insert on another one looked ready, did nothing, and the library closed.
test('d21-second-insert', async (p, ok, h) => {
  await library(h); const sent = await h.stub((u, b) => /library\.insert/.test(b), { wait: 1200, data: { result: { file: 'lib/x.py' } } }), button = () => p.evaluate(() => { const b = document.querySelector('[data-lib=insert]'); return `${b.textContent} ${b.disabled}` })
  await p.keyboard.press('Meta+k'); await sleep(500); await p.click('[data-lib="insert"]'); await sleep(100); ok(await button() === 'Inserting… true', 'the button is off while it inserts', await button()); await p.click(row(2)); await sleep(200); ok(await button() === 'Inserting… true', 'also for another function', await button())
  await sleep(1500); ok(await h.count('.lib-sheet') === 1 && await h.text('.lib-row.sel b') === 'gamma' && /Inserted alpha/.test(await h.toast()) && await button() === 'Insert false', 'the library stays on the function shown and says what was inserted', { open: await h.count('.lib-sheet'), toast: await h.toast(), button: await button() })
  await p.dblclick('[data-lib="insert"]'); await sleep(1700); ok(sent.length === 2 && /b2/.test(sent[1]) && !(await h.count('.lib-sheet')), 'then the other one is inserted, once, and the library closes', sent)
})
// ⌘K did not close the library it had opened, and ⌘P there went to the browser, which prints.
test('d23-keys-in-library', async (p, ok, h) => {
  await library(h); await p.keyboard.press('Meta+k'); await sleep(400); await p.keyboard.press('Meta+k'); await sleep(200); ok(!(await h.count('.lib-sheet')), '⌘K closes the library again'); await p.keyboard.press('Meta+k'); await sleep(300); await p.click(INTO); await p.keyboard.press('Meta+k'); await sleep(200); ok(!(await h.count('.lib-sheet')), 'also from the folder box')
  await p.keyboard.press('Meta+k'); await sleep(300); await p.evaluate(() => document.addEventListener('keydown', e => { if (e.key === 'p') window.stopped = e.defaultPrevented })); await p.keyboard.press('Meta+p'); await sleep(600); ok(await p.evaluate(() => window.stopped) && await h.count('.quick-open') === 1 && !(await h.count('.lib-sheet')) && await focused(p) === 'qo-input', '⌘P goes from the library to quick open', { stopped: await p.evaluate(() => window.stopped), focus: await focused(p) })
  await p.keyboard.press('Meta+k'); await sleep(300); ok(!(await h.count('.quick-open')) && await h.count('.lib-sheet') === 1 && await p.evaluate(() => document.activeElement.closest('.lib-search') !== null), 'and ⌘K back again'); const before = await h.names(); await p.keyboard.press('Meta+z'); await sleep(500); ok(await h.count('.lib-sheet') === 1 && (await h.names()).join() === before.join(), 'the board’s other shortcuts stay out')
})
// ⌘P or ⌘K and Escape in the middle of a sentence: the rest of it was not typed, and its "f" went to full screen.
test('d16-focus-back', async (p, ok, h) => {
  await library(h); const relaxed = () => p.evaluate(() => document.body.classList.contains('relax'))
  for (const [k, leave] of [['Meta+p', 'Escape'], ['Meta+k', 'Escape'], ['Meta+k', 'Meta+k'], ['Meta+p', 'press beside it'], ['Meta+k', 'press beside it'], ['Meta+p', '⌘K and Escape']]) {
    await p.click('#prompt-input'); await p.fill('#prompt-input', ''); await p.keyboard.type('show the '); await p.keyboard.press(k); await sleep(400)
    if (leave === 'press beside it') await p.mouse.click(5, 450); else if (leave === '⌘K and Escape') { await p.keyboard.press('Meta+k'); await sleep(200); await p.keyboard.press('Escape') } else await p.keyboard.press(leave); await sleep(200)
    await p.keyboard.type('flow'); await sleep(300); ok(await p.inputValue('#prompt-input') === 'show the flow' && !(await relaxed()), `${k}, then ${leave}: typing goes on in the prompt`, { v: await p.inputValue('#prompt-input'), full: await relaxed() }); if (await relaxed()) await p.keyboard.press('Escape')
  }
  await p.keyboard.press('Meta+p'); await sleep(600); await p.fill('.qo-input', 'half'); await p.keyboard.press('Enter'); await sleep(900); ok(await focused(p) !== 'prompt-input' && /half/.test(await h.text('.code-panel')), 'a chosen file does not send the keyboard back to the prompt', await focused(p)); await p.click('.cp-close')
  await h.stub((u, b) => /library\.insert/.test(b), { data: { result: { file: 'lib/alpha.py' } } }); await p.click('#prompt-input'); await p.keyboard.press('Meta+k'); await sleep(400); await p.click('[data-lib="insert"]'); await sleep(600); ok(!(await h.count('.lib-sheet')) && await focused(p) !== 'prompt-input', 'nor does Insert', await focused(p))
})
test('d16-focus-back-editor', async (p, ok, h) => {
  await library(h); await h.side('files'); await p.evaluate(() => PlovaneWorkbench.open('src/core/half.py')); await sleep(900); await p.click('.wb-input'); await p.keyboard.press('Meta+ArrowUp'); for (let i = 0; i < 4; i++) await p.keyboard.press('ArrowRight')
  for (const k of ['Meta+p', 'Meta+k']) { await p.keyboard.press(k); await sleep(400); await p.keyboard.press('Escape'); await sleep(200) } await p.keyboard.type('X'); ok((await p.inputValue('.wb-input')).startsWith('def Xhalf'), 'the file editor keeps its focus and its caret', (await p.inputValue('.wb-input')).slice(0, 20))
})
// ⌘K and ⌘P with a dialog open: the library or quick open came up behind it.
test('d22-behind-dialogs', async (p, ok, h) => {
  await library(h); const hidden = async () => !(await h.count('.lib-sheet')) && !(await h.count('.quick-open')); await p.evaluate(() => { window.stopped = []; window.addEventListener('keydown', e => { if (e.metaKey && 'kp'.includes(e.key)) window.stopped.push(e.defaultPrevented) }) })
  for (const [what, open, shut] of [['Settings', () => p.click('[data-action="settings"]')], ['New file', () => h.menu('File', 'New file')], ['All whiteboards', () => p.click('[data-action="mission-control"]')], ['Agent memory', () => p.evaluate(() => PlovaneMemory.open()), () => p.evaluate(() => PlovaneMemory.close())]]) {
    await open(); await sleep(900); const was = await focused(p); for (const k of ['Meta+k', 'Meta+p']) { await p.keyboard.press(k); await sleep(300); ok(await hidden() && await focused(p) === was, `${what}, ${k}: nothing opens behind it`, { focus: [was, await focused(p)] }) } await (shut ? shut() : p.keyboard.press('Escape')); await sleep(500); ok(await hidden(), `${what}: and nothing is left after it`)
  }
  const stopped = await p.evaluate(() => window.stopped); ok(stopped.length === 8 && stopped.every(Boolean), 'the browser does not print or search instead', stopped); await p.keyboard.press('Meta+p'); await sleep(300); ok(await h.count('.quick-open') === 1, 'then ⌘P works again')
})
// Quick open said "No file matches" while the files were still loading, and in place of "Can't reach the server".
test('d18-quick-open-waits', async (p, ok, h, server) => {
  let wait = 0; await h.stub((u, b) => /file\.list/.test(b), () => ({ wait, through: true })); const said = () => h.text('.qo-list'); await p.keyboard.press('Meta+p'); await sleep(700); ok(/on board|half|store/.test(await said()), 'the files are listed'); await p.keyboard.press('Escape')
  wait = 1200; await p.keyboard.press('Meta+p'); await sleep(200); await p.keyboard.type('store'); await sleep(200); ok(/Loading files/.test(await said()), 'typing while it loads leaves “Loading files…”', await said()); await p.keyboard.press('Enter'); await sleep(200); ok(await h.count('.quick-open') === 1, 'Enter does not open a file that is not shown'); await sleep(1300); ok(/store\.py/.test(await said()) && !/half/.test(await said()), 'what was typed is applied when the list comes', await said())
  await p.keyboard.type('zzz'); await sleep(150); ok(/No file matches/.test(await said()), 'and no match is said when that is so'); await p.keyboard.press('Escape'); wait = 0; await server.stop(); await sleep(300); await p.keyboard.press('Meta+p'); await sleep(600); await p.keyboard.type('store'); await sleep(200); ok(/Can.t reach/.test(await said()), 'the reason stays while typing', await said())
})

// A file typed as ./src/x.py or src//x.py got a second tab beside its own, and each missed what was typed in the other.
test('d6-one-tab', async (p, ok, h) => {
  await h.side('files'); const tabs = () => p.evaluate(() => [...document.querySelectorAll('.wb-tab[data-path]')].map(t => t.dataset.path))
  for (const [typed, real] of [['./src/dot.py', 'src/dot.py'], ['src//twice.py', 'src/twice.py'], ['//src/./lead.py', 'src/lead.py'], ['src/my file.py', 'src/my file.py'], ['--odd.py', '--odd.py']]) {
    await p.click('[data-wb="new-file"]'); await p.fill(`${ASK} input`, typed); await p.keyboard.press('Enter'); await sleep(1300); ok(h.exists(real) && (await tabs()).at(-1) === real, `${typed} opens as ${real}`, { tabs: await tabs(), dialog: await h.dialog() }); await p.click('.wb-input'); await p.keyboard.type('first = 1'); await p.evaluate(real => PlovaneWorkbench.open(real), real); await sleep(500); ok((await tabs()).filter(t => t.endsWith(path.basename(real))).length === 1 && /first = 1/.test(await p.inputValue('.wb-input')), 'and has one tab, with what was typed', await tabs())
  }
  const n = (await tabs()).length; await p.click('[data-wb="new-file"]'); await p.fill(`${ASK} input`, '../out.py'); await p.keyboard.press('Enter'); await sleep(900); ok((await h.dialog())?.error && (await tabs()).length === n, 'a refused path stays in the dialog', await h.dialog())
})
// The file list kept saying "Can't reach the whiteboard server" long after the server was back.
test('d12-list-comes-back', async (p, ok, h, server) => {
  await h.side('files'); await sleep(500); const asked = await h.stub((u, b) => /file\.list/.test(b), { through: true }), list = () => h.text('.wb-tree'); await server.stop(); await sleep(500); await p.click('[data-wb="refresh"]'); await sleep(600); ok(/Can.t reach/.test(await list()), 'while the server is away the list says so', await list()); const n = asked.length
  await p.click('.side-tab[data-tab="agents"]'); await p.click('.side-tab[data-tab="files"]'); await sleep(1500); ok(asked.length === n, 'and is not asked for again and again', asked.length - n)
  await server.start(); await h.until(() => /Live/.test(document.querySelector('#live-status').textContent), null, 20000); await sleep(1200); ok(await h.count('.wb-row') > 0, 'when the server is back the files are listed again', await list())
  const m = asked.length; await p.evaluate(() => { for (let i = 0; i < 5; i++) PlovaneWhiteboard.render() }); await sleep(600); ok(asked.length === m, 'drawing the board does not load them again', asked.length - m)
})
// "Tasks done" stayed in the corner with no tasks behind it.
test('d24-done-tasks-go', async (p, ok, h) => {
  await h.cmd('/task start Import --estimate 50s'); await h.cmd('/task start Slow'); await h.cmd('/task done Import'); await sleep(600); const chip = () => h.text('.task-chip, #task-chip'), left = () => p.evaluate(() => PlovaneTasks.tasks.map(t => t.status).join())
  const clock = minutes => p.evaluate(minutes => { window.realNow ||= Date.now; Date.now = () => window.realNow() + minutes * 60000 }, minutes)
  await clock(11); await sleep(3500); ok(await left() === 'running' && /running|1/i.test(await chip()), 'a task still running stays', { left: await left(), chip: await chip() }); await clock(0); await h.cmd('/task done Slow'); await sleep(3500); ok(await left() === 'done' && /done/i.test(await chip()), 'the chip says the tasks are done', { left: await left(), chip: await chip() })
  await clock(11); await sleep(3500); ok(await left() === '' && !(await chip()) && !(await h.count('#task-zone')), 'ten minutes later the chip is gone', { left: await left(), chip: await chip() })
})

// --- keys, themes, the side bar and dialogs (round 2) ---

/**
 * Input: p (Page), root (string: a selector), min (number)
 * Output: Promise<object>: text -> contrast, for every text on screen inside root that is under min
 * Processing: Contrast of each text with what is painted behind it (WCAG 2), counting see-through colours and opacity.
 * Changed by: Claude Code
 * Date: 2026-12-25
 */
const faint = (p, root, min = 4.5) => p.evaluate(([root, min]) => {
  const pen = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true })
  const rgba = c => { pen.clearRect(0, 0, 1, 1); pen.fillStyle = c; pen.fillRect(0, 0, 1, 1); const d = pen.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255] }
  const over = (top, under) => under.map((v, i) => top[i] * top[3] + v * (1 - top[3])), light = c => { const g = v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; return .2126 * g(c[0]) + .7152 * g(c[1]) + .0722 * g(c[2]) }
  const found = {}
  for (const n of document.querySelectorAll(root.split(',').flatMap(s => [s, `${s} *`]).join())) {
    const text = [...n.childNodes].filter(x => x.nodeType === 3).map(x => x.data.trim()).join(' ').trim(), box = n.getBoundingClientRect(), css = getComputedStyle(n), under = []; let shown = 1
    if (!/[\w×]/.test(text) || box.width < 2 || box.height < 5 || css.visibility === 'hidden') continue
    for (let e = n; e; e = e.parentElement) { const s = getComputedStyle(e), c = rgba(s.backgroundColor); shown *= +s.opacity; if (c[3]) under.push(c); if (c[3] === 1) break }
    const back = under.reverse().reduce((b, c) => over(c, b), [255, 255, 255]), ink = rgba(css.color); ink[3] *= shown
    const [a, b] = [light(over(ink, back)), light(back)], k = (Math.max(a, b) + .05) / (Math.min(a, b) + .05); if (k < min) found[text.slice(0, 40)] = +k.toFixed(2)
  }
  return found
}, [root, min])
const dress = async (p, theme, color) => { await p.click('[data-action="settings"]'); if (theme) await p.click(`[data-theme-pick="${theme}"]`); if (color) await p.click(`[data-theme-color="${color}"]`); await sleep(150); await p.keyboard.press('Escape'); await sleep(250) }
const THEMES = ['light', 'dark', 'plovane'], none = found => !Object.keys(found).length
const KEYS = i => `sk-ant-api03-MADEUP${i}madeup0123456789abcd`

/**
 * Input: p (Page)
 * Output: {sent (string[]), at(key) (Promise<object>)}
 * Processing: Watch for made-up keys: every request that carries one, and whether one key is in the chat, the prompt box, the CLI, the browser's storage or the masked box. Closes the key box after a look.
 * Changed by: Claude Code
 * Date: 2026-12-25
 */
const keyWatch = p => {
  const sent = []; p.on('request', r => { if (/MADEUP/.test(r.url() + (r.postData() || ''))) sent.push(`${new URL(r.url()).pathname} ${r.postData()}`) })
  return { sent, at: async key => { const seen = await p.evaluate(key => { const cli = document.querySelector('#cli-panel iframe').contentDocument, box = document.querySelector('.sb-input'), now = { shown: document.body.innerText.includes(key) || !!cli.body?.innerText.includes(key), typed: document.querySelector('#prompt-input').value.includes(key) || !!cli.querySelector('#terminal-input')?.value.includes(key), kept: [localStorage, sessionStorage].some(s => Object.values(s).some(v => v.includes(key))), masked: !!box?.getClientRects().length && box.type === 'password' && box.value === key }; PlovaneSecretBox.close(); return now }, key); return { ...seen, sent: sent.splice(0) } } }
}
const safe = r => r.masked && !r.shown && !r.typed && !r.kept && !r.sent.length

// A key typed after /helper, @helper, /nobody or /ask left the page in plain text and was shown in the chat.
test('co1-key-anywhere', async (p, ok, h) => {
  const s = { works: false }; await chatWith(p, h, 'helper', s); const pilots = await h.stub((u, b, m) => /\/autopilot$/.test(u) && m === 'POST', { data: { id: 'j', task: 't', state: 'done', messages: [], workers: [] } }), look = keyWatch(p); let i = 0
  const go = async (where, text) => { const key = KEYS(++i); await say(p, text.replace('KEY', key)); await sleep(700); const r = await look.at(key); ok(safe(r), `${where}: ${text}`, r); await p.fill('#prompt-input', '') }
  for (const text of ['/helper KEY', '@helper my key is KEY', '/nobody KEY', '@nobody KEY', '/ask KEY', '/note put here KEY', 'KEY']) await go('All', text)
  await chatTab(p, 'Atlas'); await go('Atlas', '/helper KEY'); await go('Atlas', '/atlas KEY'); await say(p, '/helper'); await sleep(500); await go('its own tab', 'use KEY'); await go('its own tab', '@helper KEY')
  await p.click('[data-dc="autopilot"]'); await sleep(300); for (const text of ['/helper KEY', 'build it with KEY', '@nobody KEY', '/ask KEY']) await go('Autopilot', text); await p.click('[data-dc="autopilot"]'); await sleep(200)
  await p.evaluate(() => document.querySelector('[data-dc="place"]').click()); await sleep(400); await go('chat beside the board', '/helper KEY')
  await p.fill('#prompt-input', `/helper ${KEYS(++i)}`); await p.click('#send-prompt'); await sleep(700); ok(safe(await look.at(KEYS(i))), 'the send button does the same')
  ok(!s.posts.length && !pilots.length, 'the agent and Autopilot got nothing', { posts: s.posts, pilots })
  await say(p, '/helper set up my agents with sk-learn'); await sleep(600); ok(s.posts.join() === 'set up my agents with sk-learn' && !(await h.count('.secret-box')), 'an ordinary sentence still reaches the agent', s.posts)
  await say(p, '/block add service pay'); await sleep(900); ok((await h.names()).includes('pay'), 'and an ordinary command still runs', await h.toast())
  await say(p, '/file create src/sk-learn-pipelines.py'); await sleep(900); ok(h.exists('src/sk-learn-pipelines.py') && !(await h.count('.secret-box')), 'also one with a file whose name starts like a key', await h.toast())
}, [1440, 900])

// The CLI printed a key, kept it in its history and sent it to the server.
test('co1-key-in-cli', async (p, ok, h) => {
  const look = keyWatch(p); await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900); const cli = p.frames().find(f => /cli/.test(f.url())), box = cli.locator('#terminal-input'); let i = 20
  for (const text of ['/helper KEY', '/ask KEY', 'KEY', '/block add service KEY']) { const key = KEYS(++i); await box.fill(text.replace('KEY', key)); await box.press('Enter'); await sleep(700); const r = await look.at(key); ok(safe(r), `CLI: ${text}`, r); ok(/line was not run/.test(await cli.evaluate(() => document.querySelector('#terminal-output').innerText)), 'and it says so') }
  await box.fill('/block add service pay'); await box.press('Enter'); await sleep(900); ok((await h.names()).includes('pay'), 'an ordinary command still runs'); await box.press('ArrowUp'); ok(await box.inputValue() === '/block add service pay', 'and is in the history', await box.inputValue())
  await p.evaluate(() => { delete PlovaneSecretBox.takeKey }); await box.fill(`/ask ${KEYS(30)}`); await box.press('Enter'); await sleep(500); const text = await cli.evaluate(() => document.querySelector('#terminal-output').innerText)
  ok(/Add keys on the whiteboard/.test(text) && !/MADEUP/.test(text) && !look.sent.length, 'without a key box around it the CLI does not send it either', { text: text.slice(-160), sent: look.sent })
})

// The task of "Let an AI build" went to the agent with the key in it.
test('co1-key-in-run', async (p, ok, h) => {
  await h.cmd('/agent add helper'); const look = keyWatch(p), key = KEYS(40); await h.menu('Tools', 'Let an AI build'); await sleep(500); await p.fill('#run-task', `Add a payments service with ${key}`); await p.click('[data-action="ai-run-start"]'); await sleep(900)
  const r = await look.at(key); ok(safe(r), 'the key goes to the masked box and nowhere else', r); await h.menu('Tools', 'Let an AI build'); await sleep(500); ok(await p.inputValue('#run-task') === 'Add a payments service with', 'the rest of the task is kept', await p.inputValue('#run-task'))
})

// Dark theme: the names of folders and what each part does were dark on dark.
test('co3-board-text', async (p, ok, h) => {
  for (const kind of ['service', 'server', 'database', 'external', 'code']) await h.cmd(`/block add ${kind} my_${kind}`)
  const NAMES = '#blocks .wb-section > header b,#blocks .part-does,#blocks .nest-name,#blocks .nest-frame > header b,#blocks .nest-tile b,#blocks .nest-brief p:not(.nb-muted),#blocks .nest-brief code'
  for (const theme of THEMES) {
    await dress(p, theme); const look = async where => { const found = await faint(p, theme === 'dark' ? '#blocks' : NAMES); ok(none(found), `${theme}: ${where} can be read`, found) }
    await p.click('.board-tab:not(.explorer) button'); await sleep(900); ok(await h.count('#blocks .part-does') > 0, 'cards with a description are on screen'); await look('the main board')
    await h.explorer(); await look('the File explorer'); for (const f of ['src', 'src/core', 'src/core/store.py']) { await h.fly(f); await sleep(500); await look(f) }
  }
}, [1680, 900]) // the descriptions are large enough to read on a board 1440 px wide

// With the CLI open the side bar was drawn through the prompt panel: a press on CLI opened the Git dialog, and no file was in sight.
const sideAndCli = size => test(`d2-side-and-cli-${size[0]}`, async (p, ok, h) => {
  const controls = '.board-tools button, .prompt-dock button, .studio-palette button', reach = sel => p.evaluate(sel => [...document.querySelectorAll(sel)].filter(n => { n.scrollIntoView({ block: 'nearest' }); const r = n.getBoundingClientRect(), hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !hit || !(n === hit || n.contains(hit)) }).map(n => n.textContent.trim().slice(0, 20)), sel)
  await p.click('.dc-toggle'); await sleep(400); if (!await h.count('[data-action="toggle-cli"]')) await p.click('[data-tools-more]'); await sleep(200); await p.click('[data-action="toggle-cli"]'); await sleep(900); let bad = await h.covered(controls); ok(!bad.length, 'with the CLI alone every button can be pressed', bad)
  const cli = p.frames().find(f => /cli/.test(f.url())), run = await cli.evaluate(() => { const r = document.querySelector('.terminal-form button').getBoundingClientRect(), o = document.querySelector('#terminal-output').getBoundingClientRect(); return { below: r.bottom > innerHeight, output: Math.round(o.height) } }); ok(!run.below && run.output > 50 && (await h.box('#cli-panel')).b <= size[1], 'its box, Run and some output are on screen', run)
  await h.side('files'); bad = await h.covered('.prompt-dock button'); ok(!bad.length, 'with the side bar too', bad); const side = await h.box('#sidebar'), dock = await h.box('.prompt-dock'); ok(side.b <= dock.y + 1 || side.r <= dock.x + 1, 'the side bar is above the panel or beside it', { side, dock })
  bad = await reach('.wb-row, .side-tab, .sidebar-bottom button'); ok(!bad.length && await h.count('.wb-row') > 3, 'every file, tab and button in it can be scrolled to', bad)
  if (size[0] === 1440) { const seen = await p.evaluate(() => { document.querySelector('#sidebar').scrollTop = 0; document.querySelector('#sidebar-content').scrollTop = 0; return [...document.querySelectorAll('.wb-row')].filter(n => { const r = n.getBoundingClientRect(); return document.elementFromPoint(r.x + 30, r.y + r.height / 2)?.closest('.wb-row') === n }).length }); ok(seen > 1, 'files are in sight without scrolling', seen) }
  await p.evaluate(() => { document.querySelector('#sidebar').scrollTop = 0 }); const at = await h.box('[data-action="toggle-cli"]'); await p.mouse.click(at.cx, at.cy); await sleep(500); ok(!(await h.count('#cli-panel.open')) && !(await h.count('#modal[open]')), 'a press on CLI closes the CLI')
}, size)
for (const size of [[1440, 900], [1000, 650], [375, 700]]) sideAndCli(size)

// The same with the prompt panel kept open in a short window, and the side bar's edge can still be dragged there.
test('d2-side-panel-kept', async (p, ok, h) => {
  await p.click('#prompt-input'); await sleep(400); await p.click('.dc-toggle'); await sleep(300); await p.click('.dock-pin'); await sleep(500); await h.side('files'); const side = await h.box('#sidebar'), dock = await h.box('.prompt-dock'), bad = await h.covered('.prompt-dock button'); ok((side.b <= dock.y + 1 || side.r <= dock.x + 1) && !bad.length, 'the side bar is above the panel or beside it', { side, dock, bad })
  const edge = await h.box('#side-resize'), y = side.y + 30; await p.mouse.move(edge.cx, y); await p.mouse.down(); await p.mouse.move(edge.cx + 60, y, { steps: 4 }); await p.mouse.up(); await sleep(300); const wider = await h.box('#sidebar'); ok(Math.abs(wider.w - side.w - 60) < 8, 'and its edge can be dragged', { was: side.w, is: wider.w })
}, [1000, 560])

const keyRows = p => p.evaluate(() => Object.fromEntries([...document.querySelectorAll('#modal .provider-row')].map(r => [r.querySelector('input').id.slice(4), `${r.querySelector('small').textContent}|${r.querySelector('input').value}`])))
const saveKey = (p, who) => p.click(`#modal [data-provider="${who}"][data-action="save-key"]`)

// Saving one API key emptied the box of the other, and brought the dialog back after it was closed.
test('d7-two-keys', async (p, ok, h) => {
  const keys = await h.stub((u, b, m) => /providers\/\w+\/key$/.test(u) && m === 'POST', { wait: 700, through: true }), open = async () => { await p.click('.avatar'); await sleep(600) }
  await open(); await p.fill('#key-anthropic', KEYS(50)); await p.fill('#key-deepseek', 'sk-MADEUP51madeup0123456789'); await saveKey(p, 'anthropic'); await sleep(1500); let rows = await keyRows(p)
  ok(rows.anthropic === 'Connected|' && rows.deepseek === 'No key|sk-MADEUP51madeup0123456789', 'the saved row says Connected and is empty, the other keeps its key', rows); ok(!/no key/.test(await p.evaluate(() => document.querySelector('#provider-select option[value="anthropic"]').textContent)), 'the prompt’s list knows the key')
  await saveKey(p, 'deepseek'); await sleep(150); await p.keyboard.press('Escape'); await sleep(1500); ok(!(await h.count('#modal[open]')) && /DeepSeek connected/.test(await h.toast()), 'closed during a save it stays closed', await h.text('#modal-title')); ok(!(await keyRows(p)).deepseek?.includes('sk-'), 'and keeps no key')
  await open(); rows = await keyRows(p); ok(rows.deepseek === 'Connected|', 'opened again, both are connected', rows); await p.fill('#key-openai', 'sk-MADEUP52madeup0123456789'); await saveKey(p, 'openai'); await sleep(100); await p.keyboard.press('Escape'); await p.click('[data-action="settings"]'); await sleep(1500); ok(await h.text('#modal-title') === 'Settings', 'Settings opened meanwhile stays', await h.text('#modal-title')); ok(keys.length === 3, 'each key was sent once', keys.length)
})

// "API keys…" in "Let an AI build" threw away the task that was typed there.
test('d8-task-kept', async (p, ok, h) => {
  const T = 'Add a payments service', run = async () => { await h.menu('Tools', 'Let an AI build'); await sleep(500); return p.inputValue('#run-task') }, leave = async () => { await p.keyboard.press('Escape'); await sleep(200) }
  await run(); await p.fill('#run-task', T); await p.click('#modal .modal-actions [data-action="connections"]'); await sleep(500); await leave(); ok(await run() === T, 'the task is there again after a look at the API keys', await p.inputValue('#run-task')); await leave(); ok(await run() === '', 'closing the dialog still gives it up')
  await p.fill('#run-task', T); await p.click('#modal .modal-actions [data-action="connections"]'); await sleep(500); await leave(); await p.click('.avatar'); await sleep(500); await leave(); await p.click('[data-action="settings"]'); await p.click('#modal [data-action="connections"]'); await sleep(500); await leave(); ok(await run() === T, 'API keys opened from the bar or Settings do not lose it')
})

// "Insert…" on a found function, with the bottom bar hidden, wrote into a prompt box nobody could see.
test('d9-insert-shows-prompt', async (p, ok, h) => {
  await h.menu('Window', 'bottom bar'); await sleep(400); ok(!(await h.count('#prompt-input')), 'the bottom bar is hidden')
  for (const [action, data, text] of [['use-entry', 'data-entry="b1"', '/insert b1 --into '], ['attach-path', 'data-path="src/core/store.py"', '/insert b1 --into @src/core/store.py ']]) {
    await p.evaluate(([action, data]) => PlovaneWhiteboard.openModal('Found', `<button data-action="${action}" ${data}>Go</button>`), [action, data]); await p.click(`#modal [data-action="${action}"]`); await sleep(500)
    const now = await p.evaluate(() => ({ typed: document.querySelector('#prompt-input').value, focus: document.activeElement.id })); ok(await h.count('#prompt-input') === 1 && now.typed === text && now.focus === 'prompt-input', `${action} opens the bar with the text and the focus in it`, now); await h.menu('Window', 'bottom bar'); await sleep(400)
  }
})

const askAtlas = async p => { await p.click('[data-ex-pop="more"]'); await p.click('.ex-menu [data-ex-ask]'); await sleep(300) }

// Atlas's questions came back after they were closed while it was thinking.
test('d10-close-while-thinking', async (p, ok, h) => {
  await h.explorer(); let wait = 1200; await h.stub((u, b) => /\/setup ask/.test(b), () => ({ wait, through: true }))
  for (const [how, shut] of [['×', () => p.click('.vs-ask [data-vs-close]')], ['Escape', async () => { await p.focus('.vs-ask [data-vs-close]'); await p.keyboard.press('Escape') }]]) { await askAtlas(p); ok(/Thinking/.test(await h.text('.vs-ask')), 'Atlas is thinking'); await shut(); await sleep(200); ok(!(await h.count('.vs-ask')), `${how} closes it`); await sleep(2200); ok(!(await h.count('.vs-ask')), 'and it stays closed', await h.text('.vs-ask')) }
  await askAtlas(p); await sleep(1800); const first = await h.text('.vs-q'); await p.click('.vs-option'); await sleep(2000); const second = await h.text('.vs-q'); ok(first && second && first !== second, 'the questions still follow each other', { first, second })
  wait = 2000; await p.click('.vs-option'); await sleep(150); wait = 200; await p.click('[data-vs-back]'); await sleep(3000); ok(await h.text('.vs-q') === second, 'Back while it thinks shows the question it was about, and the late answer changes nothing', await h.text('.vs-q')); await p.click('.vs-ask [data-vs-close]'); ok(!(await h.count('.vs-ask')), 'a question closes as before')
})

// A slow "Use" in Layer components filled Settings, opened meanwhile, with the layer list.
test('d11-panel-left', async (p, ok, h) => {
  await h.explorer(); await h.stub((u, b) => /\/base use/.test(b), { wait: 1200, through: true }); const panel = async () => { await p.click('[data-ex-pop="more"]'); await p.click('[data-ex-components]'); await sleep(300) }, using = () => p.evaluate(() => document.querySelector('#modal .vc tr.current b')?.textContent)
  await panel(); const was = await using(); await p.click('#modal [data-vc-base]'); await sleep(2600); ok(await using() && await using() !== was, 'the panel shows the base that was chosen', { was, now: await using() })
  await p.click('#modal [data-vc-base]'); await sleep(150); await p.keyboard.press('Escape'); await p.click('[data-action="settings"]'); await sleep(2600); const now = [await h.text('#modal-title'), (await h.text('#modal-body')).slice(0, 60)]; ok(now[0] === 'Settings' && /API keys/.test(now[1]), 'Settings opened meanwhile keeps its own content', now)
})

// Text that could not be read: Atlas's questions, "Agent memory", the row in use, file names in Open whiteboard, and the × of All whiteboards.
for (const theme of THEMES) test(`d13-readable-${theme}`, async (p, ok, h) => {
  await h.explorer(); await dress(p, theme); const see = async (what, sel) => { ok(await h.count(sel.split(',')[0]) > 0, `${what} is on screen`); const found = await faint(p, sel); ok(none(found), `${theme}: ${what}`, found) }
  await see('the overlays in the nav', '.nav-list button'); await h.cmd('/overlay on test_health'); await h.cmd('/overlay on code_vulnerabilities'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(500); await see('and those that are on', '.nav-item.on'); await p.click('[data-ex-pop="more"]'); await sleep(200); await see('Agent memory', '.ex-menu .ex-preset-memory b'); await p.keyboard.press('Escape')
  await askAtlas(p); await sleep(900); await see('Atlas’s question, its options and Send', '.vs-ask .vs-q,.vs-ask header b,.vs-ask .vs-option b,.vs-other button'); for (let i = 0; i < 3; i++) { await p.click('.vs-option'); await sleep(900); if (await h.count('.vs-sum')) break; await see('Back', '.vs-ask footer button') } await see('what it put together', '.vs-ask .vs-sum,.vs-ask .vs-q,.vs-ask footer button'); await p.click('.vs-ask footer [data-vs-close]')
  await p.click('[data-ex-pop="more"]'); await p.click('[data-ex-components]'); await sleep(300); await see('the row in use', '#modal .vc tr.current'); await p.keyboard.press('Escape')
  await h.menu('File', 'Open whiteboard'); await sleep(600); await see('the names in Open whiteboard', '#modal .board-pick'); await p.keyboard.press('Escape'); await sleep(200)
  await p.click('[data-action="mission-control"]'); await sleep(600); await see('the head of All whiteboards', '.mc-head'); await p.hover('.mc-head .icon-btn'); await see('its × under the pointer', '.mc-head .icon-btn')
})

// Plovane with Blue became Gold at the next start, and Light with Gold became Purple.
test('d14-color-kept', async (p, ok, h) => {
  const color = () => p.evaluate(() => `${document.body.dataset.theme} ${localStorage.getItem('plovane-accent')} ${document.documentElement.style.getPropertyValue('--accent')}`), again = async () => { await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board, null, 15000); await sleep(400) }
  for (const [theme, name] of [['plovane', 'blue'], ['light', 'gold'], ['dark', 'gold'], ['dark', 'green']]) { await dress(p, theme, name); const was = await color(); await again(); ok(await color() === was && was.includes(name), `${theme} with ${name} is the same after a reload`, { was, now: await color() }) }
  await dress(p, 'plovane'); ok(/gold/.test(await color()), 'choosing Plovane still gives gold', await color()); await again(); ok(/plovane gold/.test(await color()), 'also after a reload'); await dress(p, 'light'); ok(/purple/.test(await color()), 'and leaving it purple', await color())
  await p.evaluate(() => { localStorage.removeItem('plovane-accent'); localStorage.setItem('plovane-theme', 'plovane') }); await again(); ok(/gold/.test(await color()), 'Plovane without a chosen colour is gold', await color())
})

// White text on the White and Yellow theme colours.
test('d27-text-on-color', async (p, ok, h) => {
  await chatWith(p, h, 'helper', { works: false }); await say(p, '/helper hello there'); await sleep(600)
  for (const [name, min, ink] of [['white', 4.5, 'rgb(32, 36, 44)'], ['yellow', 4.5, 'rgb(32, 36, 44)'], ['purple', 4.5, 'rgb(255, 255, 255)'], ['orange', 2.9, 'rgb(255, 255, 255)']]) {
    await dress(p, 'light', name); const see = async (what, sel) => { const n = await h.count(sel), found = await faint(p, sel, min), is = await p.evaluate(sel => getComputedStyle([...document.querySelectorAll(sel)].find(n => n.getClientRects().length)).color, sel); ok(n && none(found) && is === ink, `${name}: ${what}`, { n, found, is }) }
    await h.menu('File', 'New file'); await sleep(300); await see('Create', `${ASK} button[type=submit]`); await p.keyboard.press('Escape'); await sleep(150); await p.click('#prompt-input'); await sleep(300); await see('my message in the chat', '.chat-user'); await see('Send', '#send-prompt')
    await p.click('[data-action="mission-control"]'); await sleep(400); await see('New Whiteboard', '.mc-foot button'); await see('Active', '.mc-badge'); await p.keyboard.press('Escape'); await sleep(200)
  }
  await dress(p, 'light', 'yellow'); await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900); const cli = p.frames().find(f => /cli/.test(f.url())); await p.evaluate(() => { document.body.dataset.theme = 'light' }); await sleep(200); ok(await cli.evaluate(() => getComputedStyle(document.querySelector('.terminal-form button')).color) === 'rgb(32, 36, 44)', 'and Run in the CLI')
}, [1440, 900])

// A live change on the board replaced the workspace name while it was being typed.
test('d17-name-while-typing', async (p, ok, h) => {
  const name = () => p.evaluate(() => document.querySelector('#workspace-name').textContent); await h.side(); ok(await name() !== 'Workspace', 'the name follows the project', await name())
  await p.click('#workspace-name'); await p.keyboard.press('Meta+a'); await p.keyboard.type('My shop'); await h.cmd('/block add service two'); await sleep(400); ok(await name() === 'My shop', 'it stays while a change arrives', await name()); await p.keyboard.type(' app'); await p.keyboard.press('Enter'); await h.cmd('/block add service three'); await sleep(300)
  ok(await name() === 'My shop app' && await p.evaluate(() => localStorage.getItem('plovane-workspace-name')) === 'My shop app', 'and is saved as typed', await name())
  await p.click('#workspace-name'); await p.keyboard.press('Meta+a'); await p.keyboard.press('Backspace'); await p.keyboard.press('Enter'); await h.cmd('/block add service four'); await sleep(300); ok(await name() === await h.text('.project-name') || await name() === await p.evaluate(() => document.querySelector('.project-name').textContent), 'emptied, it follows the project again', await name())
})

// A live change on the board took the keyboard's place in the side bar away.
test('d25-list-keeps-focus', async (p, ok, h) => {
  const on = () => p.evaluate(() => { const n = document.activeElement; return n.dataset.path || n.dataset.wb || n.dataset.action || n.id || n.tagName }); let i = 0; const change = async () => { await h.cmd(`/block add service s${++i}`); await sleep(300) }
  await h.side('files'); await p.focus('.wb-dir[data-path="src"]'); await p.keyboard.press('Enter'); await sleep(300); await p.focus('.wb-dir[data-path="src/core"]'); await change(); ok(await on() === 'src/core', 'a folder keeps it', await on()); await p.keyboard.press('Enter'); await sleep(300); ok(await h.count('.wb-file[data-path="src/core/store.py"]') === 1, 'and Enter opens it')
  await p.focus('[data-wb="refresh"]'); await change(); ok(await on() === 'refresh', 'a button above the list too', await on()); await h.cmd('/agent add helper'); await p.click('.side-tab[data-tab="agents"]'); await sleep(300); await p.focus('#sidebar-content [data-action="agent-connect"]'); await change(); ok(await on() === 'agent-connect', 'and one of an agent', await on())
  await p.click('#prompt-input'); await change(); ok(await on() === 'prompt-input', 'the prompt box keeps its own', await on())
  await p.click('.side-tab[data-tab="files"]'); await p.setViewportSize({ width: 1440, height: 520 }); await sleep(500); const down = await p.evaluate(() => { const n = [document.querySelector('.wb-tree'), document.querySelector('#sidebar-content')].find(n => n.scrollHeight > n.clientHeight + 20); if (!n) return 0; n.scrollTop = 30; return n.scrollTop }); await change(); ok(down > 0 && await p.evaluate(() => Math.max(document.querySelector('.wb-tree').scrollTop, document.querySelector('#sidebar-content').scrollTop)) === down, 'and the list stays where it was scrolled', down)
})

// --- the zoomed-in editor: a save that is still on its way ---

const zoomed = p => p.evaluate(() => { const e = document.querySelector('#code-editor'); return { path: e.querySelector('.editor-path').textContent, notice: e.querySelector('.editor-notice')?.innerText || '', unsaved: e.classList.contains('dirty') } })
const toastsFor = async (h, ms) => { const seen = []; for (const end = Date.now() + ms; Date.now() < end; await sleep(80)) { const t = await h.toast(); if (t && seen.at(-1) !== t) seen.push(t) } return seen }
const slowSave = (h, wait) => h.stub((u, b) => /file\.save/.test(b), { wait, through: true })
// ⌘S twice said that the file had changed on disk, and following the advice lost what was typed in between.
test('z1-save-twice', async (p, ok, h) => {
  await openZoomed(p, h, LIMITS); await toEnd(p, ZOOMED); await p.keyboard.type('// 0'); await p.keyboard.press('Meta+s'); await p.keyboard.press('Meta+s'); let t = await toastsFor(h, 1500)
  ok(/^Saved/.test(t.at(-1)) && !/changed on disk/.test(t.join()) && h.read(LIMITS).endsWith('// 0'), 'twice in a row: one message, that it is saved', { t, disk: h.read(LIMITS) })
  const calls = await slowSave(h, 1000); await p.keyboard.type(' 1'); await p.keyboard.press('Meta+s'); await sleep(200); await p.keyboard.type(' 2'); await p.keyboard.press('Meta+s'); await sleep(200); await p.keyboard.type(' 3'); await p.keyboard.press('Meta+s'); await sleep(200); await p.keyboard.type(' 4'); t = await toastsFor(h, 3200)
  const z = await zoomed(p); ok(h.read(LIMITS).endsWith('// 0 1 2 3') && calls.length === 2 && !/changed on disk/.test(t.join() + z.notice), 'text typed during a save and saved again is on disk', { t, calls: calls.length, disk: h.read(LIMITS), z })
  ok(z.unsaved && (await p.inputValue(ZOOMED)).endsWith(' 3 4'), 'what was typed after that stays, unsaved', z); await sleep(4300); ok(!(await zoomed(p)).notice, 'and is not called a conflict later', await zoomed(p)); await p.keyboard.press('Meta+s'); await sleep(1700); ok(h.read(LIMITS).endsWith(' 3 4'), 'it can be saved', h.read(LIMITS))
})
test('z1-real-change-refused', async (p, ok, h) => {
  await openZoomed(p, h, LIMITS); await toEnd(p, ZOOMED); await h.stub((u, b) => /file\.save/.test(b), (b, n) => ({ wait: n === 1 ? 0 : 1200, through: true })); await p.keyboard.type('// 1'); await p.keyboard.press('Meta+s'); await sleep(1500)
  await p.keyboard.type(' 2'); await p.keyboard.press('Meta+s'); await sleep(200); h.write(LIMITS, 'theirs\n'); await p.keyboard.type(' 3'); await p.keyboard.press('Meta+s'); const t = await toastsFor(h, 3500)
  ok(h.read(LIMITS) === 'theirs\n' && /changed on disk/.test(t.join()), 'a change by another program is not overwritten', { t, disk: h.read(LIMITS) }); ok((await p.inputValue(ZOOMED)).endsWith('// 1 2 3'), 'and the text stays in the box'); await sleep(4300); ok(/changed on disk/.test((await zoomed(p)).notice), 'with the way out above it', await zoomed(p))
})
// Another file opened before the save's reply was marked unsaved and could not be saved.
test('z2-other-file-meanwhile', async (p, ok, h) => {
  const other = 'src/web/orders.js'; await openZoomed(p, h, LIMITS); await toEnd(p, ZOOMED); await slowSave(h, 1800); await p.keyboard.type('// 1'); await p.keyboard.press('Meta+s'); await sleep(150); await p.keyboard.type(' 2'); await p.keyboard.press('Meta+s'); await p.keyboard.press('Escape'); await p.click('dialog[open] button:has-text("Discard")')
  await openZoomed(p, h, other); let z = await zoomed(p); ok(z.path === other && !z.unsaved, 'the other file is open', z); await sleep(5000); z = await zoomed(p); ok(!z.unsaved && !z.notice, 'and stays as it is when the replies come', z)
  await p.keyboard.press('Escape'); await openZoomed(p, h, LIMITS); await toEnd(p, ZOOMED); await p.keyboard.type('!'); await p.keyboard.press('Meta+s'); await p.keyboard.press('Escape'); await p.click('dialog[open] button:has-text("Discard")'); await openZoomed(p, h, other); await toEnd(p, ZOOMED); await p.keyboard.type('// b'); await p.keyboard.press('Meta+s'); await sleep(4500)
  z = await zoomed(p); ok(h.read(LIMITS).endsWith('// 1 2!'), 'all saves of the first file are on disk', h.read(LIMITS)); ok(h.read(other).endsWith('// b') && !z.unsaved && !z.notice, 'the other file is saved too, with no notice', { z, end: h.read(other).slice(-20) })
})

// --- views of whiteboards ---

const inSight = p => p.evaluate(() => { const c = [...document.querySelectorAll('#blocks .nest-card')], free = c.filter(n => { const r = n.getBoundingClientRect(), hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return hit && n.contains(hit) }); return { cards: c.length, free: free.length, scale: PlovaneWhiteboard.view.scale } })
const intoSub = async p => { await press(p, 'src/core', 2); await bar(p, 'make-subboard'); await bar(p, 'zoom-up'); await bar(p, 'zoom-up'); await press(p, 'src/core', 2) }
// Out of a sub-whiteboard by the trail, or because its folder was deleted: the whiteboard around it was zoomed far in.
test('o1-trail-shows-the-board', async (p, ok, h) => {
  const before = await inSight(p); await intoSub(p); ok(/Entered core/.test(await h.toast()), 'inside the sub-whiteboard', await h.toast()); await p.click('#breadcrumbs .board-crumb >> nth=0'); await sleep(1300); const after = await inSight(p); ok(after.free === before.free && after.scale < before.scale * 1.2, 'the trail shows the whole whiteboard again', { before, after })
  await press(p, 'src/core', 2); await bar(p, 'zoom-up'); const up = await inSight(p); ok(up.free === before.free && up.scale < before.scale * 1.2, 'and so does Up', up)
  await press(p, 'src/core', 2); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board && document.querySelectorAll('#blocks .nest-card').length); await sleep(1500); await p.click('#breadcrumbs .board-crumb >> nth=0'); await sleep(1300); const again = await inSight(p); ok(again.free === before.free && again.scale < before.scale * 1.2, 'also after a reload', again)
})
test('a12-deleted-shows-the-board', async (p, ok, h) => {
  const before = await inSight(p); await intoSub(p); await h.cmd('/block delete src/core', { confirm: true }); await sleep(1800); const after = await inSight(p); ok(/is gone\. Back to Whiteboard/.test(await h.toast()) && after.free === after.cards && after.scale < before.scale * 1.5, 'the whole whiteboard shows', { before, after, toast: await h.toast() })
})
test('o1-chosen-view-kept', async (p, ok, h) => {
  await press(p, 'src/core', 2); await bar(p, 'make-subboard'); await bar(p, 'zoom-up'); for (const _ of [1, 2]) await p.click('.zoom-controls [data-action="zoom-out"]'); await sleep(900); const was = await h.view(); await bar(p, 'open-subboard'); await p.click('#breadcrumbs .board-crumb >> nth=0'); await sleep(1300)
  const now = await h.view(); ok(Math.abs(now.scale / was.scale - 1) < .01 && Math.abs(now.x - was.x) < 2, 'a view chosen before its button was pressed comes back', { was, now })
})
// The wheel goes out of a sub-whiteboard as one movement, without a jump.
test('o1-wheel-goes-on', async (p, ok, h) => {
  await intoSub(p); const v = await h.box('#canvas-viewport'), wide = [], width = () => p.evaluate(() => { const b = PlovaneWhiteboard.blocks(), n = [...document.querySelectorAll('#blocks .nest-card')].find(n => b[n.dataset.block]?.path === 'src/core'); return n ? n.getBoundingClientRect().width : 0 }); await p.mouse.move(v.cx, v.cy)
  for (let i = 0; i < 40 && wide.length < 4; i++) { await p.mouse.wheel(0, 120); await sleep(60); const w = await width(); if (w) wide.push(Math.round(w)) }
  ok(/Back to/.test(await h.toast()) && wide.length === 4 && wide.every((w, i) => !i || w <= wide[i - 1]), 'the folder it came from only gets smaller', { wide, toast: await h.toast() })
})
// In a small window with a panel open, the File explorer tab showed an empty whiteboard.
test('o2-panel-in-small-window', async (p, ok, h) => {
  await press(p, 'src/core'); await sleep(500); ok(await h.count('.op-panel.show') === 1, 'the panel is open'); await p.click('.board-tab.explorer button'); await sleep(1500); const v = await inSight(p); ok(v.free >= v.cards / 2 && v.scale > .4, 'most cards are in sight beside the panel', v); await p.keyboard.press('Escape'); await sleep(900); const all = await inSight(p); ok(all.free === all.cards, 'and all of them when it is closed', all)
}, [1000, 650])
test('o2-tall-window', async (p, ok, h) => {
  await press(p, 'src/core'); await sleep(500); await p.click('.board-tab.explorer button'); await sleep(1500); const [palette, first] = [await h.box('.studio-palette'), await p.evaluate(() => Math.min(...[...document.querySelectorAll('#blocks .nest-card')].map(n => n.getBoundingClientRect().x)))]; ok(palette.h > palette.w && first > palette.r, 'the cards are right of the palette', { palette, first })
})
// One whiteboard had two names: "Whiteboard" on its tab, "Main whiteboard" in the trail and in messages.
test('o3-one-name', async (p, ok, h) => {
  const tab = await h.text('.board-tab.main'); await press(p, 'src/core', 2); await bar(p, 'make-subboard'); const l = await level(p); ok(l.trail.startsWith(`▦ ${tab.trim()} ›`), 'the trail has the name of the tab', { tab, trail: l.trail }); await bar(p, 'zoom-up'); ok((await h.toast()) === `Back to ${tab.trim()}.`, 'and so does the message', await h.toast())
  await p.evaluate(() => { for (const k of Object.keys(localStorage).filter(k => k.startsWith('plovane-boards:'))) localStorage.setItem(k, localStorage.getItem(k).replace('"name":"Whiteboard"', '"name":"Main whiteboard"')) }); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board && document.querySelectorAll('#blocks .nest-card').length); await sleep(1200); await bar(p, 'open-subboard').catch(() => {}); ok(!/Main whiteboard/.test((await level(p)).trail), 'also with a list saved before', await level(p))
})

// --- the banner, the file tabs, a slow reload ---

// "Not connected" lay on the file tabs, which hold unsaved text just then.
for (const [id, size] of [['ob1-banner-beside-tabs', [1440, 900]], ['ob1-banner-small', [1000, 650]], ['ob1-banner-phone', [375, 700]]]) test(id, async (p, ok, h, server) => {
  for (const f of ['src/web/orders.js', STORE, LIMITS]) { await p.evaluate(f => PlovaneWorkbench.open(f), f); await sleep(500) }
  const WHAT = '.wb-tab.active, .wb-tab.wb-board, .topbar button:not(.board-tools[inert] button), .wb-input, #sidebar button, #offline-banner button', before = await h.covered(WHAT), top = (await h.box('.wb-tabs')).y; await server.stop(); await h.until(() => document.querySelector('#offline-banner')?.getClientRects().length, null, 9000); await sleep(500)
  const after = await h.covered(WHAT), b = await h.box('#offline-banner'), tabs = await h.box('.wb-tabs'); ok(after.every(x => before.includes(x)) && tabs.y >= b.b && b.x >= 0 && b.r <= size[0], 'the banner covers no control and is whole', { new: after.filter(x => !before.includes(x)), banner: b, tabs: tabs.y }); await p.screenshot({ path: `${process.env.SHOTS}/${id}.png` })
  if (size[0] > 400) { await p.click('.wb-tab[data-path="src/web/orders.js"]', { timeout: 2000 }).catch(() => {}); ok(await p.evaluate(() => document.querySelector('.wb-tab.active').dataset.path) === 'src/web/orders.js', 'a tab can be pressed') } const dock = await h.box('.prompt-dock'); ok(dock.b <= size[1] + 1, 'the prompt is still in the window', dock)
  await p.click('.wb-tab.wb-board'); await sleep(500); ok(!(await h.covered('.board-tools button, #focus-bar button')).some(x => /offline/.test(x)), 'nor on the whiteboard', await h.covered('.board-tools button, #focus-bar button'))
  await server.start(); await h.until(() => !document.querySelector('#offline-banner').getClientRects().length, null, 20000); await sleep(500); ok((await h.box('.wb-tabs')).y === top, 'and the room goes with it', { top, now: (await h.box('.wb-tabs')).y })
}, size)
// Text typed while "Reload from disk" was still loading was replaced without a word.
test('ob3-typed-while-reloading', async (p, ok, h) => {
  const asked = answer(p, true); await openFile(p, h, LIMITS); await toEnd(p); await p.keyboard.type('// mine'); h.write(LIMITS, 'disk\n'); await h.until(() => document.querySelector('.wb-notice')?.getClientRects().length, null, 9000); await h.stub((u, b) => /"code.open"/.test(b), { wait: 1000, through: true })
  await p.click('.wb-notice [data-wb="reload"]'); await sleep(150); await toEnd(p); await p.keyboard.type(' typed'); await sleep(1800); ok((await p.inputValue(BOX)).endsWith('// mine typed') && /your text was kept/.test(await h.toast()) && await h.count('.wb-notice') === 1, 'text typed meanwhile is kept, and it says so', { text: await p.inputValue(BOX), toast: await h.toast(), asked })
  await p.click('.wb-notice [data-wb="reload"]'); await sleep(1800); ok(await p.inputValue(BOX) === 'disk\n' && !(await h.count('.wb-notice')) && asked.length === 2, 'reloading again takes the version on disk', { text: await p.inputValue(BOX), asked })
  await toEnd(p); await p.keyboard.type('x'); h.write(LIMITS, 'disk 2\n'); await h.until(() => document.querySelector('.wb-notice')?.getClientRects().length, null, 9000); await p.click('.wb-notice [data-wb="reload"]'); await sleep(100); await p.click('.wb-tab.wb-board'); await sleep(1700); await tabClick(p, LIMITS); await sleep(300); ok(await p.inputValue(BOX) === 'disk 2\n', 'also in a tab left meanwhile', await p.inputValue(BOX))
})
// With eight files open their names were cut to one or two letters.
test('ob4-names-of-many-tabs', async (p, ok, h) => {
  const files = ['docs/README.md', STORE, HALF, 'src/api/v1/routes.py', LIMITS, 'src/web/orders.js', 'src/core/long_file.py', 'tests/test_store.py'], see = () => p.evaluate(() => { const s = document.querySelector('.wb-tabs').getBoundingClientRect(), a = document.querySelector('.wb-tab.active').getBoundingClientRect(), b = document.querySelector('.wb-board').getBoundingClientRect(); return { cut: [...document.querySelectorAll('.wb-tab')].filter(n => { const l = n.querySelector('span:not(.wb-ficon)'); return l.clientWidth < Math.min(l.scrollWidth, 60) }).map(n => n.dataset.path || 'board'), active: document.querySelector('.wb-tab.active').dataset.path || 'board', seen: a.x >= (document.querySelector('.wb-board.active') ? s.x : b.right) - 1 && a.right <= s.right + 1, board: b.x >= s.x - 1 && b.right <= s.right } })
  for (const f of files) { await p.evaluate(f => PlovaneWorkbench.open(f), f); await sleep(350); const v = await see(); ok(!v.cut.length && v.seen && v.board && v.active === f, `${f}: its tab is in sight, the names can be read`, v) }
  await p.evaluate(f => PlovaneWorkbench.open(f), files[0]); await sleep(400); const back = await see(); ok(back.seen && back.active === files[0], 'back to the first file: its tab is in sight', back); const s = await h.box('.wb-tabs'); await p.mouse.move(s.cx, s.cy); await p.mouse.wheel(0, 2000); await sleep(300); ok(await p.evaluate(() => { const s = document.querySelector('.wb-tabs'); return s.scrollLeft > s.scrollWidth - s.clientWidth - 2 }), 'a mouse wheel reaches the last tab')
  await p.click('.wb-tab.wb-board'); await sleep(400); ok((await see()).active === 'board', 'the whiteboard’s own tab is always there', await see()); await p.screenshot({ path: `${process.env.SHOTS}/ob4.png` })
}, [1000, 650])

// --- the chat ---

const drawKey = h => h.stub((u, b, m) => /\/providers$/.test(u) && m === 'GET', { data: { providers: [{ provider: 'anthropic', label: 'Claude', model: 'x', configured: true }] } })
// A task that Autopilot refused came back as "/atlas ..." when another tab was open; sent again it was drawn instead.
test('co6-refused-task-again', async (p, ok, h) => {
  let refuse = true; const jobs = [], job = task => ({ id: 'j1', task, state: 'done', messages: [], question: null, seconds: 1, workers: [] }), val = () => p.inputValue('#prompt-input'), pill = () => h.text('.dc-to'); await drawKey(h); await chatWith(p, h, 'helper', {}); await say(p, '/helper '); await sleep(500)
  await h.stub((u, b, m) => /\/autopilot/.test(u) && m === 'GET', { data: null }); await h.stub((u, b, m) => /\/autopilot$/.test(u) && m === 'POST', b => { jobs.push(JSON.parse(b).task); return refuse ? { wait: 900, status: 409, error: { code: 'LLM_UNAVAILABLE', message: 'Claude is busy' } } : { data: job(JSON.parse(b).task) } })
  const drawn = await h.stub(u => /prompt\/run$/.test(u), { data: { status: 'unchanged', summary: 'Fine.', commands: [], tokens: {} } }); await chatTab(p, 'Atlas'); await p.click('.dc-autopilot'); await sleep(300); await say(p, 'slow two'); await sleep(150); await chatTab(p, 'helper'); await sleep(1200)
  ok(await val() === '/atlas slow two' && /Autopilot/.test(await pill()), 'it is back, still for Autopilot', { box: await val(), pill: await pill() }); refuse = false; jobs.length = 0; await p.click('#prompt-input'); await p.keyboard.press('Meta+ArrowDown'); await p.keyboard.type(' please'); await p.keyboard.press('Enter'); await sleep(700); ok(jobs.join() === 'slow two please' && !drawn.length, 'and goes to Autopilot when sent again', { jobs, drawn })
  await say(p, '/atlas draw it'); await sleep(700); ok(drawn.length === 1 && jobs.length === 1, '/atlas typed by the person still changes the drawing', { jobs, drawn: drawn.length })
})
// An agent taken back with ⌘Z kept its tab for up to 15 seconds, and messages went to it.
test('co7-tab-goes-with-the-agent', async (p, ok, h) => {
  const s = {}; await chatWith(p, h, 'helper', s); await say(p, '/helper '); await sleep(600); const has = () => p.evaluate(() => [...document.querySelectorAll('.dc-tab')].some(n => /helper/.test(n.innerText))), val = () => p.inputValue('#prompt-input'); ok(await has(), 'its tab is open'); await h.explorer(); await sleep(900); ok(await has(), 'it stays when another whiteboard is shown'); await p.click('.board-tab.main button'); await sleep(900)
  await p.click('#prompt-input'); await p.keyboard.type('hello there'); await h.key('Meta+z'); await sleep(1500); ok(!(await has()), 'after ⌘Z the tab is gone'); ok(await val() === '@helper hello there', 'the text typed to it is still there, with its name', await val()); await p.click('#prompt-input'); await p.keyboard.press('Enter'); await sleep(600); ok(!(s.posts || []).length && await val() === '@helper hello there' && /No agent called helper/.test(await chatLog(p)), 'and is not sent to anybody', { posts: s.posts, box: await val() })
  await h.redo(); await p.click('#prompt-input'); await p.keyboard.press('Enter'); await sleep(900); ok((s.posts || []).at(-1) === 'hello there', 'until the agent is back', s.posts)
})
// From 80 lines on, every new line closed the command list being read.
test('co4-long-chat', async (p, ok, h) => {
  await drawKey(h); await h.stub(u => /prompt\/run$/.test(u), { data: { status: 'unchanged', summary: 'Fine.', commands: [], tokens: {} } }); const old = Array.from({ length: 79 }, (_, i) => ({ at: new Date(Date.now() - 1e6 + i * 1000).toISOString(), role: i % 2 ? 'assistant' : 'user', text: i % 7 ? `old ${i}` : 'same', ...(i % 2 ? { commands: ['/block add service a'] } : {}) }))
  await p.evaluate(e => localStorage.setItem('plovane-chat-whiteboard', JSON.stringify(e)), old); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board); await sleep(1500); await p.evaluate(() => PlovaneWhiteboard.loadProviders())
  for (const tab of ['Atlas', 'All']) { await chatTab(p, tab); await p.locator('.dc-log .dc-commands summary').last().click(); await say(p, `one more in ${tab}`); await sleep(1000); const seen = await p.evaluate(() => ({ open: [...document.querySelectorAll('.dc-log .dc-commands')].filter(d => d.open).length, lines: [...document.querySelectorAll('.dc-log > *')].map(n => n.querySelector('.dc-md')?.innerText.trim() || n.innerText.replace(/You → .*/, '').trim()) })), saved = await p.evaluate(() => JSON.parse(localStorage.getItem('plovane-chat-whiteboard')).map(e => e.text)); ok(seen.open === 1, `in ${tab} the opened list stays open`, seen.open); ok(saved.length === 80 && same(seen.lines, saved), 'and every line is there once, in order', { lines: seen.lines.slice(-4), saved: saved.slice(-4), n: [seen.lines.length, saved.length] }) }
})
// Links in a reply were dark blue on dark grey.
test('co5-links-in-replies', async (p, ok, h) => {
  const s = { events: [line(0, 'user', 'q'), line(1, 'assistant', 'See [the docs](https://e.com/a) and https://e.com/b, or run `x`.')] }; await chatWith(p, h, 'helper', s); await say(p, '/helper '); await sleep(700)
  const contrast = theme => p.evaluate(theme => { if (theme) document.body.dataset.theme = theme; else delete document.body.dataset.theme; const rgb = s => s.match(/[\d.]+/g).map(Number), lum = c => { const [r, g, b] = c.map(v => (v /= 255) <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * r + .7152 * g + .0722 * b }, a = document.querySelector('.dc-md a'); let n = a, bg; do { n = n.parentElement; bg = getComputedStyle(n).backgroundColor } while ((rgb(bg)[3] ?? 1) < .9); const [x, y] = [lum(rgb(getComputedStyle(a).color).slice(0, 3)), lum(rgb(bg).slice(0, 3))]; return (Math.max(x, y) + .05) / (Math.min(x, y) + .05) }, theme)
  for (const theme of ['', 'dark', 'plovane']) { const c = await contrast(theme); ok(c >= 4.5, `they can be read in the ${theme || 'light'} theme`, c.toFixed(2)) }
})

// Agent memory was wider than a phone's window: Close, Zoom and the menu were outside.
for (const [id, size] of [['mem-375', [375, 700]], ['mem-600', [600, 700]], ['mem-800', [800, 650]], ['mem-1000', [1000, 650]]]) test(`${id}-fits`, async (p, ok, h) => {
  await memNotes(p, ['one', 'two']); await p.evaluate(() => PlovaneMemory.open()); await sleep(1300); const out = () => p.evaluate(() => [...document.querySelectorAll('.mb button, .mb input, .mb select')].filter(n => n.getClientRects().length && getComputedStyle(n).visibility !== 'hidden' && !(n.closest('.mb-inspector') && !n.closest('.mb-inspector.open'))).filter(n => { const r = n.getBoundingClientRect(); return r.right > innerWidth + 1 || r.x < -1 }).map(n => n.getAttribute('aria-label') || n.innerText)), WHAT = '.mb-top button, .mb-top input'
  await p.screenshot({ path: `${process.env.SHOTS}/${id}.png` }); ok(!(await out()).length && !(await h.covered(WHAT)).length, 'every control is in the window, and nothing covers it', { out: await out(), covered: await h.covered(WHAT) }); await p.click('.mb-more', { timeout: 1500 }).catch(() => {}); ok(!(await out()).length, 'its menu too', await out())
  await p.click('#mb-more-menu [data-mode="file"]', { timeout: 1500 }).catch(() => {}); await sleep(500); ok(!(await h.covered('.mb-top button, .mb-file button, #mb-text')).length && !(await out()).length, 'and the .plc file', { covered: await h.covered('.mb-top button, .mb-file button, #mb-text'), out: await out() }); await p.screenshot({ path: `${process.env.SHOTS}/${id}-file.png` })
  await p.click('.mb-close', { timeout: 1500 }).catch(() => {}); await sleep(500); ok(!(await h.count('.mb')), 'the × closes it')
}, size)

// --- round 3: keys, two windows, undo, connecting ---

const FAKE = 'sk-ant-api03-MADEUP9madeup0123456789abcd', FAKE2 = 'sk-proj-MADEUP8madeup0123456789wxyz'
// Every request that carries a made-up key, and every file of the project that has one.
const madeUpKeys = (p, h) => { const sent = []; p.on('request', r => { if (/MADEUP/.test(decodeURIComponent(r.url()) + (r.postData() || ''))) sent.push(`${r.method()} ${new URL(r.url()).pathname} ${(r.postData() || '').slice(0, 120)}`) }); return () => ({ sent, files: execFileSync('/bin/sh', ['-c', 'grep -rl MADEUP . || true'], { cwd: h.root }).toString().trim() }) }
const clean = seen => !seen.sent.length && !seen.files
const keyBox = p => p.evaluate(() => { const box = document.querySelector('.secret-box'), field = box.querySelector('input'); return { open: !box.hidden, key: field?.value || '', focus: document.activeElement === field } })
const shutBox = async p => { await p.evaluate(() => PlovaneSecretBox.close()); await sleep(200) }
const dropKind = (p, kind) => p.evaluate(kind => { const v = document.querySelector('#canvas-viewport').getBoundingClientRect(), dataTransfer = new DataTransfer(), at = { bubbles: true, cancelable: true, dataTransfer, clientX: v.right - 60, clientY: v.y + v.height * .45 }, item = document.querySelector(`.tray-item[data-kind="${kind}"]`), over = document.elementFromPoint(at.clientX, at.clientY); item.dispatchEvent(new DragEvent('dragstart', at)); over.dispatchEvent(new DragEvent('dragover', at)); over.dispatchEvent(new DragEvent('drop', at)) }, kind)
const tray = async (p, kind, name) => { if (!(await p.evaluate(() => document.querySelector('#block-tray').classList.contains('open')))) await p.evaluate(() => document.querySelector('.tray-toggle').click()); await sleep(150); await dropKind(p, kind); await p.waitForSelector(`${ASK} input`); await p.fill(`${ASK} input`, name); await p.keyboard.press('Enter'); await sleep(900) }

const external = async (p, name) => { await p.click('.studio-palette [data-kind="external"]'); await p.waitForSelector('.sp-name input'); await p.fill('.sp-name input', name); await p.keyboard.press('Enter'); await sleep(1000) }

// A key typed in "Find verified code" was sent, and stayed in the project's log.
test('key-in-dialogs', async (p, ok, h) => {
  const seen = madeUpKeys(p, h), type = async text => { await p.waitForSelector(`${ASK} input`); await p.fill(`${ASK} input`, text); await p.keyboard.press('Enter'); await sleep(1000) }
  await h.cmd('/block add service plain')
  const cases = [['Find verified code', () => p.evaluate(() => document.querySelector('[data-action="find-code"]').click())], ['Save a snapshot', () => h.menu('File', 'snapshot')], ['New file', () => h.menu('File', 'New file')], ['New whiteboard', () => h.menu('File', 'New whiteboard')], ['Rename', async () => { await h.select('plain'); await p.click('.selection-popup [data-action="edit"]') }], ['Connect', async () => { await h.select('plain'); await p.click('.selection-popup [data-action="connect"]') }]]
  for (const [what, open] of cases) { await open(); await type(`use ${FAKE} and ${FAKE2} here`); const box = await keyBox(p); ok(clean(seen()) && box.open && box.key === FAKE && box.focus && !(await h.dialog()), `${what}: the key goes to the secure box, nothing is sent`, { ...seen(), box, dialog: await h.dialog() }); await shutBox(p); await p.keyboard.press('Escape'); await sleep(200) }
  await tray(p, 'note', `key ${FAKE}`); ok(clean(seen()) && (await keyBox(p)).key === FAKE, 'a new block from the tray too', seen()); await shutBox(p)
  await p.evaluate(() => document.querySelector('[data-action="find-code"]').click()); const asked = await h.stub((u, b) => /\/rank/.test(b), { data: { result: { recommendations: [] } } }); await type('retry a failed request'); ok(asked.length === 1 && !(await keyBox(p)).open, 'an ordinary search is sent as before', asked)
  await tray(p, 'service', 'sk-learn-pipelines'); ok((await h.names()).includes('sk-learn-pipelines'), 'and a name that only looks a little like a key can be used', await h.dialog())
})
// The same in the fields that are not dialogs.
test('key-in-fields', async (p, ok, h) => {
  const seen = madeUpKeys(p, h), toast = async () => /API key, so nothing was sent/.test(await h.toast())
  await external(p, `api ${FAKE}`); ok(clean(seen()) && (await keyBox(p)).key === FAKE && !(await h.count('.sp-name')), 'the name of an External API', seen()); await shutBox(p)
  await h.explorer(); await askAtlas(p); await p.waitForSelector('.vs-other input'); await p.fill('.vs-other input', `use ${FAKE}`); await p.keyboard.press('Enter'); await sleep(1200); ok(clean(seen()) && (await keyBox(p)).key === FAKE && !/MADEUP/.test(await h.text('.vs-ask')), '“Other” of Atlas’s questions', { ...seen(), card: await h.text('.vs-ask') }); await shutBox(p); await p.click('.vs-ask [data-vs-close]')
  await library(h); await p.keyboard.press('Meta+k'); await p.waitForSelector(SEARCH); await sleep(500); await p.fill(SEARCH, FAKE); await sleep(300); await p.keyboard.press('Enter'); await sleep(900); ok(clean(seen()) && (await keyBox(p)).key === FAKE && !(await h.count('.lib-sheet')), 'the library’s search', seen()); await shutBox(p)
  await helperWith(p, h, []); await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', `Be brief. ${FAKE}`); await p.click('.studio-sheet .ss-primary'); await sleep(700); ok(clean(seen()) && await toast() && await p.inputValue('.ss-perm textarea') === `Be brief. ${FAKE}`, 'an agent’s instructions: not saved, and it says why', { ...seen(), toast: await h.toast() }); await clearToast(p)
  await p.fill('.ss-perm textarea', 'Be brief.'); await sheetSave(p, h); ok((await p.evaluate(() => PlovaneWhiteboard.board.board.agents.helper.instructions)) === 'Be brief.', 'without the key they are saved')
  await p.evaluate(() => PlovaneStudio.newAgent()); await p.waitForSelector('.ss-new input[name=name]'); await p.fill('.ss-new input[name=name]', FAKE.slice(0, 40)); await p.click('.studio-sheet .ss-primary'); await sleep(600); ok(clean(seen()) && await toast(), 'an agent’s name', seen()); await clearToast(p); await p.keyboard.press('Escape'); await sleep(300)
  await memNotes(p, ['fact one']); await p.evaluate(() => PlovaneMemory.open()); await sleep(900); await p.fill('#mb-ask input', `remember ${FAKE}`); await p.focus('#mb-ask input'); await p.keyboard.press('Enter'); await sleep(700); ok(clean(seen()) && await toast(), 'Agent memory: Ask Atlas', seen()); await clearToast(p); await p.fill('#mb-ask input', '')
  await p.evaluate(() => document.querySelector('.mb-ctx[data-ctx="notes"]').dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))); await sleep(500)
  for (const [what, field] of [['a new memory', '.mb-add input'], ['what a context is about', '[data-key="about"]']]) { await p.fill(field, `note ${FAKE}`); await p.focus(field); await p.keyboard.press(field === '.mb-add input' ? 'Enter' : 'Tab'); await sleep(700); ok(clean(seen()) && await toast() && /MADEUP/.test(await p.inputValue(field)), `Agent memory: ${what}`, seen()); await clearToast(p); await p.fill(field, '') }
  await p.evaluate(() => PlovaneMemory.close()); await plcFile(p); await typeAfter(p, 'fact one', ` ${FAKE}`); await p.keyboard.press('Meta+s'); await sleep(900); ok(clean(seen()) && await toast() && /MADEUP/.test(await boxText(p)), 'Agent memory: the .plc file, which keeps the text', seen())
})
// With two keys in one task the second came back in plain text.
test('key-two-in-run', async (p, ok, h) => {
  const seen = madeUpKeys(p, h); await h.cmd('/agent add helper'); await sleep(1200); const open = async () => { await h.menu('Tools', 'Let an AI build'); await sleep(500) }
  await open(); await p.fill('#run-task', `Use ${FAKE} and ${FAKE2} for it`); await p.click('[data-action="ai-run-start"]'); await sleep(900); ok(clean(seen()), 'nothing is sent', seen()); await shutBox(p); await open(); const task = await p.inputValue('#run-task'); ok(/^Use\s+and\s+for it$/.test(task), 'the kept task has neither key', task)
})

/**
 * Input: p (Page)
 * Output: Promise<Page>
 * Processing: A second window of the same browser on the same project, loaded.
 * Changed by: Claude Code
 * Date: 2026-12-25
 */
async function secondWindow(p) {
  const q = await p.context().newPage(); q.setDefaultTimeout(4000); await q.goto(p.url(), { waitUntil: 'domcontentloaded' })
  await q.waitForFunction(() => window.PlovaneWhiteboard?.board && window.PlovaneStudio, null, { timeout: 15000 }); await sleep(900); await q.evaluate(() => [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Not now')?.click()); return q
}
const savedSubs = p => p.evaluate(() => JSON.parse(Object.entries(localStorage).find(([k]) => k.startsWith('plovane-boards:'))[1]).list.map(b => b.name).slice(1))
const showExplorer = async w => { await w.click('.board-tab.explorer button'); await w.waitForFunction(() => PlovaneWhiteboard.plo === PlovaneWhiteboard.FILE_EXPLORER && Object.keys(PlovaneWhiteboard.blocks()).length > 5); await sleep(500) }
const makeSub = async (w, path) => { await w.evaluate(path => PlovaneWhiteboard.flyTo(Object.values(PlovaneWhiteboard.blocks()).find(b => b.path === path).id), path); await sleep(1000); await bar(w, 'make-subboard') }
const overview = async w => { await w.click('[data-action="mission-control"]'); await sleep(900) }
const cardsOf = w => w.evaluate(() => [...document.querySelectorAll('.mc-card b')].map(n => n.textContent.replace('▦ ', '')))
const deleteSub = async (w, name) => { answer(w, true); await overview(w); await w.click(`.mc-del[aria-label="Delete ${name}"]`); await sleep(500); await w.evaluate(() => document.querySelector('#mission-control [data-action="mission-close"]')?.click()); await sleep(300) }

// A sub-whiteboard made in one window deleted the one made in another, and a deleted one came back.
test('l1-two-windows', async (p, ok, h) => {
  await showExplorer(p); const q = await secondWindow(p); await showExplorer(q); await makeSub(p, 'src'); await makeSub(q, 'tests'); ok(same(await savedSubs(p), ['src', 'tests']), 'both are kept', await savedSubs(p))
  await p.bringToFront(); await overview(p); ok((await cardsOf(p)).includes('tests') && (await cardsOf(p)).includes('src'), 'the first window shows the other’s without a reload', await cardsOf(p)); await p.evaluate(() => document.querySelector('#mission-control [data-action="mission-close"]')?.click()); await sleep(300)
  const at = () => p.evaluate(() => document.querySelector('#breadcrumbs').innerText.replace(/\s+/g, ' ')); const inSub = async () => { await overview(p); const n = await p.evaluate(() => document.querySelector('.mc-card.active').dataset.board === 'main' ? 0 : 1); await p.evaluate(() => document.querySelector('#mission-control [data-action="mission-close"]').click()); await sleep(300); return n }; ok(/src/.test(await at()) && await inSub() === 1, 'and stays in its own', await at())
  await q.bringToFront(); await deleteSub(q, 'src'); await sleep(500); ok(same(await savedSubs(p), ['tests']), 'deleting takes out only that one', await savedSubs(p)); ok(/“src” was deleted in another window/.test(await h.toast()) && await inSub() === 0, 'the window it was open in says so and leaves it', { toast: await h.toast(), at: await at() })
  await p.bringToFront(); await p.click('.board-tab.main button'); await sleep(1000); await showExplorer(p); ok(same(await savedSubs(p), ['tests']), 'and does not bring it back', await savedSubs(p)); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board); await sleep(1500); await overview(p); ok((await cardsOf(p)).includes('tests') && !(await cardsOf(p)).includes('src'), 'nor after a reload', await cardsOf(p))
})
// The same with a list saved by the version before, which has the zooms of whiteboards that are gone.
test('l1-old-list', async (p, ok, h) => {
  await showExplorer(p); const src = await h.id('src'); await p.evaluate(src => { const key = Object.keys(localStorage).find(k => k.startsWith('plovane-boards:')); localStorage.setItem(key, JSON.stringify({ list: [{ id: 'main', name: 'Main whiteboard', root: null, parent: null }, { id: 'wb-old', name: 'src', root: src, parent: 'main' }], active: 'main', views: { 'wb-gone': { stack: [], scale: 1, x: 0, y: 0 } } })) }, src)
  await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board); await sleep(1500); const q = await secondWindow(p); await showExplorer(q); await makeSub(q, 'tests'); ok(same(await savedSubs(p), ['src', 'tests']), 'the old one is kept beside a new one', await savedSubs(p)); await deleteSub(q, 'src'); await p.bringToFront(); await p.click('.board-tab.main button'); await sleep(900); await showExplorer(p); ok(same(await savedSubs(p), ['tests']), 'and stays deleted', await savedSubs(p))
})

const servicesOf = (p, board) => p.evaluate(async board => Object.values((await PlovaneWhiteboard.request('board', { headers: { 'X-Plovane-Board': board } })).board.blocks).filter(b => b.kind === 'service').map(b => b.name).sort().join(), board)
const twoBoards = async (p, h, n) => { await h.cmd('/board new designs/two'); for (let i = 1; i <= n; i++) await h.cmd(`/block add service m${i}`); await p.evaluate(() => PlovaneWhiteboard.switchBoard('designs/two.plo')); await sleep(900); for (let i = 1; i <= n; i++) await h.cmd(`/block add service t${i}`); await p.evaluate(() => document.activeElement?.blur?.()) }
// ⌘Z pressed a few times and then a click on another tab took the rest of the steps from that whiteboard.
test('l2-undo-then-tab', async (p, ok, h) => {
  await twoBoards(p, h, 5); const slow = { wait: 400, through: true }; await h.stub(u => /\/(undo|redo)$/.test(u), slow); for (let i = 0; i < 4; i++) { await p.keyboard.press('Meta+z'); await sleep(110) } await p.click('.board-tab.main button'); await sleep(3500)
  ok(await servicesOf(p, 'whiteboard.plo') === 'm1,m2,m3,m4,m5' && await servicesOf(p, 'designs/two.plo') === 't1', 'all four steps are taken on the whiteboard they were asked for', [await servicesOf(p, 'whiteboard.plo'), await servicesOf(p, 'designs/two.plo')]); ok(/^On “.*two”: Undid \/block add/.test(await h.toast()), 'and it says which one', await h.toast())
  await p.evaluate(() => PlovaneWhiteboard.switchBoard('designs/two.plo')); await sleep(900); for (let i = 0; i < 2; i++) { await p.keyboard.press('Meta+Shift+z'); await sleep(110) } await p.click('.board-tab.main button'); await sleep(2500); ok(await servicesOf(p, 'whiteboard.plo') === 'm1,m2,m3,m4,m5' && await servicesOf(p, 'designs/two.plo') === 't1,t2,t3', 'redo too', [await servicesOf(p, 'whiteboard.plo'), await servicesOf(p, 'designs/two.plo')])
  await h.undo(); await sleep(600); ok(await servicesOf(p, 'whiteboard.plo') === 'm1,m2,m3,m4' && /^Undid/.test(await h.toast()), 'on the open whiteboard nothing changed', await h.toast())
})
// The same while a command was still being saved, and for a step that passes changes to the view.
test('l2-undo-waits', async (p, ok, h) => {
  await twoBoards(p, h, 2); await h.stub((u, b) => /command$/.test(u) && /tthree/.test(b), { wait: 1500, through: true }); await h.prompt('/block add service tthree'); await sleep(200); await h.key('Meta+z'); await sleep(200); await p.click('.board-tab.main button'); await sleep(3500); ok(await servicesOf(p, 'whiteboard.plo') === 'm1,m2' && await servicesOf(p, 'designs/two.plo') === 't1,t2', 'the command being saved is the one undone', [await servicesOf(p, 'whiteboard.plo'), await servicesOf(p, 'designs/two.plo'), await h.toast()])
  await p.evaluate(() => PlovaneWhiteboard.switchBoard('designs/two.plo')); await sleep(900); await h.cmd('/overlay on code_vulnerabilities'); await h.stub(u => /\/undo$/.test(u), { wait: 500, through: true }); await h.key('Meta+z'); await sleep(200); await p.click('.board-tab.main button'); await sleep(3000); ok(await servicesOf(p, 'whiteboard.plo') === 'm1,m2' && await servicesOf(p, 'designs/two.plo') === 't1', 'one undo that takes two requests stays on its whiteboard', [await servicesOf(p, 'whiteboard.plo'), await servicesOf(p, 'designs/two.plo')])
})

const connections = p => p.evaluate(() => { const { blocks, arrows } = PlovaneWhiteboard.board.board; return Object.values(arrows).filter(a => blocks[a.source]?.name === 'shop').map(a => a.target).join() })
const act = async (p, h, name, action, text) => { await h.select(name); await p.click(`.selection-popup [data-action="${action}"]`); await p.waitForSelector(`${ASK} input`); await p.fill(`${ASK} input`, text); await p.keyboard.press('Enter'); await sleep(1100) }
// Connect took a block that once had the name typed, not the one that has it now.
test('l3-connect-by-name', async (p, ok, h) => {
  for (const n of ['orders', 'users', 'shop']) await h.cmd(`/block add service ${n}`); await sleep(400); await act(p, h, 'orders', 'edit', 'billing'); await act(p, h, 'users', 'edit', 'orders'); await act(p, h, 'shop', 'connect', 'orders'); ok(await connections(p) === 'users', 'the block called orders is connected', await connections(p)); await h.undo()
  await act(p, h, 'shop', 'connect', 'Billing'); ok(await connections(p) === 'orders', 'other capitals are fine', await connections(p)); await h.undo(); await act(p, h, 'shop', 'connect', 'users'); ok(await connections(p) === 'users', 'an id still works', await connections(p)); await h.undo()
  await act(p, h, 'shop', 'connect', 'nothing'); ok(/nothing/.test((await h.dialog())?.error || '') && await connections(p) === '', 'an unknown name is refused in the dialog', await h.dialog()); await p.keyboard.press('Escape'); await sleep(300)
  await h.cmd('/block add service db'); await h.cmd('/block add service db'); await sleep(400); await act(p, h, 'shop', 'connect', 'db'); const picks = await p.evaluate(() => [...document.querySelectorAll('#modal[open] .board-pick')].map(b => b.innerText.replace(/\s+/g, ' '))); ok(picks.length === 2 && new Set(picks).size === 2 && await connections(p) === '', 'with two of that name it asks', picks); await p.screenshot({ path: `${process.env.SHOTS}/l3-pick.png` }); await p.click('#modal[open] .board-pick >> nth=1'); await sleep(1100); ok(await connections(p) === 'db-2' && !(await h.count('#modal[open]')), 'and connects the one chosen', await connections(p))
})

// The message told people to commit a file, which does not help.
test('l4-undo-blocked', async (p, ok, h) => {
  await h.cmd('/file create "src/it\'s.py"'); h.write("src/it's.py", 'x = 1\n'); await sleep(500); await h.undo(); const t = await h.toast(); await p.screenshot({ path: `${process.env.SHOTS}/l4.png` }); ok(/^Nothing was undone: src\/it's\.py was changed/.test(t) && !/ommit|\[|file\.create/.test(t) && /can still be taken out with \/block delete/.test(t), 'with nothing else to undo it says what blocks it and what helps', t)
  await h.cmd('/file create src/made.py'); const e = await p.evaluate(() => PlovaneWhiteboard.request('command', { method: 'POST', body: JSON.stringify({ command: '/file create src/made.py' }) }).then(() => 'made', e => e.message)); ok(!/Nothing was undone/.test(e), 'other conflicts keep their message', e)
})

// "Can't reach the server" stood over a block that had been added, and Add made it twice.
test('l5-lost-answer', async (p, ok, h, server) => {
  let lose = true; await p.route(u => u.pathname.endsWith('/command'), async route => { if (!lose || !/block add service/.test(route.request().postData() || '')) return route.fallback(); lose = false; await route.fetch(); return route.abort() })
  await tray(p, 'service', 'billing'); await sleep(600); const d = await h.dialog(); ok(d?.value === 'billing' && /may already be done/.test(d.error) && (await h.names()).includes('billing'), 'it says so, and the board shows the block', d); await p.keyboard.press('Escape'); await sleep(300)
  await tray(p, 'service', 'other'); ok((await h.names()).includes('other') && !(await h.dialog()), 'the next one works'); await server.stop(); await tray(p, 'service', 'third'); ok(/Can't reach the whiteboard server/.test((await h.dialog())?.error || ''), 'with the server gone the message is as before', await h.dialog())
})

// A name that starts with "--" was refused with a message about command options.
test('l6-dashes', async (p, ok, h) => {
  for (const [kind, name] of [['service', '--fast'], ['note', '-- odd'], ['note', '- buy milk']]) { await tray(p, kind, name); ok((await h.names()).includes(name) && !(await h.dialog()), `${kind} ${name}`, await h.dialog()); await p.keyboard.press('Escape'); await sleep(200) }
  await external(p, '--maps'); ok((await h.names()).includes('--maps') && !(await h.count('.sp-name')), 'an External API', await h.text('.sp-name')); await h.undo()
  await h.undo(); ok(!(await h.names()).includes('- buy milk') && (await h.names()).includes('-- odd'), '⌘Z takes back one'); await h.cmd('/block add service plain'); await sleep(300); await act(p, h, 'plain', 'edit', '--quick'); ok((await h.names()).includes('--quick'), 'rename', await h.dialog())
  await h.menu('File', 'snapshot'); await p.fill(`${ASK} input`, '--before'); await p.keyboard.press('Enter'); await sleep(1200); ok(!(await h.dialog()) && /Saved the snapshot/.test(await h.toast()), 'a snapshot', { d: await h.dialog(), t: await h.toast() })
  await h.menu('File', 'snapshot'); await p.fill(`${ASK} input`, '--before'); await p.keyboard.press('Enter'); await sleep(1200); ok(/already a snapshot/.test((await h.dialog())?.error || ''), 'and its name is still taken only once', await h.dialog())
})

// The arrow being drawn vanished when the board changed meanwhile.
test('l7-arrow-stays', async (p, ok, h) => {
  await h.cmd('/board new designs/x'); await p.evaluate(() => PlovaneWhiteboard.switchBoard('designs/x.plo')); await sleep(900); for (const n of ['alpha', 'beta', 'gamma']) await h.cmd(`/block add service ${n}`); await sleep(500)
  const at = await spotOn(p, 'alpha'); await p.mouse.move(at.x, at.y); await sleep(400); const dot = await p.evaluate(() => { const n = [...document.querySelectorAll('.conn-dot')].find(n => n.getClientRects().length && /alpha/.test(n.closest('.nest-card')?.innerText || '')), r = n.getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }), line = () => p.evaluate(() => { const l = document.querySelectorAll('#drag-line'); return l.length === 1 ? ['x1', 'y1', 'x2', 'y2'].map(k => Math.round(l[0].getAttribute(k))) : l.length })
  await p.mouse.move(dot.x, dot.y); await p.mouse.down(); await p.mouse.move(dot.x + 40, dot.y + 10, { steps: 3 }); const was = await line(); ok(Array.isArray(was), 'the line is drawn', was)
  await p.evaluate(() => PlovaneWhiteboard.request('command', { method: 'POST', body: JSON.stringify({ command: '/block rename gamma "gamma two"' }) }).then(() => PlovaneWhiteboard.refresh())); await sleep(500); const to = await spotOn(p, 'beta'); await p.mouse.move(to.x, to.y, { steps: 5 }); const now = await line(); ok(Array.isArray(now) && now[0] === was[0] && now[1] === was[1] && now[2] !== was[2], 'and still after a change from elsewhere, from the same place', { was, now })
  await p.mouse.up(); await sleep(400); ok(/beta/.test(await h.text('#connect-pick')) && await line() === 0, 'letting go asks about beta and takes the line away', await h.text('#connect-pick'))
})

// --- the library and quick open: what lies on top, and who has the keyboard ---

const readFile = async (p, name) => { await p.keyboard.press('Meta+p'); await sleep(600); await p.keyboard.type(name); await sleep(200); await p.keyboard.press('Enter'); await sleep(900) }
// ⌘K while reading a file: the library opened behind the reader, and the typing went into a box nobody saw.
test('p1-library-over-reader', async (p, ok, h) => {
  await library(h); await readFile(p, 'store.py'); await p.keyboard.press('Meta+k'); await sleep(500); const c = await h.covered('.lib-sheet input, .lib-row'); ok(await h.count('.lib-row') > 0 && !c.length, 'the library lies over the reader', c)
  await p.keyboard.press('Escape'); await sleep(300); ok(!(await h.count('.lib-sheet')) && await h.count('.code-panel') === 1, 'Escape closes the library first'); await p.keyboard.press('Meta+p'); await sleep(600); const q = await h.covered('.qo-input, .qo-row'); ok(await h.count('.qo-row') > 0 && !q.length, 'quick open too', q)
  await p.keyboard.press('Escape'); await sleep(300); ok(!(await h.count('.quick-open')) && await h.count('.code-panel') === 1, 'and it closes before the reader'); await p.keyboard.press('Escape'); await sleep(300); ok(!(await h.count('.code-panel')), 'then the reader')
})

// ⌘P and ⌘K did nothing in the reader's Find, the zoomed-in editor and the .plc box, and the browser's print window came up.
test('p2-keys-in-text-boxes', async (p, ok, h) => {
  await library(h); await p.evaluate(() => { window.stopped = []; window.addEventListener('keydown', e => { if (e.metaKey && 'kp'.includes(e.key)) setTimeout(() => window.stopped.push(e.defaultPrevented)) }, true) })
  const both = async (what, sel) => { for (const [k, box] of [['Meta+p', '.quick-open'], ['Meta+k', '.lib-sheet']]) { await p.keyboard.press(k); await sleep(500); ok(await h.count(box) === 1, `${k} works in ${what}`); await p.keyboard.press('Escape'); await sleep(300); ok(!(await h.count(box)) && await p.evaluate(sel => document.activeElement.matches(sel), sel), 'and Escape goes back to it', await focused(p)) } }
  await readFile(p, 'store.py'); await p.keyboard.press('Meta+f'); await sleep(300); await p.keyboard.type('def'); await both('Find', '.cv-find-input'); ok(await p.inputValue('.cv-find-input') === 'def', 'with the words still there'); await p.click('.cp-close'); await sleep(300)
  await openZoomed(p, h, LIMITS); await toEnd(p, ZOOMED); await p.keyboard.type('// mine'); await both('the zoomed-in editor', ZOOMED); await readFile(p, 'half.py'); ok(/half/.test(await h.text('.code-panel')) && (await p.inputValue(ZOOMED)).endsWith('// mine') && !/mine/.test(h.read(LIMITS)), 'a file chosen from there leaves the unsaved text alone'); await p.click('.cp-close'); await sleep(300); ok((await p.inputValue(ZOOMED)).endsWith('// mine'), 'it is there after reading')
  await p.click(ZOOMED); await p.keyboard.press('Meta+s'); await sleep(1200); ok(h.read(LIMITS).endsWith('// mine'), '⌘S still saves', h.read(LIMITS)); await p.evaluate(() => PlovaneMemory.open()); await sleep(900); await p.click('.mb-more'); await p.click('#mb-more-menu [data-mode="file"]'); await sleep(400); await p.click('#mb-text'); for (const k of ['Meta+p', 'Meta+k']) await p.keyboard.press(k); await sleep(400)
  ok(!(await h.count('.quick-open')) && !(await h.count('.lib-sheet')) && await focused(p) === 'mb-text', 'in the .plc box they open nothing behind it', await focused(p)); const s = await p.evaluate(() => window.stopped); ok(s.length >= 8 && s.every(Boolean), 'the browser never prints', s)
})

// ⌘K or ⌘P in full screen: the box opened behind the board, and the typing went into it unseen.
test('p3-keys-in-full-screen', async (p, ok, h) => {
  await library(h); const full = () => p.evaluate(() => document.body.classList.contains('relax'))
  for (const [k, box, input] of [['Meta+k', '.lib-sheet', '.lib-search input'], ['Meta+p', '.quick-open', '.qo-input']]) {
    await h.key('f'); await sleep(700); ok(await full(), 'f opens full screen'); await p.keyboard.press(k); await sleep(700); const c = await h.covered(input); ok(await h.count(input) === 1 && !c.length && !(await full()), `${k} leaves it and its box can be seen`, { c, full: await full() })
    await p.keyboard.press('Escape'); await sleep(400); ok(!(await h.count(box)) && !(await full()), 'Escape closes the box'); if (await h.count(box)) await p.keyboard.press('Escape'); await sleep(300)
  }
  await h.key('f'); await sleep(500); await p.keyboard.press('Escape'); await sleep(400); ok(!(await full()), 'Escape still leaves full screen')
})
// With a menu open, ⌘K or ⌘P left it open, over the left part of the library's search box.
test('p7-menu-closes', async (p, ok, h) => {
  await library(h); for (const [k, box] of [['Meta+k', '.lib-sheet'], ['Meta+p', '.quick-open']]) {
    await p.click('.menu-trigger:text-is("File")'); await sleep(250); await p.keyboard.press(k); await sleep(500); ok(await h.count(box) === 1 && !(await h.count('.menu-pop')), `${k} closes the File menu`, await h.count('.menu-pop')); await p.keyboard.press('Escape'); await sleep(300); ok(!(await h.count(box)) && !(await h.count('.menu-pop')), 'and Escape leaves nothing open'); if (await h.count('.menu-pop')) await p.keyboard.press('Escape'); await sleep(300)
  }
  await p.click('.menu-trigger:text-is("File")'); await p.keyboard.press('Tab'); ok(await p.evaluate(() => !!document.activeElement.closest('.menu-pop')), 'Tab goes into the menu', await focused(p)); await p.keyboard.press('Meta+p'); await sleep(500); await p.keyboard.press('Escape'); await sleep(300); ok(await p.evaluate(() => document.activeElement.textContent.trim()) === 'File', 'from there the keyboard goes back to the menu’s button', await focused(p))
})
// A press on an empty part of the box, or on the bottom bar behind it, took the keyboard away: the typing went nowhere.
test('p4-press-in-the-box', async (p, ok, h) => {
  await library(h); await p.click('#prompt-input'); await p.keyboard.type('ab'); const bar = await h.box('.prompt-dock'); await p.keyboard.press('Meta+p'); await sleep(600); await p.click('.qo-foot'); await p.keyboard.type('store'); await sleep(200); ok(await p.inputValue('.qo-input') === 'store', 'typing goes on after a press on its last line', { v: await p.inputValue('.qo-input'), at: await focused(p) })
  await p.mouse.click(bar.cx, bar.y + 8); await sleep(300); await p.keyboard.type('cd'); ok(!(await h.count('.quick-open')) && await p.inputValue('#prompt-input') === 'abcd', 'a press on the bottom bar closes it, and the prompt has the keyboard', { quick: await h.count('.quick-open'), v: await p.inputValue('#prompt-input') })
  await p.keyboard.press('Meta+p'); await sleep(600); await p.click('.qo-row >> text=half.py'); await sleep(800); ok(/half/.test(await h.text('.code-panel')), 'a press on a file opens it'); await p.click('.cp-close')
  await p.keyboard.press('Meta+k'); await sleep(500); await p.click(row(1)); await p.keyboard.press('ArrowDown'); await sleep(200); ok(await p.evaluate(() => document.querySelector('.lib-row.sel').dataset.i) === '2', 'in the library ↓ goes on from the function pressed', await focused(p))
})

// --- the CLI page ---

// /cli/ opened as a page of its own froze its tab.
test('hf-cli-alone', async (p, ok) => {
  await p.goto(new URL('/cli/', p.url()).href, { waitUntil: 'commit' }); await sleep(2000); const said = await Promise.race([p.evaluate(() => document.querySelector('#connection-status').textContent), sleep(3000).then(() => 'no answer for 3 s')]); ok(/connected/i.test(said), 'the page answers', said); if (!/connected/i.test(said)) return
  await p.fill('#terminal-input', '/block add service alone'); await p.keyboard.press('Enter'); await sleep(1200); ok(/alone/.test(await p.innerText('#terminal-output')) && !(await p.locator('.terminal-line.error').count()), 'and runs a command', (await p.innerText('#terminal-output')).slice(-200))
})
// The CLI kept the old theme color after another was picked in Settings.
test('hf-cli-color', async (p, ok, h) => {
  await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900); const cli = p.frames().find(f => /\/cli\//.test(f.url())), look = () => cli.evaluate(() => { const c = getComputedStyle(document.querySelector('.terminal-form button')); return [document.body.dataset.theme, c.backgroundColor, c.color] })
  await p.click('[data-action="settings"]'); for (const [pick, want] of [['[data-theme-color="green"]', 'light,rgb(37, 132, 95),rgb(255, 255, 255)'], ['[data-theme-color="yellow"]', 'light,rgb(252, 206, 3),rgb(32, 36, 44)'], ['[data-theme-pick="plovane"]', 'plovane,rgb(176, 133, 47),rgb(255, 255, 255)'], ['[data-theme-pick="dark"]', 'dark,rgb(115, 87, 232),rgb(255, 255, 255)']]) { await p.click(pick); await sleep(300); const now = await look(); ok(now.join() === want, `${pick}: the CLI follows`, now) }
  await p.keyboard.press('Escape'); await sleep(300); await cli.fill('#terminal-input', '/bl'); await sleep(200); ok(await cli.locator('#completion-list button').count() > 0 && await cli.evaluate(() => !document.querySelector('#completion-list').hidden), 'its command list opens'); await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(300); ok(await cli.evaluate(() => document.querySelector('#completion-list').hidden), 'and closes with the CLI')
})

// A key pasted in Share instead of an invite link was sent.
test('s1-key-in-invite', async (p, ok, h) => {
  const seen = madeUpKeys(p, h); await h.stub(u => /\/status$/.test(u), { data: { enabled: true, user: { id: 'u1', email: 'a@b.test' }, file: 'whiteboard.plo', shared: null } }); const joins = await h.stub(u => /\/join$/.test(u), { error: { code: 'BAD', message: 'That is not an invite link.' } })
  const join = async text => { if (!(await h.count('#collab-panel'))) await p.click('#collab-share'); await p.waitForSelector('#collab-join-input'); await sleep(400); await p.fill('#collab-join-input', text); await p.click('[data-collab="join"]'); await sleep(900) }
  await join(` ${FAKE} `); const box = await keyBox(p); ok(!joins.length && clean(seen()) && box.open && box.key === FAKE && box.focus && !(await h.count('#collab-panel')), 'the key goes to the secure box, nothing is sent', { joins, ...seen(), box }); await shutBox(p)
  await p.click('#collab-share'); await sleep(500); ok(await p.inputValue('#collab-join-input') === '', 'and it is out of the field'); const link = `http://127.0.0.1:8700/whiteboard#join=sk-Ab12Cd34Ef56Gh78Ij90Kl12`
  await join(link); ok(joins.length === 1 && JSON.parse(joins[0]).link === link && !(await keyBox(p)).open, 'a real link whose code looks like a key is sent', joins); await join('Ab12Cd34Ef56Gh78Ij90Kl12Mn34'); ok(joins.length === 2, 'and so is a bare code', joins)
})

// A key typed as the workspace name was kept in the browser and shown in the side bar.
test('s1-key-as-name', async (p, ok, h) => {
  const seen = madeUpKeys(p, h), state = () => p.evaluate(() => ({ name: document.querySelector('#workspace-name').textContent, kept: localStorage.getItem('plovane-workspace-name') })), type = async text => { await p.click('#workspace-name'); await p.keyboard.press('Meta+a'); await p.keyboard.type(text) }
  await h.side(); await type('My shop'); await p.keyboard.press('Enter'); await type(`team ${FAKE}`); await p.keyboard.press('Enter'); await sleep(900); let s = await state(), box = await keyBox(p)
  ok(s.name === 'My shop' && s.kept === 'My shop' && box.open && box.key === FAKE && box.focus && clean(seen()), 'the old name is back and the key is in the secure box', { s, box }); await shutBox(p)
  await type(FAKE); await p.mouse.click(700, 400); await sleep(900); s = await state(); ok(s.name === 'My shop' && s.kept === 'My shop' && (await keyBox(p)).key === FAKE, 'also after a click elsewhere', s); await shutBox(p); await sleep(600); ok(!(await keyBox(p)).open, 'closed, the box stays closed')
  await type('sk-learn-pipelines'); await p.keyboard.press('Enter'); ok((await state()).kept === 'sk-learn-pipelines' && !(await keyBox(p)).open, 'a name that only looks a little like a key is kept', await state())
  for (const [was, now] of [[`team ${FAKE}`, 'team'], [FAKE, null]]) { await p.evaluate(v => localStorage.setItem('plovane-workspace-name', v), was); await p.reload(); await p.waitForFunction(() => window.PlovaneSecretBox?.open); await sleep(1200); s = await state(); const project = await p.evaluate(() => document.querySelector('.project-name').textContent); ok(s.kept === now && s.name === (now || project), `one that is already stored is taken out (${now || 'nothing else in it'})`, { s, project, toast: await h.toast() }) }
})

// "Find verified code" left the key it refused in the prompt box.
test('s1-key-left-in-prompt', async (p, ok, h) => {
  const seen = madeUpKeys(p, h), find = async () => { await p.evaluate(() => document.querySelector('[data-action="find-code"]').click()); await p.waitForSelector(`${ASK} input`); await p.keyboard.press('Enter'); await sleep(900) }
  await p.fill('#prompt-input', `find ${FAKE} please`); await find(); const left = await p.inputValue('#prompt-input'); ok(!/MADEUP/.test(left) && /^find\s+please$/.test(left) && (await keyBox(p)).key === FAKE && clean(seen()), 'the key is out of the prompt, the other words stay', { left, ...seen() }); await shutBox(p)
  await p.fill('#prompt-input', 'my own words'); await h.menu('File', 'New file'); await p.fill(`${ASK} input`, FAKE); await p.keyboard.press('Enter'); await sleep(900); ok(await p.inputValue('#prompt-input') === 'my own words' && (await keyBox(p)).key === FAKE, 'a prompt without that key is left alone', await p.inputValue('#prompt-input'))
})

// "Add AI agent" and "Add External API" did nothing from the keyboard.
test('s2-palette-by-keyboard', async (p, ok, h) => {
  const press = async (kind, key) => { await p.focus(`.studio-palette [data-kind="${kind}"]`); await p.keyboard.press(key); await sleep(500) }, on = () => p.evaluate(() => document.activeElement.dataset.kind || document.activeElement.tagName)
  for (const key of ['Enter', 'Space']) {
    await press('external', key); const v = await h.box('#canvas-viewport'), at = await h.box('.sp-name'); ok(await h.count('.sp-name') === 1 && await on() === 'INPUT' && at.x > v.x && at.b < v.b, `${key} on External API opens the name box`, { at, on: await on() }); await p.keyboard.press('Escape'); await sleep(300); ok(!(await h.count('.sp-name')) && await on() === 'external', 'Escape closes it and the button has the keyboard again', await on())
    await press('agent', key); ok(await h.count('.studio-sheet .ss-new') === 1, `${key} on AI agent opens its sheet`); await p.keyboard.press('Escape'); await sleep(500)
  }
  await press('external', 'Enter'); await p.keyboard.type('maps'); await p.keyboard.press('Enter'); await sleep(1100); ok((await h.names()).filter(n => n === 'maps').length === 1 && await on() === 'external', 'the name typed there makes one', await h.names())
  await p.click('.studio-palette [data-kind="external"]'); await sleep(400); ok(await h.count('.sp-name') === 1, 'a click opens one box'); await p.keyboard.press('Escape'); await sleep(300)
  const b = await h.box('.studio-palette [data-kind="external"]'), v = await h.box('#canvas-viewport'); await p.mouse.move(b.cx, b.cy); await p.mouse.down(); await p.mouse.move(v.cx, v.cy, { steps: 4 }); await p.mouse.up(); await sleep(400); ok(await h.count('.sp-name') === 1, 'dropped on the board it opens one box'); await p.keyboard.press('Escape'); await sleep(300)
  await p.mouse.move(b.cx, b.cy); await p.mouse.down(); await p.mouse.move(v.cx, 4, { steps: 4 }); await p.mouse.up(); await sleep(400); ok(!(await h.count('.sp-name')), 'dropped beside the board it opens none')
})

// The kinds in the "+ Blocks" tray answered to neither a click nor a key.
test('s2-tray-by-keyboard', async (p, ok, h) => {
  const kind = () => p.evaluate(() => document.activeElement.dataset.kind || document.activeElement.tagName), add = async name => { const d = await h.dialog(); await p.fill(`${ASK} input`, name); await p.keyboard.press('Enter'); await sleep(1000); return d }
  await h.explorer(); await p.focus('.tray-toggle'); await p.keyboard.press('Enter'); await sleep(100); const seen = [await kind()]; for (const key of ['Tab', 'Shift+Tab']) { await p.keyboard.press(key); seen.push(await kind()) } ok(seen.join() === 'service,database,service', 'opened with Enter the kinds have the keyboard, and Tab goes through them', seen); await p.keyboard.press('Escape'); await sleep(300); ok(await p.evaluate(() => document.activeElement.matches('.tray-toggle')) && !(await h.box('.tray-items')), 'Escape closes them and goes back to the button', await kind()); await p.keyboard.press('Enter'); await sleep(100)
  await p.keyboard.press('Enter'); await sleep(400); ok(/new service/i.test((await add('billing'))?.text || '') && (await h.names()).includes('billing') && await kind() === 'service', 'Enter asks for the name and adds it, and the keyboard is where it was', { names: await h.names(), on: await kind() })
  await h.fly('src/core'); await p.focus('.tray-item[data-kind="file"]'); await p.keyboard.press('Space'); await sleep(400); const d = await add('fresh.py'); ok(/src\/core\/new_module\.py/.test(d?.text || '') && h.exists('src/core/fresh.py'), 'Space adds a file in the folder zoomed into', d)
  await p.click('.tray-item[data-kind="note"]'); await sleep(400); ok(/new note/i.test((await h.dialog())?.text || ''), 'a click asks too', await h.dialog()); await p.keyboard.press('Escape'); await sleep(300)
  const b = await h.box('.tray-item[data-kind="service"]'), v = await h.box('#canvas-viewport'); await p.mouse.move(b.cx, b.cy); await p.mouse.down(); await p.mouse.move(v.r - 80, v.cy, { steps: 8 }); await p.mouse.up(); await sleep(600); ok(await h.count(ASK) === 1 && /new service/i.test((await h.dialog())?.text || ''), 'a real drag still asks once', await h.dialog()); await p.keyboard.press('Escape')
})

// Atlas's questions lay under the bottom bar once the prompt was in use.
test('s3-questions-above-the-bar', async (p, ok, h) => {
  const cov = () => h.covered('.vs-ask button, .vs-ask input'); await p.evaluate(() => PlovaneViewSetup.ask()); await sleep(1300); ok(!(await cov()).length, 'alone nothing is covered', await cov())
  await p.click('#prompt-input'); await sleep(900); const card = await h.box('.vs-ask'), dock = await h.box('.prompt-dock'); await p.screenshot({ path: `${process.env.SHOTS}/s3-card.png` }); ok(!(await cov()).length && card.b <= dock.y, 'with the prompt in use neither', { covered: await cov(), card, dock }); await p.keyboard.type('hello'); await sleep(500); ok(!(await cov()).length, 'also while typing', await cov())
  await p.fill('#prompt-input', ''); await p.evaluate(() => { document.activeElement.blur() }); await p.mouse.click(300, 160); await sleep(1300); const back = await h.box('.vs-ask'); ok(!(await cov()).length && back.b > card.b, 'and it comes down again with the bar', { back, card })
})

// The trail kept the name of a deleted sub-whiteboard, with a button that did nothing.
test('s3-trail-after-delete', async (p, ok, h) => {
  p.removeAllListeners('dialog'); p.on('dialog', d => d.accept().catch(() => {})); const trail = async () => (await h.text('#breadcrumbs')).replace(/\s+/g, ' '); await h.explorer()
  for (const f of ['src', 'src/core']) { await h.fly(f); await p.click('#focus-bar [data-action="make-subboard"]'); await sleep(1200) } const was = await trail(); ok(/src.*core/.test(was), 'one inside the other', was)
  await p.click('[data-action="mission-control"]'); await sleep(900); await p.click('.mc-del[aria-label="Delete src"]'); await sleep(700); await p.keyboard.press('Escape'); await sleep(600); const now = await trail(); ok(/core/.test(now) && !/src/.test(now), 'the deleted one is gone from the trail, the open one stays', { was, now })
})

// The setup questions threw away an answer they could not match.
test('s4-own-answer-stays', async (p, ok, h) => {
  const field = () => p.evaluate(() => { const n = document.querySelector('.vs-other input'); return { value: n?.value, on: document.activeElement === n } }), said = 'I look after the billing part of it'
  await h.explorer(); await askAtlas(p); await p.waitForSelector('.vs-other input'); await sleep(900); const first = await h.text('.vs-q'); await p.fill('.vs-other input', said); await p.keyboard.press('Enter'); await sleep(1500); let f = await field(); ok(/couldn.t match/.test(await h.text('.vs-ask')) && f.value === said && f.on, 'the words are still there to change', { f, card: await h.text('.vs-ask') })
  await p.fill('.vs-other input', 'developer'); await p.keyboard.press('Enter'); await sleep(1500); f = await field(); ok(await h.text('.vs-q') !== first && f.value === '', 'the next question starts empty', { f, q: await h.text('.vs-q') })
  await p.click('[data-vs-back]'); await sleep(1500); f = await field(); ok(await h.text('.vs-q') === first && f.value === '', 'and so does the one before after Back', f)
})

// Dragging a block selected the text around it.
test('s4-drag-selects-nothing', async (p, ok, h) => {
  const picked = () => p.evaluate(() => String(getSelection())); await h.explorer(); const at = async f => { const id = await h.id(f); return p.evaluate(id => { const n = [...document.querySelectorAll('#blocks [data-block]')].find(n => n.dataset.block === id), r = (n.querySelector(':scope > header') || n).getBoundingClientRect(); return { x: r.x + r.width / 3, y: r.y + r.height / 2 } }, id) }
  const from = await at('src/api'), to = await at('src/core'); await p.mouse.move(from.x, from.y); await p.mouse.down(); await p.mouse.move(to.x, to.y, { steps: 12 }); const during = await picked(); await p.mouse.up(); await sleep(400); ok(during === '' && await picked() === '' && /Move src\/api/.test(await h.text('#move-pick')), 'nothing is selected during and after the drag, and the question comes', { during, after: await picked(), ask: await h.text('#move-pick') })
})

// "--draft" as the name of a new whiteboard was refused with a message about command options.
test('s4-dashes-new-whiteboard', async (p, ok, h) => {
  const make = async name => { await h.menu('File', 'New whiteboard'); await p.fill(`${ASK} input`, name); await p.keyboard.press('Enter'); await sleep(1500) }
  await make('--draft'); ok(!(await h.dialog()) && h.exists('--draft.plo') && await p.evaluate(() => PlovaneWhiteboard.plo) === '--draft.plo', 'it is made and opened', { d: await h.dialog(), plo: await p.evaluate(() => PlovaneWhiteboard.plo) }); if (await h.dialog()) await p.keyboard.press('Escape')
  await h.cmd('/block add service one'); ok((await h.names()).includes('one'), 'and can be used', await h.names()); await make('--draft'); ok(!!(await h.dialog())?.error && (await h.dialog()).value === '--draft', 'a name that is taken stays in the dialog', await h.dialog()); await p.keyboard.press('Escape'); await make('designs/my "odd" one'); ok(!(await h.dialog()) && h.exists('designs/my "odd" one.plo'), 'quotes and spaces as before', await h.dialog())
})

// With the server away, Agent memory hid the "Not connected" banner and messages lay across it.
const awayTest = async (p, ok, h, server) => {
  const top = sel => p.evaluate(sel => { const n = document.querySelector(sel), r = n.getBoundingClientRect(); return [.1, .5, .9].every(k => n.contains(document.elementFromPoint(r.x + r.width * k, r.y + r.height / 2))) }, sel), clear = (a, b) => a && b && (a.b <= b.y || b.b <= a.y)
  await h.menu('Window', 'Agent memory'); await sleep(900); const bar = await h.box('.mb-top'); await server.stop(); ok(await h.until(() => document.querySelector('#offline-banner:not([hidden])'), null, 15000), 'the banner comes'); await sleep(400)
  const banner = await h.box('#offline-banner'), now = await h.box('.mb-top'); await p.screenshot({ path: `${process.env.SHOTS}/s4-away-${(await h.box('body')).w}.png` }); ok(await top('#offline-banner') && clear(banner, now) && bar.y === 0, 'over Agent memory it is on top and covers none of its bar', { banner, now }); ok(!(await h.covered('.mb-top button')).length, 'the page’s buttons are free', await h.covered('.mb-top button'))
  await p.evaluate(() => PlovaneMemory.close()); await sleep(500); await p.evaluate(() => PlovaneWhiteboard.toast('Can’t reach the whiteboard server, so nothing was changed. Try again when it is back.', true)); await sleep(400); const b = await h.box('#offline-banner'), t = await h.box('#toast'); await p.screenshot({ path: `${process.env.SHOTS}/s4-toast-${(await h.box('body')).w}.png` }); ok(clear(b, t) && t.b < p.viewportSize().height, 'on the board a message does not lie on the banner', { b, t })
}
test('s4-away', awayTest)
test('s4-away-narrow', awayTest, [375, 700])

// "‹ 3D view" broke over two lines in Agent memory at 761 to 840 px.
test('s4-memory-back-button', async (p, ok, h) => {
  for (const n of ['one', 'two']) await h.cmd(`/agent add ${n}`); await h.menu('Window', 'Agent memory'); await sleep(1200)
  for (const w of [740, 761, 800, 840, 860, 1000]) { await p.setViewportSize({ width: w, height: 650 }); await sleep(350); const back = await p.evaluate(() => { const n = document.querySelector('.mb-back'); return { h: n.clientHeight, text: n.scrollHeight, w: n.scrollWidth - n.clientWidth } }), out = await p.evaluate(() => [...document.querySelectorAll('.mb-top button')].filter(n => n.getClientRects().length && n.getBoundingClientRect().right > innerWidth).map(n => n.textContent)); ok(back.text <= back.h && back.w <= 0 && !out.length, `${w} px: one line, every button in the window`, { back, out }) }
}, [1000, 650])

// --- the reader and the menus: the keyboard's place, and Find ---

const heldBy = p => p.evaluate(() => { const n = document.activeElement; return [n.tagName, n.className, n.dataset.fd || n.dataset.action || '', n.textContent.trim().slice(0, 30)].join(' | ') })
const findSays = p => p.evaluate(() => ({ count: document.querySelector('.cv-find-count')?.textContent, line: document.querySelector('.cv-hit')?.innerText.replace(/\n/g, ' ') || '', marks: [...document.querySelectorAll('.cv-hit .cv-match')].map(m => m.textContent).join('') }))
const LONG = 'src/core/long_file.py'
// When the file changed on disk, the reader's Find lost the keyboard: the next letters were shortcuts of the board, and ⌘Z took back a block.
test('p41-find-keeps-keyboard', async (p, ok, h) => {
  await h.cmd('/block add service keepme'); await readFile(p, 'long_file'); await p.keyboard.press('Meta+f'); await p.keyboard.type('def step_5'); await p.keyboard.press('ArrowLeft'); await sleep(300)
  h.write(LONG, '# one\n# two\n' + h.read(LONG)); ok(await h.until(() => /# one/.test(document.querySelector('.cv-code')?.innerText || '') || document.activeElement === document.body, null, 9000), 'the reader shows the change'); await sleep(300)
  await p.keyboard.type('f'); await sleep(400); ok(await p.inputValue('.cv-find-input') === 'def step_f5' && !(await p.evaluate(() => document.body.classList.contains('relax'))), 'typing goes on where it was', { v: await p.inputValue('.cv-find-input'), at: await heldBy(p) }); await p.keyboard.press('Meta+z'); await sleep(900); ok((await h.names()).includes('keepme'), 'and ⌘Z leaves the board alone', await h.names())
  await p.focus('.cv-scroll'); h.write(LONG, '# zero\n' + h.read(LONG)); await h.until(() => /# zero/.test(document.querySelector('.cv-code')?.innerText || ''), null, 9000); await sleep(300); ok(/cv-scroll/.test(await heldBy(p)), 'the text keeps the keyboard too', await heldBy(p))
  await p.click('#prompt-input'); await p.keyboard.type('ab'); h.write(LONG, '# minus\n' + h.read(LONG)); await h.until(() => /# minus/.test(document.querySelector('.cv-code')?.innerText || ''), null, 9000); await p.keyboard.type('c'); ok(await p.inputValue('#prompt-input') === 'abc', 'and it is never taken from the prompt', await heldBy(p))
})
// After such a change Find still counted the old matches, and ↓ went to empty lines.
test('p42-find-looks-again', async (p, ok, h) => {
  await readFile(p, 'long_file'); await p.keyboard.press('Meta+f'); await p.keyboard.type('def step_5'); await sleep(300); await p.keyboard.press('Enter'); await sleep(200); const was = await findSays(p), text = h.read(LONG), down = () => p.evaluate(() => document.querySelector('.cv-scroll').scrollTop), y = await down(); ok(/^2 of \d\d/.test(was.count) && was.marks === 'def step_5', 'many matches at first', was)
  const kept = /step_5\d+/.exec(was.line)[0]; h.write(LONG, '# one\n# two\n' + text.replace(/def step_5\w*/g, m => m === `def ${kept}` ? m : 'def other')); await h.until(() => document.querySelector('.cv-find-count').textContent === '1 of 1', null, 9000); await sleep(300); const now = await findSays(p); ok(now.count === '1 of 1' && now.line.includes(kept) && now.marks === 'def step_5', 'only the one that is left', now); ok(await down() === y, 'the text does not jump', [y, await down()])
  await p.click('.cv-find [data-fd="find-next"]'); await sleep(250); ok((await findSays(p)).marks === 'def step_5', '↓ goes to it', await findSays(p)); h.write(LONG, '# one\n'); ok(await h.until(() => document.querySelector('.cv-find-count').textContent === 'No match', null, 9000), 'and none when it is gone', await findSays(p))
})
// Find said "1 of 1" for a match in the hidden part of a very long line and showed nothing.
test('p46-find-in-long-line', async (p, ok, h) => {
  h.write('src/web/min.js', `const a = "${'x'.repeat(3000)}NEEDLE${'y'.repeat(500)}"\nconst b = "${'x'.repeat(3000)}NEEDLE"\n`); await readFile(p, 'min.js'); await p.keyboard.press('Meta+f'); await p.keyboard.type('needle'); await sleep(400)
  const seen = () => p.evaluate(() => { const m = document.querySelector('.cv-hit .cv-match'), r = m?.getBoundingClientRect(), b = document.querySelector('.cv-scroll').getBoundingClientRect(); return !!m && r.left >= b.left && r.right <= b.right }); ok(await seen(), 'the match is on screen', await findSays(p)); ok(await h.count('.cv-more') === 1, 'only its own line is unfolded', await h.count('.cv-more')); await p.keyboard.press('Enter'); await sleep(300); ok(await seen() && (await findSays(p)).count === '2 of 2', 'and the next one', await findSays(p))
})
// A file opened from quick open, and a button pressed in the reader, left the keyboard nowhere.
test('p45-reader-keyboard', async (p, ok, h) => {
  h.write('src/web/min.js', `const a = "${'x'.repeat(3000)}"\n`); await readFile(p, 'long_file'); await p.keyboard.press('PageDown'); await sleep(500); ok(await p.evaluate(() => document.querySelector('.cv-scroll').scrollTop) > 100, 'PageDown scrolls a file just opened', await heldBy(p))
  await p.focus('.code-panel [data-tab="steps"]'); await p.keyboard.press('Enter'); await sleep(300); ok(/Plain English/.test(await heldBy(p)), 'the tab pressed keeps it', await heldBy(p)); await readFile(p, 'routes.py'); await p.focus('.cv-fold-head'); const fold = () => p.evaluate(() => [document.activeElement.dataset.start, document.activeElement.getAttribute('aria-expanded')].join()), was = await fold(); await p.keyboard.press('Enter'); await sleep(300); const now = await fold(); ok(now !== was && now.split(',')[0] === was.split(',')[0], 'a fold too', { was, now, at: await heldBy(p) })
  await p.keyboard.press('Meta+p'); await sleep(500); await p.keyboard.type('min.js'); await sleep(200); await p.keyboard.press('Enter'); await sleep(900); await p.focus('.cv-more'); await p.keyboard.press('Enter'); await sleep(300); ok(/cv-scroll/.test(await heldBy(p)), 'after "show all" the text has it', await heldBy(p))
})

// --- menus by keyboard, the CLI's head, small grey text ---

// A dialog opened from a menu with the keyboard left the focus nowhere when it closed.
test('p45-menu-focus', async (p, ok, h) => {
  const at = () => p.evaluate(() => document.activeElement.className + ' ' + document.activeElement.textContent.trim().slice(0, 12)), pick = async (menu, item) => { await p.focus(`.menu-trigger:text-is("${menu}")`); await p.keyboard.press('Enter'); await sleep(150); for (let i = 0; i < 20 && !(await at()).includes(item.slice(0, 9)); i++) await p.keyboard.press('Tab'); await p.keyboard.press('Enter'); await sleep(500) }
  for (const [menu, item] of [['File', 'New whiteboard'], ['Help', 'Keyboard shortcuts']]) { await pick(menu, item); ok(await p.evaluate(() => !!document.querySelector('dialog[open]')), `${item} opens`, await at()); await p.keyboard.press('Escape'); await sleep(300); ok((await at()).startsWith('menu-trigger') && (await at()).includes(menu), `and gives the keyboard back to ${menu}`, await at()) }
  await p.mouse.click(700, 450); await h.menu('Help', 'Keyboard shortcuts'); await sleep(300); await p.keyboard.press('Escape'); await sleep(300); ok(!(await at()).startsWith('menu-trigger'), 'with the mouse the menu button does not take the keyboard', await at())
})
// Tab past the last item left the menu open.
test('p410-menu-tab-out', async (p, ok, h) => {
  const open = () => p.evaluate(() => [...document.querySelectorAll('.menu-wrap.open .menu-trigger')].map(n => n.textContent.trim()).join()); await p.focus('.menu-trigger:text-is("File")'); await p.keyboard.press('Enter'); await sleep(150); ok(await open() === 'File', 'the menu opens', await open())
  await p.keyboard.press('Tab'); await p.keyboard.press('Tab'); ok(await open() === 'File', 'it stays open while its items have the keyboard', await open()); for (let i = 0; i < 30 && await p.evaluate(() => !!document.activeElement.closest('.menu-pop')); i++) await p.keyboard.press('Tab')
  ok(await open() === '' && await p.evaluate(() => document.activeElement !== document.body), 'and closes when they lose it', { open: await open(), at: await p.evaluate(() => document.activeElement.className) })
  await p.click('.menu-trigger:text-is("File")'); await p.hover('.menu-trigger:text-is("Edit")'); await sleep(150); ok(await open() === 'Edit', 'the mouse on the next menu opens that one', await open()); await p.mouse.down(); await p.mouse.up(); await sleep(150); ok(await open() === '', 'and a click closes it', await open())
})
// The CLI's head said "Backend connected" while the server was away.
test('ko1-cli-head', async (p, ok, h, server) => {
  await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900); const says = () => p.frames().find(f => /\/cli\//.test(f.url())).evaluate(() => document.querySelector('#connection-status').textContent), until = async (want, ms) => { for (const end = Date.now() + ms; Date.now() < end && await says() !== want;) await sleep(200); return await says() === want }
  ok(await until('Backend connected', 5000), 'connected at first', await says()); await server.stop(); ok(await until('Backend unavailable', 15000), 'it says so when the server is away', await says()); await server.start(); ok(await until('Backend connected', 25000), 'and when it is back', await says())
})
// Small grey text was as low as 2.3:1.
test('hd-grey-text', async (p, ok, h) => {
  await h.cmd('/block add service one'); await h.side(); for (const theme of THEMES) { await dress(p, theme); const bad = await faint(p, '.top-right, .workspace-name-note, .side-tab:not(.active), .side-section-title, .sidebar-bottom, .canvas-hint, #minimap, .zoom-controls, .prompt-meta, .breadcrumbs > button'); for (const k of Object.keys(bad)) if (/^\d+$/.test(k)) delete bad[k] /* a count on the theme's own gold */; ok(none(bad), `${theme}: the page's small text can be read`, bad) }
  await dress(p, 'light'); await p.keyboard.press('Meta+k'); await sleep(600); const lib = await faint(p, '.lib-search kbd, .lib-count, .lib-insert small, .lib-chips small'); ok(none(lib), 'the library too', lib); await p.keyboard.press('Escape'); await h.menu('File', 'Open'); await sleep(400); const heads = await faint(p, '#modal .eyebrow, #modal .muted, #modal small'); ok(none(heads), 'and dialogs', heads)
})

// After any change to the file the long line was folded again: nothing was marked, and Find still said "1 of 1". The place sideways was lost too.
test('p46-long-line-after-change', async (p, ok, h) => {
  const M = 'src/web/min.js', x = n => 'x'.repeat(n), row = `const a = "${x(3000)}NEEDLE${x(500)}"\n`, shows = text => h.until(t => document.querySelector('.cv-code')?.innerText.includes(t), text, 9000)
  h.write(M, row + 'const b = 1\n'); await readFile(p, 'min.js'); await p.keyboard.press('Meta+f'); await p.keyboard.type('needle'); await sleep(400)
  const seen = () => p.evaluate(() => { const m = document.querySelector('.cv-hit .cv-match'), r = m?.getBoundingClientRect(), b = document.querySelector('.cv-scroll').getBoundingClientRect(); return !!m && r.left >= b.left && r.right <= b.right }); ok(await seen(), 'the match is on screen', await findSays(p))
  h.write(M, row + 'const b = 1\nconst c = 2\n'); await shows('const c'); await sleep(300); ok(await seen(), 'also after a line is added below', await findSays(p))
  h.write(M, 'const z = 0\n' + row + 'const b = 1\n'); await shows('const z'); await sleep(300); ok(await seen(), 'and above', await findSays(p))
  h.write(M, 'const y = 0\n' + row.replace('NEEDLE', 'NEEDLE1') + 'const b = 3\n'); await shows('const y'); await sleep(300); ok(await seen(), 'and when the line itself changes', await findSays(p))
  await p.keyboard.press('Escape'); h.write(M, 'const w = 0\n' + h.read(M)); await shows('const w'); await sleep(300); ok(await h.count('.cv-more') === 0, 'without Find it stays whole too', await h.count('.cv-more'))
})
// ⌘P or ⌘K from the reader, the file changed, Escape: the keyboard was nowhere, and the next letter was a shortcut of the board.
test('p41-back-after-change', async (p, ok, h) => {
  await readFile(p, 'long_file'); let n = 0; const relax = () => p.evaluate(() => document.body.classList.contains('relax'))
  for (const [key, at] of [['p', '.cv-find-input'], ['k', '.cv-find-input'], ['p', '.cv-scroll']]) {
    if (at === '.cv-find-input') { await p.keyboard.press('Meta+f'); await p.keyboard.type('def step_5'); await p.keyboard.press('ArrowLeft') } else await p.focus(at)
    await p.keyboard.press(`Meta+${key}`); await sleep(500); h.write(LONG, `# n${++n}\n` + h.read(LONG)); await h.until(t => document.querySelector('.cv-code')?.innerText.includes(t), `# n${n}`, 9000); await p.keyboard.press('Escape'); await sleep(300)
    ok(await p.evaluate(at => document.activeElement.matches(at), at), `⌘${key} gives it back to ${at}`, await heldBy(p)); if (at === '.cv-scroll') continue
    await p.keyboard.type('f'); await sleep(300); ok(await p.inputValue('.cv-find-input') === 'def step_f5' && !await relax(), 'and typing goes on', await p.inputValue('.cv-find-input')); if (await relax()) await p.keyboard.press('f'); await p.focus('.cv-find-input'); await p.keyboard.press('Escape'); await sleep(200)
  }
})
// Steps or Functions for a file that gives none said "Showing broken.py as steps." while nothing changed.
test('p47-nothing-to-show', async (p, ok, h) => {
  h.write('src/core/broken.py', 'def good():\n    return 1\n\n\ndef bad(:\n    return (2\n'); h.write('src/web/style.css', 'body{color:red}\n')
  await readFile(p, 'broken.py'); await p.click('.code-panel [data-fd="blocks"]'); ok(await h.until(() => /^Nothing in broken\.py can be shown as steps\. /.test(document.querySelector('#toast').textContent), null, 8000), '"Turn into blocks" in the reader too, not "Done."', await h.toast()); await p.keyboard.press('Escape')
  await h.cmd('/import'); await sleep(1500); await h.explorer()
  for (const [file, button, says] of [['src/core/broken.py', 'Steps', /^Nothing in broken\.py can be shown as steps\. /], ['src/core/broken.py', 'Functions', /^Nothing in broken\.py can be shown as functions\. /], ['src/web/style.css', 'Steps', /^Nothing in style\.css can/], ['src/core/half.py', 'Steps', /^Showing half\.py as steps\.$/], ['src/core/half.py', 'Functions', /^Showing half\.py as functions\.$/]]) {
    await h.fly(file); await sleep(500); await p.click(`#focus-bar button:text-is("${button}")`); await sleep(1500); ok(says.test(await h.toast()), `${file}, ${button}`, await h.toast())
  }
})
// Text selected in the reader, and the place sideways, were lost when the file changed.
test('to1-selection-stays', async (p, ok, h) => {
  const text = 'a = 1\nbb = 22\nccc = 333\ndddd = 4444\n' + `e = "${'e'.repeat(900)}"\n`, F = 'src/core/sel.py', shows = t => h.until(t => document.querySelector('.cv-code')?.innerText.includes(t), t, 9000), picked = () => p.evaluate(() => getSelection().toString().replace(/\s+/g, ' ').trim())
  h.write(F, text); await readFile(p, 'sel.py'); const row = n => h.box(`.cv-line[data-ln="${n}"] > code`), a = await row(2), b = await row(4)
  const drag = async () => { await p.mouse.move(a.x + 1, a.y + a.h / 2); await p.mouse.down(); await p.mouse.move(b.x + 30, b.y + b.h / 2, { steps: 6 }); await p.mouse.up() }
  await drag(); const was = await picked(); ok(/^bb = 22.*ccc = 333.*dd/.test(was), 'three lines are selected', was)
  h.write(F, text + 'last = 1\n'); await shows('last'); await sleep(400); ok(await picked() === was, 'also after a line is added below', await picked())
  h.write(F, 'first = 1\n' + h.read(F)); await shows('first'); await sleep(400); const moved = await picked(); ok(/^bb = 22.*ccc = 333.*dd/.test(moved) && !/4444/.test(moved), 'and above', moved)
  h.write(F, h.read(F).replace('333', '3939')); await shows('3939'); await sleep(400); ok(await picked() === '', 'a selected line that changed is not selected for them', await picked())
  await p.click('#prompt-input'); await p.keyboard.type('hello'); await p.keyboard.press('Meta+a'); await p.evaluate(() => { document.querySelector('.cv-scroll').scrollLeft = 900 }); h.write(F, 'zero = 0\n' + h.read(F)); await shows('zero'); await sleep(400)
  ok(await p.evaluate(() => document.querySelector('.cv-scroll').scrollLeft) === 900, 'the place sideways stays', await p.evaluate(() => document.querySelector('.cv-scroll').scrollLeft)); await p.keyboard.type('x'); ok(await p.inputValue('#prompt-input') === 'x', 'a selection in the prompt is left alone', await p.inputValue('#prompt-input'))
})

// --- an agent's sheet, the prompt's frame, Dark ---

// Escape, or a click beside an agent's sheet, threw away what was typed in it without a question.
test('sa7-sheet-unsaved', async (p, ok, h) => {
  await helperWith(p, h, [['docs', 'read']]); const open = () => h.count('.ss-perm'), asks = async () => /Discard/.test((await h.dialog())?.text || ''), beside = async () => { await p.mouse.click(30, 450); await sleep(250) }, esc = async () => { await p.keyboard.press('Escape'); await sleep(300) }
  const typed = () => p.evaluate(() => document.querySelector('.ss-perm textarea')?.value), type = async text => { await sheetOf(p, 'helper'); await p.click('.ss-perm textarea'); await p.keyboard.type(text) }
  for (const [what, leave] of [['Escape', esc], ['a click beside it', beside], ['Back', async () => { await p.goBack({ timeout: 400 }).catch(() => {}); await sleep(400) }]]) {
    await sheetOf(p, 'helper'); await sleep(600); await leave(); ok(!await open() && !await asks() && await h.count('.agent-bubble') === 1, `${what} closes an untouched sheet at once`); if (await asks()) await p.click(`${ASK} button[type=submit]`)
    await sleep(700); await type('Only docs'); await sleep(600); await leave(); ok(await open() === 1 && await asks(), `${what} asks before the text goes`, { open: await open(), asks: await asks() }); if (!await open()) continue
    await esc(); ok(await open() === 1 && !await asks() && await typed() === 'Only docs', 'Escape closes only the question', await typed()); ok(await p.evaluate(() => document.activeElement.name === 'instructions'), 'and the keyboard is back in the text')
    await leave(); await p.click(`${ASK} button[type=submit]`); await sleep(700); ok(!await open(), 'Discard closes the sheet')
  }
  await type('x'); await p.keyboard.press('Backspace'); await esc(); ok(!await open() && !await asks(), 'text taken back again: no question')
  await sheetOf(p, 'helper'); await p.click('.ss-perm [data-mode="read-write"]'); await esc(); ok(await asks(), 'changed access asks too'); if (await asks()) await p.click(`${ASK} button[type=submit]`); await sleep(300)
  await h.stub((u, b) => /agent\.configure/.test(b), { wait: 1000, through: true }); await type('Saved text'); await p.click('.ss-perm .ss-primary'); await sleep(300); await esc(); ok(await open() === 1 && !await asks(), 'no question while it saves')
  await h.until(() => document.querySelector('.studio-sheet').hidden); ok(!await asks(), 'and none after Save'); await sheetOf(p, 'helper'); ok(await typed() === 'Saved text', 'the text is saved', await typed()); await esc(); ok(!await open() && !await asks(), 'and what was saved can be closed')
})
// Closing a sheet that still saves after 15 seconds loses nothing, so it does not ask.
test('sa7-long-save', async (p, ok, h) => {
  await helperWith(p, h, []); await h.stub((u, b) => /agent\.configure/.test(b), { wait: 17500, through: true }); await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', 'Slow'); await p.click('.ss-perm .ss-primary'); await sleep(15600); await p.click('.ss-perm .ss-ghost'); await sleep(200)
  ok(!await h.count('.ss-perm') && !await h.dialog(), 'Close closes it without a question'); await sleep(3500); await sheetOf(p, 'helper'); ok(await p.evaluate(() => document.querySelector('.ss-perm textarea').value) === 'Slow', 'and the save arrived')
})
// "Less" under the prompt, the AI list pointed at and the add-agent sheet's labels were dark on dark.
test('vo2-vo3-dark', async (p, ok, h) => {
  for (const theme of THEMES) {
    await dress(p, theme); await p.click('#prompt-input'); await sleep(300); await p.click('.tools-more'); await p.mouse.move(700, 300); await sleep(200); let bad = await faint(p, '.tools-more'); ok(none(bad), `${theme}: Less can be read`, bad)
    await p.focus('#provider-select'); await sleep(200); const ink = await p.evaluate(() => getComputedStyle(document.querySelector('#provider-select')).color); ok((+ink.match(/\d+/)[0] > 150) === (theme === 'dark'), `${theme}: the AI list too, light on dark or dark on light`, ink); await p.click('.tools-more')
    await p.evaluate(() => PlovaneStudio.newAgent()); await p.waitForSelector('.ss-new'); await sleep(200); bad = await faint(p, '.ss-field > span'); ok(none(bad), `${theme}: and the labels`, bad); await p.keyboard.press('Escape'); await sleep(200)
  }
})
// The third button of an agent in the side bar was cut off.
test('vo4-agent-buttons', async (p, ok, h) => {
  await helperWith(p, h, []); await h.side('agents'); const cut = await p.evaluate(() => { const side = document.querySelector('#sidebar').getBoundingClientRect(); return [...document.querySelectorAll('.agent-actions button')].filter(n => n.getClientRects().length).map(n => { const r = n.getBoundingClientRect(); return [n.textContent, Math.round(r.right - side.right), Math.round(r.height)] }) })
  ok(cut.length === 3 && cut.every(c => c[1] <= 0 && c[2] < 30), 'three whole buttons, each on one line', cut)
})
// A third and fourth line in the prompt were written below its frame.
test('sa2-prompt-lines', async (p, ok, h) => {
  const at = () => p.evaluate(() => { const t = document.querySelector('#prompt-input'), r = t.getBoundingClientRect(), f = document.querySelector('.prompt-box').getBoundingClientRect(); return { past: Math.round(r.bottom - f.bottom), left: Math.round(t.scrollHeight - t.clientHeight - t.scrollTop), height: Math.round(r.height), frame: Math.round(f.height) } })
  for (const [w, ht] of [[1440, 900], [800, 700], [375, 700]]) {
    await p.setViewportSize({ width: w, height: ht }); await sleep(300); await p.click('#prompt-input'); await p.fill('#prompt-input', ''); await p.keyboard.type('one'); const one = await at(); for (const word of ['two', 'three', 'four', 'five']) { await p.keyboard.press('Shift+Enter'); await p.keyboard.type(word) }
    const s = await at(); ok(s.past < 0 && s.left <= 8 && one.past < 0, `${w}x${ht}: the text stays in its frame and the last line shows`, { one, s })
  }
})

// --- the 12 bugs that were only partly fixed ---

// A file changed outside Plovane after the step that made it blocked ⌘Z for every step before it.
test('r1-undo-past-changed', async (p, ok, h) => {
  await h.cmd('/block add service early'); await h.cmd('/file create src/made.py'); await sleep(300); h.write('src/made.py', 'mine = 1\n'); await sleep(600)
  await h.undo(); const t = await h.toast(); ok(!(await h.names()).includes('early') && h.read('src/made.py') === 'mine = 1\n' && (await h.names()).includes('made.py'), '⌘Z takes back the step before it and leaves the changed file', { t, names: (await h.names()).includes('early') })
  ok(/Undid \/block add/.test(t) && /src\/made\.py was changed since/.test(t) && !/drawn on/.test(t), 'and says both', t)
  await h.redo(); ok((await h.names()).includes('early') && h.read('src/made.py') === 'mine = 1\n', '⇧⌘Z brings it back', await h.toast()); await h.undo(); await h.undo(); const none = await h.toast(); ok(/^Nothing was undone: src\/made\.py was changed/.test(none) && h.read('src/made.py') === 'mine = 1\n', 'with nothing else left it says why', none)
})

// A folder with a one-letter name set to Blocked by a command, after the whole project was granted, stayed open to the agent.
test('r2-one-letter-blocked', async (p, ok, h) => {
  h.write('a/one.py', 'x = 1\n'); h.write('ab/two.py', 'x = 1\n'); await sleep(300); await h.cmd('/agent add helper'); for (const [path, mode] of [['.', 'read-write'], ['a', 'none']]) await h.cmd(`/agent grant helper ${path} --mode ${mode}`, { confirm: true })
  const r = await reaches(p, 'helper', ['a', 'ab', 'src']); ok(/no read access/.test(r.a) && r.ab === 'yes' && r.src === 'yes', 'the agent is refused in it, and only there', r)
})

// With the CLI open in a narrow, low window and the server away, the tool palette lay over the buttons at the right of the bar.
test('r3-palette-low-board', async (p, ok, h, server) => {
  await p.setViewportSize({ width: 375, height: 700 }); await sleep(600); const under = async () => (await h.covered('.canvas-area button')).filter(c => /studio|sp-/.test(c)), palette = () => p.evaluate(() => getComputedStyle(document.querySelector('.studio-palette')).visibility)
  ok(await palette() === 'visible' && !(await under()).length, 'the palette is there and covers nothing', { p: await palette(), u: await under() })
  await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900); ok(!(await under()).length, 'nor with the CLI open', await under()); await server.stop(); ok(await h.until(() => { const b = document.querySelector('#offline-banner'); return b && !b.hidden }, null, 20000), 'the server is away'); await sleep(700); await p.screenshot({ path: `${process.env.SHOTS}/r3.png` }); ok(!(await under()).length, 'nor with the server away', await under())
  await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(700); ok(await palette() === 'visible' && !(await under()).length, 'it is back when there is room', { p: await palette(), u: await under() }); await p.setViewportSize({ width: 1000, height: 650 }); await sleep(600); ok(await palette() === 'visible', 'and stays in a wider window')
})

// One save that added lines above and below the selected text dropped the selection, and "Plain English" dropped it at every change.
test('r4-selection-precise', async (p, ok, h) => {
  const F = 'src/core/sel.py', text = 'a = 1\nbb = 22\nccc = 333\ndddd = 4444\nz = 9\n', shows = t => h.until(t => document.querySelector('.cv-code')?.innerText.includes(t), t, 9000), picked = () => p.evaluate(() => getSelection().toString().replace(/\s+/g, ' ').trim())
  h.write(F, text); await readFile(p, 'sel.py'); const row = n => h.box(`.cv-line[data-ln="${n}"] > code`), a = await row(2), b = await row(4); await p.mouse.move(a.x + 1, a.y + a.h / 2); await p.mouse.down(); await p.mouse.move(b.x + 30, b.y + b.h / 2, { steps: 6 }); await p.mouse.up(); const was = await picked()
  ok(/^bb = 22.*ccc = 333.*dd/.test(was), 'three lines are selected', was); h.write(F, 'first = 0\n' + text + 'last = 1\n'); await shows('last'); await sleep(400); ok(await picked() === was && await p.evaluate(() => getSelection().anchorNode.parentElement.closest('.cv-line').dataset.ln) === '3', 'they stay selected when one save adds lines above and below', await picked())
  h.write(F, 'first = 0\nmore = 1\na = 1\nbb = 22\nccc = 333\ndddd = 4444\nend = 5\n'); await shows('end = 5'); await sleep(400); ok(await picked() === was, 'and when lines around them change', await picked()); h.write(F, 'first = 0\na = 1\nbb = 22\nccc = 3939\ndddd = 4444\nend = 6\n'); await shows('3939'); await sleep(400); ok(await picked() === '', 'a selected line that changed is not', await picked())
  await p.keyboard.press('Escape'); await sleep(300); await h.cmd('/blocks src/core/store.py'); await sleep(500); await readFile(p, 'store.py'); await p.click('.code-panel [data-tab="steps"]'); await sleep(400); const step = n => p.evaluate(n => { const r = document.querySelectorAll('.fd-text')[n].getBoundingClientRect(); return { x: r.x, y: r.y + 8, w: r.width } }, n), s0 = await step(0), s1 = await step(1)
  await p.mouse.move(s0.x + 1, s0.y); await p.mouse.down(); await p.mouse.move(s1.x + 40, s1.y, { steps: 6 }); await p.mouse.up(); const said = await picked(); ok(said.length > 12, 'text in Plain English is selected', said);
  await p.evaluate(() => { document.querySelector('.fd-list').was = true }); h.write('src/core/store.py', '# a new first line\n' + h.read('src/core/store.py') + '\n# end\n'); ok(await h.until(() => !document.querySelector('.fd-list').was, null, 9000), 'the page is drawn again when the file changes'); await sleep(400); ok(await picked() === said, 'and the text stays selected', { said, now: await picked() })
})

// "Add an API key, a user table and a login page to the diagram" opened the setup card instead of being drawn.
test('r5-work-that-names-keys', async (p, ok, h) => {
  const run = await h.stub(u => /prompt\/run$/.test(u), { data: { status: 'unchanged', summary: 'Fine.', commands: [], tokens: {} } }), card = () => h.count('.secret-box'), shut = () => p.evaluate(() => PlovaneSecretBox.close())
  for (const text of ['Add an API key, a user table and a login page to the diagram', 'draw a job to remove the API keys.', 'connect claude, the billing service and the db with arrows', 'add a new API key and a rotate endpoint to the auth service']) { const n = run.length; await say(p, text); await sleep(900); ok(run.length === n + 1 && !(await card()), `"${text}" goes to Atlas`, { n: run.length - n, card: await card() }); await shut() }
  for (const text of ['connect Claude and OpenAI', 'please add my API key, I have it here']) { await say(p, text); ok(await h.until(() => document.querySelector('.secret-box')?.getClientRects().length), `"${text}" opens the setup card`); await shut() }
})

// After a mouse click on "Keep editing" the field looked ready, but what was typed went nowhere.
test('r6-keep-editing-types', async (p, ok, h) => {
  await helperWith(p, h, [['docs', 'read']]); await sheetOf(p, 'helper'); await p.click('.ss-perm textarea'); await p.keyboard.type('Only docs'); await p.keyboard.press('ArrowLeft'); await p.keyboard.press('ArrowLeft'); const keep = async () => { await sleep(300); const b = await h.box(`${ASK} .secondary`); await p.mouse.click(b.cx, b.cy); await sleep(300) }
  await p.mouse.click(30, 450); await keep(); await p.keyboard.type('XY'); const sheet = await p.evaluate(() => document.querySelector('.ss-perm textarea')?.value); ok(sheet === 'Only doXYcs', "in an agent's sheet the next keys go where the caret was", sheet); await p.keyboard.press('Escape'); await sleep(300); await p.click(`${ASK} button[type=submit]`); await sleep(400)
  await h.explorer(); await h.fly('src/core'); await press(p, 'src/core/half.py'); await p.click('.op-panel [data-op-close]'); await h.fly('src/core/half.py'); await bar(p, 'edit-code'); await p.click('#code-editor textarea'); await p.keyboard.press('Meta+ArrowUp'); await p.keyboard.type('# one'); await p.keyboard.press('Escape'); await keep(); await p.keyboard.type('two'); const file = await p.evaluate(() => document.querySelector('#code-editor textarea').value.split('\n')[0]); ok(/^# onetwo/.test(file), 'and in the editor', file)
})

// Up to 900 px wide the questions about the view lay under the prompt panel: some answers and Send could not be reached.
test('r7-questions-narrow', async (p, ok, h) => {
  const reach = () => p.evaluate(async () => { const bad = []; for (const n of document.querySelectorAll('.vs-ask button, .vs-ask input')) { n.scrollIntoView({ block: 'nearest' }); await new Promise(r => requestAnimationFrame(r)); const r = n.getBoundingClientRect(), t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); if (!t || !(n === t || n.contains(t))) bad.push(`${n.textContent.trim().slice(0, 20) || n.tagName} < ${t?.className || t?.id || 'outside'}`) } return bad })
  for (const [w, ht] of [[375, 700], [800, 800], [890, 640]]) {
    await p.setViewportSize({ width: w, height: ht }); await sleep(500); await p.evaluate(() => PlovaneViewSetup.ask()); await h.until(() => document.querySelectorAll('.vs-option').length > 1); await sleep(500); ok(!(await reach()).length, `${w}x${ht}: every answer can be pressed`, await reach())
    await p.click('#prompt-input'); await sleep(900); await p.screenshot({ path: `${process.env.SHOTS}/r7-${w}.png` }); ok(!(await reach()).length, `${w}x${ht}: also with the prompt in use`, { bad: await reach(), card: await h.box('.vs-ask'), dock: await h.box('.prompt-dock') })
    await p.evaluate(() => { document.activeElement.blur() }); await p.focus('.vs-other input'); await p.keyboard.type('x'); await sleep(400); ok(!(await reach()).length, `${w}x${ht}: and after typing an own answer`, await reach()); await p.evaluate(() => PlovaneViewSetup.close()); await sleep(300)
  }
})

// The buttons above the file list lost the keyboard at each change of the files, and "Add an AI agent" gave it to the ＋ above.
test('r8-side-buttons-focus', async (p, ok, h) => {
  const on = () => p.evaluate(() => { const n = document.activeElement; return n.dataset.wb || (n.dataset.action ? `${n.className} ${n.dataset.action}` : n.tagName) }); let i = 0
  await h.side('files'); for (const name of ['quick', 'new-file', 'refresh', 'collapse']) { await p.focus(`[data-wb="${name}"]`); const file = `fresh${++i}.py`; h.write(file, 'x = 1\n'); await h.until(f => !!document.querySelector(`.wb-row[data-path="${f}"]`), file, 9000); await sleep(300); ok(await on() === name, `${name} keeps it when a file appears`, await on()) }
  await p.focus('[data-wb="refresh"]'); await p.keyboard.press('Enter'); await sleep(900); ok(await on() === 'refresh', 'Refresh keeps it when pressed', await on()); await p.focus('[data-wb="collapse"]'); await p.keyboard.press('Enter'); await sleep(400); ok(await on() === 'collapse', 'and so does Collapse', await on())
  await p.click('.side-tab[data-tab="agents"]'); await sleep(300); await p.focus('#sidebar-content .library-link[data-action="agent-new"]'); await h.cmd('/block add service one'); await sleep(400); ok(await on() === 'library-link agent-new', '"Add an AI agent" keeps it', await on()); await p.focus('#sidebar-content .side-section-title [data-action="agent-new"]'); await h.cmd('/block add service two'); await sleep(400); ok(/^ ?agent-new$/.test(await on()), 'and so does the ＋ above', await on())
})

// The blocks on the board could not be chosen, opened or zoomed into with the keyboard.
test('r9-board-by-keyboard', async (p, ok, h) => {
  await h.explorer(); const at = () => p.evaluate(() => { const n = document.querySelector('#blocks .kb-at'), b = n && PlovaneWhiteboard.blocks()[n.dataset.block]; return b ? b.path || b.name : null }), focusIn = () => p.evaluate(() => document.activeElement.id)
  await p.focus('.topbar button'); for (let i = 0; i < 80 && await focusIn() !== 'canvas-viewport'; i++) await p.keyboard.press('Tab'); ok(await focusIn() === 'canvas-viewport', 'Tab reaches the board'); await p.keyboard.press('ArrowRight'); const first = await at(); ok(!!first, 'an arrow key marks a block', first)
  const ring = await p.evaluate(() => { const n = document.querySelector('#blocks .kb-at'), s = getComputedStyle(n); return { w: parseFloat(s.outlineWidth) * PlovaneWhiteboard.view.scale, style: s.outlineStyle, says: document.getElementById(document.querySelector('#canvas-viewport').getAttribute('aria-activedescendant')) === n && n.getAttribute('aria-label') } }); ok(ring.w >= 1.9 && ring.style === 'solid' && ring.says, 'it has a ring that can be seen, and a name for a screen reader', ring); await p.screenshot({ path: `${process.env.SHOTS}/r9.png` })
  const seen = new Set([first]); for (const key of ['ArrowRight', 'ArrowDown', 'ArrowLeft', 'ArrowUp', 'ArrowRight', 'ArrowRight', 'ArrowDown', 'ArrowDown', 'ArrowLeft', 'ArrowLeft', 'ArrowLeft', 'ArrowUp', 'ArrowUp', 'ArrowUp']) { await p.keyboard.press(key); seen.add(await at()) } const cards = (await level(p)).cards; ok(cards.every(c => seen.has(c)), 'the arrows reach every block', { cards, seen: [...seen] })
  const toward = async want => { for (let i = 0; i < 12 && await at() !== want; i++) await p.keyboard.press(await p.evaluate(want => { const c = n => { const r = n.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] }, all = PlovaneWhiteboard.blocks(), a = c(document.querySelector('#blocks .kb-at')), b = c([...document.querySelectorAll('#blocks .nest-card')].find(n => all[n.dataset.block]?.path === want)), dx = b[0] - a[0], dy = b[1] - a[1]; return Math.abs(dy) > 30 ? dy > 0 ? 'ArrowDown' : 'ArrowUp' : dx > 0 ? 'ArrowRight' : 'ArrowLeft' }, want)) }
  await toward('src/core'); ok(await at() === 'src/core', 'on src/core', await at()); await p.keyboard.press('Enter'); await sleep(700); ok(await panelShown(p) !== null && await focusIn() === 'canvas-viewport', 'Enter opens its details', { panel: await panelShown(p), f: await focusIn() }); await p.keyboard.press('Escape'); await sleep(400); ok(await panelShown(p) === null && await at() === 'src/core', 'Escape closes them', await at())
  await h.cmd('/block add service later'); await sleep(400); ok(await at() === 'src/core' && await focusIn() === 'canvas-viewport', 'a change on the board leaves it there', await at()); await p.keyboard.press('Shift+Enter'); await sleep(1400); ok(await h.focus() === 'src/core', '⇧Enter zooms in', await h.focus()); await p.keyboard.press('ArrowRight'); const inside = await at(); ok(/^src\/core\//.test(inside), 'the arrows go on inside', inside); await p.keyboard.press('Escape'); await sleep(1400); ok(await h.focus() === null && await at() === 'src/core', 'Escape goes up, back to the same block', { f: await h.focus(), at: await at() })
  await press(p, 'tests'); await p.keyboard.press('Escape'); ok(!(await h.count('#blocks .kb-at')), 'the mouse takes the ring away', await at()); await p.evaluate(() => { document.activeElement.blur() }); await p.focus('#prompt-input'); await p.keyboard.type('ab'); await p.keyboard.press('ArrowLeft'); await p.keyboard.type('x'); ok(await p.inputValue('#prompt-input') === 'axb' && !(await h.count('#blocks .kb-at')), 'and arrows in the prompt stay there'); await p.fill('#prompt-input', '')
  await h.key('ArrowDown'); ok(!!(await at()), 'the arrows work again on the board'); await p.keyboard.press('Tab'); ok(await focusIn() !== 'canvas-viewport' && !(await h.count('#blocks .kb-at')), 'Tab leaves the board, with one stop for all blocks', await focusIn()); await h.menu('Help', 'Keyboard shortcuts'); ok(/Arrow keys/.test(await h.text('#modal')) && /⇧ Enter/.test(await h.text('#modal')), 'the shortcuts name the keys')
})

// In the API diagram the keyboard lost its place at each redraw, and Agent memory did not take it or give it back.
test('r10-diagram-and-memory-focus', async (p, ok, h) => {
  const on = () => p.evaluate(() => { const n = document.activeElement; return n.dataset.opOpen || n.dataset.opEndpoint || n.dataset.ovCommand || n.id || n.className || n.tagName })
  await h.cmd('/endpoint scan'); await p.click('[data-ov-apis]'); await h.until(() => document.querySelectorAll('.ov-node').length > 1); await sleep(900); let i = 0
  for (const sel of ['.ov-node[data-op-open]', '.ov-node[data-op-endpoint]']) { await p.focus(sel); const was = await on(); await h.cmd(`/block add external out${++i}`); await sleep(1200); ok(await on() === was, 'a node keeps it when the board changes', { was, now: await on() }); await p.keyboard.press('Enter'); await sleep(900); await p.keyboard.press('Escape'); await sleep(900); ok(await on() === was, 'and has it again after its details close', { was, now: await on() }) }
  await p.evaluate(() => document.querySelector('.ov-head [data-ov-apis]').click()); await sleep(500)
  await p.focus('.menu-trigger:text-is("Window")'); await p.keyboard.press('Enter'); await sleep(200); for (let n = 0; n < 25 && await p.evaluate(() => document.activeElement.dataset.action) !== 'memory-board'; n++) await p.keyboard.press('Tab'); await p.keyboard.press('Enter'); await sleep(900); ok(await p.evaluate(() => document.querySelector('#memory-board').contains(document.activeElement)), 'Agent memory takes the keyboard', await on())
  await p.keyboard.press('Escape'); await sleep(600); ok(!(await h.count('#memory-board.shown')) && /menu-trigger/.test(await p.evaluate(() => document.activeElement.className)), 'and gives it back to its menu', await on())
})

// The CLI opened as a page of its own went on saying "Backend connected" with the server away, and "unavailable" after it was back.
test('r11-cli-own-page', async (p, ok, h, server) => {
  const says = () => p.evaluate(() => document.querySelector('#connection-status').textContent), until = (want, ms = 15000) => h.until(want => document.querySelector('#connection-status').textContent === want, want, ms), url = new URL('/cli/', p.url()).href
  await p.goto(url); ok(await until('Backend connected'), 'connected at first', await says()); await server.stop(); ok(await until('Backend unavailable'), 'it says so when the server is away', await says()); await server.start(); ok(await until('Backend connected', 25000), 'and when it is back', await says())
  let away = true; await p.route(u => u.pathname.startsWith('/api/v1/'), r => away ? r.abort() : r.fallback()); await p.goto(url); ok(await until('Backend unavailable'), 'a first request that fails says so', await says()); away = false; ok(await until('Backend connected'), 'and it recovers by itself', await says()); await p.fill('#terminal-input', '/hea'); await sleep(400); ok(await h.count('#completion-list > *') > 0, 'with its commands')
})

// The open whiteboard's tab and the open side bar tab could hardly be read in Dark.
test('r12-active-tabs-dark', async (p, ok, h) => {
  await h.side(); for (const color of ['red', 'white', 'orange', 'yellow', 'green', 'blue', 'purple', 'tan', 'gold']) { await dress(p, 'dark', color); const bad = await faint(p, '.board-tab.active, .side-tab.active'); ok(none(bad), `Dark with ${color}: both can be read`, bad) }
  await dress(p, 'dark', 'purple'); await p.screenshot({ path: `${process.env.SHOTS}/r12.png` }); ok(await p.evaluate(() => getComputedStyle(document.querySelector('.side-tab.active')).color !== getComputedStyle(document.querySelector('.side-tab:not(.active)')).color), 'and the open tab still differs from the others')
})

// Close clicked with the mouse, then "Keep editing": what was typed next went nowhere, since Close had the focus.
test('r6-close-keep-editing-types', async (p, ok, h) => {
  const keep = async () => { await sleep(300); const b = await h.box(`${ASK} .secondary`); await p.mouse.click(b.cx, b.cy); await sleep(300) }, press1 = async sel => { const b = await h.box(sel); await p.mouse.click(b.cx, b.cy) }
  await helperWith(p, h, [['docs', 'read']]); await sheetOf(p, 'helper'); await p.click('.ss-perm textarea'); await p.keyboard.type('Only docs'); await p.keyboard.press('ArrowLeft'); await press1('.studio-sheet .ss-close'); await keep(); await p.keyboard.type('X'); const sheet = await p.evaluate(() => document.querySelector('.ss-perm textarea')?.value); ok(sheet === 'Only docXs', "in an agent's sheet the next key goes where the caret was", { sheet, at: await heldBy(p) }); await p.keyboard.press('Escape'); await sleep(300); await p.click(`${ASK} button[type=submit]`); await sleep(400)
  await h.explorer(); await h.fly('src/core/half.py'); await bar(p, 'edit-code'); await p.click('#code-editor textarea'); await p.keyboard.press('Meta+ArrowUp'); await p.keyboard.type('# one'); await press1('#code-editor [data-action="editor-close"]'); await keep(); await p.keyboard.type('two'); const file = await p.evaluate(() => document.querySelector('#code-editor textarea').value.split('\n')[0]); ok(/^# onetwo/.test(file), 'and in the editor', { file, at: await heldBy(p) })
})

// The right arrow left the row for a nearer block below, though the next block stood in the same row. On a block with nothing inside, Shift+Enter shows its details.
test('r9-arrows-keep-the-row', async (p, ok, h) => {
  await h.cmd('/block add service one'); await h.cmd('/block add service two'); await sleep(600); const at = () => p.evaluate(() => { const n = document.querySelector('#blocks .kb-at'); return n && PlovaneWhiteboard.blocks()[n.dataset.block].name })
  const cards = await p.evaluate(() => [...document.querySelectorAll('#blocks .nest-card')].map(n => { const r = n.getBoundingClientRect(); return { id: n.dataset.block, name: PlovaneWhiteboard.blocks()[n.dataset.block].name, x: r.x, y: r.y, r: r.right, b: r.bottom } })), wrong = []
  for (const c of cards) for (const key of ['ArrowRight', 'ArrowLeft']) {
    const row = cards.filter(o => o !== c && o.y < c.b - 2 && o.b > c.y + 2 && (key === 'ArrowRight' ? o.x >= c.r - 2 : o.r <= c.x + 2)); if (!row.length) continue
    await p.evaluate(() => document.activeElement?.blur()); await p.focus('#canvas-viewport'); await p.evaluate(id => { window.dispatchEvent(new PointerEvent('pointerdown')); [...document.querySelectorAll('#blocks .nest-card')].find(n => n.dataset.block === id).click(); PlovaneOpen.close() }, c.id); await p.keyboard.press('ArrowDown'); if (await at() !== c.name) { wrong.push({ start: c.name, got: await at() }); continue }
    await p.keyboard.press(key); if (!row.some(o => o.name === null)) { const to = await at(); if (!row.some(o => o.name === to)) wrong.push({ from: c.name, key, to, row: row.map(o => o.name) }) }
  }
  ok(!wrong.length, 'left and right stay in the row while it goes on', wrong); await p.keyboard.press('Escape'); const goTo = async want => { for (let i = 0; i < 40 && await at() !== want; i++) await p.keyboard.press(['ArrowRight', 'ArrowDown', 'ArrowRight', 'ArrowLeft', 'ArrowUp', 'ArrowLeft', 'ArrowDown'][i % 7]) }
  await goTo('two'); ok(await at() === 'two', 'on two', await at()); await p.keyboard.press('Shift+Enter'); await sleep(700); ok(await h.count('#modal') === 1, 'Shift+Enter shows the details of a block with nothing inside'); await p.keyboard.press('Escape'); await sleep(400); ok(await at() === 'two', 'and the ring is back when they close', await at())
})

// Dragging the bottom panel's top edge only made empty space under the prompt, and the chat's own edge jumped ahead of the mouse, then stood still.
test('r13-resize-follows', async (p, ok, h) => {
  const m = () => p.evaluate(() => { const r = s => document.querySelector(s).getBoundingClientRect(); return { dock: r('.prompt-dock').top, chat: r('.dock-chat'), box: r('.prompt-box'), text: r('#prompt-input'), empty: Math.round(r('.prompt-dock').bottom - r('.prompt-footer').bottom), side: r('#sidebar').right, bars: r('.topbar').bottom } })
  const grab = async sel => { const b = await h.box(sel); await p.mouse.move(b.cx, b.cy); await p.mouse.down(); return b }
  const pull = async (sel, dy, steps = 10) => { const b = await grab(sel), from = (await m()).dock, off = []; for (let i = 1; i <= steps; i++) { await p.mouse.move(b.cx, b.cy + dy * i / steps); await sleep(40); off.push(Math.round((await m()).dock - from - dy * i / steps)) } const held = (await m()).dock; await p.mouse.up(); await sleep(450); return { off, jump: Math.round((await m()).dock - held) } }
  await p.click('#prompt-input'); await sleep(700); await p.evaluate(() => { if (document.querySelector('.dock-chat').classList.contains('collapsed')) document.querySelector('.dc-toggle').click() }); await sleep(400); for (const sel of ['.dc-resize', '#bottom-resize']) {
    await pull(sel, 500); const low = await m(); ok(low.chat.right > 1700 && low.empty < 40, `${sel} pulled all the way down leaves the whole prompt, with the chat beside the board`, { r: low.chat.right, e: low.empty }); await pull('#bottom-resize', -220); const open = await m(); ok(open.chat.height > 130 && open.empty < 40, `${sel} pulled up opens the chat, with nothing empty under the prompt`, { h: open.chat.height, e: open.empty })
    const up = await pull(sel, -90), down = await pull(sel, 80); await p.screenshot({ path: `${process.env.SHOTS}/r13${sel.slice(1, 4)}.png` }); ok([up, down].every(d => d.off.every(o => Math.abs(o) <= 3) && Math.abs(d.jump) <= 3), `${sel} stays under the mouse both ways, also when let go`, { up, down })
    await pull(sel, -700); const top = await m(); ok(top.dock > top.bars + 60 && top.empty < 40, `${sel} pulled to the top leaves some board`, { dock: top.dock, bars: top.bars, e: top.empty }); const back = await pull(sel, 60, 6); ok(back.off.every(o => Math.abs(o) <= 3), `${sel} moves at once on the way back`, back)
  }
  const kept = (await m()).chat.height; await p.reload(); await p.waitForFunction(() => document.querySelectorAll('#blocks .nest-card').length); await p.click('#prompt-input'); await sleep(700); ok(Math.abs((await m()).chat.height - kept) <= 3, 'the size is kept after a reload', { kept, now: (await m()).chat.height })
  await p.click('[data-dc="place"]'); await sleep(700); await p.click('#prompt-input'); await sleep(400); const chat = (await m()).chat, inner = chat.x > 600 ? -1 : 1, e = await h.box('.dc-resize'), wide = []; await p.mouse.move(e.cx, 400); await p.mouse.down(); for (let i = 1; i <= 8; i++) { await p.mouse.move(e.cx + inner * i * 12, 400); await sleep(40); wide.push(Math.round((await m()).chat.width - chat.width - i * 12)) } await p.mouse.up(); ok(wide.every(o => Math.abs(o) <= 3), 'beside the board the chat follows the mouse too', wide)
  await p.click('#prompt-input'); await sleep(400); const small = await m(), up = await pull('#bottom-resize', -70), big = await m(); await p.screenshot({ path: `${process.env.SHOTS}/r13side.png` }); ok(up.off.every(o => Math.abs(o) <= 3) && big.empty < 40 && big.text.height >= small.text.height + 50, 'with the chat there, the panel gives the room to the prompt', { up, e: big.empty, t: [small.text.height, big.text.height] })
}, [1710, 868])

test('r14-resize-short', async (p, ok, h) => {
  const m = () => p.evaluate(() => { const r = s => document.querySelector(s).getBoundingClientRect(); return { dock: Math.round(r('.prompt-dock').top), chat: Math.round(r('.dock-chat').height), box: Math.round(r('.prompt-box').bottom), h: innerHeight, saved: localStorage.getItem('plovane-chat-height') } })
  const pull = async (dy) => { const b = await h.box('#bottom-resize'), from = (await m()).dock, off = []; await p.mouse.move(b.cx, b.cy); await p.mouse.down(); for (let i = 1; i <= 6; i++) { await p.mouse.move(b.cx, b.cy + dy * i / 6); await sleep(50); off.push(Math.round((await m()).dock - from - dy * i / 6)) } await p.mouse.up(); await sleep(400); return off }
  await p.click('#prompt-input'); await sleep(700); await pull(-60); const saved = (await m()).saved
  await p.setViewportSize({ width: 1440, height: 480 }); await sleep(600); await p.click('#prompt-input'); await sleep(500); const a = await m(); await pull(-80); const b = await m(); ok(b.saved === saved && b.box <= b.h && b.dock > 100, 'in a short window a drag keeps the size chosen in a taller one', { saved, a, b })
  await p.setViewportSize({ width: 1440, height: 900 }); await sleep(600); await p.click('.tools-more'); await sleep(250); await p.click('[data-action="toggle-cli"], [data-action="cli"], [data-action="open-cli"]').catch(() => {}); await sleep(1200); const cli = await p.evaluate(() => document.querySelector('.prompt-dock').classList.contains('cli-open')); await pull(200); const low = await m(), off = await pull(-120), c = await m(); await p.screenshot({ path: `${process.env.SHOTS}/r14cli.png` }); ok(cli && c.box < c.h - 100, 'with the CLI open the prompt stays in sight', { cli, low, c, off })
}, [1440, 900])

// The editor's own keys (editor-core.js) and each tab's undo (workbench.js) came from two branches: every key is one undo step.
test('m1-editor-keys-undo', async (p, ok, h) => {
  const text = () => p.inputValue('.wb-input'), put = async t => { await p.click('.wb-input'); await p.keyboard.press('Meta+a'); await p.evaluate(t => document.execCommand('insertText', false, t), t); await sleep(120) }, at = (a, b = a) => p.evaluate(([a, b]) => { const n = document.querySelector('.wb-input'); n.focus(); n.setSelectionRange(a, b) }, [a, b])
  await p.evaluate(() => PlovaneWorkbench.open('src/core/store.py')); await p.waitForFunction(() => document.querySelector('.wb-input')?.value); await sleep(400)
  const base = 'def f():\n    a = 1\n    keep = 2\n    c = 3\n'; await put(base); ok(await text() === base, 'the text is in', await text())
  const key = async (what, from, to, press, want) => { await at(from, to); await p.keyboard.press(press); await sleep(60); const got = await text(); await p.keyboard.press('Meta+z'); await sleep(60); const back = await text(); await p.keyboard.press('Meta+Shift+z'); await sleep(60); const again = await text(); await p.keyboard.press('Meta+z'); await sleep(60); ok(got === want && back === base && again === want, `${what}: right, and one undo and redo`, { got, back: back === base, again: again === want }) }
  const k = base.indexOf('keep')
  await key('⌘] on one line keeps its text', k, k, 'Meta+]', base.replace('    keep', '        keep')); await key('⌘[ on one line', k, k, 'Meta+[', base.replace('    keep', 'keep')); await key('⌘/ comments the line', k, k, 'Meta+/', base.replace('keep', '# keep'))
  await key('⌥↓ moves the line', k, k, 'Alt+ArrowDown', 'def f():\n    a = 1\n    c = 3\n    keep = 2\n'); await key('⇧⌥↓ copies the line', k, k, 'Shift+Alt+ArrowDown', base.replace('    keep = 2\n', '    keep = 2\n    keep = 2\n')); await key('Tab on two lines', 9, k + 4, 'Tab', base.replace('    a', '        a').replace('    keep', '        keep')); await key('Enter after a colon', 8, 8, 'Enter', base.replace('():\n', '():\n    \n')); await key('⌫ takes one level', k, k, 'Backspace', base.replace('    keep', 'keep'))
  await key('an opening bracket closes itself', base.length, base.length, '(', base + '()'); await at(base.length); await p.keyboard.type('g("x")'); ok(await text() === base + 'g("x")', 'typing the closing ones steps over them', await text()); await put(base)
  await p.keyboard.press('Meta+f'); await sleep(200); await p.keyboard.type('='); await sleep(150); ok(/of 3/.test(await p.textContent('.wb-find-count')), 'find counts the matches', await p.textContent('.wb-find-count')); await p.click('[data-find="toggle-replace"]'); await p.fill('.wb-find-r', ':='); await p.click('[data-find="replace-all"]'); await sleep(200); ok(await text() === base.replace(/=/g, ':='), 'replace all', await text())
  await p.keyboard.press('Escape'); await sleep(100); ok(!(await h.box('.wb-find')) && (await p.evaluate(() => document.activeElement.className)) === 'wb-input', 'Escape closes find and goes back to the text'); await p.keyboard.press('Meta+z'); await sleep(100); ok(await text() === base, 'one undo takes all the replacements back', await text())
  await p.keyboard.press('Control+g'); await sleep(150); await p.keyboard.type('3'); await p.keyboard.press('Enter'); await sleep(100); const ln = await p.evaluate(() => { const n = document.querySelector('.wb-input'); return n.value.slice(0, n.selectionStart) }); ok(ln === 'def f():\n    a = 1\n', 'go to line 3', ln)
  const long = 'x = 1\n'.repeat(3000); await put(long); const t0 = Date.now(); await p.keyboard.press('Meta+a'); await p.keyboard.press('Meta+/'); await sleep(100); const took = Date.now() - t0; ok(await text() === '# x = 1\n'.repeat(3000) && took < 3000, 'commenting 3,000 lines is quick', took); await p.keyboard.press('Meta+z'); await sleep(200); ok(await text() === long, 'and one undo takes it back')
  await put(base); await p.click('[data-wb="save"]'); await h.until(() => /✓ Saved/.test(document.querySelector('.wb-status').textContent)); ok(true, 'the Save button in the status line saves')
})

// --- the 25 bugs still open in issue #100 ---

// Space right after reading a file opened the file again instead of moving the board: its row still had the keyboard.
test('g2-space-moves-board', async (p, ok, h) => {
  await h.explorer(); await openFile(p, h, STORE, 1, 900); ok(await h.count('.code-panel') === 1, 'a click reads the file'); await p.keyboard.press('Escape'); await sleep(500)
  const v = await h.box('#canvas-viewport'), was = await h.view(), drag = async () => { await p.mouse.move(v.cx, v.cy); await p.keyboard.down(' '); await sleep(80); await p.mouse.down(); await p.mouse.move(v.cx - 120, v.cy - 60, { steps: 6 }); await p.mouse.up(); await p.keyboard.up(' '); await sleep(700) }
  await drag(); const now = await h.view(); ok(!(await h.count('.code-panel')), 'Space does not open it again'); ok(Math.abs(now.x - was.x + 120) < 20 && Math.abs(now.y - was.y + 60) < 20, 'and moves the board', { was, now })
  await openFile(p, h, STORE, 1, 900); await p.keyboard.press('Escape'); await sleep(400); await p.keyboard.press('Enter'); await sleep(700); ok(await h.count('.code-panel') === 1, 'Enter still opens the row just clicked'); await p.keyboard.press('Escape'); await sleep(400)
  await p.keyboard.press('Tab'); await p.keyboard.press('Shift+Tab'); await p.keyboard.press(' '); await sleep(900); ok(await h.count('.code-panel') === 1, 'and Space opens a row reached with the keyboard', await p.evaluate(() => document.activeElement.className))
})

// ⌘Z in the empty "New file" dialog took back typing in the file behind it.
test('g3-undo-in-new-file', async (p, ok, h) => {
  await openFile(p, h, STORE); await toTop(p); await p.keyboard.type('# mine'); await h.menu('File', 'New file'); await p.waitForSelector(`${ASK} input`); await sleep(200); for (let i = 0; i < 3; i++) await p.keyboard.press('Meta+z'); await sleep(200); await p.keyboard.press('Meta+Shift+z'); await sleep(200)
  ok((await p.inputValue(BOX)).startsWith('# mine'), 'the file behind keeps its text', (await p.inputValue(BOX)).slice(0, 30)); await p.keyboard.type('docs/a.md'); await p.keyboard.press('Meta+z'); await sleep(200); ok((await p.inputValue(BOX)).startsWith('# mine'), 'also after typing a name', await h.dialog())
  await p.keyboard.press('Escape'); await sleep(300); await p.focus(BOX); await p.keyboard.press('Meta+z'); await sleep(200); ok(!(await p.inputValue(BOX)).startsWith('# mine'), 'in the file itself ⌘Z works as before', (await p.inputValue(BOX)).slice(0, 30))
})

// Escape on a question of the .plc file closed all of Agent memory with it.
test('g4-escape-on-memory-question', async (p, ok, h) => {
  await memNotes(p, ['one', 'two']); await plcFile(p); const shown = () => p.evaluate(() => document.querySelector('#memory-board').classList.contains('shown')), says = async () => (await h.dialog())?.text || '', save = async () => { await p.click('[data-mb="save-file"]'); await sleep(800) }
  await typeAfter(p, 'fact one', ' mine'); await swapText(p, 'fact one', 'fact one theirs'); await save(); ok(/same lines/.test(await says()), 'the question comes', await says()); await p.keyboard.press('Escape'); await sleep(500)
  ok(!(await says()) && await shown() && /fact one mine/.test(await boxText(p)), 'Escape closes the question and nothing else', { q: await says(), shown: await shown() }); if (!await shown()) return
  await p.fill('#mb-text', (await memOp(p, 'context.show')).text.replace('fact two', 'fact two" # a note "')); await p.fill('#mb-text', `${(await memOp(p, 'context.show')).text}\n# my own note\n`); await sleep(200); await save(); ok(/Comments/.test(await says()), 'the one about comments too', await says()); await p.keyboard.press('Escape'); await sleep(500); ok(!(await says()) && await shown() && /my own note/.test(await boxText(p)), 'closes alone')
  await p.keyboard.press('Escape'); await sleep(300); await p.keyboard.press('Escape'); await sleep(500); ok(!(await shown()), 'without a question Escape still closes the page')
})

// A memory added to a context that was deleted somewhere else was saved in another context without a word.
test('g5-memory-in-deleted-context', async (p, ok, h) => {
  await memNotes(p, ['one', 'two']); await memOp(p, 'context.add', { name: 'zlast', label: 'Last' }); await plcFile(p); const text = (await memOp(p, 'context.show')).text, lines = text.split('\n'), i = lines.findIndex(l => /context notes/.test(l)), end = lines.findIndex((l, k) => k > i && /^\S|^ {2}\S/.test(l)), without = [...lines.slice(0, i), ...lines.slice(end < 0 ? lines.length : end)].join('\n')
  await typeAfter(p, lines.slice(i, end).filter(l => /memory/.test(l)).at(-1), '\n    memory "fact mine"'); await memOp(p, 'context.save', { text: without }); ok(!/fact/.test((await memOp(p, 'context.show')).text), 'the context is deleted elsewhere'); await p.click('[data-mb="save-file"]'); await sleep(900); const says = (await h.dialog())?.text || ''
  ok(/deleted/.test(says) && /fact mine/.test(says), 'Save asks, and names the memory', says); await p.click(`${ASK} .secondary`).catch(() => {}); await sleep(500); ok(!/fact mine/.test((await memOp(p, 'context.show')).text) && /fact mine/.test(await boxText(p)), 'Keep editing saves nothing and keeps the text')
  await p.click('[data-mb="save-file"]'); await sleep(900); await p.click(`${ASK} button[type=submit]`).catch(() => {}); await sleep(1200); ok(/fact mine/.test((await memOp(p, 'context.show')).text), 'the other answer saves it')
})

// Common requests to set up the AI went to Atlas as work.
test('g6-setup-requests', async (p, ok, h) => {
  const run = await h.stub(u => /prompt\/run$/.test(u), { data: { status: 'unchanged', summary: 'Fine.', commands: [], tokens: {} } }), shut = () => p.evaluate(() => PlovaneSecretBox.close())
  for (const text of ['connect the Claude API', 'set up the OpenAI API', 'set up my agents with my own key', 'change my api key to a new one', 'set up my first agent', 'I want to connect my own Claude account', 'set up Claude Code', 'set up an agent for the backend']) { await say(p, text); ok(await h.until(() => document.querySelector('.secret-box')?.getClientRects().length, null, 3000) && !run.length, `"${text}" opens the setup card`, run.length); await shut(); await sleep(150) }
  await say(p, 'connect the Claude API to the checkout page'); await sleep(900); ok(run.length === 1 && !(await h.count('.secret-box')), 'work on the project goes to Atlas', run.length)
})

// Names such as sk-learn-pipelines-v2 were taken for API keys.
test('g7-names-are-not-keys', async (p, ok, h) => {
  const box = () => h.count('.secret-box'), name = 'sk-learn-pipelines-v2'
  await say(p, '/block add service sk-learn-pipelines'); await sleep(1200); ok((await h.names()).includes('sk-learn-pipelines') && !(await box()), 'the command runs', { box: await box(), names: await h.names() }); await shutBox(p)
  await p.fill('#workspace-name', name).catch(() => {}); await p.evaluate(name => { const n = document.querySelector('#workspace-name'); n.focus(); n.textContent = name; n.blur() }, name); await sleep(300); const shown = () => p.evaluate(() => document.querySelector('#workspace-name').textContent); ok(await shown() === name && !(await box()), 'the workspace can have such a name', await shown()); await shutBox(p)
  await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board); await sleep(900); ok(await shown() === name, 'also after a reload', await shown())
  await h.cmd('/block add service billing'); await act(p, h, 'billing', 'edit', name).catch(() => {}); await sleep(600); ok((await h.names()).includes(name) && !(await box()), 'and so can a service', await h.names()); await shutBox(p)
  await h.menu('File', 'New file'); await p.waitForSelector(`${ASK} input`); await p.fill(`${ASK} input`, 'src/sk-learn-helpers2.py'); await p.keyboard.press('Enter'); await sleep(1200); ok(h.exists('src/sk-learn-helpers2.py') && !(await box()), 'and a file'); await shutBox(p)
  await helperWith(p, h, [['docs', 'read']]); await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', `Work on ${name} only`); await sheetSave(p, h); ok(!(await h.count('.ss-perm')), "and an agent's instructions can name it")
  await sheetOf(p, 'helper').catch(() => {}); await p.fill('.ss-perm textarea', `Use ${FAKE}`); await p.click('.studio-sheet .ss-primary'); await sleep(500); ok(await h.count('.ss-perm') === 1, 'a key is still refused')
})

// "Let an AI build" opened with the task of an earlier visit, though the prompt said something else by then.
test('g8-task-follows-prompt', async (p, ok, h) => {
  await h.cmd('/agent add helper'); const task = () => p.inputValue('#run-task'), open = async () => { await h.menu('Tools', 'Let an AI build'); await p.waitForSelector('#run-task'); await sleep(200) }, away = async () => { await p.click('#modal [data-action="connections"]'); await sleep(400); await p.keyboard.press('Escape'); await sleep(400) }
  await p.fill('#prompt-input', 'build a queue'); await p.keyboard.press('Escape'); await open(); ok(await task() === 'build a queue', 'the task is what the prompt says', await task()); await away(); await p.fill('#prompt-input', 'another thing'); await p.keyboard.press('Escape'); await open(); ok(await task() === 'another thing', 'after a look at the keys, the new prompt', await task())
  await p.fill('#run-task', 'another thing, with retries'); await away(); await open(); ok(await task() === 'another thing, with retries', 'with the same prompt, the task changed in the dialog is kept', await task()); await p.keyboard.press('Escape'); await sleep(300)
})

// ⌘Z in the .plc file took back one letter at a time.
test('g9-plc-undo-words', async (p, ok, h) => {
  await memNotes(p, ['one', 'two']); await plcFile(p); const was = await boxText(p); await typeAfter(p, 'fact one', ' hello big world'); const typed = await boxText(p); ok(typed.includes('fact one hello big world'), 'typed'); await p.keyboard.press('Meta+z'); await sleep(200); const now = await boxText(p); ok(typed.length - now.length > 3, 'one ⌘Z takes back more than a letter', typed.length - now.length)
  for (let i = 0; i < 6 && await boxText(p) !== was; i++) await p.keyboard.press('Meta+z'); ok(await boxText(p) === was, 'a few take back all of it'); ok(/^(saved|not saved yet)/.test(await h.text('#mb-file-state')), 'and it says so', await h.text('#mb-file-state'))
})

// While the server is away, the panel beside Agent memory lay over the page's own buttons.
const memoryAway = async (p, ok, h, server) => {
  await memNotes(p, ['one', 'two']); await h.menu('Window', 'Agent memory').catch(() => p.evaluate(() => PlovaneMemory.open())); await sleep(1300); await p.evaluate(() => document.querySelector('.mb-ctx[data-ctx="notes"]').dispatchEvent(new MouseEvent('click', { bubbles: true }))); await sleep(500)
  if (!await h.count('.mb-inspector.open')) { const b = await h.box('.mb-ctx[data-ctx="notes"] .mb-sq'); await p.mouse.click(b.cx, b.cy); await sleep(500) } ok(await h.count('.mb-inspector.open') === 1, 'the panel is open'); await server.stop(); ok(await h.until(() => document.querySelector('#offline-banner:not([hidden])'), null, 15000), 'the server is away'); await sleep(500)
  const top = await h.box('.mb-top'), panel = await h.box('.mb-inspector.open'); await p.screenshot({ path: `${process.env.SHOTS}/g10-${p.viewportSize().width}.png` }); ok(!(await h.covered('.mb-top button, .mb-ins-close')).length && panel.y >= top.b - 1, 'nothing of the bar is covered', { c: await h.covered('.mb-top button, .mb-ins-close'), top, panel }); await p.click('.mb-close', { timeout: 1500 }).catch(() => {}); await sleep(500); ok(!(await p.evaluate(() => document.querySelector('#memory-board').classList.contains('shown'))), 'Close works')
}
test('g10-memory-panel-away', memoryAway)
test('g10-memory-panel-away-narrow', memoryAway, [700, 700])

// A board change while the mouse was over the block panel threw the panel to its top, and the selected text away, once the mouse left.
test('g11-panel-stays-put', async (p, ok, h) => {
  await h.explorer(); await h.fly('src/core'); await panelOf(p, h, STORE); const at = () => p.evaluate(() => Math.round(document.querySelector('.op-panel .op-body').scrollTop)), sel = () => p.evaluate(() => getSelection().toString()), b = await h.box('.op-panel .op-body'), v = await h.box('#canvas-viewport')
  await p.setViewportSize({ width: 1280, height: 520 }); await sleep(400); const c = await h.box('.op-panel .op-body'); await p.mouse.move(c.cx, c.cy); await p.mouse.wheel(0, 220); await sleep(500); const was = await at(); ok(was > 60, 'the panel is scrolled', was); const row = await h.box('.op-panel .op-body'); await p.mouse.move(row.x + 60, row.y + 60); await p.mouse.dblclick(row.x + 60, row.cy); await sleep(150); const picked = await sel(); ok(picked.length > 0, 'a word is selected', picked)
  await h.cmd('/block add service later'); await sleep(1800); await p.mouse.move(v.x + 40, c.cy); await sleep(3800); ok(Math.abs(await at() - was) < 3, 'the panel stays where it was read', { was, now: await at() }); ok(await sel() === picked, 'and the word stays selected', await sel())
  await p.evaluate(() => getSelection().removeAllRanges()); const made = await h.cmd(`/connect ${STORE} -> later`); await sleep(3800); ok(/later/.test(await h.text('.op-panel')), 'a change to the block itself is still shown', { made, text: (await h.text('.op-panel')).slice(0, 200) }); ok(Math.abs(await at() - was) < 60, 'without jumping to the top', await at())
})

// Undo after an agent's permissions were saved said "Undid /batch.".
test('g12-undo-says-what', async (p, ok, h) => {
  await helperWith(p, h, [['docs', 'read']]); const seen = async () => { await clearToast(p); await h.key('Meta+z'); await h.until(() => /Undid/.test(document.querySelector('#toast').textContent)); return h.toast() }
  await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', 'Only docs'); await sheetSave(p, h); let t = await seen(); ok(/Undid \/agent configure/.test(t), 'text changed', t); await sleep(900)
  await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', 'Docs again'); await p.click('.ss-perm [data-mode="read-write"]'); await sheetSave(p, h); t = await seen(); ok(/Undid \/agent configure/.test(t), 'text and access changed', t); await sleep(900); ok(String(await access(p, 'helper')) === 'docs:read', 'one undo takes both back', await access(p, 'helper'))
  await sheetOf(p, 'helper'); await p.click('.ss-perm [data-mode="read-write"]'); await sheetSave(p, h); ok(String(await access(p, 'helper')) === 'docs:read-write', 'access is saved', await access(p, 'helper')); t = await seen(); ok(/Undid \/agent/.test(t) && !/batch/.test(t), 'only access changed', t); await sleep(900); ok(String(await access(p, 'helper')) === 'docs:read', 'and undone', await access(p, 'helper'))
})

// In a low window the open prompt panel lay over "Git" and "Verified library" in the side bar.
for (const [w, ht] of [[1000, 600], [1100, 560], [1280, 640]]) test(`g13-side-bottom-${w}`, async (p, ok, h) => {
  await h.side('files'); await p.click('#prompt-input'); await sleep(1100); const both = '.sidebar .github-card, .sidebar .library-link', dock = await h.box('.prompt-dock'), out = () => p.evaluate(both => [...document.querySelectorAll(both)].filter(n => { const r = n.getBoundingClientRect(), t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !t || !n.contains(t) }).map(n => n.className), both)
  await p.screenshot({ path: `${process.env.SHOTS}/g13-${w}.png` }); const list = await h.box('.sidebar-content'); ok(!(await out()).length, 'both can be pressed', { out: await out(), git: await h.box('.github-card'), dock: dock.y }); ok(list.h >= 60, 'and the file list is not squeezed', list.h)
  const last = () => p.evaluate(() => { const rows = [...document.querySelectorAll('.sidebar .wb-row')], n = rows.at(-1); n.scrollIntoView({ block: 'nearest' }); const r = n.getBoundingClientRect(), t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return !!t && n.contains(t) }); ok(await last(), 'the last file can be reached'); ok(!(await out()).length, 'with the two still there', await out())
}, [w, ht])

// A key typed as a teammate stopped Save although "Only me" was chosen, with no field on screen to empty.
test('g15-teammate-not-on-screen', async (p, ok, h) => {
  await helperWith(p, h, [['docs', 'read']]); await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', 'Only docs'); await p.click('.ss-radio input[value="team"]'); await sleep(150); await p.fill('.ss-perm input[name="person"]', FAKE); await p.click('.studio-sheet .ss-primary'); await sleep(500); ok(await h.count('.ss-perm') === 1, 'with the field on screen the key is refused'); await p.click('.ss-radio input[value="me"]'); await sleep(150); await sheetSave(p, h)
  ok(!(await h.count('.ss-perm')), '"Only me" saves', await h.toast()); ok(await p.evaluate(async () => (await PlovaneWhiteboard.request('board')).board.agents.helper.instructions) === 'Only docs', 'what was typed')
})

// In a low window with the CLI open, the side bar's edge to drag scrolled away with the files.
test('g17-side-edge-stays', async (p, ok, h) => {
  await h.side('files'); await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900)
  const m = () => p.evaluate(() => { const s = document.querySelector('.sidebar'), a = s.getBoundingClientRect(), e = document.querySelector('.side-resize').getBoundingClientRect(); return { scrolls: s.scrollHeight - s.clientHeight, top: s.scrollTop, side: [a.top, a.bottom].map(Math.round), edge: [e.top, e.bottom].map(Math.round) } }); const first = await m(); ok(first.scrolls > 20, 'the side bar scrolls', first); await p.evaluate(() => { document.querySelector('.sidebar').scrollTop = 9999 }); await sleep(300)
  const s = await m(); ok(s.top > 20 && s.edge[0] <= s.side[0] + 1 && s.edge[1] >= s.side[1] - 2, 'its edge stays all along it', s); ok(s.scrolls === first.scrolls, 'and makes it no longer', { first, s }); const side = await h.box('.sidebar'), w = side.w; await p.mouse.move(side.r - 3, side.y + 12); await p.mouse.down(); await p.mouse.move(side.r + 57, side.y + 12, { steps: 5 }); await p.mouse.up(); await sleep(400); ok((await h.box('.sidebar')).w > w + 30, 'and can be dragged at its top', { w, now: (await h.box('.sidebar')).w })
}, [1000, 650])

// "Reload from disk" pressed twice while the file loads slowly said that the person had typed.
test('g18-reload-twice', async (p, ok, h) => {
  answer(p, true); await openFile(p, h, LIMITS); const other = async n => { await toTop(p); await p.keyboard.type('// draft '); h.write(LIMITS, `export const LIMIT = ${n}\n`); return h.until(() => document.querySelector('[data-wb="reload"]'), null, 9000) }; ok(await other(77), 'the file changed on disk'); await h.stub((u, b) => /code\.open/.test(b), { wait: 900, through: true }); await clearToast(p); const press = () => p.evaluate(() => document.querySelector('[data-wb="reload"]').click()); await press(); await sleep(300); await press(); const seen = await toastsFor(h, 2600)
  ok(!seen.some(t => /You typed/.test(t)), 'nothing says so', seen); ok(/77/.test(await p.inputValue(BOX)), 'and the file is read again', await p.inputValue(BOX)); await other(88); await press(); await sleep(200); await p.focus(BOX); await p.keyboard.type('// me'); const then = await toastsFor(h, 2000); ok(then.some(t => /You typed/.test(t)) && /\/\/ me/.test(await p.inputValue(BOX)), 'typing meanwhile still keeps the text and says so', then)
})

// The zoomed-in editor closed during a slow save and opened again took the person's own save for somebody else's.
test('g19-close-while-saving', async (p, ok, h) => {
  await h.explorer(); await openZoomed(p, h, LIMITS); await slowSave(h, 2500); await toEnd(p, ZOOMED); await p.keyboard.type('// mine'); await p.keyboard.press('Meta+s'); await sleep(200); await p.click('#code-editor [data-action="editor-close"]'); await sleep(300); if (await h.dialog()) await p.click(`${ASK} button[type=submit]`); await sleep(200)
  await p.locator('[data-action="edit-code"]:visible').first().click(); await h.until(() => !document.querySelector('#code-editor').hidden, null, 8000); await toEnd(p, ZOOMED); await p.keyboard.type('// more'); await sleep(4500); const z = await zoomed(p); ok(!/changed on disk/.test(z.notice) && (await p.inputValue(ZOOMED)).endsWith('// mine// more'), 'opened again it has what was saved, and what is typed next', { z, text: await p.inputValue(ZOOMED) })
  await toEnd(p, ZOOMED); await p.keyboard.type(' two'); await p.keyboard.press('Meta+s'); await sleep(3600); ok(h.read(LIMITS).endsWith('// mine// more two'), 'and the next save works', { file: h.read(LIMITS), toast: await h.toast() })
})

// The key box closed itself at once when it opened about a second after something else had closed.
test('g20-key-box-stays-open', async (p, ok, h) => {
  await drawKey(h); await h.cmd('/agent add helper'); await p.evaluate(() => { const back = history.back.bind(history); history.back = () => setTimeout(back, 120) }) // as on a busy computer
  for (const after of [820, 900, 960]) {
    await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board); await sleep(1500); await p.evaluate(() => { const back = history.back.bind(history); history.back = () => { window.wentBack = Date.now(); setTimeout(back, 120) } })
    await h.menu('Tools', 'Let an AI build'); await p.waitForSelector('#run-task'); await p.fill('#run-task', `use ${FAKE}`); await p.keyboard.press('Escape'); await h.until(() => window.wentBack, null, 3000); const t = await p.evaluate(() => window.wentBack)
    await h.menu('Tools', 'Let an AI build'); await p.waitForSelector('#run-task'); await p.fill('#run-task', `use ${FAKE}`); const left = after - (await p.evaluate(() => Date.now()) - t); if (left > 0) await sleep(left); await p.click('[data-action="ai-run-start"]'); await sleep(1300)
    ok(await h.count('.secret-box') === 1, `the box is open, ${after} ms after a dialog closed`, { late: left < 0 }); await shutBox(p); await sleep(300)
  }
})

// A file that loaded slowly showed "Loading code…" in a blue frame.
test('g21-loading-no-frame', async (p, ok, h) => {
  await h.stub(u => /code\/text/.test(u), { wait: 1800, through: true }); await p.keyboard.press('Meta+p'); await sleep(600); await p.keyboard.type('store.py'); await sleep(200); await p.keyboard.press('Enter'); await sleep(500)
  const s = await p.evaluate(() => { const n = document.querySelector('.fd-loading'), c = n && getComputedStyle(n); return n && { focus: document.activeElement === n, outline: c.outlineStyle, width: c.outlineWidth } }); ok(s?.focus && s.outline === 'none', 'the text has the keyboard but no frame', s)
})

// Find took a third of a second for each letter in a file with one line of 2 MB.
test('g22-find-in-huge-line', async (p, ok, h) => {
  const word = i => `item${i}=${(i * 7919) % 100003};`, huge = Array.from({ length: 130000 }, (_, i) => word(i)).join(''); h.write('src/web/huge.js', `${huge.slice(0, 2e6)}NEEDLE one ${'z'.repeat(400)}\nconst b = 1\n`); await readFile(p, 'huge.js'); await sleep(900); await p.keyboard.press('Meta+f'); await sleep(200)
  const times = []; for (const q of ['n', 'ne', 'nee', 'need', 'needl', 'needle', 'needle o']) times.push(await p.evaluate(async q => { const i = document.querySelector('.cv-find-input'), t = performance.now(); i.value = q; i.dispatchEvent(new Event('input', { bubbles: true })); await new Promise(r => requestAnimationFrame(() => setTimeout(r))); return Math.round(performance.now() - t) }, q))
  ok(times.slice(1).every(t => t < 150), 'each letter is quick', times); const seen = await p.evaluate(() => { const m = document.querySelector('.cv-hit .cv-match'), r = m?.getBoundingClientRect(), b = document.querySelector('.cv-scroll').getBoundingClientRect(); return { text: m?.textContent, on: !!m && r.left >= b.left && r.right <= b.right } }); ok(seen.on && /^needle o$/i.test(seen.text), 'and the match is on screen', seen)
  await p.keyboard.press('Escape'); await sleep(200); await p.click('.cv-hit .cv-more, .cv-line .cv-more'); await sleep(1500); ok(await p.evaluate(() => document.querySelector('.cv-line[data-ln="1"] code').textContent.length) > 2e6, 'the whole line can still be shown')
})

// "Full screen view" chosen with the keyboard left it on the menu behind: Space and Enter opened that menu unseen.
test('g23-full-screen-by-keyboard', async (p, ok, h) => {
  const at = () => p.evaluate(() => document.activeElement.textContent.trim().slice(0, 16)), open = () => p.evaluate(() => document.querySelectorAll('.menu-wrap.open').length); await p.focus('.menu-trigger:text-is("Window")'); await p.keyboard.press('Enter'); await sleep(150); for (let i = 0; i < 20 && !/^Full screen/.test(await at()); i++) await p.keyboard.press('Tab'); await p.keyboard.press('Enter'); await sleep(900)
  ok(await p.evaluate(() => document.body.classList.contains('relax')), 'full screen'); for (const k of [' ', 'Enter']) { await p.keyboard.press(k); await sleep(200); ok(!(await open()), `${k === ' ' ? 'Space' : k} opens no menu`, await at()) } ok(await p.evaluate(() => document.activeElement.id === 'canvas-viewport'), 'the board has the keyboard', await heldBy(p)); await p.keyboard.press('Escape'); await sleep(700); ok(!(await p.evaluate(() => document.body.classList.contains('relax'))), 'Escape leaves it')
})

// After a click beside an agent's sheet, Enter did nothing in the question about the unsaved text.
test('g24-question-has-keyboard', async (p, ok, h) => {
  await helperWith(p, h, [['docs', 'read']]); await sheetOf(p, 'helper'); await p.click('.ss-perm textarea'); await p.keyboard.type('Only docs'); await p.mouse.click(30, 450); await sleep(400); ok(await p.evaluate(sel => document.activeElement === document.querySelector(`${sel} .secondary`), ASK), '"Keep editing" has the keyboard', await heldBy(p)); await p.keyboard.press('Enter'); await sleep(400); ok(!(await h.dialog()) && await h.count('.ss-perm') === 1, 'Enter keeps editing')
  const t = await h.box('.ss-perm textarea'); await p.mouse.move(t.cx, t.cy); await p.mouse.down(); await p.mouse.move(30, 450, { steps: 5 }); await p.mouse.up(); await sleep(300); ok(!(await h.dialog()) && await h.count('.ss-perm') === 1, 'selecting text out of the sheet asks nothing'); await p.mouse.move(30, 450); await p.mouse.down(); await p.mouse.move(t.cx, t.cy, { steps: 5 }); await p.mouse.up(); await sleep(300); ok(!(await h.dialog()) && await h.count('.ss-perm') === 1, 'nor does a press beside it let go inside')
})

// An untouched sheet asked to discard changes when the saved instructions had Windows line ends.
test('g25-windows-line-ends', async (p, ok, h) => {
  await helperWith(p, h, [['docs', 'read']]); const text = 'One\r\nTwo\r\nThree', now = () => p.evaluate(async () => (await PlovaneWhiteboard.request('board')).board.agents.helper.instructions); await memOp(p, 'agent.configure', { agent: 'helper', instructions: text }); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(400); ok(await now() === text, 'saved with Windows line ends', await now())
  await sheetOf(p, 'helper'); await p.keyboard.press('Escape'); await sleep(300); ok(!(await h.dialog()) && !(await h.count('.ss-perm')), 'the untouched sheet closes at once', await h.dialog()); if (await h.dialog()) { await p.click(`${ASK} button[type=submit]`); await sleep(300) }
  await sheetOf(p, 'helper'); await p.click('.ss-perm [data-mode="read-write"]'); await sheetSave(p, h); ok(await now() === text && String(await access(p, 'helper')) === 'docs:read-write', 'saving the access leaves the text as it was', { text: await now(), access: await access(p, 'helper') }); await sheetOf(p, 'helper'); await p.click('.ss-perm textarea'); await p.keyboard.type('x'); await p.keyboard.press('Escape'); await sleep(300); ok(/Discard/.test((await h.dialog())?.text || ''), 'a real change still asks')
})

// --- found while the fixes above were tested ---

// The first press on something in the side bar was lost while the prompt panel was open: the panel shrank and the button moved away under the mouse.
for (const [w, ht] of [[1000, 600], [1280, 640], [1440, 900]]) test(`g26-first-press-${w}`, async (p, ok, h) => {
  const slim = () => p.evaluate(() => document.body.classList.contains('dock-slim')), wake = async () => { await p.click('#prompt-input'); await sleep(900) }, hold = async sel => { const b = await h.box(sel); await p.mouse.move(b.x + Math.min(40, b.w / 2), b.cy); await p.mouse.down(); await sleep(90); await p.mouse.up(); await sleep(900) }
  await library(h); await h.side('files'); await wake(); ok(!(await slim()), 'the panel is open'); await hold('.sidebar .library-link'); ok(await h.count('.lib-sheet') === 1, '"Verified library" opens on the first press'); await p.keyboard.press('Escape'); await sleep(400); ok(await slim(), 'and the panel shrinks')
  await wake(); await p.evaluate(() => { window.pressed = 0; document.querySelector('.github-card').addEventListener('click', () => { window.pressed++ }) }); await hold('.sidebar .github-card'); ok(await p.evaluate(() => window.pressed) === 1, '"Git" too'); for (let i = 0; i < 3 && (await h.count('dialog[open], .wb-git, .git-panel')); i++) { await p.keyboard.press('Escape'); await sleep(300) }
  await h.side('files'); await wake(); await p.evaluate(() => document.querySelector('.wb-row[data-path="tests"]').scrollIntoView({ block: 'nearest' })); await sleep(200); const was = await p.getAttribute('.wb-row[data-path="tests"]', 'aria-expanded'); await hold('.wb-row[data-path="tests"]'); ok(await p.getAttribute('.wb-row[data-path="tests"]', 'aria-expanded') !== was, 'and a folder in the list')
  await wake(); const v = await h.box('#canvas-viewport'); await p.mouse.move(v.cx, v.y + 60); await p.mouse.down(); await sleep(120); ok(await slim(), 'a press on the board still shrinks it at once'); await p.mouse.up()
}, [w, ht])

// After a reload, or in another window, undoing saved permissions still said "/batch".
test('g27-undo-name-after-reload', async (p, ok, h) => {
  await helperWith(p, h, [['docs', 'read']]); await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', 'Docs'); await p.click('.ss-perm [data-mode="read-write"]'); await sheetSave(p, h); await sleep(1200); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board); await sleep(900); await h.key('Meta+z'); await h.until(() => /Undid/.test(document.querySelector('#toast').textContent)); ok(/Undid \/agent configure/.test(await h.toast()), 'after a reload', await h.toast())
})

// A second click beside the sheet, or on the question's text, took the keyboard away from the question.
test('g28-question-keeps-keyboard', async (p, ok, h) => {
  await helperWith(p, h, [['docs', 'read']]); await sheetOf(p, 'helper'); await p.fill('.ss-perm textarea', 'Only docs'); for (const at of ['beside', 'text']) { await p.mouse.click(30, 450); await sleep(250); if (at === 'beside') await p.mouse.click(30, 450); else await p.click(`${ASK} .modal-body p`); await sleep(250); ok(!!(await h.dialog()), 'the question stays'); await p.keyboard.press('Enter'); await sleep(400); ok(!(await h.dialog()) && await h.count('.ss-perm') === 1, `after a click ${at === 'beside' ? 'beside it' : 'on its text'} Enter still keeps editing`) }
})

// The side bar's edge stayed shifted down when the side bar stopped scrolling as a whole.
test('g29-side-edge-comes-back', async (p, ok, h) => {
  const m = () => p.evaluate(() => { const s = document.querySelector('.sidebar').getBoundingClientRect(), e = document.querySelector('.side-resize').getBoundingClientRect(); return { top: document.querySelector('.sidebar').scrollTop, off: Math.round(e.top - s.top) } }), down = async () => { const s = await h.box('.sidebar'); await p.mouse.move(s.cx, s.y + 100); await p.mouse.wheel(0, 900); await sleep(400) }
  await h.side('files'); await p.click('#prompt-input'); await sleep(900); await down(); ok((await m()).top > 20, 'the side bar is scrolled', await m()); const v = await h.box('#canvas-viewport'); await p.mouse.click(v.r - 60, v.y + 30); await sleep(900); ok(Math.abs((await m()).off) <= 1, 'with the prompt panel shrunk the edge is back in place', await m())
  await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(800); await down(); await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await sleep(900); ok(Math.abs((await m()).off) <= 1, 'and with the CLI closed', await m())
}, [1000, 600])

// Of several matches in one very long line Find showed only the first.
test('g30-matches-in-one-long-line', async (p, ok, h) => {
  const fill = n => 'item=12;'.repeat(n / 8), seen = () => p.evaluate(() => { const m = document.querySelector('.cv-hit .cv-now'), r = m?.getBoundingClientRect(), b = document.querySelector('.cv-scroll').getBoundingClientRect(); return { on: !!m && r.left >= b.left && r.right <= b.right, after: m?.parentElement.closest('code').textContent.slice(...(i => [i, i + 10])(m.parentElement.closest('code').textContent.indexOf('MIDDLE'))) , count: document.querySelector('.cv-find-count').textContent, next: (m?.nextSibling || m?.parentElement.nextSibling)?.textContent.slice(0, 6) } })
  h.write('src/web/huge.js', `MIDDLE one;${fill(1e6)}MIDDLE two;${fill(1e6)}MIDDLE six\nconst b = "MIDDLE end"\n`); h.write('src/web/longer.js', `${fill(3000)}MIDDLE one;${fill(3000)}MIDDLE two;\n`)
  await readFile(p, 'huge.js'); await sleep(600); await p.keyboard.press('Meta+f'); await p.keyboard.type('middle'); await sleep(500); const got = []; for (let i = 0; i < 5; i++) { got.push(await seen()); await p.keyboard.press('Enter'); await sleep(400) }
  ok(got.every(g => g.on), 'each match is on screen', got); ok(got.map(g => g.count).join() === '1 of 4,2 of 4,3 of 4,4 of 4,1 of 4' && got.map(g => g.next.trim().slice(0, 3)).join() === 'one,two,six,end,one', 'one after the other, and round again', got); await p.keyboard.press('Shift+Enter'); await p.keyboard.press('Shift+Enter'); await sleep(400); ok((await seen()).count === '4 of 4' || (await seen()).count === '1 of 4', 'backwards too', await seen())
  await p.keyboard.press('Escape'); await readFile(p, 'longer.js'); await p.keyboard.press('Meta+f'); await p.keyboard.type('middle'); await sleep(400); const a = await seen(); await p.keyboard.press('Enter'); await sleep(400); const b = await seen(); ok(a.on && b.on && a.count === '1 of 2' && b.count === '2 of 2' && /two/.test(b.next), 'also in a shorter long line', { a, b })
})

// The editor, waiting for a slow save, opened late over whatever the person had gone to.
test('g31-late-editor', async (p, ok, h) => {
  await h.explorer(); await openZoomed(p, h, LIMITS); await slowSave(h, 2500); await toEnd(p, ZOOMED); await p.keyboard.type('// mine'); await p.keyboard.press('Meta+s'); await sleep(200); await p.click('#code-editor [data-action="editor-close"]'); await sleep(300); if (await h.dialog()) await p.click(`${ASK} button[type=submit]`); await sleep(200)
  await p.locator('[data-action="edit-code"]:visible').first().click(); await sleep(300); await p.keyboard.press('Escape'); await sleep(3800); ok(!(await h.count('#code-editor')), 'after Escape it stays closed'); ok(h.read(LIMITS).endsWith('// mine'), 'the save arrived')
})

// --- the overlays side by side in the bar above the board ---

const chipOf = (p, id) => p.evaluate(id => { const n = document.querySelector(`.nav-list [data-ex-overlay="${id}"]`); return n && { on: n.getAttribute('aria-pressed') === 'true', text: n.textContent.trim(), fill: getComputedStyle(n).backgroundColor } }, id), sees = p => p.evaluate(() => { const s = document.querySelector('.nav-list')?.getBoundingClientRect(); return [...document.querySelectorAll('.nav-list button')].filter(n => { const r = n.getBoundingClientRect(); return r.top >= s.top - 1 && r.bottom <= s.bottom + 1 }).map(n => n.textContent.trim()) })
const ROW = ['Vulnerabilities', 'Leaked secrets', 'No login check', 'Errors in logs', 'Untested code', 'API requests', 'Endpoints', 'Verified code', 'Agent access']

// Every overlay is in the list itself, also on a board that has none yet, and one press switches it.
test('o1-overlays-in-sight', async (p, ok, h) => {
  for (const id of ['code_vulnerabilities', 'unauthenticated_endpoints', 'test_health', 'api_requests', 'api_endpoints']) await h.cmd(`/overlay on ${id}`); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(500); ok((await sees(p)).filter(t => ROW.some(n => t.startsWith(n))).length === 9, 'on the main board all nine are in sight at 1440 px, with five of them on', await sees(p)); for (const id of ['test_health', 'api_endpoints']) await h.cmd(`/overlay off ${id}`)
  await h.explorer(); const names = await p.evaluate(() => [...document.querySelectorAll('.nav-list [data-ex-overlay]')].map(n => { const c = n.cloneNode(true); c.querySelector('b')?.remove(); return c.textContent.trim() })); ok(names.join() === ROW.join(), 'all nine are listed, in order', names); ok((await sees(p)).length >= 8 && !(await h.count('[data-ex-pop="overlays"]')), 'in sight, without a dropdown', await sees(p))
  const off = await chipOf(p, 'test_health'); ok(off && !off.on, 'one that is not on the board yet is off'); await p.click('[data-ex-overlay="test_health"]'); await h.until(() => document.querySelector('[data-ex-overlay="test_health"]').getAttribute('aria-pressed') === 'true'); const on = await chipOf(p, 'test_health'); ok(/Untested code\s*[1-9]/.test(on.text) && on.fill !== off.fill, 'one press puts it on the board, tinted, with its count', { off, on })
  await p.click('[data-ex-overlay="test_health"]'); await h.until(() => document.querySelector('[data-ex-overlay="test_health"]').getAttribute('aria-pressed') === 'false'); ok((await chipOf(p, 'test_health')).text === 'Untested code', 'another takes it off')
  await p.focus('[data-ex-overlay="api_endpoints"]'); await p.keyboard.press('Enter'); await h.until(() => document.querySelector('[data-ex-overlay="api_endpoints"]').getAttribute('aria-pressed') === 'true'); ok(await p.evaluate(() => document.activeElement.dataset.exOverlay) === 'api_endpoints', 'with the keyboard it keeps its place')
  await p.click('.nav-list [data-ex-suggest]'); await sleep(300); ok(/New overlay with AI/.test((await h.dialog())?.text), 'a new one is asked for at the end of the list'); await p.keyboard.press('Escape')
})

// What the dropdown held besides the overlays is in the ⋯ menu.
test('o2-more-menu', async (p, ok, h) => {
  await h.explorer(); await h.cmd('/overlay on test_health'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await sleep(400); const more = async () => { await p.click('[data-ex-pop="more"]'); await sleep(250) }; await more(); const text = await h.text('.ex-menu'); ok(['Agent memory', 'PRESETS', 'Security', 'SHOW ONLY', 'Untested code', 'View layer components', 'Link a .plo file', 'Set up my view'].every(t => text.toLowerCase().includes(t.toLowerCase())), 'it has all of it', text); ok(!(await h.covered('.ex-menu button')).length, 'on top of the board')
  await p.click('.ex-menu [data-ex-focus="test_health"]'); await h.until(() => document.querySelector('.nav-item.focused')); ok(await p.evaluate(() => PlovaneWhiteboard.board.bases.view.focus.join()) === 'test_health', '"Show only" focuses the overlay and marks its button'); await h.key('Escape'); await more(); await p.click('.ex-menu [data-ex-focus="test_health"]'); await h.until(() => !document.querySelector('.nav-item.focused')); ok(true, 'and shows everything again')
  await h.key('Escape'); await more(); await p.click('.ex-menu [data-ex-setup="security"]'); await sleep(1500); ok((await chipOf(p, 'code_vulnerabilities')).on, 'a preset switches its overlays on in the list', await chipOf(p, 'code_vulnerabilities'))
})

// In a low window the list scrolls, by wheel and by Tab, and the board beside it stays where it is.
test('o3-list-scrolls', async (p, ok, h) => {
  await h.explorer(); await sleep(400); const at = () => p.evaluate(() => ({ top: Math.round(document.querySelector('.nav-list').scrollTop), most: document.querySelector('.nav-list').scrollHeight - document.querySelector('.nav-list').clientHeight, view: JSON.stringify(PlovaneWhiteboard.view) })), a = await at(); ok(a.most > 20 && !(await h.covered('.nav-menus button')).length, 'there is more than fits, and ⋯ is in sight', a)
  const b = await h.box('.nav-list'); await p.mouse.move(b.cx, b.cy); for (let i = 0; i < 6; i++) { await p.mouse.wheel(0, 120); await sleep(40) } await sleep(400); const z = await at(); ok(z.top >= z.most - 1 && z.view === a.view, 'the wheel takes it to its end, the board does not zoom', { a, z })
  await p.click('[data-ex-overlay="agent_access"]'); await h.until(() => document.querySelector('[data-ex-overlay="agent_access"]').getAttribute('aria-pressed') === 'true'); ok((await at()).top > 0, 'switching one leaves the list where it is', await at()); await p.focus('[data-ex-overlay="code_vulnerabilities"]'); await sleep(300); ok((await sees(p)).some(t => /Vulnerabilities/.test(t)), 'one reached with the keyboard comes into sight', await sees(p))
}, [1440, 400])

// --- the agents ---

const FACE = '.agent-bubble[data-agent="nora"]', faceAt = p => p.evaluate(s => { const r = document.querySelector(s).getBoundingClientRect(); return { x: Math.round(r.x + r.width / 2), y: Math.round(r.y + r.height / 2) } }, FACE), apart = (a, b) => Math.round(Math.hypot(a.x - b.x, a.y - b.y))
const bubbles = async (p, h) => { await h.explorer(); for (const n of ['nora', 'otis']) await h.cmd(`/agent add ${n}`); await sleep(900) }
// Clicks on an agent stay with it: two open its permissions and the board keeps its zoom; one leaves no name open behind.
test('q5-bubble-clicks', async (p, ok, h) => {
  await bubbles(p, h); const c = await h.box('#canvas-viewport'); await p.mouse.move(c.cx, c.cy); await p.keyboard.down('Meta'); await p.mouse.wheel(0, -120); await p.keyboard.up('Meta'); await sleep(900); const view = () => p.evaluate(() => JSON.stringify(PlovaneWhiteboard.view)), z = await view(), a = await faceAt(p)
  await p.mouse.dblclick(a.x, a.y); await sleep(700); ok(await h.count('.studio-sheet:not([hidden]) .ss-perm') === 1, 'two clicks open its permissions'); await p.keyboard.press('Escape'); await sleep(300); ok(await view() === z, 'and the board stays as it was', { z, now: await view() })
  await p.mouse.click(a.x, a.y); await p.mouse.move(700, 500); await sleep(500); ok(await p.evaluate(s => !document.querySelector(s).classList.contains('selected') && +getComputedStyle(document.querySelector(`${s} .ab-more`)).opacity === 0, FACE), 'a click on it later closes its name')
})

// --- the one top bar ---

// Everything the bar must hold, left to right.
const TOP_BAR = [['logo', '.brand'], ...['File', 'Edit', 'Tools', 'Window', 'Help'].map(n => [n, `.menu-trigger:text-is("${n}")`]), ['Whiteboard', '.board-tab.main button'], ['File explorer', '.board-tab.explorer button'], ['other boards', '.board-more > .menu-trigger'], ['API diagram', '.ov-toggle'],
  ['Share', '#collab-share'], ['branch', '#git-chip'], ['account', '.sign-in-btn, .pv-account-button'], ['projects', '#projects-btn'], ['grid', '[data-action="mission-control"]'], ['settings', '.square-btn[data-action="settings"]'], ['API key', '.sb-providers-btn'],
  ['undo', '[data-action="undo"]'], ['redo', '[data-action="redo"]'], ['fit', '.board-tools [data-action="fit"]'], ['snapshot', '[data-action="snapshot"]'], ['full screen', '.relax-button']]

/**
 * Input: p (Page)
 * Output: Promise<{x, y, w, h, r, b, name, ok}[]>
 * Processing: Where each control of the top bar is, in the order above; ok is false when it is missing, outside the window or the bar, covered, or its text is cut.
 * Changed by: Claude Code
 * Date: 2026-12-26
 */
async function topBar(p) {
  const out = []
  for (const [name, sel] of TOP_BAR) out.push(await p.locator(`.topbar ${sel.replace(/, /g, ', .topbar ')}`).locator('visible=true').first().evaluate((n, name) => {
    const r = n.getBoundingClientRect(), bar = document.querySelector('.topbar').getBoundingClientRect(), hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)
    return { name, x: r.x, y: r.y, w: r.width, h: r.height, r: r.right, b: r.bottom, ok: r.x >= 0 && r.right <= innerWidth && r.y >= bar.y && r.bottom <= bar.bottom + 1 && n.contains(hit) }
  }, name, { timeout: 400 }).catch(() => ({ name, ok: false })))
  return out
}
const onTop = all => all.filter((a, i) => all.some((b, j) => j > i && a.x < b.r - 1 && b.x < a.r - 1 && a.y < b.b - 1 && b.y < a.b - 1)).map(a => a.name)
const cutText = p => p.evaluate(() => [...document.querySelectorAll('.topbar button, .topbar a')].filter(n => n.getClientRects().length && !n.closest('.menu-pop') && n.scrollWidth > n.clientWidth + 1).map(n => n.innerText))
const rowsOf = p => p.evaluate(() => Number(document.querySelector('.topbar').dataset.rows) || 0)
/**
 * Input: p (Page), h (object: the helpers)
 * Output: Promise<void>
 * Processing: Give the project two agents and two more whiteboards, as in a project in use, and show it again.
 * Changed by: Claude Code
 * Date: 2026-12-26
 */
async function inUse(p, h) {
  await h.cmd('/agent add mira'); await h.cmd('/agent add paul'); await h.cmd('/board new designs/one'); await h.cmd('/board new designs/two'); await h.cmd('/block add service api')
  await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board && document.querySelectorAll('.agent-bubble').length > 1 && document.querySelector('.sb-providers-btn') && !document.querySelector('#git-chip')?.hidden && document.querySelector('#side-nav [data-ex-overlay]')); await sleep(900)
}

test('n1-one-bar', async (p, ok, h) => {
  await inUse(p, h); await p.setViewportSize({ width: 1700, height: 900 }); await sleep(600)
  const all = await topBar(p), bad = all.filter(x => !x.ok).map(x => x.name); ok(!bad.length, 'every control is in the top bar, in sight', bad)
  ok(!bad.length && all.every((x, i) => !i || x.x >= all[i - 1].r - 1), 'in the order asked for', all.map(x => `${x.name} ${Math.round(x.x)}`)); ok(await rowsOf(p) === 1 && !onTop(all).length, 'on one row, none over another', { rows: await rowsOf(p), over: onTop(all) })
  const bars = await p.evaluate(() => { const box = s => { const r = document.querySelector(s)?.getBoundingClientRect(); return r && [Math.round(r.top), Math.round(r.bottom)] }; return { top: box('.topbar'), board: box('#canvas-viewport'), nav: box('#side-nav'), old: document.querySelectorAll('.canvas-toolbar, .ex-bar').length } })
  ok(!bars.old && bars.board?.[0] === bars.top[1] && bars.nav?.[0] === bars.top[1], 'the board and the side nav are right under it and there is no other bar', bars)
  ok(/Fit/.test(await h.text('.board-tools')) && /Snapshot/.test(await h.text('.board-tools')) && /API diagram/.test(await h.text('.ov-toggle')), 'with room, every label shows', await h.text('.topbar'))
  await p.setViewportSize({ width: 1440, height: 900 }); await sleep(600); const slim = await topBar(p), gone = slim.filter(x => !x.ok).map(x => x.name); ok(!gone.length && !onTop(slim).length && await rowsOf(p) === 1, 'at 1440 px it is still one row', { gone, over: onTop(slim), rows: await rowsOf(p) })
  const named = await p.evaluate(() => [...document.querySelectorAll('.board-tools button, .ov-toggle')].filter(n => !n.title || !(n.getAttribute('aria-label') || n.innerText.trim())).map(n => n.outerHTML.slice(0, 80))); ok(!named.length && !/Snapshot/.test(await h.text('.board-tools')), 'the labels gave way to icons, which say their name on hover', named)
  await p.click('.topbar [data-action="fit"] >> nth=-1'); await h.cmd('/block add service kept'); await p.click('.board-tools [data-action="undo"]'); ok(await h.until(() => !Object.values(PlovaneWhiteboard.blocks()).some(b => b.name === 'kept')), 'undo works from it'); await p.click('.board-tools [data-action="redo"]'); ok(await h.until(() => Object.values(PlovaneWhiteboard.blocks()).some(b => b.name === 'kept')), 'and redo')
  await p.click('.board-tools [data-action="snapshot"]'); await sleep(400); ok(/Save a snapshot/.test((await h.dialog())?.text), 'and Snapshot'); await p.keyboard.press('Escape'); await sleep(200)
  await p.click('.ov-toggle'); await sleep(400); const api = await h.box('.ov-structure'), top = await h.box('.topbar'); ok(api && Math.abs(api.y - top.b) < 2, 'the API diagram starts right under the bar', { api, top }); await p.click('.ov-toggle'); await sleep(300)
  await p.click('.relax-button'); await sleep(400); ok(await p.evaluate(() => document.body.classList.contains('relax')), 'and full screen'); await p.keyboard.press('Escape')
}, [1700, 900])

test('n1-widths', async (p, ok, h) => {
  await inUse(p, h)
  for (const [w, most] of [[1920, 1], [1545, 1], [1440, 1], [1366, 1], [1280, 2], [1100, 2], [1024, 2], [900, 2], [768, 3], [620, 3], [375, 3]]) {
    await p.setViewportSize({ width: w, height: 800 }); await sleep(450); const all = await topBar(p), bad = all.filter(x => !x.ok).map(x => x.name), rows = await rowsOf(p)
    ok(!bad.length && !onTop(all).length && rows >= 1 && rows <= most, `all of it is in sight at ${w} px, on ${most} row${most > 1 ? 's' : ''} or fewer`, { bad, over: onTop(all), rows }); const cut = (await cutText(p)); ok(!cut.length || w < 500, `and no name is cut at ${w} px`, cut)
    const fits = await p.evaluate(() => { const t = document.querySelector('.topbar').getBoundingClientRect(), s = document.querySelector('.workspace').getBoundingClientRect(), d = document.querySelector('.prompt-dock').getBoundingClientRect(); return { gap: Math.round(s.top - t.bottom), page: document.documentElement.scrollWidth - innerWidth, tall: document.documentElement.scrollHeight - innerHeight, board: Math.round(d.top - s.top) } }); ok(!fits.gap && fits.page <= 0 && fits.tall <= 0, `the board starts right under it at ${w} px`, fits)
  }
  await p.setViewportSize({ width: 900, height: 800 }); await sleep(400); for (const m of ['File', 'Edit', 'Tools', 'Window', 'Help']) { await p.click(`.menu-trigger:text-is("${m}")`); await sleep(120); const b = await h.box('.menu-wrap.open .menu-pop'), hid = await h.covered('.menu-wrap.open .menu-pop button'); ok(b && b.x >= 0 && b.r <= 900 && !hid.length, `the ${m} menu opens over the rest of the bar`, { b, hid }); await p.keyboard.press('Escape'); await sleep(80) }
})

test('n1-themes', async (p, ok, h) => {
  await inUse(p, h)
  for (const theme of THEMES) for (const w of [1700, 1440, 1100]) { await p.setViewportSize({ width: w, height: 800 }); await dress(p, theme); await sleep(300); const all = await topBar(p), bad = all.filter(x => !x.ok).map(x => x.name), pale = await faint(p, '.topbar'); ok(!bad.length && !pale.length, `in sight and readable at ${w} px in the ${theme} theme`, { bad, pale }) }
})

// The path to the level you are in stood in the second bar; it is in the box on the board now.
test('n1-path-on-board', async (p, ok, h) => {
  await inUse(p, h); const inBox = () => p.evaluate(() => { const c = document.querySelector('#focus-bar #breadcrumbs'); return c && c.getClientRects().length ? c.innerText.replace(/\s+/g, ' ').trim() : '' })
  ok(!(await inBox()) && await h.count('#focus-bar .focus-name') === 1, 'at the top the box only names the board', await inBox()); await h.explorer(); await h.fly('src/core'); await sleep(500)
  ok(/ › src › core$/.test(await inBox()), 'inside a folder it shows the path', await inBox()); ok(!(await h.count('#focus-bar .focus-name')), 'and the name is not there twice', await h.text('#focus-bar')); ok(!(await h.covered('#focus-bar button')).length, 'every step can be pressed', await h.covered('#focus-bar button'))
  await p.click('#focus-bar .crumb:text-is("src")'); await sleep(1200); ok(await h.focus() === 'src', 'pressing a step goes there', await h.focus()); await p.click('#focus-bar .crumb >> nth=0'); await sleep(1200); ok(await h.focus() === null, 'and the first one to the top', await h.focus())
  await h.fly('src/api/v1/routes.py'); await sleep(500); for (const w of [1440, 768, 375]) { await p.setViewportSize({ width: w, height: 800 }); await sleep(500); const b = await h.box('#focus-bar'), c = await h.box('#breadcrumbs'), last = await h.box('#breadcrumbs .crumb.current'), v = await h.box('#canvas-viewport'); ok(b.r <= v.r && b.x >= v.x && c.w >= 60 && last.r <= c.r + 1 && last.x >= c.x - 1, `it stays on the board and shows where you are at ${w} px`, { b, c, last }) }
})

test('n1-boards-list', async (p, ok, h) => {
  await inUse(p, h); const button = '.board-more > .menu-trigger', list = '.board-more .menu-pop', wide = async () => Math.round((await h.box('.top-boards')).w)
  ok(await h.text(button) === '›\n2' || /›\s*2/.test(await h.text(button)), 'it counts the other whiteboards', await h.text(button)); const before = await wide(); await p.click(button); await sleep(400)
  ok(/designs\/one|one/.test(await h.text(list)) && /two/.test(await h.text(list)) && await wide() === before, 'they open in a list, the bar stays as it is', { list: await h.text(list), before, now: await wide() }); ok(!(await h.covered(`${list} button`)).length, 'which nothing covers', await h.covered(`${list} button`))
  await p.keyboard.press('Escape'); await sleep(150); ok(!(await h.count(list)), 'Escape closes it'); await p.click(button); await sleep(300); await p.click(`${list} button:has-text("two")`); ok(await h.until(() => PlovaneWhiteboard.plo === 'designs/two.plo'), 'choosing one opens it'); await sleep(500)
  ok(!(await h.count(list)) && /two/.test(await h.text(button)) && await p.evaluate(() => document.querySelectorAll('.board-tab.active').length === 0), 'the button names the board that is open', await h.text(button)); await p.click('.board-tab.main button'); await h.until(() => PlovaneWhiteboard.plo === 'whiteboard.plo'); await sleep(400); ok(!/two/.test(await h.text(button)), 'and only while it is', await h.text(button))
  await p.click(button); await sleep(300); await h.cmd('/board new designs/three'); await p.keyboard.press('Escape'); await p.click(button); await sleep(700); ok(/three/.test(await h.text(list)), 'a new board is in the list', await h.text(list)); await p.click(`${list} [data-action="board-open"]`); await sleep(500); ok(/Open a whiteboard/.test(await h.text('#modal')), 'and it leads to opening or making one', await h.text('#modal'))
})

test('n1-account', async (p, ok, h) => {
  await inUse(p, h); let email = 'p3rs0nal1ve@example.com'; await h.stub(u => /\/whiteboard\/me$/.test(u), () => ({ data: { mode: 'accounts', user: { id: 'u1', email } } })); const said = () => h.text('.pv-account-button').then(t => t.replace(/\s+/g, ' ').trim())
  const show = async () => { await p.reload(); await h.until(() => document.querySelector('.pv-account-button') && !document.querySelector('#git-chip')?.hidden && document.querySelector('.sb-providers-btn')); await sleep(900) }
  await p.setViewportSize({ width: 1900, height: 800 }); await show(); ok(/p3rs0nal1ve@example\.com/.test(await said()), 'with room the whole address shows', await said()); await p.setViewportSize({ width: 1545, height: 800 }); await sleep(500); const all = await topBar(p), bad = all.filter(x => !x.ok).map(x => x.name)
  ok(/p3rs\.\.\.@example\.com/.test(await said()) && !bad.length && !onTop(all).length && await rowsOf(p) === 1 && !(await cutText(p)).length, 'without, its first four letters and three dots', { said: await said(), bad, over: onTop(all), rows: await rowsOf(p), cut: await cutText(p) })
  await p.click('.pv-account-button'); await sleep(200); ok(/p3rs0nal1ve@example\.com/.test(await h.text('.pv-account-menu')), 'its menu has the whole address', await h.text('.pv-account-menu')); await p.keyboard.press('Escape'); for (const theme of THEMES) { await dress(p, theme); const pale = await faint(p, '.pv-account-button'), light = await p.evaluate(() => { const c = getComputedStyle(document.querySelector('.pv-account-button')).backgroundColor.match(/[\d.]+/g).map(Number); return (c[0] + c[1] + c[2]) / 3 }); ok(!pale.length && (theme === 'dark') === (light < 100), `it can be read and suits the ${theme} theme`, { pale, light }) } await dress(p, 'light'); email = 'abcd@example.com'; await show(); ok(/abcd@example\.com/.test(await said()) && !/\.\.\./.test(await said()), 'a name of four letters is not shortened', await said())
  email = 'p3rs0nal1ve@example.com'; await show(); for (const w of [1024, 768, 375]) { await p.setViewportSize({ width: w, height: 800 }); await sleep(500); const all = await topBar(p), bad = all.filter(x => !x.ok).map(x => x.name); ok(!bad.length && !onTop(all).length, `and the bar holds it at ${w} px`, { bad, over: onTop(all) }) }
})

test('n1-file-open', async (p, ok, h) => {
  await inUse(p, h); await p.setViewportSize({ width: 1500, height: 850 }); await h.explorer(); await h.fly('src/core'); await sleep(400); const grey = () => p.evaluate(() => { const t = document.querySelector('.board-tools'); return { off: t.inert, dim: Number(getComputedStyle(t).opacity) } })
  ok(!(await grey()).off, 'on the board its buttons work', await grey()); await p.evaluate(() => PlovaneWorkbench.open('src/core/store.py')); await sleep(700); const g = await grey(); ok(g.off && g.dim < .7, 'with a file open for editing they are grey', g)
  const o = await h.box('.workbench'), t = await h.box('.topbar'), strip = await h.box('.wb-tabs'); ok(Math.abs(strip.y - t.b) < 2 && Math.abs(o.y - strip.b) < 2, 'the file tabs are right under the bar', { t, strip, o }); const hid = await h.covered('.topbar button:not(.menu-pop button, .board-tools button), .wb-tab'); ok(!hid.length, 'nothing covers either', hid)
  await p.click('.board-tab.explorer button'); await sleep(700); ok(!(await grey()).off && !(await p.evaluate(() => PlovaneWorkbench.shown)) && await h.focus() === 'src/core', 'the tab of the board goes back to where you were', { ...(await grey()), at: await h.focus() })
  const s2 = await h.box('.wb-tabs'), f = await h.box('#focus-bar'); ok(f.y >= s2.b, 'the box with the path is under the file tabs', { s2, f }); ok(!(await h.covered('#side-nav button, #focus-bar button, .wb-tab')).length, 'none covers another', await h.covered('#side-nav button, #focus-bar button, .wb-tab'))
  await p.evaluate(() => PlovaneWorkbench.open('src/core/store.py')); await sleep(400); await p.click('.board-tab.main button'); await h.until(() => PlovaneWhiteboard.plo === 'whiteboard.plo'); await sleep(400); ok(!(await p.evaluate(() => PlovaneWorkbench.shown)) && !(await grey()).off, 'and so does another board’s tab', await grey())
  await p.evaluate(() => PlovaneCodeView.open('src/core/store.py', 'code')); await sleep(700); const cover = await p.evaluate(() => { const a = document.querySelector('.code-panel')?.getBoundingClientRect(), v = document.querySelector('#canvas-viewport').getBoundingClientRect(); return a && a.width > v.width * .9 }); ok(!cover || (await grey()).off, 'also while a file is read over the whole board', { cover, ...(await grey()) })
})

// A shared board adds the people on it and "View only" to the bar. Agents never do: they are in the side nav.
test('n1-crowded', async (p, ok, h) => {
  await inUse(p, h); await p.evaluate(() => { const at = n => `<span class="collab-avatar${n > 3 ? ' collab-extra' : ''}" data-i="${n}" style="--c:#397BD1">P${n}</span>`; document.querySelector('#collab-avatars').innerHTML = [0, 1, 2, 3, 4].map(at).join('') + '<span class="collab-more collab-more-wide">+1</span><span class="collab-more">+4</span>'; document.querySelector('#collab-readonly').hidden = false }); await sleep(500)
  const look = async () => { const all = await topBar(p), extra = await p.evaluate(() => { const r = s => document.querySelector(s).getBoundingClientRect(); return [r('#collab-avatars'), r('#collab-readonly')].every(b => b.width > 20 && b.left >= 0 && b.right <= innerWidth) }); return { bad: all.filter(x => !x.ok).map(x => x.name), over: onTop(all), extra, rows: await rowsOf(p) } }
  for (const w of [1920, 1545, 1440, 1024, 768]) { await p.setViewportSize({ width: w, height: 800 }); await sleep(450); const l = await look(); ok(!l.bad.length && !l.over.length && l.extra, `with people and "View only" in it, all of it is in sight at ${w} px`, l) }
  await p.setViewportSize({ width: 1920, height: 800 }); for (const n of ['ada', 'bob', 'cleo', 'dan', 'eve', 'fay', 'gus', 'hal']) await h.cmd(`/agent add ${n}`); await sleep(800); for (const w of [1920, 1440, 1024]) { await p.setViewportSize({ width: w, height: 800 }); await sleep(450); const l = await look(); ok(!l.bad.length && !l.over.length && !(await h.count('.topbar .agent-strip, .topbar .agent-face')), `and ten agents take no room in it at ${w} px`, l) }
})

// The project's name left the bar: the branch says it.
test('n1-project-name', async (p, ok, h) => {
  await inUse(p, h); const name = path.basename(h.root), said = await p.getAttribute('#git-chip', 'title'); ok(said.includes(name) && /main/.test(said), 'the branch says which project it is', { said, name }); ok(!(await h.count('.topbar .project-name')), 'and the bar does not say it beside it', await h.text('.topbar'))
})

// --- the overlays in a side nav ---

const NAV = '#side-nav', ITEM = `${NAV} [data-ex-overlay]`, boxes = (p, sels) => p.evaluate(sels => Object.fromEntries(Object.entries(sels).map(([k, s]) => { const n = [...document.querySelectorAll(s)].find(n => n.getClientRects().length); if (!n) return [k, null]; const r = n.getBoundingClientRect(); return [k, { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), r: Math.round(r.right), b: Math.round(r.bottom) }] })), sels)
const PARTS = { nav: NAV, list: `${NAV} .nav-list`, agents: '.agent-row', overview: '#minimap', blocks: '.tray-toggle', zoom: '.zoom-controls', board: '#canvas-viewport', dock: '.prompt-dock', prompt: '.prompt-box', chat: '.dock-chat', bar: '.topbar', side: '#sidebar:not(.collapsed)', open: '#nav-reopen' }
const parts = p => boxes(p, PARTS), REACH = '#side-nav button, #nav-reopen, .nav-foot button, .tray-toggle, .zoom-controls button'
/**
 * Input: p (Page), to (number: where to let the border go), from (number | null: where to take it)
 * Output: Promise<void>
 * Processing: Drag the side nav's right border with the mouse.
 * Changed by: Claude Code
 * Date: 2026-12-26
 */
async function dragNav(p, to) {
  const b = await p.locator('#nav-resize').boundingBox(); await p.mouse.move(b.x + b.width / 2, b.y + 200); await p.mouse.down(); await p.mouse.move((b.x + to) / 2, b.y + 210, { steps: 4 }); await p.mouse.move(to, b.y + 220, { steps: 4 }); await p.mouse.up(); await sleep(500)
}
const near = (a, b, by = 6) => Math.abs(a - b) <= by

// One line per overlay, in the old order, beside the board; no bar and no circles.
test('n2-list', async (p, ok, h) => {
  await h.explorer(); await sleep(400); const q = await parts(p); ok(q.nav && q.nav.x === 0 && near(q.nav.w, 240, 1) && near(q.nav.y, q.bar.b, 1) && near(q.nav.b, 900, 1), 'the nav is at the left edge, 240 px wide, from the top bar down', q.nav); ok(q.board.x === q.nav.r && q.dock.x === q.nav.r && q.board.y === q.bar.b, 'the board and the prompt panel start at its right edge, the board right under the top bar', { board: q.board, dock: q.dock })
  const rows = await p.evaluate(s => [...document.querySelectorAll(`${s} .nav-list button`)].map(n => { const r = n.getBoundingClientRect(), c = n.cloneNode(true); c.querySelector('b')?.remove(); return { t: c.textContent.trim(), x: r.x, y: r.y, b: r.bottom } }), NAV); ok(rows.map(r => r.t).join() === [...ROW, '✦ New overlay with AI'].join(), 'every overlay is listed, in order, a new one last', rows.map(r => r.t)); ok(rows.every((r, i) => !i || r.y >= rows[i - 1].b - 1 && r.x === rows[0].x), 'each on a line of its own', rows)
  ok(!(await h.count('.ex-bar, .ex-dot')) && await p.evaluate(s => [...document.querySelectorAll(`${s} .nav-list *`)].every(n => parseFloat(getComputedStyle(n).borderRadius) < 40 && !['::before', '::after'].some(e => !['none', 'normal'].includes(getComputedStyle(n, e).content))), NAV), 'there is no overlay bar and there are no circles')
  await p.click('[data-ex-overlay="test_health"]'); ok(await h.until(() => document.querySelector('[data-ex-overlay="test_health"]').getAttribute('aria-pressed') === 'true'), 'one press switches an overlay on'); await p.click('[data-ex-pop="more"]'); await sleep(300); const m = await h.box('.ex-menu'); ok(m && m.x >= 0 && m.r <= 1440 && m.b <= 900 && !(await h.covered('.ex-menu button')).length && m.y < 200, 'the ⋯ menu opens next to the title', { m, covered: await h.covered('.ex-menu button') })
})

// The name is the colour: readable everywhere, weaker while the overlay is off.
test('n2-colours', async (p, ok, h) => {
  await h.explorer(); await h.cmd('/overlay on test_health'); await h.cmd('/overlay on code_vulnerabilities'); await p.evaluate(() => PlovaneWhiteboard.refresh()); await p.mouse.move(700, 400); await sleep(500)
  const look = () => p.evaluate(s => { const nums = c => { const m = c.match(/[\d.]+/g).map(Number); return /^color\(srgb/.test(c) ? [m[0] * 255, m[1] * 255, m[2] * 255, m[3] ?? 1] : [m[0], m[1], m[2], m[3] ?? 1] }, lum = c => { const [r, g, b] = c.map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4 }); return .2126 * r + .7152 * g + .0722 * b }
    const ground = n => { const over = []; for (let e = n; e; e = e.parentElement) { const c = nums(getComputedStyle(e).backgroundColor); over.push(c); if (c[3] === 1) break } return over.reverse().reduce((under, c) => under ? c.slice(0, 3).map((v, i) => v * c[3] + under[i] * (1 - c[3])) : c.slice(0, 3), null) }
    return [...document.querySelectorAll(s)].map(n => { const c = nums(getComputedStyle(n).color).slice(0, 3), g = ground(n), a = lum(c), b = lum(g), max = Math.max(...c), min = Math.min(...c); return { id: n.dataset.exOverlay, on: n.getAttribute('aria-pressed') === 'true', contrast: (Math.max(a, b) + .05) / (Math.min(a, b) + .05), vivid: max - min, red: c[0] > c[2] + 12, blue: c[2] > c[0] + 12, own: nums(getComputedStyle(n).backgroundColor)[3] > 0, n: n.querySelector('b')?.textContent || '' } }) }, ITEM)
  for (const theme of THEMES) { await dress(p, theme); await sleep(200); const all = await look(), on = all.filter(x => x.on), off = all.filter(x => !x.on), find = id => all.find(x => x.id === id)
    ok(all.length === 9 && all.every(x => x.contrast >= 4.5), `every name can be read in the ${theme} theme`, all.filter(x => x.contrast < 4.5)); ok(on.length === 2 && on.every(x => x.own) && Number(find('test_health').n) > 0, `those that are on have a tinted line, and a count of what they found (${theme})`, on); ok(off.every(x => !x.own && !x.n), `those that are off have neither (${theme})`, off.filter(x => x.own || x.n))
    ok(find('leaked_secrets').red && find('api_requests').blue && find('test_health').blue && find('code_vulnerabilities').red, `the names have their colours (${theme})`, all)
    ok(find('leaked_secrets').vivid < find('code_vulnerabilities').vivid * .75 && find('api_requests').vivid < find('test_health').vivid * .75 && Math.max(...off.map(x => x.contrast)) < Math.min(...on.map(x => x.contrast)), `off is less saturated and closer to the ground than on (${theme})`, all) }
})

// The border: up to half the window, closed when it is dragged nearly shut, and back at the width it had.
test('n2-drag', async (p, ok, h) => {
  await h.explorer(); await dragNav(p, 330); let q = await parts(p); ok(near(q.nav.w, 330) && q.board.x === q.nav.r && q.dock.x === q.nav.r && q.board.r === 1440 && q.dock.r === 1440, 'the border follows the mouse, the board and the prompt panel follow the border', q)
  await dragNav(p, 1200); q = await parts(p); ok(q.nav.w === 720 && q.board.w === 720, 'it stops at half the window', q); await dragNav(p, 400); await dragNav(p, 160); q = await parts(p); ok(near(q.nav.w, 160), 'it can be narrow', q.nav); await dragNav(p, 300)
  await dragNav(p, 40); q = await parts(p); ok(!q.nav && q.board.x === 0 && q.dock.x === 0 && q.board.w === 1440, 'dragged nearly shut it closes, and the board has the whole width', q); ok(q.open && q.open.x === 0 && q.open.w < 30 && !(await h.covered('#nav-reopen')).length && await h.text('#nav-reopen') === '▸', 'a small ▸ stays at the left edge', q.open)
  await p.click('#nav-reopen'); await sleep(500); q = await parts(p); ok(near(q.nav?.w, 300) && !q.open, 'it opens it again as wide as before', q); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board && document.querySelector('#side-nav [data-ex-overlay]')); await sleep(600); q = await parts(p); ok(near(q.nav?.w, 300), 'the width is kept after a reload', q.nav)
  await dragNav(p, 20); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board); await sleep(900); q = await parts(p); ok(!q.nav && q.open, 'and so is closed', q); await p.click('#nav-reopen'); await sleep(400); q = await parts(p); ok(near(q.nav?.w, 300), 'with its width', q.nav)
  await p.setViewportSize({ width: 1440, height: 900 }); await dragNav(p, 700); await p.setViewportSize({ width: 1000, height: 900 }); await sleep(500); q = await parts(p); ok(q.nav.w === 500, 'in a narrower window it is at most half again', q.nav); await p.setViewportSize({ width: 1440, height: 900 }); await sleep(500); q = await parts(p); ok(near(q.nav.w, 700), 'and as wide as it was in the wide one', q.nav)
})

// A release the page never saw, or a window that loses focus, ends the drag; the keyboard moves the border too.
test('n2-border-keys', async (p, ok, h) => {
  await h.explorer(); const b = await p.locator('#nav-resize').boundingBox(), y = b.y + 200, take = async () => { const e = await p.locator('#nav-resize').boundingBox(); await p.mouse.move(e.x + e.width / 2, y); await p.mouse.down(); await p.mouse.move(e.x + 60, y, { steps: 4 }) }
  await take(); let w = (await parts(p)).nav.w; await h.lostRelease(700, 400); await sleep(150); ok((await parts(p)).nav.w === w && w > 280, 'a missed release ends it', [w, (await parts(p)).nav.w]); await p.mouse.up()
  await take(); w = (await parts(p)).nav.w; await p.evaluate(() => window.dispatchEvent(new Event('blur'))); await p.mouse.move(900, y); await sleep(150); ok((await parts(p)).nav.w === w, 'so does the window losing focus', [w, (await parts(p)).nav.w]); await p.mouse.up()
  await p.focus('#nav-resize'); for (let i = 0; i < 3; i++) await p.keyboard.press('ArrowLeft'); await sleep(300); const l = (await parts(p)).nav.w; ok(l < w - 30, 'the left arrow makes it narrower', [w, l]); await p.keyboard.press('ArrowRight'); await sleep(200); ok((await parts(p)).nav.w > l, 'the right one wider'); const said = await p.evaluate(() => { const n = document.querySelector('#nav-resize'); return { role: n.getAttribute('role'), now: +n.getAttribute('aria-valuenow'), max: +n.getAttribute('aria-valuemax'), w: document.querySelector('#side-nav').offsetWidth } }); ok(said.role === 'separator' && said.now === said.w && said.max === 720, 'and a screen reader hears the width', said)
  await p.keyboard.press('Enter'); await sleep(400); ok(!(await parts(p)).nav && await p.evaluate(() => document.activeElement.id) === 'nav-reopen', 'Enter closes it and goes to ▸', await p.evaluate(() => document.activeElement.id)); await p.keyboard.press('Enter'); await sleep(400); ok((await parts(p)).nav && await p.evaluate(() => document.querySelector('#side-nav').contains(document.activeElement)), 'and Enter there opens it again')
})

// What is right of it gets narrower with it, wherever the chat is.
test('n2-width', async (p, ok, h) => {
  await h.explorer(); await p.evaluate(() => { for (const [k, v] of [['plovane-dock-mode', 'full'], ['plovane-chat-open', 'true']]) localStorage.setItem(k, /^(true|false)$/.test(v) ? v : JSON.stringify(v)) }); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board && document.querySelector('.dock-chat')); await sleep(900)
  for (const w of [1710, 1440, 1024, 768]) { await p.setViewportSize({ width: w, height: 900 }); await sleep(500); const q = await parts(p), n = q.nav.r; ok(q.board.x === n && q.board.r === w && q.dock.x === n && q.dock.r === w && q.chat.x > n && q.chat.r < w && q.prompt.x > n && q.prompt.r < w, `at ${w} px the board, the chat and the prompt box take the rest of the width`, q) }
  await p.setViewportSize({ width: 1440, height: 900 }); await sleep(300); const wide = await parts(p); await dragNav(p, 600); const slim = await parts(p); ok(slim.chat.w < wide.chat.w && slim.prompt.w < wide.prompt.w && slim.board.w === 840, 'a wider nav makes the board, the chat and the prompt box narrower', { wide, slim })
  await p.evaluate(() => { if (!document.querySelector('#cli-panel').classList.contains('open')) document.querySelector('[data-action="toggle-cli"]').click() }); await sleep(700); const c = await boxes(p, { cli: '#cli-panel' }); ok(c.cli.x >= 600 && c.cli.r <= 1440 && c.cli.w > 300, 'the command line too', c); await p.evaluate(() => document.querySelector('[data-action="toggle-cli"]').click()); await dragNav(p, 240)
  for (const place of ['left', 'right']) { await p.evaluate(place => localStorage.setItem('plovane-chat-place', JSON.stringify(place)), place); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board && document.querySelector('.dock-chat.side')); await sleep(900); const q = await parts(p); ok(place === 'left' ? q.chat.x === q.nav.r && q.board.x === q.chat.r : q.board.x === q.nav.r && q.chat.x === q.board.r && q.chat.r === 1440, `with the chat on the ${place} all three stand side by side`, q); await dragNav(p, 720); const r = await parts(p); ok(r.board.w > 200 && r.chat.w >= 200 && r.chat.r <= 1440, `also when the nav takes half the window (${place})`, r); await dragNav(p, 240) }
})

// Under the list: the agents, the overview, "+ Blocks" and the zoom buttons, and they still work from there.
test('n2-foot', async (p, ok, h) => {
  await bubbles(p, h); let q = await parts(p); const inside = x => x && x.x >= q.nav.x && x.r <= q.nav.r && x.b <= 900; ok([q.agents, q.overview, q.blocks, q.zoom].every(inside), 'all four are in the nav', q); ok(q.list.b <= q.agents.y && q.agents.b <= q.overview.y && q.overview.b <= q.blocks.y && q.overview.b <= q.zoom.y && near(q.blocks.y + q.blocks.h / 2, q.zoom.y + q.zoom.h / 2, 4) && q.blocks.r <= q.zoom.x, 'in the order asked for', q); ok(!(await h.covered(REACH)).length, 'each can be reached', await h.covered(REACH))
  const v = () => p.evaluate(() => JSON.stringify(PlovaneWhiteboard.view)), z = await v(); await p.click('.zoom-controls [data-action="zoom-in"]'); await sleep(700); const a = await v(); ok(a !== z, 'the zoom buttons zoom', [z, a]), m = await h.box('#minimap .mini-inner'); await p.mouse.click(m.x + 20, m.cy); await sleep(400); ok(await v() !== a, 'the overview moves the board')
  await dragNav(p, 420); const off = await p.evaluate(() => { const m = document.querySelector('.mini-inner').getBoundingClientRect(), all = [...document.querySelectorAll('.mini-rect')].map(n => n.getBoundingClientRect()); return Math.round(Math.min(...all.map(r => r.left)) - m.left - (m.right - Math.max(...all.map(r => r.right)))) }); ok(Math.abs(off) < 12, 'and is drawn for the width the nav gets', off); await dragNav(p, 240); q = await parts(p)
  await p.click('.zoom-controls [data-action="zoom-out"]'); await p.click('.board-tools [data-action="fit"]'); await sleep(700); await p.click('.tray-toggle'); await sleep(300); const t = await h.box('.tray-items'); ok(t && t.x >= q.nav.r && t.b <= q.board.b && !(await h.covered('.tray-item')).length, '+ Blocks opens its list on the board', { t, covered: await h.covered('.tray-item') }); await p.click('.tray-item[data-kind="note"]'); await sleep(300); ok(/New note/i.test((await h.dialog())?.text), 'and adds a block', await h.dialog()); await p.keyboard.press('Escape')
})

// Up to three faces; more than three are three faces and a +, which lists the rest.
test('n2-agents', async (p, ok, h) => {
  await bubbles(p, h); const faces = () => h.count('.agent-row > .agent-bubble'), plus = '.agent-row .agents-more'; ok(await faces() === 2 && !(await h.count(plus)), 'two agents are two faces', await faces()); await h.cmd('/agent add pia'); await sleep(500); ok(await faces() === 3 && !(await h.count(plus)), 'three are three', await faces()); await h.cmd('/agent add quin'); await sleep(500); ok(await faces() === 3 && await h.count(plus) === 1 && await h.text(plus) === '+', 'with four there are three and a +', { faces: await faces(), plus: await h.text(plus) })
  const shape = await p.evaluate(() => [...document.querySelectorAll('.agent-row > .agent-bubble .ab-avatar, .agent-row .agents-more')].map(n => { const r = n.getBoundingClientRect(); return { x: r.x, y: Math.round(r.y + r.height / 2), w: Math.round(r.width), h: Math.round(r.height), round: getComputedStyle(n).borderRadius === '50%' } })); ok(shape.every((s, i) => s.round && s.w === s.h && Math.abs(s.y - shape[0].y) <= 1 && (!i || s.x > shape[i - 1].x)), 'circles in one row, the + after them', shape)
  await p.click(plus); await sleep(300); let rest = await h.box('.agent-rest'); ok(/quin/.test(await h.text('.agent-rest')) && !/nora|otis|pia/.test(await h.text('.agent-rest')), 'the + lists the one that is left', await h.text('.agent-rest')); ok(rest.x >= 0 && rest.y >= 0 && !(await h.covered('.agent-rest button')).length, 'in sight', { rest, covered: await h.covered('.agent-rest button') }); await p.keyboard.press('Escape'); await sleep(200); ok(!(await h.box('.agent-rest')), 'Escape closes it')
  for (const n of ['rosa', 'sam', 'tess', 'uma', 'vic', 'wes']) await h.cmd(`/agent add ${n}`); await sleep(500); ok(await faces() === 3 && await h.count(plus) === 1, 'ten are still three and a +'); await p.click(plus); await sleep(300); ok(await h.count('.agent-rest .agent-bubble') === 7, 'seven in its list', await h.count('.agent-rest .agent-bubble')); await p.click('.agent-rest .agent-bubble[data-agent="wes"] [data-ab="permissions"]'); await sleep(600); ok(/wes/.test(await h.text('.studio-sheet')), 'with their permissions'); await p.keyboard.press('Escape'); await sleep(300); await p.mouse.click(900, 300); await sleep(200); ok(!(await h.box('.agent-rest')), 'a click elsewhere closes it')
  await p.setViewportSize({ width: 1440, height: 560 }); await sleep(500); await p.click(plus); await sleep(300); rest = await h.box('.agent-rest'); ok(rest.y >= 0 && rest.b <= 560, 'in a low window it scrolls instead of leaving it', rest)
})

// From the nav an agent does what it did on the board: its name, its permissions, its arrow, the prompt panel.
test('n2-agent-does', async (p, ok, h) => {
  await bubbles(p, h); for (const n of ['pia', 'quin']) await h.cmd(`/agent add ${n}`); await sleep(400); const at = await faceAt(p); await p.mouse.move(at.x, at.y); await sleep(400); ok(/nora/.test(await h.text(`${FACE} .ab-more`)) && !(await h.covered(`${FACE} .ab-more button`)).length, 'pointing at a face opens its name and buttons', await h.covered(`${FACE} .ab-more button`)); const plus = await h.box(`${FACE} .ab-plus`); await p.mouse.move((at.x + plus.cx) / 2, (at.y + plus.cy) / 2, { steps: 5 }); await p.mouse.move(plus.cx, plus.cy, { steps: 8 }); await sleep(200); ok(+await p.evaluate(s => getComputedStyle(document.querySelector(`${s} .ab-more`)).opacity, FACE) === 1, 'they stay while the mouse goes to them'); await p.mouse.click(plus.cx, plus.cy); await sleep(600); ok(await h.count('.studio-sheet:not([hidden]) .ss-perm') === 1, 'the + opens its permissions'); await p.keyboard.press('Escape'); await sleep(300)
  const give = async (sel, before) => { await before?.(); const a = await h.box(`${sel} .ab-arrow`), to = await spotOn(p, 'src/core'); await p.mouse.move(a.cx, a.cy); await p.mouse.down(); await p.mouse.move((a.cx + to.x) / 2, to.y, { steps: 5 }); await p.mouse.move(to.x, to.y, { steps: 5 }); const line = await p.evaluate(() => { const n = document.querySelector('.agent-link.show > path'), r = n?.getBoundingClientRect(); return r && { x: r.x, r: r.right } }); await p.mouse.up(); await sleep(300); return { line, a, to, asked: await h.text('.grant-pop') } }
  const g = await give(FACE, async () => { await p.mouse.move(at.x, at.y); await sleep(300) }); ok(g.line && g.line.x <= g.a.r && g.line.r >= g.to.x - 12 && /nora/.test(g.asked) && /src\/core/.test(g.asked), 'its arrow reaches from the nav to a folder and asks what it may do', g); ok(!(await h.covered('.grant-pop button')).length, 'in sight'); await p.click('.grant-pop [data-mode="read"]'); await sleep(900); ok(await p.evaluate(() => PlovaneWhiteboard.board.board.agents.nora.grants.some(x => /^src\/core\/?$/.test(x.path) && x.mode === 'read')), 'and gives it')
  const q = await give('.agent-rest .agent-bubble[data-agent="quin"]', async () => { await p.click('.agent-row .agents-more'); await sleep(300) }); ok(/quin/.test(q.asked), 'one from the + list does too', q); await p.keyboard.press('Escape'); await p.click('.grant-pop .gp-cancel').catch(() => {})
  const b = await faceAt(p); await p.mouse.move(b.x, b.y); await p.mouse.down(); await p.mouse.move(700, 300, { steps: 6 }); const held = await h.box('.agent-ghost'); ok(held && apart({ x: held.cx, y: held.cy }, { x: 700, y: 300 }) < 8, 'a dragged face follows the mouse', held); await p.mouse.up(); await sleep(300); ok(!(await h.count('.agent-ghost')) && apart(await faceAt(p), b) < 3, 'let go on the board nothing happens', [b, await faceAt(p)]); const box = await h.box('.prompt-box'); await p.mouse.move(b.x, b.y); await p.mouse.down(); await p.mouse.move(box.cx, box.cy, { steps: 6 }); await p.mouse.up(); await sleep(500); ok(await p.evaluate(() => /nora/i.test(document.querySelector('.prompt-dock').innerText)), 'let go on the prompt panel it is the one you write to'); ok(apart(await faceAt(p), b) < 3 && !(await h.count('.agent-ghost')), 'and its face is where it was', [b, await faceAt(p)])
})

// With the nav closed what was under it is along the bottom of the board.
test('n2-closed-foot', async (p, ok, h) => {
  await bubbles(p, h); for (const n of ['pia', 'quin']) await h.cmd(`/agent add ${n}`); await dragNav(p, 30)
  for (const [w, ht] of [[1440, 900], [1024, 700], [768, 800], [375, 700]]) { await p.setViewportSize({ width: w, height: ht }); await sleep(600); const q = await parts(p), have = [['agents', q.agents], ['blocks', q.blocks], ['zoom', q.zoom], ...(w > 850 ? [['overview', q.overview]] : [])].map(([name, x]) => ({ name, ...x })); ok(!q.nav && have.every(x => x.w && x.x >= 0 && x.r <= w && x.b <= q.board.b && x.y > q.board.y + q.board.h * .6), `they are at the bottom of the board at ${w}x${ht}`, q); ok(!onTop(have).length && !(await h.covered(REACH)).length, `none over another, each in reach at ${w}x${ht}`, { over: onTop(have), covered: await h.covered(REACH) }) }
  await p.click('.agent-row .agents-more'); await sleep(300); ok(await h.count('.agent-rest .agent-bubble') === 1 && !(await h.covered('.agent-rest button')).length, 'the + list opens over everything there on a phone', await h.covered('.agent-rest button')); await p.keyboard.press('Escape')
  await p.setViewportSize({ width: 1440, height: 900 }); await sleep(500); await p.click('.tray-toggle'); await sleep(300); ok(await h.count('.tray-item') > 3 && !(await h.covered('.tray-item, .tray-toggle, .agent-row button')).length, '+ Blocks opens above them', await h.covered('.tray-item, .tray-toggle, .agent-row button')); await p.click('.tray-toggle'); await p.click('.zoom-controls [data-action="zoom-in"]'); await sleep(500); const low = await p.evaluate(() => { PlovaneWhiteboard.fit?.(); return true }); await p.click('.board-tools [data-action="fit"]'); await sleep(900); const q = await parts(p), cards = await p.evaluate(() => Math.max(...[...document.querySelectorAll('#blocks > *')].map(n => n.getBoundingClientRect().bottom))); ok(cards <= q.agents.y + 2, 'a fitted level ends above them', { cards, agents: q.agents, low })
})

// Narrow, low and wide windows in every theme: the whole nav is in the window and everything in it can be used.
test('n2-sizes', async (p, ok, h) => {
  await inUse(p, h); await h.explorer()
  for (const [w, ht] of [[1920, 1080], [1710, 924], [1440, 560], [1024, 700], [768, 900]]) for (const theme of w === 1710 || w === 1440 ? THEMES : ['light']) {
    await p.setViewportSize({ width: w, height: ht }); await dress(p, theme); await sleep(500); const q = await parts(p), under = ['agents', 'blocks', 'zoom', ...(ht > 560 ? ['overview'] : [])].map(name => ({ name, ...q[name] })); ok(near(q.nav.w, Math.min(240, w / 2), 1) && under.every(x => x.w && x.x >= 0 && x.r <= q.nav.r && x.b <= ht && x.y >= q.list.b - 1) && !onTop(under).length && q.list.h >= 100, `all of it is in the window at ${w}x${ht} (${theme})`, q)
    ok(!(await h.covered(REACH)).length, `and in reach at ${w}x${ht} (${theme})`, await h.covered(REACH)); const pale = await faint(p, `${NAV} button`); ok(!pale.length, `and readable at ${w}x${ht} (${theme})`, pale) }
  await p.setViewportSize({ width: 1440, height: 560 }); await sleep(400); const l = await p.evaluate(() => { const n = document.querySelector('.nav-list'); n.scrollTop = 9999; const a = n.querySelector('[data-ex-suggest]').getBoundingClientRect(), b = n.getBoundingClientRect(); return { a: a.bottom, b: b.bottom } }); ok(l.a <= l.b + 1, 'in a low window the list scrolls to its end', l)
  await p.setViewportSize({ width: 1440, height: 900 }); for (const w of [140, 180, 420, 720]) { await dragNav(p, w); const q = await parts(p), under = ['agents', 'overview', 'blocks', 'zoom'].map(name => ({ name, ...q[name] })); ok(under.every(x => x.w && x.x >= 0 && x.r <= q.nav.r && x.b <= 900) && !onTop(under).length && !(await h.covered(REACH)).length, `with the nav ${w} px wide everything under it fits`, { q, over: onTop(under), covered: await h.covered(REACH) }) }
})
test('n2-phone', async (p, ok, h) => {
  await h.explorer(); let q = await parts(p); ok(!q.nav && q.open && q.board.w === 375, 'a phone starts with it closed', q); await p.click('#nav-reopen'); await sleep(500); q = await parts(p); ok(q.nav.w === 187 && q.board.x === 187, 'open, it takes at most half', q); ok(!(await h.covered(REACH)).length, 'and everything in it can be used', await h.covered(REACH))
}, [375, 800])

// The old side bar opens left of it.
test('n2-old-side-bar', async (p, ok, h) => {
  await h.explorer(); await h.side('files'); let q = await parts(p); ok(q.side.x === 0 && q.nav.x === q.side.r && q.board.x === q.nav.r && q.dock.x === q.nav.r && near(q.side.b, 900, 1), 'the side bar, the nav, then the board and the prompt panel', q); const e = await p.locator('#side-resize').boundingBox(); await p.mouse.move(e.x + 4, 300); await p.mouse.down(); await p.mouse.move(e.x + 64, 300, { steps: 4 }); await p.mouse.up(); await sleep(400); const s = await parts(p); ok(near(s.side.w, q.side.w + 60, 8) && s.nav.x === s.side.r && s.nav.w === q.nav.w && s.board.x === s.nav.r, 'its edge still moves, and the nav with it', s)
  await dragNav(p, s.side.w + 340); q = await parts(p); ok(near(q.nav.w, 340) && q.nav.x === q.side.r, 'and the nav’s border too', q); await dragNav(p, s.side.w + 30); q = await parts(p); ok(!q.nav && q.open?.x === q.side.r && q.board.x === q.side.r, 'closed, ▸ is beside the side bar', q); await p.click('#nav-reopen'); await sleep(400); await p.setViewportSize({ width: 768, height: 800 }); await sleep(500); ok(!(await h.covered('#side-nav button, #sidebar button')).length, 'both can be used in a narrow window', await h.covered('#side-nav button, #sidebar button'))
})

// A file open over the board leaves the nav where it is; what acts on the board waits. Full screen is only the board.
test('n2-file-open', async (p, ok, h) => {
  await bubbles(p, h); const was = await parts(p); await p.evaluate(() => PlovaneWorkbench.open('src/core/store.py')); await sleep(900); const q = await parts(p), wb = await boxes(p, { tabs: '.wb-tabs', code: '.wb-shell, .wb-editor, .wb-scroll' }); ok(q.nav.w === was.nav.w && wb.tabs.x === q.nav.r && wb.code.x >= q.nav.r, 'the file opens beside the nav', { q, wb }); ok(await p.evaluate(() => ['.tray-toggle', '.zoom-controls', '#minimap'].every(s => document.querySelector(s).closest('[inert]')) && !document.querySelector('.agent-row').closest('[inert]') && !document.querySelector('[data-ex-overlay]').closest('[inert]')), 'the board’s own buttons wait, the overlays and agents do not')
  await p.evaluate(() => PlovaneWorkbench.show(false)); await sleep(500); ok(await p.evaluate(() => !document.querySelector('.tray-toggle').closest('[inert]')), 'back on the board they work again'); await p.evaluate(() => document.querySelector('.relax-button').click()); await sleep(900); const r = await parts(p); ok(!(await h.count('#side-nav, #nav-reopen, .agent-row, .tray-toggle')) && r.board.x === 0 && r.board.w === await p.evaluate(() => innerWidth), 'full screen shows only the board', r); await p.keyboard.press('Escape'); await sleep(900); ok((await parts(p)).nav, 'and the nav is back after it')
})

// Pointing at an agent's face opens a card: its status, what it is doing, and what it may read or edit.
const cardOf = (p, name) => p.evaluate(name => { const n = document.querySelector(`.agent-bubble[data-agent="${name}"] .ab-more`), c = getComputedStyle(n), r = n.getBoundingClientRect(), bar = document.querySelector('.topbar').getBoundingClientRect(); return { open: c.visibility === 'visible' && +c.opacity === 1, text: n.innerText.replace(/\s+/g, ' ').trim(), inside: r.left >= 0 && r.right <= innerWidth && r.top >= bar.bottom && r.bottom <= innerHeight } }, name)
const pointAt = async (p, name) => { const at = await p.evaluate(n => { const r = document.querySelector(`.agent-bubble[data-agent="${n}"] .ab-avatar`).getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 } }, name); await p.mouse.move(at.x, at.y, { steps: 3 }); await sleep(400) }
const grant = (h, name, path, mode) => h.cmd(`/agent grant ${name} ${path} --mode ${mode}`, { confirm: true })
test('n3-agent-card', async (p, ok, h) => {
  const live = {}; await h.stub(u => /agents\/presence$/.test(u), () => ({ data: { presence: live, active_seconds: 90 } }))
  await bubbles(p, h); await grant(h, 'nora', '.', 'read'); await grant(h, 'nora', 'src/core', 'read-write'); await grant(h, 'nora', 'src/web', 'none'); await sleep(400)
  await pointAt(p, 'nora'); let c = await cardOf(p, 'nora'); ok(c.open && c.inside, 'pointing at a face opens its card', c); ok(/Not connected/.test(c.text), 'with its status', c.text); ok(/Whole project Can read.*src\/core\/? Can edit.*src\/web\/? Blocked/.test(c.text), 'and what it may read, edit and not touch', c.text)
  live.nora = { online: true, busy: true, ago: 0, doing: 'asking: fix the login' }; await p.evaluate(() => document.dispatchEvent(new CustomEvent('plovane:event', { detail: { kind: 'agent' } }))); ok(await h.until(() => /Working now/.test(document.querySelector('.agent-bubble[data-agent="nora"] .ab-more').innerText)), 'it says so when the agent starts to work'); c = await cardOf(p, 'nora'); ok(c.open && /fix the login/.test(c.text), 'and on what, while the card is open', c)
  await pointAt(p, 'otis'); c = await cardOf(p, 'otis'); ok(c.open && /No access to any file yet/.test(c.text) && !(await cardOf(p, 'nora')).open, 'one without access says that, and only its card is open', c)
  live.nora = { online: false, busy: false, ago: 600, doing: 'reading the board' }; await p.focus('.agent-bubble[data-agent="nora"] .ab-avatar'); await sleep(300); await p.keyboard.press('Tab'); await p.evaluate(() => document.dispatchEvent(new CustomEvent('plovane:event', { detail: { kind: 'agent' } }))); ok(await h.until(() => /Offline.*10 min ago/s.test(document.querySelector('.agent-bubble[data-agent="nora"] .ab-more').innerText)), 'later it says when it was last seen', (await cardOf(p, 'nora')).text); ok(await p.evaluate(() => document.activeElement.dataset.ab === 'permissions' && !!document.activeElement.closest('[data-agent="nora"]')) && (await cardOf(p, 'nora')).open, 'and the keyboard stays on its button')
  await p.evaluate(() => document.activeElement.blur()); await h.cmd('/agent add plovane'); await grant(h, 'plovane', '.', 'read-write'); await sleep(500); await pointAt(p, 'plovane'); c = await cardOf(p, 'plovane'); ok(c.open && /The whiteboard Can edit.*Whole project Can read/.test(c.text) && !/Whole project Can edit/.test(c.text), 'Atlas draws the board and never changes files', c.text)
})
// Many places, low, narrow and closed: the whole card is in the window and its buttons can be pressed.
test('n3-agent-card-sizes', async (p, ok, h) => {
  await bubbles(p, h); for (const n of ['pia', 'quin']) await h.cmd(`/agent add ${n}`); for (const [path, mode] of [['.', 'read'], ['src/core', 'read-write'], ['src/web', 'none'], ['src/api', 'read'], ['docs', 'read-write'], ['tests', 'read'], ['src/core/store.py', 'none']]) await grant(h, 'pia', path, mode); await grant(h, 'quin', 'src/core', 'read-write'); await sleep(500)
  await pointAt(p, 'pia'); let c = await cardOf(p, 'pia'); ok(/and 2 more places/.test(c.text), 'a long list is cut, with how many are left', c.text)
  for (const [w, ht] of [[1710, 924], [1440, 560], [768, 900], [375, 800]]) for (const theme of w === 1710 ? THEMES : ['light']) { await p.setViewportSize({ width: w, height: ht }); await dress(p, theme); await sleep(500); await pointAt(p, 'pia'); c = await cardOf(p, 'pia'); const cut = await h.covered('.agent-bubble[data-agent="pia"] .ab-more button'); ok(c.open && c.inside && !cut.length, `in sight at ${w}x${ht} (${theme})`, { c, cut }); const pale = await faint(p, '.agent-bubble[data-agent="pia"] .ab-more'); ok(none(pale), `and readable at ${w}x${ht} (${theme})`, pale) }
  await p.setViewportSize({ width: 1440, height: 900 }); await sleep(400); await p.click('.agent-row .agents-more'); await sleep(300); ok(/quin.*Not connected.*src\/core\/?\s+Can edit/s.test(await h.text('.agent-rest')) && !(await h.covered('.agent-rest button')).length, 'the + list says the same of the others', await h.text('.agent-rest'))
})

// Zoomed all the way in, a file's code is text: the mouse selects and copies it, and what is around it still moves the board.
const codeLine = (p, n) => p.evaluate(n => { const row = document.querySelector('#blocks > .nest-code').children[n - 1], w = document.createTreeWalker(row, NodeFilter.SHOW_TEXT), r = document.createRange(); let first = null, last = null, t; while ((t = w.nextNode())) if (!t.parentElement.closest('i, .en')) { first ||= t; last = t } r.setStart(first, 0); r.setEnd(last, last.length); const b = r.getBoundingClientRect(); return { l: b.left, r: b.right, y: b.top + b.height / 2, text: r.toString() } }, n)
const marked = p => p.evaluate(() => getSelection().toString()), viewAt = p => p.evaluate(() => { const v = PlovaneWhiteboard.view; return [v.x, v.y, v.scale].map(n => Math.round(n * 1000) / 1000).join() })
const PICK_CODE = 'import sqlite3\n\n\npath = "orders.db"\nif path:\n    db = sqlite3.connect(path)\n    rows = db.execute("SELECT 1").fetchall()\n', FUNCTION_CODE = 'import sqlite3\n\n\ndef load(path):\n    db = sqlite3.connect(path)\n    return db.execute("SELECT 1").fetchall()\n'
const copyOf = p => p.evaluate(() => { const d = new DataTransfer(), e = new ClipboardEvent('copy', { clipboardData: d, bubbles: true, cancelable: true }); getSelection().anchorNode.parentElement.dispatchEvent(e); return d.getData('text/plain') })
test('n4-select-code', async (p, ok, h) => {
  h.write('src/core/pick.py', PICK_CODE); await h.explorer(); await h.cmd('/project import'); await h.fly('src/core/pick.py'); await sleep(1400); ok(await h.until(() => document.querySelector('#blocks > .nest-code:not(.loading)')), 'the code is shown')
  let a = await codeLine(p, 1), b = await codeLine(p, 7); const at = await p.evaluate(([x, y]) => getComputedStyle(document.elementFromPoint(x, y)).cursor, [a.l + 20, a.y]); ok(at === 'text', 'the mouse is a text cursor over it', at)
  const was = await viewAt(p); await p.mouse.move(a.l + 1, a.y); await p.mouse.down(); await p.mouse.move(b.r - 40, b.y - 10, { steps: 6 }); await p.mouse.move(b.r + 4, b.y, { steps: 4 }); await p.mouse.up(); await sleep(200)
  ok(await viewAt(p) === was, 'dragging over it does not move the board', { was, now: await viewAt(p) }); const got = await marked(p); ok(/^import sqlite3/.test(got) && /fetchall\(\)$/.test(got.trim()) && !/^\s*\d+$/m.test(got), 'it selects the lines, without their numbers', got)
  const copied = await copyOf(p); ok(copied.trim() === PICK_CODE.trim(), 'and copies them as they are in the file', { copied })
  await p.evaluate(() => PlovaneWhiteboard.refresh()); await h.cmd('/block add note hello'); await sleep(700); ok(await marked(p) === got, 'a change on the board leaves them selected', await marked(p))
  a = await codeLine(p, 6); await p.mouse.dblclick(a.l + (a.r - a.l) * .4, a.y); await sleep(400); ok(await marked(p) === 'sqlite3' && await viewAt(p) === was, 'two clicks select a word and nothing zooms', { picked: await marked(p), now: await viewAt(p) })
  const box = await h.box('#blocks > .nest-code'); await p.mouse.move(box.cx, box.b - 6); await p.mouse.down(); await p.mouse.move(box.cx - 200, 890, { steps: 8 }); await sleep(400); await p.mouse.up(); ok(await p.evaluate(() => { const v = document.querySelector('#canvas-viewport'); return !v.scrollTop && !v.scrollLeft && !document.documentElement.scrollTop }) && await viewAt(p) === was, 'dragging past its end moves nothing')
})
// Read line by line, with the English beside it: only the code is selected.
test('n4-select-by-line', async (p, ok, h) => {
  h.write('src/core/pick.py', FUNCTION_CODE); await h.explorer(); await h.cmd('/project import'); await h.fly('src/core/pick.py'); await sleep(1200); await p.evaluate(() => [...document.querySelectorAll('#focus-bar button')].find(n => /Line by line/.test(n.innerText)).click()); ok(await h.until(() => document.querySelectorAll('#blocks > .nest-code.with-english .en').length > 3), 'the English is beside the code'); await sleep(600)
  const a = await codeLine(p, 1), b = await codeLine(p, 6); await p.mouse.move(a.l + 1, a.y); await p.mouse.down(); await p.mouse.move(b.l + 30, b.y, { steps: 6 }); await p.mouse.move(b.r - 1, b.y, { steps: 6 }); await p.mouse.up(); await sleep(200); const copied = await copyOf(p); ok(copied.trim() === FUNCTION_CODE.trim(), 'copying gives the code alone', { copied })
})
test('n4-code-still-moves', async (p, ok, h) => {
  h.write('src/core/long.py', Array.from({ length: 300 }, (_, i) => `value_${i} = ${i}`).join('\n') + '\n'); await h.explorer(); await h.cmd('/project import'); await h.fly('src/core/long.py'); await sleep(1400); const mid = await codeLine(p, 8), drag = async (x, y) => { const was = await viewAt(p); await p.mouse.move(x, y); await p.mouse.down(); await p.mouse.move(x, y - 120, { steps: 6 }); await p.mouse.up(); await sleep(300); return await viewAt(p) !== was }
  let was = await viewAt(p); await p.mouse.move(mid.l + 20, mid.y); await p.mouse.wheel(0, 300); await sleep(300); ok(await viewAt(p) !== was, 'the wheel scrolls it'); const head = await p.evaluate(() => { const c = document.querySelector('#blocks > .nest-code').getBoundingClientRect(), v = document.querySelector('#canvas-viewport').getBoundingClientRect(); return { x: (Math.max(v.left, 0) + c.left) / 2, y: v.top + v.height / 2, gap: c.left - v.left } }); ok(head.gap < 6 || await drag(head.x, head.y), 'dragging beside it moves the board', head)
  await p.keyboard.down('Space'); ok(await drag(mid.l + 20, mid.y + 200), 'and with Space held dragging on it does too'); await p.keyboard.up('Space'); ok(!(await marked(p)), 'which selects nothing', await marked(p))
  was = await viewAt(p); const y = mid.y + 100; await p.mouse.move(mid.l + 2, y); await p.mouse.down(); await p.mouse.move(mid.l + 60, y + 60, { steps: 4 }); await p.mouse.wheel(0, 400); await sleep(300); await p.mouse.move(mid.l + 62, y + 80, { steps: 3 }); await p.mouse.up(); ok((await marked(p)).split('\n').length > 12, 'the wheel makes a selection longer than the screen', (await marked(p)).split('\n').length)
  await p.evaluate(() => getSelection().removeAllRanges()); await h.explorer(); await h.fly('src/core'); await sleep(900); ok(await p.evaluate(() => [...document.querySelectorAll('#blocks .nest-code, #blocks .nest-card')].every(n => getComputedStyle(n).cursor !== 'text')), 'cards on the board keep the hand')
})

// The chat is in the bottom panel while that is tall enough for it, and beside the board while it is not.
const chatAt = p => p.evaluate(() => { const r = s => { const n = document.querySelector(s), b = n?.getBoundingClientRect(); return b && b.width && b.height ? { x: Math.round(b.left), y: Math.round(b.top), r: Math.round(b.right), b: Math.round(b.bottom), w: Math.round(b.width), h: Math.round(b.height) } : null }, chat = document.querySelector('.dock-chat'), box = r('.dock-chat'); return { in: !box || chat.classList.contains('collapsed') || getComputedStyle(chat).visibility === 'hidden' ? 'none' : document.querySelector('.prompt-dock').contains(chat) ? 'panel' : chat.dataset.place, chat: box, dock: r('.prompt-dock'), box: r('.prompt-box'), board: r('#canvas-viewport'), slim: document.body.classList.contains('dock-slim'), log: Math.round(document.querySelector('.dc-log').scrollTop) } })
const LINES = Array.from({ length: 40 }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', text: `Message number ${i}`, at: 1 + i }))
const withChat = async (p, h, kept) => { await h.explorer(); await p.evaluate(kept => { for (const [k, v] of Object.entries(kept)) localStorage.setItem(k, JSON.stringify(v)) }, { 'plovane-chat-whiteboard': LINES, 'plovane-chat-open': true, 'plovane-dock-mode': 'full', ...kept }); await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board && document.querySelectorAll('#blocks .nest-card').length); await sleep(1000) }
// Drag the panel's top edge through these distances in one go: how far the edge was from the mouse at each step.
const pullPanel = async (p, h, ...stops) => { const b = await h.box('#bottom-resize'), off = [], seen = []; let at = 0; await p.mouse.move(b.cx, b.cy); await p.mouse.down(); const from = (await chatAt(p)).dock.y; for (const to of stops) { for (let i = 1; i <= 8; i++) { const y = at + (to - at) * i / 8; await p.mouse.move(b.cx, b.cy + y); await sleep(40); off.push(Math.round((await chatAt(p)).dock.y - from - y)) } at = to; seen.push(await chatAt(p)) } await p.mouse.up(); await sleep(450); return { off, seen, follows: off.every(o => Math.abs(o) <= 3) } }
test('n5-chat-moves', async (p, ok, h) => {
  await withChat(p, h, { 'plovane-chat-place': 'right' }); const was = await chatAt(p); ok(was.in === 'right' && was.board.r === was.chat.x, 'in a low panel the chat is beside the board', was)
  await p.evaluate(() => { document.querySelector('.dc-log').scrollTop = 60 }); await sleep(100); const up = await pullPanel(p, h, -260), big = await chatAt(p); if (process.env.SHOTS) await p.screenshot({ path: `${process.env.SHOTS}/n5up.png` })
  ok(big.in === 'panel' && big.chat.b <= big.box.y + 1 && big.chat.h > 200, 'pulled up, the panel has the chat above the prompt box', big); ok(big.board.r === 1710 && big.board.w > was.board.w, 'and the board has its room back', big.board); ok(big.box.h <= was.box.h, 'the chat takes the room of the prompt box, which does not grow', [was.box.h, big.box.h]); ok(up.follows, 'the edge stays under the mouse on the way', up.off); ok(Math.abs(big.log - 60) < 3, 'the chat is scrolled as it was', big.log)
  await p.reload(); await h.until(() => window.PlovaneWhiteboard?.board); await sleep(1000); const kept = await chatAt(p); ok(kept.in === 'panel' && Math.abs(kept.dock.h - big.dock.h) <= 2, 'also after a reload', kept)
  const down = await pullPanel(p, h, 260), low = await chatAt(p); ok(low.in === 'right' && low.dock.h <= 190 && low.board.r === low.chat.x, 'pulled down, the chat goes beside the board', low); ok(down.follows, 'and the edge stays under the mouse', down.off)
  const both = await pullPanel(p, h, -300, 20, -200); ok(both.seen.map(s => s.in).join() === 'panel,right,panel' && both.follows, 'one drag moves it there and back', { in: both.seen.map(s => s.in), off: both.off })
  const mine = await h.box('.dc-resize'); await p.mouse.move(mine.cx, mine.cy); await p.mouse.down(); await p.mouse.move(mine.cx, mine.cy + 250, { steps: 8 }); await p.mouse.up(); await sleep(400); ok((await chatAt(p)).in === 'right', "the chat's own edge does the same", await chatAt(p))
}, [1710, 924])
test('n5-chat-bar', async (p, ok, h) => {
  await withChat(p, h, { 'plovane-dock-mode': 'auto', 'plovane-chat-place': 'bottom', 'plovane-chat-height': 240 }); let q = await chatAt(p); ok(q.slim && q.in === 'right', 'the one-line bar has no room for the chat: it is beside the board', q)
  const view = await viewAt(p); await p.click('#prompt-input'); await sleep(900); q = await chatAt(p); ok(!q.slim && q.in === 'panel' && q.board.r === 1710, 'open, the panel has it', q); ok(await viewAt(p) === view, 'and the board stays as it was', [view, await viewAt(p)])
  const card = await h.box('#blocks .nest-card > header'), at = () => h.box('#blocks .nest-card > header'); await p.mouse.move(card.cx, card.cy); await p.mouse.down(); await sleep(500); q = await chatAt(p); const held = await at(); ok(q.slim && q.in !== 'right' && Math.abs(held.cx - card.cx) < 2, 'a press on the board does not move the board under the mouse', { q, card, held })
  await p.mouse.up(); await sleep(120); ok(Math.abs((await at()).cx - card.cx) < 2, 'nor for the time of a second click'); await h.until(() => document.querySelector('.dock-chat').dataset.place === 'right'); await sleep(600); q = await chatAt(p); ok(q.in === 'right' && q.board.r === q.chat.x && await viewAt(p) === view, 'then the chat is beside the board, which still did not move', { q, view, now: await viewAt(p) })
  await p.keyboard.press('Escape'); await sleep(300); await p.click('#prompt-input'); await sleep(400); ok((await chatAt(p)).in === 'panel', 'back in the prompt it is in the panel again'); await p.keyboard.press('Escape'); await sleep(300); q = await chatAt(p); ok(q.slim && q.in === 'right', 'Escape does the same', q)
  await p.click('.dc-toggle'); await sleep(500); q = await chatAt(p); ok(q.in === 'none' && q.board.r === 1710 && q.slim, '⌃ hides it', q); await p.click('.dc-toggle'); await sleep(500); q = await chatAt(p); ok(q.in === 'right' && q.slim, 'and shows it there again', q)
}, [1710, 924])
test('n5-chat-room', async (p, ok, h) => {
  await withChat(p, h, { 'plovane-chat-place': 'bottom', 'plovane-chat-height': 240 }); const at = async (w, t) => { await p.setViewportSize({ width: w, height: t }); await sleep(600); return chatAt(p) }
  let q = await at(1440, 900); ok(q.in === 'panel', 'a large window has it in the panel', q); q = await at(1440, 480); ok(q.in === 'right' && q.box.b <= 480 && q.board.h > 100, 'a low one beside the board', q); const drag = await pullPanel(p, h, 30); ok(drag.follows && (await chatAt(p)).in === 'right', 'where the panel still can be resized', drag.off); q = await at(1440, 900); ok(q.in === 'panel' && q.chat.h > 200, 'back in the large one it is in the panel as before', q)
  for (const [w, t] of [[768, 900], [375, 812]]) { q = await at(w, t); ok(q.in === 'panel' && q.chat.r <= w && !(await h.box('.dc-place')) && !(await h.box('.dc-grip')), `a window ${w} px wide has no room beside the board, and offers none`, q) }
  q = await at(1440, 900); await p.click('[data-dc="place"]'); await sleep(500); q = await chatAt(p); ok(q.in === 'right' && q.dock.h < 270 && /Bottom/.test(await p.innerText('.dc-place')), 'Side moves it beside the board', q); await p.click('[data-dc="place"]'); await sleep(500); q = await chatAt(p); ok(q.in === 'panel' && q.chat.h > 200 && /Side/.test(await p.innerText('.dc-place')), 'Bottom gives it its room back', q)
  const grip = async (x, y) => { const g = await h.box('.dc-grip'); await p.mouse.move(g.cx, g.cy); await p.mouse.down(); await p.mouse.move(x, y, { steps: 6 }); await p.mouse.up(); await sleep(600); return chatAt(p) }; q = await grip(400, 300); ok(q.in === 'left' && q.chat.r === q.board.x, 'the grip puts it at the left', q); q = await grip(800, 860); ok(q.in === 'panel', 'and in the panel', q); await pullPanel(p, h, 300); q = await chatAt(p); ok(q.in === 'left', 'the panel pulled low sends it to the side it had last', q)
  await p.click('[data-dc="place"]'); await sleep(400); await p.click('.prompt-close'); await sleep(800); q = await chatAt(p); ok(q.in === 'left' && q.board.b >= 890, 'with the panel closed it stays in sight beside the board', q); await p.click('#prompt-reopen'); await sleep(700); ok((await chatAt(p)).in === 'panel', 'and goes back in with it', await chatAt(p)); await dragNav(p, 900); await sleep(400); q = await chatAt(p); ok(q.in === 'panel', 'with a wide nav there is no room beside the board either', q)
}, [1440, 900])

if (require.main === module) main().then(code => process.exit(code), e => { console.error(e); process.exit(1) })
