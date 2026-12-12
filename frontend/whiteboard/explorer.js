/*
Input: The whiteboard API (window.PlovaneWhiteboard), the board reply's overlay state, and the connect API
Output: The overlay bar under File explorer, the "connect your AI" start card on an empty whiteboard, and the
  numbered arrows drawn by arrow overlays (API requests and the custom ones an AI defines)
Processing: Switches overlays with /overlay on|off, asks Plovane's AI for new ones with /overlay suggest, connects
  Claude Code in one click, and draws arrow overlays over the board: one arrow per pair of blocks with the number of
  requests on it, split into numbered arrows (one per API request) once you zoom in far enough or click it
Changed by: Claude Code
Date: 2026-12-10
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

  const st = { expanded: new Set(), connect: null, connecting: false, drawing: false, message: null, drawQueued: false, suggesting: false }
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
   * Processing: Draw the overlay bar: on File explorer always, on other whiteboards once they have blocks.
   * Changed by: Claude Code
   * Date: 2026-12-10
   */
  function renderBar() {
    const s = overlayState(), onFiles = wb.plo === FILES
    const hasBlocks = Object.values(boardBlocks()).some(b => b.kind !== 'agent')
    bar.hidden = !s || !(onFiles || hasBlocks)
    viewport.classList.toggle('ex-has-bar', !bar.hidden)
    if (bar.hidden) return
    bar.style.top = `${toolbar ? toolbar.offsetTop + toolbar.offsetHeight : 48}px`
    const drawing = Object.entries(s.defs).filter(([, spec]) => spec.source !== 'group')
    const order = [...FIRST.map(([id]) => id).filter(id => s.defs[id]), ...drawing.map(([id]) => id).filter(id => !SHORT[id])]
    const chip = id => {
      const spec = s.defs[id], on = s.active.includes(id), n = on ? found(spec, s.results?.[id]) : 0
      const custom = spec.source === 'custom', broken = s.unavailable?.[id]
      const name = SHORT[id] || spec.label || id
      const tip = [spec.description || spec.label, custom ? `Made by ${spec.author || 'an AI'}${s.shared?.includes(id) ? ' on the main whiteboard' : ''}` : '', broken ? `Can't run: ${broken}` : ''].filter(Boolean).join('\n')
      return `<button class="ex-chip ${on ? 'on' : ''} ${custom ? 'custom' : ''} ${broken ? 'broken' : ''}" data-ex-overlay="${esc(id)}" aria-pressed="${on}" title="${esc(tip)}" style="--c:${colorOf(spec)}">${custom ? '<i>✦</i>' : `<span class="ex-dot"></span>`}${esc(name)}${on && n ? `<b>${n}</b>` : ''}${broken && on ? '<b class="warn">!</b>' : ''}</button>`
    }
    const security = order.filter(id => s.defs[id]?.parent === 'cyber_security')
    const rest = order.filter(id => s.defs[id]?.parent !== 'cyber_security')
    bar.innerHTML = `<span class="ex-label">${onFiles ? 'Show on your files' : 'Overlays'}</span>`
      + (security.length ? `<span class="ex-group" title="Cyber security">${security.map(chip).join('')}</span>` : '')
      + rest.map(chip).join('')
      + `<button class="ex-chip ex-ai" data-ex-suggest ${st.suggesting ? 'disabled' : ''} title="Let Plovane's AI look at this project and design overlays for it">${st.suggesting ? 'Designing…' : '✦ New overlay with AI'}</button>`
  }

  async function toggle(id) {
    const on = overlayState()?.active.includes(id)
    try { await command(`/overlay ${on ? 'off' : 'on'} ${id}`) } catch (e) { wb.toast(e.message, true) }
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

  async function loadConnect() {
    try { st.connect = (await wb.request('connect')) } catch (_) { st.connect = null }
    renderStart()
  }

  /**
   * Input: none
   * Output: none
   * Processing: Show the start card while the main whiteboard has nothing on it: connect an AI, tell it what to build,
   *   and watch it appear. It hides itself as soon as the first block is drawn.
   * Changed by: Claude Code
   * Date: 2026-12-10
   */
  function renderStart() {
    const empty = wb.plo === MAIN && wb.board && !wb.focus && !Object.values(boardBlocks()).some(b => b.kind !== 'agent')
    const wasHidden = start.hidden
    start.hidden = !empty
    viewport.classList.toggle('ex-empty', !!empty)
    if (!empty) return
    if (wasHidden && !st.connect) { loadConnect(); }
    const c = st.connect || {}, agents = c.connected_agents || []
    const status = agents.length
      ? `<span class="ex-ok">● Connected: ${agents.map(esc).join(', ')}</span>`
      : '<span class="ex-wait">○ No AI connected yet</span>'
    const claudeButton = c.claude_code_installed === false
      ? `<button class="ex-btn" data-ex-copy="${esc(c.claude_code || '')}">Copy the Claude Code command</button>`
      : `<button class="ex-btn primary" data-ex-connect ${st.connecting ? 'disabled' : ''}>${st.connecting ? 'Connecting…' : 'Connect Claude Code'}</button>`
    const config = c.desktop_config ? JSON.stringify(c.desktop_config, null, 2) : ''
    start.innerHTML = `<div class="ex-card">
      <header><img class="logo-light" src="/whiteboard/logo.jpeg" alt="" onerror="this.remove()"><img class="logo-dark" src="/whiteboard/logo.png" alt="" onerror="this.remove()"><div><h2>Start building</h2><p>This whiteboard is empty. Connect your AI agent and ask it to build something: Plovane draws each service, file and API call here as it works.</p></div></header>
      <ol>
        <li><b>Connect your AI</b>${status}
          <div class="ex-row">${claudeButton}<button class="ex-btn" data-ex-copy="${esc(config)}" title="Paste into Claude Desktop's or Cursor's MCP settings">Copy config for Claude Desktop or Cursor</button><button class="ex-btn" data-action="ai-run" title="Plovane's own AI, with your Claude, DeepSeek or OpenAI key">✦ Use Plovane's AI</button></div>
          ${st.message ? `<div class="ex-msg ${st.message.ok ? 'ok' : 'bad'}">${esc(st.message.text)}${st.message.manual ? `<pre>${esc(st.message.manual)}</pre><button class="ex-link" data-ex-copy="${esc(st.message.manual)}">Copy command</button>` : ''}</div>` : ''}</li>
        <li><b>Tell it what to build</b><span>In Claude Code, or in the box below. As code is written, Plovane's AI reads it and draws the diagram here, with arrows for every call.</span>
          <div class="ex-row"><button class="ex-btn" data-ex-draw ${st.drawing ? 'disabled' : ''} title="Plovane's AI reads your code and draws the parts of the project and the calls between them">${st.drawing ? 'Reading your code…' : '✦ Draw from my code'}</button><button class="ex-btn" data-ex-copy="${esc(c.first_prompt || '')}">Copy a starter instruction</button></div></li>
        <li><b>Watch it appear here</b><span>Your existing files are in <button class="ex-link" data-ex-files>▤ File explorer</button>, with overlays for vulnerabilities, leaked secrets and more.</span></li>
      </ol></div>`
  }

  async function connectClaude() {
    st.connecting = true; st.message = null; renderStart()
    try {
      const r = await wb.request('connect/claude-code', { method: 'POST' })
      st.message = { ok: r.connected, text: r.message, manual: r.connected ? null : r.manual }
    } catch (e) { st.message = { ok: false, text: e.message } }
    st.connecting = false
    await loadConnect()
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

  async function copy(text) {
    if (!text) return wb.toast('Nothing to copy yet; try again in a moment.', true)
    try { await navigator.clipboard.writeText(text); wb.toast('Copied.') } catch (_) { window.prompt('Copy this:', text) }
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
    const t = e.target.closest('[data-ex-overlay],[data-ex-suggest],[data-ex-connect],[data-ex-draw],[data-ex-copy],[data-ex-files],[data-ex-expand],[data-ex-endpoint],[data-ex-go]')
    if (!t) return
    const d = t.dataset
    e.stopPropagation()
    if (d.exOverlay) return toggle(d.exOverlay)
    if (d.exSuggest !== undefined) return suggest()
    if (d.exConnect !== undefined) return connectClaude()
    if (d.exDraw !== undefined) return drawFromCode()
    if (d.exCopy !== undefined) return copy(d.exCopy)
    if (d.exFiles !== undefined) return wb.switchBoard?.(FILES)
    if (d.exExpand) { st.expanded.has(d.exExpand) ? st.expanded.delete(d.exExpand) : st.expanded.add(d.exExpand); return drawArrows() }
    if (d.exEndpoint) return window.PlovaneOpen?.openEndpoint ? window.PlovaneOpen.openEndpoint(d.exEndpoint) : null
    if (d.exGo) return window.PlovaneOpen?.open ? window.PlovaneOpen.open(d.exGo) : wb.flyTo(d.exGo)
  }, true)

  // A connected agent shows up without a reload: check again while the start card is up.
  setInterval(() => { if (!start.hidden && !st.connecting) loadConnect() }, 5000)
  queueDraw()
  window.PlovaneExplorer = { redraw: queueDraw, FILES }
})()
