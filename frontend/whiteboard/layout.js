/*
Input: A level's cards (ids in reading order), the arrows between them ([source, target, count?]) and the box they go in
Output: One rect per card (place), ordered layers (layers), and how many straight arrows cross (crossings)
Processing: A small Sugiyama layout. Cycles are broken (greedy feedback-arc order, heaviest arrows kept),
  each card goes one layer below everything that imports it (longest path; a card nothing imports sits just above
  what it uses, cards with no arrows at the bottom), and the layers become rows of equal cells sized like the old
  grid (closest to 16:10, filling the box; with many layers, consecutive layers share a row left to right; a
  too-wide layer wraps), or are poured in order into a balanced grid like the File explorer's (row lengths differ by at
  most one); empty cells cost, so a lone card above a long row loses to the balanced grid. Within each layer,
  barycenter sweeps (down, up, down, up) order the cards to cut crossings, then swaps (any two cards on levels of up
  to 12) while they lower a cost of crossings, arrows over cards, and arrows pointing up or back along a row; the best
  order wins, ties keep reading order. No randomness: the same input always gives the same positions, and a card with
  no arrows keeps its reading-order place, so a small change moves few cards.
  levelHeight shapes a zoomed-in level's frame like the window's free room, so the level fits at a readable zoom.
  In a short wide level (or a tall narrow one) the gaps along the long side grow with the mean side, once rows and
  order are chosen, so arrows between neighbours keep off the cards.
  Pure functions: whiteboard.js and sections.js call them (window.PlovaneLayout); node tests load them through module.exports.
Changed by: Claude Code
Date: 2026-12-23
*/
(function (root) {
  'use strict';

  /**
   * Input: n (number), edges (Array<[number, number, number]>: from, to, weight)
   * Output: number[] (each node's place in an order where most arrow weight points forward)
   * Processing: Eades-Lin-Smyth greedy feedback-arc order: sinks go to the back, sources to the front, otherwise the
   *   node with the most outgoing minus incoming weight goes next; ties go to the lower index.
   */
  function feedbackOrder(n, edges) {
    const alive = new Array(n).fill(true), outW = new Array(n).fill(0), inW = new Array(n).fill(0);
    const outs = Array.from({ length: n }, () => []), ins = Array.from({ length: n }, () => []);
    for (const [s, t, w] of edges) { outW[s] += w; inW[t] += w; outs[s].push([t, w]); ins[t].push([s, w]); }
    const front = [], back = [];
    const drop = v => { alive[v] = false; for (const [t, w] of outs[v]) inW[t] -= w; for (const [s, w] of ins[v]) outW[s] -= w; };
    let left = n;
    while (left > 0) {
      let moved = true;
      while (moved) {
        moved = false;
        for (let v = n - 1; v >= 0; v--) if (alive[v] && outW[v] <= 1e-9 && inW[v] > 1e-9) { back.unshift(v); drop(v); left--; moved = true; }
        for (let v = 0; v < n; v++) if (alive[v] && inW[v] <= 1e-9 && outW[v] > 1e-9) { front.push(v); drop(v); left--; moved = true; }
      }
      if (!left) break;
      let best = -1;
      for (let v = 0; v < n; v++) if (alive[v] && (best < 0 || outW[v] - inW[v] > outW[best] - inW[best] + 1e-9)) best = v;
      front.push(best); drop(best); left--;
    }
    const pos = new Array(n);
    [...front, ...back].forEach((v, i) => { pos[v] = i; });
    return pos;
  }

  /**
   * Input: ids (string[]), edges (Array<[string, string, number?]>)
   * Output: {n, index: Map, edges: Array<[number, number, number]>} (merged, no self-loops, unknown ids dropped)
   * Processing: The arrows as node indices, same-direction duplicates summed.
   */
  function indexGraph(ids, edges) {
    const index = new Map(ids.map((id, i) => [id, i])), sum = new Map();
    for (const e of edges || []) {
      const s = index.get(e[0]), t = index.get(e[1]);
      if (s == null || t == null || s === t) continue;
      const key = s * 100003 + t;
      sum.set(key, (sum.get(key) || 0) + (Number(e[2]) > 0 ? Number(e[2]) : 1));
    }
    return { n: ids.length, index, edges: [...sum].map(([k, w]) => [Math.floor(k / 100003), k % 100003, w]) };
  }

  /**
   * Input: n (number), edges (Array<[number, number, number]>)
   * Output: number[] (layer of each node, 0 at the top, no empty layers)
   * Processing: Break cycles by turning the arrows that point backwards in the feedback order; longest-path layers
   *   from the cards nothing imports; such a card then moves down to just above the highest card it uses; cards with
   *   no arrows go to the bottom layer.
   */
  function rank(n, edges) {
    const pos = feedbackOrder(n, edges);
    const dag = edges.map(([s, t, w]) => (pos[s] < pos[t] ? [s, t, w] : [t, s, w]));
    const order = Array.from({ length: n }, (_, i) => i).sort((a, b) => pos[a] - pos[b]);
    const r = new Array(n).fill(0), hasIn = new Array(n).fill(false), hasOut = new Array(n).fill(false);
    const outs = Array.from({ length: n }, () => []);
    for (const [s, t] of dag) { outs[s].push(t); hasIn[t] = true; hasOut[s] = true; }
    for (const v of order) for (const t of outs[v]) r[t] = Math.max(r[t], r[v] + 1);
    for (const v of order) if (!hasIn[v] && hasOut[v]) r[v] = Math.max(0, Math.min(...outs[v].map(t => r[t])) - 1);
    const max = Math.max(0, ...r.filter((_, v) => hasIn[v] || hasOut[v]));
    for (let v = 0; v < n; v++) if (!hasIn[v] && !hasOut[v]) r[v] = max;
    const used = [...new Set(r)].sort((a, b) => a - b), dense = new Map(used.map((v, i) => [v, i]));
    return r.map(v => dense.get(v));
  }

  /**
   * Input: a, b, c, d (points [x, y])
   * Output: boolean
   * Processing: Whether segment ab properly crosses segment cd (touching ends do not count).
   */
  function segmentsCross(a, b, c, d) {
    const o = (p, q, s) => { const v = (q[0] - p[0]) * (s[1] - p[1]) - (q[1] - p[1]) * (s[0] - p[0]); return Math.abs(v) < 1e-9 ? 0 : Math.sign(v); };
    return o(a, b, c) * o(a, b, d) < 0 && o(c, d, a) * o(c, d, b) < 0;
  }

  /**
   * Input: centers (Array<[x, y]> by node index), edges (Array<[number, number, ...]>)
   * Output: number
   * Processing: How many pairs of arrows, drawn as straight lines between card centres, cross (arrows sharing a card never count).
   */
  function crossings(centers, edges) {
    let n = 0;
    for (let i = 0; i < edges.length; i++) for (let j = i + 1; j < edges.length; j++) {
      const [a, b] = edges[i], [c, d] = edges[j];
      if (a === c || a === d || b === c || b === d) continue;
      if (segmentsCross(centers[a], centers[b], centers[c], centers[d])) n++;
    }
    return n;
  }

  /**
   * Input: centers (Array<[x, y]>), rects (object[]), edges (Array<[number, number, number]>)
   * Output: number
   * Processing: What an order costs: weighted crossings, half a point for each straight arrow that runs over another
   *   card, a point for each arrow that points up (an imported card above its importer) and half a point for one
   *   that points left along a row (reading order is importer first).
   */
  function cost(centers, rects, edges) {
    let c = 0;
    for (let i = 0; i < edges.length; i++) for (let j = i + 1; j < edges.length; j++) {
      const [a, b, w1] = edges[i], [p, q, w2] = edges[j];
      if (a === p || a === q || b === p || b === q) continue;
      if (segmentsCross(centers[a], centers[b], centers[p], centers[q])) c += Math.min(w1, w2) > 1 ? 1.2 : 1;
    }
    for (const [s, t] of edges) for (let k = 0; k < rects.length; k++) {
      if (k === s || k === t) continue;
      const r = rects[k], A = centers[s], B = centers[t];
      const sides = [[[r.x, r.y], [r.x + r.w, r.y]], [[r.x + r.w, r.y], [r.x + r.w, r.y + r.h]], [[r.x, r.y + r.h], [r.x + r.w, r.y + r.h]], [[r.x, r.y], [r.x, r.y + r.h]]];
      if (sides.some(([p, q]) => segmentsCross(A, B, p, q))) c += 0.5;
    }
    for (const [s, t] of edges) {
      const dy = centers[t][1] - centers[s][1];
      if (dy < -1e-6) c += 1;
      else if (Math.abs(dy) <= 1e-6 && centers[t][0] < centers[s][0]) c += 0.5; // same row, pointing back
    }
    return c;
  }

  /**
   * Input: box ({x, y, w, h}), opts ({pad?, gap?, arrows?: boolean})
   * Output: {pad, gap, gx, gy, W, H} (gx between cards in a row, gy between rows; gap the smaller)
   * Processing: The margins the old grid used (so cards keep their size), unless opts sets them; with arrows the gap
   *   is doubled so routed arrows have room beside the cards, and in a box much wider than tall (or taller than wide)
   *   the gaps along its long side grow with the box's mean side instead of its short one (those across it by at most half).
   */
  function frameOf(box, opts) {
    // A level with arrows gets twice the old grid's gap (unless opts sets one): its arrows are routed through the gaps,
    // and at 0.035 they ran ~15px wide on screen, the lines and heads hugging both cards' borders.
    const m = Math.min(box.w, box.h), pad = opts && opts.pad != null ? opts.pad : m * 0.05, gap = opts && opts.gap != null ? opts.gap : m * (opts && opts.arrows ? 0.07 : 0.035);
    // A short wide level (a 1280x720 window gives ~4:1) sized its gaps by its height alone: the gaps between cards in a
    // row came out ~18px on screen, and two or three arrows leaving one card through such a gap ran 4px from the next
    // card. Gaps along the long side use the geometric mean of the sides; the short side's gaps (between rows of a wide
    // box) grow by at most half, as two arrows in one 18px row gap still ran 4px from a card, but each row of cards
    // gives up only a few px of height. A square box is unchanged.
    const long = opts && opts.gap == null && opts.arrows ? Math.max(gap, Math.sqrt(Math.max(0, box.w * box.h)) * 0.07) : gap, short = Math.min(long, gap * 1.5);
    return { pad, gap, gx: box.w > box.h ? long : short, gy: box.h > box.w ? long : short, W: box.w - 2 * pad, H: box.h - 2 * pad };
  }

  /**
   * Input: sizes (number[]: cards per layer), cols (number), pack (boolean)
   * Output: Array<Array<[layer, from, to]>> (rows, each a list of layer slices)
   * Processing: Rows of at most cols cards. A layer wider than cols wraps over several rows; with pack, the next
   *   layer joins the current row when it fits whole (left to right keeps importers before what they import).
   */
  function rowsOf(sizes, cols, pack) {
    const rows = [];
    let cur = [], used = 0;
    sizes.forEach((size, l) => {
      if (!size) return;
      if (size > cols) {
        if (cur.length) { rows.push(cur); cur = []; used = 0; }
        for (let k = 0; k < size; k += cols) rows.push([[l, k, Math.min(size, k + cols)]]);
        return;
      }
      if (cur.length && (!pack || used + size > cols)) { rows.push(cur); cur = []; used = 0; }
      cur.push([l, 0, size]); used += size;
    });
    if (cur.length) rows.push(cur);
    return rows;
  }

  /**
   * Input: sizes (number[]: cards per layer), lines (number: rows)
   * Output: Array<Array<[layer, from, to]>> (rows of a balanced grid)
   * Processing: The File explorer's shape: n cards in `lines` rows whose lengths differ by at most one (longer rows
   *   first), filled with the layers in order, left to right and top to bottom, a layer wrapping onto the next row
   *   when it does not fit; importers still come before what they import in reading order.
   */
  function flowRows(sizes, lines) {
    const n = sizes.reduce((a, b) => a + b, 0), base = Math.floor(n / lines), extra = n % lines, rows = [];
    let l = 0, k = 0;
    for (let line = 0; line < lines; line++) {
      let want = base + (line < extra ? 1 : 0);
      const row = [];
      while (want > 0 && l < sizes.length) {
        if (k >= sizes[l]) { l++; k = 0; continue; }
        const take = Math.min(want, sizes[l] - k);
        row.push([l, k, k + take]); k += take; want -= take;
      }
      if (row.length) rows.push(row);
    }
    return rows;
  }

  /**
   * Input: n (number), bands (number[][]: node indices per layer, in order), rows (rowsOf result), box (object),
   *   f (frameOf result), cw, ch (numbers)
   * Output: object[] (rect by node index)
   * Processing: Each row's slices side by side, the row centred; rows stack from the top, the block centred in the box.
   */
  function geometry(n, bands, rows, box, f, cw, ch) {
    const rects = new Array(n), lines = rows.length, gx = f.gx ?? f.gap, gy = f.gy ?? f.gap;
    const used = lines * ch + (lines - 1) * gy, top = box.y + f.pad + Math.max(0, (f.H - used) / 2);
    rows.forEach((row, line) => {
      const cards = row.flatMap(([l, a, b]) => bands[l].slice(a, b)), width = cards.length * cw + (cards.length - 1) * gx;
      const left = box.x + f.pad + (f.W - width) / 2;
      cards.forEach((v, i) => { rects[v] = { x: left + i * (cw + gx), y: top + line * (ch + gy), w: cw, h: ch }; });
    });
    return rects;
  }

  /**
   * Input: bands (number[][]), place (bands -> rects), edges (Array<[number, number, number]>), sweeps (number),
   *   wide (boolean: also try swapping any two cards)
   * Output: {bands, rects, cost}
   * Processing: Barycenter sweeps: going down, each band sorts by the mean x of its neighbours in the bands above
   *   (up: below); a card with none keeps its x; ties keep the current order. Then swaps (adjacent inside a band, or
   *   with wide any two cards) while they lower the cost. The cheapest order seen wins (the reading order counts as one).
   */
  function orderBands(bands, place, edges, sweeps, wide) {
    const bandOf = new Map();
    bands.forEach((b, i) => b.forEach(v => bandOf.set(v, i)));
    const score = bs => { const rects = place(bs), centers = rects.map(r => r && [r.x + r.w / 2, r.y + r.h / 2]); return { bands: bs, rects, cost: cost(centers, rects, edges) }; };
    let cur = score(bands.map(b => b.slice())), best = cur;
    if (!edges.length) return best;
    for (let s = 0; s < sweeps; s++) {
      const down = s % 2 === 0, next = cur.bands.map(b => b.slice());
      const range = down ? next.map((_, i) => i) : next.map((_, i) => next.length - 1 - i);
      for (const bi of range) {
        const rects = place(next), cx = v => rects[v].x + rects[v].w / 2;
        const bary = v => {
          let sum = 0, wsum = 0;
          for (const [a, b, w] of edges) {
            const other = a === v ? b : b === v ? a : -1;
            if (other < 0) continue;
            const ob = bandOf.get(other);
            if (down ? ob >= bi : ob <= bi) continue;
            const k = w / Math.max(1, Math.abs(ob - bi));
            sum += cx(other) * k; wsum += k;
          }
          return wsum ? sum / wsum : cx(v);
        };
        const at = new Map(next[bi].map((v, i) => [v, i])), keys = new Map(next[bi].map(v => [v, bary(v)]));
        next[bi].sort((a, b) => keys.get(a) - keys.get(b) || at.get(a) - at.get(b));
      }
      cur = score(next);
      if (cur.cost < best.cost - 1e-9) best = cur;
    }
    // Swaps on the best order while any lowers the cost: neighbours in a layer, and with wide (any two cards, also
    // across layers: the cost's up and backwards penalties keep importers first).
    const slots = [];
    best.bands.forEach((b, bi) => b.forEach((_, i) => slots.push([bi, i])));
    let improved = true, guard = 0;
    while (improved && guard++ < 20) {
      improved = false;
      for (let a = 0; a < slots.length; a++) for (let z = a + 1; z < slots.length; z++) {
        const [bi, i] = slots[a], [bj, j] = slots[z];
        if (!wide && !(bi === bj && j === i + 1)) continue;
        const trial = best.bands.map(b => b.slice());
        [trial[bi][i], trial[bj][j]] = [trial[bj][j], trial[bi][i]];
        const t = score(trial);
        if (t.cost < best.cost - 1e-9) { best = t; improved = true; }
      }
    }
    return best;
  }

  /**
   * Input: ids (string[], in reading order), edges (Array<[source, target, count?]>; importer first),
   *   box ({x, y, w, h}), opts ({ratio = 1.6, sweeps = 4, pad?, gap?: margins in px})
   * Output: object[] (one {x, y, w, h} per id, in the same order as ids)
   * Processing: Layer the cards (rank), then try every row width, each layer on its own rows or consecutive layers
   *   sharing a row (rowsOf); the shapes whose cells come closest to the ratio are ordered inside each layer
   *   (orderBands) and the one with the lowest cost, then closest ratio, wins. With no arrows this is the old grid
   *   with each row centred.
   */
  const SHAPE_WEIGHT = 2.5; // crossings one step of shape score is worth (a tidy grid beats saving one crossing)
  function place(ids, edges, box, opts) {
    const n = ids.length;
    if (!n) return [];
    const ratio = (opts && opts.ratio) || 1.6, sweeps = (opts && opts.sweeps) || 4;
    const g = indexGraph(ids, edges), layer = rank(n, g.edges), L = Math.max(...layer) + 1, f = frameOf(box, { ...opts, arrows: g.edges.length > 0 });
    const bands = Array.from({ length: L }, () => []);
    for (let v = 0; v < n; v++) bands[layer[v]].push(v);
    const plain = { ...f, gx: f.gap, gy: f.gap };
    const sizes = bands.map(b => b.length), widest = Math.max(...sizes), shapes = [], seen = new Set();
    const addShape = rows => {
      const key = JSON.stringify(rows);
      if (seen.has(key)) return;
      seen.add(key);
      const lines = rows.length, across = Math.max(...rows.map(r => r.reduce((a, [, x, y]) => a + y - x, 0)));
      const cw = (f.W - f.gap * (across - 1)) / across, ch = (f.H - f.gap * (lines - 1)) / lines;
      if (cw <= 0 || ch <= 0) return;
      // Layers sharing a row and layers wrapped over rows hide which way arrows go, so they cost a little; empty
      // cells (a lone card on a row above a long one) leave holes the File explorer's balanced grid does not have.
      const shared = rows.reduce((a, r) => a + r.length - 1, 0), wraps = rows.filter(r => r.length === 1 && (r[0][1] > 0 || r[0][2] < sizes[r[0][0]])).length;
      const holes = (lines * across - n) / (lines * across);
      const shapeScore = Math.abs(Math.log(cw / ch / ratio)) + 0.12 * shared / L + 0.04 * wraps + 2.5 * holes;
      shapes.push({ rows, cw, ch, across, lines, shapeScore });
    };
    for (const pack of [false, true]) for (let cols = 1; cols <= Math.max(widest, pack ? n : 1); cols++) addShape(rowsOf(sizes, cols, pack));
    for (let lines = 1; lines <= n; lines++) addShape(flowRows(sizes, lines));
    if (!shapes.length) return ids.map(() => ({ x: box.x, y: box.y, w: 0, h: 0 }));
    shapes.sort((a, b) => a.shapeScore - b.shapeScore);
    const bestShape = shapes[0].shapeScore;
    let best = null;
    for (const s of shapes.slice(0, 12)) {
      if (s.shapeScore > bestShape + 0.6) break;
      const placeFn = bs => geometry(n, bs, s.rows, box, plain, s.cw, s.ch);
      const res = orderBands(bands, placeFn, g.edges, sweeps, n <= 12);
      const total = res.cost + SHAPE_WEIGHT * (s.shapeScore - bestShape);
      if (!best || total < best.total - 1e-9) best = { total, rects: res.rects, bands: res.bands, s };
    }
    // The shape and order are chosen with the plain gap (so a long box gets the same rows and order as before); only
    // then are the cards spread by the long side's wider gaps (frameOf).
    if (f.gx === f.gap && f.gy === f.gap) return best.rects;
    const { s } = best, cw = (f.W - f.gx * (s.across - 1)) / s.across, ch = (f.H - f.gy * (s.lines - 1)) / s.lines;
    return cw > 0 && ch > 0 ? geometry(n, best.bands, s.rows, box, f, cw, ch) : best.rects;
  }

  /**
   * Input: ids (string[]), edges (Array<[source, target, count?]>), sweeps (number, default 4)
   * Output: string[][] (layers from first to last, each in its best order)
   * Processing: The layers alone (no wrapping), ordered by the same sweeps on positions 0, 1, 2... per layer centred
   *   on the widest; sections.js uses it for the architecture's columns.
   */
  function layers(ids, edges, sweeps) {
    const n = ids.length;
    if (!n) return [];
    const g = indexGraph(ids, edges), layer = rank(n, g.edges), L = Math.max(...layer) + 1;
    const bands = Array.from({ length: L }, () => []);
    for (let v = 0; v < n; v++) bands[layer[v]].push(v);
    const widest = Math.max(...bands.map(b => b.length));
    const placeFn = bs => {
      const rects = new Array(n);
      bs.forEach((b, i) => b.forEach((v, j) => { rects[v] = { x: j + (widest - b.length) / 2, y: i * 2, w: 0.5, h: 0.5 }; }));
      return rects;
    };
    return orderBands(bands, placeFn, g.edges, sweeps || 4).bands.map(b => b.map(v => ids[v]));
  }

  /**
   * Input: ids (string[]), rects (object[] by id order), edges (Array<[source, target]>)
   * Output: number
   * Processing: Straight-line crossings of a placed level (for tests and checks).
   */
  function countCrossings(ids, rects, edges) {
    const g = indexGraph(ids, edges);
    return crossings(rects.map(r => [r.x + r.w / 2, r.y + r.h / 2]), g.edges);
  }

  /**
   * Input: w (number: the level frame's width), room ({w, h}: the free part of the window it is fitted into),
   *   opts ({minScale = 0.72, fill = 0.92, lo = 0.22, hi = 0.75})
   * Output: number (the frame's height)
   * Processing: A level's frame is shaped like the room, not like the card that was clicked, so its cards (which fill
   *   the frame) land at a readable zoom: the frame is as tall as the room holds at fill x the zoom that spans the
   *   room's width (at least minScale when the room is that wide, never above 1:1), between lo and hi times its width.
   *   A short wide window gives a short wide frame (one or two rows of cards); a tall one a taller frame.
   */
  function levelHeight(w, room, opts) {
    const o = opts || {}, minScale = o.minScale ?? 0.72, fill = o.fill ?? 0.92, lo = o.lo ?? 0.22, hi = o.hi ?? 0.75;
    if (!(w > 0) || !room || !(room.w > 0) || !(room.h > 0)) return w * 0.625;
    const full = room.w / w, s = Math.max(Math.min(full, 1) * fill, Math.min(full, minScale));
    return Math.max(w * lo, Math.min(w * hi, room.h / s));
  }

  /**
   * Input: n (number: short function cards), w (number: frame width), room ({w, h} or null), opts ({minScale = 0.7})
   * Output: {cols, rows, gap, rowGap, pad, ch, cw, head, H} (frame units; H the card area's height, head the title band)
   * Processing: Balanced rows of at most 4 cards with wide gaps, as before; when that frame would fit the room under
   *   minScale (it is too tall for a short wide window), more cards a row (up to 6) and then tighter gaps and slightly
   *   shorter cards, the first shape that fits at minScale winning (else the one that fits best).
   */
  function compactGrid(n, w, room, opts) {
    const minScale = (opts && opts.minScale) || 0.7, shapes = [];
    for (const tight of [false, true]) for (const most of [4, 5, 6]) {
      const rows = Math.ceil(n / most), cols = Math.ceil(n / rows);
      const gap = w * (tight ? 0.04 : 0.06), rowGap = w * (tight ? 0.04 : 0.07), pad = w * (tight ? 0.02 : 0.035), ch = w * (tight ? 0.065 : 0.08);
      const cw = Math.min(w * 0.3, (w - 2 * pad - gap * (cols - 1)) / cols), H = 2 * pad + rows * ch + (rows - 1) * rowGap, head = Math.min(w * 0.12, H * 3 / 7);
      const fit = room && room.w > 0 && room.h > 0 ? Math.min(room.w / w, room.h / (head + H)) : Infinity;
      shapes.push({ cols, rows, gap, rowGap, pad, ch, cw, head, H, fit });
      if (!room || fit >= Math.min(minScale, room.w / w) - 1e-9) break;
    }
    const ok = shapes.find(s => !room || s.fit >= Math.min(minScale, room.w / w) - 1e-9);
    const { fit, ...best } = ok || shapes.reduce((a, b) => (b.fit > a.fit + 1e-9 ? b : a));
    return best;
  }

  const api = { place, layers, levelHeight, compactGrid, rank: (ids, edges) => rank(ids.length, indexGraph(ids, edges).edges), crossings: countCrossings, segmentsCross };
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.PlovaneLayout = api;
})(typeof window !== 'undefined' ? window : null);
