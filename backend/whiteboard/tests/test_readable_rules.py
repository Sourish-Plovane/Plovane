"""Free wording of lines and files without the AI (ops/readable.py): TypeScript, React, JSX and docstrings."""

from __future__ import annotations

import json
import re

from backend.whiteboard.ops.readable import (echoes_name, exports_summary, first_sentence, free_summary, header_purpose,
                                             name_phrase, names_phrase, rule_line)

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
    assert free_summary("app/util.py", newer) == "Helpers for app: first and last"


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
            "h.js": "Builds the docs site.", "i.js": "Defines f", "j.py": "Finds per-user folders.", "k.py": "Parses URL"}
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


# Input: none
# Output: None
# Processing: A silent file's main name or names become a verb-object sentence, abbreviations spelled out and acronyms in capitals.
# Changed by: Claude
# Date: 2026-12-21
def test_silent_files_are_worded_from_their_names():
    assert name_phrase("escapeStringRegexp") == "Escapes string regular expression"
    assert name_phrase("parse_json_config") == "Parses JSON config"
    assert name_phrase("JsonParser") == "Parses JSON"
    assert name_phrase("isPlainObject") == "Checks if something is plain object"
    assert name_phrase("send") == "" and name_phrase("field_set") == "" and name_phrase("Widget") == ""
    assert names_phrase(["get_config", "get_paths", "load_plugins", "Thing"]) == "Gets config and paths; loads plugins"
    assert names_phrase(["Thing", "Other", "get_config"]) == ""
    js = "module.exports = function escapeStringRegexp(s) {\n  return s.replace(/x/g, '\\\\$&');\n};\n"
    assert free_summary("escape-string-regexp/index.js", js) == "Escapes string regular expression"
    assert free_summary("app/loaders.py", "def load_users(p):\n    pass\n\ndef load_orders(p):\n    pass\n") == "Loads users and orders"
    assert free_summary("a.py", '"""Wrapper for app dirs."""\n') == "Wrapper for app directories."
    generated = "# DO NOT EDIT! This file was generated by a tool,\n# with extension for dataclasses.\n\nclass Address:\n    pass\n"
    assert free_summary("sarif/_x.py", generated) == "Defines Address"


# Input: none
# Output: None
# Processing: Silent files are named by their kind: tests, conftest, .d.ts declarations, development builds, helper grab bags, re-exporting index files and CLI tools.
# Changed by: Claude
# Date: 2026-12-21
def test_silent_files_are_named_by_their_kind():
    assert free_summary("pkg/tests/test_payment_flow.py", "def test_ok():\n    assert 1\n") == "Tests for payment flow"
    assert free_summary("src/cart.test.ts", "it('adds', () => {});\n") == "Tests for cart"
    assert free_summary("pkg/conftest.py", "import pytest\n") == "Shared pytest fixtures for the pkg tests"
    assert free_summary("node_modules/@types/lodash/index.d.ts", "export function chunk(a: any[]): any[];\n") == \
        "Type declarations for lodash"
    assert free_summary("dist/vue.min.js", "var a=1;\n").startswith("Minified build of vue")
    utils = "def slug(s):\n    pass\n\ndef words(s):\n    pass\n"
    assert free_summary("site/shop/utils.py", utils) == "Helpers for shop: slug and words"
    index = "export { a } from './a';\nexport { b } from './b';\n"
    assert free_summary("src/index.ts", index) == "Entry point that re-exports ./a and ./b"
    cli = 'import argparse\nparser = argparse.ArgumentParser(description="Rebuild the search index.")\n'
    assert free_summary("tools/reindex.py", cli) == "Command-line tool to rebuild the search index"
    commander = "const { program } = require('commander');\nprogram.description('Converts images to WebP');\n"
    assert free_summary("bin/conv.js", commander) == "Command-line tool that converts images to WebP"


