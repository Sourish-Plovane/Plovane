"""Free wording of lines and files without the AI (ops/readable.py): TypeScript, React, JSX and docstrings."""

from __future__ import annotations

from backend.whiteboard.ops.readable import free_summary, rule_line

CASES = {
    '"use client"': "Mark this file to run in the browser",
    "interface EditorProps {": "Describe the shape of EditorProps",
    'const Header = (await import("@editorjs/header")).default': "Load Header from @editorjs/header only when it is needed",
    "  React.useEffect(() => {": "When the component shows (and when its inputs change), do this",
    "  }, [post])": "End; this runs again whenever post changes",
    "  }, [])": "End; this runs once, when the component first shows",
    "const [isSaving, setIsSaving] = React.useState<boolean>(false)":
        "Keep isSaving in the component's state, starting as false (setIsSaving changes it)",
    "ref.current?.destroy()": "Call ref.current.destroy",
    '      method: "PATCH",': 'method: "PATCH"',
    "<form onSubmit={handleSubmit(onSubmit)}>": "Show a form (onSubmit)",
    "{...props}": "Pass along everything in props",
    "{page.title}": "Show page.title",
    'disabled && "cursor-not-allowed opacity-60",': 'If disabled, add "cursor-not-allowed opacity-60"',
    "const AlertDialogOverlay = React.forwardRef<": "Define the AlertDialogOverlay component (it passes its ref through)",
    "export async function pay(amount) {": "Define async pay taking amount",
}


# Input: none
# Output: None
# Processing: Common TypeScript, React and JSX lines are worded by rule, for free; closing punctuation is skipped.
# Changed by: Claude Code
# Date: 2026-11-21
def test_typescript_react_and_jsx_lines_are_worded_by_rule():
    for line, words in CASES.items():
        assert rule_line(line, "typescript") == (words, "rule"), line
    assert rule_line("/>", "typescript") == (None, "skip")
    assert rule_line("  },", "typescript") == (None, "skip")
    assert rule_line('case "a":', "javascript")[1] == "rule"  # not taken for an object property


# Input: none
# Output: None
# Processing: File summaries skip docstring boilerplate, lead with the verb, and still work on syntax this Python cannot parse.
# Changed by: Claude Code
# Date: 2026-11-21
def test_free_file_summaries_read_like_sentences():
    doc = '"""\n    flaskbb.forum.views\n    ~~~~~~~~~~~~~~~~~~~\n\n    This module handles the forum logic.\n\n    :copyright: (c) 2014\n"""\n'
    assert free_summary("flaskbb/forum/views.py", doc + "import os\n") == "Handles the forum logic."
    assert free_summary("app/__init__.py", "from .core import App, run\n") == "Sets up the app package and exposes App and run"
    assert free_summary("app/settings.py", "DEBUG = True\nPORT = 80\n") == "Settings: DEBUG and PORT"
    newer = "def first[T](items: list[T]) -> T:\n    return items[0]\n\ndef last(items):\n    return items[-1]\n"
    assert free_summary("app/util.py", newer) == "Defines first and last"


# Input: none
# Output: None
# Processing: A file's Input/Output/Processing header gives its summary, but only when it is the comment at the top.
# Changed by: Claude Code
# Date: 2026-12-21
def test_free_summary_reads_the_file_header():
    py = "# Input: x\n# Output: y\n# Processing: Adds two numbers and\n#   returns the total\n# Date: 2026\nimport os\n"
    assert free_summary("a.py", py) == "Adds two numbers and returns the total"
    js = "/*\nInput: a\nOutput: b\nProcessing: Draws the map\nChanged by: X\n*/\n(() => {\n/** Processing: inner */\n})()\n"
    assert free_summary("b.js", js) == "Draws the map"
    html = "<!doctype html>\n<!--\nInput: none\nOutput: The contact page\n-->\n<html></html>\n"
    assert free_summary("c.html", html) == "The contact page"
    late = "const x = 1;\n/* Processing: not the file's header */\n"
    assert "not the file" not in free_summary("d.js", late)
    assert free_summary("e.py", '"""Handles the forum."""\nimport os\n') == "Handles the forum."
