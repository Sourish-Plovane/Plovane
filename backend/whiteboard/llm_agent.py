"""Drive the whiteboard with an LLM over its API: Claude, DeepSeek or OpenAI.

This is the API path for an AI to use Plovane, next to the MCP path
(``plovane mcp``). Both end up making the same calls to the same server, so
the agent is held to its grants and every step shows up live on the board.

    from backend.whiteboard.llm_agent import HttpClient, run
    run("Add a payments service with a /charge endpoint", provider="deepseek",
        client=HttpClient("http://127.0.0.1:8700", agent_token))

The model gets three tools:

    run_command(command, confirm=False)   one whiteboard slash command
    get_board()                           the blocks and arrows, compactly
    list_commands(filter="")              slash commands it may use

Providers, all plain HTTPS through urllib so no vendor SDK is needed:

    anthropic   Messages API tool use              ANTHROPIC_API_KEY
    deepseek    chat completions, function calls   DEEPSEEK_API_KEY
    openai      chat completions, function calls   OPENAI_API_KEY
    plovane     your own trained model (draws only) ~/.config/plovane/model.json

A key comes from the secret store (backend/whiteboard/secret_store.py): the environment,
then the macOS keychain or a private file, filled by the secure key box or ``plovane connect``. ``PLOVANE_<PROVIDER>_BASE_URL`` points a provider
at any compatible endpoint (a proxy, Azure, a local model server), and
``PLOVANE_<PROVIDER>_MODEL`` picks the model.
"""

from __future__ import annotations

import json
import os
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

PROVIDERS = ("anthropic", "deepseek", "openai")
OWN = "plovane"
"""The project's own fine-tuned whiteboard model. It is not in PROVIDERS: it draws diagrams in one answer
and is never picked for the agent loop (it was not trained to call tools)."""
ALIASES = {"claude": "anthropic", "anthropic": "anthropic", "deepseek": "deepseek", "openai": "openai",
           "gpt": "openai", "chatgpt": "openai", "plovane": OWN, "own": OWN, "mine": OWN}
KEY_NAMES = {"anthropic": "ANTHROPIC_API_KEY", "deepseek": "DEEPSEEK_API_KEY", "openai": "OPENAI_API_KEY",
             OWN: "PLOVANE_MODEL_KEY"}
DEFAULT_MODELS = {"anthropic": "claude-sonnet-5-5", "deepseek": "deepseek-chat", "openai": "gpt-5", OWN: "plovane-whiteboard"}
BASE_URLS = {"anthropic": "https://api.anthropic.com", "deepseek": "https://api.deepseek.com",
             "openai": "https://api.openai.com/v1", OWN: ""}
MODEL_PATH = Path(os.path.expanduser("~")) / ".config" / "plovane" / "model.json"
"""Where the running own model is: {"url", "key", "model", "instance"}, written by ``vast_run.py serve``."""
DEFAULT_KEYS_PATH = Path(os.path.expanduser("~")) / ".plovane" / "keys.json"
KEYS_PATH = DEFAULT_KEYS_PATH
"""The old keys file of earlier versions. Left at the default, keys_path() works it out from PLOVANE_HOME and
the current home folder at each call; set to another path (tests), that path is used."""
RESULT_LIMIT = 6000
"""Characters of a tool result the model sees; the board can be large."""
FILE_KINDS = frozenset({"file", "function", "class", "code"})
MANY_FILES = 60
"""Above this many file-level blocks, get_board lists them as counts per folder instead of one by one."""
KEEP_RESULTS = 4
"""Tool results older than this many turns are trimmed from the conversation, so every step does not resend them."""

