"""Slash commands: what a person types, parsed into an operation.

    parse('/block add service "auth" --layer 1')
    -> ("block.add", {"kind": "service", "name": "auth", "layer": "1"})

Every command follows ``/noun verb target --options``. Positional words fill
the parameters listed in :data:`COMMANDS`; ``--flag value`` fills the
parameter of that name (dashes become underscores); a ``--flag`` with no
value is ``true``. Two shorthands from the command sheet are understood:
arrows (``checkout -> payments`` or ``checkout->payments``) and endpoints
(``payments:POST /charge``).

    python -m backend.whiteboard.commands --markdown    # the command reference table
"""

from __future__ import annotations

import inspect
import re
import shlex
import sys
from dataclasses import dataclass, field
from typing import Any

from backend.whiteboard.registry import OPERATIONS, OpError

ENDPOINT_HEAD = re.compile(r"^[^:\s]+:(GET|POST|PUT|PATCH|DELETE)$", re.I)


@dataclass(frozen=True)
class Command:
    phrase: str
    """The words after the slash, e.g. ``block add``."""
    op: str
    positionals: tuple[str, ...] = ()
    arrow: tuple[str, str] | None = None
    """Parameter names for the two ends of ``a -> b``."""
    rest: bool = False
    """The last positional takes every remaining word."""
    choices: dict[str, tuple[str, str]] = field(default_factory=dict)
    """Value-less flags that set a parameter, e.g. ``--top`` -> edge=top."""
    aliases: dict[str, str] = field(default_factory=dict)
    """Flag names that map to another parameter, e.g. ``--as`` -> name."""
    extras: str | None = None
    """Parameter that collects unknown flags, e.g. ``params``."""
    example: str = ""


# Input: names (str)
# Output: dict[str, tuple[str, str]]
# Processing: Value-less flags that each set the edge parameter.
# Changed by: Sourish
# Date: 2026-10-22
def _edges(*names: str) -> dict[str, tuple[str, str]]:
    return {n: ("edge", n) for n in names}


