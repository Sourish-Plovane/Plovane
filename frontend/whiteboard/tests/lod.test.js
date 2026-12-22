/*
Input: lod.js and arrows.js loaded through module.exports
Output: exit code 0 and "lod.js ok" when every check passes (node:assert throws otherwise)
Processing: Text shows from 11px on screen and, once hidden, comes back only at 12px; a tile steps full -> title ->
  block as it shrinks (a card stops at title) and does not flip back inside the 11-12px band; the fitted title grows for short names;
  a long one-word title breaks between its pieces, else is cut in its middle keeping its extension;
  arrow labels go on their own arrow, busiest first, never on top of each other or a card, and the rest are hidden;
  the cards of one row share the smallest title size in it.
Run: node frontend/whiteboard/tests/lod.test.js
Changed by: Claude
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const { textVisible, cardLevel, titleFit, headerLevel, titleLegible, rowFits, breakPieces, piecesFit, middleCut, shorterCut, labelScale, nearestFirst, carryOn } = require('../lod.js');

// A one-word name too long for its card breaks between its pieces, never inside one: after an inner "_" or "-",
// before a file's extension, between camelCase words; names with spaces and "_" at either end stay whole.
assert.deepEqual(breakPieces('library_access'), ['library_', 'access']);
assert.deepEqual(breakPieces('credentials.py'), ['credentials', '.py']);
assert.deepEqual(breakPieces('project_ingestion.py'), ['project_', 'ingestion', '.py']);
assert.deepEqual(breakPieces('landing-film'), ['landing-', 'film']);
assert.deepEqual(breakPieces('PlovaneBoard'), ['Plovane', 'Board']);
assert.deepEqual(breakPieces('__init__.py'), ['__init__', '.py']);
assert.deepEqual(breakPieces('__main__'), ['__main__']);
assert.deepEqual(breakPieces('Config & tokens'), ['Config & tokens']);
assert.deepEqual(breakPieces('.agents'), ['.agents']);
assert.equal(breakPieces('whiteboard_data.json').join(''), 'whiteboard_data.json');
// Pieces fill lines greedily; one wider than a line never fits.
assert.equal(piecesFit([60, 45], 70, 2), true);    // "library_" / "access"
assert.equal(piecesFit([60, 45], 70, 1), false);
assert.equal(piecesFit([60, 45], 110, 1), true);
assert.equal(piecesFit([80], 70, 2), false);       // "whiteboard" on a 70px line
// Still too long: cut in the middle, a file keeping its extension; the name itself when it fits.
const under = n => t => t.length <= n;
assert.equal(middleCut('credentials.py', under(14)), 'credentials.py');
assert.equal(middleCut('credentials.py', under(10)), 'cred…ls.py');
assert.ok(/^libr.*….*ess$/.test(middleCut('library_access', under(10))), middleCut('library_access', under(10)));
assert.ok(middleCut('library_access', under(10)).length <= 10);
assert.equal(middleCut('pyproject.toml', under(1)), 'p….toml'); // nothing fits: the shortest cut
// A cut the canvas says fits but the page draws a pixel wider is cut further, never left for the name's own end
// ellipsis to cut again ("RNCSafe…e…"); it stays as long as the page allows and keeps its extension.
const canvasCut = middleCut('RNCSafeAreaViewManager.h', under(12));
const drawn = shorterCut('RNCSafeAreaViewManager.h', canvasCut, under(11));
assert.equal(canvasCut.length, 12);
assert.equal(drawn.length, 11);
assert.ok(drawn.endsWith('.h') && drawn.includes('…'), drawn);
assert.equal(shorterCut('RNCSafeAreaViewManager.h', canvasCut, under(12)), canvasCut); // fits as drawn: unchanged
assert.ok(shorterCut('library_access', middleCut('library_access', under(10)), under(30)).length <= 10); // never longer


// Section and frame titles: readable as drawn, grown up to 1.6x in their band, else hidden (never drawn under 11px).
assert.equal(headerLevel(12), 'full');
assert.equal(headerLevel(8), 'grow');      // 8 x 1.6 = 12.8px
assert.equal(headerLevel(6.1), 'hide');    // the fully-out "How it fits together" (6.1px): 9.8px even grown
assert.equal(headerLevel(10.9, 'full'), 'grow');
assert.equal(headerLevel(11.5, 'grow'), 'grow');  // back to full only at 12px
assert.equal(headerLevel(7.2, 'hide'), 'hide');   // 7.2 x 1.6 = 11.5: hidden stays hidden under 12px grown
assert.equal(headerLevel(7.6, 'hide'), 'grow');
assert.ok(['full', 'grow', 'hide'].every(l => headerLevel(0.1, l) === 'hide'));

// Card titles at overview: a title cut to "cl..." is noise, so the card turns into a plain block instead.
assert.equal(titleLegible(30, 4, 12), false);                 // 30px card: ~3.4 bold characters at 11.5px
assert.equal(titleLegible(80, 4, 12), true);                  // ~9 characters: "cloud_se..." reads
assert.equal(titleLegible(30, 4, 3), true);                   // "cli" fits whole
assert.equal(titleLegible(30, 4, 4), false);                  // "__init__.py" cut to "__i..." does not
assert.equal(titleLegible(400, 40, 8), true);                 // big title on a big card
assert.equal(titleLegible(48, 11.5, 12, true), true);         // 5.4 characters: shown stays shown...
assert.equal(titleLegible(48, 11.5, 12, false), false);       // ...hidden needs one more (no flicker)
assert.equal(cardLevel({ bodyPx: 2, titlePx: 3 }, undefined, titleLegible(30, 3, 12)), 'block');

// A word too long for the normal size shrinks the title to fit (lod.css floors it at 11.5px on screen) instead of
// cutting it ("library_..."); a word that fits keeps at least the normal size.
assert.ok(Math.abs(titleFit(80, 40, 14, 12, 14) - 80 * 0.86 / (14 * 0.62)) < 1e-9);
assert.equal(titleFit(200, 30, 4, 12, 4), 12);
const { placeLabels } = require('../arrows.js');

// Text: the 11px line, with a 12px way back.
assert.equal(textVisible(10.9), false);
assert.equal(textVisible(11), true);
assert.equal(textVisible(10.5, true), false);
assert.equal(textVisible(11.5, true), true);   // shown stays shown in the band
assert.equal(textVisible(11.5, false), false); // hidden stays hidden in the band
assert.equal(textVisible(12, false), true);

// Cards: all text, title only, tinted block.
assert.equal(cardLevel({ bodyPx: 13, titlePx: 30 }), 'full');
assert.equal(cardLevel({ bodyPx: 8, titlePx: 14 }), 'title');
assert.equal(cardLevel({ bodyPx: 4, titlePx: 9 }), 'block');
// A card keeps its title however small it gets (drawn at least 11px by lod.css); a tile does not.
assert.equal(cardLevel({ bodyPx: 2, titlePx: 3 }, undefined, true), 'title');
assert.equal(cardLevel({ bodyPx: 2, titlePx: 3 }, 'block', true), 'title');
assert.equal(cardLevel({ bodyPx: 13, titlePx: 30 }, undefined, true), 'full');
// Zooming slowly around the line does not flicker.
assert.equal(cardLevel({ bodyPx: 11.4, titlePx: 30 }, 'full'), 'full');
assert.equal(cardLevel({ bodyPx: 11.4, titlePx: 30 }, 'title'), 'title');
assert.equal(cardLevel({ bodyPx: 5, titlePx: 11.4 }, 'title'), 'title');
assert.equal(cardLevel({ bodyPx: 5, titlePx: 11.4 }, 'block'), 'block');
assert.equal(cardLevel({ bodyPx: 5, titlePx: 12.1 }, 'block'), 'title');
let level, flips = 0;
for (const s of [0.30, 0.31, 0.30, 0.31, 0.305, 0.31]) {   // a card whose body is 36 world px: 10.8-11.2px on screen
  const next = cardLevel({ bodyPx: 36 * s, titlePx: 90 * s }, level);
  if (level && next !== level) flips++;
  level = next;
}
assert.equal(flips, 0);

// Fitted title: short names grow, bounded by the height; never under the normal size.
assert.ok(titleFit(200, 100, 4, 10) > titleFit(200, 100, 16, 10));
assert.ok(titleFit(200, 30, 4, 10) <= 30 * 0.34 + 1e-9 || titleFit(200, 30, 4, 10) === 10);
assert.equal(titleFit(10, 10, 30, 12), 12);
// A one-word title is never sized to need two lines (that broke it mid-word, "Whiteboar d"): its word fits the width.
assert.ok(titleFit(100, 200, 10, 1, 10) * 10 * 0.62 <= 100 * 0.86 + 1e-9);
assert.ok(titleFit(100, 200, 21, 1, 10) * 10 * 0.62 <= 100 * 0.86 + 1e-9);
assert.equal(titleFit(200, 100, 40, 1), titleFit(200, 100, 32, 1)); // long names are cut at 16 characters a line
// A long name ("Access, cloud & credits") is bigger on two lines than squeezed onto one.
assert.ok(titleFit(200, 100, 23, 1) > Math.min(100 * 0.34, 200 * 0.86 / (16 * 0.6)));

// Labels: two arrows side by side in one gap would put their labels on top of each other.
const card = { x: 0, y: 0, w: 100, h: 100 }, other = { x: 0, y: 140, w: 100, h: 100 };
const items = [
  { pts: [[50, 100], [50, 140]], text: '2 imports', rank: 2 },
  { pts: [[52, 100], [52, 140]], text: '9 imports', rank: 9 },
  { pts: [[100, 50], [400, 50]], text: '3 calls', rank: 3 },
];
const { spots, taken } = placeLabels(items, [card, other], 10);
const hit = (a, b) => a.x - a.w / 2 < b.x + b.w / 2 && b.x - b.w / 2 < a.x + a.w / 2 && a.y - a.h / 2 < b.y + b.h / 2 && b.y - b.h / 2 < a.y + a.h / 2;
const shown = spots.filter(s => s.shown);
for (let i = 0; i < shown.length; i++) for (let j = i + 1; j < shown.length; j++) assert.ok(!hit(shown[i], shown[j]), 'shown labels overlap');
assert.equal(taken.length, shown.length);
assert.equal(spots[1].shown, true);        // the busier arrow keeps its label
assert.equal(spots[2].shown, true);
assert.equal(spots[2].y, 50);              // centred on its own arrow, at the middle of the run
assert.equal(spots[2].x, 250);
// The busier label took the gap; the other is hidden (shown on hover), but still sits on its own arrow.
assert.equal(spots[0].shown, false);
assert.equal(spots[0].x, 50);
// A label never covers a card when a free spot exists, and with no room at all nothing is placed over a label.
const none = placeLabels([{ pts: [[0, 0], [10, 0]], text: 'x'.repeat(40), rank: 1 }], [{ x: -500, y: -500, w: 1000, h: 1000 }], 10);
assert.equal(none.spots[0].shown, false);
assert.equal(placeLabels([{ pts: [[0, 0], [10, 0]], text: 'x', rank: 1 }], [{ x: -500, y: -500, w: 1000, h: 1000 }], 10, { overCards: true }).spots[0].shown, true);

// A keepClear box (a card's title) is never covered, even when labels may go over cards.
const kc = placeLabels([{ pts: [[0, 0], [10, 0]], text: 'x', rank: 1 }], [{ x: -500, y: -500, w: 1000, h: 1000 }], 10, { overCards: true, keepClear: [{ x: -500, y: -500, w: 1000, h: 1000 }] });
assert.equal(kc.spots[0].shown, false);

// An arrow label's drawn size (sections.css .wb-tag): full at the zoom it was placed for, shrinking zoomed in to keep
// ~12.5px on screen, never under its base size; candidate spots on its line come nearest first.
assert.equal(labelScale(1, 12.5, 0.5), 1);
assert.equal(labelScale(0.5, 12.5, 0.5), 1, 'zoomed out: never bigger than placed');
assert.equal(labelScale(2, 12.5, 0.2), 0.5);
assert.equal(labelScale(10, 12.5, 0.5), 0.5, 'never under its base size');
assert.deepEqual(nearestFirst([[0, 0], [9, 0], [4, 0]], 5, 0), [[4, 0], [9, 0], [0, 0]]);
// A line too short for its label is carried on past both ends (into the cards it joins), every step up to reach.
assert.deepEqual(carryOn([[0, 0], [0, 10], [0, 20]], 6, 3), [[0, -3], [0, -6], [0, 23], [0, 26]]);
assert.deepEqual(carryOn([[5, 5]], 6, 3), []);

// The cards of one row share one title size, the smallest in it ("safeareacontext" and "Fabric" side by side); a card
// alone in its row, or with no row, keeps its own.
{
  const out = rowFits([{ el: 'a', key: '10|50', fit: 40 }, { el: 'b', key: '10|50', fit: 23 }, { el: 'c', key: '90|50', fit: 30 }, { el: 'd', key: null, fit: 12 }]);
  assert.deepEqual(out, [['a', 23], ['b', 23], ['c', null], ['d', null]]);
  assert.deepEqual(rowFits([]), []);
}

console.log('lod.js ok');
