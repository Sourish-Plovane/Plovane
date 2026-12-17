"""Widgets: what Atlas and agents put on the whiteboard to show what is happening.

A widget's definition (its kind, label, the block it sits on, what it tracks and
its if / elif / else rules) is part of the board and of the .plo file. Its live
values (a progress bar's value, a status light's state, a log's lines) change
often, so they sit beside the board in ``.plovane/widgets.json``, like tasks: no
undo history and no .plo rewrite for every tick of a progress bar.

    progress    a bar: value of max (a GPU run, files written, tests passed)
    status      a light: idle, working, waiting, done or failed, with a line of text
    checklist   a plan: items that are todo, doing, done or failed
    metric      one number with a unit and a sparkline of its recent values (tokens, cost, GPU use)
    chart       a line, area, bar or pie chart of points (set ID point N adds one)
    animation   a block or arrow that pulses, glows, shakes, bounces, spins, blinks or flows
    timer       time so far and time left (from a task, or started when it is put)
    log         the last lines something wrote
    note        a callout with text
    highlight   a glow (pulsing if asked) on the block it sits on

What a widget shows: its definition, then what it tracks (a task or an agent),
then its live values, then each of its rules whose condition holds, in order.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

FILE = "widgets.json"
MAX_LOG = 40
MAX_HISTORY = 30
MAX_ITEMS = 40
MAX_TEXT = 200
SHOW_DONE = 120
"""Seconds an agent's status light stays after its turn ends."""
STALE_WORK = 900
"""Seconds without a word from a "working" agent before it reads as idle: its turn ended without saying so."""
LISTENERS: list[Callable[[dict[str, Any], Path], Any]] = []
"""Called with every widget event and the widget file it came from; the server adds its live event bus."""
_LOCKS: dict[Path, threading.Lock] = {}
_GUARD = threading.Lock()


