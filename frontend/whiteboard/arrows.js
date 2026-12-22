/*
Input: The project's arrows (block id -> block id), each block's drawn parent, and which cards are on screen
Output: One arrow per pair of visible cards, with how many arrows it stands for and a short label
Processing: Each arrow end climbs up its parents until it reaches a card that is drawn at this level, so an
  arrow into a file deep inside a folder ends at the folder's card. Arrows that then start and end on the same
  card are dropped; arrows between the same two cards (same direction) become one, counted ("3 imports").
  placeLabels then puts each label on its own arrow (middle of its longest straight run first, then along it),
  busiest arrows first, never on top of another label; a label with no free spot is marked hidden (shown on hover).
  Pure functions: whiteboard.js and sections.js call them, and node tests load them through module.exports.
Changed by: Claude Code
Date: 2026-12-21
*/
(function (root) {
  'use strict';

  // Plural words for a merged arrow's label, by arrow type.
  const NOUNS = { import: 'imports', calls: 'calls', api: 'API calls', database: 'database calls' };

  /**
   * Input: id (string), parentOf (id -> parent id or null), isVisible (id -> boolean)
   * Output: string or null
   * Processing: The id itself if it is drawn, else its nearest drawn ancestor; null when none is (or the chain loops).
   */
  function liftTo(id, parentOf, isVisible) {
    let cur = id, guard = 0;
    while (cur != null && guard++ < 50) {
      if (isVisible(cur)) return cur;
      cur = parentOf(cur);
    }
    return null;
  }

  /**
   * Input: arrows (object[] with source/target or from/to), parentOf (id -> parent id), visible (Set of ids or id -> boolean)
   * Output: {s, t, count, first, arrows, endpoints}[] in the order first seen
   * Processing: Lift both ends to visible cards, drop self-loops and ends with no visible card,
   *   merge arrows with the same lifted source and target (direction kept: s->t and t->s stay apart).
   */
  function merge(arrows, parentOf, visible) {
    const isVisible = typeof visible === 'function' ? visible : id => visible.has(id);
    const groups = new Map();
    for (const a of arrows || []) {
      const s = liftTo(a.source ?? a.from ?? a.source_node_id, parentOf, isVisible);
      const t = liftTo(a.target ?? a.to ?? a.target_node_id, parentOf, isVisible);
      if (!s || !t || s === t) continue;
      const key = `${s}\u0000${t}`;
      if (!groups.has(key)) groups.set(key, { s, t, count: 0, first: a, arrows: [], endpoints: [] });
      const g = groups.get(key);
      g.count += 1;
      g.arrows.push(a);
      if (a.endpoint && !g.endpoints.includes(a.endpoint)) g.endpoints.push(a.endpoint);
    }
    return [...groups.values()];
  }

  /**
   * Input: g (one merged arrow from merge)
   * Output: string (may be empty)
   * Processing: Several API routes -> "N API routes"; one route -> that route; several arrows -> "N imports" etc.;
   *   a single arrow keeps its own label (or "API" for an API arrow), otherwise no label.
   */
  function label(g) {
    const a = g.first || {}, n = g.endpoints.length;
    if (n > 1) return `${n} API routes`;
    if (n === 1) return String(g.endpoints[0]).replace(/^[^:]*:/, '');
    if (g.count > 1) {
      const type = a.type || 'calls';
      const noun = NOUNS[type] || (type.endsWith('s') ? type : `${type}s`);
      return `${g.count} ${noun}`;
    }
    return a.label || a.style?.label || (a.type === 'api' ? 'API' : '');
  }

  /**
   * Input: items ({pts: number[][], text: string, rank: number}[]), obstacles ({x,y,w,h}[]: cards), font (number),
   *   opts ({overCards: boolean, inset: number, keepClear: {x,y,w,h}[]: boxes never covered, such as card titles})
   * Output: {spots: {x, y, w, h, shown}[] (same order as items; x,y the label's centre), taken: {x,y,w,h}[]}
   * Processing: Highest rank first (the arrow standing for most arrows). Candidate spots run along the arrow's own
   *   straight runs, longest run first, centred on the line at 1/2, 1/3, 2/3, 1/6, 5/6 of the run, then just beside it.
   *   The first spot covering no placed label and no card wins (cards count a little smaller, by inset, so a label may
   *   touch a card's edge); with overCards a second pass allows covering a card, but never a keepClear box. No spot: shown is false and the
   *   label sits at the middle of its longest run, for when it is shown on hover.
   */
  function placeLabels(items, obstacles, font, opts = {}) {
    const inset = opts.inset ?? font * 0.4;
    const cards = (obstacles || []).map(r => ({ x: r.x + inset, y: r.y + inset, w: r.w - 2 * inset, h: r.h - 2 * inset })).filter(r => r.w > 0 && r.h > 0);
    const hits = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
    const clear = opts.keepClear || [];
    const taken = [], spots = new Array(items.length);
    const order = items.map((it, i) => i).sort((a, b) => (items[b].rank || 0) - (items[a].rank || 0) || a - b);
    for (const i of order) {
      const { pts = [], text = '' } = items[i];
      const w = String(text).length * font * 0.6 + font * 0.9, h = font * 1.4;
      const runs = [];
      for (let k = 1; k < pts.length; k++) {
        const a = pts[k - 1], b = pts[k];
        runs.push({ a, b, len: Math.hypot(b[0] - a[0], b[1] - a[1]), level: Math.abs(a[1] - b[1]) < 0.5 });
      }
      runs.sort((p, q) => q.len - p.len);
      const cands = [];
      for (const r of runs) for (const f of [0.5, 1 / 3, 2 / 3, 1 / 6, 5 / 6]) {
        const x = r.a[0] + (r.b[0] - r.a[0]) * f, y = r.a[1] + (r.b[1] - r.a[1]) * f;
        cands.push([x, y]);
        if (r.level) cands.push([x, y - h * 0.75], [x, y + h * 0.75]);
        else cands.push([x + w / 2 + font * 0.3, y], [x - w / 2 - font * 0.3, y]);
      }
      const box = ([x, y]) => ({ x: x - w / 2, y: y - h / 2, w, h });
      const pick = overCards => cands.find(c => { const bx = box(c); return !taken.some(t => hits(bx, t)) && !clear.some(t => hits(bx, t)) && (overCards || !cards.some(o => hits(bx, o))) });
      const spot = pick(false) || (opts.overCards ? pick(true) : null);
      if (spot) { taken.push(box(spot)); spots[i] = { x: spot[0], y: spot[1], w, h, shown: true }; }
      else { const r = runs[0], m = r ? [(r.a[0] + r.b[0]) / 2, (r.a[1] + r.b[1]) / 2] : [0, 0]; spots[i] = { x: m[0], y: m[1], w, h, shown: false }; }
    }
    return { spots, taken };
  }

  const api = { liftTo, merge, label, placeLabels };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneArrows = api;
})(typeof window !== 'undefined' ? window : globalThis);
