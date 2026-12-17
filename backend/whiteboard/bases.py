"""Bases, setups and the questions Atlas asks to assemble a setup.

A base is the sheet the whiteboard draws: which diagram is on top and what is
under it. An overlay is a filter on a base: it shows one aspect of the code
(security, tests, requests...) and, when focused, leaves out what that aspect
is not about. A setup is a premade combination: one base, the overlays on it,
which of them are focused, and how far in to start.

Built-in bases and setups are always available; a .plo file can add its own or
replace one by using the same id. Each person picks their own base and setup
(board.views), so one person's choice never changes anyone else's board.
"""

from __future__ import annotations

import re
from typing import Any

TOPS = ("flow", "none")
"""What a base draws on top: flow is the diagram of the parts and what talks to what."""
BOTTOMS = ("parts", "folders", "none")
"""What a base draws under it: parts says what each file does; folders lists the folders and files."""


# Input: none
# Output: dict[str, dict[str, Any]]
# Processing: The built-in bases.
# Changed by: Claude Code
# Date: 2026-12-15
def default_bases() -> dict[str, dict[str, Any]]:
    return {
        "code": {"label": "How the code works", "top": "flow", "bottom": "parts",
                 "description": "A diagram of the parts and how they connect, and under it what each file does."},
        "overview": {"label": "Overview", "top": "flow", "bottom": "none",
                     "description": "Only the diagram: the main parts and what talks to what."},
        "files": {"label": "Files", "top": "none", "bottom": "folders",
                  "description": "The folders and files, like a file explorer."},
    }


# Input: none
# Output: dict[str, dict[str, Any]]
# Processing: The built-in setups: a base, its overlays, the focused ones and the starting zoom level.
# Changed by: Claude Code
# Date: 2026-12-15
def default_setups() -> dict[str, dict[str, Any]]:
    return {
        "developer": {"label": "Developer", "base": "code", "level": 3,
                      "overlays": ["api_endpoints", "api_requests", "test_health", "library_code"], "focus": [],
                      "description": "How the code works, with endpoints, requests and tests."},
        "security": {"label": "Security", "base": "code", "level": 1,
                     "overlays": ["cyber_security", "api_endpoints"], "focus": ["cyber_security"],
                     "description": "Only the parts with security findings, and what they connect to."},
        "reviewer": {"label": "Reviewer", "base": "code", "level": 2,
                     "overlays": ["test_health", "library_code"], "focus": [],
                     "description": "What each part does, with test health and reused code."},
        "newcomer": {"label": "New to this code", "base": "code", "level": 1, "overlays": [], "focus": [],
                     "description": "The diagram and a plain sentence for each file, nothing else."},
        "product": {"label": "Product or manager", "base": "overview", "level": 1,
                    "overlays": ["api_endpoints"], "focus": [],
                    "description": "The main parts, what they talk to and the endpoints people use."},
    }


# Input: board (Board)
# Output: dict[str, dict[str, Any]]
# Processing: Every base the board can use: the built-in ones, then the board's own (which win on the same id).
# Changed by: Claude Code
# Date: 2026-12-15
def all_bases(board: Any) -> dict[str, dict[str, Any]]:
    return {**default_bases(), **board.bases}


# Input: board (Board)
# Output: dict[str, dict[str, Any]]
# Processing: Every setup the board can use: the built-in ones, then the board's own (which win on the same id).
# Changed by: Claude Code
# Date: 2026-12-15
def all_setups(board: Any) -> dict[str, dict[str, Any]]:
    return {**default_setups(), **board.setups}


# Input: board (Board), actor (str)
# Output: dict[str, Any]
# Processing: An actor's base, setup and focused overlays (the code base and no setup until they pick one).
# Changed by: Claude Code
# Date: 2026-12-15
def base_view(board: Any, actor: str) -> dict[str, Any]:
    view = board.views.get(actor) or {}
    bases = all_bases(board)
    base = view.get("base") if view.get("base") in bases else "code"
    return {"base": base, "spec": bases[base], "setup": view.get("setup"), "focus": list(view.get("focus") or []),
            "answers": dict(view.get("answers") or {})}


# Input: ws (Workspace), board (Board), actor (str)
# Output: dict[str, Any]
# Processing: What the whiteboard needs to draw bases and offer setups: every base and setup, the linked files, the actor's choice and the blocks its base hides.
# Changed by: Claude Code
# Date: 2026-12-15
def state(ws: Any, board: Any, actor: str) -> dict[str, Any]:
    from backend.whiteboard.overlays import shared_overlays

    view = base_view(board, actor)
    known = set(board.overlays) | set(shared_overlays(ws, board))
    view["focus"] = [f for f in view["focus"] if f in known]  # a focused overlay that was removed no longer counts
    return {"bases": all_bases(board), "setups": all_setups(board), "links": list(board.links),
            "builtin_bases": sorted(default_bases()), "builtin_setups": sorted(default_setups()),
            "view": view, "hidden": hidden_blocks(ws, board, view["spec"].get("hide")),
            "about_checks": CHECK_ABOUT, "plo": {oid: overlay_plo(oid, spec) for oid, spec in board.overlays.items()}}


