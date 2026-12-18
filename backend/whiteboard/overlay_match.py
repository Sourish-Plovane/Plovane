"""The overlay match engine: custom overlays that pick blocks by type, path, tags and reach, written by an AI or a person.

A custom overlay is data, never code, so an AI can write one safely and
showing it costs no tokens. Handbook section 21.4 defines the shape:

    {"label": "Admin routes without a login check", "source": "custom",
     "created_by": "ai", "author": "claude", "channel": "badge",
     "appearance": {"1": "count", "3": "mark"},
     "style": {"color": "orange", "badge": "open admin"},
     "define_tags": {"admin": {"engine": "regex", "language": "any", "pattern": "/admin"}},
     "match": {"node_type": "endpoint", "has_tag": "admin", "not_reaches": {"tag": "unauthenticated_endpoints",
                                                                             "via": "calls"}}}

``match`` picks blocks:

- ``node_type``: service, folder, file, function, class, endpoint or finding.
- ``path``: a glob over the block's path (an endpoint's route for endpoints), e.g. ``src/api/*``.
- ``has_tag``: the block, or anything inside it, carries the tag.
- ``reaches`` / ``not_reaches``: following arrows of one kind (``calls``, ``imports``, ``contains``,
  ``routes_to``), the block does or does not reach something with the tag.

Tags come from ``define_tags`` (a ``regex`` over the code, or ``semgrep`` when it is installed) or are
the name of any premade overlay, such as ``leaked_secrets`` or ``test_health``.

An overlay on the ``arrows`` channel draws arrows instead of marking blocks: ``match`` picks where the
arrows start, the optional ``to`` (same keys, without reaches) picks where they end, and ``via`` picks
which arrows count. The whiteboard numbers them and fans them out as you zoom in.
"""

from __future__ import annotations

import fnmatch
import json
import re
import shutil
import subprocess
from collections import deque
from pathlib import Path
from typing import Any

from backend.whiteboard import codegen

NODE_KINDS = {
    "service": {"service", "server", "external", "database", "queue"},
    "folder": {"folder", "group"},
    "file": {"file"},
    "function": {"function", "code", "step"},
    "class": {"class"},
}
"""Block kinds each node_type covers. endpoint and finding are worked out separately."""

VIA_ARROWS = {"calls": {"calls", "api", "external", "database", "event"}, "imports": {"import"}}
"""Arrow types each relationship follows."""

RELATIONSHIPS = ("contains", "calls", "imports", "routes_to", "tests", "flags")
TAG_ENGINES = ("regex", "semgrep", "tree_sitter")
MATCH_KEYS = {"node_type", "path", "has_tag", "reaches", "not_reaches"}
TO_KEYS = {"node_type", "path", "has_tag"}
MAX_DEPTH = 8
"""How many arrows reaches/not_reaches follows at most."""

MAX_ARROWS = 200


class RuleError(ValueError):
    """A custom overlay that cannot run: the message says what to fix."""


# Input: spec (dict), premade (set[str])
# Output: None
# Processing: Check a custom overlay's rule before it is saved, so an AI gets a plain reason to fix it.
# Changed by: Claude Code
# Date: 2026-12-10
def check(spec: dict[str, Any], premade: set[str]) -> None:
    tags = spec.get("define_tags") or {}
    if not isinstance(tags, dict):
        raise RuleError("define_tags maps a tag name to {engine, language, pattern}")
    for name, tag in tags.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]*", str(name)):
            raise RuleError(f"tag {name!r}: a tag name is lowercase letters, digits and _")
        if not isinstance(tag, dict) or tag.get("engine") not in TAG_ENGINES or not tag.get("pattern"):
            raise RuleError(f"tag {name!r} needs an engine ({', '.join(TAG_ENGINES)}) and a pattern")
        if tag["engine"] == "regex":
            try:
                re.compile(str(tag["pattern"]))
            except re.error as exc:
                raise RuleError(f"tag {name!r}: the pattern is not a valid regular expression ({exc})") from exc
    known_tags = set(tags) | premade
    _check_match(spec.get("match"), "match", MATCH_KEYS, known_tags)
    if spec.get("channel") == "arrows":
        if spec.get("to") is not None:
            _check_match(spec["to"], "to", TO_KEYS, known_tags)
        if spec.get("via") is not None and spec["via"] not in RELATIONSHIPS:
            raise RuleError(f"via is one of {list(RELATIONSHIPS)}")
    elif spec.get("to") is not None or spec.get("via") is not None:
        raise RuleError("to and via are only for overlays on the arrows channel")


