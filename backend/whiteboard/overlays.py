"""Overlays: information switched on top of the whiteboard, like filters on a map.

Zoom levels (``board.layers``) decide which blocks are on screen; overlays
decide what extra information is drawn on them. Overlays are computed by
premade analyzers from the code and the board, never by an AI, so showing or
hiding one costs no tokens. Handbook section 21 defines the model.

Each analyzer finds results on the blocks it is about (a file, a function,
a service). Results then roll up to every block that contains them, so a
problem deep in the code is still counted on its folder and service.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import json

from backend.whiteboard import codegen
from backend.whiteboard.store import STATE_DIR

PREMADE_PREFIX = "plovane.overlays."
MAX_ITEMS = 20
AUTH_MARKERS = re.compile(
    r"login_required|requires_auth|auth_required|jwt_required|permission_required|"
    r"Authorization|authenticate|current_user|verify_token|check_token|bearer|isAuthenticated|passport\.",
    re.IGNORECASE)


# Input: overlays (dict[str, dict[str, Any]])
# Output: dict[str, dict[str, Any]]
# Processing: A board's overlays without the built-in ones it carries exactly as shipped (boards start with none now; those stay templates).
# Changed by: Claude Code
# Date: 2026-12-14
def without_stock(overlays: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    stock = default_overlays()
    kept = {oid: spec for oid, spec in overlays.items() if stock.get(oid) != spec}
    for group in {spec.get("parent") for spec in kept.values()}:  # a kept overlay keeps its group
        if group in overlays and group not in kept:
            kept[group] = overlays[group]
    return kept


# Input: name (str)
# Output: dict[str, dict[str, Any]]
# Processing: One built-in overlay ready to add to a board (a group comes with everything in it; one inside a group brings its group), or {} when there is none by that name.
# Changed by: Claude Code
# Date: 2026-12-14
def stock_overlay(name: str) -> dict[str, dict[str, Any]]:
    stock = default_overlays()
    if name not in stock:
        return {}
    picked = {name: stock[name]}
    picked |= {oid: spec for oid, spec in stock.items() if spec.get("parent") == name}
    parent = stock[name].get("parent")
    if parent in stock:
        picked[parent] = stock[parent]
    return picked


# Input: none
# Output: dict[str, dict[str, Any]]
# Processing: The built-in overlays (code analyzers): templates now, added to a board with /overlay from NAME.
# Changed by: Claude Code
# Date: 2026-12-14
def default_overlays() -> dict[str, dict[str, Any]]:
    everywhere = {"1": "count", "2": "count", "3": "mark", "4": "mark", "5": "detail"}
    return {
        "cyber_security": {"label": "Cyber security", "source": "group"},
        "code_vulnerabilities": {
            "label": "Vulnerabilities in code", "source": "premade", "parent": "cyber_security",
            "engine_ref": "plovane.overlays.code_vulnerabilities@1", "channel": "border", "priority": 100,
            "appearance": dict(everywhere), "style": {"color": "red", "badge": "risky code"}},
        "leaked_secrets": {
            "label": "Leaked secrets", "source": "premade", "parent": "cyber_security",
            "engine_ref": "plovane.overlays.leaked_secrets@1", "channel": "badge", "priority": 100,
            "appearance": dict(everywhere), "style": {"color": "red", "badge": "secret"}},
        "unauthenticated_endpoints": {
            "label": "Endpoints with no login check", "source": "premade", "parent": "cyber_security",
            "engine_ref": "plovane.overlays.unauthenticated_endpoints@1", "channel": "badge", "priority": 90,
            "appearance": {"1": "mark", "2": "count", "3": "mark"}, "style": {"color": "orange", "badge": "no auth"}},
        "api_endpoints": {
            "label": "API endpoints", "source": "premade",
            "engine_ref": "plovane.overlays.api_endpoints@1", "channel": "port", "priority": 50,
            "appearance": {"1": "detail", "2": "count", "3": "mark"}, "style": {"color": "blue"}},
        "test_health": {
            "label": "Test health", "source": "premade",
            "engine_ref": "plovane.overlays.test_health@1", "channel": "fill", "priority": 60,
            "appearance": {"2": "count", "3": "mark", "4": "mark"}},
        "agent_access": {
            "label": "Agent access", "source": "premade",
            "engine_ref": "plovane.overlays.agent_access@1", "channel": "chip", "priority": 40,
            "appearance": {"1": "mark", "2": "mark", "3": "mark", "4": "mark", "5": "mark"}},
        "library_code": {
            "label": "Verified library code", "source": "premade",
            "engine_ref": "plovane.overlays.library_code@1", "channel": "icon", "priority": 30,
            "appearance": {"2": "count", "3": "mark", "4": "mark"}, "style": {"icon": "✓"}},
        "log_errors": {
            "label": "Errors in logs", "source": "premade",
            "engine_ref": "plovane.overlays.log_errors@1", "channel": "badge", "priority": 95,
            "appearance": dict(everywhere), "style": {"color": "red", "badge": "errors"}},
        "api_requests": {
            "label": "API requests", "source": "premade",
            "engine_ref": "plovane.overlays.api_requests@1", "channel": "arrows", "priority": 70,
            "appearance": {"0": "count", "1": "detail", "2": "count", "3": "detail", "4": "detail", "5": "detail"},
            "style": {"color": "blue"},
            "description": "One arrow per API request route, from the code that calls it to the code that "
                           "answers it. Zoom into an arrow to split it into numbered requests."},
    }


# Input: none
# Output: dict[str, dict[str, Any]]
# Processing: The roles every board starts with: which overlays each kind of person sees first.
# Changed by: Claude Code
# Date: 2026-11-22
def default_roles() -> dict[str, dict[str, Any]]:
    return {
        "developer": {"label": "Developer", "overlays": ["api_endpoints", "test_health", "agent_access",
                                                         "library_code", "api_requests"], "default_level": 3},
        "cyber": {"label": "Cyber security", "overlays": ["cyber_security", "api_endpoints"], "default_level": 1},
        "reviewer": {"label": "Reviewer", "overlays": ["test_health", "library_code"], "default_level": 2},
    }


# Input: overlays (dict), ids (list[str])
# Output: list[str]
# Processing: Expand group ids into the drawing overlays inside them, at any depth, keeping order.
# Changed by: Claude Code
# Date: 2026-11-22
def expand(overlays: dict[str, dict[str, Any]], ids: list[str]) -> list[str]:
    out: list[str] = []
    for oid in ids:
        spec = overlays.get(oid)
        if spec is None:
            continue
        if spec.get("source") == "group":
            children = [k for k, v in overlays.items() if v.get("parent") == oid]
            out += [c for c in expand(overlays, children) if c not in out]
        elif oid not in out:
            out.append(oid)
    return out


# Input: board (Board), actor (str)
# Output: dict[str, Any]
# Processing: An actor's view: its role (the board's first role when unset), additions and removals.
# Changed by: Claude Code
# Date: 2026-11-22
def view_of(board: Any, actor: str) -> dict[str, Any]:
    view = dict(board.views.get(actor) or {})
    if view.get("base_role") not in board.roles:
        view["base_role"] = "developer" if "developer" in board.roles else next(iter(board.roles), None)
    view.setdefault("overlays_add", [])
    view.setdefault("overlays_remove", [])
    return view


# Input: board (Board), actor (str), shared (dict | None)
# Output: list[str]
# Processing: The drawing overlays switched on for an actor: its role's, plus additions, minus removals. Custom overlays shared from the main whiteboard are on unless the actor switched them off on this board.
# Changed by: Claude Code
# Date: 2026-12-10
def active(board: Any, actor: str, shared: dict[str, dict[str, Any]] | None = None) -> list[str]:
    defs = {**(shared or {}), **board.overlays}
    view = view_of(board, actor)
    role = board.roles.get(view["base_role"] or "", {})
    on = expand(defs, list(role.get("overlays", [])) + list(view["overlays_add"]) + list(shared or {}))
    off = set(expand(defs, list(view["overlays_remove"])))
    return [oid for oid in on if oid not in off]


# Input: ws (Workspace), board (Board)
# Output: dict[str, dict[str, Any]]
# Processing: Custom overlays defined on the main whiteboard that this (other) whiteboard doesn't define itself. An AI works on the main whiteboard, so the overlays it designs show on File explorer and every tab.
# Changed by: Claude Code
# Date: 2026-12-10
def shared_overlays(ws: Any, board: Any) -> dict[str, dict[str, Any]]:
    try:
        main = ws.main
    except Exception:  # noqa: BLE001  (a workspace without a main board shares nothing)
        return {}
    if main is None or main is ws or main.board is board:
        return {}
    return {oid: spec for oid, spec in main.board.overlays.items()
            if spec.get("source") == "custom" and oid not in board.overlays}


# -- Analyzers --------------------------------------------------------------------
# Each takes (workspace, board) and returns {block_id: [item, ...]} for the blocks
# it is directly about. An item is a dict with at least "message".


class ScanCache:
    """File scans keyed by path, reused while the file's size and modification time stay the same."""

    # Input: none
    # Output: None
    # Processing: Start empty.
    # Changed by: Claude Code
    # Date: 2026-11-22
    def __init__(self) -> None:
        self._entries: dict[str, tuple[tuple[int, int], list[dict[str, Any]]]] = {}

    # Input: root (Path), rel (str), scan (Callable[[str, str], list])
    # Output: list[dict[str, Any]]
    # Processing: The scan of one file, from the cache when the file has not changed.
    # Changed by: Claude Code
    # Date: 2026-11-22
    def get(self, root: Path, rel: str, scan: Callable[[str, str], list[dict[str, Any]]]) -> list[dict[str, Any]]:
        path = root / rel
        try:
            stat = path.stat()
        except OSError:
            return []
        stamp = (stat.st_mtime_ns, stat.st_size)
        cached = self._entries.get(rel)
        if cached and cached[0] == stamp:
            return cached[1]
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        found = scan(rel, text)
        self._entries[rel] = (stamp, found)
        return found