CHECK_ABOUT = {
    "cyber_security": "A group: vulnerabilities, leaked secrets and endpoints with no login check.",
    "code_vulnerabilities": "Scans the code for patterns attackers use, such as SQL built from text or eval on input.",
    "leaked_secrets": "Finds keys, tokens and passwords written into the code.",
    "unauthenticated_endpoints": "Finds API endpoints whose handler never checks who is calling.",
    "api_endpoints": "Lists each service's API endpoints on its block.",
    "test_health": "Colours code by whether tests cover it: tested, untested or failing.",
    "agent_access": "Shows which AI agents can read or change each block.",
    "library_code": "Marks code that came from Plovane's verified library.",
    "log_errors": "Counts the errors in your logs against the file that raised them.",
    "api_requests": "Draws one arrow per API request, from the code that calls it to the code that answers it.",
}
"""What each built-in check does, in a sentence, for the layer components panel."""


# Input: oid (str), spec (dict[str, Any])
# Output: str
# Processing: One overlay as the .plo lines that define it (a built-in check as check NAME).
# Changed by: Claude Code
# Date: 2026-12-15
def overlay_plo(oid: str, spec: dict[str, Any]) -> str:
    from backend.whiteboard import plo

    if spec.get("source") in ("premade", "group"):
        return f"check {oid}"
    return "\n".join(plo.overlay_text(oid, {k: v for k, v in spec.items() if k != "from"}))


# Input: ws (Workspace), board (Board), hide (dict | None)
# Output: list[str]
# Processing: The blocks a base's hide condition holds for (none when it has no condition or the condition can't be read).
# Changed by: Claude Code
# Date: 2026-12-15
def hidden_blocks(ws: Any, board: Any, hide: dict[str, Any] | None) -> list[str]:
    from backend.whiteboard.overlay_rules import RuleError, Signals, block_facts, holds

    if not hide:
        return []
    try:
        signals = Signals(ws, board, [{"on": "block", "if": hide, "show": {}}])
        return sorted(bid for bid, block in board.blocks.items()
                      if block.kind != "agent" and holds(hide, block_facts(block, signals)))
    except (RuleError, KeyError, TypeError, ValueError):
        return []


# Input: spec (dict[str, Any])
# Output: str | None
# Processing: What is wrong with a base definition, or None.
# Changed by: Claude Code
# Date: 2026-12-15
def base_problem(spec: dict[str, Any]) -> str | None:
    if not isinstance(spec.get("label"), str) or not spec["label"].strip():
        return "a base needs a label"
    if spec.get("top", "flow") not in TOPS:
        return f"a base's top is one of {', '.join(TOPS)}"
    if spec.get("bottom", "parts") not in BOTTOMS:
        return f"a base's bottom is one of {', '.join(BOTTOMS)}"
    if "hide" in spec and not isinstance(spec["hide"], dict):
        return "a base's hide is a condition"
    return None


# Input: spec (dict[str, Any]), bases (dict), overlays (dict)
# Output: str | None
# Processing: What is wrong with a setup definition, or None (its overlays may be built-in checks not on the board yet).
# Changed by: Claude Code
# Date: 2026-12-15
def setup_problem(spec: dict[str, Any], bases: dict[str, Any], overlays: dict[str, Any]) -> str | None:
    from backend.whiteboard.overlays import default_overlays

    if not isinstance(spec.get("label"), str) or not spec["label"].strip():
        return "a setup needs a label"
    if spec.get("base", "code") not in bases:
        return f"no base {spec.get('base')!r}; bases: {', '.join(sorted(bases))}"
    known = set(overlays) | set(default_overlays())
    for key in ("overlays", "focus"):
        names = spec.get(key, [])
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            return f"a setup's {key} is a list of overlay ids"
        unknown = [n for n in names if n not in known]
        if unknown:
            return f"a setup's {key} names overlays that don't exist: {unknown}"
    if not set(spec.get("focus", [])) <= set(spec.get("overlays", [])):
        return "a setup can only focus overlays it shows"
    if not isinstance(spec.get("level", 1), int):
        return "a setup's level is a zoom level number"
    return None


# -- Questions --------------------------------------------------------------------
# Atlas assembles a setup by asking. Each question has options; the person can
# also type their own answer, which is matched to the closest option.

