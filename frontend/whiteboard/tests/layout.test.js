/*
Input: layout.js loaded through module.exports
Output: exit code 0 and "layout.js ok" when every check passes (node:assert throws otherwise)
Processing: On 200 seeded random DAGs (4-12 cards) the layered layout crosses fewer arrows in total than the old
  grid in reading order (and loses on few levels); importers sit above what they import; the same input gives the
  same rects; cycles (2-cycles, a ring, self-loops) still place every card inside the box without overlaps;
  arrow order and repeated arrows change nothing, and a card with no arrows leaves the other cards' layers alone.
Run: node frontend/whiteboard/tests/layout.test.js
Changed by: Claude Code
Date: 2026-12-23
*/
const assert = require('node:assert/strict');
const { place, layers, rank, crossings, levelHeight, compactGrid } = require('../layout.js');

// The old whiteboard.js grid: n cells filling a box, columns closest to 16:10, in reading order.
function grid(n, r) {
  const m = Math.min(r.w, r.h), pad = m * 0.05, gap = m * 0.035, W = r.w - 2 * pad, H = r.h - 2 * pad;
  let best = null;
  for (let cols = 1; cols <= n; cols++) {
    const rows = Math.ceil(n / cols), cw = (W - gap * (cols - 1)) / cols, ch = (H - gap * (rows - 1)) / rows;
    if (cw <= 0 || ch <= 0) continue;
    const score = Math.abs(Math.log(cw / ch / 1.6));
    if (!best || score < best.score) best = { cols, cw, ch, score };
  }
  return Array.from({ length: n }, (_, i) => ({ x: r.x + pad + (i % best.cols) * (best.cw + gap), y: r.y + pad + Math.floor(i / best.cols) * (best.ch + gap), w: best.cw, h: best.ch }));
}

let seed = 7;
const rand = () => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed / 2147483648; };
const box = { x: 0, y: 0, w: 1600, h: 1000 };

function checkInside(rects, b) {
  for (const r of rects) {
    assert.ok(r.w > 0 && r.h > 0, 'cards have a size');
    assert.ok(r.x >= b.x - 1e-6 && r.y >= b.y - 1e-6 && r.x + r.w <= b.x + b.w + 1e-6 && r.y + r.h <= b.y + b.h + 1e-6, 'cards stay in the box');
  }
  for (let i = 0; i < rects.length; i++) for (let j = i + 1; j < rects.length; j++) {
    const a = rects[i], c = rects[j];
    assert.ok(a.x + a.w <= c.x + 1e-6 || c.x + c.w <= a.x + 1e-6 || a.y + a.h <= c.y + 1e-6 || c.y + c.h <= a.y + 1e-6, 'cards never overlap');
  }
}

// Random DAGs: fewer crossings than the reading-order grid.
let before = 0, after = 0, worse = 0, levels = 0, down = 0, arrows = 0;
for (let k = 0; k < 200; k++) {
  const n = 4 + Math.floor(rand() * 9), ids = Array.from({ length: n }, (_, i) => `c${i}`);
  // A hidden order makes it a DAG; ids are shuffled so reading order is not the topological one.
  const perm = ids.slice().sort(() => rand() - 0.5), edges = [];
  for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) if (rand() < 0.3) edges.push([perm[i], perm[j]]);
  const rects = place(ids, edges, box);
  assert.equal(rects.length, n);
  checkInside(rects, box);
  const b = crossings(ids, grid(n, box), edges), a = crossings(ids, rects, edges);
  before += b; after += a; levels++;
  if (a > b) worse++;
  const at = new Map(ids.map((id, i) => [id, rects[i]]));
  for (const [s, t] of edges) { arrows++; const a = at.get(s), b = at.get(t); if (a.y < b.y - 1e-6 || (Math.abs(a.y - b.y) < 1e-6 && a.x < b.x)) down++; }
}
console.log(`random DAGs: crossings ${before} -> ${after} (${levels} levels, worse on ${worse}); ${down}/${arrows} arrows point forward`);
assert.ok(after < before * 0.5, `crossings fall by at least half (${before} -> ${after})`);
assert.ok(worse <= levels * 0.1, `few levels get worse (${worse})`);
assert.ok(down / arrows > 0.85, 'most arrows point forward in reading order (down, or right along a row), from importer to imported');

