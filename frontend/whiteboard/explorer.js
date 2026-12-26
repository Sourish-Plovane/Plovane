/*
Input: The whiteboard API (window.PlovaneWhiteboard) and the board reply's overlay state
Output: The list of overlays in the side nav (side-nav.js), the start card on an empty whiteboard (Plovane's AI), and the
  numbered arrows drawn by arrow overlays (API requests and the custom ones Plovane's AI defines)
Processing: Switches overlays with /overlay on|off, asks Plovane's AI for new ones with /overlay suggest, offers
  Plovane's AI on an empty whiteboard, and draws arrow overlays over the board: one arrow per pair of blocks with the
  number of requests on it, split into numbered arrows (one per API request) once you zoom in far enough or click it.
  Outside AI tools get no whiteboard controls: only Plovane changes the whiteboard.
Changed by: Claude Code
Date: 2026-12-26
*/

(() => {
  const wb = window.PlovaneWhiteboard
  if (!wb) return
  const $ = (s, root = document) => root.querySelector(s)
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  const FILES = wb.FILE_EXPLORER || 'whiteboards/files.plo'
  const MAIN = wb.MAIN_BOARD || 'whiteboard.plo'
  const COLORS = { red: '#d93025', orange: '#e37400', blue: '#1a73e8', green: '#188038', purple: '#9334e6', gray: '#5f6368' }
  const STATUS_COLOR = { pass: '#188038', fail: '#d93025', unknown: null }
  const FAN_OUT_PX = 230
  // The overlays people reach for first, in this order, with the short names overlays.js gives them. Anything else
  // (custom ones an AI defined included) follows.
  const SHORT = window.PlovaneOverlays?.NAMES || {}
  const FIRST = Object.keys(SHORT), SECURITY = ['code_vulnerabilities', 'leaked_secrets', 'unauthenticated_endpoints']
  const nameOf = id => window.PlovaneOverlays?.nameOf(id) || overlayState()?.defs?.[id]?.label || id

  const st = { expanded: new Set(), drawing: false, drawQueued: false, suggesting: false, pop: null }
  const overlayState = () => wb.board?.overlays
  const boardBlocks = () => wb.board?.board?.blocks || {}
  const colorOf = spec => COLORS[spec?.style?.color] || (/^#[0-9a-f]{6}$/i.test(spec?.style?.color || '') ? spec.style.color : COLORS.blue)

  async function command(text) {
    const reply = await wb.request('command', { method: 'POST', body: JSON.stringify({ command: text }) })
    await wb.refresh()
    return reply
  }

  // The colour of a built-in check that is not on this board yet; the board's own .plo gives it once it is.
  const NOT_YET = { code_vulnerabilities: 'red', leaked_secrets: 'red', log_errors: 'red', unauthenticated_endpoints: 'orange' }

  // --------------------------------------------------------------- Overlays in the side nav -----

  const area = $('.canvas-area'), viewport = $('#canvas-viewport'), nav = $('#side-nav')
  if (!area || !viewport || !nav) return
  const list = $('.nav-list', nav), menus = $('.nav-menus', nav), drawn = new Map()

  /**
   * Input: id (string), r (object)
   * Output: number
   * Processing: How many places an overlay found: arrows drawn, or blocks it marks directly.
   * Changed by: Claude Code
   * Date: 2026-12-10
   */
  function found(spec, r) {
    if (!r) return 0
    if (Array.isArray(r.arrows)) return r.arrows.length
    let n = 0
    for (const entry of Object.values(r)) {
      if (!entry?.own) continue
      if (spec?.channel === 'fill') { if (entry.status && entry.status !== 'tested') n++ }
      else n += Math.max(entry.items?.length || 0, entry.count || 0) ? 1 : 0
    }
    return n
  }

  /**
   * Input: none
   * Output: void
   * Processing: Keep the open menu of the nav inside the window: it hangs from its button, and moves left as far as it has to in a narrow window.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function fitMenu() {
    const menu = $('.ex-menu', menus)
    if (!menu) return
    menu.style.left = ''; menu.style.maxWidth = `${innerWidth - 16}px`
    const M = menu.getBoundingClientRect(), over = Math.min(M.right - (innerWidth - 8), M.left - 8)
    if (over > 0) menu.style.left = `${-Math.round(over)}px`
  }
  window.addEventListener('resize', fitMenu)

  /**
   * Input: node (Element: a part of the nav), html (string)
   * Output: void
   * Processing: Fill a part of the nav only when it changed, so a click is never lost. What had the keyboard gets it back, and the list stays scrolled where it was.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function fill(node, html) {
    if (drawn.get(node) === html) return
    drawn.set(node, html)
    const at = node.contains(document.activeElement) ? document.activeElement.dataset : null, top = node.scrollTop
    const key = at && ['exOverlay', 'exFocus', 'exPop'].find(k => at[k]), value = key && at[key]
    node.innerHTML = html
    node.scrollTop = top
    if (key) [...node.querySelectorAll('button')].find(b => b.dataset[key] === value)?.focus({ preventScroll: true })
  }

  // The grounds an overlay's name is read on (side-nav.css): the nav, and its darkest or lightest line under the mouse.
  const PAPER = { light: ['#fffdf8', '#f7f2e7'], dark: ['#22252d', '#2a2d36'] }
  const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16))
  const luminance = c => c.map(v => v / 255).map(v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4).reduce((n, v, i) => n + v * [.2126, .7152, .0722][i], 0)
  const contrast = (a, b) => { const [x, y] = [luminance(a), luminance(b)]; return (Math.max(x, y) + .05) / (Math.min(x, y) + .05) }
  const inked = new Map()

  /**
   * Input: hex (string: an overlay's colour)
   * Output: string (CSS custom properties: --on and --off, and --on-dark and --off-dark for the dark theme)
   * Processing: The colours of an overlay's name. On: its colour, as dark (on a dark ground as light) as it must be to be read on its tinted line. Off: with less than half the saturation, and as close to the ground as can still be read.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function inks(hex) {
    if (inked.has(hex)) return inked.get(hex)
    const c = rgb(hex), [r, g, b] = c.map(v => v / 255), top = Math.max(r, g, b), low = Math.min(r, g, b), span = top - low, light = (top + low) / 2
    const hue = !span ? 0 : top === r ? ((g - b) / span + 6) % 6 : top === g ? (b - r) / span + 2 : (r - g) / span + 4
    const full = span ? span / (1 - Math.abs(2 * light - 1)) : 0
    const paint = (s, l) => { const k = n => (n + hue * 2) % 12, a = s * Math.min(l, 1 - l); return [0, 8, 4].map(n => Math.round(255 * (l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1))))) }
    // From one lightness step by step away from the ground, until it can be read.
    const readable = (s, from, step, ground, least) => { let l = from; while (l > 0 && l < 1 && contrast(paint(s, l), ground) < least) l += step; return `rgb(${paint(s, Math.min(1, Math.max(0, l))).join(' ')})` }
    const tinted = (ground, by) => rgb(ground).map((v, i) => v * (1 - by) + c[i] * by)
    const css = `--on:${readable(full, light, -.01, tinted(PAPER.light[0], .15), 6.4)};--off:${readable(full * .45, .99, -.01, rgb(PAPER.light[1]), 4.6)};`
      + `--on-dark:${readable(full, light, .01, tinted(PAPER.dark[0], .24), 6.4)};--off-dark:${readable(full * .34, .01, .01, rgb(PAPER.dark[1]), 4.6)}`
    inked.set(hex, css)
    return css
  }

  /**
   * Input: s (object, the overlay state), view (object: what the board shows now)
   * Output: string
   * Processing: Every overlay as a line of its own that switches it on or off: the built-in checks first, the security ones as a group of
   *   their own, also those not on this board yet (pressing one adds it), then the board's own. Its name has its colour (inks). One that is on is tinted and
   *   says how many places it found. "New overlay with AI" comes last.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function lines(s, view) {
    const own = Object.keys(s.defs).filter(id => s.defs[id].source !== 'group' && !SHORT[id])
    const line = id => {
      const spec = s.defs[id], on = s.active.includes(id), n = on ? found(spec, s.results?.[id]) : 0, focused = on && view.focus?.includes(id), broken = s.unavailable?.[id]
      const tip = [spec?.description || nameOf(id), focused ? 'Only what this overlay is about is shown (⋯ menu)' : '', broken ? `Can't run: ${broken}` : ''].filter(Boolean).join('\n'), color = spec ? colorOf(spec) : COLORS[NOT_YET[id] || 'blue']
      return `<button class="nav-item${on ? ' on' : ''}${focused ? ' focused' : ''}${broken ? ' broken' : ''}" data-ex-overlay="${esc(id)}" aria-pressed="${on}" title="${esc(tip)}" style="--c:${color};${inks(color)}"><span>${esc(nameOf(id))}</span>${n ? `<b>${n}</b>` : ''}</button>`
    }
    const safe = FIRST.filter(id => SECURITY.includes(id)), rest = [...FIRST.filter(id => !SECURITY.includes(id)), ...own]
    return `<div class="nav-group" role="group" aria-label="Cyber security">${safe.map(line).join('')}</div>${rest.map(line).join('')}`
      + `<button class="nav-item new" data-ex-suggest ${st.suggesting ? 'disabled' : ''} title="Have the AI look at this project and design an overlay for it">${st.suggesting ? 'Designing…' : '✦ New overlay with AI'}</button>`
  }

  /**
   * Input: none
   * Output: none
   * Processing: Draw the side nav's list: every overlay under the other, and beside the title the base you look at and a ⋯ menu (agent memory, presets,
   *             showing only what one overlay is about, View layer components, set up my view, link a .plo file). On File explorer always, on other whiteboards once they have blocks;
   *             until then the list says so.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function renderNav() {
    const s = overlayState(), onFiles = wb.plo === FILES
    placeFocusBar($('.wb-tabs')?.offsetHeight || 0) // the open files' tabs, just under the top bar
    if (!s || !(onFiles || Object.values(boardBlocks()).some(b => b.kind !== 'agent'))) {
      st.pop = null
      fill(list, s ? '<p class="nav-none">This whiteboard is empty. Its overlays show here once it has blocks.</p>' : '')
      return fill(menus, '')
    }
    const B = wb.board?.bases, view = B?.view || {}, base = B?.bases?.[view.base]
    const setup = view.setup ? B?.setups?.[view.setup] : null
    const baseButton = onFiles || !B ? '' : `<span class="ex-pop"><button class="nav-btn" data-ex-pop="base" aria-expanded="${st.pop === 'base'}" aria-label="Base: ${esc(base?.label || 'none')}" title="What the board shows: ${esc(base?.label || 'its base')}${setup ? ` (preset: ${esc(setup.label)})` : ''}">▦ ▾</button>${st.pop === 'base' ? baseMenu(B) : ''}</span>`
    const moreButton = `<span class="ex-pop"><button class="nav-btn" data-ex-pop="more" aria-expanded="${st.pop === 'more'}" aria-label="More about this view" title="Agent memory, presets and more">⋯</button>${st.pop === 'more' ? moreMenu(s, view) : ''}</span>`
    fill(list, lines(s, view))
    fill(menus, baseButton + moreButton)
    fitMenu()
  }

  /**
   * Input: B (object, the board reply's bases)
   * Output: string
   * Processing: The base menu: every base with what it shows (the setups are in the ⋯ menu, as presets).
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  function baseMenu(B) {
    const bases = Object.entries(B.bases || {}).map(([id, b]) => `<button role="menuitemradio" aria-checked="${B.view?.base === id}" data-ex-base="${esc(id)}" title="${esc(b.description || '')}"><b>${B.view?.base === id ? '● ' : ''}${esc(b.label)}</b><small>${esc(b.description || '')}</small></button>`).join('')
    const setups = Object.entries(B.setups || {}).map(([id, x]) => `<button role="menuitemradio" aria-checked="${B.view?.setup === id}" data-ex-setup="${esc(id)}" title="${esc(x.description || '')}"><b>${B.view?.setup === id ? '● ' : ''}${esc(x.label)}</b><small>${esc(x.description || '')}</small></button>`).join('')
    return `<span class="ex-menu wide" role="menu"><em>Bases</em>${bases}<button class="ex-ask" data-ex-ask>✦ Let Atlas set up my view…</button></span>`
  }

  /**
   * Input: s (object, the overlay state), view (object: what the board shows now)
   * Output: string
   * Processing: The ⋯ menu: Agent memory first (which agents know which parts of the project), then the presets (the setups), what to
   *             show alone (one row for each overlay that is on), and the rest.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function moreMenu(s, view) {
    const B = wb.board?.bases || {}
    const presets = Object.entries(B.setups || {}).map(([id, x]) => `<button role="menuitemradio" aria-checked="${view.setup === id}" data-ex-setup="${esc(id)}" title="${esc(x.description || '')}"><b>${view.setup === id ? '● ' : ''}${esc(x.label)}</b><small>${esc(x.description || '')}</small></button>`).join('')
    const alone = s.active.filter(id => s.defs[id] && s.defs[id].source !== 'group').map(id => {
      const focused = !!view.focus?.includes(id)
      return `<button role="menuitemcheckbox" aria-checked="${focused}" data-ex-focus="${esc(id)}" title="${focused ? 'Show everything again' : 'Fade what this overlay is not about'}">${focused ? '◉' : '◎'} ${esc(nameOf(id))}</button>`
    }).join('')
    return `<span class="ex-menu wide" role="menu"><button role="menuitem" class="ex-preset-memory" data-ex-memory><b>◫ Agent memory</b><small>Which agents know which parts of the project</small></button>`
      + `${presets ? `<em>Presets</em>${presets}` : ''}${alone ? `<em>Show only</em>${alone}` : ''}<em>This view</em>`
      + `<button role="menuitem" data-ex-components>▤ View layer components</button><button role="menuitem" data-ex-link>⛓ Link a .plo file…</button><button role="menuitem" class="ex-ask" data-ex-ask>✦ Set up my view with Atlas…</button></span>`
  }

  /**
   * Input: top (number)
   * Output: void
   * Processing: Keep the "Up / where you are" bar just under the top bar, or under the tabs of the open files.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function placeFocusBar(top) {
    const below = `${top - viewport.offsetTop + 10}px`
    if (viewport.style.getPropertyValue('--focus-top') === below) return
    viewport.style.setProperty('--focus-top', below)
    document.dispatchEvent(new CustomEvent('plovane:bars'))
  }

  /**
   * Input: id (string)
   * Output: void
   * Processing: Switch an overlay on or off; switching on a built-in check that is not on the board adds it first. Undo waits for it (wb.once), so it is stepped past and not overtaken.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function toggle(id) {
    const on = overlayState()?.active.includes(id)
    try { await wb.once(`command overlay ${id}`, () => command(`/overlay ${on ? 'off' : 'on'} ${id}`)) } catch (e) { wb.toast(e.message, true) }
  }

  /**
   * Input: text (string)
   * Output: Promise<void>
   * Processing: Run a view command, once while it runs, and say what is showing now.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function run(text) {
    try {
      const reply = await wb.once(`command ${text}`, () => command(text))
      const result = reply?.result || reply?.data?.result || {}
      if (result.label) wb.toast(`Now showing ${result.label}.`)
    } catch (e) { wb.toast(e.message, true) }
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Ask what a new overlay should show and have the AI design it. A refusal stays in the dialog with what was typed.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function suggest() {
    await wb.askText('New overlay with AI', { label: 'What should it help you see? Leave empty to let the AI decide.', placeholder: 'e.g. files without tests', ok: 'Design it', allowEmpty: true, leavable: true, run: focus => wb.once('design overlay', () => design(focus)) })
  }

  /**
   * Input: focus (string)
   * Output: Promise<string>
   * Processing: Have the AI design an overlay and say which one was added: nothing, or why it could not.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function design(focus) {
    st.suggesting = true; renderNav()
    try {
      const reply = await command(`/overlay suggest ${focus.trim()}`.trim())
      const added = reply?.result?.added || reply?.data?.result?.added || []
      wb.toast(added.length ? `Added ${added.map(a => a.label || a.overlay).join(', ')}.` : 'No new overlays.')
      return ''
    } catch (e) { return e.message } finally { st.suggesting = false; renderNav() }
  }

  // ------------------------------------------------------- Start card (empty board) -----

  const start = document.createElement('section')
  start.className = 'ex-start'; start.hidden = true
  start.setAttribute('aria-label', 'Start building')
  viewport.append(start)

  /**
   * Input: none
   * Output: none
   * Processing: Show the start card while the main whiteboard has nothing on it: ask Plovane's AI to build or to draw
   *   the existing code. It hides itself as soon as the first block is drawn.
   * Changed by: Claude Code
   * Date: 2026-12-12
   */
  function renderStart() {
    const empty = wb.plo === MAIN && wb.board && !wb.focus && !Object.values(boardBlocks()).some(b => b.kind !== 'agent')
    start.hidden = !empty
    viewport.classList.toggle('ex-empty', !!empty)
    if (!empty) return
    const html = `<div class="ex-card">
      <header><img src="/whiteboard/plovane-mark.svg" alt=""><div><h2>Start building</h2><p>This whiteboard is empty. Plovane's AI draws each service, file and API call here, with arrows for every call.</p></div></header>
      <ol>
        <li><b>Tell Plovane's AI what to build</b><span>It uses your Claude, DeepSeek or OpenAI key.</span>
          <div class="ex-row"><button class="ex-btn primary" data-action="ai-run">✦ Ask Plovane's AI</button></div></li>
        <li><b>Already have code?</b><span>Plovane's AI reads it and draws the diagram. It is redrawn as the code changes, including code written in Claude Code or Cursor.</span>
          <div class="ex-row"><button class="ex-btn" data-ex-draw ${st.drawing ? 'disabled' : ''} title="Plovane's AI reads your code and draws the parts of the project and the calls between them">${st.drawing ? 'Reading your code…' : '✦ Draw from my code'}</button></div></li>
        <li><b>Your files</b><span>They are in <button class="ex-link" data-ex-files>▤ File explorer</button>, with overlays for vulnerabilities, leaked secrets and more.</span></li>
      </ol></div>`
    if (html !== st.startHTML) { st.startHTML = html; start.innerHTML = html }
  }

  async function drawFromCode() {
    st.drawing = true; renderStart()
    try {
      const reply = await command('/diagram')
      const r = reply?.result || {}
      wb.toast(r.summary ? `${r.summary} (⌘Z undoes it)` : 'Drawn from your code.')
    } catch (e) { wb.toast(e.message, true) }
    st.drawing = false; renderStart()
  }

  // ------------------------------------------------------------ Arrow overlays -----

  const world = $('#canvas-world')
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  svg.setAttribute('class', 'ex-arrows'); svg.setAttribute('aria-hidden', 'false')
  world?.append(svg)
  const legend = document.createElement('aside')
  legend.className = 'ex-legend'; legend.hidden = true
  viewport.append(legend)

  /**
   * Input: id (string)
   * Output: string | null
   * Processing: The block on screen that stands for a block: itself when drawn, else the nearest drawn block holding it.
   * Changed by: Claude Code
   * Date: 2026-12-10
   */
  function shown(id) {
    const all = boardBlocks(), items = wb.items
    let b = all[id], guard = 0
    while (b && guard++ < 30) { if (items?.get(b.id)) return b.id; b = all[b.parent] }
    return null
  }

  const edge = (r, tx, ty) => {
    const cx = r.x + r.w / 2, cy = r.y + r.h / 2, dx = tx - cx, dy = ty - cy
    const k = 1 / Math.max(Math.abs(dx) / (r.w / 2) || 0, Math.abs(dy) / (r.h / 2) || 0, 1e-6)
    return [cx + dx * Math.min(k, 1), cy + dy * Math.min(k, 1)]
  }
  const inside = (a, b) => a.x >= b.x - 1 && a.y >= b.y - 1 && a.x + a.w <= b.x + b.w + 1 && a.y + a.h <= b.y + b.h + 1

  /**
   * Input: pts (number[][]: corners of a polyline), r (number: corner radius)
   * Output: string
   * Processing: SVG path data for the polyline with each corner rounded.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function rounded(pts, r) {
    return pts.map((p, i) => {
      if (!i) return `M${p[0]} ${p[1]}`
      if (i === pts.length - 1) return `L${p[0]} ${p[1]}`
      const [px, py] = pts[i - 1], [qx, qy] = pts[i + 1]
      const d1 = Math.hypot(p[0] - px, p[1] - py) || 1, d2 = Math.hypot(qx - p[0], qy - p[1]) || 1, k = Math.min(r, d1 / 2, d2 / 2)
      return `L${p[0] - (p[0] - px) / d1 * k} ${p[1] - (p[1] - py) / d1 * k} Q${p[0]} ${p[1]} ${p[0] + (qx - p[0]) / d2 * k} ${p[1] + (qy - p[1]) / d2 * k}`
    }).join(' ')
  }

  /**
   * Input: scale (number: the current zoom)
   * Output: object { boxes (rect[]: section titles), runs (object[]: straight runs of the board's routed arrows) }
   * Processing: What else is drawn on the board, in board units, for overlay arrows to stay clear of.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function drawnAlready(scale) {
    const origin = world?.getBoundingClientRect(), boxes = [], runs = []
    if (!origin) return { boxes, runs }
    document.querySelectorAll('#canvas-world .wb-section > header').forEach(head => {
      const parts = [...head.children].map(c => c.getBoundingClientRect()).filter(r => r.width)
      if (!parts.length) return
      const left = Math.min(...parts.map(r => r.left)), right = Math.max(...parts.map(r => r.right))
      const top = Math.min(...parts.map(r => r.top)), bottom = Math.max(...parts.map(r => r.bottom))
      boxes.push({ x: (left - origin.left) / scale, y: (top - origin.top) / scale, w: (right - left) / scale, h: (bottom - top) / scale })
    })
    document.querySelectorAll('#connections path.routed').forEach(path => {
      const pts = ((path.getAttribute('d') || '').match(/[ML][^MLQ]*|Q[^MLQ]*/g) || []).map(part => part.match(/-?[\d.]+/g)?.map(Number).slice(-2)).filter(p => p?.length === 2)
      for (let i = 1; i < pts.length; i++) {
        const [a, b] = [pts[i - 1], pts[i]]
        if (Math.abs(a[1] - b[1]) < 0.5 && Math.abs(a[0] - b[0]) > 1) runs.push({ flat: true, at: a[1], from: a[0], to: b[0] })
        else if (Math.abs(a[0] - b[0]) < 0.5 && Math.abs(a[1] - b[1]) > 1) runs.push({ flat: false, at: a[0], from: a[1], to: b[1] })
      }
    })
    return { boxes, runs }
  }

  /**
   * Input: A, B (rect: the cards an arrow joins), boxes (rect[]: every card on screen), used (object[]: runs already
   *   taken by earlier arrows, added to), unit (number: one screen pixel), lane (number: offset within its bundle),
   *   t (number: where along the arrow its number sits, 0-1)
   * Output: object { d (SVG path data), x, y (where the number goes) }
   * Processing: A straight arrow when no other card is in the way; else the shortest detour over, under, left or right
   *   of the cards between, through a gap no earlier arrow uses, so an arrow never runs across a card or its label.
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function route(A, B, boxes, used, unit, lane, t) {
    const pad = unit * 8, others = boxes.filter(r => r !== A && r !== B && !inside(A, r) && !inside(B, r) && !inside(r, A) && !inside(r, B))
    const hit = (x1, y1, x2, y2) => others.some(r => {
      for (let s = 0; s <= 1.0001; s += 0.05) {
        const x = x1 + (x2 - x1) * s, y = y1 + (y2 - y1) * s
        if (x > r.x - pad && x < r.x + r.w + pad && y > r.y - pad && y < r.y + r.h + pad) return true
      }
      return false
    })
    const ax = A.x + A.w / 2, ay = A.y + A.h / 2, bx = B.x + B.w / 2, by = B.y + B.h / 2
    const len = Math.hypot(bx - ax, by - ay) || 1, nx = -(by - ay) / len * lane, ny = (bx - ax) / len * lane
    const [x1, y1] = edge(A, bx, by), [x2, y2] = edge(B, ax, ay)
    if (!hit(x1 + nx, y1 + ny, x2 + nx, y2 + ny)) {
      const sx = x1 + nx, sy = y1 + ny, ex = x2 + nx, ey = y2 + ny
      return { d: `M${sx} ${sy} L${ex} ${ey}`, x: sx + (ex - sx) * t, y: sy + (ey - sy) * t }
    }
    const taken = (flat, at, from, to) => used.some(u => u.flat === flat && Math.abs(u.at - at) < unit * 16 &&
      Math.min(from, to) < Math.max(u.from, u.to) && Math.max(from, to) > Math.min(u.from, u.to))
    // Over and under run flat between the two cards' tops or bottoms; left and right run upright beside them.
    const sides = [
      { flat: true, dir: -1, base: Math.min(A.y, B.y), a: [ax + lane, A.y], b: [bx + lane, B.y] },
      { flat: true, dir: 1, base: Math.max(A.y + A.h, B.y + B.h), a: [ax + lane, A.y + A.h], b: [bx + lane, B.y + B.h] },
      { flat: false, dir: -1, base: Math.min(A.x, B.x), a: [A.x, ay + lane], b: [B.x, by + lane] },
      { flat: false, dir: 1, base: Math.max(A.x + A.w, B.x + B.w), a: [A.x + A.w, ay + lane], b: [B.x + B.w, by + lane] }]
    let best = null
    for (const s of sides) {
      for (let k = 1; k <= 12; k++) {
        const at = s.base + s.dir * unit * (14 + 18 * k)
        const p1 = s.flat ? [s.a[0], at] : [at, s.a[1]], p2 = s.flat ? [s.b[0], at] : [at, s.b[1]]
        if (taken(s.flat, at, s.flat ? p1[0] : p1[1], s.flat ? p2[0] : p2[1])) continue
        if (hit(...s.a, ...p1) || hit(...p1, ...p2) || hit(...p2, ...s.b)) continue
        const cost = Math.hypot(p1[0] - s.a[0], p1[1] - s.a[1]) + Math.hypot(p2[0] - p1[0], p2[1] - p1[1]) + Math.hypot(s.b[0] - p2[0], s.b[1] - p2[1])
        if (!best || cost < best.cost) best = { cost, s, at, pts: [s.a, p1, p2, s.b] }
        break
      }
    }
    if (!best) return { d: `M${x1 + nx} ${y1 + ny} L${x2 + nx} ${y2 + ny}`, x: x1 + nx + (x2 - x1) * t, y: y1 + ny + (y2 - y1) * t }
    const [, p1, p2] = best.pts
    used.push({ flat: best.s.flat, at: best.at, from: best.s.flat ? p1[0] : p1[1], to: best.s.flat ? p2[0] : p2[1] })
    return { d: rounded(best.pts, unit * 12), x: p1[0] + (p2[0] - p1[0]) * t, y: p1[1] + (p2[1] - p1[1]) * t }
  }

  /**
   * Input: none
   * Output: none
   * Processing: Draw every arrow overlay that is on. Arrows between the same two blocks on screen form one bundle with
   *   the number of requests on it; a bundle long enough on screen (or clicked) splits into one numbered arrow per
   *   request, each labelled with what it calls, how often, and whether the last call passed. Each arrow is routed
   *   around the cards between its ends (route).
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function drawArrows() {
    st.drawQueued = false
    const s = overlayState(), items = wb.items
    const conn = $('#connections')
    if (conn) { svg.setAttribute('width', conn.getAttribute('width') || 0); svg.setAttribute('height', conn.getAttribute('height') || 0) }
    const scale = wb.view?.scale || 1
    const layers = []
    if (s && items) for (const id of s.active) {
      const spec = s.defs[id]
      if (spec?.channel !== 'arrows') continue
      const list = s.results?.[id]?.arrows || []
      if (list.length) layers.push({ id, spec, list })
    }
    if (!layers.length) { svg.innerHTML = ''; legend.hidden = true; return }
    // One unit is one screen pixel at the current zoom, so numbers and labels stay readable at any zoom level.
    let html = '', defs = '', legendRows = []
    const unit = 1 / scale, drawn = drawnAlready(scale), boxes = [...items.values()].map(i => i.rect).concat(drawn.boxes), used = drawn.runs
    for (const { id, spec, list } of layers) {
      const color = colorOf(spec)
      const groups = new Map()
      for (const a of list) {
        const sId = shown(a.source), tId = shown(a.target)
        if (!sId || !tId || sId === tId) continue
        const key = `${sId}>${tId}`
        if (!groups.has(key)) groups.set(key, { sId, tId, arrows: [] })
        groups.get(key).arrows.push(a)
      }
      for (const [key, g] of groups) {
        const A = items.get(g.sId).rect, B = items.get(g.tId).rect
        const [x1, y1] = edge(A, B.x + B.w / 2, B.y + B.h / 2), [x2, y2] = edge(B, A.x + A.w / 2, A.y + A.h / 2)
        const len = Math.hypot(x2 - x1, y2 - y1) || 1
        const fan = g.arrows.length === 1 || st.expanded.has(`${id}|${key}`) || len * scale > FAN_OUT_PX
        const total = g.arrows.reduce((n, a) => n + (a.count || 0), 0), failed = g.arrows.some(a => a.status === 'fail')
        if (!fan) {
          const r = route(A, B, boxes, used, unit, 0, 0.5), mx = r.x, my = r.y, c = failed ? STATUS_COLOR.fail : color
          html += `<g class="ex-bundle" data-ex-expand="${esc(`${id}|${key}`)}" style="--c:${c}"><title>${esc(nameOf(id))}: ${g.arrows.length} between these blocks. Zoom in or click to split them.</title>
            <path d="${r.d}" stroke-width="${unit * 5}" marker-end="url(#ex-head-${esc(id)})"/>
            <circle cx="${mx}" cy="${my}" r="${unit * 13}"/><text x="${mx}" y="${my}" font-size="${unit * 13}">${g.arrows.length}</text>
            ${total ? `<text class="sub" x="${mx}" y="${my + unit * 24}" font-size="${unit * 11}">${total} call${total === 1 ? '' : 's'}</text>` : ''}</g>`
          continue
        }
        const gap = Math.min(unit * 30, (Math.min(A.h, A.w, B.h, B.w) * 0.8) / Math.max(1, g.arrows.length))
        g.arrows.forEach((a, i) => {
          const off = (i - (g.arrows.length - 1) / 2) * gap
          const t = 0.5 + ((i % 3) - 1) * 0.12, r = route(A, B, boxes, used, unit, off, t), lx = r.x, ly = r.y
          const c = STATUS_COLOR[a.status] || color
          const label = `${a.label || ''}${a.count ? ` · ${a.count}` : ''}${a.fails ? ` · ${a.fails} failed` : ''}`
          const target = boardBlocks()[a.target]
          html += `<g class="ex-arrow" style="--c:${c}" ${a.endpoint ? `data-ex-endpoint="${esc(a.endpoint)}"` : `data-ex-go="${esc(a.target)}"`}>
            <title>${esc(`${a.number}. ${a.label || ''} → ${target?.name || a.target}${a.count ? `\n${a.count} request${a.count === 1 ? '' : 's'}${a.fails ? `, ${a.fails} failed` : ''}` : '\nNo requests seen yet'}`)}</title>
            <path d="${r.d}" stroke-width="${unit * 2.2}" marker-end="url(#ex-head-${esc(id)})"/>
            <circle cx="${lx}" cy="${ly}" r="${unit * 10}"/><text x="${lx}" y="${ly}" font-size="${unit * 11}">${a.number}</text>
            <text class="tag" x="${lx + unit * 14}" y="${ly}" font-size="${unit * 12}">${esc(label)}</text></g>`
        })
      }
      defs += `<marker id="ex-head-${esc(id)}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0 L10 5 L0 10 z" fill="${color}"/></marker>`
      legendRows.push(`<div class="ex-legend-head" style="--c:${color}"><b>${esc(nameOf(id))}</b><small>${list.length} arrow${list.length === 1 ? '' : 's'} · zoom in to split them</small></div>`
        + list.slice(0, 12).map(a => `<button class="ex-legend-row ${esc(a.status || '')}" ${a.endpoint ? `data-ex-endpoint="${esc(a.endpoint)}"` : `data-ex-go="${esc(a.target)}"`}><i>${a.number}</i><span>${esc(a.label || '')}</span><small>→ ${esc(boardBlocks()[a.target]?.name || a.target)}${a.count ? ` · ${a.count}` : ''}</small></button>`).join('')
        + (list.length > 12 ? `<small class="ex-more">+${list.length - 12} more</small>` : ''))
    }
    svg.innerHTML = `<defs>${defs}</defs>${html}`
    legend.hidden = !legendRows.length
    legend.innerHTML = legendRows.join('')
  }

  function queueDraw() {
    queueArrows()
    if (st.navQueued) return
    st.navQueued = true
    requestAnimationFrame(() => { st.navQueued = false; renderNav(); renderStart() })
  }

  /**
   * Input: none
   * Output: void
   * Processing: While the camera moves, redraw only the arrows, once per frame.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function queueArrows() {
    if (st.drawQueued) return
    st.drawQueued = true
    requestAnimationFrame(drawArrows)
  }

  // Redraw whenever the board redraws (its arrow layer is rewritten each time) or the camera moves.
  const conn = $('#connections')
  if (conn) new MutationObserver(queueDraw).observe(conn, { childList: true, attributes: true })
  if (world) new MutationObserver(queueArrows).observe(world, { attributes: true, attributeFilter: ['style'] })
  const blocksHost = $('#blocks')
  if (blocksHost) new MutationObserver(queueDraw).observe(blocksHost, { childList: true })
  window.addEventListener('resize', queueDraw)
  document.addEventListener('plovane:bars', () => { if (!st.navQueued) queueDraw() })

  // ------------------------------------------------------------------ Events -----

  document.addEventListener('click', e => {
    const t = e.target.closest('[data-ex-overlay],[data-ex-pop],[data-ex-base],[data-ex-setup],[data-ex-focus],[data-ex-ask],[data-ex-components],[data-ex-link],[data-ex-suggest],[data-ex-draw],[data-ex-files],[data-ex-expand],[data-ex-endpoint],[data-ex-go],[data-ex-memory]')
    if (!t) { if (st.pop && !e.target.closest('.ex-pop')) { st.pop = null; renderNav() } return }
    const d = t.dataset
    e.stopPropagation()
    if (d.exPop) { st.pop = st.pop === d.exPop ? null : d.exPop; return renderNav() }
    if (d.exOverlay) return toggle(d.exOverlay)
    if (d.exFocus) return run(`/overlay focus ${d.exFocus}${wb.board?.bases?.view?.focus?.includes(d.exFocus) ? ' --off' : ''}`)
    if (d.exBase) { st.pop = null; return run(`/base use ${d.exBase}`) }
    if (d.exSetup) { st.pop = null; return run(`/setup use ${d.exSetup}`) }
    if (d.exAsk !== undefined) { st.pop = null; renderNav(); return window.PlovaneViewSetup?.ask() }
    if (d.exComponents !== undefined) { st.pop = null; renderNav(); return window.PlovaneViewSetup?.components() }
    if (d.exLink !== undefined) { st.pop = null; renderNav(); return window.PlovaneViewSetup?.link() }
    if (d.exSuggest !== undefined) { st.pop = null; return suggest() }
    if (d.exMemory !== undefined) { st.pop = null; renderNav(); return window.PlovaneMemory?.open() }
    if (d.exDraw !== undefined) return drawFromCode()
    if (d.exFiles !== undefined) return wb.switchBoard?.(FILES)
    if (d.exExpand) { st.expanded.has(d.exExpand) ? st.expanded.delete(d.exExpand) : st.expanded.add(d.exExpand); return drawArrows() }
    if (d.exEndpoint) return window.PlovaneOpen?.openEndpoint ? window.PlovaneOpen.openEndpoint(d.exEndpoint) : null
    if (d.exGo) return window.PlovaneOpen?.open ? window.PlovaneOpen.open(d.exGo) : wb.flyTo(d.exGo)
  }, true)

  queueDraw()
  /**
   * Input: none
   * Output: void
   * Processing: Close the nav's open menu.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function closeMenu() { if (st.pop) { st.pop = null; renderNav() } }
  window.PlovaneExplorer = { redraw: queueDraw, closeMenu, nameOf, FILES }
})()
