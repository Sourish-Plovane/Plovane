"""The token-savings benchmark's pricing, on small fixtures with a character-count tokenizer."""

from ml.evaluation.token_savings import Cost, TaskResult, Tools, navigation, price_task, savings, summarise_gold

TOOLS = Tools(count=lambda text: max(1, len(text) // 4))


# Input: none
# Output: None
# Processing: Check output is weighted at five times input and costs add.
# Changed by: Claude Code
# Date: 2026-12-16
def test_cost_pricing():
    total = Cost(input=100, output=10) + Cost(input=0, output=10)
    assert total.total == 120 and total.priced == 100 + 20 * 5


# Input: none
# Output: None
# Processing: Check a hit costs the search plus use_helper, and a miss costs the search plus writing it anyway.
# Changed by: Claude Code
# Date: 2026-12-16
def test_price_task_hit_and_miss():
    code = "def slug(text):\n" + "    text = text.strip()\n" * 30 + "    return text\n"
    envelope = {"ok": True, "data": {"recommendations": [
        {"id": "x:slug", "use": "slug(text) — make a slug", "license": "MIT"}], "how": "use_helper"}}
    hit, rank, scratch, library = price_task(code, envelope, "x:slug", "slugify", "python", TOOLS, 3)
    assert hit and rank == 1 and library.output < scratch.output
    miss, _, scratch2, library2 = price_task(code, envelope, "y:other", "slugify", "python", TOOLS, 3)
    assert not miss and library2.output > scratch2.output and library2.input > 0


# Input: tmp_path
# Output: None
# Processing: Check editing one function of a long file costs less through outline/read_symbol than reading the file.
# Changed by: Claude Code
# Date: 2026-12-16
def test_navigation_saves_on_a_long_file(tmp_path):
    body = "".join(f"def f{i}(x):\n    y = x + {i}\n    y = y * 2\n    y = y - 1\n    return y\n\n\n" for i in range(40))
    (tmp_path / "big.py").write_text(body)
    tasks = navigation("demo", tmp_path, TOOLS, per_project=5)
    assert len(tasks) == 5
    unknown = savings((t.scratch, t.library) for t in tasks)
    known = savings((t.scratch, t.known) for t in tasks)
    assert unknown["saved_tokens_pct"] > 30 and known["saved_priced_pct"] > unknown["saved_priced_pct"]


# Input: none
# Output: None
# Processing: Check the search-only-above-N-lines policy prices short helpers as written by hand.
# Changed by: Claude Code
# Date: 2026-12-16
def test_policy_skips_short_helpers():
    short = TaskResult("tiny", "python", False, None, Cost(output=50), Cost(input=500, output=100), lines=4)
    long = TaskResult("long", "python", True, 1, Cost(output=900), Cost(input=500, output=40), lines=60)
    report = summarise_gold([short, long])
    assert report["saved_priced_pct"] < report["search_only_above"]["15"]["saved_priced_pct"]
    assert report["search_only_above"]["15"]["tasks_searched"] == 1