COMMANDS: tuple[Command, ...] = (
    # Sketch: the short lines an AI should write (see ops/sketch.py)
    Command("sketch", "sketch", ("script",), rest=True,
            example='/sketch service orders; database postgres; orders -> postgres "reads"'),
    # Layers and zoom
    Command("layer define", "layer.define", ("number",), example="/layer define 1 --zoom 10-20 --show services"),
    Command("layer edit", "layer.edit", ("number",), example="/layer edit 2 --zoom 20-40"),
    Command("layer list", "layer.list", example="/layer list"),
    Command("layer rename", "layer.rename", ("number", "name"), rest=True, example='/layer rename 1 "Services"'),
    Command("layer remove", "layer.remove", ("number",), example="/layer remove 4"),
    Command("zoom into", "view.zoom_into", ("block",), example="/zoom into payments-service"),
    Command("zoom out", "view.zoom_out", example="/zoom out"),
    Command("zoom", "view.zoom", ("level",), example="/zoom 15  or  /zoom layer 2"),
    # Overlays and roles
    Command("overlay list", "overlay.list", example="/overlay list"),
    Command("overlay on", "overlay.on", ("overlay",), example="/overlay on cyber_security"),
    Command("overlay off", "overlay.off", ("overlay",), example="/overlay off test_health"),
    Command("role list", "role.list", example="/role list"),
    Command("role use", "role.use", ("role",), example="/role use cyber"),
    Command("overlay put", "overlay.put", ("overlay",),
            example="/overlay put db_writes --data '{\"label\": \"DB writes\", \"source\": \"custom\", ...}'"),
    Command("overlay remove", "overlay.remove", ("overlay",), example="/overlay remove db_writes"),
    Command("overlay define", "overlay.define", ("overlay",),
            example="/overlay define admin_routes --data '{\"label\": \"Admin routes\", \"match\": "
                    "{\"node_type\": \"endpoint\", \"path\": \"/admin*\"}}'"),
    Command("overlay drop", "overlay.drop", ("overlay",), example="/overlay drop admin_routes"),
    Command("overlay suggest", "overlay.suggest", ("focus",), rest=True,
            example="/overlay suggest payments and money handling"),
    Command("overlay arrows", "overlay.arrows", example="/overlay arrows"),
    Command("diagram", "diagram.draw", ("focus",), rest=True, example="/diagram  or  /diagram the payment flow"),
    Command("nested", "diagram.nested", ("where",), example="/nested  or  /nested api/routes --apply"),
    Command("context", "code.context", example="/context"),
    Command("outline", "code.outline", ("path",), example="/outline src/payments"),
    Command("symbol", "code.symbol", ("path", "name"), example="/symbol src/payments/charge.py Charger.refund"),
    Command("overlay template list", "overlay.templates", (), example="/overlay template list"),
    Command("overlay from", "overlay.from_template", ("template",),
            example="/overlay from area --id payments --set '{\"path\": \"src/billing/*\", \"label\": \"Payments\"}'"),
    Command("overlay rule", "overlay.rule", ("overlay",),
            example="/overlay rule failing_calls --data '{\"label\": \"Failing API calls\", \"rules\": [{\"on\": \"arrow\", \"if\": {\"live.ok\": false}, \"show\": {\"color\": \"red\"}}]}'"),
    Command("overlay propose", "overlay.propose", ("goal",),
            example="/overlay propose \"files hit hardest by log errors\""),
    Command("role put", "role.put", ("role",),
            example="/role put qa --data '{\"label\": \"QA\", \"overlays\": [\"test_health\"], \"default_level\": 2}'"),
    Command("role remove", "role.remove", ("role",), example="/role remove qa"),
    # Project structure
    Command("folder create", "folder.create", ("path",), example="/folder create src/payments --right-of src/auth"),
    Command("file create", "file.create", ("path",),
            example="/file create src/payments/charge.py --template python-module"),
    Command("file save", "file.save", ("path",), example="/file save src/app.py --content \"...\""),
    Command("folder delete", "folder.delete", ("path",), example="/folder delete src/old-cache"),
    Command("file save", "file.save", ("path",), example="/file save src/app.py --content \"...\" --base 1a2b3c"),
    Command("files", "file.list", ("under",), example="/files  or  /files src"),
    Command("project import", "project.import", ("path",), example="/project import"),
    Command("project refresh", "project.refresh", (), example="/project refresh --paths src/app.py,src/db.py"),
    # Blocks
    Command("block add", "block.add", ("kind", "name"), example='/block add service "auth" --layer 1'),
    Command("block move", "block.move", ("block",), example="/block move auth --into backend"),
    Command("block group", "block.group", ("blocks",), aliases={"as": "name"},
            example='/block group auth,users --as "identity"'),
    Command("block split", "block.split", ("block",), example="/block split payments --by file"),
    Command("block merge", "block.merge", ("blocks",), example="/block merge invoice,billing"),
    Command("block rename", "block.rename", ("block", "name"), rest=True, example='/block rename svc1 "checkout"'),
    Command("pin", "block.pin", ("block",), example="/pin payments  or  /pin payments --fields x,y"),
    Command("unpin", "block.unpin", ("block",), example="/unpin payments"),
    Command("block delete", "block.delete", ("block",), example="/block delete old-cache"),
    Command("block info", "block.info", ("block",), example="/block info checkout"),
    # English blocks and compile
    Command("blocks view", "file.blocks", ("file",), example="/blocks view src/orders.py --detail 2"),
    Command("blocks generate", "blocks.generate", ("target",),
            example="/blocks generate src/payments/billing.py --provider deepseek --depth 3"),
    Command("blocks", "file.blocks", ("file",), example="/blocks src/orders.py"),
    Command("block edit", "block.edit_text", ("block", "text"), rest=True,
            example='/block edit step-3 "Charge the card, retry twice on failure"'),
    Command("block replace", "block.replace", ("block",), aliases={"with": "entry"}, extras="params",
            example="/block replace step-3 --with retry_request --times 3"),
    Command("compile apply", "compile.apply", ("compile",), example="/compile apply c_102"),
    Command("compile", "compile", ("direction", "target"), example="/compile blocks-to-code src/orders.py --preview"),
    # Placement and coordinates
    Command("place", "place", ("block",), example="/place auth --at 200,120  or  /place billing --right-of auth --gap 80"),
    Command("place relative", "place", ("block",), example="/place relative billing --right-of auth --gap 80"),
    Command("align", "align", ("blocks",), choices=_edges("top", "bottom", "left", "right", "center"),
            example="/align auth,users,billing --top"),
    Command("distribute", "distribute", ("blocks",),
            choices={"horizontal": ("direction", "horizontal"), "vertical": ("direction", "vertical")},
            example="/distribute auth,users,billing --horizontal --gap 60"),
    Command("grid", "grid", ("size",), example="/grid 20 --snap on"),
    Command("coords", "coords", ("block",), example="/coords auth"),
    Command("size", "size", ("block", "size"), example="/size auth 240x120  or  /size auth --fit"),
    # Style
    Command("style", "style", ("block",), example="/style auth --preset service"),
    Command("style --preset", "style", ("block", "preset"), example="/style --preset auth service"),
    Command("preset define", "preset.define", ("name",),
            example="/preset define service --fill #E8F0FE --border #1A73E8 --radius 12 --icon server"),
    Command("theme accent", "theme.accent", ("color",), example="/theme accent #7357E8 --mode dark"),
    Command("theme", "theme", ("name",), example="/theme dark"),
    Command("text size", "text.size", ("target", "size"), example="/text size payments 1.4  or  /text size kind:file auto"),
    Command("text color", "text.color", ("target", "color"), example="/text color payments auto  or  /text color layer:1 #1F2328"),
    Command("text weight", "text.weight", ("target", "weight"), example="/text weight kind:service bold"),
    Command("text wrap", "text.wrap", ("target", "lines"), example="/text wrap payments 2"),
    Command("text shorten", "text.shorten", ("block",), example="/text shorten src-billing-charge-py --to \"Charges cards\""),
    Command("readable check", "readable.check", ("target",), example="/readable check  or  /readable check layer:3"),
    Command("readable fix", "readable.fix", ("target",), example="/readable fix"),
    Command("readable set", "readable.set", (), example="/readable set --min-size 13 --contrast AAA"),
    Command("readable report", "readable.report", (), example="/readable report --data '{\"issues\": []}'"),
    # Arrows and connections
    Command("connect", "connect", arrow=("source", "target"),
            example='/connect checkout -> payments --type api --endpoint "POST /charge"'),
    Command("disconnect", "disconnect", arrow=("source", "target"), example="/disconnect checkout -> payments"),
    Command("connections", "connections", ("block",), example="/connections payments"),
    Command("trace", "trace", ("request",), rest=True, example='/trace "POST /checkout"'),
    Command("deps", "deps", ("block",), example="/deps payments --reverse"),
    Command("arrow style", "arrow.style", arrow=("source", "target"),
            example="/arrow style checkout->payments --width 2 --dash 4"),
    Command("arrow route", "arrow.route", arrow=("source", "target"),
            example="/arrow route checkout->payments --curve orthogonal"),
    Command("arrow detail", "arrow.detail", arrow=("source", "target"),
            example="""/arrow detail checkout->payments --steps '[{"file": "src/pay.py", "function": "charge", "does": "sends the card to Stripe"}]'"""),
    # API endpoints
    Command("endpoint add", "endpoint.add", ("service", "method", "path"),
            example="/endpoint add payments POST /charge --request ChargeRequest --response Receipt"),
    Command("endpoint link", "endpoint.link", arrow=("source", "endpoint"),
            example="/endpoint link checkout -> payments:POST /charge"),
    Command("endpoint unlink", "endpoint.unlink", arrow=("source", "endpoint"),
            example="/endpoint unlink checkout -> payments:POST /charge"),
    Command("endpoint list", "endpoint.list", ("service",), example="/endpoint list payments"),
    Command("endpoint info", "endpoint.info", ("endpoint",), example="/endpoint info payments:POST /charge"),
    Command("endpoint edit", "endpoint.edit", ("endpoint",), example="/endpoint edit payments:POST /charge --path /charges"),
    Command("endpoint delete", "endpoint.delete", ("endpoint",), example="/endpoint delete payments:GET /legacy"),
    Command("endpoint test", "endpoint.test", ("endpoint",), example="/endpoint test payments:POST /charge --body sample"),
    Command("endpoint mock", "endpoint.mock", ("endpoint",),
            example="/endpoint mock payments:POST /charge --response sample"),
    Command("endpoint check", "endpoint.check", ("target",), example="/endpoint check all"),
    Command("endpoint scan", "endpoint.scan", (), example="/endpoint scan"),
    Command("outside scan", "outside.scan", (), example="/outside scan"),
    Command("logs scan", "logs.scan", ("target",), example="/logs scan server.log"),
    Command("logs show", "logs.show", (), example="/logs show"),
    Command("endpoint import", "endpoint.import", ("spec",), example="/endpoint import openapi.yaml"),
    Command("endpoint export", "endpoint.export", ("service",), example="/endpoint export payments"),
    Command("api external add", "external.add", ("name",), example="/api external add stripe --spec stripe-openapi.yaml"),
    # Templates
    Command("template create", "template.create", ("name",), example='/template create "rest-api-service" --from layer 1'),
    Command("template apply", "template.apply", ("template",), extras="params",
            example="/template apply rest-api-service --layer 1 --at 0,0 --name orders"),
    Command("template list", "template.list", example="/template list --layer services"),
    Command("template preview", "template.preview", ("template",), example="/template preview rest-api-service"),
    Command("template edit", "template.edit", ("template",), example="/template edit rest-api-service --add-slot cache"),
    Command("template fill", "template.fill", ("instance",), example="/template fill orders --from-library"),
    # Batch
    Command("batch", "batch", example="/batch  (one operation per line)"),
    # Agents and permissions
    Command("agent add", "agent.add", ("name",), rest=True, example='/agent add "test-writer"'),
    Command("agent grant", "agent.grant", ("agent", "path"), example="/agent grant test-writer tests/ --mode read-write"),
    Command("agent revoke", "agent.revoke", ("agent", "path"), example="/agent revoke test-writer payments/"),
    Command("agent region", "agent.region", ("agent",),
            example="/agent region reviewer --area 100,200,400,500 --mode read"),
    Command("agent clone", "agent.clone", ("agent",),
            example="/agent clone deepseek --count 2"),
    Command("agent configure", "agent.configure", ("agent",),
            example='/agent configure helper --connection api --provider deepseek --instructions "Only edit tests/"'),
    Command("agent show", "agent.show", ("agent",), example="/agent show test-writer"),
    Command("agent log", "agent.log", ("agent",), example="/agent log test-writer --last 20"),
    # Library
    Command("rank", "library.rank", ("query",), rest=True, example='/rank "retry failed HTTP requests" --k 10'),
    Command("discover", "library.discover", ("query",), rest=True,
            example='/discover "calculate a daily streak" --language python'),
    Command("compose", "library.compose", ("pieces",), rest=True,
            example='/compose "validate an ISBN; retry failed requests; summarise reviews" --language python'),
    Command("insert", "library.insert", ("entry",), example="/insert hf_0412 --into data/"),
    Command("palette", "library.palette", ("category",), example="/palette ui-components"),
    Command("library show", "library.show", ("entry",), example="/library show ramda_ramda:curryN"),
    Command("library", "library.browse", ("query",), rest=True, example='/library chunk --language python'),
    Command("suggest", "library.suggest", ("target",), example="/suggest checkout"),
    Command("save", "library.save", ("block",), example="/save normalize_batch --private"),
    Command("publish", "library.publish", ("entry",), example="/publish mine:slugify@1a2b3c4d --license MIT"),
    Command("cite", "library.cite", ("block",), example="/cite checkout"),
    # Code
    Command("open", "code.open", ("target",), example="/open checkout.ts"),
    Command("diff", "code.diff", ("block",), example="/diff payments --since yesterday"),
    Command("explain", "code.explain", ("target",), example="/explain charge.ts"),
    # Trace: run a test with coverage and colour ran / not-reached lines in the panel
    Command("trace run", "trace.run", ("target",), example="/trace run tests/test_charge.py"),
    Command("trace show", "trace.read", example="/trace show"),
    # Security and health
    Command("scan", "health.scan", ("target",), example="/scan payments/"),
    Command("alerts", "health.alerts", example="/alerts --severity high"),
    Command("health", "health.check", example="/health"),
    Command("monitor", "health.monitor", ("action", "target"), example="/monitor start checkout"),
    # History and Git
    Command("undo", "history.undo", example="/undo"),
    Command("redo", "history.redo", example="/redo"),
    Command("snapshot", "history.snapshot", ("name",), rest=True, example='/snapshot "before refactor"'),
    Command("history", "history.show", ("block",), example="/history payments"),
    Command("git status", "git.status", example="/git status"),
    Command("git sync", "git.sync", choices={"pull": ("direction", "pull"), "push": ("direction", "push")},
            example="/git sync --push"),
    # View
    Command("find", "view.find", ("text",), rest=True, example='/find "stripe"'),
    Command("focus", "view.focus", ("block",), example="/focus payments"),
    Command("layout", "view.layout", ("direction",), example="/layout left-to-right"),
    Command("filter", "view.filter", example="/filter --arrows api"),
    # Whiteboard files (#72): save the board as JSON full of commands, open one, and the exact restore commands
    Command("boards", "board.list", example="/boards"),
    Command("board new", "board.new", ("path",), example="/board new designs/payments"),
    Command("board save", "board.save", ("path",), example="/board save  or  /board save designs/copy"),
    Command("board load", "board.load", ("path",), example="/board load  or  /board load designs/copy.plo"),
    Command("block put", "block.put", ("block",),
            example="/block put auth --kind service --name auth --layer 1 --at 100,80 --size 200x100"),
    Command("arrow put", "arrow.put", arrow=("source", "target"), example="/arrow put checkout -> auth --type api"),
    Command("endpoint put", "endpoint.put", ("endpoint",), example="/endpoint put 'auth:POST /login' --status built"),
    Command("agent put", "agent.put", ("agent",),
            example="/agent put claude --block agent-claude --grants '[{\"path\":\"src\",\"mode\":\"read\"}]'"),
    Command("template put", "template.put", ("template",),
            example="/template put api --blocks '[{\"kind\":\"service\",\"name\":\"api\"}]' --arrows '[]'"),
    Command("layer put", "layer.put", ("number",), example='/layer put 6 --name "Tests" --zoom 90-100 --show note'),
    Command("board", "board.read", example="/board  or  /board --layer 3  or  /board --block payments"),
    # Live view: what agents are working on, API pass/fail, attacks (ops/live.py)
    Command("agent working", "agent.working", ("target", "task"), rest=True,
            example='/agent working src/payments "add refunds"'),
    Command("agent done", "agent.done", ("target",), example="/agent done src/payments"),
    Command("agent activity", "agent.activity", example="/agent activity"),
    Command("traffic", "traffic.record", ("method", "path", "status"), example="/traffic POST /charge 500"),
    Command("api status", "api.status", example="/api status"),
    Command("api explain", "api.explain", ("endpoint",), example="/api explain 'payments:POST /charge' --provider claude"),
    Command("security scan", "security.scan", ("target",), example="/security scan src"),
    Command("security", "security.events", example="/security"),
    # Readable code: summaries one layer up and English line by line (ops/readable.py)
    Command("summary set", "code.summary_set", ("target", "text"), rest=True,
            example='/summary set src/pay.py "Charges a card and retries twice"'),
    Command("summary", "code.summary", ("target",), example="/summary src  or  /summary --provider claude"),
    Command("project describe", "project.describe", ("text",), rest=True,
            example='/project describe "A shop backend: orders, payments and emails"'),
    Command("translate", "code.translate", ("file",), example="/translate src/pay.py --start 1 --end 40"),
    # Whiteboards built for one job (ops/views.py)
    Command("board make", "board.make", ("kind",), example="/board make api  or  /board make frontend --refresh"),
    Command("flow list", "flow.list", ("path",), example="/flow list README.md"),
    Command("flow import", "flow.import", ("path",), example="/flow import README.md --diagram 2"),
    Command("flow make", "flow.make", ("entry",), example="/flow make \"POST /checkout\" --depth 1  or  /flow make charge"),
    Command("task start", "task.start", ("name",), example="/task start \"Train whiteboard model\" --estimate 45m --at ml"),
    Command("task update", "task.update", ("task",), example="/task update \"Train whiteboard model\" --progress 40% --message \"epoch 2 of 3\""),
    Command("task done", "task.done", ("task",), choices={"--failed": ("failed", "true")}, example="/task done \"Train whiteboard model\"  or  --failed"),
    Command("task list", "task.list", example="/task list"),
    Command("plo run", "plo.run", ("text",), rest=True,
            example='/plo run widget progress train "Training" --  or several lines; see backend/whiteboard/plo.py'),
    Command("plo check", "plo.check", ("text",), rest=True, example='/plo check set train value 40'),
    Command("plo show", "plo.show", example="/plo show"),
    Command("widget put", "widget.put", ("widget",),
            example='/widget put train --kind progress --label "Training on GPU" --on recommender --track task:train'),
    Command("widget set", "widget.set", ("widget",), example='/widget set train --value 40 --text "epoch 4 of 10"'),
    Command("widget log", "widget.log", ("widget", "text"), rest=True, example='/widget log build "tests passed"'),
    Command("note", "notes.add", ("text",), rest=True, example='/note "renamed charge() to capture(); callers updated"'),
    Command("notes", "notes.list", (), example="/notes --last 10"),
    Command("planes", "context.show", (), example="/planes"),
    Command("planes save", "context.save", ("text",), rest=True, example="/planes save plc 1 ..."),
    Command("remember", "context.remember", ("text",), rest=True, aliases={"with": "shared_with", "in": "partition"},
            example='/remember "dates are ISO 8601 strings" --in decisions --priority 2'),
    Command("recall", "context.recall", (), example="/recall --last 10"),
    Command("send", "context.send", ("to", "text"), rest=True, example='/send web "the API now has /loans"'),
    Command("plane add", "context.plane", ("name",), example='/plane add research --label "Research drive" --people sam'),
    Command("context new", "context.add", ("name",),
            example='/context new web --plane main --label "The web page" --agents agent-1 --at 300,60'),
    Command("context join", "context.join", ("context", "agent"), example="/context join web agent-1"),
    Command("context trim", "context.trim", ("context",), example="/context trim web --budget 2000"),
    Command("context layout", "context.layout", (), example='/context layout --at \'{"web": [300, 60]}\''),
    Command("context move", "context.move", ("source", "index", "target"), example="/context move web 0 backend+web"),
    Command("context forget", "context.forget", ("source", "index"), example="/context forget web 2"),
    Command("context apart", "context.apart", ("key",), example="/context apart backend+web --keep both"),
    Command("context edit", "context.edit", ("target",), example='/context edit web --label "Web page"'),
    Command("context partition", "context.partition", ("context", "name"),
            example='/context partition web scratch --priority 8 --keep-last 20 --clear-after 2d'),
    Command("widget remove", "widget.remove", ("widget",), example="/widget remove train"),
    Command("widget list", "widget.list", example="/widget list"),
    Command("when put", "when.put", ("when",),
            example='/when put trained --data \'{"if": {"task.train.status": "done"}, "do": "ask reviewer \\"check the eval\\""}\''),
    Command("when remove", "when.remove", ("when",), example="/when remove trained"),
    Command("when check", "when.check", example="/when check"),
    Command("overlay builtin", "overlay.builtin", ("overlay",), example="/overlay builtin leaked_secrets"),
    Command("overlay focus", "overlay.focus", ("overlay",), example="/overlay focus cyber_security  or  /overlay focus --off"),
    Command("base list", "base.list", example="/base list"),
    Command("base use", "base.use", ("base",), example="/base use overview"),
    Command("base put", "base.put", ("base",), example='/base put api --data \'{"label": "The API", "top": "flow", "bottom": "parts"}\''),
    Command("base remove", "base.remove", ("base",), example="/base remove api"),
    Command("setup list", "setup.list", example="/setup list"),
    Command("setup use", "setup.use", ("setup",), example="/setup use security"),
    Command("setup put", "setup.put", ("setup",), example='/setup put ops --data \'{"label": "Ops", "base": "overview", "overlays": ["log_errors"]}\''),
    Command("setup remove", "setup.remove", ("setup",), example="/setup remove ops"),
    Command("setup ask", "setup.ask", example='/setup ask --answers \'{"role": "developer"}\''),
    Command("plo link", "plo.link", ("file",), example="/plo link security.plo"),
    Command("plo unlink", "plo.unlink", ("file",), example="/plo unlink security.plo"),
    Command("plo links", "plo.links", example="/plo links"),
    Command("agent ask", "agent.ask", ("agent", "text"), rest=True,
            example='/agent ask trainer "report progress with /widget set train --value N after each epoch"'),
    Command("pages", "frontend.pages", example="/pages"),
    Command("frontend", "frontend.run", ("action",), example="/frontend start  or  /frontend stop"),
)