# Input: none
# Output: None
# Processing: A silent file takes its package's words (package.json description for its main entry or build, __init__ docstring) only when it has no names of its own.
# Changed by: Claude
# Date: 2026-12-22
def test_silent_files_use_their_package_description(tmp_path):
    pkg = tmp_path / "node_modules" / "ms"
    pkg.mkdir(parents=True)
    (pkg / "package.json").write_text(json.dumps({"name": "ms", "description": "Tiny millisecond conversion utility",
                                                  "main": "./index"}))
    main = "var s = 1000;\n/** Parse or format the given val. */\nmodule.exports = function (val) {};\n"
    assert free_summary("node_modules/ms/index.js", main, str(tmp_path)) == "Tiny millisecond conversion utility"
    assert free_summary("node_modules/ms/cjs/ms.development.js", "var a;\n", str(tmp_path)) == \
        "Development build of ms: Tiny millisecond conversion utility"
    assert free_summary("node_modules/ms/other.js", "var a = 1;\n", str(tmp_path)) == \
        "Part of ms: Tiny millisecond conversion utility"
    py = tmp_path / "shop"
    py.mkdir()
    (py / "__init__.py").write_text('"""The shop package: carts, orders and payments."""\n')
    assert free_summary("shop/models.py", "class Cart:\n    pass\n\nclass Order:\n    pass\n", str(tmp_path)) == \
        "Defines Cart and Order"  # its own names, not the package line every sibling would share
    assert free_summary("shop/empty.py", "import os\n", str(tmp_path)) == "Part of shop: Carts, orders and payments."


# Input: none
# Output: None
# Processing: A header whose Processing says how but not what (it never names the file's subject) becomes "Turns <Input> into <Output>".
# Changed by: Claude
# Date: 2026-12-21
def test_header_turns_input_into_output_when_processing_misses_the_subject():
    head = ("/*\nInput: Markdown text from an AI reply\nOutput: Safe HTML: headings, lists and code\n"
            "Processing: Escapes everything first, then builds the shapes replies use\n*/\n")
    assert free_summary("web/markdown.js", head) == "Turns markdown text from an AI reply into safe HTML"
    assert header_purpose(head) == "Escapes everything first, then builds the shapes replies use"  # no path, no subject
    named = head.replace("Escapes everything", "Escapes the Markdown")
    assert free_summary("web/markdown.js", named).startswith("Escapes the Markdown")
    typed = "# Input: text (str)\n# Output: str of markdown\n# Processing: Reads it.\nimport os\n"
    assert free_summary("web/markdown.py", typed) == "Reads it."


# Input: tmp_path (Path)
# Output: None
# Processing: Sibling files never share the package's line: each gets its main class's doc, its exceptions, names or settings instead.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_sibling_files_do_not_repeat_the_package_line(tmp_path):
    pkg = tmp_path / "clicky"
    pkg.mkdir()
    (pkg / "__init__.py").write_text('"""Clicky is a simple module for writing command line tools."""\n')
    files = {
        "clicky/core.py": 'class Context:\n    """Holds the state of one command run."""\n    a = 1\n    b = 2\n\nclass Command:\n    """One command."""\n',
        "clicky/exceptions.py": "class UsageError(Exception):\n    pass\n\nclass BadParameter(UsageError):\n    pass\n",
        "clicky/_codes.py": "CODES = {'a': 1}\n",
        "clicky/_table.py": "table = [1, 2]\n",
    }
    got = {path: free_summary(path, text, str(tmp_path)) for path, text in files.items()}
    assert got["clicky/core.py"] == "Context: Holds the state of one command run."
    assert got["clicky/exceptions.py"] == "Exceptions: UsageError and BadParameter"
    assert got["clicky/_codes.py"] == "Settings: CODES"
    assert got["clicky/_table.py"] == "Defines table"
    assert len(set(got.values())) == len(got) and not any(v.startswith("Part of") for v in got.values())
    lib = "import click\n\nclass Group:\n    pass\n\n@click.command()\ndef main():\n    pass\n"
    assert free_summary("clicky/group.py", lib, str(tmp_path)) == "Defines Group and main"  # not "Command-line tool for group"


# Input: none
# Output: None
# Processing: A summary that only repeats a name (re-cased, split, with an s) counts as an echo; a real phrase does not.
# Changed by: Claude
# Date: 2026-12-22
def test_echoes_name_spots_a_name_repeated():
    assert echoes_name("Read", "read") and echoes_name("Get cache path", "getCachePath") and echoes_name("Reads", "read")
    assert echoes_name("Shopping cart (class)", "ShoppingCart")
    assert not echoes_name("Reads bytes from the stream", "read") and not echoes_name("Gets cache path", "putFileInCache")


