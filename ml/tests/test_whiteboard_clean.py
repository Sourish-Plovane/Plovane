"""Tests for the whiteboard training-data cleaner (ml/whiteboard_data/clean.py)."""

from __future__ import annotations

import json

from ml.whiteboard_data import clean


# Input: text (str)
# Output: int
# Processing: A cheap stand-in token counter (one token per four characters) so tests need no tokenizer.
# Changed by: Claude Code
# Date: 2026-12-25
def count(text: str) -> int:
    return len(text) // 4


# Input: repo (str), labels (list[str]), edges (list[tuple]), split (str), extra (dict | None)
# Output: dict
# Processing: A harvested-style example row with a chart built from labels (ids n0, n1...) and edges between indexes.
# Changed by: Claude Code
# Date: 2026-12-25
def example(repo: str, labels: list[str], edges: list[tuple], split: str = "train", extra: dict | None = None) -> dict:
    nodes = {f"n{i}": {"label": label, "shape": "box", "group": None} for i, label in enumerate(labels)}
    chart = {"direction": "LR", "nodes": nodes, "groups": {},
             "edges": [{"from": f"n{e[0]}", "to": f"n{e[1]}", "label": e[2] if len(e) > 2 else "", "style": "arrow",
                        "both": False} for e in edges]}
    tree = ["src/web/app.tsx", "src/api/server.py", "src/worker/jobs.py", "docker-compose.yml", "src/billing/stripe.py"]
    row = {"repo": repo, "commit": "abc", "license": "mit", "language": "Python", "stars": 5, "diagram": 1,
           "split": split, "tree": tree, "readme": f"# {repo}\nA web app, an API server, a worker, Postgres and Redis.",
           "target": "", "chart": chart}
    return {**row, **(extra or {})}


GOOD = ["Web App", "API Server", "Worker", "Postgres", "Redis"]
GOOD_EDGES = [(0, 1, "REST"), (1, 3), (1, 4), (2, 4), (2, 3)]


# Input: rows (list[dict])
# Output: tuple[list, list, dict]
# Processing: Run the cleaner on rows with the stand-in counter.
# Changed by: Claude Code
# Date: 2026-12-25
def run(rows: list[dict]) -> tuple[list, list, dict]:
    return clean.clean([clean.to_record(r) for r in rows], count=count)


# Input: none
# Output: None
# Processing: Emoji, icons, HTML, markdown, quotes and literal newlines come out; the name before a detail separator stays.
# Changed by: Claude Code
# Date: 2026-12-25
def test_normalise_label_strips_noise() -> None:
    assert clean.normalise_label("🤖 Planner")[0] == "Planner"
    assert clean.normalise_label("fa:fa-database **Postgres**")[0] == "Postgres"
    assert clean.normalise_label("UI Layer\\nLogin/Register Page")[0] == "UI Layer"
    assert clean.normalise_label("Task core · Leases · Retries")[0] == "Task core"
    assert clean.normalise_label('say "hi" &amp; <b>go</b>')[0] == "say hi go"
    assert clean.normalise_label("[Docs](http://x.y) site")[0] == "Docs site"
    assert clean.normalise_label("0 · Orient new · resume")[0] == "0. Orient new"
    assert clean.is_step(clean.normalise_label("3 · Recommend stack")[0])


# Input: none
# Output: None
# Processing: A long label loses its parenthetical, then is cut at a word boundary within the limit.
# Changed by: Claude Code
# Date: 2026-12-25
def test_normalise_label_shortens() -> None:
    label, fixes = clean.normalise_label("app.py (Flask Server & Route Handlers)")
    assert label == "app.py" and "paren" in fixes
    label, fixes = clean.normalise_label("Render engine headless Chrome Canvas WebGL effect packs and more")
    assert len(label) <= clean.MAX_LABEL and "truncated" in fixes and not label.endswith(" ")
    assert clean.normalise_label("(x)")[0] == "(x)"


# Input: none
# Output: None
# Processing: Steps (numbered, questions, verb-first, start/end) are told from parts; scripts from Latin labels.
# Changed by: Claude Code
# Date: 2026-12-25
def test_step_and_script_detection() -> None:
    assert clean.is_step("1. Pydantic validation") and clean.is_step("Match found?") and clean.is_step("Done")
    assert clean.is_step("Fetch user from DB") and not clean.is_step("API Gateway") and not clean.is_step("Redis")
    assert clean.non_latin("结构切片") and not clean.non_latin("Café API") and not clean.non_latin("BM25 + Vector")


