"""The secret store and Atlas's secure key box: a key goes to the keychain or a private file, and nowhere else.

No network and no real keys: the keychain is a fake ``security`` script on PATH, the file store a temporary
folder (conftest.py), the provider a scripted reply.
"""

from __future__ import annotations

import json
import logging
import os
import stat
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("flask")

from backend.whiteboard import llm_agent, secret_store
from backend.whiteboard.server import create_app
from whiteboard_helpers import ok, project, searched

KEY = "sk-FAKE-deepseek-0123456789abcdefWXYZ"
CLAUDE_KEY = "sk-ant-api03-FAKEfakeFAKE0123456789-Q7k2"

FAKE_SECURITY = r'''#!{python}
"""A stand-in for macOS `security`: generic passwords in a JSON file; every argv is logged."""
import json, os, shlex, sys
store = os.environ["FAKE_KEYCHAIN_FILE"]
with open(store + ".argv", "a") as log:
    log.write(json.dumps(sys.argv[1:]) + "\n")
if os.environ.get("FAKE_KEYCHAIN_BROKEN"):
    sys.exit(1)
items = json.load(open(store)) if os.path.exists(store) else {{}}
def run(args):
    cmd, rest = args[0], args[1:]
    opts, i = {{}}, 0
    while i < len(rest):
        if rest[i] in ("-s", "-a", "-w", "-l") and i + 1 < len(rest) and not (rest[i] == "-w" and cmd == "find-generic-password"):
            opts[rest[i]] = rest[i + 1]; i += 2
        else:
            opts[rest[i]] = True; i += 1
    name = f"{{opts.get('-s')}}/{{opts.get('-a')}}"
    if cmd == "add-generic-password":
        items[name] = opts["-w"]; json.dump(items, open(store, "w")); return 0
    if cmd == "find-generic-password":
        if name not in items: return 44
        print(items[name]); return 0
    if cmd == "delete-generic-password":
        if name not in items: return 44
        del items[name]; json.dump(items, open(store, "w")); return 0
    return 2
if sys.argv[1:] == ["-i"]:
    code = 0
    for line in sys.stdin:
        if line.strip(): code = run(shlex.split(line)) or code
    sys.exit(0)
sys.exit(run(sys.argv[1:]))
'''


# Input: tmp_path (Path), monkeypatch (pytest.MonkeyPatch), broken (bool)
# Output: Path
# Processing: Put a fake `security` first on PATH and switch the store to the keychain; returns the fake keychain's file.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def fake_keychain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: bool = False) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tool = bin_dir / "security"
    tool.write_text(FAKE_SECURITY.format(python=sys.executable))
    tool.chmod(0o755)
    chain = tmp_path / "keychain.json"
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setenv("FAKE_KEYCHAIN_FILE", str(chain))
    monkeypatch.setenv("PLOVANE_SECRET_BACKEND", "keychain")
    if broken:
        monkeypatch.setenv("FAKE_KEYCHAIN_BROKEN", "1")
    secret_store.forget_cache()
    return chain


# Input: monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: No provider key from the developer's shell, before and after each test.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
@pytest.fixture(autouse=True)
def no_exported_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in secret_store.ENV_NAMES.values():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("PLOVANE_LLM_PROVIDER", raising=False)


# Input: tmp_path (Path)
# Output: None
# Processing: The file store keeps the key in a 600 file inside a 700 folder; status shows only …last 4; the key never goes into os.environ; remove clears it.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_file_store_saves_masks_and_removes(tmp_path: Path) -> None:
    saved = secret_store.save("deepseek", KEY)
    assert saved == {**saved, "provider": "deepseek", "last4": "WXYZ", "masked": "…WXYZ", "where": "file"}
    assert KEY not in json.dumps(saved)
    path = secret_store.file_path()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert json.loads(path.read_text())["deepseek"] == KEY
    assert llm_agent.api_key("deepseek") == KEY and "DEEPSEEK_API_KEY" not in os.environ
    secret_store.forget_cache()
    assert secret_store.get("deepseek") == KEY  # read back from the file, not memory
    listed = json.dumps(secret_store.status(), ensure_ascii=False)
    assert KEY not in listed and "…WXYZ" in listed
    secret_store.remove("deepseek")
    assert secret_store.get("deepseek") is None and "DEEPSEEK_API_KEY" not in os.environ
    assert "deepseek" not in json.loads(path.read_text())
    with pytest.raises(secret_store.SecretError) as bad:
        secret_store.save("claude", "has a space " + KEY)
    assert KEY not in str(bad.value)


