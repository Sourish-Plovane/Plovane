/*
Input: The camera's zoom (scale) and the cards, tiles, code previews and arrow labels drawn on the whiteboard
Output: Classes on them that hide text too small to read: a card shows all its text, only its title (as big as fits),
  or becomes a plain tinted block; code previews and small print appear only once readable
Processing: What a piece of text measures on screen is its font size times the zoom. Text under 11px is hidden.
  To stop text flickering when the zoom sits near the line, hidden text comes back only at 12px (hysteresis).
  A card keeps its title (at least 11.5px) unless that cuts it to a stub ("cl..."): then it is a plain block. A section's or frame's title grows up to 1.6x in its band, else hides.
  The decisions are pure functions (textVisible, cardLevel, titleFit, titleLegible, headerLevel) that node
  tests load through module.exports;
  apply() measures each element once (font sizes do not change with zoom) and only flips classes that change.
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
    const text = (name?.textContent || '').trim(), word = Math.max(0, ...text.split(/\s+/).map(t => t.length));
    const fit = titleFit(w, h, text.length, title, word);
    el.style.setProperty('--lod-fs', `${fit}px`);
    return { kind: 'card', body: Math.min(body, title), fit, w, chars: text.length };
  }

  /**
   * Input: scale (number: the camera's zoom)
   * Output: void
   * Processing: Sets lod-full / lod-title / lod-block on each card and tile (cards always keep their title; a tile
   *   too small for its title hides all its card's tiles, and its card says "N inside" instead; a card's tiles share
   *   one title size), and lod-hide on code previews, small
   *   print and arrow labels too small to read; only classes that change are touched.
   */
  function apply(scale) {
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
        if (isCard) s.legible = titleLegible(s.w * scale, fit * scale, s.chars, s.legible);
        const level = cardLevel({ bodyPx: s.body * scale, titlePx: fit * scale }, s.level, isCard && s.legible);
        if (level !== s.level) { el.classList.remove(...LEVELS); el.classList.add(`lod-${level}`); s.level = level; }
        if (s.parent != null && level === 'block') hidden.set(s.parent, (hidden.get(s.parent) || 0) + 1);
      }
      // A card with any tile too small shows none of them, just how many it holds (no tiles left over its count).
      for (const card of host.querySelectorAll(':scope > .nest-card')) {
        const id = card.dataset.block, n = hidden.get(id) ? (tiles.get(id) || []).length : 0;
        if (String(n) !== (card.dataset.lodCount || '0')) {
          card.dataset.lodCount = String(n); card.classList.toggle('lod-collapsed', n > 0);
          for (const [el] of tiles.get(id) || []) el.classList.toggle('lod-gone', n > 0);
        }
      }
      for (const el of host.querySelectorAll(':scope > .nest-code, :scope > .nest-empty, .wb-section > header small, .nest-frame > header small')) toggleText(el, null, scale);
      for (const el of host.querySelectorAll('.wb-section > header > b, .nest-frame > header > b')) {
        let s = seen.get(el);
        if (!s) { s = { fs: parseFloat(getComputedStyle(el).fontSize) || 0 }; seen.set(el, s); }
        const level = headerLevel(s.fs * scale, s.head);
        if (level !== s.head) { el.classList.toggle('lod-grow', level === 'grow'); el.classList.toggle('lod-hide', level === 'hide'); s.head = level; }
      }
    }
    const svg = document.getElementById('connections');
    if (svg) for (const el of svg.querySelectorAll('[data-lod-fs]')) toggleText(el, parseFloat(el.dataset.lodFs), scale);
  }

  // Input: el (Element), fs (number | null: its font size, read once when null), scale (number)  Output: void
  // Processing: lod-hide on text whose on-screen size is under the line (with hysteresis).
  function toggleText(el, fs, scale) {
    let s = seen.get(el);
    if (!s) { s = { fs: fs ?? (parseFloat(getComputedStyle(el).fontSize) || 0) }; seen.set(el, s); }
    const shown = textVisible(s.fs * scale, s.shown);
    if (shown !== s.shown) { el.classList.toggle('lod-hide', !shown); s.shown = shown; }
  }

  const api = { textVisible, cardLevel, titleFit, headerLevel, titleLegible, apply, HIDE_BELOW, SHOW_AT, GROW };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneLod = api;
})(typeof window !== 'undefined' ? window : globalThis);
