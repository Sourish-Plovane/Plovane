"""Whiteboard training scripts: loss on the answer, pairs, best-of-N rows, shared sampler flags, the one-box run."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

TRAINING = Path(__file__).resolve().parents[1] / "training"
sys.path.insert(0, str(TRAINING))

PROMPT = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]


# Input: none
# Output: None
# Processing: By default an example is prompt/completion (TRL puts the loss on the completion only); --loss-on all keeps the whole chat as before.
# Changed by: Claude Code
# Date: 2026-12-25
def test_loss_is_on_the_answer_by_default() -> None:
    from train_whiteboard_lora import as_example

    chat = PROMPT + [{"role": "assistant", "content": "a"}]
    assert as_example(chat, "answer") == {"prompt": PROMPT, "completion": chat[-1:]}
    assert as_example(chat, "all") == {"messages": chat}


# Input: none
# Output: None
# Processing: More pairs per prompt are matched from the outside in, each only when the gap is big enough; one pair per prompt stays the default.
# Changed by: Claude Code
# Date: 2026-12-25
def test_more_pairs_per_prompt() -> None:
    from prefer_whiteboard import make_pairs

    checked = [{"messages": PROMPT, "answers": ["a", "b", "c", "d"], "scores": [0.1, 0.9, 0.5, 0.55]}]
    one = make_pairs(checked, min_gap=0.08)
    two = make_pairs(checked, min_gap=0.08, per_prompt=2)
    assert [(p["chosen"][0]["content"], p["rejected"][0]["content"]) for p in one] == [("b", "a")]
    assert len(two) == 1  # c (0.5) vs d (0.55) differ by less than the gap
    assert len(make_pairs(checked, min_gap=0.01, per_prompt=2)) == 2


# Input: none
# Output: None
# Processing: Best-of-N rows keep each prompt's best version as the assistant turn, above the floor only.
# Changed by: Claude Code
# Date: 2026-12-25
def test_best_rows_for_rejection_sampling() -> None:
    from prefer_whiteboard import best_rows

    checked = [{"repo": "r", "diagram": 0, "messages": PROMPT, "answers": ["a", "b"], "scores": [0.6, 0.85]},
               {"repo": "q", "diagram": 0, "messages": PROMPT, "answers": ["x"], "scores": [0.5]}]
    rows = best_rows(checked, floor=0.8)
    assert len(rows) == 1 and rows[0]["messages"][-1] == {"role": "assistant", "content": "b"}


# Input: none
# Output: None
# Processing: The vLLM sampler reads the preference script's flags (--limit-train, --samples) and ignores the rest.
# Changed by: Claude Code
# Date: 2026-12-25
def test_sampler_shares_the_preference_flags(tmp_path) -> None:
    from sample_whiteboard_vllm import adapter_rank, parse

    args = parse(["--model", "m", "--adapter", "a", "--out", "o", "--limit-train", "50", "--samples", "6",
                  "--rpo-alpha", "0.5", "--pairs-per-prompt", "2"])
    assert (args.limit, args.samples, args.temperature) == (50, 6, 0.9)
    (tmp_path / "adapter_config.json").write_text('{"r": 32}')
    assert adapter_rank(str(tmp_path)) == 32 and adapter_rank(str(tmp_path / "none")) == 16


# Input: monkeypatch (pytest.MonkeyPatch), capsys (pytest.CaptureFixture)
# Output: None
# Processing: --full asks the box to fine-tune and preference-train in one rental, with both flag sets; the box script has that mode.
# Changed by: Claude Code
# Date: 2026-12-25
def test_full_run_on_one_box(monkeypatch, capsys) -> None:
    import vast_run

    offer = {"id": 1, "gpu_name": "A100", "dph_total": 0.9, "geolocation": "US"}
    monkeypatch.setattr(vast_run, "search_offers", lambda job, **_: [offer])
    args = argparse.Namespace(job="whiteboard", gpu=None, gpu_ram=None, max_price=1.0, max_hours=3, model="M",
                              epochs="2", flags="--no-score", prefer_flags="--samples 6", score_release=None,
                              prefer_from=None, full=True, dry_run=True, yes=False)
    assert vast_run.run(args) == 0
    shown = capsys.readouterr().out
    assert '"WB_MODE": "full"' in shown and '"WB_PREFER_FLAGS": "--samples 6"' in shown
    script = (TRAINING / "whiteboard_box_setup.sh").read_text()
    assert 'elif [ "${WB_MODE:-}" = full ]' in script and "--start-metrics /root/metrics_sft.json" in script


# Input: none
# Output: None
# Processing: The authors'-diagram score rewards the drawing that matches it over a star of other boxes, and is absent without a diagram.
# Changed by: Claude Code
# Date: 2026-12-26
def test_gold_score_prefers_the_authors_drawing() -> None:
    from prefer_whiteboard import gold_score

    chart = {"nodes": {"a": {"label": "Web App"}, "b": {"label": "Auth Service"}, "c": {"label": "Postgres"}},
             "edges": [{"from": "a", "to": "b"}, {"from": "b", "to": "c"}]}
    right = 'server "Web App"\nservice "Auth Service"\ndatabase "Postgres"\n"Web App" -> "Auth Service"\n"Auth Service" -> "Postgres"'
    star = 'server "src"\nservice "docs"\nservice "tests"\n"src" -> "docs"\n"src" -> "tests"'
    assert gold_score(right, None) is None
    assert gold_score(right, chart) > 0.8 > 0.2 > gold_score(star, chart)