# Input: tmp_path (Path), monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: On the keychain the key goes in over stdin (never on a command line), lives only there, is read back after a restart, and is removed from it.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_keychain_store_uses_security_without_argv_leaks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    chain = fake_keychain(tmp_path, monkeypatch)
    saved = secret_store.save("claude", CLAUDE_KEY)
    assert saved["where"] == "keychain" and saved["provider"] == "anthropic"
    assert json.loads(chain.read_text()) == {"Plovane/anthropic": CLAUDE_KEY}
    assert not secret_store.file_path().exists() or "anthropic" not in secret_store.file_path().read_text()
    argv = chain.with_name(chain.name + ".argv").read_text()
    assert CLAUDE_KEY not in argv and '["-i"]' in argv
    secret_store.forget_cache()
    assert llm_agent.api_key("claude") == CLAUDE_KEY and secret_store.status_of("anthropic")["where"] == "keychain"
    assert llm_agent.saved_keys() == {"anthropic": CLAUDE_KEY} and "ANTHROPIC_API_KEY" not in os.environ
    argv_file = chain.with_name(chain.name + ".argv")
    argv_file.write_text("")
    removed = secret_store.remove("anthropic")
    calls = [json.loads(line) for line in argv_file.read_text().splitlines()]
    assert [c[0] for c in calls] == ["delete-generic-password"]  # one call: no read-back for the reply
    assert removed["configured"] is False and json.loads(chain.read_text()) == {}
    assert secret_store.get("anthropic") is None and secret_store.status_of("anthropic")["configured"] is False
    assert len(argv_file.read_text().splitlines()) == 1  # "no key" is cached too


# Input: tmp_path (Path), monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: When the keychain refuses the write, the key falls back to the private file and still works.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_keychain_failure_falls_back_to_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_keychain(tmp_path, monkeypatch, broken=True)
    saved = secret_store.save("openai", KEY)
    assert saved["where"] == "file"
    secret_store.forget_cache()
    assert secret_store.get("openai") == KEY and stat.S_IMODE(secret_store.file_path().stat().st_mode) == 0o600


# Input: tmp_path (Path), monkeypatch (pytest.MonkeyPatch)
# Output: Path
# Processing: A fake home folder holding decoy keys where the real ones would be (~/.plovane/keys.json and ~/.config/plovane/secrets/keys.json), HOME pointed at it and llm_agent.KEYS_PATH back at its default; returns the home.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def decoy_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    for rel in (".plovane/keys.json", ".config/plovane/secrets/keys.json"):
        (home / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / rel).write_text(json.dumps({"anthropic": DECOY, "openai": DECOY, "deepseek": DECOY}))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(llm_agent, "KEYS_PATH", llm_agent.DEFAULT_KEYS_PATH)
    secret_store.forget_cache()
    return home


DECOY = "sk-ant-api03-DECOYrealLookingKey0123456789-Dd00"


# Input: tmp_path (Path), monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: Not isolated, the old keys.json follows PLOVANE_HOME (never the real home's), still works, and removing a key clears it there too.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_old_keys_file_follows_plovane_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    decoy_home(tmp_path, monkeypatch)
    fake_keychain(tmp_path, monkeypatch)  # an empty fake keychain, never the login one
    monkeypatch.delenv("PLOVANE_SECRET_DIR")
    plovane_home = tmp_path / "plovane-home"
    plovane_home.mkdir()
    monkeypatch.setenv("PLOVANE_HOME", str(plovane_home))
    assert not secret_store.isolated() and secret_store.legacy_path() == plovane_home / "keys.json"
    assert secret_store.all_stored() == {}  # the decoy in HOME is not read
    (plovane_home / "keys.json").write_text(json.dumps({"deepseek": KEY}))
    secret_store.forget_cache()
    assert secret_store.get("deepseek") == KEY and secret_store.status_of("deepseek")["where"] == "legacy"
    secret_store.remove("deepseek")
    assert json.loads((plovane_home / "keys.json").read_text()) == {} and secret_store.get("deepseek") is None