// Layers: importers above what they import.
const r = rank(['a', 'b', 'c', 'd'], [['a', 'b'], ['b', 'c'], ['a', 'c']]);
assert.ok(r[0] < r[1] && r[1] < r[2], 'a above b above c');
assert.equal(r[3], Math.max(...r), 'a card with no arrows goes to the bottom layer');
assert.deepEqual(layers(['x', 'y', 'z'], [['x', 'y'], ['x', 'z']]), [['x'], ['y', 'z']]);

// Determinism: same input, same rects; and it does not depend on object identity.
const ids = ['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h'];
const edges = [['a', 'c'], ['b', 'd'], ['c', 'e'], ['d', 'e'], ['a', 'f'], ['f', 'g'], ['b', 'g'], ['h', 'a']];
assert.deepEqual(place(ids, edges, box), place(ids.slice(), edges.map(e => e.slice()), { ...box }));

// A level with arrows leaves them room: neighbouring cards are at least 0.07 x the box's short side apart (the old
// grid's 0.035 left ~15px on screen, arrows hugging both borders).
{
  const ids7 = ['a', 'b', 'c', 'd', 'e', 'f', 'g'], e7 = [['b', 'a'], ['b', 'c'], ['b', 'd'], ['d', 'e'], ['f', 'e'], ['g', 'd']];
  const R = place(ids7, e7, box), want = Math.min(box.w, box.h) * 0.07;
  checkInside(R, box);
  for (let i = 0; i < R.length; i++) for (let j = 0; j < R.length; j++) {
    if (i === j) continue;
    const a = R[i], c = R[j], sameRow = Math.abs(a.y - c.y) < 1e-6, sameCol = Math.abs(a.x - c.x) < 1e-6;
    if (sameRow && c.x > a.x) assert.ok(c.x - (a.x + a.w) >= want - 1e-6, 'cards in a row keep the arrow gap');
    if (sameCol && c.y > a.y) assert.ok(c.y - (a.y + a.h) >= want - 1e-6, 'cards in a column keep the arrow gap');
  }
  // A short wide level (a 1280x720 window): gaps between cards in a row grow with the box's mean side, so arrows
  // leaving a card through them keep off the next card; gaps between rows grow by at most half (0.07-0.105 x the short side).
  const wideBox = { x: 0, y: 0, w: 1150, h: 265 }, Rw = place(ids7, e7, wideBox);
  checkInside(Rw, wideBox);
  const wantX = Math.sqrt(wideBox.w * wideBox.h) * 0.07, wantY = wideBox.h * 0.07;
  let rowGaps = 0;
  for (let i = 0; i < Rw.length; i++) for (let j = 0; j < Rw.length; j++) {
    const a = Rw[i], c = Rw[j];
    if (i === j) continue;
    if (Math.abs(a.y - c.y) < 1e-6 && c.x > a.x) { rowGaps++; assert.ok(c.x - (a.x + a.w) >= wantX - 1e-6, `wide level: cards in a row ${(c.x - a.x - a.w).toFixed(1)} apart, want ${wantX.toFixed(1)}`); }
    if (Math.abs(a.x - c.x) < 1e-6 && c.y > a.y && c.y - (a.y + a.h) < wantY * 2) assert.ok(c.y - (a.y + a.h) >= wantY - 1e-6 && c.y - (a.y + a.h) <= wantY * 1.5 + 1e-6, 'wide level: rows keep 0.07-0.105 x the short side apart');
  }
  assert.ok(rowGaps > 0, 'the wide level has cards side by side');
  // A square box is laid out as before (mean side = short side).
  const sq = { x: 0, y: 0, w: 800, h: 800 }, Rs = place(ids7, e7, sq);
  for (let i = 0; i < Rs.length; i++) for (let j = 0; j < Rs.length; j++) {
    const a = Rs[i], c = Rs[j];
    if (i !== j && Math.abs(a.y - c.y) < 1e-6 && c.x > a.x && c.x - (a.x + a.w) < sq.w * 0.07 + 1) assert.ok(Math.abs(c.x - (a.x + a.w) - sq.w * 0.07) < 1e-6, 'square level keeps the 0.07 gap');
  }
  // A caller's own gap still wins (sections.js passes one for the diagram).
  const own = place(['a', 'b'], [['a', 'b']], { x: 0, y: 0, w: 1000, h: 200 }, { pad: 0, gap: 10 });
  assert.ok(Math.abs(Math.abs(own[1].x - own[0].x) - own[0].w - 10) < 1e-6 || Math.abs(Math.abs(own[1].y - own[0].y) - own[0].h - 10) < 1e-6, 'opts.gap is kept');
}

