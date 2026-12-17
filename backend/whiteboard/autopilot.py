"""Autopilot: the person talks only to Atlas, which plans the work, splits it across agents and coordinates them.

1. **Plan.** One call to a fast model with the compact board outline (never the code) and the task. A small task
   gets one worker; a big one touching independent areas gets up to MAX_WORKERS, each owning some paths, some
   waiting for others. A task too vague to start becomes one question to the person.
2. **Set up.** Each worker (``pilot-1``...) is placed on the board with read access everywhere and write access
   only to the paths it owns. Workers whose paths overlap never run at the same time.
3. **Shared context.** Every worker starts with the same team brief (task, plan, board outline, rules) at the
   start of its system prompt, so the prompt cache pays for it in full once. Workers leave handoff notes with
   ``/note`` and read them with ``/notes``; a finished worker's short summary goes to the workers that wait on it.
4. **Coordinate.** A worker that fails or says ``BLOCKED:`` is retried once with what went wrong; if it is still
   stuck, autopilot pauses and asks the person, and their answer goes to that worker.
5. **Finish.** One short report, put together from the workers' summaries without another model call.

The person can stop a job at any time. Start one with ``POST /api/v1/whiteboard/autopilot``.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from typing import Any, Callable

from backend.whiteboard.engine import USER

MAX_WORKERS = int(os.environ.get("PLOVANE_AUTOPILOT_WORKERS", "3"))
PLANNER_MODEL = os.environ.get("PLOVANE_AUTOPILOT_MODEL", "claude-haiku-5-5")
SUMMARY_CHARS = 600
"""What a worker's result may pass on to others: the handoff, not the transcript."""
RETRIES = 1
POLL_SECONDS = 0.5
OUTLINE_CHARS = 6000
"""The board outline in the plan and the brief: enough to know the parts, never the code."""

PLAN_PROMPT = """You are Atlas, the architect of a software project drawn on a Plovane whiteboard. Plan how AI \
coding agents should do the task below. Answer with JSON only:
{{"question": null, "workers": [{{"goal": "what this agent builds, in one or two sentences", \
"paths": ["folders or files it may change"], "after": [indexes of workers it must wait for], \
"context": "main"}}]}}

Rules:
- One worker unless the task is big AND splits into parts that touch different folders (for example a backend \
API and the frontend that calls it). At most {max_workers} workers. Splitting costs tokens: only split when \
the parts are each substantial.
- Paths are relative to the project root. Two workers must not own the same path or one inside the other.
- A worker that needs another's result (an API it calls, a module it imports) lists it in "after".
- "context" is the memory a worker reads and writes: workers in one context share it. Keep every worker in one \
context ("main"). Give separate contexts only when the task is really complex and splits into parts that need \
little of each other's detail (for example a game engine and a web dashboard); contexts whose workers depend on \
each other then overlap and share what they hand over.
- If the task is too vague to start (you cannot tell what to build), set "question" to one short question for \
the person and "workers" to [].

Project outline:
{outline}

Task: {task}"""

RULES = """You are one of {count} agents on this job; Atlas, the architect, coordinates you.
- Change only the paths you own (listed below for each agent); read anything.
- Read code with /outline PATH and /symbol PATH NAME, not whole files. Read /recall and /notes first.
- Your context is memory shared with the other agents in it: /remember "fact" what they need to know,
  /remember "fact" --with CONTEXT to save it where your context overlaps another, and /send CONTEXT "item" to hand
  something to a context you do not overlap.
- When you change something another agent relies on (a function name, a route, a data shape), leave a handoff
  note: /note "renamed charge() to capture(); callers updated".
- If you cannot go on without someone else (a missing interface, access you lack, a decision only the person
  can make), stop and reply with one line starting "BLOCKED:" and the reason.
- When done, reply in at most five lines: files changed, interfaces others use, anything left open."""


# Input: text (str)
# Output: dict[str, Any] | None
# Processing: The first JSON object in a model's reply, or None.
# Changed by: Claude Code
# Date: 2026-12-16
def parse_json(text: str) -> dict[str, Any] | None:
    match = re.search(r"\{.*\}", text or "", re.S)
    if not match:
        return None
    try:
        found = json.loads(match.group(0))
    except ValueError:
        return None
    return found if isinstance(found, dict) else None


