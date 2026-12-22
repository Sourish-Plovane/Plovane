/*
Input: The whiteboard API (window.PlovaneWhiteboard) and the board reply's overlay state
Output: The overlay bar under File explorer, the start card on an empty whiteboard (Plovane's AI), and the
  numbered arrows drawn by arrow overlays (API requests and the custom ones Plovane's AI defines)
Processing: Switches overlays with /overlay on|off, asks Plovane's AI for new ones with /overlay suggest, offers
  Plovane's AI on an empty whiteboard, and draws arrow overlays over the board: one arrow per pair of blocks with the
  number of requests on it, split into numbered arrows (one per API request) once you zoom in far enough or click it.
  Outside AI tools get no whiteboard controls: only Plovane changes the whiteboard.
Changed by: Claude Code
Date: 2026-12-12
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
  // The overlays people reach for first, in this order, with short names for the bar. Anything else (custom ones
  // an AI defined included) follows.
  const FIRST = [
    ['code_vulnerabilities', 'Vulnerabilities'], ['leaked_secrets', 'Leaked secrets'],
    ['unauthenticated_endpoints', 'No login check'], ['log_errors', 'Errors in logs'], ['test_health', 'Untested code'],
    ['api_requests', 'API requests'], ['api_endpoints', 'Endpoints'], ['library_code', 'Verified code'],
    ['agent_access', 'Agent access']]
  const SHORT = Object.fromEntries(FIRST)

  const st = { expanded: new Set(), drawing: false, drawQueued: false, suggesting: false, pop: null }
  const overlayState = () => wb.board?.overlays
  const boardBlocks = () => wb.board?.board?.blocks || {}
  const colorOf = spec => COLORS[spec?.style?.color] || (/^#[0-9a-f]{6}$/i.test(spec?.style?.color || '') ? spec.style.color : COLORS.blue)

  async function command(text) {
    const reply = await wb.request('command', { method: 'POST', body: JSON.stringify({ command: text }) })
    await wb.refresh()
    return reply
  }

  // --------------------------------------------------------------- Overlay bar -----

  const area = $('.canvas-area'), viewport = $('#canvas-viewport'), toolbar = $('.canvas-toolbar')
  if (!area || !viewport) return
  const bar = document.createElement('div')
  bar.className = 'ex-bar'; bar.hidden = true
  bar.setAttribute('role', 'toolbar'); bar.setAttribute('aria-label', 'Overlays on this whiteboard')
  area.append(bar)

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
   * Output: none
   * Processing: Draw the compact view bar: the base you look at, one Overlays dropdown (each overlay on or off, focus, and
   *             the built-in checks not on the board yet) and a ⋯ menu (View layer components, set up my view, new
   *             overlay with AI, link a .plo file). Shown on File explorer always, on other whiteboards once they have blocks;
   *             when it appears or goes, the level is shaped and fitted again for the room left (whiteboard.js refit).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  const SMALL_PROJECT = 30  // blocks; up to this, single overlays show in the dropdown without the ⋯

  function renderBar() {
    const s = overlayState(), onFiles = wb.plo === FILES
    const hasBlocks = Object.values(boardBlocks()).some(b => b.kind !== 'agent')
    bar.hidden = !s || !(onFiles || hasBlocks)
    const had = viewport.classList.contains('ex-has-bar')
    viewport.classList.toggle('ex-has-bar', !bar.hidden)
    // The bar takes room from the top of the canvas: the level drawn for the room without it is shaped and fitted again.
    if (had === bar.hidden && wb.refit) requestAnimationFrame(() => wb.refit())
    if (bar.hidden) return
    bar.style.top = `${toolbar ? toolbar.offsetTop + toolbar.offsetHeight : 48}px`
    const B = wb.board?.bases, view = B?.view || {}, base = B?.bases?.[view.base]
    const setup = view.setup ? B?.setups?.[view.setup] : null
    const on = s.active.filter(id => s.defs[id]?.source !== 'group')
    const baseButton = onFiles || !B ? '' : `<span class="ex-pop"><button class="ex-chip ex-drop" data-ex-pop="base" aria-expanded="${st.pop === 'base'}" title="${esc(base?.description || 'The sheet you look at')}">▦ ${esc(base?.label || 'Base')}${setup ? ` <i>· ${esc(setup.label)}</i>` : ''} ▾</button>${st.pop === 'base' ? baseMenu(B) : ''}</span>`
    const overlayButton = `<span class="ex-pop"><button class="ex-chip ex-drop" data-ex-pop="overlays" aria-expanded="${st.pop === 'overlays'}" title="Overlays: filters that show one aspect of the code">◫ Overlays${on.length ? ` <b>${on.length}</b>` : ''}${view.focus?.length ? ' <i>· focused</i>' : ''} ▾</button>${st.pop === 'overlays' ? overlayMenu(s, view) : ''}</span>`
    const moreButton = `<span class="ex-pop"><button class="ex-chip ex-more" data-ex-pop="more" aria-expanded="${st.pop === 'more'}" aria-label="More" title="More">⋯</button>${st.pop === 'more' ? moreMenu() : ''}</span>`
    bar.innerHTML = `<span class="ex-label">${onFiles ? 'Show on your files' : 'View'}</span>${baseButton}${overlayButton}${moreButton}`
  }

  /**
   * Input: B (object, the board reply's bases)
   * Output: string
   * Processing: The base menu: every base with what it shows (the setups live in the Overlays dropdown, as presets).
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  function baseMenu(B) {
    const bases = Object.entries(B.bases || {}).map(([id, b]) => `<button role="menuitemradio" aria-checked="${B.view?.base === id}" data-ex-base="${esc(id)}" title="${esc(b.description || '')}"><b>${B.view?.base === id ? '● ' : ''}${esc(b.label)}</b><small>${esc(b.description || '')}</small></button>`).join('')
    const setups = Object.entries(B.setups || {}).map(([id, x]) => `<button role="menuitemradio" aria-checked="${B.view?.setup === id}" data-ex-setup="${esc(id)}" title="${esc(x.description || '')}"><b>${B.view?.setup === id ? '● ' : ''}${esc(x.label)}</b><small>${esc(x.description || '')}</small></button>`).join('')
    return `<span class="ex-menu wide" role="menu"><em>Bases</em>${bases}<button class="ex-ask" data-ex-ask>✦ Let Atlas set up my view…</button></span>`
  }

  /**
   * Input: s (object), view (object)
   * Output: string
   * Processing: The Overlays dropdown, kept minimal because Atlas does most of the work: Agent memory first (which agents
   *             know which parts of the project, always in sight), then the presets (the setups), then Ask Atlas. Switching single overlays by
   *             hand shows by itself only on a small project; otherwise it waits behind the ⋯ in the dropdown.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function overlayMenu(s, view) {
    const B = wb.board?.bases || {}
    const small = Object.values(boardBlocks()).filter(b => b.kind !== 'agent').length <= SMALL_PROJECT
    const manual = small || st.manual
    const presets = Object.entries(B.setups || {}).map(([id, x]) => `<button role="menuitemradio" aria-checked="${B.view?.setup === id}" data-ex-setup="${esc(id)}" title="${esc(x.description || '')}"><b>${B.view?.setup === id ? '● ' : ''}${esc(x.label)}</b><small>${esc(x.description || '')}</small></button>`).join('')
    const memory = `<button role="menuitem" class="ex-preset-memory" data-ex-memory><b>◫ Agent memory</b><small>Which agents know which parts of the project</small></button>`
    const head = `<span class="ex-menu-head"><em>Presets</em>${small ? '' : `<button class="ex-dots ${st.manual ? 'on' : ''}" data-ex-manual aria-pressed="${!!st.manual}" title="${st.manual ? 'Hide the single overlays' : 'Choose single overlays yourself'}">⋯</button>`}</span>`
    let hand = ''
    if (manual) {
      const drawing = Object.entries(s.defs).filter(([, spec]) => spec.source !== 'group')
      const order = [...FIRST.map(([id]) => id).filter(id => s.defs[id]), ...drawing.map(([id]) => id).filter(id => !SHORT[id])]
      const rows = order.map(id => {
        const spec = s.defs[id], on = s.active.includes(id), n = on ? found(spec, s.results?.[id]) : 0, focused = view.focus?.includes(id)
        return `<span class="ex-row ${on ? 'on' : ''}" style="--c:${colorOf(spec)}"><button role="menuitemcheckbox" aria-checked="${on}" data-ex-overlay="${esc(id)}" title="${esc(spec.description || spec.label || id)}"><span class="ex-box">${on ? '✓' : ''}</span>${spec.source === 'custom' ? '<i>✦</i> ' : ''}${esc(SHORT[id] || spec.label || id)}${on ? `<b>${n}</b>` : ''}</button>${on ? `<button class="ex-focus ${focused ? 'on' : ''}" data-ex-focus="${esc(id)}" title="${focused ? 'Show everything again' : 'Show only what this overlay is about'}">${focused ? '◉' : '◎'}</button>` : ''}</span>`
      }).join('')
      const missing = FIRST.filter(([id]) => !s.defs[id])
      const add = missing.length ? `${missing.map(([id, name]) => `<button role="menuitem" data-ex-overlay="${esc(id)}">＋ ${esc(name)}</button>`).join('')}` : ''
      hand = `<em>Single overlays</em>${rows || '<small class="ex-empty">No overlays on this board yet.</small>'}${add}`
    }
    return `<span class="ex-menu wide" role="menu">${memory}${head}${presets}${hand}<button class="ex-ask" data-ex-ask>✦ Ask Atlas to show something…</button></span>`
  }

  /**
   * Input: none
   * Output: string
   * Processing: The ⋯ menu.
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  function moreMenu() {
    return `<span class="ex-menu" role="menu"><button role="menuitem" data-ex-components>▤ View layer components</button><button role="menuitem" data-ex-ask>✦ Set up my view with Atlas…</button><button role="menuitem" data-ex-suggest ${st.suggesting ? 'disabled' : ''}>${st.suggesting ? 'Designing…' : '✦ New overlay with AI'}</button><button role="menuitem" data-ex-link>⛓ Link a .plo file…</button></span>`
  }

  /**
   * Input: id (string)
   * Output: void
   * Processing: Switch an overlay on or off; switching on a built-in check that is not on the board adds it first.
   * Changed by: Claude Code
   * Date: 2026-12-14
   */
  async function toggle(id) {
    const on = overlayState()?.active.includes(id)
    try { await command(`/overlay ${on ? 'off' : 'on'} ${id}`) } catch (e) { wb.toast(e.message, true) }
  }

  /**
   * Input: text (string)
   * Output: Promise<void>
   * Processing: Run a view command and say what is showing now.
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  async function run(text) {
    try {
      const reply = await command(text)
      const result = reply?.result || reply?.data?.result || {}
      if (result.label) wb.toast(`Now showing ${result.label}.`)
    } catch (e) { wb.toast(e.message, true) }
  }

  async function suggest() {
    const focus = window.prompt('What should the new overlays help you see? (leave empty to let the AI decide)', '')
    if (focus === null) return
    st.suggesting = true; renderBar()
    try {
      const reply = await command(`/overlay suggest ${focus.trim()}`.trim())
      const added = reply?.result?.added || reply?.data?.result?.added || []
      wb.toast(added.length ? `Added ${added.map(a => a.label || a.overlay).join(', ')}.` : 'No new overlays.')
    } catch (e) { wb.toast(e.message, true) }
    st.suggesting = false; renderBar()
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
    start.innerHTML = `<div class="ex-card">
      <header><img class="logo-light" src="/whiteboard/logo.jpeg" alt="" onerror="this.remove()"><img class="logo-dark" src="/whiteboard/logo.png" alt="" onerror="this.remove()"><div><h2>Start building</h2><p>This whiteboard is empty. Plovane's AI draws each service, file and API call here, with arrows for every call.</p></div></header>
      <ol>
        <li><b>Tell Plovane's AI what to build</b><span>It uses your Claude, DeepSeek or OpenAI key.</span>
          <div class="ex-row"><button class="ex-btn primary" data-action="ai-run">✦ Ask Plovane's AI</button></div></li>
        <li><b>Already have code?</b><span>Plovane's AI reads it and draws the diagram. It is redrawn as the code changes, including code written in Claude Code or Cursor.</span>
          <div class="ex-row"><button class="ex-btn" data-ex-draw ${st.drawing ? 'disabled' : ''} title="Plovane's AI reads your code and draws the parts of the project and the calls between them">${st.drawing ? 'Reading your code…' : '✦ Draw from my code'}</button></div></li>
        <li><b>Your files</b><span>They are in <button class="ex-link" data-ex-files>▤ File explorer</button>, with overlays for vulnerabilities, leaked secrets and more.</span></li>
      </ol></div>`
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

  /**
   * Input: none
   * Output: none
   * Processing: Draw every arrow overlay that is on. Arrows between the same two blocks on screen form one bundle with
   *   the number of requests on it; a bundle long enough on screen (or clicked) splits into one numbered arrow per
   *   request, each labelled with what it calls, how often, and whether the last call passed.
   * Changed by: Claude Code
   * Date: 2026-12-10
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
    const unit = 1 / scale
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
        const len = Math.hypot(x2 - x1, y2 - y1) || 1, nx = -(y2 - y1) / len, ny = (x2 - x1) / len
        const fan = g.arrows.length === 1 || st.expanded.has(`${id}|${key}`) || len * scale > FAN_OUT_PX
        const total = g.arrows.reduce((n, a) => n + (a.count || 0), 0), failed = g.arrows.some(a => a.status === 'fail')
        if (!fan) {
          const mx = (x1 + x2) / 2, my = (y1 + y2) / 2, c = failed ? STATUS_COLOR.fail : color
          html += `<g class="ex-bundle" data-ex-expand="${esc(`${id}|${key}`)}" style="--c:${c}"><title>${esc(spec.label)}: ${g.arrows.length} between these blocks. Zoom in or click to split them.</title>
            <path d="M${x1} ${y1} L${x2} ${y2}" stroke-width="${unit * 5}" marker-end="url(#ex-head-${esc(id)})"/>
            <circle cx="${mx}" cy="${my}" r="${unit * 13}"/><text x="${mx}" y="${my}" font-size="${unit * 13}">${g.arrows.length}</text>
            ${total ? `<text class="sub" x="${mx}" y="${my + unit * 24}" font-size="${unit * 11}">${total} call${total === 1 ? '' : 's'}</text>` : ''}</g>`
          continue
        }
        const gap = Math.min(unit * 30, (Math.min(A.h, A.w, B.h, B.w) * 0.8) / Math.max(1, g.arrows.length))
        g.arrows.forEach((a, i) => {
          const off = (i - (g.arrows.length - 1) / 2) * gap
          const ax = x1 + nx * off, ay = y1 + ny * off, bx = x2 + nx * off, by = y2 + ny * off
          const t = 0.5 + ((i % 3) - 1) * 0.12, lx = ax + (bx - ax) * t, ly = ay + (by - ay) * t
          const c = STATUS_COLOR[a.status] || color
          const label = `${a.label || ''}${a.count ? ` · ${a.count}` : ''}${a.fails ? ` · ${a.fails} failed` : ''}`
          const target = boardBlocks()[a.target]
          html += `<g class="ex-arrow" style="--c:${c}" ${a.endpoint ? `data-ex-endpoint="${esc(a.endpoint)}"` : `data-ex-go="${esc(a.target)}"`}>
            <title>${esc(`${a.number}. ${a.label || ''} → ${target?.name || a.target}${a.count ? `\n${a.count} request${a.count === 1 ? '' : 's'}${a.fails ? `, ${a.fails} failed` : ''}` : '\nNo requests seen yet'}`)}</title>
            <path d="M${ax} ${ay} L${bx} ${by}" stroke-width="${unit * 2.2}" marker-end="url(#ex-head-${esc(id)})"/>
            <circle cx="${lx}" cy="${ly}" r="${unit * 10}"/><text x="${lx}" y="${ly}" font-size="${unit * 11}">${a.number}</text>
            <text class="tag" x="${lx + unit * 14}" y="${ly}" font-size="${unit * 12}">${esc(label)}</text></g>`
        })
      }
      defs += `<marker id="ex-head-${esc(id)}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0 L10 5 L0 10 z" fill="${color}"/></marker>`
      legendRows.push(`<div class="ex-legend-head" style="--c:${color}"><b>${esc(spec.label)}</b><small>${list.length} arrow${list.length === 1 ? '' : 's'} · zoom in to split them</small></div>`
        + list.slice(0, 12).map(a => `<button class="ex-legend-row ${esc(a.status || '')}" ${a.endpoint ? `data-ex-endpoint="${esc(a.endpoint)}"` : `data-ex-go="${esc(a.target)}"`}><i>${a.number}</i><span>${esc(a.label || '')}</span><small>→ ${esc(boardBlocks()[a.target]?.name || a.target)}${a.count ? ` · ${a.count}` : ''}</small></button>`).join('')
        + (list.length > 12 ? `<small class="ex-more">+${list.length - 12} more</small>` : ''))
    }
    svg.innerHTML = `<defs>${defs}</defs>${html}`
    legend.hidden = !legendRows.length
    legend.innerHTML = legendRows.join('')
  }

  function queueDraw() {
    if (st.drawQueued) return
    st.drawQueued = true
    requestAnimationFrame(() => { drawArrows(); renderBar(); renderStart() })
  }

  // Redraw whenever the board redraws (its arrow layer is rewritten each time) or the camera moves.
  const conn = $('#connections')
  if (conn) new MutationObserver(queueDraw).observe(conn, { childList: true, attributes: true })
  if (world) new MutationObserver(queueDraw).observe(world, { attributes: true, attributeFilter: ['style'] })
  const blocksHost = $('#blocks')
  if (blocksHost) new MutationObserver(queueDraw).observe(blocksHost, { childList: true })
  window.addEventListener('resize', queueDraw)

  // ------------------------------------------------------------------ Events -----

  document.addEventListener('click', e => {
    const t = e.target.closest('[data-ex-overlay],[data-ex-pop],[data-ex-base],[data-ex-setup],[data-ex-focus],[data-ex-ask],[data-ex-components],[data-ex-link],[data-ex-suggest],[data-ex-draw],[data-ex-files],[data-ex-expand],[data-ex-endpoint],[data-ex-go],[data-ex-memory],[data-ex-manual]')
    if (!t) { if (st.pop && !e.target.closest('.ex-pop')) { st.pop = null; renderBar() } return }
    const d = t.dataset
    e.stopPropagation()
    if (d.exPop) { st.pop = st.pop === d.exPop ? null : d.exPop; return renderBar() }
    if (d.exOverlay) return toggle(d.exOverlay)
    if (d.exFocus) return run(`/overlay focus ${d.exFocus}${wb.board?.bases?.view?.focus?.includes(d.exFocus) ? ' --off' : ''}`)
    if (d.exBase) { st.pop = null; return run(`/base use ${d.exBase}`) }
    if (d.exSetup) { st.pop = null; return run(`/setup use ${d.exSetup}`) }
    if (d.exAsk !== undefined) { st.pop = null; renderBar(); return window.PlovaneViewSetup?.ask() }
    if (d.exComponents !== undefined) { st.pop = null; renderBar(); return window.PlovaneViewSetup?.components() }
    if (d.exLink !== undefined) { st.pop = null; renderBar(); return window.PlovaneViewSetup?.link() }
    if (d.exSuggest !== undefined) { st.pop = null; return suggest() }
    if (d.exMemory !== undefined) { st.pop = null; renderBar(); return window.PlovaneMemory?.open() }
    if (d.exManual !== undefined) { st.manual = !st.manual; return renderBar() }
    if (d.exDraw !== undefined) return drawFromCode()
    if (d.exFiles !== undefined) return wb.switchBoard?.(FILES)
    if (d.exExpand) { st.expanded.has(d.exExpand) ? st.expanded.delete(d.exExpand) : st.expanded.add(d.exExpand); return drawArrows() }
    if (d.exEndpoint) return window.PlovaneOpen?.openEndpoint ? window.PlovaneOpen.openEndpoint(d.exEndpoint) : null
    if (d.exGo) return window.PlovaneOpen?.open ? window.PlovaneOpen.open(d.exGo) : wb.flyTo(d.exGo)
  }, true)

  queueDraw()
  window.PlovaneExplorer = { redraw: queueDraw, FILES }
})()
