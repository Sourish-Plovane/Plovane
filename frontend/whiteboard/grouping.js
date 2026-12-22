/*
Input: The blocks one level of the whiteboard would show (folders, files, functions) and the arrows between them
Output: The same blocks gathered into a few named groups, nested where needed, when there are too many to read at once
Processing: Files that belong together become one group: tests, docs, settings, images and fonts, package
  files, files that share a name or first word (explorer.js + explorer.css; agent-chat, agent-studio), and
  files that import each other (named after the file they gather round). Still too many: the rest gather by
  language (unless one language holds most of them), then into name ranges, so no level shows more than MAX_CARDS.
  Then levels are tidied: groups of fewer than MIN_GROUP files open into their level while it still fits, and no
  level shows two cards or fewer that only lead to another level. Subtitles list the files inside. Groups are only
  drawn, never written to the project, and a group of one is just that block. Shared-name groups are named by the
  words the names share (RNCSafeAreaView.h/.m -> "Safe area view"), and no group repeats the group it sits in.
Changed by: Claude Code
Date: 2026-12-22
*/
(function (root) {
  'use strict';

  const MAX_CARDS = 12;          // more cards than this at one level are hard to read: group them
  const MIN_GROUP = 4;           // a group of fewer files is a zoom level that says little: keep them loose when they fit
  const ROLES = [                // checked in order; the first that matches names the group
    ['tests', 'Tests', 'Checks that the code works', (n, b) => b.kind === 'folder' ? /^(tests?|__tests__|spec|specs|e2e)$/i.test(n) : /(^test_|_test\.[a-z]+$|\.(test|spec)\.[a-z]+$|^conftest\.py$)/i.test(n)],
    ['docs', 'Docs', 'Notes and guides', (n, b) => b.kind !== 'folder' && (/\.(md|mdx|rst|txt)$/i.test(n) && !/^requirements/i.test(n) || /^(LICENSE|NOTICE|CHANGELOG|AUTHORS|THIRD_PARTY_LICENSES)(\.|$)/i.test(n)) || b.kind === 'folder' && /^docs?$/i.test(n)],
    ['config', 'Settings', 'How the project is built, run and deployed', (n, b) => b.kind !== 'folder' && (/\.(json|jsonc|ya?ml|toml|ini|cfg|conf|env|lock)$/i.test(n) || /^(Dockerfile|Makefile|Procfile|requirements.*\.txt|setup\.(py|cfg)|pyproject\.toml|tsconfig.*|vite\.config\..*|webpack\.config\..*|\.env(\.[\w.-]+)?|wrangler\..*)$/i.test(n))],
    ['assets', 'Images and fonts', 'Pictures, icons, fonts and media', (n, b) => b.kind === 'folder' ? /^(img|images|icons|fonts|media|assets|static)$/i.test(n) : /\.(png|jpe?g|gif|svg|ico|webp|avif|woff2?|ttf|otf|eot|mp[34]|webm|mov|wav|pdf)$/i.test(n)],
    ['package', 'Package files', 'Files that set up the package', (n, b) => b.kind !== 'folder' && /^(__init__|__main__)\.py$/.test(n)],
    ['vendor', 'Outside code', 'Code copied in from other projects', (n, b) => b.kind === 'folder' && /^(vendor|third_party|external|node_modules|__pycache__)$/i.test(n)],
    ['build', 'Build output', 'Files the build makes', (n, b) => b.kind === 'folder' && /^(dist|build|out|target|coverage|htmlcov|\.next|\.nuxt|site-packages|.*\.egg-info)$/i.test(n)],
  ];
  const LANGUAGES = [
    [/\.py$/i, 'Python modules'], [/\.(tsx?|mts|cts)$/i, 'TypeScript'], [/\.(jsx?|mjs|cjs)$/i, 'JavaScript'],
    [/\.(css|scss|sass|less)$/i, 'Styles'], [/\.html?$/i, 'Pages'], [/\.go$/i, 'Go'], [/\.rs$/i, 'Rust'],
    [/\.(java|kt)$/i, 'Java and Kotlin'], [/\.rb$/i, 'Ruby'], [/\.(sh|bash|zsh|ps1)$/i, 'Scripts'], [/\.sql$/i, 'SQL'],
  ];

  // A package's __init__.py or index.js says only "this folder": listed last, after the files that say more.
  const PACKAGE_FILE = /^(?:__init__|__main__)\.py$|^index\.[a-z]+$/i;
  // Input: b (object)  Output: string  Processing: The block's file or folder name, as shown.
  const nameOf = b => b.isGroup ? b.name : String(b.name || b.path || b.id || '').split('/').pop();
  // Input: n (string)  Output: string  Processing: A file name without its extensions: explorer.test.js -> explorer.
  const stemOf = n => n.replace(/^\.+/, '').split('.')[0].toLowerCase();
  // Input: n (string)  Output: string[]  Processing: The words of a name: agent-chat -> agent, chat; memoryBoard -> memory, board;
  //   acronyms end where the next word starts, as in naming.js: RNCSafeAreaView -> rnc, safe, area, view; HTTPServer -> http, server.
  const wordsOf = n => n.replace(/^\.+/, '').split('.')[0].replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2').split(/[\s\-_]+/).filter(Boolean).map(w => w.toLowerCase());
  // Input: s (string)  Output: string  Processing: s with a capital first letter.
  const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;
  // Input: list (object[])  Output: string  Processing: "a, b and 3 more" from the blocks' names.
  const listing = list => { const all = list.map(nameOf), rest = all.filter(n => !PACKAGE_FILE.test(n)), names = rest.length ? [...rest, ...all.filter(n => PACKAGE_FILE.test(n))] : all; return names.length <= 3 ? names.join(', ') : `${names.slice(0, 3).join(', ')} and ${names.length - 3} more` };

  /*
   * Input: blocks (object[]), edges ([string, string][])
   * Output: object[][]
   * Processing: Blocks that import or call each other, as clusters of two or more. Greedy modularity: start with
   *   one cluster per block and keep merging the two clusters whose merge most raises modularity (more arrows inside
   *   clusters than chance would give), never past a third of the blocks, so no single cluster swallows the level.
   *   Blocks left alone then join the cluster they have most arrows to. Ties break by id, so the same project always
   *   gives the same clusters. Fine for the few hundred blocks one level holds.
   */
  function clusters(blocks, edges) {
    const ids = blocks.map(b => b.id), index = new Map(ids.map((id, i) => [id, i])), n = ids.length;
    const w = new Map(); let total = 0;                       // weight between two blocks, keyed "i,j" with i < j
    for (const [s, t] of edges || []) {
      const a = index.get(s), b = index.get(t);
      if (a == null || b == null || a === b) continue;
      const k = a < b ? `${a},${b}` : `${b},${a}`;
      w.set(k, (w.get(k) || 0) + 1); total++;
    }
    if (!total) return [];
    const cap = Math.max(3, Math.ceil(n / 3));
    const member = ids.map((_, i) => i);                      // block -> its cluster
    const size = new Map(ids.map((_, i) => [i, 1]));
    const deg = new Map(ids.map((_, i) => [i, 0]));           // cluster -> sum of its blocks' arrow ends
    const between = new Map();                                // "c,d" (c < d) -> arrows between clusters c and d
    for (const [k, v] of w) { const [a, b] = k.split(',').map(Number); deg.set(a, deg.get(a) + v); deg.set(b, deg.get(b) + v); between.set(k, v) }
    const m2 = 2 * total;
    for (;;) {
      let best = null, gain = 1e-9;
      for (const [k, v] of between) {
        const [c, d] = k.split(',').map(Number);
        if (size.get(c) + size.get(d) > cap) continue;
        const dq = v / total - 2 * (deg.get(c) / m2) * (deg.get(d) / m2);
        if (dq > gain || (best && Math.abs(dq - gain) < 1e-12 && k < best)) { gain = dq; best = k }
      }
      if (!best) break;
      const [c, d] = best.split(',').map(Number);              // fold d into c
      for (let i = 0; i < n; i++) if (member[i] === d) member[i] = c;
      size.set(c, size.get(c) + size.get(d)); size.delete(d);
      deg.set(c, deg.get(c) + deg.get(d)); deg.delete(d);
      for (const [k, v] of [...between]) {
        const [x, y] = k.split(',').map(Number);
        if (x !== d && y !== d) continue;
        between.delete(k);
        const o = x === d ? y : x;
        if (o === c) continue;
        const nk = c < o ? `${c},${o}` : `${o},${c}`;
        between.set(nk, (between.get(nk) || 0) + v);
      }
    }
    // Blocks still alone join the cluster (of two or more) they have most arrows to, if it has room.
    const count = new Map(); member.forEach(c => count.set(c, (count.get(c) || 0) + 1));
    for (let i = 0; i < n; i++) {
      if (count.get(member[i]) > 1) continue;
      const votes = new Map();
      for (const [k, v] of w) {
        const [a, b] = k.split(',').map(Number), o = a === i ? b : b === i ? a : -1;
        if (o >= 0 && count.get(member[o]) > 1) votes.set(member[o], (votes.get(member[o]) || 0) + v);
      }
      const pick = [...votes].filter(([c]) => count.get(c) < cap).sort((x, y) => y[1] - x[1] || x[0] - y[0])[0];
      if (pick) { count.set(member[i], 0); member[i] = pick[0]; count.set(pick[0], count.get(pick[0]) + 1) }
    }
    const byCluster = new Map();
    blocks.forEach((b, i) => { if (!byCluster.has(member[i])) byCluster.set(member[i], []); byCluster.get(member[i]).push(b) });
    // A cluster leads with the block most tied to the rest of it (arrows inside the cluster), so a file the whole
    // level imports (a registry, a utils module) does not name a cluster it only touches; ties go to all arrows.
    const degree = (b, inside) => { const i = index.get(b.id); let d = 0; for (const [k, v] of w) { const [x, y] = k.split(',').map(Number); const o = x === i ? y : y === i ? x : -1; if (o >= 0 && (!inside || inside.has(o))) d += v } return d };
    return [...byCluster.values()].filter(c => c.length >= 2).map(c => {
      const inside = new Set(c.map(b => index.get(b.id)));
      return c.sort((a, b) => degree(b, inside) - degree(a, inside) || degree(b) - degree(a) || nameOf(a).localeCompare(nameOf(b)));
    });
  }

  /*
   * Input: list (object[]), edges ([string, string][]), max (number)
   * Output: object[] | null
   * Processing: The blocks as at most `max` units, or null when they already fit. A unit is a block, or a group
   *   {isGroup: true, key, name, summary, members} whose members are blocks or groups. Pure: the same blocks and
   *   arrows always give the same groups.
   */
  function group(list, edges = [], max = MAX_CARDS, depth = 0) {
    if (!Array.isArray(list) || list.length <= max) return null;
    const firstId = u => u.isGroup ? firstId(u.members[0]) : u.id;
    const order = new Map(list.map((b, i) => [firstId(b), i]));
    let units = list.slice();                       // what the level shows, in the order it shows them
    const groups = [];
    const make = (key, name, summary, members) => {
      if (members.length >= units.length) return null;   // a group of everything shown says nothing
      const g = { isGroup: true, key, name, about: summary || '', members: members.slice().sort((a, b) => (order.get(firstId(a)) ?? 0) - (order.get(firstId(b)) ?? 0)) };
      const gone = new Set(members);
      const at = units.findIndex(u => gone.has(u));
      units = units.filter(u => !gone.has(u));
      units.splice(Math.min(at, units.length), 0, g);
      groups.push(g);
      return g;
    };
    // Tests, docs, settings, images, outside code and build output too few for a group of their own stay cards of
    // their own: never gathered with code by name, arrows, language or name range.
    const aside = new Set();
    let mostly = null;                              // the role most of the level shares (a tests folder), if any
    const loose = () => units.filter(u => !u.isGroup && u.kind !== 'folder' && u.kind !== 'group' && !aside.has(u));

    // 1. What a file is for: tests, docs, settings, images, package files, outside code.
    for (const [key, name, summary, test] of ROLES) {
      const members = units.filter(u => !u.isGroup && test(nameOf(u), u));
      // A role most of the level shares says nothing (the tests in a tests folder): group those files by name instead.
      if (members.length > list.length * 0.6) mostly = key;
      if (members.length >= 2 && members.length <= list.length * 0.6) make('role:' + key, name, summary, members);
      else if (members.length === 1 && list.length > 1 && key !== 'package') aside.add(members[0]);   // __init__.py is code
    }
    // 2. Files that share a first word or a name belong together (agent-chat + agent-studio; explorer.js + explorer.css).
    // A first word most of the level shares (test_ in a tests folder) is skipped: the next word tells the files apart.
    const firstWords = new Map(); loose().forEach(b => { const w = wordsOf(nameOf(b))[0]; firstWords.set(w, (firstWords.get(w) || 0) + 1) });
    const common = [...firstWords].find(([, c]) => c > loose().length * 0.6 && c > 2)?.[0];
    const wordOf = n => { const ws = wordsOf(n); return (ws[0] === common && ws.length > 1 ? ws[1] : ws[0]) || '' };
    for (const key of [wordOf, stemOf]) {
      const by = new Map();
      loose().forEach(b => { const k = key(nameOf(b)); if (k && k.length >= 3) { if (!by.has(k)) by.set(k, []); by.get(k).push(b) } });
      // Named by the words the names share (naming.js): "Safe area" for SafeAreaView + SafeAreaContext, "Safe area view"
      // for RNCSafeAreaView.h/.m (never the run-together stem "Rncsafeareaview"); the word alone (Agent) when the shared
      // words leave it out or carry the level's common first word (test_ in a tests folder).
      const wordName = (k, members) => {
        const named = listName(members), ws = named ? wordsOf(named.replace(/[&,]/g, ' ')) : [];
        const whole = members.every(m => wordsOf(nameOf(m)).includes(k));
        return named && (!whole || ws.includes(k) && !(common && ws.includes(common))) ? named : cap(k);
      };
      for (const [k, members] of by) if (members.length >= 2 && members.length < list.length) make('word:' + k, wordName(k, members), null, members);
    }
    // 3. Too many: files that import each other become one group, named after the file most of them use.
    if (units.length > max) {
      for (const c of clusters(loose(), edges)) { const g = make('near:' + c[0].id, listName(c), null, c); if (g) g.hub = c[0] }
    }
    // 3b. Still too many: groups (by arrows or shared names) that import each other gather again, with the loose
    //   blocks they import or are imported by, the same way one level up (a cluster of clusters), before any name
    //   range could split them by spelling.
    //   Not in a folder of tests: tests import the same helpers, which says nothing of what they test.
    if (units.length > max && !mostly && units.some(u => u.isGroup && /^(near|word):/.test(u.key))) {
      const unitOf = new Map(), keyOf = new Map();
      units.forEach((u, i) => { keyOf.set(u, 'u' + i); for (const b of u.isGroup ? leaves(u) : [u]) unitOf.set(b.id, 'u' + i) });
      const free = units.filter(u => !(u.isGroup && /^role:/.test(u.key)) && !aside.has(u));
      const linked = (edges || []).map(([s, t]) => [unitOf.get(s), unitOf.get(t)]).filter(([a, b]) => a && b && a !== b);
      for (const c of clusters(free.map(u => ({ id: keyOf.get(u), name: nameOf(u), unit: u })), linked)) {
        const members = c.map(x => x.unit);
        if (!members.some(u => u.isGroup)) continue;
        const lead = members.find(u => u.isGroup && u.hub) || members[0];
        make('family:' + (lead.hub ? lead.hub.id : firstId(lead)), listName(members), null, members);   // named by what its groups share, not one file
      }
    }
    // 4. Too many: the files left gather by language.
    if (units.length > max) {
      const by = new Map();
      loose().forEach(b => { const lang = (LANGUAGES.find(([re]) => re.test(nameOf(b))) || [null, 'Other files'])[1]; if (!by.has(lang)) by.set(lang, []); by.get(lang).push(b) });
      // A language most of the files share (Python in a Python folder) says nothing: name ranges split those instead.
      const n = loose().length;
      for (const [lang, members] of by) if (members.length >= 2 && members.length <= n * 0.6) make('lang:' + lang, lang, null, members);
    }
    // 5. Too many: the rest go into name ranges, like a dictionary, so the level fits.
    if (units.length > max) {
      // Role cards stay as they are; so do groups made from arrows while they leave room for ranges of the rest
      // (a range never mixes a family of files that import each other with loose files near it in spelling).
      let fixed = units.filter(u => u.isGroup && /^role:/.test(u.key) || aside.has(u));
      const near = units.filter(u => u.isGroup && /^(near|family):/.test(u.key));
      if (fixed.length + near.length <= max - 2) fixed = [...fixed, ...near];
      const rest = units.filter(u => !fixed.includes(u)).sort((a, b) => nameOf(a).localeCompare(nameOf(b)));
      const room = Math.max(2, max - fixed.length), size = Math.max(Math.ceil(rest.length / room), Math.min(5, Math.ceil(rest.length / 3)));  // ranges of about five, never too many
      if (size >= 2) {
        for (let i = 0; i < rest.length; i += size) {
          const chunk = rest.slice(i, i + size);
          if (chunk.length >= 2) make('range:' + nameOf(chunk[0]), `${nameOf(chunk[0])} … ${nameOf(chunk[chunk.length - 1])}`, null, chunk);
        }
      }
    }
    // One group holding everything says nothing: show what is inside it instead.
    while (units.length === 1 && units[0].isGroup) units = units[0].members;
    if (!(groups.length && units.length > 1 && units.length < list.length)) return null;
    // A group still holding more than MAX_CARDS is grouped the same way inside, so every level fits (a smaller `max`
    // is for a crowded overview only: inside a group the usual limit holds).
    for (const g of units) if (g.isGroup && g.members.length > MAX_CARDS && depth < 4) { const inner = group(g.members, edges, MAX_CARDS, depth + 1); if (inner) g.members = inner }
    if (depth) return units;
    units = tidy(units, max);
    if (!units.some(u => u.isGroup)) return null;
    rename(units);
    unrepeat(units, []);
    describe(units);
    return units;
  }

  /*
   * Input: units (object[]), max (number)
   * Output: object[]
   * Processing: Fewer, fuller levels, bottom up. A group showing two cards or fewer where one is a group takes that
   *   group's members in its place (no level of two cards that only leads to another level). Then groups of fewer
   *   than MIN_GROUP blocks are opened into the level, smallest first, while the level still holds at most `max`
   *   cards, so a pair of files is never a zoom level of its own unless the level would be too crowded without it.
   */
  function tidy(units, max) {
    for (const g of units) {
      if (!g.isGroup) continue;
      g.members = tidy(g.members, MAX_CARDS);
      while (g.members.length <= 2 && g.members.some(m => m.isGroup)) {
        const flat = g.members.flatMap(m => m.isGroup ? m.members : [m]);
        if (flat.length > MAX_CARDS) break;
        g.members = tidy(flat, MAX_CARDS);
      }
    }
    let out = units.slice();
    for (;;) {
      const small = out.filter(u => u.isGroup && leafCount(u) < MIN_GROUP && out.length - 1 + u.members.length <= max)
        .sort((a, b) => a.members.length - b.members.length || out.indexOf(a) - out.indexOf(b))[0];
      if (!small) break;
      const at = out.indexOf(small);
      out.splice(at, 1, ...small.members);
    }
    return out;
  }
  // Input: u (object)  Output: object[]  Processing: The real blocks a unit stands for: itself, or a group's blocks at any depth.
  const leaves = u => u.isGroup ? u.members.flatMap(leaves) : [u];
  // Input: g (object)  Output: number  Processing: How many real blocks a group holds, at any depth.
  const leafCount = g => g.members.reduce((n, m) => n + (m.isGroup ? leafCount(m) : 1), 0);
  /*
   * Input: units (object[])
   * Output: void
   * Processing: Each group's subtitle, once names are final: what it is for (tests, settings...) and a short list
   *   of what it shows ("a.py, b.py and 3 more"), never the name of a group made from arrows.
   */
  function describe(units) {
    for (const g of units) {
      if (!g.isGroup) continue;
      describe(g.members);
      g.summary = g.about ? `${g.about}: ${listing(g.members)}` : listing(g.members);
    }
  }

  // Input: g (object)  Output: string[]  Processing: The paths of the real blocks inside a group, at any depth.
  const leafPaths = g => g.members.flatMap(m => m.isGroup ? leafPaths(m) : [String(m.path || m.name || m.id || '')]);
  // Input: g (object)  Output: string[]  Processing: The one-line summaries of the real blocks inside a group, "" for a block without one (so they line up with leafPaths).
  const leafSummaries = g => g.members.flatMap(m => m.isGroup ? leafSummaries(m) : [m.meta?.summary ? String(m.meta.summary) : '']);
  /*
   * Input: units (object[])
   * Output: void
   * Processing: Names the groups made from arrows, languages and name ranges ("Around engine", "a … b") by the words
   *   that set them apart from their siblings (naming.js), level by level. Role and shared-name groups keep their
   *   names (Tests, Settings, Agent); without naming.js every group keeps the name it was made with.
   */
  // Input: list (object[])  Output: string  Processing: A name from the blocks' names: naming.js's listName (shared words, else at most "A & b"), else "Agent, code & explorer" in at most three words.
  const listName = list => { const N = root.PlovaneNaming || (typeof require === 'function' ? (() => { try { return require('./naming.js') } catch (_) { return null } })() : null); if (N && N.listName) return cap(N.listName(list.map(nameOf))); let words = 0; const n = [...new Set(list.map(nameOf).map(x => x.replace(/^[._]+/, '').split('.')[0].replace(/[_-]+/g, ' ')))].filter((x, i) => (words += x.split(' ').length) <= 3 || !i).map((x, i) => i ? x.replace(/^[A-Z](?![A-Z])/, c => c.toLowerCase()) : cap(x)); return n.length < 2 ? n[0] || '' : n.slice(0, -1).join(', ') + ' & ' + n[n.length - 1] };
  function rename(units) {
    const N = root.PlovaneNaming || (typeof require === 'function' ? (() => { try { return require('./naming.js') } catch (_) { return null } })() : null);
    if (!N || !N.nameGroups) return;
    const walk = (level, above) => {
      const gs = level.filter(u => u.isGroup);
      if (gs.some(g => /^(near|family|lang|range):/.test(g.key))) {
        // Paths below the folder the whole level shares, so its name (whiteboard/ops) does not name every group.
        const all = gs.map(leafPaths), dirs = all.flat().map(p => p.split('/').slice(0, -1));
        let k = 0; while (dirs.length && dirs.every(d => d.length > k && d[k] === dirs[0][k])) k++;
        // ...and without a first word every file shares (test_ in a tests folder).
        const files = all.flat().map(p => p.split('/').pop()), lead = (/^[a-z0-9]+[_-]/i.exec(files[0] || '') || [''])[0];
        const trim = p => { const parts = p.split('/').slice(k), last = parts.pop(); return [...parts, lead && files.every(f => f.startsWith(lead)) ? last.slice(lead.length) : last].join('/') };
        // Names in use above (the group this level sits in) or beside it (Tests, Settings) are passed on, so naming.js
        // widens a repeat ("Console & screen" inside "Console") instead of the group falling back to its file list.
        const fixed = [...gs.filter(g => !/^(near|family|lang|range):/.test(g.key)).map(g => g.name), ...above];
        const names = N.nameGroups(gs.map((g, i) => ({ paths: all[i].map(trim), summaries: leafSummaries(g), hub: g.hub && /^near:/.test(g.key) ? trim(String(g.hub.path || g.hub.name || g.hub.id || '')) : '' })), fixed);
        const taken = new Set(fixed);
        gs.forEach((g, i) => {
          if (!/^(near|family|lang|range):/.test(g.key) || !names[i]) return;
          // A name a group inside already has: list what is inside instead ("Agent, code & explorer").
          const inner = g.members.filter(m => m.isGroup).map(m => m.name), mine = /^range:/.test(g.key) && g.members.length <= 3 && !inner.length ? listName(g.members) : inner.includes(names[i]) ? listName(inner.length >= 2 ? g.members.filter(m => m.isGroup) : g.members) : names[i];
          if (!taken.has(mine)) { g.name = mine; taken.add(mine) }
        });
      }
      gs.forEach(g => walk(g.members, [...above, g.name]));
    };
    walk(units, []);
  }

  /*
   * Input: units (object[]), above (string[]: the names of the groups this level sits in)
   * Output: void
   * Processing: A group named like a group it sits in ("Safe area" inside "Safe area") is named by the words of its
   *   files those names lack (RNCSafeAreaUtils -> "Utils"); with none left it keeps its name. Bottom levels last.
   */
  function unrepeat(units, above) {
    const taken = new Set(above.map(a => String(a).toLowerCase()));
    for (const g of units) {
      if (!g.isGroup) continue;
      if (taken.has(String(g.name).toLowerCase())) {
        const N = root.PlovaneNaming || (typeof require === 'function' ? (() => { try { return require('./naming.js') } catch (_) { return null } })() : null);
        const split = n => N && N.words ? N.words(n, true) : wordsOf(n);   // naming.js also drops vendor prefixes (RNC)
        const known = new Set(above.flatMap(a => split(a)));
        const stems = [...new Set(leaves(g).map(b => nameOf(b).replace(/^\.+/, '').split('.')[0]))];
        const own = stems.map(st => split(st).filter(w => !known.has(w) && w.length >= 2 && !/^\d+$/.test(w))).filter(ws => ws.length);
        // The words every file has that the names above lack, else the first file's.
        const shared = own.length ? own[0].filter(w => own.every(ws => ws.includes(w))) : [];
        const pick = (shared.length ? shared : own[0] || []).slice(-3).join(' ');
        if (pick && !taken.has(pick)) g.name = cap(pick);
      }
      unrepeat(g.members, [...above, g.name]);
    }
  }

  const api = { group, clusters, leafPaths, MAX_CARDS };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneGrouping = api;
})(typeof window !== 'undefined' ? window : globalThis);