# Input: a (str), b (str)
# Output: bool
# Processing: Whether two project paths overlap (the same, or one inside the other; "" is the whole project).
# Changed by: Claude Code
# Date: 2026-12-16
def overlaps(a: str, b: str) -> bool:
    a, b = a.strip("/"), b.strip("/")
    return a in ("", ".") or b in ("", ".") or a == b or a.startswith(b + "/") or b.startswith(a + "/")


# Input: raw (dict[str, Any] | None), task (str)
# Output: dict[str, Any]
# Processing: A checked plan: at most MAX_WORKERS workers with goals and paths, valid waits, and a wait added between workers whose paths overlap (so they never run together); one worker for the whole task when the plan is unusable.
# Changed by: Claude Code
# Date: 2026-12-16
def checked_plan(raw: dict[str, Any] | None, task: str) -> dict[str, Any]:
    if raw and isinstance(raw.get("question"), str) and raw["question"].strip() and not raw.get("workers"):
        return {"question": raw["question"].strip()[:300], "workers": []}
    workers = []
    for item in (raw or {}).get("workers") or []:
        if not isinstance(item, dict) or not str(item.get("goal", "")).strip():
            continue
        paths = [str(p).strip().strip("/") for p in item.get("paths") or [] if isinstance(p, str)] or [""]
        plane = str(item.get("context") or item.get("plane") or "main").strip().lower()
        workers.append({"goal": str(item["goal"]).strip()[:400], "paths": paths,
                        "after": [i for i in item.get("after") or [] if isinstance(i, int)],
                        "context": plane if re.match(r"^[a-z0-9][a-z0-9_-]{0,30}$", plane) else "main"})
    workers = workers[:MAX_WORKERS]
    if not workers:
        workers = [{"goal": task, "paths": [""], "after": [], "context": "main"}]
    for i, worker in enumerate(workers):
        worker["after"] = sorted({a for a in worker["after"] if 0 <= a < i})  # only earlier workers: no cycles
        for j in range(i):
            if j not in worker["after"] and any(overlaps(p, q) for p in worker["paths"] for q in workers[j]["paths"]):
                worker["after"].append(j)  # shared paths: one after the other, never at once
        worker["after"].sort()
    return {"question": None, "workers": workers}


class Job:
    """One autopilot run: the task, the plan, each worker's state, and what Atlas has said to the person."""

    # Input: task (str)
    # Output: None
    # Processing: A new job, waiting to be planned.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def __init__(self, task: str) -> None:
        self.id = uuid.uuid4().hex[:8]
        self.task = task
        self.state = "planning"  # planning | running | needs_you | done | failed | stopped
        self.workers: list[dict[str, Any]] = []
        self.messages: list[dict[str, Any]] = []
        self.question: dict[str, Any] | None = None
        self.answers: list[str] = []
        self.started = time.time()
        self.finished: float | None = None
        self.stop = threading.Event()
        self.brief = ""

    # Input: text (str)
    # Output: None
    # Processing: Something Atlas tells the person.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def say(self, text: str) -> None:
        self.messages.append({"at": time.time(), "text": text})

    # Input: none
    # Output: dict[str, Any]
    # Processing: The job as the panel shows it.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def view(self) -> dict[str, Any]:
        return {"id": self.id, "task": self.task, "state": self.state, "messages": self.messages,
                "question": self.question, "seconds": round((self.finished or time.time()) - self.started, 1),
                "workers": [{k: w.get(k) for k in ("name", "goal", "paths", "after", "state", "summary", "attempts")}
                            for w in self.workers]}


