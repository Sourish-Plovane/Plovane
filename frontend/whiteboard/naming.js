/*
Input: The file paths (and optional one-line summaries) of each group drawn at one whiteboard level
Output: A short human name for each group, like "Auth & sessions", from the words that set it apart
Processing: Every path is cut into words (folders, then the file name without its extension, split at camelCase,
  snake_case, kebab-case and dots); stopwords, numbers and extensions are dropped and plurals folded together.
  Each word is scored tf-idf: how many of the group's files carry it, times how rare it is among the sibling
  groups, with file-name words worth more than folder words and summary words less. The one to three best words
  become the name, with words added until more than half the files carry one; when none do, the group's common
  folder, the file it gathers round, or (two or three files) the files themselves name it. Each added word must speak
  for a file the earlier ones miss; path words outrank summary-only words and whole file names outrank parts of them;
  run-together names split (boardfile -> Board file), versions are no words (http2 -> http) while numbers that are
  part of a name stay (ipv4, base64), qualifiers name nothing (isValidEmail -> email), and a name used above is widened.
  Function words (of, the, to, ...) never become name words, whatever the name was built from (a hub like functionsOf).
  CamelCase with acronyms splits with the acronyms shown in capitals (XMLParser -> XML parser) and a vendor prefix
  (NS, UI, RCT, RNC, EX, ABI49_0_0, or one most of the level's files share) is dropped: RNCSafeAreaView -> Safe area view.
  A card line that is only a deep path keeps its last two parts (pathTail: …/notifications/service).
  A word most of the level's file names start with (test_ in a tests folder) is left out of them, so test_plc.py is
  named by plc as a whole word; only words every sibling carries on a path (not just in a summary) count for nothing.
  listName leaves that lead word out too, names files by a word most of them carry (workbench.css, workbench.js,
  zoom-blend.js -> "Workbench") and lets a group's name among file names lead ("Whiteboard & tasks").
  A hub file named by a code (v8.d.ts) names its group only when its word is on most files, else the members' words
  do ("Stream & zlib"); a group of groups whose name comes from its few loose files, not its groups, is named for the
  level's folder and what its files are ("Node APIs"). A plumbing hub (_compat.py, typing.py: shims, type hints,
  constants) never names its group, and plumbing words name nothing while other words are on the files, unless most
  files carry one ("Compat & worker" -> "Server & workers"). Run-together names ending in parser, processor or
  pattern split (htmlparser -> HTML parser).
  Pure functions, no DOM.
Run: node frontend/whiteboard/tests/naming.test.js
Changed by: Claude Opus 5.5
Date: 2026-12-22
*/
(function (root) {
  'use strict';

  const MAX_WORDS = 2;           // "A & b" at most: a third word ("A, b & c") no longer fits a card's two title lines
  const COVER_WORDS = 3;         // words weighed for whether a name speaks for most files; only the best MAX_WORDS are shown
  const MAX_CHARS = 26;          // a two-word name longer than this ("Configuration & exceptions") drops its weaker word
  const KEEP_RATIO = 0.75;       // a second or third word must score at least this share of the best one
  const FILE_WEIGHT = 1, FOLDER_WEIGHT = 0.6, SUMMARY_WEIGHT = 0.35;
  const PART_WEIGHT = 0.7;       // a word only part of a file name (worker in worker_threads) never sits beside a whole one (zlib) that speaks for as many files
  const STOPWORDS = new Set((
    'a an and are as at be by for from in into is it its of on or the to with without this that these those via ' +
    'src lib libs source sources app apps pkg pkgs packages package internal common core shared misc base main ' +
    'index init mod module modules file files folder dir util utils helper helpers tool tools stuff new old tmp ' +
    'temp js jsx ts tsx mjs cjs py pyi css scss html htm json md txt yml yaml toml d min dist build out frontend ' +
    'backend server client code impl default v1 v2 handles handle uses use makes make gets get sets set does ' +
    'none what them they their which when where each every also than then only more less some other have were will ' +
    'your about after before over under just like used using shows show does done ' +
    // Adjectives that only qualify the noun after them (isValidEmail is about email, not "valid") name nothing alone,
    // nor do words that say how a function runs (dismissNotificationAsync is about notifications, not "async").
    'valid invalid async sync'
  ).split(' '));
  // Function words (articles, prepositions, conjunctions, pronouns, helper verbs) never name anything, wherever the name's
  // words come from: a hub file or function (functionsOf -> "Functions", never "Functions & of"), a folder, a file name.
  const FUNCTION_WORDS = new Set((
    'a an and or nor but if so as at by for from in into onto of off on to with without within via per vs than then ' +
    'the this that these those it its is are be been being was were am do does did done has have had will would can ' +
    'could should shall may might must not no we you he she they them their our your my his her who whom whose which ' +
    'what when where why how all any each every some such about after before over under up out'
  ).split(' '));
  const UPPER = new Set(['api', 'ui', 'ux', 'css', 'html', 'js', 'mcp', 'llm', 'ai', 'db', 'sql', 'cli', 'http',
    'https', 'url', 'json', 'id', 'io', 'sdk', 'jwt', 'oauth', 'smtp', 'ci', 'gpu', 'ml', 'pdf', 'csv', 'svg', 'sse',
    'xml', 'tcp', 'udp', 'dns', 'ssl', 'tls', 'ssh', 'ftp', 'rpc', 'uri', 'utc', 'gif', 'png', 'jpeg']);
  // Vendor prefixes on native class names (NSURLSession, UIViewController, RCTBridge, RNCSafeAreaView,
  // EXNotificationsHandler, ABI49_0_0...): a capitalised prefix before another word says whose code it is, never
  // what it does, so it is dropped from names. Lower-case ui-button keeps its word; a prefix alone (UI.js) stays.
  const VENDOR = new Set(['ns', 'ui', 'cg', 'ca', 'cf', 'cl', 'av', 'mk', 'sk', 'wk', 'rct', 'rn', 'rnc', 'rns', 'ex', 'abi']);
  // Acronyms seen in capitals in the names being named (XMLParser -> xml): shown in capitals like UPPER. Set while
  // nameGroups or listName runs (both synchronous), so display() needs no extra argument.
  let seenUpper = new Set();

  // Words whose number is part of the name, never a version: address families, encodings, hashes, number widths
  // (ipv4, utf8, base64, sha256, int32, float64). "ipv" or "base" alone would name something else or nothing.
  const NUMBERED = /^(ipv|utf|ucs|base|sha|int|uint|float|bigint|biguint|latin)\d+$/;
  // Input: text (string)  Output: string[]  Processing: Lower-case words of a name: fooBar_baz-qux.v2 -> foo, bar, baz, qux, v2 (a number after three letters or more is dropped: http2 -> http, unless it is part of the name: ipv4, base64).
  //   drop (optional; true or a Set of learned prefixes): the text is a file or folder name, so a vendor prefix is dropped (see dropVendor).
  const words = (text, drop) => { const t = tokens(text, !!drop); return (drop ? dropVendor(t, drop) : t)
    .map(w => w.toLowerCase()).map(w => NUMBERED.test(w) ? w : w.replace(/^([a-z]{3,})\d+$/, '$1')).filter(Boolean) };   // alpha12 -> alpha, http2 -> http, ipv4 stays

  // Input: text (string), isName (boolean)  Output: string[]  Processing: The words of a text in their own case, split at
  //   camelCase and acronym ends (RNCSafeAreaView -> RNC, Safe, Area, View; XMLParser -> XML, Parser); in a name, an Expo
  //   version prefix (ABI49_0_0) goes and a vendor prefix run into an acronym is cut off it (NSURL -> NS, URL).
  function tokens(text, isName) {
    const raw = String(text || '').replace(isName ? /^ABI\d+(?:_\d+)*_?(?=[A-Za-z])/ : /^$/, '')
      .replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2').split(/[^A-Za-z0-9]+/).filter(Boolean);
    if (!isName || !raw.length || !/^[A-Z]{4,}$/.test(raw[0])) return raw;
    const v = [...VENDOR].sort((a, b) => b.length - a.length).find(p => raw[0].toLowerCase().startsWith(p) && UPPER.has(raw[0].slice(p.length).toLowerCase()));
    return v ? [raw[0].slice(0, v.length), raw[0].slice(v.length), ...raw.slice(1)] : raw;
  }
  // Input: t (string)  Output: boolean  Processing: Whether a word was written as an acronym (2-5 capitals: RNC, XML, HTTP; not README).
  const isAcronym = t => /^[A-Z]{2,5}$/.test(t);
  // Input: toks (string[], own case), learned (true or Set of lower-case prefixes)  Output: string[]  Processing: The
  //   words without a leading vendor prefix: a known one (NS, UI, RCT, RNC, EX...) or one most of the level's files
  //   share (learned), unless it is a word in its own right (HTTPClient keeps HTTP). Nothing is dropped from a
  //   one-word name.
  function dropVendor(toks, learned) {
    if (toks.length < 2 || !isAcronym(toks[0])) return toks;
    const lead = toks[0].toLowerCase();
    return VENDOR.has(lead) || (learned instanceof Set && learned.has(lead) && !UPPER.has(lead)) ? toks.slice(1) : toks;
  }
  // Input: names (string[]: file names or paths)  Output: Set<string>  Processing: The acronym prefixes (lower-case)
  //   that lead most of the names (at least 3 and more than half): EXNotifications, EXBadge, EXSound -> ex.
  function learnVendor(names) {
    const counts = new Map(), list = (names || []).map(n => String(n).split('/').pop().replace(/^[._]+/, '').split('.')[0]).filter(Boolean);
    list.forEach(n => { const t = tokens(n, true); if (t.length >= 2 && isAcronym(t[0])) counts.set(t[0].toLowerCase(), (counts.get(t[0].toLowerCase()) || 0) + 1) });
    return new Set([...counts].filter(([, c]) => c >= 3 && c > list.length / 2).map(([k]) => k));
  }
  // Input: names (string[])  Output: Set<string>  Processing: The words the names write in capitals (XMLParser -> xml), vendor prefixes left out.
  const upperOf = (names, learned) => new Set((names || []).flatMap(n => String(n).split('/').flatMap(part => dropVendor(tokens(part.split('.')[0], true), learned || true)))
    .filter(isAcronym).map(t => t.toLowerCase()));

  // Input: word (string)  Output: string  Processing: The word with a plural ending folded: sessions -> session, queries -> query.
  const stem = word => word.length > 4 && word.endsWith('ies') ? word.slice(0, -3) + 'y'
    : word.length > 3 && /[^s]s$/.test(word) && !/(ss|us|is)$/.test(word) ? word.slice(0, -1) : word;

  // Input: word (string)  Output: boolean  Processing: Whether a word can name something (not a stopword, number or single letter).
  const meaningful = word => word.length >= 2 && !/^\d+$/.test(word) && !STOPWORDS.has(word) && !STOPWORDS.has(stem(word));

  // Input: path (string), learned (vendor prefixes), lead (string, optional)  Output: {folders: string[], file: string[]}
  //   Processing: The words of a path's folders and of its file name (extensions dropped); a lead word most of the
  //   level's file names start with (test_ in a tests folder, see learnLead) is left out while the name has others.
  function pathWords(path, learned, lead) {
    // A version is not a word: ts5.6 and python3.11 are named by their letters, never "ts5" cut from "ts5.6".
    const parts = String(path || '').replace(/\\/g, '/').split('/').filter(Boolean).map(p => p.replace(/^([A-Za-z]+)\d+(\.\d+)+/, '$1'));
    const name = (parts.pop() || '').replace(/^\.+/, '');
    const bare = name.includes('.') ? name.slice(0, name.indexOf('.')) || name : name;
    const drop = learned || true;
    const file = words(bare, drop).filter(meaningful);
    return { folders: parts.flatMap(p => words(p, drop)).filter(meaningful), file: lead && file.length > 1 && stem(file[0]) === lead ? file.slice(1) : file };
  }
  // Input: paths (string[]), learned (vendor prefixes)  Output: string  Processing: The word (stem) that leads most of the
  //   file names (at least 3 and more than half): test_plc.py, test_overlays.py, test_trace.py -> test. It says what
  //   kind of file every one is, so it names none of them and must not make plc.py a part of a longer name.
  function learnLead(paths, learned) {
    const counts = new Map();
    (paths || []).forEach(p => { const f = pathWords(p, learned).file; if (f.length > 1) counts.set(stem(f[0]), (counts.get(stem(f[0])) || 0) + 1) });
    const best = [...counts].sort((a, b) => b[1] - a[1])[0];
    return best && best[1] >= 3 && best[1] > (paths || []).length / 2 ? best[0] : '';
  }

  // Words that say how a file props up the code round it (a compatibility shim, type hints, constants), never what
  // that code does: _compat.py or typing.py gathers routing, headers or processors round it, so its word names neither
  // the group nor, while the group has other words, any part of it ("Compat & worker" -> the workers' own words).
  const PLUMBING = new Set(['compat', 'compatibility', 'typing', 'typings', 'type', 'types', 'shim', 'shims', 'polyfill', 'polyfills',
    'generic', 'generics', 'constant', 'constants', 'const', 'consts']);
  // Input: path (string)  Output: string[]  Processing: The words that name a hub file (app.py -> app; index.js, utils.py and _compat.py name nothing).
  const hubWords = path => { const name = String(path || '').split('/').pop().replace(/^[._]+/, ''); return words(name.split('.')[0], true).filter(w => w.length >= 2 && !/^\d+$/.test(w) && !FUNCTION_WORDS.has(w) && !PLUMBING.has(w) && !/^(index|init|main|mod|utils?|helpers?|common|base|misc|core|types?)$/.test(w)).slice(0, 2) };

  // A word that is a code, not a word: a letter or two and a number (v8, s3, h2, k8s). Versions are dropped before (http2 -> http).
  const CODE_WORD = /^[a-z]{1,2}\d+[a-z]?$/;
  // Type declaration files (.d.ts, .pyi) describe an API each: a folder of them is the folder's APIs.
  const DECLARATION = /\.d\.[cm]?ts$|\.pyi$/i;

  // Input: paths (string[])  Output: string  Processing: The deepest folder every path sits in ("" when they share none).
  function commonFolder(paths) {
    const split = (paths || []).map(p => String(p).replace(/\\/g, '/').split('/').filter(Boolean).slice(0, -1));
    if (!split.length) return '';
    const shared = [];
    for (let i = 0; split.every(s => i < s.length && s[i] === split[0][i]); i++) shared.push(split[0][i]);
    return shared.join('/');
  }

  // Run-together file names split where a common code noun ends them (boardfile -> board file, inlinepatterns -> inline
  // patterns); real words stay whole.
  const COMPOUND_TAIL = /^([a-z]{3,}?)(file|files|view|views|list|map|path|name|names|parser|parsers|processor|processors|pattern|patterns)$/;
  const WHOLE = new Set(['makefile', 'dockerfile', 'procfile', 'gemfile', 'jenkinsfile', 'rakefile', 'profile', 'profiles',
    'preview', 'previews', 'overview', 'review', 'reviews', 'interview', 'playlist', 'checklist', 'wishlist', 'bitmap',
    'sitemap', 'roadmap', 'heatmap', 'mindmap', 'classpath', 'xpath', 'filename', 'filenames', 'pathname', 'surname',
    'username', 'usernames', 'nickname', 'hostname', 'dirname', 'basename', 'rename', 'codename', 'webview', 'listview']);
  // Input: word (string)  Output: string  Processing: How a word is shown: acronyms in capitals (api -> API, apis -> APIs), run-together names split (boardfile -> board file), the rest as is.
  const display = word => {
    if (/\s/.test(word)) return word.split(/\s+/).map(display).join(' ');   // a phrase: each word shown as it would be alone
    if (UPPER.has(word) || seenUpper.has(word)) return word.toUpperCase();
    if (NUMBERED.test(word) && /^(ipv|utf|ucs|sha)/.test(word)) return word.replace(/^[a-z]+/, p => p === 'ipv' ? 'IPv' : p.toUpperCase());   // IPv4, UTF8, SHA256
    if (/s$/.test(word) && (UPPER.has(word.slice(0, -1)) || seenUpper.has(word.slice(0, -1)))) return word.slice(0, -1).toUpperCase() + 's';
    const m = !WHOLE.has(word) && COMPOUND_TAIL.exec(word);
    return m ? `${display(m[1])} ${m[2]}` : word;   // htmlparser -> HTML parser
  };

  // Input: list (string[])  Output: string  Processing: "A", "A & b" or "A, b & c", capitalised once at the start; function
  //   words are taken out of every part ("functions of" -> "functions") and a part left empty is dropped, unless nothing would be left.
  function join(list) {
    const clean = list.map(part => { const ws = String(part).split(/[\s_-]+/).filter(Boolean); return ws.some(w => FUNCTION_WORDS.has(w.toLowerCase())) ? ws.filter(w => !FUNCTION_WORDS.has(w.toLowerCase())).join(' ') : String(part) }).filter(Boolean);
    const shown = (clean.length ? clean : list).map(display);
    const text = shown.length <= 2 ? shown.join(' & ') : `${shown.slice(0, -1).join(', ')} & ${shown[shown.length - 1]}`;
    return text ? text[0].toUpperCase() + text.slice(1) : text;
  }

  // Input: parts (string[], best first)  Output: string  Processing: The name built to fit a card: at most MAX_WORDS parts,
  //   and when the joined name is longer than MAX_CHARS the weaker (later) part is dropped rather than left for the card to cut.
  function fit(parts) {
    const kept = parts.filter(Boolean).slice(0, MAX_WORDS);
    while (kept.length > 1 && join(kept).length > MAX_CHARS) kept.pop();
    return join(kept.length ? kept : parts);
  }

  // Qualifiers that say how, never what: dismissNotificationAsync and DismissAllNotificationsAsync are both about dismissing notifications.
  const QUALIFIERS = new Set('async sync await all any each every some none default base generic simple basic my own'.split(' '));
  // Input: name (string)  Output: string[]  Processing: The words a file or group name is about: camelCase split, extensions and qualifiers dropped.
  const nameWords = (name, learned) => words(String(name || '').split('/').pop().replace(/^[._]+/, '').replace(/^([A-Za-z]+)\d+(\.\d+)+/, '$1').split('.')[0], learned || true)
    .filter(w => w.length >= 2 && !/^\d+$/.test(w) && !FUNCTION_WORDS.has(w) && !QUALIFIERS.has(w));
  // A package's __init__.py or index.js says only "this folder"; a file named so never names its group while siblings say more.
  const PACKAGE_FILE = /^(?:__init__|__main__|index|mod)(?:\.[a-z0-9]+)*$/i;

  /*
   * Input: names (string[]: file or group names, shown order)
   * Output: string
   * Processing: A short name for a few files or groups. Words every name shares collapse into one phrase
   *   (DismissAllNotificationsAsync + dismissNotificationAsync -> "Dismiss notifications", the plural kept when any
   *   name has it); with none shared, the names' own words, at most two joined by "&" and fitted to a card. Package
   *   files (__init__.py, index.js) are left out while other names remain. "" when nothing is left.
   */
  function listName(names) {
    const prev = seenUpper, learned = learnVendor(names);
    seenUpper = new Set([...prev, ...upperOf(names, learned)]);
    try { return listNameOf(names, learned) } finally { seenUpper = prev }
  }
  function listNameOf(names, learned) {
    const all = [...new Set((names || []).map(String).filter(Boolean))];
    const kept = all.filter(n => !PACKAGE_FILE.test(n.split('/').pop().replace(/^\.+(?=[^.])/, '')));
    const named = (kept.length ? kept : all).map(n => ({ raw: n, ws: nameWords(n, learned) })).filter(x => x.ws.length);
    // Plumbing words (_compat.py beside server.py and workers.py) name nothing unless most names carry one.
    const plumbed = named.filter(x => x.ws.some(w => PLUMBING.has(w))).length * 2 > named.length;
    const unplumbed = plumbed ? named : named.map(x => ({ ...x, ws: x.ws.filter(w => !PLUMBING.has(w)) })).filter(x => x.ws.length);
    const list = unplumbed.length ? unplumbed : named;
    if (!list.length) return fit(all.map(n => n.split('/').pop().replace(/^([A-Za-z]+)\d+(\.\d+)+/, '$1').split('.')[0].replace(/^[._]+|[._]+$/g, '').replace(/[_-]+/g, ' ')).filter(Boolean));
    if (list.length >= 2) {
      const shared = list[0].ws.filter(w => meaningful(w) && list.every(x => x.ws.some(v => stem(v) === stem(w))));
      // Too long a phrase keeps its last words: the head noun comes last (RNCSafeAreaViewManager -> "Area view manager",
      // never "Safe area view" for every RNCSafeAreaView* file).
      const uniq = [...new Set(shared.map(stem))].slice(-3);
      if (uniq.length) {
        const shown = uniq.map(k => { const forms = list.flatMap(x => x.ws.filter(v => stem(v) === k)); return forms.find(v => v !== k && v.endsWith('s')) || forms[0] });
        let phrase = shown.map(display).join(' ');
        while (shown.length > 1 && phrase.length > MAX_CHARS) { shown.shift(); phrase = shown.map(display).join(' ') }
        return phrase[0].toUpperCase() + phrase.slice(1);
      }
    }
    // A word most names start with (test_ in a tests folder) says what kind each is, not what it is about: left out
    // while a name has other words. A word most names carry names them alone; else a group's name among file names
    // (it speaks for several files), or a word some names carry, leads, before the names that lack it, the shortest
    // first: "Whiteboard & tasks" for a Whiteboard group beside test_secret_store.py, test_tasks.py, test_trace.py.
    const leads = new Map();
    list.forEach(x => { if (x.ws.length > 1) leads.set(stem(x.ws[0]), (leads.get(stem(x.ws[0])) || 0) + 1) });
    const lead = [...leads].find(([, c]) => c >= 3 && c > list.length / 2);
    const own = lead ? list.map(x => x.ws.length > 1 && stem(x.ws[0]) === lead[0] ? { ...x, ws: x.ws.slice(1) } : x) : list;
    const counts = new Map();
    own.forEach(x => new Set(x.ws.filter(meaningful).map(stem)).forEach(k => counts.set(k, (counts.get(k) || 0) + 1)));
    const common = [...counts].filter(([, c]) => c >= 2 && c < own.length).sort((a, b) => b[1] - a[1])[0];
    if (common && own.length >= 3) {
      // Carried by most names, the word alone names them (workbench.css, workbench.js, zoom-blend.js -> "Workbench").
      const forms = own.flatMap(x => x.ws.filter(v => stem(v) === common[0])), word = forms.find(v => v !== common[0] && v.endsWith('s')) || forms[0];
      if (common[1] > own.length / 2) return fit([word]);
    }
    // A group's name: capitalised, no extension, not a file (Makefile), among two or more file names with extensions.
    const groups = own.filter(x => /^[A-Z][a-z]/.test(x.raw) && !x.raw.includes('.') && !WHOLE.has(x.raw.toLowerCase()) && !/^(readme|license|licence|changelog|notice|authors|copying)$/i.test(x.raw));
    if (groups.length === 1 && own.filter(x => x.raw.includes('.')).length >= 2) {
      const rest = own.filter(x => x !== groups[0]).sort((a, b) => a.ws.length - b.ws.length);
      return fit([groups[0].ws.join(' '), ...rest.map(x => x.ws.join(' '))]);
    }
    if (common && own.length >= 3) {
      const forms = own.flatMap(x => x.ws.filter(v => stem(v) === common[0])), word = forms.find(v => v !== common[0] && v.endsWith('s')) || forms[0];
      const rest = own.filter(x => !x.ws.some(v => stem(v) === common[0])).sort((a, b) => a.ws.length - b.ws.length);
      return fit([word, ...rest.map(x => x.ws.join(' '))]);
    }
    return fit([...new Set(own.map(x => x.ws.join(' ')))]);
  }

  /*
   * Input: group ({paths: string[], summaries?: string[]})
   * Output: {weights: Map<string, number>, forms: Map<string, Map<string, number>>, size: number}
   * Processing: Each stem's term weight in the group: the share of its files whose name (1), folders (0.6) or
   *   summary (0.35) carry it, counted once per file at the best weight; a package file's (__init__.py, index.js)
   *   summary counts only when the group holds nothing else. forms counts the spellings seen, so the
   *   name shows "sessions" when the files say sessions.
   */
  function termWeights(group, learned, lead) {
    const paths = (group && group.paths) || [], summaries = (group && group.summaries) || [];
    const weights = new Map(), forms = new Map(), carried = [];
    const size = Math.max(1, paths.length);
    // A package file's summary ("Sets up the ops package and exposes a, b and c") repeats its siblings' words: it ranks
    // nothing while the group holds other files.
    const quiet = paths.some(p => !PACKAGE_FILE.test(String(p).split('/').pop()));
    paths.forEach((path, i) => {
      const best = new Map();
      const add = (word, weight) => {
        const key = stem(word);
        if (weight > (best.get(key) || 0)) best.set(key, weight);
        if (!forms.has(key)) forms.set(key, new Map());
        forms.get(key).set(word, (forms.get(key).get(word) || 0) + 1);
      };
      const { folders, file } = pathWords(path, learned, lead);
      folders.forEach(w => add(w, FOLDER_WEIGHT));
      file.forEach(w => add(w, file.length > 1 ? FILE_WEIGHT * PART_WEIGHT : FILE_WEIGHT));
      carried.push(new Set(best.keys()));   // a name speaks for a file when its path says so (summaries only rank words)
      if (!(quiet && PACKAGE_FILE.test(String(path).split('/').pop()))) words(summaries[i]).filter(w => w.length >= 4 && meaningful(w)).forEach(w => add(w, SUMMARY_WEIGHT));
      best.forEach((weight, key) => weights.set(key, (weights.get(key) || 0) + weight / size));
    });
    return { weights, forms, size, carried };
  }

  // Input: g (termWeights result), keys (string[])  Output: number  Processing: How many of the group's files carry at least one of the words.
  const covered = (g, keys) => g.carried.filter(best => keys.some(k => best.has(k))).length;

  /*
   * Input: groups ({paths: string[], summaries?: string[], hub?: string, nested?: string[][]}[])  (siblings: the groups
   *   shown side by side; hub is the file the group's files gather round, when there is one; nested the paths of each
   *   group inside it), avoid (string[], optional: names already used above or beside the level), context ({folder?:
   *   string}, optional: the folder the level shows, as @types/node)
   * Output: string[]
   * Processing: One name per group. tf-idf over the sibling groups: tf is the group's term weight, idf is
   *   log(1 + groups / groups carrying the word), so a word every sibling shares counts for little. The best
   *   word, plus up to two more scoring at least KEEP_RATIO of it that each speak for a file the others miss, make
   *   the name; path words come before summary-only words, whole file names before parts of them; ties break alphabetically so the
   *   same groups always get the same names. A group no word sets apart is named after its common folder, then
   *   "Files". A hub named by a code (v8) names the group only when its word is on most files; a group of groups named
   *   from its loose files is named for context.folder ("Node APIs"). Names that would repeat among siblings, or
   *   repeat a name in avoid, get the next distinctive word added.
   */
  function nameGroups(groups, avoid, context) {
    const paths = (groups || []).flatMap(g => (g && g.paths) || []), learned = learnVendor(paths);
    const prev = seenUpper;
    seenUpper = new Set([...prev, ...upperOf(paths, learned)]);
    try { return nameGroupsOf(groups, avoid, learned, context) } finally { seenUpper = prev }
  }
  function nameGroupsOf(groups, avoid, learned, context) {
    const lead = learnLead((groups || []).flatMap(g => (g && g.paths) || []), learned);
    const list = (groups || []).map(g => termWeights(g, learned, lead));
    const df = new Map();
    list.forEach(g => g.weights.forEach((w, key) => { if (w > 0) df.set(key, (df.get(key) || 0) + 1) }));
    // How many groups carry a word on a file's path (not only in summaries): "whiteboard" said in some summary of every
    // group of a whiteboard's tests still names the one group whose files are test_whiteboard_*.
    const pathDf = new Map();
    list.forEach(g => new Set(g.carried.flatMap(c => [...c])).forEach(key => pathDf.set(key, (pathDf.get(key) || 0) + 1)));
    const n = list.length;
    const ranked = list.map(g => [...g.weights].map(([key, tf]) => {
      const idf = n > 1 ? Math.log(1 + n / df.get(key)) / Math.log(1 + n) : 1;   // 1 for a word only this group has
      // A word every one of three or more siblings carries on a path (test in a tests folder) sets none of them apart.
      return [key, n >= 3 && pathDf.get(key) === n ? 0 : tf * idf];
    }).filter(([, score]) => score > 0.05).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])))
      // Words a file's path carries name the group; words only summaries carry ("plain English") rank below them all,
      // and name it only when no path word sets it apart.
      .map((r, i) => { const onPath = ([key]) => list[i].carried.some(c => c.has(key)); return [...r.filter(onPath), ...r.filter(x => !onPath(x))] });
    // A hub whose name is a code (v8.d.ts, s3.py: a letter or two and a number) tells only those who know it what the
    // files round it are about: unless its word is on most of the files, the members' own words name the group.
    const codeHub = groups.map((grp, i) => {
      const hw = grp && grp.hub ? hubWords(grp.hub) : [];
      return hw.length > 0 && hw.every(w => CODE_WORD.test(w)) && covered(list[i], hw.map(stem)) < Math.floor(list[i].size / 2) + 1 ? new Set(hw.map(stem)) : null;
    });
    codeHub.forEach((drop, i) => { if (drop) ranked[i] = ranked[i].filter(([key]) => !drop.has(key)) });
    // Plumbing words (compat, typing) name nothing while a group has another word on its files' paths, unless most of
    // its files carry one (compat.py, compat_win.py: that group is the compatibility code).
    ranked.forEach((r, i) => {
      const kept = r.filter(([key]) => !PLUMBING.has(key) || covered(list[i], [key]) >= Math.floor(list[i].size / 2) + 1);
      if (kept.length < r.length && kept.some(([key]) => list[i].carried.some(c => c.has(key)))) ranked[i] = kept;
    });
    const surface = (g, key) => [...g.forms.get(key)].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0][0];
    const pick = (i, count) => {
      const r = ranked[i];
      if (!r.length) return [];
      const keys = [];   // as for names: a later word must speak for a file the earlier ones miss
      r.slice(0, count + 3).filter(([, s], j) => j === 0 || s >= r[0][1] * KEEP_RATIO).forEach(([key]) => {
        if (keys.length < count && (!keys.length || covered(list[i], [...keys, key]) > covered(list[i], keys))) keys.push(key);
      });
      return keys.map(key => surface(list[i], key));
    };
    // A name must speak for most of the group's files: words are added (up to three) until more than half the
    // files carry one of them. When no words do: the group's common folder, else (two or three files) the files
    // themselves ("App & theme"), else the words that cover the most.
    const majority = g => Math.floor(g.size / 2) + 1;
    const stemsOf = i => (groups[i].paths || []).map(p => { const f = pathWords(p, learned, lead).file; return f.length ? f.join(' ') : String(p).split('/').pop().replace(/^([A-Za-z]+)\d+(\.\d+)+/, '$1').split('.')[0] });
    // A one-word name whose word always comes with another in the same file names (dismissNotificationAsync,
    // DismissAllNotificationsAsync) takes that word too, as a phrase in the files' order: "Dismiss notifications".
    const shared = (i, key) => {
      const g = list[i], top = ranked[i][0][1];
      const named = (groups[i].paths || []).map(p => pathWords(p, learned, lead).file.map(stem)).filter(f => f.includes(key));
      if (named.length < 2) return '';
      const next = ranked[i].find(([k, sc]) => k !== key && sc >= top * KEEP_RATIO && named.every(f => f.includes(k)));
      if (!next) return '';
      const order = [key, next[0]].sort((a, b) => named[0].indexOf(a) - named[0].indexOf(b));
      const plural = k => [...g.forms.get(k).keys()].find(w => w !== k && stem(w) === k && w.endsWith('s'));   // several files: "notifications"
      const phrase = order.map((k, j) => display(j === order.length - 1 && plural(k) || surface(g, k))).join(' ');
      return phrase.length <= MAX_CHARS ? phrase[0].toUpperCase() + phrase.slice(1) : '';
    };
    const names = list.map((g, i) => {
      // A second or third word must also speak for a file the words before it miss: agent-chat.js and agent-studio.js
      // make "Agent", never "Agent, chat & studio".
      const keys = [];
      ranked[i].slice(0, COVER_WORDS).filter(([, s], j) => j === 0 || s >= ranked[i][0][1] * KEEP_RATIO)
        .forEach(([key]) => { if (!keys.length || covered(g, [...keys, key]) > covered(g, keys)) keys.push(key) });
      while (keys.length && keys.length < COVER_WORDS && covered(g, keys) < majority(g)) {
        const gain = k => covered(g, [...keys, k]) - covered(g, keys);
        // Only words that set the group apart: one every sibling carries (test_ in a tests folder) names none of them.
        const next = ranked[i].map(([key]) => key).filter(k => !keys.includes(k) && (n < 2 || df.get(k) < n) && gain(k) > 0).sort((a, b) => gain(b) - gain(a))[0];
        if (!next) break;
        keys.push(next);
      }
      // Files gathered round one file they all use (grouping.js "near" groups): that file names the group unless one
      // or two words already speak for most of the files.
      const hub = groups[i].hub && !codeHub[i] ? hubWords(groups[i].hub) : [];
      if (keys.length === 1 && covered(g, keys) >= majority(g)) {
        const phrase = shared(i, keys[0]);
        if (phrase) return phrase;
      }
      if (keys.length && covered(g, keys) >= majority(g) && (keys.length <= 2 || !hub.length)) return fit(keys.map(k => surface(g, k)));
      const folder = commonFolder(groups[i].paths || []).split('/').pop();
      const files = [...new Set(stemsOf(i))];
      if (hub.length && files.length > 3) return fit(hub);
      if (folder) return join(words(folder, true).length ? [words(folder, true).join(' ')] : [folder]);
      // Two or three files: the words they share ("Dismiss notifications"), else the files themselves when short.
      const own = groups[i].paths || [];   // listName leaves package files (__init__.py) out while others remain
      if (own.length >= 2 && own.length <= 3) {
        const listed = listName(own);
        if (listed && listed.split(/ & |, /).length <= MAX_WORDS && (files.join(' ').split(' ').length <= 3 || !listed.includes(' & '))) return listed;
      }
      if (hub.length) return fit(hub);
      // No words speak for most files: the words that stand out most (as before), never a long "& more" list.
      const top = pick(i, COVER_WORDS);
      if (top.length) return fit(top);
      return folder ? join(words(folder, true).length ? [words(folder, true).join(' ')] : [folder]) : 'Files';
    });
    // A group holding groups of its own (a family of clusters) whose name comes from its few loose files rather than
    // from its groups (its words are on more loose files than grouped ones: "Inspector & readline" over Process,
    // Events and Console groups) says little of what it holds. It is named instead for the folder the level shows and
    // what its files are: "Node APIs" for @types/node's declarations (.d.ts, .pyi), "<Folder> modules" otherwise.
    // Only the largest such group per level takes it, so siblings never share a name.
    const folderWord = (() => {
      const parts = String((context && context.folder) || '').replace(/\\/g, '/').split('/').filter(Boolean);
      for (let p = parts.length - 1; p >= 0; p--) { const ws = words(parts[p], true).filter(meaningful); if (ws.length && ws.length <= 2) return ws.join(' ') }
      return '';
    })();
    if (folderWord) {
      const lost = groups.map((grp, i) => {
        const nested = (grp && grp.nested) || [];
        const inside = new Set(nested.flat());
        if (nested.length < 2 || grp.hub || inside.size * 2 < list[i].size) return false;
        const keys = words(names[i]).map(stem), hits = [0, 0];   // files carrying a name word: [inside groups, loose]
        (grp.paths || []).forEach((p, j) => { if (keys.some(k => list[i].carried[j].has(k))) hits[inside.has(p) ? 0 : 1]++ });
        return hits[1] > hits[0];
      });
      const best = lost.map((l, i) => l ? i : -1).filter(i => i >= 0).sort((a, b) => list[b].size - list[a].size || a - b)[0];
      if (best != null) {
        const paths = groups[best].paths || [];
        const kind = paths.filter(p => DECLARATION.test(p)).length * 2 > paths.length ? 'apis' : 'modules';
        const name = join([`${folderWord} ${kind}`]);
        const clash = new Set([...(avoid || []), ...names.filter((_, j) => j !== best)].map(a => String(a).toLowerCase()));
        if (!clash.has(name.toLowerCase()) && name.length <= MAX_CHARS) names[best] = name;
      }
    }
    // Siblings with the same name: widen each with its next best word that the others lack.
    const seen = new Map();
    names.forEach((name, i) => { if (!seen.has(name)) seen.set(name, []); seen.get(name).push(i) });
    seen.forEach(indexes => {
      if (indexes.length < 2) return;
      indexes.forEach(i => {
        const used = new Set(pick(i, COVER_WORDS).map(stem));
        const extra = ranked[i].find(([key]) => !used.has(key) && indexes.some(j => j !== i && !list[j].weights.has(key)));
        if (extra) names[i] = fit([...pick(i, MAX_WORDS - 1), surface(list[i], extra[0])]);
      });
    });
    // A name already in use above or beside the level (a group inside "Console" also gathered round console.py) gets
    // the next word that speaks for files its name misses: "Console & screen", never a second "Console".
    const taken = new Set((avoid || []).map(a => String(a).toLowerCase()));
    names.forEach((name, i) => {
      if (!taken.has(name.toLowerCase())) return;
      const shown = new Set(words(name).map(stem));
      const g = list[i], have = [...shown].filter(k => g.weights.has(k));
      const extra = ranked[i].find(([key]) => !shown.has(key) && g.carried.some(c => c.has(key)) && covered(g, [...have, key]) > covered(g, have));
      if (extra) names[i] = fit([words(name).join(' '), surface(g, extra[0])]);
    });
    return names;
  }

  // Input: paths (string[]), siblings (string[][]), summaries (string[])  Output: string  Processing: The name of one group of paths, set against the sibling groups' paths.
  const groupName = (paths, siblings, summaries) =>
    nameGroups([{ paths, summaries }, ...(siblings || []).map(p => ({ paths: p }))])[0];

  // Input: text (string), path (string)  Output: string  Processing: A card line that is only the block's own path (no
  // summary known) keeps its last two parts, "…/notifications/service" (only the last past 30 characters): a deep path
  // has no space to wrap at and ran past the card's edge cut mid-word, and the breadcrumb already says where the card
  // is. Any other text is kept.
  const pathTail = (text, path) => {
    const t = String(text || '');
    if (!path || t !== String(path) || /\s/.test(t)) return t;
    const parts = t.split('/').filter(Boolean);
    if (parts.length <= 2) return t;
    const two = `…/${parts.slice(-2).join('/')}`;
    return two.length > 30 ? `…/${parts[parts.length - 1]}` : two;
  };

  const api = { words, stem, pathWords, commonFolder, nameGroups, groupName, listName, fit, pathTail, MAX_WORDS, MAX_CHARS };
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.PlovaneNaming = api;
})(typeof window !== 'undefined' ? window : typeof globalThis !== 'undefined' ? globalThis : this);
