/*
Input: window.PlovaneWhiteboard (request, toast), the context.* operations (backend/whiteboard/ops/contexts.py)
Output: The config whiteboard: the agents' memory as contexts (squares) on planes, in 2D, 3D and as the .plc file
Processing: Draws .plovane/context.plc and lets the person shape it: drag squares (overlapping squares share memory),
  drag a corner to trim, drag memory boxes between contexts, drag agents between contexts; zoom shows more detail.
  The file is saved together with what others saved meanwhile; a memory is acted on by what it says, not by its place
Changed by: Claude Code
Date: 2026-12-25
*/

/* The config whiteboard: how the agents' memory is set up.
 *
 * A plane is a memory space (a drive, a department); a context is a square on it, as big as the memory it holds;
 * where two squares overlap they share memory, saved once. Agents sit in a context and read it plus the overlaps it
 * touches. Sends (arrows) carry items from one context to another.
 *
 *   Board   drag a square to move it (onto another plane to move it there); drag its corner to trim it; drag a memory
 *           box to move that memory; drag an agent onto a context; click anything to see it on the right
 *   3D      the planes stacked like drives, contexts as blocks as tall as their memory, sends as flowing arcs
 *   File    the .plc text itself
 *
 * Zoom changes the detail: far shows planes and named squares, nearer the memory boxes, close the memory's words.
 */
