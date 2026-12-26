"""Tests for the whiteboard data harvester and eval scoring (no network)."""

from __future__ import annotations

from backend.whiteboard.mermaid import parse
from ml.whiteboard_data.evaluate import match, similarity
from ml.whiteboard_data.harvest import Leakage, doc_paths, find_diagrams, grounding, normalise, split_of, strip_diagrams, words


# Input: none
# Output: None
# Processing: Names and paths split into the same lowercase words, whatever their casing style.
# Changed by: Claude Code
# Date: 2026-11-26
def test_words_split_every_naming_style() -> None:
    assert words("src/PaymentService/stripe_client.py") >= {"src", "payment", "service", "stripe", "client"}
    assert words("API (FastAPI)") >= {"api", "fast"}


# Input: none
# Output: None
# Processing: Grounding is the share of diagram boxes named in the file tree.
# Changed by: Claude Code
# Date: 2026-11-26
def test_grounding() -> None:
    chart = parse("flowchart LR\n W[Web app] --> A[Payments API] --> D[(Postgres)] --> X[Mystery]")
    assert grounding(chart, ["web/app.tsx", "api/payments.py"]) == 0.5


# Input: none
# Output: None
# Processing: The train/eval split is fixed by the repository name and holds out roughly one in five.
# Changed by: Claude Code
# Date: 2026-11-26
def test_split_is_stable_and_about_one_in_five() -> None:
    names = [f"owner/repo{i}" for i in range(500)]
    assert [split_of(n) for n in names] == [split_of(n) for n in names]
    held = sum(split_of(n) == "eval" for n in names)
    assert 60 <= held <= 140


# Input: none
# Output: None
# Processing: Part names match by shared words (emoji and casing ignored), one-to-one, best pairs first.
# Changed by: Claude Code
# Date: 2026-12-25
def test_similarity_and_matching() -> None:
    assert similarity("🐘 PostgreSQL", "postgresql database") == 1.0
    assert similarity("Checkout API", "checkout service") == 0.75
    assert similarity("Web front end", "Stripe") == 0.0
    reference = {"W": "Web app", "A": "Checkout API", "D": "PostgreSQL"}
    drawn = {"web": "shop web app", "api": "checkout API", "db": "order database (postgresql)", "x": "stripe"}
    assert match(reference, drawn) == {"W": "web", "A": "api", "D": "db"}


# Input: none
# Output: None
# Processing: Names written in another style still match: camel/snake case, plurals, -er/-ing, abbreviations (db, k8s), file paths, product kinds, short names, Chinese.
# Changed by: Claude Code
# Date: 2026-12-25
def test_similarity_reads_every_naming_style() -> None:
    assert similarity("user_service", "UserService") == 1.0
    assert similarity("Users", "user") == 1.0 and similarity("Categories", "category") == 1.0
    assert similarity("Customer profiler", "Customer profiling") == 1.0
    assert similarity("DB", "Database") == 1.0 and similarity("k8s cluster", "Kubernetes cluster") == 1.0
    assert similarity("src/api/routes.py", "API routes") > 0.9
    assert similarity("FastAPI", "fastapi") == 1.0 and similarity("Fast API", "FastAPI") == 1.0
    assert similarity("Next.js", "nextjs") == 1.0
    assert similarity("Database", "PostgreSQL") >= 0.5
    assert similarity("HR", "hr") == 1.0  # too short for words, still the same name
    assert similarity("用户可写目录", "用户目录") >= 0.5 and similarity("用户可写目录", "桌面快捷方式") == 0.0


# Input: none
# Output: None
# Processing: Names that only share a filler or everyday word, or a few letters inside a longer word, no longer count as the same box.
# Changed by: Claude Code
# Date: 2026-12-25
def test_similarity_does_not_overcredit() -> None:
    assert similarity("Auth Service", "Payment Service") < 0.5
    assert similarity("Service", "Auth Service") < 0.5
    assert similarity("Redis Cluster Distributed Cache", "SQLite Cache") < 0.5
    assert similarity("Site 3", "Publisher Website") == 0.0  # "site" inside "website"
    assert similarity("Loads active feature, dependencies, and sourcerefs", "End") == 0.0  # "end" inside "dependencies"
    assert similarity("PUT /api/campaign/:id Update campaign", "Express API") < 0.5


