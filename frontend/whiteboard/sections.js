// Sections and arrow routing for the whiteboard (whiteboard.js calls in here).
//
// The top of a project is split into separate sections instead of one grid in one frame:
//   - "How it fits together": the services, databases and outside systems, in tiers that follow the
//     arrows (who calls whom reads left to right);
//   - one section per big top-level folder (Backend, Frontend, ...), showing what is inside it as cards;
//   - "More": small folders and loose files.
// Arrows run in the gaps between cards, never under or over one: an orthogonal route on a grid of
// lines through the gaps, found with A*, with parallel arrows spread into lanes and a label on each.
(() => {
  const ARCH = new Set(['service', 'server', 'database', 'queue', 'external', 'group', 'note'])
  const OWN_SECTION = 6 // a top-level folder with at least this many files under it gets its own section
  const SPREAD_TO = 5   // a section with fewer cards opens its biggest folder card into the cards inside it
  const MAX_CARDS = 12  // ...but never into more cards than this
  const GROW = [1.15, 1.3, 1.45, 1.6, 1.8] // card sizes above 1 tried when the top has room to spare (layout)
  const DENSER = [0.9, 0.82, 0.75, 0.68, 0.62, 0.56] // card sizes under 1 tried when the top is too tall for the room
  const FIT_ALWAYS = 0.75 // down to this density, a top that fits the room always wins over a taller one
  const FILL_SLACK = 0.06 // under it, only over taller ones whose cards come out at most this much bigger
  const BLANK_COST = 0.5 // what a plan pays for the share of its sections' area left blank under shorter sections (search)
  const TWO_ROWS_KEEP = 0.75 // a busy diagram goes in two rows when its cards keep at least this share of their one-row size

  // ---------------------------------------------------------------------------- layout -----

  /**
   * Input: blocks (object[]), edges (Array<[string, string]>)
   * Output: object[][]
   * Processing: Columns for the architecture: each block one column right of what points at it (longest path), rows ordered to cut crossings
   *   (layout.js when loaded: cycles broken, barycenter sweeps and swaps; else one barycenter pass).
   * Changed by: Claude Code
   * Date: 2026-12-21
   */
  function tiers(blocks, edges) {
    const ids = new Set(blocks.map(b => b.id)), rank = Object.fromEntries(blocks.map(b => [b.id, 0]))
    const inner = edges.filter(([s, t]) => ids.has(s) && ids.has(t) && s !== t)
    if (window.PlovaneLayout && inner.length) {
      const byId = new Map(blocks.map(b => [b.id, b]))
      return window.PlovaneLayout.layers(blocks.map(b => b.id), inner).map(col => col.map(id => byId.get(id)))
    }
    for (let i = 0; i < blocks.length; i++) {
      let changed = false
      for (const [s, t] of inner) if (rank[t] < rank[s] + 1 && rank[s] + 1 < blocks.length) { rank[t] = rank[s] + 1; changed = true }
      if (!changed) break
    }
    // Outside systems nothing points out of sit with what calls them, not in a far column of their own.
    const cols = []
    blocks.forEach(b => { (cols[rank[b.id]] ||= []).push(b) })
    const dense = cols.filter(Boolean), row = {}
    dense.forEach((col, c) => {
      const weight = b => { const feed = inner.filter(([, t]) => t === b.id).map(([s]) => row[s]).filter(v => v != null); return feed.length ? feed.reduce((a, v) => a + v, 0) / feed.length : col.indexOf(b) }
      if (c) col.sort((a, b) => weight(a) - weight(b))
      col.forEach((b, i) => { row[b.id] = i })
    })
    return dense
  }

  /**
   * Input: n (number), ratio (number)
   * Output: number
   * Processing: How many columns lay n cards out closest to the wanted width-to-height ratio.
   * Changed by: Claude Code
   * Date: 2026-11-27
   */
  const columnsFor = (n, ratio) => Math.max(1, Math.min(n, Math.round(Math.sqrt(n * ratio))))

  /**
   * Input: sizes (number[]: how many files each section below the diagram holds), budget (number: cards left for them)
   * Output: number[]
   * Processing: How many cards each section may show: an even share when every one can have two or more, else one
   *   each and a second for the biggest while the budget lasts (so the top keeps to MAX_CARDS).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function quotas(sizes, budget) {
    const n = sizes.length
    if (n && budget >= 2 * n) return sizes.map(() => Math.floor(budget / n))
    const q = sizes.map(() => 1)
    let left = budget - n
    sizes.map((v, i) => i).sort((a, b) => sizes[b] - sizes[a] || a - b).forEach(i => { if (left-- > 0) q[i] = 2 })
    return q
  }

  /**
   * Input: chars (number[]: each card's name length), cw (number: the even card width), most (number: the widest a card
   *   in this row may average, cw for a full row), least (number: the narrowest a card may be, default 0.9 cw: layout
   *   passes what still counts as readable, so sharing never squeezes a card)
   * Output: number[] (each card's width)
   * Processing: A row's width shared out by name length, so "pyproject.toml" gets room from "cli" beside it: each card
   *   asks for its name's length (6 to 18 characters counted); only a name of 4 characters or fewer gives up width
   *   (down to least), the others keep the even width, and what is given up goes to the names asking for more (at most
   *   1.6 cw each); the row keeps its width (len x most). A row of names all the same length keeps the even width.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function rowWidths(chars, cw, most = cw, least = cw * 0.9) {
    const n = chars.length, total = most * n, sum = a => a.reduce((x, v) => x + v, 0)
    if (!n) return []
    const want = chars.map(c => Math.max(6, Math.min(18, c)))
    if (n === 1 || want.every(v => v === want[0])) return chars.map(() => most)
    // Only a very short name (4 characters or fewer: "cli", "api") gives up width; every other card keeps the even width
    // and the room given up goes to the names that ask for more than theirs, at most 1.6 cw each.
    const floor = chars.map(c => (c <= 4 ? Math.min(least, most) : most)), spare = total - sum(floor)
    const need = want.map((v, i) => Math.max(0, total * v / sum(want) - floor[i]))
    if (spare <= 1e-9 || !sum(need)) return chars.map(() => most)
    const give = Math.min(1, spare / sum(need))
    const ws = floor.map((f, i) => Math.min(f + need[i] * give, Math.max(f, cw * 1.6)))
    const left = (total - sum(ws)) / n // what the 1.6 cw cap left over goes back to every card alike
    return ws.map(w => w + left)
  }

  /**
   * Input: name (string: a card's title), fs (number: the smallest size its title is drawn at, same units as the result)
   * Output: number (the card width its title needs to show whole on at most two lines)
   * Processing: A name with spaces breaks between words: its longest word, or half of it, whichever is longer; a
   *   one-word name breaks once between its pieces (lod.js breakPieces, when loaded: "cancelAll" + "Scheduled" ...), at
   *   the piece that leaves the shorter longest line, and a name with no pieces ("notifications") needs all of it.
   *   About 0.62em a bold letter, on 86% of the card (its padding).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function titleNeed(name, fs) {
    const text = String(name || '').trim()
    const words = text.split(/\s+/), longest = Math.max(0, ...words.map(w => w.length))
    let chars = Math.max(longest, Math.ceil(text.length / 2))
    if (words.length === 1) {
      const pieces = window.PlovaneLod?.breakPieces?.(text) || [text], lens = pieces.map(p => p.length)
      chars = text.length
      for (let k = 1, left = 0; k < lens.length; k++) { left += lens[k - 1]; chars = Math.min(chars, Math.max(left, text.length - left) + 1) }
    }
    return (chars * 0.62 * fs) / 0.86
  }

  /**
   * Input: names (string[]: a row's titles), ws (number[]: their widths), least (number: the narrowest a card may be),
   *   fs (number: the smallest size titles are drawn at, in the same units)
   * Output: number[] (the widths, same total)
   * Processing: A card whose title would be cut at its width (titleNeed) takes width from its neighbours whose titles
   *   fit with room to spare, never leaving one under least or under what its own title needs; nothing changes when
   *   every title fits, or when no neighbour has room.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function giveRoom(names, ws, least, fs) {
    const need = names.map(n => titleNeed(n, fs))
    return moveRoom(need, ws, need.map(v => Math.max(least, v)))
  }

  /**
   * Input: need (number[]: the width each item needs), ws (number[]: their widths), floor (number[]: the narrowest each
   *   may become when it gives width)
   * Output: number[] (the widths, same total)
   * Processing: Items under their need take what they lack from the items over their floor, in proportion to what each
   *   lacks and what each can spare; as much as there is to spare, no more.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function moveRoom(need, ws, floor) {
    const out = ws.slice()
    const short = need.map((v, i) => Math.max(0, v - ws[i])), spare = ws.map((w, i) => Math.max(0, w - Math.max(floor[i], need[i])))
    const want = short.reduce((a, v) => a + v, 0), have = spare.reduce((a, v) => a + v, 0)
    if (!(want > 1e-9) || !(have > 1e-9)) return out
    const moved = Math.min(want, have)
    return out.map((w, i) => w + (short[i] / want) * moved - (spare[i] / have) * moved)
  }

  /**
   * Input: segs (string[]: folder names from the outermost down), most (number: characters, default 28)
   * Output: string
   * Processing: The folders joined with "/"; past most characters the outer ones go, so the folders nearest the card
   *   are always named (the whole path is the card's tooltip and its level's subtitle).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function tailPath(segs, most = 28) {
    let parts = segs.slice()
    while (parts.length > 1 && parts.join('/').length > most) parts = parts.slice(1)
    return parts.join('/')
  }

  /**
   * Input: blocks (object: id -> block), unseen (function(block): boolean, blocks left off the drawing; default none)
   * Output: {blocks (object: the blocks with chains folded; the input itself when there is none), absorbed (Map: folded
   *   folder id -> the id of the folder that stands for it)}
   * Processing: A run of folders that each hold only the next one (android/src/main/java/expo/modules/notifications)
   *   becomes one folder: the last of the run, moved up to where the run starts and named by the run joined
   *   ("src/main/java/expo/modules › notifications", tailPath), with meta.chain {prefix, name, ids}; the folders in
   *   between leave the drawing. A top-level folder (it heads a section) never starts a run, so its section keeps its
   *   name. Nothing in the input is changed.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function collapseChains(blocks, unseen = () => false) {
    const kids = new Map(), all = blocks || {}
    for (const b of Object.values(all)) {
      if (!b || unseen(b) || !b.parent || !all[b.parent]) continue
      if (!kids.has(b.parent)) kids.set(b.parent, [])
      kids.get(b.parent).push(b)
    }
    // The one folder a folder holds, when it holds nothing else.
    const only = b => { const k = b && b.kind === 'folder' ? kids.get(b.id) : null; return k && k.length === 1 && k[0].kind === 'folder' ? k[0] : null }
    const absorbed = new Map(), inner = b => !!(b && b.parent && all[b.parent])
    let out = null
    for (const f of Object.values(all)) {
      if (!f || f.kind !== 'folder' || unseen(f) || !inner(f)) continue
      const up = all[f.parent]
      if (inner(up) && only(up) === f) continue // f is part of a run that starts higher up
      const chain = [f]
      for (let n = only(f), guard = 0; n && guard < 64; n = only(n), guard++) chain.push(n)
      if (chain.length < 2) continue
      const z = chain[chain.length - 1], names = chain.map(c => String(c.name || c.id)), prefix = tailPath(names.slice(0, -1)), last = names[names.length - 1]
      out ||= Object.assign({}, all)
      out[z.id] = { ...z, parent: f.parent, name: `${prefix} › ${last}`, meta: { ...(z.meta || {}), chain: { prefix, name: last, ids: chain.map(c => c.id) } } }
      for (const c of chain.slice(0, -1)) { delete out[c.id]; absorbed.set(c.id, z.id) }
    }
    return { blocks: out || all, absorbed }
  }

  /**
   * Input: b (object: a block)
   * Output: string
   * Processing: A short name for a chip or list line: a folded run of folders shows its last two folders
   *   ("modules › notifications"), any other block its name.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function shortName(b) {
    const c = b && b.meta && b.meta.chain
    if (!c) return String((b && (b.name || b.id)) || '')
    return `${c.prefix.split('/').pop()} › ${c.name}`
  }

  /**
   * Input: text (string: a path)
   * Output: string
   * Processing: The path with a line-break chance after each "/" (a zero-width space), so a long path wraps between
   *   folders instead of being cut inside one.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function slashBreaks(text) {
    return String(text || '').replace(/\//g, '/\u200b')
  }

  /**
   * Input: text (string: a card's summary)
   * Output: string
   * Processing: Each long word (12+ letters, e.g. "ModuleNotFoundException", "load_all_plugin_settings") gets a
   *   line-break chance (a zero-width space) at its camel-case humps and after its underscores and hyphens, so a
   *   summary wraps inside the card between word parts instead of running past its edge; short words are left whole.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function wordBreaks(text) {
    return String(text || '').replace(/[A-Za-z0-9_\-]{12,}/g, w => w
      .replace(/([a-z0-9])(?=[A-Z])/g, '$1\u200b')
      .replace(/([A-Z])(?=[A-Z][a-z])/g, '$1\u200b')
      .replace(/([A-Za-z0-9][_\-]+)(?=[A-Za-z0-9])/g, '$1\u200b'))
  }

  /**
   * Input: s ({title, sub, count, hint}: a section header's parts), width (number: the header's width), fs (number: its
   *   font size, same units)
   * Output: string (the small print after the title)
   * Processing: The longest wording that fits beside the title instead of one cut at the edge: "sub · count · hint",
   *   then "sub · count", "count · hint", "count" ("1 part · 94 more"), else nothing; the title takes about 0.62em a
   *   letter plus its icon, the small print (0.55em) about 0.3em a letter, inside the header's padding.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function headerSub(s, width, fs) {
    const room = width - fs * 1.8 - fs * 0.6 - (String(s.title || '').length + 2) * 0.62 * fs
    const join = parts => parts.filter(Boolean).join(' · ')
    const options = [join([s.sub, s.count, s.hint]), join([s.sub, s.count]), join([s.count, s.hint]), join([s.count])]
    return options.find(t => t.length * 0.3 * fs <= room) ?? ''
  }


  /**
   * Input: kids (object[]), frame (object), inner (object), h (object: whiteboard helpers), edges (Array<[string, string]>)
   * Output: object
   * Processing: The top of the project as sections: the architecture across the top, then the folder sections in as many columns (1-4) as makes the whole closest to the frame's shape (whiteboard.js shapes it like the window's free room), the diagram growing into the height left over, so cards stay readable; few cards are drawn bigger to fill the room, a section's cards come in balanced rows, and a row too narrow for its cards has its widest section give up columns; at most MAX_CARDS cards in all (quotas), each section grouped down to its quota (h.fit) or shown as its folder alone; an empty folder is shown among the loose files; returns the HTML, each card's rect, the section headers (arrows go around them) and the height used.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function layout(kids, frame, inner, h, edges) {
    // Sizes in frame units at density 1; a top too tall for the room is drawn denser (scaleTo, below).
    let pad = frame.w * 0.022, gap = frame.w * 0.028, headH = frame.w * 0.034, W = frame.w - 2 * pad
    let cardW = frame.w * 0.125, cardH = frame.w * 0.058 // a card's name stays readable at the overview zoom
    // The base says what this sheet draws: the diagram on top (or not), and under it what each part does, the folders, or nothing.
    const wbApi = window.PlovaneWhiteboard, B = wbApi?.board?.bases
    // Which board this is comes from the data being drawn (the board answer names its .plo), the tab only when the data
    // does not say: a tab switch and that board's answer do not land together, and the File explorer drawn under the
    // other board's rules came out 12 cards on one load and 41 on the next.
    const onFiles = (wbApi?.board?.file || wbApi?.plo) === (wbApi?.FILE_EXPLORER || 'whiteboards/files.plo')
    const base = onFiles || !B ? { top: 'flow', bottom: 'folders' } : (B.view?.spec || { top: 'flow', bottom: 'parts' })
    const hidden = new Set(onFiles ? [] : (B?.hidden || []))
    const kidsOf = id => h.childrenOf(id).filter(k => !hidden.has(k.id))
    kids = kids.filter(b => !hidden.has(b.id))
    // With no diagram on top (the Files base), a group card at the top is opened into what it holds: a group is an
    // architecture kind, so the folders grouped inside it would otherwise vanish with it (and with every top card
    // grouped, nothing at all was left to lay out).
    if (base.top === 'none') {
      const open = (b, depth = 0) => b.kind === 'group' && depth < 4 && kidsOf(b.id).length ? kidsOf(b.id).flatMap(k => open(k, depth + 1)) : [b]
      kids = kids.flatMap(b => open(b))
    }
    const files = b => { const kids = kidsOf(b.id); return kids.length ? kids.reduce((n, k) => n + files(k), 0) : 1 }
    const arch = base.top === 'none' ? [] : kids.filter(b => ARCH.has(b.kind))
    const folders = base.bottom === 'folders' ? kids.filter(b => b.kind === 'folder' && files(b) >= OWN_SECTION) : []
    const rest = base.bottom === 'folders' ? kids.filter(b => !ARCH.has(b.kind) && !folders.includes(b)) : []
    // The whole top shows at most MAX_CARDS cards: the diagram's, and the rest shared out among the sections below it
    // (quotas: an even share, or when there is not room for two each, one each and two for the biggest), each section
    // grouped down to its quota (h.fit); a folder section left one card shows the folder itself.
    const filesUnder = b => { const ks = kidsOf(b.id); return ks.length ? ks.flatMap(filesUnder) : b.kind === 'folder' ? [] : [b] }
    const tops = kids.filter(b => !ARCH.has(b.kind))
    const partFolders = base.bottom === 'parts' ? tops.filter(b => b.kind === 'folder' && filesUnder(b).length) : []
    // A folder with nothing in it yet (just made here) has no part to show: it is drawn among the loose files, or making one looked like nothing happened.
    const bare = b => b.kind === 'folder' && !h.childrenOf(b.id).length
    const loose = base.bottom === 'parts' ? tops.filter(b => b.kind !== 'folder' || bare(b)) : rest
    const below = [...(base.bottom === 'parts' ? partFolders : folders).map(f => ({ key: f.id, size: files(f) })), ...(loose.length ? [{ key: '', size: loose.length }] : [])]
    const quota = new Map(quotas(below.map(u => u.size), MAX_CARDS - arch.length).map((q, i) => [below[i].key, q]))
    // The File explorer mirrors the folders: each section shows its folder's own entries, grouped only past MAX_CARDS
    // (childrenOf already groups a crowded folder), never fitted into topic groups to share the screen; when all of them
    // together come to more than MAX_CARDS, the sections show their folders as lists instead (below).
    const fitTo = (id, cards, q) => h.fit && cards.length > q ? h.fit(id, cards, Math.max(2, q)) : cards
    const fit = (id, cards, q) => fitTo(id, cards, onFiles ? MAX_CARDS : q)
    // Spread a folder out: while it shows few cards, open its biggest folder card into what is inside (up to its quota).
    const spread = f => {
      let cards = kidsOf(f.id)
      if (onFiles) return fit(f.id, cards) // a folder shows its own entries, its subfolders stay folders
      const q = quota.get(f.id) ?? 2
      if (q <= 1) return [f]
      for (let guard = 0; cards.length < Math.min(SPREAD_TO, q) && guard < 4; guard++) {
        const big = cards.filter(c => c.kind === 'folder' && kidsOf(c.id).length).sort((a, b) => files(b) - files(a))[0]
        if (!big || cards.length - 1 + kidsOf(big.id).length > q) break
        const at = cards.indexOf(big)
        cards = [...cards.slice(0, at), ...kidsOf(big.id), ...cards.slice(at + 1)]
      }
      return fit(f.id, cards, q)
    }
    const archSection = arch.length ? { id: 'section-architecture', title: 'How it fits together', sub: 'The main parts and what talks to what', cards: arch, arch: true } : null
    const code = folders.map(f => ({ id: `section-${f.id}`, title: f.name, sub: h.summaryOf(f) || f.path || '', cards: spread(f), folder: f }))
    if (rest.length) code.push({ id: 'section-more', title: folders.length ? 'More' : 'Files', sub: 'Smaller folders and files', cards: fit('', rest, quota.get('')) })
    if (base.bottom === 'parts') {
      // What each part does: every file under each top folder, each with the sentence that says what it is for.
      // Grouped like the folders (h.fit, at most its quota), so the top never turns into a wall of tiny file cards.
      for (const f of partFolders) {
        const cards = spread(f)
        code.push({ id: `section-${f.id}`, title: f.name, sub: h.summaryOf(f) || 'What each part does', cards, more: Math.max(0, filesUnder(f).length - cards.length), parts: true, folder: f })
      }
      if (loose.length) code.push({ id: 'section-more', title: loose.some(bare) ? 'Other files and folders' : code.length ? 'Other files' : 'Files', sub: 'What each part does', cards: fit('', loose, quota.get('')), parts: true })
    }
    // Grouping cannot always come down to a quota (h.fit keeps at least two cards, and some groups stay apart): while the
    // top still holds too many cards, the smallest folder section showing more than one shows its folder alone. The File
    // explorer comes down the same way once its folders' own entries add up to more than MAX_CARDS (its loose files
    // first fitted to their quota): real folders as lists, not a wall of 41 cards with their names cut.
    const count = () => arch.length + code.reduce((n, s) => n + s.cards.length, 0)
    if (onFiles && count() > MAX_CARDS) {
      const more = code.find(s => s.id === 'section-more')
      if (more) more.cards = fitTo('', rest, quota.get('') ?? 2)
    }
    if (!onFiles || count() > MAX_CARDS) {
      for (let guard = 0; count() > MAX_CARDS && guard < code.length; guard++) {
        const s = code.filter(c => c.folder && c.cards.length > 1).sort((a, b) => a.cards.length - b.cards.length || files(a.folder) - files(b.folder))[0]
        if (!s) break
        s.cards = [s.folder]
        if (s.parts) s.more = Math.max(0, filesUnder(s.folder).length - 1)
      }
      // When most folder sections are left showing their folder alone (drawn as a list of what is inside, wholeCard),
      // the few still showing grouped cards do too: one row of folder lists reads at a glance, where a lone section of
      // squeezed group cards among them forced a second row and a smaller zoom for everything.
      const folderSecs = code.filter(c => c.folder), solo = folderSecs.filter(c => c.cards.length === 1 && c.cards[0] === c.folder)
      if (solo.length >= 3 && solo.length * 2 > folderSecs.length) for (const c of folderSecs) if (!solo.includes(c)) { c.cards = [c.folder]; if (c.parts) c.more = Math.max(0, filesUnder(c.folder).length - 1) }
    }

    // Nothing the base asked for is here (only services under the Files base, say): show what there is as plain cards
    // instead of an empty page; when even that is empty (all hidden), there is no section at all and nothing is drawn.
    if (!archSection && !code.length && kids.length) code.push({ id: 'section-more', title: 'Parts', sub: 'Everything at the top of the project', cards: fit('', kids) })
    const sections = [...(archSection ? [archSection] : []), ...code]
    // The architecture's arrows lifted to its cards (a group card stands for the services inside it).
    const archEdges = arch.length && h.edgesAmong ? h.edgesAmong(arch.map(b => b.id)) : edges
    const L = window.PlovaneLayout
    let cg = gap * 1.1
    // Input: s (object)
    // Output: number
    // Processing: The width a section would like: enough columns for its cards to come out a little wider than tall overall.
    let partW = cardW * 1.4, partH = cardH * 1.7 // a part's card has room for the sentence saying what it does
    let archH = base.bottom === 'none' ? cardH * 1.6 : cardH * 1.3 // the diagram's cards list what each part does too
    // A section left showing only its own folder is drawn as one list card (wholeCard): it asks for a card's width, not a
    // section's (no frame padding around it), and only it being narrower than a card counts as squeezed.
    const whole = s => !s.arch && s.folder && s.cards.length === 1 && s.cards[0] === s.folder
    const natural = (s, columns = 0) => {
      if (whole(s)) return cardW * 1.45
      if (s.arch && L) { const c = Math.max(1, Math.min(s.cards.length, Math.ceil(Math.sqrt(s.cards.length * 2.2)))); return c * cardW * 1.2 + (c - 1) * cardW * 0.9 + 2 * pad }
      if (s.arch) { const n = tiers(s.cards, archEdges).length; return n * cardW * 1.05 + (n - 1) * cardW * 0.7 + 2 * pad }
      const cw0 = s.parts ? partW : cardW
      const cols = columns || colsOf(s)
      return cols * cw0 + (cols - 1) * cg + 2 * pad
    }
    // Input: s (object)  Output: number  Processing: The columns a section of cards would like (a little wider than tall).
    const colsOf = s => Math.max(1, Math.min(s.cards.length, Math.ceil(Math.sqrt(s.cards.length * 2.2))))
    // A card's title as drawn from afar (a folded run of folders shows its last folder; its path is the small print).
    const titleOf = b => String(b.meta?.chain?.name || b.name || b.id)
    // The smallest a card title is drawn on screen (lod.css: 11.5px, a little more for safety), in board units at about
    // the zoom the top is fitted at: the size a title must fit at not to be cut.
    const minTitle = 12 / fitScaleOf({ w: frame.w, h: frame.h > 0 ? frame.h : frame.w * 0.6 })
    // Input: s (object: a section drawn as its folder's list, wholeCard), width (number)
    // Output: number  Processing: The height its list needs: padding, title and gap, a line per entry (never under
    //   11.5px on screen, sections.css) and half a line to spare; at least a card's height.
    const lineMin = 11.5 / fitScaleOf({ w: frame.w, h: frame.h > 0 ? frame.h : frame.w * 0.6 })
    const listHeight = (s, width) => {
      const fs = Math.min(headH * 0.5, width * 0.08), n = Math.min(40, h.childrenOf(s.folder.id).length)
      return Math.max(cardH, fs * 3.6 + (n + 0.5) * Math.max(fs * 0.92, lineMin) * 1.35)
    }
    // Input: s (object), width (number)
    // Output: object (where each card goes inside the section, relative to its top-left, and the height)
    // Processing: Lay a section's cards out at a width: architecture in tiers, folders in a grid.
    const arrange = (s, width, minRows = 1) => {
      const body = width - 2 * pad, top = headH + pad * 0.6, spots = []
      if (s.arch && L) {
        // Layered (layout.js): what calls sits above what it calls, ordered to cut crossings, in a box about half as tall as
        // wide; cards keep a readable size inside their cells and the spare room becomes gaps for the arrows.
        const ids = s.cards.map(b => b.id), boxH = archBox ?? Math.max(archH * 1.4, body * 0.5)
        // A busy diagram (twoRows) asks for cells shaped like two rows of half its cards, so the two rows its box has
        // room for win over one long row of tall cells at every density.
        const across = Math.ceil(ids.length / 2), inTwo = twoRows && boxH >= archH * 2.2 + cg * 2 - 1e-6
        const ratio = inTwo ? Math.max(1, ((body - cg * 2 * (across - 1)) / across) / ((boxH - cg * 2) / 2)) : 1.8
        const cells = L.place(ids, archEdges, { x: pad, y: top, w: body, h: boxH }, { pad: 0, gap: cg * 2, ratio })
        cells.forEach((c, i) => { const w = Math.min(c.w, cardW * 1.2), hh = Math.min(c.h, archH * 1.1); spots.push({ b: s.cards[i], x: c.x + (c.w - w) / 2, y: c.y + (c.h - hh) / 2, w, h: hh }) })
        const ys = spots.map(sp => sp.y), lo = Math.min(...ys) - top
        spots.forEach(sp => { sp.y -= lo })
        // One row of cards whose arrows skip over a card has to route them above and below the row: a lane of room on
        // each side keeps those arrows off the cards they pass.
        const oneRow = spots.every(sp => Math.abs(sp.y - spots[0].y) < 1), xOf = new Map(spots.map(sp => [sp.b.id, sp.x]))
        const skips = archEdges.some(([a, b]) => xOf.has(a) && xOf.has(b) && spots.some(sp => sp.x > Math.min(xOf.get(a), xOf.get(b)) + 1 && sp.x < Math.max(xOf.get(a), xOf.get(b)) - 1))
        const lane = archLanes && oneRow && skips ? cg * 0.8 : 0
        spots.forEach(sp => { sp.y += lane })
        return { spots, height: Math.max(...spots.map(sp => sp.y + sp.h)) + pad + lane }
      }
      if (s.arch) {
        const cols = tiers(s.cards, archEdges), n = cols.length, rows = Math.max(...cols.map(c => c.length))
        const cw = Math.min(cardW * 1.05, body / (n + (n - 1) * 0.45)), colGap = n > 1 ? Math.min(cw * 0.9, (body - n * cw) / (n - 1)) : 0
        const ch = archH, rowGap = cg * 0.8, left = pad + (body - (n * cw + (n - 1) * colGap)) / 2
        cols.forEach((col, c) => col.forEach((b, r) => spots.push({ b, x: left + c * (cw + colGap), y: top + (rows - col.length) * (ch + rowGap) / 2 + r * (ch + rowGap), w: cw, h: ch })))
        return { spots, height: top + rows * ch + (rows - 1) * rowGap + pad }
      }
      const cw0 = s.parts ? partW : cardW, ch0 = s.parts ? partH : cardH
      // As many columns as fit, then balanced rows (lengths differ by at most one, as on the inner levels): 4 cards
      // where 3 fit make 2 + 2, not 3 + 1.
      const most = Math.max(1, Math.min(s.cards.length, Math.floor((body + cg) / (cw0 * 0.8 + cg))))
      const rows = Math.min(s.cards.length, Math.max(minRows, Math.ceil(s.cards.length / most))), cols = Math.ceil(s.cards.length / rows)
      const cw = (body - cg * (cols - 1)) / cols
      // The first n % rows rows hold one card more; a shorter row is centred under the longer ones.
      const n = s.cards.length, short = Math.floor(n / rows), long = n - short * rows
      let j = 0
      for (let r = 0; r < rows; r++) {
        const len = short + (r < long ? 1 : 0), row = s.cards.slice(j, j + len)
        // Each card in a row as wide as its name asks (rowWidths); a short row's cards may grow into some of its spare room.
        // A title that would still be cut at its share takes width from neighbours whose titles fit with room to spare (giveRoom).
        const least = Math.min(cw, Math.max(cw * 0.9, cw0 * (s.parts ? 1.12 : 0.77))), names = row.map(titleOf)
        const ws = giveRoom(names, rowWidths(names.map(t => t.length), cw, len < cols ? Math.min(cw * 1.5, (body - cg * (len - 1)) / len) : cw, least), least, minTitle)
        let x = pad + (body - (ws.reduce((a, v) => a + v, 0) + cg * (len - 1))) / 2
        for (let c = 0; c < len; c++, j++) { spots.push({ b: s.cards[j], x, y: top + r * (ch0 + cg), w: ws[c], h: ch0, even: cw }); x += ws[c] + cg }
      }
      return { spots, height: top + rows * ch0 + (rows - 1) * cg + pad }
    }
    // The shape to fill: the frame whiteboard.js shaped like the window's free room (so the top fits it edge to edge at a
    // readable zoom), else the canvas less its bars.
    const view = document.getElementById('canvas-viewport')
    const shaped = frame.h > 0 && frame.h < frame.w * 1.2
    const aspect = shaped ? Math.max(1, Math.min(4.5, frame.w / frame.h)) : Math.max(1.2, Math.min(3, ((view?.clientWidth || 1400) - 80) / Math.max(200, (view?.clientHeight || 700) - 120)))
    let y0 = inner.y + pad * 0.4, between = gap * 1.2
    const goalH = frame.w / aspect
    // The diagram's box: as tall as the room left over once the other sections are laid out (searched below), so a
    // short wide window gets a short wide diagram; at most half as tall as wide, at least room for its cards.
    let archBox = null
    const fanOut = new Map()
    for (const [a, b] of archSection ? archEdges : []) if (a !== b) { if (!fanOut.has(a)) fanOut.set(a, new Set()); fanOut.get(a).add(b) }
    let archLanes = true
    let twoRows = arch.length >= 6 && [...fanOut.values()].some(t => t.size >= 3)
    // Input: k (number: 1 = the sizes above)
    // Output: void
    // Processing: Set every card, gap and section header size for density k (the project's own title band keeps its size).
    const scaleTo = k => {
      const kk = Math.min(k, 1) // bigger cards (GROW) keep the headers and gaps of density 1
      pad = frame.w * 0.022 * kk; gap = frame.w * 0.028 * kk; headH = frame.w * 0.034 * kk; W = frame.w - 2 * pad
      cardW = frame.w * 0.125 * k; cardH = frame.w * 0.058 * k; cg = gap * 1.1
      partW = cardW * 1.4; partH = cardH * 1.7; archH = base.bottom === 'none' ? cardH * 1.6 : cardH * 1.3
      y0 = inner.y + pad * 0.4; between = gap * 1.2
      // A diagram of 6+ cards where one card sends 3+ arrows gets room for two rows: in one row its arrows have to run
      // over and under the cards between their ends (exponotif: four arrows ~5px from other cards' edges).
      archBox = shaped && archSection && L ? (twoRows ? Math.max(archH * 1.4, archH * 2.2 + cg * 2) : archH * 1.4) : null
    }
    let plan = null
    const n = sections.length
    // Input: o (object: a laid-out section)  Output: boolean  Processing: Whether any of its cards is squeezed too narrow to
    //   read, or, in a section of one column, too narrow for its title (share: need).
    const squeezed = o => whole(o.s) ? o.width < cardW * 1.15 : o.need && o.width < o.need * 0.97 ? true : o.spots.some(sp => (sp.even ?? sp.w) < cardW * (o.s.arch ? 0.95 : o.s.parts ? 1.1 : 0.75)) // the even width: sharing a row by name length (rowWidths) does not change which plan wins
    // Every way to cut the sections (in order) into rows; each row shares the width by what its sections would like.
    const search = () => {
      plan = null
      for (let mask = 0; mask < (1 << Math.max(0, n - 1)); mask++) {
        if (L && archSection && n > 1 && !(mask & 1)) continue // the diagram gets a row of its own: its arrows and labels need the room
        const rows = [[]]
        sections.forEach((sec, i) => { rows[rows.length - 1].push(sec); if (i < n - 1 && mask & (1 << i)) rows.push([]) })
        let total = y0
        const laid = rows.map(row => {
          // Each section's width in proportion to the width it would like. When that squeezes a card too narrow (a
          // section of one card cannot stack its cards as the others do), the section asking for the most columns
          // gives one up, one at a time, until none is squeezed: a row of 3 + 2 + 1 cards becomes 2 + 2 + 1 (two rows
          // in the first section), not one column each.
          const cols = row.map(sec => sec.arch ? 0 : colsOf(sec))
          // A section of one column whose card title would be cut at its share (a lone "EXNotifications" beside a section
          // of eight) takes width from the others, each keeping at least 85% of its share and what its own widest-asking
          // row of titles needs (moveRoom), so no title is cut to save another.
          const share = () => {
            const want = row.map((sec, i) => natural(sec, cols[i])), room = W - between * (row.length - 1), k = room / want.reduce((a, v) => a + v, 0)
            const asks = sec => sec.cards.map(b => Math.min(cardW * 1.6, titleNeed(titleOf(b), minTitle))).sort((a, b) => b - a)
            const ws = want.map(v => v * k), need = row.map((sec, i) => !sec.arch && !whole(sec) && cols[i] === 1 ? asks(sec)[0] + 2 * pad : 0)
            const keep = row.map((sec, i) => need[i] || (sec.arch || whole(sec) ? ws[i] * 0.85 : Math.max(ws[i] * 0.85, asks(sec).slice(0, cols[i]).reduce((a, v) => a + v, 0) + (cols[i] - 1) * cg + 2 * pad)))
            const fair = row.length > 1 ? moveRoom(need, ws, keep) : ws
            return row.map((sec, i) => ({ s: sec, width: fair[i], need: need[i], ...arrange(sec, fair[i]) }))
          }
          let out = share()
          for (let guard = 0; row.length > 1 && out.some(squeezed) && guard < MAX_CARDS; guard++) {
            const most = cols.indexOf(Math.max(...cols))
            if (cols[most] <= 1) break
            cols[most]--
            const alt = share()
            if (!alt.some(squeezed) || alt.filter(squeezed).length <= out.filter(squeezed).length) out = alt
          }
          const height = Math.max(...out.map(o => o.height))
          // A section of cards left much shorter than its row (one row of cards beside a section that stacked into two)
          // stacks into as many rows as the row's height holds, so its cards fill the section instead of a blank half.
          out.forEach((o, i) => {
            if (o.s.arch || whole(o.s) || o.s.cards.length < 2) return
            const rowsNow = new Set(o.spots.map(sp => Math.round(sp.y))).size
            for (let r = Math.min(o.s.cards.length, rowsNow + 3); r > rowsNow; r--) {
              const alt = arrange(o.s, o.width, r)
              if (alt.height <= height + 1 && !squeezed({ ...o, ...alt })) { out[i] = { ...o, ...alt }; break }
            }
          })
          out.forEach(o => { o.own = o.height; o.height = height })
          total += height + between
          return out
        })
        // Cards squeezed too narrow to read rule a plan out (architecture names are longer, so they need more room).
        const crowd = laid.flat().some(squeezed) ? 1 : 0
        // In a room-shaped frame, coming out taller than the room costs zoom, so it weighs far more than coming out short.
        const over = Math.log((total - between + pad * 0.6) / goalH)
        // Sections much shorter than their row leave blank bands (a lone card beside a section of three rows): a little
        // cost for the share of the drawn area left blank that way (BLANK_COST), so rows of like heights win a near tie.
        const area = laid.flat().reduce((a, o) => a + o.width * o.height, 0)
        const blank = area ? laid.flat().reduce((a, o) => a + o.width * Math.max(0, o.height - (whole(o.s) ? o.height : o.own)), 0) / area : 0
        const score = (shaped ? Math.max(0, over) * 3 + Math.abs(over) * 0.25 : Math.abs(Math.log((frame.w / total) / aspect))) + crowd * 10 + blank * BLANK_COST
        if (!plan || score < plan.score) plan = { laid, score, total }
      }
    }
    const used = () => plan.total - between + pad * 0.6
    // Input: k (number)
    // Output: void
    // Processing: The best plan at density k, the diagram's box grown into the spare height.
    const planAt = k => {
      scaleTo(k)
      search()
      // Grow the diagram's box into the spare height: the tallest of a few sizes whose layout still fits (its cards keep
      // their size, so a taller box can switch to more rows and come out taller than the room).
      if (archBox != null && plan && goalH - used() > pad) {
        const least = archBox, most = Math.max(least, Math.min((W - 2 * pad) * 0.5, least + goalH - used())), first = { archBox, plan }
        let done = false
        for (let k = 0; k <= 5 && !done; k++) {
          archBox = most - (most - least) * k / 6
          search()
          done = used() <= goalH + 1
        }
        if (!done) ({ archBox, plan } = first)
      }
    }
    // Denser only when needed: a top too tall for the room is tried at smaller densities (DENSER), which reflows its
    // sections into wider rows (more cards side by side, fewer rows). The first density whose top fits the room edge to
    // edge wins (below FIT_ALWAYS only when its cards come out at most FILL_SLACK smaller than the biggest of the taller
    // tops), so a short wide window is filled instead of drawn as a narrow column with blank sides; when none fits, the
    // one whose cards come out biggest on screen (density x the zoom it fits at).
    const fits = () => plan && plan.score < 10 && used() <= goalH + 1 // and not crowded
    // Input: none  Output: {k, size} (the density chosen and how big its cards come out on screen)
    // Processing: The density search above (DENSER when too tall, GROW when there is room), the chosen plan left laid out.
    const pickDensity = () => {
      planAt(1)
      let k = 1
      if (shaped && plan && !fits()) {
        const onScreen = k => k * Math.min(1, goalH / used()) - (plan.score >= 10 ? 1 : 0) // a crowded plan only as a last resort
        let best = { k: 1, size: onScreen(1) }
        for (const k of DENSER) {
          planAt(k)
          const size = onScreen(k)
          // Smaller densities that fit only come out smaller still (their size is k), so the first that fits ends the search.
          if (fits()) { if (k >= FIT_ALWAYS || size >= best.size * (1 - FILL_SLACK)) best = { k, size }; break }
          if (size > best.size + 1e-6) best = { k, size }
        }
        k = best.k
      } else if (shaped && plan) {
        // Bigger when there is room: a top of few cards fills a room-shaped frame by drawing them bigger (and, as the
        // inner levels do, in more rows when that shapes it better), instead of a thin strip over a blank bottom. Of the
        // sizes that still fit and crowd no card, the one that fills the most of the room's height wins (the bigger on a tie).
        let best = { k: 1, fill: used() / goalH }
        for (const k of GROW) { planAt(k); if (fits() && used() / goalH > best.fill + 0.02) best = { k, fill: used() / goalH } }
        k = best.k
      }
      planAt(k)
      return { k, size: plan ? k * Math.min(1, goalH / used()) : 0, fit: fits() }
    }
    // A busy diagram in two rows, and a one-row diagram with a lane of room above and below for arrows that skip over a
    // card, both cost height: each is kept only when the top still fits the room edge to edge (no blank sides) with
    // cards at least TWO_ROWS_KEEP of the size the plain one-row diagram gets; in a room too short for it (a wide
    // 1280x720 window) the diagram goes back to a plain row rather than a narrow column of small cards.
    const busy = twoRows
    const variants = shaped && archSection && L ? [...(busy ? [[true, true]] : []), [false, true], [false, false]] : [[false, false]]
    const tried = variants.map(([two, lanes]) => { twoRows = two; archLanes = lanes; return { two, lanes, ...pickDensity() } })
    const plain = tried[tried.length - 1]
    const chosen = tried.find(t => t === plain || (t.fit && t.size >= plain.size * TWO_ROWS_KEEP))
    twoRows = chosen.two; archLanes = chosen.lanes
    if (chosen !== plain) planAt(chosen.k)

    let y = y0, html = ''
    const cards = [], headers = [], frames = []
    const isWhole = o => whole(o.s)
    // A folder list (wholeCard) is as tall as its list, not its row: a card of 1-7 names stretched to a row of cards
    // read as mostly blank. Each row comes down to its tallest section (a list's own need, a section of cards its own
    // height), and the space saved is given back to the last row's lists when they need more (below).
    const listNeed = o => listHeight(o.s, o.width)
    let saved = 0
    for (const row of plan ? plan.laid.filter(r => r.length) : []) {
      const was = row[0].height
      row.forEach(o => { o.need = isWhole(o) ? listNeed(o) : null })
      const rowH = Math.min(was, Math.max(...row.map(o => isWhole(o) ? Math.min(was, o.need) : o.own ?? was)))
      row.forEach(o => { o.height = rowH })
      saved += was - rowH
    }
    // A last row of folder lists grows into the room left under it (up to half again its height, and no more than its
    // longest list needs), so the lists show more of what is inside instead of being cut short above a blank band.
    const lastRow = plan ? plan.laid.filter(r => r.length).at(-1) : null
    const left = plan ? goalH - (used() - saved) : 0
    if (shaped && lastRow && lastRow.some(isWhole) && left > pad) {
      const want = Math.max(0, ...lastRow.filter(isWhole).map(o => o.need - o.height))
      const grow = Math.min(left - pad * 0.5, lastRow[0].height * 0.5, want)
      if (grow > 0) lastRow.forEach(o => { o.height += grow })
    }
    for (const row of plan ? plan.laid.filter(r => r.length) : []) { // no sections leaves one empty row: nothing to draw
      let x = pad
      for (const o of row) {
        // A section left showing only its own folder (one card named like the section) is drawn as that folder's card,
        // the size of the section, listing what is inside: no frame around a single card of the same name.
        if (isWhole(o)) {
          const rect = { x, y, w: o.width, h: Math.min(o.height, o.need ?? o.height) }
          cards.push({ id: o.s.folder.id, rect })
          html += wholeCard(o.s.folder, rect, h, Math.min(headH * 0.5, rect.w * 0.08))
          x += o.width + between
          continue
        }
        o.spots.forEach(sp => {
          const rect = { x: x + sp.x, y: y + sp.y, w: sp.w, h: sp.h }
          cards.push({ id: sp.b.id, rect })
          html += o.s.arch ? archCard(sp.b, rect, h) : o.s.parts && !h.childrenOf(sp.b.id).length ? partCard(sp.b, rect, h, o.s.folder) : sectionCard(sp.b, rect, h, o.s.folder)
        })
        // The header is an obstacle for arrows; its frame tells them where the section ends (they keep inside it).
        headers.push({ x, y, w: o.width, h: headH, frame: { x, y, w: o.width, h: o.height } })
        frames.push({ s: o.s, x, top: y, width: o.width, height: o.height })
        x += o.width + between
      }
      y += row[0].height + between
    }
    // A section's small print: what it is, how many cards it shows, and what a click does (headerSub drops what does not fit).
    const subOf = s => ({
      title: s.title, sub: s.sub,
      count: s.arch ? '' : s.parts ? `${s.cards.length} part${s.cards.length === 1 ? '' : 's'}${s.more ? ` · ${s.more} more` : ''}` : `${s.cards.length} shown`,
      hint: s.arch ? 'click an arrow to see the steps it goes through' : s.parts ? 'click one to read its code' : 'point at a card to see what it uses',
    })
    const framesHTML = frames.map(({ s, x, top, width, height }) => {
      const go = s.folder ? ` data-section-go="${h.esc(s.folder.id)}" title="Zoom into ${h.esc(s.title)}"` : ''
      return `<section class="wb-section ${s.arch ? 'arch' : ''}" data-section="${h.esc(s.id)}" style="left:${x}px;top:${top}px;width:${width}px;height:${height}px">
        <header style="height:${headH}px;font-size:${headH * 0.5}px"${go}><b>${s.arch ? '◇' : s.folder ? '▰' : '▤'} ${h.esc(s.title)}</b><small>${h.esc(headerSub(subOf(s), width, headH * 0.5))}</small></header></section>`
    }).join('')
    return { html: framesHTML + html, cards, headers, height: y - (frames.length ? between : 0) + pad * 0.6 } // no gap after the last row
  }

  /**
   * Input: b (object)
   * Output: string
   * Processing: The pin on a block the person arranged, the same as on cards inside folders (whiteboard.js pinMark).
   * Changed by: Claude Code
   * Date: 2026-12-23
   */
  const pinOf = b => (typeof window !== 'undefined' && window.PlovaneWhiteboard?.pinMark?.(b)) || ''

  /**
   * Input: b (object), r (object), h (object)
   * Output: string
   * Processing: A card for one part of the architecture: icon, name, kind and its one-line summary, in type big enough to read at the top level, with its widgets as small signs (widgets.js); a two-line name drops the summary line (sc-two).
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function archCard(b, r, h) {
    const o = h.overlayOf(b), w = window.PlovaneWidgets?.forBlock(b.id, 0, true) || { cls: '', style: '', html: '' }, sub = h.summaryOf(b), kind = { external: 'outside system', server: 'server', service: 'service', database: 'database', queue: 'queue' }[b.kind] || b.kind
    return `<article class="nest-card ${h.esc(b.kind)}-card arch-card${h.selected === b.id ? ' selected' : ''}${o.cls}${w.cls}" data-block="${h.esc(b.id)}" title="${h.esc(o.tip || sub)}" style="${o.style}${w.style}--w:${r.w};left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px;font-size:${Math.min(r.h * 0.24, r.w * 0.09)}px">
      <header><span class="nest-icon">${h.iconOf(b)}</span><span class="nest-name">${h.esc(b.name || b.id)}</span>${pinOf(b)}${h.badgeOf(b)}${o.html}${w.html}</header>
      <small>${h.esc(kind)}${sub && sub !== b.kind ? ` · ${h.esc(sub)}` : ''}</small>${doesHTML(b, h)}</article>`
  }

  /**
   * Input: b (object), h (object)
   * Output: string
   * Processing: What a part of the diagram does, from its labelled arrows: "sends email → smtp", at most three lines.
   * Changed by: Claude Code
   * Date: 2026-12-15
   */
  function doesHTML(b, h) {
    const board = window.PlovaneWhiteboard?.board?.board
    if (!board) return ''
    const named = id => board.blocks?.[id]?.name || id
    const lines = Object.values(board.arrows || {}).filter(a => a.source === b.id && (a.style?.label || a.endpoint))
      .map(a => `${a.style?.label || a.endpoint} → ${named(a.target)}`)
    if (!lines.length) return ''
    return `<ul class="arch-does">${lines.slice(0, 3).map(l => `<li>${h.esc(l)}</li>`).join('')}${lines.length > 3 ? `<li class="more">+${lines.length - 3} more</li>` : ''}</ul>`
  }

  /**
   * Input: b (object), r (object), h (object), folder (object | undefined)
   * Output: string
   * Processing: A card for one file (or an empty folder) in "what each part does": its name and folder, the sentence that says what it is for, and its language, with overlay marks and widgets.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function partCard(b, r, h, folder) {
    const o = h.overlayOf(b), w = window.PlovaneWidgets?.forBlock(b.id, 0, true) || { cls: '', style: '', html: '' }, sub = h.summaryOf(b)
    const rel = folder && b.path && folder.path && b.path.startsWith(folder.path + '/') ? b.path.slice(folder.path.length + 1) : (b.path || b.name || '')
    const where = rel.includes('/') ? rel.slice(0, rel.lastIndexOf('/') + 1) : ''
    const does = sub && sub !== b.path && sub !== b.kind ? sub : b.kind === 'folder' ? 'Nothing in it yet.' : 'Not described yet.'
    return `<article class="nest-card ${h.esc(b.kind)}-card part-card${h.selected === b.id ? ' selected' : ''}${o.cls}${w.cls}" data-block="${h.esc(b.id)}" title="${h.esc(o.tip || b.path || '')}" style="${o.style}${w.style}--w:${r.w};left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px;font-size:${Math.min(r.h * 0.13, r.w * 0.065)}px">
      <header><span class="nest-icon">${h.iconOf(b)}</span><span class="nest-name">${where ? `<i>${h.esc(where)}</i>` : ''}${h.esc(b.name || b.id)}</span>${pinOf(b)}${h.badgeOf(b)}${o.html}${w.html}</header>
      <p class="part-does">${h.esc(does)}</p><small>${h.esc(b.meta?.language || b.kind)}</small></article>`
  }

  /**
   * Input: name (string), w (number: the card's width), fs (number: its font size)
   * Output: boolean
   * Processing: Whether a section card's bold name (about 0.6em a letter) needs a second line beside its icon and padding.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function wrapsName(name, w, fs) {
    return String(name).length * 0.6 * fs > w - fs * 3.2
  }

  /**
   * Input: b (object), r (object), h (object), folder (object | undefined)
   * Output: string
   * Processing: A card for a folder or file in a section: a big name (with the folder it sits in when it was opened out), its one-line summary, and for a folder the first few things inside it, with its widgets as small signs (widgets.js); a two-line name drops the summary line (sc-two).
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function sectionCard(b, r, h, folder) {
    const o = h.overlayOf(b), w = window.PlovaneWidgets?.forBlock(b.id, 0, true) || { cls: '', style: '', html: '' }, kids = h.childrenOf(b.id), sub = h.summaryOf(b)
    const path = folder && b.path && folder.path && b.path.startsWith(folder.path + '/') ? b.path.slice(folder.path.length + 1) : ''
    // A folded run of folders (collapseChains) is titled by its last folder; the run before it is its small print
    // ("in src/main/java/expo"), shown under the title from afar too.
    const chain = b.meta?.chain, own = chain ? chain.name : (b.name || b.id)
    const where = chain ? '' : path.includes('/') ? path.slice(0, path.lastIndexOf('/') + 1) : ''
    const fs = Math.min(r.h * 0.2, r.w * 0.085), name = `${where}${own}`
    // A name too wide for one line takes two: then the summary line goes (the chips below list what is inside), so the
    // second title line is never drawn over it.
    const twoLines = kids.length > 0 && wrapsName(name, r.w, fs)
    const inside = kids.length ? `<div class="sc-kids">${kids.slice(0, 6).map(k => `<span>${h.iconOf(k)} ${h.esc(shortName(k))}</span>`).join('')}${kids.length > 6 ? `<span class="more">+${kids.length - 6}</span>` : ''}</div>` : ''
    return `<article class="nest-card ${h.esc(b.kind)}-card section-card${twoLines ? ' sc-two' : ''}${h.selected === b.id ? ' selected' : ''}${o.cls}${w.cls}" data-block="${h.esc(b.id)}" title="${h.esc(o.tip || sub || b.path || '')}" style="${o.style}${w.style}--w:${r.w};left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px;font-size:${fs}px">
      <header><span class="nest-icon">${h.iconOf(b)}</span><span class="nest-name">${where ? `<i>${h.esc(slashBreaks(where))}</i>` : ''}${h.esc(own)}</span>${pinOf(b)}${h.badgeOf(b)}${o.html}${w.html}${chain ? `<span class="nest-sum">in ${h.esc(slashBreaks(chain.prefix))}</span>` : ''}</header>
      <small>${kids.length ? `${kids.length} inside` : h.esc(b.meta?.language || b.kind)}${chain ? ` · in ${h.esc(slashBreaks(chain.prefix))}` : sub && sub !== b.path ? ` · ${h.esc(sub)}` : ''}</small>${inside}</article>`
  }

  /**
   * Input: name (string: a list line)
   * Output: [string, string] (the part that may be cut, the end always shown)
   * Processing: A list line is cut in the middle, as lod.js middleCut cuts titles: the first part is cut to the line's
   *   room with "…" right against the end (fitLists; the page's ellipsis, sections.css, until then), and the end always shows: its extension and the five letters before it ("Async.ts"), or the
   *   last five letters (and a folder's "/"). A name of 14 characters or fewer is never split (it keeps its own end).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function keepEnds(name) {
    const text = String(name || '')
    if (text.length <= 14) return [text, '']
    const slash = text.endsWith('/') ? '/' : '', bare = slash ? text.slice(0, -1) : text
    const dot = bare.lastIndexOf('.'), ext = dot > 0 && bare.length - dot <= 6 ? bare.slice(dot) : ''
    const keep = ext.length + 5
    return [bare.slice(0, bare.length - keep), bare.slice(bare.length - keep) + slash]
  }

  /**
   * Input: full (string: the part of a list line that may be cut), room (number: the width it may take), measure
   *   (function(string): number, the width of a text in the line's font)
   * Output: string (full when it fits, else its longest start that fits with "…" after it, joined with no space)
   * Processing: The cut a list line is drawn with (fitLists): "cancelAllSch…" right before its kept end "Async.ts",
   *   instead of the page's own ellipsis, which leaves a blank of up to a letter between the "…" and the end.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function cutToFit(full, room, measure) {
    const text = String(full || '')
    if (measure(text) <= room + 0.01) return text
    let lo = 0, hi = text.length
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (measure(text.slice(0, mid).trimEnd() + '…') <= room + 0.01) lo = mid; else hi = mid - 1 }
    return text.slice(0, lo).trimEnd() + '…'
  }

  let fitCtx = null, fitWatch = null, fitQueued = false
  /**
   * Input: none
   * Output: void
   * Processing: Cuts every folder list line drawn in two parts (keepEnds) to the room its line has, measured in its
   *   own font (cutToFit), so the "…" sits right against the kept end ("cancelAllSch…Async.ts"); the full name stays
   *   the line's tooltip. A list is cut again only when its font size or width changed (zooming out past the 11.5px
   *   floor changes the font, sections.css); the page's own ellipsis stays as the fallback.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function fitLists() {
    fitQueued = false
    if (typeof document === 'undefined' || !document.querySelectorAll) return
    const world = document.getElementById('canvas-world')
    if (world && !fitWatch && typeof MutationObserver === 'function') {
      // The camera writes --z on the world's style: a zoom may move the list font across its floor.
      fitWatch = new MutationObserver(queueFitLists)
      fitWatch.observe(world, { attributes: true, attributeFilter: ['style'] })
    }
    fitCtx ||= document.createElement('canvas').getContext?.('2d')
    if (!fitCtx) return
    for (const ul of document.querySelectorAll('.whole-card .wc-kids')) {
      const first = ul.querySelector('.wc-h')
      if (!first) continue
      const cs = getComputedStyle(first), font = `${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`, w = ul.clientWidth
      if (ul.dataset.fitFont === font && Number(ul.dataset.fitW) === w) continue
      ul.dataset.fitFont = font; ul.dataset.fitW = String(w)
      fitCtx.font = font
      if ('letterSpacing' in fitCtx) fitCtx.letterSpacing = cs.letterSpacing === 'normal' ? '0px' : cs.letterSpacing
      // A little slack (8% of a letter's height, at least 1px): the page lays text out a hair wider than the canvas measures.
      const measure = t => fitCtx.measureText(t).width, slack = Math.max(1, parseFloat(cs.fontSize) * 0.08)
      for (const li of ul.children) {
        const head = li.querySelector('.wc-h'), tail = li.querySelector('.wc-t')
        if (!head || !tail) continue
        head.dataset.full ??= head.textContent
        head.textContent = cutToFit(head.dataset.full, li.clientWidth - measure(tail.textContent) - slack, measure)
      }
    }
  }

  /**
   * Input: none  Output: void  Processing: fitLists on the next frame (once, however many times it is asked for).
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function queueFitLists() {
    if (fitQueued || typeof requestAnimationFrame !== 'function') return
    fitQueued = true
    requestAnimationFrame(fitLists)
  }

  /**
   * Input: b (object: a folder), r (object), h (object), fs (number: the section titles' font size)
   * Output: string
   * Processing: A folder drawn in place of a section that would hold only it: its name as a section title with how many
   *   entries it holds, and under it those entries, one a line (as many as fit), never drawn under 11.5px on screen, still
   *   shown when the card is title-only (lod.js) so the folder's content reads without zooming in.
   * Changed by: Claude Code
   * Date: 2026-12-24
   */
  function wholeCard(b, r, h, fs) {
    const o = h.overlayOf(b), w = window.PlovaneWidgets?.forBlock(b.id, 0, true) || { cls: '', style: '', html: '' }, kids = h.childrenOf(b.id), sub = h.summaryOf(b)
    // Every entry is listed; the list wraps the ones that do not fit into a column outside the card (sections.css), so
    // no line is ever drawn half cut, and the count beside the name says how many there are.
    // A name too long for the line is cut in the middle (keepEnds, then fitLists: "cancelAllSch…Async.ts"), not at its end.
    const line = k => { const [head, tail] = keepEnds(`${shortName(k)}${k.kind === 'folder' ? '/' : ''}`); return `<li title="${h.esc(shortName(k))}"><span class="wc-h">${h.esc(head)}</span>${tail ? `<span class="wc-t">${h.esc(tail)}</span>` : ''}</li>` }
    if (kids.length) queueFitLists() // cut long lines to their room once the card is on the page
    const list = kids.length ? `<ul class="wc-kids">${kids.slice(0, 40).map(line).join('')}</ul>` : ''
    return `<article class="nest-card ${h.esc(b.kind)}-card section-card whole-card${h.selected === b.id ? ' selected' : ''}${o.cls}${w.cls}" data-block="${h.esc(b.id)}" title="${h.esc(o.tip || sub || b.path || '')}" style="${o.style}${w.style}--w:${r.w};left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px;font-size:${fs}px">
      <header><span class="nest-icon">${h.iconOf(b)}</span><span class="nest-name">${h.esc(b.name || b.id)}</span>${pinOf(b)}${kids.length ? `<small class="wc-count">${kids.length}</small>` : ''}${h.badgeOf(b)}${o.html}${w.html}</header>${list}</article>`
  }

  // ----------------------------------------------------------------------------- routing -----

  /**
   * Input: none
   * Output: object
   * Processing: A small binary min-heap of [priority, value] pairs for A*.
   * Changed by: Claude Code
   * Date: 2026-11-27
   */
  function heap() {
    const a = []
    return {
      get size() { return a.length },
      push(p, v) { a.push([p, v]); let i = a.length - 1; while (i) { const j = (i - 1) >> 1; if (a[j][0] <= a[i][0]) break; [a[i], a[j]] = [a[j], a[i]]; i = j } },
      pop() {
        const top = a[0], last = a.pop()
        if (a.length) { a[0] = last; let i = 0; for (;;) { const l = 2 * i + 1, r = l + 1; let m = i; if (l < a.length && a[l][0] < a[m][0]) m = l; if (r < a.length && a[r][0] < a[m][0]) m = r; if (m === i) break; [a[i], a[m]] = [a[m], a[i]]; i = m } }
        return top[1]
      },
    }
  }

  /**
   * Input: obstacles (object[]), frame (object)
   * Output: number
   * Processing: Half the narrowest gap between boxes that face each other: how far from a box arrows run.
   * Changed by: Claude Code
   * Date: 2026-11-27
   */
  function marginOf(obstacles, frame) {
    let best = frame.w * 0.03
    for (let i = 0; i < obstacles.length; i++) for (let j = i + 1; j < obstacles.length; j++) {
      const A = obstacles[i], B = obstacles[j]
      const ox = Math.min(A.x + A.w, B.x + B.w) - Math.max(A.x, B.x), oy = Math.min(A.y + A.h, B.y + B.h) - Math.max(A.y, B.y)
      if (oy > 0 && ox < 0) best = Math.min(best, -ox)
      if (ox > 0 && oy < 0) best = Math.min(best, -oy)
    }
    return Math.max(frame.w * 0.004, best / 2)
  }

  /**
   * Input: edges (object[]: {s, t, cls, tag, label, count}), rectOf (function), frame (object), extra (object[]: more boxes to avoid)
   * Output: string
   * Processing: SVG for every arrow, routed through the gaps: A* over a grid of lines beside the boxes (bends cost extra, a gap already used costs a little), then two-way pairs made one line with a head at each end (arrows.js pairUp), arrows sharing a corridor spread into lanes ~10px apart on screen (assignLanes), rounded corners, and each label in a pill centred on its own arrow where it covers no other label and, if it can, no other line (placeLabels; the rest show on hover).
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function arrows(edges, rectOf, frame, extra = []) {
    if (!edges.length) return ''
    const A = window.PlovaneArrows
    // On the sectioned top level, import arrows wait until you point at a card (they would crowd the overview).
    const quiet = e => extra.length > 0 && /\bimport\b/.test(e.cls)
    // A->B and B->A become one line with a head at each end and one label ("14 imports · 8 back"); the shown kind leads.
    edges = A.pairUp(edges, (a, b) => quiet(a) - quiet(b) || (b.count || 1) - (a.count || 1))
    const ids = [...new Set(edges.flatMap(e => [e.s, e.t]))]
    const boxes = new Map(ids.map(id => [id, rectOf(id)]))
    const obstacles = [...new Map([...boxes, ...(window.PlovaneWhiteboard ? [...window.PlovaneWhiteboard.items].filter(([, it]) => it.level === 1).map(([id, it]) => [id, it.rect]) : [])]).values(), ...extra]
    const m = marginOf(obstacles, frame), block = m * 0.9
    // Lines closer than half a unit are one line: two of them a hair apart made arrows jog 0.1 between them, and the
    // rounded corners drew each jog as a small kink.
    const uniq = list => list.map(v => Math.round(v * 10) / 10).sort((a, b) => a - b).filter((v, i, a) => !i || v - a[i - 1] >= 0.5)
    // The middle of each gap between two cards that face each other is a line too: an arrow passing between them runs
    // down the middle instead of grazing one of them. A section header counts: the lane between it and a row of cards
    // under it gets its middle line as well.
    const mids = [[], []]
    const cardList = [...boxes.values(), ...(window.PlovaneWhiteboard ? [...window.PlovaneWhiteboard.items].filter(([, it]) => it.level === 1).map(([, it]) => it.rect) : []), ...extra]
    for (const a of cardList) for (const b of cardList) {
      if (a === b) continue
      const ox = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), oy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
      if (oy > 0 && b.x > a.x + a.w + 2 * m) mids[0].push((a.x + a.w + b.x) / 2)
      if (ox > 0 && b.y > a.y + a.h + 2 * m) mids[1].push((a.y + a.h + b.y) / 2)
    }
    // Each box's side has three doors (PORTS: its middle and a quarter either side of it), each on a line of the grid.
    const portsOf = (r, f) => PORTS.map(p => r[f ? 'y' : 'x'] + r[f ? 'h' : 'w'] * p)
    const xs = uniq([...obstacles.flatMap(r => [r.x - m, r.x + r.w + m]), ...[...boxes.values()].flatMap(r => portsOf(r, 0)), ...mids[0], m, frame.w - m])
    const ys = uniq([...obstacles.flatMap(r => [r.y - m, r.y + r.h + m]), ...[...boxes.values()].flatMap(r => portsOf(r, 1)), ...mids[1], m, frame.h - m])
    const X = xs.length, Y = ys.length, at = (i, j) => i * Y + j
    const inside = (x, y) => obstacles.some(r => x > r.x - block && x < r.x + r.w + block && y > r.y - block && y < r.y + r.h + block)
    const free = new Uint8Array(X * Y)
    for (let i = 0; i < X; i++) for (let j = 0; j < Y; j++) free[at(i, j)] = inside(xs[i], ys[j]) ? 0 : 1
    // Edge from (i,j) to (i+1,j) / (i,j+1) is open when its middle is clear too (lines are dense, so that is enough).
    const hOpen = new Uint8Array(X * Y), vOpen = new Uint8Array(X * Y)
    for (let i = 0; i < X; i++) for (let j = 0; j < Y; j++) {
      if (i + 1 < X && free[at(i, j)] && free[at(i + 1, j)] && !inside((xs[i] + xs[i + 1]) / 2, ys[j])) hOpen[at(i, j)] = 1
      if (j + 1 < Y && free[at(i, j)] && free[at(i, j + 1)] && !inside(xs[i], (ys[j] + ys[j + 1]) / 2)) vOpen[at(i, j)] = 1
    }
    // The line at v (the nearest, when lines were merged), or -1.
    const near = (list, v) => { let lo = 0, hi = list.length - 1; while (lo < hi) { const mid = (lo + hi) >> 1; if (list[mid] < v) lo = mid + 1; else hi = mid } const k = lo > 0 && v - list[lo - 1] < list[lo] - v ? lo - 1 : lo; return list.length && Math.abs(list[k] - v) < 0.6 ? k : -1 }
    const ix = v => near(xs, v), iy = v => near(ys, v)
    // The doors of a box: on each side its middle and a quarter either side (PORTS), each with the free point just
    // outside it; a door off the middle costs a little (cost), so an arrow uses one only to stay off another arrow's.
    const doors = (r, id) => PORTS.flatMap((p, k) => {
      const x = r.x + r.w * p, y = r.y + r.h * p, cost = k === 1 ? 0 : m * 0.75
      return [
        { side: 0, port: [r.x + r.w, y], node: [ix(r.x + r.w + m), iy(y)], dir: 0 },
        { side: 1, port: [x, r.y + r.h], node: [ix(x), iy(r.y + r.h + m)], dir: 1 },
        { side: 2, port: [r.x, y], node: [ix(r.x - m), iy(y)], dir: 2 },
        { side: 3, port: [x, r.y], node: [ix(x), iy(r.y - m)], dir: 3 },
      ].filter(d => d.node[0] >= 0 && d.node[1] >= 0 && free[at(d.node[0], d.node[1])])
        // The port sits on its grid line exactly, so the run into it is straight.
        .map(d => ({ ...d, port: d.side % 2 ? [xs[d.node[0]], d.port[1]] : [d.port[0], ys[d.node[1]]], cost, key: `${id}:${d.side}:${k}`, sideKey: `${id}:${d.side}` }))
    })
    // What earlier arrows took: grid runs (sharing one costs its length again, so arrows take their own corridor when
    // there is one and only share, spread into lanes, when there is none), grid points by direction (crossing another
    // arrow costs a little), and doors (two arrowheads at one door cost a lot, one more on a side a little).
    const used = new Map(), crossed = new Map(), doorUse = new Map(), STEP = [[1, 0], [0, 1], [-1, 0], [0, -1]], bend = m * 4
    const doorCost = d => d.cost + (doorUse.get(d.key) || 0) * m * 8 + (doorUse.get(d.sideKey) || 0) * m
    // A run of grid that passes within HUG_PX (on screen, at the fitted zoom) of a card costs extra for every arrow that
    // does not start or end at that card, so arrows take a line further out when there is one instead of grazing a
    // card they only pass.
    const hug = HUG_PX / fitScaleOf(frame), cardRects = [...new Map([...boxes, ...(window.PlovaneWhiteboard ? [...window.PlovaneWhiteboard.items].filter(([, it]) => it.level === 1).map(([id, it]) => [id, it.rect]) : [])])]
    const hugMemo = new Map()
    const hugging = (i, j, ni, nj) => {
      const key = at(i, j) * 2 + (ni !== i ? 0 : 1)
      if (hugMemo.has(key)) return hugMemo.get(key)
      const x0 = Math.min(xs[i], xs[ni]), x1 = Math.max(xs[i], xs[ni]), y0 = Math.min(ys[j], ys[nj]), y1 = Math.max(ys[j], ys[nj])
      const ids = cardRects.filter(([, r]) => x1 > r.x - hug && x0 < r.x + r.w + hug && y1 > r.y - hug && y0 < r.y + r.h + hug).map(([id]) => id)
      hugMemo.set(key, ids)
      return ids
    }
    const segKey = (a, b) => a < b ? `${a}-${b}` : `${b}-${a}`
    // Outside every section's frame (the gap between sections): a run there costs its length again, so an arrow stays in
    // its section when it can instead of running along under the frame's edge.
    const frames = extra.map(r => r.frame).filter(Boolean)
    const outside = (x, y) => frames.length > 0 && !frames.some(f => x >= f.x && x <= f.x + f.w && y >= f.y && y <= f.y + f.h)
    // Whether the run (i,j)-(ni,nj) lies beside one an earlier arrow took, on the next grid line over and closer than
    // two lanes: two arrows running side by side read as one, so a run there costs half its length again.
    const lane = LANE_PX / fitScaleOf(frame)
    const besides = (i, j, ni, nj, across) => [-1, 1].some(s => {
      if (across) { const k = j + s; return k >= 0 && k < Y && Math.abs(ys[k] - ys[j]) < lane * 2 && used.has(segKey(at(i, k), at(ni, k))) }
      const k = i + s; return k >= 0 && k < X && Math.abs(xs[k] - xs[i]) < lane * 2 && used.has(segKey(at(k, j), at(k, nj)))
    })
    const routed = []
    // Shown arrows first and shortest first, so long arrows go around what is already drawn.
    const order = edges.map((e, k) => ({ e, k, A: boxes.get(e.s), B: boxes.get(e.t) }))
      .sort((p, q) => quiet(p.e) - quiet(q.e) || Math.hypot(p.A.x - p.B.x, p.A.y - p.B.y) - Math.hypot(q.A.x - q.B.x, q.A.y - q.B.y))
    for (const { e, A, B } of order) {
      const starts = doors(A, e.s), ends = doors(B, e.t)
      if (!starts.length || !ends.length) continue
      // Reaching a door's grid point is not the end: going in through the door (a turn when the route arrives along the
      // side, plus what the door costs) is one more step, so the cheapest way in wins, not the first door reached.
      const goal = new Map()
      ends.forEach((d, n) => { const key = at(...d.node); if (!goal.has(key)) goal.set(key, []); goal.get(key).push(n) })
      const best = new Map(), from = new Map(), open = heap()
      const tx = B.x + B.w / 2, ty = B.y + B.h / 2
      // Distance to the nearest door's point: never more than what is left, so A* still finds the cheapest route.
      const h = (i, j) => Math.min(...ends.map(d => Math.abs(xs[i] - xs[d.node[0]]) + Math.abs(ys[j] - ys[d.node[1]])))
      for (const d of starts) { const k = at(...d.node) * 4 + d.dir, g = m + doorCost(d); if (g < (best.get(k) ?? Infinity)) { best.set(k, g); from.set(k, { door: d }); open.push(g + h(...d.node), k) } }
      let found = null, guard = 0
      const DONE = 1 << 30
      while (open.size && guard++ < 60000) {
        const k = open.pop()
        if (k >= DONE) { const f = from.get(k); found = { k: f.k, door: ends[k - DONE] }; break }
        const node = k >> 2, dir = k & 3, g = best.get(k), i = Math.floor(node / Y), j = node % Y
        for (const n of goal.get(node) || []) {
          const d = ends[n], g2 = g + (dir !== (d.dir + 2) % 4 ? bend : 0) + doorCost(d), nk = DONE + n
          if (g2 < (best.get(nk) ?? Infinity)) { best.set(nk, g2); from.set(nk, { k }); open.push(g2, nk) }
        }
        for (let nd = 0; nd < 4; nd++) {
          if (nd === (dir + 2) % 4) continue
          const [di, dj] = STEP[nd], ni = i + di, nj = j + dj
          if (ni < 0 || nj < 0 || ni >= X || nj >= Y) continue
          const ok = di ? hOpen[at(Math.min(i, ni), j)] : vOpen[at(i, Math.min(j, nj))]
          if (!ok) continue
          const nn = at(ni, nj), len = Math.abs(xs[ni] - xs[i]) + Math.abs(ys[nj] - ys[j])
          const grazes = hugging(Math.min(i, ni), Math.min(j, nj), Math.max(i, ni), Math.max(j, nj)).some(id => id !== e.s && id !== e.t)
          const shared = used.get(segKey(node, nn)) || 0, axis = di ? 1 : 2, across = (crossed.get(nn) || 0) & ~axis
          const close = !shared && besides(i, j, ni, nj, di), out = outside((xs[i] + xs[ni]) / 2, (ys[j] + ys[nj]) / 2)
          const g2 = g + len + (nd !== dir ? bend : 0) + (shared ? shared * (len + m * 1.5) : 0) + (close ? len * 0.5 : 0) + (across ? m * 1.5 : 0) + (grazes ? len * 0.5 + m : 0) + (out ? len : 0)
          const nk = nn * 4 + nd
          if (g2 < (best.get(nk) ?? Infinity)) { best.set(nk, g2); from.set(nk, { k }); open.push(g2 + h(ni, nj), nk) }
        }
      }
      if (!found) continue
      const nodes = []
      let k = found.k, first = null
      while (k != null) { const node = k >> 2; nodes.unshift(node); const f = from.get(k); if (f.door) { first = f.door; break } k = f.k }
      for (let n = 1; n < nodes.length; n++) {
        const a = nodes[n - 1], b = nodes[n], axis = Math.floor(a / Y) !== Math.floor(b / Y) ? 1 : 2
        used.set(segKey(a, b), (used.get(segKey(a, b)) || 0) + 1)
        for (const q of [a, b]) crossed.set(q, (crossed.get(q) || 0) | axis)
      }
      for (const d of [first, found.door]) for (const key of [d.key, d.sideKey]) doorUse.set(key, (doorUse.get(key) || 0) + 1)
      const pts = [first.port, ...nodes.map(n => [xs[Math.floor(n / Y)], ys[n % Y]]), found.door.port]
      routed.push({ e, pts: simplify(pts) })
    }
    repaintLabels()
    // Arrows sharing a corridor go side by side, LANE_PX apart on screen when the level fits the window (closer if
    // the bundle would come nearer a card than a quarter of the margin).
    A.assignLanes(routed, lane, { maxSpread: m * 1.5, tol: Math.min(lane, m) * 0.5 })
    routed.forEach(r => { r.pts = simplify(r.pts.map(([x, y]) => [Math.round(x * 100) / 100, Math.round(y * 100) / 100])) })
    // Labels are sized to read at least LABEL_PX on screen when this level is fitted to the window (lod.js hides
    // them again when zoomed out under 11px).
    const base = frame.w / 118, font = Math.max(base, LABEL_PX / fitScaleOf(frame)), r = m * 0.55, small = base * DETAIL_SIZE
    // Each label goes on its own arrow, busiest arrows first (arrows.js), never over a card's title (titleBands); one
    // with no room even in its short form ("15 · 3") waits for a hover.
    const named = routed.filter(({ e }) => e.label)
    const cardsHere = [...boxes.values(), ...(window.PlovaneWhiteboard ? [...window.PlovaneWhiteboard.items].filter(([, it]) => it.level === 1).map(([, it]) => it.rect) : [])]
    const { spots, taken: labels } = A.placeLabels(named.map(({ e, pts }) => ({ pts, text: e.label, rank: (quiet(e) ? 0 : 1e6) + (e.count || 1) })), obstacles, font, { overCards: true, paths: routed.filter(r => !quiet(r.e)).map(r => r.pts), keepClear: cardsHere.flatMap(c => titleBands(c, font)) })
    const spotOf = new Map(named.map(({ e }, i) => [e, spots[i]]))
    const lines = [], words = []
    routed.forEach(({ e, pts }) => {
      const d = rounded(pts, r), spot = spotOf.get(e)
      const detail = quiet(e) || !spot?.shown ? [] : (e.detail || []).slice(0, 4)
      const more = detail.length ? ` data-arrows="${escText((e.ids || []).join('|'))}"` : ''
      // A quiet arrow's label ("3 imports") hides with its line until you point at one of its cards; so does a crowded one.
      const q = (quiet(e) ? ' wb-quiet' : '') + (spot && !spot.shown ? ' wb-crowded' : '')
      // A small pill behind the words keeps them readable where they sit on a line or a card.
      // Placed at the size it has when the level fits the window; zoomed in, it shrinks about its centre to stay
      // ~LABEL_PX on screen (never under the base size), so it never grows into its neighbours.
      const text = spot ? `<g class="wb-tag" style="--f:${font.toFixed(2)};--b:${(base / font).toFixed(4)}" data-lod-fs="${font}"><rect class="wb-pill${q}" ${e.tag} x="${(spot.x - spot.w / 2).toFixed(1)}" y="${(spot.y - spot.h / 2).toFixed(1)}" width="${spot.w.toFixed(1)}" height="${spot.h.toFixed(1)}" rx="${Math.min(spot.h / 2, font * 0.7).toFixed(1)}"/><text ${e.tag}${more} x="${spot.x.toFixed(1)}" y="${(spot.y + font * 0.36).toFixed(1)}" text-anchor="middle" style="font-size:${font}px" class="wb-label${q}${detail.length ? ' wb-has-detail' : ''}">${spot.text ? `<title>${escText(e.label)}</title>${escText(spot.text)}` : escText(e.label)}</text></g>` : ''
      // Where the arrow happens in the code, in small print near the label where there is room: readable once you zoom in.
      const box = detail.length ? detailSpot(pts, { x: spot.x, y: spot.y + font * 0.36 + (spot.h - font * 1.4) / 2 }, detail, small, font, labels, obstacles) : null
      const fine = box ? detail.map((line, i) => {
        const where = `x="${box.x}" y="${box.y + small * 1.35 * i}" text-anchor="middle" style="font-size:${small}px" data-lod-fs="${small}"`
        return `<text class="wb-halo wb-detail" ${where} aria-hidden="true">${escText(line)}</text><text ${e.tag}${more} ${where} class="wb-label wb-detail">${escText(line)}</text>`
      }).join('') : ''
      lines.push(`<path class="${e.cls} routed${quiet(e) ? ' wb-quiet' : ''}" ${e.tag} d="${d}"${e.both ? ' marker-start="url(#arrowhead-start)"' : ''} marker-end="url(#arrowhead)"/>`)
      words.push(text + fine)
    })
    // Every line first, then every label, so no line runs across a label. A two-way arrow's second head is the same
    // head turned round (auto-start-reverse).
    const startHead = '<defs><marker id="arrowhead-start" markerWidth="7" markerHeight="7" refX="5" refY="3" orient="auto-start-reverse"><path d="M0,0 L0,6 L6,3 z" fill="#8a82c4"/></marker></defs>'
    return lines.join('') + words.join('') + startHead
  }

  /**
   * Input: c ({x,y,w,h}: a card), font (number: the arrow label size, in board units)
   * Output: {x,y,w,h}[]
   * Processing: Where a card's title can be, for arrow labels to keep off (arrows.js placeLabels keepClear). Fully
   *   drawn, the title sits in the top ~4.8 label-heights (one or two lines under the padding); zoomed out to
   *   title-only (lod.css) it is centred in the card with its summary under it. A card shorter than the two bands
   *   together is all title.
   * Changed by: Claude Code
   * Date: 2026-12-22
   */
  function titleBands(c, font) {
    const top = Math.max(c.h * 0.25, font * 4.8)
    if (c.h <= top + font * 3) return [{ x: c.x, y: c.y, w: c.w, h: c.h }]
    return [{ x: c.x, y: c.y, w: c.w, h: top }, { x: c.x, y: c.y + c.h / 2 - font * 2.6, w: c.w, h: font * 4 }]
  }

  /**
   * Input: pts (number[][]), spot (object), detail (string[]), small (number), font (number), taken (object[]), obstacles (object[])
   * Output: object | null
   * Processing: Where an arrow's small print goes: just under its label, else beside one of its straight runs, at the first spot that covers no card and no other text; null when there is no room (the label still opens the full list when clicked).
   * Changed by: Claude Code
   * Date: 2026-11-27
   */
  function detailSpot(pts, spot, detail, small, font, taken, obstacles) {
    const width = Math.max(...detail.map(l => l.length * small * 0.56)), tall = detail.length * small * 1.35
    const box = (x, y) => ({ x: x - width / 2, y: y - small * 0.85, w: width, h: tall })
    const hits = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h
    const clear = (x, y) => { const b = box(x, y); return !obstacles.some(o => hits(b, o)) && !taken.some(t => hits(b, t)) }
    const spots = [[spot.x, spot.y + font * 0.35 + small]]
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i], level = Math.abs(a[1] - b[1]) < 0.5
      for (const f of [0.5, 0.25, 0.75]) {
        const x = a[0] + (b[0] - a[0]) * f, y = a[1] + (b[1] - a[1]) * f
        spots.push(level ? [x, y + small * 1.2] : [x + width / 2 + small, y], level ? [x, y - tall] : [x - width / 2 - small, y])
      }
    }
    for (const [x, y] of spots) if (clear(x, y)) { taken.push(box(x, y)); return { x, y } }
    return null
  }

  /**
   * Input: none
   * Output: void
   * Processing: Chrome can leave SVG text unpainted when it is written into the scaled canvas (labels exist but do not show); touching the text's paint on the next frame makes it draw.
   * Changed by: Claude Code
   * Date: 2026-11-27
   */
  function repaintLabels() {
    requestAnimationFrame(() => requestAnimationFrame(() => {
      document.querySelectorAll('#connections text.wb-label, #connections text.wb-halo').forEach(t => { t.style.fontKerning = 'none'; void t.getBBox(); t.style.fontKerning = '' })
    }))
  }
  // Labels drawn before the web font arrived are redrawn once it has.
  document.fonts?.ready?.then(() => window.PlovaneWhiteboard?.render?.())

  const DETAIL_SIZE = 0.66 // the small print under an arrow's label, as a share of the label's size
  const LABEL_PX = 12.5 // an arrow label's size on screen when its level is fitted to the window
  const PORTS = [0.25, 0.5, 0.75] // where on a box's side an arrow may meet it: the middle, or a quarter either side
  const HUG_PX = 8 // an arrow passing a card it does not start or end at keeps at least this far from it when it can
  const LANE_PX = 10 // the gap between arrows sharing a corridor, on screen when the level is fitted to the window

  /**
   * Input: frame (object: the level's frame in world units)
   * Output: number
   * Processing: About the zoom at which the frame fits the window (as whiteboard.js fit() does), to size labels for it.
   * Changed by: Claude
   * Date: 2026-12-22
   */
  function fitScaleOf(frame) {
    // The free room fit() uses (clear of the bars, tray and chat dock) when whiteboard.js offers it.
    const room = window.PlovaneWhiteboard?.room?.()
    if (room && room.w > 0 && room.h > 0) return Math.max(0.05, Math.min(room.w / frame.w, room.h / frame.h))
    const v = document.getElementById('canvas-viewport'), w = v?.clientWidth || 1200, h = v?.clientHeight || 700
    return Math.max(0.05, Math.min((w - 24) / frame.w, (h - 120) / frame.h))
  }

  const escText = v => String(v ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))

  /**
   * Input: pts (number[][])
   * Output: number[][]
   * Processing: Drop points in the middle of a straight run, and repeated points.
   * Changed by: Claude Code
   * Date: 2026-11-27
   */
  function simplify(pts) {
    const out = []
    for (const p of pts) {
      if (out.length && out[out.length - 1][0] === p[0] && out[out.length - 1][1] === p[1]) continue
      const same = (u, v) => Math.abs(u - v) < 0.05
      if (out.length >= 2) { const a = out[out.length - 2], b = out[out.length - 1]; if ((same(a[0], b[0]) && same(b[0], p[0])) || (same(a[1], b[1]) && same(b[1], p[1]))) out.pop() }
      out.push([p[0], p[1]])
    }
    return out
  }

  /**
   * Input: pts (number[][]), r (number)
   * Output: string
   * Processing: An SVG path through the points with softly rounded corners.
   * Changed by: Claude Code
   * Date: 2026-11-27
   */
  function rounded(pts, r) {
    let d = `M ${pts[0][0].toFixed(1)} ${pts[0][1].toFixed(1)}`
    for (let i = 1; i < pts.length - 1; i++) {
      const [px, py] = pts[i - 1], [x, y] = pts[i], [nx, ny] = pts[i + 1]
      const a = Math.min(r, Math.hypot(x - px, y - py) / 2), b = Math.min(r, Math.hypot(nx - x, ny - y) / 2)
      const sign = v => Math.abs(v) < 0.05 ? 0 : Math.sign(v)
      const ux = sign(x - px), uy = sign(y - py), vx = sign(nx - x), vy = sign(ny - y)
      d += ` L ${(x - ux * a).toFixed(1)} ${(y - uy * a).toFixed(1)} Q ${x.toFixed(1)} ${y.toFixed(1)} ${(x + vx * b).toFixed(1)} ${(y + vy * b).toFixed(1)}`
    }
    const last = pts[pts.length - 1]
    return d + ` L ${last[0].toFixed(1)} ${last[1].toFixed(1)}`
  }

  // --------------------------------------------------------------------------- behaviour -----

  /**
   * Input: id (string | null)
   * Output: void
   * Processing: Pointing at a card brings its own arrows forward and fades the rest, so one card's links can be followed in a busy picture.
   * Changed by: Claude Code
   * Date: 2026-11-27
   */
  function focusArrows(id) {
    const svg = document.getElementById('connections')
    if (!svg) return
    svg.classList.toggle('wb-focus', !!id)
    svg.querySelectorAll('[data-source]').forEach(el => el.classList.toggle('wb-lit', !!id && (el.dataset.source === id || el.dataset.target === id)))
  }

  document.addEventListener('pointerover', e => {
    const card = e.target.closest?.('#blocks .nest-card')
    focusArrows(card ? card.dataset.block : null)
  })
  /**
   * Input: file (string), fn (string | null), line (number | null)
   * Output: object | undefined
   * Processing: The block to fly to for a step: the function's own block, else the smallest part of the file holding its line, else the file.
   * Changed by: Claude Code
   * Date: 2026-11-27
   */
  function stepBlock(file, fn, line) {
    const all = Object.values(window.PlovaneWhiteboard?.blocks() || {})
    const own = fn && all.find(b => b.meta?.file === file && (b.symbol === fn || b.name === fn))
    const span = b => b.meta.lines[1] - b.meta.lines[0]
    const part = line && all.filter(b => b.meta?.file === file && Array.isArray(b.meta.lines) && b.meta.lines[0] <= line && line <= b.meta.lines[1])
      .sort((a, b) => span(a) - span(b))[0]
    return own || part || all.find(b => b.path === file)
  }

  // An arrow's label opens the full list of where it happens in the code; a line of small print opens its file.
  document.addEventListener('click', e => {
    const text = e.target.closest?.('#connections text[data-arrows]')
    const wb = window.PlovaneWhiteboard
    if (!text || !wb) return
    e.stopPropagation()
    const board = wb.board?.board || wb.board || {}, blocks = board.blocks || {}
    const arrows = text.dataset.arrows.split('|').map(id => (board.arrows || {})[id]).filter(Boolean)
    if (text.classList.contains('wb-detail')) {
      const [file, fn] = text.textContent.split(/: (.*)/s)[0].split(' · ')
      const step = arrows.flatMap(a => a.meta?.via || []).find(v => v.file === file && (v.function || undefined) === fn)
      const target = stepBlock(file, fn, step?.line)
      if (target) wb.flyTo(target.id)
      return
    }
    const first = arrows[0]
    if (!first) return
    const rows = arrows.flatMap(a => a.meta?.via || []).map((v, i) => `<li><button class="secondary wb-step" data-wb-file="${escText(v.file)}" data-wb-fn="${escText(v.function || '')}" data-wb-line="${v.line || ''}"><b>${i + 1}. ${escText(v.does || 'here')}</b><small>${escText(v.file)}${v.function ? ` · ${escText(v.function)}()` : ''}${v.line ? ` · line ${v.line}` : ''}</small></button></li>`).join('')
    const name = id => escText(blocks[id]?.name || id)
    wb.openModal(`${blocks[first.source]?.name || first.source} → ${blocks[first.target]?.name || first.target}`,
      `<p>${escText(first.style?.label || first.label || 'This arrow')}: where it happens in the code, in order.</p><ol class="wb-steps">${rows || `<li>${(first.meta?.detail || []).map(escText).join('<br>')}</li>`}</ol><p class="muted">From ${name(first.source)} to ${name(first.target)}. Click a step to open that code.</p>`, 'ARROW IN THE CODE')
  }, true)
  document.addEventListener('click', e => {
    const step = e.target.closest?.('button.wb-step')
    if (!step) return
    const target = stepBlock(step.dataset.wbFile, step.dataset.wbFn, Number(step.dataset.wbLine) || null)
    document.getElementById('modal')?.close()
    if (target) window.PlovaneWhiteboard?.flyTo(target.id)
  })
  document.addEventListener('click', e => {
    const go = e.target.closest?.('[data-section-go]')
    if (!go) return
    e.stopPropagation()
    window.PlovaneWhiteboard?.flyTo(go.dataset.sectionGo)
  }, true)

  window.PlovaneSections = { layout, arrows, tiers, quotas, wrapsName, rowWidths, titleNeed, giveRoom, moveRoom, tailPath, collapseChains, shortName, slashBreaks, wordBreaks, headerSub, keepEnds, cutToFit, fitLists }
})()
