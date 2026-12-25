"""The GitHub add-on: status, save (commit and push), pull, branches, connect, the token, and who may use which folder.

Real git runs against a bare repository in a temporary folder standing in for GitHub; GitHub's API is a fake.
Nothing here touches the network or the person's own git settings or keychain.
"""

from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path

import pytest

from backend.whiteboard import github as G
from backend.whiteboard import secret_store
from backend.whiteboard.github import GitHubError, GitHubService
from whiteboard_helpers import project

PERSON = "person-token-for-test"
AUTH = {"Authorization": f"Bearer {PERSON}"}
TOKEN = "ghp_" + "A" * 36
ME = {"login": "octo", "name": "Octo Cat", "avatar_url": "", "html_url": "https://github.com/octo",
      "noreply": "1+octo@users.noreply.github.com"}


# Input: monkeypatch, tmp_path
# Output: None
# Processing: Every test: no global or system git config, and a private file secret store.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("PLOVANE_SECRET_BACKEND", "file")
    monkeypatch.setenv("PLOVANE_SECRET_DIR", str(tmp_path / "secrets"))
    secret_store.forget_cache()
    yield
    secret_store.forget_cache()


# Input: cwd (Path), args (str...)
# Output: str
# Processing: Run git for the test's own set-up and return its output.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", *args], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout.strip()


# Input: tmp_path (Path), name (str)
# Output: tuple[Path, Path]
# Processing: A repo with one commit on main, and a bare repo it pushes to (the stand-in for GitHub).
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def repo_with_remote(tmp_path: Path, name: str = "app") -> tuple[Path, Path]:
    remote = tmp_path / f"{name}-remote.git"
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(remote))
    root = tmp_path / name
    root.mkdir()
    (root / "main.py").write_text("print('hi')\n")
    git(root, "init", "--quiet", "--initial-branch=main")
    git(root, "add", "-A")
    git(root, "commit", "--quiet", "-m", "start")
    git(root, "remote", "add", "origin", str(remote))
    git(root, "push", "--quiet", "-u", "origin", "main")
    return root, remote


class FakeAPI:
    """GitHub's API, remembered in memory."""

    made: list[dict] = []

    # Input: token (str)
    # Output: None
    # Processing: Accept only the test token.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def __init__(self, token: str) -> None:
        self.token = token

    # Input: none
    # Output: dict
    # Processing: The account, or UNAUTHENTICATED for a wrong token.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def me(self) -> dict:
        if self.token != TOKEN:
            raise GitHubError("UNAUTHENTICATED", "GitHub did not accept the token")
        return dict(ME)

    # Input: name (str), private (bool), description (str)
    # Output: dict
    # Processing: Record the new repo; a second one with the same name is a CONFLICT.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def create_repo(self, name: str, private: bool, description: str = "") -> dict:
        if any(r["name"] == name for r in FakeAPI.made):
            raise GitHubError("CONFLICT", "you already have a repository with that name on GitHub")
        FakeAPI.made.append({"name": name, "private": private})
        return {"full_name": f"octo/{name}", "html_url": f"https://github.com/octo/{name}",
                "clone_url": f"https://github.com/octo/{name}.git", "private": private}


# Input: tmp_path (Path), token (str | None)
# Output: GitHubService
# Processing: The service with the fake API, pushing "GitHub" repos to bare repos under tmp_path.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def service(tmp_path: Path, token: str | None = TOKEN) -> GitHubService:
    FakeAPI.made = []
    svc = GitHubService(lambda: token, api_fn=FakeAPI)

    # Input: full_name (str)
    # Output: str
    # Processing: A fresh bare repository standing in for github.com/<full_name>.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def remote_for(full_name: str) -> str:
        bare = tmp_path / "gh" / f"{full_name}.git"
        if not bare.exists():
            bare.parent.mkdir(parents=True, exist_ok=True)
            git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(bare))
        return str(bare)

    svc.remote_for = remote_for
    return svc


# ---------------------------------------------------------------- pure parts

# Input: none
# Output: None
# Processing: Remote URLs lose their credentials; GitHub links of every form are recognised, others are not.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_urls() -> None:
    assert G.clean_url("https://x-access-token:secret@github.com/o/r.git") == "https://github.com/o/r.git"
    assert G.clean_url("git@github.com:o/r.git") == "git@github.com:o/r.git"
    for url in ("https://github.com/o/r", "https://github.com/o/r.git", "git@github.com:o/r.git",
                "ssh://git@github.com/o/r.git", "https://tok@github.com/o/r.git"):
        assert G.github_repo(url)["full_name"] == "o/r", url
    assert G.github_repo("https://gitlab.com/o/r") is None
    assert G.github_repo("https://github.com/o") is None


