/*
Input: The camera before and after a level change (double-click into a card, a breadcrumb or "up" back out, the wheel
  zooming out past a level), the card that opens or closes, and the board as drawn before the change (a copy, the "ghost")
Output: One continuous zoom instead of a cut: both levels drawn at once, in one world, for ~400 ms
Processing: Going in, the old level stays as a ghost layer under the new one. The new level is placed inside the clicked
  card (scaled to fit it, centred: containMap), so at the first frame it sits exactly where the card was; the camera then
  eases (cubic in-out, zoom on a log scale, the level's centre moving in a straight line) to the fitted view while the
  card's title fades, its preview tiles cross-fade into the new cards (each new card starts on its tile and grows to its
  place: flip) and the rest of the old level fades out as it leaves the screen. Going out is the same run backwards: the
  old level is the ghost, over the parent, shrinking into its card, its cards landing on the card's tiles.
  The wheel drives the out-blend by zoom amount (zoomProgress): the further you zoom out, the further it is along, and it
  also completes on its own within the duration, so it never stays half-drawn.
  The camera follows the zoom's fixed point (pathAnchor: the spot both cameras draw at the same place) when it is on
  screen, so the blend is a pure zoom about it and nothing is swept off screen and back (no blank frames).
  Text drawn under 11px on screen in a blending part (the old level keeps its old zoom's sizes; a card growing from its
  tile is drawn smaller than the zoom says) is hidden frame by frame (textGuard), as lod.js hides it at rest.
  Only transform, opacity and that visibility change per frame. prefers-reduced-motion: callers skip the blend.
  The maths (ease, win, containMap, compose, innerCam, outerCam, camLerp, pathAnchor, flipFrom, flipCss, zoomProgress, schedule)
  are pure and node-tested; run() is the browser driver.
Changed by: Claude
Date: 2026-12-22
*/
(function (root) {
  'use strict';

  const DURATION = 420; // ms: one level change
  const OUT_SPAN = Math.log(1 / 0.6); // wheel: zooming out by this much (log scale) completes an out-blend

  // Input: t (0..1)  Output: number (0..1)  Processing: cubic ease-in-out.
  function ease(t) { t = Math.max(0, Math.min(1, t)); return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }

  // Input: p (0..1), a, b (window)  Output: number  Processing: 0 before a, 1 after b, smoothstep between.
  function win(p, a, b) { const x = Math.max(0, Math.min(1, (p - a) / Math.max(1e-6, b - a))); return x * x * (3 - 2 * x); }

  /**
   * Input: rect ({x,y,w,h}: a card, outer level units), F ({w,h}: the inner level's frame), top (boolean: width-fit, top-aligned,
   *   for a tall code page)
   * Output: {k, ox, oy}: inner point p is drawn at outer (ox + p.x*k, oy + p.y*k)
   * Processing: The inner level scaled to fit inside the card, centred (or as wide as the card, from its top).
   */
  function containMap(rect, F, top = false) {
    const k = top ? rect.w / F.w : Math.min(rect.w / F.w, rect.h / F.h);
    return { k, ox: rect.x + (rect.w - F.w * k) / 2, oy: top ? rect.y : rect.y + (rect.h - F.h * k) / 2 };
  }

  // Input: outer (map middle -> outer), inner (map inner -> middle)  Output: map inner -> outer
  function compose(outer, inner) { return { k: outer.k * inner.k, ox: outer.ox + inner.ox * outer.k, oy: outer.oy + inner.oy * outer.k }; }

  // Input: cam ({x,y,scale}: outer layer's camera), m (inner -> outer)  Output: the inner layer's camera drawing it in place
  function innerCam(cam, m) { return { scale: cam.scale * m.k, x: cam.x + m.ox * cam.scale, y: cam.y + m.oy * cam.scale }; }

  // Input: cam (inner layer's camera), m (inner -> outer)  Output: the outer layer's camera (innerCam inverted)
  function outerCam(cam, m) { const scale = cam.scale / m.k; return { scale, x: cam.x - m.ox * scale, y: cam.y - m.oy * scale }; }

  /**
   * Input: a, b (cameras), e (0..1, eased), c ({x,y}: the point followed, world units; default the origin)
   * Output: camera
   * Processing: Zoom on a log scale (each frame the same ratio, as a map zooms) while c moves in a straight line on screen.
   */
  function camLerp(a, b, e, c = { x: 0, y: 0 }) {
    const scale = Math.exp(Math.log(a.scale) + (Math.log(b.scale) - Math.log(a.scale)) * e);
    const sx = a.x + c.x * a.scale + ((b.x + c.x * b.scale) - (a.x + c.x * a.scale)) * e;
    const sy = a.y + c.y * a.scale + ((b.y + c.y * b.scale) - (a.y + c.y * a.scale)) * e;
    return { scale, x: sx - c.x * scale, y: sy - c.y * scale };
  }

  /**
   * Input: from, to ({x,y,w,h}, same units)
   * Output: {dx, dy, s}: the move and uniform scale (about the centre) that draws `to` over `from`
   * Processing: Uniform, so text is never squashed; it fits inside `from`.
   */
  function flipFrom(from, to) {
    return { dx: (from.x + from.w / 2) - (to.x + to.w / 2), dy: (from.y + from.h / 2) - (to.y + to.h / 2), s: Math.max(0.02, Math.min(from.w / to.w, from.h / to.h)) };
  }

  // Input: f (flipFrom), e (0: drawn at `from`, 1: at home)  Output: CSS transform (origin: centre)
  function flipCss(f, e) {
    const k = 1 - e, s = Math.exp(Math.log(f.s) * k);
    return `translate(${(f.dx * k).toFixed(2)}px,${(f.dy * k).toFixed(2)}px) scale(${s.toFixed(4)})`;
  }

  /**
   * Input: a, b (cameras), fallback ({x,y}: world point), view ({w,h} | null: the screen the cameras draw on)
   * Output: {x,y} (world point camLerp follows)
   * Processing: The point both cameras draw at the same spot on screen (the zoom's fixed point). When one view holds the
   *   other (zooming into a card, back out to a fitted level) that spot is on screen, and following it the blend is a
   *   pure zoom about it: everything moves straight away from or toward it, so nothing on screen is swept off the edge
   *   and back (the level's centre, followed from far off screen, carried the old level out of view and left blank frames).
   *   The fallback when the zoom hardly changes or the spot is off screen (or no view is known).
   */
  function pathAnchor(a, b, fallback = { x: 0, y: 0 }, view = null) {
    if (!view || !(a.scale > 0) || !(b.scale > 0) || Math.abs(Math.log(a.scale / b.scale)) < 0.1) return fallback;
    const d = a.scale - b.scale, c = { x: (b.x - a.x) / d, y: (b.y - a.y) / d };
    const sx = a.x + c.x * a.scale, sy = a.y + c.y * a.scale;
    if (!(sx >= 0 && sx <= view.w && sy >= 0 && sy <= view.h)) return fallback;
    return c;
  }

  const MIN_TEXT = 11; // px on screen: text drawn smaller during a blend is hidden (as lod.js hides it at rest)

  /**
   * Input: parts (run's parts)
   * Output: object[] | null ({el, part, texts: [{el, vis, hid}]}: each part's elements holding text; null outside a browser)
   * Processing: Found once at the start of a blend. The old level (ghost) keeps the text sizes of the zoom it was copied
   *   at and a card growing from its tile is drawn smaller than the zoom says, so lod.js cannot judge them: textGuard
   *   does, frame by frame.
   */
  function textsOf(parts) {
    if (typeof document === 'undefined' || !root.getComputedStyle) return null;
    const out = [];
    for (const part of parts) {
      const el = part.el;
      if (!el || !el.querySelectorAll || el.namespaceURI === 'http://www.w3.org/2000/svg') continue;
      const texts = [];
      for (const t of [el, ...el.querySelectorAll('*')]) {
        if (t.namespaceURI === 'http://www.w3.org/2000/svg') continue;
        for (const n of t.childNodes) if (n.nodeType === 3 && n.textContent.trim()) { texts.push({ el: t, vis: t.style.visibility, hid: false }); break; }
      }
      if (texts.length) out.push({ el, part, texts });
    }
    return out;
  }

  /**
   * Input: list (textsOf), p (progress)
   * Output: void
   * Processing: Each part's scale on screen now (its drawn width over its own width: camera, layer and flip together)
   *   times each text's font size; text under MIN_TEXT is hidden (visibility, so nothing moves), shown again once it
   *   is not. Parts faded out are skipped.
   */
  function textGuard(list, p) {
    for (const g of list) {
      if (opacityAt(g.part.w, p) < 0.02) continue;
      const w = g.el.offsetWidth;
      if (!w) continue;
      const k = g.el.getBoundingClientRect().width / w;
      for (const t of g.texts) {
        const px = (parseFloat(root.getComputedStyle(t.el).fontSize) || 0) * k, hide = px > 0 && px < MIN_TEXT;
        if (hide !== t.hid) { t.hid = hide; t.el.style.visibility = hide ? 'hidden' : t.vis; }
      }
    }
  }

  // Input: sAt (scale when the level was left), s (scale now), span (log)  Output: 0..1: how far the wheel has carried an out-blend
  function zoomProgress(sAt, s, span = OUT_SPAN) { return Math.max(0, Math.min(1, Math.log(sAt / s) / span)); }

  /**
   * Input: dir ('in' | 'out')
   * Output: {role: [a, b, show]}: each part's opacity window; show 1 fades in over [a,b], 0 fades out
   * Processing: Going in: the new level's cards start on their tiles and take over from them early (0-0.35), its frame and
   *   other parts follow, arrows last; the old card's title goes first, then its tiles, the rest of the old level as it
   *   leaves the screen. Going out mirrors it: the old level (on top) keeps its frame until it has shrunk into its card,
   *   its cards land on the card's tiles and hand over to them; the parent around it is drawn at once (it is uncovered as
   *   the old level shrinks). Some layer is always fully drawn (no blank or dimmed frame).
   */
  function schedule(dir) {
    return dir === 'in' ? {
      liveTiled: [0, 0.35, 1], liveCard: [0.15, 0.6, 1], liveFrame: [0.05, 0.5, 1], liveOther: [0.2, 0.65, 1], liveArrows: [0.55, 1, 1],
      ghostHead: [0, 0.3, 0], ghostTiles: [0.05, 0.4, 0], ghostCard: [0.3, 0.7, 0], ghost: [0.45, 0.95, 0],
    } : {
      ghostTiled: [0.55, 0.95, 0], ghostCard: [0.15, 0.5, 0], ghostFrame: [0.3, 0.7, 0], ghostOther: [0, 0.35, 0], ghostArrows: [0, 0.3, 0],
      liveHead: [0.35, 0.8, 1], liveTiles: [0.5, 0.9, 1], liveOther: [0, 0.3, 1], liveArrows: [0.5, 1, 1],
    };
  }

  // Input: w ([a,b,show]), p  Output: opacity
  function opacityAt(w, p) { const v = win(p, w[0], w[1]); return w[2] ? v : 1 - v; }

  /**
   * Input: spec {dur, from, to (cameras; to null: the camera is the user's, progress() says how far), anchor, setCamera(cam),
   *   progress() (follow mode), parts: [{el, w (window), flip, flipWin, back (flip home -> away), origin (CSS: a card's tile
   *   turns about its card's centre)}], onEnd()}
   * Output: {finish(), active()}
   * Processing: Each frame: p from the clock (and the wheel), the camera eased along camLerp, then every part's opacity
   *   and flip. finish() jumps to the end (any new input does that first); styles set here are removed at the end.
   */
  function run(spec) {
    const raf = root.requestAnimationFrame?.bind(root) || (f => setTimeout(() => f(Date.now()), 16));
    const now = () => (root.performance?.now ? root.performance.now() : Date.now());
    const dur = spec.dur || DURATION;
    let t0 = null; // the clock starts at the first frame drawn, so the redraw that starts a blend does not eat into it
    let done = false;
    for (const part of spec.parts) if (part.flip) part.el.style.transformOrigin = part.origin || '50% 50%';
    const view = spec.view || (root.innerWidth > 0 ? { w: root.innerWidth, h: root.innerHeight } : null);
    const anchor = spec.to ? pathAnchor(spec.from, spec.to, spec.anchor, view) : spec.anchor;
    // Text found again whenever a part's content changes mid-blend (the page may redraw a card's summary line, in the
    // copy too: it carries the same ids), so new text is judged as well.
    // Re-judged in the observer's microtask, before the frame is painted.
    let texts = textsOf(spec.parts), lastP = 0;
    const watch = texts && root.MutationObserver ? new root.MutationObserver(() => { if (done) return; unhide(); texts = textsOf(spec.parts); textGuard(texts, lastP); }) : null;
    // ...and whenever a layer's camera moves between frames (the wheel drives it, the ghost follows: its world's style).
    const moved = texts && root.MutationObserver ? new root.MutationObserver(() => { if (!done) textGuard(texts, lastP); }) : null;
    const worlds = new Set();
    for (const part of spec.parts) {
      if (!part.el || part.el.nodeType !== 1) continue;
      watch?.observe(part.el, { childList: true, subtree: true, characterData: true });
      const w = part.el.parentElement?.parentElement;
      if (moved && w && !worlds.has(w)) { worlds.add(w); moved.observe(w, { attributes: true, attributeFilter: ['style'] }); }
    }
    const unhide = () => { if (texts) for (const g of texts) for (const t of g.texts) if (t.hid) { t.el.style.visibility = t.vis; t.hid = false; } };
    const frame = p => {
      const e = ease(p);
      if (spec.to) spec.setCamera(camLerp(spec.from, spec.to, e, anchor));
      for (const part of spec.parts) {
        part.el.style.opacity = String(Math.round(opacityAt(part.w, p) * 1000) / 1000);
        if (part.flip) part.el.style.transform = flipCss(part.flip, part.back ? 1 - ease(win(p, ...(part.flipWin || [0, 1]))) : ease(win(p, ...(part.flipWin || [0, 1]))));
      }
      lastP = p;
      if (texts && p < 1) textGuard(texts, p);
    };
    const end = () => {
      if (done) return; done = true;
      frame(1);
      watch?.disconnect(); moved?.disconnect(); unhide();
      for (const part of spec.parts) { part.el.style.opacity = ''; part.el.style.transform = ''; part.el.style.transformOrigin = ''; }
      spec.onEnd?.();
    };
    const tick = () => {
      if (done) return;
      if (t0 === null) t0 = now();
      let p = Math.min(1, (now() - t0) / dur);
      if (spec.progress) p = Math.max(p, spec.progress());
      if (p >= 1) { end(); return; }
      frame(p); raf(tick);
    };
    frame(0); raf(tick);
    return { finish: end, active: () => !done };
  }

  const api = { DURATION, OUT_SPAN, MIN_TEXT, ease, win, containMap, compose, innerCam, outerCam, camLerp, pathAnchor, textGuard, flipFrom, flipCss, zoomProgress, schedule, opacityAt, run };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneBlend = api;
})(typeof window !== 'undefined' ? window : globalThis);
