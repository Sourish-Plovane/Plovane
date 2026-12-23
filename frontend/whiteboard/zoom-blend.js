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
  Only transform and opacity change per frame. prefers-reduced-motion: callers skip the blend (instant change).
  The maths (ease, win, containMap, compose, innerCam, outerCam, camLerp, flipFrom, flipCss, zoomProgress, schedule)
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
    const frame = p => {
      const e = ease(p);
      if (spec.to) spec.setCamera(camLerp(spec.from, spec.to, e, spec.anchor));
      for (const part of spec.parts) {
        part.el.style.opacity = String(Math.round(opacityAt(part.w, p) * 1000) / 1000);
        if (part.flip) part.el.style.transform = flipCss(part.flip, part.back ? 1 - ease(win(p, ...(part.flipWin || [0, 1]))) : ease(win(p, ...(part.flipWin || [0, 1]))));
      }
    };
    const end = () => {
      if (done) return; done = true;
      frame(1);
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

  const api = { DURATION, OUT_SPAN, ease, win, containMap, compose, innerCam, outerCam, camLerp, flipFrom, flipCss, zoomProgress, schedule, opacityAt, run };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneBlend = api;
})(typeof window !== 'undefined' ? window : globalThis);
