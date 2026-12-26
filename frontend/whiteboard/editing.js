/*
Input: A file's path and text, and a text box with its selection
Output: window.PlovaneEditing: isText, NOT_TEXT, indentUnit, shiftLines, tabKey
Processing: What the three code editors share (the tabs of workbench.js, the zoomed-in editor of whiteboard.js, the
  panel of code-view.js): which files may be edited at all, what one level of indentation is in a file, and what Tab
  and Shift+Tab do to the lines selected. All but tabKey are pure functions, for node tests.
Run: node frontend/whiteboard/tests/editing.test.js
Changed by: Claude Code
Date: 2026-12-24
*/
(root => {
  'use strict'

  const NOT_TEXT = 'This file is not plain UTF-8 text, so it can be read here but not edited: saving it would damage it.'
  const MAKEFILE = /(^|\/)(gnu)?makefile(\.\w+)?$|\.(mk|mak)$/i
  const TAB_WIDTH = 4
  const TYPED_LINES = 200 // lines Tab moves as typed text
  const LOOK_AT = 20000 // characters of a file read to see how it is indented

  /**
   * Input: text (string: a file's text as the server sent it)
   * Output: boolean
   * Processing: Whether saving the text would give back the bytes it was read from. The server reads every file as UTF-8 and puts U+FFFD where bytes are not; a NUL means an image or another binary file.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  const isText = text => typeof text === 'string' && !/[\uFFFD\0]/.test(text)

  // What decides where a Python line ends: a text (three quotes run over lines), a comment, a backslash at the end of a line, a bracket, a line break. A line that starts like a statement ends any bracket still open: it is being typed.
  const PYTHON = /("{3}|'{3})(?:\\[^]|[^\\])*?(?:\1|$)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?|#.*|\\\r?\n|[([{]|[)\]}]|\n/g
  /**
   * Input: text (string: Python code)
   * Output: string
   * Processing: The code with every statement on one line, without its texts and comments, so that only the indentation of statements is left.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function statements(text) {
    let depth = 0
    return text.replace(PYTHON, (found, _, at) => {
      if (found === '\n') {
        if (depth && /^[ \t]*(?:def|class|return|import|while|try)\b/.test(text.slice(at + 1, at + 200))) depth = 0
        return depth ? ' ' : '\n'
      }
      if (/^[([{]$/.test(found)) depth++
      else if (/^[)\]}]$/.test(found)) depth = Math.max(0, depth - 1)
      return /^["']/.test(found) ? '""' : /^[#\\]/.test(found) ? '' : found
    })
  }

  /**
   * Input: path (string), text (string: the file's text)
   * Output: string
   * Processing: One level of indentation: always a tab in a Makefile (spaces do not work there), else what the file's own lines use, else the usual for its language. In Python only the first line of a block counts: a docstring and a line that goes on may be indented in any way.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function indentUnit(path, text = '') {
    if (MAKEFILE.test(path)) return '\t'
    const steps = new Map()
    const python = /\.pyi?$/i.test(path), code = text.slice(0, LOOK_AT)
    let tabs = 0, spaces = 0, before = 0, opens = true
    for (const line of (python ? statements(code) : code).split('\n')) {
      if (!line.trim()) continue
      if (line[0] === '\t') { tabs++; continue }
      const width = line.search(/[^ ]/), step = width - before
      before = width
      if (width > 1) spaces++
      if (opens && step > 1 && step <= 8) steps.set(step, (steps.get(step) || 0) + 1)
      if (python) opens = /:\s*$/.test(line)
    }
    if (tabs > spaces) return '\t'
    const usual = [...steps].sort((a, b) => b[1] - a[1] || a[0] - b[0])[0]
    if (usual) return ' '.repeat(usual[0])
    return /\.go$/i.test(path) ? '\t' : python ? '    ' : '  '
  }

  /**
   * Input: value (string), a (number), b (number: the selection's ends), unit (string: from indentUnit), back (boolean: Shift+Tab)
   * Output: { from, to, text, a, b } | null (nothing to change)
   * Processing: What Tab does, as one replacement and the selection after it. A caret or part of one line: Tab types the unit there. Whole lines, or several: each gets one level more, and with Shift+Tab one less. A last line with nothing in it selected, and empty lines, stay as they are.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function shiftLines(value, a, b, unit, back) {
    const from = value.lastIndexOf('\n', a - 1) + 1
    const last = b > a && value[b - 1] === '\n' ? b - 1 : b, end = value.indexOf('\n', last), to = end < 0 ? value.length : end
    const block = value.slice(a, b).includes('\n') || (b > a && a === from && b === to)
    if (!back && !block) return { from: a, to: b, text: unit, a: a + unit.length, b: a + unit.length }
    const width = unit === '\t' ? TAB_WIDTH : unit.length
    const less = line => line[0] === '\t' ? line.slice(1) : line.slice(Math.min(width, line.search(/[^ ]|$/)))
    const lines = value.slice(from, to).split('\n'), next = lines.map(line => back ? less(line) : line && unit + line), text = next.join('\n')
    if (text === value.slice(from, to)) return null
    const first = next[0].length - lines[0].length, start = a === from ? a : Math.max(from, a + first)
    return { from, to, text, a: start, b: Math.max(start, b + text.length - (to - from)) }
  }

  /**
   * Input: area (textarea), unit (string), back (boolean)
   * Output: void
   * Processing: Tab or Shift+Tab in a code box (shiftLines), as typed text, so the browser's undo knows about it and the box's input listeners run. Typing many lines takes the browser seconds, so those are put in at once; the browser's undo then starts again from there.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function tabKey(area, unit, back) {
    const { value } = area, change = shiftLines(value, area.selectionStart, area.selectionEnd, unit, back)
    if (!change) return
    const { from, to, text, a, b } = change, typed = text.split('\n').length <= TYPED_LINES
    if (typed) {
      area.setSelectionRange(from, to)
      if (text) document.execCommand('insertText', false, text)
      else document.execCommand('delete')
    } else area.value = value.slice(0, from) + text + value.slice(to)
    area.setSelectionRange(a, b)
    if (!typed) area.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertReplacementText' }))
  }

  const api = { NOT_TEXT, isText, indentUnit, shiftLines, tabKey }
  if (typeof module === 'object' && module.exports) module.exports = api
  if (root) root.PlovaneEditing = api
})(typeof window !== 'undefined' ? window : globalThis)