# Input: board (Board)
# Output: list[Any]
# Processing: File blocks that stand for code files Plovane can read.
# Changed by: Claude Code
# Date: 2026-11-22
def code_files(board: Any) -> list[Any]:
    return [b for b in board.blocks.values() if b.kind == "file" and b.path and codegen.language_of(b.path)]


# Input: board (Board), file (str), line (int)
# Output: str | None
# Processing: The innermost function or class block on the board that holds a line of a file.
# Changed by: Claude Code
# Date: 2026-11-22
def block_at_line(board: Any, file: str, line: int) -> str | None:
    best, size = None, None
    for block in board.blocks.values():
        lines = block.meta.get("lines")
        if block.meta.get("file") != file or not lines or len(lines) != 2:
            continue
        if lines[0] <= line <= lines[1] and (size is None or lines[1] - lines[0] < size):
            best, size = block.id, lines[1] - lines[0]
    return best


# Input: ws (Workspace), board (Board), keep (Callable[[dict], bool])
# Output: dict[str, list[dict[str, Any]]]
# Processing: Security scan findings that pass keep, placed on their file block and the function holding the line.
# Changed by: Claude Code
# Date: 2026-11-22
def scan_findings(ws: Any, board: Any, keep: Callable[[dict[str, Any]], bool]) -> dict[str, list[dict[str, Any]]]:
    from backend.whiteboard.ops.health import scan_text

    found: dict[str, list[dict[str, Any]]] = {}
    for block in code_files(board):
        for item in ws.overlay_cache.get(ws.root, block.path, scan_text):
            if not keep(item):
                continue
            found.setdefault(block.id, []).append(item)
            inner = block_at_line(board, block.path, item["line"])
            if inner and inner != block.id:
                found.setdefault(inner, []).append(item)
    return found