# Input: none
# Output: None
# Processing: JavaScript files without a description say what they export, never "N lines of javascript": module.exports keys, exports.x, export names, types, an anonymous default worded from the file name, a one-line starter.
# Changed by: Claude
# Date: 2026-12-22
def test_js_files_say_what_they_export_not_their_line_count():
    keys = "'use strict'\nconst u = require('universalify').fromCallback\nmodule.exports = {\n  copy: u(require('./copy')),\n  copySync: require('./sync'),\n  nested: { inner: 1 },\n  more,\n  last\n}\n"
    assert free_summary("fs-extra/lib/copy/index.js", keys) == "Exports copy, copySync and nested and 2 more"
    dotted = "exports.read = function (fd) {}\nexports.write = function (fd) {}\n"
    assert free_summary("lib/fs/index.js", dotted) == "Exports read and write"
    added = "const j = require('./j')\nj.outputJson = 1\nj.readJSON = 2\nmodule.exports = j\n"
    assert free_summary("lib/json/index.js", added) == "Exports outputJson and readJSON"
    assert free_summary("src/Logger.js", "import Roarr from 'roarr';\nconst Logger = Roarr.child({});\nexport default Logger;\n") == \
        "Exports Logger"
    types = "export type ProxyType = {| +a: string |};\nexport type TlsType = {||};\n"
    assert free_summary("src/types.js", types) == "Declares types ProxyType and TlsType"
    assert free_summary("src/utilities/parseProxyUrl.js", "export default (url: string) => {\n  return url;\n};\n") == "Parses proxy URL"
    assert free_summary("source/utils/proxy-events.js", "module.exports = (from, to, events) => {\n  from.on(1);\n};\n") == \
        "Exports the proxy events function"
    assert free_summary("bootstrap.js", "require('./dist/index').bootstrap();\n") == "Runs bootstrap from ./dist/index"
    assert free_summary("dist/types.js", '"use strict";\nObject.defineProperty(exports, "__esModule", { value: true });\n//# sourceMappingURL=types.js.map') == ""
    assert free_summary("lib/x.js", "var a = 1;\n") == "" and free_summary("lib/y.js", "") == "Empty file"
    several = "function move(a) { doRename(a) }\nfunction doRename(a) {}\nmodule.exports = move\n"
    assert free_summary("lib/move/move.js", several) == "Defines move and doRename"
    assert exports_summary("a.js", "const x = 1\n") == ""


# Input: none
# Output: None
# Processing: Summaries drop tracking references, take the def holding the file's name as main, and word a test file's subject as a test.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_references_main_word_and_test_wording():
    assert free_summary("credits/__init__.py", '"""B16, credits backend (handbook §15)."""\n') == "Credits backend."
    assert free_summary("md/_parse.py", "class MutableURL:\n    pass\n\ndef url_parse(u):\n    return u\n") == "Parses URL"
    assert free_summary("tests/test_bench.py", '"""The project benchmark: catalogue and pricing."""\n\ndef test_ok():\n    assert 1\n') == \
        "Tests the project benchmark: catalogue and pricing."
    assert free_summary("tests/test_shop.py", '"""Fixtures for the shop."""\n') == "Fixtures for the shop."


# Input: none
# Output: None
# Processing: A file of exception classes is listed as exceptions, not by one class's docstring; one ordinary class among them stops it.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_a_file_of_exception_classes_lists_them_as_exceptions():
    text = ("class AppError(Exception):\n    pass\n\nclass UsageError(AppError):\n    \"\"\"Raised when the command line is wrong.\"\"\"\n"
            "\nclass Missing(UsageError):\n    \"\"\"Raised if a required option was not given and nothing else can help.\"\"\"\n"
            "\nclass Abort(RuntimeError):\n    pass\n\nclass Quit(click.exceptions.Exit):\n    pass\n")
    assert free_summary("pkg/errors.py", text) == "Exceptions: AppError, UsageError and Missing and 2 more"
    mixed = text + "\nclass Helper:\n    \"\"\"Formats the messages of these errors for the terminal.\"\"\"\n"
    assert not free_summary("pkg/errors.py", mixed).startswith("Exceptions")


# Input: none
# Output: None
# Processing: A comment that credits whose work the file builds on is skipped with its whole block, like a licence; "based on" a plain idea is kept.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_credit_comments_are_not_the_summary():
    text = ("# This module is based on the excellent work by Ada who\n# wrote the first patches.\n#\n"
            "# There are some differences compared to the original patches.\nimport io\n\n"
            "class ConsoleStream:\n    pass\n")
    assert "excellent work" not in free_summary("pkg/_console.py", text)
    assert "differences" not in free_summary("pkg/_console.py", text)
    kept = "# Picks colours based on the terminal's background.\nimport io\n"
    assert free_summary("pkg/colours.py", kept) == "Picks colours based on the terminal's background."


