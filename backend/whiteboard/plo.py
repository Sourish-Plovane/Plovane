"""Plo, the whiteboard language: what a .plo file holds and what Atlas writes.

A .plo file is plain text. It starts with ``plo 2``; ``#`` starts a comment.
Each statement sits on its own line (or after ``;``). There are four kinds:

    /theme dark                        a Plovane command (the leading / may be left out)
    service api; api -> db "reads"     a sketch line: boxes and arrows by name
    block api service "Orders API" at 120,80 size 200x100
                                       a statement: the board, overlays, widgets, logic
    if task.train.status = "failed" { ask trainer "Training failed: read the log and retry" }
                                       logic, run straight away (in /plo run, not in files)

Statements:

    block ID KIND "Name" [layer N] [at X,Y] [size WxH] [parent ID] [path "p"] [symbol "s"]
          [preset P] [status S] [style {json}] [meta {json}]
    arrow ID FROM -> TO [TYPE] [endpoint "svc:GET /x"] [status S] [style {json}] [meta {json}]
    endpoint "svc:GET /x" [status S] [handler "h"] [request {json}] [response {json}] [mock {json}]
             [last-test {json}]
    layer N "Name" zoom A-B [show "kind,kind"]
    agent NAME block ID [grants [json]] [regions [json]]
    check NAME                         put a built-in check (overlay template) on the board
    overlay ID "Label" [by WHO] [channel C] [priority N] [appearance {json}] [style {json}] {
        on arrow if live.fails > 0 { color red; badge "failing" }
        on block {
            if test.status = "failing" { color red }
            elif test.status = "untested" { color orange; message "no tests" }
            else { color green }
        }
    }
    overlay ID data {json}             any other overlay, exactly
    role ID "Label" [level N] [overlays a, b]
    role ID data {json}
    widget KIND ID ["Label"] [on BLOCK] [color C] [value N] [max N] [unit "u"] [state S] [text "t"]
           [icon "i"] [items ["a", "b"]] [pulse] [by WHO] {
        track task "train"             follow a task (value, state, text come from it)
        track agent "builder"          follow an agent (state and what it is doing)
        if task.status = "failed" { color red; text "Training failed" }
        elif percent >= 90 { color green }
    }
    when ID if CONDITION { STATEMENTS }    a reaction: runs once each time CONDITION becomes true
    set WIDGET value 42 text "epoch 3"     change a widget's live value
    set WIDGET item "tests" done           tick a checklist item (todo, doing, done, failed)
    log WIDGET "line"                      add a line to a log widget
    ask AGENT "prompt"                     slip a prompt into an agent's chat (Atlas and people)
    remove widget ID | remove when ID

Conditions: FACT OP VALUE joined by ``and``, ``or``, ``not`` and brackets; OP is one
of = != > >= < <= in contains matches regex, or ``FACT exists``. A bare word on the
right is text. Overlay rules use block and arrow facts (overlay_rules.FACT_HELP);
widgets use their own (value, max, percent, state, text, task.*, agent.*); reactions
and top-level ifs use task.NAME.*, widget.ID.* and agent.NAME.*.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

VERSION = 2
HEADER = f"plo {VERSION}"
CONDITION_OPS = ("=", "!=", ">", ">=", "<", "<=", "in", "contains", "matches", "regex")
WORD_OPS = ("in", "contains", "matches", "regex")
KEYWORDS = ("block", "arrow", "endpoint", "layer", "agent", "check", "overlay", "role", "widget", "when",
            "set", "log", "ask", "remove", "if")
SKETCH_WORDS = ("service", "server", "database", "queue", "external")
RESERVED = ("if", "elif", "else", "and", "or", "not", "true", "false", "null", "exists", "on", "by", "data",
            *WORD_OPS)
WIDGET_KINDS = ("progress", "status", "checklist", "metric", "timer", "log", "note", "highlight")
WIDGET_STATES = ("idle", "working", "waiting", "done", "failed")
ITEM_STATES = ("todo", "doing", "done", "failed")
WIDGET_COLORS = ("red", "orange", "yellow", "green", "teal", "blue", "purple", "gray")
WIDGET_PROPS = ("label", "on", "color", "value", "max", "unit", "state", "text", "icon", "items", "pulse")
"""What a widget statement, a widget's if-branch and ``set`` may change."""
SHOW_KEYS = ("color", "badge", "message")
BARE = re.compile(r"[A-Za-z_@][\w.\-/@]*\Z")
TOKEN = re.compile(r"""
    (?P<space>[ \t\r]+)
  | (?P<comment>\#[^\n]*)
  | (?P<newline>\n)
  | (?P<string>"(?:[^"\\\n]|\\.)*")
  | (?P<arrow>->)
  | (?P<op>==|!=|>=|<=|=|>|<)
  | (?P<punct>[{}\[\](),;])
  | (?P<number>-?\d+(?:\.\d+)?(?![\w.\-/@]))
  | (?P<word>[A-Za-z0-9_@][\w.\-/@]*)
  | (?P<other>\S)
""", re.VERBOSE)


class PloError(ValueError):
    """Text that does not follow the language; the message names the line and what to write instead."""

    # Input: message (str), line (int)
    # Output: None
    # Processing: Keep the message with its line number in front.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def __init__(self, message: str, line: int = 0) -> None:
        super().__init__(f"line {line}: {message}" if line else message)
        self.line = line
        self.plain = message


@dataclass
class Token:
    kind: str
    text: str
    line: int
    start: int
    end: int

    # Input: none
    # Output: Any
    # Processing: The token's value: a string decoded, a number as int or float, anything else as its text.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def value(self) -> Any:
        if self.kind == "string":
            return json.loads(self.text)
        if self.kind == "number":
            number = float(self.text)
            return int(number) if number.is_integer() and "." not in self.text else number
        return self.text


@dataclass
class Statement:
    """One thing to run: an operation and its arguments, or an if with branches of statements."""

    line: int
    op: str
    args: dict[str, Any] = field(default_factory=dict)
    source: str = ""
    branches: list[tuple[dict[str, Any] | None, list[Statement]]] = field(default_factory=list)


# -- Reading ------------------------------------------------------------------

