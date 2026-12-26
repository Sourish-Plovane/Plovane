// Live view for the whiteboard: what agents are doing, how requests are going, and readable code.
// Runs after every redraw of whiteboard.js (window.PlovaneLive.afterRender) and decorates what it drew:
//   - a file an agent is changing glows in that agent's colour, with a pulsing agent badge
//   - a folder an agent is orchestrating gets a banner: who, what, and how many files so far
//   - file tiles show their one-line summary; the top of the board shows what the project is
//   - API arrows turn green or red from reported requests; click a red one to ask the AI why
//   - attacks and weak spots show as shields on the endpoint or file they concern
//   - page blocks show the live page; the parse-degree bar turns code into English, line by line
//   - connector dots draw arrows by dragging; the block tray drags new blocks onto the board
//   - dragging a block by its title bar onto a folder or service moves it, and moves its real file
// Backend: backend/whiteboard/ops/live.py, readable.py and views.py.
(() => {
  const wb = window.PlovaneWhiteboard
  if (!wb) return
  const $ = (s, r = document) => r.querySelector(s)
  const $$ = (s, r = document) => [...r.querySelectorAll(s)]
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  const q = v => wb.quoteArg(String(v))
  const lines = {}      // path -> {rows: {line: {english, source, code}}, counts, needs, text: the code on the board they were read for}
  const degree = {}     // path -> 'summary' | 1 | 2 | 3 | 'lines'
  const KINDS = [['service', '⬡', 'Service'], ['database', '▤', 'Database'], ['queue', '⇢', 'Queue'], ['external', '↗', 'External API'],
    ['folder', '▰', 'Folder'], ['file', '▧', 'File'], ['page', '▭', 'Page'], ['note', '✎', 'Note']]
  const ATTACK = { sql_injection: 'SQL injection', path_traversal: 'path traversal', command_injection: 'command injection',
    script_injection: 'script injection', scanner: 'scanner', brute_force: 'repeated failed logins' }

  /**
   * Input: name (string)
   * Output: number
   * Processing: A steady hue for an agent, the same one its access chips use.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function hue (name) { let h = 0; for (const c of String(name)) h = (h * 31 + c.charCodeAt(0)) % 360; return h }

  /**
   * Input: b (object)
   * Output: string
   * Processing: The project path a block stands for, if any.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function pathOf (b) { return ((b && (b.path || b.meta?.file)) || '').replace(/^\/+|\/+$/g, '') }

  /**
   * Input: path (string), folder (string)
   * Output: boolean
   * Processing: Whether a path is the folder or inside it ('' is the whole project).
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function inside (path, folder) { return !folder || path === folder || path.startsWith(folder + '/') }

  /**
   * Input: seconds (number)
   * Output: string
   * Processing: "just now", "12s ago" or "3m ago".
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function ago (seconds) { return seconds < 3 ? 'just now' : seconds < 60 ? `${Math.round(seconds)}s ago` : `${Math.round(seconds / 60)}m ago` }

  /**
   * Input: none
   * Output: object
   * Processing: The live state the server sent with the board, with every part present.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function live () { const l = wb.board?.live || {}; return { files: l.files || {}, orchestration: l.orchestration || {}, api: l.api || {}, threats: l.threats || {}, weak_spots: l.weak_spots || {} } }

  /**
   * Input: id (string)
   * Output: object[]
   * Processing: The endpoints a service block serves.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function endpointsOf (id) { return Object.values(wb.board?.board?.endpoints || {}).filter(e => e.service === id) }

  /**
   * Input: b (object)
   * Output: object[]
   * Processing: Endpoints a card stands for: its own, and for a folder those handled by files inside it.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  function endpointsWithin (b) {
    const blocks = wb.board?.board?.blocks || {}
    const path = pathOf(b)
    return Object.values(wb.board?.board?.endpoints || {}).filter(e => {
      if (e.service === b.id) return true
      const owner = blocks[e.service]
      return !!(path && (b.kind === 'folder' || b.kind === 'group') && owner && owner.path && inside(owner.path, path))
    })
  }

  /**
   * Input: job (object), folder (string)
   * Output: string
   * Processing: The orchestration banner for a folder.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function bannerHTML (job, folder) {
    return `<div class="orch-banner" style="--hue:${hue(job.agent)}" title="${esc(job.agent)} is orchestrating ${esc(folder || 'the whole project')}${job.task ? ': ' + esc(job.task) : ''}"><span class="orch-dot"></span>🤖 <strong>${esc(job.agent)}</strong> · orchestrating ${esc(folder || 'the project')}${job.task ? ` — ${esc(job.task)}` : ''}<span class="orch-count">${job.done}/${job.total || '?'} files</span></div>`
  }

  /**
   * Input: el (Element), b (object), state (object)
   * Output: void
   * Processing: Working glow, orchestration banner, summary, API, attack and weak-spot badges for one card or tile.
   *   A folder shows the API status of the routes handled inside it; a failing badge asks the AI why when clicked.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  function decorate (el, b, state) {
    const path = pathOf(b)
    const mark = path && state.files[path]
    const tile = el.classList.contains('nest-tile')
    const badges = []
    if (mark) {
      el.classList.add('is-working'); el.style.setProperty('--work-hue', hue(mark.agent))
      badges.push(`<span class="work-badge" style="--hue:${hue(mark.agent)}" title="${esc(mark.agent)} ${mark.task ? 'is ' + esc(mark.task) : 'changed this'} · ${ago(mark.age || 0)}">🤖 ${esc(mark.agent)}</span>`)
    } else if (b.kind === 'folder' || b.kind === 'group') {
      const busy = Object.entries(state.files).find(([p]) => path && inside(p, path))
      if (busy) { el.classList.add('has-working'); el.style.setProperty('--work-hue', hue(busy[1].agent)) }
    }
    const weak = path && state.weak_spots[path]
    if (weak) badges.push(`<span class="sec-badge sev-${weak.worst}" title="${weak.count} weak spot${weak.count > 1 ? 's' : ''} in this code; /security lists them">⚠ ${weak.count}</span>`)
    const eps = endpointsWithin(b)
    if (eps.length) {
      const failing = eps.filter(e => state.api[e.id] && !state.api[e.id].ok)
      const passing = eps.filter(e => state.api[e.id] && state.api[e.id].ok)
      if (failing.length) badges.push(`<button type="button" class="api-badge fail" data-live="explain" data-endpoint="${esc(failing[0].id)}" title="${esc(failing.map(e => `${e.method} ${e.path}: ${state.api[e.id].status}`).join('\n'))}&#10;Click to ask the AI why">✗ ${failing.length} API failing · why?</button>`)
      else if (passing.length) badges.push(`<span class="api-badge pass" title="every reported request passed">✓ API passing</span>`)
      const hits = eps.map(e => state.threats[e.id]).filter(Boolean)
      if (hits.length) {
        const worst = hits.some(h => h.worst === 'high') ? 'high' : hits.some(h => h.worst === 'medium') ? 'medium' : 'low'
        const kinds = [...new Set(hits.flatMap(h => h.kinds))].map(k => ATTACK[k] || k)
        badges.push(`<span class="sec-badge sev-${worst}" title="Attacks seen: ${esc(kinds.join(', '))}. /security lists them.">🛡 ${esc(kinds[0])}${kinds.length > 1 ? ` +${kinds.length - 1}` : ''}</span>`)
      }
    }
    if (badges.length) {
      const html = `<span class="live-badges">${badges.join('')}</span>`
      const name = !tile && el.querySelector('header .nest-name')
      if (name) name.insertAdjacentHTML('afterend', html)  // beside the name: the header's second line is cut off
      else el.insertAdjacentHTML('beforeend', html)
    }
    if (tile && b.meta?.summary && !el.querySelector('.tile-sum')) {
      el.insertAdjacentHTML('beforeend', `<span class="tile-sum" title="${esc(b.meta.summary)}">${esc(b.meta.summary)}</span>`)
    }
    const job = (b.kind === 'folder' || b.kind === 'group') && state.orchestration[path]
    if (job && path) el.insertAdjacentHTML('afterbegin', bannerHTML(job, path))
  }

  /**
   * Input: rect (object)
   * Output: object
   * Processing: The part of a card below its title (same rule as whiteboard.js innerOf).
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function innerOf (r) { const head = Math.min(r.w * 0.12, r.h * 0.3); return { x: r.x, y: r.y + head, w: r.w, h: r.h - head } }

  /**
   * Input: b (object), r (object)
   * Output: string
   * Processing: A live page in a box, or how to give it an address.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function pageHTML (b, r) {
    const style = `left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px`
    if (!b.meta?.url) return `<div class="page-frame empty" style="${style}"><span>${esc(b.meta?.route || b.name)}<br><small>Run /frontend start, then /board make frontend --refresh</small></span></div>`
    return `<div class="page-frame" style="${style}"><iframe src="${esc(b.meta.url)}" title="${esc(b.name)}" loading="lazy" sandbox="allow-scripts allow-same-origin allow-forms allow-popups"></iframe><a class="page-open" href="${esc(b.meta.url)}" target="_blank" rel="noopener" title="Open in the browser">↗</a></div>`
  }

  /**
   * Input: state (object)
   * Output: void
   * Processing: Colour API arrows from live requests. An arrow carrying several routes is red when any
   *   of them fails (clicking asks the AI about the first failing one), green when all pass.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  function colourArrows (state) {
    $$('#connections [data-endpoint]').forEach(el => {
      const eps = (el.dataset.endpoint || '').split('|').filter(ep => state.api[ep])
      if (!eps.length) return
      const failing = eps.filter(ep => !state.api[ep].ok)
      const shown = state.api[failing[0] || eps[0]]
      el.classList.add(failing.length ? 'live-fail' : 'live-pass')
      if (el.tagName.toLowerCase() === 'text' && !el.dataset.live) {
        el.dataset.live = '1'
        const mark = failing.length ? (eps.length > 1 ? `✗ ${failing.length} failing` : `✗ ${shown.status || ''}`) : `✓ ${eps.length > 1 ? 'all passing' : shown.status || ''}`
        el.textContent = `${el.textContent} ${mark}`.trim()
        if (failing.length) {
          el.insertAdjacentHTML('afterbegin', `<title>${esc(failing.map(ep => `${ep}: ${state.api[ep].fails} of ${state.api[ep].count} failed`).join('\n'))}\nClick to ask the AI why</title>`)
          el.addEventListener('click', () => wb.once(`why ${failing[0]}`, () => explain(failing[0])))
        }
      }
    })
  }

  /**
   * Input: ep (string)
   * Output: Promise<void>
   * Processing: Ask the AI why an endpoint's last request failed, and show the answer. Without an AI key the free reading is shown, saying so.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  async function explain (ep) {
    wb.toast(`Asking why ${ep} failed…`)
    try {
      const data = await wb.request('command', { method: 'POST', body: JSON.stringify({ command: `/api explain ${q(ep)}` }) })
      const r = data.result || {}
      wb.openModal(`Why ${ep.replace(/^[^:]*:/, '')} failed`, `<p class="explain-text">${esc(r.explanation || 'No answer.')}</p>${r.note ? `<p class="muted">${esc(r.note)}</p>` : ''}<p class="muted explain-by">${r.by === 'ai' ? '✦ Explained by the AI' : 'Free explanation, no AI used'}</p>`, 'API FAILURE')
    } catch (e) { wb.toast(e.message, true) }
  }

  /**
   * Input: path (string)
   * Output: void
   * Processing: Put each line's English beside the code shown, when that file has been translated. A line that no longer reads as it did gets none, and once the code shown has changed the file is read again.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function englishBeside (path) {
    const t = lines[path]
    if (!t || degree[path] !== 'lines') return
    const text = wb.codeText(path), now = text?.split(/\r?\n/)
    if (!now) return  // still loading
    t.text ??= text
    if (t.text !== text) readAgain(path, text)
    $$('#blocks .nest-code').forEach(box => {
      box.classList.add('with-english')
      $$(':scope > div', box).forEach(row => {
        const n = Number(row.querySelector('i')?.textContent)
        if (!n || row.querySelector('.en')) return
        const read = t.rows[n], entry = read?.code === now[n - 1] ? read : null
        const code = document.createElement('span'); code.className = 'code-text'  // keep the line's coloured pieces in one column
        ;[...row.childNodes].filter(n => !(n.nodeType === 1 && n.tagName === 'I')).forEach(n => code.append(n)); row.append(code)
        row.insertAdjacentHTML('beforeend', entry?.english ? `<em class="en src-${esc(entry.source)}" title="${esc({ rule: 'worded by a rule: free', cache: 'saved from an earlier AI answer: free', ai: 'worded by the AI', rough: 'rough rule wording; ✦ asks the AI', unknown: 'no rule; ✦ asks the AI', continues: '' }[entry.source] || '')}">${esc(entry.english)}</em>` : '<em class="en"></em>')
      })
    })
  }

  /**
   * Input: path (string), text (string: the code now shown), provider (string | undefined), quiet (boolean: background work)
   * Output: Promise<object>
   * Processing: Ask for every line's English and keep it: rules and saved answers for free, the AI only when a provider is named.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function readLines (path, text, provider, quiet = false) {
    const data = await wb.request('command', { method: 'POST', quiet, body: JSON.stringify({ command: `/translate ${q(path)}${provider ? ` --provider ${provider}` : ''}` }) })
    const r = data.result || {}, rows = {}
    for (const row of r.lines || []) rows[row.line] = { english: row.english, source: row.source, code: row.code }
    lines[path] = { rows, counts: r.counts || {}, needs: r.needs_ai || 0, text }
    return r
  }

  /**
   * Input: path (string), text (string: the code now shown)
   * Output: Promise<void>
   * Processing: The code changed after its lines were put into English: read them again, once for each new text.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function readAgain (path, text) {
    lines[path].text = text
    try { await readLines(path, text, undefined, true); wb.render() } catch (e) { wb.toast(e.message, true) }
  }

  /**
   * Input: b (object | null)
   * Output: boolean
   * Processing: Whether a file (or a part of it) is shown line by line: whiteboard.js then draws its code, not its functions.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function lineByLine (b) { return degree[pathOf(b)] === 'lines' }

  /**
   * Input: path (string: a file or folder)
   * Output: void
   * Processing: Blocks were just made for this code, so show them again where it was read line by line.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function showBlocks (path) { for (const p of Object.keys(degree)) if (degree[p] === 'lines' && inside(p, path)) delete degree[p] }

  /**
   * Input: b (object)
   * Output: void
   * Processing: The parse-degree bar on a file: one sentence, functions, steps, detailed steps, or line by line. Says that every view is free and the AI optional.
   * Changed by: Claude Code
   * Date: 2026-11-21
   */
  function degreeBar (b) {
    const bar = $('#focus-bar')
    if (!bar || bar.querySelector('.degree')) return
    const path = pathOf(b)
    if (!path || !(b.kind === 'file' || b.meta?.file)) return
    const now = degree[path]
    const opt = (value, label, tip) => `<button class="${String(now) === String(value) ? 'on' : ''}" data-live="degree" data-degree="${value}" data-path="${esc(path)}" title="${tip}">${label}</button>`
    const t = lines[path]
    const ai = now === 'lines' && t?.needs ? `<button class="degree-ai" data-live="lines-ai" data-path="${esc(path)}" title="Optional: ${t.needs} lines have no rule yet. Word them with one AI call (remembered afterwards, so each line is paid for once). Everything else here is free.">✦ ${t.needs}</button>` : ''
    bar.insertAdjacentHTML('beforeend', `<span class="degree" title="Parse degree: how much English to show">${opt('summary', 'Summary', 'One sentence for the whole file (free)')}${opt(1, 'Functions', 'One block per function (free)')}${opt(2, 'Steps', 'One English step per statement (free)')}${opt(3, 'Detailed', 'Steps inside steps (free)')}${opt('lines', 'Line by line', 'English beside every line, worded by rules for free; the AI is optional, only for lines no rule covers')}${ai}<span class="degree-note" title="Every view here works without an AI key">free · AI optional</span></span>`)
  }

  /**
   * Input: path (string), value (string)
   * Output: Promise<void>
   * Processing: Change a file's parse degree and show the English for it, one change at a time. Step edits not compiled yet are only discarded after asking.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function setDegree (...change) { return wb.once('detail', () => changeDegree(...change), () => $$('.degree button, [data-action="split-functions"]')) }

  /**
   * Input: path (string), value (string), provider (string | undefined)
   * Output: Promise<void>
   * Processing: The work of setDegree: ask for the English at that degree and show it. When the file gave no blocks, rebuildSteps has said so.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function changeDegree (path, value, provider) {
    const before = degree[path]
    degree[path] = value === 'summary' || value === 'lines' ? value : Number(value)
    try {
      if (value === 'summary') {
        const data = await wb.request('command', { method: 'POST', body: JSON.stringify({ command: `/summary ${q(path)}` }) })
        const line = data.result?.files?.[path]
        wb.openModal(path.split('/').pop(), `<p class="summary-line">${esc(line || 'No summary yet.')}</p>${data.result?.about ? `<p class="muted">Project: ${esc(data.result.about)}</p>` : ''}`, 'SUMMARY')
        await wb.refresh()
      } else if (value === 'lines') {
        const r = await readLines(path, wb.codeText(path), provider)
        const free = Math.round((r.free_share ?? 1) * 100)
        wb.toast(`${free}% of lines worded free${r.needs_ai ? `; ${r.needs_ai} need the AI (✦)` : ''}${r.usage && Object.keys(r.usage).length ? ' · AI used' : ''}`)
        wb.render()
      } else {
        const data = await wb.rebuildSteps(path, value)
        if (data) { await wb.refresh(); if (data.result?.steps?.length) wb.toast(`Showing ${path.split('/').pop()} as ${{ 1: 'functions', 2: 'steps', 3: 'detailed steps' }[value] || 'blocks'}.`) }
        else { degree[path] = before; wb.render() }  // the person kept their step edits
      }
    } catch (e) { degree[path] = before; wb.toast(e.message, true); wb.render() }
  }

  /**
   * Input: root (Element)
   * Output: void
   * Processing: Connector dots on each card's edges; dragging one to another block draws an arrow. A group card has none: it is not a block an arrow can start from.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function addDots (root) {
    $$('.nest-card', root).forEach(card => {
      if (card.querySelector('.conn-dot') || wb.blocks()[card.dataset.block]?.meta?.virtual) return
      card.insertAdjacentHTML('beforeend', ['top', 'right', 'bottom', 'left'].map(side => `<span class="conn-dot ${side}" data-side="${side}" title="Drag to another block to connect"></span>`).join(''))
    })
  }

  /**
   * Input: e (PointerEvent)
   * Output: object
   * Processing: A screen point in the whiteboard's own coordinates.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function worldPoint (e) {
    const box = $('#canvas-viewport').getBoundingClientRect(); const v = wb.view
    return { x: (e.clientX - box.left - v.x) / v.scale, y: (e.clientY - box.top - v.y) / v.scale }
  }

  /**
   * Input: x (number), y (number)
   * Output: string | null
   * Processing: The block (card or tile) under a screen point.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function blockAt (x, y) {
    const hit = document.elementsFromPoint(x, y).find(el => el.closest?.('[data-block],[data-tile]'))
    const el = hit && hit.closest('[data-block],[data-tile]')
    return el ? (el.dataset.block || el.dataset.tile) : null
  }

  /**
   * Input: x (number), y (number)
   * Output: string | null
   * Processing: The block something dropped at a screen point lands on: the card or tile there (a group means the folder it is in), else the folder whose section it is: its title or the room between its cards.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function placeAt (x, y) {
    const id = blockAt(x, y)
    if (id) return wb.realBlock(id)
    const section = document.elementsFromPoint(x, y).find(el => el.closest?.('.wb-section'))?.closest('.wb-section')
    return section?.querySelector('[data-section-go]')?.dataset.sectionGo || null
  }

  /**
   * Input: id (string)
   * Output: Element | null
   * Processing: What a block is drawn as on the open level: its card, its tile, or its section.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function drawnAs (id) {
    const key = CSS.escape(id)
    return document.querySelector(`#blocks [data-block="${key}"], #blocks [data-tile="${key}"]`) || document.querySelector(`#blocks [data-section-go="${key}"]`)?.closest('.wb-section') || null
  }

  let drag = null

  /**
   * Input: to ({x (number), y (number)}: a point on the board)
   * Output: void
   * Processing: Draw the line being dragged from where it started to there; again when a redraw of the board took it away.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function drawLine (to) {
    if (!$('#drag-line')) $('#connections').insertAdjacentHTML('beforeend', `<line id="drag-line" class="drag-line" x1="${drag.start.x}" y1="${drag.start.y}"/>`)
    const line = $('#drag-line')
    line.setAttribute('x2', to.x); line.setAttribute('y2', to.y)
  }
  document.addEventListener('pointerdown', e => {
    const dot = e.target.closest?.('.conn-dot')
    if (!dot || wb.spacePan) return
    e.preventDefault(); e.stopPropagation()
    const card = dot.closest('.nest-card'); const start = worldPoint(e)
    drag = { from: card.dataset.block, start, at: [e.clientX, e.clientY] }
    drawLine(start)
  }, true)
  document.addEventListener('pointermove', e => {
    if (!drag) return
    if (!(e.buttons & 1)) { endDrag(); return }
    drawLine(worldPoint(e))
    $$('.connect-target').forEach(el => el.classList.remove('connect-target'))
    const id = blockAt(e.clientX, e.clientY)
    if (id && id !== drag.from) document.querySelector(`[data-block="${CSS.escape(id)}"],[data-tile="${CSS.escape(id)}"]`)?.classList.add('connect-target')
  })
  let dragEnded = 0

  /**
   * Input: none
   * Output: void
   * Processing: Stop drawing a connection: take the line and the marked block away. Used when the button is released, and when the page never saw the release (a move with no button held, the window losing focus, a cancelled pointer).
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function endDrag () { drag = null; $('#drag-line')?.remove(); $$('.connect-target').forEach(el => el.classList.remove('connect-target')) }

  document.addEventListener('pointerup', e => {
    if (!drag) return
    const { from, at } = drag; dragEnded = Date.now()
    endDrag()
    const to = blockAt(e.clientX, e.clientY)
    if (to && wb.blocks()[to]?.meta?.virtual) wb.toast(`${wb.blocks()[to].name} is a group of blocks. Zoom into it, then drop the arrow on one of them.`)
    else if (to && to !== from) chooseConnection(from, to, e.clientX, e.clientY)
    else if (to && Math.hypot(e.clientX - at[0], e.clientY - at[1]) > 5) wb.toast(`${wb.blocks()[from]?.name || 'A block'} cannot be connected to itself. Drop the arrow on another block.`)
  })

  /**
   * Input: box (Element: a question), x (number), y (number: the pointer)
   * Output: void
   * Processing: Move it so that all of it is inside the window, whichever edge the pointer was at.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function keepInWindow (box, x, y) {
    box.style.maxWidth = `${Math.min(320, innerWidth - 16)}px`
    box.style.left = box.style.top = '8px' // at the edge it would be measured squeezed
    const { width, height } = box.getBoundingClientRect()
    box.style.left = `${Math.max(8, Math.min(x, innerWidth - width - 8))}px`
    box.style.top = `${Math.max(8, Math.min(y, innerHeight - height - 8))}px`
  }

  /**
   * Input: from (string), to (string), x (number), y (number)
   * Output: void
   * Processing: Ask whether a dragged arrow is only drawn, or is a real call in the code.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function chooseConnection (from, to, x, y) {
    $('#connect-pick')?.remove()
    const all = wb.blocks(); const a = all[from]?.name || from; const b = all[to]?.name || to
    document.body.insertAdjacentHTML('beforeend', `<div id="connect-pick" class="connect-pick" style="left:${x}px;top:${y}px"><b>${esc(a)} → ${esc(b)}</b><button data-live="arrow-draw">Just draw an arrow</button><button data-live="arrow-api">API call in the code</button><button data-live="arrow-import">Import in the code</button><button data-live="arrow-cancel" class="muted">Cancel</button></div>`)
    $('#connect-pick').dataset.from = from; $('#connect-pick').dataset.to = to
    keepInWindow($('#connect-pick'), x, y)
  }

  const CONTAINERS = ['folder', 'service', 'server', 'group']  // blocks that can hold other blocks

  /**
   * Input: id (string), ancestor (string)
   * Output: boolean
   * Processing: Whether a block is the ancestor itself or sits somewhere inside it.
   * Changed by: Claude Code
   * Date: 2026-11-25
   */
  function within (id, ancestor) {
    const all = wb.blocks()
    let b = all[id]
    for (let guard = 0; b && guard < 50; guard++) { if (b.id === ancestor) return true; b = all[b.parent] }
    return false
  }

  /**
   * Input: from (object), to (object)
   * Output: string
   * Processing: Why a dragged block may not be dropped on a target, or '' when it may.
   * Changed by: Claude Code
   * Date: 2026-11-25
   */
  function moveRefusal (from, to) {
    if (!from || !to || from.id === to.id) return 'it is the same block'
    if (!CONTAINERS.includes(to.kind)) return `a ${to.kind} cannot hold other blocks`
    if (within(to.id, from.id)) return 'a block cannot go inside its own child'
    if (from.parent === to.id) return `it is already in ${to.name || to.id}`
    return ''
  }

  /**
   * Input: id (string), dragged (string)
   * Output: string | null
   * Processing: The block a drop lands in: the one under the pointer, or the nearest folder or service
   *   around it, so dropping on a folder's child tiles still means the folder.
   * Changed by: Claude Code
   * Date: 2026-11-25
   */
  function dropTarget (id, dragged) {
    const all = wb.blocks()
    let b = all[id]
    for (let guard = 0; b && guard < 50; guard++) {
      if (CONTAINERS.includes(b.kind) && b.id !== dragged && !within(b.id, dragged)) return b.id
      b = all[b.parent]
    }
    return null
  }

  // Drag a block by its title bar (a tile anywhere on it) onto a folder or service to move it there.
  // A file or folder block moves the real file too, so that drop asks first; ⌘Z undoes both.
  let move = null
  let moveEnded = 0
  document.addEventListener('pointerdown', e => {
    if (e.button !== 0 || wb.spacePan) return  // with Space held the drag moves the board (whiteboard.js)
    const handle = e.target.closest?.('.nest-card > header, .nest-tile')
    if (!handle || e.target.closest('.conn-dot, button')) return
    const card = handle.closest('[data-block], [data-tile]')
    const id = card?.dataset.block || card?.dataset.tile
    if (!id || wb.blocks()[id]?.meta?.virtual) return  // a group is only how a crowded folder is drawn: there is nothing to move
    e.stopPropagation()  // the canvas must not pan while a block is being picked up
    move = { id, card, x: e.clientX, y: e.clientY, pointer: e.pointerId, active: false }
  }, true)
  document.addEventListener('pointermove', e => {
    if (!move || move.pointer !== e.pointerId) return
    if (!(e.buttons & 1)) { endMove(); return }
    if (!move.active) {
      if (Math.hypot(e.clientX - move.x, e.clientY - move.y) < 5) return  // a click, not a drag
      move.active = true
      getSelection().removeAllRanges()  // what the first pixels of the drag selected
      move.card.classList.add('moving')
      document.body.classList.add('block-moving')
      document.body.insertAdjacentHTML('beforeend',
        `<div id="move-ghost" class="move-ghost">${esc(wb.blocks()[move.id]?.name || move.id)}</div>`)
    }
    const ghost = $('#move-ghost')
    if (ghost) { ghost.style.left = `${e.clientX + 12}px`; ghost.style.top = `${e.clientY + 14}px` }
    $$('.move-target, .move-bad').forEach(el => el.classList.remove('move-target', 'move-bad'))
    const over = placeAt(e.clientX, e.clientY)
    if (!over || over === move.id) return
    const all = wb.blocks(); const target = dropTarget(over, move.id)
    const mark = target && !moveRefusal(all[move.id], all[target]) ? target : over
    drawnAs(mark)?.classList.add(mark === target ? 'move-target' : 'move-bad')
  })
  document.addEventListener('pointerup', e => {
    if (!move || move.pointer !== e.pointerId) return
    const dragged = move
    endMove()
    if (!dragged.active) return
    moveEnded = Date.now()
    const all = wb.blocks(); const from = all[dragged.id]; const name = from?.name || dragged.id
    const over = placeAt(e.clientX, e.clientY)
    const to = over && over !== dragged.id ? dropTarget(over, dragged.id) : null
    if (!to) { wb.toast(`Drop ${name} on a folder or a service to move it there.`); return }
    const why = moveRefusal(from, all[to])
    if (why) { wb.toast(`${name} cannot go there: ${why}.`, true); return }
    askMove(from, all[to], e.clientX, e.clientY)
  })
  /**
   * Input: none
   * Output: void
   * Processing: Put a dragged block down where it was: no ghost, no marked target. Used by a drop, and when the page never saw the release (see endDrag).
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function endMove () {
    if (!move) return
    move.card.classList.remove('moving'); move = null
    $('#move-ghost')?.remove()
    document.body.classList.remove('block-moving')
    $$('.move-target, .move-bad').forEach(el => el.classList.remove('move-target', 'move-bad'))
  }
  document.addEventListener('pointercancel', () => { endDrag(); endMove() })
  // Escape drops what is being dragged (whiteboard.js escapeKey asks); the button is still held, so its release and the click after it mean nothing.
  document.addEventListener('plovane:canceldrag', e => { if (!drag && !move?.active) return; e.preventDefault(); endDrag(); endMove(); moveEnded = Infinity; window.addEventListener('pointerup', () => { moveEnded = Date.now() }, { once: true }) })
  window.addEventListener('blur', () => { endDrag(); endMove() })
  document.addEventListener('click', e => {
    if (Date.now() - moveEnded < 300 && !e.target.closest?.('#move-pick')) { e.stopPropagation(); e.preventDefault() }
  }, true)  // the click that ends a drag must not also open the block

  /**
   * Input: from (object), to (object), x (number), y (number)
   * Output: void
   * Processing: Move a drawn block straight away; ask first when the drop moves a real file or folder.
   * Changed by: Claude Code
   * Date: 2026-11-25
   */
  function askMove (from, to, x, y) {
    const command = `/block move ${q(from.id)} --into ${q(to.id)}`
    const fromPath = pathOf(from); const toPath = pathOf(to)
    if (!['file', 'folder'].includes(from.kind) || !fromPath || !toPath) { wb.runCommand(command); return }
    $('#move-pick')?.remove()
    const landing = `${toPath}/${fromPath.split('/').pop()}`
    document.body.insertAdjacentHTML('beforeend', `<div id="move-pick" class="connect-pick" style="left:${x}px;top:${y}px"><b>Move ${esc(fromPath)}?</b><small class="muted">On disk it becomes ${esc(landing)}, and every import that points at it is rewritten. ⌘Z undoes all of it.</small><button data-live="move-apply">Move the ${esc(from.kind)} and fix imports</button><button data-live="move-cancel" class="muted">Cancel</button></div>`)
    $('#move-pick').dataset.command = command
    keepInWindow($('#move-pick'), x, y)
  }

  /**
   * Input: id (string | null)
   * Output: string
   * Processing: The project folder a block stands for or sits in, or nothing at the top of the project.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function folderAround (id) {
    const all = wb.blocks()
    let b = all[id]
    for (let guard = 0; b && guard < 50; guard++) { if (b.kind !== 'file' && b.path) return b.path.replace(/^\/+|\/+$/g, ''); b = all[b.parent] }
    return ''
  }

  /**
   * Input: none
   * Output: void
   * Processing: The block tray: kinds to drag onto the board, or to press with the mouse, Enter or Space. It opens on the board; its button stands under the side nav (side-nav.js), and hands the keyboard over to it. A block goes in the folder or service it is dropped on (a file means the folder around it), else in the one zoomed into.
   * Changed by: Claude Code
   * Date: 2026-12-26
   */
  function addTray () {
    const view = $('#canvas-viewport')
    if (!view || $('#block-tray')) return
    view.insertAdjacentHTML('beforeend', `<div id="block-tray" class="block-tray"><div class="tray-items" id="tray-items">${KINDS.map(([kind, icon, label]) => `<div class="tray-item" role="button" tabindex="0" draggable="true" data-live="tray-add" data-kind="${kind}" title="Click, or drag onto the board or into a block">${icon} ${label}</div>`).join('')}<button class="tray-views" data-live="views" title="Whiteboards built for one job">▦ Make a whiteboard…</button></div></div>`)
    $('#nav-foot .zoom-controls').insertAdjacentHTML('beforebegin', '<button class="tray-toggle" data-live="tray" aria-expanded="false" aria-controls="tray-items" title="Drag new blocks onto the board">＋ Blocks</button>')
    // Opened with the keyboard, the kinds have it, and their button gets it back.
    let keyed = false
    new MutationObserver(() => {
      const open = $('#block-tray').classList.contains('open'), toggle = $('.tray-toggle'), at = document.activeElement
      if (toggle.getAttribute('aria-expanded') === String(open)) return
      toggle.setAttribute('aria-expanded', open)
      if (open) keyed = at === toggle && toggle.matches(':focus-visible')
      if (open && keyed) $('.tray-item').focus()
      if (!open && keyed && (!at || at === document.body || at.closest('#block-tray'))) toggle.focus()
    }).observe($('#block-tray'), { attributes: true, attributeFilter: ['class'] })
    view.addEventListener('dragover', e => { if (e.dataTransfer?.types.includes('text/plovane-kind')) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy' } })
    view.addEventListener('drop', e => {
      const kind = e.dataTransfer?.getData('text/plovane-kind')
      if (!kind) return
      e.preventDefault()
      askBlock(kind, dropTarget(placeAt(e.clientX, e.clientY)))
    })
    $('#block-tray').addEventListener('keydown', e => {
      if (!['Enter', ' '].includes(e.key) || !e.target.matches('.tray-item')) return
      e.preventDefault()
      if (!e.repeat) e.target.click()
    })
  }

  /**
   * Input: kind (string), over (string | null): the block it was dropped in, if any
   * Output: Promise<void>
   * Processing: Ask for the name of a new block and add it to that block, else to the one zoomed into; for a file or folder the dialog says the path it will have, cleaned the way the server does (ops/project.py path_inside). A name the server refuses stays in the dialog with the reason.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function askBlock (kind, over = null) {
    const into = over || dropTarget(wb.realBlock(wb.focus))
    const base = folderAround(into)
    const landing = name => {
      const parts = name.replace(/\\/g, '/').split('/').map(p => p.trim()).filter(p => p && p !== '.'), path = parts.join('/')
      if (!path) return ''
      if (parts.includes('..')) return 'Write the path from the folder it is in, without “..”.'
      return `Creates ${!base || path.startsWith(`${base}/`) ? path : `${base}/${path}`} in the project.`
    }
    const label = KINDS.find(k => k[0] === kind)?.[2] || kind
    await wb.askText(`New ${label.toLowerCase()}`, { label: `Name${into ? ` (inside ${wb.blocks()[into]?.name || into})` : ''}`, value: kind === 'file' ? 'new_module.py' : `new-${kind}`, ok: 'Add',
      note: ['file', 'folder'].includes(kind) ? landing : '',
      run: name => wb.commandProblem(`/block add ${kind} ${q(name)}${into ? ` --inside ${q(into)}` : ''}`, { op: 'block.add', args: { kind, name, ...(into ? { inside: into } : {}) } }) })
  }
  document.addEventListener('dragstart', e => {
    const item = e.target.closest?.('.tray-item')
    if (item) { e.dataTransfer.setData('text/plovane-kind', item.dataset.kind); e.dataTransfer.effectAllowed = 'copy' }
  })

  /**
   * Input: none
   * Output: void
   * Processing: Offer the whiteboards built for one job.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function showViews () {
    const kinds = [['structure', 'Structure and work', 'Services, folders and files; what each agent is working on right now.'],
      ['api', 'API requests', 'Endpoints and the calls between them; arrows go green or red with each request.'],
      ['security', 'Security', 'Attacks seen in requests and weak spots in the code.'],
      ['frontend', 'Frontend pages', 'Every page of the app, live, with the links between them.']]
    wb.openModal('Make a whiteboard', `<p class="muted">Each one is its own .plo tab. The AI makes these too when its task needs one.</p><div class="board-picks">${kinds.map(([k, t, d]) => `<button class="board-pick" data-live="make-view" data-kind="${k}"><b>${t}</b><small>${d}</small></button>`).join('')}</div>`, 'WHITEBOARDS')
  }

  document.addEventListener('click', async e => {
    const el = e.target.closest?.('[data-live]')
    if (!el) {  // the click that ends a drag keeps the chooser it just opened
      if (Date.now() - dragEnded > 300 && !e.target.closest?.('#connect-pick')) $('#connect-pick')?.remove()
      if (Date.now() - moveEnded > 300 && !e.target.closest?.('#move-pick')) $('#move-pick')?.remove()
      return
    }
    const act = el.dataset.live; const pick = $('#connect-pick')
    e.preventDefault(); e.stopPropagation()
    if (act === 'explain') wb.once(`why ${el.dataset.endpoint}`, () => explain(el.dataset.endpoint), () => $$('[data-live="explain"]').filter(b => b.dataset.endpoint === el.dataset.endpoint))
    else if (act === 'degree') setDegree(el.dataset.path, el.dataset.degree)
    else if (act === 'lines-ai') setDegree(el.dataset.path, 'lines', document.querySelector('#provider-select')?.value || localStorage.getItem('plovane-provider') || 'anthropic')
    else if (act === 'tray') $('#block-tray').classList.toggle('open')
    else if (act === 'tray-add') askBlock(el.dataset.kind)
    else if (act === 'views') showViews()
    else if (act === 'make-view') {
      $('#modal')?.close()
      try {
        const data = await wb.request('command', { method: 'POST', body: JSON.stringify({ command: `/board make ${el.dataset.kind} --refresh`, confirm: true }) })
        wb.toast(`Made ${data.result?.board}. Open it from the arrow beside the whiteboard tab.`)
      } catch (err) { wb.toast(err.message, true) }
    } else if (act === 'move-apply') {
      const command = $('#move-pick')?.dataset.command
      $('#move-pick')?.remove()
      if (command) wb.runCommand(command)
    } else if (act === 'move-cancel') $('#move-pick')?.remove()
    else if (act.startsWith('arrow-') && pick) {
      const { from, to } = pick.dataset; pick.remove()
      if (act === 'arrow-draw') wb.runCommand(`/arrow put ${q(from)} -> ${q(to)} --type calls`)
      else if (act === 'arrow-api') wb.runCommand(`/connect ${q(from)} -> ${q(to)} --type api`)
      else if (act === 'arrow-import') wb.runCommand(`/connect ${q(from)} -> ${q(to)} --type import`)
    }
  }, true)

  /**
   * Input: none
   * Output: void
   * Processing: Decorate what whiteboard.js just drew with the live state and readable code.
   * Changed by: Claude Code
   * Date: 2026-11-18
   */
  function afterRender () {
    const data = wb.board
    if (!data?.board) return
    const state = live(); const all = wb.blocks(); const focusId = wb.focus; const focus = focusId ? all[focusId] : null
    $$('#blocks [data-block], #blocks [data-tile]').forEach(el => { const b = all[el.dataset.block || el.dataset.tile]; if (b) decorate(el, b, state) })
    const frame = $('#blocks .nest-frame'); const head = frame?.querySelector('header')
    if (head && !focus && data.about) { const small = head.querySelector('small'); if (small) { small.textContent = data.about; small.title = 'What this project is (/project describe)' } }
    const job = state.orchestration[focus ? pathOf(focus) : '']
    if (frame && job && (!focus || ['folder', 'group'].includes(focus.kind))) frame.insertAdjacentHTML('afterbegin', bannerHTML(job, focus ? pathOf(focus) : ''))
    if (focus && pathOf(focus) && state.files[pathOf(focus)]) { frame?.classList.add('is-working'); frame?.style.setProperty('--work-hue', hue(state.files[pathOf(focus)].agent)) }
    const items = wb.items
    $$('#blocks .nest-card.page-card').forEach(card => {
      const b = all[card.dataset.block]; const it = items.get(card.dataset.block)
      if (b && it) card.insertAdjacentHTML('afterend', pageHTML(b, innerOf(it.rect)))  // covers the card's placeholder text
    })
    if (focus?.kind === 'page' && frame) {
      $$('#blocks .nest-empty.big').forEach(n => n.remove())
      const w = parseFloat(frame.style.width); const h = parseFloat(frame.style.height)
      frame.insertAdjacentHTML('afterend', pageHTML(focus, innerOf({ x: 0, y: 0, w, h })))
    }
    colourArrows(state)
    if (focus) { degreeBar(focus); englishBeside(pathOf(focus)) }
    addDots($('#blocks')); addTray()
    clearTimeout(afterRender.timer)
    if (Object.keys(state.files).length) afterRender.timer = setTimeout(() => wb.refresh(), 15000)  // let quiet marks fade
  }

  // Live events: agents working, requests, attacks. Refresh soon after, a few at a time.
  let pending = null
  document.addEventListener('plovane:event', ({ detail: e }) => {
    if (e.kind !== 'live') return
    if (e.what === 'orchestration') wb.toast(`${e.agent} is orchestrating ${e.folder || 'the project'}${e.task ? ': ' + e.task : ''}`)
    if (e.what === 'traffic' && e.threats) wb.toast(`⚠ ${e.threats} suspicious request${e.threats > 1 ? 's' : ''} seen`, true)
    clearTimeout(pending); pending = setTimeout(() => wb.refresh(), 250)
  })

  window.PlovaneLive = { afterRender, lineByLine, showBlocks, setDegree, explain, chooseConnection, askMove }
  if (wb.board) wb.render()
})()
