/*
Input: whiteboard.js, whiteboard.css and open-view.js read as text; topDefs, signatureOf, titleLines and titleFont
  taken out of whiteboard.js and run
Output: exit code 0 and "whiteboard cards ok" when every check passes (node:assert throws otherwise)
Processing: Guards the inner-level card fixes: a file card lists its top-level definitions (public first, docstrings
  skipped, JS arrow functions too), a function card its parameters, titles are sized for the fitted zoom without
  cutting a word, briefs are drawn only on inner levels (render sets cardZoom); the busy pill moves off the code
  reader's header; Esc after "Read code" returns focus to the card panel; the API legend is a pill in the "+ Blocks"
  row; Esc goes up a level with the same blend as Up; the board's $$ skips the blend's ghost copy; an unchanged project
  sync draws nothing new; a blend ends on the fit as of its end; a definition name too long for its chip is cut in the
  middle (cutName, briefHTML run with stand-ins) with the full name as a tooltip; on first open the loading card says
  what is happening (reading files, then laying out N files) and the busy pill never repeats it.
Run: node frontend/whiteboard/tests/whiteboard-cards.test.js
Changed by: Claude Opus 5.5
Date: 2026-12-23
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
assert.match(WB, /if\(data\?\.result\?\.unchanged\)\{autoImport\.failures=0;return false\}\n[^\n]*files_found[^\n]*\n\s*await loadBoards\(\)/, 'an unchanged sync skips loadBoards');
assert.match(WB, /const slow=setTimeout\(\(\)=>boardLoading\('Reading your project’s files…'\),700\)/);
assert.match(WB, /if\(spec\.to\)\{Object\.assign\(state,fitGoal\(\)\);state\.fitted=true\}/, 'a blend ends on the fit as of its end');

// -- long definition names cut in the middle, not dropped ----------------------------------------------------------
const cutName = new Function(`${take('cutName')}\nreturn cutName`)();
assert.equal(cutName('cancelScheduledNotificationAsync', 21), 'cancelScheduled…Async', 'cut at camelCase boundaries, last piece kept');
assert.equal(cutName('cancelScheduledNotificationAsync', 40), 'cancelScheduledNotificationAsync', 'a name that fits is kept whole');
assert.equal(cutName('getHTTPResponseHeaders', 15), 'getHTTP…Headers', 'an acronym is one piece');
assert.equal(cutName('schedule_notification_async_later', 20), 'schedule…async_later', 'snake_case boundaries, no dangling _');
assert.equal(cutName('NotificationPermissionsModule.kt', 22), 'Notification…Module.kt', 'a file name keeps its extension');
assert.equal(cutName('Notification & background', 16), 'Notification…', 'no dangling "&"');
assert.equal(cutName('averyveryverylongsinglewordname', 14), 'averyvery…name', 'one piece: cut between letters');
assert.equal(cutName('shortName12345', 5), 'shortName12345', 'never cut a name of 14 characters or fewer');
assert.equal(cutName('NotificationsPackage', 11), '', 'never cut inside a piece of a name that has pieces');
assert.equal(cutName('cancelScheduledNotificationAsync', 7), '', 'too narrow for any useful cut');
for (const [n, m] of [['cancelScheduledNotificationAsync', 16], ['isSecondsPropertyMisusedInCalendarTriggerInput', 30], ['a_b_c_d_e_f_g_h_i_j', 15]]) {
  const c = cutName(n, m); assert.ok(c.length <= m, `${n} at ${m}: ${c}`);
}

// briefHTML with stand-ins for its helpers: a file card whose only definition is too long for its row
const brief = new Function('window', `const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const cardSum=b=>b.summary;${take('topDefs')}\n${take('signatureOf')}\n${take('titleLines')}\n${take('cutName')}\n${take('briefHTML')}\nreturn briefHTML`)(window);
const file = { kind: 'file', name: 'cancelScheduledNotificationAsync.ts', summary: 'Cancels a single scheduled notification.' };
const code = ['export default async function cancelScheduledNotificationAsync(identifier: string): Promise<void> {', '}'];
const narrow = brief(file, { w: 230, h: 150 }, 14, 1, code).html;
assert.match(narrow, /<code title="cancelScheduledNotificationAsync">cancel[A-Za-z]*…Async<\/code>/, 'the long name shows, cut, with the full name as its tooltip');
const wide = brief(file, { w: 700, h: 150 }, 14, 1, code).html;
assert.match(wide, /<span class="nb-label">1 definition<\/span><code>cancelScheduledNotificationAsync<\/code>/, 'a name that fits is whole, no tooltip');
const tiny = brief(file, { w: 120, h: 150 }, 14, 1, code).html;
assert.doesNotMatch(tiny, /<code[^>]*>[^<]{0,9}<\/code>/, 'no stub chip under 10 characters');

// -- first open: the loading card says what is happening, the pill never duplicates it -------------------------------
assert.match(WB, /if\(path==='explorer'\)return 'Reading your project’s files…';/, 'the project sync has a plain label');
assert.match(WB, /const found=\+data\?\.files_found\|\|0;if\(found\)boardLoading\(`Laying out \$\{found\.toLocaleString\(\)\} file/, 'the reply\'s file count shows while the board is drawn');
assert.match(WB, /said=labels\.filter\(l=>l!=='Working…'\)/, 'a plain Working… never hides a label that says what is happening');
assert.match(CSS, /body:has\(\.board-loading:not\(\.done\)\) \.busy-pill \{ display:none; \}/);
assert.match(CSS, /\.canvas-viewport:has\(> \.board-loading:not\(\.done\)\) > \.ex-start \{ visibility:hidden; \}/);

console.log('whiteboard cards ok');