# Input: item (dict)
# Output: bool
# Processing: Whether a scan finding is a leaked secret.
# Changed by: Claude Code
# Date: 2026-11-22
def is_secret(item: dict[str, Any]) -> bool:
    return item["message"].endswith(" in source")


# Input: ws (Workspace), board (Board)
# Output: dict[str, list[dict[str, Any]]]
# Processing: Risky code (eval, shell commands, disabled TLS checks, unsafe loading) by block.
# Changed by: Claude Code
# Date: 2026-11-22
def code_vulnerabilities(ws: Any, board: Any) -> dict[str, list[dict[str, Any]]]:
    return scan_findings(ws, board, lambda item: not is_secret(item) and item["severity"] in ("high", "medium"))


# Input: ws (Workspace), board (Board)
# Output: dict[str, list[dict[str, Any]]]
# Processing: Keys, tokens and passwords written into source, by block (location and rule only, never the value).
# Changed by: Claude Code
# Date: 2026-11-22
def leaked_secrets(ws: Any, board: Any) -> dict[str, list[dict[str, Any]]]:
    return scan_findings(ws, board, is_secret)


# Input: ws (Workspace), board (Board)
# Output: dict[str, list[dict[str, Any]]]
# Processing: Endpoints whose handler code shows no sign of checking who is calling, on the service and handler file.
# Changed by: Claude Code
# Date: 2026-11-22
def unauthenticated_endpoints(ws: Any, board: Any) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for endpoint in board.endpoints.values():
        if endpoint.status == "external" or not endpoint.handler:
            continue
        handler = ws.root / endpoint.handler
        text = handler.read_text(encoding="utf-8", errors="replace") if handler.is_file() else ""
        if AUTH_MARKERS.search(text):
            continue
        item = {"message": f"{endpoint.method} {endpoint.path} has no login check in {endpoint.handler}",
                "file": endpoint.handler, "endpoint": endpoint.id, "severity": "medium"}
        if endpoint.service in board.blocks:
            found.setdefault(endpoint.service, []).append(item)
        owner = board.block_for_path(endpoint.handler)
        if owner is not None:
            found.setdefault(owner.id, []).append(item)
    return found