# ---------------------------------------------------------------- git work

# Input: tmp_path (Path)
# Output: None
# Processing: Status of a plain folder, then of a repo: branch, branches, changes, ahead/behind, last commit, remote.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_status(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    assert G.Git(plain).status() == {"repo": False}
    root, _ = repo_with_remote(tmp_path)
    (root / "main.py").write_text("print('changed')\n")
    (root / "new.txt").write_text("new\n")
    st = G.Git(root).status()
    assert st["branch"] == "main" and st["branches"] == ["main"] and st["upstream"] == "origin/main"
    assert (st["ahead"], st["behind"], st["changed"]) == (0, 0, 2)
    assert {c["path"]: c["state"] for c in st["changes"]} == {"main.py": "changed", "new.txt": "added"}
    assert st["last_commit"]["subject"] == "start" and st["remote"]["github"] is None
    git(root, "remote", "set-url", "origin", "https://user:pw@github.com/octo/app.git")
    remote = G.Git(root).status()["remote"]
    assert remote["url"] == "https://github.com/octo/app.git" and remote["github"]["full_name"] == "octo/app"


# Input: tmp_path (Path)
# Output: None
# Processing: Save commits every change and pushes the branch; the remote then has the commit.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_save_commits_and_pushes(tmp_path: Path) -> None:
    root, remote = repo_with_remote(tmp_path)
    (root / "main.py").write_text("print('v2')\n")
    done = service(tmp_path).save(root, "Version two")
    assert done["pushed"] is True and done["committed"]
    assert git(remote, "log", "-1", "--format=%s", "main") == "Version two"
    assert git(remote, "log", "-1", "--format=%ae", "main") == ME["noreply"]  # no git identity: GitHub's no-reply
    assert G.Git(root).status()["changed"] == 0
    again = service(tmp_path).save(root, "")
    assert again["committed"] is None and again["pushed"] is True


# Input: tmp_path (Path)
# Output: None
# Processing: Save refuses secret files and key-like text, unstages them and commits nothing; .env.example is fine.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_save_refuses_secrets(tmp_path: Path) -> None:
    root, remote = repo_with_remote(tmp_path)
    before = git(remote, "rev-parse", "main")
    (root / ".env").write_text("PASSWORD=hunter2\n")
    (root / "config.py").write_text("KEY = 'sk-ant-" + "x" * 30 + "'\n")
    (root / ".env.example").write_text("PASSWORD=\n")
    with pytest.raises(GitHubError) as err:
        service(tmp_path).save(root, "oops")
    assert err.value.code == "SECRETS"
    assert {f["path"] for f in err.value.detail["files"]} == {".env", "config.py"}
    assert git(remote, "rev-parse", "main") == before
    assert git(root, "diff", "--cached", "--name-only") == ".env.example"  # the safe one stays staged
    (root / ".gitignore").write_text(".env\n")
    (root / "config.py").write_text("import os\nKEY = os.environ['KEY']\n")
    assert service(tmp_path).save(root, "clean")["pushed"] is True
    assert ".env\n" not in git(remote, "ls-tree", "-r", "--name-only", "main") + "\n"


# Input: tmp_path (Path)
# Output: None
# Processing: Someone else pushed: save says BEHIND and keeps the commit; pull fast-forwards; save then works.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_behind_then_pull(tmp_path: Path) -> None:
    root, remote = repo_with_remote(tmp_path)
    other = tmp_path / "other"
    git(tmp_path, "clone", "--quiet", str(remote), str(other))
    (other / "theirs.txt").write_text("theirs\n")
    git(other, "add", "-A")
    git(other, "commit", "--quiet", "-m", "theirs")
    git(other, "push", "--quiet")
    (root / "mine.txt").write_text("mine\n")
    svc = service(tmp_path)
    with pytest.raises(GitHubError) as err:
        svc.save(root, "mine")
    assert err.value.code == "BEHIND" and err.value.detail["committed"]
    with pytest.raises(GitHubError) as err:
        svc.pull(root)
    assert err.value.code == "DIVERGED"  # both changed: never merged behind the person's back
    git(root, "reset", "--quiet", "--hard", "HEAD~1")
    done = svc.pull(root)
    assert done["after"] != done["before"] and (root / "theirs.txt").exists()


