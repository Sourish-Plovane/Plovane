"""The secret store: where the AI providers' API keys live, and the only place agents read them from.

A key typed into the secure key box (frontend/whiteboard/secret-box.js) is sent once, to
``PUT /api/v1/whiteboard/secrets/<provider>`` on this local server, and lands here:

    macOS       the login keychain: service "Plovane", account = provider (``security``)
    elsewhere   a private file (mode 600, folder 700): $PLOVANE_SECRET_DIR or <config>/secrets/keys.json
    fallback    the file too, when the keychain refuses the write

It never goes into the chat transcript, the board files, a model prompt, a log line or any reply: replies
and logs name the provider and the last four characters only. Reading order for a provider:
a key saved through the box in this process, then the exported environment variable (ANTHROPIC_API_KEY...),
then the keychain, then the file, then the old ``keys.json`` written by earlier versions ($PLOVANE_HOME/keys.json,
else ~/.plovane/keys.json; read only, removing a key clears it there too, and never read by an isolated store).

Keys are never copied into ``os.environ``: every caller asks ``get()`` and hands the key to the provider client
for that one request, so a key typed into the box cannot leak into child processes or a stray library call.

Atlas, the whiteboard AI, hands the person the key box when asked to set up agents
(``atlas_setup``): it explains the agents, asks which provider, then the app shows the box.
A test of a saved key is off by default and needs an explicit ``confirm`` (it is a real request).

Environment, for tests and unusual setups:
    PLOVANE_SECRET_BACKEND   "keychain" or "file" (default: the file when PLOVANE_SECRET_DIR is set, else the
                             keychain on macOS when ``security`` exists)
    PLOVANE_SECRET_DIR       the file store's folder (default: $PLOVANE_HOME/secrets, or ~/.config/plovane/secrets)
    Either PLOVANE_SECRET_DIR or PLOVANE_SECRET_BACKEND=file makes the store *isolated*: the old keys.json is
    never read, so a test or scratch server cannot pick up the person's real keys.
    PLOVANE_KEYCHAIN         a keychain file to use instead of the login keychain
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("plovane.secrets")

SERVICE = "Plovane"
LABELS = {"anthropic": "Claude", "openai": "OpenAI", "deepseek": "DeepSeek"}
TOOL_LABELS = {"github": "GitHub"}
"""Tokens for tools (not AI providers): kept in the same stores, never listed with the AI keys."""
ENV_NAMES = {"anthropic": "ANTHROPIC_API_KEY", "deepseek": "DEEPSEEK_API_KEY", "openai": "OPENAI_API_KEY"}
KEY_HINTS = {"anthropic": "Starts with sk-ant-. Make one at console.anthropic.com → API keys.",
             "openai": "Starts with sk-. Make one at platform.openai.com → API keys.",
             "deepseek": "Starts with sk-. Make one at platform.deepseek.com → API keys."}
KEY_CHARS = re.compile(r"^[A-Za-z0-9._~+/=:-]{8,400}$")
"""What a key may contain: no spaces or quotes, so it can never break out of the keychain command."""
_lock = threading.RLock()
_cache: dict[str, tuple[str, str] | None] = {}
"""provider -> (key, where), or None for "no key stored", so a turn or a list does not run ``security`` each
time; set by save and remove, cleared by forget_cache."""
_chosen: set[str] = set()
"""Providers whose key was saved through the box in this process: that key wins over an exported one."""


class SecretError(ValueError):
    """A key or provider the store will not take; the message never contains the key."""


# Input: provider (str)
# Output: str
# Processing: The canonical provider name ("claude" -> "anthropic"), or SecretError for one that takes no key here.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def canonical(provider: str) -> str:
    name = {"claude": "anthropic", "gpt": "openai", "chatgpt": "openai"}.get((provider or "").strip().lower(),
                                                                         (provider or "").strip().lower())
    if name not in LABELS:
        raise SecretError("provider must be one of claude, openai, deepseek")
    return name


# Input: key (str)
# Output: str
# Processing: The key as people may see it: an ellipsis and its last four characters.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def masked(key: str) -> str:
    return f"…{key[-4:]}" if key else ""


# Input: none
# Output: str
# Processing: Which store new keys go to: PLOVANE_SECRET_BACKEND, else the file when PLOVANE_SECRET_DIR is set, else the keychain on macOS when `security` is on PATH, else the file.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def backend() -> str:
    chosen = os.environ.get("PLOVANE_SECRET_BACKEND", "").strip().lower()
    if chosen in ("keychain", "file"):
        return chosen
    if os.environ.get("PLOVANE_SECRET_DIR"):
        return "file"
    return "keychain" if sys.platform == "darwin" and shutil.which("security") else "file"


# Input: none
# Output: bool
# Processing: Whether the store is isolated (PLOVANE_SECRET_DIR set or PLOVANE_SECRET_BACKEND=file): then the old keys.json is never read.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def isolated() -> bool:
    return bool(os.environ.get("PLOVANE_SECRET_DIR")) or \
        os.environ.get("PLOVANE_SECRET_BACKEND", "").strip().lower() == "file"


# Input: none
# Output: Path
# Processing: The file store: $PLOVANE_SECRET_DIR/keys.json, else secrets/keys.json in the app's config folder (PLOVANE_HOME or ~/.config/plovane).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def file_path() -> Path:
    home = os.environ.get("PLOVANE_HOME") or str(Path.home() / ".config" / "plovane")
    folder = os.environ.get("PLOVANE_SECRET_DIR") or str(Path(home) / "secrets")
    return Path(folder) / "keys.json"


# Input: none
# Output: Path | None
# Processing: The old keys file written by earlier versions (llm_agent.keys_path(), which follows PLOVANE_HOME), or None when the store is isolated.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def legacy_path() -> Path | None:
    if isolated():
        return None
    from backend.whiteboard import llm_agent

    return llm_agent.keys_path()


# Input: path (Path | None)
# Output: dict[str, str]
# Processing: A keys file's {provider: key}, or {} when there is no path or it is missing or unreadable.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def _read_file(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in raw.items() if isinstance(v, str) and v} if isinstance(raw, dict) else {}


# Input: path (Path), keys (dict[str, str])
# Output: None
# Processing: Write a keys file readable only by this user (folder 700, file 600, created that way so it is never briefly open to others).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def _write_file(path: Path, keys: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(keys, handle)
    os.chmod(temp, 0o600)
    os.replace(temp, path)


# Input: args (list[str]), stdin (str | None)
# Output: subprocess.CompletedProcess | None
# Processing: Run `security` with the arguments (and the PLOVANE_KEYCHAIN file last, when set); None when it cannot run.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def _security(args: list[str], stdin: str | None = None) -> subprocess.CompletedProcess | None:
    tool = shutil.which("security")
    if not tool:
        return None
    chain = os.environ.get("PLOVANE_KEYCHAIN")
    try:
        return subprocess.run([tool, *args, *([chain] if chain and stdin is None else [])], input=stdin,
                              capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None


# Input: provider (str)
# Output: str | None
# Processing: The provider's key from the keychain, or None.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def _keychain_get(provider: str) -> str | None:
    done = _security(["find-generic-password", "-s", SERVICE, "-a", provider, "-w"])
    if done is None or done.returncode != 0:
        return None
    return done.stdout.strip() or None


# Input: provider (str), key (str)
# Output: bool
# Processing: Save the key in the keychain through `security -i` (the key goes over stdin, never on a command line other processes can see) and read it back; True when it is there.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def _keychain_set(provider: str, key: str) -> bool:
    chain = os.environ.get("PLOVANE_KEYCHAIN")
    label = f"{LABELS[provider]} API key" if provider in LABELS else f"{TOOL_LABELS[provider]} token"
    line = f'add-generic-password -U -s "{SERVICE}" -a "{provider}" -l "{SERVICE} {label}" -w "{key}"'
    if chain:
        line += f' "{chain}"'
    done = _security(["-i"], stdin=line + "\n")
    return done is not None and done.returncode == 0 and _keychain_get(provider) == key


# Input: provider (str)
# Output: None
# Processing: Remove the provider's key from the keychain with one `security` call, if it is there.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def _keychain_delete(provider: str) -> None:
    _security(["delete-generic-password", "-s", SERVICE, "-a", provider])


# Input: provider (str)
# Output: tuple[str, str] | None
# Processing: The stored key and where it came from (keychain, file, legacy), without the environment; the answer (found or not) is cached until the next save, remove or forget_cache.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def stored(provider: str) -> tuple[str, str] | None:
    provider = canonical(provider)
    with _lock:
        if provider in _cache:
            return _cache[provider]
        found: tuple[str, str] | None = None
        if backend() == "keychain":
            key = _keychain_get(provider)
            if key:
                found = (key, "keychain")
        for path, where in ((file_path(), "file"), (legacy_path(), "legacy")):
            key = None if found else _read_file(path).get(provider)
            if key:
                found = (key, where)
        _cache[provider] = found
        return found


# Input: provider (str)
# Output: str | None
# Processing: The key an agent uses for a provider: one saved through the box in this process, else the exported environment variable, else the stored key. Every agent reads keys through here and passes them to the provider client for one call; nothing is put in os.environ.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def get(provider: str) -> str | None:
    provider = canonical(provider)
    if provider in _chosen:
        found = stored(provider)
        if found:
            return found[0]
    exported = os.environ.get(ENV_NAMES[provider])
    if exported:
        return exported
    found = stored(provider)
    return found[0] if found else None


# Input: none
# Output: dict[str, str]
# Processing: Every stored key by provider (not the environment), for loading at server start.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def all_stored() -> dict[str, str]:
    out = {}
    for provider in LABELS:
        found = stored(provider)
        if found:
            out[provider] = found[0]
    return out


# Input: provider (str), key (str)
# Output: dict[str, Any]
# Processing: Save (or replace) a provider's key: keychain first on macOS, the private file when that fails or elsewhere; get() returns it in this process at once (over an exported one), without touching os.environ. Returns the provider, its label, the masked key and where it went, never the key.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def save(provider: str, key: str) -> dict[str, Any]:
    provider = canonical(provider)
    key = (key or "").strip()
    if not KEY_CHARS.match(key):
        raise SecretError("that does not look like an API key: paste the whole key, with no spaces")
    with _lock:
        where = "keychain" if backend() == "keychain" and _keychain_set(provider, key) else "file"
        if where == "file":
            keys = _read_file(file_path())
            keys[provider] = key
            _write_file(file_path(), keys)
        else:
            _drop_from_file(file_path(), provider)  # one copy only: the keychain's
        _cache[provider] = (key, where)
        _chosen.add(provider)  # the box wins over an exported key, through get() only
    log.info("API key saved for %s (%s) in the %s store", LABELS[provider], masked(key), where)
    return {"provider": provider, "label": LABELS[provider], "configured": True, "last4": key[-4:],
            "masked": masked(key), "where": where}


# Input: path (Path), provider (str)
# Output: bool
# Processing: Remove one provider from a keys file; True when it was there.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def _drop_from_file(path: Path, provider: str) -> bool:
    keys = _read_file(path)
    if provider not in keys:
        return False
    del keys[provider]
    _write_file(path, keys)
    return True


# Input: provider (str)
# Output: dict[str, Any]
# Processing: Remove a provider's key from every store (one `security` delete for the keychain, the file, the old keys file unless isolated) and cache "no key", so the reply needs no second keychain call. An exported key is left alone.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def remove(provider: str) -> dict[str, Any]:
    provider = canonical(provider)
    with _lock:
        if backend() == "keychain":
            _keychain_delete(provider)
        _drop_from_file(file_path(), provider)
        legacy = legacy_path()
        if legacy is not None:
            _drop_from_file(legacy, provider)
        _cache[provider] = None
        _chosen.discard(provider)
    log.info("API key removed for %s", LABELS[provider])
    return status_of(provider)


# Input: name (str)
# Output: str
# Processing: A tool's name ("github"), or SecretError for one this store does not keep.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def tool_name(name: str) -> str:
    name = (name or "").strip().lower()
    if name not in TOOL_LABELS:
        raise SecretError("tool must be one of " + ", ".join(TOOL_LABELS))
    return name


# Input: name (str)
# Output: str | None
# Processing: A tool's stored token (keychain, else the private file), cached like the AI keys; never the environment.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def tool_token(name: str) -> str | None:
    name = tool_name(name)
    with _lock:
        if name not in _cache:
            found = None
            if backend() == "keychain":
                key = _keychain_get(name)
                found = (key, "keychain") if key else None
            if not found:
                key = _read_file(file_path()).get(name)
                found = (key, "file") if key else None
            _cache[name] = found
        found = _cache[name]
    return found[0] if found else None


# Input: name (str), key (str)
# Output: dict[str, Any]
# Processing: Save a tool's token (keychain first on macOS, else the private file); returns where, never the token.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def save_tool_token(name: str, key: str) -> dict[str, Any]:
    name = tool_name(name)
    key = (key or "").strip()
    if not KEY_CHARS.match(key):
        raise SecretError("that does not look like a token: paste the whole token, with no spaces")
    with _lock:
        where = "keychain" if backend() == "keychain" and _keychain_set(name, key) else "file"
        if where == "file":
            keys = _read_file(file_path())
            keys[name] = key
            _write_file(file_path(), keys)
        else:
            _drop_from_file(file_path(), name)
        _cache[name] = (key, where)
    log.info("%s token saved (%s) in the %s store", TOOL_LABELS[name], masked(key), where)
    return {"tool": name, "masked": masked(key), "where": where}


# Input: name (str)
# Output: None
# Processing: Remove a tool's token from every store.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def remove_tool_token(name: str) -> None:
    name = tool_name(name)
    with _lock:
        if backend() == "keychain":
            _keychain_delete(name)
        _drop_from_file(file_path(), name)
        _cache[name] = None
    log.info("%s token removed", TOOL_LABELS[name])


# Input: none
# Output: None
# Processing: Forget the in-memory copies (tests, or after the store was changed outside this process).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def forget_cache() -> None:
    with _lock:
        _cache.clear()
        _chosen.clear()


# Input: provider (str)
# Output: dict[str, Any]
# Processing: One provider's state for the app: configured, the masked key, where it lives; never the key.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def status_of(provider: str) -> dict[str, Any]:
    provider = canonical(provider)
    found = stored(provider)
    exported = os.environ.get(ENV_NAMES[provider])
    if exported and (not found or found[0] != exported) and provider not in _chosen:
        key, where = exported, "environment"
    elif found:
        key, where = found
    else:
        key, where = "", ""
    return {"provider": provider, "label": LABELS[provider], "configured": bool(key), "last4": key[-4:] if key else "",
            "masked": masked(key), "where": where, "hint": KEY_HINTS[provider], "removable": where != "environment"}


# Input: none
# Output: list[dict[str, Any]]
# Processing: Every provider's state, Claude first.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def status() -> list[dict[str, Any]]:
    return [status_of(p) for p in ("anthropic", "openai", "deepseek")]


# Input: text (str), key (str)
# Output: str
# Processing: Text with any copy of the key replaced by its masked form, for error messages that echo a request.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def scrub(text: str, key: str) -> str:
    return text.replace(key, masked(key)) if key else text


# Input: provider (str), confirm (bool), sender (Callable | None)
# Output: dict[str, Any]
# Processing: Check a saved key with one request to the provider's model list, only when the person confirmed it (it is a real call to the provider); the reply says whether the key works, never the key.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_connection(provider: str, *, confirm: bool = False, sender: Callable[..., dict[str, Any]] | None = None) -> dict[str, Any]:
    provider = canonical(provider)
    if confirm is not True:
        raise SecretError("a connection test sends a real request to the provider: confirm it to run it")
    key = get(provider)
    if not key:
        raise SecretError(f"no {LABELS[provider]} key saved yet")
    from backend.whiteboard import llm_agent

    send = sender or llm_agent.http_json
    base = llm_agent.base_url(provider)
    if provider == "anthropic":
        reply = send(f"{base}/v1/models", {"x-api-key": key, "anthropic-version": "2023-06-01"}, None, method="GET", timeout=20)
    else:
        reply = send(f"{base}/models", {"authorization": f"Bearer {key}"}, None, method="GET", timeout=20)
    status_code = reply.get("_http_status") if isinstance(reply, dict) else None
    works = isinstance(reply, dict) and not status_code and reply.get("type") != "error"
    if works:
        message = f"{LABELS[provider]} accepted the key ({masked(key)})."
    elif status_code in (401, 403):
        message = f"{LABELS[provider]} refused the key ({masked(key)}). Check it and replace it."
    else:
        message = scrub(f"{LABELS[provider]} did not answer as expected (HTTP {status_code or '?'}). Try again later.", key)
    log.info("connection test for %s: %s", LABELS[provider], "ok" if works else f"failed ({status_code})")
    return {"provider": provider, "ok": works, "message": message}


# ---------------------------------------------------------------- Atlas: "set up my agents" ----

SETUP_A = re.compile(r"\b(set ?up|configure|connect|hook up)\b.{0,30}\b(agents?|ai|llms?|claude|anthropic|openai|chatgpt|gpt|"
                     r"deepseek|providers?|api[ -]?keys?|keys?)\b", re.I)
SETUP_B = re.compile(r"\b(add|enter|change|replace|update|remove|delete|paste|save|rotate)\b.{0,20}\b(api[ -]?keys?|"
                     r"(claude|anthropic|openai|deepseek|gpt) (api )?keys?|keys? for (claude|anthropic|openai|deepseek))\b", re.I)
"""The same two rules as frontend/whiteboard/secret-box.js: "set up my agents", "connect Claude", "add my API key"."""
KEYISH = re.compile(r"\bsk-[A-Za-z0-9_-]{12,}")

ABOUT = [
    {"title": "Atlas (me)", "text": "draws the whiteboard from your code and, with ✦ Autopilot on, plans a task and "
                                    "splits it across agents."},
    {"title": "Coding agents", "text": "you add with /agent add NAME write code, only in the folders you grant them."},
    {"title": "Autopilot workers", "text": "(pilot-1, pilot-2…) are coding agents I start for one big task and keep in step."},
]
"""How the agents work, as rows for the setup card, where it scrolls instead of being cut off in a short chat pane."""
SHORT = ("Your agents think with an AI provider, using your API key. How they work is in the card: pick a provider "
         "and paste its key into the secure box. It goes straight to {where}, never into this chat.")


# Input: text (str)
# Output: bool
# Processing: Whether a message to Atlas asks to set up agents or an AI key ("set up my agents", "connect Claude"), or carries something that looks like a key.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def is_setup_request(text: str) -> bool:
    text = text or ""
    return bool(SETUP_A.search(text) or SETUP_B.search(text) or KEYISH.search(text))


# Input: text (str)
# Output: str | None
# Processing: The provider a message names (claude, openai, deepseek) or its key points to (sk-ant-), or None.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def named_provider(text: str) -> str | None:
    low = (text or "").lower()
    if "sk-ant-" in low:
        return "anthropic"
    for word, provider in (("claude", "anthropic"), ("anthropic", "anthropic"), ("openai", "openai"),
                           ("chatgpt", "openai"), ("gpt", "openai"), ("deepseek", "deepseek")):
        if re.search(rf"\b{word}\b", low):
            return provider
    return None


# Input: message (str), provider (str | None)
# Output: dict[str, Any]
# Processing: Atlas's answer to a setup request, made without a model call: {"intent": None} when it is not one; else a short line for the chat and the card the app shows (choose a provider, with how the agents work, or the secure key box for the provider named or chosen). A key pasted into the message is never echoed: Atlas only says to use the box.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def atlas_setup(message: str = "", provider: str | None = None) -> dict[str, Any]:
    message = message or ""
    if not provider and not is_setup_request(message):
        return {"intent": None}
    where = "your Mac's keychain" if backend() == "keychain" else "a private file only you can read"
    pasted = bool(KEYISH.search(message))
    chosen = canonical(provider) if provider else named_provider(message)
    states = status()
    if pasted:
        say = ("That looks like an API key, so I did not send it anywhere or keep it in the chat. "
               "Paste it into the secure box instead.")
    elif provider:
        say = f"Paste your {LABELS[chosen]} API key into the secure box. It goes straight to {where}."
    else:
        say = SHORT.format(where=where)  # the full explanation is in the card (about), which scrolls
    if chosen:
        state = next(s for s in states if s["provider"] == chosen)
        card = {"kind": "secret_box", "provider": chosen, "label": LABELS[chosen], "hint": KEY_HINTS[chosen],
                "configured": state["configured"], "masked": state["masked"], "where": where}
    else:
        card = {"kind": "choose_provider", "providers": states, "where": where, "about": ABOUT}
    return {"intent": "setup_agents", "say": say, "card": card}


# Input: app (Flask), send (Callable), body (Callable), fail (Callable), person_only (Callable)
# Output: None
# Processing: Add the secret routes to the whiteboard server: list (masked), save/replace, remove, test (confirmed only) and Atlas's setup answer. All but the list are the person's only; no reply or log carries a key.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def register(app: Any, *, send: Callable, body: Callable, fail: Callable, person_only: Callable) -> None:

    # Input: none
    # Output: tuple
    # Processing: Every provider's key state, masked.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.get("/api/v1/whiteboard/secrets")
    def secrets_list():
        return send({"ok": True, "data": {"providers": status(), "store": backend()}, "error": None})

    # Input: provider (str)
    # Output: tuple
    # Processing: Person only: save or replace a provider's key from the secure key box.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.route("/api/v1/whiteboard/secrets/<provider>", methods=["PUT", "POST"])
    def secrets_save(provider: str):
        denied = person_only()
        if denied:
            return denied
        key = body().get("key")
        try:
            saved = save(provider, key if isinstance(key, str) else "")
        except SecretError as exc:
            return fail("INVALID_ARGS", str(exc))
        return send({"ok": True, "data": saved, "error": None})

    # Input: provider (str)
    # Output: tuple
    # Processing: Person only: remove a provider's key.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.delete("/api/v1/whiteboard/secrets/<provider>")
    def secrets_remove(provider: str):
        denied = person_only()
        if denied:
            return denied
        try:
            return send({"ok": True, "data": remove(provider), "error": None})
        except SecretError as exc:
            return fail("INVALID_ARGS", str(exc))

    # Input: provider (str)
    # Output: tuple
    # Processing: Person only: test a saved key, only with {"confirm": true} (a real request to the provider).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/whiteboard/secrets/<provider>/test")
    def secrets_test(provider: str):
        denied = person_only()
        if denied:
            return denied
        try:
            return send({"ok": True, "data": test_connection(provider, confirm=body().get("confirm") is True,
                                                             sender=app.config.get("plovane_secret_sender")), "error": None})
        except SecretError as exc:
            return fail("INVALID_ARGS", str(exc))

    # Input: none
    # Output: tuple
    # Processing: Person only: Atlas's answer to "set up my agents": the explanation and the card to show, or {"intent": null}.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    @app.post("/api/v1/whiteboard/atlas/setup")
    def atlas_setup_route():
        denied = person_only()
        if denied:
            return denied
        raw = body()
        try:
            data = atlas_setup(str(raw.get("message") or ""), raw.get("provider") or None)
        except SecretError as exc:
            return fail("INVALID_ARGS", str(exc))
        return send({"ok": True, "data": data, "error": None})
