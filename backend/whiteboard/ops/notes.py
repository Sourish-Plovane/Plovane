"""Handoff notes: how agents working on one project tell each other what they changed.

Each agent has its own context, so agent B does not know that agent A renamed a function. ``/note`` leaves a
short note ("renamed charge() to capture(); callers updated") and ``/notes`` reads the latest ones, which costs
far fewer tokens than rereading each other's code. Autopilot's workers are told to use them.
"""

from __future__ import annotations

import json
import time
from typing import Any

from backend.whiteboard.engine import Context
from backend.whiteboard.registry import OpError, integer, operation

MAX_NOTE = 600
"""Characters per note: a handoff, not a report."""
SHOWN = 20


# Input: ctx (Context)
# Output: Path
# Processing: The project's notes file, .plovane/notes.jsonl.
# Changed by: Claude Code
# Date: 2026-12-16
def notes_path(ctx: Context):
    return ctx.ws.store.dir / "notes.jsonl"


# Input: ctx (Context), text (str)
# Output: dict[str, Any]
# Processing: Leave a handoff note for the other agents and the person.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("notes.add", command="/note", mutates=False)
def add(ctx: Context, text: str) -> dict[str, Any]:
    """Leaves a short handoff note for the other agents working on this project."""
    note = " ".join(str(text or "").split())
    if not note:
        raise OpError("INVALID_ARGS", 'write the note, e.g. /note "renamed charge() to capture()"')
    row = {"at": time.time(), "by": ctx.actor, "text": note[:MAX_NOTE]}
    path = notes_path(ctx)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row) + "\n")
    return {"noted": row["text"], "by": row["by"]}


# Input: ctx (Context), last (Any)
# Output: dict[str, Any]
# Processing: The latest handoff notes, oldest first.
# Changed by: Claude Code
# Date: 2026-12-16
@operation("notes.list", command="/notes", mutates=False)
def list_notes(ctx: Context, last: Any = SHOWN) -> dict[str, Any]:
    """Shows the latest handoff notes from the agents on this project."""
    path = notes_path(ctx)
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []
    count = integer(last, "last")
    return {"notes": [{"by": r["by"], "text": r["text"]} for r in rows[-count:]], "total": len(rows)}