// Cycles: a ring, 2-cycles and self-loops still place every card, without overlaps, deterministically.
const ring = ['p', 'q', 'r', 's', 't'], ringEdges = [['p', 'q'], ['q', 'r'], ['r', 's'], ['s', 't'], ['t', 'p'], ['q', 'p'], ['r', 'r']];
const placed = place(ring, ringEdges, box);
checkInside(placed, box);
assert.deepEqual(placed, place(ring, ringEdges, box));
assert.equal(new Set(rank(ring, ringEdges)).size > 1, true, 'a ring still gets layers');
// A heavy arrow wins the cycle: b imports a 5 times, a imports b once -> b above a.
const heavy = rank(['a', 'b'], [['a', 'b', 1], ['b', 'a', 5]]);
assert.ok(heavy[1] < heavy[0], 'the heavier direction is kept');

// No arrows: same cells as the old grid (rows centred), in reading order.
const plain = place(['a', 'b', 'c', 'd', 'e', 'f'], [], box), old = grid(6, box);
plain.forEach((p, i) => { assert.ok(Math.abs(p.w - old[i].w) < 1e-6 && Math.abs(p.h - old[i].h) < 1e-6); assert.ok(Math.abs(p.y - old[i].y) < 1e-6); });

// Stability: the order arrows come in and a repeated arrow change nothing; a new card with no arrows keeps every layer.
const base = place(ids, edges, box);
assert.deepEqual(place(ids, edges.slice().reverse(), box), base);
assert.deepEqual(place(ids, [...edges, ['a', 'c']], box), base);
assert.deepEqual(rank([...ids, 'new'], edges).slice(0, ids.length), rank(ids, edges));

// Unknown ids, empty input and tiny boxes do not throw.
assert.deepEqual(place([], [], box), []);
assert.equal(place(['a'], [['a', 'zzz']], { x: 5, y: 5, w: 100, h: 60 }).length, 1);

// ---- A level's frame is shaped like the room it is fitted into, so it fits at a readable zoom.
const fitOf = (w, h, room) => Math.min(room.w / w, room.h / h);
for (const room of [{ w: 1329, h: 346 }, { w: 1384, h: 700 }, { w: 1800, h: 520 }, { w: 900, h: 300 }]) {
  const h = levelHeight(1600, room), s = fitOf(1600, h, room);
  assert.ok(s >= Math.min(0.7, room.w / 1600) - 1e-9, `fit ${s.toFixed(2)} for room ${room.w}x${room.h}`);
  assert.ok(s <= 1 + 1e-9);
  // Twelve cards in what is left under the title band still get cells of a readable size (laptop-sized rooms and up).
  const head = Math.min(1600 * 0.12, h * 0.3), cells = place(Array.from({ length: 12 }, (_, i) => `c${i}`), [['c0', 'c1'], ['c1', 'c2']], { x: 0, y: head, w: 1600, h: h - head });
  if (room.w >= 1300) assert.ok(cells.every(c => c.w * s >= 100 && c.h * s >= 60), `12 cells readable in room ${room.w}x${room.h}`);
}
assert.equal(levelHeight(1600, { w: 400, h: 2000 }), 1600 * 0.75);   // a tall narrow room: capped, fitted by width
assert.equal(levelHeight(1600, null), 1000);                         // no room known: the old 16:10

// ---- Function levels: up to 12 short cards fit a short wide room at 70%; with no room known, the old 4-a-row shape.
for (const n of [1, 3, 5, 8, 9, 12]) {
  const room = { w: 1329, h: 346 }, g = compactGrid(n, 1600, room), s = Math.min(room.w / 1600, room.h / (g.head + g.H));
  assert.ok(s >= 0.7, `${n} function cards fit at ${s.toFixed(2)}`);
  assert.ok(g.cols * g.rows >= n && g.cols <= 6 && g.cw * s >= 120, `${n} cards: ${g.cols}x${g.rows}, ${Math.round(g.cw * s)}px wide`);
}
assert.deepEqual([compactGrid(5, 1600, null).cols, compactGrid(5, 1600, null).rows], [3, 2]);

