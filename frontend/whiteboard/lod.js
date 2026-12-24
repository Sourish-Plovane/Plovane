/*
Input: The camera's zoom (scale) and the cards, tiles, code previews and arrow labels drawn on the whiteboard
Output: Classes on them that hide text too small to read: a card shows all its text, only its title (as big as fits),
  or becomes a plain tinted block; code previews and small print appear only once readable
Processing: What a piece of text measures on screen is its font size times the zoom. Text under 11px is hidden.
  To stop text flickering when the zoom sits near the line, hidden text comes back only at 12px (hysteresis).
  A card keeps its title (at least 11.5px) unless that cuts it to a stub ("cl..."): then it is a plain block. A section's or frame's title grows up to 1.6x in its band, else hides.
  The cards of one row share one title size (the smallest any of them fits at), so neighbours never swing tiny to huge.
  A one-word title too long for its card breaks between its pieces ("library_" + "access"); still too long, it is drawn
  smaller down to 11px on screen, then cut in its middle between whole words keeping its start and a file's extension
  ("cancelAllScheduled…Async.ts"), never at its end. A name of 14 characters or fewer is never cut: its card shows no
  title until it fits.
  The decisions are pure functions (textVisible, cardLevel, titleFit, titleLegible, headerLevel, breakPieces, piecesFit,
  middleCut) that node
  tests load through module.exports;
  apply() measures each element once (font sizes do not change with zoom) and only flips classes that change.
  After a zoom step (or a redraw of the arrows) the arrow labels are re-checked against the titles and chips as now
  drawn (refit, arrows.js refitLabels): one on a title, chip or "N inside" line moves along its own arrow, else waits
  for a hover.
Changed by: Claude Code
Date: 2026-12-22
*/
(function (root) {
  'use strict';

  const HIDE_BELOW = 11; // px on screen: smaller text is hidden
  const SHOW_AT = 12;    // px on screen: hidden text comes back only from here (no flicker near 11px)

  /**
   * Input: px (number: on-screen font size), wasShown (boolean | undefined: the last decision)
   * Output: boolean
   * Processing: Shown text stays until it drops under HIDE_BELOW; hidden (or new) text shows from SHOW_AT
   *   (new text: from HIDE_BELOW, so a first look is not stricter than the rule).
   */
  function textVisible(px, wasShown) {
    if (wasShown === undefined) return px >= HIDE_BELOW;
    return px >= (wasShown ? HIDE_BELOW : SHOW_AT);
  }

  /**
   * Input: m ({bodyPx, titlePx}: on-screen sizes of the card's smallest text and of its title at the size that fits),
   *   prev ('full' | 'title' | 'block' | undefined), keepTitle (boolean: a card, whose title never goes)
   * Output: 'full' | 'title' | 'block'
   * Processing: full when even its smallest text is readable, title when its title (enlarged to fit) is, else block
   *   (a card with keepTitle stays at title: its title is then drawn at least 11px, see lod.css).
   *   Each step keeps the hysteresis of textVisible, judged against whether the step was shown before.
   */
  function cardLevel(m, prev, keepTitle = false) {
    const was = l => (prev === undefined ? undefined : (l === 'full' ? prev === 'full' : prev !== 'block'));
    if (textVisible(m.bodyPx, was('full'))) return 'full';
    if (keepTitle || textVisible(m.titlePx, was('title'))) return 'title';
    return 'block';
  }

  /**
   * Input: w, h (numbers: the box the title sits in), chars (number: title length), font (number: its normal size),
   *   word (number, optional: length of the title's longest word)
   * Output: number (font size, same units as w and h)
   * Processing: The biggest size at which the title fits on one line (at most a third of the height) or on two
   *   (at most a quarter of the height each), counting at most 16 characters a line, and at which its longest word
   *   still fits the width (titles break between words, never inside one); never smaller than the normal size unless
   *   its longest word needs it ("library_access" shrinks to fit rather than end "library_..."; lod.css still draws
   *   it at least 11.5px on screen).
   */
  function titleFit(w, h, chars, font, word) {
    const n = Math.max(4, Math.min(chars || 0, 16)), n2 = Math.max(4, Math.min(Math.ceil((chars || 0) / 2) + 2, 16));
    const fitsWord = word ? (w * 0.86) / (word * 0.62) : Infinity;
    const one = Math.min(h * 0.34, (w * 0.86) / (n * 0.6), fitsWord), two = Math.min(h * 0.25, (w * 0.86) / (n2 * 0.6), fitsWord);
    return Math.max(Math.min(font || 0, fitsWord), one, two);
  }

  const MIN_TITLE = 11.5; // px on screen: lod.css never draws a card's title smaller (title mode)
  const STUB = 4;         // characters: a title cut to fewer than this reads as noise (unless that is the whole title)

  /**
   * Input: wPx (number: the card's width on screen), titlePx (number: its title's size on screen at the fitted size),
   *   chars (number: the title's length), wasLegible (boolean | undefined: the last decision)
   * Output: boolean
   * Processing: How many bold characters fit on a line of the card at the size the title is drawn (never under
   *   MIN_TITLE): legible when the whole title fits, or STUB characters plus the ellipsis do ("cl..." is noise: the card
   *   is then a plain block instead). A hidden title comes back only once one more character fits (no flicker).
   */
  function titleLegible(wPx, titlePx, chars, wasLegible) {
    const fs = Math.max(titlePx || 0, MIN_TITLE), fits = (wPx * 0.86) / (fs * 0.66);
    const need = Math.min(Math.max(chars || 0, 1), STUB + 1) + (wasLegible === false ? 1 : 0);
    return fits >= need;
  }

  /**
   * Input: name (string)
   * Output: string[] (pieces that join back into name)
   * Processing: Where a one-word name may break onto a second line: after an inner "_" or "-" ("library_" + "access"),
   *   before a file's extension ("credentials" + ".py") and between camelCase words ("Plovane" + "Board"). A name with
   *   spaces breaks only at its spaces (no pieces), and so does a "_" at either end ("__init__" stays whole).
   */
  function breakPieces(name) {
    const text = String(name || '');
    if (!text || /\s/.test(text)) return [text];
    const dot = text.lastIndexOf('.'), cuts = new Set();
    for (let i = 1; i < text.length - 1; i++) {
      const a = text[i - 1], b = text[i];
      if ((a === '_' || a === '-') && /[A-Za-z0-9]/.test(text[i - 2] || '') && /[A-Za-z0-9]/.test(b)) cuts.add(i);
      else if (/[a-z0-9]/.test(a) && /[A-Z]/.test(b)) cuts.add(i);
    }
    if (dot > 2 && dot < text.length - 1 && /\w/.test(text[dot - 1])) cuts.add(dot);
    const out = []; let at = 0;
    for (const c of [...cuts].sort((x, y) => x - y)) { out.push(text.slice(at, c)); at = c; }
    out.push(text.slice(at));
    return out;
  }

  /**
   * Input: widths (number[]: each piece's width), avail (number: a line's width), lines (number: lines allowed)
   * Output: boolean
   * Processing: Whether the pieces fill at most that many lines, each line taking pieces while they fit (a piece wider
   *   than a line never fits: it would be cut).
   */
  function piecesFit(widths, avail, lines) {
    let used = 1, line = 0;
    for (const w of widths) {
      if (w > avail) return false;
      if (line + w > avail) { used++; line = w; } else line += w;
    }
    return used <= lines;
  }

  const NO_CUT = 14; // characters: a name this short is never cut (its card hides the title instead)

  /**
   * Input: name (string)
   * Output: string[] (every way to cut it, best first)
   * Processing: A file keeps its extension; the rest splits into words at camelCase, "_", "-", "." and spaces
   *   ("cancelAllScheduledNotificationsAsync" -> cancel|All|Scheduled|Notifications|Async). A cut keeps whole words
   *   from the start (at least 3 letters) and from the end around one "…" ("cancelAllScheduled…Async.ts"), longest
   *   first, a kept last word ("…Async") counting 5 letters more and a start shorter than the end 4 letters less; only when no word cut is left, the start's
   *   letters ("notificat….py", at least 6, never a first word short by 1-2 letters). Separators ("_", "-", " ", "&", "/") next to the "…" are dropped.
   */
  function cutCandidates(name) {
    const text = String(name || ''), dot = text.lastIndexOf('.');
    const ext = dot > 0 && text.length - dot <= 6 && /\w/.test(text[dot - 1]) ? text.slice(dot) : '';
    const stem = ext ? text.slice(0, dot) : text, trimEnd = t => t.replace(/[_\-\s.&/+,:]+$/, ''), trimStart = t => t.replace(/^[_\-\s.&/+,:]+/, '');
    const words = stem.split(/(?<=[_\-\s.])(?=[^_\-\s.])|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])/).filter(Boolean);
    const out = [];
    for (let i = 1; i < words.length; i++) {
      const head = trimEnd(words.slice(0, i).join(''));
      if (head.length < 3) continue;
      for (let j = 0; i + j < words.length; j++) {
        const tail = j ? trimStart(words.slice(words.length - j).join('')) : '';
        out.push({ t: `${head}…${tail}${ext}`, score: head.length + tail.length + (tail ? 5 : 0) - (head.length < tail.length ? 4 : 0), head: head.length });
      }
    }
    out.sort((a, b) => b.score - a.score || b.head - a.head);
    const cuts = out.map(c => c.t);
    // A first word short by a letter or two ("dismis…", "Handle…") reads as a typo: never.
    const first = trimEnd(words[0] || '');
    for (let h = stem.length - 1; h >= 6; h--) {
      const head = trimEnd(stem.slice(0, h));
      if (head.length >= 6 && !(head.length < first.length && first.length - head.length < 3)) cuts.push(`${head}…${ext}`);
    }
    return [...new Set(cuts)].filter(t => t.length < text.length);
  }

  /**
   * Input: name (string), fits (function(string): boolean, whether a text fits one line)
   * Output: string | null
   * Processing: The name itself when it fits; else the best cut that fits (cutCandidates: whole words from its start
   *   and end around "…", a file keeping its extension); null when the name is NO_CUT characters or shorter, or no
   *   cut fits (the card then shows no title rather than a stub).
   */
  function middleCut(name, fits) {
    const text = String(name || '');
    if (fits(text)) return text;
    if (text.length <= NO_CUT) return null;
    for (const t of cutCandidates(text)) if (fits(t)) return t;
    return null;
  }

  /**
   * Input: cut (string: a middleCut answer)
   * Output: string[] (pieces that join back into it)
   * Processing: Where a cut may break onto a second line: breakPieces on each side of the "…", and right after it
   *   ("cancelAllScheduled…" + "Async.ts"), so a cut uses the card's two lines like a whole name does.
   */
  function cutPieces(cut) {
    const t = String(cut || ''), i = t.indexOf('…');
    if (i < 0) return breakPieces(t);
    return [...breakPieces(t.slice(0, i + 1)), ...breakPieces(t.slice(i + 1))].filter(Boolean);
  }

  /**
   * Input: name (string), cut (string: middleCut's answer by the canvas), drawnFits (function(string): boolean, whether
   *   a text fits as the page draws it)
   * Output: string | null
   * Processing: The best cut no longer than cut that fits as drawn; null when none does.
   */
  function shorterCut(name, cut, drawnFits) {
    return middleCut(name, t => t.length <= cut.length && drawnFits(t));
  }

  /**
   * Input: items ({el, key, fit}[]: cards with their row (same top and height; null for none) and own title size)
   * Output: Array<[el, number | null]> (each card with the size its row shares: the smallest fit in it; null for a card
   *   alone in its row or with no row, which keeps its own)
   * Processing: Group by key, take each group's smallest fit.
   */
  function rowFits(items) {
    const groups = new Map();
    for (const it of items) { if (it.key == null) continue; if (!groups.has(it.key)) groups.set(it.key, []); groups.get(it.key).push(it); }
    const out = [];
    for (const it of items) {
      const g = it.key == null ? null : groups.get(it.key);
      out.push([it.el, g && g.length > 1 ? Math.min(...g.map(x => x.fit)) : null]);
    }
    return out;
  }

  const GROW = 1.6; // a section or frame title may grow to 1.6x inside its header band before it is hidden

  /**
   * Input: px (number: on-screen size of a section's or frame's title), prev ('full' | 'grow' | 'hide' | undefined)
   * Output: 'full' | 'grow' | 'hide'
   * Processing: full when the title is readable as drawn; grow when drawing it up to GROW times bigger (lod.css:
   *   at least 11.5px on screen) makes it readable; else hide. Both steps keep the hysteresis of textVisible.
   */
  function headerLevel(px, prev) {
    if (textVisible(px, prev === undefined ? undefined : prev === 'full')) return 'full';
    if (textVisible(px * GROW, prev === undefined ? undefined : prev !== 'hide')) return 'grow';
    return 'hide';
  }

  // ------------------------------------------------------------------ DOM (browser only) -----
  const seen = new WeakMap(); // element -> {kind, fs | body,title, level}
  const LEVELS = ['lod-full', 'lod-title', 'lod-block'];

  /**
   * Input: el (Element), name (Element | null)
   * Output: object
   * Processing: One look at a card or tile: the smallest font of any text in it outside its title, its title's size,
   *   and the title size that fits (stored on the element as --lod-fs, used in title mode).
   */
  function measureCard(el, name) {
    const fsOf = e => parseFloat(getComputedStyle(e).fontSize) || 0;
    const title = name ? fsOf(name) : fsOf(el);
    let body = Infinity;
    for (const e of el.querySelectorAll('*')) {
      if (name && (e === name || name.contains(e))) continue;
      if (![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
      body = Math.min(body, fsOf(e));
    }
    if (body === Infinity) body = title;
    const head = el.querySelector(':scope > header[style*="height"]');
    const w = el.offsetWidth, h = head ? head.offsetHeight : el.offsetHeight;
    // The title as drawn from afar: a folder prefix (<i>, hidden in title mode) does not count.
    const own = name ? [...name.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim() : '';
    const text = own || (name?.textContent || '').trim(), word = Math.max(0, ...text.split(/\s+/).map(t => t.length));
    const fit = titleFit(w, h, text.length, title, word);
    el.style.setProperty('--lod-fs', `${fit}px`);
    const row = el.classList.contains('nest-card') && !el.classList.contains('whole-card') && el.style.top ? `${parseFloat(el.style.top).toFixed(1)}|${parseFloat(el.style.height || el.offsetHeight).toFixed(1)}` : null;
    return { kind: 'card', body: Math.min(body, title), fit, w, row, chars: text.length, name: name && el.classList.contains('nest-card') ? splitName(name) : null };
  }

  /**
   * Input: name (Element: a card's .nest-name)
   * Output: object | null ({span, full, pieces}: the name's own text, wrapped so it can be shortened and put back)
   * Processing: The name's text after any folder prefix (<i>) goes into one span with a line-break chance between its
   *   pieces (breakPieces), so a long one-word name takes two lines instead of being cut.
   */
  function splitName(name) {
    const nodes = [...name.childNodes].filter(n => n.nodeType === 3 && n.textContent.trim());
    if (nodes.length !== 1) return null;
    const full = nodes[0].textContent, pieces = breakPieces(full.trim()), span = document.createElement('span');
    span.className = 'nest-name-text';
    pieces.forEach((p, i) => { if (i) span.appendChild(document.createElement('wbr')); span.appendChild(document.createTextNode(p)); });
    name.replaceChild(span, nodes[0]);
    return { span, full: full.trim(), pieces, short: null };
  }

  let ruler = null;
  /**
   * Input: el (Element), text (string)
   * Output: number (the text's width in em in el's font, or 0 while the web font is still loading)
   * Processing: Measured on a canvas at 100px in the element's weight and family.
   */
  function emWidth(el, text) {
    const st = getComputedStyle(el), font = `${st.fontStyle} ${st.fontWeight} 100px ${st.fontFamily}`;
    if (document.fonts && document.fonts.status !== 'loaded' && !document.fonts.check(font, text)) return 0;
    ruler ||= document.createElement('canvas').getContext('2d');
    ruler.font = font;
    return ruler.measureText(text).width / 100;
  }

  /**
   * Input: n (object: a card's name as measured by shortenName), f (number: font size, board units), name (Element)
   * Output: boolean
   * Processing: Whether the title can be drawn at that size in the room it had when last shown: whole (on its lines,
   *   broken between its pieces) or cut (middleCut).
   */
  function nameFitsAt(n, f, name) {
    if (!n.em || !(n.avail > 0)) return true;
    const lines = Math.max(1, Math.min(2, Math.floor(n.headH / (f * 1.22))));
    if (piecesFit(n.em.map(v => v * f), n.avail, lines)) return true;
    return middleCut(n.full, t => piecesFit(cutPieces(t).map(p => emWidth(name, p) * n.k * f), n.avail, lines)) !== null;
  }

  /**
   * Input: el (Element: a card in title mode), s (object: its measure), scale (number)
   * Output: void
   * Processing: A title too long for its card at the size it is drawn (two lines, broken between its pieces) is first
   *   drawn smaller, down to HIDE_BELOW (11px) on screen; still too long, it is cut in its middle to one line at 11px
   *   between whole words ("cancelAllScheduled…Async.ts"), with the whole name as its tooltip. An icon and a count beside
   *   the name go before the name does (lod-bare). A name of NO_CUT letters
   *   or fewer (or one no cut fits) is never cut: the card shows no title (lod-block) until it fits at SHOW_AT (apply).
   *   Once it fits again, the whole name comes back at its own size.
   */
  function shortenName(el, s, scale) {
    const n = s.name, name = n && n.span.parentElement;
    if (!name) return;
    // Nothing changed since the last look (in full mode the name keeps its size and room at every zoom).
    if (s.level === 'full' ? n.level === 'full' : (n.at === scale && n.level === s.level && n.em)) return;
    n.at = scale; n.level = s.level;
    const put = t => { // the text with a line-break chance between its pieces (cutPieces for a cut)
      n.span.textContent = '';
      (t ? cutPieces(t) : n.pieces).forEach((p, i) => { if (i) n.span.appendChild(document.createElement('wbr')); n.span.appendChild(document.createTextNode(p)); });
    };
    const over = () => name.scrollWidth > name.clientWidth || name.scrollHeight > name.clientHeight + 1;
    let want = null, size = null;
    if (s.level === 'full') {
      // Full mode draws the name at its own size, cut by the page at its end ("cancelAllSchedul…"): cut it in its
      // middle instead, as drawn.
      if (n.size) { name.style.removeProperty('font-size'); n.size = null; }
      if (n.short) { put(n.short = null); name.removeAttribute('title'); } // reads only when nothing was cut: no relayout per card
      if (over()) { want = middleCut(n.full, t => { put(t); return !over(); }); put(null); }
    } else if (s.level === 'title') {
      if (n.size) { name.style.removeProperty('font-size'); n.size = null; } // read the size lod.css draws it at
      el.classList.remove('lod-bare');
      const head = name.parentElement, hs = getComputedStyle(head);
      let fs = parseFloat(getComputedStyle(name).fontSize) || 0;
      // What the header's other shown children (a whole card's icon and count) take is not the name's to use.
      const gap = parseFloat(hs.columnGap) || 0, side = [...head.children].filter(c => c !== name && c.offsetWidth > 0 && getComputedStyle(c).position !== 'absolute');
      const others = hs.flexDirection.startsWith('column') ? 0 : side.reduce((a, c) => { const cs = getComputedStyle(c); return a + c.offsetWidth + (parseFloat(cs.marginLeft) || 0) + (parseFloat(cs.marginRight) || 0) + gap; }, 0);
      let avail = (head.clientWidth - parseFloat(hs.paddingLeft) - parseFloat(hs.paddingRight) - others) * 0.94;
      if (!n.em && fs > 0) {
        // Canvas widths run a few per cent narrower than the page draws bold text: calibrated once on the whole name
        // as drawn on one line.
        // The pieces lines break between: a name with spaces breaks at them (word by word), else between its pieces.
        n.words = /\s/.test(n.full) ? n.full.split(/(?<=\s)/) : n.pieces;
        const em = n.words.map(p => emWidth(name, p.trimEnd())), whole = emWidth(name, n.full);
        if (em.every(v => v > 0) && whole > 0) {
          n.span.classList.add('nn-short'); const drawn = n.span.offsetWidth; n.span.classList.remove('nn-short');
          const k = drawn > 0 ? Math.max(1, drawn / (whole * fs)) : 1.1;
          n.em = em.map(v => v * k); n.k = k;
        }
      }
      const headH = head.clientHeight || el.clientHeight, linesAt = f => Math.max(1, Math.min(2, Math.floor(headH / (f * 1.22))));
      const ok = f => piecesFit(n.em.map(v => v * f), avail, linesAt(f));
      if (n.em && !n.sized && avail > 0 && s.shared == null) {
        // The fitted size counts letters, not their width: a title that does not fit at it gets the biggest size that
        // does (lod.css still draws it at least 11.5px on screen; under that, the steps below take over).
        n.sized = true;
        if (!ok(s.fit)) {
          let lo = 0, hi = s.fit;
          for (let i = 0; i < 14; i++) { const mid = (lo + hi) / 2; if (ok(mid)) lo = mid; else hi = mid; }
          if (lo > 0) { s.fit = lo; s.rowFit = undefined; el.style.setProperty('--lod-fs', `${lo}px`); }
          fs = parseFloat(getComputedStyle(name).fontSize) || fs;
        }
      }
      if (n.em && fs > 0 && avail > 0) {
        // The name goes before what is beside it (a whole card's icon and count): they make room when it would not fit.
        if (others && !ok(HIDE_BELOW / scale)) { el.classList.add('lod-bare'); avail += others * 0.94; }
        n.avail = avail; n.headH = headH;
        if (!ok(fs)) {
          // Smaller first (never under HIDE_BELOW on screen), then a cut at that size, else no title at all.
          const floor = HIDE_BELOW / scale;
          if (ok(floor)) {
            let lo = floor, hi = fs;
            for (let i = 0; i < 12; i++) { const mid = (lo + hi) / 2; if (ok(mid)) lo = mid; else hi = mid; }
            size = lo;
          } else {
            size = floor;
            const lines = linesAt(floor);
            want = middleCut(n.full, t => piecesFit(cutPieces(t).map(p => emWidth(name, p) * n.k * floor), avail, lines));
            if (want === null) { n.hidden = true; size = null; el.classList.remove(...LEVELS); el.classList.add('lod-block'); s.level = n.level = 'block'; }
          }
        }
      }
    }
    if (size) {
      // Inline and important, so it wins over lod.css's 11.5px floor; the floor still follows the zoom (--z).
      name.style.setProperty('font-size', `max(${size.toFixed(3)}px, calc(${HIDE_BELOW}px / var(--z, 1)))`, 'important');
      n.size = size;
    } else if (n.size) { name.style.removeProperty('font-size'); n.size = null; }
    if (want === n.short) return;
    n.short = want;
    n.span.classList.remove('nn-short');
    if (want) {
      // The canvas can measure a cut a pixel narrower than the page draws it (the "…" may come from a fallback font):
      // then the name's own end ellipsis cut it a second time ("RNCSafe…e…"). Cut further until it fits as drawn.
      put(want);
      if (over()) {
        const drawn = shorterCut(n.full, want, t => { put(t); return !over(); });
        if (drawn === null && s.level === 'title') { n.hidden = true; el.classList.remove(...LEVELS); el.classList.add('lod-block'); s.level = n.level = 'block'; }
        put(drawn || want); // n.short keeps the canvas cut, so the next look with nothing changed stops early
      }
      name.title = n.full;
    }
    else { put(null); name.removeAttribute('title'); }
  }


  /**
   * Input: scale (number: the camera's zoom), fresh (boolean, optional: decide as on a first look, not from what showed
   *   before: the view was fitted, and should not depend on how it was reached)
   * Output: void
   * Processing: Sets lod-full / lod-title / lod-block on each card and tile (cards always keep their title; a tile
   *   too small for its title hides all its card's tiles, and its card says "N inside" instead; a card's tiles share
   *   one title size), and lod-hide on code previews, small
   *   print and arrow labels too small to read; only classes that change are touched.
   */
  function apply(scale, fresh = false) {
    const before = v => (fresh ? undefined : v);
    if (typeof document === 'undefined' || !(scale > 0)) return;
    const host = document.getElementById('blocks');
    if (host) {
      const hidden = new Map(), tiles = new Map(); // card id -> its preview tiles too small to show / all its tiles
      const els = [...host.querySelectorAll(':scope > .nest-card, :scope > .nest-tile')];
      for (const el of els) {
        let s = seen.get(el);
        if (!s) { s = measureCard(el, el.querySelector('.nest-name') || el.querySelector(':scope > b')); seen.set(el, s); }
        if (el.dataset.tile) { const parent = root.PlovaneWhiteboard?.items?.get(el.dataset.tile)?.parent; if (parent != null) { s.parent = parent; if (!tiles.has(parent)) tiles.set(parent, []); tiles.get(parent).push([el, s]); } }
      }
      // The tiles of one card share one title size (the smallest that fits all), so they never swing tiny to huge.
      for (const list of tiles.values()) {
        const fit = Math.min(...list.map(([, s]) => s.fit));
        for (const [el, s] of list) if (s.shared !== fit) { s.shared = fit; el.style.setProperty('--lod-fs', `${fit}px`); }
      }
      for (const el of els) {
        const s = seen.get(el), fit = s.shared ?? s.fit;
        const isCard = el.classList.contains('nest-card');
        if (isCard) {
          s.legible = titleLegible(s.w * scale, fit * scale, s.chars, before(s.legible));
          // That counts letters; a short name in narrow ones ("mail") may still fit whole as measured.
          if (!s.legible && s.name && !(s.name.whole > 0)) s.name.whole = emWidth(s.name.span.parentElement, s.name.full);
          if (!s.legible && s.name?.whole > 0) s.legible = s.name.whole * 1.1 * MIN_TITLE <= s.w * scale * 0.86;
        }
        let level = cardLevel({ bodyPx: s.body * scale, titlePx: fit * scale }, before(s.level), isCard && s.legible);
        // A title shortenName could neither shrink to 11px nor cut keeps its card a plain block until it fits at 12px.
        if (level === 'title' && s.name && s.name.hidden) {
          if (nameFitsAt(s.name, SHOW_AT / scale, s.name.span.parentElement)) { s.name.hidden = false; s.name.at = null; } else level = 'block';
        }
        if (level !== s.level) {
          const more = s.level !== undefined && LEVELS.indexOf(`lod-${level}`) < LEVELS.indexOf(`lod-${s.level}`);
          el.classList.remove(...LEVELS); el.classList.add(`lod-${level}`); s.level = level;
          if (more) for (const c of el.children) fadeIn(c); // text that comes back blends in
        }
        if (s.parent != null && level === 'block') hidden.set(s.parent, (hidden.get(s.parent) || 0) + 1);
      }
      // Titles too long for their card at the smallest size are cut in the middle (after every class above is set,
      // so the sizes read here are the ones drawn).
      for (const el of els) { const s = seen.get(el); if (s.name && (s.level !== 'block' || s.name.short || s.name.size)) shortenName(el, s, scale); }
      // The cards of one row (same top and height) share one title size, the smallest any of them fits at (rowFits), so
      // a short name is never drawn huge beside a long one drawn small; a title cut before is looked at again.
      const rows = rowFits(els.filter(el => !el.dataset.tile).map(el => { const s = seen.get(el); return { el, s, key: s.row, fit: s.fit }; }));
      for (const [el, fit] of rows) {
        const s = seen.get(el);
        if (s.rowFit === fit) continue;
        s.rowFit = fit; el.style.setProperty('--lod-fs', `${fit ?? s.fit}px`);
        if (s.name && (s.name.short || s.name.size)) { s.name.at = null; shortenName(el, s, scale); }
      }
      // A card with any tile too small shows none of them, just how many it holds (no tiles left over its count).
      for (const card of host.querySelectorAll(':scope > .nest-card')) {
        const id = card.dataset.block, n = hidden.get(id) ? (tiles.get(id) || []).length : 0;
        if (String(n) !== (card.dataset.lodCount || '0')) {
          const was = card.dataset.lodCount;
          card.dataset.lodCount = String(n); card.classList.toggle('lod-collapsed', n > 0);
          for (const [el] of tiles.get(id) || []) { el.classList.toggle('lod-gone', n > 0); if (was !== undefined && n === 0) fadeIn(el); }
          if (was !== undefined && n > 0) fadeIn(card, '::after');
        }
      }
      for (const el of host.querySelectorAll(':scope > .nest-code, :scope > .nest-empty, .wb-section > header small, .nest-frame > header small')) toggleText(el, null, scale, fresh);
      for (const el of host.querySelectorAll('.wb-section > header > b, .nest-frame > header > b')) {
        let s = seen.get(el);
        if (!s) { s = { fs: parseFloat(getComputedStyle(el).fontSize) || 0 }; seen.set(el, s); }
        const level = headerLevel(s.fs * scale, before(s.head));
        if (level !== s.head) { el.classList.toggle('lod-grow', level === 'grow'); el.classList.toggle('lod-hide', level === 'hide'); s.head = level; }
      }
    }
    const svg = document.getElementById('connections');
    if (svg) for (const el of svg.querySelectorAll('[data-lod-fs]')) toggleText(el, parseFloat(el.dataset.lodFs), scale, fresh);
    if (svg) queueRefit(svg, scale);
  }

  /**
   * Input: z (number: zoom), f (number: the label's font, board units), b (number: its base size over f)
   * Output: number
   * Processing: How much an arrow label is drawn shrunk about its centre at this zoom (sections.css .wb-tag): it keeps
   *   ~12.5px on screen zoomed in, never under its base size, never over the size it was placed at.
   */
  function labelScale(z, f, b) {
    return Math.min(1, Math.max(b || 0, 12.5 / ((z || 1) * (f || 1))));
  }

  /**
   * Input: pts (number[][]: points along a label's line), x, y (number: where it was placed)
   * Output: number[][] (the points nearest that spot first)
   */
  function nearestFirst(pts, x, y) {
    return pts.slice().sort((p, q) => Math.hypot(p[0] - x, p[1] - y) - Math.hypot(q[0] - x, q[1] - y));
  }

  /**
   * Input: pts (number[][]: points along a line, start to end), reach (number), step (number)
   * Output: number[][]
   * Processing: The line carried on past each end into the card it starts from and the one it ends at, every step up
   *   to reach: where a label on an arrow in a gap too narrow for it can go (as arrows.js placeLabels does).
   */
  function carryOn(pts, reach, step) {
    const out = [];
    if (pts.length < 2 || !(step > 0)) return out;
    for (const [p, q] of [[pts[0], pts[1]], [pts[pts.length - 1], pts[pts.length - 2]]]) {
      const L = Math.hypot(p[0] - q[0], p[1] - q[1]);
      if (!L) continue;
      const dx = (p[0] - q[0]) / L, dy = (p[1] - q[1]) / L;
      for (let d = step; d <= reach; d += step) out.push([p[0] + dx * d, p[1] + dy * d]);
    }
    return out;
  }

  /**
   * Input: r ({left, top, width, height}: a collapsed card as drawn, screen px), textW (number: "N inside" measured
   *   at fs), fs (number: its font size on screen, px)
   * Output: {left, top, width, height} (screen px)
   * Processing: Where lod.css draws a collapsed card's "N inside" line (::after: centred, its top at 55% of the card,
   *   one line): the words' own width plus a little air, never wider than the card. A pseudo-element cannot be
   *   measured with getBoundingClientRect, so refit works it out here and keeps arrow labels off it like a chip.
   */
  function countBox(r, textW, fs) {
    const pad = fs * 0.25, w = Math.min(r.width, textW + 2 * pad), h = fs * 1.3;
    return { left: r.left + (r.width - w) / 2, top: r.top + r.height * 0.55 - fs * 0.05, width: w, height: h };
  }

  let measureCtx = null;
  // Input: text (string), fs (number: px), family (string: CSS font family)  Output: number (px; ~0.6em a letter without a canvas)
  function textWidth(text, fs, family) {
    if (measureCtx === null) { try { measureCtx = document.createElement('canvas').getContext('2d') || false; } catch (e) { measureCtx = false; } }
    if (!measureCtx) return text.length * fs * 0.6;
    measureCtx.font = `${fs}px ${family || 'sans-serif'}`;
    return measureCtx.measureText(text).width;
  }

  /**
   * Input: none (reads #blocks)
   * Output: {left, top, width, height}[] (screen px)
   * Processing: The "N inside" lines as drawn: a section card's count line under its title (sections.js: "7 inside ·
   *   its summary", the words' own extent, cut to the line it is clamped to) and each collapsed card's (countBox, at
   *   the size and font lod.css draws it).
   */
  function countLines() {
    const out = [];
    for (const el of document.querySelectorAll('#blocks .nest-card > small')) {
      if (!/^\s*\d+ inside/.test(el.textContent)) continue;
      const b = el.getBoundingClientRect();
      if (!(b.width > 0.5 && b.height > 0.5)) continue;
      const rg = document.createRange(); rg.selectNodeContents(el);
      const t = rg.getBoundingClientRect(), left = Math.max(b.left, t.left), top = Math.max(b.top, t.top);
      const width = Math.min(b.right, t.right) - left, height = Math.min(b.bottom, t.bottom) - top;
      if (width > 0.5 && height > 0.5) out.push({ left, top, width, height });
    }
    for (const card of document.querySelectorAll('#blocks > .nest-card.lod-collapsed')) {
      const r = card.getBoundingClientRect();
      if (!(r.width > 0.5 && r.height > 0.5)) continue;
      const a = getComputedStyle(card, '::after');
      if (!a || a.content === 'none' || a.display === 'none') continue;
      const fs = (parseFloat(a.fontSize) || 12) * (r.width / (card.offsetWidth || r.width));
      out.push(countBox(r, textWidth(`${card.dataset.lodCount || ''} inside`, fs, a.fontFamily), fs));
    }
    return out;
  }

  // Arrow labels as drawn (sections.js), read once per drawing: rebuilt when #connections is redrawn.
  const tags = { first: null, n: -1, list: [], scale: 0, dirty: true, queued: false, observed: null };
  const HARD = '#blocks .nest-card .nest-name, #blocks .wb-section > header > b, #blocks .nest-frame > header > b, #blocks .sc-kids > span, #blocks .wc-kids li';
  const SOFT = '#blocks .nest-card > small, #blocks .nest-card > header > small, #blocks .nest-card .nest-sum';

  /**
   * Input: svg (Element: #connections)
   * Output: object[] (one per label: its group, pill, text, placed centre and size, font, base size, its arrow's path)
   */
  function labelsOf(svg) {
    const gs = svg.querySelectorAll('g.wb-tag');
    if (gs.length === tags.n && gs[0] === tags.first) return tags.list;
    const paths = new Map();
    for (const p of svg.querySelectorAll('path.routed')) paths.set(`${p.dataset.source}>${p.dataset.target}`, p);
    tags.first = gs[0]; tags.n = gs.length; tags.dirty = true;
    tags.list = [...gs].map(g => {
      const rect = g.querySelector('rect.wb-pill'), text = g.querySelector('text.wb-label');
      if (!rect || !text) return null;
      const n = a => parseFloat(rect.getAttribute(a)) || 0, x = n('x'), y = n('y'), w = n('width'), h = n('height');
      return {
        g, rect, text, w, h, cx: x + w / 2, cy: y + h / 2, rx: x, ry: y, tx: parseFloat(text.getAttribute('x')) || 0, ty: parseFloat(text.getAttribute('y')) || 0,
        f: parseFloat(g.style.getPropertyValue('--f')) || h / 1.4, b: parseFloat(g.style.getPropertyValue('--b')) || 0,
        path: paths.get(`${rect.dataset.source}>${rect.dataset.target}`) || null, pts: null,
        crowded: rect.classList.contains('wb-crowded'), quiet: rect.classList.contains('wb-quiet'), at: null, hid: false,
      };
    }).filter(Boolean);
    return tags.list;
  }

  /**
   * Input: svg (Element), scale (number)
   * Output: void
   * Processing: After this zoom's classes are set (and the rest of this camera move has run), re-check the arrow labels
   *   against titles and chips as now drawn; only when the zoom changed, a card changed level or the arrows were redrawn
   *   (panning alone re-checks nothing).
   */
  function queueRefit(svg, scale) {
    if (tags.observed !== svg && typeof MutationObserver !== 'undefined') {
      tags.observed = svg;
      new MutationObserver(() => { tags.dirty = true; queueRefit(svg, tags.scale || scale); }).observe(svg, { childList: true });
    }
    if (scale === tags.scale && !tags.dirty) return;
    tags.scale = scale;
    if (tags.queued) return;
    tags.queued = true;
    queueMicrotask(() => { tags.queued = false; refit(svg, tags.scale); });
  }

  /**
   * Input: svg (Element), scale (number)
   * Output: void
   * Processing: Each shown label's box as drawn at this zoom (labelScale) against the titles, chips and collapsed
   *   cards' "N inside" lines as drawn (measured once, in board units); a label now on one moves along its own arrow (arrows.js refitLabels, the
   *   arrow sampled once) or, with no free spot, waits for a hover (wb-crowded) until the zoom frees its own spot.
   */
  function refit(svg, scale) {
    const A = root.PlovaneArrows, list = labelsOf(svg);
    tags.dirty = false;
    if (!A || !A.refitLabels || !list.length || !svg.isConnected) return;
    const live = list.filter(l => !l.g.classList.contains('lod-hide'));
    if (!live.length) return;
    const M = svg.getScreenCTM();
    if (!M || !M.a || !M.d) return;
    const toBoard = r => ({ x: (r.left - M.e) / M.a, y: (r.top - M.f) / M.d, w: r.width / M.a, h: r.height / M.d });
    const measure = sel => { const out = []; for (const e of document.querySelectorAll(sel)) { const r = e.getBoundingClientRect(); if (r.width > 0.5 && r.height > 0.5) out.push(toBoard(r)); } return out; };
    const hard = measure(HARD).concat(countLines().map(toBoard)), soft = () => measure(SOFT), cards = () => measure('#blocks > .nest-card');
    // Labels shown always, then those shown while pointing at a card (quiet), then those placed hover-only (crowded).
    const order = [...live.filter(l => !l.quiet && !l.crowded), ...live.filter(l => l.quiet && !l.crowded), ...live.filter(l => l.crowded)];
    const res = A.refitLabels(order.map(l => {
      const k = labelScale(scale, l.f, l.b);
      return {
        x: l.cx, y: l.cy, w: l.w * k, h: l.h * k, gap: l.f * k * 0.3, hover: l.crowded,
        cands: () => {
          if (!l.pts) {
            l.pts = [];
            try { const len = l.path ? l.path.getTotalLength() : 0; for (let i = 0; i <= 48; i++) { const p = l.path.getPointAtLength(len * i / 48); l.pts.push([p.x, p.y]); } } catch (e) { /* no geometry: it can only hide */ }
            l.pts = l.pts.concat(carryOn(l.pts, Math.max(l.w, l.h) / 2 + l.h * 3, l.h / 2));
          }
          return nearestFirst(l.pts, l.cx, l.cy);
        },
      };
    }), hard, { soft, cards });
    order.forEach((l, i) => {
      const r = res[i], at = r.moved ? [r.x, r.y] : null;
      if (String(at) !== String(l.at)) {
        const dx = at ? at[0] - l.cx : 0, dy = at ? at[1] - l.cy : 0;
        l.rect.setAttribute('x', (l.rx + dx).toFixed(1)); l.rect.setAttribute('y', (l.ry + dy).toFixed(1));
        l.text.setAttribute('x', (l.tx + dx).toFixed(1)); l.text.setAttribute('y', (l.ty + dy).toFixed(1));
        l.at = at;
      }
      if (!l.crowded && l.hid === r.shown) { l.hid = !r.shown; l.rect.classList.toggle('wb-crowded', l.hid); l.text.classList.toggle('wb-crowded', l.hid); }
    });
  }

  /**
   * Input: el (Element), pseudo (string, optional: '::after')
   * Output: void
   * Processing: Semantic zoom without a cut: what a zoom step brings into view (a card's tiles, its full text, the
   *   "N inside" line) fades in over 200 ms (opacity only) instead of appearing at once (also during a level blend,
   *   zoom-blend.js). Not when the system asks for less motion.
   */
  function fadeIn(el, pseudo) {
    if (!el || !el.animate || typeof document === 'undefined') return;
    if (root.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return;
    try { el.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 200, easing: 'ease-out', ...(pseudo ? { pseudoElement: pseudo } : {}) }); } catch (e) { /* no pseudo-element animation: it just shows */ }
  }

  // Input: el (Element), fs (number | null: its font size, read once when null), scale (number), fresh (boolean: as on a first look)  Output: void
  // Processing: lod-hide on text whose on-screen size is under the line (with hysteresis).
  function toggleText(el, fs, scale, fresh = false) {
    let s = seen.get(el);
    if (!s) { s = { fs: fs ?? (parseFloat(getComputedStyle(el).fontSize) || 0) }; seen.set(el, s); }
    const shown = textVisible(s.fs * scale, fresh ? undefined : s.shown);
    if (shown !== s.shown) { el.classList.toggle('lod-hide', !shown); s.shown = shown; }
  }

  const api = { textVisible, cardLevel, titleFit, headerLevel, titleLegible, rowFits, breakPieces, piecesFit, middleCut, shorterCut, cutPieces, labelScale, nearestFirst, carryOn, countBox, countLines, apply, HIDE_BELOW, SHOW_AT, GROW };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneLod = api;
})(typeof window !== 'undefined' ? window : globalThis);
