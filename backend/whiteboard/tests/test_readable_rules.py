"""Free wording of lines and files without the AI (ops/readable.py): TypeScript, React, JSX and docstrings."""

from __future__ import annotations

from backend.whiteboard.ops.readable import first_sentence, free_summary, header_purpose, rule_line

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


# Input: none
# Output: None
# Processing: Licence headers, copyright lines, shebangs, pragmas, TODOs, provenance notes and empty docstrings never become the summary.
# Changed by: Claude
# Date: 2026-12-21
def test_free_summary_skips_licences_pragmas_and_todos():
    cases = {
        "a.py": "#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n\"\"\"Rebuilds the search index.\"\"\"\nimport os\n",
        "b.py": "# Copyright 2020 Acme\n#\n# Licensed under the Apache License, Version 2.0\n\n# Loads the nightly export.\nimport os\n",
        "c.py": '"""Copyright (c) 2019 Bob.\n\nTalks to the payment API.\n"""\n',
        "d.py": '"""TODO: write docs."""\ndef go(): pass\n',
        "e.py": '""""""\ndef go(): pass\n',
        "f.js": "/**\n * @license\n * Copyright 2021 Foo\n * SPDX-License-Identifier: MIT\n */\n// Draws charts on a canvas.\nexport function draw(){}\n",
        "g.js": "'use strict';\n/* eslint-disable no-console */\n// TODO: clean this up\n//   later on\n// Logs requests.\nfunction log(){}\n",
        "h.js": "#!/usr/bin/env node\n/** @fileoverview Builds the docs site. */\nconst x = 1;\n",
        "i.js": "/*\n Modernizr 3.0.0pre (Custom Build) | MIT\n*/\nfunction f(){}\n",
        "j.py": '"""\nThis file is directly from https://x.org/appdirs.py\n\nThe license of https://x.org copied below:\n"""\nclass Appdirs:\n    """Finds per-user folders."""\n',
        "k.py": "# Copyright Joyent\n# Permission is hereby granted, free of charge\n\n# Changes from joyent/node:\n#\n# 1. no slash\n\ndef url_parse(u): pass\n",
    }
    want = {"a.py": "Rebuilds the search index.", "b.py": "Loads the nightly export.", "c.py": "Talks to the payment API.",
            "d.py": "Defines go", "e.py": "Defines go", "f.js": "Draws charts on a canvas.", "g.js": "Logs requests.",
            "h.js": "Builds the docs site.", "i.js": "Defines f", "j.py": "Finds per-user folders.", "k.py": "Defines url_parse"}
    for path, text in cases.items():
        assert free_summary(path, text) == want[path], path


# Input: none
# Output: None
# Processing: Long sentences are cut at their last whole clause (never inside brackets), "e.g." does not end a sentence, and code marks go.
# Changed by: Claude
# Date: 2026-12-21
def test_summaries_are_short_whole_clauses_without_code_marks():
    long = '"""Test-wide settings: no live network sources, and a throwaway Plovane folder instead of the person\'s own."""\n'
    assert free_summary("conftest.py", long) == "Test-wide settings: no live network sources"
    brackets = '"""Temporary display: long-running tasks (a GPU training run, the whiteboard AI building the board, a test run)."""\n'
    assert free_summary("tasks.py", brackets) == "Temporary display: long-running tasks"
    assert free_summary("d.py", '"""Formats dates, e.g. 2024-01-01, for reports."""\n') == "Formats dates, e.g. 2024-01-01, for reports."
    assert free_summary("e.py", '"""Reads ``entries.jsonl`` into :class:`Entry` via `json`."""\n') == "Reads entries.jsonl into Entry via json."
    assert all(len(first_sentence(" ".join(["word"] * n)).replace("…", "").split()) <= 15 for n in (10, 15, 16, 40))


# Input: none
# Output: None
# Processing: The repo's Input/Output/Processing header gives a sentence: the Processing, or the descriptive Output when the Processing runs long (not for tests, nor when the Output is a type); one-line headers too.
# Changed by: Claude
# Date: 2026-12-21
def test_header_prefers_a_short_processing_else_a_descriptive_output():
    short = "/*\nInput: Markdown\nOutput: Safe HTML for chat replies\nProcessing: Escapes the text, then builds HTML\n*/\n"
    assert header_purpose(short) == "Escapes the text, then builds HTML"
    long = ("/*\nInput: arrows\nOutput: One arrow per pair of visible cards, with a count\nProcessing: Each arrow end climbs up "
            "its parents until it reaches a card that is drawn at this level, so arrows land on folders.\n*/\n")
    assert free_summary("arrows.js", long) == "One arrow per pair of visible cards, with a count"
    assert not free_summary("tests/arrows.test.js", long).startswith("One arrow")
    typed = "# Input: path (str)\n# Output: dict[str, Any] keyed by the name of each file\n# Processing: Reads the file.\nimport os\n"
    assert free_summary("r.py", typed) == "Reads the file."
    inline = "// Input: b (object)  Output: string  Processing: The block's file name, as shown.\nconst f = 1;\n"
    assert header_purpose(inline) == "The block's file name, as shown."


# Input: none
# Output: None
# Processing: Files without a description are summarised from their main definition's doc, what they load, or their usage line, not "N lines of X".
# Changed by: Claude
# Date: 2026-12-21
def test_files_without_a_description_use_their_main_definition():
    js = "var s = 1000;\n\n/**\n * Parse or format the given `val`.\n * @param {String} val\n */\n\nmodule.exports = function (val) {};\n"
    assert free_summary("ms/index.js", js) == "Parse or format the given val."
    ts = "const M = {};\n\n// The message a customer gets for an order event.\nexport function render(t: string) {}\n"
    assert free_summary("templates.ts", ts) == "The message a customer gets for an order event."
    py = "import os\n\nclass Flask:\n    \"\"\"The application object.\"\"\"\n"
    assert free_summary("flask/app.py", py) == "The application object."
    loader = ("'use strict';\nif (process.env.NODE_ENV === 'production') {\n  module.exports = require('./prod.js');\n"
              "} else {\n  module.exports = require('./dev.js');\n}\n")
    assert free_summary("index.js", loader) == "Loads ./prod.js or ./dev.js, depending on NODE_ENV"
    cli = "#!/usr/bin/env node\nvar a = process.argv\nif (!a[2]) console.error('Usage: unzip-it foo.zip <dir>')\n"
    assert free_summary("pkg/cli.js", cli) == "Command line: unzip-it foo.zip <dir>"
    assert free_summary("b.ts", "const boolean = function (v: any): boolean { return !!v };\n") == "Defines boolean"
    assert free_summary("srv/__main__.py", "from srv.app import main\n\nmain()\n") == "Runs the srv package from the command line"
