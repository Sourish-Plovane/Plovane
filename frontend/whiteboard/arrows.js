/*
Input: The project's arrows (block id -> block id), each block's drawn parent, and which cards are on screen
Output: One arrow per pair of visible cards, with how many arrows it stands for and a short label
Processing: Each arrow end climbs up its parents until it reaches a card that is drawn at this level, so an
  arrow into a file deep inside a folder ends at the folder's card. Arrows that then start and end on the same
  card are dropped; arrows between the same two cards (same direction) become one, counted ("3 imports").
  Pure functions: whiteboard.js calls them, and node tests load them through module.exports.
Changed by: Claude Code
Date: 2026-12-21
*/
(function (root) {
  'use strict';

  // Plural words for a merged arrow's label, by arrow type.
  const NOUNS = { import: 'imports', calls: 'calls', api: 'API calls', database: 'database calls' };

  /**
   * Input: id (string), parentOf (id -> parent id or null), isVisible (id -> boolean)
   * Output: string or null
   * Processing: The id itself if it is drawn, else its nearest drawn ancestor; null when none is (or the chain loops).
   */
  function liftTo(id, parentOf, isVisible) {
    let cur = id, guard = 0;
    while (cur != null && guard++ < 50) {
      if (isVisible(cur)) return cur;
      cur = parentOf(cur);
    }
    return null;
  }

  /**
   * Input: arrows (object[] with source/target or from/to), parentOf (id -> parent id), visible (Set of ids or id -> boolean)
   * Output: {s, t, count, first, arrows, endpoints}[] in the order first seen
   * Processing: Lift both ends to visible cards, drop self-loops and ends with no visible card,
   *   merge arrows with the same lifted source and target (direction kept: s->t and t->s stay apart).
   */
  function merge(arrows, parentOf, visible) {
    const isVisible = typeof visible === 'function' ? visible : id => visible.has(id);
    const groups = new Map();
    for (const a of arrows || []) {
      const s = liftTo(a.source ?? a.from ?? a.source_node_id, parentOf, isVisible);
      const t = liftTo(a.target ?? a.to ?? a.target_node_id, parentOf, isVisible);
      if (!s || !t || s === t) continue;
      const key = `${s}\u0000${t}`;
      if (!groups.has(key)) groups.set(key, { s, t, count: 0, first: a, arrows: [], endpoints: [] });
      const g = groups.get(key);
      g.count += 1;
      g.arrows.push(a);
      if (a.endpoint && !g.endpoints.includes(a.endpoint)) g.endpoints.push(a.endpoint);
    }
    return [...groups.values()];
  }

  /**
   * Input: g (one merged arrow from merge)
   * Output: string (may be empty)
   * Processing: Several API routes -> "N API routes"; one route -> that route; several arrows -> "N imports" etc.;
   *   a single arrow keeps its own label (or "API" for an API arrow), otherwise no label.
   */
  function label(g) {
    const a = g.first || {}, n = g.endpoints.length;
    if (n > 1) return `${n} API routes`;
    if (n === 1) return String(g.endpoints[0]).replace(/^[^:]*:/, '');
    if (g.count > 1) {
      const type = a.type || 'calls';
      const noun = NOUNS[type] || (type.endsWith('s') ? type : `${type}s`);
      return `${g.count} ${noun}`;
    }
    return a.label || a.style?.label || (a.type === 'api' ? 'API' : '');
  }

  const api = { liftTo, merge, label };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.PlovaneArrows = api;
})(typeof window !== 'undefined' ? window : globalThis);