(() => {
  /**
   * Input: a, b (string[]: lines)
   * Output: number[][] ([from in a, to in a, from in b, to in b]: each run of lines that differs, in order)
   * Processing: The changes that turn a into b, by their longest common lines. Texts too big for that count as one change.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function changedLines(a, b) {
    let start = 0, endA = a.length, endB = b.length;
    while (start < endA && start < endB && a[start] === b[start]) start++;
    while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) { endA--; endB--; }
    const n = endA - start, m = endB - start, wide = m + 1;
    if (!n && !m) return [];
    if (!n || !m || n * m > 4e6) return [[start, endA, start, endB]];
    const same = new Uint32Array((n + 1) * wide);  // how many lines the rest of a and the rest of b have in common
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) same[i * wide + j] = a[start + i] === b[start + j] ? same[(i + 1) * wide + j + 1] + 1 : Math.max(same[(i + 1) * wide + j], same[i * wide + j + 1]);
    const found = [];
    for (let i = 0, j = 0; i < n || j < m;) {
      if (i < n && j < m && a[start + i] === b[start + j]) { i++; j++; continue; }
      const i0 = i, j0 = j;
      while ((i < n || j < m) && !(i < n && j < m && a[start + i] === b[start + j])) if (j >= m || (i < n && same[(i + 1) * wide + j] >= same[i * wide + j + 1])) i++; else j++;
      found.push([start + i0, start + i, start + j0, start + j]);
    }
    return found;
  }
  /**
   * Input: line (string: a line of a .plc file)
   * Output: {words (string[]), note (string: the comment that ends it, or "")}
   * Processing: The words and quoted texts of a line, split as the server does it (tokens in plc.py).
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function readLine(line) {
    const words = [];
    for (const m of line.matchAll(/"((?:[^"\\]|\\.)*)"|->|,|[^\s,"]+/g)) {
      if (m[1] === undefined && m[0].startsWith('#')) return { words, note: line.slice(m.index).trim() };
      words.push(m[1] ?? m[0]);
    }
    return { words, note: '' };
  }
  /**
   * Input: lines (string[]: a .plc text), names (object: the new name of a renamed plane or context: its old name)
   * Output: {own (string | null), opens (string | null)}[] (per line: the plane, context or shared block it belongs to, and the one it starts)
   * Processing: Read which block each line sits in from its first word and its indentation, as the server does it (parse in plc.py).
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function owners(lines, names = {}) {
    let plane = null, block = null;
    const named = id => names[id] || id;
    return lines.map(line => {
      const [head, ...rest] = readLine(line).words;
      if (!head) return { own: null, opens: null };
      if (!/^[ \t]/.test(line)) {
        plane = head === 'plane' && rest[0] ? named(`plane ${rest[0]}`) : null;
        block = head === 'shared' ? `shared ${rest.filter(w => w !== 'and').slice(0, 2).map(c => named(`context ${c}`)).sort().join(' ')}` : null;
        return { own: null, opens: plane || block };
      }
      if (plane && head === 'context' && rest[0]) return { own: plane, opens: block = named(`context ${rest[0]}`) };
      return { own: plane && head === 'people' ? plane : block, opens: null };
    });
  }
  /**
   * Input: was, now (string[]: a .plc text, and one made from it)
   * Output: object (the new name of a renamed plane or context: its old name)
   * Processing: A name that is gone and a new one count as a rename when the new one holds lines of the old one, and of no other that is gone.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function renames(was, now) {
    const read = lines => {
      const blocks = {}, at = owners(lines);
      for (const { opens } of at) if (/^(plane|context) /.test(opens)) blocks[opens] = new Set();
      at.forEach(({ own }, i) => { if (blocks[own] && !/^\s*(partition|budget)\b/.test(lines[i])) blocks[own].add(lines[i]); });
      return blocks;
    };
    const before = read(was), after = read(now), names = {};
    for (const id of Object.keys(after).filter(id => !before[id])) {
      const from = Object.keys(before).filter(old => !after[old] && [...after[id]].some(line => before[old].has(line)));
      if (from.length === 1 && !Object.values(names).includes(from[0])) names[id] = from[0];
    }
    return names;
  }
  /**
   * Input: out ({text (string), head (boolean: whether it starts a context), wants (string[]: the blocks it may sit in, best first), who (0 | 1 | undefined: only mine, only theirs, or in both), source (object[]: the lines of the text it is from), at (number: its place there)}[]: the merged lines; changed in place), names (object: as in owners)
   * Output: {gone (string[]: the lines of theirs, or of both, whose block is gone), strays (string[]: mine whose block is gone)}
   * Processing: Put every line that landed in another plane, context or shared block back in its own, after the line it followed there. A line of theirs whose block is gone is taken out; any other stays where it is, and one of mine is named apart.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function putInPlace(out, names) {
    const gone = [], strays = [];
    let at = owners(out.map(l => l.text), names);
    const wanted = out.filter(l => l.wants.length);
    for (const line of [...wanted.filter(l => l.head), ...wanted.filter(l => !l.head)]) {  // a context goes first, with what is in it
      const from = out.indexOf(line), home = line.wants.find(id => at.some(o => o.opens === id));
      if (home && at[from].own === home) continue;
      if (!home) (line.who === 0 ? strays : gone).push(line.text);
      if (!home && line.who === 0) continue;
      if (!home && line.who === undefined) continue;
      let size = 1;
      if (home && at[from].opens) while (at[from + size]?.own === at[from].opens) size++;
      const moved = out.splice(from, size);
      at.splice(from, size);
      if (!home) continue;
      let to = at.findIndex(o => o.opens === home);
      if (line.head) for (let i = to + 1; i < out.length && !/^[^\s#]/.test(out[i].text); i++) { if (at[i].own) to = i; }
      else for (let i = line.at - 1; i >= 0; i--) { const k = out.indexOf(line.source[i]); if (k >= 0 && at[k].own === home) { to = k; break; } }
      out.splice(to + 1, 0, ...moved);
      if (line.head) at = owners(out.map(l => l.text), names); else at.splice(to + 1, 0, { own: home, opens: null });
    }
    return { gone, strays };
  }
  /**
   * Input: base, mine, theirs (string: a text, and two texts made from it)
   * Output: {text (string), clashes (string[]: the lines of theirs that lost, or that they were removed), strays (string[]: mine whose block they removed, now in another)}
   * Processing: Both sets of changes in one text. Lines both added at one place are all kept, mine first; where both changed the same lines differently, mine win and theirs are listed. In a .plc text every line stays in the plane, context or shared block it was written in; one of theirs whose block I removed is listed too.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function mergeTexts(base, mine, theirs) {
    const was = base.split('\n'), texts = [mine.split('\n'), theirs.split('\n')], names = texts.map(lines => renames(was, lines));
    const places = [owners(was), ...texts.map((lines, who) => owners(lines, names[who]))], own = places.map(all => all.map(o => o.own)), clashes = [], out = [];
    const changes = texts.map((lines, who) => changedLines(was, lines).map(([from, to, a, b]) => ({ who, from, to, a, lines: lines.slice(a, b) })));
    const left = changes.flat().sort((x, y) => x.from - y.from || x.to - y.to || x.who - y.who);
    // Where a line that a side kept is in its text, and the merged line that stands for each line of it.
    const kept = changes.map(all => { const at = []; let by = 0, i = 0; for (const c of [...all, { from: was.length, to: 0, lines: [] }]) { for (; i < c.from; i++) at[i] = i + by; i = c.to; by += c.lines.length - (c.to - c.from); } return at; }), stands = [[], []];
    const old = i => ({ text: was[i], was: i }), lineOf = (c, k) => ({ text: c.lines[k], who: c.who, at: c.a + k });
    const key = (l, who) => `${own[who + 1][l.was === undefined ? l.at : kept[who][l.was]]}\n${l.text}`;
    const add = l => { out.push(l); for (const who of [0, 1]) { const at = l.was === undefined ? (l.who === who ? l.at : undefined) : kept[who][l.was]; if (at !== undefined) stands[who][at] = l; } };
    let at = 0;
    while (left.length) {
      const group = [left.shift()], first = group[0], from = first.from;
      let to = first.to;
      while (left.length && left[0].from < to) { group.push(left.shift()); to = Math.max(to, group[group.length - 1].to); }
      const keys = c => c.lines.map((_, k) => key(lineOf(c, k), c.who)).join('\n');
      const twin = left.findIndex(c => c.who !== first.who && c.from === from && c.to === to && keys(c) === keys(first));
      if (group.length === 1 && twin >= 0) left.splice(twin, 1);  // both made the same change
      const side = who => { const now = []; let i = from; for (const c of group.filter(c => c.who === who)) { for (; i < c.from; i++) now.push(old(i)); now.push(...c.lines.map((_, k) => lineOf(c, k))); i = c.to; } for (; i < to; i++) now.push(old(i)); return now; };
      const one = side(group.every(c => c.who === first.who) ? first.who : 0), mineKeys = new Set(one.map(l => key(l, l.who ?? 0)));
      if (group.some(c => c.who !== first.who) && one.map(l => key(l, 0)).join('\n') !== side(1).map(l => key(l, 1)).join('\n')) {
        const lost = [], extra = [];
        for (const c of group.filter(c => c.who === 1)) {
          // Their lines most like the ones they changed are the changed ones; what is left over they added, so it stays.
          const added = c.lines.map((_, k) => lineOf(c, k)), alike = (a, b) => { let n = 0; while (n < a.length && a[n] === b[n]) n++; return n; };
          for (let i = c.from; i < c.to && added.length; i++) lost.push(added.splice(added.reduce((best, l, k) => (alike(l.text, was[i]) > alike(added[best].text, was[i]) ? k : best), 0), 1)[0]);
          extra.push(...added.filter(l => !mineKeys.has(key(l, 1))));
        }
        const replaced = lost.filter(l => !mineKeys.has(key(l, 1))).map(l => l.text);
        if (replaced.length) clashes.push(...replaced);
        else if (one.length && group.some(c => c.who === 1 && c.to - c.from > c.lines.length)) clashes.push('(removed there)');
        one.push(...extra);
      }
      for (; at < from; at++) add(old(at));
      one.forEach(add);
      at = to;
    }
    for (; at < was.length; at++) add(old(at));
    for (const l of out) {
      const mineAt = l.was === undefined ? undefined : kept[0][l.was], theirsAt = l.was === undefined ? undefined : kept[1][l.was];
      const [before, here, there] = [own[0][l.was], own[1][mineAt], own[2][theirsAt]];
      if (l.was === undefined) l.wants = [own[l.who + 1][l.at]];
      else l.wants = here === undefined || (here === before && there !== undefined) ? [there, here] : [here, there];
      if (here && there && here !== before && there !== before && here !== there) clashes.push(l.text);  // moved to two places
      const who = l.was === undefined ? l.who : l.wants[0] === here && here !== undefined ? 0 : 1;
      const start = l.was === undefined ? places[l.who + 1][l.at] : places[0][l.was];
      Object.assign(l, { head: !!(start.own && start.opens), wants: l.wants.filter(Boolean), source: stands[who], at: l.was === undefined ? l.at : [mineAt, theirsAt][who] });
    }
    const { gone, strays } = putInPlace(out, { ...names[1], ...names[0] });
    clashes.push(...gone);
    return { text: out.map(l => l.text).join('\n'), clashes, strays };
  }
  /**
   * Input: text, known (string: a .plc text, and the one the server has)
   * Output: string[]
   * Processing: The comments the person wrote in it. The server keeps none: it writes its own, which are in known.
   * Changed by: Claude Code
   * Date: 2026-12-25
   */
  function ownComments(text, known) {
    const notes = t => t.split('\n').map(line => readLine(line).note).filter(Boolean), theirs = new Set(notes(known));
    return notes(text).filter(note => !theirs.has(note));
  }
  window.PlovaneMemoryMerge = { changedLines, mergeTexts, ownComments };

  const wb = window.PlovaneWhiteboard;
  if (!wb) return;
  const HERE = document.currentScript?.src || `${location.origin}/whiteboard/memory-board.js`;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const op = (name, args = {}, quiet = false) => wb.request('op', { method: 'POST', quiet, body: JSON.stringify({ op: name, args }) }).then(d => d.result || {});
  const reduced = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const fmt = n => (n >= 1000 ? `${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : String(Math.round(n)));
  const CELL = 22, CELL_TOKENS = 4, MIN_CELLS = 7;  // mirror plc.CELL, plc.CELL_TOKENS, plc.MIN_CELLS
  const MIN_SIDE = CELL * MIN_CELLS;
  const STRUCTURE = 'structure';  // plc.STRUCTURE: the permanent project-structure partition
  // Input: tokens (number)
  // Output: number
  // Processing: The side of the square that holds this many tokens (plc.side_of).
  const sideOf = tokens => Math.ceil(Math.sqrt(Math.max(MIN_CELLS * MIN_CELLS, Math.ceil(Math.max(0, tokens) / CELL_TOKENS)))) * CELL;
  // Input: side (number)
  // Output: number
  // Processing: The token budget a square of this side holds.
  const tokensFor = side => Math.floor(side / CELL) ** 2 * CELL_TOKENS;
  // Input: node (object), item (object)
  // Output: object | null
  // Processing: The partition a memory item is filed in, if any.
  const partOf = (node, item) => (node.partitions || []).find(x => x.id === item.in) || null;
  const isPermanent = (node, item) => !!partOf(node, item)?.permanent;
  const priorityOf = (node, item) => +(item.priority || partOf(node, item)?.priority || 5);
  // Input: node (object)
  // Output: number[]
  // Processing: Memory in address order: the permanent project structure first, then by priority, then as saved.
  const fillOrder = node => node.memory.map((m, i) => i).sort((a, b) => {
    const ma = node.memory[a], mb = node.memory[b];
    return (isPermanent(node, mb) - isPermanent(node, ma)) || (priorityOf(node, ma) - priorityOf(node, mb)) || (a - b);
  });
  // Input: node (object)
  // Output: number[]
  // Processing: The items a trim cuts, in order: never permanent ones; least important, then oldest, first (plc.clear_order).
  const clearOrder = node => node.memory.map((m, i) => i).filter(i => !isPermanent(node, node.memory[i]))
    .sort((a, b) => (priorityOf(node, node.memory[b]) - priorityOf(node, node.memory[a])) || (a - b));
  const tokensIn = text => Math.max(1, Math.ceil(String(text).length / 4));
  const hue = id => [...String(id)].reduce((n, c) => (n * 31 + c.charCodeAt(0)) % 360, 17);
  const initials = name => String(name).split(/[-_\s]/).filter(Boolean).map(w => w[0]).join('').slice(0, 2).toUpperCase() || '?';

  const state = {
    open: false, mode: 'board', graph: null, text: '', exists: false,
    view: { x: 80, y: 90, s: 0.9 }, goal: { x: 80, y: 90, s: 0.9 }, frames: {},
    selected: null, drag: null, polling: null, animating: false, lastSeen: '', plane: null,
    base: '', started: false,  // the server's text the file box was last filled from; whether this opening has shown its first view
    three: { yaw: -0.65, pitch: 0.62, dist: 1500, spin: true, drag: null, t: 0, raf: 0 },
  };

  // -- Shell ------------------------------------------------------------------------------------------------------

  const root = document.createElement('section');
  root.id = 'memory-board';
  root.className = 'mb';
  root.hidden = true;
  root.setAttribute('aria-label', 'Agent memory: the config whiteboard');
  root.innerHTML = `
    <header class="mb-top">
      <div class="mb-title"><button class="mb-back" data-mb="planes" hidden title="Back to all planes">‹ All planes</button><span class="mb-logo">◫</span><div><b id="mb-heading">Agent memory</b><small id="mb-sub">Contexts, overlaps and planes</small></div></div>
      <form class="mb-ask" id="mb-ask"><span>✦</span><input placeholder="Ask Atlas, e.g. “give the web agents their own context”" aria-label="Ask Atlas about memory" autocomplete="off"></form>
      <div class="mb-actions">
        <span class="mb-zoom"><button data-mb="zoom-out" aria-label="Zoom out">−</button><span id="mb-zoom">90%</span><button data-mb="zoom-in" aria-label="Zoom in">+</button><button data-mb="fit" title="Fit (0)">Fit</button></span>
        <span class="mb-more-wrap"><button class="mb-more" data-mb="more" aria-label="More" aria-expanded="false" title="Do it by hand">⋯</button>
          <span class="mb-more-menu" id="mb-more-menu" hidden role="menu">
            <button role="menuitem" data-mb="add-context">+ New context</button><button role="menuitem" data-mb="add-plane">+ New plane</button><button role="menuitem" data-mode="file">Edit the .plc file</button>
          </span></span>
        <button class="mb-close" data-mb="close" aria-label="Close (Esc)">×</button>
      </div>
    </header>
    <div class="mb-stage" id="mb-stage">
      <svg id="mb-svg" class="mb-svg zoom-mid" xmlns="http://www.w3.org/2000/svg">
        <defs>
          <pattern id="mb-dots" width="24" height="24" patternUnits="userSpaceOnUse"><circle cx="1.5" cy="1.5" r="1.2" class="mb-dot"/></pattern>
          <pattern id="mb-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="3" height="8" class="mb-hatch"/></pattern>
          <marker id="mb-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" class="mb-arrowhead"/></marker>
        </defs>
        <rect class="mb-bg" width="100%" height="100%" fill="url(#mb-dots)"/>
        <g id="mb-world"><g id="mb-planes"></g><g id="mb-contexts"></g><g id="mb-shared"></g><g id="mb-sends"></g><g id="mb-handles"></g><g id="mb-preview"></g></g>
      </svg>
      <canvas id="mb-3d" class="mb-3d" hidden></canvas>
      <div id="mb-gl" class="mb-gl" hidden></div>
      <nav id="mb-rail" class="mb-rail" hidden aria-label="Fly to a plane"></nav>
      <p class="mb-wait" id="mb-wait" role="status" hidden></p>
      <div class="mb-file" id="mb-file" hidden>
        <div class="mb-file-head"><code>.plovane/context.plc</code><span id="mb-file-state"></span><button class="mb-btn ghost" data-mb="drop-draft" hidden>Discard changes</button><button class="mb-btn" data-mb="save-file">Save</button></div>
        <textarea id="mb-text" spellcheck="false" aria-label="The .plc file"></textarea>
        <p class="mb-file-error" id="mb-file-error" hidden></p>
      </div>
      <div class="mb-hint" id="mb-hint"><span class="mb-key keep"></span>Project structure, kept forever <span class="mb-key"></span>Memory <span class="mb-key free"></span>Free <span class="mb-hint-tip">· drag squares to move, overlap to share, pull a corner to trim</span></div>
      <div class="mb-tray" id="mb-tray" hidden></div>
      <div class="mb-ghost" id="mb-ghost" hidden></div>
      <div class="mb-tip" id="mb-tip" hidden></div>
    </div>
    <aside class="mb-inspector" id="mb-inspector" aria-live="polite"></aside>
    <div class="mb-dialog" id="mb-dialog" hidden></div>`;
  document.body.append(root);
  const svg = $('#mb-svg', root), world = $('#mb-world', root), stage = $('#mb-stage', root);
  const layers = { planes: $('#mb-planes', root), sends: $('#mb-sends', root), contexts: $('#mb-contexts', root), shared: $('#mb-shared', root), handles: $('#mb-handles', root), preview: $('#mb-preview', root) };
  const inspector = $('#mb-inspector', root), tip = $('#mb-tip', root), ghost = $('#mb-ghost', root);

  // -- Geometry ---------------------------------------------------------------------------------------------------

  // Input: graph (object)
  // Output: object
  // Processing: Plane frames side by side, each wrapping its contexts (as plc.plane_frames does).
  const framesOf = graph => {
    if (graph.planes.every(p => p.frame)) return Object.fromEntries(graph.planes.map(p => [p.id, p.frame]));
    const frames = {};
    let x = 0;
    for (const plane of graph.planes) {
      const rects = graph.contexts.filter(c => c.plane === plane.id).map(c => c.rect);
      const w = Math.max(360, ...rects.map(r => r[0] + r[2])) + 60, h = Math.max(280, ...rects.map(r => r[1] + r[3])) + 60;
      frames[plane.id] = { x, y: 0, w, h };
      x += w + 120;
    }
    return frames;
  };
  // Input: ctx (object)
  // Output: number[]
  // Processing: A context's square in whiteboard coordinates.
  const worldRect = ctx => { const f = state.frames[ctx.plane] || { x: 0, y: 0 }; return [f.x + ctx.rect[0], f.y + ctx.rect[1], ctx.rect[2], ctx.rect[3]]; };
  const overlapOf = (a, b) => {
    const x1 = Math.max(a[0], b[0]), y1 = Math.max(a[1], b[1]), x2 = Math.min(a[0] + a[2], b[0] + b[2]), y2 = Math.min(a[1] + a[3], b[1] + b[3]);
    return x2 - x1 > 1 && y2 - y1 > 1 ? [x1, y1, x2 - x1, y2 - y1] : null;
  };
  // Input: inner (number[]), holes (number[][])
  // Output: number[]
  // Processing: The biggest part of a rectangle left clear of the overlaps on it, so a context's own memory never hides under shared memory.
  const freeRect = (inner, holes) => {
    let r = inner;
    for (const h of holes) {
      const o = overlapOf(r, h);
      if (!o) continue;
      const options = [[r[0], r[1], o[0] - r[0], r[3]], [o[0] + o[2], r[1], r[0] + r[2] - o[0] - o[2], r[3]],
        [r[0], r[1], r[2], o[1] - r[1]], [r[0], o[1] + o[3], r[2], r[1] + r[3] - o[1] - o[3]]];
      r = options.reduce((best, c) => (c[2] * c[3] > best[2] * best[3] ? c : best), [r[0], r[1], 0, 0]);
    }
    return r;
  };
  // Input: weights (number[]), rect (number[])
  // Output: number[][]
  // Processing: A squarified treemap: one rectangle per weight, as square as the space allows, in order.
  const treemap = (weights, rect) => {
    const out = new Array(weights.length);
    const total = weights.reduce((a, b) => a + b, 0);
    if (!total || rect[2] < 4 || rect[3] < 4) return weights.map(() => null);
    const scale = (rect[2] * rect[3]) / total;
    let [x, y, w, h] = rect, i = 0;
    const worst = (row, side) => { const s = row.reduce((a, b) => a + b, 0); const mx = Math.max(...row), mn = Math.min(...row); return Math.max((side * side * mx) / (s * s), (s * s) / (side * side * mn)); };
    while (i < weights.length) {
      const side = Math.min(w, h);
      const row = [weights[i] * scale];
      let j = i + 1;
      while (j < weights.length && worst([...row, weights[j] * scale], side) <= worst(row, side)) { row.push(weights[j] * scale); j++; }
      const sum = row.reduce((a, b) => a + b, 0), thick = sum / side;
      let offset = 0;
      row.forEach((area, k) => {
        const len = area / thick;
        out[i + k] = w >= h ? [x, y + offset, thick, len] : [x + offset, y, len, thick];
        offset += len;
      });
      if (w >= h) { x += thick; w -= thick; } else { y += thick; h -= thick; }
      i = j;
    }
    return out;
  };

  // Input: files (string[])
  // Output: string
  // Processing: The part of the project a context works on, short: its top folders and files.
  const partsOf = files => {
    const tops = [...new Set(files.map(f => String(f).split('/')[0] + (String(f).includes('/') ? '/' : '')))];
    return tops.slice(0, 3).join(', ') + (tops.length > 3 ? ` +${tops.length - 3}` : '');
  };

  // Input: n (number), word (string)
  // Output: string
  // Processing: "1 context", "2 contexts".
  const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

  // -- Rendering (board) ------------------------------------------------------------------------------------------

  // Input: none
  // Output: void
  // Processing: Draw the whole board from the graph: planes, sends, contexts with their memory boxes and agents, overlaps with theirs.
  function render() {
    const g = state.graph;
    if (!g) return;
    state.frames = framesOf(g);
    const sel = state.selected;
    layers.planes.innerHTML = g.planes.map((p, i) => {
      const f = state.frames[p.id], tokens = g.contexts.filter(c => c.plane === p.id).reduce((n, c) => n + c.tokens, 0);
      // The plane is a map of memory cells; the cells show faintly, never their addresses.
      return `<defs><pattern id="mb-cells-${i}" width="${CELL}" height="${CELL}" patternUnits="userSpaceOnUse" patternTransform="translate(${f.x},${f.y})"><rect x="2" y="2" width="${CELL - 4}" height="${CELL - 4}" rx="4" class="mb-cell"/></pattern></defs>
        <g class="mb-plane${sel?.kind === 'plane' && sel.id === p.id ? ' sel' : ''}${state.plane && state.plane !== p.id ? ' away' : ''}" data-plane="${esc(p.id)}" style="--z:${i}">
        <rect class="mb-plane-sheet" x="${f.x}" y="${f.y}" width="${f.w}" height="${f.h}" rx="24"/>
        <text class="mb-plane-name" x="${f.x + 4}" y="${f.y - 38}">${esc(p.label)}</text>
        <text class="mb-plane-meta" x="${f.x + 4}" y="${f.y - 16}">${plural(g.contexts.filter(c => c.plane === p.id).length, 'context')} · ${fmt(tokens)} tokens${p.people?.length ? ' · ' + esc(p.people.join(', ')) : ''}</text></g>`;
    }).join('');
    const shared = g.shared.filter(s => s.rect);
    const holesFor = id => shared.filter(s => s.between.includes(id)).map(s => { const c = g.contexts.find(x => x.id === id); const f = state.frames[c.plane]; return [f.x + s.rect[0], f.y + s.rect[1], s.rect[2], s.rect[3]]; });
    layers.contexts.innerHTML = g.contexts.map(c => {
      const [x, y, w, h] = worldRect(c), hu = hue(c.id), selected = sel?.kind === 'context' && sel.id === c.id;
      const holes = holesFor(c.id);
      const loose = c.memory.filter(m => !isPermanent(c, m)).length;
      // The note never covers tiles: it takes the empty rows under the last tile, else sits under the square, below the faces.
      const rowsUsed = Math.max(0, ...cellsOf(c, [x, y, w, h], holes, hu).items.flatMap(it => it.cells.map(([r]) => r + 1)));
      const roomBelow = h - rowsUsed * CELL - 8;
      const noteRect = roomBelow >= 58 ? [x + 8, y + h - roomBelow, w - 16, roomBelow - 4] : [x - 2, y + h + (c.files?.length ? 40 : 20), Math.max(w, 240), 52];
      const boxes = cellMap(c, [x, y, w, h], holes, c.id, hu) + (loose ? '' : emptyNote(noteRect, c.memory.length));
      const budget = c.budget_side ? `<rect class="mb-budget" x="${x}" y="${y}" width="${c.budget_side}" height="${c.budget_side}" rx="10"/>` : '';
      const ax = clearX(x + 12, y + h - 14, y + h + 14, holes);
      const agents = c.agents.map((a, i) => `<g class="mb-agent" data-agent="${esc(a)}" data-from="${esc(c.id)}" transform="translate(${ax + 12 + i * 28},${y + h})"><circle r="12" style="--h:${hue(a)}"/><text dy="4">${esc(initials(a))}</text><title>${esc(a)}: drag onto another context to move it</title></g>`).join('');
      const used = Math.min(100, Math.round(100 * c.tokens / Math.max(1, c.capacity || c.tokens)));
      return `<g class="mb-ctx${selected ? ' sel' : ''}${state.plane && state.plane !== c.plane ? ' away' : ''}" data-ctx="${esc(c.id)}" style="--h:${hu}">
        ${budget}<rect class="mb-sq" x="${x}" y="${y}" width="${w}" height="${h}" rx="10"/>
        <rect class="mb-free" x="${x}" y="${y}" width="${w}" height="${h}" rx="10" fill="url(#mb-cells-${g.planes.findIndex(p => p.id === c.plane)})"/>
        <text class="mb-ctx-name" x="${x + 2}" y="${y - 10}" data-full="${esc(c.label)}">${esc(c.label)}<title>${esc(c.label)}</title></text>
        <text class="mb-ctx-size" x="${x + w - 2}" y="${y - 10}" text-anchor="end">${used}% full</text>
        ${c.files?.length ? `<text class="mb-ctx-part" x="${x + 2}" y="${y + h + 30}">${esc(partsOf(c.files))}<title>Works on: ${esc(c.files.join(', '))}</title></text>` : ''}
        <g class="mb-boxes">${boxes}</g>${agents}
      </g>`;
    }).join('');
    // Trim corners sit above every square and overlap, so a corner under a neighbour can still be grabbed.
    layers.handles.innerHTML = g.contexts.map(c => {
      const [x, y, w, h] = worldRect(c), selected = sel?.kind === 'context' && sel.id === c.id;
      return `<g class="mb-handle${selected ? ' sel' : ''}" data-trim="${esc(c.id)}" style="--h:${hue(c.id)}" transform="translate(${x + w},${y + h})">
        <rect x="-18" y="-18" width="22" height="22" rx="6"/><path d="M-12,-3 L-3,-12 M-7,-3 L-3,-7"/>
        <title>Drag to shrink “${esc(c.label)}” (least important memory goes first); double-click to lift its budget</title></g>`;
    }).join('');
    layers.shared.innerHTML = shared.map(s => {
      const c = g.contexts.find(x => x.id === s.between[0]), f = state.frames[c.plane];
      const [x, y, w, h] = [f.x + s.rect[0], f.y + s.rect[1], s.rect[2], s.rect[3]];
      const h1 = hue(s.between[0]), h2 = hue(s.between[1]), selected = sel?.kind === 'shared' && sel.id === s.key;
      const boxes = cellMap(s, [x, y, w, h], [], s.key, (h1 + h2) / 2);
      return `<g class="mb-shared${selected ? ' sel' : ''}${state.plane && state.plane !== c.plane ? ' away' : ''}" data-shared="${esc(s.key)}" style="--h1:${h1};--h2:${h2}">
        <rect class="mb-ov" x="${x}" y="${y}" width="${w}" height="${h}" rx="6"/><rect class="mb-ov-hatch" x="${x}" y="${y}" width="${w}" height="${h}" rx="6" fill="url(#mb-hatch)"/>
        ${w > 60 ? `<text class="mb-ov-name" x="${x + w / 2}" y="${y - 6}" text-anchor="middle">${esc(s.label || 'shared')}</text>` : ''}
        <g class="mb-boxes">${boxes}</g><title>Shared by ${esc(s.between.join(' and '))}: saved once, read by both</title></g>`;
    }).join('');
    layers.sends.innerHTML = g.sends.map(s => {
      const a = g.contexts.find(c => c.id === s.from), b = g.contexts.find(c => c.id === s.to);
      if (!a || !b || (state.plane && (a.plane !== state.plane || b.plane !== state.plane))) return '';
      const ra = worldRect(a), rb = worldRect(b);
      const p1 = [ra[0] + ra[2] / 2, ra[1] + ra[3] / 2], p2 = [rb[0] + rb[2] / 2, rb[1] + rb[3] / 2];
      const edge = (r, from) => { const cx = r[0] + r[2] / 2, cy = r[1] + r[3] / 2, dx = from[0] - cx, dy = from[1] - cy, t = Math.min(Math.abs(r[2] / 2 / (dx || 1e-6)), Math.abs(r[3] / 2 / (dy || 1e-6))); return [cx + dx * t, cy + dy * t]; };
      const e1 = edge(ra, p2), e2 = edge(rb, p1), mx = (e1[0] + e2[0]) / 2, my = (e1[1] + e2[1]) / 2 - Math.min(160, Math.hypot(e2[0] - e1[0], e2[1] - e1[1]) * 0.25);
      return `<g class="mb-send"><path d="M${e1[0]},${e1[1]} Q${mx},${my} ${e2[0]},${e2[1]}" marker-end="url(#mb-arrow)"/>${s.label ? `<text x="${mx}" y="${my + 4}" text-anchor="middle">${esc(s.label)}</text>` : ''}<title>${esc(s.from)} sends to ${esc(s.to)}</title></g>`;
    }).join('');
    const tray = $('#mb-tray', root);
    tray.hidden = !g.unplaced.length;
    tray.innerHTML = g.unplaced.length ? `<span>Not in a context:</span>${g.unplaced.map(a => `<button class="mb-chip" data-agent="${esc(a)}" style="--h:${hue(a)}" title="Drag onto a context">${esc(a)}</button>`).join('')}` : '';
    $('#mb-sub', root).textContent = `${g.planes.length} plane${g.planes.length === 1 ? '' : 's'} · ${g.contexts.length} context${g.contexts.length === 1 ? '' : 's'} · ${g.shared.length} overlap${g.shared.length === 1 ? '' : 's'} · ${fmt(g.contexts.reduce((n, c) => n + c.tokens, 0))} tokens`;
    fitLabels();
    renderInspector();
  }

  // Input: x (number), top (number), bottom (number), holes (number[][])
  // Output: number
  // Processing: Move x right past any overlap strip that covers the band from top to bottom, so titles and agents stay readable.
  function clearX(x, top, bottom, holes) {
    let moved = true;
    while (moved) {
      moved = false;
      for (const [hx, hy, hw, hh] of holes) {
        if (hy < bottom && hy + hh > top && hx <= x + 4 && hx + hw > x - 4) { x = hx + hw + 10; moved = true; }
      }
    }
    return x;
  }

  // Input: none
  // Output: void
  // Processing: Shorten each context's title with an ellipsis when it would run into its token count; the full name stays as a tooltip.
  function fitLabels() {
    layers.contexts.querySelectorAll('.mb-ctx').forEach(g => {
      const name = g.querySelector('.mb-ctx-name'), size = g.querySelector('.mb-ctx-size'), sq = g.querySelector('.mb-sq');
      if (!name || !size || !sq) return;
      const full = name.dataset.full, tip = name.querySelector('title');
      const room = +sq.getAttribute('x') + +sq.getAttribute('width') - +name.getAttribute('x') - size.getComputedTextLength() - 14;
      name.firstChild.nodeValue = full;
      if (name.getComputedTextLength() <= room) return;
      let n = full.length;
      while (n > 1 && name.getComputedTextLength() > room) { n--; name.firstChild.nodeValue = full.slice(0, n).trimEnd() + '…'; }
      if (tip) name.appendChild(tip);
    });
  }

  // Input: rect (number[])
  // Output: string
  // Processing: What an empty context says: what memory is and how it fills, so the next step is obvious.
  function emptyNote(rect, structure = 0) {
    const [x, y, w, h] = rect;
    if (w < 120 || h < 40) return '';
    return `<foreignObject class="mb-empty" x="${x}" y="${y}" width="${w}" height="${h}"><div xmlns="http://www.w3.org/1999/xhtml">
      <b>${structure ? 'Only the project structure so far' : 'No memory yet'}</b><span>Agents save facts with <code>/remember</code>, or click the square to add one.</span></div></foreignObject>`;
  }

  // Input: node (object), rect (number[]), holes (number[][]), owner (string), hu (number)
  // Output: string
  // Processing: The memory as an address map: the area's cells (minus overlaps, which hold shared memory) filled in
  //   address order, each item taking one cell per few tokens, drawn as rounded runs row by row; the permanent project
  //   structure comes first in a warm colour, each partition in its own hue, and free cells stay faint.
  function cellsOf(node, rect, holes, hu) {
    const [x0, y0, w, h] = rect, cols = Math.round(w / CELL), rows = Math.round(h / CELL);
    const inHole = (cx, cy) => holes.some(([hx, hy, hw, hh]) => cx > hx && cx < hx + hw && cy > hy && cy < hy + hh);
    const free = [];
    for (let r = 0; r < rows; r++) for (let q = 0; q < cols; q++) {
      if (!inHole(x0 + q * CELL + CELL / 2, y0 + r * CELL + CELL / 2)) free.push([r, q]);
    }
    let at = 0;
    const items = [];
    fillOrder({ partitions: node.partitions || [], memory: node.memory }).forEach((i, rank) => {
      const m = node.memory[i];
      const need = Math.max(1, Math.ceil((m.tokens + 4) / CELL_TOKENS));
      const cells = free.slice(at, at + need);
      at += need;
      const part = partOf(node, m), keep = !!part?.permanent;
      if (cells.length) items.push({ index: i, rank, cells, keep, tint: keep ? 38 : part ? hue(part.id) : hu, m });
    });
    return { items, full: at > free.length };
  }

  // Input: node (object), rect (number[]), holes (number[][]), owner (string), hu (number)
  // Output: string
  // Processing: Draw the address map of cellsOf: each item's cells as rounded runs row by row.
  function cellMap(node, rect, holes, owner, hu) {
    const [x0, y0, w, h] = rect;
    const { items, full } = cellsOf(node, rect, holes, hu);
    let out = '';
    items.forEach(({ index: i, rank, cells, keep: permanent, tint, m }) => {
      const runs = [];
      for (const [r, q] of cells) {
        const last = runs[runs.length - 1];
        if (last && last.r === r && last.q + last.n === q) last.n++; else runs.push({ r, q, n: 1 });
      }
      const selected = state.selected?.kind === 'memory' && state.selected.owner === owner && state.selected.index === i;
      const tiles = runs.map(run => `<rect x="${x0 + run.q * CELL + 2}" y="${y0 + run.r * CELL + 2}" width="${run.n * CELL - 4}" height="${CELL - 4}" rx="5"/>`).join('');
      out += `<g class="mb-mem${permanent ? ' keep' : ''}${selected ? ' sel' : ''}${m.from ? ' sent' : ''}" data-owner="${esc(owner)}" data-index="${i}" style="--mh:${tint};--d:${Math.min(rank, 40) * 18}ms">${tiles}</g>`;
    });
    if (full) out += `<g class="mb-over"><rect x="${x0 + w - 46}" y="${y0 + h - 22}" width="40" height="18" rx="9"/><text x="${x0 + w - 26}" y="${y0 + h - 9}" text-anchor="middle">full</text><title>More memory than room: Atlas grows the area on the next save</title></g>`;
    return out;
  }

  // Input: g (object)
  // Output: object
  // Processing: The 3D scene in cell units: planes, contexts with their filled cells (the same order as the board), overlaps, sends.
  function sceneOf(g) {
    const frames = framesOf(g), u = v => v / CELL;
    const busy = new Set((wb.board?.widgets || []).filter(w => w.auto && w.state === 'working').map(w => w.label));
    const flat = (node, rect, holes, hu) => cellsOf(node, rect, holes, hu).items
      .flatMap(it => it.cells.map(([r, q]) => ({ r, q, keep: it.keep, tint: it.tint, index: it.index, rank: it.rank })))
      .map((c, k) => ({ ...c, order: k }));
    const shared = g.shared.filter(s => s.rect);
    return {
      planes: g.planes.map(p => {
        const f = frames[p.id], list = g.contexts.filter(c => c.plane === p.id);
        return { id: p.id, label: esc(p.label), meta: `${plural(list.length, 'context')} · ${fmt(list.reduce((n, c) => n + c.tokens, 0))} tokens`, w: u(f.w), h: u(f.h) };
      }),
      contexts: g.contexts.map(c => {
        const holes = shared.filter(s => s.between.includes(c.id)).map(s => s.rect);
        return { id: c.id, plane: c.plane, label: esc(c.label), hue: hue(c.id), x: u(c.rect[0]), y: u(c.rect[1]), w: u(c.rect[2]), h: u(c.rect[3]),
          used: Math.min(100, Math.round(100 * c.tokens / Math.max(1, c.capacity || c.tokens))), cells: flat(c, c.rect, holes, hue(c.id)),
          agents: c.agents.map(a => ({ name: a, initials: esc(initials(a)), hue: hue(a), working: busy.has(a) })) };
      }),
      shared: shared.map(s => {
        const c = g.contexts.find(x => x.id === s.between[0]);
        return { key: s.key, plane: c.plane, x: u(s.rect[0]), y: u(s.rect[1]), w: u(s.rect[2]), h: u(s.rect[3]), cells: flat(s, s.rect, [], (hue(s.between[0]) + hue(s.between[1])) / 2) };
      }),
      sends: g.sends.map(s => ({ from: s.from, to: s.to, label: esc(s.label || '') })),
    };
  }

  // Input: none
  // Output: void
  // Input: force3d (boolean)
  // Processing: Show every plane, stacked in 3D. On opening, a single plane goes straight to its 2D map; the
  //             "3D view" button (force3d) always shows the 3D one, even for one plane. Before the memory could be
  //             read there is nothing to show: load() comes back here once it is.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function showPlanes(force3d = false) {
    const planes = state.graph?.planes || [];
    state.started = !!state.graph;
    if (!state.graph) return setMode('board');
    if (planes.length === 1 && !force3d) return showPlane(planes[0].id);
    state.plane = null;
    setMode('3d');
  }
  // Input: id (string), selectId (string | null)
  // Output: void
  // Processing: Go into one plane: its 2D address map, fitted, the other planes stepped back.
  function showPlane(id, selectId = null) {
    state.plane = id;
    setMode('board');
    render();
    fit(true);
    if (selectId) select({ kind: 'context', id: selectId });
  }

  // Input: none
  // Output: Promise<boolean>
  // Processing: Start the three.js view (loaded the first time 3D opens); false when WebGL is not available, so the drawn view is used.
  async function startGl() {
    const T = state.three;
    if (T.gl) { T.gl.update(sceneOf(state.graph)); T.gl.overview(); return true; }
    if (T.glFailed || !state.graph) return false;
    try {
      const mod = await import(new URL('memory-3d.js', HERE).href);
      const host = $('#mb-gl', root);
      host.hidden = false;
      const gl = mod.mount(host, sceneOf(state.graph), { onPick: pick => {
        if (pick.kind === 'plane') return showPlane(pick.id);
        const owner = pick.id || pick.owner, c = state.graph.contexts.find(x => x.id === owner) || state.graph.contexts.find(x => x.id === String(owner).split('+')[0]);
        showPlane(c?.plane || state.graph.planes[0].id, c?.id);
      } });
      if (!gl.ok) throw gl.error || new Error('WebGL is not available');
      T.gl = gl;
      renderRail();
      return true;
    } catch (err) {
      T.glFailed = true;
      $('#mb-gl', root).hidden = true;
      console.warn('3D view: using the simple drawing', err);
      return false;
    }
  }
  // Input: none
  // Output: void
  // Processing: The layer rail: in 3D one stop per plane to fly down the stack; on the flat map the same stops hop between
  //             layers, and "Side by side" lays every layer out at once so you can zoom across several of them.
  function renderRail() {
    const rail = $('#mb-rail', root), g = state.graph;
    if (!g) return;
    const flat = state.mode === 'board', many = g.planes.length > 1;
    rail.hidden = !(state.mode === '3d' && state.three.gl) && !(flat && many);
    const on = i => flat && state.plane === g.planes[i].id ? ' class="on"' : '';
    rail.innerHTML = `<small>${flat ? 'Layers · [ and ] to step' : 'Click a layer to open it'}</small>`
      + g.planes.map((p, i) => `<button data-fly="${i}"${on(i)}><i style="--z:${i}"></i>${esc(p.label)}</button>`).join('')
      + (flat ? `<button data-fly="all"${!state.plane ? ' class="on"' : ''}><i class="all"></i>Side by side</button>` : '');
  }
  // Input: none
  // Output: void
  // Processing: Lay every layer out flat on one map, fitted, so you can zoom across several layers at once.
  function showLayersFlat() {
    state.plane = null;
    setMode('board');
    render();
    fit(true);
  }
  // Input: step (number: -1 or 1)
  // Output: void
  // Processing: Hop to the previous or next layer on the flat map.
  function stepLayer(step) {
    const ps = state.graph?.planes || [];
    if (ps.length < 2) return;
    const i = ps.findIndex(p => p.id === state.plane);
    const next = i < 0 ? (step > 0 ? 0 : ps.length - 1) : (i + step + ps.length) % ps.length;
    showPlane(ps[next].id);
  }

  // -- View: pan and zoom -----------------------------------------------------------------------------------------

  // Input: none
  // Output: void
  // Processing: Apply the view to the world, and the level of detail for this zoom (far, mid, near).
  function applyView() {
    const v = state.view;
    world.setAttribute('transform', `translate(${v.x},${v.y}) scale(${v.s})`);
    svg.style.setProperty('--inv', String(1 / v.s));
    const level = v.s < 0.5 ? 'zoom-far' : v.s < 1.3 ? 'zoom-mid' : 'zoom-near';
    if (!svg.classList.contains(level)) svg.classList.remove('zoom-far', 'zoom-mid', 'zoom-near'), svg.classList.add(level);
    $('#mb-zoom', root).textContent = `${Math.round(v.s * 100)}%`;
    if (!state.fitQueued) { state.fitQueued = true; requestAnimationFrame(() => { state.fitQueued = false; fitLabels(); }); }
  }
  // Input: none
  // Output: void
  // Processing: Ease the view toward its goal a little each frame, so zooming glides instead of jumping.
  function glide() {
    const v = state.view, g = state.goal, k = reduced() ? 1 : 0.24;
    v.x += (g.x - v.x) * k; v.y += (g.y - v.y) * k; v.s += (g.s - v.s) * k;
    const done = Math.abs(g.x - v.x) < 0.3 && Math.abs(g.y - v.y) < 0.3 && Math.abs(g.s - v.s) < 0.0008;
    if (done) Object.assign(v, g);
    applyView();
    state.animating = !done;
    if (!done) requestAnimationFrame(glide);
  }
  const startGlide = () => { if (!state.animating) { state.animating = true; requestAnimationFrame(glide); } };
  // Input: factor (number), cx (number), cy (number)
  // Output: void
  // Processing: Zoom by a factor around a point on screen, keeping that point under the pointer; never so far out that the planes shrink to a dot.
  function zoomAt(factor, cx, cy) {
    // Zooming out stops a little past "everything fits" (still far enough for the overview detail level).
    const least = clamp(Math.min((state.fitScale || 0.2) * 0.6, 0.45), 0.12, 0.45);
    const g = state.goal, s = clamp(g.s * factor, least, 4);
    // Keep zooming out at the edge (a few wheel turns) and you rise out of the layer into the 3D stack.
    if (factor < 1 && g.s <= least * 1.01 && state.mode === 'board') {
      const now = performance.now();
      state.outPush = now - (state.outAt || 0) < 700 ? (state.outPush || 0) + 1 : 1;
      state.outAt = now;
      if (state.outPush >= 4) { state.outPush = 0; return showPlanes(true); }
    }
    const wx = (cx - g.x) / g.s, wy = (cy - g.y) / g.s;
    state.goal = { s, x: cx - wx * s, y: cy - wy * s };
    startGlide();
  }
  // Input: animate (boolean)
  // Output: void
  // Processing: Fit every plane on screen.
  function fit(animate = true) {
    const fr = state.plane && state.frames[state.plane] ? [state.frames[state.plane]] : Object.values(state.frames);
    if (!fr.length) return;
    const box = stage.getBoundingClientRect(), right = inspector.classList.contains('open') ? 340 : !$('#mb-rail', root).hidden && state.mode === 'board' ? 200 : 0;
    const minX = Math.min(...fr.map(f => f.x)), minY = Math.min(...fr.map(f => f.y)) - 60;
    const maxX = Math.max(...fr.map(f => f.x + f.w)), maxY = Math.max(...fr.map(f => f.y + f.h));
    const s = clamp(Math.min((box.width - right - 120) / (maxX - minX), (box.height - 140) / (maxY - minY)), 0.12, 1.6);
    state.fitScale = s;
    state.goal = { s, x: (box.width - right - (maxX - minX) * s) / 2 - minX * s, y: (box.height - (maxY - minY) * s) / 2 - minY * s + 20 };
    if (animate) startGlide(); else { state.view = { ...state.goal }; applyView(); }
  }
  const toWorld = (cx, cy) => { const r = svg.getBoundingClientRect(), v = state.view; return [(cx - r.left - v.x) / v.s, (cy - r.top - v.y) / v.s]; };

  // -- Hit testing ------------------------------------------------------------------------------------------------

  // Input: wx (number), wy (number), skip (string | null)
  // Output: object | null
  // Processing: What is under a whiteboard point: an overlap first (it sits on top), then a context, then a plane.
  function hit(wx, wy, skip = null) {
    const g = state.graph;
    const inside = r => wx >= r[0] && wx <= r[0] + r[2] && wy >= r[1] && wy <= r[1] + r[3];
    for (const s of g.shared) {
      if (!s.rect || s.between.includes(skip)) continue;
      const c = g.contexts.find(x => x.id === s.between[0]), f = state.frames[c.plane];
      if (inside([f.x + s.rect[0], f.y + s.rect[1], s.rect[2], s.rect[3]])) return { kind: 'shared', id: s.key };
    }
    for (const c of [...g.contexts].reverse()) if (c.id !== skip && (!state.plane || c.plane === state.plane) && inside(worldRect(c))) return { kind: 'context', id: c.id };
    for (const [id, f] of Object.entries(state.frames)) if ((!state.plane || id === state.plane) && inside([f.x, f.y, f.w, f.h])) return { kind: 'plane', id };
    return null;
  }

  // -- Pointer: pan, drag squares, trim, drag memory and agents ---------------------------------------------------

  svg.addEventListener('pointerdown', e => {
    if (e.button !== 0 || !state.graph) return;
    const trim = e.target.closest('[data-trim]'), mem = e.target.closest('.mb-mem'), agent = e.target.closest('.mb-agent');
    const ctxNode = e.target.closest('[data-ctx]'), sharedNode = e.target.closest('[data-shared]'), planeNode = e.target.closest('[data-plane]');
    const [wx, wy] = toWorld(e.clientX, e.clientY);
    svg.setPointerCapture(e.pointerId);
    hideTip();
    if (trim) {
      const c = state.graph.contexts.find(x => x.id === trim.dataset.trim);
      state.drag = { kind: 'trim', id: c.id, start: [wx, wy], side: c.rect[2], rect: worldRect(c), moved: false };
    } else if (agent) {
      state.drag = { kind: 'agent', agent: agent.dataset.agent, from: agent.dataset.from, x0: e.clientX, y0: e.clientY, moved: false };
    } else if (mem && state.view.s >= 0.5) {
      state.drag = { kind: 'memory', owner: mem.dataset.owner, index: +mem.dataset.index, item: memoryAt(mem.dataset.owner, +mem.dataset.index), x0: e.clientX, y0: e.clientY, moved: false };
    } else if (ctxNode || (sharedNode && !mem)) {
      const id = ctxNode ? ctxNode.dataset.ctx : null;
      if (!id) { state.drag = { kind: 'click', target: { kind: 'shared', id: sharedNode.dataset.shared }, x0: e.clientX, y0: e.clientY }; return; }
      const c = state.graph.contexts.find(x => x.id === id), rect = worldRect(c);
      state.drag = { kind: 'context', id, offset: [wx - rect[0], wy - rect[1]], rect, start: [...rect], plane: c.plane, moved: false, x0: e.clientX, y0: e.clientY };
    } else if (mem) {
      state.drag = { kind: 'click', target: { kind: 'memory', owner: mem.dataset.owner, index: +mem.dataset.index }, x0: e.clientX, y0: e.clientY };
    } else {
      state.drag = { kind: 'pan', x0: e.clientX, y0: e.clientY, vx: state.goal.x, vy: state.goal.y, plane: planeNode?.dataset.plane, moved: false };
    }
  });

  svg.addEventListener('pointermove', e => {
    const d = state.drag;
    if (!d) return hover(e);
    if (!(e.buttons & 1)) return dropDrag();
    const far = Math.hypot(e.clientX - (d.x0 ?? e.clientX), e.clientY - (d.y0 ?? e.clientY)) > 4;
    if (d.kind === 'pan') {
      if (!far && !d.moved) return;
      d.moved = true;
      state.goal.x = state.view.x = d.vx + e.clientX - d.x0;
      state.goal.y = state.view.y = d.vy + e.clientY - d.y0;
      root.classList.add('panning');
      applyView();
    } else if (d.kind === 'context') {
      if (!far && !d.moved) return;
      d.moved = true;
      const [wx, wy] = toWorld(e.clientX, e.clientY);
      d.rect = [Math.round((wx - d.offset[0]) / 5) * 5, Math.round((wy - d.offset[1]) / 5) * 5, d.rect[2], d.rect[3]];
      const node = layers.contexts.querySelector(`[data-ctx="${CSS.escape(d.id)}"]`);
      node.classList.add('dragging');
      node.setAttribute('transform', `translate(${d.rect[0] - d.start[0]},${d.rect[1] - d.start[1]})`);
      root.classList.add('moving');
      previewOverlaps(d);
    } else if (d.kind === 'trim') {
      const [wx, wy] = toWorld(e.clientX, e.clientY);
      d.moved = true;
      d.newSide = clamp(Math.max(wx - d.rect[0], wy - d.rect[1]), MIN_SIDE, 2400);
      previewTrim(d);
    } else if (d.kind === 'memory' || d.kind === 'agent') {
      if (!far && !d.moved) return;
      d.moved = true;
      const [wx, wy] = toWorld(e.clientX, e.clientY);
      const target = hit(wx, wy);
      d.target = d.kind === 'agent' ? (target?.kind === 'context' ? target : target?.kind === 'shared' ? null : null) : (target && target.kind !== 'plane' ? target : null);
      showGhost(e, d);
      markTarget(d.target);
    }
  });

  svg.addEventListener('pointerup', e => finishDrag(e));
  // Input: none
  // Output: void
  // Processing: A drag whose release the page never saw (a move with no button held, a cancelled pointer, the window losing focus) ends with everything where it was, so nothing keeps following the mouse.
  // Changed by: Claude Code
  // Date: 2026-12-24
  function dropDrag() {
    state.three.drag = null;
    if (!state.drag) return;
    state.drag = null;
    root.classList.remove('panning', 'moving');
    hideGhost();
    markTarget(null);
    clearPreview();
    render();
  }
  svg.addEventListener('pointercancel', dropDrag);
  window.addEventListener('blur', dropDrag);
  svg.addEventListener('dblclick', e => {
    const trim = e.target.closest('[data-trim]');
    if (trim) { e.stopPropagation(); return act(op('context.trim', { context: trim.dataset.trim, budget: 0 }), 'Budget lifted: this context can grow again.'); }
    const node = e.target.closest('[data-ctx],[data-shared],[data-plane]');
    if (node) { e.stopPropagation(); select(node.dataset.ctx ? { kind: 'context', id: node.dataset.ctx } : node.dataset.shared ? { kind: 'shared', id: node.dataset.shared } : { kind: 'plane', id: node.dataset.plane }); $('.mb-field input', inspector)?.focus(); return; }
    const box = svg.getBoundingClientRect();
    zoomAt(1.8, e.clientX - box.left, e.clientY - box.top);
  });

  // Input: e (PointerEvent)
  // Output: Promise<void>
  // Processing: End a drag: save a moved square, a trim, a moved memory box or agent; a click without a drag selects.
  async function finishDrag(e) {
    const d = state.drag;
    state.drag = null;
    root.classList.remove('panning', 'moving');
    hideGhost();
    markTarget(null);
    if (!d) return;
    if (d.kind === 'click') return select(d.target);
    if (d.kind === 'pan') { if (!d.moved) select(d.plane ? { kind: 'plane', id: d.plane } : null); return; }
    if (d.kind === 'context' && !d.moved) { clearPreview(); return select({ kind: 'context', id: d.id }); }
    if (d.kind === 'memory' && !d.moved) return select({ kind: 'memory', owner: d.owner, index: d.index });
    if (d.kind === 'agent' && !d.moved) return select({ kind: 'agent', id: d.agent });
    if (d.kind === 'context') {
      const c = state.graph.contexts.find(x => x.id === d.id);
      const [wx, wy] = [d.rect[0] + d.rect[2] / 2, d.rect[1] + d.rect[3] / 2];
      const into = Object.entries(state.frames).find(([, f]) => wx >= f.x && wx <= f.x + f.w && wy >= f.y && wy <= f.y + f.h)?.[0] || c.plane;
      const f = state.frames[into];
      const at = [Math.max(10, d.rect[0] - f.x), Math.max(64, d.rect[1] - f.y)];
      // Show the move straight away; the server's answer (overlaps made or pulled apart) follows.
      c.rect = [at[0], at[1], c.rect[2], c.rect[3]];
      c.plane = into;
      clearPreview();
      render();
      const args = { at: { [d.id]: at } };
      if (into !== d.plane) args.planes = { [d.id]: into };
      try {
        const result = await op('context.layout', args);
        accept(result.graph);
        const o = result.overlaps || {};
        if (o.made?.length) wb.toast(`Now overlapping: ${o.made.map(k => k.replace('+', ' and ')).join(', ')} share memory there.`);
        for (const key of o.apart || []) await askApart(key);
      } catch (err) { wb.toast(err.message, true); load(); }
    } else if (d.kind === 'trim') {
      clearPreview();
      if (!d.newSide || Math.abs(d.newSide - d.side) < 3) return render();
      const budget = tokensFor(d.newSide);
      const c = state.graph.contexts.find(x => x.id === d.id);
      if (!(await confirmTrim(c, budget))) return render();
      act(op('context.trim', { context: d.id, budget: Math.max(budget, 1) }), r => r.trimmed ? `Trimmed ${c.label}: ${r.trimmed} item${r.trimmed === 1 ? '' : 's'} cut (kept in .plovane/context-trimmed.jsonl).` : `${c.label} can hold up to ${fmt(budget)} tokens.`);
    } else if (d.kind === 'memory') {
      const to = d.target?.id;
      if (!to || to === d.owner) return render();
      changeMemory(d.owner, d.index, d.item, at => op('context.move', { source: d.owner, index: at, target: to }), r => `Moved to ${to.replace('+', ' ∩ ')}: “${String(r.moved).slice(0, 60)}”.`);
    } else if (d.kind === 'agent') {
      const to = d.target?.id;
      if (!to || to === d.from) return render();
      act(op('context.join', { context: to, agent: d.agent }), `${d.agent} now works in ${to}.`);
    }
  }

  // Input: d (object)
  // Output: void
  // Processing: While a square is dragged, show the overlaps it would make, glowing, and which plane it would land on.
  function previewOverlaps(d) {
    const g = state.graph;
    const centre = [d.rect[0] + d.rect[2] / 2, d.rect[1] + d.rect[3] / 2];
    const into = Object.entries(state.frames).find(([, f]) => centre[0] >= f.x && centre[0] <= f.x + f.w && centre[1] >= f.y && centre[1] <= f.y + f.h)?.[0];
    const spots = g.contexts.filter(c => c.id !== d.id && c.plane === (into || d.plane)).map(c => [c, overlapOf(d.rect, worldRect(c))]).filter(([, o]) => o);
    layers.preview.innerHTML = spots.map(([c, o]) => `<rect class="mb-ov-live" x="${o[0]}" y="${o[1]}" width="${o[2]}" height="${o[3]}" rx="6"/><text class="mb-ov-live-label" x="${o[0] + o[2] / 2}" y="${o[1] + o[3] / 2}" text-anchor="middle">shares with ${esc(c.label)}</text>`).join('')
      + (into && into !== d.plane ? (() => { const f = state.frames[into]; return `<rect class="mb-plane-live" x="${f.x}" y="${f.y}" width="${f.w}" height="${f.h}" rx="22"/>`; })() : '');
    layers.shared.style.opacity = '0.25';
  }
  // Input: c (object), budget (number)
  // Output: number
  // Processing: How many of a context's oldest memories a budget would cut, as the server trims them.
  function cutCount(c, budget) {
    return cutSet(c, budget).size;
  }
  // Input: c (object), budget (number)
  // Output: Set<number>
  // Processing: Which memories a budget would cut, in the server's order (never the project structure).
  function cutSet(c, budget) {
    let tokens = c.tokens;
    const cut = new Set();
    for (const i of clearOrder(c)) { if (tokens <= budget) break; tokens -= c.memory[i].tokens + 4; cut.add(i); }
    return cut;
  }
  const markCut = (c, cut) => $$('.mb-mem', layers.contexts.querySelector(`[data-ctx="${CSS.escape(c.id)}"]`)).forEach(m => m.classList.toggle('cut', cut.has(+m.dataset.index)));

  // Input: c (object), budget (number)
  // Output: Promise<boolean>
  // Processing: Before a trim that would cut more than two memories, ask, so one careless drag can't empty a context.
  function confirmTrim(c, budget) {
    const cut = cutCount(c, budget);
    if (cut <= 2) return Promise.resolve(true);
    const dialog = $('#mb-dialog', root), all = cut >= c.memory.length;
    return new Promise(resolve => {
      dialog.hidden = false;
      dialog.innerHTML = `<div class="mb-card" role="dialog" aria-modal="true" aria-labelledby="mb-trim-title"><h3 id="mb-trim-title">Cut ${all ? `all ${cut}` : `${cut} of ${c.memory.length}`} memories from “${esc(c.label)}”?</h3>
        <p>The least important go first, then the oldest; the project structure is never cut. The agents here stop seeing them; a copy is kept in .plovane/context-trimmed.jsonl.</p>
        <div class="mb-card-actions"><button data-trim-ok class="danger">Cut ${cut}</button><button data-trim-no data-cancel class="primary">Keep them</button></div></div>`;
      $('[data-trim-no]', dialog).focus();
      dialog.onclick = e => {
        const ok = e.target.closest('[data-trim-ok]'), no = e.target.closest('[data-trim-no]');
        if (!ok && !no) return;
        dialog.hidden = true;
        resolve(Boolean(ok));
      };
    });
  }

  // Input: d (object)
  // Output: void
  // Processing: While a corner is dragged, show the new size, its token budget, and which memory boxes (oldest first) would be cut.
  function previewTrim(d) {
    const c = state.graph.contexts.find(x => x.id === d.id), budget = tokensFor(d.newSide);
    const set = cutSet(c, budget), cut = set.size;
    markCut(c, set);
    const [x, y] = d.rect, s = d.newSide, grow = s > d.side;
    layers.preview.innerHTML = `<rect class="mb-trim-live${grow ? ' grow' : ''}" x="${x}" y="${y}" width="${s}" height="${s}" rx="14"/>
      <g class="mb-trim-tag" transform="translate(${x + s + 10},${y + s - 8})"><rect x="0" y="-16" width="${grow ? 150 : 178}" height="24" rx="12"/><text x="12" y="1">${grow ? `holds up to ${fmt(budget)} tokens` : `${fmt(budget)} tokens · cuts ${cut}`}</text></g>`;
  }
  const clearPreview = () => { layers.preview.innerHTML = ''; layers.shared.style.opacity = ''; $$('.mb-mem.cut', root).forEach(m => m.classList.remove('cut')); };
  // Input: e (PointerEvent), d (object)
  // Output: void
  // Processing: The floating card under the pointer while a memory box or an agent is dragged.
  function showGhost(e, d) {
    const box = stage.getBoundingClientRect();
    if (ghost.hidden) {
      ghost.hidden = false;
      if (d.kind === 'agent') ghost.innerHTML = `<span class="mb-dotav" style="--h:${hue(d.agent)}">${esc(initials(d.agent))}</span>${esc(d.agent)}`;
      else { const m = memoryAt(d.owner, d.index); ghost.innerHTML = esc(String(m?.text || '').slice(0, 90)); }
    }
    ghost.style.transform = `translate(${e.clientX - box.left + 14}px,${e.clientY - box.top + 12}px)`;
    ghost.classList.toggle('ok', !!d.target);
  }
  const hideGhost = () => { ghost.hidden = true; ghost.innerHTML = ''; };
  const markTarget = t => {
    $$('.mb-drop', root).forEach(n => n.classList.remove('mb-drop'));
    if (!t) return;
    const node = t.kind === 'shared' ? layers.shared.querySelector(`[data-shared="${CSS.escape(t.id)}"]`) : layers.contexts.querySelector(`[data-ctx="${CSS.escape(t.id)}"]`);
    node?.classList.add('mb-drop');
  };
  const nodeOf = owner => state.graph.contexts.find(c => c.id === owner) || state.graph.shared.find(s => s.key === owner);
  const memoryAt = (owner, index) => (state.graph.contexts.find(c => c.id === owner) || state.graph.shared.find(s => s.key === owner))?.memory[index];
  // Input: graph (object), owner (string), item (object | undefined), index (number: where it was)
  // Output: number (-1 when it is not there)
  // Processing: Where a memory is in its context or overlap now: the list moves up when one before it is forgotten or cleared.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function placeOf(graph, owner, item, index) {
    const memory = (graph.contexts.find(c => c.id === owner) || graph.shared.find(s => s.key === owner))?.memory || [];
    const same = m => !!m && !!item && ['text', 'at', 'by', 'from'].every(k => (m[k] || '') === (item[k] || ''));
    return same(memory[index]) ? index : memory.findIndex(same);
  }
  // Input: owner (string), index (number), item (object | undefined), change ((index (number)) => Promise<object>), message (string | function)
  // Output: Promise<object | null>
  // Processing: Forget or move the memory the person sees. The server takes only its place in the list, so that is looked up again just before.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function changeMemory(owner, index, item, change, message) {
    return act(op('context.show').then(now => {
      const at = placeOf(now.graph, owner, item, index);
      if (at < 0) throw new Error('That memory is not there any more, so nothing was changed.');
      return change(at);
    }), message);
  }
  const forget = (owner, index, item) => changeMemory(owner, index, item, at => op('context.forget', { source: owner, index: at }), 'Forgotten (kept in .plovane/context-trimmed.jsonl).');

  // Input: e (PointerEvent)
  // Output: void
  // Processing: A small label for what is under the pointer, when zoomed out too far to read it.
  function hover(e) {
    const mem = e.target.closest('.mb-mem');
    if (mem) {
      const m = memoryAt(mem.dataset.owner, +mem.dataset.index), node = nodeOf(mem.dataset.owner);
      const part = m && node ? partOf(node, m) : null;
      if (m) { showTip(e, `${part ? `${part.label}${part.permanent ? ' · kept forever' : ''}\n` : ''}${m.text}${m.by ? ` — ${m.by}` : ''}`); return; }
    }
    hideTip();
  }
  const showTip = (e, text) => { const box = stage.getBoundingClientRect(); tip.hidden = false; tip.textContent = text.slice(0, 220); tip.style.transform = `translate(${e.clientX - box.left + 14}px,${e.clientY - box.top + 16}px)`; };
  const hideTip = () => { tip.hidden = true; };

  svg.addEventListener('wheel', e => {
    e.preventDefault();
    const box = svg.getBoundingClientRect();
    if (e.ctrlKey || e.metaKey || Math.abs(e.deltaY) >= 40 && !e.deltaX) zoomAt(Math.exp(-e.deltaY * (e.ctrlKey ? 0.012 : 0.0016)), e.clientX - box.left, e.clientY - box.top);
    else { state.goal.x -= e.deltaX; state.goal.y -= e.deltaY; startGlide(); }
  }, { passive: false });

  // -- Tray: agents not in a context ------------------------------------------------------------------------------

  $('#mb-tray', root).addEventListener('pointerdown', e => {
    const chip = e.target.closest('[data-agent]');
    if (!chip) return;
    e.preventDefault();
    state.drag = { kind: 'agent', agent: chip.dataset.agent, from: null, x0: e.clientX, y0: e.clientY, moved: false };
    const stop = () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); };
    const move = ev => {
      if (!(ev.buttons & 1)) dropDrag();
      const d = state.drag;
      if (!d) return stop();  // dropped, so the next drag is another one
      d.moved = true;
      const [wx, wy] = toWorld(ev.clientX, ev.clientY), t = hit(wx, wy);
      d.target = t?.kind === 'context' ? t : null;
      showGhost(ev, d);
      markTarget(d.target);
    };
    const up = ev => { stop(); finishDrag(ev); };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  });

  // -- Inspector --------------------------------------------------------------------------------------------------

  // Input: target (object | null)
  // Output: void
  // Processing: Select a plane, context, overlap, memory item or agent and show it on the right.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function select(target) {
    state.selected = target?.kind === 'memory' ? { ...target, item: memoryAt(target.owner, target.index) } : target;
    render();
  }
  // Input: none
  // Output: void
  // Processing: The right panel for what is selected: names to edit, memory to read, add or forget, agents to move, the trim slider.
  function renderInspector() {
    const g = state.graph, s = state.selected;
    const open = !!s && state.mode === 'board';
    inspector.classList.toggle('open', open);
    if (!open) { inspector.innerHTML = ''; return; }
    const memList = (memory, owner, node = { memory }) => memory.length ? `<ol class="mb-memlist">${fillOrder({ partitions: node.partitions || [], memory }).map(i => { const m = memory[i], part = partOf(node, m), keep = !!part?.permanent; return `<li data-owner="${esc(owner)}" data-index="${i}" class="${keep ? 'keep ' : ''}${s.kind === 'memory' && s.owner === owner && s.index === i ? 'sel' : ''}" style="--mh:${keep ? 38 : part ? hue(part.id) : hue(owner)}"><p>${esc(m.text)}</p><small>${part ? `${esc(part.label)} · ` : ''}${m.by ? esc(m.by) : ''}${m.from ? ` · from ${esc(m.from)}` : ''}</small>${keep ? '<span class="mb-lock" title="The project structure is never cleared; Atlas keeps it up to date">kept</span>' : '<button data-forget aria-label="Forget">×</button>'}</li>`; }).join('')}</ol>` : '<p class="mb-empty">Nothing saved here yet.</p>';
    const partList = c => (c.partitions || []).length ? `<section><h4>Partitions</h4><ul class="mb-parts">${c.partitions.map(pt => `<li style="--mh:${pt.permanent ? 38 : hue(pt.id)}"><span class="mb-pdot"></span><b>${esc(pt.label)}</b><small>${pt.permanent ? 'never cleared' : [`priority ${pt.priority}`, pt.keep_last ? `keeps last ${pt.keep_last}` : '', pt.clear_after ? `clears after ${pt.clear_after}` : ''].filter(Boolean).join(' · ')}</small><em>${c.memory.filter(m => m.in === pt.id).length}</em></li>`).join('')}</ul></section>` : '';
    const addMem = (owner, args) => `<form class="mb-add" data-add='${esc(JSON.stringify(args))}'><input placeholder="Add memory…" aria-label="Add memory to ${esc(owner)}"><button>Save</button></form>`;
    let html = '';
    if (s.kind === 'context') {
      const c = g.contexts.find(x => x.id === s.id);
      if (!c) { state.selected = null; return renderInspector(); }
      const overlaps = g.shared.filter(x => x.between.includes(c.id));
      const agentOptions = [...g.unplaced, ...g.contexts.filter(x => x.id !== c.id).flatMap(x => x.agents)].map(a => `<option>${esc(a)}</option>`).join('');
      const maxSide = Math.max(c.rect[2] * 1.5, sideOf(c.tokens) + 120);
      html = `<header class="mb-ins-head" style="--h:${hue(c.id)}"><span class="mb-swatch"></span><div><small>Context on ${esc(g.planes.find(p => p.id === c.plane)?.label || c.plane)}</small>
          <label class="mb-field"><input value="${esc(c.label)}" data-edit="${esc(c.id)}" data-key="label" aria-label="Name"></label></div></header>
        <div class="mb-stats"><span><b>${fmt(c.tokens)}</b> of ${fmt(c.capacity || c.tokens)} tokens</span><span><b>${c.memory.length}</b> memories</span><span><b>${c.agents.length}</b> agents</span></div>
        <label class="mb-field block"><span>What it's about</span><textarea rows="2" data-edit="${esc(c.id)}" data-key="about" placeholder="One line on what this context knows">${esc(c.about || '')}</textarea></label>
        <section><h4>Agents</h4><div class="mb-chips">${c.agents.map(a => `<span class="mb-chip" style="--h:${hue(a)}">${esc(a)}</span>`).join('') || '<span class="mb-empty">No agents yet.</span>'}</div>
          ${agentOptions ? `<select data-join="${esc(c.id)}"><option value="">Move an agent here…</option>${agentOptions}</select>` : ''}</section>
        <section><h4>Size <small>${c.budget ? `budget ${fmt(c.budget)} tokens` : 'no budget'}</small></h4>
          <input type="range" class="mb-range" min="${MIN_SIDE}" max="${Math.round(maxSide)}" value="${Math.round(c.budget_side || c.rect[2])}" data-trim-range="${esc(c.id)}" aria-label="Trim">
          <p class="mb-range-note" id="mb-range-note">Drag to trim: the least important memory goes first; the project structure stays.</p></section>
        ${overlaps.length ? `<section><h4>Shares memory with</h4>${overlaps.map(o => `<button class="mb-link" data-select-shared="${esc(o.key)}">${esc(o.between.find(b => b !== c.id))}${o.label ? ` — ${esc(o.label)}` : ''} <small>${o.memory.length} items</small></button>`).join('')}</section>` : ''}
        ${c.files?.length ? `<section><h4>Files</h4><p class="mb-files">${c.files.map(esc).join(', ')}</p></section>` : ''}
        ${partList(c)}
        <section><h4>Memory <small>in the order agents read it</small></h4>${memList(c.memory, c.id, c)}${addMem(c.id, { context: c.id })}</section>`;
    } else if (s.kind === 'shared') {
      const o = g.shared.find(x => x.key === s.id);
      if (!o) { state.selected = null; return renderInspector(); }
      html = `<header class="mb-ins-head shared" style="--h:${hue(o.between[0])};--h2:${hue(o.between[1])}"><span class="mb-swatch"></span><div><small>Overlap of ${esc(o.between.join(' and '))}</small>
          <label class="mb-field"><input value="${esc(o.label || '')}" placeholder="What they share" data-edit="${esc(o.key)}" data-key="label" aria-label="What they share"></label></div></header>
        <p class="mb-explain">Saved once. Agents in <b>${esc(o.between[0])}</b> and in <b>${esc(o.between[1])}</b> both read it, so neither carries a copy.</p>
        <section><h4>Shared memory</h4>${memList(o.memory, o.key)}${addMem(o.key, { context: o.between[0], shared_with: o.between[1] })}</section>`;
    } else if (s.kind === 'plane') {
      const p = g.planes.find(x => x.id === s.id);
      if (!p) { state.selected = null; return renderInspector(); }
      html = `<header class="mb-ins-head plane"><span class="mb-swatch"></span><div><small>Plane · a memory space</small>
          <label class="mb-field"><input value="${esc(p.label)}" data-edit="${esc(p.id)}" data-key="label" aria-label="Plane name"></label></div></header>
        <label class="mb-field block"><span>People with access</span><input value="${esc((p.people || []).join(', '))}" data-edit="${esc(p.id)}" data-key="people" placeholder="names, comma separated"></label>
        <p class="mb-explain">Most projects need one plane. Use more when memory lives in separate places (drives, departments) or different people should reach different parts. Drag a context onto a plane to move it there.</p>
        <section><h4>Contexts</h4>${g.contexts.filter(c => c.plane === p.id).map(c => `<button class="mb-link" data-select-ctx="${esc(c.id)}">${esc(c.label)} <small>${fmt(c.tokens)} tok</small></button>`).join('') || '<p class="mb-empty">None yet.</p>'}</section>`;
    } else if (s.kind === 'memory') {
      const m = memoryAt(s.owner, s.index);
      if (!m) { state.selected = null; return renderInspector(); }
      const isShared = s.owner.includes('+');
      const targets = [...g.contexts.map(c => c.id), ...g.shared.map(x => x.key)].filter(t => t !== s.owner);
      html = `<header class="mb-ins-head memory"><span class="mb-swatch"></span><div><small>Memory in ${isShared ? `the overlap of ${esc(s.owner.replace('+', ' and '))}` : esc(s.owner)}</small><b>${m.tokens} tokens</b></div></header>
        <blockquote class="mb-quote">${esc(m.text)}</blockquote>
        <p class="mb-explain">${m.by ? `Saved by <b>${esc(m.by)}</b>. ` : ''}${m.from ? `Sent from <b>${esc(m.from)}</b>. ` : ''}${isShared ? 'Read by the agents of both contexts.' : 'Read by the agents in this context.'}</p>
        <label class="mb-field block"><span>Move to</span><select data-move="${esc(s.owner)}" data-index="${s.index}"><option value="">Choose a context or overlap…</option>${targets.map(t => `<option value="${esc(t)}">${esc(t.replace('+', ' ∩ '))}</option>`).join('')}</select></label>
        ${(() => { const node = nodeOf(s.owner); return node && isPermanent(node, m) ? '<p class="mb-explain">Part of the project structure: kept forever, and Atlas updates it when the whiteboard changes.</p>' : '<button class="mb-danger" data-forget-sel>Forget this</button>'; })()}`;
    } else if (s.kind === 'agent') {
      const where = g.contexts.find(c => c.agents.includes(s.id));
      html = `<header class="mb-ins-head" style="--h:${hue(s.id)}"><span class="mb-swatch round"></span><div><small>Agent</small><b>${esc(s.id)}</b></div></header>
        <p class="mb-explain">${where ? `Works in <b>${esc(where.label)}</b>: it reads that memory${g.shared.some(o => o.between.includes(where.id)) ? ' and the overlaps it touches' : ''}.` : 'In no context: it starts each task without shared memory.'} Drag it onto another context to move it.</p>`;
    }
    const kept = drafts();
    inspector.innerHTML = `<button class="mb-ins-close" data-mb="deselect" aria-label="Close">×</button>${html}`;
    kept.forEach(putBack => putBack());
  }

  const FIELDS = 'input[data-edit], textarea[data-edit], .mb-add input';
  // Input: field (Element)
  // Output: string
  // Processing: What a field on the right is for, the same after it is drawn again.
  // Changed by: Claude Code
  // Date: 2026-12-24
  const fieldKey = field => field.dataset.edit ? `${field.dataset.edit} ${field.dataset.key}` : field.closest('.mb-add').dataset.add;
  // Input: none
  // Output: function[]
  // Processing: What is typed on the right and not saved, each as a step that puts it (and the caret) back once the panel is drawn again, as it is when an agent saves a memory meanwhile or a change could not be saved.
  // Changed by: Claude Code
  // Date: 2026-12-24
  function drafts() {
    return $$(FIELDS, inspector).filter(f => f.value !== f.defaultValue || f === document.activeElement).map(f => {
      const key = fieldKey(f), { value, selectionStart, selectionEnd } = f, typed = value !== f.defaultValue, focus = f === document.activeElement;
      return () => {
        const again = $$(FIELDS, inspector).find(x => fieldKey(x) === key);
        if (!again) return;
        if (typed) again.value = value;
        if (focus) { again.focus({ preventScroll: true }); again.setSelectionRange(selectionStart, selectionEnd); }
      };
    });
  }

  // Input: field (Element)
  // Output: void
  // Processing: Save a name or description that was changed. One that could not be saved, or holds an API key, stays in its box, and leaving the box again tries once more.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function saveField(field) {
    if (field.value === field.defaultValue || window.PlovaneSecretBox?.refuseKey?.(field.value, field.defaultValue)) return;
    const { edit, key } = field.dataset, value = field.value;
    wb.once(`edit ${edit} ${key} ${value}`, () => act(op('context.edit', { target: edit, [key]: value }).then(result => { const now = $$(FIELDS, inspector).find(x => fieldKey(x) === `${edit} ${key}`); if (now?.value === value) now.defaultValue = value; return result; }), 'Saved.'));
  }
  inspector.addEventListener('focusout', e => { if (e.target.matches('[data-edit]')) saveField(e.target); });

  inspector.addEventListener('change', e => {
    const t = e.target;
    if (t.dataset.edit) saveField(t);
    else if (t.dataset.join && t.value) {
      act(op('context.join', { context: t.dataset.join, agent: t.value }), `${t.value} now works in ${t.dataset.join}.`);
    } else if (t.dataset.move && t.value) {
      const source = t.dataset.move, index = +t.dataset.index, target = t.value;
      changeMemory(source, index, memoryAt(source, index), at => op('context.move', { source, index: at, target }), 'Moved.').then(() => select(null));
    } else if (t.dataset.trimRange) {
      const budget = tokensFor(+t.value), c = state.graph.contexts.find(x => x.id === t.dataset.trimRange);
      confirmTrim(c, budget).then(ok => ok ? act(op('context.trim', { context: c.id, budget: Math.max(1, budget) }), r => r.trimmed ? `Trimmed ${r.trimmed} item${r.trimmed === 1 ? '' : 's'}.` : `${c.label} can hold up to ${fmt(budget)} tokens.`) : render());
    }
  });
  inspector.addEventListener('input', e => {
    const t = e.target;
    if (!t.dataset.trimRange) return;
    const c = state.graph.contexts.find(x => x.id === t.dataset.trimRange), budget = tokensFor(+t.value);
    const set = cutSet(c, budget), cut = set.size;
    $('#mb-range-note', inspector).textContent = cut ? `${fmt(budget)} tokens: cuts ${cut} item${cut === 1 ? '' : 's'}, least important first.` : `Holds up to ${fmt(budget)} tokens.`;
    markCut(c, set);
  });
  inspector.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches('input[data-edit]')) e.target.blur(); });
  let forgetting = false;
  inspector.addEventListener('submit', e => {
    e.preventDefault();
    const form = e.target, input = $('input', form), text = input.value.trim();
    if (!text || window.PlovaneSecretBox?.refuseKey?.(text)) return;
    const args = JSON.parse(form.dataset.add);
    input.value = '';  // one that could not be saved comes back
    wb.once(`remember ${form.dataset.add}`, async () => {
      if (await act(op('context.remember', { text, ...args }), 'Saved to memory.')) return;
      const again = [...inspector.querySelectorAll('.mb-add')].find(f => f.dataset.add === JSON.stringify(args)), box = again && $('input', again);
      if (box && !box.value) { box.value = text; box.focus(); }
    });
  });
  inspector.addEventListener('click', e => {
    const li = e.target.closest('.mb-memlist li');
    // A memory is named by its place in the list, so the second press of a double click would forget the next one.
    const forgets = e.target.closest('[data-forget], [data-forget-sel]');
    if (forgets && (e.detail > 1 || forgetting)) return;
    if (forgets) { forgetting = true; setTimeout(() => { forgetting = false; }, 8000); }
    const done = result => { forgetting = false; return result; };
    if (e.target.closest('[data-forget]') && li) return forget(li.dataset.owner, +li.dataset.index, memoryAt(li.dataset.owner, +li.dataset.index)).then(done);
    if (e.target.closest('[data-forget-sel]')) { const s = state.selected; return forget(s.owner, s.index, s.item).then(done).then(() => select(null)); }
    if (li) return select({ kind: 'memory', owner: li.dataset.owner, index: +li.dataset.index });
    const sh = e.target.closest('[data-select-shared]'); if (sh) return select({ kind: 'shared', id: sh.dataset.selectShared });
    const cx = e.target.closest('[data-select-ctx]'); if (cx) return select({ kind: 'context', id: cx.dataset.selectCtx });
  });

  // -- Saving and loading -----------------------------------------------------------------------------------------

  // Input: graph (object)
  // Output: void
  // Processing: Take a new graph from the server and redraw. A selected memory stays selected where it is now, or not at all when it is gone.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function accept(graph) {
    if (!graph) return;
    const s = state.selected;
    if (s?.kind === 'memory') { const index = placeOf(graph, s.owner, s.item, s.index); state.selected = index < 0 ? null : { ...s, index }; }
    state.graph = graph;
    render();
    if (state.mode === '3d') { if (state.three.gl) { state.three.gl.update(sceneOf(graph)); renderRail(); } else draw3d(); }
  }
  // Input: promise (Promise<object>), message (string | function)
  // Output: Promise<object | null>
  // Processing: Run a change, redraw from its answer, and say what happened.
  async function act(promise, message) {
    try {
      const result = await promise;
      accept(result.graph);
      if (!result.graph) await load();
      const text = typeof message === 'function' ? message(result) : message;
      if (text) wb.toast(text);
      return result;
    } catch (err) { wb.toast(err.message, true); await load(); return null; }
  }
  // Input: quiet (boolean)
  // Output: Promise<void>
  // Processing: Read the memory from the server; redraw only when it changed (agents remember while you watch). The first one read while the page is open shows its first view.
  // Changed by: Claude Code
  // Date: 2026-12-25
  async function load(quiet = false) {
    const wait = $('#mb-wait', root);
    try {
      const result = await op('context.show', {}, quiet);
      wait.hidden = true;
      if (state.drag || (quiet && result.text === state.lastSeen)) return;
      const first = !state.graph;
      state.lastSeen = result.text;
      state.text = result.text;
      state.exists = result.exists;
      accept(result.graph);
      if (first) fit(false);
      if (state.open && !state.started) showPlanes();
      if (state.mode === 'file') showFile();
    } catch (err) {
      if (!state.graph) { wait.hidden = false; wait.textContent = 'The agent memory can’t be read right now. It shows here as soon as it can.'; }
      if (!quiet) wb.toast(err.message, true);
    }
  }
  // Input: key (string)
  // Output: Promise<void>
  // Processing: Two contexts were pulled apart while their overlap held memory: ask where it goes.
  function askApart(key) {
    const [a, b] = key.split('+'), block = state.graph.shared.find(s => s.key === key);
    const name = id => state.graph.contexts.find(c => c.id === id)?.label || id, na = name(a), nb = name(b);
    const dialog = $('#mb-dialog', root);
    return new Promise(resolve => {
      dialog.hidden = false;
      dialog.innerHTML = `<div class="mb-card" role="dialog" aria-modal="true" aria-labelledby="mb-apart-title"><h3 id="mb-apart-title">“${esc(na)}” and “${esc(nb)}” no longer overlap</h3>
        <p>They shared ${block?.memory.length || 0} memor${block?.memory.length === 1 ? 'y' : 'ies'}. Where should ${block?.memory.length === 1 ? 'it' : 'they'} go?</p>
        <div class="mb-card-actions"><button data-keep="${esc(a)}">Keep in ${esc(na)}</button><button data-keep="${esc(b)}">Keep in ${esc(nb)}</button><button data-keep="both" data-cancel class="primary">Keep in both</button><button data-keep="drop" class="quiet">Forget</button></div></div>`;
      $('[data-keep="both"]', dialog).focus();
      dialog.onclick = async e => {
        const keep = e.target.closest('[data-keep]')?.dataset.keep;
        if (!keep) return;
        dialog.hidden = true;
        await act(op('context.apart', { key, keep }), keep === 'drop' ? 'Forgotten (kept in .plovane/context-trimmed.jsonl).' : 'Settled.');
        resolve();
      };
    });
  }

  // -- File view --------------------------------------------------------------------------------------------------

  const fileBox = $('#mb-text', root), edited = () => fileBox.value !== state.base;
  // Input: text (string)
  // Output: void
  // Processing: Fill the file box, keeping the caret on its line and what is scrolled into view.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function putText(text) {
    const old = fileBox.value;
    if (old === text) return;
    const { selectionStart, selectionEnd, scrollTop } = fileBox, changes = changedLines(old.split('\n'), text.split('\n')), lines = text.split('\n');
    const moved = at => {
      const before = old.slice(0, at).split('\n'), line = before.length - 1;
      const now = line + changes.filter(c => c[1] <= line).reduce((n, c) => n + (c[3] - c[2]) - (c[1] - c[0]), 0);
      return Math.min(text.length, lines.slice(0, now).reduce((n, l) => n + l.length + 1, 0) + Math.min(before[line].length, (lines[now] || '').length));
    };
    fileBox.value = text;
    fileBox.setSelectionRange(moved(selectionStart), moved(selectionEnd));
    fileBox.scrollTop = scrollTop;
  }
  // Input: none
  // Output: void
  // Processing: Say whether the file box holds changes that are not saved, and offer to drop them.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function fileState() {
    const draft = edited(), line = $('#mb-file-state', root), says = draft ? `your changes are not saved${state.text !== state.base ? '; the file changed meanwhile, and Save keeps both' : ''}` : state.exists ? 'saved' : 'not saved yet: a starting point';
    if (line.textContent !== says) line.textContent = says;  // a change of the page at every letter would make ⌘Z take back one letter at a time
    $('[data-mb="drop-draft"]', root).hidden = !draft;
  }
  // Input: none
  // Output: void
  // Processing: Show the file as the server has it, unless the box holds changes that are not saved.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function showFile() {
    if (!edited()) { putText(state.text); state.base = fileBox.value; $('#mb-file-error', root).hidden = true; }
    fileState();
  }
  // Input: none
  // Output: void
  // Processing: Drop the changes in the file box.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function dropDraft() { state.base = fileBox.value; showFile(); fileBox.focus(); }
  const saveFile = () => wb.once('save the memory file', saveText);
  // Input: none
  // Output: Promise<void>
  // Processing: Save the edited .plc text, unless an API key was typed in it, together with what was saved somewhere else since it was shown, asking first when both changed the same lines, when the context of something new was deleted there, and when it holds comments, which the server drops. The file is read again after every answer. A mistake is shown under it with its line. What is typed while it saves stays.
  // Changed by: Claude Code
  // Date: 2026-12-25
  async function saveText() {
    if (window.PlovaneSecretBox?.refuseKey?.(fileBox.value, state.base)) return;
    const problem = $('#mb-file-error', root), agreed = new Set();
    const listed = lines => { const all = lines.map(l => l.trim()).join(' · '); return all.length > 300 ? `${all.slice(0, 300)}…` : all; };
    try {
      let now, both, ask;
      do {
        now = await op('context.show');
        both = mergeTexts(state.base, fileBox.value, now.text);
        state.text = now.text;
        const notes = ownComments(both.text, now.text);
        ask = [
          { about: notes, title: 'Comments are not kept', text: 'The .plc file keeps no comments. Saving removes: ', ok: 'Save without them' },
          { about: both.strays, title: 'Their place was deleted somewhere else', text: 'The context, shared block or plane these were in is gone. Saving puts them in another one: ', ok: 'Save them there' },
          { about: both.clashes, title: 'The same lines were changed somewhere else', text: 'Saving puts yours in place of: ', ok: 'Save mine' },
        ].find(q => q.about.length && !agreed.has(q.title + q.about.join('\n')));
        if (ask && !(await wb.askConfirm(ask.title, ask.text + listed(ask.about), { ok: ask.ok, cancel: 'Keep editing' }))) return fileState();
        if (ask) agreed.add(ask.title + ask.about.join('\n'));
      } while (ask);
      const other = now.text !== state.base;
      putText(both.text);  // before saving, so a line named in a mistake is that line of the box
      state.base = now.text;
      const sent = fileBox.value, result = await op('context.save', { text: sent });
      const later = fileBox.value === sent ? result.text : mergeTexts(sent, fileBox.value, result.text).text;
      state.text = state.lastSeen = result.text;
      state.exists = true;
      accept(result.graph);
      putText(result.text);
      state.base = fileBox.value;
      putText(later);
      problem.hidden = true;
      wb.toast(`Saved .plovane/context.plc${other ? ', with what was changed somewhere else meanwhile' : ''}`);
    } catch (err) { problem.hidden = false; problem.textContent = err.message; }
    fileState();
  }
  fileBox.addEventListener('input', fileState);
  window.addEventListener('beforeunload', e => { if (edited()) { e.preventDefault(); e.returnValue = ''; } });
  $('#mb-text', root).addEventListener('keydown', e => { if ((e.metaKey || e.ctrlKey) && e.key === 's') { e.preventDefault(); saveFile(); } e.stopPropagation(); });

  // -- 3D view ----------------------------------------------------------------------------------------------------

  const canvas = $('#mb-3d', root), ctx2 = canvas.getContext('2d');
  // Input: none
  // Output: void
  // Processing: Draw the memory in 3D: planes stacked like drives, contexts as blocks as tall as their memory, overlaps glowing where blocks meet, agents floating above their context, sends as arcs with items flowing along them.
  function draw3d() {
    const g = state.graph, T = state.three;
    if (!g || state.mode !== '3d') return;
    const dpr = window.devicePixelRatio || 1, box = stage.getBoundingClientRect();
    if (canvas.width !== Math.round(box.width * dpr) || canvas.height !== Math.round(box.height * dpr)) { canvas.width = Math.round(box.width * dpr); canvas.height = Math.round(box.height * dpr); }
    const W = box.width, H = box.height, c = ctx2;
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, W, H);
    const dark = document.body.dataset.theme === 'dark';
    const cy = Math.cos(T.yaw), sy = Math.sin(T.yaw), cp = Math.cos(T.pitch), sp = Math.sin(T.pitch);
    const project = ([x, y, z]) => {
      const rx = x * cy - z * sy, rz = x * sy + z * cy;
      const ry = y * cp - rz * sp, rz2 = y * sp + rz * cp;
      const depth = rz2 + T.dist, k = 1100 / Math.max(80, depth);
      return [W / 2 + rx * k, H / 2 - ry * k, depth];
    };
    const LEVEL = 300, planes = g.planes, n = planes.length;
    const centre = {};
    planes.forEach(p => {
      const cs = g.contexts.filter(x => x.plane === p.id);
      const minX = Math.min(0, ...cs.map(x => x.rect[0])), maxX = Math.max(360, ...cs.map(x => x.rect[0] + x.rect[2]));
      const minY = Math.min(0, ...cs.map(x => x.rect[1])), maxY = Math.max(280, ...cs.map(x => x.rect[1] + x.rect[3]));
      centre[p.id] = [(minX + maxX) / 2, (minY + maxY) / 2, maxX - minX + 80, maxY - minY + 80];
    });
    const levelOf = id => (planes.findIndex(p => p.id === id) - (n - 1) / 2) * -LEVEL;
    const toWorld3 = (planeId, x, z, y = 0) => [x - centre[planeId][0], levelOf(planeId) + y, z - centre[planeId][1]];
    const faces = [];
    const quad = (pts, fill, stroke, kind) => { const pr = pts.map(project); faces.push({ pr, depth: pr.reduce((a, p) => a + p[2], 0) / pr.length, fill, stroke, kind }); };
    planes.forEach(p => {
      const [, , w, h] = centre[p.id], y = levelOf(p.id);
      quad([[-w / 2, y, -h / 2], [w / 2, y, -h / 2], [w / 2, y, h / 2], [-w / 2, y, h / 2]], dark ? 'rgba(120,130,170,.10)' : 'rgba(110,120,160,.08)', dark ? 'rgba(170,180,220,.35)' : 'rgba(90,100,140,.35)', 'plane');
    });
    g.contexts.forEach(cx => {
      const [x, z, s] = cx.rect, height = 14 + Math.sqrt(cx.tokens) * 3.2, hu = hue(cx.id);
      const at = (dx, dz, dy) => toWorld3(cx.plane, x + dx, z + dz, dy);
      const top = [at(0, 0, height), at(s, 0, height), at(s, s, height), at(0, s, height)], bottom = [at(0, 0, 1), at(s, 0, 1), at(s, s, 1), at(0, s, 1)];
      const side = (i, j, shade) => quad([bottom[i], bottom[j], top[j], top[i]], `hsla(${hu},62%,${dark ? 46 - shade : 62 - shade}%,.55)`, `hsla(${hu},60%,40%,.7)`, 'side');
      side(0, 1, 8); side(1, 2, 14); side(2, 3, 8); side(3, 0, 14);
      quad(top, `hsla(${hu},70%,${dark ? 52 : 70}%,.62)`, `hsla(${hu},60%,36%,.9)`, 'top');
    });
    g.shared.forEach(o => {
      if (!o.rect) return;
      const a = g.contexts.find(x => x.id === o.between[0]), b = g.contexts.find(x => x.id === o.between[1]);
      const h = Math.min(14 + Math.sqrt(a.tokens) * 3.2, 14 + Math.sqrt(b.tokens) * 3.2) + 6;
      const [x, z, w, d] = o.rect, at = (dx, dz, dy) => toWorld3(a.plane, x + dx, z + dz, dy);
      quad([at(0, 0, h), at(w, 0, h), at(w, d, h), at(0, d, h)], 'rgba(255,214,90,.55)', 'rgba(230,160,20,.95)', 'shared');
    });
    faces.sort((p, q) => q.depth - p.depth);
    for (const f of faces) {
      c.beginPath();
      f.pr.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)));
      c.closePath();
      c.fillStyle = f.fill; c.fill();
      c.strokeStyle = f.stroke; c.lineWidth = f.kind === 'shared' ? 1.6 : 1; c.stroke();
    }
    // Labels, agents and sends on top.
    c.textAlign = 'center';
    planes.forEach(p => {
      const [, , w, h] = centre[p.id], [x, y] = project([-w / 2 + 10, levelOf(p.id), -h / 2 + 10]);
      c.font = '600 13px Inter, system-ui, sans-serif'; c.fillStyle = dark ? '#cfd3e6' : '#3b4060'; c.textAlign = 'left';
      c.fillText(p.label, x, y - 6);
    });
    c.textAlign = 'center';
    g.contexts.forEach(cx => {
      const [x, z, s] = cx.rect, height = 14 + Math.sqrt(cx.tokens) * 3.2;
      const [lx, ly] = project(toWorld3(cx.plane, x + s / 2, z + s / 2, height + 18));
      c.font = '600 12px Inter, system-ui, sans-serif'; c.fillStyle = dark ? '#f1f2f8' : '#1d2033';
      c.fillText(`${cx.label} · ${fmt(cx.tokens)}`, lx, ly);
      cx.agents.forEach((a, i) => {
        const bob = Math.sin(T.t * 2 + i) * 6;
        const [ax, ay, ad] = project(toWorld3(cx.plane, x + s * (0.3 + 0.4 * (i % 2)), z + s * (0.3 + 0.2 * Math.floor(i / 2)), height + 46 + bob));
        const r = Math.max(5, 9000 / ad);
        const grad = c.createRadialGradient(ax - r / 3, ay - r / 3, 1, ax, ay, r);
        grad.addColorStop(0, `hsl(${hue(a)},85%,80%)`); grad.addColorStop(1, `hsl(${hue(a)},70%,48%)`);
        c.beginPath(); c.arc(ax, ay, r, 0, Math.PI * 2); c.fillStyle = grad; c.fill();
        c.font = '600 10px Inter, system-ui, sans-serif'; c.fillStyle = dark ? '#e6e8f2' : '#2a2d40'; c.fillText(a, ax, ay - r - 4);
      });
    });
    g.sends.forEach((sd, k) => {
      const a = g.contexts.find(x => x.id === sd.from), b = g.contexts.find(x => x.id === sd.to);
      if (!a || !b) return;
      const ha = 14 + Math.sqrt(a.tokens) * 3.2, hb = 14 + Math.sqrt(b.tokens) * 3.2;
      const p0 = toWorld3(a.plane, a.rect[0] + a.rect[2] / 2, a.rect[1] + a.rect[3] / 2, ha), p2 = toWorld3(b.plane, b.rect[0] + b.rect[2] / 2, b.rect[1] + b.rect[3] / 2, hb);
      const p1 = [(p0[0] + p2[0]) / 2, Math.max(p0[1], p2[1]) + 160, (p0[2] + p2[2]) / 2];
      const at = t => [0, 1, 2].map(i => (1 - t) * (1 - t) * p0[i] + 2 * (1 - t) * t * p1[i] + t * t * p2[i]);
      c.beginPath();
      for (let i = 0; i <= 32; i++) { const [x, y] = project(at(i / 32)); i ? c.lineTo(x, y) : c.moveTo(x, y); }
      c.strokeStyle = dark ? 'rgba(150,170,255,.7)' : 'rgba(80,90,220,.6)'; c.lineWidth = 1.6; c.setLineDash([6, 6]); c.stroke(); c.setLineDash([]);
      for (let j = 0; j < 3; j++) {
        const t = ((T.t * 0.35 + j / 3 + k * 0.17) % 1);
        const [x, y] = project(at(t));
        c.beginPath(); c.arc(x, y, 4, 0, Math.PI * 2); c.fillStyle = dark ? '#b9c4ff' : '#4d5be0'; c.fill();
      }
    });
    c.textAlign = 'left'; c.font = '12px Inter, system-ui, sans-serif'; c.fillStyle = dark ? 'rgba(220,224,240,.7)' : 'rgba(40,44,70,.6)';
    c.fillText('Drag to turn · scroll to zoom · double-click to reset · blocks are as tall as their memory · gold is shared memory', 18, H - 18);
  }
  // Input: now (number)
  // Output: void
  // Processing: The 3D loop: a slow turn while idle, and the items flowing along sends.
  function loop3d(now) {
    const T = state.three;
    if (state.mode !== '3d' || !state.open) { T.raf = 0; return; }
    const dt = Math.min(0.05, (now - (T.last || now)) / 1000);
    T.last = now; T.t += dt;
    if (T.spin && !T.drag && !reduced()) T.yaw += dt * 0.12;
    draw3d();
    T.raf = requestAnimationFrame(loop3d);
  }
  canvas.addEventListener('pointerdown', e => { const T = state.three; canvas.setPointerCapture(e.pointerId); T.drag = { x: e.clientX, y: e.clientY, yaw: T.yaw, pitch: T.pitch }; T.spin = false; });
  canvas.addEventListener('pointercancel', dropDrag);
  canvas.addEventListener('pointermove', e => { const T = state.three; if (T.drag && !(e.buttons & 1)) dropDrag(); if (!T.drag) return; T.yaw = T.drag.yaw + (e.clientX - T.drag.x) * 0.008; T.pitch = clamp(T.drag.pitch + (e.clientY - T.drag.y) * 0.006, 0.08, 1.45); });
  canvas.addEventListener('pointerup', () => { state.three.drag = null; });
  canvas.addEventListener('wheel', e => { e.preventDefault(); state.three.dist = clamp(state.three.dist * Math.exp(e.deltaY * 0.0015), 500, 5000); }, { passive: false });
  canvas.addEventListener('dblclick', () => Object.assign(state.three, { yaw: -0.65, pitch: 0.62, dist: 1500, spin: true }));

  // -- Modes, opening and closing ---------------------------------------------------------------------------------

  const tellDraft = () => { if (edited()) wb.toast('Your changes to the .plc file are not saved yet. Find them again under ⋯, Edit the .plc file.'); };
  // Input: mode (string)
  // Output: void
  // Processing: Switch between the board, 3D and the .plc file. Changes to the file that are not saved stay in its box.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function setMode(mode) {
    if (state.mode === 'file' && mode !== 'file') tellDraft();
    state.mode = mode;
    $('.mb-back', root).hidden = mode === '3d';
    $('.mb-back', root).textContent = (state.graph?.planes.length || 0) > 1 ? '‹ All planes' : '‹ 3D view';
    const plane = state.graph?.planes.find(p => p.id === state.plane);
    const several = (state.graph?.planes.length || 0) > 1;
    $('#mb-heading', root).textContent = mode === 'board' && plane ? plane.label : mode === 'board' && several ? 'All layers' : mode === 'file' ? 'The .plc file' : 'Agent memory';
    svg.style.display = mode === 'board' ? '' : 'none';
    canvas.hidden = mode !== '3d';
    $('#mb-file', root).hidden = mode !== 'file';
    $('#mb-hint', root).hidden = mode !== 'board';
    $('.mb-zoom', root).style.visibility = mode === 'board' ? '' : 'hidden';
    root.classList.toggle('mode-3d', mode === '3d');
    renderInspector();
    if (mode === 'file') showFile();
    $('#mb-gl', root).hidden = mode !== '3d' || !state.three.gl;
    renderRail();
    if (mode === '3d') {
      canvas.hidden = true;
      startGl().then(ok => {
        if (state.mode !== '3d') return;
        $('#mb-gl', root).hidden = !ok;
        $('#mb-rail', root).hidden = !ok;
        if (!ok) { canvas.hidden = false; if (!state.three.raf) { state.three.last = 0; state.three.raf = requestAnimationFrame(loop3d); } }
      });
    }
  }
  $('#mb-rail', root).addEventListener('click', e => {
    const b = e.target.closest('[data-fly]');
    if (!b) return;
    if (state.mode === 'board') return b.dataset.fly === 'all' ? showLayersFlat() : showPlane(state.graph.planes[+b.dataset.fly].id);
    if (!state.three.gl) return;
    $$('#mb-rail button', root).forEach(x => x.classList.toggle('on', x === b));
    if (b.dataset.fly === 'all') return state.three.gl.overview();
    state.three.gl.flyTo(+b.dataset.fly);
    const id = state.graph.planes[+b.dataset.fly]?.id;
    setTimeout(() => { if (state.mode === '3d' && id) showPlane(id); }, reduced() ? 0 : 1000);
  });
  // Input: none
  // Output: Promise<void>
  // Processing: Open the config whiteboard and keep it up to date while it is open. It takes the keyboard, and close gives it back to where it was (the menu's button when it was opened from a menu). When it can't be read, the last one read is shown, or the page says so until it can.
  // Changed by: Claude Code
  // Date: 2026-12-25
  async function open() {
    if (state.open) return;
    const at = document.activeElement;
    state.from = at?.closest('.menu-pop') ? $('.menu-trigger', at.closest('.menu-wrap')) : at;
    state.open = true;
    state.started = false;
    root.hidden = false;
    root.tabIndex = -1;
    root.focus({ preventScroll: true });
    document.body.classList.add('memory-open');
    requestAnimationFrame(() => root.classList.add('shown'));
    svg.classList.add('fresh');  // memory ripples in each time the board opens
    setTimeout(() => svg.classList.remove('fresh'), 1400);
    await load();
    if (!state.open) return;
    if (!state.started) showPlanes();
    clearInterval(state.polling);
    state.polling = setInterval(() => { if (!document.hidden && !state.drag) load(true); }, 3000);
  }
  // Input: none
  // Output: void
  // Processing: Close it, stop the updates and give the keyboard back, unless it is somewhere else by now.
  // Changed by: Claude Code
  // Date: 2026-12-25
  function close() {
    if (state.mode === 'file') tellDraft();
    state.open = false;
    clearInterval(state.polling);
    root.classList.remove('shown');
    document.body.classList.remove('memory-open');
    const at = document.activeElement;
    if ((!at || at === document.body || root.contains(at)) && state.from?.isConnected && state.from !== document.body) state.from.focus({ preventScroll: true });
    state.from = null;
    setTimeout(() => { if (!state.open) root.hidden = true; }, reduced() ? 0 : 180);
  }

  // Input: none
  // Output: void
  // Processing: One step back, for Escape and the browser's Back: a question gets its safe answer, else the ⋯ menu closes, else what is selected is let go of, else the page closes.
  // Changed by: Claude Code
  // Date: 2026-12-24
  function back() {
    const dialog = $('#mb-dialog', root), menu = $('#mb-more-menu', root);
    if (!dialog.hidden) return $('[data-cancel]', dialog)?.click();
    if (!menu.hidden) { menu.hidden = true; return $('.mb-more', root).setAttribute('aria-expanded', 'false'); }
    if (state.selected) return select(null);
    close();
  }

  root.addEventListener('click', async e => {
    const mode = e.target.closest('[data-mode]')?.dataset.mode;
    if (mode) { $('#mb-more-menu', root).hidden = true; state.started = true; if (mode === 'file') $('.mb-back', root).hidden = false; return setMode(mode); }
    const action = e.target.closest('[data-mb]')?.dataset.mb;
    const box = stage.getBoundingClientRect();
    if (action !== 'more') $('#mb-more-menu', root).hidden = true;
    if (action === 'close') close();
    else if (action === 'planes') showPlanes(true);
    else if (action === 'more') { const m = $('#mb-more-menu', root); m.hidden = !m.hidden; e.target.setAttribute('aria-expanded', String(!m.hidden)); }
    else if (action === 'zoom-in') zoomAt(1.25, box.width / 2, box.height / 2);
    else if (action === 'zoom-out') zoomAt(0.8, box.width / 2, box.height / 2);
    else if (action === 'fit') fit();
    else if (action === 'deselect') select(null);
    else if (action === 'save-file') saveFile();
    else if (action === 'drop-draft') dropDraft();
    else if (action === 'add-context') wb.once('add a context', async () => {
      if (!state.graph) await load();
      if (!state.graph) return;
      const g = state.graph, names = new Set(g.contexts.map(c => c.id));
      let n = g.contexts.length + 1; while (names.has(`context-${n}`)) n++;
      const plane = state.selected?.kind === 'plane' ? state.selected.id : g.contexts.find(c => c.id === state.selected?.id)?.plane || g.planes[0]?.id;
      const result = await act(op('context.add', { name: `context-${n}`, plane, label: `Context ${n}` }), 'New context: name it on the right, then drag it where it belongs.');
      if (result) { select({ kind: 'context', id: `context-${n}` }); setTimeout(() => $('.mb-field input', inspector)?.select(), 50); }
    });
    else if (action === 'add-plane') wb.once('add a plane', async () => {
      if (!state.graph) await load();
      if (!state.graph) return;
      const names = new Set(state.graph.planes.map(p => p.id));
      let n = state.graph.planes.length + 1; while (names.has(`plane-${n}`)) n++;
      const result = await act(op('context.plane', { name: `plane-${n}`, label: `Plane ${n}` }), 'New plane: a separate memory space. Drag contexts onto it.');
      if (result) { select({ kind: 'plane', id: `plane-${n}` }); fit(); }
    });
  });

  // Most memory work is done by asking Atlas, and the map updates as it works. The question stays in this box until
  // Atlas has answered it, and the main prompt, hidden under this page, keeps what was typed there.
  $('#mb-ask', root).addEventListener('submit', e => {
    e.preventDefault();
    const input = $('input', e.target), text = input.value.trim();
    if (!text || window.PlovaneSecretBox?.refuseKey?.(text)) return;
    if (!wb.planning) wb.toast('Atlas is on it: the memory updates here as it works.');
    wb.plan(`About the agents' memory (.plovane/context.plc): ${text}`, '').then(done => { if (done && input.value.trim() === text) input.value = ''; });
  });

  document.addEventListener('keydown', e => {
    if (!state.open || document.querySelector('dialog[open]')) return;  // a question on top has the keys, Escape too
    const typing = e.target.closest?.('input,textarea,select,[contenteditable="true"]');
    if (e.key === 'Escape') {
      e.stopImmediatePropagation();
      if (typing && $('#mb-dialog', root).hidden && $('#mb-more-menu', root).hidden) return e.target.blur();
      return back();
    }
    if (typing) return;
    const box = stage.getBoundingClientRect();
    if (e.key === '0') fit();
    else if ((e.key === '[' || e.key === ']') && state.mode === 'board') stepLayer(e.key === ']' ? 1 : -1);
    else if (e.key === '+' || e.key === '=') zoomAt(1.25, box.width / 2, box.height / 2);
    else if (e.key === '-') zoomAt(0.8, box.width / 2, box.height / 2);
    else if ((e.key === 'Delete' || e.key === 'Backspace') && state.selected?.kind === 'memory') {
      const s = state.selected;
      if (!forgetting && !e.repeat) { forgetting = true; forget(s.owner, s.index, s.item).then(() => { forgetting = false; select(null); }); }
    } else return;
    e.preventDefault();
    e.stopImmediatePropagation();
  }, true);
  window.addEventListener('resize', () => { if (state.open && state.mode === '3d') draw3d(); });

  // Opened from the toolbar button, the Window menu, or /memory typed in the prompt.
  document.addEventListener('click', e => {
    if (e.target.closest('[data-action="memory-board"]')) { e.preventDefault(); e.stopPropagation(); open(); $$('.menu-wrap').forEach(x => x.classList.remove('open')); }
  }, true);
  window.PlovaneMemory = { open, close, back, load, get graph() { return state.graph; } };
})();