# Input: match (Any), name (str), allowed (set[str]), known_tags (set[str])
# Output: None
# Processing: Check one match object: known keys, a known node type, and tags that exist.
# Changed by: Claude Code
# Date: 2026-12-10
def _check_match(match: Any, name: str, allowed: set[str], known_tags: set[str]) -> None:
    if not isinstance(match, dict) or not match:
        raise RuleError(f"{name} is an object with at least one of {sorted(allowed)}")
    extra = set(match) - allowed
    if extra:
        raise RuleError(f"{name} has unknown keys {sorted(extra)}; use {sorted(allowed)}")
    node_type = match.get("node_type")
    if node_type is not None and node_type not in {*NODE_KINDS, "endpoint", "finding"}:
        raise RuleError(f"node_type is one of {sorted({*NODE_KINDS, 'endpoint', 'finding'})}")
    if "has_tag" in match and match["has_tag"] not in known_tags:
        raise RuleError(f"tag {match['has_tag']!r} is not defined; define it in define_tags or use a premade "
                        f"overlay: {sorted(known_tags)}")
    for key in ("reaches", "not_reaches"):
        if key not in match:
            continue
        walk = match[key]
        if not isinstance(walk, dict) or set(walk) != {"tag", "via"}:
            raise RuleError(f"{key} is {{\"tag\": ..., \"via\": ...}}")
        if walk["via"] not in RELATIONSHIPS:
            raise RuleError(f"{key}.via is one of {list(RELATIONSHIPS)}")
        if walk["tag"] not in known_tags:
            raise RuleError(f"tag {walk['tag']!r} is not defined; define it in define_tags or use a premade "
                            f"overlay: {sorted(known_tags)}")


class TagCache:
    """Regex tag scans per file, reused while the file and the pattern stay the same."""

    # Input: none
    # Output: None
    # Processing: Start empty.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], tuple[tuple[int, int], list[int]]] = {}

    # Input: root (Path), rel (str), pattern (str)
    # Output: list[int]
    # Processing: The line numbers of a file that match a pattern, from the cache when nothing changed.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def lines(self, root: Path, rel: str, pattern: str) -> list[int]:
        try:
            stat = (root / rel).stat()
        except OSError:
            return []
        stamp, key = (stat.st_mtime_ns, stat.st_size), (rel, pattern)
        cached = self._entries.get(key)
        if cached and cached[0] == stamp:
            return cached[1]
        try:
            text = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        rx = re.compile(pattern)
        found = [n for n, line in enumerate(text.splitlines(), 1) if rx.search(line)]
        self._entries[key] = (stamp, found)
        return found


# Input: wanted (str), path (str)
# Output: bool
# Processing: Whether a file is in a tag's language ("any" takes every code file).
# Changed by: Claude Code
# Date: 2026-12-10
def _language_fits(wanted: str, path: str) -> bool:
    if not wanted or wanted == "any":
        return True
    have = codegen.language_of(path) or ""
    if wanted == "pytorch":
        wanted = "python"
    if wanted == "cuda":
        return path.endswith((".cu", ".cuh"))
    return have == wanted or (wanted == "javascript" and have == "typescript")