# Input: tmp_path (Path), monkeypatch (pytest.MonkeyPatch), override (dict)
# Output: None
# Processing: With PLOVANE_SECRET_DIR or PLOVANE_SECRET_BACKEND=file set, no old keys.json and no keychain is read: a decoy key in HOME stays unseen by the store, the agents, the providers list and the server routes, and starting up exports nothing.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
@pytest.mark.parametrize("override", [{"PLOVANE_SECRET_DIR": "dir"}, {"PLOVANE_SECRET_BACKEND": "file"},
                                      {"PLOVANE_SECRET_DIR": "dir", "PLOVANE_HOME": "ph"}])
def test_isolated_store_never_reads_real_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, override: dict) -> None:
    home = decoy_home(tmp_path, monkeypatch)
    chain = fake_keychain(tmp_path, monkeypatch)
    chain.write_text(json.dumps({f"Plovane/{p}": DECOY for p in secret_store.LABELS}))
    for name in ("PLOVANE_SECRET_DIR", "PLOVANE_SECRET_BACKEND", "PLOVANE_HOME"):
        monkeypatch.delenv(name, raising=False)
    for name, value in override.items():
        monkeypatch.setenv(name, value if name == "PLOVANE_SECRET_BACKEND" else str(tmp_path / value))
    if "PLOVANE_SECRET_DIR" not in override:  # PLOVANE_SECRET_BACKEND=file alone: HOME's file store is the store asked for
        (home / ".config/plovane/secrets/keys.json").unlink()
    secret_store.forget_cache()
    assert secret_store.isolated() and secret_store.backend() == "file" and secret_store.legacy_path() is None
    llm_agent.load_saved_keys()
    assert not any(os.environ.get(n) for n in secret_store.ENV_NAMES.values())
    assert secret_store.all_stored() == {} and all(llm_agent.api_key(p) is None for p in llm_agent.PROVIDERS)
    assert not any(p["configured"] for p in secret_store.status())
    if "PLOVANE_SECRET_DIR" not in override:
        assert secret_store.file_path() == home / ".config/plovane/secrets/keys.json"
    else:
        assert home not in secret_store.file_path().parents
    ws = project(tmp_path / "p", {"src/app.py": "A = 1\n"})
    http = create_app(ws).test_client()
    for route in ("/api/v1/whiteboard/secrets", "/api/v1/whiteboard/providers"):
        text = http.get(route).get_data(as_text=True)
        assert DECOY not in text and DECOY[-4:] not in text, route
    assert not chain.with_name(chain.name + ".argv").exists()  # `security` never ran


# Input: tmp_path (Path)
# Output: None
# Processing: A fresh process, as a scratch server starts: HOME holds a decoy keys.json and PLOVANE_SECRET_DIR is set; after load_saved_keys() no key is found or exported.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_fresh_isolated_process_sees_no_real_keys(tmp_path: Path) -> None:
    import subprocess

    home = tmp_path / "home"
    (home / ".plovane").mkdir(parents=True)
    (home / ".plovane" / "keys.json").write_text(json.dumps({"anthropic": DECOY}))
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY") and not k.startswith(("PLOVANE_SECRET", "PLOVANE_HOME"))}
    env.update(HOME=str(home), PLOVANE_SECRET_DIR=str(tmp_path / "secrets"), PATH="/usr/bin:/bin")
    code = ("import json, os; from backend.whiteboard import llm_agent, secret_store; llm_agent.load_saved_keys(); "
            "print(json.dumps([secret_store.get('anthropic'), os.environ.get('ANTHROPIC_API_KEY'), "
            "str(llm_agent.keys_path()), secret_store.legacy_path()]))")
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60,
                         cwd=Path(__file__).resolve().parents[3])
    assert out.returncode == 0, out.stderr[-800:]
    found, exported, legacy, used = json.loads(out.stdout.strip().splitlines()[-1])
    assert found is None and exported is None and used is None
    assert legacy == str(home / ".plovane" / "keys.json")  # where it would be, but isolated: never read


