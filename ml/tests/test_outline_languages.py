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
# Processing: Every language fixture plus a Python, a TypeScript and a JS members file written for this test.
# Changed by: Claude
# Date: 2026-12-22
def compact_fixtures(tmp_path: Path) -> list[Path]:
    (tmp_path / "bill.py").write_text(PY_SOURCE)
    (tmp_path / "ui.ts").write_text(JS_SOURCE)
    (tmp_path / "members.js").write_text(JS_MEMBERS)
    return sorted(FIXTURES.iterdir()) + [tmp_path / "bill.py", tmp_path / "ui.ts", tmp_path / "members.js"]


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


JS_MEMBERS = """class Cart extends Base {
  static from(list) {
    return new Cart(list)
  }
  get size() {
    return this.items.length
  }
  set size(n) {
    this.items.length = n
  }
  async load(id) {
    return fetch(id)
  }
  *walk() {
    yield 1
  }
  #secret(key) {
    return key
  }
  onClick = (e) => {
    this.load(e)
  }
  total() {
    return 1
  }
}
module.exports = {
  parse(text) {
    return text
  },
  format: function (value) {
    return String(value)
  },
  twice: (x) => x * 2,
  later: async (x) => {
    await x
  }
}
Foo.prototype.bar = function (a, b) {
  return a + b
}
exports.baz = (x) => {
  return x
}
module.exports.qux = function () {
  return 1
}
function outer(a) {
  function inner(b) {
    return b
  }
  const helper = (c) => {
    return c
  }
  class Local {
    run() {
      return 2
    }
  }
  return inner(a)
}
"""
JS_MEMBER_RANGES = {
    "class Cart": (1, 26), "static from(list)": (2, 4), "get size()": (5, 7), "set size(n)": (8, 10),
    "async load(id)": (11, 13), "walk()": (14, 16), "#secret(key)": (17, 19), "onClick(e)": (20, 22),
    "total()": (23, 25), "parse(text)": (28, 30), "format(value)": (31, 33), "twice(x)": (34, 34),
    "async later(x)": (35, 37), "Foo.prototype.bar(a, b)": (39, 41), "exports.baz(x)": (42, 44),
    "module.exports.qux()": (45, 47), "outer(a)": (48, 61), "inner(b)": (49, 51), "helper = (c) =>": (52, 54),
    "class Local": (55, 59), "run()": (56, 58),
}


# Input: tmp_path (Path)
# Output: dict[str, tuple[int, int]]
# Processing: Every definition of the JS_MEMBERS file (top-level and members) by signature with its line range.
# Changed by: Claude
# Date: 2026-12-22
def js_member_ranges(tmp_path: Path) -> dict[str, tuple[int, int]]:
    from ml.evaluation.token_savings import definitions

    path = tmp_path / "members.js"
    path.write_text(JS_MEMBERS)
    return {item["sig"]: tuple(item["lines"]) for item in definitions(outline_file(path))}


# Input: tmp_path (Path)
# Output: None
# Processing: Class methods (static, getters, setters, async, generators, #private, arrow fields), object-literal methods, prototype and exports assignments and nested functions are listed with exact ranges.
# Changed by: Claude
# Date: 2026-12-22
def test_js_members_listed_with_ranges(tmp_path):
    found = js_member_ranges(tmp_path)
    for sig, lines in JS_MEMBER_RANGES.items():
        assert found.get(sig) == lines, (sig, found)


# Input: tmp_path (Path)
# Output: None
# Processing: Methods are members of their class; nested functions and a nested class's methods are members of the top-level function, "of" naming the direct parent.
# Changed by: Claude
# Date: 2026-12-22
def test_js_members_nest_under_parent(tmp_path):
    path = tmp_path / "members.js"
    path.write_text(JS_MEMBERS)
    items = {item["sig"]: item for item in outline_file(path)["items"]}
    assert [m["sig"] for m in items["class Cart"]["members"]][:3] == ["static from(list)", "get size()", "set size(n)"]
    outer = {m["sig"]: m.get("of") for m in items["outer(a)"]["members"]}
    assert outer == {"inner(b)": None, "helper = (c) =>": None, "class Local": None, "run()": "Local"}
    assert "parse(text)" in items and "Foo.prototype.bar(a, b)" in items


# Input: tmp_path (Path)
# Output: None
# Processing: read_symbol finds each new construct by bare name and by Owner.name (X.f for X.prototype.f, Class.method in a nested class).
# Changed by: Claude
# Date: 2026-12-22
def test_js_read_symbol_members(tmp_path):
    path = tmp_path / "members.js"
    path.write_text(JS_MEMBERS)
    expect = {"from": 2, "Cart.size": 5, "#secret": 17, "secret": 17, "Cart.onClick": 20, "walk": 14, "format": 31,
              "twice": 34, "later": 35, "bar": 39, "Foo.bar": 39, "Foo.prototype.bar": 39, "baz": 42, "exports.baz": 42,
              "qux": 45, "outer.inner": 49, "helper": 52, "Local.run": 56, "outer.run": 56, "Cart.total": 23}
    for name, start in expect.items():
        reply = read_symbol(path, name)
        assert reply.get("start") == start, (name, reply)
    assert read_symbol(path, "Cart.size").get("also_at") == [[8, 10]]  # the getter first, then the setter
    assert "Cart.load" in read_symbol(path, "Cart.lod")["did_you_mean"]


# Input: tmp_path (Path)
# Output: None
# Processing: TypeScript: overloads and interface members have no body and are not listed; a typed property in a class is a type, a class field arrow is a method; return types are skipped.
# Changed by: Claude
# Date: 2026-12-22
def test_ts_members(tmp_path):
    path = tmp_path / "a.ts"
    path.write_text("interface Store {\n  get(key: string): string;\n  onChange: (v: string) => void;\n}\n"
                    "function pick(a: string): string;\nfunction pick(a: any): any {\n  return a\n}\n"
                    "export class Box<T> {\n  private handler: (e: Event) => void;\n  public async open<K>(key: K): Promise<{ ok: boolean }> {\n"
                    "    return { ok: true }\n  }\n  close = async (why?: string): Promise<void> => {\n    this.done = why\n  }\n}\n")
    from ml.evaluation.token_savings import definitions

    found = {item["sig"]: tuple(item["lines"]) for item in definitions(outline_file(path))}
    assert found == {"type Store": (1, 4), "pick(a: any)": (6, 8), "class Box": (9, 17),
                     "async open(key: K)": (11, 13), "async close(why?: string)": (14, 16)}, found


# Input: tmp_path (Path)
# Output: None
# Processing: A function value bound by a dotted assignment or a const is not confused with a call in parentheses or an IIFE.
# Changed by: Claude
# Date: 2026-12-22
def test_js_not_functions(tmp_path):
    path = tmp_path / "a.js"
    path.write_text("const total = (a + b) * 2\nconst store = (() => {\n  return {}\n})()\nobj.size = (n)\n"
                    "if (ready) {\n  go()\n}\nconst real = (x) => x\n")
    sigs = [item["sig"] for item in outline_file(path)["items"]]
    assert sigs == ["real = (x) =>"], sigs