# Input: none
# Output: None
# Processing: One-shot /sketch answers are scored offline against the diagram; prose lines count as bad lines; arrows count either way round, with precision and same-way recall beside.
# Changed by: Claude Code
# Date: 2026-12-25
def test_score_sketch() -> None:
    from ml.whiteboard_data.evaluate import score_sketch

    chart = parse('flowchart LR\n W[Web app] --> A[Checkout API] --> D[(PostgreSQL)]\n A --> S{{Stripe}}')
    answer = ('Here is the board:\nservice "Web app"\nservice "Checkout API"\ndatabase "Postgres DB"\n'
              '"Web app" -> "Checkout API" "sends cart"\n"Stripe" -> "Checkout API" "webhook"\n"Web app" -> "Stripe"')
    got = score_sketch(answer, chart)
    assert got["bad_lines"] == 1 and got["reference_parts"] == 4
    # "Postgres DB" counts as PostgreSQL; the API -> database arrow was not drawn; Stripe is drawn the other way round.
    assert got["parts_recall"] == 1.0 and got["arrow_recall"] == round(2 / 3, 3)
    assert got["arrow_recall_directed"] == round(1 / 3, 3) and got["arrow_precision"] == round(2 / 3, 3)


# Input: none
# Output: None
# Processing: An arrow still counts when the drawing merges two diagram boxes into one, but one drawn arrow answers one diagram arrow; repeats and self-loops are dropped; a diagram drawn both ways is one arrow.
# Changed by: Claude Code
# Date: 2026-12-25
def test_arrows_match_merged_boxes_once() -> None:
    from ml.whiteboard_data.evaluate import reference_edges, score_sketch

    chart = parse("flowchart LR\n U[Users API] --> D[(Postgres)]\n O[Orders API] --> D\n D --> U")
    assert len(reference_edges(chart)) == 2
    merged = score_sketch('service "Users API"\nservice "Orders API"\ndatabase "DB"\n"Users API" -> "DB"\n'
                          '"Users API" -> "DB"\n"DB" -> "DB"', chart)
    assert merged["arrow_recall"] == 0.5 and merged["drawn_arrows"] == 1 and merged["arrow_precision"] == 1.0


# Input: none
# Output: None
# Processing: The score tells diagrams apart: a diagram against itself scores 1, a reworded copy (other casing, abbreviations, plurals, arrows reversed) stays high, another project's diagram scores near 0.
# Changed by: Claude Code
# Date: 2026-12-25
def test_score_sketch_is_discriminative() -> None:
    from ml.whiteboard_data.check import chart_sketch
    from ml.whiteboard_data.evaluate import score_sketch

    shop = parse("flowchart LR\n U((Customer)) --> W[Shop web app] --> A[Checkout API] --> D[(PostgreSQL database)]\n"
                 " A --> S[Stripe payments]\n A --> Q[[Order events queue]] --> M[Email notifier]")
    game = parse("flowchart LR\n I[Keyboard input] --> L[Game loop] --> R[Pygame renderer]\n L --> P[Physics engine]\n"
                 " L --> H[(High score file)]")
    same = score_sketch(chart_sketch(shop), shop)
    assert same["parts_f1"] == 1.0 and same["arrow_recall"] == 1.0 and same["arrow_precision"] == 1.0
    reworded = ('service "customers"\nservice "ShopWebApp"\nservice "checkout_api"\ndatabase "Postgres DB"\n'
                'service "STRIPE PAYMENT"\nqueue "order event queues"\nservice "Email notifier service"\n'
                '"customers" -> "ShopWebApp"\n"checkout_api" -> "ShopWebApp"\n"checkout_api" -> "Postgres DB"\n'
                '"checkout_api" -> "STRIPE PAYMENT"\n"order event queues" -> "checkout_api"\n'
                '"order event queues" -> "Email notifier service"')
    again = score_sketch(reworded, shop)
    assert again["parts_f1"] == 1.0 and again["arrow_recall"] == 1.0 and again["arrow_recall_directed"] < 1.0
    other = score_sketch(chart_sketch(game), shop)
    assert other["parts_f1"] < 0.2 and other["arrow_recall"] == 0.0