# Input: monkeypatch (pytest.MonkeyPatch)
# Output: None
# Processing: Atlas's own call gets the saved key passed straight to the provider request (os.environ stays empty); a key saved in the box wins over an exported one.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_atlas_call_gets_the_key_at_call_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from ml.serving import llm

    sent: list[tuple[str, dict]] = []
    monkeypatch.setattr(llm, "_post", lambda url, headers, body: sent.append((url, headers)) or {
        "choices": [{"message": {"content": "ok"}}], "usage": {}})
    ws = project(tmp_path / "p", {"src/app.py": "A = 1\n"})
    ws._llm = None  # the real path, not the test's stand-in model
    secret_store.save("deepseek", KEY)
    monkeypatch.setenv("PLOVANE_LLM_PROVIDER", "deepseek")
    assert ws.llm_result("hi")["text"] == "ok"
    assert sent[-1][1]["authorization"] == f"Bearer {KEY}" and "DEEPSEEK_API_KEY" not in os.environ
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-exported-0000000000000000")
    assert secret_store.get("deepseek") == KEY  # the box's key, saved in this process, wins
    secret_store.forget_cache()
    assert secret_store.get("deepseek") == "sk-exported-0000000000000000"  # a fresh process: exported first


# Input: message (str)
# Output: None
# Processing: Atlas answers setup requests with a card and leaves other prompts alone (no model call either way).
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
@pytest.mark.parametrize("message,kind,provider", [
    ("set up my agents", "choose_provider", None),
    ("Can you setup my AI?", "choose_provider", None),
    ("connect Claude", "secret_box", "anthropic"),
    ("add my OpenAI key", "secret_box", "openai"),
    ("hook up deepseek", "secret_box", "deepseek"),
    ("draw the payment flow", None, None),
    ("add a retry to payments", None, None),
    ("update the user models", None, None),
])
def test_atlas_setup_intent(message: str, kind: str | None, provider: str | None) -> None:
    answer = secret_store.atlas_setup(message)
    if kind is None:
        assert answer == {"intent": None}
        return
    assert answer["intent"] == "setup_agents" and answer["card"]["kind"] == kind
    if provider:
        assert answer["card"]["provider"] == provider
    else:
        assert "never into this chat" in answer["say"] and len(answer["say"]) < 260  # fits a short chat pane
        about = " ".join(f"{row['title']} {row['text']}" for row in answer["card"]["about"])
        assert "Atlas" in about and "Coding agents" in about and "Autopilot" in about
        assert [p["provider"] for p in answer["card"]["providers"]] == ["anthropic", "openai", "deepseek"]


# Input: tmp_path (Path), monkeypatch (pytest.MonkeyPatch), caplog (pytest.LogCaptureFixture)
# Output: None
# Processing: The whole path through the server: Atlas's card, the key saved from the box, then an agent's turn on it. The key is only in the provider request's header: never in a reply, the chat, the log, the board's files or the model's prompt.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_key_never_leaks_into_chat_logs_board_or_prompt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                         caplog: pytest.LogCaptureFixture) -> None:
    from backend.whiteboard.agent_chat import AgentChat

    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("PLOVANE_LLM_PROVIDER", "deepseek")
    ws = project(tmp_path / "p", {"src/app.py": "A = 1\n"})
    ok(ws, "/agent add helper")
    searched(ws, "helper")
    ok(ws, "/agent grant helper . --mode read-write", confirm=True)
    sent: list[tuple[str, dict, dict]] = []

    # Input: url (str), headers (dict), body (dict)
    # Output: dict
    # Processing: Record the provider request and answer like DeepSeek.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def post(url, headers, body):
        sent.append((url, dict(headers), json.loads(json.dumps(body))))
        return {"choices": [{"finish_reason": "stop", "message": {"content": "Done."}}]}

    http = create_app(ws, AgentChat(ws, lock=None, post=post)).test_client()
    replies = []
    card = http.post("/api/v1/whiteboard/atlas/setup", json={"message": "set up my agents"}).get_json()
    assert card["ok"] and card["data"]["card"]["kind"] == "choose_provider"
    box = http.post("/api/v1/whiteboard/atlas/setup", json={"provider": "deepseek"}).get_json()["data"]["card"]
    assert box == {**box, "kind": "secret_box", "provider": "deepseek", "configured": False}
    # An agent cannot read, set or test keys.
    agent = {"X-Plovane-Agent": "helper"}
    assert http.put("/api/v1/whiteboard/secrets/deepseek", json={"key": KEY}, headers=agent).status_code == 403
    saved = http.put("/api/v1/whiteboard/secrets/deepseek", json={"key": KEY})
    replies.append(saved.get_data(as_text=True))
    assert saved.status_code == 200 and saved.get_json()["data"]["masked"] == "…WXYZ"
    listed = http.get("/api/v1/whiteboard/secrets")
    replies.append(listed.get_data(as_text=True))
    assert listed.get_json()["data"]["providers"][2] == {**listed.get_json()["data"]["providers"][2], "configured": True, "last4": "WXYZ"}
    again = http.post("/api/v1/whiteboard/atlas/setup", json={"message": "connect deepseek"})
    replies.append(again.get_data(as_text=True))
    assert again.get_json()["data"]["card"]["masked"] == "…WXYZ"
    replies.append(http.get("/api/v1/whiteboard/providers").get_data(as_text=True))
    # An agent's turn uses the saved key (the environment holds none of the developer's).
    http.post("/api/v1/whiteboard/agents/helper/chat", json={"message": "add payments"})
    for _ in range(300):
        chat = http.get("/api/v1/whiteboard/agents/helper/chat").get_json()["data"]
        if not chat["running"]:
            break
        time.sleep(0.01)
    replies.append(json.dumps(chat))
    assert chat["events"][-1]["text"] == "Done."
    url, headers, body = sent[0]
    assert headers["authorization"] == f"Bearer {KEY}"  # the one place the key goes
    assert KEY not in json.dumps(body)  # not in the system prompt, the messages or the tools
    for reply in replies:
        assert KEY not in reply
    assert KEY not in caplog.text and "…WXYZ" in caplog.text
    for path in (tmp_path / "p").rglob("*"):
        if path.is_file():
            assert KEY not in path.read_text(errors="ignore"), path
    removed = http.delete("/api/v1/whiteboard/secrets/deepseek").get_json()["data"]
    assert removed["configured"] is False and secret_store.get("deepseek") is None