# Input: none
# Output: None
# Processing: The comment above a private worker named like the file (rimraf_) is not the file's summary.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_private_worker_comment_is_not_the_summary():
    text = ("'use strict'\nconst fs = require('fs')\n\nfunction rimraf (p, cb) {\n  rimraf_(p, cb)\n}\n\n"
            "// Two possible strategies.\n// 1. Assume it's a file.\nfunction rimraf_ (p, cb) {\n  fs.unlink(p, cb)\n}\n"
            "\nmodule.exports = rimraf\n")
    assert "strategies" not in free_summary("lib/rimraf.js", text)


# Input: none
# Output: None
# Processing: A package.json is summarised by its name and description, or its name and what it lists.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_package_manifest_summary():
    with_about = '{"name": "semver", "version": "6.3.2", "description": "The semantic version parser used by npm."}'
    assert free_summary("node_modules/semver/package.json", with_about) == \
        "Package manifest for semver: The semantic version parser used by npm."
    bare = '{"name": "web", "private": true, "scripts": {"dev": "vite"}, "devDependencies": {"vite": "5"}}'
    assert free_summary("web/package.json", bare) == "Package manifest for web: scripts and dev dependencies"
    assert free_summary("web/package.json", "{not json") == ""


# Input: none
# Output: None
# Processing: C, C++ and Objective-C summaries come from what the file declares, never a #pragma, #include or #import line.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_preprocessor_lines_are_never_a_c_summary():
    header = '#pragma once\n#import <UIKit/UIKit.h>\n#include "Bar.h"\n\n@interface RNFoo : NSObject <RCTBridgeModule>\n- (void)show;\n@end\n'
    source = '#import "RNFoo.h"\n#import <React/RCTLog.h>\n\n@implementation RNFoo\nRCT_EXPORT_MODULE()\n- (void)show {}\n@end\n'
    cpp = ('#pragma once\n#include <vector>\n\nnamespace m {\nstruct Vec3 { float x, y, z; };\nclass Matrix {\npublic:\n'
           '  Matrix();\n};\nfloat dot(const Vec3& a, const Vec3& b);\n}\n')
    c = '#include "util.h"\n#include <stdio.h>\n#define MAX 4\n\nstatic int helper(int x) { return x; }\nint parse_args(int argc, char** argv) { return 0; }\n'
    guarded = ('#ifndef T_H\n#define T_H\n#ifdef __cplusplus\nextern "C" {\n#endif\ntypedef struct {\n  int a;\n} Point;\n'
               'int point_dist(const Point *a, const Point *b);\n#ifdef __cplusplus\n}\n#endif\n#endif\n')
    method = '#include "m.h"\n\nnamespace m {\nMatrix::Matrix() : a(1), b(2) {}\nvoid Matrix::scale(float k) { if (k) {} }\n}\n'
    got = {path: free_summary(path, text) for path, text in [("ios/RNFoo.h", header), ("ios/RNFoo.m", source),
                                                             ("src/vec.hpp", cpp), ("src/util.c", c), ("src/t.h", guarded),
                                                             ("src/m.cpp", method), ("src/all.h", '#pragma once\n#include "a.h"\n#include "b.h"\n')]}
    for path, summary in got.items():
        assert summary and not re.match(r"(?i)(pragma|include|import|define|ifn?def)\b", summary), (path, summary)
    assert got["ios/RNFoo.h"] == "Declares RNFoo"
    assert got["ios/RNFoo.m"] == "Implements RNFoo, a React Native native module"
    assert got["src/vec.hpp"] == "Declares Vec3, Matrix and dot"
    assert got["src/util.c"] == "Parses arguments"
    assert got["src/t.h"] == "Declares Point and point_dist"
    assert got["src/m.cpp"] == "Implements Matrix"
    assert got["src/all.h"] == "Gathers the headers a.h and b.h"
    # A real comment after the #include lines still says what the file is; a Python "# if ..." comment is no directive.
    documented = '#pragma once\n#include <x.h>\n\n/// A ring buffer of fixed size for audio samples.\nclass Ring {};\n'
    assert free_summary("src/ring.h", documented) == "A ring buffer of fixed size for audio samples."
    assert free_summary("tools/warm.sh", "#!/bin/sh\n# Warms the build cache before CI runs.\nmake warm\n").startswith("Warms the build cache")