BY_PHRASE = {c.phrase: c for c in COMMANDS}


# Input: body (str)
# Output: str
# Processing: Put spaces around each bare "->", so "a->b" reads as three words. One inside quotes is text and one in a --flag is part of its name, so both stay.
# Changed by: Claude Code
# Date: 2026-12-24
def spaced_arrows(body: str) -> str:
    out: list[str] = []
    quote = ""
    start = index = 0  # start: where the current word begins
    while index < len(body):
        char = body[index]
        if char == "\\" and quote != "'":  # the next character is taken as it is
            out.append(body[index:index + 2])
            index += 2
            continue
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char.isspace():
            start = index + 1
        elif body.startswith("->", index) and not body.startswith("--", start):
            out.append(" -> ")
            index += 2
            start = index
            continue
        out.append(char)
        index += 1
    return "".join(out)


# Input: tokens (list[str])
# Output: list[str]
# Processing: Join "payments:POST" "/charge" into one endpoint token.
# Changed by: Claude Code
# Date: 2026-12-24
def normalise(tokens: list[str]) -> list[str]:
    out: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if ENDPOINT_HEAD.match(token) and index + 1 < len(tokens) and tokens[index + 1].startswith("/"):
            out.append(f"{token} {tokens[index + 1]}")
            index += 2
            continue
        out.append(token)
        index += 1
    return out