# Input: ws (Workspace), board (Board)
# Output: dict[str, list[dict[str, Any]]]
# Processing: Each service's endpoints, and the file that handles each one.
# Changed by: Claude Code
# Date: 2026-11-22
def api_endpoints(ws: Any, board: Any) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for endpoint in sorted(board.endpoints.values(), key=lambda e: e.id):
        item = {"message": f"{endpoint.method} {endpoint.path}", "endpoint": endpoint.id, "status": endpoint.status}
        if endpoint.service in board.blocks:
            found.setdefault(endpoint.service, []).append(item)
        owner = board.block_for_path(endpoint.handler) if endpoint.handler else None
        if owner is not None and owner.id != endpoint.service:
            found.setdefault(owner.id, []).append(item)
    return found


# Input: path (str)
# Output: bool
# Processing: Whether a path is itself a test file.
# Changed by: Claude Code
# Date: 2026-11-22
def is_test_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return (name.startswith("test_") or name.endswith(("_test.py", ".test.js", ".spec.js", ".test.ts", ".spec.ts"))
            or "/tests/" in f"/{path}" or "/__tests__/" in f"/{path}")


# Input: ws (Workspace), board (Board)
# Output: dict[str, list[dict[str, Any]]]
# Processing: Each code file's test state: failing (from /health --run-tests), tested (a test file names it) or untested.
# Changed by: Claude Code
# Date: 2026-11-22
def test_health(ws: Any, board: Any) -> dict[str, list[dict[str, Any]]]:
    files = code_files(board)
    tests = [b.path for b in files if is_test_file(b.path)]
    test_text = {}
    for path in tests:
        target = ws.root / path
        test_text[path] = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
    found: dict[str, list[dict[str, Any]]] = {}
    for block in files:
        if is_test_file(block.path):
            continue
        stem = Path(block.path).stem
        health = str(block.meta.get("health", ""))
        named = [t for t in tests if Path(t).stem in (f"test_{stem}", f"{stem}_test", f"{stem}.test", f"{stem}.spec")]
        imported = [t for t in tests if t not in named and re.search(rf"\b{re.escape(stem)}\b", test_text[t])]
        if "tests failing" in health:
            item = {"message": health, "status": "failing", "severity": "high"}
        elif named or imported:
            item = {"message": f"tested by {', '.join((named + imported)[:3])}", "status": "tested"}
        else:
            item = {"message": "no test file covers this file", "status": "untested", "severity": "low"}
        found[block.id] = [item]
    return found


