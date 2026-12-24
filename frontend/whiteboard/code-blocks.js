/*
Input: A file's text (split into lines) and its language (from the path)
Output: The import block at the top of the file, an outline of its functions and classes with line ranges,
  and, for functions over 25 lines, labelled blocks to fold
Processing: Pure text scanning, no parser: Python by indentation (skipping triple-quoted strings), JavaScript,
  TypeScript and C/C++ by matching braces with a scanner that skips strings, template literals, comments and
  regex literals. A long function is cut where a top-level statement of its body follows a blank line or starts
  a comment; each block is titled by the comment above it, or else by a short verb-object phrase made from its
  first statement ("Fetch rows", "Loop over items"). TypeScript interfaces, enums, namespaces and object types get
  their own kinds; a line over ~1,000 characters is clipped for the reader (clipLine). Also the reader's windowing
  (readerRows, rowAt, rowOfLine, windowRange) and syntax scanning (scanLine, lineStates). code-view.js draws the
  reader from these, and node tests load the module through module.exports.
Run: node frontend/whiteboard/tests/code-blocks.test.js; node frontend/whiteboard/tests/code-window.test.js
Changed by: Claude Code
Date: 2026-12-22
*/
(function (root) {
  'use strict';

  const LANGUAGES = { py: 'python', pyi: 'python', js: 'javascript', jsx: 'javascript', mjs: 'javascript', cjs: 'javascript',
    ts: 'typescript', tsx: 'typescript', mts: 'typescript', cts: 'typescript', c: 'cpp', cc: 'cpp', cpp: 'cpp', h: 'cpp', hpp: 'cpp', ino: 'cpp', cu: 'cpp' };
  const LONG = 25          // a function longer than this many lines is split into blocks
  const MIN_BLOCK = 3      // blocks with fewer non-blank lines join the block before them
  const MAX_TITLE = 56

  /**
   * Input: path (string)
   * Output: 'python' | 'javascript' | 'typescript' | 'cpp' | 'text'
   */
  function languageOf(path) {
    return LANGUAGES[(String(path || '').split('/').pop().split('.').pop() || '').toLowerCase()] || 'text';
  }

  // How to colour the files languageOf calls text, by their ending or whole name: 'hash' for # comments, 'data' for none.
  const COLOURS = { java: 'java', kt: 'kotlin', kts: 'kotlin', swift: 'swift', m: 'objc', mm: 'objc', css: 'css', scss: 'scss', sass: 'scss', less: 'scss',
    html: 'html', htm: 'html', xml: 'html', svg: 'html', vue: 'html', svelte: 'html', sql: 'sql', lua: 'sql', json: 'data', plo: 'data', ini: 'ini', cfg: 'ini', php: 'php', toml: 'toml',
    ...Object.fromEntries('yaml yml sh bash zsh fish rb conf env properties r pl ex exs jl cmake mk ps1 graphql gql dockerfile makefile gemfile rakefile gitignore dockerignore plc'.split(' ').map(e => [e, 'hash'])),
    ...Object.fromEntries('go rs cs dart scala groovy gradle proto glsl wgsl zig sol jsonc json5'.split(' ').map(e => [e, 'clike'])) };
  // What starts a comment in each (line, also: to the end of the line, block: until its closing mark). Others: // and /* */.
  const COMMENTS = { python: { line: '#' }, text: {}, data: {}, hash: { line: '#', apart: true }, css: { block: ['/*', '*/'] }, scss: { line: '//', apart: true, block: ['/*', '*/'] },
    html: { block: ['<!--', '-->'] }, sql: { line: '--', block: ['/*', '*/'] }, toml: { line: '#', apart: true }, ini: { line: ';', also: '#', apart: true }, php: { line: '//', also: '#', block: ['/*', '*/'] } };
  const C_COMMENTS = { line: '//', block: ['/*', '*/'] };
  const PROSE = new Set(['text', 'data', 'hash', 'toml', 'ini', 'css', 'scss', 'html']);  // an apostrophe after a letter is not the start of a string here

  /**
   * Input: path (string)
   * Output: string: the language scanLine colours a file as: its own when languageOf knows it, else by its ending
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function colourOf(path) {
    const known = languageOf(path);
    return known !== 'text' ? known : COLOURS[(String(path || '').split('/').pop().split('.').pop() || '').toLowerCase()] || 'text';
  }

  // The file's badge, the same text and colour as the cards' language icon (open-view.js LANG_ICON), so the reader's
  // header shows "Py" or "JS" rather than a glyph too small to read.
  const BADGES = { python: ['Py', '#9CC8FF'], javascript: ['JS', '#FFF07A'], typescript: ['TS', '#8EC5FF'], cpp: ['C+', '#A9C7FF'] };
  const OTHER_BADGES = { css: ['#', '#D3BCFF'], scss: ['#', '#D3BCFF'], html: ['<>', '#FFB899'], htm: ['<>', '#FFB899'], md: ['¶', '#E4E4EA'],
    json: ['{}', '#B8F2C8'], sh: ['$', '#C8F5A0'], bash: ['$', '#C8F5A0'], yml: ['Y', '#E4E4EA'], yaml: ['Y', '#E4E4EA'], toml: ['T', '#E4E4EA'],
    java: ['Jv', '#FFC79A'], kt: ['Kt', '#D9C2FF'], kts: ['Kt', '#D9C2FF'], swift: ['Sw', '#FFB3A3'], m: ['M', '#B5D3FF'], mm: ['M', '#B5D3FF'] };

  /**
   * Input: path (string)
   * Output: {text, color}: the file's short language badge ("Py", "JS", "#" for CSS); a plain "≡" for any other file
   */
  function fileBadge(path) {
    const ext = (String(path || '').split('/').pop().split('.').pop() || '').toLowerCase();
    const [text, color] = BADGES[languageOf(path)] || OTHER_BADGES[ext] || ['≡', '#E4E4EA'];
    return { text, color };
  }

  const indentOf = line => { const m = /^[ \t]*/.exec(line)[0]; return m.replace(/\t/g, '    ').length; };
  const isBlank = line => !line || !line.trim();
  const cLike = language => language === 'javascript' || language === 'typescript' || language === 'cpp';

  /**
   * Input: trimmed line (string), language
   * Output: true when the line is only a comment (or part of a block comment)
   */
  function isComment(t, language) {
    if (language === 'python') return t.startsWith('#');
    return t.startsWith('//') || t.startsWith('/*') || t.startsWith('*') || t.startsWith('*/');
  }

  // -- Python: which lines start inside a triple-quoted string ----------------------------------
  function pythonStringLines(lines) {
    const inside = new Array(lines.length).fill(false);
    let open = null;
    lines.forEach((line, i) => {
      inside[i] = open !== null;
      let at = 0;
      for (;;) {
        if (open) {
          const end = line.indexOf(open, at);
          if (end < 0) break;
          open = null; at = end + 3;
        } else {
          const hash = line.indexOf('#', at), a = line.indexOf('"""', at), b = line.indexOf("'''", at);
          const next = [a, b].filter(x => x >= 0).sort((x, y) => x - y)[0];
          if (next === undefined || (hash >= 0 && hash < next && !/["']/.test(line.slice(at, hash)))) break;
          open = line.substr(next, 3); at = next + 3;
        }
      }
    });
    return inside;
  }

  // -- C-like: brace pairs and the depth each line starts at --------------------------------------
  /**
   * Input: lines (string[]), language
   * Output: { depth: number[] (brace depth at each line start), parens: number[] (same for parentheses), braces: [{ line, depth, paren, close }] }
   * Processing: One pass over the text that skips strings, template literals (with ${} inside), comments and
   *   regex literals, so braces in them don't count.
   */
  function scanBraces(lines, language) {
    const depth = [], parens = [], braces = [], stack = [];
    let brace = 0, paren = 0, mode = null, quote = '', templates = [], prev = '';
    const regexAfter = /[(,=:[!&|?{};+\-*%<>~^]$/;
    for (let i = 0; i < lines.length; i++) {
      depth.push(brace); parens.push(paren);
      const line = lines[i];
      if (mode === 'line') mode = null;
      for (let j = 0; j < line.length; j++) {
        const c = line[j], n = line[j + 1];
        if (mode === 'block') { const e = line.indexOf('*/', j); if (e < 0) break; mode = null; j = e + 1; continue; } // jump to the comment's end
        if (mode === 'string') { if (c === '\\') j++; else if (c === quote) { mode = null; prev = 'x'; } continue; }
        if (mode === 'regex') { if (c === '\\') j++; else if (c === '[') mode = 'class'; else if (c === '/') { mode = null; prev = 'x'; } continue; }
        if (mode === 'class') { if (c === '\\') j++; else if (c === ']') mode = 'regex'; continue; }
        if (mode === 'template') {
          if (c === '\\') j++;
          else if (c === '`') { mode = null; prev = 'x'; }
          else if (c === '$' && n === '{') { templates.push(brace); brace++; stack.push({ line: i, depth: brace - 1, paren, template: true }); mode = null; j++; }
          continue;
        }
        if (c === '/' && n === '/') { mode = 'line'; break; }
        if (c === '/' && n === '*') { mode = 'block'; j++; continue; }
        if (c === '"' || c === "'") { mode = 'string'; quote = c; continue; }
        if (c === '`' && language !== 'cpp') { mode = 'template'; continue; }
        if (c === '/' && language !== 'cpp' && (prev === '' || regexAfter.test(prev) || /\b(return|typeof|case|in|of)$/.test(line.slice(0, j).trimEnd()))) { mode = 'regex'; continue; }
        if (c === '{') { stack.push({ line: i, depth: brace, paren }); brace++; }
        else if (c === '}') {
          if (templates.length && templates[templates.length - 1] === brace - 1) { templates.pop(); brace--; stack.pop(); mode = 'template'; continue; }
          brace = Math.max(0, brace - 1);
          const open = stack.pop();
          if (open && !open.template) braces.push({ line: open.line, depth: open.depth, paren: open.paren, close: i });
        }
        else if (c === '(') paren++;
        else if (c === ')') paren = Math.max(0, paren - 1);
        if (c !== ' ' && c !== '\t' && c !== '\r') prev = c; // a char test, not /\s/ per character (a third of the scan on a 61,000-line file)
      }
      if (mode === 'string') mode = null; // unterminated quote: don't run on
    }
    return { depth, parens, braces };
  }

  // -- Imports at the top ------------------------------------------------------------------------
  /**
   * Input: lines (string[]), language
   * Output: { start, end, count } (1-based, inclusive) for the run of imports at the top of the file, or null
   * Processing: Skips a shebang, a module docstring or header comment, 'use strict' and blank lines; then takes
   *   import statements (multi-line ones whole), allowing blank lines and comments between them.
   */
  function importRange(lines, language) {
    if (language === 'text') return null;
    let i = 0, start = -1, end = -1, count = 0;
    const n = lines.length;
    while (i < n) {
      const t = lines[i].trim();
      if (!t || isComment(t, language) || (i === 0 && t.startsWith('#!'))) {
        if (language !== 'python' && t.startsWith('/*') && !t.includes('*/')) { while (i < n && !lines[i].includes('*/')) i++; }
        i++; continue;
      }
      if (language === 'python' && start < 0 && /^[rbuRBU]?("""|''')/.test(t)) { // module docstring
        const q = t.match(/("""|''')/)[1];
        if (t.indexOf(q, t.indexOf(q) + 3) < 0) { i++; while (i < n && !lines[i].includes(q)) i++; }
        i++; continue;
      }
      if (language !== 'python' && /^['"]use (strict|client|server)['"];?$/.test(t)) { i++; continue; }
      if (language === 'cpp' && /^#\s*(pragma|ifndef|define)\b/.test(t) && start < 0) { i++; continue; }
      const last = importEnd(lines, i, language);
      if (last < 0) break;
      if (start < 0) start = i;
      count++; end = last; i = last + 1;
    }
    return count ? { start: start + 1, end: end + 1, count } : null;
  }

  /**
   * Input: lines (string[]), language
   * Output: { start, end, text } (1-based) for the comment or docstring that opens the file, or null
   * Processing: A Python module docstring, a leading block comment, or a run of line comments (after a shebang
   *   and blank lines); text is its first sentence (or its Processing: line), for the folded row.
   */
  function headerRange(lines, language) {
    if (language === 'text') return null;
    let i = 0;
    while (i < lines.length && (isBlank(lines[i]) || (i === 0 && lines[i].startsWith('#!')))) i++;
    if (i >= lines.length) return null;
    const t = lines[i].trim(), start = i;
    let end = -1;
    if (language === 'python' && /^[rbuRBU]?("""|''')/.test(t)) {
      const q = t.match(/("""|''')/)[1];
      end = t.indexOf(q, t.indexOf(q) + 3) >= 0 ? i : lines.findIndex((l, j) => j > i && l.includes(q));
    } else if (language !== 'python' && t.startsWith('/*')) {
      end = lines.findIndex((l, j) => j >= i && l.includes('*/'));
    } else if (isComment(t, language)) {
      end = i;
      while (end + 1 < lines.length && lines[end + 1].trim() && isComment(lines[end + 1].trim(), language)) end++;
    }
    if (end < 0) return null;
    const body = lines.slice(start, end + 1).map(l => l.trim().replace(/^[rbuRBU]?("""|''')|("""|''')$|^\/\*+|\*\/$|^\*|^\/\/+|^#+/g, '').trim()).filter(Boolean);
    const first = body.find(l => !/^(Input|Output|Run|Changed by|Date):/i.test(l)) || body[0] || '';
    const processing = body.join(' ').match(/Processing:\s*(.+?)(?=\s+(?:Changed by|Date|Run|Input|Output):|$)/);
    return { start: start + 1, end: end + 1, text: commentTitle(processing ? processing[1] : first) || first.slice(0, MAX_TITLE) };
  }

  // Last line (0-based) of the import statement starting at line i, or -1 when it isn't one.
  function importEnd(lines, i, language) {
    const t = lines[i].trim();
    const scanTo = (test, limit = 60) => { for (let j = i; j < Math.min(lines.length, i + limit); j++) if (test(lines[j], j)) return j; return -1; };
    if (language === 'python') {
      if (!/^(import\s+\w|from\s+[\w.]+\s+import\b)/.test(t)) return -1;
      if (/\(\s*(#.*)?$/.test(t) && !t.includes(')')) return scanTo(l => l.includes(')'));
      if (t.endsWith('\\')) return scanTo(l => !l.trimEnd().endsWith('\\'));
      return i;
    }
    if (language === 'cpp') return /^#\s*include\b|^using\s+namespace\b|^import\s/.test(t) ? i : -1;
    if (/^import\s*['"]/.test(t)) return i;
    if (/^import\s+[\w$]+\s*=\s*require\(/.test(t)) return i;
    if (/^(import|export)\b/.test(t)) {
      if (/^export\b/.test(t) && !/^export\s+(\*|\{|type\s+\{)/.test(t)) return -1;
      if (/^import\s*\(/.test(t)) return -1; // dynamic import()
      if (/\bfrom\s*['"]/.test(t)) return i;
      if (!/^export/.test(t) && !/[{]/.test(t) && !/\bfrom\b/.test(t) && /;$/.test(t)) return -1;
      return scanTo(l => /\bfrom\s*['"]/.test(l), 80);
    }
    if (/^(const|let|var)\s/.test(t)) {
      if (/=\s*require\s*\(/.test(t) || /=\s*await\s+import\s*\(/.test(t)) return /^(const|let|var)\s*\{/.test(t) && !t.includes('}') ? -1 : i;
      if (/^(const|let|var)\s*\{[^}]*$/.test(t)) { const j = scanTo(l => /\}\s*=/.test(l), 40); return j >= 0 && /=\s*require\s*\(/.test(lines[j]) ? j : -1; }
      return -1;
    }
    if (/^require\s*\(/.test(t)) return i;
    return -1;
  }

  // -- Outline -----------------------------------------------------------------------------------
  // Only functions and methods hold statements to cut into blocks; classes, interfaces, enums, namespaces and types don't.
  const CODE_KINDS = new Set(['function', 'method']);
  const NOT_METHOD = new Set(['if', 'for', 'while', 'switch', 'catch', 'return', 'function', 'with', 'else', 'do', 'try', 'new', 'typeof', 'await', 'super', 'constructor_']);

  /**
   * Input: lines (string[]), language
   * Output: [{ name, kind: 'function'|'method'|'class'|'interface'|'enum'|'namespace'|'type', start, head, bodyStart, end,
   *   depth, parent }] (1-based lines; interface, enum, namespace and type come from TypeScript, enum and namespace from C++;
   *   start includes decorators; bodyStart is the first line after the signature)
   */
  function outline(lines, language) {
    if (language === 'python') return outlinePython(lines);
    if (cLike(language)) return outlineBraced(lines, language);
    return [];
  }

  function outlinePython(lines) {
    const strings = pythonStringLines(lines), items = [];
    for (let i = 0; i < lines.length; i++) {
      if (strings[i]) continue;
      const m = /^(\s*)(?:async\s+)?(def|class)\s+([A-Za-z_]\w*)/.exec(lines[i]);
      if (!m) continue;
      const indent = indentOf(m[1]);
      let start = i;
      while (start > 0 && /^\s*@/.test(lines[start - 1]) && indentOf(lines[start - 1]) === indent) start--;
      // The signature ends at the first line where the brackets are closed and it ends with ':'.
      let headEnd = i, open = 0;
      for (let j = i; j < Math.min(lines.length, i + 40); j++) {
        const code = lines[j].replace(/(["'])(?:\\.|(?!\1).)*\1/g, '""').replace(/#.*$/, '');
        for (const c of code) { if ('([{'.includes(c)) open++; else if (')]}'.includes(c)) open--; }
        headEnd = j;
        if (open <= 0 && /:\s*$/.test(code.trimEnd())) break;
      }
      let end = headEnd;
      for (let j = headEnd + 1; j < lines.length; j++) {
        if (isBlank(lines[j])) continue;
        if (!strings[j] && indentOf(lines[j]) <= indent && !/^\s*#/.test(lines[j])) break;
        if (/^\s*#/.test(lines[j]) && indentOf(lines[j]) <= indent) continue; // a comment at this level belongs to what follows
        end = j;
      }
      items.push({ name: m[3], kind: m[2] === 'class' ? 'class' : 'function', start: start + 1, head: i + 1, bodyStart: headEnd + 2, end: end + 1, indent });
    }
    return nest(items);
  }

  const QUOTED_CALL = /^[\w$.]+\s*\(\s*['"`]/; // cheap test before the two callback patterns, which backtrack on long lines
  function outlineBraced(lines, language) {
    const { depth, parens, braces } = scanBraces(lines, language), items = [];
    const byLine = new Map();
    braces.forEach(b => { if (!byLine.has(b.line)) byLine.set(b.line, []); byLine.get(b.line).push(b); });
    const classAt = []; // open classes: { depth (brace depth inside), end }
    for (let i = 0; i < lines.length; i++) {
      while (classAt.length && classAt[classAt.length - 1].end < i + 1) classAt.pop();
      const t = lines[i].trim();
      if (!t || isComment(t, language)) continue;
      let m, name = null, kind = 'function', arrow = false, callback = false;
      const inClassBody = classAt.length && depth[i] === classAt[classAt.length - 1].depth;
      if ((m = /^(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:abstract\s+)?(class|interface|struct)\s+([A-Za-z_$][\w$]*)/.exec(t))) { name = m[2]; kind = m[1] === 'interface' ? 'interface' : 'class'; }
      // TypeScript namespaces (a dotted name, not a quoted `declare module "x"` wrapper), enums and object type aliases.
      else if (language === 'typescript' && (m = /^(?:export\s+)?(?:declare\s+)?(?:namespace|module)\s+([A-Za-z_$][\w$.]*)\s*\{?\s*$/.exec(t))) { name = m[1]; kind = 'namespace'; }
      else if (language !== 'javascript' && (m = /^(?:export\s+)?(?:declare\s+)?(?:const\s+)?enum\s+(?:class\s+|struct\s+)?([A-Za-z_$][\w$]*)/.exec(t))) { name = m[1]; kind = 'enum'; }
      else if (language === 'typescript' && (m = /^(?:export\s+)?(?:declare\s+)?type\s+([A-Za-z_$][\w$]*)\s*(?:<[^=]*>)?\s*=\s*\{\s*$/.exec(t))) { name = m[1]; kind = 'type'; }
      else if (language === 'cpp' && (m = /^(?:template\s*<[^>]*>\s*)?(class|struct|namespace)\s+([A-Za-z_]\w*)/.exec(t))) { name = m[2]; kind = m[1] === 'namespace' ? 'namespace' : 'class'; }
      else if ((m = /^(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)/.exec(t))) name = m[1];
      else if ((m = /^(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?(?:function\b|\(|[A-Za-z_$][\w$]*\s*=>|<)/.exec(t))) { name = m[1]; arrow = true; }
      else if ((m = /^(?:module\.)?exports\.([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?(?:function\b|\(|[A-Za-z_$][\w$]*\s*=>)/.exec(t))) { name = m[1]; arrow = true; }
      else if (inClassBody && (m = /^(?:(?:public|private|protected|static|async|readonly|override|abstract|get|set|virtual|inline)\s+)*\*?(#?[A-Za-z_$][\w$]*)\s*(?:<[^>()]*>)?\s*(?:=\s*(?:async\s+)?)?\(/.exec(t)) && !NOT_METHOD.has(m[1])) { name = m[1]; kind = 'method'; }
      else if (language === 'cpp' && !t.endsWith(';') && (m = /^(?:[\w:<>,*&~]+\s+)+\**&?([A-Za-z_~][\w:~]*)\s*\([^;]*$/.exec(t)) && !NOT_METHOD.has(m[1])) name = m[1].split('::').pop();
      // A named callback whose body opens on this line: el.addEventListener('click', e => {  /  app.get('/users', (req, res) => {
      else if (language !== 'cpp' && QUOTED_CALL.test(t) && (m = /^(?:[\w$]+\.)*([\w$]+)\s*\(\s*['"`]([^'"`]{1,40})['"`]\s*,\s*(?:async\s+)?(?:function\s*\w*\s*\([^)]*\)|\([^)]*\)|[\w$]+)\s*=>?\s*\{\s*$/.exec(t))) {
        name = /^(add|on|once)?EventListener$|^on(ce)?$/i.test(m[1]) || m[1] === 'addEventListener' ? `on ${m[2]}` : `${m[1]} ${m[2]}`; callback = true;
      }
      else if (language !== 'cpp' && QUOTED_CALL.test(t) && (m = /^(?:[\w$]+\.)*([\w$]+)\s*\(\s*['"`]([^'"`]{1,40})['"`]\s*,\s*(?:async\s+)?function\s*\*?\s*\(/.exec(t))) { name = `${m[1]} ${m[2]}`; callback = true; }
      if (!name) continue;
      // Header text up to the body brace: the first brace at this depth outside parentheses (inside the call's for a callback).
      const parenAt = parens[i] + (callback ? 1 : 0);
      let body = null;
      for (let j = i; j < Math.min(lines.length, i + 12) && !body; j++) {
        body = (byLine.get(j) || []).find(b => b.depth === depth[i] && b.paren === parenAt) || null;
        // A header ending in ';' with its brackets closed has no body (a TypeScript overload or declaration): the brace on
        // a later line belongs to the next definition.
        if (!body && /;\s*$/.test(lines[j].trim()) && (j > i || (parens[j + 1] ?? parens[j]) <= parens[i])) break;
      }
      const header = lines.slice(i, body ? body.line + 1 : i + 1).join(' ');
      if (arrow && !/=>|function\b/.test(header)) { if (!/=>/.test(lines.slice(i, i + 4).join(' '))) continue; body = null; }
      if (body && arrow) {
        // A brace-less arrow (x => ({...}) or x => value) has no body brace right after =>.
        const after = lines.slice(i, body.line + 1).join('\n');
        const arrowAt = after.lastIndexOf('=>');
        if (arrowAt >= 0 && !/^\s*\{/.test(after.slice(arrowAt + 2))) body = null;
      }
      if (!body && kind === 'method') continue;
      let end;
      if (body) end = body.close;
      else if (arrow) { // ends with its statement: the line before the next line at this indent or less
        end = i;
        for (let j = i + 1; j < lines.length; j++) { if (isBlank(lines[j])) continue; if (indentOf(lines[j]) <= indentOf(lines[i]) && !/^[)\]}]/.test(lines[j].trim())) break; end = j; }
      } else continue;
      const item = { name, kind, start: i + 1, head: i + 1, bodyStart: (body ? body.line : i) + 2, end: end + 1, indent: indentOf(lines[i]) };
      items.push(item);
      if ((kind === 'class' || kind === 'interface') && body) classAt.push({ depth: depth[i] + 1, end: end + 1 });
    }
    return nest(items);
  }

  // Sort by start and give each item its depth and enclosing item; methods are functions directly inside a class.
  function nest(items) {
    items.sort((a, b) => a.start - b.start || b.end - a.end);
    const stack = [];
    items.forEach(item => {
      while (stack.length && stack[stack.length - 1].end < item.start) stack.pop();
      const parent = stack[stack.length - 1] || null;
      item.depth = stack.length;
      item.parent = parent ? parent.name : null;
      if (parent && parent.kind === 'class' && item.kind === 'function') item.kind = 'method';
      stack.push(item);
    });
    return items;
  }

  // -- Blocks inside long functions -----------------------------------------------------------------
  /**
   * Input: lines (string[]), item (from outline), language, long (optional line count, default 25)
   * Output: [{ start, end, title, from: 'comment'|'code' }] (1-based, inclusive), or [] when the function is short
   *   or has no place to cut
   */
  function splitBlocks(lines, item, language, long = LONG) {
    if (!CODE_KINDS.has(item.kind) || item.end - item.start + 1 <= long) return [];
    const strings = language === 'python' ? pythonStringLines(lines) : null;
    let first = item.bodyStart - 1;                         // 0-based
    const last = item.end - 1 - (cLike(language) ? 1 : 0)   // the closing brace isn't part of a block
    while (first <= last && isBlank(lines[first])) first++;
    if (language === 'python' && first <= last && /^\s*[rbuRBU]?("""|''')/.test(lines[first])) { // skip the docstring
      const q = lines[first].match(/("""|''')/)[1], t = lines[first].trim();
      if (t.indexOf(q, t.indexOf(q) + 3) < 0) { first++; while (first <= last && !lines[first].includes(q)) first++; }
      first++;
      while (first <= last && isBlank(lines[first])) first++;
    }
    if (first > last) return [];
    const base = indentOf(lines[first]);
    const cuts = [first];
    for (let j = first + 1; j <= last; j++) {
      const line = lines[j];
      if (isBlank(line) || indentOf(line) !== base || (strings && strings[j])) continue;
      const t = line.trim(), prev = lines[j - 1];
      if (/^[)\]}]/.test(t) || /^(else|elif|except|finally|catch|case|default)\b/.test(t) || /^\}?\s*(else|catch|finally)\b/.test(t)) continue;
      const comment = isComment(t, language) && !t.startsWith('*');
      if (isBlank(prev) || (comment && !isComment((prev || '').trim(), language))) cuts.push(j);
    }
    const chunks = cuts.map((s, k) => ({ start: s, end: k + 1 < cuts.length ? cuts[k + 1] - 1 : last }));
    // Small chunks join the one before them (or, for the first, the one after it).
    const merged = [];
    for (const c of chunks) {
      const size = lines.slice(c.start, c.end + 1).filter(l => !isBlank(l)).length;
      if (merged.length && size < MIN_BLOCK && !startsWithComment(lines, c.start, language)) merged[merged.length - 1].end = c.end;
      else merged.push({ ...c });
    }
    if (merged.length > 1) {
      const head = merged[0];
      if (lines.slice(head.start, head.end + 1).filter(l => !isBlank(l)).length < MIN_BLOCK && !startsWithComment(lines, merged[1].start, language)) { merged[1].start = head.start; merged.shift(); }
    }
    if (merged.length < 2) return [];
    return merged.map(c => {
      let end = c.end;
      while (end > c.start && isBlank(lines[end])) end--;
      const { title, from } = titleFor(lines.slice(c.start, end + 1), language);
      return { start: c.start + 1, end: end + 1, title, from, indent: base };
    });
  }
  const startsWithComment = (lines, i, language) => isComment((lines[i] || '').trim(), language);

  /**
   * Input: lines of one block (string[]), language
   * Output: { title, from } — the comment above the code when there is a useful one, else a phrase from the code
   */
  function titleFor(blockLines, language) {
    const comment = [];
    let k = 0;
    while (k < blockLines.length && (isBlank(blockLines[k]) || isComment(blockLines[k].trim(), language))) {
      if (!isBlank(blockLines[k])) comment.push(blockLines[k].trim());
      k++;
    }
    const fromComment = commentTitle(comment.join(' '));
    if (fromComment) return { title: fromComment, from: 'comment' };
    const statements = blockLines.slice(k).map(l => l.trim()).filter(t => t && !isComment(t, language));
    // "i = 0" says little: name the block by what follows it.
    const lead = /^(?:(?:const|let|var)\s+)?[\w$]{1,2}\s*=\s*(-?\d+|''|""|\[\]|\{\}|None|null|0)\s*;?$/.test(statements[0] || '') && statements.length > 1 ? 1 : 0;
    return { title: phrase(statements[lead] || '', statements.slice(lead + 1)), from: 'code' };
  }

  /**
   * Input: text of a comment (string)
   * Output: a short title from it, or '' when the comment is a linter directive, a divider or a note like TODO
   */
  function commentTitle(text) {
    // A structured header ("Input: … Output: … Processing: …"): the Processing/Purpose line says what the code does.
    const field = /\b(?:Processing|Purpose|Does|Summary|What):\s*(.+?)(?=\s+(?:#+|\/\/+|\*)?\s*(?:Changed by|Date|Input|Output|Returns?|Args|Run):|$)/.exec(String(text || ''));
    if (field) text = field[1];
    else if (/^\s*(#+|\/\/+|\/\*+|\*+)?\s*(Input|Output|Args|Arguments|Returns?|Params?|Parameters|Changed by|Date|@param|@returns?)\b:?/i.test(String(text || ''))) return '';
    let t = String(text || '').replace(/^\s*(#+|\/\/+|\/\*+|\*+)\s*/, '').replace(/\s*(#+|\/\/+|\*\/|\/\*+|\s\*+)\s*/g, ' ').replace(/\*\/\s*$/, '').trim();
    t = t.replace(/^[-=*_~#\s]+|[-=*_~#\s]+$/g, '').trim();
    if (!t || /^(eslint|noqa|type:|pylint|prettier|@ts-|istanbul|pragma|fmt:|TODO\b|FIXME\b|XXX\b|HACK\b)/i.test(t) || !/[A-Za-z]{2}/.test(t)) return '';
    t = t.replace(/^(step\s*\d+[:.)]\s*|\d+[.)]\s+)/i, '');
    const sentence = t.split(/(?<=[a-z0-9)][a-z0-9)])[.;:](?:\s|$)/)[0].trim();
    t = sentence || t;
    if (t.length > MAX_TITLE) t = t.slice(0, MAX_TITLE).replace(/\s+\S*$/, '') + '…';
    return t[0].toUpperCase() + t.slice(1);
  }

  // -- Verb-object phrases from code ------------------------------------------------------------------
  const SKIP_WORDS = new Set(['self', 'this', 'cls', 'super', 'window', 'document', 'await', 'async']);
  const VERB_MAP = { loads: 'parse', dumps: 'serialize', len: 'count', print: 'print', append: 'add to', push: 'add to', extend: 'add to', add: 'add to',
    unshift: 'add to', insert: 'insert into', pop: 'take from', remove: 'remove from', splice: 'remove from', setdefault: 'fill in', json: 'read JSON from',
    log: 'log', info: 'log', debug: 'log', warn: 'log', warning: 'log', error: 'log', format: 'format', join: 'join', split: 'split', strip: 'trim', trim: 'trim',
    emit: 'emit', send: 'send', write: 'write', read: 'read', open: 'open', close: 'close', commit: 'commit', execute: 'run', exec: 'run', run: 'run', then: 'then handle', sleep: 'wait', fetch: 'fetch' };
  const BUILDERS = new Set(['list', 'dict', 'set', 'tuple', 'str', 'int', 'float', 'bool', 'sorted', 'frozenset', 'bytes', 'String', 'Number', 'Boolean', 'Array', 'Object', 'from', 'of']);
  const LOGGERS = new Set(['console', 'logger', 'log', 'logging']);

  /**
   * Input: identifier (string), e.g. "fetchUserRows" or "self.user_rows"
   * Output: lower-case words ("fetch user rows", "user rows")
   */
  function words(identifier) {
    return String(identifier || '').replace(/^[#_$]+/, '').split(/[.\s]+/).filter(p => p && !SKIP_WORDS.has(p))
      .map(p => p.replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2').replace(/[_$]+/g, ' ').trim())
      .join(' ').split(/\s+/).filter(Boolean).map(w => (/^[A-Z0-9]{2,}$/.test(w) ? w : w.toLowerCase())).join(' ');
  }
  const cap = s => { s = String(s || '').trim().replace(/\s+/g, ' '); const w = s.split(' '); s = w.slice(0, 6).join(' '); return s ? s[0].toUpperCase() + s.slice(1) : s; };
  const lastPart = expr => { const m = String(expr || '').match(/([A-Za-z_$#][\w$]*)\s*$/); return m ? m[1] : ''; };
  // The thing an expression is about: "self.items" -> items, "range(len(rows))" -> rows, "Object.keys(cfg)" -> cfg.
  function subject(expr) {
    let e = String(expr || '').trim().replace(/^(await|new|not|typeof)\s+/, '').replace(/^[!(\s]+/, '');
    for (let k = 0; k < 3; k++) {
      const m = /^(?:[\w$.]+\.)?(range|len|enumerate|sorted|reversed|list|zip|keys|values|items|entries|Object\.(?:keys|values|entries)|Array\.from|iter)\s*\(\s*(.*)$/.exec(e);
      if (!m) break;
      e = m[2];
    }
    const m = /^([A-Za-z_$#][\w$.]*)/.exec(e);
    if (!m) return '';
    let parts = m[1].split('.').filter(p => !SKIP_WORDS.has(p) && !['length', 'size', 'items', 'keys', 'values', 'entries'].includes(p));
    return words(parts.slice(-2).join('.'));
  }

  /**
   * Input: first statement of a block (string), the statements after it (string[], for try:)
   * Output: a short verb-object phrase, capitalised
   */
  function phrase(statement, rest = []) {
    let s = String(statement || '').trim().replace(/[;{:]\s*$/, '').trim();
    s = s.replace(/^(export\s+|await\s+|yield\s+|return\s+await\s+(?=\S))/, m => (/^return/.test(m) ? 'return ' : ''));
    let m;
    if (!s) return 'Code';
    if (/^(try)\b/.test(s)) { const next = rest.find(t => !/^[{}]$/.test(t)); return next ? `Try to ${phrase(next).replace(/^\w/, c => c.toLowerCase())}` : 'Try'; }
    if ((m = /^return\b\s*(.*)$/.exec(s))) {
      const what = m[1].trim();
      if (!what || /^(None|null|undefined|void 0)$/.test(what)) return 'Return early';
      if (/^(True|False|true|false)$/.test(what)) return `Return ${what.toLowerCase()}`;
      const call = /^(?:new\s+)?([\w$.]+)\s*\(/.exec(what);
      if (call) return cap(`Return ${words(lastPart(call[1]))}`.trim());
      if (/^[[{(]/.test(what)) return 'Return the result';
      return cap(`Return ${subject(what) || 'the result'}`);
    }
    if ((m = /^(raise|throw)\s+(?:new\s+)?([\w$.]+)?/.exec(s))) return cap(`${m[1] === 'raise' ? 'Raise' : 'Throw'} ${m[2] ? lastPart(m[2]) : 'error'}`);
    if ((m = /^(?:\}\s*)?(?:if|elif|else\s+if|unless)\b\s*\(?\s*(.*)$/.exec(s))) {
      const cond = m[1].replace(/\)\s*$/, '');
      const subj = subject(cond.replace(/^(not\s+|!+)/, '')) || 'condition';
      if (/^(not\s|!)/.test(cond) || /\bis\s+None\b|==+\s*(null|undefined|None)\b|\.length\s*===?\s*0/.test(cond)) return cap(`Handle missing ${subj}`);
      if (/\bisinstance\s*\(/.test(cond)) return cap(`Check type of ${subject(cond.replace(/^.*isinstance\s*\(\s*/, ''))}`);
      return cap(`Check ${subj}`);
    }
    if ((m = /^for\s+(?:await\s+)?\(?\s*(?:const|let|var|auto|[\w:<>]+\s+)?\s*([^)]*?)\s+(?:in|of|:)\s+(.+?)\)?$/.exec(s))) return cap(`Loop over ${subject(m[2]) || 'items'}`);
    if ((m = /^for\s*\(\s*[^;]*;\s*[^;]*?<=?\s*([^;]+);/.exec(s))) return cap(`Loop over ${subject(m[1]) || 'items'}`);
    if (/^for\b/.test(s)) return 'Loop';
    if ((m = /^while\s*\(?\s*(.*?)\)?$/.exec(s))) return /^(True|true|1)$/.test(m[1]) ? 'Repeat until done' : cap(`Repeat while ${subject(m[1].replace(/^(not\s+|!+)/, '')) || 'needed'}`);
    if ((m = /^(?:async\s+)?with\s+(.+?)(?:\s+as\s+([\w$]+))?$/.exec(s))) {
      const call = /^([\w$.]+)\s*\(\s*([^,)]*)/.exec(m[1]);
      if (call) return callPhrase(call[1], call[2], m[2] || '');
      return cap(`Use ${subject(m[1])}`);
    }
    if ((m = /^(?:switch|match)\s*\(?\s*(.*?)\)?$/.exec(s))) return cap(`Choose by ${subject(m[1]) || 'value'}`);
    if ((m = /^(?:async\s+)?(?:def|function\*?|class)\s+([\w$]+)/.exec(s))) return cap(`Define ${words(m[1])}`);
    if ((m = /^(?:const|let|var)\s+([\w$]+)\s*=\s*(?:async\s+)?(?:\([^)]*\)|[\w$]+)\s*=>/.exec(s))) return cap(`Define ${words(m[1])}`);
    if (/^(del|delete)\s/.test(s)) return cap(`Remove ${subject(s.replace(/^(del|delete)\s+/, ''))}`);
    if (/^(assert)\b/.test(s)) return cap(`Check ${subject(s.replace(/^assert\s+(not\s+)?/, '')) || 'assumption'}`);
    if (/^(pass|continue|break)$/.test(s)) return cap(s === 'pass' ? 'Do nothing' : s === 'break' ? 'Stop the loop' : 'Skip to next');
    if (/^(global|nonlocal)\s/.test(s)) return 'Use shared state';
    // Assignment: target = value (with declarations, type annotations, augmented operators and destructuring).
    if ((m = /^(?:(?:const|let|var|final|auto|static)\s+)?(?:[\w$<>,\[\]\s:*&]+?\s+)?([\w$.\[\]'"]+|\{[^}]*\}|\[[^\]]*\]|[\w$]+(?:\s*,\s*[\w$]+)+)\s*(?::\s*[^=]+?)?\s*([+\-*/|&]?=)(?!=)\s*(.+)$/.exec(s))) {
      const [, target, op, valueRaw] = m;
      const value = valueRaw.replace(/^(await|yield)\s+/, '').trim();
      const tw = /^[{[]/.test(target) || target.includes(',') ? '' : words(target.replace(/\[.*$/, ''));
      if (op !== '=') return cap(`${op === '+=' ? 'Add to' : 'Update'} ${tw || 'value'}`);
      if (/^[{[]/.test(target) || target.includes(',')) {
        const call = /^(?:new\s+)?([\w$.]+)\s*\(\s*([^,)]*)/.exec(value);
        return call ? callPhrase(call[1], call[2], '') : cap(`Unpack ${subject(value) || 'values'}`);
      }
      if (/^(\[\s*\]|\{\s*\}|\(\s*\)|set\(\)|dict\(\)|list\(\)|new\s+(Map|Set|Array|Object)\(\s*\)|""|''|0|None|null|undefined|\[\]|\{\})$/.test(value)) return cap(`Start ${tw || 'value'}`);
      const call = /^(?:new\s+)?([\w$.]+)\s*(?:<[^>]*>)?\s*\(\s*([^,)]*)/.exec(value);
      if (call && BUILDERS.has(lastPart(call[1]))) return cap(`Build ${tw}`);
      if (call) {
        if (/^new\s/.test(value) || /^[A-Z]/.test(lastPart(call[1]))) return cap(`Create ${tw || words(lastPart(call[1]))}`);
        return callPhrase(call[1], call[2], tw);
      }
      if (/^[[{(]/.test(value) || /^f?["'`]/.test(value) || /^-?\d/.test(value)) return cap(`Set ${tw}`);
      if (/^[\w$.]+$/.test(value) && subject(value) && tw.length <= 2) return cap(`Get ${subject(value)}`);
      if (/^[\w$.]+$/.test(value) && subject(value) && subject(value) !== tw) return cap(`Set ${tw} from ${subject(value)}`);
      return cap(`${/[-+*/%]|\b(and|or|if)\b|&&|\|\||\?/.test(value) ? 'Work out' : 'Set'} ${tw}`);
    }
    if ((m = /^(?:new\s+)?([\w$.]+)\s*(?:<[^>]*>)?\s*\(\s*([^,)]*)/.exec(s))) return callPhrase(m[1], m[2], '');
    if ((m = /^@?([\w$.]+)/.exec(s))) return cap(words(m[1]).split(' ').slice(0, 4).join(' ') || 'Code');
    return 'Code';
  }

  // "self.db.fetch_rows" -> "Fetch rows"; "json.loads(text)" -> "Parse text"; "items.append(x)" -> "Add to items".
  function callPhrase(callee, firstArg, target) {
    const parts = String(callee).split('.'), name = parts[parts.length - 1], owner = parts.slice(0, -1).filter(p => !SKIP_WORDS.has(p));
    const ownerWords = owner.length ? words(owner[owner.length - 1]) : '';
    if (LOGGERS.has(parts[0]) || (owner.length && LOGGERS.has(owner[owner.length - 1]))) return 'Log progress';
    const nameWords = words(name).split(' ').filter(Boolean);
    const arg = subject(firstArg);
    if (target && target.length <= 2 && arg) target = ''; // "with open(path) as f": the path says more than f
    const mapped = VERB_MAP[name] || VERB_MAP[name.toLowerCase()];
    if (mapped) {
      const object = /to$|from$|into$/.test(mapped) ? (ownerWords || target || arg) : (target || arg || ownerWords);
      return cap(`${mapped} ${object}`.trim());
    }
    if (nameWords.length >= 2) return cap(nameWords.join(' '));
    return cap(`${nameWords[0] || 'call'} ${target || arg || ownerWords}`.trim());
  }

  // -- Labelled doc comments above a definition ----------------------------------------------------
  const DOC_LABEL = /^(Input|Output|Processing|Changed by|Date|Run)\s*:\s*(.*)$/i;
  const RULER = /^[-=*_~#/\s]{3,}$|^[-=]{2,}\s.*\s[-=]{2,}$/;

  // The text of one comment line without its marker ("# ", "// ", " * ", "/**", "*/").
  const commentText = line => line.trim().replace(/^(#+|\/\/+|\/\*+|\*+(?!\/))\s?/, '').replace(/\s*\*+\/\s*$/, '').trim();

  /**
   * Input: lines (string[]), language, items (optional, the outline)
   * Output: [{ start, end, def, indent, text, fields }] (1-based) — one entry per definition that has the repo's
   *   labelled comment right above it (# Input: / # Output: / # Processing: / # Changed by: / # Date:, or the same
   *   as // lines or a /** … *\/ block); text is the Processing line (joined across continuation lines), else the
   *   unlabelled lead-in, else the Output line; fields maps lowercased label -> value
   * Processing: For each outline item, walk up from the line above it (decorators are already in item.start) over
   *   one run of line comments, or one block comment ending there; keep it when at least two labels appear and one
   *   of them is Input, Output or Processing. A divider line at the top of the run is left out of the fold.
   */
  function docComments(lines, language, items) {
    if (language === 'text') return [];
    items = items || outline(lines, language);
    const strings = language === 'python' ? pythonStringLines(lines) : null;
    const lineComment = i => {
      const t = (lines[i] || '').trim();
      if (strings && strings[i]) return false;
      return language === 'python' ? t.startsWith('#') && !t.startsWith('#!') : t.startsWith('//');
    };
    const out = [], used = new Set();
    for (const item of items) {
      const end = item.start - 2;
      if (end < 0 || used.has(end)) continue;
      const above = lines[end].trim();
      let start = -1;
      if (cLike(language) && above.endsWith('*/')) {
        for (let j = end; j >= Math.max(0, end - 80); j--) {
          const t = lines[j].trim();
          if (t.startsWith('/*')) { start = j; break; }
          if (j < end && t.includes('*/')) break; // the end of an earlier comment: this one has no opening here
        }
      } else if (lineComment(end)) {
        start = end;
        while (start > 0 && lineComment(start - 1)) start--;
        while (start < end && RULER.test(commentText(lines[start]))) start++;
      }
      if (start < 0) continue;
      const fields = {}, intro = [];
      let current = null, labels = 0;
      for (let j = start; j <= end; j++) {
        const t = commentText(lines[j]), m = DOC_LABEL.exec(t);
        if (m) { current = m[1].toLowerCase(); fields[current] = m[2].trim(); labels++; }
        else if (!t) current = null;
        else if (current) fields[current] = (fields[current] + ' ' + t).trim();
        else intro.push(t);
      }
      if (labels < 2 || !('processing' in fields || 'input' in fields || 'output' in fields)) continue;
      const text = (fields.processing || intro.join(' ') || fields.output || '').replace(/\s+/g, ' ').replace(/\.$/, '');
      out.push({ start: start + 1, end: end + 1, def: item.start, indent: indentOf(lines[start]), text, fields });
      used.add(end);
    }
    return out.sort((a, b) => a.start - b.start);
  }

  /**
   * Input: lines (string[]), language, long (optional)
   * Output: { imports, header, items, blocks, docs } — everything the reader needs in one call; blocks is a list of
   *   { start, end, title, from, fn } for every function over `long` lines, sorted by start; a long function
   *   nested in a split one gets its own blocks, each inside one block of its parent
   */
  function analyse(lines, language, long = LONG) {
    const imports = importRange(lines, language), header = headerRange(lines, language), items = outline(lines, language), blocks = [];
    // A long function inside a split one is split too: its blocks nest inside one block of its parent.
    let open = []; // blocks that may still hold a later item (items come in start order, so ended ones never do)
    for (const item of items) {
      if (!CODE_KINDS.has(item.kind)) continue;
      const parts = splitBlocks(lines, item, language, long);
      if (!parts.length) continue;
      open = open.filter(b => b.end >= item.start);
      const inside = open.filter(b => b.start <= item.start && item.end <= b.end);
      if (inside.every(b => parts.every(p => b.start <= p.start && p.end <= b.end))) parts.forEach(p => { const b = { ...p, fn: item.name }; blocks.push(b); open.push(b) });
    }
    blocks.sort((a, b) => a.start - b.start || b.end - a.end);
    return { imports, header, items, blocks, docs: docComments(lines, language, items) };
  }

  // -- Very long lines -----------------------------------------------------------------------------
  const LONG_LINE = 1000  // characters: about seven wrapped rows in the reader
  /**
   * Input: text (one line), limit (optional, default LONG_LINE)
   * Output: { head, hidden }: the line itself and 0 when it fits; otherwise its first ~limit characters, cut after a space,
   *   comma, semicolon or bracket in the last eighth when there is one, and how many characters are left out
   * Processing: A minified bundle is often one 300 KB line; drawn whole it wraps into ~2,000 rows that take 250 ms
   *   frames to scroll past, so the reader shows its start and a button for the rest.
   */
  function clipLine(text, limit = LONG_LINE) {
    text = String(text ?? '');
    if (text.length <= limit + limit / 4) return { head: text, hidden: 0 };
    let cut = limit;
    for (let i = limit; i > limit - limit / 8; i--) if (' ,;)}]'.includes(text[i - 1])) { cut = i; break; }
    return { head: text.slice(0, cut), hidden: text.length - cut };
  }

  // -- Syntax tokens (the reader's colours) ----------------------------------------------------------
  const TRIPLE = /[rbuf]{0,2}("{3}|'{3})/iy, STRING = /"(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?|`(?:\\.|[^`\\])*`?/y;
  // The text of a JavaScript template string up to its end, its next ${ or the line's end, and a regular expression (its quotes, backticks and slashes are not code).
  const TEMPLATE = /(?:\\.|\$(?!\{)|[^`\\$])*/y, REGEX = /\/(?![*\/])(?:\\.|\[(?:\\.|[^\]\\])*\]|[^\/\\[])+\/[a-z]*/y, BEFORE_REGEX = /(?:^|[(,=:[!&|?{;*%~^]|=>|(?:^|[^+])\+|(?:^|[^-])-|\b(?:return|typeof|case|in|of|do|else))\s*$/;
  // A JSX tag closed on its own line, and the text after it up to the next tag or {value}, where quotes and slashes are only text.
  const TAG = /<(?:[A-Za-z][\w.:-]*(?:\s+[\w:-]+(?:=(?:"[^"]*"|'[^']*'|\{[^{}]*\}))?)*\s*\/?|\/[A-Za-z][\w.:-]*\s*|\/?)>/y, TAG_TEXT = /[^<{}]+(?=<[\/A-Za-z>]|\{)/y;
  // The attributes of a page's <script> or <style>: one that is not JavaScript, a style sheet that is not plain CSS, and the end of the tag.
  const OTHER_SCRIPT = /\btype\s*=\s*["']?(?!module|text\/(?:java|ecma)script|application\/(?:java|ecma)script|text\/css)[\w/]/i, SCSS = /\blang\s*=\s*["']?(?:scss|sass|less)\b/i, TAG_END = /^(?:"[^"]*"|'[^']*'|[^>"'])*>/;
  const NUMBER = /\d[\w.]*/y, WORD = /[A-Za-z_]\w*/y, CALL = /\s*\(/y, DIRECTIVE = /#\s*\w+/y;
  const at = (re, text, i) => { re.lastIndex = i; const m = re.exec(text); return m ? m[0] : null; };

  /**
   * Input: line (string), quote (string: three quotes), from (number)
   * Output: number (where they close the string, or -1)
   * Processing: The first three quotes not written with a backslash before them.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function tripleEnd(line, quote, from) {
    for (let i = line.indexOf(quote, from); i >= 0; i = line.indexOf(quote, i + 1)) {
      let slashes = 0;
      while (i - slashes > from && line[i - slashes - 1] === '\\') slashes++;
      if (slashes % 2 === 0) return i;
    }
    return -1;
  }

  /**
   * Input: as scanLine
   * Output: none; emit sees the whole line in order
   * Processing: scanLine for a web page: what is inside <script> and <style> is read as JavaScript and CSS (SCSS when it says so),
   *   the rest as HTML. state.inner says which of them the line's end is inside, and state.tag what an opening tag that goes on
   *   in the next line will open. A tag in a comment opens nothing.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function scanPage(line, state, emit) {
    // What a tag with these attributes opens; "other" is a script that is not JavaScript.
    const opens = (now, text) => now === 'javascript' ? OTHER_SCRIPT.test(text) ? 'other' : now : now === 'css' && SCSS.test(text) ? 'scss' : now;
    const enter = (what, text) => { delete state.tag; if (what !== 'other' && !/\/>?$/.test(text)) state.inner = what; };
    let i = 0;
    while (i < line.length || (i === 0 && !line)) {
      const rest = line.slice(i);
      if (state.inner) {
        const end = rest.search(state.inner === 'javascript' ? /<\/script/i : /<\/style/i);
        scanPlain(end < 0 ? rest : rest.slice(0, end), state.inner, state, emit);
        if (end < 0) return;
        state.block = false; state.triple = null; delete state.nest; delete state.inner; i += end;
        // The closing tag itself is HTML, so step over it before looking for the next one.
        scanPlain(line.slice(i, i + 2), 'html', state, emit); i += 2; continue;
      }
      if (state.tag) {
        const part = TAG_END.exec(rest)?.[0];
        scanPlain(part || rest, 'html', state, emit);
        state.tag = opens(state.tag, part || rest);
        if (!part) return;
        i += part.length; enter(state.tag, part); continue;
      }
      const tag = /<(script|style)\b([^>]*)(>|$)/i.exec(rest);
      if (!tag) return scanPlain(rest, 'html', state, emit);
      const stop = tag.index + tag[0].length, what = opens(tag[1].toLowerCase() === 'style' ? 'css' : 'javascript', tag[2]);
      scanPlain(rest.slice(0, stop), 'html', state, emit); i += stop;
      if (state.block) continue;
      if (tag[3]) enter(what, tag[2]); else state.tag = what;
    }
  }

  /**
   * Input: line (string), language ('python', 'javascript', 'cpp', 'java', 'objc', 'text', ..., from colourOf), state ({ block, triple, inner, tag, nest },
   *   changed in place: inside a block comment or a string of several lines (Python's triple quotes, a JavaScript template)
   *   at the line's end, inside which part of a web page or the opening tag of one, and the brackets open in each ${ of a template), emit (optional
   *   (cls, text) callback: cls is 'cm', 'str', 'num', 'kw' (a C preprocessor directive), 'id', 'call' (a name before
   *   '(') or '' for anything else)
   * Output: none; emit sees the whole line in order
   * Processing: One left-to-right pass with sticky regexes (no slicing). Without emit it only carries the state, which
   *   the reader runs over the lines above the visible window so a comment opened off screen still colours.
   *   What starts a comment depends on the language (COMMENTS); "apart" ones only after a space, so a web address
   *   in a style sheet or a # inside a YAML word is not one.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function scanLine(line, language, state, emit) {
    if (language === 'html') scanPage(line, state, emit); else scanPlain(line, language, state, emit);
  }

  /**
   * Input: as scanLine
   * Output: none; emit sees the whole line in order
   * Processing: scanLine for a line that is all in one language.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function scanPlain(line, language, state, emit) {
    const script = language === 'javascript' || language === 'typescript';
    const python = language === 'python', triples = python || language === 'toml', escapes = language === 'hash', marks = COMMENTS[language] || C_COMMENTS, prose = PROSE.has(language);
    const directives = language === 'cpp' || language === 'objc', n = line.length;
    let i = 0, m, depth = 0, textAt = -1;  // the JSX tags open on this line, and where the text after the last one starts
    const out = emit || (() => {});
    while (i < n) {
      const opens = !state.block && !state.triple && marks.block && line.startsWith(marks.block[0], i);
      if (state.block || opens) { // the opening mark is stepped over first: "/*/" does not close itself
        const close = marks.block ? marks.block[1] : '*/', end = line.indexOf(close, opens ? i + marks.block[0].length : i), stop = end < 0 ? n : end + close.length;
        out('cm', line.slice(i, stop)); i = stop;
        state.block = end < 0;
        continue;
      }
      if (state.triple === '`') { // inside a JavaScript template string; ${...} in it is code again, which can hold another one
        let rest = at(TEMPLATE, line, i) || '';
        if (line.startsWith('${', i + rest.length)) { rest += '${'; state.triple = null; (state.nest ||= []).push(0); }
        else if (line[i + rest.length] === '`') { rest += '`'; state.triple = null; }
        else rest = line.slice(i);
        out('str', rest); i += rest.length;
        continue;
      }
      if (state.triple) { // inside a Python triple-quoted string (docstrings)
        const end = tripleEnd(line, state.triple, i), stop = end < 0 ? n : end + 3;
        out('str', line.slice(i, stop)); i = stop;
        if (end >= 0) state.triple = null;
        continue;
      }
      const c = line[i];
      if (i === textAt && depth > 0 && (m = at(TAG_TEXT, line, i)) && !(m[0] === '(' && line[i + m.length] === '{')) { out('', m); i += m.length; continue; }
      if (triples && (m = at(TRIPLE, line, i)) && !(i > 0 && /\w/.test(line[i - 1]))) {
        const q = m.slice(-3), close = tripleEnd(line, q, i + m.length);
        if (close < 0) { state.triple = q; out('str', line.slice(i)); return; }
        out('str', line.slice(i, close + 3)); i = close + 3; continue;
      }
      if (marks.line && (line.startsWith(marks.line, i) || marks.also && line.startsWith(marks.also, i) && line[i + 1] !== '[') && !(marks.apart && i && !/[\s;(]/.test(line[i - 1]))) { out('cm', line.slice(i)); return; }
      if (directives && c === '#' && !line.slice(0, i).trim() && (m = at(DIRECTIVE, line, i))) { out('kw', m); i += m.length; continue; }
      if (script && state.nest && (c === '{' || c === '}')) {
        const last = state.nest.length - 1;
        if (c === '{') state.nest[last]++;
        else if (state.nest[last]) state.nest[last]--;
        else { state.nest.pop(); if (!last) delete state.nest; state.triple = '`'; out('str', c); i++; continue; }
      }
      if (escapes && c === '\\') { out('', line.slice(i, i + 2)); i += 2; continue; }
      if (script && c === '<' && !(i && /[\w$)\]]/.test(line[i - 1])) && (m = at(TAG, line, i))) { depth += m[1] === '/' ? -1 : m.endsWith('/>') ? 0 : 1; textAt = i + m.length; }
      if (script && c === '}' && depth > 0) textAt = i + 1;
      if (script && c === '`') { state.triple = '`'; out('str', c); i++; continue; }
      if (script && c === '/' && BEFORE_REGEX.test(line.slice(0, i)) && (m = at(REGEX, line, i))) { out('str', m); i += m.length; continue; }
      if ((c === '"' || c === "'" || c === '`') && !(prose && i && /\w/.test(line[i - 1])) && (m = at(STRING, line, i))) { out('str', m); i += m.length; continue; }
      if (c >= '0' && c <= '9') { m = at(NUMBER, line, i); out('num', m); i += m.length; continue; }
      if ((m = at(WORD, line, i))) {
        if (emit) emit(at(CALL, line, i + m.length) !== null ? 'call' : 'id', m);
        i += m.length; continue;
      }
      out('', c); i++;
    }
  }

  // State codes for lineStates: 0 plain, 1 inside /* */, 2 inside """, 3 inside ''', 4 inside a JavaScript template; plus 8 inside a page's
  // <script>, 16 inside its <style>, 24 inside a style sheet in SCSS; 32, 64, 96 and 128 inside the opening tag of one of those or of another script. 255: inside a ${ of a template, kept whole in cache.deep.
  const INNER = ['javascript', 'css', 'scss', 'other'];
  const encode = s => s.nest ? 255 : (s.block ? 1 : s.triple === '"""' ? 2 : s.triple === "'''" ? 3 : s.triple === '`' ? 4 : 0) + 8 * (INNER.indexOf(s.inner) + 1) + 32 * (INNER.indexOf(s.tag) + 1);
  const decode = code => ({ block: (code & 7) === 1, triple: [null, null, '"""', "'''", '`'][code & 7], ...(code & 24 ? { inner: INNER[(code >> 3 & 3) - 1] } : {}), ...(code > 31 ? { tag: INNER[(code >> 5) - 1] } : {}) });

  /**
   * Input: cache (from lineStates.create), line (0-based line index already scanned)
   * Output: a state of its own for the start of that line, free to change
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function stateAt(cache, line) {
    const deep = cache.states[line] === 255 && cache.deep.get(line);
    return deep ? { ...deep, nest: [...deep.nest] } : decode(cache.states[line]);
  }

  /**
   * Input: cache ({ states: Uint8Array(lines + 1), done }, from lineStates.create), lines (string[]), language,
   *   upTo (0-based line index), colour (optional (line) => bool: false for a line drawn without colours, which
   *   then doesn't move the state; default every line)
   * Output: the state ({ block, triple }) at the start of line upTo
   * Processing: Carries the state forward from the last line already done, so scrolling down costs only the
   *   lines between; jumping to the end of a 60,000-line file scans it once (about 50 ms).
   */
  function lineStates(cache, lines, language, upTo, colour) {
    upTo = Math.max(0, Math.min(upTo, lines.length));
    if (cache.done < upTo) {
      const state = stateAt(cache, cache.done);
      for (let k = cache.done; k < upTo; k++) {
        const text = lines[k];
        if (!colour || colour(text)) scanLine(text, language, state);
        cache.states[k + 1] = encode(state);
        if (state.nest) (cache.deep ||= new Map()).set(k + 1, { ...state, nest: [...state.nest] });
      }
      cache.done = upTo;
    }
    return stateAt(cache, upTo);
  }
  lineStates.create = count => ({ states: new Uint8Array(count + 1), done: 0 });

  // -- Reader windowing ---------------------------------------------------------------------------------
  /**
   * Input: count (lines in the file), folds ([{ start, end }] sorted outer first, from the reader), isOpen (fold) => bool,
   *   lineHeight (line number) => px, headHeight (fold) => px
   * Output: { length, line: Int32Array (the line each row shows, or for a fold's head row its first line), head:
   *   Int32Array (fold index + 1 for a head row, else 0), top: Float64Array(length + 1) (each row's top in px; top[length]
   *   is the total height) }
   * Processing: The rows the reader would draw, flat: a fold's head row, then (when it is open) its lines; a closed
   *   fold skips to its end, with every fold inside it. The reader draws only the rows in view (fixed heights, so a
   *   row's top is a sum), which keeps a 60,000-line file at about a hundred rows in the page.
   */
  function readerRows(count, folds, isOpen, lineHeight, headHeight) {
    const line = new Int32Array(count + folds.length), head = new Int32Array(count + folds.length), top = new Float64Array(count + folds.length + 1);
    let r = 0, y = 0, next = 0;
    for (let n = 1; n <= count; n++) {
      let skipTo = 0;
      while (next < folds.length && folds[next].start <= n) {
        const fold = folds[next];
        if (fold.start === n && !skipTo) {
          line[r] = n; head[r] = next + 1; top[r] = y; y += headHeight(fold); r++;
          if (!isOpen(fold)) skipTo = fold.end;
        }
        next++;
      }
      if (skipTo) {
        while (next < folds.length && folds[next].start <= skipTo) next++; // folds inside a closed fold
        n = Math.max(n, skipTo);
        continue;
      }
      line[r] = n; head[r] = 0; top[r] = y; y += lineHeight(n); r++;
    }
    top[r] = y;
    return { length: r, line: line.subarray(0, r), head: head.subarray(0, r), top: top.subarray(0, r + 1) };
  }

  /**
   * Input: rows (from readerRows), y (px from the top of the code)
   * Output: the index of the row at y (the first or last row past either end), or -1 when there are no rows
   */
  function rowAt(rows, y) {
    if (!rows.length) return -1;
    let lo = 0, hi = rows.length - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (rows.top[mid] <= y) lo = mid; else hi = mid - 1; }
    return lo;
  }

  /**
   * Input: rows, line (1-based)
   * Output: the index of the row that draws the line, or -1 when a closed fold hides it
   */
  function rowOfLine(rows, line) {
    let lo = 0, hi = rows.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (rows.line[mid] < line) lo = mid + 1; else hi = mid; }
    while (lo < rows.length && rows.line[lo] === line && rows.head[lo]) lo++;
    return lo < rows.length && rows.line[lo] === line && !rows.head[lo] ? lo : -1;
  }

  /**
   * Input: rows, scrollY (px from the top of the code to the top of the view), height (view height, px), overscan
   *   (extra rows drawn above and below, default 30)
   * Output: { from, to }: the rows to draw, to exclusive
   */
  function windowRange(rows, scrollY, height, overscan = 30) {
    if (!rows.length) return { from: 0, to: 0 };
    const first = rowAt(rows, Math.max(0, scrollY)), last = rowAt(rows, Math.max(0, scrollY + height));
    return { from: Math.max(0, first - overscan), to: Math.min(rows.length, last + 1 + overscan) };
  }

  const api = { languageOf, colourOf, clipLine, LONG_LINE, fileBadge, importRange, headerRange, outline, splitBlocks, titleFor, commentTitle, phrase, words, docComments, analyse, LONG,
    scanLine, lineStates, readerRows, rowAt, rowOfLine, windowRange };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneCodeBlocks = api;
})(typeof window !== 'undefined' ? window : globalThis);
