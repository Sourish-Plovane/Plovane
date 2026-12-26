/*
Input: Markdown text from an AI reply
Output: Safe HTML: headings, lists, tables, quotes, links and highlighted code blocks with a copy button
Processing: Escapes everything first, then builds the few block and inline shapes AI replies use
Changed by: Claude Code
Date: 2026-12-25
*/

/* Markdown for chat replies, so an answer reads like a document instead of a lump of text.
 *
 * Nothing in a reply becomes HTML unless this file builds it: text is escaped before any tag is
 * added, links must be http(s) or mailto, and there is no raw HTML pass-through. Code blocks use
 * the whiteboard's own syntax colours (code-view.js) when that file has loaded.
 *
 * window.PlovaneMarkdown.render(text) -> html, .inline(text) -> html
 */
(() => {
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))

  // Fence names AI replies use, mapped to code-view.js's highlighter languages.
  const LANGUAGES = {
    py: 'python', python: 'python', python3: 'python',
    js: 'javascript', javascript: 'javascript', jsx: 'javascript', mjs: 'javascript', json: 'javascript', node: 'javascript',
    ts: 'typescript', typescript: 'typescript', tsx: 'typescript',
    c: 'cpp', h: 'cpp', cpp: 'cpp', 'c++': 'cpp', hpp: 'cpp', cc: 'cpp', arduino: 'cpp', ino: 'cpp', cuda: 'cpp', cu: 'cpp',
    java: 'typescript', kotlin: 'typescript', swift: 'typescript', go: 'typescript', rust: 'typescript', cs: 'typescript', csharp: 'typescript',
  }

  // -- Inline: `code`, [links](https://…), bare URLs, **bold**, *italic*, ~~struck~~ ------------
  function inline(src) {
    const held = []
    const hold = html => `\u0000${held.push(html) - 1}\u0000`
    let s = String(src ?? '')
    s = s.replace(/(`+)([^`]|[^`][\s\S]*?[^`])\1(?!`)/g, (_, __, code) => hold(`<code>${esc(code.trim())}</code>`))
    s = esc(s)
    s = s.replace(/\[([^\]\n]+)\]\(((?:https?:\/\/|mailto:)[^\s)]+)\)/g, (_, text, url) => hold(`<a href="${url}" target="_blank" rel="noopener noreferrer">${text}</a>`))
    s = s.replace(/(^|[\s(])((?:https?:\/\/)[^\s<]+[^\s<.,;:!?)'"])/g, (_, lead, url) => lead + hold(`<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`))
    s = s.replace(/\*\*(?=\S)([\s\S]*?\S)\*\*/g, '<strong>$1</strong>')
      .replace(/(^|[^\w])__(?=\S)([\s\S]*?\S)__(?!\w)/g, '$1<strong>$2</strong>')
      .replace(/(^|[^*\w])\*(?=[^\s*])([^*\n]*?[^\s*])\*(?!\*)/g, '$1<em>$2</em>')
      .replace(/(^|[^\w])_(?=[^\s_])([^_\n]*?[^\s_])_(?!\w)/g, '$1<em>$2</em>')
      .replace(/~~(?=\S)([^~\n]*?\S)~~/g, '<del>$1</del>')
    for (let i = 0; i < 3 && s.includes('\u0000'); i++) s = s.replace(/\u0000(\d+)\u0000/g, (_, n) => held[+n])
    return s
  }

  // -- Code block: a header with the language and a copy button, then coloured lines ------------
  function codeBlock(code, lang) {
    const name = (lang || '').toLowerCase()
    const language = LANGUAGES[name]
    const highlight = window.PlovaneCodeView?.highlight
    const state = { block: false }
    const body = language && highlight
      ? code.split('\n').map(line => highlight(line, language, state)).join('\n')
      : esc(code)
    return `<div class="md-code"><div class="md-code-head"><span>${esc(lang || 'text')}</span><button type="button" class="md-copy" data-md-copy title="Copy code">Copy</button></div><pre><code>${body}</code></pre></div>`
  }

  // -- Tables ------------------------------------------------------------------------------------
  const SEPARATOR = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/
  function cells(line) {
    let row = line.trim()
    if (row.startsWith('|')) row = row.slice(1)
    if (row.endsWith('|') && !row.endsWith('\\|')) row = row.slice(0, -1)
    const out = []
    let cell = '', ticks = 0
    for (let i = 0; i < row.length; i++) {
      const c = row[i]
      if (c === '\\' && row[i + 1] === '|') { cell += '|'; i++; continue }
      if (c === '`') ticks ^= 1 // a pipe inside `code` stays in the cell
      if (c === '|' && !ticks) { out.push(cell.trim()); cell = ''; continue }
      cell += c
    }
    out.push(cell.trim())
    return out
  }
  function table(lines) {
    const head = cells(lines[0])
    const align = cells(lines[1]).map(c => c.startsWith(':') && c.endsWith(':') ? 'center' : c.endsWith(':') ? 'right' : '')
    const td = (tag, text, i) => `<${tag}${align[i] ? ` style="text-align:${align[i]}"` : ''}>${inline(text)}</${tag}>`
    const rows = lines.slice(2).map(line => {
      const row = cells(line)
      return `<tr>${head.map((_, i) => td('td', row[i] ?? '', i)).join('')}</tr>`
    })
    return `<div class="md-table"><table><thead><tr>${head.map((h, i) => td('th', h, i)).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`
  }

  // -- Lists, nested by indentation ---------------------------------------------------------------
  const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/
  const indentOf = line => line.match(/^\s*/)[0].replace(/\t/g, '    ').length
  /**
   * Input: lines (string[]), most (number)
   * Output: string[]
   * Processing: The lines without the indentation they all share, at most `most` columns of it. What is left keeps its
   *   tabs (a Makefile needs them), and a tab that reaches past those columns stays whole.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function dedent(lines, most = Infinity) {
    const width = Math.min(most, ...lines.filter(l => l.trim()).map(indentOf))
    return lines.map(l => {
      let i = 0
      for (let left = width; i < l.length && /\s/.test(l[i]); i++) { left -= l[i] === '\t' ? 4 : 1; if (left < 0) break }
      return l.slice(i)
    })
  }
  /**
   * Input: lines (string[]: a list, from its first item)
   * Output: string (HTML)
   * Processing: Draw a list: its items, with their check boxes, nested lists and code.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function list(lines) {
    const first = lines[0].match(ITEM)
    const base = indentOf(lines[0])
    const ordered = /\d/.test(first[2])
    const items = [], inCode = codeReader(lines, base, ordered)
    for (const [k, line] of lines.entries()) {
      const inside = inCode(k), m = !inside && line.match(ITEM)
      if (m && indentOf(line) <= base + 1) {
        // Code that starts on the item's own line ("- ```js") is a block in the item, not its text.
        const code = FENCE.test(m[3])
        items.push(code ? { text: '', rest: [' '.repeat(indentOf(line) + line.trimStart().length - m[3].length) + m[3]] } : { text: m[3], rest: [] })
      } else if (items.length && (inside || line.trim())) items[items.length - 1].rest.push(line)
    }
    const html = items.map(item => {
      let text = item.text, box = ''
      const task = text.match(/^\[( |x|X)\]\s+(.*)$/)
      if (task) { box = `<input type="checkbox" disabled${task[1] === ' ' ? '' : ' checked'}> `; text = task[2] }
      const rest = item.rest
      // Lines that continue the item without starting a nested block join its first line.
      const lead = []
      while (rest.length && !startsBlock(rest.slice(0, 2).map(l => l.trim()), 0)) lead.push(rest.shift().trim())
      const body = inline([text, ...lead].join(' '))
      return `<li${task ? ' class="md-task"' : ''}>${box}${body}${rest.length ? blocks(dedent(rest)) : ''}</li>`
    }).join('')
    const start = ordered && parseInt(first[2], 10) !== 1 ? ` start="${parseInt(first[2], 10)}"` : ''
    return ordered ? `<ol${start}>${html}</ol>` : `<ul>${html}</ul>`
  }

  // -- Blocks ---------------------------------------------------------------------------------------
  const FENCE = /^\s*(`{3,}(?!.*`)|~{3,})\s*([^\s`]*)/ // not ```code``` on one line, which is inline code
  const HEADING = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/
  const RULE = /^\s{0,3}([-*_])(\s*\1){2,}\s*$/
  const QUOTE = /^\s{0,3}>\s?/
  const isTableStart = (lines, i) => lines[i].includes('|') && i + 1 < lines.length && lines[i + 1].includes('-') && SEPARATOR.test(lines[i + 1])
  const startsBlock = (lines, i) => FENCE.test(lines[i]) || HEADING.test(lines[i]) || RULE.test(lines[i]) || QUOTE.test(lines[i]) || ITEM.test(lines[i]) || isTableStart(lines, i)

  /**
   * Input: line (string), mark (string: the fence that opened the code)
   * Output: boolean
   * Processing: Whether the line ends a code block: only a fence, of the same kind and at least as long.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  const closesFence = (line, mark) => line.trim().startsWith(mark) && /^\s*(`{3,}|~{3,})\s*$/.test(line)

  /**
   * Input: line (string), open (string: the fence open before the line, '' for none)
   * Output: string
   * Processing: The fence open after a line of a list, so what is inside code is never read as list items or the list's
   *   end. The code may start on an item's own line ("- ```js").
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function fenceAfter(line, open) {
    if (open) return closesFence(line, open) ? '' : open
    const start = fenceOf(line)
    return start ? start[1] : ''
  }
  const fenceOf = line => { const item = line.match(ITEM); return (item ? item[3] : line).match(FENCE) }

  /**
   * Input: lines (string[]), base (number: the indentation of the list), ordered (boolean: a numbered list)
   * Output: function (k: number) => boolean, for one line after the other: whether line k is inside code; its number()
   *   is that of the last item
   * Processing: Code an AI forgot to close ends at the list's next item, so the later steps stay steps. It was forgotten
   *   when no fence closes it, or when one does only after the next item, and that item has the next number or opens
   *   code of its own.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function codeReader(lines, base, ordered) {
    const itemAt = l => { const m = l.match(ITEM); return m && indentOf(l) <= base + 1 && /\d/.test(m[2]) === ordered ? m : null }
    let fence = '', open = false, number = 0
    const forgotten = k => {
      let item = false, sure = false
      for (let i = k + 1; i < lines.length; i++) {
        if (closesFence(lines[i], fence)) return sure
        const next = itemAt(lines[i])
        if (next && !item) { item = true; sure = ordered && parseInt(next[2], 10) === number + 1 }
        if (item && fenceOf(lines[i])?.[2]) sure = true
      }
      return true
    }
    const reader = k => {
      const item = itemAt(lines[k])
      if (fence && open && item) fence = ''
      const inside = !!fence
      if (item && !inside) number = parseInt(item[2], 10)
      fence = fenceAfter(lines[k], fence)
      if (fence && !inside) open = forgotten(k)
      return inside
    }
    return Object.assign(reader, { number: () => number })
  }

  /**
   * Input: lines (string[]), k (number: a line that opens code at the margin, after a numbered list), mark (string: its
   *   fence), number (number: of the list's last step)
   * Output: number (the line of the next step, when the code was forgotten; else -1)
   * Processing: Such code belongs to the step before it. It was forgotten when the next step comes and no fence closes the
   *   code after it, or only one of code the next step opens itself.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function nextStep(lines, k, mark, number) {
    let step = -1
    for (let i = k + 1; i < lines.length; i++) {
      if (closesFence(lines[i], mark)) return -1
      const item = lines[i].match(ITEM)
      if (step < 0 && item && indentOf(item[0]) < 2 && parseInt(item[2], 10) === number + 1) step = i
      if (step >= 0 && fenceOf(lines[i])?.[2]) return step
    }
    return step
  }

  function blocks(lines) {
    const out = []
    let i = 0, step = NaN // the number of the last step of the numbered list above
    while (i < lines.length) {
      const line = lines[i]
      if (!line.trim()) { i++; continue }
      let m
      if ((m = line.match(FENCE))) {
        const mark = m[1], lang = m[2], body = [], margin = indentOf(line), next = step ? nextStep(lines, i, mark, step) : -1
        i++
        // An unclosed fence runs to the end, so a reply cut off mid-code still shows as code.
        while (i < lines.length && i !== next && !closesFence(lines[i], mark)) body.push(lines[i++])
        if (i !== next) i++
        while (body.length && !body[body.length - 1].trim()) body.pop()
        // Only the fence's own indentation goes: what the lines of the code share belongs to it.
        out.push(codeBlock(dedent(body, margin).join('\n'), lang))
        continue
      }
      if ((m = line.match(HEADING))) { const level = Math.min(6, m[1].length + 1); out.push(`<h${level}>${inline(m[2])}</h${level}>`); i++; continue }
      if (RULE.test(line) && !ITEM.test(line.replace(/^\s*[-*+]\s+(?=[-*+])/, ''))) { out.push('<hr>'); i++; continue }
      if (isTableStart(lines, i)) {
        const rows = [lines[i], lines[i + 1]]
        i += 2
        while (i < lines.length && lines[i].trim() && lines[i].includes('|')) rows.push(lines[i++])
        out.push(table(rows))
        continue
      }
      if (QUOTE.test(line)) {
        const body = []
        while (i < lines.length && QUOTE.test(lines[i])) body.push(lines[i++].replace(QUOTE, ''))
        out.push(`<blockquote>${blocks(body)}</blockquote>`)
        continue
      }
      if (ITEM.test(line)) {
        const base = indentOf(line), body = []
        const ordered = /\d/.test(line.match(ITEM)[2])
        // A bullet after a numbered list (or the reverse) at the same depth starts a new list.
        const otherKind = l => { const m = l.match(ITEM); return m && indentOf(l) <= base + 1 && /\d/.test(m[2]) !== ordered }
        const inCode = codeReader(lines, base, ordered)
        while (i < lines.length) {
          const l = lines[i]
          if (inCode(i)) { body.push(l); i++; continue } // code stays whole, whatever its lines look like
          if (!l.trim()) {
            // A blank line ends the list unless the next line carries on with it.
            const next = lines[i + 1]
            if (next && !otherKind(next) && (indentOf(next) > base || (ITEM.test(next) && indentOf(next) >= base))) { body.push(l); i++; continue }
            break
          }
          if (indentOf(l) < base || otherKind(l)) break
          if (indentOf(l) === base && !ITEM.test(l) && body.length && startsBlock(lines, i)) break
          body.push(l); i++
        }
        step = ordered ? inCode.number() : NaN
        out.push(list(body))
        continue
      }
      const para = []
      while (i < lines.length && lines[i].trim() && !(para.length && startsBlock(lines, i))) para.push(lines[i++].trim())
      out.push(`<p>${para.map(inline).join('<br>')}</p>`)
    }
    return out.join('')
  }

  function render(text) {
    return blocks(String(text ?? '').replace(/\r\n?/g, '\n').split('\n'))
  }

  // Copy buttons in every rendered code block, wherever it is on the page.
  document.addEventListener('click', async e => {
    const button = e.target.closest('[data-md-copy]')
    if (!button) return
    const code = button.closest('.md-code')?.querySelector('pre code')?.textContent || ''
    try {
      await navigator.clipboard.writeText(code)
    } catch (_) {
      const area = Object.assign(document.createElement('textarea'), { value: code })
      document.body.append(area); area.select(); document.execCommand('copy'); area.remove()
    }
    button.textContent = 'Copied'
    setTimeout(() => { button.textContent = 'Copy' }, 1400)
  })

  window.PlovaneMarkdown = { render, inline }
})()