# Input: ws (Workspace), board (Board)
# Output: dict[str, list[dict[str, Any]]]
# Processing: The agents that can reach each block, by the engine's own access rules.
# Changed by: Claude Code
# Date: 2026-11-22
def agent_access(ws: Any, board: Any) -> dict[str, list[dict[str, Any]]]:
    return {block: [{"message": f"{agent} can {'read and change' if mode == 'read-write' else 'read'} this",
                     "agent": agent, "mode": mode} for agent, mode in sorted(agents.items())]
            for block, agents in ws.access_map().items()}


# Input: ws (Workspace), board (Board)
# Output: dict[str, list[dict[str, Any]]]
# Processing: Blocks whose code was inserted from the verified library, with its entry and licence.
# Changed by: Claude Code
# Date: 2026-11-22
def library_code(ws: Any, board: Any) -> dict[str, list[dict[str, Any]]]:
    return {b.id: [{"message": f"verified library code: {b.meta['library']}"
                    + (f" ({b.meta['license']})" if b.meta.get("license") else ""), "entry": b.meta["library"]}]
            for b in board.blocks.values() if b.meta.get("library")}


# Input: ws (Workspace), board (Board)
# Output: dict[str, list[dict[str, Any]]]
# Processing: Files a log blames for errors (from .plovane/log_errors.json, written by /logs scan), with their count and worst lines.
# Changed by: Claude Code
# Date: 2026-11-24
def log_errors(ws: Any, board: Any) -> dict[str, list[dict[str, Any]]]:
    path = ws.root / STATE_DIR / "log_errors.json"
    if not path.is_file():
        return {}
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    source = record.get("source") or "the log"
    out: dict[str, list[dict[str, Any]]] = {}
    for rel, entry in (record.get("files") or {}).items():
        block = board.block_for_path(rel)
        if not block:
            continue
        count = int(entry.get("count", 0))
        lines = entry.get("lines") or {}
        worst_line, worst_count = (None, 0)
        for line_no, hits in lines.items():
            if hits > worst_count:
                worst_line, worst_count = line_no, hits
        message = (f"{count} error{'s' if count != 1 else ''} in {source}"
                   + (f"; worst at line {worst_line}" if worst_line else ""))
        samples = entry.get("samples") or []
        out[block.id] = [{"message": message, "count": count, "line": int(worst_line) if worst_line else None,
                          "source": source, "samples": samples[:3]}]
    return out


ANALYZERS: dict[str, Callable[[Any, Any], dict[str, list[dict[str, Any]]]]] = {
    "code_vulnerabilities": code_vulnerabilities,
    "leaked_secrets": leaked_secrets,
    "unauthenticated_endpoints": unauthenticated_endpoints,
    "api_endpoints": api_endpoints,
    "test_health": test_health,
    "agent_access": agent_access,
    "library_code": library_code,
    "log_errors": log_errors,
}
ARROW_ANALYZERS: dict[str, Callable[[Any, Any], list[dict[str, Any]]]] = {}
"""Premade overlays on the arrows channel: they return arrows, not per-block results (filled in below)."""

NO_ROLL_UP = {"agent_access"}
"""Overlays whose results already cover every block they apply to, so counting them on parents would mislead."""


# Input: spec (dict)
# Output: str | None
# Processing: The analyzer a premade overlay names, if Plovane has it.
# Changed by: Claude Code
# Date: 2026-11-22
def analyzer_name(spec: dict[str, Any]) -> str | None:
    ref = str(spec.get("engine_ref", ""))
    if spec.get("source") != "premade" or not ref.startswith(PREMADE_PREFIX):
        return None
    name = ref[len(PREMADE_PREFIX):].split("@", 1)[0]
    return name if name in ANALYZERS or name in ARROW_ANALYZERS else None


