"""The outline finds every function, with the right line range, in each language it supports."""

from pathlib import Path

import pytest

from ml.serving.outline import outline_file, read_symbol

FIXTURES = Path(__file__).parent / "fixtures" / "langs"
EXPECTED = {
    "a.go": {"type Server": (4, 6), "Start(port int)": (9, 14), "helper(x T)": (16, 18)},
    "a.rs": {"impl Point": (4, 13), "new(x: i32)": (6, 8), "lifetime(s: &'a str)": (9, 12), "fetch(url: &str)": (15, 17)},
    "A.java": {"class App": (4, 17), "main(String[] args)": (8, 10), "names(Map<String, Integer> m)": (12, 16)},
    "a.cs": {"class Bar": (3, 10), "AddAsync(int a, int b)": (6, 9)},
    "a.kt": {"class Repo": (1, 6), "find(id: Long)": (3, 5), "slug()": (8, 10)},
    "a.swift": {"get(_ key: String)": (3, 5), "clear()": (8, 9)},
    "a.php": {"class Client": (2, 7), "send(Request $r)": (4, 6), "helper($x)": (8, 10)},
    "a.c": {"count_lines(const char *s)": (4, 8), "main(int argc, char **argv)": (10, 12)},
    "a.rb": {"module Shop": (1, 15), "class Cart": (2, 14), "add(item, qty = 1)": (4, 9), "empty()": (11, 13)},
    "a.lua": {"clamp(x, lo, hi)": (4, 7), "helper(t)": (9, 13)},
    "a.dart": {"class Counter": (1, 12), "increment(int by)": (5, 7), "load()": (9, 11)},
    "a.scala": {"object Main": (1, 6), "square(x: Int)": (3, 5)},
    "b.ts": {"hue( red: number, )": (1, 5), "f = (x: number) =>": (7, 9)},
}


# Input: name (str), expected (dict)
# Output: None
# Processing: Every expected definition is in the file's outline with its exact first and last line.
# Changed by: Claude Code
# Date: 2026-12-16
@pytest.mark.parametrize("name,expected", sorted(EXPECTED.items()))
def test_outline_finds_definitions(name, expected):
    found = {item["sig"]: tuple(item["lines"]) for item in outline_file(FIXTURES / name)["items"]}
    for sig, lines in expected.items():
        assert found.get(sig) == lines, (sig, found)


# Input: none
# Output: None
# Processing: Doc comments come through without their comment markers, and a symbol is read by its bare name.
# Changed by: Claude Code
# Date: 2026-12-16
def test_docs_and_symbols():
    docs = {i["sig"]: i.get("doc") for i in outline_file(FIXTURES / "A.java")["items"]}
    assert docs["class App"] == "The app."
    assert "Point { x }" in read_symbol(FIXTURES / "a.rs", "new")["code"]
    assert "lo" in read_symbol(FIXTURES / "a.lua", "clamp")["code"]


# Input: none
# Output: None
# Processing: A path in an argument's type (Self::Captures) is not mistaken for the name; Class::run still is run.
# Changed by: Claude Code
# Date: 2026-12-16
def test_symbol_name_ignores_argument_paths():
    from ml.serving.outline import symbol_name

    assert symbol_name("captures_at( &self, caps: &mut Self::Captures, )") == "captures_at"
    assert symbol_name("Engine::run(int n)") == "run"