# Input: ws (Workspace), board (Board), name (str), tag (dict)
# Output: tuple[dict[str, list[dict]], str | None]
# Processing: Where one defined tag is found in the code: {block_id: [items]} and a reason when it can't run.
# Changed by: Claude Code
# Date: 2026-12-10
def find_tag(ws: Any, board: Any, name: str, tag: dict[str, Any]) -> tuple[dict[str, list[dict[str, Any]]], str | None]:
    from backend.whiteboard.overlays import block_at_line, code_files

    files = [b for b in code_files(board) if _language_fits(str(tag.get("language", "any")), b.path)]
    hits: list[tuple[Any, int]] = []
    if tag["engine"] == "regex":
        cache = getattr(ws, "tag_cache", None)
        if cache is None:
            cache = ws.tag_cache = TagCache()
        hits = [(block, line) for block in files for line in cache.lines(ws.root, block.path, str(tag["pattern"]))]
    elif tag["engine"] == "semgrep":
        if not shutil.which("semgrep"):
            return {}, f"tag {name!r} uses semgrep, which is not installed (pip install semgrep), or use engine regex"
        hits = _semgrep(ws.root, files, tag)
    else:
        return {}, f"tag {name!r} uses tree_sitter, which is not available yet; use engine regex"
    found: dict[str, list[dict[str, Any]]] = {}
    for block, line in hits:
        item = {"message": name.replace("_", " "), "file": block.path, "line": line, "tag": name}
        found.setdefault(block.id, []).append(item)
        inner = block_at_line(board, block.path, line)
        if inner and inner != block.id:
            found.setdefault(inner, []).append(item)
    return found, None


# Input: root (Path), files (list[Block]), tag (dict)
# Output: list[tuple[Block, int]]
# Processing: Run one semgrep pattern over the files; nothing when semgrep fails.
# Changed by: Claude Code
# Date: 2026-12-10
def _semgrep(root: Path, files: list[Any], tag: dict[str, Any]) -> list[tuple[Any, int]]:
    if not files:
        return []
    by_path = {b.path: b for b in files}
    lang = {"pytorch": "python"}.get(str(tag.get("language")), str(tag.get("language", "python")))
    try:
        out = subprocess.run(["semgrep", "--json", "--quiet", "--lang", lang, "-e", str(tag["pattern"]),
                              *by_path], cwd=root, capture_output=True, text=True, timeout=60)
        results = json.loads(out.stdout or "{}").get("results", [])
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    return [(by_path[r["path"]], int(r["start"]["line"])) for r in results if r.get("path") in by_path]


class Graph:
    """The board as something rules can walk: what each block contains, calls and imports."""

    # Input: board (Board)
    # Output: None
    # Processing: Index the board's arrows, parents and endpoint handlers once per run.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def __init__(self, board: Any) -> None:
        self.board = board
        self.children: dict[str, list[str]] = {}
        for block in board.blocks.values():
            if block.parent:
                self.children.setdefault(block.parent, []).append(block.id)
        self.out: dict[str, dict[str, list[str]]] = {"calls": {}, "imports": {}}
        for arrow in board.arrows.values():
            for via, types in VIA_ARROWS.items():
                if arrow.type in types:
                    self.out[via].setdefault(arrow.source, []).append(arrow.target)
        self.handlers: dict[str, str] = {}
        for endpoint in board.endpoints.values():
            block = handler_block(board, endpoint)
            if block:
                self.handlers[endpoint.id] = block.id
                self.out["calls"].setdefault(f"ep:{endpoint.id}", []).append(block.id)

    # Input: node (str), via (str)
    # Output: list[str]
    # Processing: The blocks one step away from a node along one relationship.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def step(self, node: str, via: str) -> list[str]:
        if via == "contains":
            return self.children.get(node, [])
        if via == "routes_to":
            return [self.handlers[node[3:]]] if node.startswith("ep:") and node[3:] in self.handlers else []
        if via in self.out:
            nxt = list(self.out[via].get(node, []))
            if node.startswith("ep:") and node[3:] in self.handlers:  # an endpoint calls what its handler calls
                nxt += self.out[via].get(self.handlers[node[3:]], [])
            return nxt
        return []

    # Input: start (str), via (str), tagged (set[str])
    # Output: bool
    # Processing: Whether walking from a node along one relationship reaches a tagged block (the node itself counts).
    # Changed by: Claude Code
    # Date: 2026-12-10
    def reaches(self, start: str, via: str, tagged: set[str]) -> bool:
        seen, todo = {start}, deque([(start, 0)])
        while todo:
            node, depth = todo.popleft()
            real = self.handlers.get(node[3:], node) if node.startswith("ep:") else node
            if real in tagged:
                return True
            if depth >= MAX_DEPTH:
                continue
            for nxt in self.step(node, via):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append((nxt, depth + 1))
        return False