# Input: name (Any)
# Output: str
# Processing: A name as a fact key: lowercase letters, digits and _ ("GPU train-1" -> gpu_train_1).
# Changed by: Claude Code
# Date: 2026-12-14
def key(name: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_") or "_"


class WidgetStore:
    """The live values of one project's widgets, the agents' states and which reactions have fired."""

    # Input: root (Path | str)
    # Output: None
    # Processing: Bind to the project's .plovane/widgets.json.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def __init__(self, root: Path | str) -> None:
        self.path = Path(root).resolve() / ".plovane" / FILE
        with _GUARD:
            self.lock = _LOCKS.setdefault(self.path, threading.Lock())

    # Input: none
    # Output: dict[str, Any]
    # Processing: The stored values, agents and fired reactions; empty when there is no file.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        return {"values": data.get("values") or {}, "agents": data.get("agents") or {},
                "fired": data.get("fired") or {}}

    # Input: data (dict[str, Any])
    # Output: None
    # Processing: Write the file whole (a temporary file, then a rename).
    # Changed by: Claude Code
    # Date: 2026-12-14
    def save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        temp.replace(self.path)

    # Input: wid (str), changes (dict[str, Any]), by (str)
    # Output: dict[str, Any]
    # Processing: Merge new live values into one widget (numbers keep a short history for sparklines).
    # Changed by: Claude Code
    # Date: 2026-12-14
    def update(self, wid: str, changes: dict[str, Any], by: str) -> dict[str, Any]:
        with self.lock:
            data = self.load()
            live = data["values"].setdefault(wid, {})
            for name, value in changes.items():
                if name == "value" and value is not None:
                    live["history"] = (live.get("history", []) + [value])[-MAX_HISTORY:]
                live[name] = value
            live["by"], live["at"] = by, time.time()
            self.save(data)
        self.emit({"type": "set", "widget": wid, "actor": by, "values": changes})
        return live

    # Input: wid (str), line (str), by (str)
    # Output: dict[str, Any]
    # Processing: Add a line to a widget's log, keeping the last few.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def log(self, wid: str, line: str, by: str) -> dict[str, Any]:
        with self.lock:
            data = self.load()
            live = data["values"].setdefault(wid, {})
            live["lines"] = (live.get("lines", []) + [{"t": time.time(), "text": str(line)[:MAX_TEXT], "by": by}]
                             )[-MAX_LOG:]
            live["by"], live["at"] = by, time.time()
            self.save(data)
        self.emit({"type": "log", "widget": wid, "actor": by, "line": str(line)[:MAX_TEXT]})
        return live

    # Input: wid (str), text (str), state (str), base (list), by (str)
    # Output: dict[str, Any]
    # Processing: Set one checklist item's state (adding the item when it is new), starting from the defined items.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def item(self, wid: str, text: str, state: str, base: list[Any], by: str) -> dict[str, Any]:
        with self.lock:
            data = self.load()
            live = data["values"].setdefault(wid, {})
            items = live.get("items") or [normal_item(i) for i in base]
            for entry in items:
                if entry["text"] == text:
                    entry["state"] = state
                    break
            else:
                items.append({"text": str(text)[:MAX_TEXT], "state": state})
            live["items"], live["by"], live["at"] = items[:MAX_ITEMS], by, time.time()
            self.save(data)
        self.emit({"type": "item", "widget": wid, "actor": by, "item": text, "state": state})
        return live

    # Input: wid (str)
    # Output: None
    # Processing: Forget a widget's live values.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def forget(self, wid: str) -> None:
        with self.lock:
            data = self.load()
            if data["values"].pop(wid, None) is not None:
                self.save(data)

    # Input: agent (str), state (str), doing (str)
    # Output: None
    # Processing: Record what an agent is doing now (its chat turn), for its status light and for conditions.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def agent(self, agent: str, state: str, doing: str = "") -> None:
        with self.lock:
            data = self.load()
            before = data["agents"].get(agent, {})
            data["agents"][agent] = {"state": state, "doing": str(doing)[:MAX_TEXT],
                                     "since": before.get("since") if before.get("state") == state else time.time(),
                                     "at": time.time(), "steps": (before.get("steps", 0) + 1) if doing and
                                     state == "working" else (0 if state == "working" else before.get("steps", 0))}
            self.save(data)
        self.emit({"type": "agent", "agent": agent, "state": state, "doing": doing})

    # Input: none
    # Output: list[str]
    # Processing: Set every agent still marked working back to idle, for when the server starts: no turn survives a restart. Returns their names.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def settle(self) -> list[str]:
        with self.lock:
            data = self.load()
            stuck = [name for name, a in data["agents"].items() if a.get("state") == "working"]
            for name in stuck:
                data["agents"][name].update(state="idle", doing="", since=time.time(), at=time.time())
            if stuck:
                self.save(data)
        return stuck

    # Input: fired (dict[str, bool])
    # Output: None
    # Processing: Remember which reactions' conditions held last time, so each fires once per change.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def remember(self, fired: dict[str, bool]) -> None:
        with self.lock:
            data = self.load()
            data["fired"] = fired
            self.save(data)

    # Input: event (dict[str, Any])
    # Output: None
    # Processing: Tell listeners (the browser stream) a widget changed.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def emit(self, event: dict[str, Any]) -> None:
        stamped = {"kind": "widget", "at": time.time(), **event}
        for listener in list(LISTENERS):
            try:
                listener(stamped, self.path)
            except Exception:  # noqa: BLE001  (a closed browser stream must not stop the work)
                pass


# Input: item (Any)
# Output: dict[str, str]
# Processing: A checklist item as {"text", "state"}; plain text starts as todo.
# Changed by: Claude Code
# Date: 2026-12-14
def normal_item(item: Any) -> dict[str, str]:
    if isinstance(item, dict):
        return {"text": str(item.get("text", ""))[:MAX_TEXT], "state": str(item.get("state", "todo"))}
    return {"text": str(item)[:MAX_TEXT], "state": "todo"}


