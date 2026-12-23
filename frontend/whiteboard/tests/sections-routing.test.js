/*
Input: sections.js (with arrows.js) run in a node:vm context with a fake window and document
Output: exit code 0 and "sections routing ok" when every check passes (node:assert throws otherwise)
Processing: The arrows of exponotif's "How it fits together" (two rows of three cards, laid out as at 1440x900) take
  short routes with few bends: Android module -> FCM / APNs turns at most twice instead of detouring round to FCM's
  top, JS API -> Expo at most twice; no two arrows end at the same point of a card or share a run of a corridor; every
  run is straight (no kinks from grid lines a hair apart). A folder list line cut in the middle (cutToFit) keeps the
  longest start that fits and puts one "…" right against the kept end.
Run: node frontend/whiteboard/tests/sections-routing.test.js
Changed by: Claude
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'sections.js'), 'utf8');

// Input: none  Output: window.PlovaneSections  Processing: Load sections.js on a fake page whose fitted zoom is about 0.83.
function load() {
  const window = { PlovaneArrows: require(path.join(__dirname, '..', 'arrows.js')), PlovaneWhiteboard: { items: new Map(), room: () => ({ w: 1330, h: 500 }) } };
  const context = { window, requestAnimationFrame: () => 0, document: { getElementById: () => null, addEventListener() {}, querySelectorAll: () => [] } };
  vm.createContext(context);
  vm.runInContext(SRC, context);
  return window.PlovaneSections;
}

// exponotif's diagram as drawn at 1440x900 (board units): JS API, Android module, Expo over Web module, iOS module, FCM / APNs.
const W = 163.2, H = 90.2;
const rects = {
  js: { x: 194.6, y: 164.9, w: W, h: H }, android: { x: 718.4, y: 164.9, w: W, h: H }, expo: { x: 1242.2, y: 164.9, w: W, h: H },
  web: { x: 194.6, y: 322.2, w: W, h: H }, ios: { x: 718.4, y: 322.2, w: W, h: H }, fcm: { x: 1242.2, y: 322.2, w: W, h: H },
};
const pairs = [['js', 'web'], ['js', 'android'], ['js', 'ios'], ['js', 'expo'], ['android', 'fcm'], ['ios', 'fcm'], ['expo', 'fcm']];
const edges = pairs.map(([s, t]) => ({ s, t, cls: 'wb-arrow', tag: `data-source="${s}" data-target="${t}"`, label: `${s} to ${t}`, count: 1 }));
const frame = { x: 0, y: 0, w: 1600, h: 600 };
const header = { x: 20, y: 110, w: 1560, h: 40, frame: { x: 20, y: 110, w: 1560, h: 480 } };

const S = load();
const svg = S.arrows(edges, id => rects[id], frame, [header]);
// Input: d (string: an SVG path)  Output: number[][] (the corners and ends)  Processing: The M/L points and Q corners.
const points = d => [...d.matchAll(/([MLQ]) ([-\d.]+) ([-\d.]+)(?: ([-\d.]+) ([-\d.]+))?/g)].map(m => [+m[2], +m[3], m[1]])
const routes = Object.fromEntries([...svg.matchAll(/<path class="[^"]*routed[^"]*" data-source="(\w+)" data-target="(\w+)" d="([^"]+)"/g)].map(m => [`${m[1]}>${m[2]}`, m[3]]));
assert.equal(Object.keys(routes).length, 7, `every arrow is routed: ${Object.keys(routes)}`);
const bends = d => (d.match(/Q/g) || []).length;
assert.ok(bends(routes['android>fcm']) <= 2, `Android module -> FCM / APNs turns at most twice: ${routes['android>fcm']}`);
assert.ok(bends(routes['js>expo']) <= 2, `JS API -> Expo turns at most twice: ${routes['js>expo']}`);
for (const k of ['js>web', 'js>android', 'ios>fcm', 'expo>fcm']) assert.equal(bends(routes[k]), 0, `${k} is a straight line: ${routes[k]}`);

// Every run between corners is level or upright (no kink from two grid lines a hair apart).
for (const [k, d] of Object.entries(routes)) {
  const ls = [...d.matchAll(/L ([-\d.]+) ([-\d.]+)/g)].map(m => [+m[1], +m[2]]);
  const starts = [...d.matchAll(/(?:M|Q [-\d.]+ [-\d.]+) ([-\d.]+) ([-\d.]+)/g)].map(m => [+m[1], +m[2]]);
  ls.forEach((p, i) => { const a = starts[i]; assert.ok(Math.abs(a[0] - p[0]) < 0.15 || Math.abs(a[1] - p[1]) < 0.15, `${k} run ${i} is straight: ${d}`) });
}

// No two arrows end at the same point of a card (two heads on one door read as one arrow).
const ends = Object.entries(routes).map(([k, d]) => [k, points(d).at(-1)]);
for (let i = 0; i < ends.length; i++) for (let j = i + 1; j < ends.length; j++) {
  const [a, p] = ends[i], [b, q] = ends[j];
  assert.ok(Math.hypot(p[0] - q[0], p[1] - q[1]) > 5, `${a} and ${b} end at different points`);
}

// No two arrows share a run of a corridor (parallel, under 2 units apart, overlapping over 20).
const runs = Object.entries(routes).flatMap(([k, d]) => {
  const pts = points(d).map(p => p[2] === 'Q' ? null : p).filter(Boolean), out = [];
  for (let i = 1; i < pts.length; i++) out.push({ k, a: pts[i - 1], b: pts[i] });
  return out;
});
for (let i = 0; i < runs.length; i++) for (let j = i + 1; j < runs.length; j++) {
  const s = runs[i], t = runs[j];
  if (s.k === t.k) continue;
  for (const ax of [0, 1]) {
    const o = 1 - ax, flat = r => Math.abs(r.a[o] - r.b[o]) < 0.5;
    if (!flat(s) || !flat(t) || Math.abs(s.a[o] - t.a[o]) >= 2) continue;
    const ov = Math.min(Math.max(s.a[ax], s.b[ax]), Math.max(t.a[ax], t.b[ax])) - Math.max(Math.min(s.a[ax], s.b[ax]), Math.min(t.a[ax], t.b[ax]));
    assert.ok(ov <= 20, `${s.k} and ${t.k} share ${ov.toFixed(0)} units of corridor`);
  }
}

// A cut list line: the longest start that fits, one "…" right against the kept end; a line that fits is left whole.
{
  const measure = t => t.length * 10;
  assert.equal(S.cutToFit('cancelAllScheduledNotifications', 130, measure), 'cancelAllSch…');
  assert.equal(S.cutToFit('cancelAll', 130, measure), 'cancelAll');
  assert.equal(S.cutToFit('Registration & ', 130, measure), 'Registration…', 'no space left before the "…"');
  assert.equal(S.cutToFit('cancelAllScheduled', 5, measure), '…');
}

console.log('sections routing ok');
