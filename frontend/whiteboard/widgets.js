/*
Input: The widgets in each board reply (what each widget shows now, from backend/whiteboard/widgets.py)
Output: Widgets on block cards (progress bars, status lights, checklists, metrics, charts, timers, logs, notes, glows),
  animated blocks and arrows, and a strip at the top of the board for widgets not attached to a block on screen
Processing: Draws each widget by kind with its colour; a highlight makes its block glow; an animation moves its block or
  arrow until its seconds run out; a timer counts on between replies, and from its old start after an undo; a click, Enter or Space on a widget in the strip
  flies to its block
Changed by: Claude Code
Date: 2026-12-25
*/

(() => {
  const wb = window.PlovaneWhiteboard
  if (!wb) return
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  const COLORS = { red: '#d93025', orange: '#e37400', yellow: '#f9ab00', green: '#188038', teal: '#12b5cb', blue: '#1a73e8', purple: '#9334e6', gray: '#5f6368' }
  const STATE_COLOR = { idle: 'gray', working: 'blue', waiting: 'yellow', done: 'green', failed: 'red' }
  const ITEM_MARK = { todo: '○', doing: '◐', done: '✓', failed: '✗' }
  const MAX_ON_CARD = 3

  let reply = { board: null, at: 0 }  // the last board reply and when it came: a timer's time is from then
  const widgets = () => { if (wb.board !== reply.board) { reply = { board: wb.board, at: Date.now() }; keepStarts() } return (wb.board?.widgets || []).map(withStart).map(w => w.kind === 'animation' && w.ends_at && Date.now() / 1000 >= w.ends_at ? { ...w, running: false } : w) }
  let stopTimer = null, countTimer = null
  const counts = w => w.kind === 'timer' && !('left' in w)  // on its own, not after a task
  const starts = { key: '', at: {} }  // when each timer started (timer id: ms)

  /**
   * Input: none
   * Output: void
   * Processing: Remember when the timers in the last reply started. The server forgets it when a timer is removed, so an undo brings the timer back without a time. Kept in the browser per project, so a reload keeps it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function keepStarts() {
    const key = `plovane-timers:${wb.board?.project || ''}`
    if (key !== starts.key) { starts.key = key; try { starts.at = JSON.parse(localStorage.getItem(key)) || {} } catch (_) { starts.at = {} } }
    let changed = false
    for (const w of (wb.board?.widgets || []).filter(w => counts(w) && w.elapsed != null)) {
      const start = reply.at - w.elapsed * 1000
      if (Math.abs((starts.at[w.id] || 0) - start) < 2000) continue  // the same start: the server rounds to seconds
      delete starts.at[w.id]  // so the newest are last
      starts.at[w.id] = start
      changed = true
    }
    if (changed) { starts.at = Object.fromEntries(Object.entries(starts.at).slice(-200)); try { localStorage.setItem(key, JSON.stringify(starts.at)) } catch (_) { /* then only until a reload */ } }
  }
  /**
   * Input: w (object: a widget from the board reply)
   * Output: object
   * Processing: A timer that came back without its start counts from the start it had.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  const withStart = w => counts(w) && w.elapsed == null && starts.at[w.id] ? { ...w, elapsed: Math.max(0, (reply.at - starts.at[w.id]) / 1000) } : w

  /**
   * Input: none
   * Output: void
   * Processing: Redraw the board when the next running animation's seconds run out, so it stops on time.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function scheduleStop() {
    clearTimeout(stopTimer)
    const ends = widgets().filter(w => w.kind === 'animation' && w.running && w.ends_at).map(w => w.ends_at)
    if (ends.length) stopTimer = setTimeout(() => wb.render(), Math.max(50, (Math.min(...ends) - Date.now() / 1000) * 1000 + 50))
  }
  /**
   * Input: w (object: a timer widget)
   * Output: {on (boolean), elapsed (number | null), left (number | null)} (seconds)
   * Processing: A timer's time now. One that follows a task stands still once the task has ended.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function clock(w) {
    const on = w.elapsed != null && (!('left' in w) || w.state === 'working' || w.state === 'waiting'), since = on ? (Date.now() - reply.at) / 1000 : 0
    return { on, elapsed: w.elapsed == null ? null : w.elapsed + since, left: w.left == null ? null : Math.max(0, w.left - since) }
  }

  /**
   * Input: none
   * Output: void
   * Processing: Write the running timers' time on the cards and in the strip, every second while there is one.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function countOn() {
    clearTimeout(countTimer)
    const going = new Map(widgets().filter(w => w.kind === 'timer').map(w => [w.id, clock(w)]).filter(([, c]) => c.on))
    document.querySelectorAll('[data-timer]').forEach(n => { const c = going.get(n.dataset.timer); if (c) n.textContent = 'left' in n.dataset ? `${duration(c.left)} left` : duration(c.elapsed) })
    if (going.size) countTimer = setTimeout(countOn, 1000)
  }
  const colorOf = w => COLORS[w.color] || COLORS[STATE_COLOR[w.state]] || COLORS.blue
  const label = w => w.label || w.id

  /**
   * Input: seconds (number)
   * Output: string
   * Processing: A duration in a few characters: 45s, 12m, 1h 5m.
   * Changed by: Claude Code
   * Date: 2026-12-14
   */
  function duration(seconds) {
    if (seconds == null || isNaN(seconds)) return '–'
    const s = Math.max(0, Math.round(seconds))
    if (s < 60) return `${s}s`
    if (s < 3600) return `${Math.round(s / 60)}m`
    return `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m`
  }

  /**
   * Input: values (number[])
   * Output: string
   * Processing: A small sparkline of recent values as SVG.
   * Changed by: Claude Code
   * Date: 2026-12-14
   */
  function sparkline(values) {
    const nums = (values || []).filter(v => typeof v === 'number')
    if (nums.length < 2) return ''
    const lo = Math.min(...nums), hi = Math.max(...nums), span = hi - lo || 1
    const points = nums.map((v, i) => `${(i / (nums.length - 1)) * 100},${28 - ((v - lo) / span) * 26}`).join(' ')
    return `<svg class="wg-spark" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true"><polyline points="${points}"/></svg>`
  }

  const PALETTE = ['blue', 'orange', 'green', 'purple', 'teal', 'red', 'yellow', 'gray']

  /**
   * Input: w (object)
   * Output: string
   * Processing: A chart widget as SVG: a line or area over its points, bars with labels, or a pie with a legend.
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function chart(w) {
    const nums = (w.points || []).filter(v => typeof v === 'number')
    if (!nums.length) return '<div class="wg-text">no points yet</div>'
    const labels = w.labels || []
    const color = colorOf(w)
    const style = w.style || 'line'
    if (style === 'pie') {
      const total = nums.reduce((a, b) => a + Math.max(0, b), 0) || 1
      let angle = -Math.PI / 2
      const slices = nums.map((v, i) => {
        const share = Math.max(0, v) / total, next = angle + share * 2 * Math.PI
        const big = share > 0.5 ? 1 : 0
        const [x1, y1, x2, y2] = [50 + 40 * Math.cos(angle), 50 + 40 * Math.sin(angle), 50 + 40 * Math.cos(next), 50 + 40 * Math.sin(next)]
        const d = share >= 0.999 ? 'M50,10 A40,40 0 1 1 49.99,10 Z' : `M50,50 L${x1.toFixed(2)},${y1.toFixed(2)} A40,40 0 ${big} 1 ${x2.toFixed(2)},${y2.toFixed(2)} Z`
        angle = next
        return `<path d="${d}" fill="${COLORS[PALETTE[i % PALETTE.length]]}"><title>${esc(labels[i] ?? i + 1)}: ${esc(v)}</title></path>`
      }).join('')
      const legend = nums.map((v, i) => `<li><span style="background:${COLORS[PALETTE[i % PALETTE.length]]}"></span>${esc(labels[i] ?? i + 1)} <b>${esc(v)}</b></li>`).slice(0, 6).join('')
      return `<div class="wg-pie"><svg viewBox="0 0 100 100" role="img" aria-label="${esc(label(w))}">${slices}</svg><ul class="wg-legend">${legend}</ul></div>`
    }
    const lo = Math.min(0, ...nums), hi = Math.max(...nums, lo + 1), span = hi - lo
    const y = v => 54 - ((v - lo) / span) * 50
    if (style === 'bar') {
      const width = 100 / nums.length
      const bars = nums.map((v, i) => `<rect x="${(i * width + width * 0.15).toFixed(2)}" y="${y(Math.max(v, 0)).toFixed(2)}" width="${(width * 0.7).toFixed(2)}" height="${Math.abs(y(v) - y(0)).toFixed(2)}" fill="${color}"><title>${esc(labels[i] ?? i + 1)}: ${esc(v)}</title></rect>`).join('')
      const names = labels.length ? `<div class="wg-axis">${labels.slice(0, nums.length).map(l => `<span>${esc(l)}</span>`).join('')}</div>` : ''
      return `<svg class="wg-plot" viewBox="0 0 100 56" preserveAspectRatio="none" role="img" aria-label="${esc(label(w))}">${bars}</svg>${names}`
    }
    const step = nums.length > 1 ? 100 / (nums.length - 1) : 0
    const line = nums.map((v, i) => `${(i * step).toFixed(2)},${y(v).toFixed(2)}`).join(' ')
    const area = style === 'area' ? `<polygon points="0,${y(lo)} ${line} ${((nums.length - 1) * step).toFixed(2)},${y(lo)}" fill="${color}" opacity="0.18"/>` : ''
    return `<svg class="wg-plot" viewBox="0 0 100 56" preserveAspectRatio="none" role="img" aria-label="${esc(label(w))}">${area}<polyline points="${line}" fill="none" stroke="${color}" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg><div class="wg-axis"><span>${esc(labels[0] ?? '')}</span><span>min ${esc(Math.min(...nums))} · max ${esc(Math.max(...nums))}</span></div>`
  }

  /**
   * Input: w (object)
   * Output: string
   * Processing: The inside of one widget, by kind.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function body(w) {
    const text = w.text ? `<div class="wg-text">${esc(w.text)}</div>` : ''
    const head = `<div class="wg-head">${w.icon ? `<span class="wg-icon">${esc(w.icon)}</span>` : ''}<b>${esc(label(w))}</b>`
    switch (w.kind) {
      case 'progress': {
        const pct = w.percent ?? 0
        const amount = w.value == null ? '' : (w.unit === '%' || w.max == null || w.max === 100 ? `${Math.round(pct)}%` : `${w.value} / ${w.max}${w.unit ? ' ' + esc(w.unit) : ''}`)
        return `${head}<span class="wg-num">${amount}</span></div><div class="wg-bar" role="progressbar" aria-valuenow="${Math.round(pct)}" aria-valuemin="0" aria-valuemax="100"><span style="width:${pct}%"></span></div>${text}`
      }
      case 'status':
        return `<div class="wg-head"><span class="wg-dot ${esc(w.state || 'idle')}"></span><b>${esc(label(w))}</b><span class="wg-num">${esc(w.state || 'idle')}</span></div>${text}`
      case 'checklist': {
        const items = w.items || [], done = items.filter(i => i.state === 'done').length
        const rows = items.slice(0, 6).map(i => `<li class="${esc(i.state)}"><span>${ITEM_MARK[i.state] || '○'}</span>${esc(i.text)}</li>`).join('')
        return `${head}<span class="wg-num">${done}/${items.length}</span></div><ul class="wg-items">${rows}${items.length > 6 ? `<li class="more">+${items.length - 6} more</li>` : ''}</ul>${text}`
      }
      case 'metric':
        return `${head}</div><div class="wg-value"><span class="wg-big">${esc(w.value ?? '–')}</span>${w.unit ? `<span class="wg-unit">${esc(w.unit)}</span>` : ''}${w.max != null ? `<span class="wg-unit">/ ${esc(w.max)}</span>` : ''}</div>${sparkline(w.history)}${text}`
      case 'timer': {
        const { elapsed, left } = clock(w)
        return `${head}<span class="wg-num" data-timer="${esc(w.id)}">${duration(elapsed)}</span></div>${left != null ? `<div class="wg-text" data-timer="${esc(w.id)}" data-left>${duration(left)} left</div>` : text}`
      }
      case 'log': {
        const lines = (w.lines || []).slice(-4).map(l => `<li>${esc(l.text)}</li>`).join('')
        return `${head}</div><ul class="wg-log">${lines || '<li class="empty">no lines yet</li>'}</ul>`
      }
      case 'chart':
        return `${head}${['line', 'area', undefined].includes(w.style) ? `<span class="wg-num">${esc(w.value ?? '')}${w.unit ? ' ' + esc(w.unit) : ''}</span>` : ''}</div>${chart(w)}${text}`
      case 'animation':
        return `${head}<span class="wg-num">${esc(w.effect)}${w.running ? '' : ' · done'}</span></div>${text}`
      case 'note':
        return `${head}</div>${text}`
      case 'highlight':
        return `${head}</div>${text}`
      default:
        return `${head}</div>${text}`
    }
  }

  /**
   * Input: w (object), where (string)
   * Output: string
   * Processing: One widget as HTML; where is "card" or "strip" (the strip also says which block it belongs to).
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function widgetHTML(w, where) {
    const blocks = wb.blocks?.() || {}
    const on = where === 'strip' && w.on && blocks[w.on] ? `<div class="wg-on">on ${esc(blocks[w.on].name || w.on)}</div>` : ''
    const tip = [label(w), w.text, w.by ? `by ${w.by === 'plovane' ? 'Atlas' : w.by}` : ''].filter(Boolean).join(' · ')
    const cls = ['wg', `wg-${w.kind}`, w.pulse ? 'wg-pulse' : '', w.auto ? 'wg-auto' : '', w.state ? `wg-${w.state}` : ''].join(' ')
    const attrs = where === 'strip' && w.on ? ` data-widget="${esc(w.id)}" data-widget-on="${esc(w.on)}" role="button" tabindex="0"` : ''
    return `<div class="${cls}" style="--wg:${colorOf(w)}" title="${esc(tip)}"${attrs}>${body(w)}${on}</div>`
  }

  /**
   * Input: w (object)
   * Output: string
   * Processing: A widget as a small sign for a card too small to hold it: a thin bar, a dot or a count.
   * Changed by: Claude Code
   * Date: 2026-12-14
   */
  function mini(w) {
    const tip = esc([label(w), w.text].filter(Boolean).join(' · '))
    if (w.kind === 'progress') return `<span class="wg-mini-bar" title="${tip}" style="--wg:${colorOf(w)}"><span style="width:${w.percent ?? 0}%"></span></span>`
    if (w.kind === 'status') return `<span class="wg-dot ${esc(w.state || 'idle')}" title="${tip}" style="--wg:${colorOf(w)}"></span>`
    if (w.kind === 'checklist') { const items = w.items || []; return `<span class="wg-mini-tag" title="${tip}" style="--wg:${colorOf(w)}">✓ ${items.filter(i => i.state === 'done').length}/${items.length}</span>` }
    if (w.kind === 'metric') return `<span class="wg-mini-tag" title="${tip}" style="--wg:${colorOf(w)}">${esc(w.value ?? '–')}${w.unit ? esc(w.unit) : ''}</span>`
    if (w.kind === 'highlight' || w.kind === 'animation') return ''
    if (w.kind === 'chart') return `<span class="wg-mini-tag" title="${tip}" style="--wg:${colorOf(w)}">📈 ${esc(w.value ?? '')}</span>`
    return `<span class="wg-mini-tag" title="${tip}" style="--wg:${colorOf(w)}">${w.kind === 'note' ? '✎' : w.kind === 'log' ? '≡' : '⏱'}</span>`
  }

  /**
   * Input: id (string), font (number), compact (boolean)
   * Output: object
   * Processing: What a block card shows from its widgets: a class and colour for a glow, and the widgets themselves (small signs on a compact card).
   * Changed by: Claude Code
   * Date: 2026-12-14
   */
  function forBlock(id, font, compact) {
    const mine = widgets().filter(w => w.on === id)
    if (!mine.length) return { cls: '', style: '', html: '' }
    const moving = mine.filter(w => w.kind === 'animation' && w.running)
    const motion = moving.map(w => ` wg-anim wg-anim-${esc(w.effect)}`).join('')
    const motionStyle = moving.length ? `--wg-anim:${colorOf(moving[0])};` : ''
    const decorate = r => ({ ...r, cls: r.cls + motion, style: r.style + motionStyle })
    const result = forBlockInner(mine, font, compact)
    return decorate(result)
  }

  /**
   * Input: mine (object[]), font (number), compact (boolean)
   * Output: object
   * Processing: The glow and widget HTML of one block card (animations are added by forBlock).
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function forBlockInner(mine, font, compact) {
    mine = mine.filter(w => w.kind !== 'animation')
    if (!mine.length) return { cls: '', style: '', html: '' }
    const glow = mine.find(w => w.kind === 'highlight')
    if (compact) {
      const signs = mine.map(mini).filter(Boolean).join('')
      return { cls: glow ? ` wg-glow${glow.pulse ? ' wg-glow-pulse' : ''}` : '', style: glow ? `--wg-glow:${colorOf(glow)};` : '', html: signs ? `<span class="wg-minis">${signs}</span>` : '' }
    }
    const shown = mine.filter(w => w.kind !== 'highlight' || w.text)
    const extra = shown.length > MAX_ON_CARD ? `<div class="wg wg-more">+${shown.length - MAX_ON_CARD} more</div>` : ''
    const html = shown.length ? `<div class="wg-stack" style="font-size:${Math.max(6, (font || 12) * 0.62)}px">${shown.slice(0, MAX_ON_CARD).map(w => widgetHTML(w, 'card')).join('')}${extra}</div>` : ''
    return { cls: glow ? ` wg-glow${glow.pulse ? ' wg-glow-pulse' : ''}` : '', style: glow ? `--wg-glow:${colorOf(glow)};` : '', html }
  }

  /**
   * Input: none
   * Output: void
   * Processing: Draw the column of widgets on the left, under the bar that says where you are: every widget in full, each saying which block it is on (click it, or press Enter or Space on it, to go there). The keyboard stays on the widget it was on.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function renderStrip() {
    const viewport = document.getElementById('canvas-viewport')
    if (!viewport) return
    let host = document.getElementById('widget-strip')
    if (!host) {
      host = document.createElement('div')
      host.id = 'widget-strip'
      host.className = 'widget-strip'
      host.setAttribute('aria-label', 'What Atlas and your agents are doing')
      viewport.append(host)
      host.addEventListener('click', e => {
        const target = e.target.closest('[data-widget-on]')
        if (target) wb.flyTo?.(target.dataset.widgetOn)
      })
      host.addEventListener('keydown', e => {
        if ((e.key !== 'Enter' && e.key !== ' ') || e.ctrlKey || e.metaKey || e.altKey || !e.target.matches('[data-widget-on]')) return
        e.preventDefault()
        if (!e.repeat) e.target.click()
      })
    }
    const at = host.contains(document.activeElement) ? document.activeElement.dataset.widget : null
    const all = widgets().filter(w => w.kind !== 'animation' || !w.arrow)
    host.innerHTML = all.map(w => widgetHTML(w, 'strip')).join('')
    host.hidden = !all.length
    if (at) [...host.children].find(n => n.dataset.widget === at)?.focus({ preventScroll: true })
    animateArrows()
    scheduleStop()
    countOn()
  }

  /**
   * Input: none
   * Output: void
   * Processing: Give each arrow with a running animation its effect class and colour (either direction matches).
   * Changed by: Claude Code
   * Date: 2026-12-16
   */
  function animateArrows() {
    const svg = document.getElementById('connections')
    if (!svg) return
    svg.querySelectorAll('path.wg-anim').forEach(p => { p.classList.remove('wg-anim', ...[...p.classList].filter(c => c.startsWith('wg-anim-'))); p.style.removeProperty('--wg-anim') })
    for (const w of widgets()) {
      if (w.kind !== 'animation' || !w.arrow || !w.running) continue
      const [a, b] = w.arrow.split(' -> ')
      svg.querySelectorAll('path[data-source][data-target]').forEach(p => {
        const s = p.dataset.source, t = p.dataset.target
        if ((s === a && t === b) || (s === b && t === a)) {
          p.classList.add('wg-anim', `wg-anim-${w.effect}`)
          p.style.setProperty('--wg-anim', colorOf(w))
        }
      })
    }
  }

  window.PlovaneWidgets = { forBlock, renderStrip }
  if (wb.board) wb.render()
})()
