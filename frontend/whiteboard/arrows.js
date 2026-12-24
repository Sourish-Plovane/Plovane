/*
Input: The project's arrows (block id -> block id), each block's drawn parent, and which cards are on screen
Output: One arrow per pair of visible cards, with how many arrows it stands for and a short label
Processing: Each arrow end climbs up its parents until it reaches a card that is drawn at this level, so an
  arrow into a file deep inside a folder ends at the folder's card. Arrows that then start and end on the same
  card are dropped; arrows between the same two cards (same direction) become one, counted ("3 imports").
  pairUp makes an A->B and B->A pair one line with a head at each end and one combined label ("14 imports · 8 back"); assignLanes spreads routes
  sharing a corridor into side-by-side lanes; placeLabels then centres each label on its own arrow (middle of its
  longest straight run first, then along it), busiest arrows first, never on top of another label or a card's border
  (in a gap too narrow for it, inside the card the arrow starts from, on its line carried on) and, where it can, over
  no other arrow's line; a label with no such spot is marked hidden (shown on hover). refitLabels re-checks the
  placed labels against titles and chips as drawn at the current zoom (lod.js), moving or hiding any now on one.
  Pure functions: whiteboard.js and sections.js call them, and node tests load them through module.exports.
Changed by: Claude
Date: 2026-12-22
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
   * Input: edges ({s, t, label, count, ids, detail, ...}[]: one per direction, as merge gives them),
   *   prefer ((a, b) => number, optional: below 0 when a should lead a pair; default the busier one)
   * Output: the same edges with each A->B / B->A pair made one: {...leader, both: true, back: other, label: "14 imports · 8 back" (pairLabel),
   *   count: sum, ids and detail joined}; edges with no reverse are returned as they are, in their first-seen order
   * Processing: Two arrows between the same two cards in opposite directions would be routed along the same gaps and
   *   drawn on top of each other; one line with a head at both ends and both labels reads better.
   */
  /**
   * Input: lead, back (strings: the two directions' labels, the leader's first)
   * Output: string
   * Processing: One label for a two-way line: "14 imports · 8 back" when both count the same thing, "15 imports · 3 calls
   *   back" when they differ, the other label alone when one side has none. Always one line: never two stacked labels.
   */
  function pairLabel(lead, back) {
    lead = String(lead || ''); back = String(back || '');
    if (!lead || !back) return lead || back;
    const a = /^(\d+) (.+)$/.exec(lead), b = /^(\d+) (.+)$/.exec(back);
    if (a && b && a[2] === b[2]) return `${lead} · ${b[1]} back`;
    return `${lead} · ${back}${b ? ' back' : ''}`;
  }

  function pairUp(edges, prefer) {
    const cmp = prefer || ((a, b) => (b.count || 1) - (a.count || 1));
    const byKey = new Map(), out = [];
    for (const e of edges || []) {
      const key = e.s < e.t ? `${e.s}\u0000${e.t}` : `${e.t}\u0000${e.s}`;
      const other = byKey.get(key);
      if (other && other.s === e.t && other.t === e.s && !other.both) {
        const [lead, back] = cmp(other, e) <= 0 ? [other, e] : [e, other];
        const both = { ...lead, both: true, back, count: (lead.count || 1) + (back.count || 1),
          label: pairLabel(lead.label, back.label),
          ids: [...(lead.ids || []), ...(back.ids || [])], detail: [...new Set([...(lead.detail || []), ...(back.detail || [])])] };
        out[out.indexOf(other)] = both;
        byKey.set(key, both);
      } else if (!other) { byKey.set(key, e); out.push(e); }
      else out.push(e);
    }
    return out;
  }

  /**
   * Input: routes ({pts: number[][]}[]: orthogonal polylines, changed in place), lane (number: the gap between two lanes),
   *   opts ({maxSpread: number: the widest a bundle may get, so its outer lanes keep off the cards; tol: number})
   * Output: the same routes
   * Processing: Straight runs of different routes that lie on the same line (within tol) and overlap along it share a
   *   corridor; each such bundle is spread into side-by-side lanes `lane` apart (narrower if the bundle would pass
   *   maxSpread), centred on the old line. Lanes are ordered by where each route comes from and goes to on either
   *   side of the run (a route turning up takes the upper lane), so bundles rarely cross themselves. Moving a run moves
   *   its two end points, so a route stays orthogonal and its end on a card slides along that card's side.
   */
  function assignLanes(routes, lane, opts = {}) {
    const tol = opts.tol ?? 0.5, maxSpread = opts.maxSpread ?? Infinity;
    const segs = [];
    routes.forEach((r, n) => {
      const p = r.pts || [];
      for (let i = 1; i < p.length; i++) {
        const a = p[i - 1], b = p[i];
        // Ends snapped to a grid can be a hair off straight (0.04): such a run still counts, and moving it straightens it.
        const dx = Math.abs(a[0] - b[0]), dy = Math.abs(a[1] - b[1]), vertical = dx <= 0.5 && dy > dx, level = dy <= 0.5 && dx > dy;
        if (!vertical && !level) continue; // a point or a diagonal: nothing to lay out
        const ax = vertical ? 1 : 0, c = vertical ? a[0] : a[1];
        // Where the route goes beyond each end of the run, across it: lower means up (or left).
        const side = [p[i - 2], p[i + 1]].filter(Boolean).map(q => q[1 - ax]);
        segs.push({ n, i, vertical, c, lo: Math.min(a[ax], b[ax]), hi: Math.max(a[ax], b[ax]), key: side.length ? side.reduce((x, y) => x + y, 0) / side.length : c });
      }
    });
    const lines = [];
    for (const s of segs.sort((a, b) => a.vertical - b.vertical || a.c - b.c)) {
      const L = lines[lines.length - 1];
      if (L && L.vertical === s.vertical && Math.abs(L.c - s.c) <= tol) L.segs.push(s);
      else lines.push({ vertical: s.vertical, c: s.c, segs: [s] });
    }
    const moves = [];
    for (const L of lines) {
      // Bundles: runs of different routes chained by overlap along the line.
      const sorted = L.segs.sort((a, b) => a.lo - b.lo);
      const bundles = [];
      let cur = null;
      for (const s of sorted) {
        if (cur && s.lo < cur.hi - 1e-6) { cur.segs.push(s); cur.hi = Math.max(cur.hi, s.hi); }
        else { cur = { segs: [s], hi: s.hi }; bundles.push(cur); }
      }
      for (const B of bundles) {
        const members = [...new Set(B.segs.map(s => s.n))];
        if (members.length < 2) continue;
        const keyOf = n => { const own = B.segs.filter(s => s.n === n); return own.reduce((x, s) => x + s.key, 0) / own.length; };
        members.sort((a, b) => keyOf(a) - keyOf(b) || a - b);
        const k = members.length, gap = Math.min(lane, maxSpread / (k - 1));
        const base = B.segs.reduce((x, s) => x + s.c, 0) / B.segs.length; // near-equal lines (within tol) count as one
        members.forEach((n, idx) => {
          const off = (idx - (k - 1) / 2) * gap;
          for (const s of B.segs) if (s.n === n) moves.push({ s, at: base + off });
        });
      }
    }
    // Every shift is worked out from the original lines first, then applied, so one move never changes another's bundle.
    for (const { s, at } of moves) {
      const p = routes[s.n].pts, ax = s.vertical ? 0 : 1;
      p[s.i - 1][ax] = at; p[s.i][ax] = at;
    }
    return routes;
  }

  /**
   * Input: pt (number[2]), pts (number[][]: a polyline)
   * Output: number
   * Processing: The shortest distance from the point to the polyline.
   */
  function distToPath(pt, pts) {
    let best = Infinity;
    for (let k = 1; k < pts.length; k++) {
      const [ax, ay] = pts[k - 1], [bx, by] = pts[k], dx = bx - ax, dy = by - ay, L = dx * dx + dy * dy;
      const t = L ? Math.max(0, Math.min(1, ((pt[0] - ax) * dx + (pt[1] - ay) * dy) / L)) : 0;
      best = Math.min(best, Math.hypot(pt[0] - ax - t * dx, pt[1] - ay - t * dy));
    }
    if (pts.length === 1) best = Math.hypot(pt[0] - pts[0][0], pt[1] - pts[0][1]);
    return best;
  }

  /**
   * Input: text (string: an arrow's label, such as "15 imports · 3 back")
   * Output: string
   * Processing: The short form of a label for an arrow with no room for the full one: each part keeps its count
   *   ("15 imports · 3 back" -> "15 · 3", "3 calls" -> "3"); an API route keeps its verb ("POST /api/v1/recommendations"
   *   -> "POST…"); any other part stays whole ("web module" cut to "web…" told nothing), so a label with no short form
   *   waits for a hover when its full form has no room. The full label shows on hover.
   */
  function shortLabel(text) {
    return String(text).split(' · ').map(part => {
      const n = part.trim().match(/^\d[\d,.]*[kKmM]?/);
      if (n) return n[0];
      // An API route keeps its verb ("POST…"); any other word alone ("web…" for "web module") says nothing: no short form.
      const w = part.trim().split(/\s+/)[0] || '';
      return /^(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|WS)$/i.test(w) && part.trim() !== w ? `${w}…` : part.trim();
    }).join(' · ');
  }

  /**
   * Input: items ({pts: number[][], text: string, rank: number}[]), obstacles ({x,y,w,h}[]: cards), font (number),
   *   opts ({overCards: boolean, inset: number, gap: number, keepClear: {x,y,w,h}[]: boxes never covered, such as card
   *   titles, paths: number[][][]: every drawn arrow, so a label prefers a spot that hides no other arrow's line})
   * Output: {spots: {x, y, w, h, shown, text?}[] (same order as items; x,y the label's centre, on its own arrow or, inside
   *   one of its end cards, on the arrow's own line carried on into that card; text is set when the short form was
   *   placed), taken: {x,y,w,h}[]}
   * Processing: Highest rank first (the arrow standing for most arrows). A label is always centred on its own line (a
   *   pill over the line), never beside it, so it cannot look as if it belongs to another arrow. Candidate spots run
   *   along the arrow's straight runs, runs the label fits along first and longest first, from the middle of the run
   *   outwards (FRACTIONS). A keepClear box (a card's title) is a hard obstacle at every step: no label ever covers one.
   *   No label sits on a card's border either: off the cards a label keeps gap (default 0.3 font) clear of every card.
   *   In order, the first spot that works wins: the full label covering no placed label, no card and no other arrow's
   *   line; then one that may cross another line; then the same two with the short label (shortLabel: "15 · 3");
   *   with overCards then a spot wholly inside a card, gap clear of its border (the line carried on into the card it
   *   starts from, then into the one it ends at, just past the border: an arrow in a gap too narrow for its label), full
   *   label then short; then, as a last resort, the spot on its line covering the least card body (cards count a little
   *   smaller, by inset), still on no border. No spot: shown is false (the label shows on hover only) and it sits on its
   *   own line at the first spot clear of every keepClear box (else the middle of its longest run).
   */
  // Where along a straight run a label is tried, middle first.
  const FRACTIONS = [0.5, 0.4, 0.6, 1 / 3, 2 / 3, 0.25, 0.75, 0.2, 0.8, 1 / 6, 5 / 6];

  function placeLabels(items, obstacles, font, opts = {}) {
    const inset = opts.inset ?? font * 0.4, gap = opts.gap ?? font * 0.3;
    const grow = (r, d) => ({ x: r.x - d, y: r.y - d, w: r.w + 2 * d, h: r.h + 2 * d });
    const boxes = (obstacles || []).filter(r => r.w > 0 && r.h > 0);
    const cards = boxes.map(r => grow(r, -inset)).filter(r => r.w > 0 && r.h > 0); // the last resort's card bodies
    const near = boxes.map(r => grow(r, gap));                                      // off the cards: gap clear of them
    const bodies = boxes.map(r => grow(r, -gap));                                   // inside a card: gap clear of its border
    const hits = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
    const within = (a, b) => a.x >= b.x && a.y >= b.y && a.x + a.w <= b.x + b.w && a.y + a.h <= b.y + b.h;
    // On no card's border: each card is either missed (by gap) or holds the whole label (gap inside its border).
    const offBorders = bx => boxes.every((r, k) => !hits(bx, near[k]) || within(bx, bodies[k]));
    const clear = opts.keepClear || [];
    const segsOf = pts => { const out = []; for (let k = 1; k < pts.length; k++) { const a = pts[k - 1], b = pts[k]; out.push({ x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), w: Math.abs(a[0] - b[0]), h: Math.abs(a[1] - b[1]) }); } return out; };
    const lines = (opts.paths || items.map(it => it.pts || [])).map(pts => ({ pts, segs: segsOf(pts) }));
    const crosses = (bx, a) => { const p = { x: bx.x, y: bx.y, w: bx.w, h: bx.h }; return a.x <= p.x + p.w && p.x <= a.x + a.w && a.y <= p.y + p.h && p.y <= a.y + a.h; };
    const taken = [], spots = new Array(items.length);
    const order = items.map((it, i) => i).sort((a, b) => (items[b].rank || 0) - (items[a].rank || 0) || a - b);
    for (const i of order) {
      const { pts = [], text = '' } = items[i];
      // Always one line: a two-way arrow's label ("14 imports · 8 back") is one pill, never two stacked ones.
      const runs = [];
      for (let k = 1; k < pts.length; k++) {
        const a = pts[k - 1], b = pts[k];
        runs.push({ a, b, len: Math.hypot(b[0] - a[0], b[1] - a[1]), level: Math.abs(a[1] - b[1]) < 0.5 });
      }
      const others = lines.filter(l => l.pts !== pts);
      const box = ([x, y], sh) => ({ x: x - sh.w / 2, y: y - sh.h / 2, w: sh.w, h: sh.h });
      const candsFor = sh => {
        const rs = runs.map(r => ({ ...r, fits: r.len >= (r.level ? sh.w : sh.h) })).sort((p, q) => q.fits - p.fits || q.len - p.len), out = [];
        for (const r of rs) for (const f of FRACTIONS) out.push([r.a[0] + (r.b[0] - r.a[0]) * f, r.a[1] + (r.b[1] - r.a[1]) * f]);
        return out;
      };
      const free = (bx, overLines) => !taken.some(t => hits(bx, t)) && !clear.some(t => hits(bx, t)) && (overLines || !others.some(l => l.segs.some(sg => crosses(bx, sg))));
      // The short form is tried only when it is shorter: "3 calls" -> "3".
      const short = shortLabel(text), texts = short !== String(text) ? [String(text), short] : [String(text)];
      const shapeOf = t => ({ w: t.length * font * 0.6 + font * 0.9, h: font * 1.4, text: t });
      let best = null;
      for (const t of texts) {
        const sh = shapeOf(t);
        for (const overLines of [false, true]) {
          const c = candsFor(sh).find(c => { const bx = box(c, sh); return free(bx, overLines) && !near.some(o => hits(bx, o)); });
          if (c) { best = { c, sh }; break; }
        }
        if (best) break;
      }
      // An arrow in a gap too narrow for its label: the label goes inside the card it starts from (else the one it ends
      // at), on the arrow's own line carried on just past the border, never on the border, a title or another label.
      if (!best && opts.overCards && pts.length > 1) {
        const ends = [[pts[0], pts[1]], [pts[pts.length - 1], pts[pts.length - 2]]];
        for (const t of texts) {
          const sh = shapeOf(t), spots = [];
          for (const [p, q] of ends) {
            const L = Math.hypot(p[0] - q[0], p[1] - q[1]);
            if (!L) continue;
            const dx = (p[0] - q[0]) / L, dy = (p[1] - q[1]) / L, reach = Math.abs(dx) * sh.w / 2 + Math.abs(dy) * sh.h / 2;
            for (let step = 0; step < 4; step++) { const d = reach + gap * 1.5 + step * sh.h; spots.push([p[0] + dx * d, p[1] + dy * d]); }
          }
          const c = spots.find(c => { const bx = box(c, sh); return boxes.some((r, k) => within(bx, bodies[k])) && offBorders(bx) && !taken.some(o => hits(bx, o)) && !clear.some(o => hits(bx, o)); });
          if (c) { best = { c, sh }; break; }
        }
      }
      // Still nowhere: with overCards, the spot on its line covering the least card body, never a title (keepClear),
      // another label or a card's border (a label half on a card's edge waits for a hover instead).
      if (!best && opts.overCards) {
        const area = (bx, list) => list.reduce((sum, o) => sum + Math.max(0, Math.min(bx.x + bx.w, o.x + o.w) - Math.max(bx.x, o.x)) * Math.max(0, Math.min(bx.y + bx.h, o.y + o.h) - Math.max(bx.y, o.y)), 0);
        for (const t of texts) {
          const sh = shapeOf(t);
          let least = Infinity;
          for (const c of candsFor(sh)) {
            const bx = box(c, sh);
            if (taken.some(o => hits(bx, o)) || clear.some(o => hits(bx, o)) || !offBorders(bx)) continue;
            const cover = area(bx, cards);
            if (cover < least - 1e-6) { least = cover; best = { c, sh }; }
          }
          if (best) break;
        }
      }
      if (best) {
        taken.push(box(best.c, best.sh));
        spots[i] = { x: best.c[0], y: best.c[1], w: best.sh.w, h: best.sh.h, shown: true, ...(best.sh.text !== String(text) ? { text: best.sh.text } : {}) };
      } else {
        // Hover only: the full label, on its own line, where it covers no title if there is such a spot.
        const sh = shapeOf(String(text)), c = candsFor(sh).find(c => !clear.some(t => hits(box(c, sh), t)));
        const r = runs.slice().sort((p, q) => q.len - p.len)[0], m = c || (r ? [(r.a[0] + r.b[0]) / 2, (r.a[1] + r.b[1]) / 2] : (pts[0] || [0, 0]));
        spots[i] = { x: m[0], y: m[1], w: sh.w, h: sh.h, shown: false };
      }
    }
    return { spots, taken };
  }

  /**
   * Input: labels ({x, y, w, h, gap?, hover?, cands?: number[][] | function(): number[][]}[]: each label's centre and
   *   size as drawn now, busiest first, with other centres on its own line, nearest first; a function is called only
   *   when the label has to move; hover: a label already shown on hover only), hard ({x,y,w,h}[]: card titles and chips as drawn now, never covered),
   *   opts ({soft: {x,y,w,h}[]: other card text, kept clear where possible; cards: {x,y,w,h}[]; gap: number; soft and
   *   cards may be functions returning them, called only when a label has to move})
   * Output: {x, y, shown, moved}[] (same order as labels)
   * Processing: Labels are placed at the zoom that fits the level; zoomed in or out, titles and chips change size
   *   and place (lod.js) and can end up under a label. A label clear of every title, chip and kept label stays where
   *   placeLabels put it (those keep their spots first). The others move along their own line to the nearest spot clear
   *   of titles, chips, kept labels and other card text and on no card's border (gap clear of it, or wholly inside the
   *   card); then the same without the card text; with no such spot it is hidden (shown on hover), at the nearest
   *   spot on its line clear of titles and chips if there is one (where a hover-only label goes too).
   */
  function refitLabels(labels, hard, opts = {}) {
    // soft and cards may be functions: measured only when some label has to move.
    let soft = null, cards = null;
    const need = () => { if (!cards) { const v = x => (typeof x === 'function' ? x() : x) || []; soft = v(opts.soft); cards = v(opts.cards).filter(r => r.w > 0 && r.h > 0); } };
    const hits = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
    const within = (a, b) => a.x >= b.x && a.y >= b.y && a.x + a.w <= b.x + b.w && a.y + a.h <= b.y + b.h;
    const grow = (r, d) => ({ x: r.x - d, y: r.y - d, w: r.w + 2 * d, h: r.h + 2 * d });
    const box = (c, l) => ({ x: c[0] - l.w / 2, y: c[1] - l.h / 2, w: l.w, h: l.h });
    const clearOf = (bx, list) => !list.some(o => hits(bx, o));
    const offBorders = (bx, g) => cards.every(r => !hits(bx, grow(r, g)) || within(bx, grow(r, -g)));
    const out = new Array(labels.length), taken = [];
    labels.forEach((l, i) => {
      const bx = box([l.x, l.y], l);
      if (l.hover) { if (clearOf(bx, hard)) out[i] = { x: l.x, y: l.y, shown: false, moved: false }; return; }
      if (clearOf(bx, hard) && clearOf(bx, taken)) { taken.push(bx); out[i] = { x: l.x, y: l.y, shown: true, moved: false }; }
    });
    labels.forEach((l, i) => {
      if (out[i]) return;
      if (!l.hover) need();
      const cands = (typeof l.cands === 'function' ? l.cands() : l.cands) || [], g = l.gap ?? opts.gap ?? 0;
      let c = null;
      for (const strict of l.hover ? [] : [true, false]) {
        c = cands.find(p => { const bx = box(p, l); return clearOf(bx, hard) && clearOf(bx, taken) && (!strict || clearOf(bx, soft)) && offBorders(bx, g); });
        if (c) break;
      }
      if (c) { taken.push(box(c, l)); out[i] = { x: c[0], y: c[1], shown: true, moved: true }; return; }
      // Hover only: shown while pointing at one of its cards, then where it covers no title or chip if it can.
      const h = cands.find(p => clearOf(box(p, l), hard));
      out[i] = h ? { x: h[0], y: h[1], shown: false, moved: true } : { x: l.x, y: l.y, shown: false, moved: false };
    });
    return out;
  }

  const api = { liftTo, merge, label, pairLabel, pairUp, assignLanes, distToPath, shortLabel, placeLabels, refitLabels };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneArrows = api;
})(typeof window !== 'undefined' ? window : globalThis);
