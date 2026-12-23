"""Use a search result, check it, or write the code yourself: a decision weighed in tokens.

A search result is only worth taking when it is probably right *and* taking it costs less than writing the code.
This module turns what the ranking knows into that decision, for each result:

* **How likely it is right** (``p_right``), from the fit label (the cross-encoder's raw score) and whether the result
  shares a specific word with the request (and whether that word is a rare one: counts are the library's word
  counts). Measured on 150 gold queries: strong 95% right, possible 73%, weak
  under 5%; on everyday requests "possible" did much worse, so the estimates below are deliberately lower. A
  function found on GitHub just now has had no one check it: measured on Experiment 6 it
  is right 10-15% of the time (0% when it shares no word with the request), and below 12% it is not shown.
* **What it saves if right**: writing the code costs its tokens as output (5x the price of input); using it costs
  one use_helper call.
* **What it costs if wrong**: the use_helper call, then rework (half the code rewritten, on average).
* **What checking costs**: reading the code (get_helper) as input, after which a wrong result is simply dropped.
* **Templates** (a CI workflow, Dockerfile, compose or TOML file) are never right as they are: even a fitting one
  must be read (the agent cannot edit what it has not seen) and have its project-specific lines (names, branches,
  versions, ports, commands) rewritten with Edits that quote the old lines. Those costs come off the saving, so a
  config shorter than ``TEMPLATE_MIN_LINES`` is typed, not searched for.

The agent's own idea is the yardstick: pass how many lines it would write (``own_lines``) and the saving is
measured against that, so a three-line idea beats a forty-line library function unless the library one is
nearly certain. ``decide`` picks the result and action with the best expected saving; "write" is the answer
whenever nothing beats writing it yourself.
"""

from __future__ import annotations

import math
from typing import Any

OUTPUT_PRICE = 5.0
"""Output tokens cost this many input tokens (most commercial APIs)."""
TOKENS_PER_LINE = 9.0
"""Tokens in a typical line of code (Qwen2.5-Coder BPE over the library)."""
USE_COST = 30 * OUTPUT_PRICE + 60
"""A use_helper call (about 30 output tokens) and its reply (about 60 input tokens), priced."""
REWORK_SHARE = 0.5
"""How much of the code a wrong pick costs to redo, on average, after it was put in."""
P_RIGHT = {"strong": 0.93, "possible": 0.45, "weak": 0.03}
"""How often a result with this fit is right (strong and weak as measured; possible set below its gold 73%)."""
P_NO_SHARED_WORDS = 0.35
"""A possible result that shares no specific word with the request (often a demoted strong)."""
P_GITHUB_NAMED = 0.15
"""A function found on GitHub for this request whose name is the request's words (slug for "turn a title into a URL
slug"): right 13 of 91 times in Experiment 6 (136 everyday requests, 17 languages), not the 45% once assumed."""
P_GITHUB = 0.10
"""A GitHub function that only shares a word with the request (address for "email address"): right 7 of 71 times."""
P_GITHUB_NO_WORDS = 0.0
"""A GitHub function that shares no word with the request: right 0 of 30 times."""
SHOW_FLOOR = 0.12
"""A GitHub function less likely right than this is not shown at all: it would only cost reading tokens."""
P_NAMED = 0.9
"""A result whose whole name is a rare word of the request (debounce for "debounce a function")."""
P_COMMON_WORDS_ONLY = 0.7
"""A strong result whose only words in common with the request are common ones ("validate", "merge", "json"):
on the gold set this caught every wrong strong pick (and 25 right ones, which then cost a read, not a rework)."""
P_MISSES_KEY_WORDS = 0.2
"""A result not named for the request that carries neither of its two rarest words (float_to_255 for "convert an
integer to a Roman numeral", to_lower_ for "camelCase to snake_case"): each such pick in Experiment 6 was wrong."""
P_OTHER_ECOSYSTEM = P_RIGHT["weak"]
"""A template built for another ecosystem than the request names (clojure.yml or a PHP Dockerfile for a Python or
Node.js project): its install, build and test lines are all wrong, so it is no better than a weak result."""
COMMON_WORD_COUNT = 30
"""A word used by more entries than this (names and descriptions) is common in the library."""
TEMPLATE_LANGUAGES = frozenset({"yaml", "dockerfile", "toml"})
"""Languages whose library entries are starter templates (CI workflows, Dockerfiles, compose and TOML files)."""
TEMPLATE_ADAPT_SHARE = 0.25
"""Share of a fitting template's lines the agent still rewrites for its project. A GitHub starter workflow keeps its
project-specific parts (branches, language version, install/test commands) in about a quarter of its lines, and
its $placeholders must be filled in; a prior from how starter templates are built, not fitted to a benchmark."""
EDIT_QUOTES = 2.0
"""An Edit call writes the lines it replaces (old_string) as well as the new ones: rewriting a line costs it twice."""
SEARCH_COST = 45 * OUTPUT_PRICE + 140
"""A search_helpers call (about 45 output tokens) and a brief one-result reply (about 140 input tokens), priced."""
TEMPLATE_MIN_LINES = math.ceil((SEARCH_COST + USE_COST)
                               / (TOKENS_PER_LINE * (OUTPUT_PRICE * (1 - EDIT_QUOTES * TEMPLATE_ADAPT_SHARE) - 1)))