# Input: none
# Output: None
# Processing: An Objective-C NS_ENUM / NS_OPTIONS header is named by its enum, never by the macro; ALL_CAPS macro calls are never declared names.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_ns_enum_is_named_by_its_enum_not_the_macro():
    mode = '#import <Foundation/Foundation.h>\n\ntypedef NS_ENUM(NSInteger, RNCSafeAreaViewMode) {\n  RNCSafeAreaViewModePadding,\n  RNCSafeAreaViewModeMargin,\n};\n'
    assert free_summary("ios/RNCSafeAreaViewMode.h", mode) == "Defines the RNCSafeAreaViewMode enum"
    options = '#import <UIKit/UIKit.h>\ntypedef NS_OPTIONS(NSUInteger, EdgeMask) { EdgeTop = 1 << 0 };\n@interface Box : NSObject\n@end\n'
    assert free_summary("ios/Box.h", options) == "Declares Box and EdgeMask"
    plain = 'enum class Color { Red, Green };\n'
    assert free_summary("src/color.hpp", plain) == "Defines the Color enum"
    macros = '#import "X.h"\nFOO_EXTERN_C_BEGIN(x)\nRCT_EXTERN void RCTRegister(Class cls);\nRCT_ENUM_CONVERTER(Mode, (@{}), 0, integerValue)\n'
    got = free_summary("ios/X.h", macros)
    assert "FOO_EXTERN_C_BEGIN" not in got and "RCT_ENUM_CONVERTER" not in got and "NS_ENUM" not in got, got


# Input: none
# Output: None
# Processing: Go, Rust, Java, C#, Swift and Ruby files are summarised from the doc comment above their main definition (past annotations, licences and magic comments), else from their public names.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_other_languages_use_the_main_definitions_doc_or_names():
    java = ('// Copyright 2008 Google Inc.  All rights reserved.\npackage a.b;\n\nimport java.util.List;\n\n'
            '/**\n * Configuration for Mass Index strategy parameters.\n */\n@Deprecated\npublic final class MassIndexParamConfig {\n'
            '  public int get() { return 1; }\n}\n')
    assert free_summary("src/MassIndexParamConfig.java", java) == "Configuration for Mass Index strategy parameters."
    go = ('package server\n\nimport "net/http"\n\n// handleInboxEnable serves POST /inbox: it adds the triage status.\n'
          'func (s *Server) handleInboxEnable(w http.ResponseWriter, r *http.Request) {\n}\n')
    assert free_summary("internal/server/inbox.go", go).startswith("Serves POST /inbox")
    csharp = ('namespace X;\n\n/// <summary>\n/// Configuration for the <see cref="SQSEventSourceService"/> service.\n/// </summary>\n'
              'public class SqsConfig\n{\n    public int BatchSize { get; init; }\n}\n')
    assert free_summary("src/SqsConfig.cs", csharp) == "Configuration for the SQSEventSourceService service."
    swift = 'import Security\n\n/**\n\nOptions for when a keychain item is readable.\n\n*/\npublic enum KeyOptions {\n  case a\n}\n'
    assert free_summary("Sources/KeyOptions.swift", swift) == "Options for when a keychain item is readable."
    ruby = ('# frozen_string_literal: true\n\nmodule TailwindMerge\n  module SortModifiers\n'
            '    # Sorts modifiers according to this schema:\n    # - Predefined modifiers are sorted alphabetically\n'
            '    def sort_modifiers(modifiers)\n    end\n  end\nend\n')
    assert free_summary("lib/sort_modifiers.rb", ruby) == "Sorts modifiers"  # the schema it points at is not shown
    rbac = ('package auth\n\nfunc IsAdmin(role string) bool { return role == "a" }\n\n'
            'func CanManageUsers(role string) bool { return true }\n\nfunc CanSeeAll(role string) bool { return true }\n')
    assert free_summary("internal/auth/rbac.go", rbac).startswith("Checks if a role can")
    kotlin = ('package v\n\nclass MyPager : ViewPager {\n    override fun onTouchEvent(ev: MotionEvent): Boolean = false\n}\n')
    assert free_summary("views/MyPager.kt", kotlin) == "My pager: a ViewPager with onTouchEvent"
    assert free_summary("x/HttpConnectionFactory.java", "public interface HttpConnectionFactory {\n}\n") == \
        "Creates HTTP connection"
    chinese = "package a;\n\n/**\n * 字典类型管理\n */\npublic class DictController {\n}\n"
    assert free_summary("a/DictController.java", chinese) == "字典类型管理"