class Lexer:
    """Tokens pulled one at a time, so a statement can also take raw JSON or the rest of a line."""

    # Input: text (str)
    # Output: None
    # Processing: Start at the beginning of the text.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0
        self.line = 1
        self.ahead: Token | None = None

    # Input: none
    # Output: Token
    # Processing: The next token without taking it (spaces and comments skipped; newlines are tokens).
    # Changed by: Claude Code
    # Date: 2026-12-14
    def peek(self) -> Token:
        if self.ahead is None:
            self.ahead = self.scan()
        return self.ahead

    # Input: none
    # Output: Token
    # Processing: Take the next token.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def next(self) -> Token:
        token = self.peek()
        self.ahead = None
        return token

    # Input: none
    # Output: Token
    # Processing: Read one token from the text, counting lines.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def scan(self) -> Token:
        while self.pos < len(self.text):
            match = TOKEN.match(self.text, self.pos)
            if match is None:
                raise PloError(f"cannot read {self.text[self.pos:self.pos + 20]!r}", self.line)
            kind, start = match.lastgroup or "", self.pos
            self.pos = match.end()
            if kind in ("space", "comment"):
                continue
            token = Token(kind, match.group(), self.line, start, self.pos)
            if kind == "newline":
                self.line += 1
            return token
        return Token("end", "", self.line, self.pos, self.pos)

    # Input: none
    # Output: None
    # Processing: Skip newlines and ; between statements.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def gaps(self) -> None:
        while self.peek().kind == "newline" or self.peek().text == ";":
            self.next()

    # Input: none
    # Output: Any
    # Processing: A JSON value starting at the next token ({...} or [...]), read whole.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def json(self) -> Any:
        start = self.peek().start
        self.ahead = None
        try:
            value, end = json.JSONDecoder().raw_decode(self.text, start)
        except ValueError as exc:
            raise PloError(f"bad JSON ({exc})", self.line) from None
        self.line += self.text.count("\n", start, end)
        self.pos = end
        return value

    # Input: in_body (bool)
    # Output: tuple[str, int]
    # Processing: The raw rest of the statement from the next token: to the end of the line, or (in a body) to an unquoted } as well. Returns the text and its line.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def raw(self, in_body: bool) -> tuple[str, int]:
        start, line = self.peek().start, self.peek().line
        self.ahead = None
        pos, quoted = start, ""
        while pos < len(self.text):
            char = self.text[pos]
            if quoted:
                if char == "\\":
                    pos += 1
                elif char == quoted:
                    quoted = ""
            elif char in "\"'":
                quoted = char
            elif char == "\n" or (in_body and char == "}"):
                break
            pos += 1
        self.pos = pos
        return self.text[start:pos].strip(), line

    # Input: in_body (bool)
    # Output: str
    # Processing: The raw words of the next statement, without taking them, to decide what kind of statement it is.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def look_raw(self, in_body: bool) -> str:
        saved = (self.pos, self.line, self.ahead)
        text, _ = self.raw(in_body)
        self.pos, self.line, self.ahead = saved
        return text

    # Input: none
    # Output: str
    # Processing: The source of a { ... } body (without the braces), matching nested braces outside quotes.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def body_source(self) -> str:
        opening = self.expect("{")
        depth, pos, quoted = 1, opening.end, False
        while pos < len(self.text):
            char = self.text[pos]
            if quoted:
                if char == "\\":
                    pos += 1
                elif char == '"':
                    quoted = False
            elif char == '"':
                quoted = True
            elif char == "#":
                while pos < len(self.text) and self.text[pos] != "\n":
                    pos += 1
                continue
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    break
            pos += 1
        if depth:
            raise PloError("a { is never closed", opening.line)
        source = self.text[opening.end:pos]
        self.line += source.count("\n")
        self.pos = pos + 1
        return source

    # Input: text (str)
    # Output: Token
    # Processing: Take the next token, which must be this text.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def expect(self, text: str) -> Token:
        token = self.next()
        if token.text != text:
            raise PloError(f"expected {text!r}, found {token.text or 'the end'!r}", token.line)
        return token

    # Input: what (str)
    # Output: str
    # Processing: Take a name: a word, number or quoted text.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def name(self, what: str) -> str:
        token = self.next()
        if token.kind not in ("word", "number", "string"):
            raise PloError(f"expected {what}, found {token.text or 'the end'!r}", token.line)
        return str(token.value())

    # Input: none
    # Output: bool
    # Processing: Whether the statement has ended (newline, ;, } or the end of the text).
    # Changed by: Claude Code
    # Date: 2026-12-14
    def ended(self) -> bool:
        token = self.peek()
        return token.kind in ("newline", "end") or token.text in (";", "}")


# Input: lx (Lexer), objects (bool)
# Output: Any
# Processing: One literal value: text, number, true/false/null, a [list], a bare word (as text), or (where objects are allowed, as in checklist items) a {json object}.
# Changed by: Claude Code
# Date: 2026-12-14
def literal(lx: Lexer, objects: bool = False) -> Any:
    token = lx.peek()
    if token.text == "{" and objects:  # an object, e.g. a checklist item {"text": "tests", "state": "done"}
        return lx.json()
    if token.text == "[":
        lx.next()
        values = []
        while True:
            while lx.peek().kind == "newline":
                lx.next()
            if lx.peek().text == "]":
                lx.next()
                return values
            values.append(literal(lx, objects))
            while lx.peek().kind == "newline":
                lx.next()
            if lx.peek().text == ",":
                lx.next()
    lx.next()
    if token.kind == "word":
        return {"true": True, "false": False, "null": None}.get(token.text, token.text)
    if token.kind in ("string", "number"):
        return token.value()
    raise PloError(f"expected a value, found {token.text or 'the end'!r}", token.line)


# Input: lx (Lexer)
# Output: dict[str, Any]
# Processing: A condition (or / and / not / brackets / FACT OP VALUE) as the rule engine's JSON condition.
# Changed by: Claude Code
# Date: 2026-12-14
def condition(lx: Lexer) -> dict[str, Any]:
    parts = [conjunction(lx)]
    while lx.peek().text == "or":
        lx.next()
        parts.append(conjunction(lx))
    return parts[0] if len(parts) == 1 else {"any": parts}


