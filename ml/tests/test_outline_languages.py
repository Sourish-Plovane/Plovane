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