# Input: ws (Workspace)
# Output: dict[str, dict[str, Any]]
# Processing: Every task as facts, keyed by its name and its id (the newest task wins a shared name).
# Changed by: Claude Code
# Date: 2026-12-14
def task_facts(ws: Any) -> dict[str, dict[str, Any]]:
    from backend.whiteboard.tasks import TaskBoard

    found: dict[str, dict[str, Any]] = {}
    try:
        tasks = TaskBoard(ws.root).listing()
    except Exception:  # noqa: BLE001  (a broken task file must not hide the board)
        return found
    for task in reversed(tasks):  # listing puts running and newest first; let those win
        progress = task.get("progress")
        facts = {"status": "waiting" if task.get("waiting") and task["status"] == "running" else task["status"],
                 "progress": None if progress is None else round(progress * 100, 1), "left": task.get("left"),
                 "left_text": task.get("left_text"), "elapsed": task.get("elapsed"),
                 "elapsed_text": task.get("elapsed_text"), "message": task.get("message") or "",
                 "overdue": bool(task.get("overdue")), "name": task.get("name"), "at": task.get("at")}
        found[key(task["name"])] = facts
        found[key(task["id"])] = facts
    return found


# Input: ws (Workspace)
# Output: dict[str, dict[str, Any]]
# Processing: Every agent's state as facts: from its chat (state, doing, steps) and its live marks (the file it is on). A working state with no word for STALE_WORK seconds reads as idle.
# Changed by: Claude Code
# Date: 2026-12-16
def agent_facts(ws: Any) -> dict[str, dict[str, Any]]:
    from backend.whiteboard.ops.live import snapshot

    stored = WidgetStore(ws.root).load()["agents"]
    now = time.time()
    for a in stored.values():
        if a.get("state") == "working" and now - float(a.get("at") or 0) > STALE_WORK:
            a.update(state="idle", doing="")  # its turn ended without saying so (a crash, a restart)
    found = {key(name): {"state": a.get("state", "idle"), "doing": a.get("doing", ""), "steps": a.get("steps", 0),
                         "working": a.get("state") == "working", "file": "", "name": name, "at": a.get("at")}
             for name, a in stored.items()}
    try:
        files = snapshot(ws)["files"]
    except Exception:  # noqa: BLE001
        files = {}
    for path, mark in files.items():
        entry = found.setdefault(key(mark.get("agent")), {"state": "working", "doing": "", "steps": 0,
                                                          "working": True, "name": mark.get("agent")})
        entry["file"] = path
        if entry["state"] == "idle":
            entry["state"], entry["working"] = "working", True
    for name in getattr(ws.board, "agents", {}):
        found.setdefault(key(name), {"state": "idle", "doing": "", "steps": 0, "working": False, "file": "",
                                     "name": name})
    return found


# Input: nested (dict[str, dict[str, Any]]), prefix (str)
# Output: dict[str, Any]
# Processing: Facts flattened to prefix.name.field.
# Changed by: Claude Code
# Date: 2026-12-14
def flat(nested: dict[str, dict[str, Any]], prefix: str) -> dict[str, Any]:
    return {f"{prefix}.{name}.{field}": value for name, facts in nested.items() for field, value in facts.items()}