ROLE_QUESTION = {
    "id": "role", "question": "What is your role?",
    "options": [
        {"id": "developer", "label": "Developer", "description": "I write and change the code.",
         "words": "dev developer engineer programmer coder backend frontend fullstack build write"},
        {"id": "security", "label": "Security", "description": "I check the code for risks.",
         "words": "security cyber secure pentest audit risk vulnerability appsec infosec"},
        {"id": "reviewer", "label": "Reviewer", "description": "I review changes before they go in.",
         "words": "review reviewer qa quality test tester lead approve"},
        {"id": "newcomer", "label": "New to this code", "description": "I want to understand how it works.",
         "words": "new learn learning understand student onboard onboarding beginner junior intern"},
        {"id": "product", "label": "Product or manager", "description": "I want the big picture.",
         "words": "product manager pm founder ceo owner business designer stakeholder big picture"},
    ],
}

FOLLOW_UPS: dict[str, dict[str, Any]] = {
    "developer": {
        "id": "focus", "question": "What are you working on?",
        "options": [
            {"id": "api", "label": "The API and backend", "description": "Endpoints and the requests between parts.",
             "words": "api backend server endpoint route request service", "overlays": ["api_endpoints", "api_requests"]},
            {"id": "quality", "label": "Making it reliable", "description": "Tests and errors in the logs.",
             "words": "test tests reliable bug bugs fix errors logs quality",
             "overlays": ["test_health", "log_errors"]},
            {"id": "agents", "label": "Working with AI agents", "description": "What each agent can reach.",
             "words": "agent agents ai claude assistant", "overlays": ["agent_access", "library_code"]},
            {"id": "all", "label": "A bit of everything", "description": "The developer setup as it is.",
             "words": "all everything whole general", "overlays": []},
        ],
    },
    "security": {
        "id": "focus", "question": "What do you want to check first?",
        "options": [
            {"id": "logins", "label": "Logins and access", "description": "Endpoints anyone can call without logging in.",
             "words": "login logins auth authentication access endpoint permission",
             "overlays": ["unauthenticated_endpoints", "api_endpoints"], "focus": ["unauthenticated_endpoints"]},
            {"id": "secrets", "label": "Secrets in the code", "description": "Keys and passwords written into files.",
             "words": "secret secrets key keys password token credential leak", "overlays": ["leaked_secrets"],
             "focus": ["leaked_secrets"]},
            {"id": "risky", "label": "Risky code", "description": "Code patterns attackers use.",
             "words": "risky vulnerable vulnerability injection xss sql exploit", "overlays": ["code_vulnerabilities"],
             "focus": ["code_vulnerabilities"]},
            {"id": "all", "label": "Everything", "description": "All the security checks at once.",
             "words": "all everything", "overlays": []},
        ],
    },
    "reviewer": {
        "id": "focus", "question": "What are you reviewing?",
        "options": [
            {"id": "tests", "label": "Tests", "description": "Which code is tested, untested or failing.",
             "words": "test tests coverage failing", "overlays": ["test_health"]},
            {"id": "reuse", "label": "Reused code", "description": "Code taken from the verified library.",
             "words": "reuse reused library copied verified", "overlays": ["library_code"]},
            {"id": "agents", "label": "Agents' changes", "description": "What each agent can reach.",
             "words": "agent agents ai changes", "overlays": ["agent_access"]},
            {"id": "all", "label": "All of it", "description": "The reviewer setup as it is.",
             "words": "all everything", "overlays": []},
        ],
    },
    "newcomer": {
        "id": "start", "question": "Where would you like to start?",
        "options": [
            {"id": "picture", "label": "The big picture", "description": "Only the diagram of the main parts.",
             "words": "big picture overview diagram main parts", "base": "overview"},
            {"id": "code", "label": "How the code works", "description": "The diagram, then what each file does.",
             "words": "code how works files explain", "base": "code"},
            {"id": "files", "label": "The files", "description": "Folders and files, like a file explorer.",
             "words": "files folders directory explorer tree", "base": "files"},
        ],
    },
    "product": {
        "id": "focus", "question": "What do you want to see?",
        "options": [
            {"id": "outside", "label": "What it talks to", "description": "The parts and the outside services they use.",
             "words": "outside services external talks connects integrations", "overlays": ["api_endpoints"]},
            {"id": "progress", "label": "How the work is going", "description": "Agents and their progress.",
             "words": "progress work status agents going done", "overlays": ["agent_access"]},
            {"id": "health", "label": "Whether it is healthy", "description": "Tests and errors.",
             "words": "health healthy errors broken tests working", "overlays": ["test_health", "log_errors"]},
        ],
    },
}

