"""The reliability fixes: renames follow real references, classes and methods
appear as blocks, relative imports are drawn, moves fix imports, and layout
reaches blocks inside folders. Where it matters the result is executed, not
just read."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from whiteboard_helpers import fails, ok, project

PKG = {
    "pkg/__init__.py": "",
    "pkg/orders.py": (
        '"""Orders."""\n'
        "from .util import helper\n\n"
        '__all__ = ["total"]\n\n\n'
        "def total(items):\n"
        "    result = helper()\n"
        "    for item in items:\n"
        "        result += item\n"
        "    return result\n\n\n"
        "class Cart:\n"
        "    def __init__(self):\n"
        "        self.items = []\n\n"
        "    def add(self, item):\n"
        "        self.items.append(item)\n"
        "        return self\n\n"
        "    def size(self):\n"
        "        return len(self.add(0).items)\n"
    ),
    "pkg/util.py": "def helper():\n    return 0\n",
    "pkg/report.py": (
        "def summary(rows):\n"
        "    total = len(rows)\n"
        '    return f"{total} rows"\n'
    ),
    "app.py": (
        "import pkg.orders\n"
        "from pkg import orders as o\n"
        "from pkg.orders import total, Cart\n"
        "from pkg.orders import total as t\n\n\n"
        "def shadow(total):\n"
        "    return total\n\n\n"
        "print(total([1, 2]), pkg.orders.total([3]), o.total([4]), t([5]), shadow(6), Cart().size())\n"
    ),
}

EXPECTED = "3 3 4 5 6 1\n"


# Input: root (Path)
# Output: str
# Processing: Run app.py in the project and return what it printed.
# Changed by: Sourish
# Date: 2026-10-22
def run_app(root) -> str:
    done = subprocess.run([sys.executable, "app.py"], cwd=root, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a function rename follows every real reference and nothing else.
# Changed by: Sourish
# Date: 2026-10-22
def test_rename_follows_real_references_only(tmp_path):
    ws = project(tmp_path, PKG)
    assert run_app(tmp_path) == EXPECTED
    ok(ws, "/project import")
    ok(ws, "/block split orders.py --by function")
    changed = ok(ws, "/block rename orders-py-total sum_items")["files_changed"]
    assert changed == ["app.py", "pkg/orders.py"]
    report = (tmp_path / "pkg/report.py").read_text()
    assert "total = len(rows)" in report  # the unrelated local is untouched
    app = (tmp_path / "app.py").read_text()
    assert "def shadow(total):\n    return total" in app  # a parameter of the same name is untouched
    assert "from pkg.orders import sum_items as t" in app and "t([5])" in app
    assert '__all__ = ["sum_items"]' in (tmp_path / "pkg/orders.py").read_text()
    assert run_app(tmp_path) == EXPECTED


# Input: tmp_path (Path)
# Output: None
# Processing: Check that classes and methods become blocks and steps.
# Changed by: Sourish
# Date: 2026-10-22
def test_classes_and_methods_are_blocks(tmp_path):
    ws = project(tmp_path, PKG)
    ok(ws, "/project import")
    created = ok(ws, "/block split orders.py --by function")["created"]
    assert {"orders-py-cart", "orders-py-cart-add", "orders-py-cart-size", "orders-py-total"} <= set(created)
    assert ws.board.block("orders-py-cart").kind == "class"
    assert ws.board.block("orders-py-cart-add").parent == "orders-py-cart"
    steps = ok(ws, "/blocks view pkg/orders.py --detail 2")["steps"]
    assert {"Cart.__init__", "Cart.add", "Cart.size", "total"} == {s["function"] for s in steps}
    assert "def add(self, item)" in ok(ws, "/block info orders-py-cart-add")["code"]


# Input: tmp_path (Path)
# Output: None
# Processing: Check that renaming a method or class keeps the program working.
# Changed by: Sourish
# Date: 2026-10-22
def test_rename_method_and_class(tmp_path):
    ws = project(tmp_path, PKG)
    ok(ws, "/project import")
    ok(ws, "/block split orders.py --by function")
    ok(ws, "/block rename orders-py-cart-add push")
    orders = (tmp_path / "pkg/orders.py").read_text()
    assert "def push(self, item)" in orders and "self.push(0)" in orders
    ok(ws, "/block rename orders-py-cart Basket")
    assert "Basket().size()" in (tmp_path / "app.py").read_text()
    assert ws.board.block("orders-py-cart-add").symbol == "Basket.push"  # ids stay stable
    assert run_app(tmp_path) == EXPECTED


# Input: tmp_path (Path)
# Output: None
# Processing: Check that deleting a class's methods keeps the class valid Python.
# Changed by: Sourish
# Date: 2026-10-22
def test_deleting_methods_keeps_the_class_valid(tmp_path):
    ws = project(tmp_path, {"shapes.py": "class Shape:\n    def area(self):\n        return 0\n"})
    ok(ws, "/project import")
    ok(ws, "/block split shapes.py --by function")
    ok(ws, "/block delete shapes-py-shape-area", confirm=True)
    text = (tmp_path / "shapes.py").read_text()
    compile(text, "shapes.py", "exec")
    assert "pass" in text and "def area" not in text


# Input: tmp_path (Path)
# Output: None
# Processing: Check that relative imports are drawn as arrows.
# Changed by: Sourish
# Date: 2026-10-22
def test_relative_imports_are_drawn(tmp_path):
    ws = project(tmp_path, PKG | {"pkg/sub/__init__.py": "", "pkg/sub/deep.py": "from .. import util\nfrom ..orders import total\n"})
    ok(ws, "/project import")
    arrows = {(a.source, a.target) for a in ws.board.arrows.values()}
    assert ("orders-py", "util-py") in arrows
    assert ("deep-py", "util-py") in arrows and ("deep-py", "orders-py") in arrows


# Input: tmp_path (Path)
# Output: None
# Processing: Check that moving and renaming Python files fixes every import, and undo restores them.
# Changed by: Sourish
# Date: 2026-10-22
def test_moving_python_files_fixes_imports(tmp_path):
    ws = project(tmp_path, PKG | {"lib/__init__.py": ""})
    ok(ws, "/project import")
    moved = ok(ws, "/block move util.py --into lib")
    assert moved["imports_updated"] == ["pkg/orders.py"]
    assert "from lib.util import helper" in (tmp_path / "pkg/orders.py").read_text()
    assert run_app(tmp_path) == EXPECTED
    moved = ok(ws, "/block move orders.py --into lib")
    assert moved["imports_updated"] == ["app.py"]
    app = (tmp_path / "app.py").read_text()
    assert "import lib.orders" in app and "lib.orders.total([3])" in app and "from lib import orders as o" in app
    assert run_app(tmp_path) == EXPECTED
    ok(ws, "/block rename orders.py shop.py")
    assert "from lib.shop import total, Cart" in (tmp_path / "app.py").read_text()
    assert run_app(tmp_path) == EXPECTED
    for _ in range(3):
        ok(ws, "/undo")
    assert (tmp_path / "app.py").read_text() == PKG["app.py"]
    assert run_app(tmp_path) == EXPECTED


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a moved file's own relative imports are rewritten.
# Changed by: Sourish
# Date: 2026-10-22
def test_a_moved_files_relative_imports_still_resolve(tmp_path):
    ws = project(tmp_path, PKG | {"lib/__init__.py": ""})
    ok(ws, "/project import")
    moved = ok(ws, "/block move orders.py --into lib")
    assert set(moved["imports_updated"]) == {"app.py", "lib/orders.py"}
    assert "from pkg.util import helper" in (tmp_path / "lib/orders.py").read_text()
    assert run_app(tmp_path) == EXPECTED


# Input: tmp_path (Path)
# Output: None
# Processing: Check that renaming a package folder fixes the imports into it.
# Changed by: Sourish
# Date: 2026-10-22
def test_renaming_a_package_fixes_imports(tmp_path):
    ws = project(tmp_path, PKG)
    ok(ws, "/project import")
    result = ok(ws, "/block rename pkg shop")
    assert "app.py" in result["files_changed"]
    assert "from shop.orders import total, Cart" in (tmp_path / "app.py").read_text()
    assert run_app(tmp_path) == EXPECTED


# Input: tmp_path (Path)
# Output: None
# Processing: Check that moving JavaScript files fixes relative imports both ways.
# Changed by: Sourish
# Date: 2026-10-22
def test_moving_js_files_fixes_relative_imports(tmp_path):
    ws = project(tmp_path, {"web/index.js": "import { x } from './lib';\nconst y = require('./util.js');\n",
                            "web/lib.js": "import { helper } from './util';\nexport const x = 1;\n",
                            "web/util.js": "export function helper() { return 1; }\n",
                            "web/shared/keep.js": ""})
    ok(ws, "/project import")
    ok(ws, "/block move lib.js --into web/shared")
    assert "from './shared/lib'" in (tmp_path / "web/index.js").read_text()
    assert "from '../util'" in (tmp_path / "web/shared/lib.js").read_text()
    ok(ws, "/block move util.js --into web/shared")
    index = (tmp_path / "web/index.js").read_text()
    assert "require('./shared/util.js')" in index
    assert "from './util'" in (tmp_path / "web/shared/lib.js").read_text()


# Input: tmp_path (Path)
# Output: None
# Processing: Check that layout arranges blocks inside folders too.
# Changed by: Sourish
# Date: 2026-10-22
def test_layout_reaches_blocks_inside_folders(tmp_path):
    ws = project(tmp_path, {"src/a.py": "import src.b\n", "src/b.py": "import src.c\n", "src/c.py": ""})
    ok(ws, "/project import")
    for ref in ("a.py", "b.py", "c.py"):
        ok(ws, f"/place {ref} --at 0,0")
    moved = ok(ws, "/layout left-to-right --layer 3")["moved"]
    assert set(moved) == {"a-py", "b-py", "c-py"}
    xs = [ws.board.block(f).x for f in ("a.py", "b.py", "c.py")]
    assert xs == sorted(xs) and len(set(xs)) == 3
    folder = ws.board.block("src")
    assert all(ws.board.block(f).x + ws.board.block(f).w <= folder.w for f in ("a.py", "b.py", "c.py"))


# Input: tmp_path (Path)
# Output: None
# Processing: Check that rename refuses names that are not identifiers.
# Changed by: Sourish
# Date: 2026-10-22
def test_rename_rejects_bad_identifiers(tmp_path):
    ws = project(tmp_path, PKG)
    ok(ws, "/project import")
    ok(ws, "/block split orders.py --by function")
    assert fails(ws, "/block rename orders-py-total 'two words'") == "INVALID_ARGS"


# Input: tmp_path (Path)
# Output: None
# Processing: Check that test files are mapped and their imports fixed on a move.
# Changed by: Sourish
# Date: 2026-10-22
def test_test_files_are_part_of_the_project(tmp_path):
    ws = project(tmp_path, PKG | {"tests/test_orders.py": "from pkg.orders import total\n\n\ndef test_total():\n"
                                                      "    assert total([1]) == 1\n", "lib/__init__.py": ""})
    ok(ws, "/project import")
    assert ws.board.block_for_path("tests/test_orders.py") is not None
    assert "tests/test_orders.py" in ok(ws, "/block move orders.py --into lib")["imports_updated"]
    assert "from lib.orders import total" in (tmp_path / "tests/test_orders.py").read_text()


# Input: root (Path)
# Output: dict[str, bytes]
# Processing: Every project file outside .plovane with its bytes, to prove a refused command changed nothing on disk.
# Changed by: Claude Code
# Date: 2026-12-23
def on_disk(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and ".plovane" not in p.parts and p.suffix != ".plo" and "__pycache__" not in p.parts}


BAD_NAMES = ("has space", "2fast", "class", 'my "odd" <name>', "my-shop", "v1.2", "None")


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a package folder cannot get a name Python cannot import, by rename: the reason is given, no file changes, and a good name still works afterwards.
# Changed by: Claude Code
# Date: 2026-12-23
def test_a_package_cannot_be_renamed_to_a_name_python_cannot_import(tmp_path):
    ws = project(tmp_path, PKG)
    ok(ws, "/project import")
    before, board = on_disk(tmp_path), ws.board.to_dict()
    for name in BAD_NAMES:
        reply = ws.execute("block.rename", {"block": "pkg", "name": name})
        assert not reply["ok"], f"{name!r} was accepted"
        assert reply["error"]["code"] == "INVALID_ARGS" and name in reply["error"]["message"]
        assert "import" in reply["error"]["message"]
        assert on_disk(tmp_path) == before and ws.board.to_dict() == board, name
    ok(ws, "/block rename pkg shop")
    assert run_app(tmp_path) == EXPECTED


# Input: tmp_path (Path)
# Output: None
# Processing: Check that an imported Python file, and a package nested in another, are held to the same rule, and that moving a package into a folder Python cannot import is refused too.
# Changed by: Claude Code
# Date: 2026-12-23
def test_the_import_name_rule_covers_files_nested_packages_and_moves(tmp_path):
    ws = project(tmp_path, PKG | {"my-scripts/run.py": "print(1)\n", "big/__init__.py": "", "big/inner/__init__.py": "",
                                  "big/inner/tool.py": "T = 1\n", "use.py": "from big.inner.tool import T\n"})
    ok(ws, "/project import")
    before = on_disk(tmp_path)
    for ref, name in (("pkg/orders.py", "order list.py"), ("pkg/orders.py", "class.py"), ("pkg/orders.py", "orders.txt"),
                      ("big/inner", "in ner"), ("big/inner/tool.py", "2tool.py")):
        assert ws.execute("block.rename", {"block": ref, "name": name})["error"]["code"] == "INVALID_ARGS", (ref, name)
    for ref in ("pkg", "pkg/orders.py", "big/inner"):
        assert ws.execute("block.move", {"block": ref, "into": "my-scripts"})["error"]["code"] == "INVALID_ARGS", ref
    assert ws.execute("block.group", {"blocks": ["pkg"], "name": "my things", "kind": "folder"})["error"]["code"] == "INVALID_ARGS"
    assert on_disk(tmp_path) == before
    assert run_app(tmp_path) == EXPECTED


# Input: tmp_path (Path)
# Output: None
# Processing: Check that names nothing imports stay free: a scripts folder, a script, a folder that was never importable, and files of other kinds.
# Changed by: Claude Code
# Date: 2026-12-23
def test_names_nothing_imports_are_still_allowed(tmp_path):
    ws = project(tmp_path, PKG | {"tools/build.py": "print(1)\n", "docs/conf.py": "x = 1\n", "web-app/x.js": "export const x = 1\n"})
    ok(ws, "/project import")
    for ref, name in (("tools/build.py", "build-all.py"), ("tools", "my tools"), ("docs", "the docs"), ("web-app", "web app")):
        reply = ws.execute("block.rename", {"block": ref, "name": name})
        assert reply["ok"], (ref, name, reply["error"])
    assert (tmp_path / "my tools/build-all.py").is_file() and (tmp_path / "web app/x.js").is_file()


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a JavaScript folder or file others import cannot get a quote or a backslash in its name, which would end the import's string early.
# Changed by: Claude Code
# Date: 2026-12-23
def test_an_imported_js_folder_cannot_get_a_quote_in_its_name(tmp_path):
    ws = project(tmp_path, {"web/index.js": "import { x } from './lib/a.js';\n", "web/lib/a.js": "export const x = 1;\n",
                            "web/lib/b.js": "import { x } from './a.js';\n"})
    ok(ws, "/project import")
    before = on_disk(tmp_path)
    for ref, name in (("web/lib", "o'lib"), ("web/lib", 'my "odd" lib'), ("web/lib", "back\\slash"), ("web/lib/a.js", "a'.js")):
        assert ws.execute("block.rename", {"block": ref, "name": name})["error"]["code"] == "INVALID_ARGS", (ref, name)
        assert on_disk(tmp_path) == before
    ok(ws, "/block rename web/lib \"my lib\"")
    assert "from './my lib/a.js'" in (tmp_path / "web/index.js").read_text()


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a function cannot be renamed to a word its language keeps for itself, which would leave a file that does not run.
# Changed by: Claude Code
# Date: 2026-12-23
def test_a_function_cannot_be_renamed_to_a_reserved_word(tmp_path):
    ws = project(tmp_path, PKG | {"web/a.js": "export function load() { return 1; }\n"})
    ok(ws, "/project import")
    ok(ws, "/block split pkg/orders.py --by function")
    ok(ws, "/block split web/a.js --by function")
    before = on_disk(tmp_path)
    for ref, name in (("orders-py-total", "class"), ("orders-py-total", "None"), ("orders-py-cart", "def"), ("a-js-load", "delete")):
        assert fails(ws, f"/block rename {ref} {name}") == "INVALID_ARGS", (ref, name)
    assert on_disk(tmp_path) == before
    ok(ws, "/block rename a-js-load None")  # not reserved in JavaScript


# Input: tmp_path (Path)
# Output: None
# Processing: Check the names a Python import can spell but not use: a package's __init__.py under another name, a top folder named like one of Python's own modules, and letters Python reads as others. Nothing changes on disk, and all stay free for what nothing imports.
# Changed by: Claude Code
# Date: 2026-12-24
def test_names_python_would_look_up_somewhere_else_are_refused(tmp_path):
    ws = project(tmp_path, PKG | {"plain/tool.py": "T = 1\n", "use.py": "from plain.tool import T\n", "loose/__init__.py": "", "free/a.py": "A = 1\n"})
    ok(ws, "/project import")
    before = on_disk(tmp_path)
    for ref, name in (("pkg/__init__.py", "ok_name.py"), ("plain", "json"), ("pkg", "json"), ("plain", "ﬁle"), ("pkg/orders.py", "ﬁle.py")):
        assert ws.execute("block.rename", {"block": ref, "name": name})["error"]["code"] == "INVALID_ARGS", (ref, name)
        assert on_disk(tmp_path) == before
    assert ws.execute("block.move", {"block": "pkg/__init__.py", "into": "plain"})["error"]["code"] == "INVALID_ARGS"
    assert on_disk(tmp_path) == before
    ok(ws, "/block rename loose/__init__.py start.py")
    ok(ws, "/block rename free json")
    assert run_app(tmp_path) == EXPECTED


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a rename to the name a block already has says so instead of failing, and that spaces around a new name are dropped, so undo leaves nothing behind.
# Changed by: Claude Code
# Date: 2026-12-24
def test_renaming_to_the_same_name_or_with_spaces_around_it(tmp_path):
    ws = project(tmp_path, PKG | {"plain/note.py": "N = 1\n"})
    ok(ws, "/project import")
    before = on_disk(tmp_path)
    for ref, name in (("pkg", "pkg"), ("pkg/orders.py", "orders.py"), ("plain", "plain")):
        assert ws.execute("block.rename", {"block": ref, "name": name})["error"]["code"] == "CONFLICT", ref
    assert ws.execute("block.rename", {"block": "plain", "name": "  "})["error"]["code"] == "INVALID_ARGS"
    assert on_disk(tmp_path) == before
    ok(ws, '/block rename plain "trail "')
    assert (tmp_path / "trail/note.py").is_file() and not (tmp_path / "trail ").exists()
    ok(ws, "/undo")
    assert on_disk(tmp_path) == before and not (tmp_path / "trail").exists()


# Input: tmp_path (Path)
# Output: None
# Processing: Check the names a JavaScript import would read as something else (#, ?, %), an imported script losing its script ending, and every word strict JavaScript keeps for itself.
# Changed by: Claude Code
# Date: 2026-12-24
def test_js_names_an_import_or_a_module_cannot_use_are_refused(tmp_path):
    ws = project(tmp_path, {"web/index.js": "import { load } from './lib/a.js';\nload();\n", "web/lib/a.js": "export function load() { return 1; }\n",
                            "web/alone.js": "console.log(1);\n"})
    ok(ws, "/project import")
    ok(ws, "/block split web/lib/a.js --by function")
    before = on_disk(tmp_path)
    for ref, name in (("web/lib", "lib#1"), ("web/lib", "li?b"), ("web/lib/a.js", "a%20b.js"), ("web/lib/a.js", "a.json"), ("web/lib/a.js", "a.txt"),
                      *(("a-js-load", word) for word in ("package", "interface", "private", "protected", "public", "implements", "arguments", "eval"))):
        assert ws.execute("block.rename", {"block": ref, "name": name})["error"]["code"] == "INVALID_ARGS", (ref, name)
        assert on_disk(tmp_path) == before
    ok(ws, "/block rename web/alone.js alone#1.txt")
    ok(ws, "/block rename web/lib/a.js b.mjs")
    assert "from './lib/b.mjs'" in (tmp_path / "web/index.js").read_text()


# Input: tmp_path (Path)
# Output: None
# Processing: Check that lines importing several modules of a package follow a rename or a move of one of them, in every way Python lets such a line be written: with and without brackets, over several lines, renamed with as, after another statement, and relative.
# Changed by: Claude Code
# Date: 2026-12-24
def test_lines_importing_several_modules_follow_a_rename_and_a_move(tmp_path):
    parts = {"shop/__init__.py": "", "other/__init__.py": "", "shop/sub/__init__.py": "",
             **{f"shop/{name}.py": f"NAME = {name!r}\n" for name in ("alpha", "beta", "gamma")},
             "shop/near.py": "from . import alpha, beta\nfrom .gamma import NAME as G\nSEEN = alpha.NAME + beta.NAME + G\n",
             "shop/sub/deep.py": "from .. import (alpha,\n                beta)\nSEEN = alpha.NAME + beta.NAME\n"}
    app = (
        "from shop import alpha, beta\n"
        "from shop import alpha as first, beta as second  # both\n"
        "from shop import (\n    beta as b,  # the second\n    alpha as a,  # the first\n    gamma,\n)\n"
        "from shop import (gamma as g, alpha)\n"
        "from shop import beta as bb, \\\n    alpha as aa\n"
        "import sys; from shop import alpha as x, gamma as y\n"
        "if sys: from shop import gamma as z, alpha as w\n"
        "from shop import near\nfrom shop.sub import deep\n\n\n"
        "def late():\n    from shop import beta, alpha\n    return alpha.NAME + beta.NAME\n\n\n"
        "print(alpha.NAME, beta.NAME, first.NAME, second.NAME, a.NAME, b.NAME, gamma.NAME, g.NAME, aa.NAME, bb.NAME, x.NAME, y.NAME,\n"
        "      z.NAME, w.NAME, near.SEEN, deep.SEEN, late())\n")
    ws = project(tmp_path, parts | {"app.py": app})
    ok(ws, "/project import")
    expected = run_app(tmp_path)
    before = on_disk(tmp_path)
    find = lambda path: next(b.id for b in ws.board.blocks.values() if b.path == path)
    ok(ws, f"/block rename {find('shop/alpha.py')} first_one.py")
    assert run_app(tmp_path) == expected
    text = (tmp_path / "app.py").read_text()
    assert "# both" in text and "# the second" in text and "# the first" in text  # comments beside the names stay
    ok(ws, f"/block move {find('shop/first_one.py')} --into {find('other')}")
    assert run_app(tmp_path) == expected
    assert "from other import first_one as alpha" in (tmp_path / "app.py").read_text()
    ok(ws, f"/block rename {find('shop/beta.py')} second_one.py")
    assert run_app(tmp_path) == expected
    ok(ws, f"/block move {find('shop/near.py')} --into {find('other')}")
    assert run_app(tmp_path) == expected
    for _ in range(4):
        ok(ws, "/undo")
    assert on_disk(tmp_path) == before


# Input: tmp_path (Path)
# Output: None
# Processing: Check that lines importing several modules follow a whole package when it is renamed, also one with no __init__.py, and one moved into another.
# Changed by: Claude Code
# Date: 2026-12-24
def test_lines_importing_several_modules_follow_their_package(tmp_path):
    ws = project(tmp_path, {
        "plain/one.py": "N = 1\n", "plain/two.py": "N = 2\n", "home/__init__.py": "", "real/__init__.py": "",
        "real/one.py": "from . import two, three\nN = two.N + three.N\n", "real/two.py": "N = 5\n", "real/three.py": "N = 6\n",
        "app.py": "from plain import one, two\nfrom real import (one as r1,\n                  two as r2)\nprint(one.N, two.N, r1.N, r2.N)\n"})
    ok(ws, "/project import")
    expected = run_app(tmp_path)
    find = lambda path: next(b.id for b in ws.board.blocks.values() if b.path == path)
    ok(ws, f"/block rename {find('plain')} simple")
    assert run_app(tmp_path) == expected
    ok(ws, f"/block rename {find('real')} actual")
    assert run_app(tmp_path) == expected
    ok(ws, f"/block move {find('actual')} --into {find('home')}")
    assert run_app(tmp_path) == expected


# Input: tmp_path (Path), files (dict[str, str]), steps (list[tuple[str, str]]: "rename" or "move", path, new name or folder), entry (list[str])
# Output: Path
# Processing: Run a project, rename or move files in it, and check that Python still prints the same after each step, and that undo puts every byte back.
# Changed by: Claude Code
# Date: 2026-12-24
def still_runs(tmp_path, files, steps, entry=("app.py",), paths=("",)):
    ws = project(tmp_path, files)
    ok(ws, "/project import")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(str(tmp_path / p) for p in paths), "PYTHONDONTWRITEBYTECODE": "1"}

    # Input: none
    # Output: list[str]
    # Processing: What each entry file prints.
    # Changed by: Claude Code
    # Date: 2026-12-24
    def shown():
        out = []
        for name in entry:
            done = subprocess.run([sys.executable, name], cwd=tmp_path, env=env, capture_output=True, text=True)
            assert done.returncode == 0, f"{name}: {done.stderr}\n{(tmp_path / name).read_text(encoding='utf-8')}"
            out.append(done.stdout)
        return out

    expected, before = shown(), on_disk(tmp_path)
    for how, path, to in steps:
        block = next(b.id for b in ws.board.blocks.values() if b.path == path)
        into = f"--into {next(b.id for b in ws.board.blocks.values() if b.path == to)}" if how == "move" else to
        ok(ws, f"/block {how} {block} {into}")
        assert shown() == expected
    after = {p: (tmp_path / p).read_text(encoding="utf-8") for p in on_disk(tmp_path) if p.endswith(".py")}
    for _ in steps:
        ok(ws, "/undo")
    assert on_disk(tmp_path) == before
    return after


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a rename leaves every file alone that has nothing to do with it, whatever is written in it: page breaks and other line-like characters, comments between names, backslashes, names outside ASCII.
# Changed by: Claude Code
# Date: 2026-12-24
def test_an_unrelated_rename_changes_no_other_file(tmp_path):
    files = {"pkg/__init__.py": "", "pkg/alpha.py": "N = 1\n", "pkg/beta.py": "N = 2\n", "spare.py": "S = 1\n",
             "café/__init__.py": "", "café/un.py": "N = 3\n", "café/deux.py": "N = 4\n",
             "feed.py": "import os\n\x0c\nfrom pkg import alpha, beta\nA = '\x85 \u2028'\nfrom pkg import (beta as b,  # why\n    alpha as a)\n",
             "accent.py": "from café import (un,  # why\n                  deux)\n",
             "slash.py": "from pkg \\\n    import alpha, beta\n", "app.py": "import feed, accent, slash\nprint(feed.A, accent.un.N, slash.beta.N)\n"}
    ws = project(tmp_path, files)
    ok(ws, "/project import")
    before = on_disk(tmp_path)
    find = lambda path: next(b.id for b in ws.board.blocks.values() if b.path == path)
    result = ok(ws, f"/block rename {find('spare.py')} extra.py")
    assert result["files_changed"] == ["extra.py"] and {k: v for k, v in on_disk(tmp_path).items() if k != "extra.py"} == \
        {k: v for k, v in before.items() if k != "spare.py"}
    after = still_runs(tmp_path / "again", files, [("rename", "pkg/alpha.py", "first.py"), ("rename", "café/deux.py", "two.py")])
    assert "# why" in after["feed.py"] and "# why" in after["accent.py"] and "\x0c" in after["feed.py"]


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a function a package takes from its file of the same name is still the function after that file is renamed or moved, however the package names it.
# Changed by: Claude Code
# Date: 2026-12-24
@pytest.mark.parametrize("inside", ["from .retry import retry\nfrom .wait import wait\n", "from .retry import *\nfrom .wait import wait\n",
                                    "from tool.retry import retry\nfrom tool.wait import wait\n"])
def test_a_function_named_like_its_file_stays_a_function(tmp_path, inside):
    files = {"tool/__init__.py": inside, "tool/retry.py": "def retry():\n    return 'again'\n", "tool/wait.py": "def wait():\n    return 'soon'\n",
             "other/__init__.py": "", "one.py": "from tool import retry\nprint(retry())\n",
             "app.py": ("import tool\nfrom tool import retry, wait\nfrom tool.retry import retry as r\nimport sys, tool.retry as named\n"
                        "if sys: import tool.retry as inline\nprint(retry(), wait(), r(), tool.retry(), named(), inline())\n")}
    after = still_runs(tmp_path, files, [("rename", "tool/retry.py", "again.py"), ("move", "tool/again.py", "other")], ("app.py", "one.py"))
    assert "from tool import retry, wait\n" in after["app.py"] and after["one.py"] == files["one.py"]


# Input: tmp_path (Path)
# Output: None
# Processing: Check that every use of a renamed module in a file follows, and that text and other names that only look like it do not.
# Changed by: Claude Code
# Date: 2026-12-24
def test_every_use_of_a_renamed_module_follows_and_nothing_else_does(tmp_path):
    files = {"config.py": "import json\nVALUE = 3\ndef load():\n    return VALUE\n", "config.json": "{}", "lib/__init__.py": "",
             "pkg/__init__.py": "VERSION = 9\nfrom .alpha import f as run\n", "pkg/alpha.py": "class T: pass\ndef f():\n    return 'f'\n",
             "pkg/delta/__init__.py": "from . import one\n", "pkg/delta/one.py": "def f():\n    return 'one'\n",
             "again.py": "import config\nHERE = config.VALUE\n", "relay.py": "from again import config\nprint(config.VALUE)\n",
             "shadow.py": "import config\nsettings = 5\ndef pick(settings):\n    return config.VALUE + settings\nprint(pick(1), settings)\n",
             "maybe.py": "try:\n    import config\nexcept ImportError:\n    config = None\nprint(config and config.VALUE)\n",
             "app.py": ("import config\nimport pkg\nimport pkg.alpha\nfrom pkg import delta\nfrom unittest.mock import patch\n\n\n"
                        "def show(config):\n    return config + 1\n\n\n"
                        "def typed(x: 'pkg.alpha.T', y: \"config.json\" = None) -> 'pkg.alpha.T':\n    return x\n\n\n"
                        "m = pkg.alpha\nkeep = config\n"
                        "with patch('config.load', lambda: 'fake'), patch(\"pkg.alpha.f\", lambda: 'fake too'):\n    print(config.load(), pkg.alpha.f())\n"
                        "print(m.f(), keep.VALUE, show(1), sorted(k for k in vars(config) if k == 'VALUE'), open('config.json').read(),\n"
                        "      f'{config.VALUE} config.VALUE', pkg.VERSION, pkg.run(), delta.one.f(), pkg.delta.one.f(), pkg\n      .alpha.f(),\n"
                        "      [config for config in (1, 2)], (lambda config: config)(4), typed(1))\n")}
    after = still_runs(tmp_path, files, [("rename", "config.py", "settings.py"), ("rename", "pkg/alpha.py", "beta.py"),
                                         ("rename", "pkg/delta/one.py", "uno.py"), ("move", "settings.py", "lib"), ("move", "pkg/beta.py", "lib")],
                       ("app.py", "relay.py", "shadow.py", "maybe.py"))
    assert "open('config.json')" in after["app.py"] and "} config.VALUE'" in after["app.py"]


# Input: tmp_path (Path)
# Output: None
# Processing: Check the layouts Python finds by its search path: a script beside its helpers, a src folder used by scripts and tests, relative imports in it, and a file that starts with a byte order mark.
# Changed by: Claude Code
# Date: 2026-12-24
def test_neighbours_and_a_src_folder_follow_a_rename(tmp_path):
    files = {"tools/script.py": "import helper, second\nfrom helper import N as M\nprint(helper.N, second.N, M)\n", "tools/helper.py": "N = 1\n",
             "tools/second.py": "N = 2\n", "tools/kit/__init__.py": "", "src/core/__init__.py": "from . import red\nfrom .blue import N as B\n",
             "src/core/red.py": "N = 3\n", "src/core/blue.py": "from .red import N as R\nfrom . import red\nN = R + red.N\n", "src/util.py": "N = 6\n",
             "src/srcmain.py": "from core import red, blue\nimport core.red\nimport util\nprint(red.N, blue.N, core.red.N, core.B, util.N)\n",
             "tests/check.py": "from core import red, blue\nfrom core.red import N\nimport util\nprint(red.N, blue.N, N, util.N)\n",
             "mark.py": "\ufefffrom tools import helper, second\nprint(helper.N, second.N)\n"}
    entry = ("tools/script.py", "src/srcmain.py", "tests/check.py", "mark.py")
    after = still_runs(tmp_path, files, [("rename", "tools/helper.py", "aid.py"), ("rename", "src/core/red.py", "crimson.py"),
                                         ("rename", "src/core", "centre"), ("rename", "src/util.py", "useful.py"), ("move", "tools/aid.py", "tools/kit")],
                       entry, ("", "src"))
    assert after["mark.py"].startswith("\ufeff") and "src." not in "".join(after.values())
    ws = project(tmp_path / "named", files)
    ok(ws, "/project import")
    red = next(b.id for b in ws.board.blocks.values() if b.path == "src/util.py")
    refused = ws.command(f'/block rename {red} "2 fast.py"', confirm=True)
    assert not refused["ok"] and "tests/check.py" in refused["error"]["message"]


# Input: tmp_path (Path)
# Output: None
# Processing: Check that relative imports stay relative while they can.
# Changed by: Claude Code
# Date: 2026-12-24
def test_relative_imports_stay_relative_in_their_package(tmp_path):
    files = {"shop/__init__.py": "", "shop/a.py": "N = 1\n", "shop/b.py": "from . import a\nfrom .a import N\nS = a.N + N\n",
             "shop/sub/__init__.py": "", "shop/sub/c.py": "from ..a import N\nfrom .. import a, b\nS = N + a.N + b.S\n",
             "app.py": "from shop.sub import c\nfrom shop import b\nprint(c.S, b.S)\n"}
    after = still_runs(tmp_path, files, [("rename", "shop/a.py", "z.py"), ("rename", "shop", "store"), ("move", "store/b.py", "store/sub")])
    assert after["store/sub/b.py"] == "from .. import z as a\nfrom ..z import N\nS = a.N + N\n"
    assert after["store/sub/c.py"].startswith("from ..z import N\n")


# Input: tmp_path (Path)
# Output: None
# Processing: Check that an imported script cannot get an ending this project has nothing to run with, and can where it has.
# Changed by: Claude Code
# Date: 2026-12-24
def test_an_imported_script_keeps_an_ending_the_project_can_run(tmp_path):
    files = {"x.js": "export const a = 1\n", "y.js": "import { a } from './x.js'\n", "old.js": "module.exports = 1\n", "use.js": "require('./old.js')\n",
             "alone.js": "export const z = 1\n"}
    ws = project(tmp_path / "plain", files)
    ok(ws, "/project import")
    before = on_disk(tmp_path / "plain")
    find = lambda w, path: next(b.id for b in w.board.blocks.values() if b.path == path)
    for path, name in (("x.js", "x.jsx"), ("x.js", "x.tsx"), ("x.js", "x.ts"), ("x.js", "x.cjs"), ("old.js", "old.mjs")):
        refused = ws.command(f"/block rename {find(ws, path)} {name}", confirm=True)
        assert not refused["ok"] and refused["error"]["code"] == "INVALID_ARGS", name
        assert on_disk(tmp_path / "plain") == before
    ok(ws, f"/block rename {find(ws, 'x.js')} x.mjs")
    ok(ws, f"/block rename {find(ws, 'alone.js')} alone.jsx")
    for name, extra in (("tool", {"package.json": '{"devDependencies": {"vite": "^5.0.0"}}'}), ("used", {"page.jsx": "export default 1\n"})):
        ws = project(tmp_path / name, files | extra)
        ok(ws, "/project import")
        ok(ws, f"/block rename {find(ws, 'x.js')} x.jsx")


# Input: tmp_path (Path)
# Output: None
# Processing: Check that every way JavaScript names another file follows a rename and a move: import(), imports without spaces, a query after the name, new URL, require.resolve, a test's mock, and a page's script and style tags.
# Changed by: Claude Code
# Date: 2026-12-24
def test_every_way_a_script_names_a_file_follows_a_rename(tmp_path):
    files = {"lib/x.js": "export const x = 1\n", "lib/look.css": "p{}\n", "lib/data.js": "module.exports = 1\n",
             "a.js": "const m = await import('./lib/x.js')\nconst l = import(/* webpackChunkName: \"x\" */ './lib/x.js')\n",
             "b.js": "import{x}from'./lib/x.js'\nimport'./lib/x.js'\nexport*from\"./lib/x.js?v=1\"\n",
             "c.js": "const w = new URL('./lib/x.js', import.meta.url)\nrequire.resolve('./lib/data.js')\njest.mock('./lib/data.js')\n",
             "web/index.html": '<link rel="stylesheet" href="../lib/look.css?v=2">\n<script type="module" src="../lib/x.js"></script>\n'
                               '<script src="https://cdn.example.com/lib/x.js"></script>\n<a href="../lib/x.js">x.js</a>\n'}
    ws = project(tmp_path, files)
    ok(ws, "/project import")
    before = on_disk(tmp_path)
    find = lambda path: next(b.id for b in ws.board.blocks.values() if b.path == path)
    ok(ws, f"/block rename {find('lib/x.js')} y.js")
    after = on_disk(tmp_path)
    text = {k: v.decode() if isinstance(v, bytes) else v for k, v in after.items()}
    assert text["a.js"].count("./lib/y.js") == 2 and "x.js" not in text["a.js"]
    assert text["b.js"] == "import{x}from'./lib/y.js'\nimport'./lib/y.js'\nexport*from\"./lib/y.js?v=1\"\n"
    assert "new URL('./lib/y.js', import.meta.url)" in text["c.js"]
    assert 'src="../lib/y.js"' in text["web/index.html"] and "https://cdn.example.com/lib/x.js" in text["web/index.html"]
    ok(ws, "/undo")
    assert on_disk(tmp_path) == before
    ok(ws, f"/block rename {find('lib')} kit")
    text = {k: v.decode() if isinstance(v, bytes) else v for k, v in on_disk(tmp_path).items()}
    assert "require.resolve('./kit/data.js')" in text["c.js"] and "jest.mock('./kit/data.js')" in text["c.js"]
    assert 'href="../kit/look.css?v=2"' in text["web/index.html"] and 'src="../kit/x.js"' in text["web/index.html"]
    ok(ws, f"/block move {find('web/index.html')} --into {find('kit')}")
    text = {k: v.decode() if isinstance(v, bytes) else v for k, v in on_disk(tmp_path).items()}
    assert 'src="./x.js"' in text["kit/index.html"] and 'href="./look.css?v=2"' in text["kit/index.html"]


# Input: tmp_path (Path)
# Output: None
# Processing: Check that an imported script is not given an ending or a folder where its code is read as another kind of module, or as TypeScript without its types.
# Changed by: Claude Code
# Date: 2026-12-24
def test_an_imported_script_stays_the_kind_of_module_its_code_is(tmp_path):
    files = {"package.json": '{"type": "module"}', "c.cjs": "module.exports = 1\n", "use.js": "import c from './c.cjs'\nimport { x } from './x.js'\nimport { k } from './kit.ts'\n",
             "x.js": "export const x = 1\n", "kit.ts": "export interface Kit { a: number }\nexport const k: Kit = { a: 1 }\n",
             "plain.ts": "export const p = 1\n", "old/package.json": '{"type": "commonjs"}', "old/z.js": "module.exports = 2\n", "vite.ts": "import { p } from './plain.ts'\n",
             "group/deep.js": "export const d = 1\n", "group/reads.js": "import { d } from './deep.js'\n"}
    ws = project(tmp_path, files)
    ok(ws, "/project import")
    before = on_disk(tmp_path)
    find = lambda path: next(b.id for b in ws.board.blocks.values() if b.path == path)
    for command in (f"/block rename {find('c.cjs')} c.js", f"/block rename {find('kit.ts')} kit.js", f"/block move {find('x.js')} --into {find('old')}",
                    f"/block move {find('group')} --into {find('old')}"):
        refused = ws.command(command, confirm=True)
        assert not refused["ok"] and refused["error"]["code"] == "INVALID_ARGS", command
        assert on_disk(tmp_path) == before, command
    ok(ws, f"/block rename {find('plain.ts')} plain.js")
    ok(ws, f"/block rename {find('x.js')} y.js")
    ok(ws, f"/block rename {find('c.cjs')} d.cjs")


# Input: tmp_path (Path)
# Output: None
# Processing: Check that module names written as text follow a rename wherever Python loads by them: patch.dict and patch.multiple, named arguments, a dotted name with its package, and sys.modules.
# Changed by: Claude Code
# Date: 2026-12-24
def test_module_names_in_text_follow_a_rename(tmp_path):
    files = {"config.py": "D = {'a': 1}\nN = 1\n", "pkg/__init__.py": "", "pkg/beta.py": "D = {'a': 1}\nN = 2\n",
             "app.py": "import sys\nfrom importlib import import_module\nfrom unittest.mock import patch\nimport config, pkg.beta\n"
                       "with patch.dict('pkg.beta.D', {'a': 5}), patch.multiple('config', N=7), patch(target='pkg.beta.N', new=9):\n"
                       "    print(pkg.beta.D, config.N, pkg.beta.N)\n"
                       "print(import_module(name='config').N, import_module('.beta', 'pkg').N, import_module('.beta', package='pkg').N)\n"
                       "print(sys.modules['config'].N, 'pkg.beta' in sys.modules, sys.modules.get('config').N)\n"
                       "print({'config': 1}['config'], 'config'.upper())\n"}
    after = still_runs(tmp_path, files, [("rename", "config.py", "settings.py"), ("rename", "pkg/beta.py", "gamma.py"), ("rename", "pkg", "kit")])
    text = after["app.py"]
    assert "patch.dict('kit.gamma.D'" in text and "patch.multiple('settings'" in text and "target='kit.gamma.N'" in text
    assert "import_module('.gamma', 'kit')" in text and "package='kit'" in text and "'kit.gamma' in sys.modules" in text
    assert "print({'config': 1}['config'], 'config'.upper())" in text


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a file keeps its line ends when an import in it changes, and that undo gives back the same bytes.
# Changed by: Claude Code
# Date: 2026-12-24
def test_a_rename_keeps_the_line_ends_of_the_files_it_changes(tmp_path):
    ws = project(tmp_path, {"config.py": "N = 1\n", "win.py": "", "mixed.py": "", "win.js": "", "x.js": "export const x = 1\n"})
    (tmp_path / "win.py").write_bytes(b"import config\r\nprint(config.N)\r\n")
    (tmp_path / "mixed.py").write_bytes(b"import config\nprint(config.N)\n# end\r\n")
    (tmp_path / "win.js").write_bytes(b"import { x } from './x.js'\r\nx\r\n")
    ok(ws, "/project import")
    find = lambda path: next(b.id for b in ws.board.blocks.values() if b.path == path)
    ok(ws, f"/block rename {find('config.py')} settings.py")
    ok(ws, f"/block rename {find('x.js')} y.js")
    assert (tmp_path / "win.py").read_bytes() == b"import settings\r\nprint(settings.N)\r\n"
    assert (tmp_path / "win.js").read_bytes() == b"import { x } from './y.js'\r\nx\r\n"
    ok(ws, "/undo")
    ok(ws, "/undo")
    assert (tmp_path / "win.py").read_bytes() == b"import config\r\nprint(config.N)\r\n"
    assert (tmp_path / "mixed.py").read_bytes() == b"import config\nprint(config.N)\n# end\r\n"


# Input: tmp_path (Path)
# Output: None
# Processing: Check that a new or renamed file whose name the disk cannot hold, or that would lie inside a file, is refused with the reason.
# Changed by: Claude Code
# Date: 2026-12-24
def test_names_the_disk_cannot_hold_are_refused_with_the_reason(tmp_path):
    ws = project(tmp_path, {"src/store.py": "a = 1\n", "src/b.py": "b = 1\n"})
    ok(ws, "/project import")
    before = on_disk(tmp_path)
    find = next(b.id for b in ws.board.blocks.values() if b.path == "src/b.py")
    for command, says in ((f"/file create src/{'a' * 300}.py", "too long"), (f"/folder create {'é' * 300}", "too long"), (f"/block rename {find} {'c' * 300}.py", "too long"),
                          ("/file create src/store.py/inner.py", "src/store.py is a file"), ("/folder create src/store.py/inner", "src/store.py is a file")):
        refused = ws.command(command, confirm=True)
        assert not refused["ok"] and says in refused["error"]["message"], refused
        assert on_disk(tmp_path) == before
