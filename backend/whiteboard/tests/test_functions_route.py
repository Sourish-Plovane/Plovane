"""GET /api/v1/whiteboard/code/functions: a file's functions, classes with methods, and calls between them."""
from __future__ import annotations

import pytest

from whiteboard_helpers import project

PY = ('"""Orders."""\n\n\n'
      "# Input: x (int)\n# Output: int\n# Processing: Double a number.\n# Changed by: Claude\n# Date: 2026-12-22\n"
      "def double(x):\n    return x * 2\n\n\n"
      "def total(items):\n    # double( in a comment is not a call\n    return sum(double(i) for i in items) + double(1)\n\n\n"
      "class Cart:\n    \"\"\"A shopping cart.\"\"\"\n\n    def add(self, x):\n        return self.check(x) and total([x])\n\n"
      "    def check(self, x):\n        return x > 0\n\n    def start(self):\n        return [self.check]\n")
JS = ("class Board {\n  constructor() { this.load() }\n  load() { return draw() }\n}\n\n"
      "function draw() {\n  return 1\n}\n\nconst constrain = (v) => draw(v)\n")


# Input: tmp_path (Path)
# Output: object
# Processing: A test client for a small project with one Python and one JavaScript file.
# Changed by: Claude
# Date: 2026-12-22
def client(tmp_path):
    pytest.importorskip("flask")
    from backend.whiteboard.server import create_app

    app = create_app(project(tmp_path, {"shop/orders.py": PY, "web/board.js": JS, "notes.md": "# hi\n"}))
    app.config["plovane_watch"] = False
    return app.test_client()


# Input: tmp_path (Path)
# Output: None
# Processing: Python: top-level functions and a class with methods, line ranges, docs and name-matched calls with counts.
# Changed by: Claude
# Date: 2026-12-22
def test_python_functions_and_calls(tmp_path):
    reply = client(tmp_path).get("/api/v1/whiteboard/code/functions?path=shop/orders.py").get_json()
    assert reply["ok"], reply
    data = reply["data"]
    assert [i["name"] for i in data["items"]] == ["double", "total", "Cart"]
    cart = data["items"][2]
    assert cart["kind"] == "class" and cart["doc"] == "A shopping cart."
    assert [m["name"] for m in cart["members"]] == ["add", "check", "start"]
    assert data["items"][0]["lines"] == [9, 10] and data["items"][0]["sig"].startswith("def double")
    calls = {(c["from"], c["to"]): c["count"] for c in data["calls"]}
    assert calls[("total", "double")] == 2          # the comment line does not count
    assert calls[("Cart.add", "Cart.check")] == 1 and calls[("Cart.add", "total")] == 1
    assert calls[("Cart.start", "Cart.check")] == 1  # a method handed on as self.check counts
    assert "# Processing: Double a number." in data["text"]


# Input: tmp_path (Path)
# Output: None
# Processing: JavaScript's flat outline is nested: methods inside the class's lines become members; keywords are not names.
# Changed by: Claude
# Date: 2026-12-22
def test_javascript_methods_nest_into_classes(tmp_path):
    data = client(tmp_path).get("/api/v1/whiteboard/code/functions?path=web/board.js").get_json()["data"]
    names = [i["name"] for i in data["items"]]
    assert names == ["Board", "draw", "constrain"]
    assert [m["name"] for m in data["items"][0]["members"]] == ["constructor", "load"]
    calls = {(c["from"], c["to"]) for c in data["calls"]}
    assert ("Board.constructor", "Board.load") in calls and ("Board.load", "draw") in calls and ("constrain", "draw") in calls


# Input: tmp_path (Path)
# Output: None
# Processing: Files outside the project or missing are refused; a file with no code gives no cards, not an error.
# Changed by: Claude
# Date: 2026-12-22
def test_bad_paths_and_plain_files(tmp_path):
    c = client(tmp_path)
    assert c.get("/api/v1/whiteboard/code/functions?path=../etc/passwd").status_code == 400
    assert c.get("/api/v1/whiteboard/code/functions").status_code == 400
    assert c.get("/api/v1/whiteboard/code/functions?path=nope.py").status_code == 404
    data = c.get("/api/v1/whiteboard/code/functions?path=notes.md").get_json()["data"]
    assert data["items"] == [] and data["calls"] == []


TOOL = ('"""A tool."""\n__all__ = ["run"]\n\n\n'
        "def run(x):\n    \"\"\"Calls helper(x) in prose only: helper( here is a docstring.\"\"\"\n    return _step(x)\n\n\n"
        "def _step(x):\n    label = 'helper(x)'\n    return sorted([x], key=_key)\n\n\n"
        "def _key(x):\n    return x\n\n\n"
        "def helper(x):\n    return x\n\n\n"
        "@command('go')\ndef _go():\n    return run(1)\n\n\n"
        "@property\ndef plain():\n    return 1\n\n\n"
        "def cli():\n    return 0\n\n\n"
        "if __name__ == \"__main__\":\n    cli()\n")
USER = "from pkg.tool import helper\nimport pkg.tool as t\n\nhelper(1)\nt.plain()\n"
WIDGET = ("import { util } from './util.js'\n"
          "export class Widget {\n  constructor() { this.onClick = handle.bind(this); this.draw() }\n"
          "  draw() { const s = 'paint(1)'; /* paint() */ return paint() }\n  _hidden() { return 1 }\n}\n\n"
          "function paint() {\n  const inner = () => 2\n  return inner() + tidy()\n}\n\n"
          "function handle() { return 1 }\n\nfunction tidy() { return 0 }\n\n"
          "function wire(el) { el.addEventListener('click', handle) }\n\nmodule.exports = { tidy }\n")
