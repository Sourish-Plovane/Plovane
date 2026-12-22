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
