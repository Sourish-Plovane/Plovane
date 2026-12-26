/*
Input: the side nav of index.html, the side bar beside it and the width saved in this browser
Output: the nav at its width or closed, the board and the prompt panel in the rest of the window (--nav-w), and what stands under the nav (.nav-foot) there, or at the bottom of the board while the nav is closed
Processing: Its right border is dragged, or moved with the arrow keys, up to half the window; nearly shut it closes, and the ▸ button opens it again as wide as it was
Changed by: Claude Code
Date: 2026-12-26
*/
(() => {
  const $ = s => document.querySelector(s)
  const nav = $('#side-nav'), foot = $('#nav-foot'), edge = $('#nav-resize'), opener = $('#nav-reopen'), board = $('#canvas-viewport')
  if (!nav || !foot || !edge || !opener || !board) return
  const KEY = 'plovane-side-nav', START = 240, LEAST = 140, STEP = 16
  const page = document.documentElement
  const side = $('#sidebar')
  const besides = () => innerWidth > 620 ? side?.offsetWidth || 0 : 0 // the side bar, which opens over the board on a phone
  // At most half the window, and the board keeps 280 px, or half of what the side bar leaves of a small window.
  const most = () => { const rest = innerWidth - besides(); return Math.floor(Math.min(innerWidth / 2, rest - Math.min(280, rest / 2))) }

  /**
   * Input: none
   * Output: {width (number), open (boolean | null: never chosen)}
   * Processing: How the nav was left in this browser.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function saved() {
    let was = null
    try { was = JSON.parse(localStorage.getItem(KEY)) } catch (_) { /* not readable: start as new */ }
    return { width: Number.isFinite(was?.width) ? Math.max(LEAST, was.width) : START, open: typeof was?.open === 'boolean' ? was.open : null }
  }
  const state = saved()
  const isOpen = () => state.open ?? innerWidth >= 700 // until someone opens or closes it, a narrow window such as a phone's has it closed
  const keep = () => { try { localStorage.setItem(KEY, JSON.stringify(state)) } catch (_) { /* storage is off: it lasts until the page is left */ } }

  /**
   * Input: none
   * Output: void
   * Processing: Draw the nav as state says: no wider than there is room for now (most), whatever was chosen before. What stands under it moves to the board's bottom edge while it is closed. The rest of the page is told when its room changed (body.dock-tight: there is little for the prompt panel).
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function draw() {
    const open = isOpen(), width = open ? Math.max(LEAST, Math.min(state.width, most())) : 0, now = `${width} ${side?.offsetWidth} ${open}`
    page.style.setProperty('--nav-w', `${width}px`)
    nav.hidden = !open
    opener.hidden = open
    document.body.classList.toggle('nav-closed', !open)
    document.body.classList.toggle('dock-tight', innerWidth - width - besides() <= 620) // what is left for the prompt panel
    const home = open ? nav : board
    if (foot.parentElement !== home) home.append(foot)
    for (const [name, value] of [['now', width], ['min', 0], ['max', most()]]) edge.setAttribute(`aria-value${name}`, value)
    if (draw.was !== now) { draw.was = now; document.dispatchEvent(new CustomEvent('plovane:nav')) }
  }

  /**
   * Input: open (boolean), focus (boolean: move the keyboard along)
   * Output: void
   * Processing: Close the nav, or open it at the width it had.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function show(open, focus = false) {
    state.open = open
    draw()
    keep()
    if (focus) (open ? edge : opener).focus()
  }

  /**
   * Input: width (number)
   * Output: void
   * Processing: Give the nav a width while its border is moved; under the least width it closes.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function size(width) {
    if (width < LEAST) state.open = false
    else { if (!isOpen()) state.open = true; state.width = Math.round(Math.min(width, most())) }
    draw()
  }

  edge.addEventListener('pointerdown', e => {
    if (e.button !== 0) return
    e.preventDefault()
    const from = { x: e.clientX, width: nav.offsetWidth, chosen: state.width }
    let at = null, queued = 0
    const paint = () => { queued = 0; if (at !== null) size(from.width + at - from.x) }
    const move = ev => {
      if (!(ev.buttons & 1)) return stop() // the release was missed
      at = ev.clientX
      if (!queued) queued = requestAnimationFrame(paint)
    }
    const stop = () => {
      for (const [kind, fn] of [['pointermove', move], ['pointerup', stop], ['pointercancel', stop], ['blur', stop]]) removeEventListener(kind, fn, true)
      cancelAnimationFrame(queued)
      paint()
      document.body.classList.remove('nav-resizing')
      if (!isOpen()) state.width = from.chosen // closed by dragging: it opens as wide as it was before
      keep()
    }
    document.body.classList.add('nav-resizing')
    for (const [kind, fn] of [['pointermove', move], ['pointerup', stop], ['pointercancel', stop], ['blur', stop]]) addEventListener(kind, fn, true)
  })

  edge.addEventListener('keydown', e => {
    const to = { ArrowLeft: Math.max(LEAST, nav.offsetWidth - STEP), ArrowRight: nav.offsetWidth + STEP, Home: LEAST, End: most() }[e.key]
    if (to) size(to)
    else if (e.key === 'Enter') show(false, true)
    else return
    e.preventDefault()
    e.stopPropagation()
    keep()
  })
  if (side) new ResizeObserver(draw).observe(side)
  foot.addEventListener('dblclick', e => e.stopPropagation()) // on the board two clicks fit the view
  opener.addEventListener('click', e => show(true, e.detail === 0)) // no pointer: it was pressed with the keyboard, which goes on inside

  /**
   * Input: none
   * Output: void
   * Processing: What acts on the board waits while a file is open for editing or reading over it.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function rest() {
    const away = ['wb-editing', 'cv-reading'].some(c => document.body.classList.contains(c))
    for (const n of foot.querySelectorAll('.tray-toggle, .zoom-controls, .minimap')) if (n.inert !== away) n.inert = away
  }

  /**
   * Input: none
   * Output: void
   * Processing: While the nav is closed, tell the board how far "+ Blocks" and the agents beside it reach along its bottom edge (--foot-room) and how wide the gap up to the map or the zoom buttons is (--foot-gap), so its legend fits between them. In a gap too small to read it in, it goes over them all (foot-full, --foot-top).
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function reach() {
    const from = board.getBoundingClientRect().left, blocks = foot.querySelector('.tray-toggle')?.getBoundingClientRect(), agents = foot.querySelector('.agent-row')?.getBoundingClientRect()
    const left = isOpen() || !blocks ? 0 : Math.max(blocks.right, agents?.bottom > blocks.top ? agents.right : 0) - from
    const free = Math.min(...[...foot.querySelectorAll('.minimap, .zoom-controls')].map(n => n.getBoundingClientRect()).filter(r => r.width).map(r => r.left)) - from - left - 28, full = left > 0 && free < 200
    board.classList.toggle('foot-full', full)
    board.style.setProperty('--foot-room', `${Math.ceil(left)}px`)
    if (Number.isFinite(free)) board.style.setProperty('--foot-gap', `${Math.floor(free)}px`)
    if (full) board.style.setProperty('--foot-top', `${Math.ceil(board.getBoundingClientRect().bottom - Math.min(blocks.top, agents?.height ? agents.top : Infinity))}px`)
  }
  const watch = new ResizeObserver(reach)
  new MutationObserver(() => { for (const n of foot.children) watch.observe(n); rest(); reach() }).observe(foot, { childList: true })
  new MutationObserver(rest).observe(document.body, { attributes: true, attributeFilter: ['class'] })
  addEventListener('resize', draw, true) // before the board measures its room
  document.addEventListener('plovane:nav', reach)
  draw()
})()