// ---- Tidy like the File explorer: balanced rows (lengths differ by at most one, no lone card above a long row).
const rowLens = rects => { const m = new Map(); rects.forEach(q => m.set(Math.round(q.y), (m.get(Math.round(q.y)) || 0) + 1)); return [...m].sort((a, b) => a[0] - b[0]).map(([, k]) => k); };
const wide = { x: 0, y: 0, w: 1600, h: 560 };   // a zoomed-in level's card area in a 1440x900 window
// One arrow among six cards (proj_big's Cloud & CLI): was cli alone on a row above five; now two rows of three.
const six = ['Backend', 'cloud API', 'cloud_server', 'backend', 'anthropic', 'cli'];
assert.deepEqual(rowLens(place(six, [['cli', 'backend']], wide)), [3, 3]);
// A chain over four layers (http2-wrapper/source): was four rows, three of them one squashed card; now 3 + 3, no arrow up.
const src = ['agent', 'auto', 'client', 'incoming', 'index', 'utils'];
const srcEdges = [['index', 'auto'], ['auto', 'client'], ['client', 'agent'], ['client', 'utils'], ['client', 'incoming'], ['index', 'agent'], ['index', 'incoming'], ['auto', 'utils']];
const srcRects = place(src, srcEdges, wide), srcAt = new Map(src.map((id, i) => [id, srcRects[i]]));
assert.deepEqual(rowLens(srcRects), [3, 3]);
const back = srcEdges.filter(([s, t]) => { const a = srcAt.get(s), b = srcAt.get(t); assert.ok(a.y <= b.y + 1e-6, `${s} -> ${t} never points up`); return !(a.y < b.y - 1e-6 || a.x < b.x); });
assert.ok(back.length <= 1, 'at most one arrow points back along a row');
checkInside(srcRects, wide);
// Over random levels in that wide box, nearly every layout is balanced and crossings stay far under the reading-order grid.
{
  let bal = 0, cb = 0, ca = 0;
  for (let k = 0; k < 120; k++) {
    const n = 4 + Math.floor(rand() * 9), cards = Array.from({ length: n }, (_, i) => `c${i}`), perm = cards.slice().sort(() => rand() - 0.5), es = [], p = 0.08 + rand() * 0.3;
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) if (rand() < p) es.push([perm[i], perm[j]]);
    const rects = place(cards, es, wide), lens = rowLens(rects);
    if (Math.max(...lens) - Math.min(...lens) <= 1) bal++;
    cb += crossings(cards, grid(n, wide), es); ca += crossings(cards, rects, es);
  }
  console.log(`wide box: ${bal}/120 balanced, crossings ${cb} -> ${ca}`);
  assert.ok(bal >= 108, `balanced rows on at least 90% of levels (${bal}/120)`);
  assert.ok(ca < cb * 0.4, `crossings well under the reading-order grid (${cb} -> ${ca})`);
}
// Barycenter ordering: a, b, c import z, y, x; in reading order all three arrows cross, ordered none do.
{
  const ids3 = ['a', 'b', 'c', 'x', 'y', 'z'], es3 = [['a', 'z'], ['b', 'y'], ['c', 'x']];
  const tall = { x: 0, y: 0, w: 1600, h: 1000 }, g3 = grid(6, tall);
  assert.equal(crossings(ids3, g3, es3), 3, 'the reading-order grid crosses');
  assert.equal(crossings(ids3, place(ids3, es3, tall), es3), 0, 'barycenter order uncrosses');
  assert.equal(crossings(ids3, place(ids3, es3, wide), es3), 0, 'also in a wide box');
  assert.deepEqual(layers(ids3, es3).map(l => l.length), [3, 3]);
  const [top, bottom] = layers(ids3, es3);
  assert.deepEqual(bottom, top.map(s => es3.find(e => e[0] === s)[1]), 'each importer sits over what it imports');
}

console.log('layout.js ok');
