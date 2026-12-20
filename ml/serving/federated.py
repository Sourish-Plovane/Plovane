"""One search over the library and the live sources together, with adopted code shown by the promotion rule.

* The library (verified entries, the person's own private entries, adopted entries) and the live sources
  (:mod:`ml.serving.sources`: GitHub code, package registries, Hugging Face) are searched at the same time.
* Live code is scored by the same cross-encoder as library code, so it gets the same fit labels (strong,
  possible, weak); a live result is only ever as good as "possible" until someone uses it, because nobody has
  checked it. Within a fit, library results come first: they were checked.
* Adopted entries (live code someone used, :func:`ml.serving.sources.adopt`) follow the promotion rule of
  :mod:`ml.serving.adoption`: shown in full to the people who used them and to everyone once PROMOTE_AT people
  have, otherwise as at most one "new" result at the end.
* Packages are offered as ``install_instead`` and models as ``models``: installing beats copying.
* ``data.advice`` says use, check or write it yourself (:func:`ml.serving.decision.decide`).

``online=False`` (or PLOVANE_LIVE=0) searches the library alone.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ml.serving.engine import brief_envelope, get_engine

FIT_ORDER = {"strong": 0, "possible": 1, "weak": 2, None: 3}
LIVE_SHOWN = 2
"""Live results shown per search at most: enough to offer what the library lacks, not so many they crowd it."""
POPULARITY_WEIGHT = 0.3
"""Cross-encoder points per tenfold more stars: 1,800 stars outranks 40 unless the fit is clearly worse."""
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="plovane-federated")


# Input: engine, query (str), live (list[dict[str, Any]]), language (str | None)
# Output: list[dict[str, Any]]
# Processing: Live code as search cards, scored by the cross-encoder where it knows the language and labelled by fit (never above possible), weak ones and ones too unlikely to be right (decision.SHOW_FLOOR) dropped, ordered by fit plus popularity.
# Changed by: Claude Code
# Date: 2026-12-16
def live_cards(engine, query: str, live: list[dict[str, Any]], language: str | None) -> list[dict[str, Any]]:
    from ml.schemas import fit_label
    from ml.serving.decision import SHOW_FLOOR, p_right

    if not live:
        return []
    scores: dict[str, float | None] = {row["id"]: None for row in live}
    # The cross-encoder only knows languages the library holds; elsewhere (COBOL, Fortran...) it cannot veto.
    knows = bool(language) and any(e.language == language.lower() for e in engine.entries)
    if getattr(engine, "cross_encoder", None) is not None and knows:
        ranked = engine.rerank(query, [{"id": r["id"], "name": r["name"], "description": r.get("doc") or r.get("about", ""),
                                        "signature": r.get("signature"), "code": r["code"], "language": r["language"]}
                                       for r in live], language=language)
        scores.update({row["id"]: row["score"] for row in ranked.get("ranked", [])})
    cards = []
    for row in live:
        score = scores[row["id"]]
        fit = fit_label(score) if score is not None else "possible"
        if fit == "weak":
            continue
        card = {"name": row["name"], "comments": row.get("doc") or row.get("about") or "", "fit": "possible", "from": "github"}
        if p_right(query, card) < SHOW_FLOOR:  # almost never right: showing it only costs the reader tokens
            continue
        cards.append({"block_id": row["id"], "name": row["name"], "signature": row.get("signature"),
                      "comments": row.get("doc") or row.get("about") or f"from {row['repo']}",
                      "license": row["license"], "source_url": row["url"], "code": row["code"],
                      "language": row["language"], "fit": "possible", "from": row["from"],
                      "stars": row.get("stars"), "score": score, "unchecked": True})
    # The cross-encoder judges fit; popularity (log10 of stars, 0.3 a step) says which fitting code others rely on.
    stars = {row["id"]: row.get("popularity", 0.0) for row in live}
    cards.sort(key=lambda c: -((c["score"] if c["score"] is not None else 0.0) + POPULARITY_WEIGHT * stars[c["block_id"]]))
    return cards[:LIVE_SHOWN]


NAMED_DEPTH = 10
"""How deep the advice looks for a result named in full by the request (escape_html for "escape HTML special
characters"): a growing library can push it below the first k, and its name is the strongest sign there is."""


# Input: query (str), card (dict[str, Any])
# Output: bool
# Processing: True when every content word of a result's name, two or more of them, is in the request and it fits at least possibly.
# Changed by: Claude Code
# Date: 2026-12-20
def named_in_full(query: str, card: dict[str, Any]) -> bool:
    from ml.ranking.name_match import STOPWORDS, name_match, name_words, query_words

    name = card.get("name") or ""
    parts = [w for w in name_words(name.lstrip("_")) if w not in STOPWORDS]
    # One word (remove, once) names too much to trust below the first results; two (escape_html) name one job.
    return (len(parts) >= 2 and card.get("fit") in ("strong", "possible")
            and name_match(name, query_words(query)) == 1.0)


# Input: library (list[dict[str, Any]]), live (list[dict[str, Any]]), k (int)
# Output: list[dict[str, Any]]
# Processing: One list from both: by fit, library first within a fit, "new" adopted entries last; at most k, with room kept for one live result when there is one.
# Changed by: Claude Code
# Date: 2026-12-16
def merge(library: list[dict[str, Any]], live: list[dict[str, Any]], k: int) -> list[dict[str, Any]]:
    order = lambda pair: (pair[1].get("new", False), FIT_ORDER.get(pair[1].get("fit"), 3), pair[0])  # noqa: E731
    both = sorted(enumerate(library + live), key=order)
    chosen = [card for _, card in both][:k]
    if live and not any(c in live for c in chosen) and chosen:
        best = live[0]
        if FIT_ORDER[best["fit"]] <= FIT_ORDER.get(chosen[-1].get("fit"), 3):
            chosen[-1] = best  # the library's worst result makes way for live code that fits as well
    return chosen


# Input: engine
# Output: set[str]
# Processing: The ids of library entries that joined by being used (tagged adopted).
# Changed by: Claude Code
# Date: 2026-12-16
def adopted_ids(engine) -> set[str]:
    from ml.serving.adoption import ADOPTED_TAG

    cached = getattr(engine, "_adopted_ids", None)
    if cached is None:
        cached = {e.id for e in engine.entries if ADOPTED_TAG in (e.tags or ())}
        try:
            engine._adopted_ids = cached
        except AttributeError:
            pass
    return cached


# Input: query (str), language (str | None), k (int), dependencies (list[str] | None), drop_in_only (bool), brief (bool), online (bool), own_lines (int | None), user (str | None), engine (Any | None), path (str | None)
# Output: dict[str, Any]
# Processing: Search the library and the live sources at once, merge them by fit, apply the promotion rule, and add advice (use, check or write); a brief reply carries only the advised result, and with a path a "use" is written into it at once (saving the use_helper call).
# Changed by: Claude Code
# Date: 2026-12-16
def search(query: str, *, language: str | None = None, k: int = 3, dependencies: list[str] | None = None,
           drop_in_only: bool = False, brief: bool = True, online: bool = True, own_lines: int | None = None,
           user: str | None = None, engine: Any | None = None, path: str | None = None) -> dict[str, Any]:
    from ml.serving import sources
    from ml.serving.adoption import apply_promotion, current_user
    from ml.serving.decision import decide

    user = user or current_user()
    online = online and os.environ.get("PLOVANE_LIVE", "1") != "0"
    pending = _pool.submit(sources.find_live, query, language) if online else None
    engine = engine or get_engine()
    depth = max(k, NAMED_DEPTH)
    envelope = engine.search(query, language=language, k=depth + 2, dependencies=dependencies,
                             drop_in_only=drop_in_only, requester_id=user)
    data = envelope.setdefault("data", {})
    library = apply_promotion(list(data.get("recommendations") or []), adopted_ids(engine), user)
    live: dict[str, Any] = {}
    if pending is not None:
        try:
            live = pending.result(timeout=sources.LIVE_BUDGET + 2)
        except Exception as exc:  # live sources never break a library search
            live = {"errors": [{"source": "live", "reason": str(exc)[:200]}]}
    known = {c.get("block_id") for c in library}
    fresh = [r for r in live.get("code", []) if sources.library_id(r) not in known]
    ranked = merge(library, live_cards(engine, query, fresh, language), depth)
    cards = ranked[:k]
    named = [c for c in ranked[k:] if named_in_full(query, c)]  # escape_html for "escape HTML ...", ranked sixth
    advice = decide(query, cards + named, own_lines, getattr(getattr(engine, "pipeline", None), "name_counts", None),
                    [p["install"] for p in live.get("packages", [])[:2]])
    picked = next((c for c in named if c.get("block_id") == advice.get("id")), None)
    if picked is not None:
        cards = [*cards, picked]  # the advised result is always shown
    data["recommendations"] = cards
    out = brief_envelope(envelope, dependencies) if brief else envelope
    out_data = out.setdefault("data", {})
    out_data["advice"] = advice
    extra = {c["block_id"]: c for c in cards}
    for row in out_data.get("recommendations", []):
        card = extra.get(row.get("id") or row.get("block_id")) or {}
        for key in ("from", "exposure", "adopters", "new") if brief else ("from", "stars", "exposure", "adopters", "new", "unchecked"):
            if card.get(key) is not None:
                row[key] = card[key]
    if brief:  # the reader pays for every token: send what the advice acts on, not what it ruled out
        recs = out_data.get("recommendations", [])
        out_data["recommendations"] = [r for r in recs if r.get("id") == advice.get("id")] if advice.get("id") else []
        if out.get("error") is None:
            out.pop("error", None)
    if live:
        out_data["live"] = {
            **({} if brief else {"asked": live.get("asked", [])}),
            **({"install_instead": [p["install"] for p in live.get("packages", [])[:2]]} if live.get("packages") else {}),
            **({"models": [{"model": m["model"], "use": m["use"], "license": m["license"]}
                           for m in live.get("models", [])[:2]]} if live.get("models") else {}),
            **({"still_looking": live["pending"]} if live.get("pending") else {}),
            **({"unavailable": [e["source"] for e in live["errors"]]} if live.get("errors") else {}),
        }
    if path and advice.get("do") == "use" and advice.get("id"):
        done = use(advice["id"], path, user=user)
        out_data["written"] = ({k: done[k] for k in ("name", "signature", "path", "already") if k in done}
                               if done.get("ok", True) and not done.get("error") else {"error": done.get("error")})
    return out


# Input: block_id (str), path (str), create (bool), user (str | None)
# Output: dict[str, Any]
# Processing: Write a result into a file: live code is adopted into the library first (cited, counted); a use of an adopted entry counts toward its promotion.
# Changed by: Claude Code
# Date: 2026-12-16
def use(block_id: str, path: str, *, create: bool = True, user: str | None = None) -> dict[str, Any]:
    from ml.serving import sources
    from ml.serving.adoption import record_use

    adoption: dict[str, Any] | None = None
    if block_id.startswith("live:"):
        adoption = sources.adopt(block_id, user)
        if not adoption.get("ok"):
            return {"ok": False, "error": adoption["error"]}
        block_id = adoption["entry"]
    elif block_id in adopted_ids(get_engine()):
        adoption = record_use(block_id, user)
    result = get_engine().use(block_id, path, create=create)
    if adoption is not None:
        result["adopted"] = {k: adoption[k] for k in ("entry", "adopters", "promoted") if k in adoption}
    return result


# Input: block_id (str)
# Output: dict[str, Any]
# Processing: One result in full, code included: a library entry, or a live find not yet adopted (with its citation).
# Changed by: Claude Code
# Date: 2026-12-16
def get(block_id: str) -> dict[str, Any]:
    from ml.serving import sources

    if block_id.startswith("live:"):
        row = sources.found(block_id)
        if row is None:
            return {"error": f"{block_id} is no longer in the recent finds; search again"}
        return {"block_id": block_id, "name": row["name"], "signature": row.get("signature"), "code": row["code"],
                "language": row["language"], "license": row["license"], "source_permalink": row["url"],
                "stars": row.get("stars"), "from": row["from"],
                "note": "found live and unchecked; use_helper adds it to the library with its citation"}
    return get_engine().get(block_id)
