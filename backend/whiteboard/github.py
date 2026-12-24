"""GitHub for your projects: see the branch, save (commit and push) to GitHub, switch branches, connect a new repo.

Every project in a person's library (projects.py) can be saved to GitHub from the library page or the
whiteboard's branch chip. Git does the work on the person's own computer; GitHub's API is used only to make
a new repository and to check who a token belongs to.

    GET    /api/v1/whiteboard/github/account               is a GitHub token saved? whose is it?
    PUT    /api/v1/whiteboard/github/account               {"token"} check it with GitHub, then keep it in the keychain
    DELETE /api/v1/whiteboard/github/account               forget the token
    GET    /api/v1/whiteboard/github/status?path=          branch, branches, changes, ahead/behind, last commit, remote
    POST   /api/v1/whiteboard/github/save                  {"path", "message"} commit everything and push this branch
    POST   /api/v1/whiteboard/github/pull                  {"path"} bring this branch up to date (fast-forward only)
    POST   /api/v1/whiteboard/github/branch                {"path", "action": "switch"|"create", "name"}
    POST   /api/v1/whiteboard/github/connect               {"path", "name", "private"} make a GitHub repo and push to it
                                                           or {"path", "url"} use a repo that already exists
    POST   /api/v1/whiteboard/github/autosave              {"path", "on", "minutes"} save on a timer while the page is open

Safety, for every route:
- person only (agents are refused), and only for the project open now or one in the person's own library;
- git never prompts (GIT_TERMINAL_PROMPT=0) and is never given a shell; nothing is ever force-pushed;
- a save refuses to commit files that look like secrets (.env, keys, certificates) or text that looks like
  a key (GitHub, Anthropic, OpenAI, AWS, private keys), and unstages them;
- the token is read from the secret store for one git call through GIT_ASKPASS and an environment variable of
  that child process only: never on a command line, in a remote URL, a log line or a reply;
- remote URLs are shown without any user name or password in them.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

API = "https://api.github.com"
GIT_TIMEOUT = 120
MAX_CHANGES_SHOWN = 200
MAX_SCAN_BYTES = 2_000_000
"""Added text scanned for keys in one save; past this the save asks to commit in smaller parts."""
AUTOSAVE_MINUTES = (5, 10, 15, 30, 60)

SECRET_FILES = re.compile(
    r"(^|/)(\.env(\.[^/]*)?|\.envrc|id_rsa|id_dsa|id_ecdsa|id_ed25519|[^/]*\.pem|[^/]*\.key|[^/]*\.p12|[^/]*\.pfx|"
    r"[^/]*\.keystore|[^/]*\.jks|credentials\.json|service[-_]account[^/]*\.json|\.npmrc|\.pypirc|\.netrc|"
    r"secrets?\.(json|ya?ml|toml))$", re.IGNORECASE)
SAFE_SECRET_NAMES = re.compile(r"(^|/)\.env\.(example|sample|template|dist)$", re.IGNORECASE)
SECRET_TEXT = re.compile(
    r"(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{60,}|sk-ant-[A-Za-z0-9_-]{20,}|sk-(proj-)?[A-Za-z0-9_-]{32,}|"
    r"AKIA[0-9A-Z]{16}|xox[baprs]-[A-Za-z0-9-]{10,}|-----BEGIN (RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----)")
GITHUB_URL = re.compile(r"^(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
                        r"([A-Za-z0-9-]{1,39})/([A-Za-z0-9._-]{1,100}?)(?:\.git)?/?$")
REPO_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


class GitHubError(Exception):
    """A refusal the person can act on; ``code`` is machine-readable and the message never holds a token."""

    # Input: code (str), message (str), detail (dict | None)
    # Output: None
    # Processing: Keep the code, the sentence and any detail (such as the files a save refused).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def __init__(self, code: str, message: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail or {}


# ---------------------------------------------------------------------------
# GitHub's API
# ---------------------------------------------------------------------------

# Input: method (str), url (str), headers (dict), body (Any)
# Output: tuple[int, Any]
# Processing: One HTTPS call with urllib; the status and decoded JSON. Tests replace this with a fake.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def http(method: str, url: str, headers: dict[str, str], body: Any = None) -> tuple[int, Any]:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as reply:
            raw = reply.read()
            return reply.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw) if raw else None
        except ValueError:
            return exc.code, None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise GitHubError("UNAVAILABLE", f"cannot reach GitHub: {getattr(exc, 'reason', exc)}") from exc


class GitHubAPI:
    """The few GitHub API calls Plovane needs, made with the person's token."""

    # Input: token (str), transport (Callable | None)
    # Output: None
    # Processing: Keep the token for this object's calls only.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def __init__(self, token: str, transport: Callable[..., tuple[int, Any]] | None = None) -> None:
        self.token = token
        self.transport = transport or http

    # Input: method (str), path (str), body (Any)
    # Output: Any
    # Processing: Call the API; map 401 / 403 / 404 / 422 to sentences a person can act on.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def call(self, method: str, path: str, body: Any = None) -> Any:
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "Plovane"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        status, reply = self.transport(method, API + path, headers, body)
        if status < 300:
            return reply
        message = (reply or {}).get("message", "") if isinstance(reply, dict) else ""
        if status == 401:
            raise GitHubError("UNAUTHENTICATED", "GitHub did not accept the token: it may have expired or been revoked")
        if status == 403:
            raise GitHubError("FORBIDDEN", "the token is not allowed to do that: give it repository Administration "
                                           "(to create repos) and Contents (to push) read-and-write access")
        if status == 404:
            raise GitHubError("NOT_FOUND", "GitHub has no such repository, or the token cannot see it")
        if status == 422:
            errors = " ".join(str(e.get("message", "")) for e in (reply or {}).get("errors", []) if isinstance(e, dict))
            if "already exists" in (errors + message):
                raise GitHubError("CONFLICT", "you already have a repository with that name on GitHub: pick another "
                                              "name, or connect to the existing one with its link")
            raise GitHubError("INVALID_ARGS", errors or message or "GitHub refused the request")
        raise GitHubError("UNAVAILABLE", message or f"GitHub answered {status}")

    # Input: none
    # Output: dict[str, Any]
    # Processing: Who the token belongs to: login, name, avatar, and the no-reply email for commits.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def me(self) -> dict[str, Any]:
        user = self.call("GET", "/user") or {}
        login, uid = str(user.get("login") or ""), user.get("id")
        return {"login": login, "name": user.get("name") or login, "avatar_url": user.get("avatar_url") or "",
                "html_url": user.get("html_url") or "", "noreply": f"{uid}+{login}@users.noreply.github.com" if uid else ""}

    # Input: name (str), private (bool), description (str)
    # Output: dict[str, Any]
    # Processing: Make a repository on the person's account, empty (Plovane pushes the first commit).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def create_repo(self, name: str, private: bool, description: str = "") -> dict[str, Any]:
        repo = self.call("POST", "/user/repos", {"name": name, "private": bool(private), "auto_init": False,
                                                 "description": description[:300]}) or {}
        return {"full_name": repo.get("full_name", ""), "html_url": repo.get("html_url", ""),
                "clone_url": repo.get("clone_url", ""), "private": repo.get("private", private)}