# Input: none
# Output: None
# Processing: A clean parts diagram is kept, its target rewritten as /sketch lines, and the chat row matches prepare.py's shape.
# Changed by: Claude Code
# Date: 2026-12-25
def test_good_example_kept() -> None:
    kept, dropped, stats = run([example("a/good", ["🌐 Web App", *GOOD[1:]], GOOD_EDGES)])
    assert not dropped and len(kept) == 1
    target = kept[0]["target"].splitlines()
    assert 'service "Web App"' in target and '"Web App" -> "API Server" "REST"' in target
    assert [m["role"] for m in kept[0]["messages"]] == ["system", "user", "assistant"]
    assert kept[0]["messages"][2]["content"] == kept[0]["target"] and stats["label_fixes"]["emoji"] == 1


# Input: none
# Output: None
# Processing: Each bad kind of example is dropped with the right first reason.
# Changed by: Claude Code
# Date: 2026-12-25
def test_drop_reasons() -> None:
    cases = {
        "a/dup": example("a/dup", ["Web App", "API Server", "API Server", "Postgres"], [(0, 1), (1, 3), (0, 2)]),
        "a/few": example("a/few", ["Web App", "🚀"], [(0, 1)]),
        "a/process": example("a/process", ["1. Load file", "2. Parse rows", "Valid?", "Save to DB", "Done"],
                             [(0, 1), (1, 2), (2, 3), (3, 4)]),
        "a/foreign": example("a/foreign", ["浏览器", "服务器", "数据库", "API Server"], [(0, 1), (1, 2), (3, 2)]),
        "a/isolated": example("a/isolated", GOOD, [(0, 1)]),
        "a/noarrows": example("a/noarrows", GOOD, []),
        "a/ungrounded": example("a/ungrounded", ["Mercury", "Venus", "Jupiter", "Saturn"], [(0, 1), (1, 2), (2, 3)]),
        "a/prose": example("a/prose", ["x" * 3 + " word" * 20, "y" * 3 + " word" * 20, "Worker", "Postgres"],
                           [(0, 1), (1, 2), (2, 3)]),
    }
    kept, dropped, _ = run(list(cases.values()))
    reasons = {r["repo"]: r["drop_reasons"][0] for r in dropped}
    assert not kept
    assert reasons == {"a/dup": "duplicate_label", "a/few": "too_few_nodes", "a/process": "process",
                       "a/foreign": "non_english", "a/isolated": "isolated_majority", "a/noarrows": "no_arrows",
                       "a/ungrounded": "ungrounded", "a/prose": "description_boxes"}


# Input: none
# Output: None
# Processing: An example whose chat is over max_length tokens is dropped as too_long (its answer would be cut off).
# Changed by: Claude Code
# Date: 2026-12-25
def test_too_long() -> None:
    records = [clean.to_record(example("a/long", GOOD, GOOD_EDGES))]
    kept, dropped, _ = clean.clean(records, max_length=50, count=count)
    assert not kept and dropped[0]["drop_reasons"] == ["too_long"]


# Input: none
# Output: None
# Processing: A train copy of an eval diagram is dropped as a leak; the eval copy stays in eval; splits never change.
# Changed by: Claude Code
# Date: 2026-12-25
def test_leak_dropped_on_train_side_only() -> None:
    rows = [example("fork/copy", GOOD, GOOD_EDGES, "train", {"stars": 999}), example("orig/proj", GOOD, GOOD_EDGES, "eval"),
            example("other/proj", GOOD, GOOD_EDGES, "train", {"stars": 1})]
    kept, dropped, stats = run(rows)
    assert [(r["repo"], r["split"]) for r in kept] == [("orig/proj", "eval")]
    assert {r["repo"]: r["drop_reasons"][0] for r in dropped} == {"fork/copy": "leak_eval_copy",
                                                                   "other/proj": "leak_eval_copy"}
    assert all(r["split"] == "train" for r in dropped) and stats["kept"]["eval"] == 1


# Input: none
# Output: None
# Processing: Within one split the copy with more stars is kept, whatever the file order.
# Changed by: Claude Code
# Date: 2026-12-25
def test_same_split_duplicate_is_deterministic() -> None:
    a = example("x/low", GOOD, GOOD_EDGES, "train", {"stars": 1})
    b = example("y/high", GOOD, GOOD_EDGES, "train", {"stars": 50})
    for rows in ([a, b], [b, a]):
        kept, dropped, _ = run([dict(r) for r in rows])
        assert [r["repo"] for r in kept] == ["y/high"] and dropped[0]["drop_reasons"] == ["duplicate"]