DETAIL_QUESTION = {
    "id": "detail", "question": "How much detail do you want to start with?",
    "options": [
        {"id": "main", "label": "Just the main parts", "description": "Start zoomed out.", "level": 1,
         "words": "main parts overview little less simple high level zoomed out"},
        {"id": "files", "label": "Parts and files", "description": "Start at the files.", "level": 3,
         "words": "files medium some parts and files middle"},
        {"id": "code", "label": "Down to the code", "description": "Start at the steps inside each file.", "level": 4,
         "words": "code lines steps detail detailed everything deep all"},
    ],
}


# Input: role (str | None)
# Output: list[dict[str, Any]]
# Processing: The questions to ask, in order, once the role is known (the follow-up depends on it).
# Changed by: Claude Code
# Date: 2026-12-15
def questions(role: str | None) -> list[dict[str, Any]]:
    return [ROLE_QUESTION, *([FOLLOW_UPS[role]] if role in FOLLOW_UPS else []), DETAIL_QUESTION]


# Input: text (str)
# Output: set[str]
# Processing: The words in a typed answer, each also without a plural s (passwords also counts as password).
# Changed by: Claude Code
# Date: 2026-12-15
def words_in(text: str) -> set[str]:
    found = set(re.findall(r"[a-z]+", text.lower()))
    return found | {w[:-1] for w in found if len(w) > 3 and w.endswith("s")}


# Input: question (dict[str, Any]), answer (str)
# Output: tuple[dict[str, Any] | None, str]
# Processing: The option an answer picks: its id or label, else the option sharing the most words with a typed answer; None and why when nothing fits.
# Changed by: Claude Code
# Date: 2026-12-15
def pick(question: dict[str, Any], answer: str) -> tuple[dict[str, Any] | None, str]:
    text = str(answer or "").strip().lower()
    for option in question["options"]:
        if text in (option["id"], option["label"].lower()):
            return option, "picked"
    said = words_in(text)
    scores = [(len(said & set(option["words"].split()) | said & set(option["label"].lower().split())), option)
              for option in question["options"]]
    best = max(scores, key=lambda pair: pair[0])
    if best[0] == 0:
        return None, f"I couldn't match {answer!r} to an option"
    return best[1], f"matched {answer!r} to {best[1]['label']}"


# Input: question (dict[str, Any]), notes (list[str])
# Output: dict[str, Any]
# Processing: A question as the reply that asks it, with any notes on earlier answers.
# Changed by: Claude Code
# Date: 2026-12-15
def asking(question: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    return {"done": False, "notes": notes, "question": {
        "id": question["id"], "question": question["question"], "other": True,
        "options": [{k: o[k] for k in ("id", "label", "description")} for o in question["options"]]}}


# Input: answers (dict[str, str])
# Output: dict[str, Any]
# Processing: The next question to ask (with how typed answers were matched), or the assembled setup when every question has an answer; the follow-up comes from the matched role.
# Changed by: Claude Code
# Date: 2026-12-15
def next_step(answers: dict[str, str]) -> dict[str, Any]:
    chosen: dict[str, dict[str, Any]] = {}
    notes: list[str] = []
    pending = [ROLE_QUESTION]
    while pending:
        question = pending.pop(0)
        if question["id"] not in answers:
            return asking(question, notes)
        option, how = pick(question, answers[question["id"]])
        if option is None:
            return asking(question, notes + [how + "; please pick one or say it another way"])
        if how != "picked":
            notes.append(how)
        chosen[question["id"]] = option
        if question is ROLE_QUESTION:
            pending = questions(option["id"])[1:]
    return {"done": True, "notes": notes, "setup": assemble(chosen)}


# Input: chosen (dict[str, dict[str, Any]])
# Output: dict[str, Any]
# Processing: A setup from the picked options: the role's setup, plus the follow-up's overlays, focus or base, at the chosen detail.
# Changed by: Claude Code
# Date: 2026-12-15
def assemble(chosen: dict[str, dict[str, Any]]) -> dict[str, Any]:
    role = chosen["role"]["id"]
    base = default_setups()[role]
    follow = next((o for key, o in chosen.items() if key not in ("role", "detail")), {})
    overlays = list(follow.get("overlays") or []) or list(base["overlays"])
    focus = list(follow.get("focus") or ([] if follow.get("overlays") else base["focus"]))
    if follow and follow.get("id") == "all":
        overlays, focus = list(base["overlays"]), list(base["focus"])
    label = base["label"] if not follow or follow.get("id") == "all" else f"{base['label']}: {follow['label']}"
    return {"label": label, "base": follow.get("base") or base["base"], "overlays": overlays, "focus": focus,
            "level": chosen["detail"]["level"], "role": role,
            "description": f"Assembled from your answers: {', '.join(o['label'] for o in chosen.values())}."}
