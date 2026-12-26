// Workbench: a VS Code-style editor over the canvas. The Files tab is its Explorer (every project
// file, collapsible folders); a click reads a file in code-view.js's reader, and the reader's Edit button or a
// double-click opens it in tabs with line numbers, live colours, auto-indent and ⌘S
// saving through /file save (undoable, refuses to overwrite newer changes on disk). The tab strip is
// pinned at the top of the canvas area, so open files stay visible over the whiteboard too; the first
// tab returns to the whiteboard; the prompt stays at the bottom the whole time.
// One text box serves every tab: `held` is the tab whose text is in it, keep() puts the box back into that tab, and each
// tab has its own undo history. A file that could not be read, or is not plain UTF-8 text, is never edited or saved.
// Editing (editor-core.js, every change one step of the tab's undo): Tab / Shift+Tab indent and outdent the selected lines,
// ⌘/ comments them, Alt+↑↓ moves them, Shift+Alt+↓ duplicates them, brackets and quotes close themselves, Enter
// between brackets opens a block, Home goes to the first character. ⌘F finds (match case, whole word, regular
// expression; every match marked), ⌥⌘F replaces, ⌃G goes to a line; "?" in the status bar lists the keys.
(() => {
  const wb = window.PlovaneWhiteboard
  if (!wb) return
  const $ = (s, root = document) => root.querySelector(s)
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  const op = (name, args, quiet = false) => wb.request('op', { method: 'POST', quiet, body: JSON.stringify({ op: name, args }) })
  const { isText, NOT_TEXT, indentUnit, shiftLines, tabKey } = window.PlovaneEditing
  const highlight = (...a) => window.PlovaneCodeView?.highlight(...a) ?? esc(a[0])
  const E = window.PlovaneEditorCore

  const LANG = { py: 'python', js: 'javascript', jsx: 'javascript', mjs: 'javascript', cjs: 'javascript', ts: 'typescript', tsx: 'typescript', c: 'cpp', cc: 'cpp', cpp: 'cpp', h: 'cpp', hpp: 'cpp', ino: 'cpp', java: 'java', kt: 'kotlin', kts: 'kotlin', swift: 'swift', m: 'objc', mm: 'objc' }
  const LABEL = { python: 'Python', javascript: 'JavaScript', typescript: 'TypeScript', cpp: 'C / C++', java: 'Java', kotlin: 'Kotlin', swift: 'Swift', objc: 'Objective-C', text: 'Plain text' }
  const ext = p => (p.split('/').pop().split('.').pop() || '').toLowerCase()
  const languageOf = p => LANG[ext(p)] || 'text'
  const ICONS = { py: ['Py', '#3572a5'], js: ['JS', '#c9a400'], jsx: ['JS', '#c9a400'], mjs: ['JS', '#c9a400'], ts: ['TS', '#3178c6'], tsx: ['TS', '#3178c6'],
    c: ['C', '#5c6bc0'], cpp: ['C+', '#00599c'], h: ['H', '#7b61c9'], hpp: ['H', '#7b61c9'], ino: ['∞', '#00979d'], md: ['M', '#6b7280'], json: ['{}', '#b58900'],
    html: ['<>', '#e34c26'], css: ['#', '#563d7c'], yml: ['Y', '#cb171e'], yaml: ['Y', '#cb171e'], toml: ['T', '#9c4221'], sh: ['$', '#4eaa25'], java: ['Jv', '#b07219'], kt: ['Kt', '#a97bff'], kts: ['Kt', '#a97bff'], swift: ['Sw', '#f05138'], m: ['M', '#438eff'], mm: ['M', '#438eff'], txt: ['≡', '#8a919d'] }
  // A typed path as the server keeps it (path_inside in ops/project.py), so that a file has one name and one tab.
  const cleanPath = p => p.replace(/\\/g, '/').split('/').map(part => part.trim()).filter(part => part && part !== '.').join('/')
  const icon = p => { const [t, c] = ICONS[ext(p)] || ['▧', '#8a919d']; return `<span class="wb-ficon" style="--c:${c}">${t}</span>` }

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
  const dirty = t => !!t && t.text != null && t.draft != null && t.draft !== t.text // a file not read yet has no unsaved text
  const saveOpenState = () => localStorage.setItem('plovane-wb-open', JSON.stringify([...st.open]))

  // -- Explorer (the Files tab) -------------------------------------------------------------------
  /**
   * Input: force (boolean: also when there is a list already)
   * Output: Promise<void>
   * Processing: Read the project's files and draw the list. A failure keeps its message and the board shown at the time (failedOn), so that the page tries again once the board has been read anew.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function loadFiles(force = false) {
    if (st.loading || (st.files && !force)) return
    st.loading = true
    try { st.files = ((await op('file.list', {}, true)).result || {}).files || []; st.error = '' } catch (err) { st.files = st.files || []; st.error = err.message; st.failedOn = wb.board }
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
  /**
   * Input: none
   * Output: string
   * Processing: The Explorer for the page, which asks for it whenever it draws the side bar. A list that could not be loaded is loaded again when the board has been read since: the server is back.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function explorerForPage() {
    if (st.error && wb.board !== st.failedOn) loadFiles(true)
    return explorerHTML()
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
  /**
   * Input: none
   * Output: void
   * Processing: Repaint the Explorer in place when the Files tab is showing (the page also asks for it on every render). The row or button with the keyboard keeps it, and the list stays where it was scrolled.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function paintExplorer() {
    const host = $('#sidebar-content')
    if (host && $('.side-tab.active')?.dataset.tab === 'files') {
      const scroll = $('.wb-tree', host)?.scrollTop || 0
      const at = host.contains(document.activeElement) ? document.activeElement.dataset : {}
      const held = at.path ? `.wb-row[data-path="${CSS.escape(at.path)}"]` : at.wb ? `[data-wb="${CSS.escape(at.wb)}"]` : ''
      host.innerHTML = explorerHTML()
      const t = $('.wb-tree', host); if (t) t.scrollTop = scroll
      if (held) $(held, host)?.focus({ preventScroll: true })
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
  // A mouse wheel turns up and down only: over the tabs it moves them sideways.
  tabStrip.addEventListener('wheel', e => { if (!e.deltaX) tabStrip.scrollLeft += e.deltaY }, { passive: true })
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
  /**
   * Input: none
   * Output: void
   * Processing: The line under the code: whether the text is saved (or why it cannot be edited), where the caret is, the file's indentation and language. After Escape it says that Tab now leaves the box.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function paintStatus() {
    const t = held
    if (!t) return
    const before = input.value.slice(0, input.selectionStart), line = before.split('\n').length, col = before.length - before.lastIndexOf('\n')
    const selected = Math.abs(input.selectionEnd - input.selectionStart), unit = indentUnit(t.path, input.value)
    const state = t.loading ? 'Loading…' : t.text == null ? 'Not loaded' : t.locked ? 'Read only' : dirty(t) ? '<b class="wb-unsaved">● Unsaved</b> <button class="wb-sbtn" data-wb="save">Save ⌘S</button>' : t.saved ? '✓ Saved' : 'No changes'
    $('.wb-status', shell).innerHTML = `<span>${state}</span>${leaving ? '<span>Press Tab to leave the editor</span>' : ''}
      <span class="wb-spacer"></span><button class="wb-sbtn" data-wb="goto" title="Go to line (⌃G)">Ln ${line}, Col ${col}${selected ? ` (${selected} selected)` : ''}</button><span>${unit === '\t' ? 'Tabs' : `Spaces: ${unit.length}`}</span>${t.text == null || t.locked ? '' : '<span>UTF-8</span>'}<span>${LABEL[languageOf(t.path)]}</span>
      <button class="wb-sbtn" data-wb="keys" title="Keyboard shortcuts" aria-label="Keyboard shortcuts">?</button>`
    $('.wb-current', shell).style.transform = `translateY(${(line - 1) * LINE}px)`
  }
  let leaving = false // Escape was pressed in the box, so Tab moves on from it instead of indenting
  let held = null // the tab whose text is in the text box; none while the whiteboard shows
  let painting = 0
  function paintCode() {
    const t = held
    if (!t) return
    const text = input.value, lines = text.split('\n')
    if (text.length > MAX_HIGHLIGHT_CHARS || lines.length > MAX_HIGHLIGHT_LINES) hl.textContent = text
    else { const state = { block: false }, language = window.PlovaneCodeBlocks?.colourOf(t.path) || languageOf(t.path); hl.innerHTML = lines.map(l => highlight(l, language, state)).join('\n') + '\n' }
    if (gutter.childElementCount !== lines.length) gutter.innerHTML = lines.map((_, i) => `<span>${i + 1}</span>`).join('')
    if (find.open) { runFind(false); paintMarks() }
    input.style.height = '0px'
    input.style.width = '0px'
    input.style.height = `${Math.max(input.scrollHeight, scroller.clientHeight)}px`
    input.style.width = `${Math.max(input.scrollWidth, scroller.clientWidth)}px`
  }
  const schedulePaint = () => { cancelAnimationFrame(painting); painting = requestAnimationFrame(() => { paintCode(); paintStatus() }) }
  scroller.addEventListener('scroll', () => { gutter.scrollTop = scroller.scrollTop })

  /**
   * Input: t (object: a tab)
   * Output: void
   * Processing: Show or clear the line above the code that says something is wrong with the file; a file that is gone has nothing to reload.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  function paintNotice(t) {
    const line = $('.wb-notice', shell)
    line.hidden = !t.notice
    line.innerHTML = t.notice ? `<span>${esc(t.notice)}</span>${t.gone ? '' : '<button data-wb="reload">Reload from disk</button>'}` : ''
  }

  /**
   * Input: none
   * Output: void
   * Processing: Put what is in the text box (text, caret, scroll) back into the tab it belongs to. A file that has not been read has nothing to keep.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function keep() {
    if (held?.text == null) return
    Object.assign(held, { draft: held.locked ? null : input.value, sel: [input.selectionStart, input.selectionEnd], scroll: scroller.scrollTop })
  }

  /**
   * Input: t (object: a tab), result (object: code.open's answer)
   * Output: void
   * Processing: Take a file's text as it is on disk: the unsaved text and the undo history of the tab end here. Text that would not be written back as the same bytes is shown read-only, with the reason.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function fill(t, { content, version }) {
    if (typeof content !== 'string') throw new Error(`${t.path} could not be read as a file.`)
    const locked = !isText(content)
    Object.assign(t, { text: content, version, draft: null, locked, notice: locked ? NOT_TEXT : '', past: [], next: [], run: null })
  }

  /**
   * Input: t (object: a tab)
   * Output: void
   * Processing: Put a tab's text in the text box, with its caret and scroll position. The box takes typing only when the file was read and can be written back.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function putInBox(t) {
    held = t
    leaving = false
    input.value = t.draft ?? t.text ?? ''
    input.readOnly = t.text == null || t.locked
    paintNotice(t)
    gutter.innerHTML = ''
    paintCrumbs(t); paintCode()
    if (t.text != null) {
      // A file not read here before starts at its top (or the line asked for): a text box puts the caret after new text.
      if (!t.sel) { const line = t.line || 1, at = input.value.split('\n').slice(0, line - 1).join('\n').length + (line > 1 ? 1 : 0); t.sel = [at, at] }
      input.setSelectionRange(...t.sel)
      scroller.scrollTop = t.scroll ?? (t.line ? Math.max(0, (t.line - 4) * LINE) : 0)
    }
    gutter.scrollTop = scroller.scrollTop
    paintStatus()
  }

  /**
   * Input: path (string: of an open tab)
   * Output: void
   * Processing: Show a tab in the editor and go to its text box; the tab shown before keeps its text, caret and scroll position.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function showTab(path) {
    const t = tabOf(path)
    if (!t) return
    keep()
    st.active = path
    putInBox(t)
    paintTabs()
    input.focus({ preventScroll: true })
    paintExplorer()
  }

  /**
   * Input: path (string), line (number, optional: the line to start at)
   * Output: Promise<void>
   * Processing: Open a file in a tab, or go to its tab. The tab shows at once and cannot be typed in until the file is there; when it arrives nobody is brought back from another tab or the whiteboard. A file that could not be read stays closed to typing, says why, and is tried again (checkOpen).
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function open(path, line) {
    keep()
    const known = tabOf(path), t = known || { path, text: null, draft: null, version: null, line: Number(line) || 0, block: blockOf(path), past: [], next: [], run: null }
    if (!known) st.tabs.push(t)
    else if (line) { held = null; Object.assign(t, { line: Number(line), sel: null, scroll: null }) }
    const unread = t.text == null && !t.loading
    if (unread) Object.assign(t, { loading: true, notice: '' })
    path.split('/').slice(0, -1).forEach((_, i, a) => st.open.add(a.slice(0, i + 1).join('/')))
    saveOpenState()
    show(true)
    showTab(path)
    if (!unread) return
    try {
      fill(t, (await op('code.open', { target: path })).result || {})
      t.block = blockOf(path) || t.block
      loadFiles()  // so a file that appears later can be told from the ones there now (movedTo)
    } catch (err) { t.notice = err.message }
    t.loading = false
    if (held === t) putInBox(t)
  }
  // Read a file in the reader, over the whiteboard or the editor; the Explorer marks it.
  function read(path) {
    path.split('/').slice(0, -1).forEach((_, i, a) => st.open.add(a.slice(0, i + 1).join('/')))
    saveOpenState()
    window.PlovaneCodeView.open(path, 'code')
    paintExplorer()
  }
  /**
   * Input: on (boolean)
   * Output: void
   * Processing: Show the editor (showTab then fills it) or go back to the whiteboard, keeping the tab's text, caret and scroll position first: a hidden box has none.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function show(on) {
    if (on) window.PlovaneOpen?.apis?.(false) // the API diagram was drawn over the file
    else { keep(); held = null }
    st.shown = on
    shell.hidden = !on
    document.body.classList.toggle('wb-editing', on)
    paintTabs()
    paintExplorer()
  }

  /**
   * Input: path (string)
   * Output: void
   * Processing: Close a tab, asking first when it has unsaved text. The tab beside it takes its place.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function close(path) {
    const t = tabOf(path)
    if (!t) return
    keep()
    if (dirty(t) && !window.confirm(`${path} has unsaved changes. Close it and lose them?`)) return
    const i = st.tabs.indexOf(t)
    st.tabs.splice(i, 1)
    if (path === st.active) {
      const next = st.tabs[i] || st.tabs[i - 1]
      held = null
      st.active = next?.path || null
      if (next && st.shown) showTab(next.path)
      else show(false)
    }
    paintTabs()
    paintExplorer()
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Save the tab on screen. What was sent is what counts as saved, so text typed meanwhile stays unsaved; asked again while a save runs, it saves once more after it. The result shows only on its own tab.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function save() {
    const t = held
    if (!t || t.text == null || t.locked) return
    keep()
    if (t.saving) { t.again = true; return }
    t.saving = true
    do {
      t.again = false
      if (!dirty(t)) break
      const path = t.path, sent = t.draft
      try {
        const r = (await op('file.save', { path, content: sent, base: t.version })).result || {}
        Object.assign(t, { text: sent, version: r.version, saved: true, notice: '' })
        wb.toast(r.blocks_refreshed ? `Saved ${path} and updated its blocks` : `Saved ${path}`)
        wb.refresh()
        window.dispatchEvent(new CustomEvent('plovane-file-saved', { detail: { path } }))
      } catch (err) {
        t.notice = /changed on disk/.test(err.message) ? 'This file changed on disk since you opened it, so it was not saved. Copy your edits, then reload.' : err.message
        t.again = false
      }
      if (held === t) paintNotice(t)
    } while (t.again)
    t.saving = false
    paintTabs(); paintStatus(); paintExplorer()
  }

  // Asked again while the file is on its way, it waits for the same answer.
  const reload = () => { const t = held; return t && wb.once(`read ${t.path} again`, () => readAgain(t)) }
  /**
   * Input: t (object: a tab)
   * Output: Promise<void>
   * Processing: Read the file of a tab again, asking first when it has unsaved text, which goes. Text typed after that, while the file is on its way, is kept.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function readAgain(t) {
    keep()
    if (dirty(t) && !window.confirm('Reload from disk? Your unsaved edits will be lost.')) return
    const was = t.draft
    try {
      const now = (await op('code.open', { target: t.path })).result || {}
      keep()
      if (t.draft !== was) { wb.toast(`You typed in ${t.path} while it was loading, so your text was kept. Reload again to replace it.`); return }
      fill(t, now)
      if (held === t) { held = null; showTab(t.path) } else { paintTabs(); paintExplorer() }
    } catch (err) { wb.toast(`Could not reload ${t.path}: ${err.message}`, true) }
  }

  /**
   * Input: path (string)
   * Output: string
   * Processing: The id of a file's block on the open board, or nothing. A rename or move changes a block's path, never its id.
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  const blockOf = path => Object.values(wb.blocks()).find(b => b.kind === 'file' && b.path === path)?.id || ''

  /**
   * Input: t (object: a tab whose file is gone), before (Set<string>: the project's files as last listed)
   * Output: Promise<string>
   * Processing: Where the file went: the path its block has now, else the one new file with the same text (a move made outside this board); nothing when it was deleted.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function movedTo(t, before) {
    const now = wb.blocks()[t.block]?.path
    if (now && now !== t.path) return now
    if (t.text == null) return ''  // never read, so there is no text to know it by
    const same = []
    for (const path of (st.files || []).map(f => f.path).filter(p => !before.has(p) && ext(p) === ext(t.path)).slice(0, 40)) {
      try { if (((await op('code.open', { target: path }, true)).result || {}).content === t.text) same.push(path) } catch (_) { /* gone again */ }
    }
    return same.length === 1 && t.text.trim() ? same[0] : ''
  }

  /**
   * Input: t (object: a tab whose file is gone), before (Set<string>)
   * Output: Promise<void>
   * Processing: A tab whose file was renamed or moved follows it, unsaved text and all. One whose file was deleted closes, or stays with a notice while it has unsaved text.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function settleGone(t, before) {
    const path = await movedTo(t, before), old = t.path
    if (!st.tabs.includes(t)) return
    let r = null
    if (path && !tabOf(path)) {
      try { r = (await op('code.open', { target: path }, true)).result || {} } catch (_) { return }
      if (!st.tabs.includes(t) || typeof r.content !== 'string') return
    }
    keep()
    if (r) {
      const same = r.content === t.text, edited = dirty(t)
      Object.assign(t, { path, saved: false, gone: false, block: blockOf(path) || t.block, notice: t.locked ? NOT_TEXT : '' })
      if (same) t.version = r.version
      else if (!edited) fill(t, r)
      else t.notice = 'This file was renamed, and other lines in it changed with it. Copy your edits, then reload.'
      if (st.active === old) st.active = path
    } else if (dirty(t)) Object.assign(t, { gone: true, notice: 'This file no longer exists. Your unsaved text is kept here: copy it before you close the tab.' })
    else {
      const i = st.tabs.indexOf(t)
      st.tabs.splice(i, 1)
      wb.toast(`${old} no longer exists, so its tab was closed.`)
      if (st.active === old) st.active = (st.tabs[i] || st.tabs[i - 1])?.path || null
      if (held === t) held = null
      if (!st.active && st.shown) show(false)
    }
    if (st.shown && (!held || held === t)) putInBox(tabOf(st.active))
    paintTabs(); paintExplorer()
  }

  /**
   * Input: none
   * Output: Promise<void>
   * Processing: After files change outside the editor (an agent, undo, another program), reload tabs with no unsaved edits (and ones that could not be read before), warn on the ones that have some, and settle the ones whose file is gone (settleGone). A tab being read or saved is left alone. One check at a time.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  const CHANGED = /^This file changed on disk/
  let checking = Promise.resolve()
  const catchUp = () => (checking = checking.then(checkTabs, checkTabs))
  async function checkTabs() {
    const before = new Set((st.files || []).map(f => f.path)), gone = []
    if (st.files) await loadFiles(true)
    for (const t of [...st.tabs]) {
      if (t.loading || t.saving) continue
      const had = t.version
      let r
      try { r = (await op('code.open', { target: t.path }, true)).result || {} } catch (err) { if (err.code === 'NOT_FOUND') gone.push(t); continue }
      if (!st.tabs.includes(t) || t.loading || t.saving || t.version !== had) continue  // closed, saved or read again meanwhile: this answer is old
      if (typeof r.content !== 'string') { gone.push(t); continue }  // a folder has its name now
      if (held === t) keep()
      t.block = blockOf(t.path) || t.block
      const returned = t.gone
      if (returned) Object.assign(t, { gone: false, notice: '' })
      const settled = r.version === t.version && CHANGED.test(t.notice || '') // it is again as it was when opened
      if (settled) t.notice = ''
      if (r.version === t.version) { if ((returned || settled) && held === t) paintNotice(t); continue }
      t.saved = false  // what is on disk is no longer what was saved here
      if (dirty(t) && r.content !== t.draft) {
        t.notice = 'This file changed on disk while you were editing it. Copy your edits, then reload.'
        if (held === t) paintNotice(t)
        continue
      }
      if (dirty(t)) Object.assign(t, { text: r.content, version: r.version, notice: '' })  // the same text was written there
      else fill(t, r)
      if (held === t) putInBox(t)
      paintTabs()
    }
    if (!gone.length) return
    await wb.refresh()  // the board may still show the files where they were
    for (const t of gone) await settleGone(t, before)
  }
  // Another program's edit raises no event when nothing on the board changes, so open files are looked at again when the window is used again, and every few seconds while the editor shows.
  const lookAgain = () => { if (!document.hidden && st.tabs.length) wb.once('look at the open tabs', checkOpen) }
  window.addEventListener('focus', lookAgain)
  setInterval(() => { if (st.shown) lookAgain() }, 4000)
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Compare the tabs' files with what is on disk (catchUp) when one of them changed, is gone, or can be read after all; just looking changes nothing on screen.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  async function checkOpen() {
    for (const t of st.tabs.filter(t => !t.loading && !t.saving && !t.gone)) {
      try { if (((await op('code.open', { target: t.path }, true)).result || {}).version !== t.version || CHANGED.test(t.notice || '')) return catchUp() } catch (err) { if (err.code === 'NOT_FOUND') return catchUp() }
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

  // -- Undo: a history for each tab ------------------------------------------------------------------
  // The browser's own undo belongs to the text box and is lost whenever another file is put in it, so each tab keeps its
  // steps: { at, out, in: the text replaced and its replacement, sel: the selection before, to: the caret after }.
  const MAX_STEPS = 500
  const PAUSE = 1000 // ms without typing that end a step
  const TYPED = ['insertText', 'deleteContentBackward', 'deleteContentForward', 'insertCompositionText']
  let spot = [0, 0] // the selection just before the edit being made

  /**
   * Input: was (string), now (string)
   * Output: { at, out, in }
   * Processing: The one replacement that turns a text into another.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function difference(was, now) {
    const most = Math.min(was.length, now.length)
    let at = 0, tail = 0
    while (at < most && was[at] === now[at]) at++
    while (tail < most - at && was[was.length - 1 - tail] === now[now.length - 1 - tail]) tail++
    return { at, out: was.slice(at, was.length - tail), in: now.slice(at, now.length - tail) }
  }

  /**
   * Input: t (object: a tab, its draft still the text before the edit), now (string), type (string: the input event's inputType)
   * Output: void
   * Processing: Add an edit to the tab's undo history. Typing (or deleting) on from the same caret without a pause is one step, and so is a word being composed.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function record(t, now, type) {
    const was = t.draft ?? t.text, run = t.run, time = Date.now(), to = input.selectionStart
    if (was === now) return
    const goesOn = run && run.type === type && TYPED.includes(type) && (type === 'insertCompositionText' || (spot[0] === spot[1] && spot[0] === run.to && time - run.time < PAUSE))
    if (goesOn) t.past.pop()
    const from = goesOn ? run : { was, sel: spot }
    t.past.push({ ...difference(from.was, now), sel: from.sel, to })
    if (t.past.length > MAX_STEPS) t.past.shift()
    t.next = []
    t.run = { type, was: from.was, sel: from.sel, to, time }
  }

  /**
   * Input: back (boolean: undo, else redo)
   * Output: void
   * Processing: Take back, or do again, one step of the tab on screen, and go to where it was. The box is given its whole text: typing the change in would take the browser seconds for a thousand lines.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function stepHistory(back) {
    const t = held, step = t && (back ? t.past : t.next).pop()
    if (!step) return
    ;(back ? t.next : t.past).push(step)
    const [gone, put] = back ? [step.in, step.out] : [step.out, step.in], was = dirty(t), text = input.value
    t.run = null
    t.draft = input.value = text.slice(0, step.at) + put + text.slice(step.at + gone.length)
    paintCode()
    input.setSelectionRange(...(back ? step.sel : [step.to, step.to]))
    input.blur(); input.focus() // the browser scrolls to the caret when the box gets the focus
    paintStatus()
    if (was !== dirty(t)) { paintTabs(); paintExplorer() }
  }

  // -- Editing: indentation like VS Code ----------------------------------------------------------
  input.addEventListener('beforeinput', e => {
    if (e.inputType === 'historyUndo' || e.inputType === 'historyRedo') { // the browser's or the app's Edit menu
      e.preventDefault()
      if (document.activeElement === input) stepHistory(e.inputType === 'historyUndo') // Chrome also sends it from another field with nothing to undo
    }
    else spot = [input.selectionStart, input.selectionEnd]
  })
  input.addEventListener('compositionend', () => { if (held) held.run = null })
  input.addEventListener('input', e => {
    const t = held; if (!t) return
    const was = dirty(t)
    record(t, input.value, e.inputType)
    t.draft = input.value
    schedulePaint()
    if (was !== dirty(t)) { paintTabs(); paintExplorer() }
  })
  for (const ev of ['keyup', 'click', 'select']) input.addEventListener(ev, () => paintStatus())
  input.addEventListener('blur', () => { if (leaving) { leaving = false; paintStatus() } })

  /**
   * Input: edit ({ from, to, insert, sel } from editor-core.js, or null), goesOn (boolean: what is typed right after belongs to the same step, as after Enter)
   * Output: boolean (whether there was an edit)
   * Processing: Make one edit in the box as one step of the tab's undo, and select what it says. Typing many lines takes the browser seconds, so those are put in at once.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  const TYPED_LINES = 200
  function apply(edit, goesOn = false) {
    const t = held
    if (!edit || !t || input.readOnly) return false
    const { from, to, insert, sel } = edit, { value } = input, steps = t.past.length
    input.focus({ preventScroll: true })
    spot = [input.selectionStart, input.selectionEnd]
    t.run = null
    if (insert !== value.slice(from, to)) {
      if (insert.split('\n').length > TYPED_LINES) {
        input.value = value.slice(0, from) + insert + value.slice(to)
        input.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertReplacementText' }))
      } else {
        input.setSelectionRange(from, to)
        if (insert) document.execCommand('insertText', false, insert)
        else document.execCommand('delete')
      }
      if (!goesOn) t.run = null
      if (t.past.length > steps) t.past.at(-1).to = sel[1] // where Redo puts the caret
    }
    input.setSelectionRange(sel[0], sel[1])
    keepCaretInView()
    paintStatus()
    return true
  }

  /**
   * Input: back (boolean: one level less)
   * Output: void
   * Processing: ⌘] and ⌘[: move every selected line one level, the caret's line when nothing is selected. The selection stays on the same text.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function shiftSelected(back) {
    const { value, selectionStart: a, selectionEnd: b } = input, [from, to] = E.lineRange(value, a, b)
    if (from === to) { if (!back) apply(E.indent(value, a, b, indentUnit(held.path, value))); return }
    const change = shiftLines(value, from, to, indentUnit(held.path, value), back)
    if (!change) return
    const first = change.text.split('\n')[0].length - value.slice(from, to).split('\n')[0].length, all = change.text.length - (to - from)
    apply({ from, to, insert: change.text, sel: [Math.max(from, a + first), Math.max(from, b + all)] })
  }

  // Keep the caret on screen after an edit or a jump made by code.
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
    const t = held; if (!t || e.isComposing) return
    if (['Shift', 'Control', 'Alt', 'Meta'].includes(e.key)) return
    if (e.key === 'Escape' && !fbar.hidden) { e.preventDefault(); closeFind(); return }
    const left = leaving
    leaving = e.key === 'Escape'
    if (left !== leaving) paintStatus()
    const key = e.key.toLowerCase()
    if (mod(e) && e.altKey && e.code === 'KeyF') { e.preventDefault(); openFind(true); return } // ⌥F types ƒ on a Mac
    if (mod(e) && !e.altKey) {
      if (key === 's') { e.preventDefault(); save(); return }
      if (key === 'z' || key === 'y') { e.preventDefault(); stepHistory(key === 'z' && !e.shiftKey); return }
      if (key === 'f') { e.preventDefault(); openFind(false); return }
      if (key === 'h') { e.preventDefault(); openFind(true); return }
      if (key === 'g') { e.preventDefault(); if (e.ctrlKey) openGoto(); else step(e.shiftKey ? -1 : 1); return }
    }
    if (input.readOnly || (e.key === 'Tab' && left)) return // Tab goes to the next control
    const { selectionStart: a, selectionEnd: b, value } = input, unit = indentUnit(t.path, value)
    spot = [a, b]
    if (mod(e)) {
      if (e.altKey) return
      if (e.key === '/' || e.code === 'Slash') { e.preventDefault(); apply(E.toggleComment(value, a, b, languageOf(t.path))) }
      else if (e.key === ']' || e.key === '[') { e.preventDefault(); shiftSelected(e.key === '[') }
      return
    }
    if (e.altKey) {
      if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
      e.preventDefault()
      if (!e.shiftKey) apply(E.moveLines(value, a, b, e.key === 'ArrowUp' ? -1 : 1))
      else if (e.key === 'ArrowDown') apply(E.duplicateLines(value, a, b))
      return
    }
    if (e.key === 'Tab') {
      e.preventDefault()
      t.run = null
      if (a === b && !e.shiftKey) apply(E.indent(value, a, b, unit), true) // to the next tab stop
      else tabKey(input, unit, e.shiftKey)
      return
    }
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); apply(E.newline(value, a, b, unit), true); return }
    if (e.key === 'Backspace') { if (apply(E.backspace(value, a, b, unit))) e.preventDefault(); return }
    if (e.key === 'Home') {
      e.preventDefault()
      const to = E.home(value, b)
      input.setSelectionRange(e.shiftKey ? Math.min(a, to) : to, e.shiftKey ? Math.max(b, to) : to)
      paintStatus(); return
    }
    if (e.key.length === 1 && apply(E.typeChar(value, a, b, e.key))) e.preventDefault()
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
    if (action === 'close' && e.detail > 1) return // the second press of a double click would close the tab that slid under it
    if (action === 'open' && window.PlovaneCodeView?.open && e.detail < 2) { read(path); return }
    if (['open', 'tab', 'board'].includes(action)) window.PlovaneCodeView?.close?.() // the editor shows under the reader
    if (action === 'open') open(path)
    else if (action === 'toggle') { st.open.has(path) ? st.open.delete(path) : st.open.add(path); saveOpenState(); paintExplorer() }
    else if (action === 'collapse') { st.open.clear(); saveOpenState(); paintExplorer() }
    else if (action === 'refresh') { st.files = null; loadFiles(true) }
    else if (action === 'quick') window.PlovaneCodeView?.quickOpen()
    else if (action === 'new-file') {
      wb.askText('New file', { label: 'Path from the project root', value: 'src/new_file.py', ok: 'Create', run: name => wb.commandProblem(`/file create ${wb.pathArg(name)}`) }).then(async name => {
        if (!name) return
        await loadFiles(true)
        open(cleanPath(name))
      })
    }
    else if (action === 'board') show(false)
    else if (action === 'tab') { if (!e.target.closest('[data-wb=close]')) { if (!st.shown) show(true); showTab(path) } }
    else if (action === 'close') { e.stopPropagation(); close(path) }
    else if (action === 'reload') reload()
    else if (action === 'save') save()
    else if (action === 'goto') openGoto()
    else if (action === 'keys') showKeys()
  })
  // Rows and tabs are reached with Tab; Enter or Space opens them. On one that was clicked with the mouse, Space is for the board (hold it and drag).
  let clicked = false
  document.addEventListener('pointerdown', () => { clicked = true }, true)
  document.addEventListener('keydown', e => {
    if (['Tab', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) clicked = false
    if ((e.key === 'Enter' || (e.key === ' ' && !clicked)) && e.target.matches?.('.wb-row, .wb-tab[tabindex]')) { e.preventDefault(); e.target.click() }
  }, true)
  tabStrip.addEventListener('auxclick', e => { const t = e.target.closest('[data-wb=tab]'); if (t && e.button === 1) close(t.dataset.path) })
  window.addEventListener('beforeunload', e => { if (st.tabs.some(dirty)) { e.preventDefault(); e.returnValue = '' } })
  new ResizeObserver(() => { if (st.shown) paintCode() }).observe(scroller)

  window.PlovaneWorkbench = { open, read, show, explorerHTML: explorerForPage, refreshFiles: catchUp, get shown() { return st.shown } }
})()
