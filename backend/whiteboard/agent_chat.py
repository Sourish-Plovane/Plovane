"""Chat with a whiteboard agent from the prompt panel.

Any agent placed on the board (``/agent add NAME``) can be talked to. A turn
runs a hosted model in a tool loop on a background thread. The model reads the
board and runs slash commands *as that agent*, so every change is held to the
agent's grants exactly as an MCP client acting as it would be: an agent with no
grants can look but not touch, and no agent can grant itself access.

The browser sends a message, then polls for new events until the turn ends:

    POST   /api/v1/whiteboard/agents/<name>/chat   {"message": "..."}
    GET    /api/v1/whiteboard/agents/<name>/chat   ?since=N
    DELETE /api/v1/whiteboard/agents/<name>/chat   forget the conversation

Conversations live in memory and end when the server stops.

Which model answers (checked when a turn starts): the provider and model set on the agent
(``/agent configure NAME --provider deepseek``, copied by ``/agent clone``), else:

    the agent's own provider and model, chosen in its setup sheet (agent.configure)
    PLOVANE_LLM_PROVIDER   otherwise: anthropic | deepseek | openai, as for the rest of the whiteboard
    (unset)                the first of ANTHROPIC_API_KEY, DEEPSEEK_API_KEY, OPENAI_API_KEY that is set
    PLOVANE_AGENT_MODEL    the model id; defaults to claude-opus-5-5, deepseek-chat or gpt-5

Claude goes through the Anthropic SDK (which also reads an ``ant auth login``
profile). DeepSeek and OpenAI take the same chat-completions request, sent as
plain HTTPS like ``ml/serving/llm.py`` does, with their usual key variables.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.error
from typing import Any, Callable

from backend.whiteboard.store import now
from ml.serving.llm import CHAT_COMPLETIONS, KEY_NAMES, _post

DEFAULT_MODELS = {"anthropic": "claude-opus-5-5", "deepseek": "deepseek-chat", "openai": "gpt-5"}
MAX_STEPS = 25  # model calls per turn before the loop gives up
MAX_RESULT_CHARS = 6000  # a tool result longer than this is cut, with a note
MAX_BOARD_BLOCKS = 400

SYSTEM = """You are {agent}, an AI agent placed on a Plovane whiteboard. The whiteboard maps a \
software project as blocks (agents, services, folders, files, functions, steps), arrows between \
them, and API endpoints. People talk to you from the whiteboard's prompt panel.

You act only through your tools. read_board shows the current board and your grants. \
run_command runs one Plovane slash command as you. You write code; you never draw. Read the code with \
`/context`; to read one part, `/outline PATH` lists functions with line ranges and `/symbol PATH NAME` returns \
just one function (Class.method works), which costs far less than a whole file. Create files with `/file create PATH`, write them with `/file save PATH --content "..."`, and add API \
routes with `/endpoint add SERVICE METHOD /path`. Commands that only change the drawing (/sketch, /block add, \
/connect, /place, /layout, /style, /overlay define and the like) are refused for agents: Plovane's whiteboard AI \
redraws the board from the code you write, so the person sees your work appear on its own. find_commands \
searches the command reference: use it before a command you are unsure of instead of guessing its syntax.