class Facts:
    """Tasks, agents and widgets read once, for every widget and reaction on one board."""

    # Input: ws (Workspace), board (Board)
    # Output: None
    # Processing: Read tasks, agents and live widget values.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def __init__(self, ws: Any, board: Any) -> None:
        self.tasks = task_facts(ws)
        self.agents = agent_facts(ws)
        self.store = WidgetStore(ws.root).load()
        self.board = board
        self.shown: dict[str, dict[str, Any]] = {}
        for wid in (getattr(board, "widgets", {}) or {}):
            self.shown[wid] = self.widget(wid)

    # Input: wid (str)
    # Output: dict[str, Any]
    # Processing: What one widget shows: definition, then what it tracks, then live values, then its rules in order.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def widget(self, wid: str) -> dict[str, Any]:
        from backend.whiteboard.overlay_rules import holds

        spec = self.board.widgets[wid]
        shown: dict[str, Any] = {k: v for k, v in spec.items() if k not in ("rules",)}
        shown["id"] = wid
        local: dict[str, Any] = {}
        track = spec.get("track") or {}
        if track.get("kind") == "task":
            task = self.tasks.get(key(track.get("name")))
            if task is not None:
                local.update({f"task.{k}": v for k, v in task.items()})
                if task["progress"] is not None:
                    shown.update(value=task["progress"], max=100, unit=shown.get("unit", "%"))
                shown["state"] = {"running": "working"}.get(task["status"], task["status"])
                shown["text"] = task["message"] or (f"{task['left_text']} left" if task["status"] == "running"
                                                    and task.get("left") is not None else task["status"])
                shown["elapsed"], shown["left"] = task["elapsed"], task["left"]
            else:
                shown.setdefault("text", f"waiting for task {track.get('name')}")
                local["task.status"] = "missing"
        elif track.get("kind") == "agent":
            agent = self.agents.get(key(track.get("name")))
            if agent is not None:
                local.update({f"agent.{k}": v for k, v in agent.items()})
                shown["state"] = agent["state"]
                shown["text"] = agent["doing"] or (f"on {agent['file']}" if agent.get("file") else agent["state"])
        live = self.store["values"].get(wid, {})
        for name in ("label", "on", "color", "value", "max", "unit", "state", "text", "icon", "items", "pulse",
                     "lines", "history", "points", "labels", "style", "effect", "seconds"):
            if name in live:
                shown[name] = live[name]
        if "items" in shown:
            shown["items"] = [normal_item(i) for i in shown["items"]]
        if shown.get("kind") == "chart" and shown.get("value") is None and shown.get("points"):
            shown["value"] = shown["points"][-1]
        if shown.get("kind") == "animation":
            started = live.get("started")
            seconds = shown.get("seconds")
            shown["running"] = not (seconds and started and time.time() - started > seconds)
            shown["ends_at"] = started + seconds if seconds and started else None
        if shown.get("kind") == "timer" and "left" not in shown:
            started = live.get("started") or spec.get("started")
            shown["elapsed"] = round(time.time() - started) if started else None
        value, top = shown.get("value"), shown.get("max", 100 if shown.get("kind") == "progress" else None)
        percent = None
        if isinstance(value, (int, float)) and isinstance(top, (int, float)) and top:
            percent = max(0.0, min(100.0, round(100 * value / top, 1)))
        shown["percent"] = percent
        items = shown.get("items") or []
        local.update({"value": value, "max": top, "percent": percent, "state": shown.get("state"),
                      "text": shown.get("text"), "items.done": sum(i["state"] == "done" for i in items),
                      "items.total": len(items), "items.failed": sum(i["state"] == "failed" for i in items)})
        facts = {**self.everything(), **local}
        for rule in spec.get("rules", []):
            try:
                if holds(rule.get("if") or {}, facts):
                    shown.update(rule.get("set") or {})
            except Exception:  # noqa: BLE001  (a rule that cannot be judged shows nothing)
                continue
        shown["updated"] = live.get("at")
        shown["by"] = live.get("by") or spec.get("by")
        return shown

    # Input: none
    # Output: dict[str, Any]
    # Processing: Board-wide facts: task.NAME.*, agent.NAME.* and widget.ID.* (for reactions and top-level ifs).
    # Changed by: Claude Code
    # Date: 2026-12-14
    def everything(self) -> dict[str, Any]:
        facts = {**flat(self.tasks, "task"), **flat(self.agents, "agent")}
        for wid, shown in self.shown.items():
            for field in ("value", "max", "percent", "state", "text", "color"):
                facts[f"widget.{key(wid)}.{field}"] = shown.get(field)
        return facts


# Input: ws (Workspace), board (Board)
# Output: list[dict[str, Any]]
# Processing: Every widget as the browser draws it, plus a status light for each agent that is working now.
# Changed by: Claude Code
# Date: 2026-12-14
def view(ws: Any, board: Any) -> list[dict[str, Any]]:
    facts = Facts(ws, board)
    shown = list(facts.shown.values())
    tracked = {key((w.get("track") or {}).get("name")) for w in board.widgets.values()
               if (w.get("track") or {}).get("kind") == "agent"}
    for name, agent in facts.agents.items():
        record = board.agents.get(agent.get("name") or "")
        finished_long_ago = agent["state"] in ("done", "failed") and time.time() - (agent.get("at") or 0) > SHOW_DONE
        if record is None or name in tracked or agent["state"] == "idle" or finished_long_ago:
            continue
        shown.append({"id": f"agent:{agent['name']}", "kind": "status", "label": agent["name"], "on": record.block,
                      "state": agent["state"], "text": agent["doing"] or (f"on {agent['file']}" if agent["file"]
                                                                          else agent["state"]),
                      "auto": True, "steps": agent.get("steps", 0)})
    return shown