# Input: board (Board), endpoint (Endpoint)
# Output: Block | None
# Processing: The block that handles an endpoint (its handler may be a block id or a file path, maybe with :symbol).
# Changed by: Claude Code
# Date: 2026-12-10
def handler_block(board: Any, endpoint: Any) -> Any:
    handler = endpoint.handler
    if not handler:
        return None
    if handler in board.blocks:
        return board.blocks[handler]
    return board.block_for_path(str(handler).split(":", 1)[0])


class Run:
    """One evaluation of custom overlays against a board, sharing tag results between them."""

    # Input: ws (Workspace), board (Board), premade (dict[str, Callable])
    # Output: None
    # Processing: Remember what is needed to work tags out lazily.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def __init__(self, ws: Any, board: Any, premade: dict[str, Any]) -> None:
        self.ws, self.board, self.premade = ws, board, premade
        self.graph = Graph(board)
        self._tags: dict[str, tuple[dict[str, list[dict[str, Any]]], set[str]]] = {}
        self.problems: list[str] = []

    # Input: name (str), defined (dict)
    # Output: tuple[dict[str, list[dict]], set[str]]
    # Processing: A tag's direct results, and every block that carries it (the blocks it was found on and everything holding them), worked out once per run.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def tag(self, name: str, defined: dict[str, Any]) -> tuple[dict[str, list[dict[str, Any]]], set[str]]:
        key = f"{name}:{json.dumps(defined.get(name), sort_keys=True)}"
        if key in self._tags:
            return self._tags[key]
        if name in defined:
            direct, problem = find_tag(self.ws, self.board, name, defined[name])
            if problem:
                self.problems.append(problem)
        elif name in self.premade:
            direct = self.premade[name](self.ws, self.board)
            if name == "test_health":  # a tag means "needs attention": failing or untested
                direct = {b: items for b, items in direct.items() if items and items[0].get("status") != "tested"}
        else:
            direct = {}
            self.problems.append(f"tag {name!r} is not defined; add it to define_tags")
        carried: set[str] = set()
        for block_id in direct:
            current, guard = block_id, set()
            while current and current in self.board.blocks and current not in guard:
                guard.add(current)
                carried.add(current)
                current = self.board.blocks[current].parent
        self._tags[key] = (direct, carried)
        return self._tags[key]

    # Input: match (dict), defined (dict)
    # Output: list[tuple[str, dict]]
    # Processing: The nodes a match picks: (node key, item) where the key is a block id, or "ep:<id>" for an endpoint.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def pick(self, match: dict[str, Any], defined: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
        node_type = match.get("node_type")
        nodes: list[tuple[str, dict[str, Any]]] = []
        if node_type == "endpoint":
            for endpoint in sorted(self.board.endpoints.values(), key=lambda e: e.id):
                if match.get("path") and not fnmatch.fnmatch(endpoint.path, match["path"]):
                    continue
                nodes.append((f"ep:{endpoint.id}", {"message": f"{endpoint.method} {endpoint.path}",
                                                    "endpoint": endpoint.id}))
        elif node_type == "finding":
            if match.get("has_tag"):
                direct, _ = self.tag(match["has_tag"], defined)
                for block_id, items in direct.items():
                    for item in items:
                        nodes.append((block_id, dict(item)))
            match = {k: v for k, v in match.items() if k != "has_tag"}
        else:
            kinds = NODE_KINDS.get(node_type) if node_type else None
            for block in self.board.blocks.values():
                if kinds and block.kind not in kinds:
                    continue
                if match.get("path") and not fnmatch.fnmatch(block.path or "", match["path"]):
                    continue
                nodes.append((block.id, {"message": block.name, **({"file": block.path} if block.path else {})}))
        kept = []
        for key, item in nodes:
            real = self.graph.handlers.get(key[3:]) if key.startswith("ep:") else key
            if "has_tag" in match and node_type != "finding":
                _, carried = self.tag(match["has_tag"], defined)
                if real not in carried:
                    continue
            if "reaches" in match:
                _, carried = self.tag(match["reaches"]["tag"], defined)
                if not self.graph.reaches(key, match["reaches"]["via"], carried):
                    continue
            if "not_reaches" in match:
                _, carried = self.tag(match["not_reaches"]["tag"], defined)
                if self.graph.reaches(key, match["not_reaches"]["via"], carried):
                    continue
            kept.append((key, item))
        return kept

    # Input: spec (dict)
    # Output: dict[str, list[dict]]
    # Processing: A block-channel custom overlay: {block_id: [items]} for the blocks its match picks.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def blocks(self, spec: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        defined = spec.get("define_tags") or {}
        badge = (spec.get("style") or {}).get("badge") or spec.get("label", "")
        found: dict[str, list[dict[str, Any]]] = {}
        for key, item in self.pick(spec["match"], defined):
            item = {**item, "message": f"{badge}: {item['message']}" if badge else item["message"]}
            if key.startswith("ep:"):
                endpoint = self.board.endpoints[key[3:]]
                handler = self.graph.handlers.get(endpoint.id)
                for block_id in {endpoint.service, handler} - {None}:
                    if block_id in self.board.blocks:
                        found.setdefault(block_id, []).append(item)
            elif key in self.board.blocks:
                found.setdefault(key, []).append(item)
        return found

    # Input: spec (dict)
    # Output: list[dict]
    # Processing: An arrows-channel custom overlay: board arrows from blocks match picks to blocks to picks.
    # Changed by: Claude Code
    # Date: 2026-12-10
    def arrows(self, spec: dict[str, Any]) -> list[dict[str, Any]]:
        defined = spec.get("define_tags") or {}
        sources = {self.graph.handlers.get(k[3:], k) if k.startswith("ep:") else k
                   for k, _ in self.pick(spec["match"], defined)}
        targets = None
        if spec.get("to"):
            targets = {self.graph.handlers.get(k[3:], k) if k.startswith("ep:") else k
                       for k, _ in self.pick(spec["to"], defined)}
        types = VIA_ARROWS.get(spec.get("via") or "", None)
        out = []
        for arrow in sorted(self.board.arrows.values(), key=lambda a: a.id):
            if arrow.source not in sources or (targets is not None and arrow.target not in targets):
                continue
            if types is not None and arrow.type not in types:
                continue
            out.append({"id": arrow.id, "source": arrow.source, "target": arrow.target,
                        "label": arrow.endpoint or arrow.meta.get("label") or arrow.type})
            if len(out) >= MAX_ARROWS:
                break
        return number(out)


# Input: arrows (list[dict])
# Output: list[dict]
# Processing: Give each arrow a stable number (1, 2, 3...) so a zoomed-in board can label them.
# Changed by: Claude Code
# Date: 2026-12-10
def number(arrows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for n, arrow in enumerate(arrows, 1):
        arrow["number"] = n
    return arrows
