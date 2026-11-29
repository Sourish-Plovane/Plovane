"""The draw prompt fits the whiteboard model: a long file list or README never crowds out the instruction."""

from __future__ import annotations

from backend.whiteboard.board_ai import MAX_DRAW_DOCS, MAX_TREE_CHARS, compact_tree, draw_prompt, fit_text


# Input: none
# Output: None
# Processing: Images and lock files are left out (counted), a crowded folder shows a few files and a count, top-level files are kept, and a huge tree stays within its budget and still ends with the instruction.
# Changed by: Claude Code
# Date: 2026-11-29
def test_file_list_is_compacted_to_fit() -> None:
    tree = (["README.md", "package.json", "package-lock.json", "logo.png"]
            + [f"src/components/Widget{i}.tsx" for i in range(40)]
            + [f"assets/figures/{i:032x}/plot.svg" for i in range(300)]
            + [f"docs/notes/2026091{i % 10}T21{i:04d}Z-mcp.md" for i in range(400)])
    listing = compact_tree(tree)
    assert "README.md" in listing and "package.json" in listing
    assert "package-lock.json" not in listing and "logo.png" not in listing and "plot.svg" not in listing
    assert "src/components/... (34 more files)" in listing
    assert "302 images, media, data and lock files not shown" in listing
    assert len(listing) < MAX_TREE_CHARS + 200
    prompt = draw_prompt("big", [f"pkg{i}/{'x' * 60}{i}.py" for i in range(2000)], "# Big\n" + "word " * 5000)
    assert len(prompt) < MAX_TREE_CHARS + MAX_DRAW_DOCS + 400 and prompt.endswith("Draw the architecture.")


# Input: none
# Output: None
# Processing: Text in Chinese, or full of digits, is cut sooner than English, since each such character costs the model about a token.
# Changed by: Claude Code
# Date: 2026-11-29
def test_readme_budget_weighs_costly_characters() -> None:
    assert fit_text("abc", 10) == "abc"
    assert len(fit_text("a" * 100, 10)) == 10
    assert len(fit_text("项目" * 50, 30)) == 10
    assert len(fit_text("2026" * 50, 30)) == 10
