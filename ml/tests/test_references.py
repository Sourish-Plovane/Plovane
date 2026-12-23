"""find_callers (ml/serving/references.py): call sites of a function across a project, Python and JavaScript."""

from __future__ import annotations

from pathlib import Path

from ml.evaluation.token_savings import load_counter
from ml.serving.references import call_sites, find_callers, js_calls, python_calls


# Input: root (Path)
# Output: Path
# Processing: Write a small mixed project: compute() defined in core.py and called directly, as a method, in a string and a comment; a JS file calling and defining load().
# Changed by: Claude
# Date: 2026-12-22
def make_project(root: Path) -> Path:
    (root / "core.py").write_text(
        "def compute(x, y):\n    return x + y\n\n\nclass Box:\n    def compute(self, n):\n        return n\n\n"
        "    def grow(self):\n        return self.compute(\n            3,\n        )\n")
    (root / "use.py").write_text(
        "from core import compute\n\n\ndef main():\n    # compute(9, 9) in a comment\n    note = 'compute(1, 2) in a string'\n"
        "    a = compute(1, 2)\n    return a\n")
    (root / "app.js").write_text(
        "function load(path) {\n  return path;\n}\n\nclass Store {\n  load(key) {\n    return key;\n  }\n}\n\n"
        "function run() {\n  // load('x') in a comment\n  const s = 'load(1) in a string';\n  const t = `load(${2})`;\n"
        "  load('a');\n  return new Store().load(\n    'b',\n  );\n}\n")
    (root / "node_modules").mkdir()
    (root / "node_modules" / "dep.js").write_text("load('hidden');\n")
    return root


# Input: none
# Output: None
# Processing: Python call sites come from the parser: direct and attribute calls with their spans; strings, comments, imports and the def are not calls.
# Changed by: Claude
# Date: 2026-12-22
def test_python_calls_direct_and_attribute():
    source = ("from m import compute\n\ndef compute(a):\n    'compute(a) in a docstring'\n    # compute(b)\n"
              "    return obj.compute(\n        a,\n    ) + compute(a)\n")
    assert python_calls(source, "compute") == [(6, 8), (8, 8)]
    assert python_calls("def broken(:\n", "broken") == []


# Input: none
# Output: None
# Processing: JS call sites skip strings, templates, comments, function declarations and method definitions; a multi-line call spans to its closing parenthesis.
# Changed by: Claude
# Date: 2026-12-22
def test_js_calls_skip_definitions_strings_and_comments(tmp_path):
    source = make_project(tmp_path).joinpath("app.js").read_text()
    assert js_calls(source, "load") == [(15, 15), (16, 18)]  # `load(${2})` is template text around a code hole
    assert js_calls("const x = a.loader(1); reload(2); obj.load?.(3);\n", "load") == []


# Input: tmp_path (Path)
# Output: None
# Processing: call_sites walks the project (skipping node_modules), gives repository-relative paths, spans and the enclosing function.
# Changed by: Claude
# Date: 2026-12-22
def test_call_sites_across_the_project(tmp_path):
    make_project(tmp_path)
    sites = call_sites(tmp_path, "compute")
    assert [(s["path"], s["lines"]) for s in sites] == [("core.py", [10, 12]), ("use.py", [7, 7])]
    assert sites[0]["enclosing"] == ("Box.grow", [9, 12]) and sites[1]["enclosing"] == ("main", [4, 8])
    assert all(s["path"] != "node_modules/dep.js" for s in call_sites(tmp_path, "load"))
    assert call_sites(tmp_path, "Box.compute") == sites  # a qualified name is matched by the method name
    assert call_sites(tmp_path, "not a name") is None


# Input: tmp_path (Path)
# Output: None
# Processing: The reply is one compact line per call site (path:line[-end], the call line, @enclosing start-end) and smaller than grepping the name.
# Changed by: Claude
# Date: 2026-12-22
def test_reply_is_compact(tmp_path):
    make_project(tmp_path)
    reply = find_callers(tmp_path, "compute")
    assert reply == {"callers": "core.py:10-12  return self.compute(  @Box.grow 9-12\n"
                                "use.py:7  a = compute(1, 2)  @main 4-8", "count": 2}
    js = find_callers(tmp_path, "load")
    assert js == {"callers": "app.js:15  load('a');  @run 11-19\napp.js:16-18  return new Store().load(  @run 11-19",
                  "count": 2}
    assert find_callers(tmp_path / "use.py", "compute")["callers"] == "use.py:7  a = compute(1, 2)  @main 4-8"
    assert find_callers(tmp_path, "compute", max_sites=1)["more"] == 1
    assert "error" in find_callers(tmp_path, "a b")
    count, _ = load_counter()
    grep = "\n".join(f"{p}:{n}:{line.strip()}" for p in ("core.py", "use.py")
                     for n, line in enumerate((tmp_path / p).read_text().splitlines(), 1) if "compute" in line)
    assert count(reply["callers"]) < count(grep)