# ---------------------------------------------------------------------------
# git on the person's computer
# ---------------------------------------------------------------------------

# Input: url (str)
# Output: str
# Processing: A remote URL with any user name or password removed, safe to show and to log.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def clean_url(url: str) -> str:
    url = (url or "").strip()
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme in ("http", "https") and "@" in parsed.netloc:
        return urllib.parse.urlunsplit(parsed._replace(netloc=parsed.netloc.rsplit("@", 1)[1]))
    return url


# Input: url (str)
# Output: dict[str, str] | None
# Processing: owner, repo and the web page of a GitHub remote, or None for any other host.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def github_repo(url: str) -> dict[str, str] | None:
    m = GITHUB_URL.match((url or "").strip())
    if not m:
        return None
    owner, repo = m.group(1), m.group(2)
    return {"owner": owner, "repo": repo, "full_name": f"{owner}/{repo}", "html_url": f"https://github.com/{owner}/{repo}"}


class Git:
    """git in one project folder: no shell, no prompts, a timeout on every call."""

    # Input: root (Path), token_fn (Callable[[], str | None])
    # Output: None
    # Processing: Remember the folder and how to get the GitHub token when a push or pull needs it.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def __init__(self, root: Path, token_fn: Callable[[], str | None] = lambda: None) -> None:
        self.root = Path(root)
        self.token_fn = token_fn

    # Input: args (str...), timeout (int), network (bool), env (dict | None)
    # Output: subprocess.CompletedProcess
    # Processing: Run git; for network calls to GitHub over https, hand it the token through GIT_ASKPASS.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def run(self, *args: str, timeout: int = GIT_TIMEOUT, network: bool = False,
            env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        full = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C", **(env or {})}
        askpass = None
        token = self.token_fn() if network else None
        if token:
            askpass = self._askpass()
            full.update({"GIT_ASKPASS": askpass, "PLOVANE_GIT_TOKEN": token, "SSH_ASKPASS": askpass})
        try:
            return subprocess.run(["git", *args], cwd=self.root, env=full, capture_output=True, text=True,
                                  timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise GitHubError("TIMEOUT", f"git {args[0]} took longer than {timeout} s and was stopped") from exc
        except OSError as exc:
            raise GitHubError("UNAVAILABLE", f"git is not installed or cannot run: {exc}") from exc
        finally:
            if askpass:
                try:
                    os.unlink(askpass)
                except OSError:
                    pass

    # Input: none
    # Output: str
    # Processing: A one-use askpass script (0700) that answers x-access-token and the token from its environment.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @staticmethod
    def _askpass() -> str:
        fd, path = tempfile.mkstemp(prefix="plovane-askpass-", suffix=".sh")
        with os.fdopen(fd, "w") as handle:
            handle.write('#!/bin/sh\ncase "$1" in\n  Username*) echo x-access-token ;;\n'
                         '  *) printf "%s\\n" "$PLOVANE_GIT_TOKEN" ;;\nesac\n')
        os.chmod(path, stat.S_IRWXU)
        return path

    # Input: args (str...)
    # Output: str
    # Processing: git's output, stripped, or "" when it failed.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def out(self, *args: str) -> str:
        done = self.run(*args)
        return done.stdout.strip() if done.returncode == 0 else ""

    # Input: done (CompletedProcess), what (str)
    # Output: None
    # Processing: Raise GIT_FAILED with git's last words (token-free) when a call failed.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def check(self, done: subprocess.CompletedProcess, what: str) -> None:
        if done.returncode != 0:
            words = (done.stderr or done.stdout or "").strip()
            token = self.token_fn()
            if token:
                words = words.replace(token, "…")
            raise GitHubError("GIT_FAILED", f"{what} failed: {words[-600:]}" if words else f"{what} failed")

    # Input: none
    # Output: bool
    # Processing: Whether the folder is the top of a git repository (not just inside a bigger one).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def is_repo(self) -> bool:
        top = self.out("rev-parse", "--show-toplevel")
        return bool(top) and Path(top).resolve() == self.root.resolve()

    # Input: none
    # Output: list[dict[str, str]]
    # Processing: The changed files (staged, unstaged, new) as path and a word: added, changed, deleted, renamed.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def changes(self) -> list[dict[str, str]]:
        done = self.run("status", "--porcelain=v1", "-z", "--untracked-files=all")
        if done.returncode != 0:
            return []
        rows, parts, i = [], done.stdout.split("\0"), 0
        while i < len(parts):
            entry = parts[i]
            i += 1
            if len(entry) < 4:
                continue
            code, path = entry[:2], entry[3:]
            if code[0] in "RC":
                i += 1  # the old name follows a rename
            word = ("added" if "?" in code or "A" in code else "deleted" if "D" in code
                    else "renamed" if "R" in code else "conflict" if "U" in code else "changed")
            rows.append({"path": path, "state": word})
        return rows

    # Input: none
    # Output: dict[str, Any]
    # Processing: Everything the library shows about the repository; {"repo": False} for a folder that is not one.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def status(self) -> dict[str, Any]:
        if not self.root.is_dir():
            raise GitHubError("NOT_FOUND", "that project folder is gone")
        if not self.is_repo():
            return {"repo": False}
        branch = self.out("symbolic-ref", "--quiet", "--short", "HEAD")
        branches = [b for b in self.out("for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines() if b]
        upstream = self.out("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}") if branch else ""
        ahead = behind = None
        if upstream:
            counts = self.out("rev-list", "--left-right", "--count", "@{upstream}...HEAD").split()
            if len(counts) == 2:
                behind, ahead = int(counts[0]), int(counts[1])
        last = None
        line = self.out("log", "-1", "--format=%h%x1f%s%x1f%an%x1f%ct")
        if line:
            sha, subject, author, when = (line.split("\x1f") + ["", "", "", "0"])[:4]
            last = {"sha": sha, "subject": subject, "author": author, "when": int(when or 0)}
        remote = self.out("remote", "get-url", "origin")
        changes = self.changes()
        return {"repo": True, "branch": branch or None, "detached": not branch,
                "head": self.out("rev-parse", "--short", "HEAD") or None, "branches": branches,
                "upstream": upstream or None, "ahead": ahead, "behind": behind,
                "changed": len(changes), "changes": changes[:MAX_CHANGES_SHOWN], "last_commit": last,
                "remote": {"url": clean_url(remote), "github": github_repo(remote)} if remote else None}

    # Input: none
    # Output: list[dict[str, str]]
    # Processing: The staged files and added lines that look like secrets: [{path, why}], at most one per file.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def secrets_staged(self) -> list[dict[str, str]]:
        found: dict[str, str] = {}
        names = self.run("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").stdout.split("\0")
        for path in filter(None, names):
            if SECRET_FILES.search(path) and not SAFE_SECRET_NAMES.search(path):
                found[path] = "a secrets file"
        diff = self.run("diff", "--cached", "--no-color", "--unified=0", "--no-ext-diff", "--diff-filter=ACMR").stdout
        if len(diff) > MAX_SCAN_BYTES:
            raise GitHubError("TOO_LARGE", "this save adds more text than Plovane checks for keys in one go; "
                                           "commit it in smaller parts from a terminal")
        current = ""
        for line in diff.splitlines():
            if line.startswith("+++ "):
                current = line[6:] if line.startswith("+++ b/") else ""
            elif line.startswith("+") and current and current not in found and SECRET_TEXT.search(line):
                found[current] = "text that looks like a key or password"
        return [{"path": p, "why": w} for p, w in sorted(found.items())]


# ---------------------------------------------------------------------------
# What the routes do
# ---------------------------------------------------------------------------

class GitHubService:
    """The add-on's actions, for any folder the caller has already checked the person may use."""

    # Input: token_fn (Callable[[], str | None]), api_fn (Callable[[str], GitHubAPI] | None)
    # Output: None
    # Processing: How to read the saved token, and how to make an API client (tests pass fakes).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def __init__(self, token_fn: Callable[[], str | None], api_fn: Callable[[str], GitHubAPI] | None = None) -> None:
        self.token_fn = token_fn
        self.api_fn = api_fn or (lambda token: GitHubAPI(token))
        self._me: tuple[str, dict[str, Any]] | None = None
        self.remote_for: Callable[[str], str] = lambda full_name: f"https://github.com/{full_name}.git"
        """The push URL for owner/repo; tests point it at a local bare repository."""

    # Input: none
    # Output: GitHubAPI
    # Processing: An API client with the saved token, or UNAUTHENTICATED asking to connect GitHub.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def api(self) -> GitHubAPI:
        token = self.token_fn()
        if not token:
            raise GitHubError("UNAUTHENTICATED", "connect your GitHub account first (paste a token in the library)")
        return self.api_fn(token)

    # Input: none
    # Output: dict[str, Any] | None
    # Processing: The token's account, asked once per token (None without one).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def me(self) -> dict[str, Any] | None:
        token = self.token_fn()
        if not token:
            return None
        if self._me and self._me[0] == token:
            return self._me[1]
        me = self.api_fn(token).me()
        self._me = (token, me)
        return me

    # Input: root (Path)
    # Output: Git
    # Processing: git in that folder, pushing with the saved token.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def git(self, root: Path) -> Git:
        return Git(root, self.token_fn)

    # Input: git (Git)
    # Output: list[str]
    # Processing: -c options naming a committer when git has none configured (the GitHub no-reply address).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def identity(self, git: Git) -> list[str]:
        if git.out("config", "user.email") and git.out("config", "user.name"):
            return []
        me = None
        try:
            me = self.me()
        except GitHubError:
            pass
        if not me or not me.get("noreply"):
            raise GitHubError("NO_IDENTITY", "git does not know who you are: connect GitHub in the library, or run "
                                             "git config --global user.name and user.email once")
        return ["-c", f"user.name={me['name']}", "-c", f"user.email={me['noreply']}"]

    # Input: root (Path), message (str)
    # Output: dict[str, Any]
    # Processing: Stage everything, refuse (and unstage) secrets, commit if anything changed, push the branch.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def save(self, root: Path, message: str) -> dict[str, Any]:
        git = self.git(root)
        if not git.is_repo():
            raise GitHubError("NOT_A_REPO", "this project is not on GitHub yet: connect it first")
        branch = git.out("symbolic-ref", "--quiet", "--short", "HEAD")
        if not branch:
            raise GitHubError("DETACHED", "you are not on a branch (detached HEAD): switch to a branch first")
        if git.out("ls-files", "--unmerged"):
            raise GitHubError("CONFLICT", "this project has unresolved merge conflicts: fix them first")
        git.check(git.run("add", "--all"), "staging the changes")
        risky = git.secrets_staged()
        if risky:
            git.run("reset", "--quiet", "--", *[r["path"] for r in risky])
            names = ", ".join(r["path"] for r in risky[:5]) + (" and more" if len(risky) > 5 else "")
            raise GitHubError("SECRETS", f"nothing was saved: {names} look like secrets. Add them to .gitignore "
                                         "(or remove the keys), then save again.", {"files": risky})
        committed = None
        if git.run("diff", "--cached", "--quiet").returncode != 0:
            text = (message or "").strip()[:500] or f"Save from Plovane ({time.strftime('%Y-%m-%d %H:%M')})"
            git.check(git.run(*self.identity(git), "commit", "--quiet", "-m", text), "the commit")
            committed = git.out("log", "-1", "--format=%h")
        remote = git.out("remote", "get-url", "origin")
        if not remote:
            return {"committed": committed, "pushed": False, "branch": branch,
                    "message": "saved on this computer; connect GitHub to push it"}
        upstream = git.out("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
        push = git.run("push", "--porcelain", *([] if upstream else ["--set-upstream"]), "origin", f"HEAD:refs/heads/{branch}",
                       network=True)
        if push.returncode != 0:
            words = (push.stderr + push.stdout)
            if "rejected" in words or "fetch first" in words or "non-fast-forward" in words:
                raise GitHubError("BEHIND", f"GitHub has newer commits on {branch}: get them first (Pull), then save "
                                            "again. Your commit is kept on this computer.", {"committed": committed})
            git.check(push, "pushing to GitHub")
        repo = github_repo(remote)
        return {"committed": committed, "pushed": True, "branch": branch,
                "url": f"{repo['html_url']}/tree/{urllib.parse.quote(branch)}" if repo else clean_url(remote)}

    # Input: root (Path)
    # Output: dict[str, Any]
    # Processing: Fetch and fast-forward the current branch; never merges or rebases on its own.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def pull(self, root: Path) -> dict[str, Any]:
        git = self.git(root)
        if not git.is_repo() or not git.out("remote", "get-url", "origin"):
            raise GitHubError("NOT_A_REPO", "this project is not connected to GitHub")
        before = git.out("rev-parse", "--short", "HEAD")
        done = git.run("pull", "--ff-only", "--no-rebase", "origin", network=True)
        if done.returncode != 0:
            words = done.stderr + done.stdout
            if "Not possible to fast-forward" in words or "diverged" in words:
                raise GitHubError("DIVERGED", "this branch and GitHub's have both changed: merge them in a terminal "
                                              "(git pull) or ask your AI to")
            if "would be overwritten" in words:
                raise GitHubError("DIRTY", "your unsaved changes touch the same files: save them first, then pull")
            git.check(done, "pulling from GitHub")
        return {"before": before, "after": git.out("rev-parse", "--short", "HEAD")}

    # Input: root (Path), action (str), name (str)
    # Output: dict[str, Any]
    # Processing: Switch to a branch (only with nothing unsaved) or make one here; names checked by git itself.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def branch(self, root: Path, action: str, name: str) -> dict[str, Any]:
        git = self.git(root)
        if not git.is_repo():
            raise GitHubError("NOT_A_REPO", "this project is not a git repository yet")
        name = (name or "").strip()
        if action not in ("switch", "create"):
            raise GitHubError("INVALID_ARGS", "action is switch or create")
        if not name or name.startswith("-") or git.run("check-ref-format", "--branch", name).returncode != 0:
            raise GitHubError("INVALID_ARGS", f"{name!r} is not a valid branch name")
        if action == "switch":
            if git.changes():
                raise GitHubError("DIRTY", "you have unsaved changes: save them to GitHub first, then switch")
            git.check(git.run("switch", "--quiet", name), f"switching to {name}")
        else:
            git.check(git.run("switch", "--quiet", "-c", name), f"making the branch {name}")
        return {"branch": name}

    # Input: root (Path), name (str), private (bool), url (str)
    # Output: dict[str, Any]
    # Processing: Make the folder a repository if needed, make (or take) the GitHub repo, set origin, save and push.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def connect(self, root: Path, name: str = "", private: bool = True, url: str = "") -> dict[str, Any]:
        git = self.git(root)
        if git.is_repo() and git.out("remote", "get-url", "origin"):
            raise GitHubError("CONFLICT", "this project already has a remote (origin); it is connected")
        if url:
            repo = github_repo(url)
            if not repo:
                raise GitHubError("INVALID_ARGS", "paste a GitHub repository link like https://github.com/you/project")
            remote = self.remote_for(repo["full_name"])
            created = False
        else:
            name = (name or Path(root).name).strip()
            if not REPO_NAME.match(name) or name in (".", ".."):
                raise GitHubError("INVALID_ARGS", "a repository name uses letters, digits, '.', '-' and '_' only")
            made = self.api().create_repo(name, private, "Made with Plovane")
            repo = github_repo(made["clone_url"] or made["html_url"]) or {"full_name": made["full_name"],
                                                                         "html_url": made["html_url"]}
            remote = self.remote_for(repo["full_name"])
            created = True
        if not git.is_repo():
            git.check(git.run("init", "--quiet", "--initial-branch=main"), "making a git repository")
        git.check(git.run("remote", "add", "origin", remote), "adding the GitHub remote")
        if not git.out("symbolic-ref", "--quiet", "--short", "HEAD"):
            raise GitHubError("DETACHED", "you are not on a branch (detached HEAD): switch to a branch first")
        try:
            saved = self.save(root, "First save from Plovane")
        except GitHubError as exc:
            exc.detail = {**exc.detail, "repo": repo, "created": created}
            raise
        return {**saved, "repo": repo, "created": created}


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

# Input: app (Flask), workspace (Workspace), send, person_only, allowed_path, settings (Callable), service (GitHubService | None)
# Output: GitHubService
# Processing: Add the GitHub routes; every project route checks the folder with allowed_path first.
# Changed by: Claude Opus 5.5
# Date: 2026-12-23
def register(app: Any, *, workspace: Any, send: Callable, person_only: Callable,
             allowed_path: Callable[[str], Path], settings: Callable[..., dict[str, Any]],
             service: GitHubService | None = None) -> GitHubService:
    from flask import request

    from backend.whiteboard import secret_store

    if service is None:
        service = GitHubService(lambda: secret_store.tool_token("github"))
    app.config["plovane_github"] = service
    base = "/api/v1/whiteboard/github"

    # Input: none
    # Output: dict[str, Any]
    # Processing: The JSON body or {}.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def body() -> dict[str, Any]:
        raw = request.get_json(silent=True)
        return raw if isinstance(raw, dict) else {}

    # Input: work (Callable[[], dict])
    # Output: tuple
    # Processing: Person only; run the work and answer with the envelope (GitHubError -> its code and detail).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def answer(work: Callable[[], dict[str, Any]]):
        denied = person_only()
        if denied:
            return denied
        try:
            return send({"ok": True, "data": work(), "error": None})
        except GitHubError as exc:
            return send({"ok": False, "data": None,
                         "error": {"code": exc.code, "message": exc.message, **({"detail": exc.detail} if exc.detail else {})}})
        except secret_store.SecretError as exc:
            return send({"ok": False, "data": None, "error": {"code": "INVALID_ARGS", "message": str(exc)}})

    # Input: raw (dict)
    # Output: Path
    # Processing: The folder a request names (default: the project open now), checked against the person's library.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    def folder(raw: dict[str, Any]) -> Path:
        return allowed_path(str(raw.get("path") or workspace.root))

    # Input: none
    # Output: tuple
    # Processing: Whether a token is saved and whose it is (never the token).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.get(f"{base}/account")
    def github_account():
        # Input: none
        # Output: dict[str, Any]
        # Processing: The account, or connected False; a revoked token says so.
        # Changed by: Claude Opus 5.5
        # Date: 2026-12-23
        def work() -> dict[str, Any]:
            try:
                me = service.me()
            except GitHubError as exc:
                return {"connected": False, "problem": exc.message}
            return {"connected": bool(me), "account": me}
        return answer(work)

    # Input: none
    # Output: tuple
    # Processing: Check a pasted token with GitHub, then keep it in the secret store.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.put(f"{base}/account")
    def github_account_save():
        # Input: none
        # Output: dict[str, Any]
        # Processing: Validate, then save; a token GitHub refuses is never stored.
        # Changed by: Claude Opus 5.5
        # Date: 2026-12-23
        def work() -> dict[str, Any]:
            token = str(body().get("token") or "").strip()
            if not secret_store.KEY_CHARS.match(token):
                raise GitHubError("INVALID_ARGS", "paste the whole token, with no spaces")
            me = service.api_fn(token).me()
            saved = secret_store.save_tool_token("github", token)
            service._me = (token, me)
            return {"connected": True, "account": me, "where": saved["where"], "masked": saved["masked"]}
        return answer(work)

    # Input: none
    # Output: tuple
    # Processing: Forget the saved token.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.delete(f"{base}/account")
    def github_account_remove():
        # Input: none
        # Output: dict[str, Any]
        # Processing: Remove the token everywhere it was kept.
        # Changed by: Claude Opus 5.5
        # Date: 2026-12-23
        def work() -> dict[str, Any]:
            secret_store.remove_tool_token("github")
            service._me = None
            return {"connected": False}
        return answer(work)

    # Input: none
    # Output: tuple
    # Processing: The repository state of one project, plus its autosave setting.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.get(f"{base}/status")
    def github_status():
        # Input: none
        # Output: dict[str, Any]
        # Processing: git status for the checked folder.
        # Changed by: Claude Opus 5.5
        # Date: 2026-12-23
        def work() -> dict[str, Any]:
            root = folder(dict(request.args))
            return {**service.git(root).status(), "path": str(root), "autosave": settings(str(root)).get("autosave")}
        return answer(work)

    # Input: none
    # Output: tuple
    # Processing: Commit and push one project.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.post(f"{base}/save")
    def github_save():
        raw = body()
        return answer(lambda: service.save(folder(raw), str(raw.get("message") or "")))

    # Input: none
    # Output: tuple
    # Processing: Fast-forward one project from GitHub.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.post(f"{base}/pull")
    def github_pull():
        raw = body()
        return answer(lambda: service.pull(folder(raw)))

    # Input: none
    # Output: tuple
    # Processing: Switch to or make a branch in one project.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.post(f"{base}/branch")
    def github_branch():
        raw = body()
        return answer(lambda: service.branch(folder(raw), str(raw.get("action") or ""), str(raw.get("name") or "")))

    # Input: none
    # Output: tuple
    # Processing: Put one project on GitHub (a new repo, or one that exists).
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.post(f"{base}/connect")
    def github_connect():
        raw = body()
        return answer(lambda: service.connect(folder(raw), str(raw.get("name") or ""),
                                              raw.get("private", True) is not False, str(raw.get("url") or "")))

    # Input: none
    # Output: tuple
    # Processing: Turn timed saving on or off for one project, for this person.
    # Changed by: Claude Opus 5.5
    # Date: 2026-12-23
    @app.post(f"{base}/autosave")
    def github_autosave():
        # Input: none
        # Output: dict[str, Any]
        # Processing: Store {"on", "minutes"} in the person's library entry for the folder.
        # Changed by: Claude Opus 5.5
        # Date: 2026-12-23
        def work() -> dict[str, Any]:
            raw = body()
            root = folder(raw)
            minutes = int(raw.get("minutes") or 10)
            if minutes not in AUTOSAVE_MINUTES:
                raise GitHubError("INVALID_ARGS", f"minutes is one of {', '.join(map(str, AUTOSAVE_MINUTES))}")
            value = {"on": bool(raw.get("on")), "minutes": minutes}
            settings(str(root), autosave=value)
            return {"path": str(root), "autosave": value}
        return answer(work)

    return service