# Input: tokens (list[str])
# Output: str
# Processing: A plain-English answer for a command that doesn't exist: the closest real commands, and how to see them all.
# Changed by: Claude Code
# Date: 2026-12-16
def unknown_message(tokens: list[str]) -> str:
    import difflib

    first = tokens[0] if tokens else ""
    guess = [c.phrase for c in COMMANDS if c.phrase.split()[0] == first]
    typed = " ".join(tokens[:2]) if guess else first or "(nothing)"  # the word that isn't a command, alone
    if not guess:
        phrases = sorted({c.phrase for c in COMMANDS})
        guess = difflib.get_close_matches(" ".join(tokens[:2]), phrases, n=3, cutoff=0.7) \
            or difflib.get_close_matches(first, sorted({p.split()[0] for p in phrases}), n=3, cutoff=0.7)
    hint = f" Did you mean {' or '.join('/' + g for g in guess[:3])}?" if guess else ""
    return f"There's no /{typed} command.{hint} Type / to see every command."


# Input: text (str), english (bool)
# Output: tuple[str, dict[str, Any]]
# Processing: Parse one command into an operation name and arguments (/sketch, /batch and /plo run|check take every line after them); english reads NAME VALUE after the command's own words as --NAME VALUE (.plo files).
# Changed by: Claude Code
# Date: 2026-12-24
def parse(text: str, english: bool = False) -> tuple[str, dict[str, Any]]:
    stripped = text.strip()
    if not stripped:
        raise OpError("INVALID_COMMAND", "empty command")
    body = stripped[1:] if stripped.startswith("/") else stripped
    first_line, _, remainder = body.partition("\n")
    if first_line.strip().split(" ", 1)[0] == "sketch":
        return "sketch", {"script": [first_line.strip()[len("sketch"):].strip(), *remainder.splitlines()]}
    if first_line.strip().split()[:2] in (["plo", "run"], ["plo", "check"]):  # .plo text spans lines
        head = first_line.strip().split()[1]
        text = "\n".join([first_line.strip()[len("plo " + head):].strip(), *remainder.splitlines()]).strip()
        if text.startswith("--file "):
            return "plo.run", {"file": text[len("--file "):].strip().strip("'\"")}
        if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'" and "\n" not in text:
            try:
                text = shlex.split(text)[0]
            except ValueError:
                pass
        return f"plo.{head}", {"text": text}
    if first_line.strip().split(" ", 1)[0] == "batch":
        lines = [first_line.strip()[len("batch"):].strip(), *remainder.splitlines()]
        return "batch", {"commands": [line.strip() for line in lines if line.strip()]}
    try:
        tokens = normalise(shlex.split(spaced_arrows(body)))
    except ValueError as exc:
        raise OpError("INVALID_COMMAND", f"could not read the command: {exc}") from None
    command = None
    for length in (3, 2, 1):
        phrase = " ".join(tokens[:length])
        if phrase in BY_PHRASE:
            command, tokens = BY_PHRASE[phrase], tokens[length:]
            break
    if command is None:
        raise OpError("UNKNOWN_COMMAND", unknown_message(tokens))
    args: dict[str, Any] = {}
    words: list[str] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.startswith("--") and len(token) > 2:
            name = token[2:].replace("-", "_")
            if name in command.choices:
                key, value = command.choices[name]
                args[key] = value
                index += 1
                continue
            has_value = index + 1 < len(tokens) and not tokens[index + 1].startswith("--")
            value: Any = tokens[index + 1] if has_value else True
            # "--from layer 1" (template create) reads as from_layer=1.
            if name == "from" and value == "layer" and index + 2 < len(tokens):
                args["from_layer"] = tokens[index + 2]
                index += 3
                continue
            if name == "from" and value == "selection":
                index += 2
                continue
            args[command.aliases.get(name, name)] = value
            index += 2 if has_value else 1
        else:
            words.append(token)
            index += 1
    if command.op == "view.zoom" and words[:1] == ["layer"]:
        words = words[1:]
        args["layer"] = words.pop(0) if words else None
    if command.arrow:
        if "->" not in words:  # quoted as a whole: "a -> b"
            words = [part.strip() for word in words for part in re.split("(->)", word, maxsplit=1) if part.strip()]
        if "->" not in words:
            raise OpError("INVALID_COMMAND", f"/{command.phrase} needs FROM -> TO, e.g. {command.example}")
        split = words.index("->")
        left, right = " ".join(words[:split]), " ".join(words[split + 1:])
        args[command.arrow[0]], args[command.arrow[1]] = left, right
        words = []
    names = list(command.positionals)
    for position, name in enumerate(names):
        if not words:
            break
        if command.rest and position == len(names) - 1:
            args[name] = " ".join(words)
            words = []
        else:
            args[name] = words.pop(0)
    while words and english:  # style db fill "#E6F4EA" is /style db --fill "#E6F4EA"
        name = words.pop(0).replace("-", "_")
        if name in command.choices:
            key, value = command.choices[name]
            args[key] = value
            continue
        if not words:
            raise OpError("INVALID_COMMAND", f"{name} needs a value after it; usage: {command.example}")
        args[command.aliases.get(name, name)] = words.pop(0)
    if words:
        raise OpError("INVALID_COMMAND", f"unexpected {words}; usage: {command.example}")
    if command.extras:
        handler = OPERATIONS[command.op].handler if command.op in OPERATIONS else None
        known = set(inspect.signature(handler).parameters) if handler else set()
        extra = {k: v for k, v in args.items() if k not in known}
        if extra:
            args = {k: v for k, v in args.items() if k in known}
            args[command.extras] = extra
    return command.op, args


# Input: none
# Output: str
# Processing: The command reference as a Markdown table.
# Changed by: Claude Code
# Date: 2026-12-12
def markdown() -> str:
    import backend.whiteboard.ops  # noqa: F401  (registers operations)

    rows = ["| Command | Operation | Confirms | What it does | Example |", "|---|---|---|---|---|"]
    for command in COMMANDS:
        spec = OPERATIONS[command.op]
        confirm = "yes" if spec.confirm is True else ("sometimes" if callable(spec.confirm) else "")
        rows.append(f"| `/{command.phrase}` | `{spec.name}` | {confirm} | {spec.summary} "
                    f"| `{command.example.replace('|', '/')}` |")
    return "\n".join(rows)


if __name__ == "__main__":
    if sys.argv[1:] == ["--markdown"]:
        print(markdown())
    else:
        for line in sys.argv[1:] or sys.stdin.read().splitlines():
            print(parse(line))