# Input: none
# Output: None
# Processing: Config files: a GitHub workflow is named with its triggers, pyproject.toml and Cargo.toml read as package manifests, and a "See https://…" pointer is no part of a comment's description.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_workflows_toml_manifests_and_see_links():
    workflow = "name: Audit\n\non:\n  push:\n    branches: [main]\n  pull_request:\n\njobs:\n  audit:\n    runs-on: ubuntu-latest\n"
    assert free_summary(".github/workflows/audit.yml", workflow) == "GitHub Actions workflow: Audit, run on push and pull request"
    pyproject = '[project]\nname = "forecaster"\ndescription = "Predictive autoscaling forecaster service"\n'
    assert free_summary("forecaster/pyproject.toml", pyproject) == \
        "Package manifest for forecaster: Predictive autoscaling forecaster service"
    cargo = '[package]\nname = "ferrex"\ndescription = "A memory daemon"\n'
    assert free_summary("Cargo.toml", cargo) == "Package manifest for ferrex: A memory daemon"
    assert free_summary("Cargo.toml", '[workspace]\nmembers = ["a"]\n') == ""
    rtd = "# Read the Docs configuration file\n# See https://docs.readthedocs.io/en/stable/config-file/v2.html for details\nversion: 2\n"
    assert free_summary(".readthedocs.yml", rtd) == "Read the Docs configuration file"
    rust = "//! Wrappers of devices in the [`virtio-drivers`][1] crate.\n//!\n//! [1]: https://docs.rs/virtio-drivers\n\n#![no_std]\n"
    assert free_summary("src/lib.rs", rust) == "Wrappers of devices in the virtio-drivers crate."


# Input: none
# Output: None
# Processing: Weak summaries get better: a type says what it holds, long sentences end before a trailing phrase instead of "…", advice and one-line comments are skipped, and only files with test cases read as tests.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_weak_summaries_say_what_the_file_holds():
    record = "package a;\n\npublic record Invoice(\n    String paymentHash,\n    long amount,\n    long expiry\n) {\n}\n"
    assert free_summary("src/Invoice.java", record) == "Invoice: payment hash, amount and expiry"
    data = "package a\n\ndata class Zoom(val scale: Float, val pan: Offset, val angle: Float)\n"
    assert free_summary("src/Zoom.kt", data) == "Zoom: scale, pan and angle"
    mapping = ("using AutoMapper;\n\npublic class ShopMapping : Profile\n{\n    public ShopMapping()\n    {\n"
               "        CreateMap<A, B>();\n        CreateMap<B, C>();\n        CreateMap<C, D>();\n    }\n}\n")
    assert free_summary("src/ShopMapping.cs", mapping) == "Shop mapping: a Profile with 3 CreateMap calls"
    startup = ("namespace Example\n{\n    public class Startup\n    {\n        public void ConfigureServices(IServiceCollection s)\n"
               "        {\n        }\n\n        public void Configure(IApplicationBuilder app)\n        {\n        }\n    }\n}\n")
    assert free_summary("tests/Functions/Example/Startup.cs", startup) == "Startup with ConfigureServices and Configure"
    helper = "public static class CartUtils\n{\n    public static Command Make() => new();\n}\n"
    assert free_summary("tests/Carts/CartUtils.cs", helper) == "Test helpers for cart"
    assert free_summary("spec/spec_helper.rb", "require 'pry'\nrequire 'grape/route_helpers'\n") == \
        "Test set-up: loads grape/route_helpers"
    go = "package p\n\nfunc TestSendBodyChunked(t *testing.T) {\n}\n\nfunc TestInitListenAddr(t *testing.T) {\n}\n"
    assert free_summary("proxy_test.go", go) == "Tests for proxy: send body chunked and init listen address"
    one_line = "# generated.rb is in the same directory as this test.\nrequire 'x'\n\ndef test_generated_msg\nend\n"
    assert free_summary("tests/generated_test.rb", one_line) == "Tests for generated: generated message"
    railway = '# Prefer setting Root Directory to "server/" (recommended).\n[build]\nbuilder = "nixpacks"\n\n[deploy]\nstart = "npm"\n'
    assert free_summary("railway.toml", railway) == "Railway config: build and deploy"
    long = "/** Utility class that aids in manipulating list fields for either the lite or full runtime of the library. */\n"
    assert first_sentence(long.strip("/* \n")) == "Utility class that aids in manipulating list fields"
    assert first_sentence(" ".join(["word"] * 20)).endswith("…")  # no phrase to end before: still cut