JS_CASES = {
    "regex literal with quotes": (
        'function highlight(line) {\n  const parts = line.split(/"/).join("{")\n  return parts\n}\n'
        "function tidy(s) { return s.replace(/['`]/g, '') }\nfunction next() {\n  return 1\n}\n",
        {"highlight(line)": (1, 4), "tidy(s)": (5, 5), "next()": (6, 8)}),
    "escaped backslash string": (
        "function cells(line) {\n  if (c === '\\\\' && row[i + 1] === '|') { cell += '|'; i++; continue }\n  const q = \"\\\\\"\n  if (q) {\n"
        "    return q\n  }\n  return s\n}\nconst after = 1\n",
        {"cells(line)": (1, 8)}),
    "brace-less arrow over lines": (
        "const esc = (v) =>\n  String(v)\n    .replace(/&/g, '&amp;')\nconst pay = (id: string) =>\n"
        "  post(`/pay/${id}`, {\n    id,\n  })\nconst one = v => v + 1\nconst two = () => 2\n",
        {"esc = (v) =>": (1, 3), "pay = (id: string) =>": (4, 7), "one = v =>": (8, 8), "two = () =>": (9, 9)}),
    "template literal with ${} and braces": (
        "function card(x) {\n  return `<div>${x.map(y => { return `{${y}}` }).join('')}}}`\n}\n"
        "function after() {\n  return 2\n}\n",
        {"card(x)": (1, 3), "after()": (4, 6)}),
    "comments with braces and quotes": (
        "function a() {\n  // don't { count this\n  /* nor } this ' */\n  return 1\n}\n",
        {"a()": (1, 5)}),
    "division is not a regex": (
        "const half = (a, b) => a / 2 + b / 2\nfunction c() {\n  return (1) / 2\n}\n",
        {"half = (a, b) =>": (1, 1), "c()": (2, 4)}),
}


# Input: name (str), source (str), expected (dict), tmp_path (Path)
# Output: None
# Processing: JS ranges survive regex literals, escapes, templates, comments and brace-less arrows.
# Changed by: Claude
# Date: 2026-12-21
@pytest.mark.parametrize("name,source,expected", [(k, *v) for k, v in JS_CASES.items()])
def test_js_ranges(name, source, expected, tmp_path):
    path = tmp_path / ("a.ts" if ": string" in source else "a.js")
    path.write_text(source)
    found = {item["sig"]: tuple(item["lines"]) for item in outline_file(path)["items"]}
    for sig, lines in expected.items():
        assert found.get(sig) == lines, (name, sig, found)


# Input: tmp_path (Path)
# Output: None
# Processing: A call like functionsOf(x) is not a function named sOf, and code inside a template is not a definition.
# Changed by: Claude
# Date: 2026-12-21
def test_js_no_false_definitions(tmp_path):
    path = tmp_path / "a.js"
    path.write_text("function run() {\n    functionsOf(path).forEach(fn => {\n    })\n}\n"
                    "const doc = `\nfunction fake() {\n}\n`\n")
    sigs = [item["sig"] for item in outline_file(path)["items"]]
    assert sigs == ["run()"], sigs


# Input: tmp_path (Path)
# Output: None
# Processing: In C-like languages the string '\\' closes, so the block after it ends in the right place.
# Changed by: Claude
# Date: 2026-12-21
def test_block_end_escaped_backslash(tmp_path):
    path = tmp_path / "a.c"
    path.write_text("int f(char c) {\n  if (c == '\\\\') {\n    return 1;\n  }\n  return 0;\n}\n"
                    "int g(void) {\n  return 2;\n}\n")
    found = {item["sig"]: tuple(item["lines"]) for item in outline_file(path)["items"]}
    assert found["f(char c)"] == (1, 6) and found["g(void)"] == (7, 9)


PY_SOURCE = '''"""Billing."""
from typing import Annotated


class Invoice(Base, Mixin):
    """An invoice."""

    def total(self, tax: float = 0.2, *, rounding: str = "half-up") -> float:
        """Sum with tax."""
        return 1 + tax

    async def send(self, to: list[str], cc: dict[str, int] | None = None, retries: int = 3, timeout: float = 9.5,
                   verbose: bool = False) -> None:
        return None


def split(text: str, sep: str = ",", /) -> list[str]:
    return text.split(sep)
'''
JS_SOURCE = ("// Format a price.\nexport function price(n: number, currency: string = 'USD'): string {\n"
             "  return `${currency}${n}`;\n}\nexport const add = (a: number, b?: number) => a + (b ?? 0);\n"
             "const twice = x => x * 2\nexport class Cart extends Base {\n  items = []\n}\n")


