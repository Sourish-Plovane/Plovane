/*
Input: zoom-blend.js loaded through module.exports
Output: exit code 0 and "zoom-blend.js ok" when every check passes (node:assert throws otherwise)
Processing: The level-change blend's maths: easing ends and symmetry; containMap puts a level inside its card (centred,
  or from the top for code); innerCam/outerCam keep both layers drawn as one world and undo each other; compose chains
  levels; camLerp starts and ends on its cameras, zooms on a log scale and moves the followed point in a straight line;
  pathAnchor follows the zoom's fixed point (nothing swept off screen); textGuard hides text under 11px on screen;
  flipFrom/flipCss start a card on its tile and end at home with no scale; zoomProgress follows the wheel; the schedule
  never leaves a frame blank (some layer is drawn at full strength at every moment) and hands tiles over to cards with
  no dip; run() drives the parts to the end and clears what it set.
Run: node frontend/whiteboard/tests/zoom-blend.test.js
Changed by: Claude
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const B = require('../zoom-blend.js');

const near = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) <= eps, `${a} != ${b}`);
const camNear = (a, b, eps = 1e-6) => { near(a.x, b.x, eps); near(a.y, b.y, eps); near(a.scale, b.scale, eps); };
const screen = (cam, p) => ({ x: cam.x + p.x * cam.scale, y: cam.y + p.y * cam.scale });

// Easing: ends fixed, symmetric, monotone; win clamps.
near(B.ease(0), 0); near(B.ease(1), 1); near(B.ease(0.5), 0.5);
for (let t = 0; t <= 1; t += 0.05) near(B.ease(t) + B.ease(1 - t), 1, 1e-9);
for (let t = 0; t < 1; t += 0.01) assert.ok(B.ease(t + 0.01) >= B.ease(t));
assert.equal(B.win(-1, 0.2, 0.5), 0); assert.equal(B.win(2, 0.2, 0.5), 1); near(B.win(0.35, 0.2, 0.5), 0.5);

// containMap: a 1600x900 level inside a 200x300 card is as wide as the card, centred vertically.
const card = { x: 100, y: 50, w: 200, h: 300 }, F = { w: 1600, h: 900 };
const m = B.containMap(card, F);
near(m.k, 200 / 1600); near(m.ox, 100); near(m.oy, 50 + (300 - 900 * m.k) / 2);
// inside a wide card it is as tall as the card, centred across
const wide = B.containMap({ x: 0, y: 0, w: 1000, h: 100 }, F);
near(wide.k, 100 / 900); near(wide.oy, 0); near(wide.ox, (1000 - 1600 * wide.k) / 2);
// a code page: as wide as the card, from its top
const top = B.containMap(card, { w: 1600, h: 6000 }, true);
near(top.k, 200 / 1600); near(top.ox, 100); near(top.oy, 50);

// innerCam: a point of the inner level is drawn where the outer level draws its mapped point; outerCam undoes it.
const cam = { x: -40, y: 25, scale: 0.8 };
const inner = B.innerCam(cam, m), p = { x: 400, y: 300 };
const viaOuter = screen(cam, { x: m.ox + p.x * m.k, y: m.oy + p.y * m.k });
const viaInner = screen(inner, p);
near(viaOuter.x, viaInner.x); near(viaOuter.y, viaInner.y);
camNear(B.outerCam(inner, m), cam);
// the inner frame's corners land on the card's contained box
const c0 = screen(inner, { x: 0, y: 0 }), c1 = screen(inner, { x: F.w, y: F.h });
near(c0.x, cam.x + m.ox * cam.scale); near(c1.x - c0.x, card.w * cam.scale);

// compose: two levels deep equals mapping twice.
const m2 = B.containMap({ x: 300, y: 200, w: 400, h: 250 }, F);
const both = B.compose(m, m2), q = { x: 123, y: 456 };
const once = { x: m2.ox + q.x * m2.k, y: m2.oy + q.y * m2.k }, twice = { x: m.ox + once.x * m.k, y: m.oy + once.y * m.k };
near(both.ox + q.x * both.k, twice.x); near(both.oy + q.y * both.k, twice.y);

// camLerp: starts and ends on its cameras; the zoom is geometric; the followed point moves in a straight line.
const a = { x: 10, y: 20, scale: 0.1 }, b = { x: -300, y: -100, scale: 1.6 }, anchor = { x: 800, y: 450 };
camNear(B.camLerp(a, b, 0, anchor), a); camNear(B.camLerp(a, b, 1, anchor), b, 1e-9);
near(B.camLerp(a, b, 0.5, anchor).scale, Math.sqrt(a.scale * b.scale));
const s0 = screen(a, anchor), s1 = screen(b, anchor);
for (const e of [0.25, 0.5, 0.75]) {
  const sp = screen(B.camLerp(a, b, e, anchor), anchor);
  near(sp.x, s0.x + (s1.x - s0.x) * e, 1e-6); near(sp.y, s0.y + (s1.y - s0.y) * e, 1e-6);
}
// Continuity: with 60 frames over the blend no frame moves the followed point more than 3x the mean step.
{
  const steps = []; let prev = screen(a, anchor);
  for (let i = 1; i <= 60; i++) { const sp = screen(B.camLerp(a, b, B.ease(i / 60), anchor), anchor); steps.push(Math.hypot(sp.x - prev.x, sp.y - prev.y)); prev = sp; }
  const mean = steps.reduce((x, y) => x + y) / steps.length;
  assert.ok(Math.max(...steps) < mean * 3, 'no jump along the path');
}

// pathAnchor: going back out from deep inside a card to the fitted level, the followed point is the zoom's fixed point,
// on screen; every point then moves straight toward or away from it (nothing is swept off screen and back).
{
  const view = { w: 1440, h: 800 }, inside = { x: -2500, y: -3000, scale: 11 }, fitted = { x: 300, y: 100, scale: 0.8 };
  const c = B.pathAnchor(inside, fitted, { x: 700, y: 400 }, view), s = screen(inside, c);
  near(s.x, screen(fitted, c).x, 1e-6); near(s.y, screen(fitted, c).y, 1e-6);
  assert.ok(s.x >= 0 && s.x <= view.w && s.y >= 0 && s.y <= view.h, 'the fixed point is on screen');
  for (const e of [0.1, 0.3, 0.5, 0.7, 0.9]) { const sp = screen(B.camLerp(inside, fitted, e, c), c); near(sp.x, s.x, 1e-6); near(sp.y, s.y, 1e-6); }
  // a point on screen at the start stays on the same side of the fixed point and only moves toward it (no sweep)
  const p0 = { x: (700 - inside.x) / inside.scale, y: (400 - inside.y) / inside.scale };
  let prev = screen(inside, p0);
  for (let i = 1; i <= 20; i++) {
    const sp = screen(B.camLerp(inside, fitted, B.ease(i / 20), c), p0);
    assert.ok(Math.hypot(sp.x - s.x, sp.y - s.y) <= Math.hypot(prev.x - s.x, prev.y - s.y) + 1e-9, 'moves toward the fixed point');
    assert.ok(Math.sign(sp.x - s.x) === Math.sign(prev.x - s.x) || Math.abs(sp.x - s.x) < 1e-9, 'never crosses it');
    prev = sp;
  }
  // fallbacks: no view, hardly any zoom, or the fixed point off screen
  const fb = { x: 1, y: 2 };
  assert.equal(B.pathAnchor(inside, fitted, fb, null), fb);
  assert.equal(B.pathAnchor(fitted, { ...fitted, x: 900, scale: 0.82 }, fb, view), fb);
  assert.equal(B.pathAnchor({ x: 0, y: 0, scale: 1 }, { x: -5000, y: 0, scale: 2 }, fb, view), fb);
}

// textGuard: text drawn under MIN_TEXT px on screen (font size x the part's drawn scale) is hidden, shown again once
// readable, and parts faded out are not measured.
{
  const fonts = new Map(); globalThis.getComputedStyle = el => ({ fontSize: `${fonts.get(el)}px` });
  let drawn = 100;
  const small = { style: { visibility: '' } }, big = { style: { visibility: 'inherit' } };
  fonts.set(small, 12); fonts.set(big, 30);
  const partEl = { offsetWidth: 100, getBoundingClientRect: () => ({ width: drawn }) };
  const list = [{ el: partEl, part: { w: [0, 0.5, 1] }, texts: [{ el: small, vis: '', hid: false }, { el: big, vis: 'inherit', hid: false }] }];
  B.textGuard(list, 1); assert.equal(small.style.visibility, ''); assert.equal(big.style.visibility, 'inherit');
  drawn = 50; B.textGuard(list, 1); // 6px and 15px on screen
  assert.equal(small.style.visibility, 'hidden'); assert.equal(big.style.visibility, 'inherit');
  drawn = 20; B.textGuard(list, 0); assert.equal(big.style.visibility, 'inherit', 'a faded-out part is skipped');
  drawn = 100; B.textGuard(list, 1); assert.equal(small.style.visibility, '', 'readable again: shown as before');
  delete globalThis.getComputedStyle;
}

// flip: at 0 the card is drawn over its tile (centre and size inside it), at 1 at home with no transform left.
const tile = { x: 10, y: 10, w: 60, h: 30 }, home = { x: 200, y: 400, w: 300, h: 200 };
const f = B.flipFrom(tile, home);
near(f.dx, 40 - 350); near(f.dy, 25 - 500); near(f.s, Math.min(60 / 300, 30 / 200));
assert.ok(home.w * f.s <= tile.w + 1e-9 && home.h * f.s <= tile.h + 1e-9, 'fits inside its tile');
assert.equal(B.flipCss(f, 1), 'translate(0.00px,0.00px) scale(1.0000)');
assert.match(B.flipCss(f, 0), /^translate\(-310\.00px,-475\.00px\) scale\(0\.1500\)$/);

// zoomProgress: none at the scale the level was left, all of it after zooming out by OUT_SPAN, never past 0..1.
near(B.zoomProgress(1, 1), 0); near(B.zoomProgress(1, Math.exp(-B.OUT_SPAN)), 1); near(B.zoomProgress(1, 2), 0); near(B.zoomProgress(1, 0.01), 1);
assert.ok(B.zoomProgress(1, 0.8) > 0 && B.zoomProgress(1, 0.8) < 1);

// Schedule: never a blank frame; tiles hand over to cards without a dip; titles go before the new level is fully in.
const at = (w, p) => B.opacityAt(w, p);
const IN = B.schedule('in'), OUT = B.schedule('out');
for (let p = 0; p <= 1.0001; p += 0.01) {
  // going in: the old level (ghost) or the new frame is drawn at >= 0.9
  assert.ok(Math.max(at(IN.ghost, p), at(IN.liveFrame, p)) >= 0.9, `in: something drawn at p=${p}`);
  // tile -> card hand-over: together never under 1 (no see-through dip)
  assert.ok(at(IN.liveTiled, p) + at(IN.ghostTiles, p) >= 0.99, `in: tile hand-over at p=${p}`);
  // going out: the old level's frame or the parent around it is drawn
  assert.ok(Math.max(at(OUT.ghostFrame, p), at(OUT.liveOther, p)) >= 0.9, `out: something drawn at p=${p}`);
  assert.ok(at(OUT.ghostTiled, p) + at(OUT.liveTiles, p) >= 0.99, `out: card -> tile hand-over at p=${p}`);
}
for (const [k, w] of Object.entries(IN)) { assert.equal(at(w, 0), w[2] ? 0 : 1, `in ${k} starts`); assert.equal(at(w, 1), w[2] ? 1 : 0, `in ${k} ends`); }
for (const [k, w] of Object.entries(OUT)) { assert.equal(at(w, 0), w[2] ? 0 : 1, `out ${k} starts`); assert.equal(at(w, 1), w[2] ? 1 : 0, `out ${k} ends`); }
assert.ok(IN.ghostHead[1] <= IN.liveFrame[1], 'the old title is gone before the new frame is fully in');
assert.ok(OUT.liveHead[0] >= OUT.ghostFrame[0], 'the card title comes back as the old level leaves');

// run(): drives parts and the camera with a fake clock, ends on `to`, clears inline styles, calls onEnd once.
(async () => {
  let t = 0; const queue = [];
  globalThis.performance = { now: () => t };
  globalThis.requestAnimationFrame = fn => { queue.push(fn); return queue.length; };
  const el = () => ({ style: { opacity: '', transform: '', transformOrigin: '' } });
  const fade = el(), move = el(), cams = []; let ended = 0;
  const r = B.run({ dur: 400, from: a, to: b, anchor, setCamera: c => cams.push(c), onEnd: () => ended++,
    parts: [{ el: fade, w: [0, 0.5, 1] }, { el: move, w: [0, 1, 0], flip: f, origin: '10px 20px' }] });
  assert.equal(fade.style.opacity, '0'); assert.equal(move.style.transformOrigin, '10px 20px'); camNear(cams[0], a);
  assert.equal(move.style.transform, B.flipCss(f, 0));
  // first frame starts the clock (the redraw before it does not count)
  t = 500; queue.shift()(); assert.ok(r.active());
  t = 650; queue.shift()(); assert.ok(r.active()); assert.ok(+fade.style.opacity > 0.5 && +fade.style.opacity < 1);
  t = 900; queue.shift()(); assert.ok(!r.active()); assert.equal(ended, 1);
  camNear(cams[cams.length - 1], b, 1e-9);
  assert.equal(fade.style.opacity, ''); assert.equal(move.style.transform, ''); assert.equal(move.style.transformOrigin, '');
  r.finish(); assert.equal(ended, 1, 'finish after the end does nothing');
  // follow mode: no camera moves, progress() ends it early; finish() jumps to the end
  let prog = 0; const g = el(); let ended2 = 0;
  const r2 = B.run({ dur: 400, from: a, to: null, setCamera: () => assert.fail('the wheel owns the camera'), progress: () => prog, onEnd: () => ended2++, parts: [{ el: g, w: [0, 0.5, 0] }] });
  t = 1000; queue.shift()(); t = 1010; prog = 0.6; queue.shift()(); assert.ok(r2.active()); assert.equal(g.style.opacity, '0');
  prog = 1; t = 1020; queue.shift()(); assert.equal(ended2, 1);
  const r3 = B.run({ dur: 400, from: a, to: b, anchor, setCamera: () => {}, onEnd: () => ended2++, parts: [] });
  r3.finish(); assert.equal(ended2, 2); assert.ok(!r3.active());
  console.log('zoom-blend.js ok');
})().catch(e => { console.error(e); process.exit(1); });
