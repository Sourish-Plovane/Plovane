/*
Input: The blocks one level of the whiteboard would show (folders, files, functions) and the arrows between them
Output: The same blocks gathered into a few named groups, nested where needed, when there are too many to read at once
Processing: Files that belong together become one group: tests, docs, settings, images and fonts, package
  files, files that share a name or first word (explorer.js + explorer.css; agent-chat, agent-studio), and
  files that import each other ("Around engine"). Still too many: the rest gather by language, then into
  name ranges ("agent_chat … engine"), so no level shows more than MAX_CARDS. Groups are only drawn, never
  written to the project, and a group of one is just that block.
Changed by: Claude Code
Date: 2026-12-21
*/
(function (root) {
  'use strict';

  const MAX_CARDS = 12;          // more cards than this at one level are hard to read: group them
  const ROLES = [                // checked in order; the first that matches names the group
    ['tests', 'Tests', 'Checks that the code works', (n, b) => b.kind === 'folder' ? /^(tests?|__tests__|spec|specs|e2e)$/i.test(n) : /(^test_|_test\.[a-z]+$|\.(test|spec)\.[a-z]+$|^conftest\.py$)/i.test(n)],
    ['docs', 'Docs', 'Notes and guides', (n, b) => b.kind !== 'folder' && (/\.(md|mdx|rst|txt)$/i.test(n) && !/^requirements/i.test(n) || /^(LICENSE|NOTICE|CHANGELOG|AUTHORS|THIRD_PARTY_LICENSES)(\.|$)/i.test(n)) || b.kind === 'folder' && /^docs?$/i.test(n)],
    ['config', 'Settings', 'How the project is built, run and deployed', (n, b) => b.kind !== 'folder' && (/\.(json|jsonc|ya?ml|toml|ini|cfg|conf|env|lock)$/i.test(n) || /^(Dockerfile|Makefile|Procfile|requirements.*\.txt|setup\.(py|cfg)|pyproject\.toml|tsconfig.*|vite\.config\..*|webpack\.config\..*|\.?env.*|wrangler\..*)$/i.test(n))],
    ['assets', 'Images and fonts', 'Pictures, icons, fonts and media', (n, b) => b.kind === 'folder' ? /^(img|images|icons|fonts|media|assets|static)$/i.test(n) : /\.(png|jpe?g|gif|svg|ico|webp|avif|woff2?|ttf|otf|eot|mp[34]|webm|mov|wav|pdf)$/i.test(n)],
    ['package', 'Package files', 'Files that set up the package', (n, b) => b.kind !== 'folder' && /^(__init__|__main__)\.py$/.test(n)],
    ['vendor', 'Outside code', 'Code copied in from other projects', (n, b) => b.kind === 'folder' && /^(vendor|third_party|external|node_modules|__pycache__)$/i.test(n)],
  ];
  const LANGUAGES = [
    [/\.py$/i, 'Python modules'], [/\.(tsx?|mts|cts)$/i, 'TypeScript'], [/\.(jsx?|mjs|cjs)$/i, 'JavaScript'],
    [/\.(css|scss|sass|less)$/i, 'Styles'], [/\.html?$/i, 'Pages'], [/\.go$/i, 'Go'], [/\.rs$/i, 'Rust'],
    [/\.(java|kt)$/i, 'Java and Kotlin'], [/\.rb$/i, 'Ruby'], [/\.(sh|bash|zsh|ps1)$/i, 'Scripts'], [/\.sql$/i, 'SQL'],
  ];

  // Input: b (object)  Output: string  Processing: The block's file or folder name, as shown.
  const nameOf = b => b.isGroup ? b.name : String(b.name || b.path || b.id || '').split('/').pop();
  // Input: n (string)  Output: string  Processing: A file name without its extensions: explorer.test.js -> explorer.
  const stemOf = n => n.replace(/^\.+/, '').split('.')[0].toLowerCase();
  // Input: n (string)  Output: string  Processing: The first word of a name: agent-chat -> agent, memoryBoard -> memory.
  const wordOf = n => n.replace(/^\.+/, '').split('.')[0].replace(/([a-z0-9])([A-Z])/g, '$1 $2').split(/[\s\-_]+/)[0].toLowerCase();
  // Input: s (string)  Output: string  Processing: s with a capital first letter.
  const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;
  // Input: list (object[])  Output: string  Processing: "a, b and 3 more" from the blocks' names.
  const listing = list => { const names = list.map(nameOf); return names.length <= 3 ? names.join(', ') : `${names.slice(0, 3).join(', ')} and ${names.length - 3} more` };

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
    const degree = b => { const i = index.get(b.id); let d = 0; for (const [k, v] of w) { const [x, y] = k.split(',').map(Number); if (x === i || y === i) d += v } return d };
    return [...byCluster.values()].filter(c => c.length >= 2).map(c => c.sort((a, b) => degree(b) - degree(a) || nameOf(a).localeCompare(nameOf(b))));
  }

  /*
   * Input: list (object[]), edges ([string, string][]), max (number)
   * Output: object[] | null
   * Processing: The blocks as at most `max` units, or null when they already fit. A unit is a block, or a group
   *   {isGroup: true, key, name, summary, members} whose members are blocks or groups. Pure: the same blocks and
   *   arrows always give the same groups.
   */
  function group(list, edges = [], max = MAX_CARDS) {
    if (!Array.isArray(list) || list.length <= max) return null;
    const order = new Map(list.map((b, i) => [b.id, i]));
    let units = list.slice();                       // what the level shows, in the order it shows them
    const groups = [];
    const make = (key, name, summary, members) => {
      const g = { isGroup: true, key, name, summary, members: members.slice().sort((a, b) => (order.get(firstId(a)) ?? 0) - (order.get(firstId(b)) ?? 0)) };
      g.summary = summary ? `${summary}: ${listing(g.members)}` : listing(g.members);
      const gone = new Set(members);
      const at = units.findIndex(u => gone.has(u));
      units = units.filter(u => !gone.has(u));
      units.splice(Math.min(at, units.length), 0, g);
      groups.push(g);
      return g;
    };
    const firstId = u => u.isGroup ? firstId(u.members[0]) : u.id;
    const loose = () => units.filter(u => !u.isGroup && u.kind !== 'folder');

    // 1. What a file is for: tests, docs, settings, images, package files, outside code.
    for (const [key, name, summary, test] of ROLES) {
      const members = units.filter(u => !u.isGroup && test(nameOf(u), u));
      if (members.length >= 2) make('role:' + key, name, summary, members);
    }
    // 2. Files that share a first word or a name belong together (agent-chat + agent-studio; explorer.js + explorer.css).
    for (const key of [wordOf, stemOf]) {
      const by = new Map();
      loose().forEach(b => { const k = key(nameOf(b)); if (k && k.length >= 3) { if (!by.has(k)) by.set(k, []); by.get(k).push(b) } });
      for (const [k, members] of by) if (members.length >= 2 && members.length < list.length) make('word:' + k, cap(k), null, members);
    }
    // 3. Too many: files that import each other become one group, named after the file most of them use.
    if (units.length > max) {
      for (const c of clusters(loose(), edges)) make('near:' + c[0].id, 'Around ' + stemOf(nameOf(c[0])), 'Work together', c);
    }
    // 4. Too many: the files left gather by language.
    if (units.length > max) {
      const by = new Map();
      loose().forEach(b => { const lang = (LANGUAGES.find(([re]) => re.test(nameOf(b))) || [null, 'Other files'])[1]; if (!by.has(lang)) by.set(lang, []); by.get(lang).push(b) });
      for (const [lang, members] of by) if (members.length >= 2) make('lang:' + lang, lang, null, members);
    }
    // 5. Too many: the rest go into name ranges, like a dictionary, so the level fits.
    if (units.length > max) {
      const fixed = units.filter(u => u.isGroup && /^role:/.test(u.key));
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
    return groups.length && units.length > 1 && units.length < list.length ? units : null;
  }

  const api = { group, clusters, MAX_CARDS };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneGrouping = api;
})(typeof window !== 'undefined' ? window : globalThis);
