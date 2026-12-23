/*
Input: share.js run in a node:vm context with a fake window and no document (only its pure parts are defined)
Output: exit code 0 and "share.js ok" when every check passes (node:assert throws otherwise)
Processing: keepPlaced keeps every card already drawn where it was and puts new ones in free spots (a gone card's
  spot first, then the grid, then a new row, scaled to fit); anchorFor turns a pointer into a card and a spot in it;
  cursorAt draws a cursor only on the same level, on that card wherever it is laid out here; levelPath; moreText.
Run: node frontend/whiteboard/tests/share.test.js
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'share.js'), 'utf8');
const window = {};
vm.runInContext(SRC, vm.createContext({ window }));
const core = window.PlovaneShareCore;
// Objects made inside the vm have another realm's prototypes: compare them as JSON.
const same = (a, b, msg) => assert.equal(JSON.stringify(a), JSON.stringify(b), msg);
assert.ok(core && typeof core.keepPlaced === 'function', 'pure parts exported without a page');
assert.equal(window.PlovaneShare, undefined, 'no page code runs without a document');

const cell = (x, y) => ({ x, y, w: 100, h: 60 });
const box = { x: 0, y: 0, w: 500, h: 300 };
// A 2x2 grid with one hole (bottom right).
const old = { a: cell(0, 0), b: cell(150, 0), c: cell(0, 100), d: cell(150, 100) };

// Same cards: nothing moves (order of ids does not matter).
same(core.keepPlaced(['d', 'a', 'c', 'b'], old, box), [old.d, old.a, old.c, old.b]);

// One new card: the old ones keep their exact places; the new one does not overlap any of them.
{
  const out = core.keepPlaced(['a', 'b', 'c', 'd', 'n'], old, box);
  same(out.slice(0, 4), [old.a, old.b, old.c, old.d]);
  const n = out[4];
  assert.ok(out.slice(0, 4).every(c => !core.overlap(c, n)), 'new card lands in free space');
  assert.equal(n.w, 100); assert.equal(n.h, 60);
  assert.ok(n.y + n.h <= box.y + box.h + 1, 'inside the box');
}

// A card is gone and another is new: the new one takes the gone card's spot; the rest do not move.
{
  const out = core.keepPlaced(['a', 'c', 'd', 'n'], old, box);
  same(out.slice(0, 3), [old.a, old.c, old.d]);
  same(out[3], old.b);
}

// A full grid and more new cards than free spots: a new row; when it leaves the box, all scale down together and
// keep their arrangement (same order left to right and top to bottom, no overlaps).
{
  const full = { a: cell(0, 0), b: cell(150, 0), c: cell(0, 100), d: cell(150, 100) };
  const tight = { x: 0, y: 0, w: 300, h: 170 };
  const out = core.keepPlaced(['a', 'b', 'c', 'd', 'n1', 'n2'], full, tight);
  for (let i = 0; i < out.length; i++) for (let j = i + 1; j < out.length; j++) assert.ok(!core.overlap(out[i], out[j]), `no overlap ${i} ${j}`);
  assert.ok(Math.max(...out.map(c => c.y + c.h)) <= tight.y + tight.h + 1, 'scaled to fit the box');
  assert.ok(out[0].x < out[1].x && out[0].y === out[1].y && out[2].y > out[0].y, 'arrangement kept');
  assert.ok(out[4].y > out[2].y, 'new cards go below');
}

// No cards known yet at all: still returns one cell per id.
assert.equal(core.keepPlaced(['x'], { a: cell(0, 0) }, box).length, 1);

// anchorFor: inside a card gives 0..1; outside, the nearest card with a spot beyond its edge.
{
  const cards = [{ id: 'a', rect: { left: 100, top: 100, width: 200, height: 100 } },
                 { id: 'b', rect: { left: 400, top: 100, width: 100, height: 100 } }];
  same(core.anchorFor({ x: 150, y: 125 }, cards), { block: 'a', fx: 0.25, fy: 0.25 });
  same(core.anchorFor({ x: 520, y: 150 }, cards), { block: 'b', fx: 1.2, fy: 0.5 });
  // A small card on top of a big one (a tile inside a card): the small one wins.
  const nested = [{ id: 'big', rect: { left: 0, top: 0, width: 400, height: 400 } }, { id: 'tile', rect: { left: 100, top: 100, width: 50, height: 50 } }];
  assert.equal(core.anchorFor({ x: 110, y: 110 }, nested).block, 'tile');
  assert.equal(core.anchorFor({ x: 1, y: 1 }, []), null);
}

// cursorAt: the same spot of the same card, however big or wherever that card is drawn here.
{
  const cur = { level: 'svc', block: 'a', fx: 0.25, fy: 0.5 };
  same(core.cursorAt(cur, 'svc', { left: 10, top: 20, width: 400, height: 80 }), { x: 110, y: 60 });
  assert.equal(core.cursorAt(cur, '', { left: 10, top: 20, width: 400, height: 80 }), null, 'other level: not drawn');
  assert.equal(core.cursorAt(cur, 'svc', null), null, 'card not on screen: not drawn');
  assert.equal(core.cursorAt({ x: 5, y: 9 }, '', { left: 0, top: 0, width: 9, height: 9 }), null, 'old raw x/y cursors are ignored');
}

// levelPath and moreText.
assert.equal(core.levelPath(null, {}), '');
assert.equal(core.levelPath('pay', { pay: { parent: 'svc' }, svc: { parent: null } }), 'svc/pay');
assert.equal(core.levelPath('a', { a: { parent: 'b' }, b: { parent: 'a' } }), 'b/a', 'a parent loop ends');
assert.equal(core.moreText(5, 1), '+4');
assert.equal(core.moreText(2, 3), '');

console.log('share.js ok');

// moveRoom: the same arrangement in a wider room (a section widened for one more card); same room: unchanged.
{
  const cells = { a: { x: 10, y: 10, w: 100, h: 50 }, b: { x: 210, y: 10, w: 100, h: 50 } };
  same(core.moveRoom(cells, { x: 10, y: 10, w: 300, h: 100 }, { x: 10, y: 10, w: 300, h: 100 }), cells);
  const wide = core.moveRoom(cells, { x: 10, y: 10, w: 300, h: 100 }, { x: 10, y: 10, w: 600, h: 100 });
  same(wide.a, { x: 10, y: 10, w: 200, h: 50 }); same(wide.b, { x: 410, y: 10, w: 200, h: 50 });
  console.log('share.js moveRoom ok');
}

// A centred last row (its cards off the other rows' columns) with room on its right: the new card goes there, nothing shrinks.
{
  const rows = { a: cell(0, 0), b: cell(150, 0), c: cell(300, 0), d: cell(75, 100), e: cell(225, 100) };
  const out = core.keepPlaced(['a', 'b', 'c', 'd', 'e', 'n'], rows, { x: 0, y: 0, w: 500, h: 170 });
  same(out.slice(0, 5), [rows.a, rows.b, rows.c, rows.d, rows.e]);
  same(out[5], { x: 375, y: 100, w: 100, h: 60 });
  console.log('share.js end-of-row ok');
}
