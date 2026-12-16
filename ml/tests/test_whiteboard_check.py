"""The code checker: drawings are scored by what the project's code can settle, not by one person's diagram."""

from __future__ import annotations

from pathlib import Path

from ml.whiteboard_data.check import chart_sketch, check, facts, ground

SHOP = {
    "README.md": "# Shop\nA small shop that takes payments with Stripe.\n",
    "package.json": '{"dependencies": {"express": "4", "stripe": "12", "redis": "4"}}',
    "src/checkout/index.ts": "import { charge } from '../payments/stripe';\nimport { cache } from '../cart/cache';\n"
                             "export function checkout(cart) { return charge(cart.total); }\n",
    "src/payments/stripe.ts": "import Stripe from 'stripe';\nexport const charge = (n) => new Stripe('k').charges.create({ amount: n });\n",
    "src/cart/cache.ts": "import { createClient } from 'redis';\nexport const cache = createClient();\n",
    "src/cart/items.ts": "export const items = [];\n",
}
GAME = {
    "README.md": "# Tetris clone\n",
    "game/board.py": "class Board:\n    pass\n",
    "game/pieces.py": "PIECES = []\n",
    "ui/render.py": "import pygame\n",
}
DRAWING = ('service "Checkout"\nservice "Stripe payments"\nservice "Cart cache"\ndatabase "Redis"\n'
           '"Checkout" -> "Stripe payments"\n"Checkout" -> "Cart cache"\n"Cart cache" -> "Redis"')


# Input: tmp_path (Path), files (dict[str, str])
# Output: dict
# Processing: Write a small project and read what the checker knows about it.
# Changed by: Claude Code
# Date: 2026-11-30
def known(tmp_path: Path, files: dict[str, str]) -> dict:
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    return facts(tmp_path)


# Input: tmp_path (Path)
# Output: None
# Processing: Real parts are grounded (by folder, or by the code naming them), an invented part is not, a person is always fine, and a name of generic words only earns half.
# Changed by: Claude Code
# Date: 2026-11-30
def test_boxes_are_grounded_in_the_code(tmp_path: Path) -> None:
    shop = known(tmp_path, SHOP)
    files, strength, _ = ground("Stripe payments", shop)
    assert strength == 1.0 and "src/payments/stripe.ts" in files
    assert ground("Redis", shop)[1] == 1.0
    assert ground("Kafka event bus", shop)[1] == 0.0
    assert ground("User", shop)[1] == 1.0
    assert ground("API", known(tmp_path / "api", {"api/routes.py": "x = 1\n"}))[1] == 0.5


# Input: tmp_path (Path)
# Output: None
# Processing: A faithful drawing scores well, its arrows backed by imports; the same drawing on another project scores far lower; an empty answer scores 0.
# Changed by: Claude Code
# Date: 2026-11-30
def test_right_project_beats_wrong_project(tmp_path: Path) -> None:
    shop, game = known(tmp_path / "shop", SHOP), known(tmp_path / "game", GAME)
    right, wrong = check(DRAWING, shop), check(DRAWING, game)
    assert right["arrows"] == 1.0 and right["grounded"] == 1.0 and right["invented"] == []
    assert right["score"] > 0.85 and wrong["score"] < 0.5
    assert check("not a drawing", shop)["score"] == 0.0


# Input: tmp_path (Path)
# Output: None
# Processing: An arrow the code does not back is listed, and too few arrows for the boxes drawn cost; an authors' diagram converts to sketch lines.
# Changed by: Claude Code
# Date: 2026-11-30
def test_unbacked_and_missing_arrows_cost(tmp_path: Path) -> None:
    shop = known(tmp_path, SHOP)
    odd = check('service "Stripe payments"\nservice "Cart items"\n"Cart items" -> "Stripe payments"', shop)
    assert odd["unbacked"] == ["cart items -> stripe payments"] and odd["arrows"] == 0.0
    few = check(DRAWING.split('\n"Checkout"')[0], shop)
    assert few["arrows"] < check(DRAWING, shop)["arrows"]
    chart = {"nodes": {"a": {"label": "Checkout"}, "b": {"label": "Redis"}}, "edges": [{"from": "a", "to": "b"}]}
    assert chart_sketch(chart) == 'service "Checkout"\nservice "Redis"\n"Checkout" -> "Redis"'


# Input: tmp_path (Path)
# Output: None
# Processing: Names in Chinese are matched in the text itself, since the script has no spaces between words.
# Changed by: Claude Code
# Date: 2026-11-30
def test_chinese_names(tmp_path: Path) -> None:
    project = known(tmp_path, {"main.py": "# 补丁 工具\nprint('桌面快捷方式')\n"})
    assert ground("桌面快捷方式", project)[1] == 1.0 and ground("用户可写目录", project)[1] == 0.0


# Input: none
# Output: None
# Processing: Preference pairs take each prompt's best and worst checked versions, skip prompts whose versions check alike, and answers are tidied as the whiteboard tidies them.
# Changed by: Claude Code
# Date: 2026-11-30
def test_pairs_take_best_and_worst() -> None:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "training"))
    from prefer_whiteboard import make_pairs, tidy

    prompt = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    checked = [{"messages": prompt, "answers": ["a", "b", "c"], "scores": [0.5, 0.9, 0.2]},
               {"messages": prompt, "answers": ["x", "y"], "scores": [0.70, 0.72]}]
    pairs = make_pairs(checked, min_gap=0.08)
    assert len(pairs) == 1 and pairs[0]["chosen"][0]["content"] == "b" and pairs[0]["rejected"][0]["content"] == "c"
    assert pairs[0]["gap"] == 0.7
    assert tidy("a\n\na\n b \n") == "a\nb"
