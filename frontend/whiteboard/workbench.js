// Workbench: a VS Code-style editor over the canvas. The Files tab is its Explorer (every project
// file, collapsible folders); a click reads a file in code-view.js's reader, and the reader's Edit button or a
// double-click opens it in tabs with line numbers, live colours, auto-indent and ⌘S
// saving through /file save (undoable, refuses to overwrite newer changes on disk). The tab strip is
// pinned at the top of the canvas area, so open files stay visible over the whiteboard too; the first
// tab returns to the whiteboard; the prompt stays at the bottom the whole time.
(() => {
  const wb = window.PlovaneWhiteboard
  if (!wb) return
  const $ = (s, root = document) => root.querySelector(s)
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  const op = (name, args, quiet = false) => wb.request('op', { method: 'POST', quiet, body: JSON.stringify({ op: name, args }) })
  const highlight = (...a) => window.PlovaneCodeView?.highlight(...a) ?? esc(a[0])

  const LANG = { py: 'python', js: 'javascript', jsx: 'javascript', mjs: 'javascript', cjs: 'javascript', ts: 'typescript', tsx: 'typescript', c: 'cpp', cc: 'cpp', cpp: 'cpp', h: 'cpp', hpp: 'cpp', ino: 'cpp', java: 'java', kt: 'kotlin', kts: 'kotlin', swift: 'swift', m: 'objc', mm: 'objc' }
  const LABEL = { python: 'Python', javascript: 'JavaScript', typescript: 'TypeScript', cpp: 'C / C++', java: 'Java', kotlin: 'Kotlin', swift: 'Swift', objc: 'Objective-C', text: 'Plain text' }
  const ext = p => (p.split('/').pop().split('.').pop() || '').toLowerCase()
  const languageOf = p => LANG[ext(p)] || 'text'
  const ICONS = { py: ['Py', '#3572a5'], js: ['JS', '#c9a400'], jsx: ['JS', '#c9a400'], mjs: ['JS', '#c9a400'], ts: ['TS', '#3178c6'], tsx: ['TS', '#3178c6'],
    c: ['C', '#5c6bc0'], cpp: ['C+', '#00599c'], h: ['H', '#7b61c9'], hpp: ['H', '#7b61c9'], ino: ['∞', '#00979d'], md: ['M', '#6b7280'], json: ['{}', '#b58900'],
    html: ['<>', '#e34c26'], css: ['#', '#563d7c'], yml: ['Y', '#cb171e'], yaml: ['Y', '#cb171e'], toml: ['T', '#9c4221'], sh: ['$', '#4eaa25'], java: ['Jv', '#b07219'], kt: ['Kt', '#a97bff'], kts: ['Kt', '#a97bff'], swift: ['Sw', '#f05138'], m: ['M', '#438eff'], mm: ['M', '#438eff'], txt: ['≡', '#8a919d'] }
  const icon = p => { const [t, c] = ICONS[ext(p)] || ['▧', '#8a919d']; return `<span class="wb-ficon" style="--c:${c}">${t}</span>` }
  const indentUnit = p => languageOf(p) === 'python' ? '    ' : '  '

  /**
   * Input: none
   * Output: string[]
   * Processing: The folders left open last time; none when the saved list is missing or damaged.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function savedFolders() { try { return [].concat(JSON.parse(localStorage.getItem('plovane-wb-open')) || []) } catch (_) { return [] } }

  // -- State ------------------------------------------------------------------------------------
  const st = { files: null, loading: false, open: new Set(savedFolders()), tabs: [], active: null, shown: false, explorer: '' }
  const tabOf = path => st.tabs.find(t => t.path === path)
  const dirty = t => t && t.draft != null && t.draft !== t.text
  const saveOpenState = () => localStorage.setItem('plovane-wb-open', JSON.stringify([...st.open]))

  // -- Explorer (the Files tab) -------------------------------------------------------------------
  async function loadFiles(force = false) {
    if (st.loading || (st.files && !force)) return
    st.loading = true
    try { st.files = ((await op('file.list', {}, true)).result || {}).files || []; st.error = '' } catch (err) { st.files = st.files || []; st.error = err.message }
    st.loading = false
    paintExplorer()
  }
  function tree() {
    const root = { dirs: new Map(), files: [] }
    for (const f of st.files || []) {
      const parts = f.path.split('/')
      let node = root
      parts.slice(0, -1).forEach((name, i) => {
        if (!node.dirs.has(name)) node.dirs.set(name, { dirs: new Map(), files: [], path: parts.slice(0, i + 1).join('/') })
        node = node.dirs.get(name)
      })
      node.files.push(f)
    }
    return root
  }
  function rows(node, depth) {
    let html = ''
    for (const [name, dir] of [...node.dirs].sort((a, b) => a[0].localeCompare(b[0]))) {
      const open = st.open.has(dir.path)
      html += `<div class="wb-row wb-dir" data-wb="toggle" data-path="${esc(dir.path)}" style="--d:${depth}" role="treeitem" tabindex="0" aria-expanded="${open}">
        <span class="wb-chev${open ? ' open' : ''}">›</span><span class="wb-folder">${open ? '▱' : '▰'}</span>${esc(name)}</div>`
      if (open) html += rows(dir, depth + 1)
    }
    for (const f of node.files.sort((a, b) => a.path.localeCompare(b.path))) {
      const t = tabOf(f.path)
      const on = st.shown ? st.active === f.path : window.PlovaneCodeView?.reading === f.path
      html += `<div class="wb-row wb-file${on ? ' active' : ''}" data-wb="open" data-path="${esc(f.path)}" style="--d:${depth}" role="treeitem" tabindex="0" title="${esc(f.path)} · click to read, double-click to edit">
        <span class="wb-chev"></span>${icon(f.path)}<span class="wb-fname">${esc(f.path.split('/').pop())}</span>${dirty(t) ? '<i class="wb-dot"></i>' : f.on_board ? '<i class="wb-onboard" title="On the board">◆</i>' : ''}</div>`
    }
    return html
  }
  function explorerHTML() {
    if (!st.files) { loadFiles(); return explorerFrame('<div class="wb-empty">Loading files…</div>') }
    if (!st.files.length) return explorerFrame(`<div class="wb-empty">${esc(st.error || 'No files in this project yet.')}</div>`)
    return explorerFrame(rows(tree(), 0))
  }
  function explorerFrame(body) {
    const project = ((wb.board || {}).project || '').split('/').filter(Boolean).pop() || 'Project'
    st.explorer = `<div class="wb-explorer"><div class="wb-ehead"><span>EXPLORER</span><div>
      <button data-wb="quick" title="Open a file (⌘P)" aria-label="Open a file">⌕</button>
      <button data-wb="new-file" title="New file" aria-label="New file">＋</button>
      <button data-wb="refresh" title="Refresh" aria-label="Refresh files">↻</button>
      <button data-wb="collapse" title="Collapse folders" aria-label="Collapse folders">⊟</button></div></div>
      <div class="wb-project">${esc(project)}</div><div class="wb-tree" role="tree">${body}</div></div>`
    return st.explorer
  }
  // Repaint the Explorer in place when the Files tab is showing (the page also asks for it on every render).
  function paintExplorer() {
    const host = $('#sidebar-content')
    if (host && $('.side-tab.active')?.dataset.tab === 'files') {
      const scroll = $('.wb-tree', host)?.scrollTop || 0
      const held = host.contains(document.activeElement) ? document.activeElement.dataset.path : null
      host.innerHTML = explorerHTML()
      const t = $('.wb-tree', host); if (t) t.scrollTop = scroll
      if (held) $(`.wb-row[data-path="${CSS.escape(held)}"]`, host)?.focus({ preventScroll: true })
    }
  }

  // -- Workbench shell ----------------------------------------------------------------------------
  // Tab strip lives above the shell so it stays visible over the whiteboard too.
  const tabStrip = document.createElement('nav')
  tabStrip.className = 'wb-tabs'
  tabStrip.setAttribute('role', 'tablist')
  tabStrip.hidden = true
  $('.canvas-area').append(tabStrip)

  const shell = document.createElement('section')
  shell.className = 'workbench'
  shell.hidden = true
  shell.setAttribute('aria-label', 'Code editor')
  shell.innerHTML = `<div class="wb-crumbs"></div><div class="wb-notice" hidden></div>
    <div class="wb-editor"><div class="wb-gutter" aria-hidden="true"></div><div class="wb-scroll"><div class="wb-lines"><div class="wb-current" aria-hidden="true"></div>
    <pre class="wb-hl" aria-hidden="true"></pre><textarea class="wb-input" spellcheck="false" autocapitalize="off" autocomplete="off" autocorrect="off" wrap="off"></textarea></div></div></div>
    <footer class="wb-status"></footer>`
  $('.canvas-area').append(shell)
  const input = $('.wb-input', shell), hl = $('.wb-hl', shell), gutter = $('.wb-gutter', shell), scroller = $('.wb-scroll', shell)
  const LINE = 21 // px, matches --wb-line in the CSS
  const MAX_HIGHLIGHT_CHARS = 120000
  const MAX_HIGHLIGHT_LINES = 2500

  function paintTabs() {
    tabStrip.hidden = st.tabs.length === 0
    document.body.classList.toggle('wb-has-tabs', st.tabs.length > 0)
    const boardActive = !st.shown
    tabStrip.innerHTML = `<button class="wb-tab wb-board${boardActive ? ' active' : ''}" data-wb="board" role="tab" aria-selected="${boardActive}" title="Back to the whiteboard"><span>◇</span>Whiteboard</button>` +
      st.tabs.map(t => {
        const active = st.shown && t.path === st.active
        return `<div class="wb-tab${active ? ' active' : ''}" role="tab" tabindex="0" aria-selected="${active}" data-wb="tab" data-path="${esc(t.path)}" title="${esc(t.path)}">
          ${icon(t.path)}<span>${esc(t.path.split('/').pop())}</span><button class="wb-close${dirty(t) ? ' dirty' : ''}" data-wb="close" data-path="${esc(t.path)}" aria-label="Close ${esc(t.path)}">${dirty(t) ? '●' : '×'}</button></div>`
      }).join('')
    tabStrip.querySelector('.active')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    document.dispatchEvent(new CustomEvent('plovane:bars'))
  }
  function paintCrumbs(t) {
    const parts = t.path.split('/')
    $('.wb-crumbs', shell).innerHTML = parts.map((p, i) => i === parts.length - 1 ? `${icon(t.path)}<b>${esc(p)}</b>` : `<span>${esc(p)}</span><i>›</i>`).join('')
  }
  function paintStatus() {
    const t = tabOf(st.active)
    if (!t) return
    const before = input.value.slice(0, input.selectionStart), line = before.split('\n').length, col = before.length - before.lastIndexOf('\n')
    const selected = Math.abs(input.selectionEnd - input.selectionStart)
    $('.wb-status', shell).innerHTML = `<span>${dirty(t) ? '<b class="wb-unsaved">● Unsaved</b>' : t.saved ? '✓ Saved' : 'No changes'}</span>
      <span class="wb-spacer"></span><span>Ln ${line}, Col ${col}${selected ? ` (${selected} selected)` : ''}</span><span>Spaces: ${indentUnit(t.path).length}</span><span>UTF-8</span><span>${LABEL[languageOf(t.path)]}</span>`
    $('.wb-current', shell).style.transform = `translateY(${(line - 1) * LINE}px)`
  }
  let painting = 0
  function paintCode() {
    const t = tabOf(st.active)
    if (!t) return
    const text = input.value, lines = text.split('\n')
    if (text.length > MAX_HIGHLIGHT_CHARS || lines.length > MAX_HIGHLIGHT_LINES) hl.textContent = text
    else { const state = { block: false }; hl.innerHTML = lines.map(l => highlight(l, languageOf(t.path), state)).join('\n') + '\n' }
    if (gutter.childElementCount !== lines.length) gutter.innerHTML = lines.map((_, i) => `<span>${i + 1}</span>`).join('')
    input.style.height = '0px'
    input.style.width = '0px'
    input.style.height = `${Math.max(input.scrollHeight, scroller.clientHeight)}px`
    input.style.width = `${Math.max(input.scrollWidth, scroller.clientWidth)}px`
  }
  const schedulePaint = () => { cancelAnimationFrame(painting); painting = requestAnimationFrame(() => { paintCode(); paintStatus() }) }
  scroller.addEventListener('scroll', () => { gutter.scrollTop = scroller.scrollTop })

  function showTab(path) {
    const prev = tabOf(st.active)
    if (prev && prev.path !== path) { prev.draft = input.value; prev.scroll = scroller.scrollTop; prev.sel = [input.selectionStart, input.selectionEnd] }
    const t = tabOf(path)
    if (!t) return
    st.active = path
    input.value = t.draft ?? t.text ?? ''
    input.readOnly = t.text == null
    $('.wb-notice', shell).hidden = !t.notice
    $('.wb-notice', shell).innerHTML = t.notice ? `<span>${esc(t.notice)}</span><button data-wb="reload">Reload from disk</button>` : ''
    gutter.innerHTML = ''
    paintTabs(); paintCrumbs(t); paintCode()
    requestAnimationFrame(() => {
      scroller.scrollTop = t.scroll || (t.line ? Math.max(0, (t.line - 4) * LINE) : 0)
      if (t.line && !t.sel) { const at = input.value.split('\n').slice(0, t.line - 1).join('\n').length + (t.line > 1 ? 1 : 0); t.sel = [at, at] }
      input.focus({ preventScroll: true })
      if (t.sel) input.setSelectionRange(...t.sel)
      paintStatus()
    })
    paintExplorer()
  }

  async function open(path, line) {
    let t = tabOf(path)
    if (!t) {
      t = { path, text: null, draft: null, version: null, line: Number(line) || 0 }
      st.tabs.push(t)
      try {
        const r = (await op('code.open', { target: path })).result || {}
        t.text = r.content ?? ''
        t.version = r.version
      } catch (err) { t.text = ''; t.notice = err.message }
    } else if (line) { t.line = Number(line); t.sel = null; t.scroll = 0 }
    path.split('/').slice(0, -1).forEach((_, i, a) => st.open.add(a.slice(0, i + 1).join('/')))
    saveOpenState()
    show(true)
    showTab(path)
  }
  // Read a file in the reader, over the whiteboard or the editor; the Explorer marks it.
  function read(path) {
    path.split('/').slice(0, -1).forEach((_, i, a) => st.open.add(a.slice(0, i + 1).join('/')))
    saveOpenState()
    window.PlovaneCodeView.open(path, 'code')
    paintExplorer()
  }
  function show(on) {
    st.shown = on
    shell.hidden = !on
    document.body.classList.toggle('wb-editing', on)
    if (!on) { const t = tabOf(st.active); if (t) { t.draft = input.value; t.scroll = scroller.scrollTop } }
    paintTabs()
    paintExplorer()
  }
  function close(path) {
    const t = tabOf(path)
    if (!t) return
    if (path === st.active) t.draft = input.value
    if (dirty(t) && !window.confirm(`${path} has unsaved changes. Close it and lose them?`)) return
    const i = st.tabs.indexOf(t)
    st.tabs.splice(i, 1)
    if (path === st.active) {
      const next = st.tabs[i] || st.tabs[i - 1]
      if (next) showTab(next.path)
      else { st.active = null; show(false) }
    }
    paintTabs()
    paintExplorer()
  }
  async function save() {
    const t = tabOf(st.active)
    if (!t) return
    t.draft = input.value
    if (!dirty(t)) return
    try {
      const r = (await op('file.save', { path: t.path, content: t.draft, base: t.version })).result || {}
      Object.assign(t, { text: t.draft, version: r.version, saved: true, notice: '' })
      $('.wb-notice', shell).hidden = true
      wb.toast(r.blocks_refreshed ? `Saved ${t.path} and updated its blocks` : `Saved ${t.path}`)
      wb.refresh()
    } catch (err) {
      t.notice = /changed on disk/.test(err.message) ? 'This file changed on disk since you opened it, so it was not saved. Copy your edits, then reload.' : err.message
      $('.wb-notice', shell).hidden = false
      $('.wb-notice', shell).innerHTML = `<span>${esc(t.notice)}</span><button data-wb="reload">Reload from disk</button>`
    }
    paintTabs(); paintStatus(); paintExplorer()
  }
  async function reload() {
    const t = tabOf(st.active)
    if (!t || (dirty(t) && !window.confirm('Reload from disk? Your unsaved edits will be lost.'))) return
    try {
      const r = (await op('code.open', { target: t.path })).result || {}
      Object.assign(t, { text: r.content ?? '', draft: null, version: r.version, notice: '' })
      showTab(t.path)
    } catch (err) { wb.toast(`Could not reload ${t.path}: ${err.message}`, true) }
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: After files change outside the editor (an agent, undo, another program), reload tabs with no unsaved edits and warn on the ones that have some.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  async function catchUp() {
    if (st.files) loadFiles(true)
    for (const t of [...st.tabs]) {
      if (t.text == null) continue
      let r
      try { r = (await op('code.open', { target: t.path }, true)).result || {} } catch (_) { continue }
      if (r.version === t.version || !st.tabs.includes(t)) continue
      const active = st.shown && st.active === t.path
      if (active) t.draft = input.value
      t.saved = false  // what is on disk is no longer what was saved here
      if (dirty(t) && r.content !== t.draft) t.notice = 'This file changed on disk while you were editing it. Copy your edits, then reload.'
      else Object.assign(t, { text: r.content ?? '', draft: null, version: r.version, notice: '' })
      if (!active) {
        if (st.active === t.path && !t.notice) input.value = t.text  // hidden behind the board, but still in the editor
        continue
      }
      const at = [input.selectionStart, input.selectionEnd], top = scroller.scrollTop
      $('.wb-notice', shell).hidden = !t.notice
      $('.wb-notice', shell).innerHTML = t.notice ? `<span>${esc(t.notice)}</span><button data-wb="reload">Reload from disk</button>` : ''
      if (!t.notice) { input.value = t.text; paintCode(); input.setSelectionRange(...at); scroller.scrollTop = top; paintStatus() }
    }
  }
  let catching = 0
  // An undo or redo event does not list the files it restored, so it always checks.
  document.addEventListener('plovane:event', ({ detail }) => {
    if (!['change', 'external'].includes(detail.kind)) return
    if (detail.kind === 'change' && !detail.changes?.files?.length && !detail.changes?.blocks && !/^history\./.test(detail.op || '')) return
    clearTimeout(catching)
    catching = setTimeout(catchUp, 500)
  })

  // -- Editing: indentation like VS Code ----------------------------------------------------------
  input.addEventListener('input', () => {
    const t = tabOf(st.active); if (!t) return
    const was = dirty(t)
    t.draft = input.value
    schedulePaint()
    if (was !== dirty(t)) { paintTabs(); paintExplorer() }
  })
  for (const ev of ['keyup', 'click', 'select']) input.addEventListener(ev, () => paintStatus())
  input.addEventListener('keydown', e => {
    const t = tabOf(st.active); if (!t) return
    const unit = indentUnit(t.path), { selectionStart: a, selectionEnd: b, value } = input
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') { e.preventDefault(); save(); return }
    if (e.key === 'Tab') {
      e.preventDefault()
      const lineStart = value.lastIndexOf('\n', a - 1) + 1
      if (e.shiftKey) { // outdent the current line
        const line = value.slice(lineStart), drop = line.startsWith(unit) ? unit.length : (line.match(/^ +/)?.[0].length || 0)
        if (drop) { input.setSelectionRange(lineStart, lineStart + drop); document.execCommand('delete'); input.setSelectionRange(Math.max(lineStart, a - drop), Math.max(lineStart, b - drop)) }
      } else document.execCommand('insertText', false, unit)
      return
    }
    if (e.key === 'Enter' && !e.metaKey && !e.ctrlKey && a === b) { // keep the indentation, and go one deeper after : { [ (
      e.preventDefault()
      const line = value.slice(value.lastIndexOf('\n', a - 1) + 1, a), lead = line.match(/^[ \t]*/)[0]
      const deeper = /[:{[(]\s*$/.test(line) ? unit : ''
      document.execCommand('insertText', false, '\n' + lead + deeper)
    }
  })

  // -- Clicks: Explorer, tabs, notices ------------------------------------------------------------
  document.addEventListener('click', e => {
    const el = e.target.closest('[data-wb]')
    if (!el) return
    const action = el.dataset.wb, path = el.dataset.path
    // Opening a file from the Explorer reads it first (code-view.js's reader: imports folded, labelled blocks);
    // the reader's Edit button, a double-click here, or a new file go to the editor tabs.
    if (action === 'open' && window.PlovaneCodeView?.open && e.detail < 2) { read(path); return }
    if (['open', 'tab', 'board'].includes(action)) window.PlovaneCodeView?.close?.() // the editor shows under the reader
    if (action === 'open') open(path)
    else if (action === 'toggle') { st.open.has(path) ? st.open.delete(path) : st.open.add(path); saveOpenState(); paintExplorer() }
    else if (action === 'collapse') { st.open.clear(); saveOpenState(); paintExplorer() }
    else if (action === 'refresh') { st.files = null; loadFiles(true) }
    else if (action === 'quick') window.PlovaneCodeView?.quickOpen()
    else if (action === 'new-file') {
      wb.askText('New file', { label: 'Path from the project root', value: 'src/new_file.py', ok: 'Create', run: name => wb.commandProblem(`/file create ${wb.quoteArg(name)}`) }).then(async name => {
        if (!name) return
        await loadFiles(true)
        open(name.replace(/^\//, ''))
      })
    }
    else if (action === 'board') show(false)
    else if (action === 'tab') { if (!e.target.closest('[data-wb=close]')) { if (!st.shown) show(true); showTab(path) } }
    else if (action === 'close') { e.stopPropagation(); close(path) }
    else if (action === 'reload') reload()
  })
  // Rows and tabs are reached with Tab; Enter or Space opens them.
  document.addEventListener('keydown', e => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches?.('.wb-row, .wb-tab[tabindex]')) { e.preventDefault(); e.target.click() }
  })
  tabStrip.addEventListener('auxclick', e => { const t = e.target.closest('[data-wb=tab]'); if (t && e.button === 1) close(t.dataset.path) })
  window.addEventListener('beforeunload', e => { if (st.tabs.some(t => dirty(t) || (t.path === st.active && input.value !== t.text && t.text != null))) { e.preventDefault(); e.returnValue = '' } })
  new ResizeObserver(() => { if (st.shown) paintCode() }).observe(scroller)

  window.PlovaneWorkbench = { open, read, show, explorerHTML, refreshFiles: catchUp, get shown() { return st.shown } }
})()
