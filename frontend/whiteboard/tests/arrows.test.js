/*
Input: arrows.js loaded through module.exports
Output: exit code 0 and "arrows.js ok" when every check passes (node:assert throws otherwise)
Processing: A small tree (folder src holds a.py and b.py; folder lib holds c.py) checks that arrow ends climb to
  the visible card, self-loops are dropped, same-pair arrows merge with a count, and direction is kept. Then the
  router's pure parts: A->B / B->A pairs become one two-headed arrow with both labels, routes sharing a corridor get
  distinct lanes (and stay orthogonal), and every label is centred on its own arrow, never on a card's border (an
  arrow in a gap too narrow for its label puts it inside its start card, on its line carried on past the border).
Run: node frontend/whiteboard/tests/arrows.test.js
Changed by: Claude
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const { liftTo, merge, label, pairLabel, pairUp, assignLanes, distToPath, shortLabel, placeLabels, refitLabels } = require('../arrows.js');

const parents = { src: null, lib: null, 'a.py': 'src', 'b.py': 'src', 'c.py': 'lib', 'f': 'a.py' };
const parentOf = id => parents[id] ?? null;
const top = new Set(['src', 'lib']);

// Ends climb to the nearest visible ancestor (two levels up for the function f).
assert.equal(liftTo('f', parentOf, id => top.has(id)), 'src');
assert.equal(liftTo('c.py', parentOf, id => top.has(id)), 'lib');
assert.equal(liftTo('nowhere', parentOf, id => top.has(id)), null);
// A parent loop does not hang.
assert.equal(liftTo('x', id => (id === 'x' ? 'y' : 'x'), () => false), null);

const arrows = [
  { id: 1, source: 'a.py', target: 'c.py', type: 'import' },
  { id: 2, source: 'f', target: 'c.py', type: 'import' },
  { id: 3, from: 'b.py', to: 'lib', type: 'import' },
  { id: 4, source: 'a.py', target: 'b.py', type: 'import' },   // inside src: self-loop once lifted
  { id: 5, source: 'c.py', target: 'a.py', type: 'calls' },    // other direction
  { id: 6, source: 'ghost', target: 'a.py' },                  // unknown end: dropped
];
const out = merge(arrows, parentOf, top);
assert.equal(out.length, 2);
const [fwd, back] = out;
assert.deepEqual([fwd.s, fwd.t, fwd.count], ['src', 'lib', 3]);
assert.deepEqual(fwd.arrows.map(a => a.id), [1, 2, 3]);
assert.deepEqual([back.s, back.t, back.count], ['lib', 'src', 1]);
assert.equal(label(fwd), '3 imports');
assert.equal(label(back), '');               // one arrow: no count label

// One level down (inside src) the files are visible: the arrow between them is kept.
const inSrc = merge(arrows, parentOf, id => ['a.py', 'b.py', 'lib'].includes(id));
assert.ok(inSrc.some(g => g.s === 'a.py' && g.t === 'b.py' && g.count === 1));

// API routes keep their route labels.
const api = merge([
  { source: 'a.py', target: 'c.py', type: 'api', endpoint: 'svc:POST /charge' },
  { source: 'b.py', target: 'c.py', type: 'api', endpoint: 'svc:GET /status' },
], parentOf, top);
assert.equal(label(api[0]), '2 API routes');
assert.equal(label(merge([{ source: 'a.py', target: 'c.py', type: 'api', endpoint: 'svc:POST /charge' }], parentOf, top)[0]), 'POST /charge');
assert.equal(label({ first: { type: 'calls' }, count: 2, endpoints: [] }), '2 calls');

// ---- Two-way pairs: one line, heads at both ends, both labels; the busier (or preferred) one leads.
const paired = pairUp([
  { s: 'A', t: 'B', label: '3 calls', count: 3, ids: [1], detail: ['x'] },
  { s: 'C', t: 'A', label: 'reads', count: 1, ids: [2] },
  { s: 'B', t: 'A', label: '15 imports', count: 15, ids: [3], detail: ['y'] },
]);
assert.equal(paired.length, 2);
assert.deepEqual([paired[0].s, paired[0].t, paired[0].both, paired[0].label, paired[0].count], ['B', 'A', true, '15 imports · 3 calls back', 18]);
assert.deepEqual(paired[0].ids, [3, 1]);
assert.deepEqual(paired[0].detail, ['y', 'x']);
assert.equal(paired[0].back.label, '3 calls');
assert.equal(paired[1].both, undefined);           // C->A has no reverse: left as it is
const calmFirst = pairUp([{ s: 'A', t: 'B', label: '3 calls', count: 3, quiet: 0 }, { s: 'B', t: 'A', label: '15 imports', count: 15, quiet: 1 }], (a, b) => a.quiet - b.quiet);
assert.equal(calmFirst[0].label, '3 calls · 15 imports back');
assert.equal(pairUp([{ s: 'A', t: 'B', label: '14 imports', count: 14 }, { s: 'B', t: 'A', label: '8 imports', count: 8 }])[0].label, '14 imports · 8 back');
assert.equal(pairLabel('GET /x', 'reads'), 'GET /x · reads');
assert.equal(pairLabel('2 calls', ''), '2 calls');
assert.equal(pairUp([{ s: 'A', t: 'B', label: '', count: 1 }, { s: 'B', t: 'A', label: '2 calls', count: 2 }])[0].label, '2 calls');

// ---- Lanes: three routes sharing the corridor y=100 (and two sharing x=50 on the way in) are pulled apart.
const routes = [
  { pts: [[0, 0], [0, 100], [300, 100], [300, 200]] },
  { pts: [[50, 0], [50, 100], [300, 100], [300.04, 210]] },   // a hair off straight, as grid-snapped ends are
  { pts: [[50, -40], [50, 100], [200, 100], [200, 300]] },
  { pts: [[600, 0], [600, 300]] },                             // alone: untouched
];
assignLanes(routes, 10, { maxSpread: 100 });
const ys = routes.slice(0, 3).map(r => r.pts[1][1]);
assert.equal(new Set(ys).size, 3, 'parallel runs get distinct lanes');
assert.ok(ys.every(y => Math.abs(y - 100) <= 10.0001), 'lanes stay centred on the corridor');
const sortedYs = [...ys].sort((a, b) => a - b);
assert.ok(Math.abs(sortedYs[1] - sortedYs[0] - 10) < 1e-6 && Math.abs(sortedYs[2] - sortedYs[1] - 10) < 1e-6, 'lanes are `lane` apart');
assert.notEqual(routes[1].pts[0][0], routes[2].pts[0][0], 'the shared vertical x=50 is split too');
assert.deepEqual(routes[3].pts, [[600, 0], [600, 300]]);
for (const r of routes) for (let k = 1; k < r.pts.length; k++) {
  const [a, b] = [r.pts[k - 1], r.pts[k]];
  assert.ok(Math.abs(a[0] - b[0]) < 1e-9 || Math.abs(a[1] - b[1]) < 1e-9, 'every run stays horizontal or vertical');
}
// A narrow gap squeezes the lanes to fit (still distinct).
const tight = [{ pts: [[0, 0], [100, 0]] }, { pts: [[0, 0], [100, 0]] }, { pts: [[20, 0], [80, 0]] }];
assignLanes(tight, 10, { maxSpread: 6 });
assert.deepEqual(tight.map(r => r.pts[0][1]).sort((a, b) => a - b), [-3, 0, 3]);
// Runs that only touch end to end, or lie on different lines, are not a bundle.
const apart = [{ pts: [[0, 0], [100, 0]] }, { pts: [[100, 0], [200, 0]] }, { pts: [[0, 40], [100, 40]] }];
assignLanes(apart, 10);
assert.deepEqual(apart.map(r => r.pts[0][1]), [0, 0, 40]);
// Routes turning up take the upper lane, so a bundle does not cross itself.
const turn = [{ pts: [[0, 100], [100, 100], [100, 300]] }, { pts: [[0, 100], [100, 100], [100, -100]] }];
assignLanes(turn, 10);
assert.ok(turn[1].pts[0][1] < turn[0].pts[0][1]);

// ---- Labels lie on their own path, never beside it; a two-way label is one pill on one line, never stacked.
const cardsR = [{ x: 0, y: 0, w: 100, h: 60 }, { x: 160, y: 0, w: 100, h: 60 }, { x: 0, y: 200, w: 100, h: 60 }];
const paths = [
  [[100, 30], [160, 30]],                                  // short gap between two cards: 60 wide
  [[50, 60], [50, 200]],                                   // vertical between stacked cards
  [[210, 60], [210, 120], [400, 120], [400, 300]],
];
const items = [
  { pts: paths[0], text: '2 calls · 2 externals', rank: 3 },
  { pts: paths[1], text: 'health and project calls', rank: 2 },
  { pts: paths[2], text: 'POST /api/v1/recommendations', rank: 1 },
];
const { spots } = placeLabels(items, cardsR, 10, { overCards: true, paths });
spots.forEach((sp, i) => assert.ok(distToPath([sp.x, sp.y], items[i].pts) < 1e-6, `label ${i} sits on its own arrow`));
assert.equal(spots[0].lines, undefined);   // one line, never stacked
assert.ok(spots.every(sp => sp.shown));
// Even a label that cannot be shown keeps its spot on its own line.
const crowded = placeLabels([{ pts: [[0, 0], [10, 0]], text: 'a', rank: 2 }, { pts: [[0, 0], [10, 0]], text: 'b', rank: 1 }], [], 10, {});
assert.equal(crowded.spots[1].shown, false);
assert.ok(distToPath([crowded.spots[1].x, crowded.spots[1].y], [[0, 0], [10, 0]]) < 1e-6);
// A label prefers a spot that hides no other arrow's line.
const crossing = [[[0, 50], [300, 50]], [[60, 0], [60, 100]]];
const sp2 = placeLabels([{ pts: crossing[0], text: 'x', rank: 1 }], [], 10, { paths: crossing }).spots[0];
assert.ok(Math.abs(sp2.x - 60) > sp2.w / 2);
assert.equal(distToPath([3, 4], [[0, 0], [10, 0]]), 4);

// ---- Card titles (keepClear) are hard obstacles; no room means the short label, then hover only.
assert.equal(shortLabel('15 imports · 3 back'), '15 · 3');
assert.equal(shortLabel('3 calls'), '3');
assert.equal(shortLabel('POST /api/v1/recommendations'), 'POST…');
assert.equal(shortLabel('health and project calls'), 'health and project calls');
assert.equal(shortLabel('web module'), 'web module', 'a lone first word ("web…") says nothing: no short form');
assert.equal(shortLabel('4 calls · admits entries'), '4 · admits entries');
// The only free stretch of the line is short: the full label would have to sit on a card; the title band forbids the
// card's top, so the short label goes on the free stretch.
const tcard = { x: 100, y: 0, w: 200, h: 100 };
const tline = [[60, 20], [400, 20]];                       // runs over the card's title band, free 60..100 and 300..400
const tband = { x: 100, y: 0, w: 200, h: 40 };
const ts = placeLabels([{ pts: tline, text: '15 imports · 3 back', rank: 1 }], [tcard], 10, { overCards: true, keepClear: [tband] }).spots[0];
assert.equal(ts.shown, true);
assert.equal(ts.text, '15 · 3');
const tb = { x: ts.x - ts.w / 2, y: ts.y - ts.h / 2, w: ts.w, h: ts.h };
assert.ok(!(tb.x < tband.x + tband.w && tband.x < tb.x + tb.w && tb.y < tband.y + tband.h && tband.y < tb.y + tb.h), 'short label stays off the title');
// A label that fits off the cards keeps its full text.
assert.equal(placeLabels([{ pts: [[0, 200], [400, 200]], text: '15 imports · 3 back', rank: 1 }], [tcard], 10, { overCards: true, keepClear: [tband] }).spots[0].text, undefined);
// The fallback over a card body never touches its title band, not even a corner (it used to allow 15%).
const body = placeLabels([{ pts: [[110, 60], [290, 60]], text: '2 calls', rank: 1 }], [tcard], 10, { overCards: true, keepClear: [tband] }).spots[0];
assert.equal(body.shown, true);
assert.ok(body.y - body.h / 2 >= tband.y + tband.h, 'body label is under the title band');
// The same line 15 units higher would graze the title band: hover only.
assert.equal(placeLabels([{ pts: [[110, 45], [290, 45]], text: '2 calls', rank: 1 }], [tcard], 10, { overCards: true, keepClear: [tband] }).spots[0].shown, false);
// Every spot on the line is on a title: hover only, never drawn over the title.
const hov = placeLabels([{ pts: [[120, 20], [280, 20]], text: '15 imports · 3 back', rank: 1 }], [tcard], 10, { overCards: true, keepClear: [tband] }).spots[0];
assert.equal(hov.shown, false);
assert.ok(distToPath([hov.x, hov.y], [[120, 20], [280, 20]]) < 1e-6);

// ---- No label on a card's border. An arrow in a gap narrower than its label (two cards stacked 10 apart, the label
// 14 tall) used to put the label half on each card's edge: it now goes inside the card the arrow starts from, on the
// arrow's own line carried on past the border, clear of the border and of that card's title.
const upper = { x: 0, y: 0, w: 200, h: 100 }, lower = { x: 0, y: 110, w: 200, h: 100 };
const bands = [{ x: 0, y: 0, w: 200, h: 40 }, { x: 0, y: 110, w: 200, h: 40 }];
const gapLine = [[100, 100], [100, 110]];
const inGap = placeLabels([{ pts: gapLine, text: '2 imports', rank: 1 }], [upper, lower], 10, { overCards: true, keepClear: bands }).spots[0];
const gb = { x: inGap.x - inGap.w / 2, y: inGap.y - inGap.h / 2, w: inGap.w, h: inGap.h };
const crossesEdge = r => { const ov = gb.x < r.x + r.w && r.x < gb.x + gb.w && gb.y < r.y + r.h && r.y < gb.y + gb.h; const inside = gb.x >= r.x && gb.y >= r.y && gb.x + gb.w <= r.x + r.w && gb.y + gb.h <= r.y + r.h; return ov && !inside; };
assert.equal(inGap.shown, true);
assert.ok(!crossesEdge(upper) && !crossesEdge(lower), `label off both borders: ${JSON.stringify(gb)}`);
assert.ok(gb.y + gb.h <= upper.y + upper.h - 3 && gb.y >= 40, 'inside the upper card (it starts there), under its title');
assert.equal(inGap.x, 100, 'on the arrow\'s own line');
// Off the cards, a label keeps gap (3 at font 10) clear of a card: a run whose only spot touches a card edge is not used.
const graze = placeLabels([{ pts: [[0, 120], [300, 120]], text: 'x', rank: 1 }], [{ x: 0, y: 0, w: 300, h: 111 }], 10, {}).spots[0];
assert.equal(graze.shown, false, 'a spot 2 off the card edge is too close');
// Nothing inside either card is free (both all title): the old last resort, never a title.
const allTitle = placeLabels([{ pts: gapLine, text: '2 imports', rank: 1 }], [upper, lower], 10, { overCards: true, keepClear: [upper, lower] }).spots[0];
assert.equal(allTitle.shown, false);

// Zoomed in, a card's chips and title move under a label placed at fit zoom (refitLabels): it moves along its own line
// to the nearest spot clear of titles, chips, kept labels and card borders, else hides; a clear label stays put.
const rcard = { x: 0, y: 0, w: 300, h: 150 }, chip = { x: 10, y: 120, w: 120, h: 20 }, rtitle = { x: 10, y: 10, w: 200, h: 30 };
const vline = []; for (let y = 10; y <= 250; y += 10) vline.push([60, y]); // a vertical arrow out of the card's bottom
const onChip = { x: 60, y: 130, w: 60, h: 14, gap: 2, cands: vline.slice().sort((p, q) => Math.abs(p[1] - 130) - Math.abs(q[1] - 130)) };
const stay = { x: 200, y: 80, w: 60, h: 14, gap: 2, cands: [] };
const [moved, kept] = refitLabels([onChip, stay], [chip, rtitle], { cards: [rcard] });
assert.deepEqual(kept, { x: 200, y: 80, shown: true, moved: false }, 'clear of titles and chips: stays');
assert.equal(moved.shown, true); assert.equal(moved.moved, true); assert.equal(moved.x, 60, 'on its own line');
const mb = { x: moved.x - 30, y: moved.y - 7, w: 60, h: 14 };
const over = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
assert.ok(!over(mb, chip) && !over(mb, rtitle), `off chip and title: ${JSON.stringify(mb)}`);
const inside = mb.x >= 2 && mb.y >= 2 && mb.x + mb.w <= 298 && mb.y + mb.h <= 148, off = mb.y >= 152 || mb.y + mb.h <= -2;
assert.ok(inside || off, 'never on the card border');
assert.equal(moved.y, 110, 'nearest free spot: just above the chip, inside the card');
// Card text (soft) is avoided when another spot is free: the same label then goes below the card.
const [soft1] = refitLabels([onChip], [chip, rtitle], { cards: [rcard], soft: [{ x: 10, y: 50, w: 200, h: 65 }] });
assert.ok(soft1.y - 7 >= 152, `below the card when its body text is taken: ${soft1.y}`);
// Two labels wanting the same spot: the busier (first) gets it, the second takes the next free one.
const [a1, a2] = refitLabels([onChip, { ...onChip }], [chip, rtitle], { cards: [rcard] });
assert.ok(!over({ x: a1.x - 30, y: a1.y - 7, w: 60, h: 14 }, { x: a2.x - 30, y: a2.y - 7, w: 60, h: 14 }), 'no two labels overlap');
// A kept label is never pushed: a moving one avoids it.
const [k1, m1] = refitLabels([{ x: 60, y: 100, w: 60, h: 14, cands: [] }, onChip], [chip, rtitle], { cards: [rcard] });
assert.equal(k1.moved, false); assert.ok(!over({ x: m1.x - 30, y: m1.y - 7, w: 60, h: 14 }, { x: 30, y: 93, w: 60, h: 14 }));
// No free spot anywhere on its line: hidden (shown on hover), left where it was; candidates are only asked for then.
let asked = 0;
const [gone] = refitLabels([{ x: 60, y: 130, w: 60, h: 14, cands: () => { asked++; return [[60, 130], [60, 25], [60, 150]]; } }], [chip, rtitle], { cards: [rcard] });
assert.deepEqual(gone, { x: 60, y: 150, shown: false, moved: true }, 'only spot clear of chip and title is on the border: hidden, shown there on hover'); assert.equal(asked, 1);
const [none2] = refitLabels([{ x: 60, y: 130, w: 60, h: 14, cands: [[60, 130]] }], [chip, rtitle], { cards: [rcard] });
assert.deepEqual(none2, { x: 60, y: 130, shown: false, moved: false }, 'nowhere clear: hidden where it was');
refitLabels([{ x: 200, y: 80, w: 60, h: 14, cands: () => { asked++; return []; } }], [chip, rtitle], { cards: [rcard] });
assert.equal(asked, 1, 'a label that stays never samples its line');
// A label already shown on hover only stays hidden; it moves only off a title or chip, and takes no shown label's room.
const [hv, after] = refitLabels([{ ...onChip, hover: true }, { ...onChip }], [chip, rtitle], { cards: [rcard] });
assert.deepEqual(hv, { x: 60, y: 110, shown: false, moved: true }); assert.deepEqual(after, { x: 60, y: 110, shown: true, moved: true });
assert.deepEqual(refitLabels([{ ...stay, hover: true }], [chip, rtitle], {})[0], { x: 200, y: 80, shown: false, moved: false });
let measured = 0;
refitLabels([stay], [chip, rtitle], { cards: () => { measured++; return [rcard]; }, soft: () => { measured++; return []; } });
assert.equal(measured, 0, 'cards and card text are measured only when a label has to move');
assert.equal(refitLabels([onChip], [chip, rtitle], { cards: () => [rcard], soft: () => [] })[0].y, 110);

console.log('arrows.js ok');