# Input: tmp_path (Path)
# Output: None
# Processing: A pasted key in a message to Atlas is never echoed back: Atlas points to the secure box instead.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_pasted_key_is_not_echoed(tmp_path: Path) -> None:
    answer = secret_store.atlas_setup(f"my key is {CLAUDE_KEY}")
    assert answer["card"]["kind"] == "secret_box" and answer["card"]["provider"] == "anthropic"
    assert CLAUDE_KEY not in json.dumps(answer) and "secure box" in answer["say"]


# Input: tmp_path (Path)
# Output: None
# Processing: The connection test is off unless confirmed; confirmed, it makes one request with the key in a header and reports …last 4; a refused key says so.
# Changed by: Claude Opus 5.5
# Date: 2026-12-22
def test_connection_test_needs_confirmation(tmp_path: Path) -> None:
    (tmp_path / "p").mkdir()
    ws = project(tmp_path / "p")
    app = create_app(ws)
    calls: list[tuple] = []
    answers = [{"data": [{"id": "claude-sonnet-5-5"}]}, {"_http_status": 401, "error": {"message": f"bad key {CLAUDE_KEY}"}}]

    # Input: url (str), headers (dict), body (Any), **options (Any)
    # Output: dict
    # Processing: Record the test request and give the next scripted answer.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-22
    def sender(url, headers, body, **options):
        calls.append((url, dict(headers), body, options))
        return answers.pop(0)

    app.config["plovane_secret_sender"] = sender
    http = app.test_client()
    assert http.put("/api/v1/whiteboard/secrets/claude", json={"key": CLAUDE_KEY}).status_code == 200
    refused = http.post("/api/v1/whiteboard/secrets/claude/test", json={})
    assert refused.status_code == 400 and "confirm" in refused.get_json()["error"]["message"] and calls == []
    good = http.post("/api/v1/whiteboard/secrets/claude/test", json={"confirm": True}).get_json()["data"]
    assert good == {"provider": "anthropic", "ok": True, "message": "Claude accepted the key (…Q7k2)."}
    url, headers, body, options = calls[0]
    assert url.endswith("/v1/models") and headers["x-api-key"] == CLAUDE_KEY and body is None and options["method"] == "GET"
    bad = http.post("/api/v1/whiteboard/secrets/claude/test", json={"confirm": True})
    assert bad.get_json()["data"]["ok"] is False and CLAUDE_KEY not in bad.get_data(as_text=True)
