/*
Input: The widgets in each board reply (what each widget shows now, from backend/whiteboard/widgets.py)
Output: Widgets on block cards (progress bars, status lights, checklists, metrics, timers, logs, notes, glows) and a
  strip at the top of the board for widgets not attached to a block on screen
Processing: Draws each widget by kind with its colour; a highlight makes its block glow; clicking a widget in the strip
  flies to its block
Changed by: Claude Code
Date: 2026-12-14
*/

(() => {
  const wb = window.PlovaneWhiteboard
  if (!wb) return
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  const COLORS = { red: '#d93025', orange: '#e37400', yellow: '#f9ab00', green: '#188038', teal: '#12b5cb', blue: '#1a73e8', purple: '#9334e6', gray: '#5f6368' }
  const STATE_COLOR = { idle: 'gray', working: 'blue', waiting: 'yellow', done: 'green', failed: 'red' }
  const ITEM_MARK = { todo: '○', doing: '◐', done: '✓', failed: '✗' }
  const MAX_ON_CARD = 3

  const widgets = () => wb.board?.widgets || []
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

  /**
   * Input: w (object)
   * Output: string
   * Processing: The inside of one widget, by kind.
   * Changed by: Claude Code
   * Date: 2026-12-14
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
      case 'timer':
        return `${head}<span class="wg-num">${duration(w.elapsed)}</span></div>${w.left != null ? `<div class="wg-text">${duration(w.left)} left</div>` : text}`
      case 'log': {
        const lines = (w.lines || []).slice(-4).map(l => `<li>${esc(l.text)}</li>`).join('')
        return `${head}</div><ul class="wg-log">${lines || '<li class="empty">no lines yet</li>'}</ul>`
      }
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
   * Date: 2026-12-14
   */
  function widgetHTML(w, where) {
    const blocks = wb.blocks?.() || {}
    const on = where === 'strip' && w.on && blocks[w.on] ? `<div class="wg-on">on ${esc(blocks[w.on].name || w.on)}</div>` : ''
    const tip = [label(w), w.text, w.by ? `by ${w.by === 'plovane' ? 'Atlas' : w.by}` : ''].filter(Boolean).join(' · ')
    const cls = ['wg', `wg-${w.kind}`, w.pulse ? 'wg-pulse' : '', w.auto ? 'wg-auto' : '', w.state ? `wg-${w.state}` : ''].join(' ')
    const attrs = where === 'strip' && w.on ? ` data-widget-on="${esc(w.on)}" role="button" tabindex="0"` : ''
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
    if (w.kind === 'highlight') return ''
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
   * Processing: Draw the column of widgets on the left, under the overlay bar: every widget in full, each saying which block it is on (click to go there).
   * Changed by: Claude Code
   * Date: 2026-12-14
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
    }
    const all = widgets()
    host.innerHTML = all.map(w => widgetHTML(w, 'strip')).join('')
    host.hidden = !all.length
  }

  window.PlovaneWidgets = { forBlock, renderStrip }
  if (wb.board) wb.render()
})()