# Input: lx (Lexer)
# Output: dict[str, Any]
# Processing: Conditions joined by "and".
# Changed by: Claude Code
# Date: 2026-12-14
def conjunction(lx: Lexer) -> dict[str, Any]:
    parts = [negation(lx)]
    while lx.peek().text == "and":
        lx.next()
        parts.append(negation(lx))
    if len(parts) == 1:
        return parts[0]
    keys = [k for part in parts for k in part]
    if all(len(part) == 1 for part in parts) and len(set(keys)) == len(keys) and not {"all", "any", "not"} & set(keys):
        return {k: v for part in parts for k, v in part.items()}  # a = 1 and b = 2 is {"a": 1, "b": 2}
    return {"all": parts}


# Input: lx (Lexer)
# Output: dict[str, Any]
# Processing: "not" before a condition, a bracketed condition, or one comparison.
# Changed by: Claude Code
# Date: 2026-12-14
def negation(lx: Lexer) -> dict[str, Any]:
    token = lx.peek()
    if token.text == "not":
        lx.next()
        return {"not": negation(lx)}
    if token.text == "true":  # always
        lx.next()
        return {}
    if token.text == "(":
        lx.next()
        inner = condition(lx)
        lx.expect(")")
        return inner
    if token.kind != "word" or token.text in RESERVED:
        raise PloError(f"a condition starts with a fact such as live.fails or task.status, found {token.text!r}",
                       token.line)
    lx.next()
    fact = token.text.lower()
    if not re.fullmatch(r"[a-z0-9_]+(\.[a-z0-9_]+)*", fact):
        raise PloError(f"{token.text!r} is not a fact name (lowercase words joined by dots)", token.line)
    op = lx.peek()
    if op.text == "exists":
        lx.next()
        return {fact: {"exists": True}}
    if op.kind == "op" or op.text in WORD_OPS:
        lx.next()
        name = "=" if op.text == "==" else op.text
        value = literal(lx)
        if name == "in" and not isinstance(value, list):
            raise PloError("'in' takes a list, e.g. state in [working, waiting]", op.line)
        return {fact: value} if name == "=" and not isinstance(value, (dict, list)) else {fact: {name: value}}
    return {fact: True}  # a bare fact means it is true