SYSTEM = """You are an AI agent working on a software project through the Plovane whiteboard.
The whiteboard is a live map of the project: blocks (services, databases, folders, files,
functions) on zoom layers, joined by arrows. A person is watching it update as you work.

You write code; you never draw. Plovane's whiteboard AI redraws the board from the code you
write, so the person watching sees your work appear. Commands that only change the drawing
(/sketch, /block add, /connect, /place, /layout, /style, /overlay define and the like) are
refused for agents.

Work only through the tools. run_command takes one Plovane slash command exactly as a person
would type it, for example:
  /context
  /file create src/payments/charge.py
  /file save src/payments/charge.py --content "..."
  /endpoint add payments POST /charge
Use list_commands to see every command with an example before guessing syntax, and get_board
to see what already exists. A destructive command answers status needs_confirmation with a
preview: read it, and only repeat it with confirm=true when the change is what was asked.
If a command fails, read the error and fix the command; do not repeat it unchanged.
/context gives the code as background context. To read code, do not open whole files: /outline PATH
lists a file's or folder's functions with line ranges, and /symbol PATH NAME returns one function
(Class.method works). Reuse comes first: put the project together from
existing code and write only the glue. Split the task into pieces and plan them all with
/compose "piece one; piece two" --language LANG: for each piece it searches Plovane's library,
GitHub's code, PyPI/npm packages and Hugging Face, and says how to get it (install a package,
/insert BLOCK_ID --into PATH a library function with its licence credit, use a model, or write it).
For one more piece, /rank "what it does" searches the library and, at the same time, GitHub's code (any
language), package registries and Hugging Face; a live result (id live:...) joins the library when you /insert it.
CI workflows, Dockerfiles and compose files are in the library too: /rank "CI for a Python app" --language yaml
(or dockerfile, toml), then /insert the template and fill in any placeholder it reports, like $default-branch.
Write by hand only what nothing covered. /file create is refused until you have searched (LIBRARY_FIRST).
Every /rank reply ends with advice: use, check or write, weighed from how likely the best result is right
against what writing it yourself costs. Decide on your own, quietly: never ask the person which function to
use. Follow the advice; take a ranked result only when you have no better idea. If you already know a short
way to write it, add --own-lines N (how long yours would be) and the advice weighs the library against it.
To show your progress on the board, set a widget: /widget set ID --value N --text "what you are doing"
(/widget list shows them; Atlas, the whiteboard AI, may have put one up for you).
If you wrote a function that looks reusable (6+ lines, stands alone), /save it: it goes to the person's own
library, private. Then ask the person, in your summary, whether to publish it (/publish ID --license MIT);
never publish without their yes.
When the task is done, reply with a short plain-English summary of what you changed."""

TOOLS = [
    {"name": "run_command",
     "description": "Run one Plovane slash command, e.g. '/file create src/payments.py'. "
                    "Returns the server's JSON reply.",
     "schema": {"type": "object", "properties": {
         "command": {"type": "string", "description": "The slash command, starting with /"},
         "confirm": {"type": "boolean", "description": "Apply a command that answered needs_confirmation"}},
         "required": ["command"]}},
    {"name": "get_board",
     "description": "The current blocks (id, kind, name, layer, path, parent) and arrows on the whiteboard.",
     "schema": {"type": "object", "properties": {}}},
    {"name": "list_commands",
     "description": "Slash commands this agent may run, with a one-line summary and an example.",
     "schema": {"type": "object", "properties": {
         "filter": {"type": "string", "description": "Only commands containing this text, e.g. 'block'"}}}},
]


class AgentError(RuntimeError):
    """The provider could not be reached, refused, or is not configured."""


# Input: provider (str)
# Output: str
# Processing: The canonical provider name for an alias like "claude" ("plovane" is the project's own model), or AgentError.
# Changed by: Claude Code
# Date: 2026-11-27
def canonical(provider: str) -> str:
    name = ALIASES.get((provider or "").strip().lower())
    if name is None:
        raise AgentError(f"provider must be one of claude, deepseek, openai, plovane (got {provider!r})")
    return name