class Autopilot:
    """The jobs of one workspace, run by Atlas over the workspace's agent chat."""

    # Input: workspace (Any), lock (Any), chat (AgentChat), planner (Callable[[str], str] | None)
    # Output: None
    # Processing: Keep the workspace, its lock and agent chat; tests pass a planner that returns the plan's JSON.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def __init__(self, workspace: Any, lock: Any, chat: Any, planner: Callable[[str], str] | None = None) -> None:
        self.workspace = workspace
        self.lock = lock
        self.chat = chat
        self.planner = planner or self._model_planner
        self.jobs: dict[str, Job] = {}

    # -- Public API ---------------------------------------------------------------

    # Input: task (str)
    # Output: dict[str, Any]
    # Processing: Start a job on a background thread and return its first view.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def start(self, task: str) -> dict[str, Any]:
        task = " ".join((task or "").split())
        if not task:
            raise ValueError("say what to build, e.g. 'add password reset to the API and the login page'")
        if any(j.state in ("planning", "running") for j in self.jobs.values()):
            raise RuntimeError("autopilot is already running a job; wait for it or stop it")
        job = Job(task)
        self.jobs[job.id] = job
        threading.Thread(target=self._run, args=(job,), daemon=True, name=f"autopilot-{job.id}").start()
        return job.view()

    # Input: job_id (str)
    # Output: dict[str, Any]
    # Processing: A job's current view.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def status(self, job_id: str) -> dict[str, Any]:
        return self._job(job_id).view()

    # Input: job_id (str), text (str)
    # Output: dict[str, Any]
    # Processing: The person's answer to Atlas's question: for a stuck worker it goes to that worker; for a vague task it is added to the task and planning starts again.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def answer(self, job_id: str, text: str) -> dict[str, Any]:
        job = self._job(job_id)
        if job.state != "needs_you" or not job.question:
            raise RuntimeError("Atlas has not asked anything")
        text = text.strip()
        question, job.question = job.question, None
        job.say(f"You answered: {text}")
        if question.get("worker"):
            worker = next(w for w in job.workers if w["name"] == question["worker"])
            worker["state"], worker["attempts"] = "waiting", 0
            worker["follow_up"] = f"The person answered: {text}. Carry on with your part."
            job.state = "running"
            threading.Thread(target=self._coordinate, args=(job,), daemon=True).start()
        else:
            job.task = f"{job.task}\n(The person added: {text})"
            job.state = "planning"
            threading.Thread(target=self._run, args=(job,), daemon=True).start()
        return job.view()

    # Input: job_id (str)
    # Output: dict[str, Any]
    # Processing: Stop a job: no new worker starts, and the job ends once running turns finish.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def stop(self, job_id: str) -> dict[str, Any]:
        job = self._job(job_id)
        job.stop.set()
        if job.state in ("planning", "running", "needs_you"):
            job.state, job.finished = "stopped", time.time()
            job.say("Stopped. Work already finished is kept; nothing new will start.")
        return job.view()

    # Input: none
    # Output: dict[str, Any] | None
    # Processing: The most recent job's view, for a panel that reopens.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def latest(self) -> dict[str, Any] | None:
        return max(self.jobs.values(), key=lambda j: j.started).view() if self.jobs else None

    # -- Steps --------------------------------------------------------------------

    # Input: job_id (str)
    # Output: Job
    # Processing: A job by id, or LookupError.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _job(self, job_id: str) -> Job:
        if job_id not in self.jobs:
            raise LookupError(f"no autopilot job {job_id!r}")
        return self.jobs[job_id]

    # Input: job (Job)
    # Output: None
    # Processing: Plan, set up and coordinate a job; any error ends it with Atlas saying what went wrong.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _run(self, job: Job) -> None:
        try:
            outline = self._outline()
            plan = checked_plan(parse_json(self._ask_planner(job, outline)), job.task)
            if job.stop.is_set():
                return
            if plan["question"]:
                job.state, job.question = "needs_you", {"text": plan["question"], "worker": None}
                job.say(plan["question"])
                return
            self._setup(job, plan["workers"], outline)
            job.state = "running"
            names = ", ".join(f"{w['name']} ({', '.join(p or 'whole project' for p in w['paths'])})" for w in job.workers)
            job.say(f"Plan: {len(job.workers)} agent{'s' if len(job.workers) > 1 else ''}. {names}.")
            self._coordinate(job)
        except Exception as exc:  # noqa: BLE001  (the person must hear about any failure)
            job.state, job.finished = "failed", time.time()
            job.say(f"Autopilot stopped: {type(exc).__name__}: {exc}")

    # Input: job (Job), outline (str)
    # Output: str
    # Processing: The planner's reply for this job; with no model available, an empty reply (one worker).
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _ask_planner(self, job: Job, outline: str) -> str:
        try:
            return self.planner(PLAN_PROMPT.format(max_workers=MAX_WORKERS, outline=outline, task=job.task))
        except Exception as exc:  # noqa: BLE001
            job.say(f"Planning without a model ({type(exc).__name__}): one agent takes the whole task.")
            return ""

    # Input: prompt (str)
    # Output: str
    # Processing: Ask for the plan over plain HTTP (no SDK needed), through the provider the agents use: the fast planning model (Claude Haiku by default) on Claude, else that provider's default model.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _model_planner(self, prompt: str) -> str:
        from backend.whiteboard import agent_chat, llm_agent

        name = agent_chat.provider()
        if not llm_agent.api_key(name):
            name = next((p for p in ("anthropic", "deepseek", "openai") if llm_agent.api_key(p)), name)
        model = PLANNER_MODEL if name == "anthropic" else agent_chat.model_for(name)
        text, _usage = llm_agent.complete(name, model, "You plan software work for a small team. Reply with JSON only.",
                                          prompt, max_tokens=1500)
        return text

    # Input: none
    # Output: str
    # Processing: The board's compact outline (parts, summaries, arrows) as text, cut to OUTLINE_CHARS.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _outline(self) -> str:
        from backend.whiteboard import llm_agent
        from backend.whiteboard.board_ai import board_reply

        with self.lock:
            self.workspace.sync()
            text = json.dumps(llm_agent.compact_board(board_reply(self.workspace)), separators=(",", ":"))
        return text[:OUTLINE_CHARS]

    # Input: job (Job), plan (list[dict[str, Any]]), outline (str)
    # Output: None
    # Processing: Place each worker on the board with read access everywhere and write access to its own paths (folders made when missing), and write the shared brief.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _setup(self, job: Job, plan: list[dict[str, Any]], outline: str) -> None:
        root = self.workspace.root
        for i, item in enumerate(plan):
            name = f"pilot-{i + 1}"
            with self.lock:
                if name not in self.workspace.board.agents:
                    self._command(f"/agent add {name}")
                self._command(f'/agent grant {name} "" --mode read')
                for path in item["paths"]:
                    if path and not (root / path).exists():
                        target = root / path
                        (target.parent if target.suffix else target).mkdir(parents=True, exist_ok=True)
                        if target.suffix:
                            target.touch()
                    self._command(f'/agent grant {name} "{path}" --mode read-write')
            try:
                self.chat.reset(name)  # a fresh context for this job
            except RuntimeError:
                pass
            job.workers.append({**item, "name": name, "state": "waiting", "summary": "", "attempts": 0, "mark": 0})
        with self.lock:
            self._place_in_contexts(job)
        team = "\n".join(f"- {w['name']} (context {w.get('context', 'main')}): {w['goal']} Owns: {', '.join(p or 'the whole project' for p in w['paths'])}."
                         + (f" Starts after {', '.join(job.workers[a]['name'] for a in w['after'])}." if w["after"] else "")
                         for w in job.workers)
        job.brief = (f"Task: {job.task}\n\nTeam:\n{team}\n\n" + RULES.format(count=len(job.workers))
                     + f"\n\nProject outline (from the whiteboard):\n{outline}")

    # Input: job (Job)
    # Output: None
    # Processing: Put the workers in their contexts in .plovane/context.plc (one context unless Atlas split a complex task); contexts whose workers depend on each other are placed overlapping, so what they hand over is saved once in the overlap they share.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _place_in_contexts(self, job: Job) -> None:
        from backend.whiteboard import plc

        try:
            model = plc.load(self.workspace.root)
        except plc.PlcError as exc:
            job.say(f"Left the agent memory alone: .plovane/{plc.FILE} could not be read ({exc}).")
            return
        if model is None:
            model = plc.starter([], self.workspace.root.name)
            model["contexts"]["main"] = model["contexts"].pop("project")
            model["contexts"]["main"]["id"] = "main"
        plane = next(iter(model["planes"]))
        used: list[str] = []
        for worker in job.workers:
            cid = worker.get("context") or "main"
            if cid not in model["contexts"]:
                # Next to the previous new context, overlapping it by a third, so they share an overlap.
                last = plc.rect_of(model, used[-1]) if used and used[-1] in model["contexts"] else None
                spot = (last[0] + last[2] * 0.67, last[1] + 30) if last else (40.0, 60.0)
                model["contexts"][cid] = plc.new_context(cid, plane, cid, spot)
            plc.join(model, cid, worker["name"])
            if cid not in used:
                used.append(cid)
        if len(used) > 1:
            for worker in job.workers:
                for before in worker["after"]:
                    source, target = job.workers[before].get("context") or "main", worker.get("context") or "main"
                    if source != target and not any(x["from"] == source and x["to"] == target for x in model["sends"]):
                        model["sends"].append({"from": source, "to": target, "label": "handoff"})
            job.say(f"Split into {len(used)} contexts: {', '.join(used)}.")
        plc.sync_shared(model)
        plc.arrange(model)  # Atlas fits each area to its memory and keeps the overlaps it just made
        plc.sync_shared(model)
        plc.save(self.workspace.root, model)

    # Input: command (str)
    # Output: dict[str, Any]
    # Processing: Run a setup command for the person who started autopilot (they asked for these agents), confirmed.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _command(self, command: str) -> dict[str, Any]:
        reply = self.workspace.command(command, actor=USER, confirm=True)
        if not reply["ok"]:
            raise RuntimeError(f"{command}: {(reply.get('error') or {}).get('message')}")
        return reply

    # Input: job (Job)
    # Output: None
    # Processing: Start every worker whose waits are done, collect finished ones, retry or ask about stuck ones, and finish when all are done.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _coordinate(self, job: Job) -> None:
        while not job.stop.is_set() and job.state == "running":
            for worker in job.workers:
                if worker["state"] == "waiting" and all(job.workers[a]["state"] == "done" for a in worker["after"]):
                    self._dispatch(job, worker)
                elif worker["state"] == "working":
                    self._collect(job, worker)
            if job.state != "running":
                return
            if all(w["state"] == "done" for w in job.workers):
                self._finish(job)
                return
            time.sleep(POLL_SECONDS)

    # Input: job (Job), worker (dict[str, Any])
    # Output: None
    # Processing: Send a worker its goal (with the team brief, and the summaries of the workers it waited for), or, on a retry or after the person answered, only the follow-up.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _dispatch(self, job: Job, worker: dict[str, Any]) -> None:
        follow_up = worker.pop("follow_up", None)
        if follow_up:
            prompt = f"[Atlas asks] {follow_up}"  # same conversation: the goal is already in its context
        else:
            handoffs = "\n".join(f"{job.workers[a]['name']} finished: {job.workers[a]['summary']}"
                                 for a in worker["after"])
            prompt = f"[Atlas asks] Your part: {worker['goal']}"
            if handoffs:
                prompt += f"\n\nFrom the agents before you:\n{handoffs}"
        worker["mark"] = self._event_count(worker["name"])
        worker["state"] = "working"
        self.chat.send(worker["name"], prompt, brief=job.brief)

    # Input: name (str)
    # Output: int
    # Processing: How many chat events an agent has, to tell this turn's events from earlier ones.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _event_count(self, name: str) -> int:
        convo = self.chat.conversations.get(name)
        return len(convo.events) if convo else 0

    # Input: job (Job), worker (dict[str, Any])
    # Output: None
    # Processing: When a worker's turn has ended: keep its summary, or retry it once with what went wrong, then ask the person.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _collect(self, job: Job, worker: dict[str, Any]) -> None:
        convo = self.chat.conversations.get(worker["name"])
        if convo is None or convo.running or len(convo.events) <= worker["mark"]:
            return
        events = convo.events[worker["mark"]:]
        said = [e["text"] for e in events if e["role"] == "assistant" and e.get("text")]
        errors = [e["text"] for e in events if e["role"] == "error"]
        last = said[-1].strip() if said else ""
        blocked = next((line for line in last.splitlines() if line.strip().upper().startswith("BLOCKED:")), None)
        if not errors and not blocked and last:
            worker["state"], worker["summary"] = "done", last[:SUMMARY_CHARS]
            job.say(f"{worker['name']} finished: {worker['summary']}")
            return
        problem = blocked or (errors[-1] if errors else "it ended without saying what it did")
        if worker["attempts"] < RETRIES:
            worker["attempts"] += 1
            worker["state"] = "waiting"
            worker["follow_up"] = (f"Your last attempt stopped: {problem[:300]}. Read /notes, fix what you can within "
                                    f"your paths and finish your part; reply BLOCKED: only if you truly cannot.")
            job.say(f"{worker['name']} hit a problem ({problem[:160]}); asked it to try again.")
            return
        worker["state"] = "blocked"
        job.state = "needs_you"
        job.question = {"text": f"{worker['name']} is stuck: {problem[:300]} What should it do?", "worker": worker["name"]}
        job.say(job.question["text"])

    # Input: job (Job)
    # Output: None
    # Processing: End the job with one short report put together from the workers' summaries (no model call).
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _finish(self, job: Job) -> None:
        job.state, job.finished = "done", time.time()
        parts = "\n".join(f"- **{w['name']}**: {w['summary']}" for w in job.workers)
        job.say(f"Done in {round(job.finished - job.started)} s with {len(job.workers)} "
                f"agent{'s' if len(job.workers) > 1 else ''}.\n{parts}")