# Input: none
# Output: None
# Processing: An emoji-only box with a meaningless id is removed with its arrows; one named by its id keeps the id.
# Changed by: Claude Code
# Date: 2026-12-25
def test_empty_label_repair() -> None:
    row = example("a/empty", [*GOOD, "🔥"], [*GOOD_EDGES, (5, 1)])
    kept, _, _ = run([row])
    assert "🔥" not in kept[0]["target"] and '""' not in kept[0]["target"]
    row = example("a/named", GOOD, GOOD_EDGES)
    row["chart"]["nodes"]["Stripe_API"] = {"label": "💳", "shape": "box", "group": None}
    row["chart"]["edges"].append({"from": "n1", "to": "Stripe_API", "label": "", "style": "arrow", "both": False})
    kept, _, _ = run([row])
    assert '"API Server" -> "Stripe API"' in kept[0]["target"]


# Input: tmp_path (Path)
# Output: None
# Processing: Chat-format input: a dangling arrow is caught; write() puts kept, dropped, chat and report files per split.
# Changed by: Claude Code
# Date: 2026-12-25
def test_chat_input_and_files(tmp_path) -> None:
    user = "Project: a/b\n\nFiles:\nsrc/api/server.py\nsrc/web/app.tsx\n\nREADME:\nAn API server and a web app.\n\nDraw the architecture."
    good = 'service "Web App"\nservice "API Server"\ndatabase "Postgres"\n"Web App" -> "API Server"\n"API Server" -> "Postgres"'
    bad = good + '\n"API Server" -> "Ghost"'
    rows = [{"repo": repo, "diagram": 1, "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": user},
                                                      {"role": "assistant", "content": text}]}
            for repo, text in (("a/b", good), ("c/d", bad))]
    src = tmp_path / "in.jsonl"
    src.write_text("".join(json.dumps(r) + "\n" for r in rows))
    kept, dropped, stats = clean.clean(clean.load(src, "eval"), count=count)
    assert [r["repo"] for r in kept] == ["a/b"] and dropped[0]["drop_reasons"][0] == "dangling_arrow"
    report = clean.write(kept, dropped, stats, tmp_path / "out")
    assert {p.name for p in (tmp_path / "out").iterdir()} == {"eval_kept.jsonl", "eval_dropped.jsonl", "sft_eval.jsonl",
                                                              "report.json"}
    assert report["eval_dropped"][0]["repo"] == "c/d" and report["kept"] == {"eval": 1}
    sft = json.loads((tmp_path / "out" / "sft_eval.jsonl").read_text())
    assert sft["messages"][2]["content"] == good


# Input: none
# Output: None
# Processing: Token counting in ChatML adds the template's tokens to the prompt and the answer.
# Changed by: Claude Code
# Date: 2026-12-25
def test_chat_tokens() -> None:
    msgs = [{"role": "system", "content": "a" * 40}, {"role": "user", "content": "b" * 40},
            {"role": "assistant", "content": "c" * 40}]
    total, prompt = clean.chat_tokens(msgs, count)
    assert prompt > 20 and total == prompt + count("c" * 40 + "<|im_end|>\n")


# Input: none
# Output: None
# Processing: One diagram is kept per repository and split, the most grounded; the others are dropped with a reason and counted.
# Changed by: Claude Code
# Date: 2026-12-26
def test_one_per_repo() -> None:
    from collections import Counter

    rows = [{"repo": "a/x", "split": "train", "grounded": 0.6, "target": '"A" -> "B"'},
            {"repo": "a/x", "split": "train", "grounded": 0.9, "target": '"A" -> "B"'},
            {"repo": "a/x", "split": "eval", "grounded": 0.5, "target": ""},
            {"repo": "b/y", "split": "train", "grounded": 0.4, "target": ""}]
    stats = {"drop_reason": Counter(), "kept": Counter(train=3, eval=1), "dropped": Counter()}
    kept, dropped = clean.one_per_repo(rows, [], stats)
    assert [r["grounded"] for r in kept] == [0.9, 0.5, 0.4]
    assert dropped == [rows[0]] and dropped[0]["drop_reasons"] == ["same_repo_other_view"]
    assert stats["kept"]["train"] == 2 and stats["dropped"]["train"] == 1