SETTER = "class Pen {\n  set colour(v) { this._c = v }\n  static make() { return new Pen() }\n}\n"
PAGE = "import { Widget } from './widget.js'\nconst w = new Widget()\nw.draw()\n"


# Input: tmp_path (Path)
# Output: None
# Processing: Python calls come from the syntax tree: names in docstrings and strings are not calls, a function handed on as key= is; entries are __all__, registering decorators, names run under __main__ and names other files import.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_python_calls_from_syntax_and_entry_points(tmp_path):
    from backend.whiteboard.functions import file_functions

    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "tool.py").write_text(TOOL)
    (tmp_path / "pkg" / "use.py").write_text(USER)
    (tmp_path / "pkg" / "other.py").write_text("def helper():\n    return 'tool'\n")  # names tool but does not import it
    data = file_functions(tmp_path, "pkg/tool.py")
    calls = {(c["from"], c["to"]) for c in data["calls"]}
    assert ("run", "_step") in calls and ("_step", "_key") in calls and ("_go", "run") in calls
    assert not any(t == "helper" for _, t in calls), calls  # only a docstring and a string say helper(
    cards = {c["name"]: c for c in data["items"]}
    assert cards["run"]["entry"] == "exported"
    assert cards["_go"]["entry"] == "registered by @command"
    assert cards["cli"]["entry"] == "run as a script"
    assert cards["helper"]["entry"] == "used by 1 other file" and cards["helper"]["used_by"] == 1
    assert cards["plain"]["entry"] == "used by 1 other file"  # t.plain() through the module alias; @property is no registration
    assert "entry" not in cards["_step"] and cards["_step"]["public"] is False and cards["run"]["public"] is True


# Input: tmp_path (Path)
# Output: None
# Processing: JavaScript calls ignore strings and comments, count name.bind(...) and a function passed as an argument, keep a holder's own calls next to its nested function's; export / module.exports and outside method use are entries.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_javascript_calls_and_entry_points(tmp_path):
    from backend.whiteboard.functions import file_functions

    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "widget.js").write_text(WIDGET)
    (tmp_path / "web" / "page.js").write_text(PAGE)
    data = file_functions(tmp_path, "web/widget.js")
    calls = {(c["from"], c["to"]): c["count"] for c in data["calls"]}
    assert calls[("Widget.draw", "paint")] == 1  # the string and the comment do not count
    assert ("Widget.constructor", "handle") in calls and ("wire", "handle") in calls
    assert ("Widget.constructor", "Widget.draw") in calls and ("paint", "tidy") in calls
    cards = {c["name"]: c for c in data["items"]}
    assert cards["Widget"]["entry"] == "exported" and cards["tidy"]["entry"] == "exported"
    draw = next(m for m in cards["Widget"]["members"] if m["name"] == "draw")
    assert draw["entry"] == "used by 1 other file"
    hidden = next(m for m in cards["Widget"]["members"] if m["name"] == "_hidden")
    assert "entry" not in hidden and hidden["public"] is False
    assert "entry" not in cards["paint"]
    (tmp_path / "web" / "pen.js").write_text(SETTER)
    pen = file_functions(tmp_path, "web/pen.js")["items"][0]
    assert [m["name"] for m in pen["members"]] == ["colour", "make"]  # set colour(v): the name, not the keyword


ENUM_JAVA = ("package a;\n\npublic enum Level {\n  LOW(1), HIGH(2);\n\n  private final int value;\n\n"
             "  Level(int value) {\n    this.value = value;\n  }\n\n  public int getValue() {\n    return value;\n  }\n\n"
             "  public static Level fromValue(int v) {\n    for (Level l : values()) {\n      if (l.getValue() == v) return l;\n"
             "    }\n    return LOW;\n  }\n}\n")
OBJECT_KT = ("package a\n\nobject Log {\n  fun info(text: String) {\n    write(text)\n  }\n\n"
             "  fun write(text: String) {\n    println(text)\n  }\n}\n")


# Input: tmp_path (Path)
# Output: None
# Processing: A Java enum and a Kotlin object are classes named by their own name (not "enum" / "object") holding their methods, with the calls between them; name_of and is_class read Kotlin/Swift declarations.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_enums_and_kotlin_objects_hold_their_methods(tmp_path):
    from backend.whiteboard.functions import file_functions, is_class, name_of

    (tmp_path / "Level.java").write_text(ENUM_JAVA)
    (tmp_path / "Log.kt").write_text(OBJECT_KT)
    level = file_functions(tmp_path, "Level.java")["items"]
    assert [(c["name"], c["kind"]) for c in level] == [("Level", "class")], level
    assert {"getValue", "fromValue"} <= {m["name"] for m in level[0]["members"]}
    log = file_functions(tmp_path, "Log.kt")
    assert [(c["name"], c["kind"]) for c in log["items"]] == [("Log", "class")]
    assert [m["name"] for m in log["items"][0]["members"]] == ["info", "write"]
    assert ("Log.info", "Log.write") in {(c["from"], c["to"]) for c in log["calls"]}
    assert (name_of("companion object"), is_class("companion object")) == ("Companion", True)
    assert (name_of("companion object Factory"), name_of("enum class Mode"), name_of("data class Item(val a: Int)")) == ("Factory", "Mode", "Item")
    assert is_class("protocol Delegate") and is_class("sealed interface R") and name_of("extension UIView") == "UIView"
    assert (name_of("def object_names(code)"), is_class("def record(x)"), name_of("fun build(): X")) == ("object_names", False, "build")
