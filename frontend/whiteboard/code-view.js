/*
Input: Current whiteboard view and selected file
Output: Plain-English file blocks and the code reader panel
Processing: Colours code, finds files by name and opens the code reader: imports folded into one
  "Setup" row, long functions in labelled foldable blocks, a sticky current-function header and a jump list
  (analysis in code-blocks.js); the labelled comment above each def (Input / Output / Processing / Changed by /
  Date) folds into one muted line with its Processing text. Files clicked in the Explorer open here first; Edit
  hands the file to the editor tabs at the current function. The header shows the file's language badge ("Py", "JS").
  The jump list marks TypeScript interfaces (I), enums (E), namespaces (N) and types (T); a minified line shows its
  first ~1,000 characters and a "show all" button. The reader draws only the rows in view (fixed row heights, lines
  scroll sideways instead of wrapping), the jump list only the entries in view, and colours only what it draws, so
  a 61,000-line file opens in about 0.3 s; ⌘F finds in the whole file. File text comes from code/text (no board lock)
Changed by: Claude Code
Date: 2026-12-25
*/

// Code colouring and quick open (⌘P), plus the code panel (issue #64), which opens files only when
// the editor (workbench.js) is not loaded.
(() => {
  const wb = window.PlovaneWhiteboard
  if (!wb) return
  // code-blocks.js (the pure text analysis the reader uses) sits beside this file; load it if the page didn't.
  const here = document.currentScript?.src
  if (!window.PlovaneCodeBlocks && here) {
    const script = document.createElement('script')
    script.src = here.replace(/code-view\.js(\?.*)?$/, 'code-blocks.js$1')
    script.onload = () => { if (panel.path && panel.tab === 'code' && !panel.editing) showPanel() }
    document.head.append(script)
  }
  const $ = s => document.querySelector(s)
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))

  const MAX_HIGHLIGHT_CHARS = 120000
  const MAX_HIGHLIGHT_LINES = 2500  // the editor colours a file this size or smaller; the reader colours only what it draws

  // -- Board data ---------------------------------------------------------------------------
  const board = () => { const d = wb.board || {}; return d.board || d }
  const blocks = () => Object.values(board().blocks || {})

  // Plain-English steps for a file, grouped by function in file order.
  function functionsOf(path) {
    const groups = new Map()
    blocks().filter(b => b.kind === 'step' && b.meta?.file === path)
      .sort((a, b) => (a.meta.lines?.[0] ?? 0) - (b.meta.lines?.[0] ?? 0))
      .forEach(b => {
        const name = b.meta.function || b.symbol || 'code'
        if (!groups.has(name)) groups.set(name, [])
        groups.get(name).push(b)
      })
    return [...groups].map(([name, steps]) => ({
      name, steps,
      first: Math.min(...steps.map(s => s.meta.lines?.[0] ?? 0)),
      last: Math.max(...steps.map(s => s.meta.lines?.[1] ?? 0)),
    }))
  }

  const LANGUAGES = { py: 'python', js: 'javascript', jsx: 'javascript', mjs: 'javascript', cjs: 'javascript', ts: 'typescript', tsx: 'typescript', c: 'cpp', cc: 'cpp', cpp: 'cpp', h: 'cpp', hpp: 'cpp', ino: 'cpp', cu: 'cpp',
    java: 'java', kt: 'kotlin', kts: 'kotlin', swift: 'swift', m: 'objc', mm: 'objc' }
  const LABELS = { python: 'Python', javascript: 'JavaScript', typescript: 'TypeScript', cpp: 'C / C++', java: 'Java', kotlin: 'Kotlin', swift: 'Swift', objc: 'Objective-C', text: 'Text' }
  const languageOf = path => LANGUAGES[(path.split('.').pop() || '').toLowerCase()] || 'text'

  // File text, fetched once per focus and kept briefly so zooming doesn't refetch.
  const texts = new Map()
  function textOf(path) {
    let entry = texts.get(path)
    if (!entry || (!entry.loading && Date.now() - entry.at > 5000)) {
      entry = entry || { text: null, error: null, at: 0 }
      entry.loading = true
      texts.set(path, entry)
      // code/text reads the file without waiting for the board lock (a big board's reply holds it for seconds);
      // code.open is the fallback (a block id, or an older server).
      wb.request(`code/text?path=${encodeURIComponent(path)}`)
        .catch(() => wb.request('op', { method: 'POST', body: JSON.stringify({ op: 'code.open', args: { target: path } }) }))
        .then(data => { const r = data.result || data; entry.text = r.content ?? ''; entry.version = r.version; entry.error = null })
        .catch(err => { entry.error = err.message })
        .finally(() => {
          entry.loading = false; entry.at = Date.now()
          // The reader first; the board redraw (about 100 ms on a big board, only for a zoomed-in file card) after it paints.
          if (panel.path === path && !panel.editing) { showPanel(); requestAnimationFrame(() => setTimeout(wb.render)) } else wb.render()
        })
    }
    return entry
  }

  // -- Syntax colours -----------------------------------------------------------------------
  const words = s => new Set(s.split(' '))
  const JS = 'async await break case catch class const continue default delete do else export extends false finally for function if import in instanceof let new null of return super switch this throw true try typeof undefined var void while yield'
  const KEYWORDS = {
    python: words('and as assert async await break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return True try while with yield self'),
    javascript: words(JS),
    typescript: words(JS + ' interface type enum implements private public protected readonly declare namespace'),
    cpp: words('auto bool break case char class const continue default define delete do double else endif enum extern false float for if ifdef ifndef include inline int long namespace new nullptr private protected public return short signed sizeof static struct switch template this true typedef unsigned using virtual void volatile while byte uint8_t uint16_t uint32_t int8_t int16_t int32_t size_t String'),
    java: words('abstract assert boolean break byte case catch char class const continue default do double else enum extends final finally float for if implements import instanceof int interface long native new null package private protected public return short static super switch synchronized this throw throws transient true false try var void volatile while record sealed permits yield'),
    kotlin: words('abstract as break by catch class companion const constructor continue data do else enum false final finally for fun get if import in init inline interface internal is lateinit null object open operator out override package private protected public return sealed set super suspend this throw true try typealias val var vararg when where while'),
    swift: words('as associatedtype async await break case catch class continue default defer deinit do else enum extension fallthrough false fileprivate final for func guard if import in init inout internal is lazy let mutating nil open operator override private protocol public repeat rethrows return self Self static struct subscript super switch throw throws true try typealias var weak where while'),
    objc: words('auto BOOL break case char class const continue default do double else enum extern float for id if implementation import include instancetype int interface long nil NO nonatomic nullable nonnull property protocol readonly return self short signed sizeof static strong struct super switch typedef unsigned void weak while YES end synthesize selector'),
    text: new Set(),
  }
  const tok = (cls, text) => `<span class="tk-${cls}">${esc(text)}</span>`

  // One line as coloured HTML; state ({ block, triple }) carries comments and docstrings to the next line. The scanning
  // is code-blocks.js scanLine (node-tested), which the reader also runs without colours over lines above the window.
  function highlight(line, language, state) {
    const scan = window.PlovaneCodeBlocks?.scanLine
    if (!scan) return esc(line)
    const keywords = KEYWORDS[language] || KEYWORDS.text
    let out = ''
    scan(line, language, state, (cls, text) => {
      if (cls === 'id' || cls === 'call') out += keywords.has(text) ? tok('kw', text) : cls === 'call' ? tok('fn', text) : esc(text)
      else out += cls ? tok(cls, text) : esc(text)
    })
    return out
  }

  // -- Pieces shared by the canvas and the panel ---------------------------------------------
  function stepsHTML(path) {
    const fns = functionsOf(path)
    if (!fns.length) {
      return `<div class="fd-empty"><div class="fd-empty-icon">▧</div><b>Not turned into blocks yet</b>
        <p>Blocks explain each step of this file in plain English, for anyone who doesn't read code.</p>
        <button class="fd-btn primary" data-fd="blocks" data-path="${esc(path)}">Turn into blocks</button>
        <code>/blocks ${esc(path)}</code></div>`
    }
    return fns.map(fn => {
      let n = 0
      return `<article class="fd-fn"><header><span class="fd-fn-icon">ƒ</span><b>${esc(fn.name)}</b>
        <span class="fd-muted">lines ${fn.first}–${fn.last}</span></header><ol class="fd-list">${fn.steps.map(s => {
          const depth = Math.min(4, s.meta.depth || 0), number = depth ? '' : ++n
          return `<li class="fd-step" style="--depth:${depth}"><span class="fd-num">${number}</span><span class="fd-text">${esc(s.meta.english || s.name)}</span></li>`
        }).join('')}</ol></article>`
    }).join('')
  }

  // The file's language badge ("Py", "JS"), as on its card; the old ▧ glyph read as an empty square at 30 px.
  function badgeHTML(path) {
    const b = window.PlovaneCodeBlocks?.fileBadge?.(path) || { text: '≡', color: '#E4E4EA' }
    return `<span class="fd-file-icon badge" style="--c:${esc(b.color)}" aria-hidden="true">${esc(b.text)}</span>`
  }

  // -- Reader: the code view people read (#64) -------------------------------------------------
  // Imports at the top fold into one "Setup · N imports" row; functions over 25 lines are split into
  // labelled blocks you can fold; a sticky header names the function you are in; a jump list on the
  // left lists every function and class. The text analysis is in code-blocks.js (pure, node-tested).
  // One letter per kind in the jump list and sticky header; TypeScript interfaces, enums, namespaces and object types
  // get their own letter (and word in the tooltip) instead of all reading as classes.
  const KIND_MARK = { class: 'C', function: 'ƒ', method: 'm', interface: 'I', enum: 'E', namespace: 'N', type: 'T' }
  const KIND_WORD = { class: 'class', function: 'function', method: 'method', interface: 'interface', enum: 'enum', namespace: 'namespace', type: 'type' }
  const kindIcon = item => `<i class="cv-kind ${esc(item.kind)}" title="${KIND_WORD[item.kind] || 'function'}">${KIND_MARK[item.kind] || 'ƒ'}</i>`
  const reader = { folds: new Map(), info: null, frame: 0, view: null, current: 0, flash: 0, find: null, target: null }   // folds: path -> Map(start line -> open?)

  // Fixed row heights (px) so the reader can draw only the rows in view: a 60,000-line file is about a hundred rows in
  // the page instead of 230,000 elements. code-view.css sets the same heights; lines don't wrap (the code scrolls sideways).
  const ROW_H = { line: 21, def: 31, block: 37, imports: 42, about: 42, doc: 32 }
  const TOP_PAD = 4        // space above the first row
  const OVERSCAN = 60      // rows drawn above and below the view, so a fast scroll rarely shows a gap
  const JUMP_H = 26        // one jump-list entry (code-view.css .cv-jump)

  function analysis(path, lines) {
    const CB = window.PlovaneCodeBlocks
    if (!CB) return { imports: null, items: [], blocks: [] }
    try { return CB.analyse(lines, CB.languageOf(path)) } catch (err) { console.warn('code-blocks:', err); return { imports: null, items: [], blocks: [] } }
  }

  // Module names in the import block, for the folded row ("os, json, .db +3").
  function moduleNames(lines, range) {
    const names = []
    for (let i = range.start - 1; i < range.end; i++) {
      const t = lines[i].trim()
      const m = /^from\s+([\w.]+)\s+import/.exec(t) || /^import\s+([\w.]+)/.exec(t) || /from\s*['"]([^'"]+)['"]/.exec(t)
        || /require\s*\(\s*['"]([^'"]+)['"]/.exec(t) || /^import\s*['"]([^'"]+)['"]/.exec(t) || /^#\s*include\s*[<"]([^>"]+)/.exec(t)
      if (m && !names.includes(m[1])) names.push(m[1].replace(/^node:/, ''))
    }
    return names.length > 4 ? `${names.slice(0, 4).join(', ')} +${names.length - 4}` : names.join(', ')
  }

  function foldOpen(path, fold) {
    const saved = reader.folds.get(path)?.get(fold.start)
    return saved ?? fold.kind === 'block' // Setup and About start folded; blocks start open
  }

  // Everything the reader needs from a file's text, kept while the text is the same (tab switches, folds, finds).
  function prepare(path, text) {
    const old = reader.view
    if (old && old.path === path && old.text === text) return old
    const CB = window.PlovaneCodeBlocks
    const lines = text.replace(/\n$/, '').split('\n'), language = CB.colourOf(path)
    const info = analysis(path, lines)
    const folds = []
    if (info.imports && (info.imports.count >= 2 || info.imports.end > info.imports.start)) {
      folds.push({ kind: 'imports', start: info.imports.start, end: info.imports.end, title: 'Setup',
        sub: `${info.imports.count} import${info.imports.count === 1 ? '' : 's'}`, detail: moduleNames(lines, info.imports), indent: 0 })
    }
    const head = info.header
    if (head && head.end - head.start + 1 >= 8 && !(info.imports && info.imports.start <= head.end)) { // a long opening docstring or comment
      folds.push({ kind: 'about', start: head.start, end: head.end, title: 'About this file', sub: `${head.end - head.start + 1} ${head.end === head.start ? 'line' : 'lines'}`, detail: head.text, indent: 0 })
    }
    info.blocks.forEach(b => folds.push({ kind: 'block', start: b.start, end: b.end, title: b.title, from: b.from, indent: b.indent,
      sub: `${b.end - b.start + 1} ${b.end === b.start ? 'line' : 'lines'}` }))
    // The labelled comment above a def (Input / Output / Processing / Changed by / Date) folds into one muted
    // line with its Processing text; dropped where it would cross another fold's edge.
    const crosses = d => folds.some(f => f.start <= d.end && f.end >= d.start && !(f.start <= d.start && d.end <= f.end))
    ;(info.docs || []).forEach(d => {
      if (!crosses(d)) folds.push({ kind: 'doc', start: d.start, end: d.end, title: d.text || 'Notes', indent: d.indent, def: d.def })
    })
    folds.sort((a, b) => a.start - b.start || b.end - a.end) // outer folds first, so nested ones open inside them
    // Definition lines get a bolder number; a top-level one gets a little space above it, unless its folded comment sits there.
    const heads = new Map(info.items.filter(item => item.end - item.start >= 2).map(item => [item.start, item]))
    const docEnds = new Set(folds.filter(f => f.kind === 'doc').map(f => f.end)), gaps = new Set()
    heads.forEach((item, n) => { if (item.depth === 0 && !docEnds.has(n - 1)) gaps.add(n) })
    // The widest line, in characters (clipped lines count their shown part and the "show all" button).
    const clipAt = CB.LONG_LINE * 1.25
    let cols = 0
    for (const t of lines) {
      const lead = /^[ \t]*/.exec(t)[0], body = t.length - lead.length
      const w = lead.replace(/\t/g, '    ').length + (body > clipAt ? CB.LONG_LINE + 45 : body)
      if (w > cols) cols = w
    }
    const colour = t => t.length <= clipAt || t.length - /^[ \t]*/.exec(t)[0].length <= clipAt
    const outline = info.items.filter(item => item.depth <= 2 && item.end > item.start) // one-line helpers ($, esc) are noise here
    const v = reader.view = { path, text, lines, language, folds, items: info.items, outline, heads, gaps, cols, colour, expanded: new Set(),
      states: CB.lineStates.create(lines.length), rows: null, from: -1, to: -1 }
    if (old?.path === path && old.expanded.size) { // the file changed: the long lines shown whole stay whole
      const moved = movedLines(old.lines, lines)
      for (const n of old.expanded) { const by = moved(n, n); if (by != null) expand(v, n + by) }
    }
    return v
  }

  /**
   * Input: was, now (string[]: a file's lines before and after a change)
   * Output: function (from, to: 1-based line numbers before) => number | null
   * Processing: How many lines down that part of the file is now; null when one of its lines changed or something was put between them. The same start and end of the file are matched first, then lines found exactly once on both sides, in order, and the equal lines around those; so one change above and one below leave the part between them known.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function movedLines(was, now) {
    const least = Math.min(was.length, now.length), to = new Array(was.length).fill(-1)
    let top = 0, end = 0
    while (top < least && was[top] === now[top]) to[top] = top++
    while (end < least - top && was[was.length - 1 - end] === now[now.length - 1 - end]) { to[was.length - 1 - end] = now.length - 1 - end; end++ }
    const once = lines => {
      const at = new Map()
      for (let n = top; n < lines.length - end; n++) at.set(lines[n], at.has(lines[n]) ? -1 : n)
      return at
    }
    const old = once(was), fresh = once(now), pairs = [...old].filter(([text, n]) => n >= 0 && fresh.get(text) >= 0).map(([text, n]) => [n, fresh.get(text)])
    const piles = [] // the longest run of pairs in the same order on both sides (patience sorting)
    for (const pair of pairs) {
      let lo = 0, hi = piles.length
      while (lo < hi) { const mid = (lo + hi) >> 1; if (piles[mid].pair[1] < pair[1]) lo = mid + 1; else hi = mid }
      piles[lo] = { pair, prev: piles[lo - 1] || null }
    }
    const anchors = []
    for (let p = piles[piles.length - 1]; p; p = p.prev) anchors.unshift(p.pair)
    let above = top // the first line after the change that is not matched yet
    for (const [a, b] of anchors) {
      if (to[a] < 0) for (let n = 0; a - n >= top && b - n >= above && to[a - n] < 0 && was[a - n] === now[b - n]; n++) to[a - n] = b - n
      let n = 1
      while (a + n < was.length - end && b + n < now.length - end && to[a + n] < 0 && was[a + n] === now[b + n]) { to[a + n] = b + n; n++ }
      above = b + n
    }
    return (from, last) => {
      const by = to[from - 1] - (from - 1)
      for (let n = from - 1; n < last; n++) if (!(to[n] >= 0) || to[n] - n !== by) return null
      return by
    }
  }

  /**
   * Input: v (object: reader.view), number (number: a line)
   * Output: void
   * Processing: Show a very long line whole from the next drawing on; the code gets as wide as it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function expand(v, number) {
    v.expanded.add(number)
    v.cols = Math.max(v.cols, (v.lines[number - 1] || '').replace(/\t/g, '    ').length)
  }

  const HUGE = 20000 // characters: a longer line is not shown whole for a match in it, which takes the browser a third of a second at each letter
  /**
   * Input: v (object: reader.view), number (number: a line), query (string), at (number: where the match is in the line, or -1 in a line that is never cut)
   * Output: void
   * Processing: Before a line with a match is drawn: when the match is in the hidden part of a long line, show the line whole, or in a huge one the part around the match.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function uncover(v, number, query, at) {
    if (at < 0 || v.expanded.has(number)) return
    const body = v.lines[number - 1].replace(/^[ \t]*/, ''), clip = window.PlovaneCodeBlocks.clipLine(body)
    if (!clip.hidden || at + query.length <= clip.head.length) { if (v.part?.line === number) v.part = null; return }
    if (body.length <= HUGE) return expand(v, number)
    const from = Math.max(0, at - 200), to = Math.min(body.length, Math.max(from + window.PlovaneCodeBlocks.LONG_LINE, at + query.length + 200))
    v.part = { line: number, from, to }
    v.cols = Math.max(v.cols, to - from + 90)
  }

  // The flat list of rows to draw, from the folds' open state (code-blocks.js readerRows).
  function buildRows(v) {
    v.rows = window.PlovaneCodeBlocks.readerRows(v.lines.length, v.folds, f => foldOpen(v.path, f),
      n => (v.gaps.has(n) ? ROW_H.def : ROW_H.line), f => ROW_H[f.kind] || ROW_H.block)
    v.from = v.to = -1
    return v.rows
  }
  const codeHeight = v => TOP_PAD + v.rows.top[v.rows.length]
  const codeWidth = v => `calc(var(--cv-gutter) + ${v.cols}ch + 40px)`

  // One code line: the leading spaces become padding (--i) so the number column stays put.
  // A very long line (a minified bundle) shows its start, or the part Find is at (uncover), and a "show all" button (code-blocks.js clipLine).
  function readerLine(v, n, state, extra) {
    const text = v.lines[n - 1], lead = /^[ \t]*/.exec(text)[0], indent = lead.replace(/\t/g, '    ').length, body = text.slice(lead.length)
    const clip = v.expanded.has(n) ? { head: body, hidden: 0, whole: true } : window.PlovaneCodeBlocks.clipLine(body)
    const part = clip.hidden && v.part?.line === n ? v.part : null
    if (part) Object.assign(clip, { head: body.slice(part.from, part.to), hidden: body.length - part.to + part.from })
    const code = clip.hidden ? `${part ? `<span class="cv-before" data-n="${part.from.toLocaleString()}"></span>` : ''}${esc(clip.head)}<button class="cv-more" data-fd="more" data-ln="${n}" title="Show the whole line">… ${clip.hidden.toLocaleString()} more characters · show all</button>`
      : clip.whole && !v.colour(text) ? esc(body) : highlight(body, v.language, state)
    const item = v.heads.get(n), gap = v.gaps.has(n)
    const classes = `${item ? ` cv-def depth-${Math.min(item.depth, 2)}` : ''}${gap ? ' cv-gap' : ''}${clip.hidden ? ' cv-long' : ''}${extra}`
    return `<div class="cv-line${classes}" data-ln="${n}" style="--i:${indent};height:${gap ? ROW_H.def : ROW_H.line}px"><span class="cv-ln">${n}</span><code>${code || ' '}</code></div>`
  }

  // A fold's head row: Setup, About this file, a labelled block, or a def's folded comment.
  function headRow(v, fold) {
    const open = foldOpen(v.path, fold), h = ROW_H[fold.kind] || ROW_H.block
    if (fold.kind === 'doc') {
      return `<div class="cv-row cv-fold doc${open ? ' open' : ''}" data-fold="${fold.start}" style="height:${h}px"><button class="cv-fold-head cv-doc-head" data-fd="fold" data-start="${fold.start}"
        aria-expanded="${open}" style="--i:${fold.indent}" title="${open ? 'Hide' : 'Show'} the full comment (lines ${fold.start}–${fold.end})"><span class="cv-doc-mark" aria-hidden="true">↳</span><span class="cv-doc-text">${esc(fold.title)}</span></button></div>`
    }
    return `<div class="cv-row cv-fold ${fold.kind}${open ? ' open' : ''}" data-fold="${fold.start}" style="height:${h}px">
      <button class="cv-fold-head" data-fd="fold" data-start="${fold.start}" aria-expanded="${open}" style="--i:${fold.indent}"
        title="${open ? 'Fold' : 'Unfold'} lines ${fold.start}–${fold.end}"><span class="cv-chev" aria-hidden="true">›</span><b>${esc(fold.title)}</b><span class="cv-sub">· ${esc(fold.sub)}</span>${fold.detail ? `<span class="cv-detail">${esc(fold.detail)}</span>` : ''}<span class="cv-range">${fold.start}–${fold.end}</span></button></div>`
  }

  function readerHTML(path) {
    const entry = textOf(path), CB = window.PlovaneCodeBlocks
    if (entry.text == null || !CB?.readerRows) return `<div class="fd-loading" tabindex="-1">${entry.error ? esc(entry.error) : 'Loading code…'}</div>`
    const v = prepare(path, entry.text)
    buildRows(v)
    reader.info = { path, lines: v.lines.length, items: v.items, folds: v.folds }
    reader.current = 0
    // The jump list draws only the entries in view too (three.js has 2,000; laying them all out cost 50-100 ms a scroll frame).
    const outline = v.outline, nav = outline.length ? `<nav class="cv-outline" aria-label="Functions in this file"><div class="cv-outline-title">In this file <span>${outline.length}</span></div>
      <div class="cv-jumps" style="height:${outline.length * JUMP_H}px"><div class="cv-jumps-window"></div></div></nav>` : ''
    v.jFrom = v.jTo = -1
    // The code element is as tall and wide as the whole file; only the rows in view are drawn inside it (renderWindow).
    const find = reader.find?.path === path ? reader.find : null
    if (find && find.lines !== v.lines) findAgain(find, v)
    const bar = `<div class="cv-find" role="search"${find ? '' : ' hidden'}><input class="cv-find-input" placeholder="Find in this file" spellcheck="false" aria-label="Find in this file" value="${esc(find?.query || '')}">
      <span class="cv-find-count" aria-live="polite">${find ? findCount(find) : ''}</span><button class="cv-find-btn" data-fd="find-prev" title="Previous (⇧↵)" aria-label="Previous match">↑</button>
      <button class="cv-find-btn" data-fd="find-next" title="Next (↵)" aria-label="Next match">↓</button><button class="cv-find-btn" data-fd="find-close" title="Close (esc)" aria-label="Close find">×</button></div>`
    return `<div class="cv-reader${nav ? '' : ' no-outline'}">${nav}${bar}<div class="cv-scroll" tabindex="0">
      <div class="cv-sticky" aria-live="off"></div><div class="cv-code" style="height:${codeHeight(v)}px;min-width:${codeWidth(v)}"><div class="cv-window"></div></div></div></div>`
  }

  /**
   * Input: root (Element: what is about to be drawn again)
   * Output: function (call it after the drawing; void)
   * Processing: Keep the keyboard where it was in root: in the same text box with its selection, or on the same button; when that is gone, on the file's text. Focus outside root is left alone.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function keepFocus(root) {
    const at = document.activeElement
    if (!root.contains(at)) return () => {}
    const data = [...at.attributes].filter(a => a.name.startsWith('data-')).map(a => `[${a.name}="${CSS.escape(a.value)}"]`).join('')
    const same = data || (at.classList.length ? `.${CSS.escape(at.classList[0])}` : ''), from = at.selectionStart, to = at.selectionEnd
    return () => {
      const now = same && root.querySelector(same)
      if (!now) return focusText()
      now.focus({ preventScroll: true })
      if (from != null) now.setSelectionRange(from, to)
    }
  }
  /**
   * Input: none
   * Output: {path (string), texts (string[]), nodes (Element[])} | null
   * Processing: The names and steps of the open file in "Plain English", in order; a step carries its function's name, so equal steps of two functions are told apart.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function stepTexts() {
    const body = panel.el?.querySelector('.cp-body.steps'), nodes = body ? [...body.querySelectorAll('.fd-fn > header b, .fd-text')] : []
    return nodes.length ? { path: body.dataset.path, nodes, texts: nodes.map(n => `${n.closest('.fd-fn').querySelector('header b').textContent}\n${n.textContent}`) } : null
  }
  /**
   * Input: none
   * Output: function (call it after the drawing; void)
   * Processing: Keep the text selected in the file's lines, or in its steps in plain English, through a drawing. When the file changed, only if the selected lines or steps did not; and only when both ends are drawn again.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function keepSelection() {
    const sel = window.getSelection(), was = reader.view, win = panel.el?.querySelector('.cv-window'), steps = stepTexts()
    const place = (node, offset) => {
      const el = node?.closest ? node : node?.parentElement
      if (!el || !panel.el?.contains(el)) return null
      const row = win?.contains(node) && el.closest('.cv-line'), part = !row && steps && (el.closest('.fd-step')?.querySelector('.fd-text') || el.closest('.fd-fn > header')?.querySelector('b'))
      if (!row && !part) return null
      const text = part || row.querySelector('code'), before = document.createRange()
      before.selectNodeContents(text)
      if (!part || text.contains(node)) before.setEnd(node, offset)
      else before.collapse(!(text.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING)) // on its number, or right of it
      return { line: part ? steps.nodes.indexOf(part) + 1 : +row.dataset.ln, at: before.toString().length, step: !!part }
    }
    const ends = sel.isCollapsed ? [] : [place(sel.anchorNode, sel.anchorOffset), place(sel.focusNode, sel.focusOffset)]
    if (!ends[0] || !ends[1] || ends[0].step !== ends[1].step) return () => {}
    return () => {
      const step = ends[0].step, before = step ? steps : was && { path: was.path, texts: was.lines }
      const after = step ? stepTexts() : reader.view && { path: panel.path, texts: reader.view.lines }, lines = ends.map(end => end.line)
      const by = before && after && before.path === after.path ? movedLines(before.texts, after.texts)(Math.min(...lines), Math.max(...lines)) : null
      if (by == null) return
      const points = ends.map(({ line, at }) => {
        const text = step ? after.nodes[line + by - 1] : panel.el.querySelector(`.cv-window .cv-line[data-ln="${line + by}"] > code`)
        if (!text) return null
        const walker = document.createTreeWalker(text, NodeFilter.SHOW_TEXT)
        for (let n = walker.nextNode(), left = at; n; left -= n.data.length, n = walker.nextNode()) if (left <= n.data.length) return [n, left]
        return null
      })
      if (points[0] && points[1]) sel.setBaseAndExtent(...points[0], ...points[1])
    }
  }
  /**
   * Input: none
   * Output: void
   * Processing: Put the keyboard on the file's text, so the arrow and page keys scroll it; while the file loads, on the line that says so.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function focusText() { panel.el?.querySelector('.cv-scroll, .fd-loading')?.focus({ preventScroll: true }) }

  // Draw the rows around the view. Cheap when the view is still inside what is drawn (most scroll frames).
  function renderWindow(force) {
    const v = reader.view, scroller = panel.el?.querySelector('.cv-scroll'), code = scroller?.querySelector('.cv-code')
    if (!v?.rows || !code || v.path !== panel.path) return
    const CB = window.PlovaneCodeBlocks, rows = v.rows
    const y = scroller.scrollTop - code.offsetTop - TOP_PAD, h = scroller.clientHeight
    const seen = CB.windowRange(rows, y, h, 0)
    if (!force && seen.from >= v.from && seen.to <= v.to) return
    const { from, to } = CB.windowRange(rows, y, h, OVERSCAN)
    let html = '', state = null, last = -1
    for (let r = from; r < to; r++) {
      const n = rows.line[r], fold = rows.head[r]
      if (fold) { html += headRow(v, v.folds[fold - 1]); continue }
      if (n !== last + 1 || !state) state = CB.lineStates(v.states, v.lines, v.language, n - 1, v.colour) // after a closed fold
      const t = reader.target, extra = (n === reader.flash ? ' cv-flash' : '') + (reader.find?.path === v.path && reader.find.line === n ? ' cv-hit' : '')
        + (t?.path === v.path && t.start <= n && n <= t.end ? ` cv-target${n === t.start ? ' first' : n === t.end ? ' last' : ''}` : '')
      const text = v.lines[n - 1]
      html += readerLine(v, n, v.colour(text) && !v.expanded.has(n) ? state : { block: false, triple: null }, extra)
      last = n
    }
    reader.flash = 0
    const win = code.querySelector('.cv-window')
    win.style.transform = `translateY(${TOP_PAD + rows.top[from]}px)`
    const refocus = keepFocus(win), reselect = keepSelection()
    win.innerHTML = html
    v.from = from; v.to = to
    markMatches(win)
    refocus()
    reselect()
  }

  // Draw the jump-list entries around the list's view, the current one marked.
  function renderJumps(force) {
    const v = reader.view, nav = panel.el?.querySelector('.cv-outline'), list = nav?.querySelector('.cv-jumps')
    if (!v || !list || v.path !== panel.path) return
    const top = nav.scrollTop - list.offsetTop, h = nav.clientHeight
    const seenFrom = Math.max(0, Math.floor(top / JUMP_H)), seenTo = Math.min(v.outline.length, Math.ceil((top + h) / JUMP_H))
    if (!force && seenFrom >= v.jFrom && seenTo <= v.jTo) return
    const from = Math.max(0, seenFrom - 30), to = Math.min(v.outline.length, seenTo + 30)
    const win = list.firstElementChild, refocus = keepFocus(win)
    win.style.transform = `translateY(${from * JUMP_H}px)`
    win.innerHTML = v.outline.slice(from, to).map(item => `<button class="cv-jump${item.start === reader.current ? ' current' : ''}" data-fd="jump" data-line="${item.start}" style="--d:${item.depth}" title="${KIND_WORD[item.kind] || 'function'} ${esc(item.parent ? `${item.parent}.${item.name}` : item.name)} · lines ${item.start}–${item.end}">
        ${kindIcon(item)}<span class="cv-name">${esc(item.name)}</span><small>${item.start}</small></button>`).join('')
    v.jFrom = from; v.jTo = to
    refocus()
  }

  // The function or class around a line, outermost first.
  function around(line) {
    return (reader.info?.items || []).filter(item => item.start <= line && line <= item.end).sort((a, b) => a.depth - b.depth)
  }

  // The line at the top of the view, just under the sticky header (a folded comment counts as the def it describes).
  function topLine() {
    const v = reader.view, scroller = panel.el?.querySelector('.cv-scroll'), code = scroller?.querySelector('.cv-code'), sticky = scroller?.querySelector('.cv-sticky')
    if (!v?.rows?.length || !code) return 0
    // 8 px under the header: jump() puts its line's top 4 px under it, so the probe lands on that line, not the one above
    const y = scroller.scrollTop - code.offsetTop - TOP_PAD + sticky.offsetHeight + 8
    if (y >= v.rows.top[v.rows.length]) return 0
    const r = window.PlovaneCodeBlocks.rowAt(v.rows, y), fold = v.rows.head[r] && v.folds[v.rows.head[r] - 1]
    return fold?.kind === 'doc' ? fold.def || fold.start : v.rows.line[r]
  }

  // Sticky header: name what the top line of the view belongs to, and mark it in the jump list.
  function updateSticky() {
    const root = panel.el, scroller = root?.querySelector('.cv-scroll'), sticky = root?.querySelector('.cv-sticky')
    if (!scroller || !sticky || !reader.info || !panel.path) return
    const line = topLine()
    const chain = line ? around(line) : [], inner = chain[chain.length - 1]
    const fold = reader.info.folds.filter(f => f.start <= line && line <= f.end).pop() // innermost
    let text
    if (inner) {
      text = `${kindIcon(inner)} <span class="cv-where"><b>${chain.map(item => esc(item.name)).join(' <span class="cv-sep">›</span> ')}</b>${fold && fold.kind === 'block' ? ` <span class="cv-sep">›</span> <span class="cv-block-name">${esc(fold.title)}</span>` : ''}</span> <span class="cv-range">lines ${inner.start}–${inner.end}</span>`
    } else text = `<span class="cv-file">${esc(panel.path.split('/').pop())}</span> <span class="cv-range">${line && fold?.kind === 'imports' ? 'Setup' : line && fold?.kind === 'about' ? 'About this file' : `${reader.info.lines} ${reader.info.lines === 1 ? 'line' : 'lines'}`}</span>`
    if (sticky.innerHTML !== text) sticky.innerHTML = text
    sticky.classList.toggle('scrolled', scroller.scrollTop > 4)
    const current = inner ? chain.filter(item => item.depth <= 2).pop() : null, at = current ? current.start : 0
    if (at !== reader.current) {
      reader.current = at
      const nav = root.querySelector('.cv-outline'), list = nav?.querySelector('.cv-jumps'), index = at ? reader.view.outline.findIndex(item => item.start === at) : -1
      if (nav && list) {
        if (index >= 0) { // keep the current entry in the list's view
          const y = list.offsetTop + index * JUMP_H
          if (y < nav.scrollTop) nav.scrollTop = y - 8
          else if (y + JUMP_H > nav.scrollTop + nav.clientHeight) nav.scrollTop = y + JUMP_H - nav.clientHeight + 8
        }
        root.querySelector('.cv-jump.current')?.classList.remove('current')
        root.querySelector(`.cv-jump[data-line="${at}"]`)?.classList.add('current')
        renderJumps(false)
      }
    }
  }

  function bindReader() {
    const scroller = panel.el.querySelector('.cv-scroll')
    if (!scroller) return
    const fit = () => scroller.style.setProperty('--cv-vw', `${scroller.clientWidth}px`) // fold rows span the view, not the widest line
    fit()
    renderWindow(true)
    const nav = panel.el.querySelector('.cv-outline')
    if (nav) { renderJumps(true); nav.addEventListener('scroll', () => renderJumps(false), { passive: true }) }
    scroller.addEventListener('scroll', () => {
      renderWindow(false) // before the frame paints, so a fast scroll doesn't flash empty
      cancelAnimationFrame(reader.frame); reader.frame = requestAnimationFrame(updateSticky)
    }, { passive: true })
    reader.resize?.disconnect()
    reader.resize = new ResizeObserver(() => { fit(); renderWindow(true); renderJumps(true) })
    reader.resize.observe(scroller)
    if (panel.jump) { // opened at a function (a card's "Read code", a double-click): mark its lines, flash its first
      const line = panel.jump, item = reader.view.items.filter(i => i.start === line).pop()
      panel.jump = 0
      reader.target = { path: panel.path, start: line, end: item ? item.end : line }
      jump(line, true)
    }
    updateSticky()
    bindFind()
    warmStates(reader.view)
  }

  // Carry the colour state through the rest of the file in idle time, a few thousand lines at a go, so a jump
  // or a drag to the end of a 60,000-line file draws without scanning everything above it first.
  function warmStates(v) {
    const CB = window.PlovaneCodeBlocks, idle = window.requestIdleCallback || (fn => setTimeout(() => fn({ timeRemaining: () => 8 }), 50))
    const step = deadline => {
      if (reader.view !== v || v.states.done >= v.lines.length) return
      do CB.lineStates(v.states, v.lines, v.language, Math.min(v.lines.length, v.states.done + 2000), v.colour)
      while (deadline.timeRemaining() > 4 && v.states.done < v.lines.length)
      idle(step)
    }
    if (v && v.states.done < v.lines.length) idle(step)
  }

  function toggleFold(start, open) {
    const v = reader.view, fold = v?.folds.find(f => f.start === +start)
    if (!fold) return
    open = open ?? !foldOpen(v.path, fold)
    if (!reader.folds.has(panel.path)) reader.folds.set(panel.path, new Map())
    reader.folds.get(panel.path).set(+start, open)
    relayout()
  }
  // Rows changed (a fold, a whole long line): new heights, then redraw what is in view. Rows above don't move.
  function relayout() {
    const v = reader.view, code = panel.el?.querySelector('.cv-code')
    if (!v || !code) return
    buildRows(v)
    code.style.height = `${codeHeight(v)}px`
    code.style.minWidth = codeWidth(v)
    renderWindow(true)
    updateSticky()
  }

  function showWholeLine(number) {
    const v = reader.view
    if (!v) return
    expand(v, number)
    relayout()
  }

  // Scroll a line to just under the sticky header, unfolding whatever hides it.
  function jump(line, flash = true) {
    const v = reader.view, scroller = panel.el?.querySelector('.cv-scroll'), code = scroller?.querySelector('.cv-code')
    if (!v?.rows || !code) return
    const CB = window.PlovaneCodeBlocks
    const hidden = v.folds.filter(f => f.start < line && line <= f.end && !foldOpen(v.path, f))
    if (hidden.length) {
      if (!reader.folds.has(v.path)) reader.folds.set(v.path, new Map())
      hidden.forEach(f => reader.folds.get(v.path).set(f.start, true))
      buildRows(v)
      code.style.height = `${codeHeight(v)}px`
    }
    const rows = v.rows
    let target = CB.rowOfLine(rows, line)
    if (target < 0) { // the first line of a closed fold: its head
      let lo = 0, hi = rows.length
      while (lo < hi) { const mid = (lo + hi) >> 1; if (rows.line[mid] < line) lo = mid + 1; else hi = mid }
      if (lo >= rows.length || rows.line[lo] !== line) return
      target = lo
    } else if (target > 0 && rows.head[target - 1] && v.folds[rows.head[target - 1] - 1].start === line) target-- // a fold that starts here: its head
    const doc = v.folds.findIndex(f => f.kind === 'doc' && f.def === line) // keep a def's one-line summary in view above it
    if (doc >= 0) { const r = rows.head.indexOf(doc + 1, Math.max(0, target - 40)); if (r >= 0 && r <= target) target = r }
    const sticky = scroller.querySelector('.cv-sticky')
    scroller.scrollTop = code.offsetTop + TOP_PAD + rows.top[target] - (sticky?.offsetHeight || 0) - 4
    if (flash) reader.flash = line
    renderWindow(true)
    updateSticky()
  }

  // -- Find in file (⌘F / Ctrl+F in the reader) ------------------------------------------------------
  // The page holds only the rows in view, so the browser's own find can't see the rest; this searches the text.
  const MAX_HITS = 5000
  const findCount = f => !f.query ? '' : f.hits.length ? `${f.index + 1} of ${f.hits.length.toLocaleString()}${f.hits.length >= MAX_HITS ? '+' : ''}` : 'No match'

  /**
   * Input: text (string)
   * Output: string (as long as the text)
   * Processing: Lower case for the find, letter by letter where the whole text would grow (İ becomes two), so a place found in it is the same place in the text.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function lowerCase(text) {
    const low = text.toLowerCase()
    return low.length === text.length ? low : Array.from(text, c => { const l = c.toLowerCase(); return l.length === c.length ? l : c }).join('')
  }

  /**
   * Input: lines (string[]), query (string)
   * Output: {hits (number[]: the line numbers, 1-based, holding the text, at most MAX_HITS), places (number[]: for each, where in the line's text after its indentation, or -1)}
   * Processing: Find the text, case ignored. A line that is short enough to be read at a glance is one hit; in a very long one each match is, with its place.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function findLines(lines, query) {
    const q = lowerCase(query), hits = [], places = [], long = window.PlovaneCodeBlocks.LONG_LINE * 1.25
    for (let i = 0; q && i < lines.length && hits.length < MAX_HITS; i++) {
      const text = lowerCase(lines[i])
      let at = text.indexOf(q)
      if (at < 0) continue
      if (text.length <= long) { hits.push(i + 1); places.push(-1); continue }
      for (const lead = /^[ \t]*/.exec(text)[0].length; at >= 0 && hits.length < MAX_HITS; at = text.indexOf(q, at + q.length)) { hits.push(i + 1); places.push(Math.max(0, at - lead)) }
    }
    return { hits, places }
  }
  /**
   * Input: f (object: reader.find), v (object: reader.view, of the file's text now)
   * Output: void
   * Processing: The file changed while Find is open: look again, and stay on the match nearest to the one shown, without moving the view. A match in the hidden part of a very long line is uncovered.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function findAgain(f, v) {
    f.lines = v.lines
    Object.assign(f, findLines(v.lines, f.query))
    const off = i => Math.abs(f.hits[i] - f.line) * 1e9 + Math.abs(f.places[i] - f.at)
    f.index = f.hits.reduce((best, _, i) => off(i) < off(best) ? i : best, 0)
    f.line = f.hits[f.index] || 0
    f.at = f.places[f.index] ?? -1
    if (f.line) uncover(v, f.line, f.query, f.at)
  }
  // Wrap each match of the find text in the drawn lines in <mark> (the current line's stronger); a match may span
  // several colour spans, so the text nodes are split where it starts and ends. The match Find is at is .cv-now; in a
  // very long line the others are only marked (.cv-other).
  function markMatches(win) {
    const f = reader.find, q = f?.path === panel.path ? lowerCase(f.query) : ''
    if (!q || !f.hits.length) return
    for (const code of win.querySelectorAll('.cv-line > code')) {
      const text = lowerCase(code.textContent)
      if (!text.includes(q)) continue
      const spans = []
      for (let i = text.indexOf(q); i >= 0; i = text.indexOf(q, i + q.length)) spans.push([i, i + q.length])
      const line = +code.parentElement.dataset.ln, part = reader.view.part, here = line !== f.line ? -1 : f.at < 0 ? spans[0][0] : f.at - (part?.line === line && !reader.view.expanded.has(line) ? part.from : 0)
      const walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT), nodes = []
      for (let n = walker.nextNode(); n; n = walker.nextNode()) if (!n.parentElement.closest('.cv-more')) nodes.push(n)
      let at = 0
      for (const node of nodes) {
        const a = at, b = at + node.data.length
        at = b
        const parts = spans.filter(([s, e]) => s < b && e > a)
        if (!parts.length) continue
        const frag = document.createDocumentFragment()
        let k = 0
        for (const [s, e] of parts) {
          const from = Math.max(s, a) - a, to = Math.min(e, b) - a
          if (from > k) frag.append(node.data.slice(k, from))
          const mark = document.createElement('mark')
          mark.className = `cv-match${s === here ? ' cv-now' : line === f.line && f.at >= 0 ? ' cv-other' : ''}`; mark.textContent = node.data.slice(from, to)
          frag.append(mark); k = to
        }
        if (k < node.data.length) frag.append(node.data.slice(k))
        node.replaceWith(frag)
      }
    }
  }
  // Scroll sideways so the match Find is at is in view (a long line's match can sit past the right edge).
  function showMatch() {
    const scroller = panel.el?.querySelector('.cv-scroll'), mark = scroller?.querySelector('.cv-hit .cv-now')
    if (!mark) return
    const box = scroller.getBoundingClientRect(), r = mark.getBoundingClientRect(), gutter = scroller.querySelector('.cv-hit .cv-ln')?.offsetWidth || 0
    if (r.right > box.right - 24) scroller.scrollLeft += r.right - box.right + box.width / 3
    else if (r.left < box.left + gutter) scroller.scrollLeft -= box.left + gutter - r.left + 24
  }
  function openFind() {
    const bar = panel.el?.querySelector('.cv-find'), input = bar?.querySelector('input')
    if (!bar || !reader.view) return
    if (reader.find?.path !== panel.path) reader.find = { path: panel.path, lines: reader.view.lines, query: '', hits: [], places: [], index: 0, line: 0, at: -1 }
    bar.hidden = false
    input.focus(); input.select()
  }
  function closeFind() {
    reader.find = null
    const bar = panel.el?.querySelector('.cv-find')
    if (bar) bar.hidden = true
    panel.el?.querySelector('.cv-scroll')?.focus({ preventScroll: true })
    renderWindow(true)
  }
  // Go to match i (wrapping); the line goes under the sticky header with its row marked. A match in the hidden part of a very long line is uncovered first.
  function showHit(i) {
    const f = reader.find
    if (!f) return
    if (f.hits.length) {
      f.index = (i + f.hits.length) % f.hits.length
      f.line = f.hits[f.index]
      f.at = f.places[f.index]
      const v = reader.view, was = v.cols
      uncover(v, f.line, f.query, f.at)
      if (v.cols !== was) relayout()
      jump(f.line, false)
      showMatch()
    } else f.line = 0
    const count = panel.el?.querySelector('.cv-find-count')
    if (count) count.textContent = findCount(f)
    if (!f.hits.length) renderWindow(true)
  }
  function bindFind() {
    const input = panel.el.querySelector('.cv-find-input')
    if (!input) return
    input.addEventListener('input', () => {
      const f = reader.find, v = reader.view
      if (!f || !v) return
      f.query = input.value
      Object.assign(f, findLines(v.lines, f.query))
      const from = topLine() || 1, next = f.hits.findIndex(n => n >= from) // the first match from where you are reading
      showHit(next < 0 ? 0 : next)
    })
    input.addEventListener('keydown', e => {
      e.stopPropagation() // Escape here closes the find bar, not the panel
      if (e.key === 'Enter') { e.preventDefault(); showHit((reader.find?.index ?? 0) + (e.shiftKey ? -1 : 1)) }
      else if (e.key === 'Escape') { e.preventDefault(); closeFind() }
      else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'f') { e.preventDefault(); input.select() }
    })
  }

  // -- Code panel (#64 view, #65 edit) -----------------------------------------------------
  const panel = { path: null, tab: 'code', el: null, editing: false, draft: null, base: null, notice: '', jump: 0 }
  const dirty = () => panel.editing && panel.draft != null && panel.draft !== texts.get(panel.path)?.text

  // Ask before throwing away unsaved edits.
  const canLeave = () => !dirty() || window.confirm(`Discard your unsaved changes to ${panel.path}?`)

  // Opens a file to read (the reader above); "Edit" hands it to the editor tabs. opts.line jumps to a line.
  function open(path, tab, opts = {}) {
    if (panel.path !== path && !canLeave()) return
    if (panel.path !== path) Object.assign(panel, { editing: false, draft: null, notice: '', block: '' })
    panel.path = path
    if (tab) panel.tab = tab
    panel.jump = Number(opts.line) || 0
    if (panel.jump || reader.target?.path !== path) reader.target = null
    if (!panel.el) {
      panel.el = document.createElement('aside')
      panel.el.className = 'code-panel'
      panel.el.setAttribute('aria-label', 'Code panel')
      $('.canvas-area').append(panel.el)
      panel.el.addEventListener('click', onClick)
      setInterval(() => wb.once('look at the file being read', follow), 4000)
      panel.el.addEventListener('wheel', e => e.stopPropagation())
    }
    if (!panel.editing && !(texts.get(path)?.loading)) texts.delete(path) // show the file as it is now
    showPanel()
  }

  // Input: none
  // Output: Promise<void>
  // Processing: Keep the reader on its file: read it again when its text changed, follow it to its new name (a rename changes a block's path, never its id), and close when it was deleted.
  // Changed by: Claude Code
  // Date: 2026-12-26
  async function follow() {
    const path = panel.path
    if (!path || !panel.el || panel.el.hidden || panel.editing || document.hidden) return
    let now
    try {
      const data = await wb.request(`code/text?path=${encodeURIComponent(path)}`)
      now = data.result || data
    } catch (err) {
      if (err.code !== 'NOT_FOUND' || panel.path !== path || panel.editing) return
      const moved = wb.blocks()[panel.block]?.path
      if (moved && moved !== path) return open(moved, panel.tab)
      close()
      wb.toast(`${path} no longer exists, so the reader was closed.`)
      return
    }
    const entry = texts.get(path)
    if (panel.path !== path || panel.editing || panel.el.hidden || !entry || entry.loading || entry.text == null || now.version === entry.version) return
    Object.assign(entry, { text: now.content ?? '', version: now.version, error: null, at: Date.now() })
    showPanel()
  }
  let following = 0
  document.addEventListener('plovane:event', ({ detail }) => { if (['change', 'external'].includes(detail.kind)) { clearTimeout(following); following = setTimeout(follow, 900) } })

  function showPanel() {
    if (!panel.el || !panel.path) return
    const path = panel.path, block = blocks().find(b => b.kind === 'file' && b.path === path), has = functionsOf(path).length
    if (block) panel.block = block.id
    const entry = texts.get(path), loaded = entry?.text != null
    const scroller = panel.el.querySelector('.cv-scroll') || panel.el.querySelector('.cp-body'), scroll = scroller?.scrollTop || 0, across = scroller?.scrollLeft || 0
    const status = panel.editing ? (dirty() ? '<span class="cp-dirty" title="Unsaved changes">●</span> Unsaved changes' : 'Editing') : LABELS[languageOf(path)]
    const tools = panel.editing
      ? `<button class="fd-btn" data-fd="revert">Revert</button><button class="fd-btn primary" data-fd="save" ${dirty() ? '' : 'disabled'}>Save <kbd>⌘S</kbd></button>`
      : `${loaded && !entry.error ? '<button class="fd-btn" data-fd="edit">Edit</button>' : ''}
         <button class="fd-btn" data-fd="blocks" data-path="${esc(path)}">${has ? 'Refresh blocks' : 'Turn into blocks'}</button>
         ${block ? `<button class="fd-btn" data-fd="show" data-path="${esc(path)}">Show on board</button>` : ''}`
    panel.el.hidden = false
    panel.el.classList.toggle('editing', panel.editing)
    panel.el.classList.toggle('reading', !panel.editing && panel.tab === 'code')
    document.body.classList.toggle('cv-reading', !panel.editing && panel.tab === 'code')
    const refocus = keepFocus(panel.el), reselect = keepSelection()
    panel.el.innerHTML = `<header class="cp-head">${badgeHTML(path)}<div class="fd-title"><b>${esc(block?.name || path.split('/').pop())}</b>
        <span class="fd-muted">${esc(path)} · ${status}</span></div><button class="cp-close" data-fd="close" aria-label="Close code panel">×</button></header>
      <nav class="cp-tools">${panel.editing ? '<span class="cp-hint">Saving updates the file on disk. Undo reverts it.</span>' : `<div class="cp-tabs" role="tablist">
        <button role="tab" class="${panel.tab === 'code' ? 'active' : ''}" data-fd="tab" data-tab="code">Code</button>
        <button role="tab" class="${panel.tab === 'steps' ? 'active' : ''}" data-fd="tab" data-tab="steps">Plain English</button></div>`}
        <span class="cp-spacer"></span>${tools}</nav>
      ${panel.notice ? `<div class="cp-notice" role="alert"><span>${esc(panel.notice)}</span><button class="fd-btn" data-fd="reload">Reload from disk</button></div>` : ''}
      <div class="cp-body ${panel.editing ? 'edit' : panel.tab}" data-path="${esc(path)}">${panel.editing ? editorHTML() : panel.tab === 'code' ? readerHTML(path) : stepsHTML(path)}</div>`
    const again = panel.el.querySelector('.cv-scroll') || panel.el.querySelector('.cp-body')
    if (again && !panel.jump) { again.scrollTop = scroll; again.scrollLeft = across }
    if (panel.editing) return bindEditor() // it takes the keyboard itself
    if (panel.tab === 'code') bindReader()
    refocus()
    reselect()
  }

  // -- Editor: a transparent textarea over the coloured code, both sized to the text ----------
  function editorHTML() {
    return `<div class="cp-editor"><div class="cp-gutter" aria-hidden="true"></div><div class="cp-edit-wrap">
      <pre class="cp-hl" aria-hidden="true"></pre><textarea class="cp-input" spellcheck="false" autocapitalize="off"
      autocomplete="off" autocorrect="off" wrap="off" aria-label="Edit ${esc(panel.path)}"></textarea></div></div>`
  }
  function paint(input) {
    const text = input.value, lines = text.split('\n'), highlighter = panel.el.querySelector('.cp-hl'), gutter = panel.el.querySelector('.cp-gutter')
    if (text.length > MAX_HIGHLIGHT_CHARS || lines.length > MAX_HIGHLIGHT_LINES) highlighter.textContent = text
    else { const language = window.PlovaneCodeBlocks?.colourOf(panel.path) || 'text', state = { block: false }; highlighter.innerHTML = lines.map(line => highlight(line, language, state)).join('\n') + '\n' }
    if (gutter.childElementCount !== lines.length) gutter.innerHTML = lines.map((_, i) => `<span>${i + 1}</span>`).join('')
    input.style.height = '0px'
    input.style.height = input.scrollHeight + 'px'
    input.style.width = Math.max(input.parentElement.clientWidth, input.scrollWidth) + 'px'
  }
  function bindEditor() {
    const input = panel.el.querySelector('.cp-input')
    input.value = panel.draft
    paint(input)
    input.focus({ preventScroll: true })
    input.addEventListener('input', () => {
      const was = dirty()
      panel.draft = input.value
      schedulePaint(input)
      if (was !== dirty()) refreshStatus()
    })
    input.addEventListener('keydown', e => {
      if (e.key === 'Tab' && !e.metaKey && !e.ctrlKey) {
        e.preventDefault()
        window.PlovaneEditing.tabKey(input, window.PlovaneEditing.indentUnit(panel.path, input.value), e.shiftKey)
      }
    })
  }
  let paintFrame = 0
  function schedulePaint(input) {
    cancelAnimationFrame(paintFrame)
    paintFrame = requestAnimationFrame(() => { if (input.isConnected) paint(input) })
  }
  // Update the header and buttons without rebuilding the editor (which would lose the cursor).
  function refreshStatus() {
    const title = panel.el.querySelector('.fd-title .fd-muted'), save = panel.el.querySelector('[data-fd=save]')
    if (title) title.innerHTML = `${esc(panel.path)} · ${dirty() ? '<span class="cp-dirty" title="Unsaved changes">●</span> Unsaved changes' : 'Editing'}`
    if (save) save.disabled = !dirty()
  }

  function startEdit() {
    const entry = texts.get(panel.path)
    if (entry?.text == null) return
    if (!window.PlovaneEditing.isText(entry.text)) { wb.toast(window.PlovaneEditing.NOT_TEXT, true); return }
    Object.assign(panel, { editing: true, draft: entry.text, base: entry.version, notice: '', tab: 'code' })
    showPanel()
  }
  async function save() {
    if (!dirty()) return
    const path = panel.path, content = panel.draft, button = panel.el.querySelector('[data-fd=save]')
    if (button) button.disabled = true
    try {
      const data = await wb.request('op', { method: 'POST', body: JSON.stringify({ op: 'file.save', args: { path, content, base: panel.base } }) })
      const result = data.result || data
      texts.set(path, { text: content, version: result.version, error: null, at: Date.now() })
      Object.assign(panel, { editing: false, draft: null, notice: '' })
      wb.toast(result.blocks_refreshed ? `Saved ${path} and updated its blocks` : `Saved ${path}`)
      await wb.refresh()
      showPanel()
    } catch (err) {
      panel.notice = /changed on disk/.test(err.message) ? 'This file changed on disk since you opened it, so it was not saved. Copy your edits, then reload.' : err.message
      showPanel()
    }
  }
  function reload() {
    if (!window.confirm('Reload the file from disk? Your unsaved edits will be lost.')) return
    texts.delete(panel.path)
    Object.assign(panel, { editing: false, draft: null, notice: '' })
    showPanel()
  }

  function close() {
    if (!canLeave()) return
    if (panel.el) panel.el.hidden = true
    document.body.classList.remove('cv-reading')
    Object.assign(panel, { path: null, editing: false, draft: null, notice: '' })
  }

  // Frame a file so its blocks fill most of the view. What lies over the board there goes: the API diagram, and in a
  // narrow window the reader itself.
  function show(path) {
    window.PlovaneOpen?.apis?.(false)
    const reading = panel.el?.getBoundingClientRect(), board = $('#canvas-viewport')?.getBoundingClientRect()
    if (reading && board && reading.width > board.width * .7) { close(); if (panel.path) return }
    // The nested-zoom whiteboard flies down to the file itself, through its folders.
    const target = blocks().find(b => b.kind === 'file' && b.path === path)
    if (wb.flyTo) { if (target) wb.flyTo(target.id); return }
    const node = document.querySelector(`#blocks [data-block="${CSS.escape(blocks().find(b => b.kind === 'file' && b.path === path)?.id || '')}"]`)
    const vp = $('#canvas-viewport')
    if (!vp) return
    if (node) { // the file is on screen (maybe inside a folder): frame what is drawn
      const r = node.getBoundingClientRect(), v = vp.getBoundingClientRect(), { scale, x, y } = wb.view
      const s = scale * (0.85 * v.width) / r.width
      wb.setView(v.width / 2 - (r.left + r.width / 2 - v.left - x) * s / scale, v.height * 0.12 - (r.top - v.top - y) * s / scale, s)
      return
    }
    const block = blocks().find(b => b.kind === 'file' && b.path === path)
    if (!block) return
    const p = wb.position(block), w = p.w || block.w || 160, scale = (0.85 * vp.clientWidth) / w
    wb.setView(vp.clientWidth / 2 - ((p.x || 0) + w / 2) * scale, vp.clientHeight * 0.12 - (p.y || 0) * scale, scale)
  }

  async function onClick(e) {
    const button = e.target.closest('[data-fd]')
    if (!button) return
    e.stopPropagation()
    const action = button.dataset.fd, path = button.dataset.path
    if (action === 'close') close()
    else if (action === 'tab') { panel.tab = button.dataset.tab; showPanel() }
    else if (action === 'panel') open(path)
    else if (action === 'show') show(path)
    else if (action === 'edit') {
      if (window.PlovaneWorkbench) { // edit in the editor tabs, at the line you were reading
        const line = topLine(), at = around(line).pop()?.start || (line > 1 ? line : 0) // the function you were reading, else the line at the top
        const p = panel.path; close(); window.PlovaneWorkbench.open(p, at || line || 1)
      } else startEdit()
    }
    else if (action === 'fold') toggleFold(button.dataset.start)
    else if (action === 'jump') jump(+button.dataset.line)
    else if (action === 'more') showWholeLine(+button.dataset.ln)
    else if (action === 'find-next' || action === 'find-prev') showHit((reader.find?.index ?? 0) + (action === 'find-next' ? 1 : -1))
    else if (action === 'find-close') closeFind()
    else if (action === 'save') save()
    else if (action === 'revert') { if (canLeave()) { Object.assign(panel, { editing: false, draft: null, notice: '' }); showPanel() } }
    else if (action === 'reload') reload()
    else if (action === 'blocks') {
      button.disabled = true
      try {
        await wb.runCommand(`/blocks ${wb.quoteArg(path)}`)
        if (panel.path === path) { panel.tab = 'steps'; showPanel() }
      } finally { button.disabled = false }
    }
  }
  // Anything marked data-code-read="path" opens the reader (data-code-line="12" jumps there): the "Read code"
  // button open-view.js puts on a clicked file or function card, and any other link to a file's code.
  document.addEventListener('click', e => {
    const el = e.target.closest('[data-code-read]')
    if (!el) return
    e.preventDefault(); e.stopPropagation()
    open(el.dataset.codeRead, 'code', { line: el.dataset.codeLine })
  }, true)
  document.addEventListener('keydown', e => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's' && panel.editing) { e.preventDefault(); save() }
    else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'f' && !e.shiftKey && panel.path && panel.el && !panel.el.hidden && !panel.editing && panel.tab === 'code' && reader.view?.rows) { e.preventDefault(); openFind() }
  })
  // Capture phase: the reader's find bar, the zoomed-in editor and the .plc box keep their keys from the page, and the browser would print.
  document.addEventListener('keydown', e => {
    if (!(e.metaKey || e.ctrlKey) || e.shiftKey || e.key.toLowerCase() !== 'p') return
    e.preventDefault()
    if (!covered() && !$('.studio-sheet')?.getClientRects().length) { window.PlovaneLibrary?.close(); quickOpen() }
  }, true)
  // Esc closes the reader through whiteboard.js escapeKey, which knows what is on top. Esc in the find bar closes the find
  // bar (its own listener); typing elsewhere (the Atlas prompt) keeps its Esc.
  window.addEventListener('beforeunload', e => { if (dirty()) { e.preventDefault(); e.returnValue = '' } })

  // -- Quick open (#66) ------------------------------------------------------------------------
  // message says why there is no list yet: it is loading, or could not be loaded. back is where the keyboard was before (makeRoom).
  const quick = { el: null, files: [], index: 0, shown: [], message: '', back: null }
  /**
   * Input: none
   * Output: boolean
   * Processing: Whether a dialog, Agent memory or All whiteboards is open, which would hide quick open and the library.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  const covered = () => [...document.querySelectorAll('dialog[open], #memory-board.shown, #mission-control')].some(n => n.getClientRects().length)
  /**
   * Input: none
   * Output: object | null (its focus() gives the keyboard back)
   * Processing: Make room for quick open or the library, which call it once they are shown: leave full screen, which would hide them, and close an open menu. Returns where the keyboard was, for when they close; for an item of a menu that is the menu's button, as the item is gone, and in the reader the same place, also when its file changed and it was drawn again.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function makeRoom() {
    const at = document.activeElement, again = panel.el?.contains(at) && keepFocus(panel.el)
    if (document.body.classList.contains('relax')) wb.closeTop()
    wb.closeMenus()
    if (again) return { focus: how => { if (at.isConnected) at.focus(how); else again() } }
    return at?.closest('.menu-pop')?.closest('.menu-wrap').querySelector('.menu-trigger') || at
  }
  // Score a path against typed text: every character must appear in order; tighter, later matches win.
  function score(path, text) {
    if (!text) return 1
    const lower = path.toLowerCase(), name = lower.slice(lower.lastIndexOf('/') + 1)
    let at = -1, gaps = 0
    for (const ch of text.toLowerCase()) { const next = lower.indexOf(ch, at + 1); if (next < 0) return 0; gaps += next - at - 1; at = next }
    return 1000 - gaps + (name.includes(text.toLowerCase()) ? 500 : 0) - path.length / 10
  }
  /**
   * Input: none
   * Output: Promise<void>
   * Processing: Show the quick open box, empty, and load the list of files. What is typed meanwhile is looked up when the list comes. A press in the box leaves the keyboard in it.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  async function quickOpen() {
    if (!quick.el) {
      quick.el = document.createElement('div')
      quick.el.hidden = true
      quick.el.className = 'quick-open'
      quick.el.innerHTML = `<div class="qo-box" role="dialog" aria-label="Open file"><input class="qo-input" placeholder="Open a file… type part of its name" spellcheck="false" aria-label="File name">
        <div class="qo-list" role="listbox"></div><div class="qo-foot"><span>↑↓ to choose</span><span>↵ to open</span><span>esc to close</span></div></div>`
      document.body.append(quick.el)
      const input = quick.el.querySelector('.qo-input')
      input.addEventListener('input', () => { quick.index = 0; listQuick() })
      input.addEventListener('keydown', e => {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); quick.index = (quick.index + (e.key === 'ArrowDown' ? 1 : -1) + quick.shown.length) % Math.max(1, quick.shown.length); listQuick() }
        else if (e.key === 'Enter' && quick.shown[quick.index]) { e.preventDefault(); pick(quick.shown[quick.index].path) }
      })
      quick.el.addEventListener('mousedown', e => { if (e.target !== input) e.preventDefault(); if (e.target === quick.el) closeQuick() }) // the press must not take the keyboard away
      quick.el.querySelector('.qo-list').addEventListener('click', e => { const row = e.target.closest('[data-path]'); if (row) pick(row.dataset.path) })
    }
    const opened = quick.el.hidden
    quick.el.hidden = false
    if (opened) quick.back = makeRoom()
    const input = quick.el.querySelector('.qo-input')
    input.value = ''
    input.focus()
    quick.index = 0
    quick.message = 'Loading files…'
    listQuick()
    try {
      const data = await wb.request('op', { method: 'POST', body: JSON.stringify({ op: 'file.list', args: {} }) })
      quick.files = (data.result || data).files || []
      quick.message = ''
    } catch (err) { quick.message = err.message }
    listQuick()
  }
  /**
   * Input: none
   * Output: void
   * Processing: The files that match what is typed, best first, or why there is no list.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function listQuick() {
    const text = quick.el.querySelector('.qo-input').value.trim(), list = quick.el.querySelector('.qo-list')
    if (quick.message) { quick.shown = []; list.innerHTML = `<div class="qo-empty">${esc(quick.message)}</div>`; return }
    quick.shown = quick.files.map(f => ({ ...f, s: score(f.path, text) })).filter(f => f.s > 0).sort((a, b) => b.s - a.s).slice(0, 60)
    list.innerHTML = quick.shown.length ? quick.shown.map((f, i) => {
      const slash = f.path.lastIndexOf('/')
      return `<div class="qo-row${i === quick.index ? ' active' : ''}" role="option" aria-selected="${i === quick.index}" data-path="${esc(f.path)}">
        <span class="tree-icon file">▧</span><b>${esc(f.path.slice(slash + 1))}</b><span class="fd-muted">${esc(slash > 0 ? f.path.slice(0, slash) : '')}</span>
        ${f.on_board ? '<span class="qo-tag">on board</span>' : ''}</div>`
    }).join('') : '<div class="qo-empty">No file matches</div>'
    list.querySelector('.active')?.scrollIntoView({ block: 'nearest' })
  }
  function pick(path) { closeQuick(false); open(path, 'code'); focusText() }
  /**
   * Input: back (boolean: false when a file was chosen, which takes over from what was in use before)
   * Output: void
   * Processing: Hide quick open and put the keyboard back where it was before.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function closeQuick(back = true) {
    if (!quick.el || quick.el.hidden) return
    quick.el.hidden = true
    if (back) quick.back?.focus({ preventScroll: true })
    quick.back = null
  }
  document.addEventListener('click', e => { if (e.target.closest('[data-action="open-file"]')) { e.preventDefault(); e.stopPropagation(); document.querySelectorAll('.menu-pop').forEach(m => m.closest('.menu-wrap')?.classList.remove('open')); quickOpen() } }, true)

  window.PlovaneCodeView = { open, read: open, close, closeQuick, covered, makeRoom, show, highlight, quickOpen, jump,
    get reading() { return panel.el && !panel.el.hidden ? panel.path : null } }
  if (wb.board) wb.render()
})()
