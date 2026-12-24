"""The AI's drawing is cleaned before it goes on the whiteboard: clean names, one block per part, no made-up parts."""

from __future__ import annotations

from pathlib import Path

from backend.whiteboard.sketch_tidy import clean, clean_label, tidy_lines


# Input: None
# Output: None
# Processing: Names lose emoji, Markdown and escaped line breaks, and long ones are cut at their own break.
# Changed by: Claude Code
# Date: 2026-12-14
def test_names_are_clean_and_short() -> None:
    assert clean("🐘 PostgreSQL 16") == "PostgreSQL 16"
    assert clean("**API Gateway**") == "API Gateway"
    assert clean("`auth.Checker`") == "auth.Checker"
    assert clean("workingSet\\nMemTable") == "workingSet MemTable"
    assert clean("HTTP boundary Fiber handlers + middleware (Go 1.22, port 8080)") == "HTTP boundary Fiber handlers + middleware"
    assert clean("angular-hub Public Portal Angular 20 | Port: 4600") == "angular-hub Public Portal Angular 20"
    assert len(clean("a very long description of a component that keeps on going and going")) <= 48
    assert clean_label("**POST /orders** with the user's whole basket and more") == "POST /orders with the user's"


# Input: None
# Output: None
# Processing: Two spellings of one part become one block, and arrows to it, repeats and self-arrows are tidied.
# Changed by: Claude Code
# Date: 2026-12-14
def test_spellings_of_one_part_merge() -> None:
    lines, info = tidy_lines(['service "Session Manager", "SessionManager"',
                              '"User" -> "Session Manager" "**logs in**"',
                              '"User" -> "session-manager"',
                              '"Session Manager" -> "SessionManager"'])
    assert lines == ['service "Session Manager"', '"User" -> "Session Manager" "logs in"']
    assert info["dropped"] == []


# Input: None
# Output: None
# Processing: An unlabelled arrow's quoted target is not read as a label, so two arrows from one part both stay.
# Changed by: Claude Code
# Date: 2026-12-14
def test_unlabelled_arrows_from_one_part_all_stay() -> None:
    lines, _ = tidy_lines(['"API" -> "Redis"', '"API" -> "Postgres"', 'web, api -> db "reads"'])
    assert lines == ['"API" -> "Redis"', '"API" -> "Postgres"', '"web", "API" -> "db" "reads"']  # "api" is "API"


# Input: tmp_path (Path)
# Output: None
# Processing: A part the project never mentions is dropped with its arrows; real parts and people stay.
# Changed by: Claude Code
# Date: 2026-12-14
def test_parts_the_project_never_mentions_are_dropped(tmp_path: Path) -> None:
    (tmp_path / "api").mkdir()
    (tmp_path / "api" / "server.py").write_text("import redis\n\ndef orders():\n    return redis.Redis()\n")
    (tmp_path / "README.md").write_text("# Shop\nAn orders API.\n")
    lines, info = tidy_lines(['service "Orders API"', 'database "Redis"', 'external "Kafka Cluster"',
                              '"User" -> "Orders API"', '"Orders API" -> "Redis"', '"Orders API" -> "Kafka Cluster"'],
                             tmp_path)
    assert info["dropped"] == ["Kafka Cluster"]
    assert lines == ['service "Orders API"', 'database "Redis"', '"User" -> "Orders API"', '"Orders API" -> "Redis"']


# Input: tmp_path (Path)
# Output: None
# Processing: Names of blocks already on the whiteboard are kept exactly, so a redraw can point at them.
# Changed by: Claude Code
# Date: 2026-12-14
def test_existing_block_names_are_kept(tmp_path: Path) -> None:
    lines, _ = tidy_lines(['"⚡ Cache" -> "**Web**"', "remove ⚡ Cache"], None, existing=["⚡ Cache"])
    assert lines == ['"⚡ Cache" -> "Web"', "remove ⚡ Cache"]


# Input: None
# Output: None
# Processing: A box declared with detail and named without it in an arrow (or the other way round) is one block, so the arrow is not refused.
# Changed by: Claude Code
# Date: 2026-12-14
def test_a_short_mention_finds_the_detailed_name() -> None:
    lines, _ = tidy_lines(['service "Orders API (Flask, port 5000)", "Web"', '"Web" -> "Orders API" "POST /orders"',
                           'database "Postgres"', '"Orders API" -> "Postgres (orders table)"'])
    assert lines == ['service "Orders API (Flask, port 5000)", "Web"', '"Web" -> "Orders API (Flask, port 5000)" "POST /orders"',
                     'database "Postgres"', '"Orders API (Flask, port 5000)" -> "Postgres"']