"""A config file shorter than this is cheaper to type than to search for, even if the template found is certainly
right: the search, use_helper, reading the template and the Edits of its project-specific lines together cost more
than the file (about 43 lines with the numbers above). Derived from the token costs, not fitted to a benchmark."""
USE_FLOOR = 0.75
"""Below this chance of being right, a result is checked before it is used, whatever the token sums say."""


# Input: card (dict[str, Any])
# Output: int
# Processing: The tokens of a result's code (or an estimate from its line count when the reply carries no code).
# Changed by: Claude Code
# Date: 2026-12-16
def code_tokens(card: dict[str, Any]) -> int:
    code = card.get("code") or ""
    if code:
        return max(1, round(len(code) / 3.5))
    return round(TOKENS_PER_LINE * int(card.get("lines") or 15))


# Input: query (str), card (dict[str, Any]), counts (dict | None)
# Output: float
# Processing: The chance a result does what the request asks, from its fit, shared words, name, origin and (templates) ecosystem.
# Changed by: Claude
# Date: 2026-12-21
def p_right(query: str, card: dict[str, Any], counts: dict | None = None) -> float:
    from ml.ranking.name_match import (common_words_only, ecosystem_fit, misses_key_words, name_match, query_words,
                                       shares_words, wrong_kind)

    fit = card.get("fit") or "possible"
    p = P_RIGHT.get(fit, P_RIGHT["possible"])
    shared = shares_words(query, card.get("name") or "", card.get("comments") or card.get("description") or "")
    if fit == "possible" and not shared:
        p = P_NO_SHARED_WORDS
    if fit == "strong" and counts and common_words_only(query, card.get("name") or "", card.get("comments") or
                                                        card.get("description") or "", counts, COMMON_WORD_COUNT):
        p = P_COMMON_WORDS_ONLY
    if fit != "weak" and name_match(card.get("name") or "", query_words(query)) == 1.0:
        p = max(p, P_NAMED)
    elif fit != "weak" and counts and misses_key_words(query, card.get("name") or "", card.get("comments") or
                                                       card.get("description") or "", counts):
        p = min(p, P_MISSES_KEY_WORDS)
    if wrong_kind(query, card.get("name") or ""):
        p = min(p, P_MISSES_KEY_WORDS)  # is_uuid for "generate a UUID": a check, not the thing asked for
    if is_template(card):
        eco = ecosystem_fit(query, card.get("name") or "", card.get("comments") or card.get("description") or "")
        if eco < 0:
            p = min(p, P_OTHER_ECOSYSTEM)  # clojure.yml for "CI for a Python app": built around another toolchain
        elif eco > 0 and fit != "weak":
            p = max(p, P_RIGHT["possible"])  # node.js.yml for "test a Node.js project": the toolchain is what matters
    if card.get("from") == "github" or card.get("new"):
        named = name_match(card.get("name") or "", query_words(query)) == 1.0
        p = min(p, P_GITHUB_NAMED if named else P_GITHUB if shared else P_GITHUB_NO_WORDS)
    return round(p, 2)


