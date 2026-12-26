// Agent studio: an icon palette you drag onto the board, AI agents as faces under the side nav,
// a setup sheet (Plovane's AI with your API key), and a permissions sheet (instructions, files and folders, who can
// approve access). Drag an agent's arrow onto any card to give it access to that folder or file.
// Drop a face on the prompt panel to write your prompts to that agent (agent-chat.js).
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
  /**
   * Input: a (object: an agent)
   * Output: {state (string), about (string), dot (string: classes of its dot)}
   * Processing: What an agent is doing now and one line about it, for its card, its permissions sheet and screen readers. It is working when the server has a request of its open (presence) or its status light says so (a run with the person's key).
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function statusOf(a) {
    const p = liveOf(a.name), light = (wb.board?.widgets || []).find(w => w.auto && w.id === `agent:${a.name}`), runs = a.connection === 'api' ? `Runs with ${providerLabel(a.provider) || 'your API key'}` : ''
    if (p?.busy || light?.state === 'working') return { state: 'Working now', about: (light?.state === 'working' && light.text !== 'working' && light.text) || p?.doing || runs, dot: 'on live' }
    if (p?.online) return { state: 'Online', about: p.doing ? `Last: ${p.doing}` : runs, dot: 'on live' }
    if (light?.state === 'failed') return { state: 'Its last run failed', about: runs, dot: 'seen' }
    if (a.name === 'plovane') return { state: 'Idle', about: 'Atlas, Plovane\'s own whiteboard AI. It draws the board from the code.', dot: 'on' }
    if (runs) return { state: 'Ready', about: p ? `${runs} · last active ${ago(p.since)}` : runs, dot: 'on' }
    if (p) return { state: 'Offline', about: `Last seen ${ago(p.since)}${p.doing ? `: ${p.doing}` : ''}`, dot: 'seen' }
    return { state: 'Not connected', about: 'No AI works as this agent yet.', dot: '' }
  }
  const presencePoll = presencePoller({
    get: signal => wb.request ? wb.request('agents/presence', { signal }) : Promise.reject(new Error('no server')),
    onData: d => { presence = { list: d.presence || {}, at: Date.now(), active: d.active_seconds || 90 }; renderBubbles(); document.dispatchEvent(new CustomEvent('plovane:presence')) },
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
  /**
   * Input: a (object: an agent)
   * Output: {where (string), can (string), mode (string)}[]
   * Processing: Every place an agent was given or is kept out of, the whole project first, then by path. Atlas draws the whiteboard and the server refuses it every change to project files (engine.py), so its files say "Can read" whatever was given.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function reachOf(a) {
    const atlas = a.name === 'plovane', can = { 'read-write': 'Can edit', read: 'Can read', none: 'Blocked' }
    const files = [...(a.grants || [])].sort((x, y) => (y.path === '.') - (x.path === '.') || String(x.path).localeCompare(y.path)).map(g => ({ where: g.path === '.' ? 'Whole project' : g.path, mode: atlas && g.mode === 'read-write' ? 'read' : g.mode }))
    const areas = (a.regions || []).map(r => ({ where: `The board, area ${r.area.join(',')}`, mode: r.mode }))
    return [...(atlas ? [{ where: 'The whiteboard', mode: 'read-write' }] : []), ...files, ...areas].map(x => ({ ...x, can: can[x.mode] || x.mode }))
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

  const RELEASED_NEAR = 60 // px: how far a quick mouse gets between its last held move and its release

  /**
   * Input: start (PointerEvent: the press), move ((PointerEvent) => void), end ((PointerEvent | null) => void)
   * Output: void
   * Processing: Follow the pointer until its button is released: end gets the release, or null when the drag was lost (the page never saw the release and the pointer comes back somewhere else, a cancelled pointer, the window losing focus), so nothing keeps following the mouse.
   *   Letting go in the middle of a quick move, the browser can send a move with no button held before the release: that close to the last held one, it is the release.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function followDrag(start, move, end) {
    let held = start
    const stop = last => {
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', stop)
      window.removeEventListener('pointercancel', lost)
      window.removeEventListener('blur', lost)
      end(last)
    }
    const lost = () => stop(null)
    const onMove = ev => {
      if (ev.buttons & 1) { held = ev; move(ev) } else stop(Math.hypot(ev.clientX - held.clientX, ev.clientY - held.clientY) <= RELEASED_NEAR ? ev : null)
    }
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
    followDrag(e, move, up)
  })

  // Enter, Space or a screen reader press a button with no pointer (detail 0): the same as a click with the mouse, in the middle of the board.
  palette.addEventListener('click', e => {
    const item = e.target.closest('.sp-item')
    if (!item || e.detail !== 0) return
    const v = viewport.getBoundingClientRect()
    drop(item.dataset.kind, v.left + v.width / 2, v.top + v.height / 2, item)
  })

  /**
   * Input: kind (string), x (number), y (number), back (HTMLElement | null: the button pressed from the keyboard)
   * Output: void
   * Processing: Open what adds this kind at that place: the new agent's sheet, or a name box, which gives the keyboard back to the button when it closes.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function drop(kind, x, y, back = null) {
    const v = viewport.getBoundingClientRect()
    const place = [Math.min(.92, Math.max(.02, (x - v.left) / v.width)), Math.min(.9, Math.max(.04, (y - v.top) / v.height))]
    if (kind === 'agent') return newAgent(place)
    namePopover(kind, x - v.left, y - v.top, back)
  }

  // A small name box where something was dropped; Enter creates it inside the block you are looking at. A name the server
  // refuses stays in the box with the reason, and it is sent once however often Enter is pressed. An API key is not sent.
  function namePopover(kind, x, y, back = null) {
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
    const close = () => {
      if (sending) return
      const typing = box.contains(document.activeElement)
      box.remove()
      if (typing) back?.focus()
    }
    input.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); close() } })
    input.addEventListener('blur', () => setTimeout(() => { if (!box.contains(document.activeElement)) close() }, 150))
    box.addEventListener('submit', async e => {
      e.preventDefault()
      const name = input.value.trim()
      if (sending) return
      if (!name || window.PlovaneSecretBox?.takeFrom?.(input)) return close()
      const focus = blockById(wb.realBlock(wb.focus))
      const folder = focus && ['folder', 'service', 'server'].includes(focus.kind) && focus.path ? focus.path.replace(/\/$/, '') : ''
      const inside = focus && ['folder', 'group', 'service', 'server'].includes(focus.kind) ? ` --inside ${quote(focus.id)}` : ''
      const text = kind === 'folder' ? `/folder create ${quote(folder ? `${folder}/${name}` : name, !folder)}`
        : kind === 'file' ? `/file create ${quote(folder ? `${folder}/${name}` : name, !folder)}`
          : `/block add ${kind} ${quote(name)}${inside}`
      sending = input.readOnly = true
      const refused = await wb.commandProblem(text, ['folder', 'file'].includes(kind) ? null : { op: 'block.add', args: { kind, name, ...(inside ? { inside: focus.id } : {}) } })
      sending = input.readOnly = false
      if (!refused) return close()
      why.textContent = refused
      why.hidden = false
      box.style.top = `${Math.max(8, Math.min(y, viewport.clientHeight - box.offsetHeight - 12))}px`
      input.focus()
    })
  }

  // ======================================================================== Agents =====
  // They stand under the side nav (side-nav.js): the first three as faces, the others in the list the + opens.
  const FACES = 3
  const row = document.createElement('div')
  row.className = 'agent-row'
  row.setAttribute('role', 'group')
  row.setAttribute('aria-label', 'Agents')
  row.innerHTML = '<button class="agents-more" aria-expanded="false" hidden>+</button><div class="agent-rest" role="group" aria-label="More agents" hidden></div>'
  $('#nav-foot').prepend(row)
  const more = $('.agents-more', row), rest = $('.agent-rest', row)
  const link = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
  link.classList.add('agent-link')
  link.innerHTML = '<defs><marker id="agent-link-head" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z"/></marker></defs><path/>'
  document.body.append(link) // it runs from the nav to the board
  let selected = null
  let tapped = { name: '', at: 0 }  // the last agent clicked, and when

  /**
   * Input: none
   * Output: Set<string>
   * Processing: The agents working right now, from the board's automatic status widgets (one per busy agent).
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  const workingNow = () => new Set((wb.board?.widgets || []).filter(w => w.auto && w.state === 'working' && String(w.id).startsWith('agent:')).map(w => w.label))
  const PLACES = 5 // how many places a card lists; the permissions sheet has them all
  const write = (n, html) => { if (n.drawn !== html) n.innerHTML = n.drawn = html }

  /**
   * Input: none
   * Output: void
   * Processing: Draw the board's agents, three as faces and the rest in the + list. Pointing at one opens its card: its status, what it is doing and what it may read or edit. Each keeps its element and only what changed is redrawn, so a board that is read again does not blink an open card or take the keyboard off its buttons.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function renderBubbles() {
    const list = agents(), busy = workingNow(), had = new Map($$('.agent-bubble', row).map(n => [n.dataset.agent, n]))
    for (const [name, n] of had) if (!list.some(a => a.name === name)) n.remove()
    list.forEach((a, i) => {
      const now = statusOf(a), reach = reachOf(a), over = reach.length - PLACES
      let n = had.get(a.name)
      if (!n) { n = document.createElement('div'); n.className = 'agent-bubble'; n.dataset.agent = a.name; n.style.setProperty('--hue', hueOf(a.name)) }
      const home = i < FACES ? row : rest, before = home.children[i < FACES ? i : i - FACES] || null
      if (before !== n) home.insertBefore(n, before)
      n.classList.toggle('selected', selected === a.name)
      n.classList.toggle('working', busy.has(a.name))
      const dot = `<i class="ab-dot ${now.dot}"></i>`, says = `${a.name}: ${now.state}, ${reach.map(x => `${x.where}: ${x.can}`).join(', ') || 'No access yet'}`
      if (!n.firstChild) n.innerHTML = `
        <button class="ab-avatar" data-ab="select"></button>
        <div class="ab-more"><div class="ab-label"></div><div class="ab-info"></div>
        <button class="ab-plus" data-ab="permissions" title="Permissions, instructions and access" aria-label="Edit ${esc(a.name)}'s permissions">+</button>
        <button class="ab-arrow" data-ab="arrow" title="Drag onto a folder or file to give access" aria-label="Drag to give ${esc(a.name)} access">↗</button></div>`
      const face = $('.ab-avatar', n)
      if (face.getAttribute('aria-label') !== says) face.setAttribute('aria-label', says)
      write(face, `${esc(initials(a.name))}${dot}`)
      write($('.ab-label', n), `<b>${esc(a.name)}</b><small class="ab-state">${dot}${esc(now.state)}</small>`)
      write($('.ab-info', n), `${now.about ? `<p class="ab-about">${esc(now.about)}</p>` : ''}
          <ul class="ab-reach" aria-label="What it can access">${reach.slice(0, PLACES).map(x => `<li data-mode="${esc(x.mode)}"><span>${esc(x.where)}</span><em>${esc(x.can)}</em></li>`).join('') || '<li><span>No access to any file yet</span></li>'}${over > 0 ? `<li class="ab-rest-of"><span>and ${over} more ${over === 1 ? 'place' : 'places'}</span></li>` : ''}</ul>`)
    })
    const left = Math.max(0, list.length - FACES), said = `${left} more ${left === 1 ? 'agent' : 'agents'}`
    row.hidden = !list.length
    more.hidden = !left
    more.title = said
    more.setAttribute('aria-label', said)
    if (!left) showRest(false)
    fitNames()
  }

  /**
   * Input: open (boolean)
   * Output: void
   * Processing: Open or close the list of the agents that have no face in the row. It stays under the top bar and scrolls when there are many.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function showRest(open) {
    if (rest.hidden !== open) return
    const inside = rest.contains(document.activeElement)
    rest.hidden = !open
    more.setAttribute('aria-expanded', open)
    if (open) fitRest()
    else if (inside) more.focus()
  }
  const fitRest = () => { if (!rest.hidden) rest.style.maxHeight = `${Math.max(90, Math.round(row.getBoundingClientRect().top - $('.topbar').getBoundingClientRect().bottom - 20))}px` }
  more.addEventListener('click', () => showRest(rest.hidden))
  document.addEventListener('pointerdown', e => { if (!row.contains(e.target) && !sheet.contains(e.target)) showRest(false) }, true)
  row.addEventListener('wheel', e => { if (e.target.closest('.ab-more, .agent-rest')) e.stopPropagation() }, { passive: true }) // they scroll; the board under them does not zoom

  /**
   * Input: none
   * Output: void
   * Processing: Keep the card that opens over a face inside the window, or left of the open detail panel: it moves left as far as it has to, and scrolls when there is little room between the face and the top bar.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function fitNames() {
    const end = innerWidth - 8, top = $('.topbar').getBoundingClientRect().bottom + 8
    for (const n of row.querySelectorAll(':scope > .agent-bubble')) {
      const name = $('.ab-more', n), over = n.getBoundingClientRect().left + name.offsetWidth - end
      name.style.left = over > 0 ? `${-Math.round(over)}px` : ''
      name.style.maxHeight = `${Math.max(90, Math.floor(n.getBoundingClientRect().top - top))}px`
    }
  }

  /**
   * Input: none
   * Output: void
   * Processing: Hide the tool palette while the board is so low (the CLI open in a small window, the "Not connected" line) that it would lie over a button of the bars at the top.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function fitPalette() {
    const p = palette.getBoundingClientRect(), over = $$('.wb-tabs button, #focus-bar button').some(b => {
      const r = b.getBoundingClientRect()
      return r.width > 1 && r.height > 1 && r.left < p.right && r.right > p.left && r.top < p.bottom && r.bottom > p.top
    })
    palette.classList.toggle('no-room', over)
  }
  // Again when the board, or a bar at its top, changes size.
  let fitQueued = false
  const fitSoon = () => { if (!fitQueued) { fitQueued = true; requestAnimationFrame(() => { fitQueued = false; fitPalette(); fitNames(); fitRest() }) } }
  const fitWatch = new ResizeObserver(fitSoon)
  for (const n of [viewport, $('#focus-bar'), row]) if (n) fitWatch.observe(n)
  for (const kind of ['plovane:bars', 'plovane:dock', 'plovane:invite', 'plovane:nav']) document.addEventListener(kind, fitSoon)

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
  row.addEventListener('pointerover', e => { const b = e.target.closest('.agent-bubble'); if (b) showReach(b.dataset.agent) })
  row.addEventListener('pointerout', e => { if (!e.relatedTarget?.closest?.('.agent-bubble')) showReach(selected) })

  row.addEventListener('pointerdown', e => {
    e.stopPropagation() // with the nav closed the row is on the board, which this must not drag
    const bubble = e.target.closest('.agent-bubble'), part = e.target.closest('[data-ab]')?.dataset.ab
    if (!bubble || e.button !== 0) return
    const name = bubble.dataset.agent
    if (part === 'arrow') return dragArrow(e, name, bubble)
    if (part !== 'select') return
    // A click selects the agent; dragged onto the prompt panel, its face makes it the one you write to.
    e.preventDefault()
    const face = $('.ab-avatar', bubble), r = face.getBoundingClientRect(), start = { x: e.clientX, y: e.clientY }
    let ghost = null
    const move = ev => {
      if (!ghost && Math.hypot(ev.clientX - start.x, ev.clientY - start.y) < 4) return
      if (!ghost) {
        ghost = face.cloneNode(true)
        ghost.classList.add('agent-ghost')
        ghost.style.setProperty('--hue', hueOf(name))
        ghost.setAttribute('aria-hidden', 'true')
        document.body.append(ghost)
        bubble.classList.add('dragging')
      }
      ghost.style.transform = `translate(${r.left + ev.clientX - start.x}px,${r.top + ev.clientY - start.y}px)`
      document.body.classList.toggle('agent-over-dock', overPrompt(ev))
    }
    const up = ev => {
      ghost?.remove()
      bubble.classList.remove('dragging')
      document.body.classList.remove('agent-over-dock')
      if (bubble.contains(document.activeElement)) document.activeElement.blur() // or its name would stay open
      if (!ev) return
      if (ghost) {
        // Dropped on the prompt panel: write to this agent (agent-chat.js).
        if (overPrompt(ev)) window.dispatchEvent(new CustomEvent('plovane:address-agent', { detail: { agent: name } }))
        return
      }
      const twice = tapped.name === name && performance.now() - tapped.at < 450
      tapped = twice ? { name: '', at: 0 } : { name, at: performance.now() }
      selected = twice || selected !== name ? name : null
      renderBubbles(); showReach(selected)
      if (twice) permissions(name)
    }
    followDrag(e, move, up)
  })
  row.addEventListener('click', e => {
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
    const from = { x: r.left + r.width / 2, y: r.top + r.height / 2 }
    const path = link.lastElementChild // the first path is the arrowhead's
    link.classList.add('show')
    showRest(false) // the folder can be under the list
    showReach(name)
    let target = null
    const move = ev => {
      const x = ev.clientX, y = ev.clientY, mid = (from.x + x) / 2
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
    followDrag(e, move, up)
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
  const LONG_WAIT = 15000 // as whiteboard.js askText
  let returnTo = null // what had focus before the sheet opened
  let opening = 0 // goes up with every sheet asked for or closed: work that ends later sees whether its own sheet is still there
  let held = false // adding or saving: closing the sheet would look like it stopped that
  let unsaved = null // the open sheet's own check for changes that closing it would lose; null when it has none
  const openSheet = () => { if (sheet.hidden) returnTo = document.activeElement; held = working.on = false; unsaved = null; clearTimeout(working.long); sheet.hidden = false }
  const closeSheet = () => { opening++; held = working.on = false; unsaved = null; clearTimeout(working.long); sheet.hidden = true; sheet.innerHTML = ''; if (returnTo?.isConnected) returnTo.focus(); returnTo = null }
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Cancel, ×, Escape, Back and a click beside the sheet: close it, after a question when changes in it would be lost. It stays while it adds or saves; closed after a long wait the save carries on, so nothing is asked.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function leaveSheet() {
    if (held) return
    const turn = opening
    if (!working.on && unsaved?.() && !await wb.askConfirm('Discard your unsaved changes?', 'The changes in this sheet are not saved.', { ok: 'Discard changes', cancel: 'Keep editing' })) return
    if (turn === opening) closeSheet()
  }

  /**
   * Input: on (boolean)
   * Output: void
   * Processing: While the open sheet adds or saves, nothing in it can be changed, it says it can't be stopped, and it stays open, as the app's other dialogs do. After LONG_WAIT ms it can be closed and the work carries on.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function working(on) {
    clearTimeout(working.long)
    held = working.on = on
    const form = $('form', sheet)
    if (!form) return
    const footer = $('footer', form), cancel = $('.ss-ghost', footer), note = $('.ss-working', footer)
    if (on) working.from = document.activeElement
    for (const part of form.children) if (part !== footer) part.inert = on
    $('.ss-primary', footer).disabled = cancel.disabled = on
    cancel.textContent = 'Cancel'
    note.textContent = on ? 'Working… this can’t be stopped.' : ''
    if (on) working.long = setTimeout(() => { held = false; cancel.disabled = false; cancel.textContent = 'Close'; note.textContent = 'Still working. You can close this; it carries on.' }, LONG_WAIT)
    else if (working.from?.isConnected && !form.contains(document.activeElement)) working.from.focus()
  }
  // Tab stays inside the open sheet.
  document.addEventListener('keydown', e => {
    if (e.key !== 'Tab' || sheet.hidden || document.querySelector('dialog[open]')) return
    const stops = $$('button, input, textarea, select', sheet).filter(n => !n.disabled && n.getClientRects().length)
    if (!stops.length) return
    const first = stops[0], last = stops[stops.length - 1], at = document.activeElement
    if (!sheet.contains(at) || (e.shiftKey ? at === first : at === last)) { e.preventDefault(); (e.shiftKey ? last : first).focus() }
  })
  // A click beside the sheet leaves it: pressed and let go there, so text selected out of the sheet does not. On the click, since the press itself would take the keyboard away from a question again.
  let beside = false
  sheet.addEventListener('pointerdown', e => { beside = e.target === sheet })
  sheet.addEventListener('pointerup', e => { if (e.target !== sheet) beside = false })
  sheet.addEventListener('click', e => { if (beside && e.target === sheet) leaveSheet() })

  let providerCache = null
  async function providers() {
    try { providerCache = (await wb.request('providers')).providers || [] } catch { providerCache = providerCache || [] }
    return providerCache
  }

  /**
   * Input: from ([number, number] | {name (string), place ([number, number])} | null)
   * Output: Promise<void>
   * Processing: The add-agent sheet: name, then the provider and key Plovane's AI runs it with. It opens with the name asked for, if any, and puts the agent where it was dropped, if it was. Adding can't be cancelled half way; a sheet closed after a long wait doesn't come back. An API key typed as the name is not sent.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function newAgent(from = null) {
    const { name: wanted = '', place = null } = Array.isArray(from) ? { place: from } : from || {}, turn = ++opening
    const list = await providers()
    if (turn !== opening) return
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
        <footer><p class="ss-working" role="status"></p><button type="button" class="ss-ghost" data-ss="close">Cancel</button><button type="submit" class="ss-primary">${state.added ? 'Finish setup' : state.keyless ? 'Add without a key' : 'Add agent'}</button></footer>
      </form>`
      $('input[name=name]', sheet).focus()
    }
    draw()
    sheet.onclick = e => {
      const t = e.target.closest('button')
      if (!t) return
      if (t.dataset.ss === 'close') return leaveSheet()
      const nameInput = $('input[name=name]', sheet)
      if (nameInput) state.name = nameInput.value
      if (t.dataset.provider) { state.provider = t.dataset.provider; state.keyless = false; draw() }
    }
    sheet.onsubmit = async e => {
      e.preventDefault()
      const form = e.target, name = form.name.value.trim().replace(/\s+/g, '-')
      if (window.PlovaneSecretBox?.refuseKey?.(name)) return
      if (!/^[A-Za-z0-9][\w-]{0,39}$/.test(name)) { wb.toast('Use letters, numbers and dashes for the name.', true); return }
      if (/^(atlas|whiteboard|plovane|all|user)$/i.test(name)) { wb.toast(`${name} is a name Plovane uses itself (Atlas answers to it), so an agent can't have it. Choose another one.`, true); return }
      if (!state.added && used.has(name)) { wb.toast(`There is already an agent called ${name}.`, true); return }
      const key = form.key?.value.trim()
      if (!key && !state.keyless && !list.find(p => p.provider === state.provider)?.configured) { Object.assign(state, { name, keyless: true }); draw(); $('input[name=key]', sheet).focus(); return }
      working(true)
      try {
        if (!state.added) { await command(`/agent add ${quote(name)}`); Object.assign(state, { name, added: name }) }
        if (key) await wb.request(`providers/${state.provider}/key`, { method: 'POST', body: JSON.stringify({ key }) })
        await op('agent.configure', { agent: name, connection: 'api', provider: state.provider, ...(state.place ? { place: state.place } : {}) })
        if (key) wb.loadProviders()
        await wb.refresh()
        if (turn !== opening) { renderBubbles(); wb.toast(`${name} was added.`); return }
        selected = name
        await permissions(name, { created: true })
      } catch (err) {
        wb.toast(err.message, true)
        if (state.added) wb.refresh()
        if (!state.added || turn !== opening) return
        draw() // the agent exists now: keep the sheet open to finish it
        $('input[name=key]', sheet).value = key || ''
      } finally { if (turn === opening) working(false) }
    }
  }

  // -- Permissions: instructions, files and folders, who can approve access --------------------
  const EXAMPLES = ['Only change files I gave you edit access to.', 'Ask before deleting anything.', 'Write a test for every change.', 'Follow the style already in the file.']
  let fileCache = [] // the last list read, for when a new one can't be
  /**
   * Input: none
   * Output: Promise<{path (string), folder (boolean)}[]>
   * Processing: The project's folders and files as they are now; when they can't be read, says why and gives the last ones read.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function folderOptions() {
    try { fileCache = ((await op('file.list', {})).result || {}).files?.map(f => f.path) || [] } catch (err) { wb.toast(err.message, true) }
    const folders = new Set()
    fileCache.forEach(p => { const parts = p.split('/'); for (let i = 1; i < parts.length; i++) folders.add(parts.slice(0, i).join('/')) })
    return [...[...folders].sort().map(p => ({ path: p, folder: true })), ...fileCache.map(p => ({ path: p, folder: false }))]
  }

  const bare = g => String(g.path).replace(/^\/+|\/+$/g, '')
  /**
   * Input: grants ({path (string), mode (string)}[] | undefined: an agent's, as the server has them)
   * Output: Map<string, string> (path: mode)
   * Processing: One row per folder or file, meaning what the server takes them to mean (Context.access in engine.py): slashes around a path don't count, "" is the whole project like "." but gives way to it, and the first of two for one path wins.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function accessRows(grants) {
    const rows = new Map(), all = (grants || []).map(g => ({ path: bare(g), mode: g.mode }))
    for (const g of [...all.filter(g => g.path), ...all.filter(g => !g.path)]) if (!rows.has(g.path || '.')) rows.set(g.path || '.', g.mode)
    return rows
  }
  // The server lets the first of two paths of one length win, and "." is as long as a one-letter name: Save sends the whole
  // project after such a row, and the sheet shows it before, so the order shown is the same after a Save.
  const oneLetter = g => { const path = bare(g); return path !== '.' && [...path].length === 1 }
  const wholeProject = (grants, first) => !grants.some(oneLetter) ? [...grants]
    : [...grants].sort((a, b) => first ? (b.path === '.') - (a.path === '.') : (a.path === '.') - (b.path === '.'))
  const listed = rows => wholeProject([...rows].map(([path, mode]) => ({ path, mode })), true)
  const sameAccess = (a, b) => a.size === b.size && [...a].every(([path, mode]) => b.get(path) === mode)
  /**
   * Input: opened, wanted, now (Map<string, string>: the rows when the sheet opened, as the person left them, and on the server)
   * Output: Map<string, string>
   * Processing: The person's changes on top of what is on the server now; equal to wanted unless someone else changed a row the person didn't. Used for the access rows, and for the approvers (their name in small letters: their name).
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function mergeAccess(opened, wanted, now) {
    const rows = new Map()
    for (const path of new Set([...wanted.keys(), ...now.keys()])) {
      const mode = (wanted.get(path) !== opened.get(path) ? wanted : now).get(path)
      if (mode) rows.set(path, mode)
    }
    return rows
  }

  /**
   * Input: opened, wanted, now (string: the instructions when the sheet opened, as the person left them, and on the server)
   * Output: string
   * Processing: The person's instructions with what someone else changed in them meanwhile. Where both changed the same lines, both versions stay, the person's first.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function mergeInstructions(opened, wanted, now) {
    if (now === opened || now === wanted) return wanted
    if (wanted === opened) return now
    const both = window.PlovaneMemoryMerge.mergeTexts(opened, wanted, now)
    return [both.text, ...both.clashes.filter(line => now.split('\n').includes(line))].join('\n').trim()
  }
  const people = names => new Map(names.map(p => [p.toLowerCase(), p]))
  /**
   * Input: agent (object: as the server has it)
   * Output: {instructions (string), access (Map<string, string>), approvers (Map<string, string>)}
   * Processing: What the permissions sheet changes, in the form it compares: a text box gives every line end as \n, however it was saved.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  const settingsOf = agent => ({ instructions: (agent.instructions || '').replace(/\r\n?/g, '\n').trim(), access: accessRows(agent.grants), approvers: people(agent.approvers || []) })
  const sameSettings = (a, b) => a.instructions === b.instructions && sameAccess(a.access, b.access) && sameAccess(a.approvers, b.approvers)

  /**
   * Input: name (string), options ({created (boolean): the agent was just added})
   * Output: Promise<void>
   * Processing: The sheet for what an agent is told, may touch, and who can give it access. Save makes the server's access exactly the rows shown, in one step that one undo takes back. If the instructions, the access or the approvers were changed somewhere else meanwhile, it saves nothing and shows both changes first. Access by area on the board is shown, and stays as it is. With an API key in the text it saves nothing and says so. Closing it with unsaved changes asks first.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function permissions(name, { created = false } = {}) {
    const a = board().agents?.[name]
    if (!a) return
    const turn = ++opening
    let opened = settingsOf(a), sent = null, areas = a.regions || []
    const draft = {
      instructions: a.instructions || '',
      grants: listed(opened.access),
      approvers: [...(a.approvers || [])],
      who: (a.approvers || []).length ? 'team' : 'me',
      picking: false, query: '', person: '',
    }
    const options = await folderOptions()
    if (turn !== opening) return
    openSheet()
    // What Save would write, in the form settingsOf gives.
    const wantedNow = () => ({ instructions: draft.instructions.trim(), access: new Map(draft.grants.map(g => [g.path, g.mode])), approvers: people(draft.who === 'team' ? draft.approvers : []) })
    unsaved = () => { keep(); return !sameSettings(wantedNow(), opened) || draft.who === 'team' && !!draft.person.trim() }
    const now = statusOf(a), via = now.about ? `${now.state} · ${now.about}` : now.state
    // What the search finds, the best match first: that very path, then that very name, then the rest.
    const found = () => {
      const q = draft.query.trim().toLowerCase(), rank = o => { const path = o.path.toLowerCase(); return path === q ? 0 : path.endsWith(`/${q}`) ? 1 : 2 }
      return q ? options.filter(o => o.path.toLowerCase().includes(q)).sort((a, b) => rank(a) - rank(b)) : options
    }
    const pick = path => {
      if (!draft.grants.some(g => g.path === path)) draft.grants = wholeProject([...draft.grants, { path, mode: 'read' }], true)
      draft.picking = false; draft.query = ''; draw('[data-ss="pick"]')
    }
    const draw = (focusSel) => {
      const matches = found().slice(0, 40)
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
            : areas.length ? '' : '<p class="ss-empty">Nothing yet. It can\'t read or change any file.</p>'}
          ${areas.length ? `<p class="ss-empty ss-areas">Access by area on the board: ${esc(areas.map(x => `area ${x.area.join(',')}: ${x.mode}`).join(' · '))}. Save doesn't change it.</p>` : ''}
          ${draft.picking ? `<div class="ss-picker"><input name="query" placeholder="Search folders and files" value="${esc(draft.query)}" autocomplete="off">
            <div class="ss-options"><button type="button" data-pick="."><span>◎</span>Whole project</button>${matches.map(o => `<button type="button" data-pick="${esc(o.path)}"><span>${o.folder ? '▰' : '▧'}</span>${esc(o.path)}</button>`).join('')}</div></div>`
            : '<button type="button" class="ss-add" data-ss="pick">+ Add a folder or file</button>'}
          <p class="ss-tip">Tip: drag the ↗ arrow on its bubble onto any folder or file on the board.</p></section>
        <section class="ss-section"><h3><span>3</span>Who can give it access</h3>
          <div class="ss-radio"><label><input type="radio" name="who" value="me" ${draft.who === 'me' ? 'checked' : ''}><span><b>Only me</b><small>Only you can change what it may touch.</small></span></label>
          <label><input type="radio" name="who" value="team" ${draft.who === 'team' ? 'checked' : ''}><span><b>Me and teammates I choose</b><small>Teammates can approve once this board is shared. Agents never can.</small></span></label></div>
          ${draft.who === 'team' ? `<div class="ss-people">${draft.approvers.map((p, i) => `<span class="ss-person">${esc(p)}<button type="button" data-unperson="${i}" aria-label="Remove ${esc(p)}">×</button></span>`).join('')}
            <input name="person" placeholder="Name or email, then Enter" value="${esc(draft.person)}" maxlength="120" autocomplete="off"></div>` : ''}</section>
        <footer><p class="ss-working" role="status"></p><button type="button" class="ss-ghost" data-ss="close">Cancel</button><button type="submit" class="ss-primary">Save</button></footer>
      </form>`
      if (focusSel) { const el = $(focusSel, sheet); if (el) { el.focus(); if (el.setSelectionRange && el.value) el.setSelectionRange(el.value.length, el.value.length) } }
    }
    const keep = () => {
      const t = $('textarea[name=instructions]', sheet), who = $('input[name=person]', sheet)
      if (t) draft.instructions = t.value
      if (who) draft.person = who.value
    }
    // The name typed under "teammates" becomes one of them: on Enter, and on Save for one still in the field.
    const addPerson = () => {
      const v = draft.person.trim()
      if (v && !draft.approvers.some(x => x.toLowerCase() === v.toLowerCase())) draft.approvers.push(v)
      draft.person = ''
    }
    draw()
    sheet.oninput = e => {
      if (e.target.name === 'query') { draft.query = e.target.value; keep(); draw('input[name=query]') }
      if (e.target.name === 'who') { keep(); draft.who = e.target.value; draw() }
    }
    sheet.onkeydown = e => {
      if (e.target.name === 'person' && e.key === 'Enter') {
        e.preventDefault()
        if (window.PlovaneSecretBox?.refuseKey?.(e.target.value)) return
        keep(); addPerson(); draw('input[name=person]')
      }
      if (e.target.name === 'query' && e.key === 'Enter' && !e.isComposing) {
        e.preventDefault()
        const best = draft.query.trim() && found()[0]
        if (best) { keep(); pick(best.path) }
      }
      if (e.target.name === 'query' && e.key === 'Escape') { e.preventDefault(); draft.picking = false; draft.query = ''; keep(); draw() }
    }
    sheet.onclick = e => {
      const t = e.target.closest('button')
      if (!t) return
      keep()
      const d = t.dataset
      if (d.ss === 'close') return leaveSheet()
      if (d.example) { draft.instructions = (draft.instructions.trim() ? draft.instructions.trim() + '\n' : '') + d.example; draw('textarea[name=instructions]') }
      if (d.ss === 'pick') { draft.picking = true; draw('input[name=query]') }
      if (d.pick) pick(d.pick)
      if (d.grant) { draft.grants[Number(d.grant)].mode = d.mode; draw() }
      if ((d.remove || d.unperson) && e.detail > 1) return  // named by its place, so the second press of a double click would remove the next one
      if (d.remove) { draft.grants.splice(Number(d.remove), 1); draw() }
      if (d.unperson) { draft.approvers.splice(Number(d.unperson), 1); draw() }
    }
    sheet.onsubmit = async e => {
      e.preventDefault()
      keep()
      if (window.PlovaneSecretBox?.refuseKey?.(draft.who === 'team' ? `${draft.instructions}\n${draft.person}` : draft.instructions, opened.instructions)) return
      if (draft.who === 'team' && draft.person.trim()) { addPerson(); draw('.ss-primary') }
      working(true)
      const headers = { 'X-Plovane-Board': wb.MAIN_BOARD } // agents belong to the main whiteboard, whichever is open
      try {
        const main = (await wb.request('board', { headers })).board, agent = main.agents?.[name]
        if (!agent) throw new Error(`${name} is not on the board any more, so nothing was saved.`)
        const now = settingsOf(agent), wanted = wantedNow()
        if (sent && sameSettings(now, sent)) opened = now // the last Save arrived, only its answer was lost
        const text = mergeInstructions(opened.instructions, wanted.instructions, now.instructions), access = mergeAccess(opened.access, wanted.access, now.access), approvers = mergeAccess(opened.approvers, wanted.approvers, now.approvers)
        const elsewhere = [now.instructions !== opened.instructions && now.instructions !== wanted.instructions && 'instructions', !sameAccess(access, wanted.access) && 'access', !sameAccess(approvers, wanted.approvers) && 'approvers'].filter(Boolean)
        if (elsewhere.length) {
          opened = now
          areas = agent.regions || []
          draft.instructions = text
          draft.grants = listed(access)
          if (elsewhere.includes('approvers')) { draft.approvers = [...approvers.values()]; draft.who = approvers.size ? 'team' : 'me' }
          if (turn === opening) draw('.ss-primary')
          const what = elsewhere.join(', ').replace(/, (?=[^,]*$)/, ' and ')
          wb.toast(`${name}'s ${what} ${what === 'access' ? 'was' : 'were'} changed somewhere else meanwhile, so nothing was saved. Check the sheet, then save again.`, true)
          return
        }
        const grants = wholeProject(draft.grants, false), whole = (agent.grants || []).findIndex(g => g.path === '.')
        const overruled = whole >= 0 && agent.grants.slice(whole).some(oneLetter) // see wholeProject
        const moved = overruled || !sameAccess(now.access, wanted.access), commands = []
        if (now.instructions !== wanted.instructions || !sameAccess(now.approvers, wanted.approvers) || !moved) commands.push({ op: 'agent.configure', args: { agent: name, instructions: now.instructions === wanted.instructions ? agent.instructions || '' : draft.instructions, approvers: [...wanted.approvers.values()] } })
        // The whole list at once: agent.revoke blocks a path that a wider row still covers, and one call per row could stop half way.
        if (moved) commands.push({ op: 'agent.put', args: { agent: name, block: main.blocks?.[agent.block] ? agent.block : '', grants, regions: agent.regions || [] } })
        sent = wanted
        const from = Date.now()
        await wb.request('op', { method: 'POST', headers, body: JSON.stringify({ ...(commands.length > 1 ? { op: 'batch', args: { commands } } : commands[0]), confirm: true }) })
        if (commands.length > 1) wb.nameBatch('/agent configure', from)
        await wb.refresh()
        if (turn === opening) closeSheet()
        wb.toast(`${name}'s permissions saved`)
      } catch (err) { wb.toast(err.message, true) } finally { if (turn === opening) working(false) }
    }
  }

  // ======================================================================== Wiring =====
  renderBubbles()
  presencePoll.start()
  window.PlovaneStudio = { newAgent, permissions, close: leaveSheet, closeRest: () => showRest(false), hueOf, initials, liveOf, refresh: renderBubbles }
})()
