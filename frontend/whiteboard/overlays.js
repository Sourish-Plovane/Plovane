/*
Input: The overlay state in each board reply (definitions, roles, the person's view and per-block results)
Output: Overlay marks on cards, tiles and the frame, faded cards outside a focused overlay, and arrow colours
Processing: Draws each switched-on overlay with its channel (fill, border, badge, port, icon, and arrow colours from
  rule overlays) at the detail its appearance gives for the block's zoom level; the view bar (explorer.js) switches them
Changed by: Claude Code
Date: 2026-11-25
*/

(() => {
  const wb = window.PlovaneWhiteboard
  if (!wb) return
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  const COLORS = { red: '#d93025', orange: '#e37400', blue: '#1a73e8', green: '#188038', purple: '#9334e6', gray: '#5f6368' }
  const MAX_BADGES = 3

  // One short name per built-in overlay, used wherever it is named: the bar, the Overlays list, tooltips and messages.
  // The bar shows them in this order.
  const NAMES = {
    code_vulnerabilities: 'Vulnerabilities', leaked_secrets: 'Leaked secrets', unauthenticated_endpoints: 'No login check',
    log_errors: 'Errors in logs', test_health: 'Untested code', api_requests: 'API requests', api_endpoints: 'Endpoints',
    library_code: 'Verified code', agent_access: 'Agent access' }

  // What an overlay from a template (backend overlay_templates.py) is called once it is on the board, for the list of the ones that are not yet.
  const TEMPLATE_NAMES = {
    failing_api_calls: 'Failing API calls', slow_api_calls: 'Slow API calls', unguarded_outside_calls: 'Outside calls without error handling',
    outside_edits: 'Changed outside the whiteboard', ai_edits: 'Recent AI changes', untested_changes: 'Changed but untested', error_hot_spots: 'Error hot spots',
    never_ran: 'Code that never ran', todo_markers: 'TODOs', big_files: 'Big files' }

  const overlayState = () => wb.board?.overlays

  /**
   * Input: id (string)
   * Output: string
   * Processing: The name people see for an overlay: the short one for a built-in overlay, else its own label.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function nameOf(id) {
    const spec = overlayState()?.defs?.[id]
    return (spec?.source !== 'custom' && NAMES[id]) || spec?.label || TEMPLATE_NAMES[id] || id
  }

  const colorOf = spec => {
    const c = spec?.style?.color
    return COLORS[c] || (/^#[0-9a-f]{6}$/i.test(c || '') ? c : COLORS.gray)
  }

  /**
   * Input: id (string)
   * Output: boolean
   * Processing: Whether an overlay is switched on; true when the server sent no overlay state (offline demo).
   * Changed by: Claude Code
   * Date: 2026-11-22
   */
  function isOn(id) {
    const s = overlayState()
    return !s || s.active.includes(id)
  }

  /**
   * Input: r (object)
   * Output: number
   * Processing: How many results a block has: its own items, or the count rolled up from inside it.
   * Changed by: Claude Code
   * Date: 2026-11-22
   */
  const amount = r => r.own ? Math.max(r.items.length, r.count || 0) : (r.count || 0)

  /**
   * Input: b (object)
   * Output: object
   * Processing: What every switched-on overlay draws on one block: CSS classes, a style, mark HTML and a tooltip.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function decorate(b) {
    const out = { cls: '', style: '', html: '', tip: '' }
    const s = overlayState()
    if (!s || !b) return out
    const level = String(b.layer)
    const badges = [], ports = [], tips = []
    let fill = null, border = null, icon = ''
    for (const id of s.active) {
      const spec = s.defs[id], r = s.results?.[id]?.[b.id]
      if (!spec || !r || spec.channel === 'chip' || spec.channel === 'arrows') continue  // arrows: explorer.js
      const look = spec.appearance?.[level] || 'hidden'
      if (look === 'hidden') continue
      const n = amount(r)
      if (!n && !r.status) continue
      const first = r.own ? r.items?.[0] : null
      const priority = spec.priority ?? 0, color = COLORS[first?.color] || colorOf(spec)
      for (const item of (r.items || []).slice(0, look === 'detail' ? 8 : 3)) {
        tips.push(`${nameOf(id)}: ${item.message}${item.line ? ` (line ${item.line})` : ''}`)
      }
      if (!r.own && r.count) tips.push(`${nameOf(id)}: ${r.count} inside`)
      if (spec.channel === 'fill') {
        if (r.status && (!fill || priority > fill.priority)) fill = { status: r.status, priority }
        if (look === 'count' && r.count && r.status !== 'tested') {
          badges.push({ text: `${r.count} ${r.status === 'failing' ? 'failing' : 'untested'}`, color: r.status === 'failing' ? COLORS.red : COLORS.orange, priority })
        }
      } else if (spec.channel === 'border') {
        if (!border || priority > border.priority) border = { color, priority }
        if (look === 'count') badges.push({ text: `${n} ${spec.style?.badge || nameOf(id)}`, color, priority })
        else if (look === 'detail' && r.items?.[0]) badges.push({ text: r.items[0].message, color, priority })
      } else if (spec.channel === 'badge') {
        const label = first?.badge || spec.style?.badge || nameOf(id)
        badges.push({ text: look === 'count' ? `${n} ${label}` : look === 'detail' && r.items?.[0] ? r.items[0].message : label, color, priority })
      } else if (spec.channel === 'port') {
        if (look === 'detail' && r.own) ports.push(...r.items.map(i => i.message))
        else ports.push(look === 'count' ? `${n} endpoint${n === 1 ? '' : 's'}` : `${n}`)
      } else if (spec.channel === 'icon') {
        icon = `<span class="ov-icon" style="--c:${color}">${esc(spec.style?.icon || '●')}${look === 'count' && n > 1 ? `<i>${n}</i>` : ''}</span>`
      }
    }
    badges.sort((a, z) => z.priority - a.priority)
    const shown = badges.slice(0, MAX_BADGES).map(x => `<span class="ov-badge" style="--c:${x.color}">${esc(x.text)}</span>`).join('')
    const more = badges.length > MAX_BADGES ? `<span class="ov-badge more">+${badges.length - MAX_BADGES}</span>` : ''
    const portHTML = ports.slice(0, 3).map(p => `<span class="ov-port">⇄ ${esc(p)}</span>`).join('') +
      (ports.length > 3 ? `<span class="ov-port more">+${ports.length - 3}</span>` : '')
    // Flowcharts (/flow make, /flow import): mark decisions and error paths so the shape of the flow reads at a glance.
    if (b.meta?.decision) icon = `<span class="flow-mark decision" title="Decision">◇</span>` + icon
    if (b.meta?.error_path) icon = `<span class="flow-mark error" title="Error path">!</span>` + icon
    out.cls = `${fill ? ` ov-fill ov-fill-${fill.status}` : ''}${border ? ' ov-border' : ''}${b.meta?.decision ? ' flow-decision' : ''}${b.meta?.error_path ? ' flow-error' : ''}`
    out.style = border ? `--ov-border:${border.color};` : ''
    out.html = icon + (shown || more || portHTML ? `<span class="ov-marks">${shown}${more}${portHTML}</span>` : '')
    out.tip = tips.join('\n')
    const kept = focusSet(s)
    if (kept) out.cls += kept.has(b.id) ? ' ov-in-focus' : ' ov-faded'
    return out
  }

  const focusCache = new WeakMap()
  /**
   * Input: s (object, the overlay state)
   * Output: Set<string> | null
   * Processing: With focused overlays: the blocks they found something on, the blocks those sit in, and what they connect
   *   to by an arrow; null when nothing is focused or the focused overlays found nothing (then nothing fades).
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  function focusSet(s) {
    const focus = wb.board?.bases?.view?.focus || []
    if (!focus.length) return null
    if (focusCache.has(s)) return focusCache.get(s)
    const found = new Set()
    for (const id of focus) {
      for (const [bid, r] of Object.entries(s.results?.[id] || {})) {
        if (r && (amount(r) || (r.status && r.status !== 'tested'))) found.add(bid)
      }
    }
    let kept = null
    if (found.size) {
      kept = new Set(found)
      for (const a of Object.values(wb.board?.board?.arrows || {})) {
        if (found.has(a.source)) kept.add(a.target)
        if (found.has(a.target)) kept.add(a.source)
      }
    }
    focusCache.set(s, kept)
    return kept
  }

  const SEVERITY = { red: 5, orange: 4, purple: 3, blue: 2, gray: 1, green: 0 }

  /**
   * Input: id (string, a board arrow id)
   * Output: { color, tip } | null
   * Processing: How switched-on rule overlays colour one arrow: the most urgent colour among them and every message, for
   *   views that draw arrows themselves (the API diagram).
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function arrowLook(id) {
    const s = overlayState(), hits = []
    for (const oid of s?.active || []) {
      const look = s.arrows?.[oid]?.[id], spec = s.defs?.[oid]
      if (look && spec) hits.push({ ...look, label: nameOf(oid), priority: spec.priority ?? 0 })
    }
    if (!hits.length) return null
    hits.sort((a, z) => (SEVERITY[z.color] ?? 1) - (SEVERITY[a.color] ?? 1) || z.priority - a.priority)
    return { color: COLORS[hits[0].color] || COLORS.gray,
             tip: [...new Set(hits.filter(h => h.message).map(h => `${h.label}: ${h.message}`))].join('\n') }
  }

  /**
   * Input: none
   * Output: void
   * Processing: Colour the drawn arrows from switched-on rule overlays. An arrow on screen can stand for several
   *   arrows (between two containers), so it takes the most urgent colour among them (red before green) and lists
   *   every message in its tooltip.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function paintArrows() {
    const s = overlayState(), svg = document.getElementById('connections')
    if (!svg) return
    const blocks = wb.board?.board?.blocks || {}
    const chain = id => {
      const out = new Set()
      for (let b = blocks[id], guard = 0; b && guard < 40; b = blocks[b.parent], guard++) out.add(b.id)
      return out
    }
    const looks = []
    for (const id of s?.active || []) {
      const spec = s.defs?.[id]
      if (!spec) continue
      for (const look of Object.values(s.arrows?.[id] || {})) {
        looks.push({ ...look, label: nameOf(id), priority: spec.priority ?? 0, from: chain(look.source), to: chain(look.target) })
      }
    }
    svg.querySelectorAll('path[data-source]').forEach(path => {
      let text = path.nextElementSibling?.tagName === 'text' ? path.nextElementSibling : null
      if (text?.classList.contains('wb-halo')) text = text.nextElementSibling // sections.js puts a white copy first
      path.style.stroke = ''
      path.classList.remove('ov-arrow')
      path.querySelector('title')?.remove()
      if (text) text.style.fill = ''
      if (!looks.length) return
      const eps = (path.dataset.endpoint || '').split('|').filter(Boolean)
      const hits = looks.filter(l => (l.endpoint && eps.includes(l.endpoint)) ||
        (l.from.has(path.dataset.source) && l.to.has(path.dataset.target)))
      if (!hits.length) return
      hits.sort((a, z) => (SEVERITY[z.color] ?? 1) - (SEVERITY[a.color] ?? 1) || z.priority - a.priority)
      const color = COLORS[hits[0].color] || COLORS.gray
      path.style.stroke = color
      path.classList.add('ov-arrow')
      if (text) text.style.fill = color
      const tip = [...new Set(hits.filter(h => h.message).map(h => `${h.label}: ${h.message}`))].join('\n')
      if (tip) {
        const title = document.createElementNS('http://www.w3.org/2000/svg', 'title')
        title.textContent = tip
        path.append(title)
      }
    })
  }

  /**
   * Input: none
   * Output: void
   * Processing: After each draw: colour arrows from rule overlays and apply readable text (readable.js). Overlays are
   *   switched from the view bar (explorer.js) and described in View layer components (view-setup.js).
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  function afterRender() {
    paintArrows()
    window.PlovaneReadable?.apply()
  }

  window.PlovaneOverlays = { NAMES, nameOf, isOn, decorate, afterRender, paintArrows, arrowLook }
})()
