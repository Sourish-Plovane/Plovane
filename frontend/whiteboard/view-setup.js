/*
Input: The whiteboard API (window.PlovaneWhiteboard) and the board reply's bases and overlays
Output: The "Atlas asks" card that assembles a setup from a few questions, the View layer components panel (every base,
  setup, overlay and linked .plo file, with everything known about each), and linking a .plo file
Processing: Asks /setup ask one question at a time (options, or a typed answer of your own), and runs /base use,
  /setup use, /overlay on|off|focus and /plo link|unlink from the panel
Changed by: Claude Code
Date: 2026-12-25
*/

(() => {
  const wb = window.PlovaneWhiteboard
  if (!wb) return
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  const ASKED_KEY = 'plovane-view-setup-asked'
  const ask = { answers: {}, step: null, busy: false, invite: false, asked: 0, typed: null }  // asked: counts what was asked of Atlas, so an answer to an earlier question or a closed card changes nothing; typed: {id, text}, the own answer last sent and its question

  /**
   * Input: text (string)
   * Output: Promise<object>
   * Processing: Run one command and refresh the board; returns the command's result.
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  async function command(text) {
    const reply = await wb.request('command', { method: 'POST', body: JSON.stringify({ command: text }) })
    if (reply?.error) throw new Error(reply.error.message || reply.error.code)
    await wb.refresh()
    return reply?.result || reply?.data?.result || {}
  }

  // -------------------------------------------------------------- Atlas asks -----

  const card = document.createElement('section')
  card.className = 'vs-ask'
  card.hidden = true
  card.setAttribute('role', 'dialog')
  card.setAttribute('aria-label', 'Atlas asks how to set up your view')
  ;(document.querySelector('.canvas-area') || document.body).append(card)

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Start (or restart) the questions.
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  async function start() {
    ask.answers = {}
    ask.typed = null
    ask.invite = false
    localStorage.setItem(ASKED_KEY, '1')
    await next()
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Send the answers so far; show the next question, or (all answered) say what Atlas put together. An answer that comes after the card was closed, or after something else was asked, is not shown.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function next() {
    const mine = ++ask.asked
    let step
    ask.busy = true; paint()
    try {
      const answers = JSON.stringify(ask.answers).replace(/'/g, "’")
      step = await command(`/setup ask --answers '${answers}'`)
    } catch (e) { step = { error: e.message } }
    if (mine !== ask.asked) return
    ask.step = step; ask.busy = false; paint()
  }

  /**
   * Input: none
   * Output: void
   * Processing: Draw the card: the question with its options and a box for your own answer, or the result. An own answer stays in the box while its question is on screen, so one that Atlas could not match can be changed.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function paint() {
    const step = ask.step
    card.hidden = !step && !ask.busy && !ask.invite
    card.classList.toggle('vs-invite', ask.invite && !step && !ask.busy)
    if (card.hidden) return
    if (card.classList.contains('vs-invite')) {
      card.innerHTML = `<span class="vs-avatar">✦</span><span>Atlas can set up this view for you in three quick questions.</span>
        <button data-vs-restart>Set up my view</button><button class="secondary" data-vs-close>Not now</button>`
      dock()
      return
    }
    dock()
    const head = `<header><span class="vs-avatar">✦</span><b>Atlas asks</b><button class="vs-close" data-vs-close aria-label="Close">×</button></header>`
    if (ask.busy && !step) { card.innerHTML = `${head}<p class="vs-q">Thinking…</p>`; return }
    if (step.error) { card.innerHTML = `${head}<p class="vs-q">I couldn't set up your view: ${esc(step.error)}</p>`; return }
    const notes = (step.notes || []).map(n => `<p class="vs-note">${esc(n.charAt(0).toUpperCase() + n.slice(1))}.</p>`).join('')
    if (step.done) {
      const s = step.setup, B = wb.board?.bases
      const overlays = (s.overlays || []).map(id => wb.board?.overlays?.defs?.[id]?.label || id)
      card.innerHTML = `${head}${notes}<p class="vs-q">Your view is set up: <b>${esc(s.label)}</b>.</p>
        <ul class="vs-sum"><li>Base: <b>${esc(B?.bases?.[s.base]?.label || s.base)}</b></li>
        <li>Overlays: ${overlays.length ? overlays.map(esc).join(', ') : 'none'}</li>
        ${s.focus?.length ? `<li>Focused on: ${s.focus.map(id => esc(wb.board?.overlays?.defs?.[id]?.label || id)).join(', ')}</li>` : ''}</ul>
        <footer><button class="secondary" data-vs-restart>Start again</button><button data-vs-close>Done</button></footer>`
      return
    }
    const q = step.question, asked = Object.keys(ask.answers).length
    card.innerHTML = `${head}<div class="vs-dots">${[0, 1, 2].map(i => `<i class="${i < asked ? 'done' : i === asked ? 'now' : ''}"></i>`).join('')}</div>${notes}
      <p class="vs-q">${esc(q.question)}</p>
      <div class="vs-options">${q.options.map((o, i) => `<button class="vs-option" data-vs-pick="${esc(o.id)}"><b>${i + 1}. ${esc(o.label)}</b><small>${esc(o.description)}</small></button>`).join('')}</div>
      <form class="vs-other" data-vs-other><input name="other" placeholder="Other: type your own answer" autocomplete="off" aria-label="Your own answer"><button>Send</button></form>
      ${asked ? '<footer><button class="secondary" data-vs-back>Back</button></footer>' : ''}`
    const own = card.querySelector('.vs-other input')
    if (ask.typed?.id === q.id) { own.value = ask.typed.text; own.focus() } else card.querySelector('.vs-option')?.focus()
  }

  /**
   * Input: none
   * Output: void
   * Processing: Put the invite where it covers no control and no card: in the empty right end of the overlay bar when it
   *   fits there, else on a line of its own under the board's name. The questions themselves open at the bottom, above the prompt panel when that lies over the board, no taller than the room under the bars (in a very low window they may cover the bars, never the prompt).
   *   Placed again whenever the bar or that panel shows, hides or resizes, or the board's width changes. The board and the agents make room for it
   *   (plovane:invite).
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function dock() {
    const bar = document.querySelector('.ex-bar'), area = card.parentElement, invite = !card.hidden && card.classList.contains('vs-invite')
    if (!dock.watched) { dock.watched = true; new ResizeObserver(() => dock()).observe(area); for (const moved of ['plovane:bars', 'plovane:dock']) document.addEventListener(moved, () => dock()) }  // the bar can appear after the invite
    const told = () => { const now = invite ? `${card.style.top} ${card.offsetHeight} ${card.classList.contains('vs-docked')}` : ''; if (now !== (dock.was || '')) { dock.was = now; document.dispatchEvent(new CustomEvent('plovane:invite')) } }
    if (invite) card.style.maxHeight = ''  // the questions keep theirs, and with it how far they are scrolled
    if (!invite) {
      card.classList.remove('vs-docked'); card.style.top = ''
      if (!card.hidden) { // the questions open from the bottom up to the last bar, and scroll in a short window
        const A = area.getBoundingClientRect(), bars = [...area.querySelectorAll('.canvas-toolbar, .ex-bar, #focus-bar')].filter(n => n.offsetHeight).map(n => n.getBoundingClientRect().bottom)
        const panel = document.querySelector('.prompt-dock'), over = panel?.offsetHeight ? Math.max(0, Math.round(A.bottom - panel.getBoundingClientRect().top)) : 0
        card.style.setProperty('--dock-over', `${over}px`)
        const room = A.height - (parseFloat(getComputedStyle(card).bottom) || 24) - 8 // up to the top of the board
        card.style.maxHeight = `${Math.round(Math.max(Math.min(140, room), room - Math.max(0, ...bars.map(b => b - A.top))))}px`
      }
      return told()
    }
    const last = bar && !bar.hidden && bar.offsetHeight > 0 ? [...bar.children].filter(n => n.offsetWidth).pop() : null
    card.classList.toggle('vs-docked', !!last)
    if (last && bar.getBoundingClientRect().right - last.getBoundingClientRect().right >= card.offsetWidth + 24) { card.style.top = `${bar.offsetTop + Math.max(0, (bar.offsetHeight - 32) / 2)}px`; return told() }
    card.classList.remove('vs-docked')
    const name = document.querySelector('#focus-bar'), from = name?.offsetHeight ? name : bar
    card.style.top = from ? `${from.getBoundingClientRect().bottom - area.getBoundingClientRect().top + 8}px` : ''
    told()
  }

  /**
   * Input: value (string), typed (boolean): the person's own words, not one of the options
   * Output: Promise<void>
   * Processing: Record an answer to the question on screen and move on.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function answer(value, typed = false) {
    const q = ask.step?.question
    if (!q || !String(value).trim()) return
    ask.typed = typed ? { id: q.id, text: value } : null
    ask.answers[q.id] = String(value).trim()
    await next()
  }

  // It slides into place, so what makes room for it looks again once it is there.
  card.addEventListener('animationend', e => { if (e.target === card) document.dispatchEvent(new CustomEvent('plovane:invite')) })

  card.addEventListener('click', e => {
    const t = e.target.closest('[data-vs-pick],[data-vs-close],[data-vs-restart],[data-vs-back]')
    if (!t) return
    if (t.dataset.vsPick) return answer(t.dataset.vsPick)
    if (t.dataset.vsRestart !== undefined) return start()
    if (t.dataset.vsBack !== undefined) {
      const keys = Object.keys(ask.answers)
      delete ask.answers[keys[keys.length - 1]]
      ask.typed = null
      return next()
    }
    close()
  })
  card.addEventListener('submit', e => {
    e.preventDefault()
    if (window.PlovaneSecretBox?.takeFrom?.(e.target.elements.other)) return
    answer(e.target.elements.other.value, true)
  })
  card.addEventListener('keydown', e => {
    if (e.key === 'Escape') close()
    const n = Number(e.key)
    if (n && !e.target.closest('input')) card.querySelectorAll('.vs-option')[n - 1]?.click()
  })

  // ------------------------------------------------------ View layer components -----

  /**
   * Input: from (string | undefined), builtin (boolean)
   * Output: string
   * Processing: Where a definition comes from, in words.
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  const origin = (from, builtin) => from ? `from ${esc(from)}` : builtin ? 'built in' : 'this board'

  /**
   * Input: none
   * Output: string
   * Processing: The panel's HTML: bases, setups, overlays (what each shows, how it is drawn, what it found, its .plo) and linked files.
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  function componentsHTML() {
    const B = wb.board?.bases, s = wb.board?.overlays
    if (!B || !s) return '<p>Layer components need the whiteboard server.</p>'
    const view = B.view || {}
    const where = { flow: 'the diagram of the parts and what talks to what', parts: 'what each file does', folders: 'the folders and files', none: 'nothing' }
    const bases = Object.entries(B.bases).map(([id, b]) => `<tr class="${view.base === id ? 'current' : ''}">
      <td><b>${esc(b.label)}</b><small>${esc(id)} · ${origin(b.from, B.builtin_bases.includes(id) && !wb.board.board?.bases?.[id])}</small></td>
      <td>${esc(b.description || '')}<small>Top: ${where[b.top || 'flow']}. Under it: ${where[b.bottom || 'parts']}.${b.hide ? ' Hides some blocks.' : ''}</small></td>
      <td>${view.base === id ? '<span class="vs-tag">Using</span>' : `<button data-vc-base="${esc(id)}">Use</button>`}</td></tr>`).join('')
    const setups = Object.entries(B.setups).map(([id, x]) => `<tr class="${view.setup === id ? 'current' : ''}">
      <td><b>${esc(x.label)}</b><small>${esc(id)} · ${origin(x.from, B.builtin_setups.includes(id) && !wb.board.board?.setups?.[id])}</small></td>
      <td>${esc(x.description || '')}<small>Base: ${esc(B.bases[x.base]?.label || x.base)} · overlays: ${(x.overlays || []).map(o => esc(s.defs[o]?.label || o)).join(', ') || 'none'}${x.focus?.length ? ` · focus: ${x.focus.map(esc).join(', ')}` : ''} · starts at level ${x.level ?? 1}</small></td>
      <td>${view.setup === id ? '<span class="vs-tag">Using</span>' : `<button data-vc-setup="${esc(id)}">Use</button>`}</td></tr>`).join('')
    const channel = { fill: 'colours the block', border: 'outlines the block', badge: 'puts a badge on the block', chip: 'puts chips on the block', icon: 'puts an icon on the block', port: 'lists endpoints on the block', arrows: 'draws or colours arrows', line_highlight: 'highlights lines of code' }
    const overlays = Object.entries(s.defs).map(([id, spec]) => {
      const on = s.active.includes(id), group = spec.source === 'group', kids = Object.keys(s.defs).filter(k => s.defs[k].parent === id)
      const r = s.results?.[id] || {}, hits = Object.values(r).filter(x => x?.own).length + Object.keys(s.arrows?.[id] || {}).length + (Array.isArray(r.arrows) ? r.arrows.length : 0)
      const kind = group ? 'Group of checks' : spec.source === 'premade' ? 'Built-in check' : spec.rules ? 'Your own rules' : 'Pattern match'
      const made = spec.author ? `made by ${spec.author === 'plovane' ? 'Atlas' : esc(spec.author)}` : ''
      const about = spec.description || B.about_checks?.[id] || ''
      const plo = B.plo?.[id] || ''
      return `<details class="vc-overlay ${on ? 'on' : ''}"><summary><span class="vc-dot" style="--c:${esc(spec.style?.color || 'gray')}"></span><b>${esc(spec.label || id)}</b>
        <small>${kind}${spec.parent ? ` · in ${esc(s.defs[spec.parent]?.label || spec.parent)}` : ''} · ${on ? (group ? 'on' : `on · found ${hits}`) : 'off'}${view.focus?.includes(id) ? ' · focused' : ''}</small>
        <span class="vc-actions">${group ? '' : `<button data-vc-toggle="${esc(id)}">${on ? 'Turn off' : 'Turn on'}</button>`}${on && !group ? `<button class="secondary" data-vc-focus="${esc(id)}">${view.focus?.includes(id) ? 'Unfocus' : 'Focus'}</button>` : ''}</span></summary>
        <dl><dt>What it shows</dt><dd>${esc(about || 'No description.')}</dd>
        <dt>How it is drawn</dt><dd>${group ? `It holds ${kids.map(k => esc(s.defs[k]?.label || k)).join(', ')}.` : `It ${channel[spec.channel] || 'marks blocks'}${spec.style?.color ? ` in ${esc(spec.style.color)}` : ''}${spec.style?.badge ? ` labelled “${esc(spec.style.badge)}”` : ''}.`}</dd>
        <dt>Where it comes from</dt><dd>${id} · ${origin(spec.from, spec.source === 'premade' || group)}${made ? ` · ${made}` : ''}</dd>
        ${s.unavailable?.[id] ? `<dt>Problem</dt><dd class="vc-warn">${esc(s.unavailable[id])}</dd>` : ''}
        ${plo ? `<dt>In .plo</dt><dd><pre>${esc(plo)}</pre></dd>` : ''}</dl></details>`
    }).join('') || '<p class="vc-empty">No overlays on this board yet. Switch on a built-in check in the row above the board, or ask Atlas for one.</p>'
    const links = (B.links || []).map(f => `<li><code>${esc(f)}</code> <button class="secondary" data-vc-unlink="${esc(f)}">Unlink</button></li>`).join('') || '<li class="vc-empty">No linked files.</li>'
    return `<div class="vc">
      <p class="vc-lead">A <b>base</b> is the sheet you look at. An <b>overlay</b> is a filter that shows one aspect of the code on it. A <b>setup</b> is a base with overlays, ready to use. All of them are written in the board's .plo file.</p>
      <h3>Bases</h3><table>${bases}</table>
      <h3>Setups</h3><table>${setups}</table>
      <h3>Overlays</h3>${overlays}
      <h3>Linked .plo files</h3><ul class="vc-links">${links}</ul>
      <div class="modal-actions"><button class="secondary" data-vc-link>Link a .plo file…</button><button class="secondary" data-vc-ask>✦ Set up my view with Atlas…</button><button data-action="close-modal">Close</button></div></div>`
  }

  /**
   * Input: none
   * Output: void
   * Processing: Open (or redraw) the View layer components panel.
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  function components() {
    wb.openModal('Layer components', componentsHTML(), 'BASES, SETUPS AND OVERLAYS')
  }

  /**
   * Input: none
   * Output: void
   * Processing: Draw the panel again with what changed, if it is still the dialog on screen.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function redrawPanel() { if (document.querySelector('#modal[open] .vc')) document.getElementById('modal-body').innerHTML = componentsHTML() }

  /**
   * Input: text (string)
   * Output: Promise<void>
   * Processing: Run a command from the panel, once while it runs, then redraw the panel with what changed.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function fromPanel(text) {
    try { await wb.once('layer components', () => command(text), () => document.querySelectorAll('#modal .vc table button, #modal .vc-actions button, #modal [data-vc-unlink]')) } catch (e) { wb.toast(e.message, true) }
    redrawPanel()
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Ask for a .plo file in the project and link it. A refusal stays in the dialog with what was typed.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function link() {
    await wb.askText('Link a .plo file', { label: 'Which .plo file in this project should this board link?', placeholder: 'e.g. security.plo', ok: 'Link it',
      run: async file => {
        const result = await command(`/plo link ${wb.quoteArg(file)}`)
        const added = Object.values(result.added || {}).flat()
        wb.toast(`Linked ${result.linked}${added.length ? `: ${added.join(', ')}` : ''}.`)
        return ''
      } })
    redrawPanel()
  }

  document.addEventListener('click', e => {
    const t = e.target.closest('[data-vc-base],[data-vc-setup],[data-vc-toggle],[data-vc-focus],[data-vc-unlink],[data-vc-link],[data-vc-ask]')
    if (!t) return
    const d = t.dataset, s = wb.board?.overlays, focus = wb.board?.bases?.view?.focus || []
    if (d.vcBase) return fromPanel(`/base use ${d.vcBase}`)
    if (d.vcSetup) return fromPanel(`/setup use ${d.vcSetup}`)
    if (d.vcToggle) return fromPanel(`/overlay ${s?.active.includes(d.vcToggle) ? 'off' : 'on'} ${d.vcToggle}`)
    if (d.vcFocus) return fromPanel(`/overlay focus ${d.vcFocus}${focus.includes(d.vcFocus) ? ' --off' : ''}`)
    if (d.vcUnlink) return fromPanel(`/plo unlink "${d.vcUnlink}"`)
    if (d.vcLink !== undefined) return link()
    if (d.vcAsk !== undefined) { document.getElementById('modal')?.close(); return start() }
  })

  /**
   * Input: none
   * Output: void
   * Processing: The first time someone opens a board with blocks and no setup, show a one-line invite (not the full questions) to set up their view.
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  function maybeAskFirstTime() {
    if (ask.invite) requestAnimationFrame(dock)  // after the overlay bar has drawn for this render
    const B = wb.board?.bases
    if (!B || localStorage.getItem(ASKED_KEY) || ask.step || ask.busy) return
    if (B.view?.setup || Object.keys(B.view?.answers || {}).length) return
    if (!Object.values(wb.board?.board?.blocks || {}).some(b => b.kind !== 'agent')) return
    if (ask.invite) return
    ask.invite = true
    localStorage.setItem(ASKED_KEY, '1')
    paint()
  }

  /**
   * Input: none
   * Output: void
   * Processing: Put the questions, or the offer to ask them, away, also while Atlas is still thinking.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function close() { ask.asked++; ask.step = null; ask.busy = false; ask.invite = false; paint() }

  window.PlovaneViewSetup = { ask: start, close, components, link, afterRender: maybeAskFirstTime }
})()