# Input: tmp_path, monkeypatch
# Output: None
# Processing: prepare writes chat rows (system, user with tree and README, assistant with plain sketch lines) split by repository.
# Changed by: Claude Code
# Date: 2026-11-26
def test_prepare_writes_chat_rows(tmp_path, monkeypatch) -> None:
    import json

    from ml.whiteboard_data import prepare

    examples = tmp_path / "examples.jsonl"
    rows = [{"repo": "a/b", "diagram": 1, "split": "train", "tree": ["app.py"], "readme": "# B",
             "target": 'service "🧑 User"\n"🧑 User" -> "API"'},
            {"repo": "c/d", "diagram": 1, "split": "eval", "tree": ["x.ts"], "readme": "# D", "target": 'service "X"'}]
    examples.write_text("\n".join(json.dumps(r) for r in rows))
    monkeypatch.setattr(prepare, "EXAMPLES", examples)
    monkeypatch.setattr(prepare, "TRAIN", tmp_path / "train.jsonl")
    monkeypatch.setattr(prepare, "EVAL", tmp_path / "eval.jsonl")
    assert prepare.main() == {"train": 1, "eval": 1}
    row = json.loads((tmp_path / "train.jsonl").read_text())
    assert [m["role"] for m in row["messages"]] == ["system", "user", "assistant"]
    assert "app.py" in row["messages"][1]["content"]
    assert row["messages"][2]["content"] == 'service "User"\n"User" -> "API"'


# Input: none
# Output: None
# Processing: The whiteboard GPU job runs its own setup script, asks for a 24 GB card, ships the adapter as a release asset, and carries no secret.
# Changed by: Claude Code
# Date: 2026-11-26
def test_vast_whiteboard_job() -> None:
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from ml.training import vast_run

    script = vast_run.build_onstart("run1", max_hours=2, job="whiteboard")
    assert "bash ml/training/whiteboard_box_setup.sh" in script and "timeout 7200 " in script
    assert "whiteboard_lora_adapter.tar.gz" in script and "${GH_TOKEN}" in script and "ghp_" not in script
    assert vast_run.JOBS["whiteboard"]["gpu_ram"] >= 24000
    assert "gpu_box_setup.sh" in vast_run.build_onstart("run1", max_hours=2)  # the Stage 2 job is unchanged


# Input: none
# Output: None
# Processing: Diagrams are found in every fence style, after front matter and init lines, and stripped from the input text.
# Changed by: Claude Code
# Date: 2026-12-25
def test_find_diagrams_reads_every_fence() -> None:
    text = ("# App\n```mermaid\n---\ntitle: Parts\n---\n%%{init: {'theme': 'dark'}}%%\ngraph LR\n A[Web] ---> B[API]\n```\n"
            "~~~mermaid\nflowchart TD\n subgraph S[Server]\n C[Api] --> D[(Db)]\n end\n~~~\n"
            "<pre class=\"mermaid\">\nflowchart LR\n X[Ui] --&gt; Y[Core]\n</pre>\n"
            "```mermaid\nsequenceDiagram\n A->>B: hi\n```\n")
    found = find_diagrams(text)
    assert [d.splitlines()[0] for d in found] == ["graph LR", "flowchart TD", "flowchart LR"]
    assert "-->" in found[0] and "--->" not in found[0] and "--> Y" in found[2]
    assert parse(found[0])["edges"][0]["to"] == "B"
    assert "graph LR" not in strip_diagrams(text) and strip_diagrams(text).count("(diagram removed)") == 4
    assert normalise("%% note\nflowchart LR\n a -..-> b").splitlines() == ["flowchart LR", " a -.-> b"]


# Input: none
# Output: None
# Processing: The README and architecture docs are picked from the tree; translations, tests and vendored files are not.
# Changed by: Claude Code
# Date: 2026-12-25
def test_doc_paths() -> None:
    tree = ["README.md", "README_zh-CN.md", "docs/architecture.md", "docs/usage.md", "ARCHITECTURE.md",
            "node_modules/x/README.md", "tests/README.md", "src/app.py", "CHANGELOG.md"]
    readme, others = doc_paths(tree)
    assert readme == "README.md"
    assert set(others[:2]) == {"ARCHITECTURE.md", "docs/architecture.md"} and "docs/usage.md" in others
    assert not {"README_zh-CN.md", "node_modules/x/README.md", "tests/README.md", "CHANGELOG.md"} & set(others)


# Input: none
# Output: None
# Processing: A new repository is refused when it repeats a collected picture or near-copies a collected file tree.
# Changed by: Claude Code
# Date: 2026-12-25
def test_leakage_spots_copies() -> None:
    tree = [f"src/mod{i}.py" for i in range(20)]
    leakage = Leakage([{"repo": "a/orig", "target": "box web", "tree": tree}])
    assert leakage.copy_of([{"repo": "b/other", "target": "box web", "tree": ["x.py"]}]) == "a/orig"
    assert leakage.copy_of([{"repo": "c/clone", "target": "box new", "tree": tree + ["extra.py"]}]) == "a/orig"
    assert leakage.copy_of([{"repo": "d/fresh", "target": "box api", "tree": [f"lib/f{i}.go" for i in range(20)]}]) is None