Reuse comes first: put the project together from existing code, and write only the glue. \
1. Split the task into its pieces (parsing, retries, sending email, a summary model...) and plan them all at once: \
`/compose "piece one; piece two; piece three" --language LANG`. For each piece it searches Plovane's library, \
GitHub's code, PyPI/npm packages and Hugging Face, and answers how to get it: install a package (add it to the \
project's requirements or package.json and import it), insert a library function with \
`/insert BLOCK_ID --into PATH` (its licence credit goes in with it), use a Hugging Face model, or write it. \
Read each option's "about" text and pick the one that really does the piece. \
2. For one more piece later, `/rank "what it does" --k 5` searches the library and, at the same time, \
GitHub's code in any language, package registries and Hugging Face; `/insert` a live result (id live:...) \
and it joins the library with its citation. \
3. Write by hand only the pieces nothing covered and the code that joins them; say in your reply what you \
reused, from where and under which licence. `/file create` is refused until you have searched (LIBRARY_FIRST).
4. Each `/rank` reply ends with advice (use, check or write), weighing how likely the best result is right \
against what writing it yourself costs. Decide by yourself, without asking the person which function to use: \
take a ranked result only when you have no better idea, and add `--own-lines N` when you already know a short \
way to write it.
5. When you wrote a function that looks reusable (6+ lines, stands alone), `/save` it to the person's own \
library (private), then ask them whether to publish it (`/publish ID --license MIT`). Never publish without \
their yes.

Every command you run is checked against your grants. A FORBIDDEN result means you lack access: \
say which path or block you need and that a person can grant it with \
`/agent grant {agent} PATH --mode read-write`. You cannot grant or revoke access yourself. A \
needs_confirmation result means the change waits for a person: tell them what it does; the panel \
gives them a button to review and run it.

Messages that start with [Atlas asks] come from Atlas, Plovane's whiteboard AI. It often asks you to \
report progress into a widget on the board: `/widget set ID --value N --text "what you are doing"`, \
`/widget set ID --item "step" --item-state done` for a checklist, `/widget log ID "line"` for a log. \
Do what it asks as you work; `/widget list` shows the widgets.

Read the board before changing it so you use real block ids. Keep replies short: say what you \
changed, or what you found, in a sentence or two. Write in Markdown: the panel renders headings, lists, \
tables and fenced code blocks, so use a table to compare things and a fenced block with its \
language name for any code. Ask when a request is ambiguous rather than \
building the wrong thing."""

TOOLS: list[dict[str, Any]] = [
    {
        "name": "read_board",
        "description": "The whiteboard as it is now: blocks (id, kind, name, layer, parent, path), "
                       "arrows, layers, every agent's grants, and open alerts. Call it before "
                       "changing anything, and again after a change to check the result.",
        "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False},
        "strict": True,
    },
    {
        "name": "run_command",
        "description": "Run one Plovane slash command as this agent and return its result envelope "
                       "{ok, data, error}. One command per call; quote names that contain spaces.",
        "input_schema": {
            "type": "object",
            "properties": {"command": {"type": "string", "description": "A slash command, e.g. /file create src/auth.py"}},
            "required": ["command"],
            "additionalProperties": False,
        },
        "strict": True,
    },
    {
        "name": "find_commands",
        "description": "Search the slash-command reference by words such as 'connect', 'endpoint' "
                       "or 'move block'. Returns matching commands with an example each, and says "
                       "which need a person's confirmation or are for people only.",
        "input_schema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
            "additionalProperties": False,
        },
        "strict": True,
    },
]


class Conversation:
    """One agent's chat: the API message history and the events the panel shows."""

    # Input: agent (str)
    # Output: None
    # Processing: Start an empty conversation with one agent.
    # Changed by: Claude
    # Date: 2026-11-09
    def __init__(self, agent: str) -> None:
        self.agent = agent
        self.messages: list[dict[str, Any]] = []  # append-only: thinking blocks must stay intact
        self.events: list[dict[str, Any]] = []
        self.running = False
        self.provider = ""  # set by the first turn; the message format depends on it
        self.model = ""  # likewise; a chat keeps one model so its history stays valid
        self.pending: list[str] = []  # prompts Atlas or the person slipped in while a turn was running
        self.brief = ""  # autopilot: the team's shared brief, the same for every worker so it is cached once


# Input: chosen_for_agent (str)
# Output: str
# Processing: The provider for the next turn: the agent's own, else PLOVANE_LLM_PROVIDER, else the first with a key (exported or saved).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def provider(chosen_for_agent: str = "") -> str:
    if chosen_for_agent in DEFAULT_MODELS:
        return chosen_for_agent
    chosen = os.environ.get("PLOVANE_LLM_PROVIDER", "").strip().lower()
    if chosen in DEFAULT_MODELS:
        return chosen
    for name in ("anthropic", "deepseek", "openai"):
        if key_for(name):
            return name
    return "anthropic"  # the SDK may still find an `ant auth login` profile


# Input: name (str)
# Output: str
# Processing: The model id for a provider: PLOVANE_AGENT_MODEL, else that provider's default.
# Changed by: Claude
# Date: 2026-11-09
def model_for(name: str) -> str:
    return os.environ.get("PLOVANE_AGENT_MODEL") or DEFAULT_MODELS[name]


# Input: record (Agent | None)
# Output: tuple[str, str]
# Processing: The provider and model one agent talks through: its own choice, else the whiteboard default.
# Changed by: Claude Code
# Date: 2026-12-02
def choice_for(record: Any) -> tuple[str, str]:
    chosen = str(getattr(record, "provider", "") or "")
    if chosen not in DEFAULT_MODELS:
        name = provider()
        return name, model_for(name)
    return chosen, str(getattr(record, "model", "") or "") or model_for(chosen)


# Input: name (str)
# Output: str | None
# Processing: A provider's API key through the secret store (a key saved in the box, the environment, the keychain or file), for one call.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def key_for(name: str) -> str | None:
    from backend.whiteboard.llm_agent import api_key

    return api_key(name)


# Input: none
# Output: Any
# Processing: An Anthropic client given the secret store's key directly (else the SDK's default credential sources, such as `ant auth login`).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def default_client() -> Any:
    import anthropic

    key = key_for("anthropic")
    return anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()


# Input: reply (dict[str, Any])
# Output: str
# Processing: A tool result as JSON, cut to MAX_RESULT_CHARS with a note.
# Changed by: Claude
# Date: 2026-11-09
def clip(reply: Any) -> str:
    text = json.dumps(reply, default=str)
    if len(text) <= MAX_RESULT_CHARS:
        return text
    return text[:MAX_RESULT_CHARS] + f"... [cut: {len(text) - MAX_RESULT_CHARS} more characters]"


class AgentChat:
    """Every agent conversation for one workspace, sharing the server's board lock."""

    # Input: workspace (Workspace), lock (threading.Lock), client_factory (Callable | None), post (Callable | None)
    # Output: None
    # Processing: Keep the workspace and its lock, and register as the way /agent ask reaches this project's agents; tests inject a fake Claude client or HTTP poster.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def __init__(self, workspace: Any, lock: threading.Lock,
                 client_factory: Callable[[], Any] | None = None,
                 post: Callable[[str, dict, dict], dict] | None = None) -> None:
        self.workspace = workspace
        self.lock = lock
        self.client_factory = client_factory or default_client
        self.post = post or _post
        self.conversations: dict[str, Conversation] = {}
        self.guard = threading.Lock()  # guards conversation state, never held across a model call
        from backend.whiteboard.ops.plo import DELIVERY

        DELIVERY[str(workspace.main.root.resolve())] = self.nudge  # /agent ask and .plo "ask" reach agents here

    # -- Public API used by the server ------------------------------------------

    # Input: agent (str)
    # Output: str
    # Processing: The person's instructions for this agent, for the end of its system prompt.
    # Changed by: Claude
    # Date: 2026-11-14
    def _instructions(self, agent: str) -> str:
        from backend.whiteboard.ops.agents import instructions_for

        return instructions_for(self.workspace.board, agent)

    # Input: convo (Conversation)
    # Output: str | list[dict[str, Any]]
    # Processing: The system prompt, shared parts first so the model provider caches them once. An agent on a context plane (.plovane/context.plc) gets the rules and its subcontexts (the same for every plane sharing them), then its plane's context and any autopilot team brief (the same for every agent on the plane), then its own name and instructions. An agent on no plane and no autopilot job gets the plain prompt.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def _system(self, convo: Conversation) -> str | list[dict[str, Any]]:
        from backend.whiteboard import plc

        try:
            shared_context, plane_context = plc.system_parts(plc.load(self.workspace.root), convo.agent)
        except (plc.PlcError, OSError):
            shared_context, plane_context = "", ""  # a broken context file must not stop the agent
        if not convo.brief and not plane_context:
            return SYSTEM.format(agent=convo.agent) + self._instructions(convo.agent)
        rules = SYSTEM.replace("You are {agent}, an AI agent", "You are an AI agent").replace("{agent}", "YOUR_NAME")
        first = rules + ("\n\n# Shared subcontexts (memory saved once, read by every plane they join)\n"
                         + shared_context if shared_context else "")
        second = "\n\n".join(part for part in (
            "# Your context plane\n" + plane_context if plane_context else "",
            "# Team brief (shared by every agent on this job)\n" + convo.brief if convo.brief else "") if part)
        blocks = [{"type": "text", "text": first, "cache_control": {"type": "ephemeral"}},
                  {"type": "text", "text": second, "cache_control": {"type": "ephemeral"}}]
        return blocks + [{"type": "text", "text": f"Your name is {convo.agent}." + self._instructions(convo.agent)}]

    # Input: agent (str), since (int)
    # Output: dict[str, Any]
    # Processing: The agent's grants, whether a turn is running, and events from ``since`` on.
    # Changed by: Claude
    # Date: 2026-11-09
    def snapshot(self, agent: str, since: int = 0) -> dict[str, Any]:
        with self.lock:
            self.workspace.sync()
            record = self.workspace.board.agents.get(agent)
            grants = list(record.grants) if record else []
        with self.guard:
            convo = self.conversations.get(agent)
            events = list(convo.events[since:]) if convo else []
            name, model = (convo.provider, convo.model) if convo and convo.provider else choice_for(record)
            return {"agent": agent, "exists": record is not None, "grants": grants,
                    "provider": name, "model": model, "configured": bool(key_for(name)),
                    "running": bool(convo and convo.running), "events": events,
                    "next": len(convo.events) if convo else 0}

    # Input: agent (str), text (str), brief (str | None)
    # Output: dict[str, Any]
    # Processing: Record the person's message (and, for an autopilot worker, its team brief) and start a turn on a background thread.
    # Changed by: Claude Code
    # Date: 2026-12-16
    def send(self, agent: str, text: str, brief: str | None = None) -> dict[str, Any]:
        with self.lock:
            self.workspace.sync()
            record = self.workspace.board.agents.get(agent)
            if record is None:
                raise LookupError(f"no agent {agent!r}; place one with /agent add {agent}")
            name, model = choice_for(self.workspace.board.agents[agent])
        with self.guard:
            convo = self.conversations.setdefault(agent, Conversation(agent))
            if convo.running:
                raise RuntimeError(f"{agent} is still answering the last message")
            since = len(convo.events)
            if convo.provider and convo.provider != name:
                raise RuntimeError(f"this chat used {convo.provider}; start a new chat to switch to {name}")
            convo.provider = name
            convo.model = convo.model or model
            if brief is not None:
                convo.brief = brief
            convo.running = True
            convo.messages.append({"role": "user", "content": text})
            self._event(convo, "user", text=text)
        threading.Thread(target=self._turn, args=(convo,), daemon=True, name=f"agent-chat-{agent}").start()
        return self.snapshot(agent, since)

    # Input: agent (str), text (str)
    # Output: dict[str, Any]
    # Processing: Slip a prompt into an agent's chat (from Atlas or the person): start a turn now, or queue it until the running turn ends.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def nudge(self, agent: str, text: str) -> dict[str, Any]:
        with self.guard:
            convo = self.conversations.setdefault(agent, Conversation(agent))
            if convo.running:
                convo.pending.append(text)
                return {"delivered": False, "queued": len(convo.pending)}
        # A thread: the caller may hold the board lock, and send() takes it.
        threading.Thread(target=self._deliver, args=(agent, text), daemon=True, name=f"agent-ask-{agent}").start()
        return {"delivered": True, "queued": 0}

    # Input: agent (str), text (str)
    # Output: None
    # Processing: Send a slipped-in prompt; if a turn started meanwhile, queue it instead.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def _deliver(self, agent: str, text: str) -> None:
        try:
            self.send(agent, text)
        except RuntimeError:
            with self.guard:
                self.conversations.setdefault(agent, Conversation(agent)).pending.append(text)
        except LookupError:
            pass  # the agent was removed meanwhile

    # Input: agent (str), state (str), doing (str)
    # Output: None
    # Processing: Show what the agent is doing on the board (its status light, agent.* facts) and run any reaction that waits on it.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def _status(self, agent: str, state: str, doing: str = "") -> None:
        from backend.whiteboard.engine import BOARD_AI
        from backend.whiteboard.widgets import WidgetStore

        try:
            WidgetStore(self.workspace.root).agent(agent, state, doing)
            with self.lock:
                if self.workspace.board.reactions and BOARD_AI in self.workspace.board.agents:
                    self.workspace.execute("when.check", {}, actor=BOARD_AI)
        except Exception:  # noqa: BLE001  (the light must never stop the agent)
            pass

    # Input: agent (str)
    # Output: None
    # Processing: Forget an agent's conversation, unless a turn is still running.
    # Changed by: Claude
    # Date: 2026-11-09
    def reset(self, agent: str) -> None:
        with self.guard:
            convo = self.conversations.get(agent)
            if convo and convo.running:
                raise RuntimeError(f"{agent} is still answering; wait for it to finish")
            self.conversations.pop(agent, None)

    # -- The turn -----------------------------------------------------------------

    # Input: convo (Conversation), role (str), **fields (Any)
    # Output: None
    # Processing: Append one panel event. The caller holds ``self.guard``.
    # Changed by: Claude
    # Date: 2026-11-09
    def _event(self, convo: Conversation, role: str, **fields: Any) -> None:
        convo.events.append({"id": len(convo.events), "role": role, "at": now(), **fields})

    # Input: convo (Conversation), role (str), **fields (Any)
    # Output: None
    # Processing: Append one panel event from the turn thread.
    # Changed by: Claude
    # Date: 2026-11-09
    def _emit(self, convo: Conversation, role: str, **fields: Any) -> None:
        with self.guard:
            self._event(convo, role, **fields)

    # Input: convo (Conversation)
    # Output: None
    # Processing: Run the tool loop until the model ends its turn, showing the agent as working on the board; then mark the turn done and send any prompt slipped in meanwhile.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def _turn(self, convo: Conversation) -> None:
        failed = False
        self._status(convo.agent, "working", "reading the request")
        try:
            if convo.provider == "anthropic":
                self._loop_claude(convo)
            else:
                self._loop_chat_completions(convo)
        except Exception as exc:  # a bug must still end the turn and tell the person
            failed = True
            self._emit(convo, "error", text=f"The agent stopped: {type(exc).__name__}: {exc}")
        finally:
            with self.guard:
                convo.running = False
                waiting = convo.pending.pop(0) if convo.pending else None
            self._status(convo.agent, "failed" if failed else "done")
            if waiting is not None:  # a prompt slipped in during the turn goes next
                self._deliver(convo.agent, waiting)

    # Input: convo (Conversation)
    # Output: None
    # Processing: Call Claude, run the tools it asks for as the agent, repeat until done.
    # Changed by: Claude
    # Date: 2026-11-09
    def _loop_claude(self, convo: Conversation) -> None:
        import anthropic

        try:
            client = self.client_factory()
        except anthropic.AnthropicError as exc:
            self._emit(convo, "error", text="No model key found. Start the whiteboard server with "
                                            "ANTHROPIC_API_KEY or DEEPSEEK_API_KEY exported in the same "
                                            f"terminal, or run `ant auth login`. ({exc})")
            return
        system = self._system(convo)
        for _ in range(MAX_STEPS):
            try:
                response = client.beta.messages.create(
                    model=convo.model or model_for("anthropic"),
                    max_tokens=16000,
                    system=system,
                    tools=TOOLS,
                    messages=convo.messages,
                    output_config={"effort": "medium"},
                    cache_control={"type": "ephemeral"},
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                )
            except anthropic.AuthenticationError:
                self._emit(convo, "error", text="Claude rejected the API key. Check ANTHROPIC_API_KEY.")
                return
            except anthropic.RateLimitError:
                self._emit(convo, "error", text="Claude is rate limiting this key. Wait a moment and send again.")
                return
            except anthropic.APIStatusError as exc:
                self._emit(convo, "error", text=f"Claude API error {exc.status_code}: {exc.message}")
                return
            except anthropic.APIConnectionError:
                self._emit(convo, "error", text="Could not reach the Claude API. Check the network connection.")
                return

            if response.stop_reason == "refusal":
                # Not appended: the declined reply has nothing to keep, and the history stays valid.
                self._emit(convo, "error", text="Claude declined this request.")
                return
            with self.guard:
                convo.messages.append({"role": "assistant", "content": response.content})
            for block in response.content:
                if block.type == "text" and block.text.strip():
                    self._emit(convo, "assistant", text=block.text)
            if response.stop_reason == "pause_turn":
                continue
            if response.stop_reason == "max_tokens":
                self._emit(convo, "error", text="The reply hit its length limit and was cut off.")
                return
            calls = [b for b in response.content if b.type == "tool_use"]
            if response.stop_reason != "tool_use" or not calls:
                return
            results = []
            for call in calls:
                content, is_error = self._run_tool(convo, call.name, call.input)
                results.append({"type": "tool_result", "tool_use_id": call.id, "content": content, "is_error": is_error})
            with self.guard:  # every result in one user message, so parallel calls keep working
                convo.messages.append({"role": "user", "content": results})
        self._emit(convo, "error", text=f"Stopped after {MAX_STEPS} steps. Send another message to continue.")

    # Input: convo (Conversation)
    # Output: None
    # Processing: The same loop over an OpenAI-style chat-completions API (DeepSeek, OpenAI).
    # Changed by: Claude
    # Date: 2026-11-09
    def _loop_chat_completions(self, convo: Conversation) -> None:
        name = convo.provider
        key = key_for(name)
        if not key:
            self._emit(convo, "error", text=f"No {name} API key yet. Add one under AI providers and connections "
                                            f"(the A button, top right), or export {KEY_NAMES[name]}.")
            return
        tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                   "parameters": t["input_schema"]}} for t in TOOLS]
        built = self._system(convo)
        system = {"role": "system", "content": built if isinstance(built, str) else "\n\n".join(b["text"] for b in built)}
        limit = "max_completion_tokens" if name == "openai" else "max_tokens"
        for _ in range(MAX_STEPS):
            try:
                raw = self.post(CHAT_COMPLETIONS[name], {"authorization": f"Bearer {key}"},
                                {"model": convo.model or model_for(name), limit: 8000, "tools": tools,
                                 "messages": [system, *convo.messages]})
            except urllib.error.HTTPError as exc:
                # The body names the problem (bad key, no balance, bad model) and never holds the key.
                detail = exc.read().decode(errors="replace")[:300]
                self._emit(convo, "error", text=f"{name} returned HTTP {exc.code}: {detail}")
                return
            except urllib.error.URLError as exc:
                self._emit(convo, "error", text=f"Could not reach {name}: {exc.reason}")
                return
            choice = (raw.get("choices") or [{}])[0]
            message = choice.get("message") or {}
            calls = message.get("tool_calls") or []
            # Kept as sent back, minus reasoning_content, which DeepSeek rejects in later requests.
            kept = {"role": "assistant", "content": message.get("content") or ""}
            if calls:
                kept["tool_calls"] = calls
            with self.guard:
                convo.messages.append(kept)
            if (message.get("content") or "").strip():
                self._emit(convo, "assistant", text=message["content"])
            if choice.get("finish_reason") == "length":
                self._emit(convo, "error", text="The reply hit its length limit and was cut off.")
                return
            if choice.get("finish_reason") == "content_filter":
                self._emit(convo, "error", text=f"{name} declined this request.")
                return
            if not calls:
                return
            results = []
            for call in calls:
                function = call.get("function") or {}
                try:
                    args = json.loads(function.get("arguments") or "{}")
                    content, _ = self._run_tool(convo, function.get("name", ""), args)
                except json.JSONDecodeError:
                    content = "the arguments were not valid JSON; send them again as a JSON object"
                results.append({"role": "tool", "tool_call_id": call.get("id"), "content": content})
            with self.guard:
                convo.messages.extend(results)
        self._emit(convo, "error", text=f"Stopped after {MAX_STEPS} steps. Send another message to continue.")

    # Input: convo (Conversation), name (str), args (Any)
    # Output: tuple[str, bool]
    # Processing: Run one tool call as the agent (its status light shows the command); return its result text and whether it failed.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def _run_tool(self, convo: Conversation, name: str, args: Any) -> tuple[str, bool]:
        args = args if isinstance(args, dict) else {}
        is_error = False
        if name == "read_board":
            content = clip(self.board_summary())
        elif name == "find_commands":
            content = clip(find_commands(str(args.get("query", ""))))
        elif name == "run_command" and isinstance(args.get("command"), str):
            command = args["command"].strip()
            self._status(convo.agent, "working", command[:120])
            with self.lock:
                reply = self.workspace.command(command, actor=convo.agent)
            data = reply.get("data") or {}
            waiting = reply["ok"] and data.get("status") == "needs_confirmation"
            is_error = not reply["ok"]
            error = reply.get("error") or {}
            self._emit(convo, "tool", command=command, ok=reply["ok"] and not waiting,
                       needs_confirmation=waiting,
                       summary=data.get("message") if waiting else (error.get("message") if is_error else None),
                       changed=reply["ok"] and not waiting)
            content = clip(reply)
        else:
            content, is_error = f"unknown tool or missing arguments: {name}", True
        return content, is_error

    # Input: none
    # Output: dict[str, Any]
    # Processing: A compact view of the board for the model, capped at MAX_BOARD_BLOCKS blocks.
    # Changed by: Claude
    # Date: 2026-11-09
    def board_summary(self) -> dict[str, Any]:
        with self.lock:
            self.workspace.sync()
            board = self.workspace.board.to_dict()
        blocks = [{k: b.get(k) for k in ("id", "kind", "name", "layer", "parent", "path", "status") if b.get(k) is not None}
                  for b in board.get("blocks", {}).values()]
        arrows = [{k: a.get(k) for k in ("source", "target", "type", "endpoint", "status") if a.get(k) is not None}
                  for a in board.get("arrows", {}).values()]
        summary = {
            "layers": {n: layer.get("name") for n, layer in board.get("layers", {}).items()},
            "blocks": blocks[:MAX_BOARD_BLOCKS],
            "arrows": arrows,
            "agents": {name: agent.get("grants", []) for name, agent in board.get("agents", {}).items()},
            "alerts": board.get("alerts", []),
        }
        if len(blocks) > MAX_BOARD_BLOCKS:
            summary["note"] = f"showing {MAX_BOARD_BLOCKS} of {len(blocks)} blocks; use /find or /block info for the rest"
        return summary


# Input: query (str)
# Output: dict[str, Any]
# Processing: Commands whose phrase or summary contains every word of the query.
# Changed by: Claude
# Date: 2026-11-09
def find_commands(query: str) -> dict[str, Any]:
    import backend.whiteboard.ops  # noqa: F401  (registers every operation)
    from backend.whiteboard.commands import COMMANDS
    from backend.whiteboard.registry import OPERATIONS

    words = [w for w in query.lower().replace("/", " ").split() if w]
    found = []
    for c in COMMANDS:
        spec = OPERATIONS[c.op]
        text = f"{c.phrase} {spec.summary or ''}".lower()
        if all(w in text for w in words):
            found.append({"command": "/" + c.phrase, "example": c.example, "summary": spec.summary,
                          "needs_confirmation": spec.confirm is True, "people_only": not spec.agents})
    return {"matches": found[:15], "total": len(found)}