# Input: board (Board), direct (dict[str, list])
# Output: dict[str, dict[str, Any]]
# Processing: Per-block results with each block's own items and the count rolled up from everything inside it.
# Changed by: Claude Code
# Date: 2026-11-22
def roll_up(board: Any, direct: dict[str, list[dict[str, Any]]], *, climb: bool = True) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for block_id, items in direct.items():
        if block_id not in board.blocks:
            continue
        entry = out.setdefault(block_id, {"count": 0, "items": [], "own": True})
        entry["own"] = True
        entry["items"] = items[:MAX_ITEMS]
    if not climb:
        for entry in out.values():
            entry["count"] = len(entry["items"])
        return out
    seen_per_block: dict[str, set] = {}
    for block_id, items in direct.items():
        if block_id not in board.blocks:
            continue
        keys = {_key(item, block_id) for item in items}
        current, guard = block_id, set()
        while current and current in board.blocks and current not in guard:
            guard.add(current)
            seen_per_block.setdefault(current, set()).update(keys)
            current = board.blocks[current].parent
    for block_id, keys in seen_per_block.items():
        entry = out.setdefault(block_id, {"count": 0, "items": [], "own": False})
        entry["count"] = len(keys)
    return out


STATUS_RANK = {"failing": 3, "untested": 2, "tested": 1}


