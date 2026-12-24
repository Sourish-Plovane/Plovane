// Agent studio: an icon palette you drag onto the board, AI agents as bubbles above the canvas,
// a setup sheet (Plovane's AI with your API key), and a permissions sheet (instructions, files and folders, who can
// approve access). Drag an agent's arrow onto any card to give it access to that folder or file.
// Drop a bubble on the prompt panel to write your prompts to that agent (agent-chat.js).
(() => {
  /**
   * Input: get ((signal) => Promise<object>: one presence request), onData ((object) => void), every (number, or a
   *   function giving one: ms between polls), hidden (() => boolean: skip while the tab is hidden), timers ({setTimeout, clearTimeout})
   * Output: {start(), stop(), running()}
   * Processing: Polls presence every `every` ms, one request at a time. stop() (on pagehide: a reload or leaving the
   *   page) clears the next poll and aborts the one in flight, so a page on its way out starts no new request and
   *   its last one ends as a deliberate cancel, not a failed call; start() (pageshow from the back/forward cache)
   *   polls again. A failed or cancelled poll keeps the last answer.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function presencePoller({ get, onData, every = 4000, hidden = () => false, timers = window }) {
    let timer = null, ctl = null, on = false
    async function tick() {
      timer = null
      if (!on) return
      if (!hidden()) {
        const mine = ctl = typeof AbortController === 'function' ? new AbortController() : null
        try { const d = await get(mine && mine.signal); if (on && ctl === mine) onData(d) } catch (_) { /* offline, demo board or cancelled: keep the last answer */ }
        if (ctl !== mine) return // stopped (and maybe started again) while this one was out: that run carries on
        ctl = null
      }
      if (on) timer = timers.setTimeout(tick, typeof every === 'function' ? every() : every)
    }
    return {
      start() { if (on) return; on = true; tick() },
      stop() { on = false; if (timer !== null) timers.clearTimeout(timer); timer = null; if (ctl) { ctl.abort(); ctl = null } },
      running: () => on,
    }
  }
  window.PlovaneStudioPoller = presencePoller

  const wb = window.PlovaneWhiteboard
  if (!wb) return
  const $ = (s, root = document) => root.querySelector(s)
  const $$ = (s, root = document) => [...root.querySelectorAll(s)]
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  const quote = (v, path = false) => path ? wb.pathArg(String(v)) : wb.quoteArg(String(v))

  const board = () => { const d = wb.board || {}; return d.board || d }
  const agents = () => Object.values(board().agents || {})
  const blockById = id => (board().blocks || {})[id]
  const op = (name, args, confirm = false) => wb.request('op', { method: 'POST', body: JSON.stringify({ op: name, args, confirm }) })
  const command = (text, confirm = false) => wb.request('command', { method: 'POST', body: JSON.stringify({ command: text, confirm }) })

  const PROVIDERS = [
    { id: 'anthropic', label: 'Claude', hint: 'Anthropic' },
    { id: 'deepseek', label: 'DeepSeek', hint: 'DeepSeek' },
    { id: 'openai', label: 'OpenAI', hint: 'GPT' },
  ]
  const providerLabel = id => PROVIDERS.find(p => p.id === id)?.label || id
  const HUES = [262, 200, 152, 28, 330, 12, 182, 290]
  const hueOf = name => HUES[[...name].reduce((n, c) => n + c.charCodeAt(0), 0) % HUES.length]
  const initials = name => name.replace(/[-_]+/g, ' ').trim().split(/\s+/).map(w => w[0]).join('').slice(0, 2).toUpperCase() || '✦'

  // -- Presence: an agent working through its token is online even with no saved connection --
  // The server notes every request an agent makes (backend/whiteboard/presence.py); we poll it.
  let presence = { list: {}, at: Date.now(), active: 90 }
  const ago = s => s < 60 ? 'just now' : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : 'over a day ago'
  function liveOf(name) {
    const p = (presence.list || {})[name] || (wb.board?.presence || {})[name]
    if (!p) return null
    const since = p.ago + (Date.now() - presence.at) / 1000
    return { ...p, since, online: p.busy || since < presence.active }
  }
  // What the bubble says about how an agent is connected, and whether its dot is lit.
  function connectionOf(a, long = false) {
    const p = liveOf(a.name)
    const saved = a.connection === 'api' ? (long ? `Runs with ${providerLabel(a.provider)}` : providerLabel(a.provider) || 'API key') : ''
    if (p?.online) return { text: p.busy ? 'Working now' : 'Online', dot: 'on live', tip: p.doing || '' }
    if (a.name === 'plovane') return { text: long ? 'Atlas, the built-in whiteboard AI · idle' : 'Atlas · idle', dot: 'on', tip: 'Atlas, Plovane\'s own whiteboard AI: it draws the board from the code' }
    if (saved) return { text: saved, dot: 'on', tip: p ? `Last active ${ago(p.since)}` : '' }
    if (p) return { text: `Seen ${ago(p.since)}`, dot: 'seen', tip: p.doing ? `Last: ${p.doing}` : '' }
    return { text: long ? 'Not connected yet' : 'Not connected', dot: '', tip: '' }
  }
  const presencePoll = presencePoller({
    get: signal => wb.request ? wb.request('agents/presence', { signal }) : Promise.reject(new Error('no server')),
    onData: d => { presence = { list: d.presence || {}, at: Date.now(), active: d.active_seconds || 90 }; renderBubbles() },
    hidden: () => document.hidden,
    every: () => wb.live ? 15000 : 4000,  // while live, an agent coming online arrives as an event (below)
  })
  // Leaving or reloading the page cancels the poll in flight instead of the browser cutting it off mid-request.
  window.addEventListener('pagehide', () => presencePoll.stop())
  window.addEventListener('pageshow', e => { if (e.persisted) presencePoll.start() })
  document.addEventListener('plovane:event', ({ detail }) => {
    if (detail.kind !== 'agent' || presencePoll.soon) return
    presencePoll.soon = setTimeout(() => { presencePoll.soon = 0; presencePoll.stop(); presencePoll.start() }, 1000)
  })

  // -- Where a path is reachable for an agent: the most specific grant wins ------------------
  function accessOf(agent, path) {
    let best = null
    for (const g of agent.grants || []) {
      const p = g.path === '.' ? '' : String(g.path).replace(/\/$/, '')
      if (p === '' || path === p || path.startsWith(p + '/')) if (!best || p.length >= best.p.length) best = { p, mode: g.mode }
    }
    return best ? best.mode : 'none'
  }
  const pathOf = b => b ? (b.path || b.meta?.file || '') : ''
  const grantsSummary = a => {
    const g = a.grants || []
    if (!g.length) return 'No access yet'
    return g.map(x => `${x.path === '.' ? 'Whole project' : x.path} · ${x.mode === 'read-write' ? 'can edit' : x.mode === 'read' ? 'can read' : 'blocked'}`).join(', ')
  }

  // ======================================================================== Palette =====
  const ITEMS = [
    { kind: 'agent', icon: '✦', label: 'AI agent', tip: 'Drag onto the board to add an AI agent' },
    { kind: 'external', icon: '↗', label: 'External API', tip: 'Drag onto the board to add an external API your project calls' },
  ]
  const viewport = $('#canvas-viewport')
  const palette = document.createElement('div')
  palette.className = 'studio-palette'
  palette.setAttribute('role', 'toolbar')
  palette.setAttribute('aria-label', 'Add to the board')
  palette.innerHTML = ITEMS.map((it, i) => `${i === 1 ? '<span class="sp-sep"></span>' : ''}<button class="sp-item${it.kind === 'agent' ? ' sp-agent' : ''}" data-kind="${it.kind}"
    title="${esc(it.tip || `Drag onto the board to add a ${it.label.toLowerCase()}`)}" aria-label="Add ${esc(it.label)}"><span>${it.icon}</span><small>${esc(it.label)}</small></button>`).join('')
  viewport.append(palette)

  /**
   * Input: move ((PointerEvent) => void), end ((PointerEvent | null) => void)
   * Output: void
   * Processing: Follow the pointer until its button is released: end gets the release, or null when the drag was lost (a move with no button held because the page never saw the release, a cancelled pointer, the window losing focus), so nothing keeps following the mouse.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function followDrag(move, end) {
    const stop = last => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', stop)
      window.removeEventListener('pointercancel', lost)
      window.removeEventListener('blur', lost)
      end(last)
    }
    const lost = () => stop(null), onMove = ev => ev.buttons & 1 ? move(ev) : lost()
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', stop)
    window.addEventListener('pointercancel', lost)
    window.addEventListener('blur', lost)
  }

  palette.addEventListener('pointerdown', e => {
    const item = e.target.closest('.sp-item')
    if (!item || e.button !== 0) return
    e.preventDefault()
    e.stopPropagation()
    const kind = item.dataset.kind, spec = ITEMS.find(x => x.kind === kind)
    const start = { x: e.clientX, y: e.clientY }
    let ghost = null
    const move = ev => {
      if (!ghost && Math.hypot(ev.clientX - start.x, ev.clientY - start.y) < 4) return
      if (!ghost) {
        ghost = document.createElement('div')
        ghost.className = `sp-ghost${kind === 'agent' ? ' agent' : ''}`
        ghost.innerHTML = `<span>${spec.icon}</span>${esc(spec.label)}`
        document.body.append(ghost)
        viewport.classList.add('studio-dropping')
      }
      ghost.style.transform = `translate(${ev.clientX + 12}px, ${ev.clientY + 12}px)`
    }
    const up = ev => {
      viewport.classList.remove('studio-dropping')
      if (!ev) { ghost?.remove(); return }
      const v = viewport.getBoundingClientRect()
      let x = ev.clientX, y = ev.clientY
      if (ghost) {
        ghost.remove()
        if (x < v.left || x > v.right || y < v.top || y > v.bottom) return
      } else { x = v.left + v.width / 2; y = v.top + v.height / 2 } // a click drops in the middle
      drop(kind, x, y)
    }
    followDrag(move, up)
  })

  function drop(kind, x, y) {
    const v = viewport.getBoundingClientRect()
    const place = [Math.min(.92, Math.max(.02, (x - v.left) / v.width)), Math.min(.9, Math.max(.04, (y - v.top) / v.height))]
    if (kind === 'agent') return newAgent(place)
    namePopover(kind, x - v.left, y - v.top)
  }

  // A small name box where something was dropped; Enter creates it inside the block you are looking at. A name the server
  // refuses stays in the box with the reason, and it is sent once however often Enter is pressed.
  function namePopover(kind, x, y) {
    $('.sp-name')?.remove()
    const spec = ITEMS.find(i => i.kind === kind)
    const box = document.createElement('form')
    box.className = 'sp-name'
    box.style.left = `${Math.min(x, viewport.clientWidth - 280)}px`
    box.style.top = `${Math.min(y, viewport.clientHeight - 120)}px`
    const placeholder = { folder: 'folder name', file: 'file name, e.g. app.py', note: 'what the note says' }[kind] || `${spec.label.toLowerCase()} name`
    box.innerHTML = `<span class="sp-name-icon">${spec.icon}</span><input aria-label="${esc(spec.label)} name" placeholder="${esc(placeholder)}" autocomplete="off" spellcheck="false">
      <button class="sp-name-ok" type="submit">Add</button><p class="sp-name-why" role="alert" hidden></p>`
    viewport.append(box)
    const input = $('input', box), why = $('.sp-name-why', box)
    let sending = false
    input.focus()
    const close = () => { if (!sending) box.remove() }
    input.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); close() } })
    input.addEventListener('blur', () => setTimeout(() => { if (!box.contains(document.activeElement)) close() }, 150))
    box.addEventListener('submit', async e => {
      e.preventDefault()
      const name = input.value.trim()
      if (sending) return
      if (!name) return close()
      const focus = blockById(wb.realBlock(wb.focus))
      const folder = focus && ['folder', 'service', 'server'].includes(focus.kind) && focus.path ? focus.path.replace(/\/$/, '') : ''
      const inside = focus && ['folder', 'group', 'service', 'server'].includes(focus.kind) ? ` --inside ${quote(focus.id)}` : ''
      const text = kind === 'folder' ? `/folder create ${quote(folder ? `${folder}/${name}` : name, !folder)}`
        : kind === 'file' ? `/file create ${quote(folder ? `${folder}/${name}` : name, !folder)}`
          : `/block add ${kind} ${quote(name)}${inside}`
      sending = input.readOnly = true
      const refused = await wb.commandProblem(text)
      sending = input.readOnly = false
      if (!refused) return close()
      why.textContent = refused
      why.hidden = false
      box.style.top = `${Math.max(8, Math.min(y, viewport.clientHeight - box.offsetHeight - 12))}px`
      input.focus()
    })
  }

  // ======================================================================== Agent bubbles =====
  const layer = document.createElement('div')
  layer.className = 'agent-layer'
  viewport.append(layer)
  const link = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  link.classList.add('agent-link')
  link.innerHTML = '<defs><marker id="agent-link-head" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z"/></marker></defs><path/>'
  viewport.append(link)
  let selected = null
  let lastKey = ''
  let tapped = { name: '', at: 0 }  // the last bubble clicked, and when

  /**
   * Input: none
   * Output: Set<string>
   * Processing: The agents working right now, from the board's automatic status widgets (one per busy agent).
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  const workingNow = () => new Set((wb.board?.widgets || []).filter(w => w.auto && w.state === 'working' && String(w.id).startsWith('agent:')).map(w => w.label))

  function renderBubbles() {
    const list = agents(), busy = workingNow()
    const key = JSON.stringify(list.map(a => [a.name, a.place, a.connection, a.provider, a.grants, a.instructions && 1, connectionOf(a), busy.has(a.name)])) + selected
    if (key === lastKey) return fitBubbles()
    lastKey = key
    layer.innerHTML = list.map((a, i) => {
      const place = a.place && a.place.x != null ? a.place : { x: .9, y: .1 + i * .13 }
      const conn = connectionOf(a), via = conn.text
      const reach = (a.grants || []).length
      return `<div class="agent-bubble${selected === a.name ? ' selected' : ''}${busy.has(a.name) ? ' working' : ''}" data-agent="${esc(a.name)}" style="left:${(place.x * 100).toFixed(2)}%;top:${(place.y * 100).toFixed(2)}%;--hue:${hueOf(a.name)}">
        <button class="ab-avatar" data-ab="select" aria-label="${esc(a.name)}: ${esc(via)}, ${esc(grantsSummary(a))}">${esc(initials(a.name))}<i class="ab-dot ${conn.dot}"></i></button>
        <div class="ab-more"><div class="ab-label"${conn.tip ? ` title="${esc(conn.tip)}"` : ''}><b>${esc(a.name)}</b><small>${esc(via)} · ${reach ? `${reach} ${reach === 1 ? 'place' : 'places'}` : 'no access'}</small></div>
        <button class="ab-plus" data-ab="permissions" title="Permissions, instructions and access" aria-label="Edit ${esc(a.name)}'s permissions">+</button>
        <button class="ab-arrow" data-ab="arrow" title="Drag onto a folder or file to give access" aria-label="Drag to give ${esc(a.name)} access">↗</button></div>
      </div>`
    }).join('')
    fitBubbles()
  }

  // Everything drawn over the board that a bubble must stay clear of, or it could not be picked up again.
  const CONTROLS = '.canvas-toolbar, .ex-bar, .minimap, .zoom-controls, .widget-strip, .canvas-hint, #focus-bar, .studio-palette, .tray-toggle, .block-tray.open .tray-items, .task-chip, .ex-legend, .relax-exit, .vs-ask, .op-panel.show, .prompt-dock'

  /**
   * Input: box ({x, y, w, h}), blocked (object[]), room ({l, t, r, b}: the area it may be in)
   * Output: {x, y} | null
   * Processing: The free spot nearest to a box: where it is, else against an edge of the room or of something in the way; null when there is none.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function nearestFree(box, blocked, room) {
    const free = (x, y) => !blocked.some(o => x < o.x + o.w && x + box.w > o.x && y < o.y + o.h && y + box.h > o.y)
    const within = (v, lo, hi) => Math.min(Math.max(lo, v), Math.max(lo, hi)), maxX = room.r - box.w, maxY = room.b - box.h
    const x0 = within(box.x, room.l, maxX), y0 = within(box.y, room.t, maxY)
    if (free(x0, y0)) return { x: x0, y: y0 }
    const xs = [x0, room.l, maxX, ...blocked.flatMap(o => [o.x - box.w, o.x + o.w])].filter(x => x >= room.l && x <= maxX)
    const ys = [y0, room.t, maxY, ...blocked.flatMap(o => [o.y - box.h, o.y + o.h])].filter(y => y >= room.t && y <= maxY)
    let best = null
    for (const x of new Set(xs)) for (const y of new Set(ys)) {
      const far = Math.hypot(x - box.x, y - box.y)
      if ((!best || far < best.far) && free(x, y)) best = { x, y, far }
    }
    return best
  }

  /**
   * Input: none
   * Output: void
   * Processing: Draw each agent bubble in the nearest clear spot: inside the board, off every control and the cards on screen, and
   *   not on top of another bubble (over a card when there is no other room, and over another bubble before a control). Only the drawn spot moves; the saved place stays as it is.
   *   Nothing is placed while the bubbles are hidden (a file's code), since a hidden bubble has no size. Its name opens to the side with room, away from the other faces.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function fitBubbles() {
    const v = viewport.getBoundingClientRect()
    if (!v.width || !v.height || !layer.getClientRects().length) return
    const pad = 10, room = { l: pad, t: pad, r: v.width - pad, b: v.height - pad }
    const around = (r, by) => ({ x: r.left - v.left - by, y: r.top - v.top - by, w: r.width + 2 * by, h: r.height + 2 * by })
    const onScreen = r => r.width > 1 && r.height > 1 && r.right > v.left && r.left < v.right && r.bottom > v.top && r.top < v.bottom
    const controls = $$(CONTROLS).filter(el => {
      if (!watched.has(el)) { watched.add(el); fitWatch.observe(el) }
      return getComputedStyle(el).visibility !== 'hidden' && !el.matches('.ex-legend:hover, .ex-legend:focus-within') // the legend opens over the board while pointed at
    }).map(el => el.getBoundingClientRect()).filter(onScreen).map(r => around(r, 6))
    // Cards on screen are kept clear too, so a face never hides a block's name.
    const cards = $$('#blocks > .nest-card').map(el => el.getBoundingClientRect()).filter(r => r.width > 20 && onScreen(r)).map(r => around(r, 4))
    const placed = [], spots = []
    layer.querySelectorAll('.agent-bubble:not(.dragging)').forEach(b => {
      // Layout offsets ignore the transform, so a bubble still easing to its last spot is measured from its saved one.
      const home = { x: b.offsetLeft, y: b.offsetTop, w: b.offsetWidth, h: b.offsetHeight }
      const at = nearestFree(home, [...controls, ...cards, ...placed], room) || nearestFree(home, [...controls, ...placed], room) || nearestFree(home, controls, room) || home
      placed.push({ x: at.x - 3, y: at.y - 3, w: home.w + 6, h: home.h + 6 })
      spots.push({ b, at, home })
      const dx = Math.round(at.x - home.x), dy = Math.round(at.y - home.y)
      b.style.transform = dx || dy ? `translate(${dx}px,${dy}px)` : ''
    })
    // Its name opens to the right, or to the left near the right edge or when another agent's face is there.
    for (const s of spots) {
      const wide = s.b.querySelector('.ab-more').offsetWidth || 240, mid = s.at.y + s.home.h / 2
      const meets = x => spots.some(o => o !== s && o.at.x < x + wide && o.at.x + o.home.w > x && Math.abs(o.at.y + o.home.h / 2 - mid) < o.home.h / 2 + 22)
      const right = { fits: s.at.x + s.home.w + 240 <= v.width, meets: meets(s.at.x + s.home.w) }, left = { fits: s.at.x >= wide, meets: meets(s.at.x - wide) }
      s.b.classList.toggle('flip', right.meets && !left.meets && left.fits || !right.fits && !(left.meets && !right.meets && s.at.x + s.home.w + wide <= v.width))
    }
  }
  // Re-fit when the board resizes or a bar it avoids appears, hides or changes size.
  let fitQueued = false
  const fitSoon = () => { if (!fitQueued) { fitQueued = true; requestAnimationFrame(() => { fitQueued = false; fitBubbles() }) } }
  const fitWatch = new ResizeObserver(fitSoon), watched = new WeakSet()
  fitWatch.observe(viewport)
  fitWatch.observe(layer)  // it shows again after a file's code, where it is hidden
  document.addEventListener('plovane:bars', fitSoon)
  document.addEventListener('plovane:dock', fitSoon)  // the prompt panel opened over the board, or shrank
  document.addEventListener('plovane:invite', fitSoon)  // the Atlas invitation moved to another place

  // Highlight the cards an agent can reach while you hover or select it.
  function showReach(name) {
    $$('#blocks [data-block]').forEach(n => n.classList.remove('reach-read', 'reach-write'))
    const a = name && board().agents?.[name]
    if (!a) return
    $$('#blocks [data-block]').forEach(n => {
      const path = pathOf(blockById(n.dataset.block))
      if (!path) return
      const mode = accessOf(a, path)
      if (mode === 'read-write') n.classList.add('reach-write')
      else if (mode === 'read') n.classList.add('reach-read')
    })
  }
  layer.addEventListener('pointerover', e => { const b = e.target.closest('.agent-bubble'); if (b) showReach(b.dataset.agent) })
  layer.addEventListener('pointerout', e => { if (!e.relatedTarget?.closest?.('.agent-bubble')) showReach(selected) })

  layer.addEventListener('pointerdown', e => {
    const bubble = e.target.closest('.agent-bubble'), part = e.target.closest('[data-ab]')?.dataset.ab
    if (!bubble || e.button !== 0) return
    e.stopPropagation()
    const name = bubble.dataset.agent
    if (part === 'arrow') return dragArrow(e, name, bubble)
    if (part === 'permissions') return
    // Drag the bubble to move it; a click selects it.
    e.preventDefault()
    const start = { x: e.clientX, y: e.clientY }, v = viewport.getBoundingClientRect(), r = bubble.getBoundingClientRect()
    const offset = { x: e.clientX - r.left, y: e.clientY - r.top }
    let moved = false
    const move = ev => {
      if (!moved && Math.hypot(ev.clientX - start.x, ev.clientY - start.y) < 4) return
      moved = true
      bubble.style.transform = ''
      bubble.classList.add('dragging')
      bubble.style.left = `${((ev.clientX - offset.x - v.left) / v.width * 100).toFixed(2)}%`
      bubble.style.top = `${((ev.clientY - offset.y - v.top) / v.height * 100).toFixed(2)}%`
      document.body.classList.toggle('agent-over-dock', overPrompt(ev))
    }
    const up = ev => {
      bubble.classList.remove('dragging')
      document.body.classList.remove('agent-over-dock')
      if (!ev) { lastKey = ''; renderBubbles(); return } // the drag was lost: put it back
      if (!moved) {
        // Selecting redraws the bubble, so the browser never sends it a dblclick: two quick clicks are counted here.
        const twice = tapped.name === name && performance.now() - tapped.at < 450
        tapped = twice ? { name: '', at: 0 } : { name, at: performance.now() }
        selected = twice || selected !== name ? name : null
        lastKey = ''; renderBubbles(); showReach(selected)
        if (twice) permissions(name)
        return
      }
      if (overPrompt(ev)) {
        // Dropped on the prompt panel: write to this agent (agent-chat.js) and put the bubble back.
        lastKey = ''; renderBubbles()
        window.dispatchEvent(new CustomEvent('plovane:address-agent', { detail: { agent: name } }))
        return
      }
      const x = (ev.clientX - offset.x - v.left) / v.width, y = (ev.clientY - offset.y - v.top) / v.height
      op('agent.configure', { agent: name, place: [Math.min(.95, Math.max(0, x)), Math.min(.95, Math.max(0, y))] }).then(() => wb.refresh()).catch(err => wb.toast(err.message, true))
    }
    followDrag(move, up)
  })
  layer.addEventListener('click', e => {
    const part = e.target.closest('[data-ab]')?.dataset.ab, bubble = e.target.closest('.agent-bubble')
    if (part === 'permissions' && bubble) permissions(bubble.dataset.agent)
  })

  // Whether a pointer is over the prompt panel, where dropping an agent addresses prompts to it.
  function overPrompt(ev) {
    const r = document.querySelector('.prompt-dock')?.getBoundingClientRect()
    return Boolean(r) && ev.clientX >= r.left && ev.clientX <= r.right && ev.clientY >= r.top && ev.clientY <= r.bottom
  }

  // The card under a point. Tiles drawn on top of a card don't carry its id, so go by geometry:
  // the smallest card whose box holds the point, or the section of a folder drawn as one.
  function cardAt(x, y) {
    let best = null, area = Infinity
    for (const n of $$('#blocks [data-block], #blocks .wb-section:has([data-section-go])')) {
      const r = n.getBoundingClientRect()
      if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom && r.width * r.height < area) { best = n; area = r.width * r.height }
    }
    return best
  }

  // Drag a line from the agent onto a card; dropping offers read or edit access to its folder or file.
  function dragArrow(e, name, bubble) {
    e.preventDefault()
    const v = viewport.getBoundingClientRect(), r = $('.ab-arrow', bubble).getBoundingClientRect()
    const from = { x: r.left + r.width / 2 - v.left, y: r.top + r.height / 2 - v.top }
    const path = $('path', link)
    link.classList.add('show')
    showReach(name)
    let target = null
    const move = ev => {
      const x = ev.clientX - v.left, y = ev.clientY - v.top, mid = (from.x + x) / 2
      path.setAttribute('d', `M${from.x},${from.y} C${mid},${from.y} ${mid},${y} ${x},${y}`)
      const hit = cardAt(ev.clientX, ev.clientY)
      if (hit !== target) { target?.classList.remove('link-target'); target = hit; target?.classList.add('link-target') }
    }
    const up = ev => {
      link.classList.remove('show')
      target?.classList.remove('link-target')
      showReach(selected)
      if (!target || !ev) return
      const block = blockById(target.dataset.block || $('[data-section-go]', target).dataset.sectionGo), filePath = pathOf(block)
      if (!filePath) { wb.toast(`${block?.name || 'That block'} has no files behind it. Drop the arrow on a folder or file.`, true); return }
      grantPopover(name, filePath, ev.clientX - v.left, ev.clientY - v.top)
    }
    followDrag(move, up)
    move(e)
  }

  function grantPopover(agent, path, x, y) {
    $('.grant-pop')?.remove()
    const current = accessOf(board().agents?.[agent] || {}, path)
    const pop = document.createElement('div')
    pop.className = 'grant-pop'
    pop.style.left = `${Math.min(x, viewport.clientWidth - 300)}px`
    pop.style.top = `${Math.min(y, viewport.clientHeight - 170)}px`
    pop.innerHTML = `<p>Give <b>${esc(agent)}</b> access to</p><code>${esc(path)}</code>
      <div class="gp-choices"><button data-mode="read" class="${current === 'read' ? 'current' : ''}"><b>Can read</b><small>See the code</small></button>
      <button data-mode="read-write" class="${current === 'read-write' ? 'current' : ''}"><b>Can edit</b><small>Read and change it</small></button></div>
      <button class="gp-cancel">Cancel</button>`
    viewport.append(pop)
    const close = () => { pop.remove(); document.removeEventListener('pointerdown', outside, true) }
    const outside = e => { if (!pop.contains(e.target)) close() }
    setTimeout(() => document.addEventListener('pointerdown', outside, true))
    pop.addEventListener('click', async e => {
      if (e.target.closest('.gp-cancel')) return close()
      const mode = e.target.closest('[data-mode]')?.dataset.mode
      if (!mode) return
      close()
      try {
        await op('agent.grant', { agent, path, mode }, true)
        await wb.refresh()
        lastKey = ''
        wb.toast(`${agent} ${mode === 'read-write' ? 'can now edit' : 'can now read'} ${path}`)
      } catch (err) { wb.toast(err.message, true) }
    })
  }

  // ======================================================================== Sheets =====
  const sheet = document.createElement('div')
  sheet.className = 'studio-sheet'
  sheet.hidden = true
  document.body.append(sheet)
  sheet.setAttribute('role', 'dialog')
  sheet.setAttribute('aria-modal', 'true')
  let returnTo = null // what had focus before the sheet opened
  const openSheet = () => { if (sheet.hidden) returnTo = document.activeElement; sheet.hidden = false }
  const closeSheet = () => { sheet.hidden = true; sheet.innerHTML = ''; if (returnTo?.isConnected) returnTo.focus(); returnTo = null }
  // Tab stays inside the open sheet.
  document.addEventListener('keydown', e => {
    if (e.key !== 'Tab' || sheet.hidden || document.querySelector('dialog[open]')) return
    const stops = $$('button, input, textarea, select', sheet).filter(n => !n.disabled && n.getClientRects().length)
    if (!stops.length) return
    const first = stops[0], last = stops[stops.length - 1], at = document.activeElement
    if (!sheet.contains(at) || (e.shiftKey ? at === first : at === last)) { e.preventDefault(); (e.shiftKey ? last : first).focus() }
  })
  sheet.addEventListener('pointerdown', e => { if (e.target === sheet) closeSheet() })

  let providerCache = null
  async function providers() {
    try { providerCache = (await wb.request('providers')).providers || [] } catch { providerCache = providerCache || [] }
    return providerCache
  }

  /**
   * Input: from ([number, number] | {name (string), place ([number, number])} | null)
   * Output: Promise<void>
   * Processing: The add-agent sheet: name, then the provider and key Plovane's AI runs it with. It opens with the name asked for, if any, and puts the agent where it was dropped, if it was.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function newAgent(from = null) {
    const { name: wanted = '', place = null } = Array.isArray(from) ? { place: from } : from || {}
    const list = await providers()
    const used = new Set(agents().map(a => a.name))
    let n = 1
    while (used.has(`agent-${n}`)) n++
    const state = { name: wanted.trim() || `agent-${n}`, connection: 'api', provider: list.find(p => p.configured && PROVIDERS.some(x => x.id === p.provider))?.provider || 'anthropic', place, added: '', keyless: false }
    openSheet()
    const draw = () => {
      const p = list.find(x => x.provider === state.provider) || {}
      sheet.innerHTML = `<form class="ss-card ss-new" aria-label="Add an AI agent">
        <header><span class="ss-badge">✦</span><div><h2>Add an AI agent</h2><p>It works on this board within the access you give it.</p></div>
          <button type="button" class="ss-close" data-ss="close" aria-label="Close">×</button></header>
        <label class="ss-field"><span>Name</span><input name="name" value="${esc(state.name)}" autocomplete="off" spellcheck="false" maxlength="40" required ${state.added ? 'readonly' : ''}>
          <small>Letters, numbers and dashes. You will see it on the board and in its activity.</small></label>
        <div class="ss-field"><span>Provider</span><small>Plovane runs the AI for you with your Claude, DeepSeek or OpenAI key.</small><div class="ss-seg">${PROVIDERS.map(x => `<button type="button" data-provider="${x.id}" class="${state.provider === x.id ? 'on' : ''}">${esc(x.label)}</button>`).join('')}</div></div>
        <label class="ss-field"><span>${esc(providerLabel(state.provider))} API key</span><input name="key" type="password" autocomplete="off" spellcheck="false"
          placeholder="${p.configured ? 'Saved on this Mac. Paste a new key to replace it.' : 'Paste your key'}">
          <small>Kept in ~/.plovane/keys.json on this computer, readable only by you. Never shown again.</small></label>
        ${state.added ? `<p class="ss-warn" role="alert">${esc(state.added)} was added, but its setup did not finish. Fix the problem and press Finish setup.</p>` : state.keyless ? `<p class="ss-warn" role="alert">There is no ${esc(providerLabel(state.provider))} key yet, so ${esc(state.name)} can't answer. Paste one above, or add the agent now and the key later.</p>` : ''}
        <footer><button type="button" class="ss-ghost" data-ss="close">Cancel</button><button type="submit" class="ss-primary">${state.added ? 'Finish setup' : state.keyless ? 'Add without a key' : 'Add agent'}</button></footer>
      </form>`
      $('input[name=name]', sheet).focus()
    }
    draw()
    sheet.onclick = e => {
      const t = e.target.closest('button')
      if (!t) return
      if (t.dataset.ss === 'close') return closeSheet()
      const nameInput = $('input[name=name]', sheet)
      if (nameInput) state.name = nameInput.value
      if (t.dataset.provider) { state.provider = t.dataset.provider; state.keyless = false; draw() }
    }
    sheet.onsubmit = async e => {
      e.preventDefault()
      const form = e.target, name = form.name.value.trim().replace(/\s+/g, '-')
      if (!/^[A-Za-z0-9][\w-]{0,39}$/.test(name)) { wb.toast('Use letters, numbers and dashes for the name.', true); return }
      if (/^(atlas|whiteboard|plovane|all|user)$/i.test(name)) { wb.toast(`${name} is a name Plovane uses itself (Atlas answers to it), so an agent can't have it. Choose another one.`, true); return }
      if (!state.added && used.has(name)) { wb.toast(`There is already an agent called ${name}.`, true); return }
      const key = form.key?.value.trim(), submit = $('.ss-primary', form)
      if (!key && !state.keyless && !list.find(p => p.provider === state.provider)?.configured) { Object.assign(state, { name, keyless: true }); draw(); $('input[name=key]', sheet).focus(); return }
      submit.disabled = true
      try {
        if (!state.added) { await command(`/agent add ${quote(name)}`); Object.assign(state, { name, added: name }) }
        if (key) await wb.request(`providers/${state.provider}/key`, { method: 'POST', body: JSON.stringify({ key }) })
        await op('agent.configure', { agent: name, connection: 'api', provider: state.provider, ...(state.place ? { place: state.place } : {}) })
        if (key) wb.loadProviders()
        await wb.refresh()
        selected = name
        lastKey = ''
        permissions(name, { created: true })
      } catch (err) {
        wb.toast(err.message, true)
        if (!state.added) { submit.disabled = false; return }
        draw() // the agent exists now: keep the sheet open to finish it
        $('input[name=key]', sheet).value = key || ''
        wb.refresh()
      }
    }
  }

  // -- Permissions: instructions, files and folders, who can approve access --------------------
  const EXAMPLES = ['Only change files I gave you edit access to.', 'Ask before deleting anything.', 'Write a test for every change.', 'Follow the style already in the file.']
  let fileCache = null
  async function folderOptions() {
    if (!fileCache) {
      try { fileCache = ((await op('file.list', {})).result || {}).files?.map(f => f.path) || [] } catch { fileCache = [] }
    }
    const folders = new Set()
    fileCache.forEach(p => { const parts = p.split('/'); for (let i = 1; i < parts.length; i++) folders.add(parts.slice(0, i).join('/')) })
    return [...[...folders].sort().map(p => ({ path: p, folder: true })), ...fileCache.map(p => ({ path: p, folder: false }))]
  }

  async function permissions(name, { created = false } = {}) {
    const a = board().agents?.[name]
    if (!a) return
    const draft = {
      instructions: a.instructions || '',
      grants: (a.grants || []).map(g => ({ path: g.path, mode: g.mode })),
      approvers: [...(a.approvers || [])],
      who: (a.approvers || []).length ? 'team' : 'me',
      picking: false, query: '',
    }
    const options = await folderOptions()
    openSheet()
    const via = connectionOf(a, true).text
    const draw = (focusSel) => {
      const matches = options.filter(o => !draft.query || o.path.toLowerCase().includes(draft.query.toLowerCase())).slice(0, 40)
      sheet.innerHTML = `<form class="ss-card ss-perm" aria-label="${esc(name)} permissions">
        <header><span class="ss-avatar" style="--hue:${hueOf(name)}">${esc(initials(name))}</span><div><h2>${esc(name)}</h2><p>${esc(via)}</p></div>
          <button type="button" class="ss-close" data-ss="close" aria-label="Close">×</button></header>
        ${created ? '<div class="ss-hello">Tell it what to do, then choose what it may touch. You can change this any time with the + on its bubble.</div>' : ''}
        <section class="ss-section"><h3><span>1</span>Instructions</h3>
          <textarea name="instructions" rows="4" maxlength="4000" placeholder="What should ${esc(name)} work on? What should it never do?">${esc(draft.instructions)}</textarea>
          <div class="ss-chips">${EXAMPLES.map(x => `<button type="button" class="ss-chip" data-example="${esc(x)}">+ ${esc(x)}</button>`).join('')}</div></section>
        <section class="ss-section"><h3><span>2</span>Files and folders it can access</h3>
          ${draft.grants.length ? `<ul class="ss-grants">${draft.grants.map((g, i) => `<li><span class="ss-gicon">${g.path === '.' ? '◎' : options.find(o => o.path === g.path)?.folder === false ? '▧' : '▰'}</span>
            <code>${esc(g.path === '.' ? 'Whole project' : g.path)}</code>
            <div class="ss-seg small">${[['read', 'Can read'], ['read-write', 'Can edit'], ['none', 'Blocked']].map(([m, l]) => `<button type="button" data-grant="${i}" data-mode="${m}" class="${g.mode === m ? 'on' : ''}">${l}</button>`).join('')}</div>
            <button type="button" class="ss-x" data-remove="${i}" aria-label="Remove ${esc(g.path)}">×</button></li>`).join('')}</ul>`
            : '<p class="ss-empty">Nothing yet. It can\'t read or change any file.</p>'}
          ${draft.picking ? `<div class="ss-picker"><input name="query" placeholder="Search folders and files" value="${esc(draft.query)}" autocomplete="off">
            <div class="ss-options"><button type="button" data-pick="."><span>◎</span>Whole project</button>${matches.map(o => `<button type="button" data-pick="${esc(o.path)}"><span>${o.folder ? '▰' : '▧'}</span>${esc(o.path)}</button>`).join('')}</div></div>`
            : '<button type="button" class="ss-add" data-ss="pick">+ Add a folder or file</button>'}
          <p class="ss-tip">Tip: drag the ↗ arrow on its bubble onto any folder or file on the board.</p></section>
        <section class="ss-section"><h3><span>3</span>Who can give it access</h3>
          <div class="ss-radio"><label><input type="radio" name="who" value="me" ${draft.who === 'me' ? 'checked' : ''}><span><b>Only me</b><small>Only you can change what it may touch.</small></span></label>
          <label><input type="radio" name="who" value="team" ${draft.who === 'team' ? 'checked' : ''}><span><b>Me and teammates I choose</b><small>Teammates can approve once this board is shared. Agents never can.</small></span></label></div>
          ${draft.who === 'team' ? `<div class="ss-people">${draft.approvers.map((p, i) => `<span class="ss-person">${esc(p)}<button type="button" data-unperson="${i}" aria-label="Remove ${esc(p)}">×</button></span>`).join('')}
            <input name="person" placeholder="Name or email, then Enter" autocomplete="off"></div>` : ''}</section>
        <footer><button type="button" class="ss-ghost" data-ss="close">Cancel</button><button type="submit" class="ss-primary">Save</button></footer>
      </form>`
      if (focusSel) { const el = $(focusSel, sheet); if (el) { el.focus(); if (el.setSelectionRange && el.value) el.setSelectionRange(el.value.length, el.value.length) } }
    }
    const keep = () => { const t = $('textarea[name=instructions]', sheet); if (t) draft.instructions = t.value }
    draw()
    sheet.oninput = e => {
      if (e.target.name === 'query') { draft.query = e.target.value; keep(); draw('input[name=query]') }
      if (e.target.name === 'who') { keep(); draft.who = e.target.value; draw() }
    }
    sheet.onkeydown = e => {
      if (e.target.name === 'person' && e.key === 'Enter') {
        e.preventDefault()
        const v = e.target.value.trim()
        if (v && !draft.approvers.some(x => x.toLowerCase() === v.toLowerCase())) draft.approvers.push(v)
        keep(); draw('input[name=person]')
      }
      if (e.target.name === 'query' && e.key === 'Escape') { e.preventDefault(); draft.picking = false; draft.query = ''; keep(); draw() }
    }
    sheet.onclick = e => {
      const t = e.target.closest('button')
      if (!t) return
      keep()
      const d = t.dataset
      if (d.ss === 'close') return closeSheet()
      if (d.example) { draft.instructions = (draft.instructions.trim() ? draft.instructions.trim() + '\n' : '') + d.example; draw('textarea[name=instructions]') }
      if (d.ss === 'pick') { draft.picking = true; draw('input[name=query]') }
      if (d.pick) { if (!draft.grants.some(g => g.path === d.pick)) draft.grants.push({ path: d.pick, mode: 'read' }); draft.picking = false; draft.query = ''; draw() }
      if (d.grant) { draft.grants[Number(d.grant)].mode = d.mode; draw() }
      if ((d.remove || d.unperson) && e.detail > 1) return  // named by its place, so the second press of a double click would remove the next one
      if (d.remove) { draft.grants.splice(Number(d.remove), 1); draw() }
      if (d.unperson) { draft.approvers.splice(Number(d.unperson), 1); draw() }
    }
    sheet.onsubmit = async e => {
      e.preventDefault()
      keep()
      const submit = $('.ss-primary', sheet)
      submit.disabled = true
      const before = new Map((a.grants || []).map(g => [g.path, g.mode])), after = new Map(draft.grants.map(g => [g.path, g.mode]))
      try {
        await op('agent.configure', { agent: name, instructions: draft.instructions, approvers: draft.who === 'team' ? draft.approvers : [] })
        for (const [path] of before) if (!after.has(path)) await op('agent.revoke', { agent: name, path }, true)
        for (const [path, mode] of after) if (before.get(path) !== mode) await op('agent.grant', { agent: name, path, mode }, true)
        await wb.refresh()
        lastKey = ''
        closeSheet()
        wb.toast(`${name}'s permissions saved`)
      } catch (err) { submit.disabled = false; wb.toast(err.message, true) }
    }
  }

  // ======================================================================== Wiring =====
  renderBubbles()
  presencePoll.start()
  window.PlovaneStudio = { newAgent, permissions, close: closeSheet, hueOf, initials, refresh: () => { lastKey = ''; renderBubbles() } }
})()
