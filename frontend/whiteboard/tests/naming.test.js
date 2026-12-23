/*
Input: naming.js loaded through module.exports
Output: exit code 0 and "naming.js ok" when every check passes (node:assert throws otherwise)
Processing: Word splitting (camelCase, snake_case, kebab-case, extensions), plural folding, and group names
  chosen by tf-idf against sibling groups: the words that set a group apart, acronyms in capitals, the common
  folder when nothing stands out, and repeated names widened so siblings differ; no redundant words, path words
  before summary words, whole file names before parts, no mid-word breaks, acronym plurals, no parent repeats,
  numbers kept in ipv4/base64 but not http2, valid/invalid never a name word; names fit a card (at most "A & b",
  the weaker word dropped past MAX_CHARS), raw file names collapse to their shared words, __init__.py never drives a name;
  CamelCase with acronyms (RNCSafeAreaView, NSURLSession, XMLParser) splits with acronyms in capitals and vendor prefixes dropped;
  a card line that is only a deep path keeps its last two parts (pathTail); plumbing hubs (_compat.py, typing.py) never
  name their group, and run-together parser/processor/pattern names split (htmlparser -> HTML parser).
Run: node frontend/whiteboard/tests/naming.test.js
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
const assert = require('node:assert/strict');
const { words, stem, pathWords, commonFolder, nameGroups, groupName } = require('../naming.js');

// Words: every naming style splits the same way; extensions and stopwords never name a group.
assert.deepEqual(words('sessionStore_v2-helperHTTPClient'), ['session', 'store', 'v2', 'helper', 'http', 'client']);
assert.deepEqual(pathWords('src/auth/user_session.test.ts'), { folders: ['auth'], file: ['user', 'session'] });
assert.deepEqual(pathWords('lib/index.js'), { folders: [], file: [] });
assert.equal(stem('sessions'), 'session');
assert.equal(stem('queries'), 'query');
assert.equal(stem('status'), 'status');
assert.equal(commonFolder(['a/b/c.py', 'a/b/d/e.py']), 'a/b');
assert.equal(commonFolder(['x.py', 'a/y.py']), '');

// tf-idf over siblings: each group is named by what sets it apart, not by the folder they all share.
const names = nameGroups([
  { paths: ['backend/auth/session.py', 'backend/auth/login.py', 'backend/auth/tokens.py', 'backend/auth/sessionStore.js'] },
  { paths: ['backend/billing/invoice.py', 'backend/billing/stripe_webhook.py', 'backend/billing/invoiceTemplates.py'] },
  { paths: ['backend/whiteboard/ops/readable.py', 'backend/whiteboard/ops/english.py', 'backend/whiteboard/tests/test_readable_rules.py'] },
]);
assert.deepEqual(names, ['Auth', 'Billing', 'Whiteboard']);   // one word that every file carries is enough
assert.ok(names.every(n => !/backend/i.test(n)), 'the shared parent folder never names a group');

// Siblings in one folder: file-name words decide; at most three words.
const F = 'frontend/whiteboard/';
const level = nameGroups([['explorer.js', 'explorer.css'], ['memory-3d.js', 'memory-board.js', 'memory-board.css'],
  ['code-view.js', 'code-view.css', 'open-view.js', 'live-view.js']].map(g => ({ paths: g.map(x => F + x) })));
assert.deepEqual(level, ['Explorer', 'Memory', 'View']);
assert.ok(level.every(n => n.split(/, | & /).length <= 3));

// Acronyms show in capitals; summaries add words when file names are vague.
assert.equal(groupName(['ml/serving/llm_api.py', 'ml/serving/llm_client.py'], [['ml/ranking/x.py']]), 'LLM');
assert.match(groupName(['pkg/a.py', 'pkg/b.py'], [['pkg/c.py']], ['Sends password reset emails', 'Sends welcome emails']), /^Email/);

// Nothing distinctive: the common folder, then "Files".
assert.equal(groupName(['src/payments/index.js', 'src/payments/utils.js']), 'Payments');
assert.equal(groupName(['index.js', 'main.py']), 'Main');   // index.js says only "this folder" (package files never name a group beside others)
assert.equal(groupName(['index.js', 'main.py', 'mod.py', 'lib.py']), 'Files');

// Same name among siblings: each is widened with a word the other lacks.
const twins = nameGroups([{ paths: ['api/user.py', 'api/user_admin.py'] }, { paths: ['api/user.py', 'api/user_export.py'] }]);
assert.notEqual(twins[0], twins[1]);

// Deterministic: the same input always gives the same names.
const twice = () => nameGroups([{ paths: ['a/zeta.py'] }, { paths: ['a/alpha.py'] }]);
assert.deepEqual(twice(), twice());

// A name speaks for most of its files: one file's word never names the group (app.py + theme.py is not "Theme").
const pair = nameGroups([{ paths: ['app.py', 'theme.py'] }, { paths: ['config.py', 'credentials.py'] }]);
assert.equal(pair[0], 'App & theme');
assert.equal(pair[1], 'Config & credentials');
// Words are added until more than half the files carry one of them.
const mixed = nameGroups([
  { paths: ['auth/login.py', 'auth/session.py', 'billing/invoice.py', 'billing/refund.py', 'mail/send.py'] },
  { paths: ['search/index_docs.py', 'search/rank.py'] },
]);
const carries = (name, paths) => paths.filter(p => name.toLowerCase().split(/, | & /).some(w => p.toLowerCase().includes(w))).length;
assert.ok(carries(mixed[0], ['auth/login.py', 'auth/session.py', 'billing/invoice.py', 'billing/refund.py', 'mail/send.py']) >= 3, mixed[0]);
// Majority check over many random-ish groups: every name with words covers more than half its files (or is a folder / file list).
const F2 = 'frontend/whiteboard/';
const sets = [['explorer.js', 'explorer.css', 'markdown.js'], ['memory-3d.js', 'memory-board.js', 'memory-board.css', 'next.js'],
  ['code-view.js', 'code-view.css', 'open-view.js', 'live-view.js', 'arrows.js']];
nameGroups(sets.map(g => ({ paths: g.map(x => F2 + x) }))).forEach((name, i) =>
  assert.ok(carries(name, sets[i]) * 2 > sets[i].length, `"${name}" covers most of ${sets[i].join(', ')}`));

// Rule: a second or third word must speak for a file the earlier words miss (no "Agent, chat & studio").
const panels = nameGroups([{ paths: ['agent-chat.js', 'agent-chat.css', 'agent-studio.js', 'agent-studio.css', 'explorer.js', 'explorer.css'] },
  { paths: ['memory-board.js', 'memory-3d.js'] }]);
assert.equal(panels[0], 'Agent');   // chat and studio add no file agent misses

// Rule: words only summaries carry never beat the words in the file names.
assert.equal(groupName(['ops/english.py', 'ops/library.py', 'ops/english_rules.py'], [['ops/arrows.py']],
  ['Writes plain sentences', 'Plain library lookups', 'Plain rules']), 'English');

// Rule: a whole file name (zlib) outranks a word that is only part of one (decoder in string_decoder).
assert.match(groupName(['zlib.d.ts', 'v8.d.ts', 'string_decoder.d.ts', 'worker_threads.d.ts'], [['fs.d.ts', 'os.d.ts']]), /^V8 & zlib$/);
assert.equal(groupName(['zlib.d.ts', 'v8.d.ts', 'stream.d.ts', 'string_decoder.d.ts', 'worker_threads.d.ts'], [['fs.d.ts', 'os.d.ts']]), 'Stream & v8');   // two words at most

// Rule: no mid-word breaks: run-together names split at a code noun, real words stay whole, versions are no words.
assert.equal(groupName(['ops/boardfile.py', 'ops/boardfile_io.py'], [['ops/view.py']]), 'Board file');
assert.equal(groupName(['Makefile', 'make_rules.py'], [['ops/view.py']]).toLowerCase().includes('make file'), false);
assert.equal(groupName(['tools/preview.js', 'tools/preview.css'], [['ops/view.py']]), 'Preview');
assert.deepEqual(pathWords('types/ts5.6/index.d.ts').folders, ['types']);
assert.ok(!/ts5|\d/.test(groupName(['ts5.6', 'ts5.7', 'repl.d.ts'], [['fs.d.ts']])));

// Rule: plain English: acronyms in capitals keep a lower-case plural (APIs, not Apis or APIS).
assert.equal(groupName(['outside_apis.py', 'apis.py'], [['logs.py']]), 'APIs');

// Rule: no repeats: a name already used above (the parent group) or beside the level is widened, never repeated.
const consoleFiles = ['console.py', 'screen.py', 'pager.py', 'region.py', 'protocol.py'];
const prettyFiles = ['pretty.py', 'repr.py', 'scope.py', 'abc.py', 'traceback.py'];
const level2 = (avoid) => nameGroups([{ paths: consoleFiles, hub: 'console.py' }, { paths: prettyFiles, hub: 'pretty.py' }], avoid);
assert.deepEqual(level2(), ['Console', 'Pretty']);
const inner = level2(['Console']);
assert.match(inner[0], /^Console & \w+$/);
assert.equal(inner[1], 'Pretty');
assert.deepEqual(nameGroups([{ paths: ['console.py', 'screen.py'] }, { paths: ['pretty.py'] }]), nameGroups([{ paths: ['console.py', 'screen.py'] }, { paths: ['pretty.py'] }], []));

// Rule: function words (of, the, to, ...) never become name words, from any source: a hub function or file
// (functionsOf -> "Functions", never "Functions & of" as QA saw), a folder, or file names made only of them.
const fnNames = ['functionsOf', 'buildLevel', 'summaryOf', 'phraseOf', 'codeTarget', 'mergeInto', 'pending', 'arrows', 'fetchLevel', 'redraw'];
const viaHub = nameGroups([{ paths: fnNames, hub: 'functionsOf' }, { paths: ['alpha', 'beta'] }]);
assert.equal(viaHub[0], 'Functions');
const FN = /(^|[\s,&])(of|the|to|for|and|in|on|with|by|a|an|is|from)($|[\s,&])/i;
for (const [paths, hub] of [[['parts_of_speech.py', 'kind_of.py', 'out_of_range.py', 'one_of.py'], 'kind_of.py'],
  [['of/the.py', 'of/to.py', 'of/and.py'], ''], [['get_of.py', 'set_the.py', 'for_each.py', 'in_place.py'], 'get_of.py']]) {
  const name = nameGroups([{ paths, hub }, { paths: ['zeta.py', 'eta.py'] }])[0];
  // Only a name with nothing else in it (a folder called "of") is left as it is.
  assert.ok(!FN.test(name) || name === 'Of', `no function word in "${name}"`);
}
assert.ok(!FN.test(groupName(['kind_of.py', 'sort_of.py', 'instance_of.py'], [['zeta.py']])));
assert.equal(nameGroups([{ paths: ['to_the.py', 'of_a.py', 'parts_of.py'] }, { paths: ['zeta.py'] }])[0], 'Parts');

// Rule: a number that is part of a word's name stays (ipv4, utf8, base64, sha256, int32); a version number goes (http2).
assert.deepEqual(words('isIpv4 http2 base64 sha256 utf8 int32 alpha12'), ['is', 'ipv4', 'http', 'base64', 'sha256', 'utf8', 'int32', 'alpha']);
assert.deepEqual(pathWords('src/utils/isIpv6.ts').file, ['ipv6']);
assert.equal(groupName(['src/net/isIpv4.js', 'src/net/ipv4Range.js'], [['src/net/hexToRgb.js']]), 'IPv4');
// Rule: "valid"/"invalid" only qualify the noun after them: isValidEmail and isInvalidUrl are about email and URLs.
assert.deepEqual(pathWords('src/utils/isValidEmail.js').file, ['email']);
assert.ok(!/valid/i.test(nameGroups([{ paths: ['isValidEmail.js', 'isValidUrl.js', 'isInvalidPhone.js'] }, { paths: ['hexToRgb.js', 'humanSize.js'] }])[0]));

// Rule: a name is built to fit its card: at most two words joined by "&" (never "A, b & c", which the card cut to
// "A, b &…"), and a two-word name longer than MAX_CHARS drops its weaker word instead of being cut.
const { listName, fit, MAX_CHARS } = require('../naming.js');
const pkg = ['configuration.py', 'configuration_loader.py', 'exceptions.py', 'exceptions_base.py', 'metadata.py', 'metadata_models.py', 'models.py'];
const fitted = nameGroups([{ paths: pkg.map(f => 'lib/pkg/' + f) }, { paths: ['lib/pkg/cli.py', 'lib/pkg/console.py'] }, { paths: ['lib/pkg/http.py', 'lib/pkg/session.py'] }]);
for (const name of fitted) {
  assert.ok(!name.includes(',') && name.split(' & ').length <= 2, `at most two words: "${name}"`);
  assert.ok(name.length <= MAX_CHARS || !name.includes(' & '), `fits a card: "${name}"`);
}
assert.equal(fit(['configuration', 'exceptions', 'metadata']), 'Configuration & exceptions');
assert.equal(fit(['internationalization', 'configuration']), 'Internationalization');   // 37 characters: the weaker word goes
assert.ok(nameGroups(level.map((_, i) => ({ paths: [['explorer.js', 'explorer.css'], ['memory-3d.js', 'memory-board.js'], ['code-view.js', 'open-view.js', 'agent-chat.js', 'tasks.js', 'lod.js']][i].map(x => F + x) }))).every(n => !n.includes(',')));

// Rule: names made of raw file names collapse to the words the files share ("Dismiss notifications"), qualifiers
// (async, all) dropped; with nothing shared, at most two of the names' own words, split at camelCase.
assert.equal(listName(['DismissAllNotificationsAsync.ts', 'dismissNotificationAsync.ts']), 'Dismiss notifications');
assert.equal(listName(['get_user_profile.py', 'set_user_profile.py']), 'User profile');
assert.equal(listName(['configuration.py', 'exceptions.py', 'metadata.py']), 'Configuration & exceptions');
assert.equal(listName(['fooBarBaz.js', 'quxQuux.js']), 'Foo bar baz & qux quux');
assert.equal(groupName(['ios/DismissAllNotificationsAsync.ts', 'ios/dismissNotificationAsync.ts', 'ios/scheduleNotificationAsync.ts'], [['ios/Badge.ts', 'ios/Sound.ts']]).toLowerCase().includes('async'), false);
assert.equal(groupName(['a/DismissAllNotificationsAsync.ts', 'b/dismissNotificationAsync.ts'], [['other/x.py']]), 'Dismiss notifications');

// Rule: an __init__.py (or index.js) never drives a group's name while its siblings say more: left out of file lists,
// and its summary ("Sets up the pkg package and exposes ...") ranks no words.
assert.equal(listName(['__init__.py', 'config.py', 'exceptions.py']), 'Config & exceptions');
assert.equal(listName(['index.js', 'parser.js']), 'Parser');
assert.equal(listName(['__init__.py']), 'Init');   // alone, it is all there is
const initDriven = nameGroups([
  { paths: ['pkg/__init__.py', 'pkg/routing.py', 'pkg/routes.py', 'pkg/router.py'], summaries: ['Sets up the pkg package and exposes Widget, Widget and Widget', 'Maps paths', 'Lists paths', 'Dispatches paths'] },
  { paths: ['pkg/cache.py', 'pkg/store.py'] }]);
assert.ok(!/widget|init/i.test(initDriven[0]), `"${initDriven[0]}" is not named by __init__.py`);

// CamelCase / PascalCase names with acronyms split into words, acronyms kept in capitals, vendor prefixes dropped
// (found as "Rncsafeareaview" on an untuned React Native package).
assert.deepEqual(words('RNCSafeAreaView'), ['rnc', 'safe', 'area', 'view']);   // plain words() keeps every word
assert.deepEqual(pathWords('ios/RNCSafeAreaView.m').file, ['safe', 'area', 'view']);
assert.deepEqual(pathWords('ios/NSURLSession.h').file, ['url', 'session']);
assert.deepEqual(pathWords('ios/ABI49_0_0EXNotificationsHandler.m').file, ['notifications', 'handler']);
assert.equal(listName(['RNCSafeAreaView.h', 'RNCSafeAreaView.m']), 'Safe area view');
assert.equal(listName(['EXNotificationsHandler.h', 'EXNotificationsHandler.m']), 'Notifications handler');
assert.equal(listName(['NSURLSession.h', 'NSURLSession.m']), 'URL session');
assert.equal(listName(['UIViewController.h', 'UIViewController.m']), 'View controller');
assert.equal(listName(['RCTBridge.h', 'RCTBridge.m']), 'Bridge');
assert.equal(listName(['HTTPClient.ts', 'HTTPClient.spec.ts']), 'HTTP');   // HTTP is a word, never a vendor (client is a stopword)
assert.equal(listName(['XMLParser.java', 'XMLParser.kt']), 'XML parser');
assert.equal(listName(['XMLParser.java']), 'XML parser');
assert.equal(listName(['RNCSafeAreaViewLocalData.h', 'RNCSafeAreaViewLocalData.m']), 'View local data');   // over 3 words: the head noun stays
assert.notEqual(listName(['RNCSafeAreaViewMode.h', 'RNCSafeAreaViewMode.m']), listName(['RNCSafeAreaView.h', 'RNCSafeAreaView.m']));
assert.equal(listName(['UI.js', 'UI.css']), 'UI');   // a prefix alone is the name
assert.equal(listName(['ui-button.js', 'ui-button.css']), 'UI button');   // lower-case ui is no vendor prefix
// A prefix most of the level shares (an unknown one) is learned and dropped; one only a few files carry stays.
const ex = nameGroups([{ paths: ['ios/EXNotifications.m', 'ios/EXNotificationsHandler.m'] }, { paths: ['ios/EXBadge.m', 'ios/EXBadgeModule.m'] },
  { paths: ['ios/EXSound.m', 'ios/EXSoundPlayer.m'] }]);
assert.deepEqual(ex, ['Notifications', 'Badge', 'Sound']);
const zz = nameGroups([{ paths: ['a/ZZQueue.m', 'a/ZZQueueWorker.m'] }, { paths: ['a/ZZCache.m', 'a/ZZCacheStore.m'] }, { paths: ['a/ZZLog.m', 'a/ZZLogger.m'] }]);
assert.ok(zz.every(n => !/zz/i.test(n)), `learned prefix dropped: ${zz}`);
assert.match(nameGroups([{ paths: ['a/XMLReader.ts', 'a/XMLWriter.ts'] }, { paths: ['a/JSONReader.ts', 'a/JSONWriter.ts'] }, { paths: ['a/YAMLStream.ts', 'a/YAMLLoader.ts'] }])[0], /^XML/);
// snake_case and kebab-case do not regress.
assert.equal(listName(['user_session.py', 'user-session.js']), 'User session');
assert.equal(listName(['get_user_profile.py', 'set_user_profile.py']), 'User profile');
assert.deepEqual(pathWords('src/auth/user_session.test.ts'), { folders: ['auth'], file: ['user', 'session'] });
assert.deepEqual(nameGroups([{ paths: ['web/agent-chat.js', 'web/agent-studio.js'] }, { paths: ['web/memory_board.py', 'web/memory_3d.py'] }]), ['Agent', 'Memory']);

// A card line that is only the block's own deep path keeps its last two parts (the last one past 30 characters);
// summaries, short paths and text that is not the block's path stay whole.
const { pathTail } = require('../naming.js');
const deep = 'android/src/main/java/expo/modules/notifications/service';
assert.equal(pathTail(deep, deep), '…/notifications/service');
const longFile = 'android/src/main/java/expo/modules/notifications/NotificationsPackage.java';
assert.equal(pathTail(longFile, longFile), '…/NotificationsPackage.java');
assert.equal(pathTail('pip_internal/cli', 'pip_internal/cli'), 'pip_internal/cli');
assert.equal(pathTail('Loads the config from a/b/c', 'a/b/c'), 'Loads the config from a/b/c');
assert.equal(pathTail('a/b/c/d.py', 'x/y/z.py'), 'a/b/c/d.py');
assert.equal(pathTail('', 'a/b/c'), '');
assert.equal(pathTail('kotlin', undefined), 'kotlin');

// A lead word most of the level's file names share (test_) names none of them: test_plc.py counts plc as a whole word.
const leadNames = nameGroups([
  { paths: ['test_outside_apis.py', 'test_overlays.py', 'test_own_model.py', 'test_plc.py'] },
  { paths: ['test_board_ai.py', 'test_board_file.py', 'test_board_sync.py'] },
  { paths: ['test_nested_sketch.py', 'test_nested_view.py', 'test_sketch.py'] }]);
assert.ok(!/test/i.test(leadNames.join(' ')), `lead word left out: ${leadNames}`);
assert.match(leadNames[0], /^(Overlays|Plc)\b/i);   // whole file names (overlays, plc) before parts of names (outside apis)
// A word every sibling's summaries mention (but only one group's paths) still names that group.
const said = nameGroups([
  { paths: ['test_whiteboard_engine.py', 'test_whiteboard_live.py', 'test_whiteboard_ops.py'], summaries: ['Tests the whiteboard engine', '', ''] },
  { paths: ['test_board_ai.py', 'test_board_file.py', 'test_sketch.py'], summaries: ['Tests the whiteboard AI', '', ''] },
  { paths: ['test_nested_a.py', 'test_nested_b.py', 'test_trace.py'], summaries: ['Tests nested whiteboard views', '', ''] }]);
assert.equal(said[0], 'Whiteboard');
// listName: the lead word goes, a word most names carry names them alone, a group's name among files leads.
assert.equal(listName(['workbench.css', 'workbench.js', 'zoom-blend.js']), 'Workbench');
assert.equal(listName(['test_secret_store.py', 'test_tasks.py', 'test_trace.py', 'Whiteboard', 'test_zoom_detail.py']), 'Whiteboard & tasks');
assert.equal(listName(['Makefile', 'build.py', 'deploy.py']), 'Makefile & build');
assert.equal(listName(['agent_chat.py', 'board.py']), 'Agent chat & board');   // two names, nothing shared: as before

// A hub named by a code (v8.d.ts) names its group only when its word is on most files: else the members' words do.
const coded = nameGroups([{ paths: ['stream.d.ts', 'string_decoder.d.ts', 'v8.d.ts', 'worker_threads.d.ts', 'zlib.d.ts'], hub: 'v8.d.ts' },
  { paths: ['crypto.d.ts', 'http.d.ts', 'https.d.ts', 'tls.d.ts', 'url.d.ts'], hub: 'url.d.ts' }]);
assert.ok(!/v8/i.test(coded[0]) && /stream|zlib|worker/i.test(coded[0]), `code hub: ${coded}`);
assert.equal(nameGroups([{ paths: ['s3.py', 's3_upload.py', 's3_list.py', 'auth.py'], hub: 's3.py' }, { paths: ['zeta.py', 'eta.py'] }])[0], 'S3');
assert.equal(nameGroups([{ paths: ['text.py', 'cells.py', 'wrap.py', 'ansi.py'], hub: 'text.py' }, { paths: ['zeta.py', 'eta.py'] }])[0], 'Text');   // a word hub still names

// A plumbing hub (_compat.py, typing.py: shims and type hints) names nothing: the members' own words do; a word hub
// still names its group, and a group most of whose files are plumbing keeps the word.
const zp = { paths: ['zeta.py', 'eta.py'] };
const shim = nameGroups([{ paths: ['_compat.py', 'concurrency.py', 'param_functions.py', 'params.py', 'routing.py', 'utils.py'], hub: '_compat.py' }, zp])[0];
assert.ok(!/compat/i.test(shim) && /param/i.test(shim), `compat hub: ${shim}`);
const typed = nameGroups([{ paths: ['typing.py', 'headers.py', 'header_parse.py', 'http.py', 'server.py'], hub: 'typing.py' }, zp])[0];
assert.ok(!/typing/i.test(typed) && /header/i.test(typed), `typing hub: ${typed}`);
assert.equal(nameGroups([{ paths: ['responses.py', 'authentication.py', 'background.py', 'templating.py'], hub: 'responses.py' }, zp])[0], 'Responses');
assert.equal(nameGroups([{ paths: ['_compat.py', 'server.py', 'workers.py'], hub: 'server.py' }, zp])[0], 'Server & workers');
assert.equal(nameGroups([{ paths: ['compat.py', 'compat_win.py'] }, zp])[0], 'Compat');
assert.equal(listName(['compat.py', 'compat_win.py']), 'Compat');
// Run-together names ending in parser, processors or patterns split, acronyms in capitals.
assert.equal(nameGroups([{ paths: ['core.py', 'inlinepatterns.py', 'serializers.py'], hub: 'core.py' }, zp])[0], 'Inline patterns');
assert.equal(nameGroups([{ paths: ['htmlparser.py', 'htmlparser_util.py'] }, zp])[0], 'HTML parser');

// A group of groups named from its few loose files (inspector, readline) is named for the level's folder instead;
// the largest such group only, and never without a folder or nested groups.
const procs = ['process.d.ts', 'async_hooks.d.ts', 'perf_hooks.d.ts', 'trace_events.d.ts', 'wasi.d.ts'];
const evts = ['events.d.ts', 'child_process.d.ts', 'cluster.d.ts', 'net.d.ts', 'readline.d.ts', 'tty.d.ts'];
const loose = ['inspector.d.ts', 'inspector.generated.d.ts', 'readline'];
const family = { paths: [...procs, ...evts, ...loose], nested: [procs, evts] };
const other = { paths: ['buffer.d.ts', 'buffer.buffer.d.ts', 'http.d.ts', 'https.d.ts', 'url.d.ts'], nested: [['http.d.ts', 'https.d.ts', 'url.d.ts']] };
assert.deepEqual(nameGroups([family, other], [], { folder: '@types/node' }).slice(0, 1), ['Node APIs']);
assert.notEqual(nameGroups([family, other])[0], 'Node APIs');   // no folder known: as before
assert.notEqual(nameGroups([{ ...family, nested: undefined }, other], [], { folder: '@types/node' })[0], 'Node APIs');
const py = { paths: ['a/model.py', 'a/model_io.py', 'a/views.py', 'a/view_list.py', 'a/zeta.py', 'a/zeta_cli.py', 'a/zeta_x.py'], nested: [['a/model.py', 'a/model_io.py'], ['a/views.py', 'a/view_list.py']] };
assert.equal(nameGroups([py, { paths: ['a/alpha.py', 'a/beta.py'] }], [], { folder: 'backend/whiteboard' })[0], 'Whiteboard modules');
// Two such siblings: only the larger is renamed, so names never repeat.
const twinsNames = nameGroups([family, { ...family, paths: family.paths.slice(0, -1).map(p => 'x/' + p), nested: family.nested.map(n => n.map(p => 'x/' + p)) }], [], { folder: 'node' });
assert.equal(new Set(twinsNames).size, 2);

console.log('naming.js ok');