# Input: tmp_path (Path)
# Output: None
# Processing: Make and switch branches; switching with unsaved changes or to a bad name is refused.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_branches(tmp_path: Path) -> None:
    root, remote = repo_with_remote(tmp_path)
    svc = service(tmp_path)
    assert svc.branch(root, "create", "feature/login") == {"branch": "feature/login"}
    (root / "login.py").write_text("x = 1\n")
    with pytest.raises(GitHubError) as err:
        svc.branch(root, "switch", "main")
    assert err.value.code == "DIRTY"
    saved = svc.save(root, "login")
    assert saved["branch"] == "feature/login" and git(remote, "log", "-1", "--format=%s", "feature/login") == "login"
    assert svc.branch(root, "switch", "main")["branch"] == "main"
    assert set(G.Git(root).status()["branches"]) == {"main", "feature/login"}
    for bad in ("", "-x", "a..b", "has space"):
        with pytest.raises(GitHubError) as err:
            svc.branch(root, "create", bad)
        assert err.value.code == "INVALID_ARGS", bad


# Input: tmp_path (Path)
# Output: None
# Processing: Connect a folder that is not a repo: a private GitHub repo is made, git set up, everything pushed.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_connect_new_repo(tmp_path: Path) -> None:
    root = tmp_path / "fresh"
    root.mkdir()
    (root / "app.py").write_text("print(1)\n")
    svc = service(tmp_path)
    done = svc.connect(root, "fresh-app", private=True)
    assert done["created"] is True and done["pushed"] is True and done["repo"]["full_name"] == "octo/fresh-app"
    assert FakeAPI.made == [{"name": "fresh-app", "private": True}]
    bare = tmp_path / "gh" / "octo" / "fresh-app.git"
    assert git(bare, "ls-tree", "-r", "--name-only", "main") == "app.py"
    with pytest.raises(GitHubError) as err:
        svc.connect(root, "again")
    assert err.value.code == "CONFLICT"
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(GitHubError) as err:
        svc.connect(other, "fresh-app")
    assert err.value.code == "CONFLICT"
    for bad in ("bad name", "x/y", ".."):
        with pytest.raises(GitHubError) as err:
            svc.connect(other, bad)
        assert err.value.code == "INVALID_ARGS"
    with pytest.raises(GitHubError) as err:
        svc.connect(other, url="https://gitlab.com/o/r")
    assert err.value.code == "INVALID_ARGS"
    with pytest.raises(GitHubError) as err:
        service(tmp_path, token=None).connect(other, "no-token")
    assert err.value.code == "UNAUTHENTICATED"


# Input: tmp_path (Path)
# Output: None
# Processing: The token reaches git only through GIT_ASKPASS and the child's environment, never its arguments.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_token_goes_through_askpass(tmp_path: Path, monkeypatch) -> None:
    seen: dict = {}
    real_run = subprocess.run

    # Input: argv (list), cwd, env (dict), capture_output, text, timeout
    # Output: CompletedProcess
    # Processing: Record what git would have been given, and what the askpass script answers.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def fake_run(argv, cwd=None, env=None, capture_output=None, text=None, timeout=None):
        seen["argv"], seen["env"] = argv, env
        ask = env.get("GIT_ASKPASS")
        if not ask:
            return subprocess.CompletedProcess(argv, 0, "", "")
        seen["user"] = real_run([ask, "Username for 'https://github.com': "], env=env, capture_output=True,
                                      text=True).stdout.strip()
        seen["pass"] = real_run([ask, "Password for 'https://x@github.com': "], env=env, capture_output=True,
                                      text=True).stdout.strip()
        seen["script"] = Path(ask).read_text()
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(G.subprocess, "run", fake_run)
    G.Git(tmp_path, lambda: TOKEN).run("push", "origin", network=True)
    assert seen["user"] == "x-access-token" and seen["pass"] == TOKEN
    assert TOKEN not in " ".join(seen["argv"]) and TOKEN not in seen["script"]
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert not Path(seen["env"]["GIT_ASKPASS"]).exists()  # removed after the call
    G.Git(tmp_path, lambda: TOKEN).run("status")
    assert "PLOVANE_GIT_TOKEN" not in seen["env"]  # only network calls get it


# ---------------------------------------------------------------- routes

