/*
Input: A file block being zoomed into, and GET code/functions?path=… for it ({items: [{name, kind, sig, lines, doc,
  members}], calls: [{from, to, count}], text})
Output: The last zoom level, explaining how the file works: one card per top-level function or class (a class holds
  its method cards), callers placed before the functions they call, entry points marked "▶" with why (exported,
  registered, run as a script, used by N other files), "calls" arrows between them; double-clicking a function card
  opens the code reader at its line
Processing: buildLevel turns the reply into virtual blocks (meta.virtual, meta.fnview) parented to the file block, so
  whiteboard.js draws and zooms them like any other level. Each level is ordered callers first with layout.js's
  layers (whiteboard.js pours a function level into rows in that order) and a level with more than 12 cards keeps its
  entry points loose and gathers the rest by who calls them ("Helpers of main", "Shared helpers", "Private
  helpers"; gatherLevel). A file that is one class (most Java, Kotlin, Objective-C and Swift files) shows that class's
  methods as its own level. Each card's summary is the Processing line of the comment just
  above it, else its docstring's first sentence, else its first statement's verb-object phrase (Java/Objective-C
  forms included: new X, [self setY:], typed declarations; one-line guards passed over), else none
  (never the name echoed back). Objective-C selectors of several parts show their first part. Calls become one arrow per
  caller and callee pair; arrows.js merges them ("3 calls") when they climb to the same class or group card.
  Doc markup (``x``, :func:`x`, **x**) is taken out of summaries. Pure functions are exported for node tests; the browser part fetches each file once (again after 30 s, and as soon as
  its text changed: a change event, or a look every few seconds at the files on screen) and redraws.
Changed by: Claude Code
Date: 2026-12-24
*/
(function (root) {
  'use strict';

  const MAX_CARDS = 12;
  const STALE_MS = 30000;
  const COMMENT = /^\s*(#|\/\/|\/\*|\*|--|@)/;   // comment lines (and Python decorators) just above a definition

  // Input: name (string)  Output: string  Processing: A phrase from a name: buildLevel -> "Build level", load_file -> "Load file".
  const phraseOf = name => {
    const words = String(name || '').replace(/^[_#$]+/, '').replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2')
      .split(/[\s_\-$]+/).filter(Boolean).map(w => (/^[A-Z0-9]+$/.test(w) && w.length > 1 ? w : w.toLowerCase()));
    if (!words.length) return '';
    return words[0][0].toUpperCase() + words[0].slice(1) + (words.length > 1 ? ' ' + words.slice(1).join(' ') : '');
  };

  // Input: text (string)  Output: string  Processing: Doc markup taken out for a card: ``x``, `x`, :func:`~a.b` (-> b), **x**,
  //   [label](url) (-> label), ruler runs (-----); a card shows plain words, never reST or Markdown punctuation.
  const plainText = text => String(text || '')
    .replace(/:[\w.+-]+:`~?([^`<]*?)(?:\s*<[^>]*>)?`/g, (m, x) => (/^~/.test(m.split('`')[1]) ? x.split('.').pop() : x))
    .replace(/``([^`]+)``/g, '$1').replace(/`([^`]+)`_{0,2}/g, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')   // not __x__: that is a dunder name (__init__)
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/\s*[-=~#*_]{3,}\s*/g, ' ')   // a "-- Syntax colours -----" ruler keeps its words only
    .replace(/\s+/g, ' ').trim().replace(/^[-=~#*_]{2,}\s+|\s+[-=~#*_]{2,}$/g, '');

  // Input: text (string), max (number, default 90)  Output: string  Processing: A summary short enough for a card: past max
  //   characters it ends at its first sentence, else at the last "; ", ": ", " — " or " (" before max outside brackets
  //   (or the last ", " when that comes more than 15 characters later), keeping at least 30 and dropping a dangling
  //   "then"/"or", else at a word with "…"; a card a third of the screen wide shows about 90 characters in four lines.
  const oneLine = (text, max = 90) => {
    const t = String(text || '').trim();
    if (t.length <= max) return t;
    const first = t.split(/(?<=[.!?])\s/)[0].replace(/[.\s]+$/, '');
    if (first.length <= max && first.length >= 30) return first;
    const head = t.slice(0, max + 1), open = i => (head.slice(0, i).match(/\(/g) || []).length - (head.slice(0, i).match(/\)/g) || []).length
      || (head.slice(0, i).match(/"/g) || []).length % 2;   // inside brackets or quotes
    // Input: i (number: where the boundary starts)  Output: string  Processing: The text before it, without a dangling "then" / "or" or comma.
    const before = i => t.slice(0, i).replace(/[\s,;:—-]+$/, '').replace(/\s+(?:then|or|and|but|so|both|with|the|a|an)$/i, '').replace(/[\s,;:—-]+$/, '');
    const at = re => { for (let i = head.length - 2; i >= 30; i--) if (re.test(head.slice(i, i + 3)) && open(i) === 0 && before(i).length >= 30) return i; return -1 };
    const strong = at(/^(; |: | — | \()/), comma = at(/^, /);   // never inside brackets: "imports (Python, Go)" stays whole
    const cut = strong >= 0 && (comma < 0 || comma - strong <= 15) ? strong : comma;   // a strong stop unless a comma comes well after it
    if (cut >= 0) return before(cut);
    return head.replace(/\s+\S*$/, '') + '…';
  };

  // Input: text (string)  Output: string  Processing: The first sentence of a doc line, without a trailing full stop.
  const firstSentence = text => String(text || '').trim().split(/(?<=[.!?])\s/)[0].replace(/[.\s]+$/, '');

  // Verbs a call's name can start with: self._stream.write(x) -> "Writes stream".
  const VERBS = new Set(('get set load save read write parse format escape render build create make convert check validate find fetch ' +
    'compute calculate generate normalize resolve merge compare sort filter extract encode decode compile transform serialize register ' +
    'handle send run start stop open close update delete remove add apply wrap retry hash sign verify split join strip trim clean copy ' +
    'move list collect download upload install print show draw measure detect sanitize quote flatten clone emit dispatch schedule track ' +
    'watch scan search query fill pad truncate tokenize highlight connect encrypt decrypt compress replace insert append wait poll pipe ' +
    'ensure prepare process sync dump inspect walk visit lookup locate call invoke echo raise throw push pop flush reset clear init ' +
    'setup emit attach detach bind unbind lock unlock release acquire yield return log warn notify listen serve style wrap prompt ' +
    'confirm launch pause edit iterate enter exit request respond resume refresh restore store cache count select pick').split(' '));
  // A typed declaration's type and name, so its value reads like any other: "final Bundle b = ", "NSString *s = ",
  // "List<String> xs = ", "int n = ", "auto x = ".
  const TYPED = /^(?:(?:final|static|const|auto|__block|__weak|__strong)\s+)*(?:[A-Z][\w$.]*(?:<[^=;]*>)?(?:\[\])*|int|long|double|float|short|char|bool|BOOL|NSInteger|NSUInteger|CGFloat|size_t)(?:\s+|\s*\*\s*)[A-Za-z_$][\w$]*\s*=(?!=)\s*/;
  // Input: text (string: one statement)  Output: boolean  Processing: Lines that say nothing about what a function does:
  //   one-line guards ("if (!x) return;", "if not x: return None", "guard let x = y else { return }") and MACRO(…) lines.
  const passOver = text => /^(?:if\s*\(.*\)\s*\{?\s*(?:return|throw)\b[^{]*\}?\s*;?$|if\b[^:]*:\s*(?:return|raise)\b.*$|guard\b.*\belse\s*\{.*\}\s*$|[A-Z][A-Z0-9_]{2,}\s*\(.*\)\s*;?$)/.test(String(text || ''));
  const KEYWORDS = /^(if|elif|else|for|while|switch|try|catch|except|finally|with|do|case|default|import|from|assert|del|global|nonlocal|pass|break|continue)\b/;

  // Input: name (string)  Output: string[]  Processing: A code name as lower-case words: _getCachePath -> get, cache, path.
  const wordsOf = name => String(name || '').replace(/^[_#$]+|[_$]+$/g, '').replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2').split(/[\s_\-$.]+/).filter(Boolean).map(w => w.toLowerCase());

  // Input: verb (string)  Output: string  Processing: The verb in the third person: get -> Gets, fetch -> Fetches, apply -> Applies.
  const thirdPerson = verb => {
    const v = /(s|sh|ch|x|z|o)$/.test(verb) ? verb + 'es' : /[^aeiou]y$/.test(verb) ? verb.slice(0, -1) + 'ies' : verb + 's';
    return v[0].toUpperCase() + v.slice(1);
  };

  // Input: text (string), name (string)  Output: boolean  Processing: Whether a summary only repeats the name, re-cased or split ("Read" for read).
  const echoesName = (text, name) => {
    const bare = t => String(t || '').toLowerCase().replace(/\(class\)/g, '').replace(/[^a-z0-9]/g, '');
    const n = bare(name), t = bare(text);
    return !!n && (t === n || t === n + 's' || t === n + 'es' || t === '');
  };

  /**
   * Input: item ({name, kind, lines}), lines (string[]: the file's text)
   * Output: string
   * Processing: A verb-object phrase from the first statement of the body, past the signature, docstring and comments:
   *   a call whose name starts with a verb ("return self.stream.write(x)" -> "Writes stream"), "raise X" -> "Raises X",
   *   "return name" -> "Returns name", "self.x = …" / "mX = …" / "_x = …" -> "Sets x", "new File(…)" / "[X new]" ->
   *   "Creates File"; typed declarations ("Bundle b = new Bundle()", "NSString *s = [self name]") and Objective-C
   *   messages ("[self setListening:NO]" -> "Sets listening") read the same; one-line guards ("if (!x) return;") and
   *   MACRO(…) lines are passed over; "" for a class, a branch, a loop or anything else.
   */
  function statementPhrase(item, lines) {
    const start = Number(item && item.lines && item.lines[0]) || 0, end = Number(item && item.lines && item.lines[1]) || start;
    if (!Array.isArray(lines) || start < 1 || (item && item.kind === 'class')) return '';   // a class's first line is no action
    let i = start - 1, first = '';
    const head = lines[i] || '';
    if (/^\s*(async\s+)?(def|class)\b/.test(head)) {
      while (i < end && !/:\s*(#.*)?$/.test(lines[i] || '')) i++;   // a Python signature ends with ":"
      const tail = /:\s*([^#].*)$/.exec((lines[i] || '').replace(/^.*?\)\s*(->[^:]*)?/, ''));
      if (tail && tail[1].trim()) first = tail[1].trim();
      i++;
    } else {
      while (i < end && !/\{|=>/.test(lines[i] || '')) i++;
      const tail = /(?:\{|=>)\s*(.*)$/.exec(lines[i] || '');
      if (tail && tail[1].replace(/[{}\s;]/g, '')) first = tail[1].replace(/^\{\s*/, '').trim();
      i++;
    }
    for (let quote = null; !first && i < end && i < lines.length; i++) {
      const text = (lines[i] || '').trim();
      if (quote) { if (text.includes(quote)) quote = null; continue }
      const doc = /^[rbuRBU]?("""|''')/.exec(text);
      if (doc) { if (text.slice(doc[0].length).indexOf(doc[1]) < 0) quote = doc[1]; continue }
      if (!text || COMMENT.test(text) || /^['"]use \w+['"];?$/.test(text) || /^(super\b|pass$|\.\.\.$|[{}()[\];,]+$)/.test(text) || passOver(text)) continue;
      first = text;
    }
    if (passOver(first)) return '';
    if (!first || KEYWORDS.test(first)) return '';
    const own = w => w.filter(x => !['self', 'this', 'cls', 'super'].includes(x));
    let m = /^(?:raise|throw)\s+(?:new\s+)?([A-Za-z_$][\w$.]*)/.exec(first);
    if (m) return `Raises ${m[1].split('.').pop()}`;
    m = /^(?:self|this)\.([A-Za-z_$][\w$]*)\s*=[^=]/.exec(first);
    if (m) return `Sets ${wordsOf(m[1]).join(' ')}`;
    m = /^(?:m(?=[A-Z])|_(?=[A-Za-z]))([A-Za-z_$][\w$]*)\s*=[^=]/.exec(first);   // a field (mProvider, _emitter): its value's verb, else "Sets"
    const field = m ? `Sets ${wordsOf(m[1]).join(' ')}` : '';
    const expr = first.replace(/^(?:return|await|yield|const|let|var|val)\s+/, '').replace(TYPED, '').replace(/^await\s+/, '')
      .replace(/^[A-Za-z_$][\w$.]*\s*(?::[^=]+)?=(?!=)\s*(?:await\s+)?/, '');
    m = /^new\s+([A-Za-z_$][\w$.]*)\s*[(<[]/.exec(expr) || /^\[+\s*([A-Z]\w*)\s+(?:new|alloc)\b/.exec(expr);
    if (m) return `Creates ${m[1].split('.').pop()}${/^new\s+[\w$.]+\s*\[/.test(expr) ? ' array' : ''}`;
    m = /^\[\s*([A-Z]\w*)\s+([a-z]\w*)\s*\]/.exec(expr);   // [NSMutableString string], [NSDate date]: a factory
    if (m && m[1].toLowerCase().endsWith(m[2].toLowerCase())) return `Creates ${m[1]}`;
    const send = /^\[\s*([A-Za-z_][\w.]*)\s+([A-Za-z_]\w*)\s*[:\]]/.exec(expr);   // Objective-C: [receiver selector:…]
    const call = send ? [null, `${send[1]}.${send[2]}`] : /^([A-Za-z_$][\w$]*(?:\??\.[A-Za-z_$][\w$]*)*)\s*\(/.exec(expr);
    if (call) {
      const parts = call[1].split(/\??\./), method = wordsOf(parts.pop()), receiver = own(parts.map(p => wordsOf(p).join(' ')).filter(Boolean));
      if (method.length > 1 && /^(maybe|try|do)$/.test(method[0]) && VERBS.has(method[1])) method.shift();   // maybeUpdateInsets -> update insets
      if (method.length && !VERBS.has(method[0]) && /s$/.test(method[0]) && VERBS.has(method[0].slice(0, -1))) method[0] = method[0].slice(0, -1);   // dumps -> dump
      if (method.length && VERBS.has(method[0])) {
        const thing = method.length > 1 ? method.slice(1).join(' ') : receiver.slice(-1).join(' ');
        if (field && method[0] === 'get') return field;   // _emitter = [r getModule…]: what is kept matters more
        return thing ? `${thirdPerson(method[0])} ${thing}` : field;   // a bare list(x) or print() names no object
      }
      return field;
    }
    m = /^return\s+((?:self\.|this\.)?[A-Za-z_$][\w$]*|True|False|None|true|false|null|YES|NO|nil|-?\d+(?:\.\d+)?)\s*;?$/.exec(first);
    if (m && /^(True|False|None|true|false|null|YES|NO|nil|-?\d+(?:\.\d+)?)$/.test(m[1])) return `Returns ${m[1]}`;
    if (m) { const words = own(wordsOf(m[1].replace(/^(self|this)\./, ''))); return words.length ? `Returns ${words.join(' ')}` : '' }
    return field;
  }

  /**
   * Input: item ({name, kind, lines, doc}), lines (string[]: the file's text)
   * Output: string
   * Processing: The Processing line of the comment block right above the definition (a "# Processing:" line, a
   *   " * Processing:" docblock line or a one-line "// Input: … Processing: …"), else the doc's first sentence
   *   (an Input:/Output: doc line does not count), else a verb-object phrase from the first statement; a line that only
   *   repeats the name ("read -> Read") is no summary, so "" rather than an echo.
   */
  function summaryOf(item, lines) {
    const start = Number(item && item.lines && item.lines[0]) || 0, name = item && item.name;
    if (Array.isArray(lines) && start > 1) {
      for (let i = start - 2, seen = 0; i >= 0 && seen < 16; i--, seen++) {
        const text = lines[i];
        if (!COMMENT.test(text || '')) break;
        const m = /Processing:\s*(.+)$/.exec(text);
        if (m) { const out = plainText(m[1].replace(/\s*\*\/\s*$/, '')); if (out && !echoesName(out, name)) return oneLine(out) }
      }
    }
    const rawDoc = String((item && item.doc) || '').replace(/^\s*(\/\/+|#+|\/\*+|\*+)\s*/, '');   // a comment's own markers are no words
    const doc = rawDoc && !/^(Input|Output|Changed by|Date)\s*:/i.test(rawDoc) ? plainText(firstSentence(rawDoc)) : '';
    if (doc && !echoesName(doc, name)) return oneLine(doc);
    const phrase = statementPhrase(item, lines);
    return phrase && !echoesName(phrase, name) ? phrase : '';
  }

  // Input: none  Output: object|null  Processing: layout.js (window.PlovaneLayout in the browser, require in node), or null.
  const layoutApi = () => {
    if (root.PlovaneLayout) return root.PlovaneLayout;
    try { return typeof require === 'function' ? require('./layout.js') : null } catch (_) { return null }
  };

  /**
   * Input: ids (string[] in reading order), edges (Array<[caller, callee, count?]>)
   * Output: string[]
   * Processing: The ids with callers before the functions they call: layout.js's layers (cycles broken, each layer
   *   ordered to cut crossings) read top to bottom; without layout.js or past 40 cards, a topological order that keeps
   *   reading order among equals. Cards with no calls keep their reading-order place at the end of their layer.
   */
  function callerOrder(list, edges) {
    const ids = [...new Set(list)], set = new Set(ids), own = (edges || []).filter(e => set.has(e[0]) && set.has(e[1]) && e[0] !== e[1]);
    if (ids.length < 2 || !own.length) return ids.slice();
    const L = layoutApi();
    if (L && L.layers && ids.length <= 40) { try {   // layers grows fast past a few dozen cards; big sets take the plain order below
      const out = L.layers(ids, own).flat(); if (out.length === ids.length) return out } catch (_) { /* fall through */ } }
    const indeg = new Map(ids.map(id => [id, 0])), outs = new Map(ids.map(id => [id, []]));
    for (const [a, b] of own) { outs.get(a).push(b); indeg.set(b, indeg.get(b) + 1) }
    const out = [], done = new Set();
    while (out.length < ids.length) {
      const next = ids.find(id => !done.has(id) && indeg.get(id) === 0) || ids.find(id => !done.has(id));   // a cycle: next in reading order
      done.add(next); out.push(next);
      for (const b of outs.get(next)) indeg.set(b, indeg.get(b) - 1);
    }
    return out;
  }

  /**
   * Input: order (string[]), edges (Array<[caller, callee]>), cols (number), loose (boolean: full rows of cols, the
   *   last row left-aligned, as whiteboard.js's grid lays out a level holding groups or classes)
   * Output: number
   * Processing: How a level reads when poured into balanced rows of at most cols cards (as whiteboard.js lays out a
   *   level of plain function cards, last row centred) or into a loose grid: straight arrows crossing, arrows running over a third card, and, counted
   *   twice, arrows pointing back (a callee before its caller in reading order).
   */
  function gridCost(order, edges, cols, loose) {
    const n = order.length, rows = Math.ceil(n / cols), across = loose ? cols : Math.ceil(n / rows), at = new Map();
    order.forEach((id, i) => { const r = Math.floor(i / across), inRow = r < rows - 1 || loose ? across : n - r * across; at.set(id, [i % across + (across - inRow) / 2, r * 1.3, i]) });
    const segs = edges.map(([a, b]) => [at.get(a), at.get(b)]).filter(([p, q]) => p && q);
    const side = (a, b, c) => Math.sign((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]));
    let cost = 0;
    for (const [p, q] of segs) if (p[2] > q[2]) cost += 2;
    for (let i = 0; i < segs.length; i++) for (let j = i + 1; j < segs.length; j++) {
      const [a, b] = segs[i], [c, d] = segs[j];
      if (a === c || a === d || b === c || b === d) continue;
      if (side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0) cost++;
    }
    for (const [p, q] of segs) for (const c of at.values()) {
      if (c === p || c === q || side(p, q, c) !== 0) continue;
      if (Math.min(p[0], q[0]) <= c[0] && c[0] <= Math.max(p[0], q[0]) && Math.min(p[1], q[1]) <= c[1] && c[1] <= Math.max(p[1], q[1])) cost++;
    }
    return cost;
  }

  /**
   * Input: ids (string[]), edges (Array<[caller, callee]>), opts ({cols: the row length this level will most likely
   *   get, loose: it is a loose grid (gridCost), first: Set of ids to read early (entry points), deadline: Date.now() after which the search stops})
   * Output: string[]
   * Processing: Starting from callerOrder, the reading order and its reverse, swaps of any two cards while they lower
   *   gridCost summed over rows of 4, 5 and 6 (the likely row length counted three more times) plus a small charge for
   *   each entry point read late; the cheapest result wins, ties keep the earlier start. Deterministic unless a huge
   *   file runs past the deadline (then the rest keep callerOrder).
   */
  function levelOrder(ids, edges, opts) {
    const set = new Set(ids), own = (edges || []).filter(e => set.has(e[0]) && set.has(e[1]) && e[0] !== e[1]).map(e => [e[0], e[1]]);
    const first = (opts && opts.first) || new Set(), cols = opts && opts.cols, loose = !!(opts && opts.loose), late = () => opts && opts.deadline && Date.now() > opts.deadline;
    const start = callerOrder(ids, own);
    if (late() || start.length < 3 || start.length > 16 || (!own.length && !ids.some(id => first.has(id)))) return start;
    const total = o => [4, 5, 6].reduce((a, c) => a + gridCost(o, own, c, loose), 0) + (cols ? 3 * gridCost(o, own, cols, loose) : 0)
      + 0.15 * o.reduce((a, id, i) => a + (first.has(id) ? i : 0), 0);
    let best = null;
    for (const from of own.length > 40 ? [start] : [start, ids.slice(), ids.slice().reverse()]) {
      let order = from, cost = total(order);
      for (let pass = 0, better = true; better && pass < 12 && !late(); pass++) {
        better = false;
        for (let i = 0; i < order.length; i++) for (let j = i + 1; j < order.length; j++) {
          const o = order.slice(); [o[i], o[j]] = [o[j], o[i]];
          const c = total(o);
          if (c < cost - 1e-9) { cost = c; order = o; better = true }
        }
      }
      if (!best || cost < best.cost - 1e-9) best = { cost, order };
    }
    return best.order;
  }

  // Input: name (string)  Output: string  Processing: The name a card shows: an Objective-C selector of several parts keeps
  //   its first ("setCategoryWithId:actions:options:" -> "setCategoryWithId:…"), which a narrow card would otherwise cut in the middle.
  const shownName = name => (/^[A-Za-z_]\w*:(?:\w*:)+$/.test(name) ? `${name.split(':')[0]}:…` : String(name));

  // Input: reason (string: functions.py's entry)  Output: string  Processing: The reason as a short card prefix: "used by 2 other files" -> "Used by 2 files".
  const entryLabel = reason => {
    const r = String(reason || '').replace(/ other files?$/, m => (/files$/.test(m) ? ' files' : ' file'));
    return r ? r[0].toUpperCase() + r.slice(1) : '';
  };

  /**
   * Input: ids (string[]: one level's cards), edges (Array<[caller, callee]> between them), info(id) -> {name, kind,
   *   entry, public}, max (number, default 12), method (boolean: the level is a class's methods), depth (groups above),
   *   opts ({colsFor(n, leaf) -> {cols}: the likely row length, parent: the group's own name, so a group inside it is "More …"})
   * Output: unit[] ({id} or {isGroup, key, name, summary, members: unit[]}), callers first (levelOrder)
   * Processing: A level of more than max cards keeps its ways in loose (entry points first, then public functions
   *   nothing here calls, then the busiest) and gathers the rest by who calls them: "Helpers of X" (only X's calls
   *   reach them), "Shared helpers" (reached from several), "Private helpers" (_names nothing kept reaches),
   *   "More entry points", "Other functions" and "Classes". Three or more entry points registered by the same decorator (more than fit
   *   loose) become one "@x handlers" group that owns helpers like a card. As many cards stay loose as fit with the
   *   groups in max; a group of one is just its card; a helpers group still over max is gathered the same way inside,
   *   any other (nothing inside calls each other) is split into name ranges ("load – parse").
   */
  function gatherLevel(ids, edges, info, max, method, depth, opts) {
    const cap = max || MAX_CARDS, set = new Set(ids), own = (edges || []).filter(e => set.has(e[0]) && set.has(e[1]) && e[0] !== e[1]);
    const firstOf = list => new Set(list.filter(id => (info(id) || {}).entry));
    // Input: n (number), leaf (boolean: every card is a plain function)  Output: {cols, loose}  Processing: The grid this level will get.
    const shape = (n, leaf) => { const g = opts && opts.colsFor ? opts.colsFor(n, leaf) : null; return { cols: (g && g.cols) || 0, loose: !leaf } };
    const ordered = (list, es) => levelOrder(list, es, { ...shape(list.length, list.every(id => (info(id) || {}).leaf)), first: firstOf(list), deadline: opts && opts.deadline });
    if (ids.length <= cap) return ordered(ids, own).map(id => ({ id }));
    const order = callerOrder(ids, own), pos = new Map(order.map((id, i) => [id, i]));
    const outs = new Map(ids.map(id => [id, []])), callers = new Map(ids.map(id => [id, 0])), degree = new Map(ids.map(id => [id, 0]));
    for (const [a, b] of own) { outs.get(a).push(b); callers.set(b, callers.get(b) + 1); degree.set(a, degree.get(a) + 1); degree.set(b, degree.get(b) + 1) }
    const meta = id => info(id) || {};
    const nameOf = id => String(meta(id).name || id).replace(/^▶\s*/, '');
    const list = names => (names.length <= 3 ? names.join(', ') : `${names.slice(0, 3).join(', ')} and ${names.length - 3} more`);
    const word = method ? 'methods' : 'functions';
    // Entry points registered by one decorator, when there are more entries than half the room: one group each.
    const entries = order.filter(id => meta(id).entry), teams = new Map();
    if (entries.length > cap / 2 && !depth) {   // inside a group, its own members are never re-teamed
      for (const id of entries) { const m = /^registered by (@\S+)/.exec(meta(id).entry); if (m) { if (!teams.has(m[1])) teams.set(m[1], []); teams.get(m[1]).push(id) } }
      for (const [k, v] of [...teams]) if (v.length < 3) teams.delete(k);
    }
    const inTeam = new Set([...teams.values()].flat());
    const rankOf = id => (meta(id).entry ? 0 : meta(id).public && !callers.get(id) ? 1 : meta(id).public ? 2 : 3);
    const priority = ids.filter(id => !inTeam.has(id)).sort((a, b) => rankOf(a) - rankOf(b) || degree.get(b) - degree.get(a) || pos.get(a) - pos.get(b));
    // Input: kept (Set)  Output: Map(bucket key -> ids)  Processing: The cards left over, bucketed by which kept cards (or teams) reach them.
    const bucketsFor = kept => {
      const reach = new Map(), owners = [...[...kept].map(k => [k, [k]]), ...[...teams].map(([k, v]) => ['team:' + k, v])];
      for (const [key, starts] of owners) {
        const seen = new Set(starts), queue = starts.slice();
        while (queue.length) for (const b of outs.get(queue.shift())) if (!seen.has(b) && !kept.has(b) && !inTeam.has(b)) { seen.add(b); queue.push(b); if (!reach.has(b)) reach.set(b, new Set()); reach.get(b).add(key) }
      }
      const buckets = new Map();
      for (const id of order) {
        if (kept.has(id) || inTeam.has(id)) continue;
        const by = reach.get(id), m = meta(id);
        const key = by && by.size === 1 ? 'of:' + [...by][0] : by ? 'shared' : m.entry ? 'entries' : m.kind === 'class' ? 'classes' : m.public ? 'other' : 'private';
        if (!buckets.has(key)) buckets.set(key, []);
        buckets.get(key).push(id);
      }
      return buckets;
    };
    let kept = new Set(), buckets = bucketsFor(kept);
    for (let k = Math.min(cap - 1 - teams.size, priority.length); k >= 1; k--) {
      kept = new Set(priority.slice(0, k)); buckets = bucketsFor(kept);
      if (k + teams.size + buckets.size <= cap) break;
    }
    const units = [...kept].map(id => ({ id }));
    // Input: key (string), members (string[]), name (string), why (string)  Output: void  Processing: One group unit (a group of one is its card).
    // Input: cards (string[])  Output: unit[]  Processing: Cards with no calls to sort them by, as name ranges ("load–parse") of at most cap each.
    const ranges = cards => {
      const sorted = cards.slice().sort((a, b) => nameOf(a).localeCompare(nameOf(b)));
      if (sorted.length <= cap) return sorted.map(id => ({ id }));
      const parts = Math.min(cap, Math.ceil(sorted.length / cap)), size = Math.ceil(sorted.length / parts), out = [];
      for (let i = 0; i < sorted.length; i += size) {
        const part = sorted.slice(i, i + size);
        out.push(part.length === 1 ? { id: part[0] } : { isGroup: true, key: `range_${out.length}`, name: `${nameOf(part[0])} – ${nameOf(part[part.length - 1])}`, summary: list(part.map(nameOf)), members: ranges(part) });
      }
      return out;
    };
    const addGroup = (key, members, name, why) => {
      if (members.length === 1) { units.push({ id: members[0] }); return }
      const structured = /^(of:|shared|team_)/.test(key) && (depth || 0) < 4;
      const inner = members.length <= cap ? ordered(members, own).map(id => ({ id }))
        : structured ? gatherLevel(members, own, info, cap, method, (depth || 0) + 1, { ...opts, parent: name }) : ranges(members);
      units.push({ isGroup: true, key: key.replace(/[^\w-]+/g, '_'), name, summary: `${list(members.map(nameOf))}: ${why}`, members: inner, ids: members });
    };
    for (const [deco, members] of teams) addGroup('team_' + deco, members, `${deco} handlers`, `entry points registered by ${deco}`);
    for (const [key, members] of buckets) {
      const owner = key.startsWith('of:') ? key.slice(3) : null, ownerName = owner && (owner.startsWith('team:') ? `${owner.slice(5)} handlers` : nameOf(owner));
      const name = owner ? `Helpers of ${ownerName}` : { shared: 'Shared helpers', entries: 'More entry points', classes: 'Classes', other: `Other ${word}`, private: `Private ${method ? 'methods' : 'helpers'}` }[key];
      const why = owner ? `only ${ownerName} call${owner.startsWith('team:') ? '' : 's'} these` : key === 'shared' ? 'called from several cards here' : key === 'entries' ? 'more ways into this file' : key === 'private' ? 'internal, not reached from the cards here' : 'not called from this file';
      addGroup(key, members, opts && opts.parent === name ? `More ${name[0].toLowerCase()}${name.slice(1)}` : name, why);
    }
    // The level itself, callers first: a group stands for every card inside it.
    const unitOf = new Map();
    units.forEach((u, i) => (u.isGroup ? u.ids : [u.id]).forEach(id => unitOf.set(id, String(i))));
    const unitEdges = own.map(([a, b]) => [unitOf.get(a), unitOf.get(b)]).filter(([a, b]) => a !== b);
    const unitIds = units.map((_, i) => String(i)), entryUnits = new Set(unitIds.filter(i => (units[i].isGroup ? units[i].key.startsWith('team_') : meta(units[i].id).entry)));
    return levelOrder(unitIds, unitEdges, { ...shape(units.length, units.every(u => !u.isGroup && meta(u.id).leaf)), first: entryUnits, deadline: opts && opts.deadline }).map(i => { const u = units[Number(i)]; delete u.ids; return u });
  }

  /**
   * Input: data (the code/functions reply), file ({id, path}: the file block), opts ({max}: cards a level shows, default 12;
   *   {colsFor(n, leaf)}: {cols} n cards will likely get on screen, leaf when all are plain functions)
   * Output: {blocks: {id: block}, kids: Map(parent id -> child ids), arrows: object[]}
   * Processing: Virtual blocks for the file's functions and classes (methods inside their class), each level ordered
   *   callers first and gathered to at most 12 cards (gatherLevel); entry points (meta.entry: exported, registered,
   *   run as a script, used by other files) get a "▶" before their name and the reason before their summary; one
   *   "calls" arrow per caller/callee pair with its count.
   */
  function buildLevel(data, file, opts) {
    const max = (opts && opts.max) || MAX_CARDS, colsFor = opts && opts.colsFor, path = (data && data.file) || file.path || file.meta?.file;
    const lines = typeof (data && data.text) === 'string' && data.text ? data.text.split('\n') : null;
    const blocks = {}, kids = new Map(), arrows = [], idOf = new Map(), deadline = Date.now() + 600;   // ordering a huge file stops searching after 0.6 s
    const prefix = `fn:${file.id}:`;

    // Input: item (object), parent (string), qual (string)  Output: string  Processing: One card's virtual block.
    const add = (item, parent, qual) => {
      let id = prefix + qual;
      for (let n = 2; blocks[id]; n++) id = `${prefix}${qual}~${n}`;   // two definitions with one name (a redefinition) stay two cards
      const summary = summaryOf(item, lines), entry = item.entry ? entryLabel(item.entry) : '';
      blocks[id] = { id, kind: item.kind === 'class' ? 'class' : 'function', name: (entry ? '▶ ' : '') + shownName(item.name), parent,
        meta: { virtual: true, fnview: true, fnfile: file.id, file: path, lines: item.lines, sig: item.sig, fn: item.name,
          summary: entry ? (summary ? `${entry} · ${summary}` : `Entry point: ${entry[0].toLowerCase()}${entry.slice(1)}`) : summary,
          entry: item.entry || undefined, public: item.public !== undefined ? !!item.public : !/^[_#]/.test(item.name),
          usedBy: item.used_by || undefined, count: (item.members || []).length || undefined } };
      if (!idOf.has(qual)) idOf.set(qual, id);
      return id;
    };
    const top = (data && data.items || []).map(item => {
      const id = add(item, file.id, item.name);
      if (item.members && item.members.length) kids.set(id, item.members.map(m => add(m, id, `${item.name}.${m.name}`)));
      return id;
    });
    // A file that is one class (most Java, Kotlin, Objective-C and Swift files) shows its methods at once: a level
    // holding a single "12 inside" card would only ask for one more double-click.
    const lone = top.length === 1 && blocks[top[0]].kind === 'class' && kids.has(top[0]) ? top[0] : null;
    if (lone) {
      const methods = kids.get(lone);
      for (const id of methods) blocks[id].parent = file.id;
      kids.delete(lone); delete blocks[lone]; kids.set(file.id, methods);
    } else kids.set(file.id, top);

    for (const c of (data && data.calls) || []) {
      const s = idOf.get(c.from), t = idOf.get(c.to);
      if (!s || !t || s === t || !blocks[s] || !blocks[t]) continue;
      const n = Number(c.count) || 1;
      arrows.push({ id: `fncall:${s}>${t}`, source: s, target: t, type: 'calls', status: 'fncall', label: n > 1 ? `${n}×` : '', meta: { count: n } });
    }

    // Each level (the file, a class, a function holding others) is ordered callers first and gathered to max cards.
    for (const [levelId, ids] of [...kids]) {
      const levelSet = new Set(ids);
      // Input: id (string)  Output: string|null  Processing: The card of this level that holds a block (itself, or its class).
      const holder = id => { let cur = id, guard = 0; while (cur && guard++ < 6) { if (levelSet.has(cur)) return cur; const b = blocks[cur]; if (!b) return null; cur = b.parent } return null };
      const edges = [];
      for (const a of arrows) { const s = holder(a.source), t = holder(a.target); if (s && t && s !== t) edges.push([s, t, a.meta.count]) }
      const info = id => ({ name: shownName(blocks[id].meta.fn), kind: blocks[id].kind, entry: blocks[id].meta.entry, public: blocks[id].meta.public, leaf: blocks[id].kind === 'function' && !kids.has(id) });
      const tag = levelId === file.id ? '' : blocks[levelId].meta.fn + ':';
      // Input: u (unit), parent (string)  Output: string  Processing: A unit's block id, registering a group block and its members.
      const register = (u, parent) => {
        if (!u.isGroup) { blocks[u.id].parent = parent; return u.id }
        let id = `${prefix}group:${tag}${u.key}`;
        while (blocks[id]) id += '_';
        blocks[id] = { id, kind: 'group', name: u.name, parent, meta: { virtual: true, fnview: true, fnfile: file.id, file: path, fn: u.name, summary: u.summary, count: u.members.length } };
        kids.set(id, u.members.map(m => register(m, id)));
        return id;
      };
      kids.set(levelId, gatherLevel(ids, edges, info, max, levelId === file.id ? !!lone : blocks[levelId]?.kind === 'class', 0, { colsFor, deadline }).map(u => register(u, levelId)));
    }
    return { blocks, kids, arrows };
  }

  // Input: block (object)  Output: {path, line}|null  Processing: Where the code reader opens for a function or method card.
  const codeTarget = block => {
    const m = block && block.meta;
    return m && m.fnview && block.kind !== 'group' && m.file && m.lines ? { path: m.file, line: Number(m.lines[0]) || 1 } : null;
  };

  /**
   * Input: options {fetch(path) -> Promise<reply data>, version(path) -> Promise<string> (a fingerprint of the file's text, optional), max (cards a level shows), colsFor(n, leaf), onReady(path)}
   * Output: {pending(block), look(block), childrenOf(block), mergeInto(all), arrows(), codeTarget(block), levels}
   * Processing: The per-file cache. pending() starts a fetch for a file block the first time (or when 30 s old) and
   *   says whether its cards are still coming; look() fetches again when the file's text is no longer what its cards
   *   were made from, keeping the old cards until then; childrenOf answers a file's, class's or group's cards once loaded
   *   (null when this module has nothing to say); mergeInto adds every loaded card to a blocks map (memoised).
   */
  function createStore(options) {
    const opts = options || {};
    const levels = new Map();   // file id -> {state: 'loading'|'ready'|'failed', at, level}
    let version = 0, memo = { base: null, version: -1, out: null };

    // Input: block (object)  Output: boolean  Processing: Whether a file's function cards are still on their way (starting the fetch if needed).
    function pending(block) {
      if (!block || block.kind !== 'file' || block.meta?.virtual) return false;
      const path = block.path || block.meta?.file;
      if (!path) return false;
      const entry = levels.get(block.id) || { state: 'loading', at: 0, level: null };
      if (entry.busy || Date.now() - entry.at < STALE_MS) return entry.state === 'loading';
      levels.set(block.id, entry);
      load(block, path, entry);
      return entry.state === 'loading';
    }

    // Input: path (string)  Output: Promise<string|undefined>  Processing: The fingerprint of a file's text now; undefined when it cannot be read.
    const versionOf = path => Promise.resolve().then(() => opts.version && opts.version(path)).catch(() => undefined);

    // Input: block (object), path (string), entry (object)  Output: Promise<void>  Processing: Fetch a file's cards and say so. The file's version is read first, so a change made meanwhile is seen by the next look().
    function load(block, path, entry) {
      entry.busy = true;   // a refetch keeps showing the cards it has
      return versionOf(path).then(seen => { entry.version = seen; return opts.fetch(path) }).then(data => {
        entry.level = buildLevel(data || {}, block, { max: opts.max, colsFor: opts.colsFor });
      }).catch(() => { /* keep what we had; with nothing, the file shows its code */ }).then(() => {
        entry.state = entry.level ? 'ready' : 'failed'; entry.at = Date.now(); entry.busy = false; version++;
        if (opts.onReady) opts.onReady(path, block);
      });
    }

    // Input: block (object)  Output: Promise<void>  Processing: Fetch a loaded file's cards again when its text changed since.
    async function look(block) {
      const path = block && (block.path || block.meta?.file), entry = path && levels.get(block.id);
      if (!entry || entry.busy) return;
      const now = await versionOf(path);
      if (now !== undefined && now !== entry.version && !entry.busy) await load(block, path, entry);
    }

    // Input: block (object)  Output: object[]|null  Processing: The cards inside a file, class or group of this view, or null.
    function childrenOf(block) {
      if (!block) return null;
      const entry = levels.get(block.meta?.fnview ? block.meta.fnfile : block.id);
      const ids = entry && entry.level && entry.level.kids.get(block.id);
      return ids ? ids.map(id => entry.level.blocks[id]).filter(Boolean) : null;
    }

    // Input: all (object)  Output: object  Processing: The blocks map with every loaded card added (the same object when none are).
    function mergeInto(all) {
      const ready = [...levels.values()].filter(e => e.level);
      if (!ready.length) return all;
      const size = Object.keys(all).length;   // the map may gain blocks in place (grouping's fit), so its size is part of the key
      if (memo.base === all && memo.version === version && memo.size === size) return memo.out;
      const out = Object.assign({}, all, ...ready.map(e => e.level.blocks));
      memo = { base: all, version, size, out };
      return out;
    }
    const arrows = () => [...levels.values()].flatMap(e => (e.level ? e.level.arrows : []));
    return { pending, look, childrenOf, mergeInto, arrows, codeTarget, levels };
  }

  // Input: focus (string|null: the zoomed-into block's id), block (the file whose cards just loaded)  Output: boolean
  // Processing: Whether the level on screen is that file's, so it must be fitted again now that its cards exist.
  const refitOnReady = (focus, block) => !!block && !!focus && focus === block.id;

  const exported = { phraseOf, shownName, oneLine, plainText, refitOnReady, firstSentence, summaryOf, statementPhrase, echoesName, buildLevel, codeTarget, createStore, callerOrder, levelOrder, gridCost, gatherLevel, entryLabel, MAX_CARDS };
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
  if (typeof window === 'undefined' || typeof document === 'undefined') return;

  // -- Browser wiring -------------------------------------------------------------------------------------------
  const store = createStore({
    fetch: async path => {
      const wb = window.PlovaneWhiteboard;
      const data = await wb.request(`code/functions?path=${encodeURIComponent(path)}`);
      return data;
    },
    version: async path => (await window.PlovaneWhiteboard.request(`code/text?path=${encodeURIComponent(path)}`)).result?.version,
    // The row length a level of n cards gets in this window on whiteboard.js's 1600-wide frame: plain function cards
    // through layout.js compactGrid; a level holding groups through its grid (cells closest to 16:10 in the level frame).
    colsFor: (n, leaf) => {
      const L = window.PlovaneLayout, room = window.PlovaneWhiteboard?.room?.();
      try {
        if (!L || !room) return null;
        if (leaf && L.compactGrid) return { cols: L.compactGrid(n, 1600, room).cols };
        const h = L.levelHeight ? L.levelHeight(1600, room) : 1000, H = h - Math.min(192, h * 0.3), m = Math.min(1600, H), W = 1600 - m * 0.1, IH = H - m * 0.1, gap = m * 0.035;
        let best = null;
        for (let cols = 1; cols <= n; cols++) { const rows = Math.ceil(n / cols), cw = (W - gap * (cols - 1)) / cols, ch = (IH - gap * (rows - 1)) / rows; if (cw <= 0 || ch <= 0) continue; const score = Math.abs(Math.log(cw / ch / 1.6)); if (!best || score < best.score) best = { cols, score } }
        return best && { cols: best.cols };
      } catch (_) { return null }
    },
    // A file zoomed into before its cards came (Zoom in from the panel flies there at once) was fitted to the
    // empty "loading" level, leaving the cards at 37-51 %: refit it when they arrive. Any other file just redraws.
    onReady: (path, block) => {
      const wb = window.PlovaneWhiteboard;
      if (refitOnReady(wb && wb.focus, block) && wb.refit) wb.refit(); else wb?.render?.();
    },
  });
  root.PlovaneFunctions = Object.assign(store, exported);

  // Input: wanted (function(block) -> boolean)  Output: Promise<void[]>  Processing: Look at the loaded files that are wanted.
  const lookAt = wanted => {
    const blocks = window.PlovaneWhiteboard?.blocks?.() || {};
    return Promise.all([...store.levels.keys()].map(id => blocks[id]).filter(b => b && wanted(b)).map(store.look));
  };
  // Input: block (object: a file)  Output: boolean  Processing: Whether its cards are on screen: the level zoomed into, or a card of it.
  const onScreen = block => {
    const wb = window.PlovaneWhiteboard, focus = wb.focus && wb.blocks()[wb.focus];
    return focus?.id === block.id || focus?.meta?.fnfile === block.id || !!wb.items?.has(block.id);
  };
  // An undo or redo, and a change made outside, do not list their files, so every loaded file is looked at.
  document.addEventListener('plovane:event', ({ detail }) => {
    const files = detail.changes?.files || [];
    if (detail.kind === 'external' || (detail.kind === 'change' && /^history\./.test(detail.op || ''))) lookAt(() => true);
    else if (detail.kind === 'change' && files.length) lookAt(b => files.includes(b.path));
  });
  // Another program's edit raises no event when nothing on the board changes.
  setInterval(() => { if (!document.hidden) window.PlovaneWhiteboard?.once?.('look at the functions on screen', () => lookAt(onScreen)) }, 4000);
})(typeof window !== 'undefined' ? window : globalThis);
