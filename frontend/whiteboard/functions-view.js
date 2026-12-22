/*
Input: A file block being zoomed into, and GET code/functions?path=… for it ({items: [{name, kind, sig, lines, doc,
  members}], calls: [{from, to, count}], text})
Output: The last zoom level: one card per top-level function or class (a class holds its method cards), each with a
  one-line summary, and "calls" arrows between them; double-clicking a function card opens the code reader at its line
Processing: buildLevel turns the reply into virtual blocks (meta.virtual, meta.fnview) parented to the file block, so
  whiteboard.js draws, groups and zooms them like any other level. A level with more than 12 cards is gathered with
  grouping.js (the same fit every other level uses). Each card's summary is the Processing line of the comment just
  above it, else its docstring's first sentence, else a phrase made from its name. Calls become one arrow per
  caller and callee pair; arrows.js merges them ("3 calls") when they climb to the same class or group card.
  Pure functions are exported for node tests; the browser part fetches each file once (again after 30 s) and redraws.
Changed by: Claude
Date: 2026-12-22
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

  // Input: text (string)  Output: string  Processing: The first sentence of a doc line, without a trailing full stop.
  const firstSentence = text => String(text || '').trim().split(/(?<=[.!?])\s/)[0].replace(/[.\s]+$/, '');

  /**
   * Input: item ({name, kind, lines, doc}), lines (string[]: the file's text)
   * Output: string
   * Processing: The Processing line of the comment block right above the definition (a "# Processing:" line, a
   *   " * Processing:" docblock line or a one-line "// Input: … Processing: …"), else the doc's first sentence
   *   (an Input:/Output: doc line does not count), else a phrase from the name.
   */
  function summaryOf(item, lines) {
    const start = Number(item && item.lines && item.lines[0]) || 0;
    if (Array.isArray(lines) && start > 1) {
      for (let i = start - 2, seen = 0; i >= 0 && seen < 16; i--, seen++) {
        const text = lines[i];
        if (!COMMENT.test(text || '')) break;
        const m = /Processing:\s*(.+)$/.exec(text);
        if (m) { const out = m[1].replace(/\s*\*\/\s*$/, '').trim(); if (out) return out.length > 160 ? out.slice(0, 157) + '…' : out }
      }
    }
    const doc = item && item.doc && !/^(Input|Output|Changed by|Date)\s*:/i.test(item.doc) ? firstSentence(item.doc) : '';
    if (doc) return doc;
    const phrase = phraseOf(item && item.name);
    return item && item.kind === 'class' ? `${phrase} (class)` : phrase;
  }

  /**
   * Input: data (the code/functions reply), file ({id, path}: the file block), opts ({group(list, edges, max)}: grouping.js's group)
   * Output: {blocks: {id: block}, kids: Map(parent id -> child ids), arrows: object[]}
   * Processing: Virtual blocks for the file's functions and classes (methods inside their class), grouped to at most
   *   12 per level when a group function is given; one "calls" arrow per caller/callee pair with its count.
   */
  function buildLevel(data, file, opts) {
    const group = opts && opts.group, path = (data && data.file) || file.path || file.meta?.file;
    const lines = typeof (data && data.text) === 'string' && data.text ? data.text.split('\n') : null;
    const blocks = {}, kids = new Map(), arrows = [], idOf = new Map();
    const prefix = `fn:${file.id}:`;

    // Input: item (object), parent (string), qual (string)  Output: string  Processing: One card's virtual block.
    const add = (item, parent, qual) => {
      const id = prefix + qual;
      blocks[id] = { id, kind: item.kind === 'class' ? 'class' : 'function', name: item.name, parent,
        meta: { virtual: true, fnview: true, fnfile: file.id, file: path, lines: item.lines, sig: item.sig, summary: summaryOf(item, lines),
          count: (item.members || []).length || undefined } };
      idOf.set(qual, id);
      return id;
    };
    const top = (data && data.items || []).map(item => {
      const id = add(item, file.id, item.name);
      if (item.members && item.members.length) kids.set(id, item.members.map(m => add(m, id, `${item.name}.${m.name}`)));
      return id;
    });
    kids.set(file.id, top);

    for (const c of (data && data.calls) || []) {
      const s = idOf.get(c.from), t = idOf.get(c.to);
      if (!s || !t || s === t) continue;
      const n = Number(c.count) || 1;
      arrows.push({ id: `fncall:${s}>${t}`, source: s, target: t, type: 'calls', status: 'fncall', label: n > 1 ? `${n}×` : '', meta: { count: n } });
    }

    // Each crowded level (the file, a big class) is gathered into groups of at most MAX_CARDS cards.
    if (typeof group === 'function') {
      const holder = id => { let cur = id, guard = 0; while (cur && guard++ < 6) { const b = blocks[cur]; if (!b || b.parent === undefined) return null; if (levelSet.has(cur)) return cur; cur = b.parent } return null };
      let levelSet = new Set();
      // Input: g (unit from grouping.js), parent (string), tag (string)  Output: string  Processing: Register a group block and its members.
      const register = (g, parent, tag) => {
        const id = `${prefix}group:${tag}${g.key}`;
        blocks[id] = { id, kind: 'group', name: g.name, parent, meta: { virtual: true, fnview: true, fnfile: file.id, file: path, summary: g.summary || g.about || '', count: g.members.length } };
        kids.set(id, g.members.map(m => m.isGroup ? register(m, id, tag) : (blocks[m.id].parent = id, m.id)));
        return id;
      };
      for (const [levelId, ids] of [...kids]) {
        if (ids.length <= MAX_CARDS) continue;
        levelSet = new Set(ids);
        const edges = [];
        for (const a of arrows) { const s = holder(a.source), t = holder(a.target); if (s && t && s !== t) edges.push([s, t]) }
        let units = null;
        try { units = group(ids.map(id => blocks[id]), edges, MAX_CARDS) } catch (_) { units = null }
        if (units) kids.set(levelId, units.map(u => u.isGroup ? register(u, levelId, levelId === file.id ? '' : blocks[levelId].name + ':') : u.id));
      }
    }
    return { blocks, kids, arrows };
  }

  // Input: block (object)  Output: {path, line}|null  Processing: Where the code reader opens for a function or method card.
  const codeTarget = block => {
    const m = block && block.meta;
    return m && m.fnview && block.kind !== 'group' && m.file && m.lines ? { path: m.file, line: Number(m.lines[0]) || 1 } : null;
  };

  /**
   * Input: options {fetch(path) -> Promise<reply data>, group (grouping.js group), onReady(path)}
   * Output: {pending(block), childrenOf(block), mergeInto(all), arrows(), codeTarget(block), levels}
   * Processing: The per-file cache. pending() starts a fetch for a file block the first time (or when 30 s old) and
   *   says whether its cards are still coming; childrenOf answers a file's, class's or group's cards once loaded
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
      entry.busy = true;   // a refetch after 30 s keeps showing the cards it has
      Promise.resolve().then(() => opts.fetch(path)).then(data => {
        entry.level = buildLevel(data || {}, block, { group: opts.group });
      }).catch(() => { /* keep what we had; with nothing, the file shows its code */ }).then(() => {
        entry.state = entry.level ? 'ready' : 'failed'; entry.at = Date.now(); entry.busy = false; version++;
        if (opts.onReady) opts.onReady(path);
      });
      return entry.state === 'loading';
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
    return { pending, childrenOf, mergeInto, arrows, codeTarget, levels };
  }

  const exported = { phraseOf, firstSentence, summaryOf, buildLevel, codeTarget, createStore, MAX_CARDS };
  if (typeof module !== 'undefined' && module.exports) module.exports = exported;
  if (typeof window === 'undefined' || typeof document === 'undefined') return;

  // -- Browser wiring -------------------------------------------------------------------------------------------
  const store = createStore({
    fetch: async path => {
      const wb = window.PlovaneWhiteboard;
      const data = await wb.request(`code/functions?path=${encodeURIComponent(path)}`);
      return data;
    },
    group: (list, edges, max) => window.PlovaneGrouping?.group?.(list, edges, max) || null,
    onReady: () => window.PlovaneWhiteboard?.render?.(),
  });
  root.PlovaneFunctions = Object.assign(store, exported);
})(typeof window !== 'undefined' ? window : globalThis);
