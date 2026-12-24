"""The fit label agents act on, and that it reaches the brief search reply."""

from ml.schemas import FIT_POSSIBLE, FIT_STRONG, fit_label
from ml.serving.engine import brief_envelope


# Input: none
# Output: None
# Processing: Check the cuts: strong at or above FIT_STRONG, possible down to FIT_POSSIBLE, weak below, None with no score.
# Changed by: Claude Code
# Date: 2026-12-16
def test_fit_cuts():
    assert fit_label(None) is None
    assert fit_label(FIT_STRONG) == "strong" and fit_label(11.7) == "strong"
    assert fit_label(FIT_POSSIBLE) == "possible" and fit_label(FIT_STRONG - 0.01) == "possible"
    assert fit_label(-3.5) == "weak"


# Input: none
# Output: None
# Processing: Check a brief reply keeps the fit and does not repeat the how-to text.
# Changed by: Claude Code
# Date: 2026-12-16
def test_brief_reply_carries_fit():
    full = {"ok": True, "data": {"recommendations": [
        {"block_id": "a:debounce", "name": "debounce", "signature": "(fn, ms)", "comments": "Debounce a function.",
         "license": "MIT", "fit": "strong", "code": "function debounce() {}"}]}}
    brief = brief_envelope(full)
    top = brief["data"]["recommendations"][0]
    assert top == {"id": "a:debounce", "use": "debounce(fn, ms) — Debounce a function.", "license": "MIT", "fit": "strong"}
    assert "how" not in brief["data"]  # explained once in the tool description, not in every reply


# Input: none
# Output: None
# Processing: A result that shares no specific word with the query is not a sure fit.
# Changed by: Claude Code
# Date: 2026-12-16
def test_shares_words_catches_unrelated_results():
    from ml.ranking.name_match import shares_words

    assert not shares_words("debounce a function call", "after", "Returns a function executed after the Nth call.")
    assert shares_words("debounce a function call", "debounce", "Debounce. Takes fn, wait.")
    assert shares_words("split an array into chunks", "chunk", "Splits an array into groups of a size.")
    assert shares_words("get the data", "anything", "")  # generic-only query: no evidence either way


# Input: none
# Output: None
# Processing: TypeScript searches see JavaScript entries; JavaScript searches never see TypeScript ones.
# Changed by: Claude Code
# Date: 2026-12-16
def test_widen_languages_one_way():
    from ml.retrieval.filters import widen_languages

    assert widen_languages(["TypeScript"]) == ("typescript", "javascript")
    assert widen_languages(["javascript"]) == ("javascript",)
    assert widen_languages([]) == ()