# Input: path (Path)
# Output: tuple[int, int]
# Processing: Tokens of the compact outline and of grepping the file's definition lines (as project_bench's grep agent: "N:line").
# Changed by: Claude
# Date: 2026-12-22
def outline_vs_grep(path: Path) -> tuple[int, int]:
    from ml.evaluation.token_savings import definitions, load_counter
    from ml.serving.outline import outline_text

    count, _ = load_counter()
    outline = outline_file(path)
    lines = path.read_text().splitlines()
    starts = sorted({item["lines"][0] for item in definitions(outline)})
    grep = "\n".join(f"{n}:{lines[n - 1].strip()[:200]}" for n in starts)
    return count(outline_text(outline)), count(grep)


# Input: tmp_path (Path)
# Output: list[Path]
# Processing: Every language fixture plus a Python and a TypeScript file written for this test.
# Changed by: Claude
# Date: 2026-12-22
def compact_fixtures(tmp_path: Path) -> list[Path]:
    (tmp_path / "bill.py").write_text(PY_SOURCE)
    (tmp_path / "ui.ts").write_text(JS_SOURCE)
    return sorted(FIXTURES.iterdir()) + [tmp_path / "bill.py", tmp_path / "ui.ts"]


# Input: tmp_path (Path)
# Output: None
# Processing: The text outline costs no more tokens than grepping the definition lines: per file for Python/JS/TS, in total for all.
# Changed by: Claude
# Date: 2026-12-22
def test_outline_no_bigger_than_grep(tmp_path):
    from ml.serving.outline import language_for_path

    totals = [0, 0]
    for path in compact_fixtures(tmp_path):
        outline, grep = outline_vs_grep(path)
        totals = [totals[0] + outline, totals[1] + grep]
        if language_for_path(str(path)) in ("python", "javascript", "typescript"):
            assert outline <= grep, (path.name, outline, grep)
    assert totals[0] <= totals[1], totals


# Input: tmp_path (Path)
# Output: None
# Processing: The compact outline keeps every definition's exact line range, in order, and its name.
# Changed by: Claude
# Date: 2026-12-22
def test_outline_keeps_ranges(tmp_path):
    from ml.evaluation.token_savings import definitions
    from ml.serving.outline import outline_text, symbol_name

    for path in compact_fixtures(tmp_path):
        outline = outline_file(path)
        rows = outline_text(outline).splitlines()
        items = definitions(outline)
        assert len(rows) == len(items), path.name
        for row, item in zip(rows, items):
            start, end = item["lines"]
            assert row.split(" ", 1)[0] == (f"{start}-{end}" if end != start else str(start)), (path.name, row)
            assert symbol_name(item["sig"]) in row, (path.name, row, item["sig"])


# Input: tmp_path (Path)
# Output: None
# Processing: Compact lines drop def, self, types, defaults and return types; docs and the long form come back when asked.
# Changed by: Claude
# Date: 2026-12-22
def test_compact_lines(tmp_path):
    from ml.serving.outline import outline_text, outline_tree

    (tmp_path / "bill.py").write_text(PY_SOURCE)
    (tmp_path / "ui.ts").write_text(JS_SOURCE)
    py = outline_text(outline_file(tmp_path / "bill.py")).splitlines()
    assert py == ["5-14 class Invoice(Base,Mixin)", "8-10 total(tax,*,rounding)", "12-14 async send(to,cc,retries,...)",
                  "17-18 split(text,sep)"]
    ts = outline_text(outline_file(tmp_path / "ui.ts")).splitlines()
    assert ts == ["2-4 price(n,currency)", "5 add(a,b?)", "6 twice(x)", "7-9 class Cart"]
    assert "8-10 total(tax,*,rounding)  # Sum with tax." in outline_text(outline_file(tmp_path / "bill.py"), docs=True)
    full = outline_tree(tmp_path, text=True, full=True)["outline"]
    assert "bill.py (19 lines)  # Billing." in full
    assert "    8-10 def total(self, tax: float=0.2, *, rounding: str='half-up') -> float  # Sum with tax." in full
    tree = outline_tree(tmp_path, text=True)["outline"].splitlines()
    assert tree[:2] == ["bill.py (19 lines)", " 5-14 class Invoice(Base,Mixin)"]
