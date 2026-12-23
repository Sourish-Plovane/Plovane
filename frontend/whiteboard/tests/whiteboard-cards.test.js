/*
Input: whiteboard.js, whiteboard.css and open-view.js read as text; topDefs, signatureOf, titleLines and titleFont
  taken out of whiteboard.js and run
Output: exit code 0 and "whiteboard cards ok" when every check passes (node:assert throws otherwise)
Processing: Guards the inner-level card fixes: a file card lists its top-level definitions (public first, docstrings
  skipped, JS arrow functions too), a function card its parameters, titles are sized for the fitted zoom without
  cutting a word, briefs are drawn only on inner levels (render sets cardZoom); the busy pill moves off the code
  reader's header; Esc after "Read code" returns focus to the card panel; the API legend is a pill in the "+ Blocks"
  row; Esc goes up a level with the same blend as Up; the board's $$ skips the blend's ghost copy; an unchanged project
  sync draws nothing new; a blend ends on the fit as of its end.
Run: node frontend/whiteboard/tests/whiteboard-cards.test.js
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const dir = path.join(__dirname, '..');
const WB = fs.readFileSync(path.join(dir, 'whiteboard.js'), 'utf8');
const CSS = fs.readFileSync(path.join(dir, 'whiteboard.css'), 'utf8');
const OV = fs.readFileSync(path.join(dir, 'open-view.js'), 'utf8');

// One function's source: from its "function name(" to the next doc comment or function at the same indent.
function take(name) {
  const at = WB.indexOf(`  function ${name}(`);
  assert.ok(at >= 0, `whiteboard.js has ${name}`);
  const rest = WB.slice(at + 2), end = rest.search(/\n {2}(\/\*\*|function |const |let )/);
  return end < 0 ? rest : rest.slice(0, end);
}
const lod = require(path.join(dir, 'lod.js'));
const window = { PlovaneLod: lod };
const make = new Function('window', `${take('topDefs')}\n${take('signatureOf')}\n${take('titleLines')}\n${take('titleFont')}\nreturn {topDefs, signatureOf, titleLines, titleFont}`);
const { topDefs, signatureOf, titleLines, titleFont } = make(window);

// -- topDefs ----------------------------------------------------------------------------------------------------------
const py = ['"""Module.', '', 'def fake(): this is prose', '"""', 'import os', '', 'def _helper(x):', '    def inner(): pass',
  '    return x', '', 'class Store:', '    def load(self): pass', '', 'async def main(argv=None):', '    pass', 'def main(): pass'];
assert.deepEqual(topDefs(py), ['Store', 'main', '_helper'], 'outermost names, public first, once, docstring text skipped');
const js = ['(() => {', '  const a = 1', '  function render(x) {', '    function deep() {}', '  }', '  const fit = (s) => s',
  '  export async function load() {}', '  let go = async x => x', '})()'];
assert.deepEqual(topDefs(js), ['render', 'fit', 'load', 'go'], 'an IIFE file: its 2-space definitions');
assert.deepEqual(topDefs(['package main', 'func (s *Server) Start() {}', 'func main() {}', 'type T struct{}']), ['Start', 'main']);
assert.deepEqual(topDefs(['pub fn run() {}', 'fn helper() {}', 'impl X {', '    fn m(&self) {}', '}']), ['run', 'helper']);
assert.deepEqual(topDefs(null), []);
assert.deepEqual(topDefs(['x = 1']), []);

// -- signatureOf ------------------------------------------------------------------------------------------------------
assert.equal(signatureOf(['@decorator', 'def _prompt(message: str, secret: bool = False) -> str:', '    pass']), '(message: str, secret: bool = False) -> str');
assert.equal(signatureOf(['def main(', '    argv: list[str] | None = None,', ') -> int:']), '(argv: list[str] | None = None) -> int');
assert.equal(signatureOf(['function render(a, b) {', '  return a', '}']), '(a, b)');
assert.equal(signatureOf(['const fit = (s, t) => {']), '(s, t)');
assert.equal(signatureOf([]), '');

// -- titles -----------------------------------------------------------------------------------------------------------
assert.equal(titleLines('app.py', 19, 300), 1);
assert.equal(titleLines('Helpers of @_command handlers', 19, 150), 3, 'a long spaced title wraps at its spaces');
assert.ok(titleLines('cancelScheduledNotificationAsync.ts', 19, 300) >= 2, 'a long one-word name breaks between pieces');
const z = 0.76;
assert.ok(Math.abs(titleFont('app.py', 357, z) * z - 14.5) < 1e-9, 'a short title is drawn 14.5px at the fitted zoom');
const long = titleFont('dismissAllNotificationsAsync.ts', 160, z);
assert.ok(long * 'Notifications'.length * 0.62 <= 160 * 0.86 + 1e-9, 'the longest piece still fits the card width');

// -- briefs only on inner levels, small print readable --------------------------------------------------------------
assert.match(WB, /cardZoom=Math\.min\(R\.w\/top\.w,R\.h\/top\.h\);[^\n]*\n\s*try\{cellsOf\(kids,inner\)\.forEach[^\n]*\}finally\{cardZoom=0\}/, 'render sets cardZoom for the grid level and clears it');
assert.match(WB, /codeMetrics\(inner,lines\?lines\.length:0\)\.font\*cardZoom<11\)brief=briefHTML/, 'a brief replaces only code too small to read');
assert.match(WB, /--nb-min:\$\{12\.2\/z\}px;/, 'small header print at least 12.2px at the fitted zoom (over lod.js SHOW_AT)');
assert.match(WB, /const S=12\.5\/z,/, 'brief text 12.5px at the fitted zoom');
assert.match(CSS, /#blocks \.nest-card\.has-brief > header :is\(\.lang-icon, \.kind-icon, \.nest-badge\) \{ font-size:max\(\.72em, var\(--nb-min\)\); \}/);
assert.match(CSS, /\.nest-brief p, \.nest-brief pre \{[^}]*overflow-wrap:normal; word-break:normal;/, 'brief text never breaks inside a word');

// -- busy pill, reader Esc, API legend --------------------------------------------------------------------------------
assert.match(CSS, /body:has\(\.code-panel\.reading:not\(\[hidden\]\)\) \.busy-pill \{ top:auto; bottom:16px;/);
assert.match(OV, /readFromPanel && st\.open && panel\.classList\.contains\('show'\)[\s\S]{0,200}back\.focus\(\{ preventScroll: true \}\)/, 'focus returns to the panel');
assert.match(OV, /if \(!readFromPanel && panel\.classList\.contains\('show'\)\) hide\(\)/, 'a reader opened elsewhere closes the panel behind it');
assert.match(OV, /:scope > \.ex-bar, :scope > \.vs-invite\.vs-docked/, 'the panel starts below the view bar');
assert.match(CSS, /body \.ex-legend:not\(:hover\):not\(:focus-within\) \{ left:96px; bottom:44px;[^}]*height:29px;/);

// -- zoom QA and sync -------------------------------------------------------------------------------------------------
assert.match(WB, /\{if\(nest\.stack\.length>1&&blendOK\(\)\)flyBack\(nest\.stack\.length-2\);else if\(leave\(\)\)fit\(true\)\}/, 'Esc goes up with the blend');
assert.match(WB, /const \$\$ = \(s, r = document\) => \[\.\.\.r\.querySelectorAll\(s\)\]\.filter\(e => !e\.closest\('\.wb-ghost'\)\);/);
assert.match(WB, /if\(data\?\.result\?\.unchanged\)\{autoImport\.failures=0;return false\}await loadBoards\(\)/, 'an unchanged sync skips loadBoards');
assert.match(WB, /const slow=setTimeout\(\(\)=>boardLoading\('Drawing your project from its code…'\),700\)/);
assert.match(WB, /if\(spec\.to\)\{Object\.assign\(state,fitGoal\(\)\);state\.fitted=true\}/, 'a blend ends on the fit as of its end');

console.log('whiteboard cards ok');
