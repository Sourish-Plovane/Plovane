"""The free whiteboard baseline: boxes from code areas, arrows from imports, services from config, and the oracle."""

from __future__ import annotations

from pathlib import Path

from ml.whiteboard_data.baseline import choose_areas, clean_name, draw, draw_from_tree, oracle, tree_names
from ml.whiteboard_data.evaluate import SKETCH_ARROW, SKETCH_PART

SHOP = {
    "README.md": "# Shop\n## Checkout\n## Payments\n",
    "package.json": '{"dependencies": {"express": "4", "stripe": "12", "redis": "4"}}',
    "src/checkout/index.ts": "import { charge } from '../payments/stripe';\nimport { cache } from '../cart/cache';\n"
                             "export function checkout(cart) { return charge(cart.total); }\n",
    "src/payments/stripe.ts": "import Stripe from 'stripe';\nexport const charge = (n) => new Stripe('k').charges.create();\n",
    "src/cart/cache.ts": "import { createClient } from 'redis';\nexport const cache = createClient();\n",
    "src/cart/items.ts": "export const items = [];\n",
    "tests/cart.test.ts": "import { cache } from '../src/cart/cache';\n",
    "docs/guide.ts": "export const x = 1;\n",
}


# Input: tmp_path (Path), files (dict[str, str])
# Output: Path
# Processing: Write a small project into a folder and return it.
# Changed by: Claude Code
# Date: 2026-12-25
def project(tmp_path: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    return tmp_path


# Input: tmp_path (Path)
# Output: None
# Processing: The baseline draws the code areas (not tests or docs), the services from package.json, and arrows from imports, all as valid /sketch lines.
# Changed by: Claude Code
# Date: 2026-12-25
def test_draw_shop(tmp_path: Path) -> None:
    text = draw(project(tmp_path, SHOP), SHOP["README.md"], target=3)
    lines = text.splitlines()
    assert all(SKETCH_PART.match(line) or SKETCH_ARROW.match(line) for line in lines)
    parts = {SKETCH_PART.match(line).group(2) for line in lines if SKETCH_PART.match(line)}
    assert {"Checkout", "Payments", "Cart", "Stripe", "Redis"} <= parts
    assert not any("test" in p.lower() or "doc" in p.lower() for p in parts)
    assert '"Checkout" -> "Payments"' in lines and '"Checkout" -> "Cart"' in lines
    assert '"Cart" -> "Redis"' in lines and '"Payments" -> "Stripe"' in lines
    assert 'database "Redis"' in lines and 'external "Stripe"' in lines
    assert draw(tmp_path, SHOP["README.md"], target=3) == text  # deterministic


# Input: none
# Output: None
# Processing: A project with one big folder is split one level further so it gets several boxes.
# Changed by: Claude Code
# Date: 2026-12-25
def test_areas_split_when_too_few() -> None:
    sizes = {f"src/core/{name}.py": 50 for name in ("parser", "engine", "router", "executor")} | {"src/cli.py": 20}
    areas = choose_areas(sizes, target=4)
    assert set(areas) >= {"src/core/parser.py", "src/core/engine.py", "src/cli.py"}


# Input: none
# Output: None
# Processing: Folder names become plain box names; a README heading that names the folder and adds words is used instead.
# Changed by: Claude Code
# Date: 2026-12-25
def test_clean_name() -> None:
    assert clean_name("src/api_server") == "API Server"
    assert clean_name("packages/userProfile/index.ts") == "User Profile"
    assert clean_name("LibV2") == "LibV2"
    assert clean_name("worker", ["Worker Queue", "Installation"]) == "Worker Queue"


# Input: none
# Output: None
# Processing: The tree-only baseline draws boxes (no arrows) and services the README names.
# Changed by: Claude Code
# Date: 2026-12-25
def test_draw_from_tree() -> None:
    text = draw_from_tree(["backend/app.py", "frontend/src/App.tsx", "tests/test_x.py"], "Stores data in redis.")
    assert 'service "Backend"' in text and 'service "Frontend"' in text and 'database "Redis"' in text
    assert "->" not in text and "Tests" not in text


# Input: none
# Output: None
# Processing: The oracle keeps only the authors' boxes the tree can name, and their arrows between kept boxes.
# Changed by: Claude Code
# Date: 2026-12-25
def test_oracle() -> None:
    chart = {"nodes": {"a": {"label": "API Server"}, "b": {"label": "Redis cache"}, "c": {"label": "Quantum Foo"}},
             "edges": [{"from": "a", "to": "b"}, {"from": "a", "to": "c"}]}
    text = oracle(chart, tree_names(["api/main.py", "cache/redis.py"]))
    assert text.splitlines() == ['service "API Server"', 'service "Redis cache"', '"API Server" -> "Redis cache"']
