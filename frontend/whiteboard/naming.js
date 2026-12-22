/*
Input: The file paths (and optional one-line summaries) of each group drawn at one whiteboard level
Output: A short human name for each group, like "Auth & sessions", from the words that set it apart
Processing: Every path is cut into words (folders, then the file name without its extension, split at camelCase,
  snake_case, kebab-case and dots); stopwords, numbers and extensions are dropped and plurals folded together.
  Each word is scored tf-idf: how many of the group's files carry it, times how rare it is among the sibling
  groups, with file-name words worth more than folder words and summary words less. The one to three best words
  become the name, with words added until more than half the files carry one; when none do, the group's common
  folder, the file it gathers round, or (two or three files) the files themselves name it. Pure functions, no DOM.
Run: node frontend/whiteboard/tests/naming.test.js
Changed by: Claude
Date: 2026-12-22
*/
(function (root) {
  'use strict';

  const MAX_WORDS = 3;           // a name longer than this stops being a name
  const KEEP_RATIO = 0.75;       // a second or third word must score at least this share of the best one
  const FILE_WEIGHT = 1, FOLDER_WEIGHT = 0.6, SUMMARY_WEIGHT = 0.35;
  const STOPWORDS = new Set((
    'a an and are as at be by for from in into is it its of on or the to with without this that these those via ' +
    'src lib libs source sources app apps pkg pkgs packages package internal common core shared misc base main ' +
    'index init mod module modules file files folder dir util utils helper helpers tool tools stuff new old tmp ' +
    'temp js jsx ts tsx mjs cjs py pyi css scss html htm json md txt yml yaml toml d min dist build out frontend ' +
    'backend server client code impl default v1 v2 handles handle uses use makes make gets get sets set does ' +
    'none what them they their which when where each every also than then only more less some other have were will ' +
    'your about after before over under just like used using shows show does done'
  ).split(' '));
  const UPPER = new Set(['api', 'ui', 'ux', 'css', 'html', 'js', 'mcp', 'llm', 'ai', 'db', 'sql', 'cli', 'http',
    'https', 'url', 'json', 'id', 'io', 'sdk', 'jwt', 'oauth', 'smtp', 'ci', 'gpu', 'ml', 'pdf', 'csv', 'svg', 'sse']);

  // Input: text (string)  Output: string[]  Processing: Lower-case words of a name: fooBar_baz-qux.v2 -> foo, bar, baz, qux, v2 (a number after three letters or more is dropped: http2 -> http).
  const words = text => String(text || '')
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2').replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2')
    .split(/[^A-Za-z0-9]+/).map(w => w.toLowerCase().replace(/^([a-z]{3,})\d+$/, '$1')).filter(Boolean);   // alpha12 -> alpha, http2 -> http

  // Input: word (string)  Output: string  Processing: The word with a plural ending folded: sessions -> session, queries -> query.
  const stem = word => word.length > 4 && word.endsWith('ies') ? word.slice(0, -3) + 'y'
    : word.length > 3 && /[^s]s$/.test(word) && !/(ss|us|is)$/.test(word) ? word.slice(0, -1) : word;

  // Input: word (string)  Output: boolean  Processing: Whether a word can name something (not a stopword, number or single letter).
  const meaningful = word => word.length >= 2 && !/^\d+$/.test(word) && !STOPWORDS.has(word) && !STOPWORDS.has(stem(word));

  // Input: path (string)  Output: {folders: string[], file: string[]}  Processing: The words of a path's folders and of its file name (extensions dropped).
  function pathWords(path) {
    const parts = String(path || '').replace(/\\/g, '/').split('/').filter(Boolean);
    const name = (parts.pop() || '').replace(/^\.+/, '');
    const bare = name.includes('.') ? name.slice(0, name.indexOf('.')) || name : name;
    return { folders: parts.flatMap(words).filter(meaningful), file: words(bare).filter(meaningful) };
  }

  // Input: path (string)  Output: string[]  Processing: The words that name a hub file (app.py -> app; index.js and utils.py name nothing).
  const hubWords = path => { const name = String(path || '').split('/').pop().replace(/^[._]+/, ''); return words(name.split('.')[0]).filter(w => w.length >= 2 && !/^\d+$/.test(w) && !/^(index|init|main|mod|utils?|helpers?|common|base|misc|core|types?)$/.test(w)).slice(0, 2) };

  // Input: paths (string[])  Output: string  Processing: The deepest folder every path sits in ("" when they share none).
  function commonFolder(paths) {
    const split = (paths || []).map(p => String(p).replace(/\\/g, '/').split('/').filter(Boolean).slice(0, -1));
    if (!split.length) return '';
    const shared = [];
    for (let i = 0; split.every(s => i < s.length && s[i] === split[0][i]); i++) shared.push(split[0][i]);
    return shared.join('/');
  }

  // Input: word (string)  Output: string  Processing: How a word is shown: acronyms in capitals (api -> API), the rest as is.
  const display = word => UPPER.has(word) ? word.toUpperCase() : word;

  // Input: list (string[])  Output: string  Processing: "A", "A & b" or "A, b & c", capitalised once at the start.
  function join(list) {
    const shown = list.map(display);
    const text = shown.length <= 2 ? shown.join(' & ') : `${shown.slice(0, -1).join(', ')} & ${shown[shown.length - 1]}`;
    return text ? text[0].toUpperCase() + text.slice(1) : text;
  }

  /*
   * Input: group ({paths: string[], summaries?: string[]})
   * Output: {weights: Map<string, number>, forms: Map<string, Map<string, number>>, size: number}
   * Processing: Each stem's term weight in the group: the share of its files whose name (1), folders (0.6) or
   *   summary (0.35) carry it, counted once per file at the best weight. forms counts the spellings seen, so the
   *   name shows "sessions" when the files say sessions.
   */
  function termWeights(group) {
    const paths = (group && group.paths) || [], summaries = (group && group.summaries) || [];
    const weights = new Map(), forms = new Map(), carried = [];
    const size = Math.max(1, paths.length);
    paths.forEach((path, i) => {
      const best = new Map();
      const add = (word, weight) => {
        const key = stem(word);
        if (weight > (best.get(key) || 0)) best.set(key, weight);
        if (!forms.has(key)) forms.set(key, new Map());
        forms.get(key).set(word, (forms.get(key).get(word) || 0) + 1);
      };
      const { folders, file } = pathWords(path);
      folders.forEach(w => add(w, FOLDER_WEIGHT));
      file.forEach(w => add(w, FILE_WEIGHT));
      carried.push(new Set(best.keys()));   // a name speaks for a file when its path says so (summaries only rank words)
      words(summaries[i]).filter(w => w.length >= 4 && meaningful(w)).forEach(w => add(w, SUMMARY_WEIGHT));
      best.forEach((weight, key) => weights.set(key, (weights.get(key) || 0) + weight / size));
    });
    return { weights, forms, size, carried };
  }

  // Input: g (termWeights result), keys (string[])  Output: number  Processing: How many of the group's files carry at least one of the words.
  const covered = (g, keys) => g.carried.filter(best => keys.some(k => best.has(k))).length;

  /*
   * Input: groups ({paths: string[], summaries?: string[], hub?: string}[])  (siblings: the groups shown side by side;
   *   hub is the file the group's files gather round, when there is one)
   * Output: string[]
   * Processing: One name per group. tf-idf over the sibling groups: tf is the group's term weight, idf is
   *   log(1 + groups / groups carrying the word), so a word every sibling shares counts for little. The best
   *   word, plus up to two more scoring at least KEEP_RATIO of it, make the name; ties break alphabetically so the
   *   same groups always get the same names. A group no word sets apart is named after its common folder, then
   *   "Files". Names that would repeat among siblings get the next distinctive word added.
   */
  function nameGroups(groups) {
    const list = (groups || []).map(termWeights);
    const df = new Map();
    list.forEach(g => g.weights.forEach((w, key) => { if (w > 0) df.set(key, (df.get(key) || 0) + 1) }));
    const n = list.length;
    const ranked = list.map(g => [...g.weights].map(([key, tf]) => {
      const idf = n > 1 ? Math.log(1 + n / df.get(key)) / Math.log(1 + n) : 1;   // 1 for a word only this group has
      // A word every one of three or more siblings carries (test in a tests folder) sets none of them apart.
      return [key, n >= 3 && df.get(key) === n ? 0 : tf * idf];
    }).filter(([, score]) => score > 0.05).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])));
    const surface = (g, key) => [...g.forms.get(key)].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0][0];
    const pick = (i, count) => {
      const r = ranked[i];
      if (!r.length) return [];
      return r.slice(0, count).filter(([, s], j) => j === 0 || s >= r[0][1] * KEEP_RATIO).map(([key]) => surface(list[i], key));
    };
    // A name must speak for most of the group's files: words are added (up to three) until more than half the
    // files carry one of them. When no words do: the group's common folder, else (two or three files) the files
    // themselves ("App & theme"), else the words that cover the most.
    const majority = g => Math.floor(g.size / 2) + 1;
    const stemsOf = i => (groups[i].paths || []).map(p => { const f = pathWords(p).file; return f.length ? f.join(' ') : String(p).split('/').pop().split('.')[0] });
    const names = list.map((g, i) => {
      const keys = ranked[i].slice(0, MAX_WORDS).filter(([, s], j) => j === 0 || s >= ranked[i][0][1] * KEEP_RATIO).map(([key]) => key);
      while (keys.length && keys.length < MAX_WORDS && covered(g, keys) < majority(g)) {
        const gain = k => covered(g, [...keys, k]) - covered(g, keys);
        // Only words that set the group apart: one every sibling carries (test_ in a tests folder) names none of them.
        const next = ranked[i].map(([key]) => key).filter(k => !keys.includes(k) && (n < 2 || df.get(k) < n) && gain(k) > 0).sort((a, b) => gain(b) - gain(a))[0];
        if (!next) break;
        keys.push(next);
      }
      // Files gathered round one file they all use (grouping.js "near" groups): that file names the group unless one
      // or two words already speak for most of the files.
      const hub = groups[i].hub ? hubWords(groups[i].hub) : [];
      if (keys.length && covered(g, keys) >= majority(g) && (keys.length <= 2 || !hub.length)) return join(keys.map(k => surface(g, k)));
      const folder = commonFolder(groups[i].paths || []).split('/').pop();
      const files = [...new Set(stemsOf(i))];
      if (hub.length && files.length > 3) return join(hub);
      if (folder) return join(words(folder).length ? [words(folder).join(' ')] : [folder]);
      if (files.length >= 2 && files.length <= 3 && files.join(' ').split(' ').length <= 3) return join(files);
      if (hub.length) return join(hub);
      // No words speak for most files: the words that stand out most (as before), never a long "& more" list.
      const top = pick(i, MAX_WORDS);
      if (top.length) return join(top);
      return folder ? join(words(folder).length ? [words(folder).join(' ')] : [folder]) : 'Files';
    });
    // Siblings with the same name: widen each with its next best word that the others lack.
    const seen = new Map();
    names.forEach((name, i) => { if (!seen.has(name)) seen.set(name, []); seen.get(name).push(i) });
    seen.forEach(indexes => {
      if (indexes.length < 2) return;
      indexes.forEach(i => {
        const used = new Set(pick(i, MAX_WORDS).map(stem));
        const extra = ranked[i].find(([key]) => !used.has(key) && indexes.some(j => j !== i && !list[j].weights.has(key)));
        if (extra) names[i] = join([...pick(i, MAX_WORDS - 1), surface(list[i], extra[0])]);
      });
    });
    return names;
  }

  // Input: paths (string[]), siblings (string[][]), summaries (string[])  Output: string  Processing: The name of one group of paths, set against the sibling groups' paths.
  const groupName = (paths, siblings, summaries) =>
    nameGroups([{ paths, summaries }, ...(siblings || []).map(p => ({ paths: p }))])[0];

  const api = { words, stem, pathWords, commonFolder, nameGroups, groupName };
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.PlovaneNaming = api;
})(typeof window !== 'undefined' ? window : typeof globalThis !== 'undefined' ? globalThis : this);
