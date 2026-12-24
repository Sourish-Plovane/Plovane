// Workbench: a VS Code-style editor over the canvas. The Files tab is its Explorer (every project
// file, collapsible folders); a click reads a file in code-view.js's reader, and the reader's Edit button or a
// double-click opens it in tabs with line numbers, live colours, auto-indent and ⌘S
// saving through /file save (undoable, refuses to overwrite newer changes on disk). The tab strip is
// pinned at the top of the canvas area, so open files stay visible over the whiteboard too; the first
// tab returns to the whiteboard; the prompt stays at the bottom the whole time.
// Editing (editor-core.js, every change one native undo step): Tab / Shift+Tab indent and outdent the selected lines,
// ⌘/ comments them, Alt+↑↓ moves them, Shift+Alt+↓ duplicates them, brackets and quotes close themselves, Enter
// between brackets opens a block, Home goes to the first character. ⌘F finds (match case, whole word, regular
// expression; every match marked), ⌥⌘F replaces, ⌃G goes to a line; "?" in the status bar lists the keys.
(() => {
  const wb = window.PlovaneWhiteboard
  if (!wb) return
  const $ = (s, root = document) => root.querySelector(s)
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  const op = (name, args) => wb.request('op', { method: 'POST', body: JSON.stringify({ op: name, args }) })
  const highlight = (...a) => window.PlovaneCodeView?.highlight(...a) ?? esc(a[0])
  const E = window.PlovaneEditorCore

  const LANG = { py: 'python', js: 'javascript', jsx: 'javascript', mjs: 'javascript', cjs: 'javascript', ts: 'typescript', tsx: 'typescript', c: 'cpp', cc: 'cpp', cpp: 'cpp', h: 'cpp', hpp: 'cpp', ino: 'cpp', java: 'java', kt: 'kotlin', kts: 'kotlin', swift: 'swift', m: 'objc', mm: 'objc' }
  const LABEL = { python: 'Python', javascript: 'JavaScript', typescript: 'TypeScript', cpp: 'C / C++', java: 'Java', kotlin: 'Kotlin', swift: 'Swift', objc: 'Objective-C', text: 'Plain text' }
  const ext = p => (p.split('/').pop().split('.').pop() || '').toLowerCase()
  const languageOf = p => LANG[ext(p)] || 'text'
  const ICONS = { py: ['Py', '#3572a5'], js: ['JS', '#c9a400'], jsx: ['JS', '#c9a400'], mjs: ['JS', '#c9a400'], ts: ['TS', '#3178c6'], tsx: ['TS', '#3178c6'],
    c: ['C', '#5c6bc0'], cpp: ['C+', '#00599c'], h: ['H', '#7b61c9'], hpp: ['H', '#7b61c9'], ino: ['∞', '#00979d'], md: ['M', '#6b7280'], json: ['{}', '#b58900'],
    html: ['<>', '#e34c26'], css: ['#', '#563d7c'], yml: ['Y', '#cb171e'], yaml: ['Y', '#cb171e'], toml: ['T', '#9c4221'], sh: ['$', '#4eaa25'], java: ['Jv', '#b07219'], kt: ['Kt', '#a97bff'], kts: ['Kt', '#a97bff'], swift: ['Sw', '#f05138'], m: ['M', '#438eff'], mm: ['M', '#438eff'], txt: ['≡', '#8a919d'] }
  const icon = p => { const [t, c] = ICONS[ext(p)] || ['▧', '#8a919d']; return `<span class="wb-ficon" style="--c:${c}">${t}</span>` }
  const indentUnit = p => languageOf(p) === 'python' ? '    ' : '  '

  // -- State ------------------------------------------------------------------------------------
  const st = { files: null, loading: false, open: new Set(JSON.parse(localStorage.getItem('plovane-wb-open') || '[]')), tabs: [], active: null, shown: false, explorer: '' }
  const tabOf = path => st.tabs.find(t => t.path === path)
  const dirty = t => t && t.draft != null && t.draft !== t.text
  const saveOpenState = () => localStorage.setItem('plovane-wb-open', JSON.stringify([...st.open]))

  // -- Explorer (the Files tab) -------------------------------------------------------------------
  async function loadFiles(force = false) {
    if (st.loading || (st.files && !force)) return
    st.loading = true
    try { st.files = ((await op('file.list', {})).result || {}).files || [] } catch (err) { st.files = []; st.error = err.message }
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
      html += `<div class="wb-row wb-dir" data-wb="toggle" data-path="${esc(dir.path)}" style="--d:${depth}" role="treeitem" aria-expanded="${open}">
        <span class="wb-chev${open ? ' open' : ''}">›</span><span class="wb-folder">${open ? '▱' : '▰'}</span>${esc(name)}</div>`
      if (open) html += rows(dir, depth + 1)
    }
    for (const f of node.files.sort((a, b) => a.path.localeCompare(b.path))) {
      const t = tabOf(f.path)
      const on = st.shown ? st.active === f.path : window.PlovaneCodeView?.reading === f.path
      html += `<div class="wb-row wb-file${on ? ' active' : ''}" data-wb="open" data-path="${esc(f.path)}" style="--d:${depth}" role="treeitem" title="${esc(f.path)} · click to read, double-click to edit">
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
      host.innerHTML = explorerHTML()
      const t = $('.wb-tree', host); if (t) t.scrollTop = scroll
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
    <div class="wb-find" hidden role="search" aria-label="Find in file">
      <div class="wb-find-row"><button class="wb-find-toggle" data-find="toggle-replace" aria-label="Show replace" aria-expanded="false" title="Replace (⌥⌘F)">›</button>
        <input class="wb-find-q" placeholder="Find" aria-label="Find" spellcheck="false" autocomplete="off">
        <button class="wb-opt" data-find="case" aria-pressed="false" title="Match case">Aa</button><button class="wb-opt" data-find="word" aria-pressed="false" title="Whole word">ab</button><button class="wb-opt" data-find="regex" aria-pressed="false" title="Regular expression">.*</button>
        <span class="wb-find-count" aria-live="polite"></span>
        <button data-find="prev" title="Previous match (⇧Enter)" aria-label="Previous match">↑</button><button data-find="next" title="Next match (Enter)" aria-label="Next match">↓</button>
        <button data-find="close" title="Close (Esc)" aria-label="Close find">×</button></div>
      <div class="wb-find-row wb-replace-row" hidden><span class="wb-find-pad"></span><input class="wb-find-r" placeholder="Replace" aria-label="Replace with" spellcheck="false" autocomplete="off">
        <button data-find="replace" title="Replace this match (Enter)">Replace</button><button data-find="replace-all" title="Replace every match (⌘Enter)">All</button></div>
      <div class="wb-find-row wb-goto-row" hidden><input class="wb-goto" placeholder="Go to line (e.g. 42 or 42:7)" aria-label="Go to line" inputmode="numeric" autocomplete="off"><button data-find="close" aria-label="Close">×</button></div>
    </div>
    <div class="wb-editor"><div class="wb-gutter" aria-hidden="true"></div><div class="wb-scroll"><div class="wb-lines"><div class="wb-current" aria-hidden="true"></div><div class="wb-marks" aria-hidden="true"></div>
    <pre class="wb-hl" aria-hidden="true"></pre><textarea class="wb-input" spellcheck="false" autocapitalize="off" autocomplete="off" autocorrect="off" wrap="off" aria-label="Code editor"></textarea></div></div></div>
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
        return `<div class="wb-tab${active ? ' active' : ''}" role="tab" aria-selected="${active}" data-wb="tab" data-path="${esc(t.path)}" title="${esc(t.path)}">
          ${icon(t.path)}<span>${esc(t.path.split('/').pop())}</span><button class="wb-close${dirty(t) ? ' dirty' : ''}" data-wb="close" data-path="${esc(t.path)}" aria-label="Close ${esc(t.path)}">${dirty(t) ? '●' : '×'}</button></div>`
      }).join('')
    tabStrip.querySelector('.active')?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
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
    $('.wb-status', shell).innerHTML = `<span>${dirty(t) ? '<b class="wb-unsaved">● Unsaved</b> <button class="wb-sbtn" data-wb="save">Save ⌘S</button>' : t.saved ? '✓ Saved' : 'No changes'}</span>
      <span class="wb-spacer"></span><button class="wb-sbtn" data-wb="goto" title="Go to line (⌃G)">Ln ${line}, Col ${col}${selected ? ` (${selected} selected)` : ''}</button><span>Spaces: ${indentUnit(t.path).length}</span><span>UTF-8</span><span>${LABEL[languageOf(t.path)]}</span>
      <button class="wb-sbtn" data-wb="keys" title="Keyboard shortcuts" aria-label="Keyboard shortcuts">?</button>`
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
    if (find.open) { runFind(false); paintMarks() }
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
      window.dispatchEvent(new CustomEvent('plovane-file-saved', { detail: { path: t.path } }))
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
    const r = (await op('code.open', { target: t.path })).result || {}
    Object.assign(t, { text: r.content ?? '', draft: null, version: r.version, notice: '' })
    showTab(t.path)
  }

  // -- Editing: indentation like VS Code ----------------------------------------------------------
  input.addEventListener('input', () => {
    const t = tabOf(st.active); if (!t) return
    const was = dirty(t)
    t.draft = input.value
    schedulePaint()
    if (was !== dirty(t)) { paintTabs(); paintExplorer() }
  })
  for (const ev of ['keyup', 'click', 'select']) input.addEventListener(ev, () => paintStatus())
  // Apply one edit from editor-core.js as a single native insert, so ⌘Z undoes it in one step.
  function apply(edit) {
    if (!edit) return false
    input.focus({ preventScroll: true })
    input.setSelectionRange(edit.from, edit.to)
    if (edit.insert) document.execCommand('insertText', false, edit.insert)
    else if (edit.from !== edit.to) document.execCommand('delete')
    input.setSelectionRange(edit.sel[0], edit.sel[1])
    keepCaretInView()
    paintStatus()
    return true
  }
  function keepCaretInView() {
    const { line, col } = E.positionOf(input.value, input.selectionEnd)
    const top = 10 + (line - 1) * LINE, left = 6 + col * charWidth()
    if (top < scroller.scrollTop + LINE) scroller.scrollTop = Math.max(0, top - LINE * 3)
    else if (top > scroller.scrollTop + scroller.clientHeight - LINE * 3) scroller.scrollTop = top - scroller.clientHeight + LINE * 4
    if (left < scroller.scrollLeft + 40) scroller.scrollLeft = Math.max(0, left - 80)
    else if (left > scroller.scrollLeft + scroller.clientWidth - 40) scroller.scrollLeft = left - scroller.clientWidth + 80
  }
  const mod = e => e.metaKey || e.ctrlKey
  input.addEventListener('keydown', e => {
    const t = tabOf(st.active); if (!t || !E) return
    const unit = indentUnit(t.path), { selectionStart: a, selectionEnd: b, value } = input
    const key = e.key.toLowerCase()
    if (e.isComposing) return
    if (mod(e) && key === 's') { e.preventDefault(); save(); return }
    if (mod(e) && e.altKey && key === 'f') { e.preventDefault(); openFind(true); return }
    if (mod(e) && key === 'f') { e.preventDefault(); openFind(false); return }
    if (mod(e) && key === 'h') { e.preventDefault(); openFind(true); return }
    if (e.ctrlKey && key === 'g') { e.preventDefault(); openGoto(); return }
    if (mod(e) && key === 'g') { e.preventDefault(); step(e.shiftKey ? -1 : 1); return }
    if (input.readOnly) return
    if (mod(e) && (e.key === '/' || e.code === 'Slash')) { e.preventDefault(); apply(E.toggleComment(value, a, b, languageOf(t.path))); return }
    if (mod(e) && (e.key === ']' || e.key === '[')) { e.preventDefault(); const [ls, le] = E.lineRange(value, a, b); apply(E.indent(value, ls, le, unit, e.key === '[')); return }
    if (e.altKey && !mod(e) && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
      e.preventDefault()
      apply(e.shiftKey ? E.duplicateLines(value, a, b) : E.moveLines(value, a, b, e.key === 'ArrowUp' ? -1 : 1))
      return
    }
    if (e.key === 'Tab' && !mod(e) && !e.altKey) {
      e.preventDefault()
      apply(E.indent(value, a, b, unit, e.shiftKey))
      return
    }
    if (e.key === 'Enter' && !mod(e) && !e.altKey && !e.shiftKey) { e.preventDefault(); apply(E.newline(value, a, b, unit)); return }
    if (e.key === 'Backspace' && !mod(e) && !e.altKey) { if (apply(E.backspace(value, a, b, unit))) e.preventDefault(); return }
    if (e.key === 'Home' && !mod(e) && !e.altKey) {
      e.preventDefault()
      const to = E.home(value, b)
      input.setSelectionRange(e.shiftKey ? Math.min(a, to) : to, e.shiftKey ? Math.max(b, to) : to)
      paintStatus(); return
    }
    if (e.key.length === 1 && !mod(e) && !e.altKey && apply(E.typeChar(value, a, b, e.key))) { e.preventDefault(); return }
    if (e.key === 'Escape' && find.open) { e.preventDefault(); closeFind() }
  })

  // -- Find, replace, go to line ----------------------------------------------------------------
  const find = { open: false, matches: [], index: -1, error: '', opts: { caseSensitive: false, wholeWord: false, regex: false } }
  const fbar = $('.wb-find', shell), fq = $('.wb-find-q', shell), fr = $('.wb-find-r', shell), marks = $('.wb-marks', shell)
  let cw = 0
  function charWidth() {
    if (cw) return cw
    const probe = document.createElement('span'); probe.textContent = 'M'.repeat(50); probe.style.visibility = 'hidden'
    hl.append(probe); cw = probe.getBoundingClientRect().width / 50 || 7.8; probe.remove()
    return cw
  }
  // Visual column (tabs count to the next stop of 4), so marks sit on the text.
  function visualCol(lineText, upto) { let col = 0; for (let i = 0; i < upto; i++) col = lineText[i] === '\t' ? col + 4 - (col % 4) : col + 1; return col }
  function openFind(replace) {
    if (!st.shown) return
    find.open = true; fbar.hidden = false
    $('.wb-goto-row', shell).hidden = true
    $('.wb-find-row', shell).hidden = false
    setReplace(replace || !$('.wb-replace-row', shell).hidden)
    const picked = input.value.slice(input.selectionStart, input.selectionEnd)
    if (picked && !picked.includes('\n') && picked.length < 200) fq.value = picked
    fq.focus(); fq.select()
    runFind(true); paintMarks()
  }
  function setReplace(on) {
    $('.wb-replace-row', shell).hidden = !on
    const tog = $('[data-find="toggle-replace"]', shell); tog.setAttribute('aria-expanded', String(on)); tog.textContent = on ? '⌄' : '›'
    if (on && find.open && document.activeElement !== fq) fr.focus()
  }
  function closeFind() {
    find.open = false; fbar.hidden = true; marks.innerHTML = ''; find.matches = []
    input.focus({ preventScroll: true })
  }
  function openGoto() {
    if (!st.shown) return
    find.open = false; marks.innerHTML = ''
    fbar.hidden = false
    fbar.querySelectorAll('.wb-find-row').forEach(r => { r.hidden = !r.classList.contains('wb-goto-row') })
    const g = $('.wb-goto', shell); g.value = ''; g.focus()
  }
  // Recount the matches; jump to the first one at or after the caret when asked.
  function runFind(jump) {
    const { matches, error } = E.findAll(input.value, fq.value, find.opts)
    find.matches = matches; find.error = error
    if (!matches.length) find.index = -1
    else if (jump || find.index < 0 || find.index >= matches.length) {
      const from = input.selectionStart
      find.index = Math.max(0, matches.findIndex(m => m[0] >= from))
      if (matches.findIndex(m => m[0] >= from) < 0) find.index = 0
      if (jump) select(find.index, false)
    }
    paintCount()
  }
  function paintCount() {
    const box = $('.wb-find-count', shell)
    box.classList.toggle('none', !!fq.value && !find.matches.length)
    box.textContent = find.error ? 'Bad pattern' : !fq.value ? '' : find.matches.length ? `${find.index + 1} of ${find.matches.length >= 10000 ? '10000+' : find.matches.length}` : 'No results'
    box.title = find.error || ''
  }
  function select(i, focus = true) {
    const m = find.matches[i]; if (!m) return
    find.index = i
    input.setSelectionRange(m[0], m[1])
    if (focus) input.focus({ preventScroll: true })
    keepCaretInView(); paintStatus(); paintCount(); paintMarks()
  }
  function step(dir) {
    if (!find.open) { openFind(false); return }
    if (!find.matches.length) return
    select((find.index + dir + find.matches.length) % find.matches.length, false)
  }
  // Marks for the matches in view (at most 400 drawn), the current one stronger.
  function paintMarks() {
    if (!find.open || !find.matches.length) { marks.innerHTML = ''; return }
    const first = Math.floor(scroller.scrollTop / LINE) - 2, last = first + Math.ceil(scroller.clientHeight / LINE) + 4
    const w = charWidth(), value = input.value, html = []
    for (let i = 0; i < find.matches.length && html.length < 400; i++) {
      const [s0, s1] = find.matches[i], pos = E.positionOf(value, s0)
      if (pos.line - 1 < first) continue
      if (pos.line - 1 > last) break
      const lineStart = s0 - (pos.col - 1), lineEnd = value.indexOf('\n', lineStart), text = value.slice(lineStart, lineEnd < 0 ? value.length : lineEnd)
      const x0 = visualCol(text, pos.col - 1), x1 = visualCol(text, Math.min(text.length, pos.col - 1 + (s1 - s0)))
      html.push(`<i class="${i === find.index ? 'cur' : ''}" style="top:${10 + (pos.line - 1) * LINE}px;left:${6 + x0 * w}px;width:${Math.max(2, (x1 - x0) * w)}px"></i>`)
    }
    marks.innerHTML = html.join('')
  }
  scroller.addEventListener('scroll', () => { if (find.open) paintMarks() })
  fq.addEventListener('input', () => { runFind(true); paintMarks() })
  fq.addEventListener('keydown', e => {
    if (e.key === 'Enter') { e.preventDefault(); step(e.shiftKey ? -1 : 1) }
    else if (e.key === 'Escape') { e.preventDefault(); closeFind() }
    else if (mod(e) && e.altKey && e.key.toLowerCase() === 'f') { e.preventDefault(); setReplace(true); fr.focus() }
    else if (mod(e) && e.key.toLowerCase() === 'g') { e.preventDefault(); step(e.shiftKey ? -1 : 1) }
  })
  fr.addEventListener('keydown', e => {
    if (e.key === 'Enter' && mod(e)) { e.preventDefault(); replaceEvery() }
    else if (e.key === 'Enter') { e.preventDefault(); replaceOne() }
    else if (e.key === 'Escape') { e.preventDefault(); closeFind() }
  })
  $('.wb-goto', shell).addEventListener('keydown', e => {
    if (e.key === 'Escape') { e.preventDefault(); fbar.hidden = true; input.focus(); return }
    if (e.key !== 'Enter') return
    e.preventDefault()
    const m = e.target.value.trim().match(/^(\d+)(?::(\d+))?$/)
    if (!m) { e.target.classList.add('bad'); return }
    const at = E.offsetOf(input.value, Number(m[1]), Number(m[2] || 1))
    fbar.hidden = true
    input.focus({ preventScroll: true }); input.setSelectionRange(at, at)
    const top = 10 + (Number(m[1]) - 1) * LINE
    scroller.scrollTop = Math.max(0, top - scroller.clientHeight / 3)
    paintStatus()
  })
  $('.wb-goto', shell).addEventListener('input', e => e.target.classList.remove('bad'))
  function replaceOne() {
    if (input.readOnly || !find.matches.length) return
    const m = find.matches[find.index]
    const cur = input.selectionStart === m[0] && input.selectionEnd === m[1]
    if (!cur) { select(find.index, false); return }  // first press shows which match; the next replaces it
    const insert = E.replacementFor(input.value, fq.value, fr.value, find.opts, m)
    apply({ from: m[0], to: m[1], insert, sel: [m[0] + insert.length, m[0] + insert.length] })
    runFind(false)
    if (find.matches.length) { find.index = Math.max(0, find.matches.findIndex(x => x[0] >= m[0] + insert.length)); select(find.index, false) }
    fr.focus()
  }
  function replaceEvery() {
    if (input.readOnly) return
    const { text, count } = E.replaceAll(input.value, fq.value, fr.value, find.opts)
    if (!count) { wb.toast('Nothing to replace'); return }
    const keep = input.selectionStart
    apply({ from: 0, to: input.value.length, insert: text, sel: [Math.min(keep, text.length), Math.min(keep, text.length)] })
    runFind(false); paintMarks()
    wb.toast(`Replaced ${count} match${count === 1 ? '' : 'es'} (⌘Z undoes it)`)
    fr.focus()
  }
  fbar.addEventListener('click', e => {
    const el = e.target.closest('[data-find]'); if (!el) return
    const what = el.dataset.find
    if (what === 'close') { closeFind(); return }
    if (what === 'next') return step(1)
    if (what === 'prev') return step(-1)
    if (what === 'toggle-replace') return setReplace($('.wb-replace-row', shell).hidden)
    if (what === 'replace') return replaceOne()
    if (what === 'replace-all') return replaceEvery()
    const opt = { case: 'caseSensitive', word: 'wholeWord', regex: 'regex' }[what]
    if (opt) { find.opts[opt] = !find.opts[opt]; el.setAttribute('aria-pressed', String(find.opts[opt])); runFind(true); paintMarks(); fq.focus() }
  })
  function showKeys() {
    const k = (keys, what) => `<div class="row"><kbd>${keys}</kbd> ${what}</div>`
    wb.openModal('Editor shortcuts', [
      k('⌘ S', 'Save'), k('⌘ F', 'Find'), k('⌥ ⌘ F', 'Find and replace'), k('Enter / ⇧ Enter', 'Next / previous match'), k('⌃ G', 'Go to line'),
      k('⌘ /', 'Comment or uncomment the lines'), k('Tab / ⇧ Tab', 'Indent / outdent the lines'), k('⌥ ↑ / ⌥ ↓', 'Move the lines up / down'),
      k('⇧ ⌥ ↓', 'Duplicate the lines'), k('Home', 'First character, then start of line'), k('⌘ Z / ⇧ ⌘ Z', 'Undo / redo'),
      k('( [ { " \u0027 `', 'Close themselves; type the closer to step over it')].join(''), 'EDITOR')
  }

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
      const name = window.prompt('New file path (from the project root)', 'src/new_file.py')
      if (name && name.trim()) wb.runCommand(`/file create ${name.trim()}`).then(() => { st.files = null; loadFiles(true).then(() => open(name.trim().replace(/^\//, ''))) })
    }
    else if (action === 'board') show(false)
    else if (action === 'tab') { if (!e.target.closest('[data-wb=close]')) { if (!st.shown) show(true); showTab(path) } }
    else if (action === 'close') { e.stopPropagation(); close(path) }
    else if (action === 'reload') reload()
    else if (action === 'save') save()
    else if (action === 'goto') openGoto()
    else if (action === 'keys') showKeys()
  })
  tabStrip.addEventListener('auxclick', e => { const t = e.target.closest('[data-wb=tab]'); if (t && e.button === 1) close(t.dataset.path) })
  window.addEventListener('beforeunload', e => { if (st.tabs.some(t => dirty(t) || (t.path === st.active && input.value !== t.text && t.text != null))) { e.preventDefault(); e.returnValue = '' } })
  new ResizeObserver(() => { if (st.shown) paintCode() }).observe(scroller)

  window.PlovaneWorkbench = { open, read, show, explorerHTML, refreshFiles: () => { st.files = null; loadFiles(true) }, get shown() { return st.shown } }
})()