# Input: board (Board), direct (dict[str, list])
# Output: dict[str, dict[str, Any]]
# Processing: Results for a fill overlay: each block's own state, and on containers the worst state inside them with the number of blocks inside that need attention.
# Changed by: Claude Code
# Date: 2026-11-22
def fill_results(board: Any, direct: dict[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    out = roll_up(board, {b: items for b, items in direct.items()
                          if items and items[0].get("status") != "tested"})
    for entry in out.values():
        entry["status"] = None
    for block_id, items in direct.items():
        if block_id not in board.blocks or not items:
            continue
        state = items[0].get("status")
        entry = out.setdefault(block_id, {"count": 0, "items": [], "own": True})
        entry.update(own=True, items=items[:MAX_ITEMS], status=state)
        current, guard = board.blocks[block_id].parent, {block_id}
        while current and current in board.blocks and current not in guard:
            guard.add(current)
            parent = out.setdefault(current, {"count": 0, "items": [], "own": False, "status": None})
            if STATUS_RANK.get(state, 0) > STATUS_RANK.get(parent.get("status"), 0):
                parent["status"] = state
            current = board.blocks[current].parent
    return out


# Input: item (dict), origin (str)
# Output: tuple
# Processing: The place a result is about (file and line, an endpoint, or the block it was found on), so one place counts once on a folder even when it is on a function and its file or matches two rules.
# Changed by: Claude Code
# Date: 2026-11-22
def _key(item: dict[str, Any], origin: str) -> tuple:
    if item.get("endpoint"):
        return ("endpoint", item["endpoint"])
    return (item.get("file") or origin, item.get("line"))


# Input: ws (Workspace), board (Board), actor (str)
# Output: dict[str, Any]
# Processing: Everything the whiteboard needs to draw overlays for an actor: definitions, roles, view, per-block results and per-arrow looks from rule overlays.
# Changed by: Claude Code
# Date: 2026-11-25
def overlay_state(ws: Any, board: Any, actor: str) -> dict[str, Any]:
    from backend.whiteboard import overlay_match

    shared = shared_overlays(ws, board)
    defs = {**shared, **board.overlays}
    on = active(board, actor, shared)
    results: dict[str, Any] = {}
    arrows: dict[str, dict[str, dict[str, Any]]] = {}
    status: dict[str, str] = {}
    rules: overlay_match.Run | None = None
    for oid in on:
        spec = defs.get(oid, {})
        if spec.get("source") == "custom" and spec.get("rules"):
            # if/else rules (overlay_rules.py): per-block results and per-arrow looks.
            from backend.whiteboard.overlay_rules import RuleError, evaluate

            try:
                direct, arrows[oid] = evaluate(ws, board, spec)
            except (RuleError, KeyError, TypeError, ValueError) as exc:
                status[oid] = f"this overlay's rules could not run: {exc}"
                continue
            results[oid] = roll_up(board, direct)
            continue
        if spec.get("source") == "custom":
            # A match over the code graph (overlay_match.py): tags, reaches, arrows.
            if rules is None:
                rules = overlay_match.Run(ws, board, ANALYZERS)
            before = len(rules.problems)
            try:
                if spec.get("channel") == "arrows":
                    results[oid] = {"arrows": rules.arrows(spec)}
                else:
                    direct = rules.blocks(spec)
                    results[oid] = fill_results(board, direct) if spec.get("channel") == "fill" \
                        else roll_up(board, direct)
            except (KeyError, TypeError, ValueError) as exc:
                status[oid] = f"this overlay's rule could not run: {exc}"
                continue
            if len(rules.problems) > before:
                status[oid] = "; ".join(rules.problems[before:])
            continue
        name = analyzer_name(spec)
        if name in ARROW_ANALYZERS:
            results[oid] = {"arrows": ARROW_ANALYZERS[name](ws, board)}
            continue
        if name is None:
            status[oid] = "Plovane has no analyzer for this overlay"
            continue
        direct = ANALYZERS[name](ws, board)
        if spec.get("channel") == "fill":
            results[oid] = fill_results(board, direct)
        else:
            results[oid] = roll_up(board, direct, climb=name not in NO_ROLL_UP)
    return {"defs": defs, "roles": board.roles, "view": view_of(board, actor), "active": on,
            "results": results, "arrows": arrows, "unavailable": status, "shared": sorted(shared)}


# Input: ws (Workspace), board (Board)
# Output: list[dict[str, Any]]
# Processing: One arrow per API request route: from each caller (or the endpoint's service when nothing on the board calls it) to the block that answers it, plus arrows an AI sketched with a request as their label, numbered, with the requests seen so far and whether the last one passed.
# Changed by: Claude Code
# Date: 2026-12-10
def api_requests(ws: Any, board: Any) -> list[dict[str, Any]]:
    from backend.whiteboard.overlay_match import handler_block, number

    try:
        from backend.whiteboard.ops.live import live_of

        live = live_of(ws) if getattr(ws, "main", None) is not None else {}
    except Exception:  # noqa: BLE001  (a board without live state still draws its routes)
        live = {}
    seen, unmatched = live.get("api", {}), list(live.get("unmatched", []))
    out: list[dict[str, Any]] = []
    for endpoint in sorted(board.endpoints.values(), key=lambda e: e.id):
        handler = handler_block(board, endpoint)
        calls = [a for a in board.arrows.values() if a.endpoint == endpoint.id]
        pairs = [(a.source, handler.id if handler else a.target) for a in calls]
        if not pairs and handler is not None and endpoint.service in board.blocks:
            pairs = [(endpoint.service, handler.id)]
        state = seen.get(endpoint.id) or {}
        count, fails = int(state.get("count", 0)), int(state.get("fails", 0))
        status = "unknown" if not count else "pass" if state.get("ok", True) else "fail"
        for source, target in dict.fromkeys(pairs):
            if source == target or source not in board.blocks or target not in board.blocks:
                continue
            out.append({"id": f"req:{endpoint.id}:{source}", "source": source, "target": target,
                        "label": f"{endpoint.method} {endpoint.path}", "endpoint": endpoint.id,
                        "count": count, "fails": fails, "status": status})
    # Arrows an AI sketched with a request as their label ("POST /orders"), before any endpoint exists.
    for arrow in sorted(board.arrows.values(), key=lambda a: a.id):
        found = SKETCHED_REQUEST.match(str(arrow.style.get("label") or ""))
        if arrow.endpoint or not found or arrow.source not in board.blocks or arrow.target not in board.blocks:
            continue
        method, path = found.group(1).upper(), found.group(2).rstrip("/") or "/"
        hits = [r for r in unmatched if str(r.get("method", "")).upper() == method
                and str(r.get("path", "")).split("?", 1)[0].rstrip("/") == path]
        fails = sum(1 for r in hits if int(r.get("status") or 0) >= 400)
        out.append({"id": f"req:{arrow.id}", "source": arrow.source, "target": arrow.target,
                    "label": f"{method} {path}", "endpoint": None, "count": len(hits), "fails": fails,
                    "status": "unknown" if not hits else "fail" if int(hits[-1].get("status") or 0) >= 400 else "pass"})
    return number(out)


SKETCHED_REQUEST = re.compile(r"^\s*(GET|POST|PUT|PATCH|DELETE)\s+(/\S*)\s*$", re.IGNORECASE)
"""An arrow label that names an API request, e.g. "POST /orders"."""


ARROW_ANALYZERS["api_requests"] = api_requests