# Input: tmp_path (Path), who (list)
# Output: tuple
# Processing: A project server whose GitHub service uses the fake API and local bare repos.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def server(tmp_path: Path, who: list):
    from backend.whiteboard.server import create_app

    root, remote = repo_with_remote(tmp_path, "proj")
    ws = project(root)
    app = create_app(ws, person_token=PERSON, lock=threading.RLock())
    collab = app.config["plovane_collab"]
    collab.store, collab.why, collab.user_fn = None, "off", (lambda: dict(who[0], jwt=None) if who[0] else None)
    app.config["plovane_projects"].path = tmp_path / "home" / "projects.json"
    svc = app.config["plovane_github"]
    svc.api_fn = FakeAPI
    return root, remote, app.test_client(), svc


# Input: tmp_path (Path)
# Output: None
# Processing: Connect the account (checked, kept in the store, never echoed), read status, save, autosave, forget.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_routes_end_to_end(tmp_path: Path) -> None:
    root, remote, client, _ = server(tmp_path, [{"id": "u1", "email": "a@example.com"}])
    base = "/api/v1/whiteboard/github"
    assert client.get(f"{base}/account", headers=AUTH).get_json()["data"] == {"connected": False, "account": None}
    bad = client.put(f"{base}/account", headers=AUTH, json={"token": "ghp_wrongwrongwrong"}).get_json()
    assert bad["error"]["code"] == "UNAUTHENTICATED" and secret_store.tool_token("github") is None
    good = client.put(f"{base}/account", headers=AUTH, json={"token": TOKEN})
    assert good.get_json()["data"]["account"]["login"] == "octo" and TOKEN not in good.get_data(as_text=True)
    assert secret_store.tool_token("github") == TOKEN
    assert json.loads((tmp_path / "secrets" / "keys.json").read_text())["github"] == TOKEN

    st = client.get(f"{base}/status", headers=AUTH).get_json()["data"]
    assert st["branch"] == "main" and st["path"] == str(root.resolve()) and st["autosave"] is None
    (root / "main.py").write_text("print('route')\n")
    saved = client.post(f"{base}/save", headers=AUTH, json={"message": "from the page"}).get_json()["data"]
    assert saved["pushed"] and git(remote, "log", "-1", "--format=%s", "main") == "from the page"

    on = client.post(f"{base}/autosave", headers=AUTH, json={"on": True, "minutes": 15}).get_json()["data"]
    assert on["autosave"] == {"on": True, "minutes": 15}
    assert client.get(f"{base}/status", headers=AUTH).get_json()["data"]["autosave"] == {"on": True, "minutes": 15}
    assert client.post(f"{base}/autosave", headers=AUTH, json={"on": True, "minutes": 7}).get_json()["error"]["code"] == "INVALID_ARGS"

    assert client.delete(f"{base}/account", headers=AUTH).get_json()["data"] == {"connected": False}
    assert secret_store.tool_token("github") is None


# Input: tmp_path (Path)
# Output: None
# Processing: Only the open project or one on the person's own list; another person's or a random folder is refused.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def test_routes_only_reach_my_folders(tmp_path: Path) -> None:
    who: list = [{"id": "u1", "email": "a@example.com"}]
    root, _, client, _ = server(tmp_path, who)
    base = "/api/v1/whiteboard/github"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    for path in (str(elsewhere), "/", str(tmp_path)):
        reply = client.get(f"{base}/status", headers=AUTH, query_string={"path": path}).get_json()
        assert reply["error"]["code"] == "FORBIDDEN", path
        reply = client.post(f"{base}/save", headers=AUTH, json={"path": path}).get_json()
        assert reply["error"]["code"] == "FORBIDDEN", path
    client.application.config["plovane_projects"].record("user:u1", elsewhere)
    assert client.get(f"{base}/status", headers=AUTH, query_string={"path": str(elsewhere)}).get_json()["data"] == {
        "repo": False, "path": str(elsewhere.resolve()), "autosave": None}
    who[0] = {"id": "u2", "email": "b@example.com"}  # someone else signs in: u1's folder is not theirs
    reply = client.get(f"{base}/status", headers=AUTH, query_string={"path": str(elsewhere)}).get_json()
    assert reply["error"]["code"] == "FORBIDDEN"
    token = client.post("/api/v1/whiteboard/agents/claude/token", headers=AUTH, json={"access": "read-write"}).get_json()["data"]["token"]
    agent = {"Authorization": f"Bearer {token}"}
    assert client.get(f"{base}/status", headers=agent).status_code == 403
    assert client.post(f"{base}/save", headers=agent, json={}).status_code == 403
    assert client.put(f"{base}/account", headers=agent, json={"token": TOKEN}).status_code == 403