# Input: none
# Output: dict[str, str]
# Processing: Where the own model is being served (url, key, model), or {} when it is not running.
# Changed by: Claude Code
# Date: 2026-11-27
def own_model() -> dict[str, str]:
    try:
        raw = json.loads(MODEL_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    return {k: str(v) for k, v in raw.items() if v} if isinstance(raw, dict) and raw.get("url") else {}


# Input: none
# Output: Path
# Processing: The old keys.json: KEYS_PATH when it was set to another path, else $PLOVANE_HOME/keys.json, else ~/.plovane/keys.json (home looked up now, not at import).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def keys_path() -> Path:
    if Path(KEYS_PATH) != DEFAULT_KEYS_PATH:
        return Path(KEYS_PATH)
    home = os.environ.get("PLOVANE_HOME")
    return Path(home) / "keys.json" if home else Path.home() / ".plovane" / "keys.json"


# Input: none
# Output: dict[str, str]
# Processing: Keys saved in the secret store (keychain, private file, or the old keys.json), by provider.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def saved_keys() -> dict[str, str]:
    from backend.whiteboard import secret_store

    return secret_store.all_stored()


# Input: none
# Output: None
# Processing: Look the saved keys up once at server start so the first turn is quick. Keys are never put in os.environ: api_key() hands each one to the provider client at call time.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def load_saved_keys() -> None:
    saved_keys()


# Input: provider (str), key (str)
# Output: str
# Processing: Save a provider's key in the secret store (the keychain on macOS, else a private file), use it in this process, and return the provider.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def save_key(provider: str, key: str) -> str:
    from backend.whiteboard import secret_store

    provider = canonical(provider)
    if provider == OWN:
        raise AgentError("your own model's key comes from where it is served, not from here")
    try:
        return secret_store.save(provider, key)["provider"]
    except secret_store.SecretError as exc:
        raise AgentError(str(exc)) from None


# Input: provider (str)
# Output: str | None
# Processing: The API key for a provider, read only through the secret store (environment, keychain, private file); for the own model, from where it is served.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def api_key(provider: str) -> str | None:
    from backend.whiteboard import secret_store

    provider = canonical(provider)
    if provider == OWN:
        return os.environ.get(KEY_NAMES[OWN]) or own_model().get("key")
    return secret_store.get(provider)


# Input: none
# Output: list[dict[str, Any]]
# Processing: Every provider with whether it has a key and the model it would use (never the key).
# Changed by: Claude Code
# Date: 2026-11-27
def providers() -> list[dict[str, Any]]:
    return [{"provider": p, "label": {"anthropic": "Claude", "deepseek": "DeepSeek", "openai": "OpenAI"}[p],
             "configured": bool(api_key(p)), "model": model_for(p), "base_url": base_url(p)}
            for p in PROVIDERS]


# Input: none
# Output: dict[str, Any]
# Processing: Whether the project's own model is running, where, and under what name (never its key).
# Changed by: Claude Code
# Date: 2026-11-27
def own_status() -> dict[str, Any]:
    served = own_model()
    return {"provider": OWN, "label": "Plovane model (yours)", "running": bool(base_url(OWN) and api_key(OWN)),
            "model": model_for(OWN), "base_url": base_url(OWN), "instance": served.get("instance"), "draws_only": True}


# Input: provider (str), model (str | None)
# Output: str
# Processing: The model to call: explicit, then PLOVANE_<P>_MODEL, then the served own model's name, then the default.
# Changed by: Claude Code
# Date: 2026-11-27
def model_for(provider: str, model: str | None = None) -> str:
    provider = canonical(provider)
    own = own_model().get("model") if provider == OWN else None
    return model or os.environ.get(f"PLOVANE_{provider.upper()}_MODEL") or own or DEFAULT_MODELS[provider]


# Input: provider (str)
# Output: str
# Processing: The API base URL: PLOVANE_<P>_BASE_URL, the served own model's address, or the provider's own.
# Changed by: Claude Code
# Date: 2026-11-27
def base_url(provider: str) -> str:
    provider = canonical(provider)
    own = own_model().get("url") if provider == OWN else None
    return (os.environ.get(f"PLOVANE_{provider.upper()}_BASE_URL") or own or BASE_URLS[provider]).rstrip("/")


# Input: url (str), headers (dict[str, str]), body (dict[str, Any] | None), method (str), timeout (float)
# Output: dict[str, Any]
# Processing: Send JSON and parse the JSON reply; HTTP errors keep their body for the message.
# Changed by: Claude Code
# Date: 2026-11-09
def http_json(url: str, headers: dict[str, str] | None = None, body: dict[str, Any] | None = None,
              method: str | None = None, timeout: float = 300) -> dict[str, Any]:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"),
                                     headers={"content-type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        text = exc.read().decode(errors="replace")
        try:
            return {"_http_status": exc.code, **json.loads(text)}
        except json.JSONDecodeError:
            return {"_http_status": exc.code, "_text": text[:800]}


class HttpClient:
    """Calls a running whiteboard server as one agent (or the person)."""

    # Input: base_url (str), token (str | None)
    # Output: None
    # Processing: Remember where the server is and the bearer token to send.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def __init__(self, base_url: str, token: str | None) -> None:
        self.base = base_url.rstrip("/") + "/api/v1/whiteboard"
        self.headers = {"authorization": f"Bearer {token}"} if token else {}

    # Input: command (str), confirm (bool)
    # Output: dict[str, Any]
    # Processing: POST one slash command and return the envelope.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def run_command(self, command: str, confirm: bool = False) -> dict[str, Any]:
        reply = http_json(f"{self.base}/command", self.headers, {"command": command, "confirm": confirm},
                          timeout=600)
        reply.pop("_http_status", None)
        return reply

    # Input: none
    # Output: dict[str, Any]
    # Processing: GET the board envelope.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def board(self) -> dict[str, Any]:
        return http_json(f"{self.base}/board", self.headers)

    # Input: none
    # Output: dict[str, Any]
    # Processing: GET the command list envelope.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def commands(self) -> dict[str, Any]:
        return http_json(f"{self.base}/commands", self.headers)


class LocalClient:
    """Calls a Workspace in this process, for runs the server starts itself."""

    # Input: workspace (Any), lock (Any), actor (str), board_reply (Callable), commands_reply (Callable)
    # Output: None
    # Processing: Bind the workspace, the server's lock, the agent name and the read-only replies.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def __init__(self, workspace: Any, lock: Any, actor: str,
                 board_reply: Callable[[], dict[str, Any]], commands_reply: Callable[[], dict[str, Any]]) -> None:
        self.workspace, self.lock, self.actor = workspace, lock, actor
        self._board, self._commands = board_reply, commands_reply

    # Input: command (str), confirm (bool)
    # Output: dict[str, Any]
    # Processing: Run one slash command as this agent, holding the server's lock.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def run_command(self, command: str, confirm: bool = False) -> dict[str, Any]:
        with self.lock:
            self.workspace.current_command = command
            try:
                return self.workspace.command(command, actor=self.actor, confirm=confirm)
            finally:
                self.workspace.current_command = None

    # Input: none
    # Output: dict[str, Any]
    # Processing: The board envelope.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def board(self) -> dict[str, Any]:
        return self._board()

    # Input: none
    # Output: dict[str, Any]
    # Processing: The command list envelope.
    # Changed by: Claude Code
    # Date: 2026-11-09
    def commands(self) -> dict[str, Any]:
        return self._commands()


# Input: reply (dict[str, Any])
# Output: dict[str, Any]
# Processing: An outline of a board envelope for a model: every part (services, folders, outside systems...) with its short label, summary and pins; files one by one when few, else counted per folder; arrows between parts, with import arrows only counted.
# Changed by: Claude Code
# Date: 2026-11-26
def compact_board(reply: dict[str, Any]) -> dict[str, Any]:
    if not reply.get("ok"):
        return reply
    board = (reply.get("data") or {}).get("board") or {}
    blocks = board.get("blocks") or {}

    # Input: b (dict[str, Any])
    # Output: dict[str, Any]
    # Processing: The few fields of one block a model needs.
    # Changed by: Claude Code
    # Date: 2026-11-26
    def brief(b: dict[str, Any]) -> dict[str, Any]:
        meta = b.get("meta") or {}
        row = {k: b.get(k) for k in ("id", "kind", "name", "path", "parent", "status") if b.get(k) not in (None, "", "built")}
        if meta.get("short_name"):
            row["short"] = meta["short_name"]
        if meta.get("summary"):
            row["summary"] = str(meta["summary"])[:90]
        if meta.get("pinned"):
            row["pinned"] = meta["pinned"]
        return row

    files = [b for b in blocks.values() if b.get("kind") in FILE_KINDS]
    out: dict[str, Any] = {"ok": True, "parts": [brief(b) for b in blocks.values() if b.get("kind") not in FILE_KINDS]}
    if len(files) <= MANY_FILES:
        out["files"] = [brief(b) for b in files]
    else:
        counts: dict[str, int] = {}
        for b in files:
            counts[b.get("parent") or "(top)"] = counts.get(b.get("parent") or "(top)", 0) + 1
        out["files_per_folder"] = counts
        out["files_note"] = f"{len(files)} file blocks, counted per folder; see one with /block info <id> or /files <folder>"
    imports = 0
    arrows = []
    for a in (board.get("arrows") or {}).values():
        if a.get("type") == "import":
            imports += 1
            continue
        row = {k: a.get(k) for k in ("source", "target", "type") if a.get(k) is not None}
        if (a.get("style") or {}).get("label"):
            row["label"] = a["style"]["label"]
        arrows.append(row)
    out["arrows"] = arrows
    out["import_arrows"] = imports
    out["layers"] = {k: v.get("name") for k, v in (board.get("layers") or {}).items()}
    return out


# Input: messages (list[dict[str, Any]]), provider (str), keep (int)
# Output: None
# Processing: Replace tool results older than the last few turns with a short marker, so each step does not resend them all.
# Changed by: Claude Code
# Date: 2026-11-26
def trim_history(messages: list[dict[str, Any]], provider: str, keep: int = KEEP_RESULTS) -> None:
    marker = "(earlier tool result trimmed; call the tool again if you need it)"
    if provider == "anthropic":
        turns = [m for m in messages if m["role"] == "user" and isinstance(m.get("content"), list)]
        for message in turns[:-keep] if keep else turns:
            for block in message["content"]:
                if block.get("type") == "tool_result" and block.get("content") != marker:
                    block["content"] = marker
    else:
        turns = [i for i, m in enumerate(messages) if m["role"] == "assistant" and m.get("tool_calls")]
        cutoff = turns[-keep] if keep and len(turns) >= keep else (len(messages) if not keep else 0)
        for message in messages[:cutoff]:
            if message["role"] == "tool":
                message["content"] = marker


# Input: client (Any), name (str), args (dict[str, Any])
# Output: str
# Processing: Run one tool call against the whiteboard and return its JSON text, trimmed; several slash commands in one run_command run in turn.
# Changed by: Claude Code
# Date: 2026-11-09
def call_tool(client: Any, name: str, args: dict[str, Any]) -> str:
    if name == "run_command":
        command = args.get("command")
        if not isinstance(command, str) or not command.strip().startswith("/"):
            result: dict[str, Any] = {"ok": False, "error": {"code": "INVALID_ARGS",
                                                             "message": "command must be a slash command"}}
        else:
            # Models often send several commands at once ("/a ...; /b ..." or one per line): run each in turn.
            parts = [p.strip() for p in re.split(r"(?:\n|;\s*)(?=/[a-z])", command.strip()) if p.strip()]
            if len(parts) == 1:
                result = client.run_command(parts[0], bool(args.get("confirm")))
            else:
                replies = [client.run_command(p, bool(args.get("confirm"))) for p in parts]
                failed = [{"command": p, "error": (r.get("error") or {}).get("message")} for p, r in zip(parts, replies) if not r.get("ok")]
                result = {"ok": not failed, "ran": len(parts), "failed": failed,
                          "results": [r.get("data") for r in replies]}
                if failed:
                    result["error"] = {"code": "SOME_FAILED", "message": "; ".join(f"{f['command'][:60]}: {f['error']}" for f in failed)[:500]}
    elif name == "get_board":
        result = compact_board(client.board())
    elif name == "list_commands":
        reply = client.commands()
        listing = ((reply.get("data") or {}).get("commands") or []) if reply.get("ok") else []
        needle = str(args.get("filter") or "").lower()
        result = {"ok": True, "commands": [
            {"command": c["command"], "summary": c.get("summary"), "example": c.get("example")}
            for c in listing if not c.get("people_only") and needle in (c["command"] + " " + str(c.get("summary"))).lower()]}
    else:
        result = {"ok": False, "error": {"code": "UNKNOWN_TOOL", "message": f"no tool {name!r}"}}
    text = json.dumps(result, default=str)
    return text if len(text) <= RESULT_LIMIT else text[:RESULT_LIMIT] + '..." (truncated)'


# Input: model (str), messages (list), key (str)
# Output: dict[str, Any]
# Processing: One Anthropic Messages call with the whiteboard tools.
# Changed by: Claude Code
# Date: 2026-11-09
def _anthropic_turn(model: str, messages: list[dict[str, Any]], key: str, system: str = SYSTEM) -> dict[str, Any]:
    reply = http_json(f"{base_url('anthropic')}/v1/messages",
                      {"x-api-key": key, "anthropic-version": "2023-06-01"},
                      {"model": model, "max_tokens": 4096, "system": system, "messages": messages,
                       "tools": [{"name": t["name"], "description": t["description"], "input_schema": t["schema"]}
                                 for t in TOOLS]})
    if "_http_status" in reply or reply.get("type") == "error":
        raise AgentError(f"Claude returned an error: {json.dumps(reply.get('error') or reply)[:500]}")
    return reply


# Input: provider (str), model (str), messages (list), key (str)
# Output: dict[str, Any]
# Processing: One chat-completions call (DeepSeek or OpenAI) with the whiteboard tools as functions.
# Changed by: Claude Code
# Date: 2026-11-09
def _chat_turn(provider: str, model: str, messages: list[dict[str, Any]], key: str) -> dict[str, Any]:
    limit = "max_completion_tokens" if provider == "openai" else "max_tokens"
    reply = http_json(f"{base_url(provider)}/chat/completions", {"authorization": f"Bearer {key}"},
                      {"model": model, limit: 4096, "messages": messages,
                       "tools": [{"type": "function", "function": {
                           "name": t["name"], "description": t["description"], "parameters": t["schema"]}}
                           for t in TOOLS]})
    if "_http_status" in reply or "choices" not in reply:
        raise AgentError(f"{provider} returned an error: {json.dumps(reply.get('error') or reply)[:500]}")
    return reply


# Input: task (str), provider (str), client (Any), model (str | None), max_steps (int), on_step (Callable | None), stop (threading.Event | None), instructions (str), system (str | None)
# Output: dict[str, Any]
# Processing: Let the model call whiteboard tools until it answers in text, reporting each step; system replaces the default prompt; the own model is refused (it only draws).
# Changed by: Claude Code
# Date: 2026-11-27
def run(task: str, *, provider: str, client: Any, model: str | None = None, max_steps: int = 30,
        on_step: Callable[[dict[str, Any]], None] | None = None,
        stop: threading.Event | None = None, instructions: str = "",
        system: str | None = None) -> dict[str, Any]:
    provider = canonical(provider)
    if provider == OWN:
        raise AgentError("your Plovane model draws diagrams; it was not trained to run board commands yet, "
                         "so pick Claude, DeepSeek or OpenAI for this")
    system = (system or SYSTEM) + instructions
    key = api_key(provider)
    if not key:
        raise AgentError(f"no API key for {provider}: set {KEY_NAMES[provider]} or run "
                         f"'plovane connect {'claude' if provider == 'anthropic' else provider}'")
    model = model_for(provider, model)
    report = on_step or (lambda _event: None)
    usage = {"input_tokens": 0, "output_tokens": 0}
    commands: list[dict[str, Any]] = []
    if provider == "anthropic":
        messages: list[dict[str, Any]] = [{"role": "user", "content": task}]
    else:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": task}]

    for step in range(1, max_steps + 1):
        if stop is not None and stop.is_set():
            return {"status": "stopped", "steps": step - 1, "commands": commands, "usage": usage,
                    "provider": provider, "model": model, "summary": "Stopped by the person."}
        if provider == "anthropic":
            reply = _anthropic_turn(model, messages, key, system)
            u = reply.get("usage") or {}
            usage["input_tokens"] += int(u.get("input_tokens") or 0)
            usage["output_tokens"] += int(u.get("output_tokens") or 0)
            content = reply.get("content") or []
            text = "".join(b.get("text", "") for b in content if b.get("type") == "text").strip()
            calls = [(b["id"], b["name"], b.get("input") or {}) for b in content if b.get("type") == "tool_use"]
            messages.append({"role": "assistant", "content": content})
        else:
            reply = _chat_turn(provider, model, messages, key)
            u = reply.get("usage") or {}
            usage["input_tokens"] += int(u.get("prompt_tokens") or 0)
            usage["output_tokens"] += int(u.get("completion_tokens") or 0)
            message = reply["choices"][0]["message"]
            text = (message.get("content") or "").strip()
            calls = []
            for call in message.get("tool_calls") or []:
                try:
                    arguments = json.loads(call["function"].get("arguments") or "{}")
                except json.JSONDecodeError:
                    arguments = {}
                calls.append((call["id"], call["function"]["name"], arguments))
            kept = {"role": "assistant", "content": message.get("content") or ""}
            if message.get("tool_calls"):
                kept["tool_calls"] = message["tool_calls"]
            messages.append(kept)

        if text:
            report({"type": "thought", "step": step, "text": text})
        if not calls:
            return {"status": "done", "steps": step, "commands": commands, "usage": usage,
                    "provider": provider, "model": model, "summary": text}

        results = []
        for call_id, name, arguments in calls:
            output = call_tool(client, name, arguments)
            if name == "run_command":
                parsed = json.loads(output) if not output.endswith("(truncated)") else {"ok": True}
                entry = {"command": arguments.get("command"), "ok": bool(parsed.get("ok")),
                         "error": (parsed.get("error") or {}).get("message") if isinstance(parsed.get("error"), dict) else None}
                commands.append(entry)
                report({"type": "command", "step": step, **entry})
            else:
                report({"type": "tool", "step": step, "tool": name})
            results.append((call_id, output))
        if provider == "anthropic":
            messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": call_id, "content": output} for call_id, output in results]})
        else:
            messages.extend({"role": "tool", "tool_call_id": call_id, "content": output}
                            for call_id, output in results)
        trim_history(messages, provider)

    return {"status": "max_steps", "steps": max_steps, "commands": commands, "usage": usage,
            "provider": provider, "model": model,
            "summary": f"Stopped after {max_steps} steps without finishing."}


# Input: provider (str), model (str), system (str), prompt (str), max_tokens (int)
# Output: tuple[str, dict[str, int]]
# Processing: One plain chat call, no tools: the reply text and token use (any provider, an OpenAI-compatible local server via PLOVANE_<P>_BASE_URL, or the own model with greedy decoding and a repetition penalty).
# Changed by: Claude Code
# Date: 2026-11-27
def complete(provider: str, model: str, system: str, prompt: str, max_tokens: int = 1500) -> tuple[str, dict[str, int]]:
    provider = canonical(provider)
    key = api_key(provider) or "none"
    if provider == "anthropic":
        reply = http_json(f"{base_url('anthropic')}/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"},
                          {"model": model, "max_tokens": max_tokens, "system": system,
                           "messages": [{"role": "user", "content": prompt}]})
        if "_http_status" in reply or reply.get("type") == "error":
            raise AgentError(f"Claude returned an error: {json.dumps(reply.get('error') or reply)[:400]}")
        text = "".join(b.get("text", "") for b in reply.get("content") or [] if b.get("type") == "text")
        usage = reply.get("usage") or {}
        return text, {"input_tokens": int(usage.get("input_tokens") or 0), "output_tokens": int(usage.get("output_tokens") or 0)}
    limit = "max_completion_tokens" if provider == "openai" else "max_tokens"
    body: dict[str, Any] = {"model": model, limit: max_tokens,
                            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    if provider == OWN:  # a small model can loop on one line; vLLM takes these sampling settings
        body.update(temperature=0, repetition_penalty=1.1, max_tokens=min(max_tokens, 700))
        if not base_url(OWN):
            raise AgentError("your Plovane model is not running: start it with 'python ml/training/vast_run.py serve'")
    reply = http_json(f"{base_url(provider)}/chat/completions", {"authorization": f"Bearer {key}"}, body)
    if "_http_status" in reply or "choices" not in reply:
        raise AgentError(f"{provider} returned an error: {json.dumps(reply.get('error') or reply)[:400]}")
    usage = reply.get("usage") or {}
    return reply["choices"][0]["message"].get("content") or "", {
        "input_tokens": int(usage.get("prompt_tokens") or 0), "output_tokens": int(usage.get("completion_tokens") or 0)}
