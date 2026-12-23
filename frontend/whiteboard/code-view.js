/*
Input: Current whiteboard view and selected file
Output: Plain-English file blocks and the code reader panel
Processing: Draws file details at the right zoom level and opens the code reader: imports folded into one
  "Setup" row, long functions in labelled foldable blocks, a sticky current-function header and a jump list
  (analysis in code-blocks.js); the labelled comment above each def (Input / Output / Processing / Changed by /
  Date) folds into one muted line with its Processing text. Files clicked in the Explorer open here first; Edit
  hands the file to the editor tabs at the current function. The header shows the file's language badge ("Py", "JS").
  The jump list marks TypeScript interfaces (I), enums (E), namespaces (N) and types (T); a minified line shows its
  first ~1,000 characters and a "show all" button. The reader draws only the rows in view (fixed row heights, lines
  scroll sideways instead of wrapping), the jump list only the entries in view, and colours only what it draws, so
  a 61,000-line file opens in about 0.3 s; ⌘F finds in the whole file. File text comes from code/text (no board lock)
Changed by: Claude Code
Date: 2026-12-22
*/

// Code view (issue #64): zoom into a file card and it fades into plain-English blocks; zoom
// past the blocks and they fade into the file's real code. Also the read-only code panel the
// Files tab opens. whiteboard.js calls focus() and draw() on every render.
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

  const WIDTH = 760               // natural width of a file's detail, in CSS pixels
  const MAX_HIGHLIGHT_CHARS = 120000
  const MAX_HIGHLIGHT_LINES = 2500  // the editor colours a file this size or smaller; the reader colours only what it draws
  const CARD_LINES = 1500           // lines a zoomed file card draws
  const STEPS_IN = [0.45, 0.7]    // file width ÷ view width over which the card fades into blocks
  const CODE_IN = [1.1, 1.4]      // ...and over which the blocks fade into code
  const smooth = (v, [a, b]) => { const t = Math.min(1, Math.max(0, (v - a) / (b - a))); return t * t * (3 - 2 * t) }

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

  function codeHTML(path) {
    const entry = textOf(path)
    if (entry.text == null) return `<div class="fd-loading">${entry.error ? esc(entry.error) : 'Loading code…'}</div>`
    const language = languageOf(path), state = { block: false }
    // Mark each top-level step where it starts, and shade the lines it covers.
    const starts = new Map(), owner = new Map()
    functionsOf(path).forEach(fn => {
      let n = 0
      fn.steps.forEach(s => {
        const [a, b] = s.meta.lines || [0, 0]
        if (s.meta.depth) return
        n++
        starts.set(a, { n, text: s.meta.english || s.name })
        for (let line = a; line <= b; line++) owner.set(line, n % 2 ? 'odd' : 'even')
      })
    })
    // A zoomed file card draws at most CARD_LINES lines (all 61,000 of a bundle took seconds); the reader has the rest.
    const lines = entry.text.replace(/\n$/, '').split('\n'), more = lines.length - CARD_LINES
    return `<div class="fd-code-grid">${lines.slice(0, CARD_LINES).map((text, index) => {
      const number = index + 1, note = starts.get(number), band = owner.get(number)
      return `<div class="fd-line${band ? ' in-step ' + band : ''}"><span class="fd-ln">${number}</span><code>${highlight(text, language, state) || ' '}</code>${note ? `<span class="fd-note"><i>${note.n}</i>${esc(note.text)}</span>` : '<span></span>'}</div>`
    }).join('')}</div>${more > 0 ? `<button class="fd-btn" data-fd="panel" data-path="${esc(path)}">${more.toLocaleString()} more lines · open the code panel</button>` : ''}`
  }

  // The file's language badge ("Py", "JS"), as on its card; the old ▧ glyph read as an empty square at 30 px.
  function badgeHTML(path) {
    const b = window.PlovaneCodeBlocks?.fileBadge?.(path) || { text: '≡', color: '#E4E4EA' }
    return `<span class="fd-file-icon badge" style="--c:${esc(b.color)}" aria-hidden="true">${esc(b.text)}</span>`
  }

  function headHTML(block, path) {
    const steps = functionsOf(path).reduce((n, fn) => n + fn.steps.length, 0)
    return `<div class="fd-head">${badgeHTML(path)}<div class="fd-title"><b>${esc(block?.name || path.split('/').pop())}</b>
      <span class="fd-muted">${esc(path)}</span></div><span class="fd-chip">${LABELS[languageOf(path)]}</span>
      ${steps ? `<span class="fd-chip soft">${steps} steps</span>` : ''}
      <button class="fd-btn" data-fd="panel" data-path="${esc(path)}">Open code panel</button></div>`
  }

  // -- Zooming into a file -------------------------------------------------------------------
  // The file nearest the middle of the view is the one you are zooming into.
  function focus(files, view) {
    const cx = view.vw / 2, cy = view.vh / 2
    let best = null
    for (const { b, p } of files) {
      const w = (p.w || b.w || 160) * view.scale, h = (p.h || b.h || 60) * view.scale
      const x = (p.x || 0) * view.scale + view.x, y = (p.y || 0) * view.scale + view.y
      if (x > view.vw || y > view.vh || x + w < 0 || y + h < 0) continue
      const inside = cx >= x && cx <= x + w && cy >= y && cy <= y + h
      const distance = inside ? 0 : Math.hypot(Math.max(x - cx, 0, cx - x - w), Math.max(y - cy, 0, cy - y - h))
      if (!best || distance < best.distance) best = { block: b, p, distance, fill: w / view.vw }
    }
    if (!best) return null
    best.steps = smooth(best.fill, STEPS_IN)
    best.code = smooth(best.fill, CODE_IN)
    return best.steps > 0.001 ? best : null
  }

  // Deep enough to read the code of the narrowest file comfortably.
  function maxScale(vw) {
    const widths = blocks().filter(b => b.kind === 'file' && b.path).map(b => b.w || 160)
    return widths.length ? (CODE_IN[1] * 1.6 * vw) / Math.min(...widths) : 0
  }

  let shown = { key: '', el: null }
  function draw(f) {
    let el = $('#file-detail')
    if (!f) { if (el) el.hidden = true; return }
    if (!el) {
      el = document.createElement('div')
      el.id = 'file-detail'; el.className = 'file-detail'
      $('#canvas-world').append(el)
    }
    const path = f.block.path, entry = texts.get(path)
    const key = [path, functionsOf(path).map(fn => fn.steps.map(s => s.id + (s.meta.english || '')).join()).join('|'),
      f.code > 0.001 ? (entry?.text?.length ?? -1) + (entry?.error || '') : 'no-code'].join('#')
    if (shown.key !== key || shown.el !== el) {
      el.innerHTML = `${headHTML(f.block, path)}<div class="fd-stack"><section class="fd-steps">${stepsHTML(path)}</section>
        <section class="fd-code">${f.code > 0.001 ? codeHTML(path) : ''}</section></div>`
      shown = { key, el }
    }
    const scale = (f.p.w || f.block.w || 160) / WIDTH
    el.hidden = false
    el.style.cssText = `left:${f.p.x || 0}px;top:${f.p.y || 0}px;width:${WIDTH}px;transform:scale(${scale});opacity:${f.steps.toFixed(3)}`
    el.style.pointerEvents = f.steps > 0.5 ? 'auto' : 'none'
    const steps = el.querySelector('.fd-steps'), code = el.querySelector('.fd-code')
    steps.style.opacity = (1 - f.code).toFixed(3)
    steps.style.pointerEvents = f.code < 0.5 ? 'auto' : 'none'
    code.style.opacity = f.code.toFixed(3)
    code.style.pointerEvents = f.code >= 0.5 ? 'auto' : 'none'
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
    const lines = text.replace(/\n$/, '').split('\n'), language = languageOf(path)
    const info = analysis(path, lines)
    const folds = []
    if (info.imports && (info.imports.count >= 2 || info.imports.end > info.imports.start)) {
      folds.push({ kind: 'imports', start: info.imports.start, end: info.imports.end, title: 'Setup',
        sub: `${info.imports.count} import${info.imports.count === 1 ? '' : 's'}`, detail: moduleNames(lines, info.imports), indent: 0 })
    }
    const head = info.header
    if (head && head.end - head.start + 1 >= 8 && !(info.imports && info.imports.start <= head.end)) { // a long opening docstring or comment
      folds.push({ kind: 'about', start: head.start, end: head.end, title: 'About this file', sub: `${head.end - head.start + 1} lines`, detail: head.text, indent: 0 })
    }
    info.blocks.forEach(b => folds.push({ kind: 'block', start: b.start, end: b.end, title: b.title, from: b.from, indent: b.indent,
      sub: `${b.end - b.start + 1} lines` }))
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
    return reader.view = { path, text, lines, language, folds, items: info.items, outline, heads, gaps, cols, colour, expanded: new Set(),
      states: CB.lineStates.create(lines.length), rows: null, from: -1, to: -1 }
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
  // A very long line (a minified bundle) shows its start and a "show all" button (code-blocks.js clipLine).
  function readerLine(v, n, state, extra) {
    const text = v.lines[n - 1], lead = /^[ \t]*/.exec(text)[0], indent = lead.replace(/\t/g, '    ').length, body = text.slice(lead.length)
    const clip = v.expanded.has(n) ? { head: body, hidden: 0, whole: true } : window.PlovaneCodeBlocks.clipLine(body)
    const code = clip.hidden ? `${esc(clip.head)}<button class="cv-more" data-fd="more" data-ln="${n}" title="Show the whole line">… ${clip.hidden.toLocaleString()} more characters · show all</button>`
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
    if (entry.text == null || !CB?.readerRows) return `<div class="fd-loading">${entry.error ? esc(entry.error) : 'Loading code…'}</div>`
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
    const bar = `<div class="cv-find" role="search"${find ? '' : ' hidden'}><input class="cv-find-input" placeholder="Find in this file" spellcheck="false" aria-label="Find in this file" value="${esc(find?.query || '')}">
      <span class="cv-find-count" aria-live="polite">${find ? findCount(find) : ''}</span><button class="cv-find-btn" data-fd="find-prev" title="Previous (⇧↵)" aria-label="Previous match">↑</button>
      <button class="cv-find-btn" data-fd="find-next" title="Next (↵)" aria-label="Next match">↓</button><button class="cv-find-btn" data-fd="find-close" title="Close (esc)" aria-label="Close find">×</button></div>`
    return `<div class="cv-reader${nav ? '' : ' no-outline'}">${nav}${bar}<div class="cv-scroll" tabindex="0">
      <div class="cv-sticky" aria-live="off"></div><div class="cv-code" style="height:${codeHeight(v)}px;min-width:${codeWidth(v)}"><div class="cv-window"></div></div></div></div>`
  }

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
    win.innerHTML = html
    v.from = from; v.to = to
    markMatches(win)
  }

  // Draw the jump-list entries around the list's view, the current one marked.
  function renderJumps(force) {
    const v = reader.view, nav = panel.el?.querySelector('.cv-outline'), list = nav?.querySelector('.cv-jumps')
    if (!v || !list || v.path !== panel.path) return
    const top = nav.scrollTop - list.offsetTop, h = nav.clientHeight
    const seenFrom = Math.max(0, Math.floor(top / JUMP_H)), seenTo = Math.min(v.outline.length, Math.ceil((top + h) / JUMP_H))
    if (!force && seenFrom >= v.jFrom && seenTo <= v.jTo) return
    const from = Math.max(0, seenFrom - 30), to = Math.min(v.outline.length, seenTo + 30)
    const win = list.firstElementChild
    win.style.transform = `translateY(${from * JUMP_H}px)`
    win.innerHTML = v.outline.slice(from, to).map(item => `<button class="cv-jump${item.start === reader.current ? ' current' : ''}" data-fd="jump" data-line="${item.start}" style="--d:${item.depth}" title="${KIND_WORD[item.kind] || 'function'} ${esc(item.parent ? `${item.parent}.${item.name}` : item.name)} · lines ${item.start}–${item.end}">
        ${kindIcon(item)}<span class="cv-name">${esc(item.name)}</span><small>${item.start}</small></button>`).join('')
    v.jFrom = from; v.jTo = to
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
    if (!scroller || !sticky || !reader.info) return
    const line = topLine()
    const chain = line ? around(line) : [], inner = chain[chain.length - 1]
    const fold = reader.info.folds.filter(f => f.start <= line && line <= f.end).pop() // innermost
    let text
    if (inner) {
      text = `${kindIcon(inner)} <span class="cv-where"><b>${chain.map(item => esc(item.name)).join(' <span class="cv-sep">›</span> ')}</b>${fold && fold.kind === 'block' ? ` <span class="cv-sep">›</span> <span class="cv-block-name">${esc(fold.title)}</span>` : ''}</span> <span class="cv-range">lines ${inner.start}–${inner.end}</span>`
    } else text = `<span class="cv-file">${esc(panel.path.split('/').pop())}</span> <span class="cv-range">${line && fold?.kind === 'imports' ? 'Setup' : line && fold?.kind === 'about' ? 'About this file' : `${reader.info.lines} lines`}</span>`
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
    v.expanded.add(number)
    const text = v.lines[number - 1] || ''
    v.cols = Math.max(v.cols, text.replace(/\t/g, '    ').length)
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
   * Input: lines (string[]), query (string)
   * Output: the line numbers (1-based) holding the text, case ignored, at most MAX_HITS
   */
  function findLines(lines, query) {
    const q = query.toLowerCase(), hits = []
    if (!q) return hits
    for (let i = 0; i < lines.length && hits.length < MAX_HITS; i++) if (lines[i].toLowerCase().includes(q)) hits.push(i + 1)
    return hits
  }
  // Wrap each match of the find text in the drawn lines in <mark> (the current line's stronger); a match may span
  // several colour spans, so the text nodes are split where it starts and ends.
  function markMatches(win) {
    const f = reader.find, q = f?.path === panel.path ? f.query.toLowerCase() : ''
    if (!q || !f.hits.length) return
    for (const code of win.querySelectorAll('.cv-line > code')) {
      const text = code.textContent.toLowerCase()
      if (!text.includes(q)) continue
      const spans = []
      for (let i = text.indexOf(q); i >= 0; i = text.indexOf(q, i + q.length)) spans.push([i, i + q.length])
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
          mark.className = 'cv-match'; mark.textContent = node.data.slice(from, to)
          frag.append(mark); k = to
        }
        if (k < node.data.length) frag.append(node.data.slice(k))
        node.replaceWith(frag)
      }
    }
  }
  // Scroll sideways so the current line's first match is in view (a long line's match can sit past the right edge).
  function showMatch() {
    const scroller = panel.el?.querySelector('.cv-scroll'), mark = scroller?.querySelector('.cv-hit .cv-match')
    if (!mark) return
    const box = scroller.getBoundingClientRect(), r = mark.getBoundingClientRect(), gutter = scroller.querySelector('.cv-hit .cv-ln')?.offsetWidth || 0
    if (r.right > box.right - 24) scroller.scrollLeft += r.right - box.right + box.width / 3
    else if (r.left < box.left + gutter) scroller.scrollLeft -= box.left + gutter - r.left + 24
  }
  function openFind() {
    const bar = panel.el?.querySelector('.cv-find'), input = bar?.querySelector('input')
    if (!bar || !reader.view) return
    if (reader.find?.path !== panel.path) reader.find = { path: panel.path, query: '', hits: [], index: 0, line: 0 }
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
  // Go to match i (wrapping); the line goes under the sticky header with its row marked.
  function showHit(i) {
    const f = reader.find
    if (!f) return
    if (f.hits.length) {
      f.index = (i + f.hits.length) % f.hits.length
      f.line = f.hits[f.index]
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
      f.hits = findLines(v.lines, f.query)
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
    if (panel.path !== path) Object.assign(panel, { editing: false, draft: null, notice: '' })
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
      panel.el.addEventListener('wheel', e => e.stopPropagation())
    }
    if (!panel.editing && !(texts.get(path)?.loading)) texts.delete(path) // show the file as it is now
    showPanel()
  }

  function showPanel() {
    if (!panel.el || !panel.path) return
    const path = panel.path, block = blocks().find(b => b.kind === 'file' && b.path === path), has = functionsOf(path).length
    const entry = texts.get(path), loaded = entry?.text != null
    const scroller = panel.el.querySelector('.cv-scroll') || panel.el.querySelector('.cp-body'), scroll = scroller?.scrollTop || 0
    const status = panel.editing ? (dirty() ? '<span class="cp-dirty" title="Unsaved changes">●</span> Unsaved changes' : 'Editing') : LABELS[languageOf(path)]
    const tools = panel.editing
      ? `<button class="fd-btn" data-fd="revert">Revert</button><button class="fd-btn primary" data-fd="save" ${dirty() ? '' : 'disabled'}>Save <kbd>⌘S</kbd></button>`
      : `${loaded && !entry.error ? '<button class="fd-btn" data-fd="edit">Edit</button>' : ''}
         <button class="fd-btn" data-fd="blocks" data-path="${esc(path)}">${has ? 'Refresh blocks' : 'Turn into blocks'}</button>
         ${block ? `<button class="fd-btn" data-fd="show" data-path="${esc(path)}">Show on board</button>` : ''}`
    panel.el.hidden = false
    panel.el.classList.toggle('editing', panel.editing)
    panel.el.classList.toggle('reading', !panel.editing && panel.tab === 'code')
    panel.el.innerHTML = `<header class="cp-head">${badgeHTML(path)}<div class="fd-title"><b>${esc(block?.name || path.split('/').pop())}</b>
        <span class="fd-muted">${esc(path)} · ${status}</span></div><button class="cp-close" data-fd="close" aria-label="Close code panel">×</button></header>
      <nav class="cp-tools">${panel.editing ? '<span class="cp-hint">Saving updates the file on disk. Undo reverts it.</span>' : `<div class="cp-tabs" role="tablist">
        <button role="tab" class="${panel.tab === 'code' ? 'active' : ''}" data-fd="tab" data-tab="code">Code</button>
        <button role="tab" class="${panel.tab === 'steps' ? 'active' : ''}" data-fd="tab" data-tab="steps">Plain English</button></div>`}
        <span class="cp-spacer"></span>${tools}</nav>
      ${panel.notice ? `<div class="cp-notice" role="alert"><span>${esc(panel.notice)}</span><button class="fd-btn" data-fd="reload">Reload from disk</button></div>` : ''}
      <div class="cp-body ${panel.editing ? 'edit' : panel.tab}">${panel.editing ? editorHTML() : panel.tab === 'code' ? readerHTML(path) : stepsHTML(path)}</div>`
    const again = panel.el.querySelector('.cv-scroll') || panel.el.querySelector('.cp-body')
    if (again && !panel.jump) again.scrollTop = scroll
    if (panel.editing) bindEditor()
    else if (panel.tab === 'code') bindReader()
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
    else { const language = languageOf(panel.path), state = { block: false }; highlighter.innerHTML = lines.map(line => highlight(line, language, state)).join('\n') + '\n' }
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
        document.execCommand('insertText', false, languageOf(panel.path) === 'python' ? '    ' : '  ')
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
    Object.assign(panel, { path: null, editing: false, draft: null, notice: '' })
  }

  // Frame a file so its blocks fill most of the view.
  function show(path) {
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
        const at = +(panel.el.querySelector('.cv-sticky .cv-range')?.textContent.match(/\d+/)?.[0] || 0)
        const p = panel.path; close(); window.PlovaneWorkbench.open(p, at || undefined)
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
        await wb.runCommand(`/blocks ${path}`)
        if (panel.path === path) { panel.tab = 'steps'; showPanel() }
      } finally { button.disabled = false }
    }
  }
  document.addEventListener('click', e => { if (e.target.closest('#file-detail')) onClick(e) })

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
    else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'p' && !e.shiftKey) { e.preventDefault(); quickOpen() }
    else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'f' && !e.shiftKey && panel.path && panel.el && !panel.el.hidden && !panel.editing && panel.tab === 'code' && reader.view?.rows) { e.preventDefault(); openFind() }
    else if (e.key === 'Escape' && quick.el && !quick.el.hidden) closeQuick()
  })
  // Esc closes the reader. Caught on window before anything else: open-view.js's capture listener used to take it to
  // close the card panel hidden behind the reader, so the first Esc after "Read code" did nothing you could see.
  // Esc in the find bar closes the find bar (its own listener); typing elsewhere (the Atlas prompt) keeps its Esc.
  window.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || !panel.path || !panel.el || panel.el.hidden || panel.editing || document.querySelector('dialog[open]')) return
    if ((quick.el && !quick.el.hidden) || e.target.closest?.('.cv-find')) return
    if (e.target.matches?.('input, textarea, select, [contenteditable="true"]') && !panel.el.contains(e.target)) return
    e.preventDefault(); e.stopImmediatePropagation()
    close()
  }, true)
  window.addEventListener('beforeunload', e => { if (dirty()) { e.preventDefault(); e.returnValue = '' } })

  // -- Quick open (#66) ------------------------------------------------------------------------
  const quick = { el: null, files: [], index: 0, shown: [] }
  // Score a path against typed text: every character must appear in order; tighter, later matches win.
  function score(path, text) {
    if (!text) return 1
    const lower = path.toLowerCase(), name = lower.slice(lower.lastIndexOf('/') + 1)
    let at = -1, gaps = 0
    for (const ch of text.toLowerCase()) { const next = lower.indexOf(ch, at + 1); if (next < 0) return 0; gaps += next - at - 1; at = next }
    return 1000 - gaps + (name.includes(text.toLowerCase()) ? 500 : 0) - path.length / 10
  }
  async function quickOpen() {
    if (!quick.el) {
      quick.el = document.createElement('div')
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
      quick.el.addEventListener('mousedown', e => { if (e.target === quick.el) closeQuick() })
      quick.el.querySelector('.qo-list').addEventListener('click', e => { const row = e.target.closest('[data-path]'); if (row) pick(row.dataset.path) })
    }
    quick.el.hidden = false
    const input = quick.el.querySelector('.qo-input')
    input.value = ''
    input.focus()
    quick.index = 0
    listQuick('Loading files…')
    try {
      const data = await wb.request('op', { method: 'POST', body: JSON.stringify({ op: 'file.list', args: {} }) })
      quick.files = (data.result || data).files || []
    } catch (err) { quick.files = []; listQuick(err.message); return }
    listQuick()
  }
  function listQuick(message) {
    const text = quick.el.querySelector('.qo-input').value.trim(), list = quick.el.querySelector('.qo-list')
    if (message) { list.innerHTML = `<div class="qo-empty">${esc(message)}</div>`; return }
    quick.shown = quick.files.map(f => ({ ...f, s: score(f.path, text) })).filter(f => f.s > 0).sort((a, b) => b.s - a.s).slice(0, 60)
    list.innerHTML = quick.shown.length ? quick.shown.map((f, i) => {
      const slash = f.path.lastIndexOf('/')
      return `<div class="qo-row${i === quick.index ? ' active' : ''}" role="option" aria-selected="${i === quick.index}" data-path="${esc(f.path)}">
        <span class="tree-icon file">▧</span><b>${esc(f.path.slice(slash + 1))}</b><span class="fd-muted">${esc(slash > 0 ? f.path.slice(0, slash) : '')}</span>
        ${f.on_board ? '<span class="qo-tag">on board</span>' : ''}</div>`
    }).join('') : '<div class="qo-empty">No file matches</div>'
    list.querySelector('.active')?.scrollIntoView({ block: 'nearest' })
  }
  function pick(path) { closeQuick(); open(path, 'code') }
  function closeQuick() { if (quick.el) quick.el.hidden = true }
  document.addEventListener('click', e => { if (e.target.closest('[data-action="open-file"]')) { e.preventDefault(); e.stopPropagation(); document.querySelectorAll('.menu-pop').forEach(m => m.closest('.menu-wrap')?.classList.remove('open')); quickOpen() } }, true)

  // -- Files tab -----------------------------------------------------------------------------
  function filesTree(all) {
    const files = all.filter(b => b.kind === 'file' && b.path).sort((a, b) => a.path.localeCompare(b.path))
    if (!files.length) return '<div class="side-section-title">PROJECT FILES</div><div class="empty-state">No files on the board yet. Use File › Import project.</div>'
    const withSteps = new Set(all.filter(b => b.kind === 'step').map(b => b.meta?.file))
    let last = []
    const rows = files.map(f => {
      const parts = f.path.split('/'), folders = parts.slice(0, -1)
      let html = ''
      folders.forEach((name, depth) => {
        if (last[depth] !== name) html += `<div class="tree-row" style="padding-left:${10 + depth * 14}px"><span class="tree-icon">▰</span>${esc(name)}</div>`
      })
      last = folders
      return html + `<div class="tree-row${panel.path === f.path ? ' selected' : ''}" data-open="${esc(f.id)}" style="padding-left:${10 + folders.length * 14}px" title="${esc(f.path)}">
        <span class="tree-icon file">▧</span>${esc(parts[parts.length - 1])}${withSteps.has(f.path) ? '<span class="tree-count" title="Has plain-English blocks">◆</span>' : ''}</div>`
    }).join('')
    return `<div class="side-section-title">PROJECT FILES <button data-action="open-file" title="Open any file (⌘P)">⌕</button></div>${rows}`
  }

  window.PlovaneCodeView = { focus, draw, maxScale, open, read: open, close, show, filesTree, highlight, quickOpen, jump,
    get reading() { return panel.el && !panel.el.hidden ? panel.path : null } }
  if (wb.board) wb.render()
})()