# Input: value (Any)
# Output: str
# Processing: A value as language text: quoted text, a number, true/false/null or a [list].
# Changed by: Claude Code
# Date: 2026-12-14
def lit(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() and not isinstance(value, float) else repr(value)
    if isinstance(value, list):
        return "[" + ", ".join(lit(v) for v in value) + "]"
    if isinstance(value, dict):
        return json.dumps(value, separators=(", ", ": "), ensure_ascii=False)
    return json.dumps(str(value), ensure_ascii=False)


# Input: cond (dict[str, Any]), inside (str)
# Output: str
# Processing: A JSON condition back as language text; inside says what joins it, so brackets go only where needed.
# Changed by: Claude Code
# Date: 2026-12-14
def condition_text(cond: dict[str, Any], inside: str = "") -> str:
    parts: list[str] = []
    for key, value in cond.items():
        if key == "all":
            parts += [condition_text(c, "and") for c in value]
        elif key == "any":
            text = " or ".join(condition_text(c, "or") for c in value)
            parts.append(f"({text})" if inside in ("and", "not") or len(cond) > 1 else text)
        elif key == "not":
            inner = next(iter(value.items())) if isinstance(value, dict) and len(value) == 1 else None
            if inner and inner[0] not in ("all", "any", "not") and not isinstance(inner[1], (dict, list)) \
                    and inner[1] is not True:
                parts.append(f"{inner[0]} != {lit(inner[1])}")  # not x = y reads as x != y
            else:
                parts.append("not " + condition_text(value, "not"))
        elif isinstance(value, dict):
            op, operand = next(iter(value.items()))
            if op == "exists":
                parts.append(f"{key} exists" if operand else f"not {key} exists")
            else:
                parts.append(f"{key} {op} {lit(operand)}")
        elif value is True:
            parts.append(key)
        else:
            parts.append(f"{key} = {lit(value)}")
    text = " and ".join(parts) if parts else "true"
    return f"({text})" if inside == "not" and len(parts) > 1 else text


# Input: lx (Lexer), allowed (tuple)
# Output: dict[str, Any]
# Processing: Settings inside { } after an if (color red; badge "x"; ...), keeping only allowed names.
# Changed by: Claude Code
# Date: 2026-12-14
def settings(lx: Lexer, allowed: tuple[str, ...]) -> dict[str, Any]:
    lx.expect("{")
    return settings_body(lx, allowed)


# Input: lx (Lexer), allowed (tuple)
# Output: dict[str, Any]
# Processing: Settings up to the closing } (the { already taken).
# Changed by: Claude Code
# Date: 2026-12-14
def settings_body(lx: Lexer, allowed: tuple[str, ...]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    while True:
        lx.gaps()
        token = lx.next()
        if token.text == "}":
            return found
        if token.text not in allowed:
            raise PloError(f"{token.text!r} cannot be set here; use {', '.join(allowed)}", token.line)
        found[token.text] = True if token.text == "pulse" and lx.ended() else literal(lx)


# Input: lx (Lexer), allowed (tuple)
# Output: list[dict[str, Any]]
# Processing: An if / elif / else chain as rules; each branch's condition also says the earlier ones did not hold.
# Changed by: Claude Code
# Date: 2026-12-14
def chain(lx: Lexer, allowed: tuple[str, ...]) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    earlier: list[dict[str, Any]] = []
    lx.expect("if")
    while True:
        cond = condition(lx)
        values = settings(lx, allowed)
        rules.append({"if": cond if not earlier else {"all": [{"not": c} for c in earlier] + [cond]},
                      "set": values})
        earlier.append(cond)
        if following(lx) in ("elif", "else"):
            lx.gaps()
        if lx.peek().text == "elif":
            lx.next()
            continue
        if lx.peek().text == "else":
            lx.next()
            values = settings(lx, allowed)
            rules.append({"if": {"not": earlier[0]} if len(earlier) == 1 else {"not": {"any": earlier}},
                          "set": values})
        return rules


# Input: lx (Lexer)
# Output: str
# Processing: The first word after any newlines, without taking anything.
# Changed by: Claude Code
# Date: 2026-12-14
def following(lx: Lexer) -> str:
    saved = (lx.pos, lx.line, lx.ahead)
    lx.gaps()
    word = lx.peek().text
    lx.pos, lx.line, lx.ahead = saved
    return word


# Input: lx (Lexer), props (dict[str, str])
# Output: dict[str, Any]
# Processing: NAME VALUE pairs to the end of the statement (or a { body }); props maps each name to its type: text, word, number, pair, size, json, flag.
# Changed by: Claude Code
# Date: 2026-12-14
def properties(lx: Lexer, props: dict[str, str]) -> dict[str, Any]:
    found: dict[str, Any] = {}
    while not lx.ended() and lx.peek().text != "{":
        token = lx.next()
        name = token.text
        kind = props.get(name)
        if kind is None:
            raise PloError(f"unexpected {name!r}; this statement takes {', '.join(props)}", token.line)
        key = name.replace("-", "_")
        if kind == "flag":
            found[key] = True
        elif kind == "json":
            if lx.peek().text not in ("{", "["):
                raise PloError(f"{name} takes JSON, e.g. {name} {{\"color\": \"red\"}}", token.line)
            found[key] = lx.json()
        elif kind == "pair":
            x = literal(lx)
            lx.expect(",")
            found[key] = f"{x},{literal(lx)}"
        elif kind == "list":
            first = literal(lx, objects=True)
            values = first if isinstance(first, list) else [first]
            while lx.peek().text == ",":
                lx.next()
                values.append(literal(lx, objects=True))
            found[key] = values
        else:
            found[key] = literal(lx)
    return found


# -- Statements -----------------------------------------------------------------

BLOCK_PROPS = {"layer": "number", "at": "pair", "size": "word", "parent": "word", "path": "text",
               "symbol": "text", "preset": "word", "status": "word", "style": "json", "meta": "json"}
ARROW_PROPS = {"endpoint": "text", "status": "word", "style": "json", "meta": "json"}
ENDPOINT_PROPS = {"status": "word", "handler": "text", "request": "json", "response": "json", "mock": "json",
                  "last-test": "json"}
OVERLAY_PROPS = {"by": "word", "channel": "word", "priority": "number", "appearance": "json", "style": "json"}
WIDGET_FLAGS = {"on": "word", "color": "word", "value": "number", "max": "number", "unit": "text",
                "state": "word", "text": "text", "icon": "text", "items": "list", "pulse": "flag", "by": "word"}


# Input: lx (Lexer), line (int)
# Output: Statement
# Processing: block ID KIND "Name" [props] as /block put.
# Changed by: Claude Code
# Date: 2026-12-14
def block_statement(lx: Lexer, line: int) -> Statement:
    args: dict[str, Any] = {"block": lx.name("a block id"), "kind": lx.name("a block kind"),
                            "name": lx.name("a block name")}
    args.update(properties(lx, BLOCK_PROPS))
    args.setdefault("layer", 1)
    return Statement(line, "block.put", args)


# Input: lx (Lexer), line (int)
# Output: Statement
# Processing: arrow ID FROM -> TO [TYPE] [props] as /arrow put.
# Changed by: Claude Code
# Date: 2026-12-14
def arrow_statement(lx: Lexer, line: int) -> Statement:
    from backend.whiteboard.model import ARROW_TYPES

    args: dict[str, Any] = {"id": lx.name("an arrow id"), "source": lx.name("the block it starts at")}
    lx.expect("->")
    args["target"] = lx.name("the block it ends at")
    if lx.peek().text in ARROW_TYPES:
        args["type"] = lx.next().text
    args.update(properties(lx, ARROW_PROPS))
    return Statement(line, "arrow.put", args)


# Input: lx (Lexer), line (int)
# Output: Statement
# Processing: overlay ID "Label" [props] { on ... } as a rule overlay, or overlay ID data {json} as it is.
# Changed by: Claude Code
# Date: 2026-12-14
def overlay_statement(lx: Lexer, line: int) -> Statement:
    oid = lx.name("an overlay id")
    if lx.peek().text == "data":
        lx.next()
        return Statement(line, "overlay.put", {"overlay": oid, "data": lx.json()})
    label = lx.name("the overlay's label in quotes")
    props = properties(lx, OVERLAY_PROPS)
    rules: list[dict[str, Any]] = []
    lx.expect("{")
    while True:
        lx.gaps()
        token = lx.next()
        if token.text == "}":
            break
        if token.text != "on" or lx.peek().text not in ("block", "arrow"):
            raise PloError("inside an overlay, each rule starts with 'on block' or 'on arrow'", token.line)
        target = lx.next().text
        if lx.peek().text == "if":
            branch = chain(lx, SHOW_KEYS)
        else:  # on arrow { if ... elif ... else ... }  or  on arrow { color gray }  (always)
            lx.expect("{")
            lx.gaps()
            if lx.peek().text == "if":
                branch = chain(lx, SHOW_KEYS)
                lx.gaps()
                lx.expect("}")
            else:
                branch = [{"if": {}, "set": settings_body(lx, SHOW_KEYS)}]
        rules += [{"on": target, "if": r["if"], "show": r["set"]} for r in branch]
    data = {"label": label, "rules": rules, **{k: v for k, v in props.items() if k != "by"}}
    if "by" in props:  # a saved overlay: restore it exactly as its author left it
        who = str(props["by"])
        return Statement(line, "overlay.put", {"overlay": oid, "data": {
            "source": "custom", "created_by": "user" if who == "user" else "ai", "author": who,
            "channel": data.pop("channel", "arrows" if all(r["on"] == "arrow" for r in rules) else "badge"),
            "priority": data.pop("priority", 50), "style": data.pop("style", {}),
            "appearance": data.pop("appearance", {"1": "count", "2": "count", "3": "mark", "4": "mark",
                                                  "5": "detail"}),
            **data}})
    return Statement(line, "overlay.rule", {"overlay": oid, "data": data})


# Input: lx (Lexer), line (int)
# Output: Statement
# Processing: role ID "Label" [level N] [overlays a, b] or role ID data {json}, as /role put.
# Changed by: Claude Code
# Date: 2026-12-14
def role_statement(lx: Lexer, line: int) -> Statement:
    rid = lx.name("a role id")
    if lx.peek().text == "data":
        lx.next()
        return Statement(line, "role.put", {"role": rid, "data": lx.json()})
    data: dict[str, Any] = {"label": lx.name("the role's label in quotes")}
    props = properties(lx, {"level": "number", "overlays": "list"})
    data["overlays"] = props.get("overlays", [])
    if "level" in props:
        data["default_level"] = props["level"]
    return Statement(line, "role.put", {"role": rid, "data": data})


# Input: lx (Lexer), line (int)
# Output: Statement
# Processing: widget KIND ID ["Label"] [props] [{ track ...; props; if ... }] as /widget put.
# Changed by: Claude Code
# Date: 2026-12-14
def widget_statement(lx: Lexer, line: int) -> Statement:
    kind = lx.name("a widget kind")
    if kind not in WIDGET_KINDS:
        raise PloError(f"{kind!r} is not a widget kind; use one of {', '.join(WIDGET_KINDS)}", line)
    wid = lx.name("a widget id")
    spec: dict[str, Any] = {"kind": kind}
    if lx.peek().kind == "string":
        spec["label"] = lx.next().value()
    spec.update(properties(lx, WIDGET_FLAGS))
    rules: list[dict[str, Any]] = []
    if lx.peek().text == "{":
        lx.next()
        while True:
            lx.gaps()
            token = lx.peek()
            if token.text == "}":
                lx.next()
                break
            if token.text == "track":
                lx.next()
                source = lx.name("task or agent")
                if source not in ("task", "agent"):
                    raise PloError("track takes task NAME or agent NAME", token.line)
                spec["track"] = {"kind": source, "name": lx.name(f"the {source}'s name")}
            elif token.text == "if":
                rules += chain(lx, WIDGET_PROPS)
            else:
                if token.text not in WIDGET_FLAGS:
                    raise PloError(f"{token.text!r} is not a widget setting; use track, if, "
                                   f"or {', '.join(WIDGET_FLAGS)}", token.line)
                spec.update(properties(lx, WIDGET_FLAGS))
    if rules:
        spec["rules"] = rules
    return Statement(line, "widget.put", {"widget": wid, "data": spec})


# Input: lx (Lexer), line (int)
# Output: Statement
# Processing: set WIDGET NAME VALUE ... (or set WIDGET item "x" STATE) as /widget set.
# Changed by: Claude Code
# Date: 2026-12-14
def set_statement(lx: Lexer, line: int) -> Statement:
    wid = lx.name("a widget id")
    if lx.peek().text == "item":
        lx.next()
        item = lx.name("the item's text")
        state = lx.name("todo, doing, done or failed") if not lx.ended() else "done"
        return Statement(line, "widget.set", {"widget": wid, "item": item, "item_state": state})
    values = properties(lx, {k: v for k, v in WIDGET_FLAGS.items() if k not in ("by",)})
    if not values:
        raise PloError("set takes what to change, e.g. set train value 40 text \"epoch 4\"", line)
    return Statement(line, "widget.set", {"widget": wid, **values})


# Input: lx (Lexer), in_body (bool)
# Output: Statement | None
# Processing: One statement of any kind, or None at the end of a body or of the text.
# Changed by: Claude Code
# Date: 2026-12-14
def statement(lx: Lexer, in_body: bool) -> Statement | None:
    from backend.whiteboard.commands import BY_PHRASE, parse as parse_command
    from backend.whiteboard.registry import OpError

    lx.gaps()
    token = lx.peek()
    if token.kind == "end" or (in_body and token.text == "}"):
        return None
    line = token.line
    raw = lx.look_raw(in_body)
    words = raw.lstrip("/").split()
    first = words[0] if words else ""
    is_phrase = any(" ".join(words[:n]) in BY_PHRASE for n in (1, 2, 3))
    if first == "widget" and words[1:2] and words[1] in WIDGET_KINDS:
        is_phrase = False  # "widget log build" is a log widget, not /widget log
    if raw.startswith("/") or is_phrase or (first not in KEYWORDS and "->" not in raw
                                             and first not in SKETCH_WORDS):
        text, line = lx.raw(in_body)
        try:
            op, args = parse_command(text)
        except OpError as exc:
            raise PloError(exc.message, line) from None
        return Statement(line, op, args, text)
    if first not in KEYWORDS:  # a sketch line: service api; api -> db "reads"
        text, line = lx.raw(in_body)
        return Statement(line, "sketch", {"script": [text]}, text)
    lx.next()
    if first == "block":
        return block_statement(lx, line)
    if first == "arrow":
        return arrow_statement(lx, line)
    if first == "endpoint":
        args = {"endpoint": lx.name("an endpoint like \"api:GET /orders\"")}
        args.update(properties(lx, ENDPOINT_PROPS))
        return Statement(line, "endpoint.put", args)
    if first == "layer":
        args = {"number": lx.name("a layer number"), "name": lx.name("the layer's name")}
        args.update(properties(lx, {"zoom": "word", "show": "text"}))
        return Statement(line, "layer.put", args)
    if first == "agent":
        args = {"agent": lx.name("an agent name")}
        args.update(properties(lx, {"block": "word", "grants": "json", "regions": "json"}))
        return Statement(line, "agent.put", args)
    if first == "check":
        return Statement(line, "overlay.builtin", {"overlay": lx.name("a built-in check")})
    if first == "overlay":
        return overlay_statement(lx, line)
    if first == "role":
        return role_statement(lx, line)
    if first == "widget":
        return widget_statement(lx, line)
    if first == "set":
        return set_statement(lx, line)
    if first == "log":
        return Statement(line, "widget.log", {"widget": lx.name("a widget id"), "text": lx.name("the line")})
    if first == "ask":
        return Statement(line, "agent.ask", {"agent": lx.name("an agent"), "text": lx.name("the prompt")})
    if first == "remove":
        what = lx.name("widget or when")
        if what not in ("widget", "when"):
            raise PloError("remove takes widget ID or when ID (overlays: overlay remove ID)", line)
        return Statement(line, f"{what}.remove", {what: lx.name(f"the {what}'s id")})
    if first == "when":
        wid = lx.name("an id for this reaction")
        lx.expect("if")
        cond = condition(lx)
        source = lx.body_source()
        parse(source, header=False, start_line=line)  # check it now, not when it fires
        return Statement(line, "when.put", {"when": wid, "data": {"if": cond, "do": dedent(source)}})
    # if: run now
    branches: list[tuple[dict[str, Any] | None, list[Statement]]] = []
    while True:
        cond = condition(lx)
        branches.append((cond, body(lx)))
        nxt = following(lx)
        if nxt not in ("elif", "else"):
            break
        lx.gaps()
        if lx.next().text == "else":
            branches.append((None, body(lx)))
            break
    return Statement(line, "plo.if", {}, branches=branches)


# Input: text (str)
# Output: str
# Processing: A body's source with its common indent removed and blank edges trimmed.
# Changed by: Claude Code
# Date: 2026-12-14
def dedent(text: str) -> str:
    import textwrap

    return textwrap.dedent(text.strip("\n")).strip()


# Input: lx (Lexer)
# Output: list[Statement]
# Processing: The statements of one { } body.
# Changed by: Claude Code
# Date: 2026-12-14
def body(lx: Lexer) -> list[Statement]:
    lx.expect("{")
    found: list[Statement] = []
    while True:
        item = statement(lx, True)
        if item is None:
            lx.expect("}")
            return found
        found.append(item)


# Input: text (str), header (bool), start_line (int)
# Output: list[Statement]
# Processing: Read .plo text into statements (a file must start with "plo 2"); next sketch lines join into one sketch.
# Changed by: Claude Code
# Date: 2026-12-14
def parse(text: str, *, header: bool = True, start_line: int = 0) -> list[Statement]:
    if not isinstance(text, str):
        raise PloError("a .plo file is text")
    if text.lstrip().startswith("{"):
        raise PloError("this is a .plo file from before Plovane's language (JSON); open it with this Plovane's "
                       "'plo upgrade' to convert it, or write it again as text starting with 'plo 2'")
    lx = Lexer(text)
    lx.line += start_line
    if header:
        lx.gaps()
        first = lx.next()
        if first.text != "plo":
            raise PloError("a .plo file starts with 'plo 2'", first.line)
        version = lx.next()
        if version.kind != "number" or int(float(version.text)) > VERSION:
            raise PloError(f"this file is plo {version.text}; this Plovane reads up to plo {VERSION}, so update "
                           "Plovane first", version.line)
    found: list[Statement] = []
    while True:
        item = statement(lx, False)
        if item is None:
            break
        if item.op == "sketch" and found and found[-1].op == "sketch" and found[-1].line == item.line - 1:
            found[-1].args["script"] += item.args["script"]
            found[-1].line = item.line
        else:
            found.append(item)
    return found


# -- Writing ------------------------------------------------------------------

# Input: value (Any), after (str)
# Output: str
# Processing: A name as language text: bare when it reads back the same, quoted otherwise (also when, after the statement's first word, it would read as a command, as "block info" does).
# Changed by: Claude Code
# Date: 2026-12-14
def word(value: Any, after: str = "") -> str:
    from backend.whiteboard.commands import BY_PHRASE

    text = str(value)
    clash = after and any(" ".join([after, *text.split()[:1], *rest]) in BY_PHRASE for rest in ([], ["x"]))
    if BARE.fullmatch(text) and text not in RESERVED and not clash:  # keywords only matter first on a line
        return text
    return json.dumps(text, ensure_ascii=False)


# Input: value (Any)
# Output: str
# Processing: A number as short text (200, not 200.0).
# Changed by: Claude Code
# Date: 2026-12-14
def num(value: Any) -> str:
    number = float(value)
    return str(int(number)) if number.is_integer() else repr(number)


# Input: value (Any)
# Output: str
# Processing: JSON data on one line.
# Changed by: Claude Code
# Date: 2026-12-14
def jtext(value: Any) -> str:
    return json.dumps(value, separators=(", ", ": "), sort_keys=True, ensure_ascii=False)


# Input: values (dict[str, Any])
# Output: str
# Processing: Settings inside { } (color red; badge "x").
# Changed by: Claude Code
# Date: 2026-12-14
def settings_text(values: dict[str, Any]) -> str:
    return "; ".join(k if (k == "pulse" and v is True) else f"{k} {word(v) if k in ('color', 'state', 'on') else lit(v)}"
                     for k, v in values.items())


# Input: rules (list[dict[str, Any]]), key (str)
# Output: list[dict[str, Any]]
# Processing: Rules regrouped into the if / elif / else chains chain() wrote: each group has its target ("on") and its parts as (if|elif|else, condition, settings).
# Changed by: Claude Code
# Date: 2026-12-14
def chains(rules: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    groups: list[dict[str, Any]] = []
    for rule in rules:
        cond, values, target = rule.get("if") or {}, rule[key], rule.get("on")
        last = groups[-1] if groups else None
        if last and last["on"] == target and last["parts"][-1][0] != "else" and last["parts"][0][1]:
            earlier = last["earlier"]
            parts = cond.get("all") if list(cond) == ["all"] else None
            if parts and len(parts) == len(earlier) + 1 and parts[:-1] == [{"not": e} for e in earlier]:
                last["parts"].append(("elif", parts[-1], values))
                earlier.append(parts[-1])
                continue
            if cond == ({"not": earlier[0]} if len(earlier) == 1 else {"not": {"any": earlier}}):
                last["parts"].append(("else", {}, values))
                continue
        groups.append({"on": target, "parts": [("if", cond, values)], "earlier": [cond]})
    return groups


# Input: parts (list[tuple]), indent (str)
# Output: list[str]
# Processing: One chain's parts as if / elif / else lines.
# Changed by: Claude Code
# Date: 2026-12-14
def chain_lines(parts: list[tuple[str, dict[str, Any], dict[str, Any]]], indent: str) -> list[str]:
    return [f"{indent}{'else' if kind == 'else' else f'{kind} {condition_text(cond)}'} {{ {settings_text(values)} }}"
            for kind, cond, values in parts]


# Input: oid (str), spec (dict[str, Any])
# Output: list[str]
# Processing: A rule overlay as an overlay { on ... } statement; anything else as overlay ID data {json}.
# Changed by: Claude Code
# Date: 2026-12-14
def overlay_text(oid: str, spec: dict[str, Any]) -> list[str]:
    plain_keys = {"label", "source", "created_by", "author", "channel", "priority", "appearance", "style", "rules"}
    rules = spec.get("rules")
    if spec.get("source") != "custom" or not rules or set(spec) - plain_keys or not spec.get("author"):
        return [f"overlay {word(oid, 'overlay')} data {jtext(spec)}"]
    head = f"overlay {word(oid, 'overlay')} {lit(spec['label'])} by {word(spec['author'])}"
    only_arrows = all(r["on"] == "arrow" for r in rules)
    if spec.get("channel") != ("arrows" if only_arrows else "badge"):
        head += f" channel {word(spec['channel'])}"
    if spec.get("priority", 50) != 50:
        head += f" priority {num(spec['priority'])}"
    if spec.get("appearance") != {"1": "count", "2": "count", "3": "mark", "4": "mark", "5": "detail"}:
        head += f" appearance {jtext(spec.get('appearance'))}"
    if spec.get("style"):
        head += f" style {jtext(spec['style'])}"
    lines = [head + " {"]
    for group in chains(rules, "show"):
        parts = group["parts"]
        if len(parts) > 1:
            lines += [f"  on {group['on']} {{", *chain_lines(parts, "    "), "  }"]
        elif parts[0][1]:
            lines.append(f"  on {group['on']} if {condition_text(parts[0][1])} {{ {settings_text(parts[0][2])} }}")
        else:
            lines.append(f"  on {group['on']} {{ {settings_text(parts[0][2])} }}")
    return lines + ["}"]


# Input: wid (str), spec (dict[str, Any])
# Output: list[str]
# Processing: A widget definition as a widget statement.
# Changed by: Claude Code
# Date: 2026-12-14
def widget_text(wid: str, spec: dict[str, Any]) -> list[str]:
    head = f"widget {spec['kind']} {word(wid, 'widget')}"
    if spec.get("label"):
        head += f" {lit(spec['label'])}"
    for key in WIDGET_FLAGS:
        if key in spec and key != "label":
            value = spec[key]
            if key == "pulse":
                head += " pulse" if value else ""
            elif key == "items":
                head += " items " + lit([i["text"] if isinstance(i, dict) and i.get("state") == "todo" else i
                                         for i in value])
            elif key in ("on", "color", "state", "by"):
                head += f" {key} {word(value)}"
            else:
                head += f" {key} {lit(value)}"
    inner = []
    if spec.get("track"):
        inner.append(f"  track {spec['track']['kind']} {word(spec['track']['name'])}")
    for group in chains(spec.get("rules", []), "set"):
        inner += chain_lines(group["parts"], "  ")
    return [head + " {", *inner, "}"] if inner else [head]


# Input: board (Board), agents (bool)
# Output: str
# Processing: The board as .plo text, in a fixed order, so the file only changes when the board does.
# Changed by: Claude Code
# Date: 2026-12-14
def render(board: Any, agents: bool = True) -> str:
    from backend.whiteboard.model import DEFAULT_LAYERS, DEFAULT_PRESETS, Layer
    from backend.whiteboard.ops.boardfile import data, parent_first, text
    from backend.whiteboard.overlays import default_overlays, default_roles

    out = [HEADER]

    # Input: title (str), lines (list[str])
    # Output: None
    # Processing: Add a titled section to the file, or nothing when it has no lines.
    # Changed by: Claude Code
    # Date: 2026-12-14
    def section(title: str, lines: list[str]) -> None:
        if lines:
            out.extend(["", f"# {title}", *lines])

    view = board.view
    settings_lines = []
    if view.get("theme", "light") != "light":
        settings_lines.append(f"theme {view['theme']}")
    grid = view.get("grid") or {}
    if grid and (grid.get("size") != 20 or grid.get("snap") is not True):
        settings_lines.append(f"grid {num(grid.get('size', 20))} --snap {'on' if grid.get('snap') else 'off'}")
    if view.get("about"):
        settings_lines.append(f"project describe {text(view['about'])}")
    defaults = {n: Layer(n, name, lo, hi, list(shows)) for n, name, lo, hi, shows in DEFAULT_LAYERS}
    for n, layer in sorted(board.layers.items()):
        if defaults.get(n) != layer:
            show = f" show {lit(','.join(layer.shows))}" if layer.shows else ""
            settings_lines.append(f"layer {n} {lit(layer.name)} zoom {num(layer.zoom_min)}-{num(layer.zoom_max)}{show}")
    settings_lines += [f"layer remove {n}" for n in sorted(defaults) if n not in board.layers]
    for name, style in sorted(board.presets.items()):
        if DEFAULT_PRESETS.get(name) != style and style:
            flags = " ".join(f"--{key.replace('_', '-')} {text(num(v) if isinstance(v, (int, float)) else v)}"
                             for key, v in sorted(style.items()))
            settings_lines.append(f"preset define {text(name)} {flags}")
    for name, template in sorted(board.templates.items()):
        if not template.builtin:
            line = f"template put {text(name)}"
            if template.description:
                line += f" --description {text(template.description)}"
            settings_lines.append(line + f" --blocks {data(template.blocks)} --arrows {data(template.arrows)}")
    section("Board", settings_lines)

    stock = default_overlays()
    depth: dict[str, int] = {}
    for oid in board.overlays:
        seen, current, level = set(), board.overlays[oid].get("parent"), 0
        while current and current in board.overlays and current not in seen:
            seen.add(current)
            current, level = board.overlays[current].get("parent"), level + 1
        depth[oid] = level
    checks, custom = [], []
    unchanged = {oid for oid, spec in board.overlays.items() if stock.get(oid) == spec}
    whole = {g for g in unchanged if stock[g].get("source") == "group"
             and all(c in unchanged for c, cs in stock.items() if cs.get("parent") == g)
             and any(cs.get("parent") == g for cs in stock.values())}
    for oid in sorted(board.overlays, key=lambda o: (depth[o], o)):
        spec = board.overlays[oid]
        if oid in whole or (oid in unchanged and spec.get("parent") not in whole and spec.get("source") != "group"):
            checks.append(f"check {word(oid)}")  # a group brings what is in it; one inside a group brings its group
        elif oid in unchanged and (spec.get("parent") in whole or any(
                board.overlays.get(c, {}).get("parent") == oid for c in board.overlays)):
            continue
        else:
            custom += overlay_text(oid, spec)
    section("Checks (built-in overlays)", checks)
    section("Overlays", custom)
    roles = default_roles()
    role_lines = [f"role remove {word(rid)}" for rid in roles if rid not in board.roles]
    for rid in sorted(board.roles):
        spec = board.roles[rid]
        if roles.get(rid) == spec:
            continue
        if set(spec) <= {"label", "overlays", "default_level"} and "label" in spec:
            line = f"role {word(rid, 'role')} {lit(spec['label'])}"
            if spec.get("default_level") is not None:
                line += f" level {num(spec['default_level'])}"
            if spec.get("overlays"):
                line += " overlays " + ", ".join(word(o) for o in spec["overlays"])
            role_lines.append(line)
        else:
            role_lines.append(f"role {word(rid, 'role')} data {jtext(spec)}")
    section("Roles", role_lines)

    drawing = []
    for b in parent_first(board):
        line = f"block {word(b.id, 'block')} {word(b.kind)} {lit(b.name)} layer {b.layer} at {num(b.x)},{num(b.y)} " \
               f"size {num(b.w)}x{num(b.h)}"
        if b.parent:
            line += f" parent {word(b.parent)}"
        if b.path:
            line += f" path {lit(b.path)}"
        if b.symbol:
            line += f" symbol {lit(b.symbol)}"
        if b.preset:
            line += f" preset {word(b.preset)}"
        if b.status != "built":
            line += f" status {word(b.status)}"
        if b.style:
            line += f" style {jtext(b.style)}"
        if b.meta:
            line += f" meta {jtext(b.meta)}"
        drawing.append(line)
    for e in sorted(board.endpoints.values(), key=lambda e: e.id):
        line = f"endpoint {lit(e.id)}"
        if e.status != "planned":
            line += f" status {word(e.status)}"
        if e.handler:
            line += f" handler {lit(e.handler)}"
        for key in ("request", "response", "mock", "last_test"):
            if getattr(e, key) is not None:
                line += f" {key.replace('_', '-')} {jtext(getattr(e, key))}"
        drawing.append(line)
    for a in sorted(board.arrows.values(), key=lambda a: a.id):
        line = f"arrow {word(a.id, 'arrow')} {word(a.source)} -> {word(a.target)} {a.type}"
        if a.endpoint:
            line += f" endpoint {lit(a.endpoint)}"
        if a.status != "built":
            line += f" status {word(a.status)}"
        if a.style:
            line += f" style {jtext(a.style)}"
        if a.meta:
            line += f" meta {jtext(a.meta)}"
        drawing.append(line)
    section("Drawing", drawing)

    widget_lines: list[str] = []
    for wid in sorted(getattr(board, "widgets", {}) or {}):
        widget_lines += widget_text(wid, board.widgets[wid])
    section("Widgets", widget_lines)
    reaction_lines: list[str] = []
    for rid in sorted(getattr(board, "reactions", {}) or {}):
        spec = board.reactions[rid]
        reaction_lines.append(f"when {word(rid, 'when')} if {condition_text(spec['if'])} {{")
        reaction_lines += ["  " + line for line in spec["do"].splitlines()]
        reaction_lines.append("}")
    section("Reactions", reaction_lines)

    if agents:
        agent_lines = []
        for agent in sorted(board.agents.values(), key=lambda a: a.name):
            line = f"agent {word(agent.name, 'agent')} block {word(agent.block)}"
            if agent.grants:
                line += f" grants {jtext(agent.grants)}"
            if agent.regions:
                line += f" regions {jtext(agent.regions)}"
            agent_lines.append(line)
        section("Agents", agent_lines)
    return "\n".join(out) + "\n"


# -- Converting files from before the language -----------------------------------

# Input: old (str)
# Output: str
# Processing: A JSON whiteboard file from before the language as plo text: its command lines, minus removals of built-in overlays (boards no longer start with them).
# Changed by: Claude Code
# Date: 2026-12-14
def upgrade_text(old: str) -> str:
    from backend.whiteboard.overlays import default_overlays

    content = json.loads(old)
    if not isinstance(content, dict) or not isinstance(content.get("commands"), list):
        raise PloError("not a JSON whiteboard file (it has no \"commands\" list)")
    stock = default_overlays()
    lines = [HEADER, f"# converted from the JSON whiteboard file (version {content.get('version', 1)})"]
    for command in content["commands"]:
        words = str(command).split()
        if words[:2] == ["/overlay", "remove"] and len(words) > 2 and words[2].strip("'\"") in stock:
            continue
        lines.append(str(command))
    return "\n".join(lines) + "\n"


# Input: argv (list[str] | None)
# Output: int
# Processing: python -m backend.whiteboard.plo upgrade FILE... : convert JSON .plo files in place, keeping each original in the project's .plovane/plo-v1/ folder.
# Changed by: Claude Code
# Date: 2026-12-14
def main(argv: list[str] | None = None) -> int:
    import sys
    from pathlib import Path

    args = sys.argv[1:] if argv is None else argv
    if not args or args[0] != "upgrade" or len(args) < 2:
        print("usage: python -m backend.whiteboard.plo upgrade FILE.plo [FILE.plo ...]")
        return 2
    status = 0
    for name in args[1:]:
        path = Path(name).resolve()
        old = path.read_text(encoding="utf-8")
        if not old.lstrip().startswith("{"):
            print(f"{name}: already plo text")
            continue
        try:
            new = upgrade_text(old)
        except (PloError, ValueError) as exc:
            print(f"{name}: {exc}")
            status = 1
            continue
        root = next((p for p in [path.parent, *path.parents] if (p / ".plovane").is_dir()), path.parent)
        keep = root / ".plovane" / "plo-v1" / path.relative_to(root)
        keep.parent.mkdir(parents=True, exist_ok=True)
        keep.write_text(old, encoding="utf-8")
        path.write_text(new, encoding="utf-8")
        print(f"{name}: converted (the original is in {keep})")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