# Input: card (dict[str, Any])
# Output: bool
# Processing: Whether a result is a config template (CI workflow, Dockerfile, compose or TOML file) rather than a function.
# Changed by: Claude
# Date: 2026-12-21
def is_template(card: dict[str, Any]) -> bool:
    return (card.get("language") or "").lower() in TEMPLATE_LANGUAGES


# Input: query (str), card (dict[str, Any]), own_lines (int | None), counts (dict | None)
# Output: dict[str, Any]
# Processing: Expected priced tokens saved by using, checking or skipping one result (saving at most the lines it provides; a template also read and adapted), and the best of the three.
# Changed by: Claude
# Date: 2026-12-21
def weigh(query: str, card: dict[str, Any], own_lines: int | None = None,
          counts: dict | None = None) -> dict[str, Any]:
    p = p_right(query, card, counts)
    theirs = code_tokens(card)
    own = TOKENS_PER_LINE * own_lines if own_lines else theirs  # what writing it yourself would cost
    # A result saves at most the code it provides: a 6-line compose for a 40-line one leaves 34 lines to write.
    kept = min(own, theirs)
    save = OUTPUT_PRICE * kept - USE_COST
    if is_template(card):  # a fitting template is still read and its project-specific lines rewritten
        adapt = EDIT_QUOTES * TEMPLATE_ADAPT_SHARE * OUTPUT_PRICE * kept
        use = p * (save - theirs - adapt) - (1 - p) * (USE_COST + theirs + OUTPUT_PRICE * own)
        check = p * (save - adapt) - theirs  # read once (get_helper), then take it and edit it
    else:
        use = p * save - (1 - p) * (USE_COST + REWORK_SHARE * OUTPUT_PRICE * own)
        check = p * save - theirs  # read it first; a wrong one is dropped and you write your own
    options = {"use": use if p >= USE_FLOOR else float("-inf"), "check": check, "write": 0.0}
    action = max(options, key=options.get)
    return {"action": action, "p_right": p, "saves": round(max(options.values())), "their_lines": round(theirs / TOKENS_PER_LINE)}


# Input: query (str), cards (list[dict[str, Any]]), own_lines (int | None), counts (dict | None), packages (list[str] | None)
# Output: dict[str, Any]
# Processing: The advice for a search: use or check the best result, or write it yourself (naming a package to install instead when one was offered), with the reason in one line.
# Changed by: Claude Code
# Date: 2026-12-16
def decide(query: str, cards: list[dict[str, Any]], own_lines: int | None = None,
           counts: dict | None = None, packages: list[str] | None = None) -> dict[str, Any]:
    weighed = [(weigh(query, c, own_lines, counts), c) for c in cards]
    useful = [(w, c) for w, c in weighed if w["action"] != "write"]
    if not useful:
        best = max((w["p_right"] for w, _ in weighed), default=0.0)
        why = ("nothing was found" if not cards else
               f"the best result is right about {round(100 * best)}% of the time"
               + (f" and your {own_lines}-line version costs less" if own_lines else "")
               + ": writing it yourself is cheaper")
        if packages:  # a package that does it beats both: installing is one line
            why += f"; or install a package if one does the job ({packages[0]})"
        return {"do": "write", "why": why}
    # A result named for the request wins (escape_html for "escape HTML special characters", over a higher-ranked
    # escape_control_codes), then the likeliest, then the higher-ranked: a longer function "saves" more tokens but is
    # no better a fit.
    from ml.ranking.name_match import name_match, query_words

    words = query_words(query)
    w, card = max(useful, key=lambda pair: (name_match(pair[1].get("name") or "", words) == 1.0,
                                            pair[0]["p_right"], -cards.index(pair[1])))
    name = card.get("name") or card.get("block_id")
    if w["action"] == "use":
        why = f"{name} is right about {round(100 * w['p_right'])}% of the time and saves about {w['saves']} tokens"
    else:
        why = (f"{name} may fit (about {round(100 * w['p_right'])}%): read it with get_helper and keep it only if it "
               f"does what you need better than what you would write")
    return {"do": w["action"], "id": card.get("block_id") or card.get("id"), "p_right": w["p_right"], "why": why}
