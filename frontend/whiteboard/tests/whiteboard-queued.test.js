/*
Input: whiteboard.js and live-view.js read as text (both need a full page to run)
Output: exit code 0 and "whiteboard queued fixes ok" when every check passes (node:assert throws otherwise)
Processing: Guards the queued fixes in the source: the event stream adds ?token= only for another origin (the
  httpOnly events cookie signs same-origin streams in); switching whiteboards forgets grouping.js's remembered
  groups; a group card's popup never says "undefined inside"; Details counts the arrows the board draws; the last
  open tab is remembered and shared boards get a "Shared with you (N)" part in the list of whiteboards; the first draw does not wait for the project sync.
Run: node frontend/whiteboard/tests/whiteboard-queued.test.js
Changed by: Claude Code
Date: 2026-12-26
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const WB = fs.readFileSync(path.join(__dirname, '..', 'whiteboard.js'), 'utf8');
const LIVE = fs.readFileSync(path.join(__dirname, '..', 'live-view.js'), 'utf8');

// 2) ?token= only when the API is on another origin
const wbStream = WB.match(/new EventSource\(`\$\{API\}\/events\$\{([^?]*)\?`\?token=/);
assert.ok(wbStream && /API_ORIGIN!==window\.location\.origin/.test(wbStream[1]), 'whiteboard.js stream sends ?token= only cross-origin');
assert.ok(!/new EventSource/.test(LIVE) && /plovane:event/.test(LIVE), 'live-view.js listens on the one shared stream instead of opening its own');

// 1) grouping forgotten on board, sub-board and project changes
assert.match(WB, /function forgetGroups\(\)\{window\.PlovaneGrouping\?\.forget\?\.\(\)/);
assert.match(WB, /async function switchPlo\(file\)\{[^\n]*forgetGroups\(\)/);
assert.match(WB, /function switchBoard\(id,[^\n]*forgetGroups\(\)/);
assert.match(WB, /refresh\.whose&&refresh\.whose!==whose\)forgetGroups\(\)/);

// 3) group popup
assert.ok(!WB.includes('${b.meta.count} inside'), 'no raw meta.count in the popup');
assert.match(WB, /function insideText\(b\)\{const n=b\.meta\?\.count\?\?childrenOf\(b\.id\)\.length;return Number\.isFinite\(n\)&&n>0/);

// 5) Details counts what drawArrows draws
assert.match(WB, /arrows=arrowsOfBlock\(id\)/);
assert.match(WB, /function arrowsOfBlock\(id\)\{[^\n]*\n\s*return levelArrows\(\)\.filter/);

// 4) last tab reopened; the shared boards named apart
assert.match(WB, /localStorage\.getItem\(ACTIVE_TAB_KEY\)/);
assert.match(WB, /Shared with you \(\$\{shared\.length\}\)/);

// 6) the first draw does not wait for POST explorer
assert.ok(!/if\(await autoImport\(\)\)\{const again/.test(WB), 'refresh no longer awaits the project sync before drawing');
assert.match(WB, /const importing=autoImport\.started\?null:autoImport\(\)/);

console.log('whiteboard queued fixes ok');
