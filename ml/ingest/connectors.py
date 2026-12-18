"""Find reusable code on GitHub, GitLab, Hugging Face, PyPI and npm, and fetch it pinned to a commit.

One string names one source (a "spec"):

    github:owner/repo[@sha]          https://github.com/owner/repo
    gitlab:group/project[@sha]       https://gitlab.com/group/project
    hf:spaces/owner/name[@sha]       a Hugging Face Space (app code)
    hf:owner/model[@sha]             a Hugging Face model repo with code in it
    hf:datasets/owner/name[@sha]     a Hugging Face dataset repo with loading scripts
    pypi:package                     the package's source repository, from PyPI
    npm:package                      the package's source repository (and its folder, in a monorepo), from npm

PyPI and npm are registries, not code hosts: a package resolves to the
repository its metadata names, and the code is taken from there under that
repository's licence file. Nothing is taken from a built wheel or tarball,
whose contents may be generated or bundle other people's code.

Git hosts are cloned shallowly at one commit. Hugging Face repos often carry
model weights, so instead of cloning, only their code files are downloaded at
the revision's SHA. A Hugging Face repo rarely ships a licence file: its
licence is declared in the card metadata. Such entries are accepted only when
the declared licence is on the allowlist, carry the standard licence text with
a note saying it was declared rather than shipped, and are marked
``needs_review`` with ``license_file`` missing.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from ml.ingest.extract import language_for_path
from ml.ingest.licensing import classify_license, extract_copyright_holder
from ml.ingest.local_source import LocalRepo, detect_license, open_repo, read_license_file

USER_AGENT = "plovane-library/0.1"
SOURCES_DIR = Path(os.environ.get("PLOVANE_SOURCES_DIR") or Path.home() / "sources")
"""Where fetched sources are kept, one folder each. ``ml.serving.setup`` uses the same place."""

HF_MAX_FILES = 200
"""Code files taken from one Hugging Face repo at most."""

HF_MAX_BYTES = 400_000
"""A code file bigger than this is skipped (generated or vendored, not a helper)."""

HOSTS = ("github", "gitlab", "huggingface")
WHERE = ("github", "gitlab", "huggingface", "npm")
"""Places :func:`discover` can search. PyPI has no search API, so a PyPI package is named directly."""

HF_KINDS = ("spaces", "models", "datasets")

FetchJson = Callable[..., Any]


class ConnectorError(RuntimeError):
    """A source could not be resolved or fetched; the message says why."""


@dataclass(frozen=True)
class Source:
    """One repository to take code from, pinned or not."""

    host: str
    owner: str
    repo: str
    kind: str = ""
    """On Hugging Face: spaces, models or datasets."""
    commit: str | None = None
    subdir: str = ""
    via: str | None = None
    """The registry entry it was found through, such as ``pypi:humanize``."""

    # Input: none
    # Output: str
    # Processing: The canonical spec, such as github:owner/repo or hf:spaces/owner/name.
    # Changed by: Claude Code
    # Date: 2026-12-11
    @property
    def spec(self) -> str:
        if self.host == "huggingface":
            middle = f"{self.kind}/" if self.kind and self.kind != "models" else ""
            return f"hf:{middle}{self.owner}/{self.repo}"
        return f"{self.host}:{self.owner}/{self.repo}"

    # Input: none
    # Output: str
    # Processing: What identifies this source in sources.json: its spec, plus the folder when only one folder is taken.
    # Changed by: Claude Code
    # Date: 2026-12-11
    @property
    def key(self) -> str:
        return f"{self.spec}#{self.subdir}" if self.subdir else self.spec

    # Input: none
    # Output: str
    # Processing: The web address of the repository.
    # Changed by: Claude Code
    # Date: 2026-12-11
    @property
    def url(self) -> str:
        if self.host == "huggingface":
            middle = f"{self.kind}/" if self.kind and self.kind != "models" else ""
            return f"https://huggingface.co/{middle}{self.owner}/{self.repo}"
        return f"https://{self.host}.com/{self.owner}/{self.repo}"

    # Input: none
    # Output: str
    # Processing: The folder name the source is fetched into (owner_repo on GitHub, as ml.serving.setup always used).
    # Changed by: Claude Code
    # Date: 2026-12-11
    @property
    def folder(self) -> str:
        base = f"{self.owner}_{self.repo}".replace("/", "_")
        if self.host == "github":
            return base
        return f"{self.host}_{self.kind + '_' if self.kind else ''}{base}"


@dataclass
class Found:
    """One discovery result: a candidate source and what is known about it before fetching."""

    source: Source
    description: str = ""
    license: str | None = None
    stars: int | None = None
    language: str | None = None
    updated: str | None = None
    eligible: bool = False
    reason: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    # Input: none
    # Output: dict[str, Any]
    # Processing: The result as JSON, with the spec to pass to library add.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def as_dict(self) -> dict[str, Any]:
        return {
            "spec": self.source.via or self.source.spec,
            "url": self.source.url,
            "description": self.description,
            "license": self.license,
            "eligible": self.eligible,
            "reason": self.reason,
            "stars": self.stars,
            "language": self.language,
            "updated": self.updated,
            **self.extra,
        }


# -- HTTP ---------------------------------------------------------------------


# Input: url (str), headers (dict | None), timeout (float)
# Output: Any
# Processing: GET a URL and parse its JSON; a 404 returns None, other failures raise ConnectorError.
# Changed by: Claude Code
# Date: 2026-12-11
def http_json(url: str, *, headers: dict[str, str] | None = None, timeout: float = 30.0) -> Any:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise ConnectorError(f"{exc.code} from {url}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ConnectorError(f"could not read {url}: {exc}") from exc


# Input: url (str), limit (int), timeout (float)
# Output: bytes | None
# Processing: GET a URL's body, or None when it is missing or larger than limit bytes.
# Changed by: Claude Code
# Date: 2026-12-11
def http_bytes(url: str, *, limit: int = HF_MAX_BYTES, timeout: float = 60.0) -> bytes | None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(limit + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise ConnectorError(f"{exc.code} from {url}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise ConnectorError(f"could not read {url}: {exc}") from exc
    return None if len(body) > limit else body


# Input: none
# Output: dict[str, str]
# Processing: GitHub API headers, with the token from GITHUB_TOKEN when there is one.
# Changed by: Claude Code
# Date: 2026-12-11
def github_headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


# -- Specs ----------------------------------------------------------------------

_REPO_URL = re.compile(
    r"^(?:git\+)?(?:https?://|ssh://git@|git://|git@)(?:www\.)?(?P<host>github\.com|gitlab\.com)[:/]"
    r"(?P<path>[^#?\s]+?)(?:\.git)?/?(?:[#?].*)?$"
)
_HF_URL = re.compile(r"^https?://(?:www\.)?huggingface\.co/(?P<path>[^#?\s]+?)/?(?:[#?].*)?$")


# Input: url (str)
# Output: Source | None
# Processing: A GitHub or GitLab repository from any of the URL forms registries use (git+https, ssh, tree links), or None.
# Changed by: Claude Code
# Date: 2026-12-11
def repo_from_url(url: str) -> Source | None:
    match = _REPO_URL.match((url or "").strip())
    if not match:
        return None
    host = match["host"].split(".")[0]
    parts = [p for p in match["path"].split("/") if p]
    if host == "github":
        if len(parts) < 2:
            return None
        subdir = ""
        # https://github.com/o/r/tree/main/packages/x -> the packages/x folder
        if len(parts) > 4 and parts[2] == "tree":
            subdir = "/".join(parts[4:])
        return Source("github", parts[0], parts[1].removesuffix(".git"), subdir=subdir)
    # GitLab groups nest; the project path ends at "/-/" when a link goes deeper.
    if "-" in parts:
        parts = parts[: parts.index("-")]
    if len(parts) < 2:
        return None
    return Source("gitlab", "/".join(parts[:-1]), parts[-1].removesuffix(".git"))


# Input: path (str), commit (str | None)
# Output: Source
# Processing: A Hugging Face source from a repo path such as spaces/owner/name or owner/model.
# Changed by: Claude Code
# Date: 2026-12-11
def hf_source(path: str, commit: str | None = None) -> Source:
    parts = [p for p in path.split("/") if p]
    kind = "models"
    if parts and parts[0] in HF_KINDS:
        kind = parts.pop(0)
    if len(parts) < 2:
        raise ConnectorError(f"a Hugging Face source needs owner/name: {path!r}")
    if len(parts) > 2 and parts[2] in ("blob", "tree", "resolve"):
        commit = commit or (parts[3] if len(parts) > 3 and re.fullmatch(r"[0-9a-f]{40}", parts[3]) else None)
    return Source("huggingface", parts[0], parts[1], kind=kind, commit=commit)


# Input: spec (str)
# Output: Source
# Processing: Parse a spec or URL for a code host (not a registry), with an optional @commit pin.
# Changed by: Claude Code
# Date: 2026-12-11
def parse_spec(spec: str) -> Source:
    text = (spec or "").strip()
    if not text:
        raise ConnectorError("empty source")
    hf = _HF_URL.match(text)
    if hf:
        return hf_source(hf["path"])
    found = repo_from_url(text)
    if found:
        return found
    if ":" not in text:
        raise ConnectorError(f"name the place too, such as github:{text} or pypi:{text}")
    where, _, rest = text.partition(":")
    where = where.lower()
    commit = None
    if "@" in rest and where in ("github", "gitlab", "hf", "huggingface"):
        rest, _, commit = rest.rpartition("@")
    if where in ("hf", "huggingface"):
        return hf_source(rest, commit)
    if where in ("github", "gitlab"):
        parts = [p for p in rest.split("/") if p]
        if len(parts) < 2:
            raise ConnectorError(f"{where} sources are owner/repo: {spec!r}")
        return Source(where, "/".join(parts[:-1]), parts[-1], commit=commit or None)
    raise ConnectorError(f"unknown place {where!r}: use github, gitlab, hf, pypi or npm")


# Input: name (str), fetch_json (FetchJson)
# Output: Source
# Processing: The source repository a PyPI package names in its project URLs.
# Changed by: Claude Code
# Date: 2026-12-11
def pypi_source(name: str, fetch_json: FetchJson = http_json) -> Source:
    data = fetch_json(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json")
    if not data:
        raise ConnectorError(f"no PyPI package named {name!r}")
    info = data.get("info") or {}
    urls = list((info.get("project_urls") or {}).items())
    # Prefer the links labelled as the code, then anything else, then the home page.
    urls.sort(key=lambda item: 0 if re.search(r"source|code|repo|github|gitlab", item[0], re.I) else 1)
    for _, url in [*urls, ("home", info.get("home_page") or "")]:
        found = repo_from_url(url or "")
        if found:
            return replace(found, via=f"pypi:{name}")
    raise ConnectorError(f"PyPI package {name!r} does not link a GitHub or GitLab repository")


# Input: name (str), fetch_json (FetchJson)
# Output: Source
# Processing: The source repository (and folder, for a monorepo package) an npm package names.
# Changed by: Claude Code
# Date: 2026-12-11
def npm_source(name: str, fetch_json: FetchJson = http_json) -> Source:
    data = fetch_json(f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='@')}")
    if not data:
        raise ConnectorError(f"no npm package named {name!r}")
    latest = (data.get("dist-tags") or {}).get("latest")
    version = (data.get("versions") or {}).get(latest) or {}
    repository = version.get("repository") or data.get("repository") or {}
    if isinstance(repository, str):
        repository = {"url": repository}
    url = repository.get("url") or ""
    if re.fullmatch(r"[\w.-]+/[\w.-]+", url):
        url = f"https://github.com/{url}"  # npm shorthand: "owner/repo"
    url = re.sub(r"^github:", "https://github.com/", url)
    found = repo_from_url(url) or repo_from_url(data.get("homepage") or "")
    if not found:
        raise ConnectorError(f"npm package {name!r} does not link a GitHub or GitLab repository")
    subdir = (repository.get("directory") or found.subdir or "").strip("/")
    return replace(found, subdir=subdir, via=f"npm:{name}")


# Input: spec (str), fetch_json (FetchJson)
# Output: Source
# Processing: Resolve any spec to a code source, looking registry packages up on PyPI or npm.
# Changed by: Claude Code
# Date: 2026-12-11
def resolve(spec: str, *, fetch_json: FetchJson = http_json) -> Source:
    where, _, name = (spec or "").strip().partition(":")
    if where.lower() == "pypi" and name:
        return pypi_source(name.strip(), fetch_json)
    if where.lower() == "npm" and name:
        return npm_source(name.strip(), fetch_json)
    return parse_spec(spec)


# -- Discovery ----------------------------------------------------------------------

GITHUB_LANGUAGES = {"cpp": "c++", "typescript": "typescript", "javascript": "javascript", "python": "python",
                    "css": "css", "html": "html", "cuda": "cuda"}


# Input: spdx (str | None)
# Output: tuple[bool, str]
# Processing: Whether a licence passes the gate, and the reason.
# Changed by: Claude Code
# Date: 2026-12-11
def verdict_of(spdx: str | None) -> tuple[bool, str]:
    verdict = classify_license(spdx)
    return verdict.usable, verdict.reason


# Input: where (str), query (str), language (str | None), limit (int), kind (str), fetch_json (FetchJson)
# Output: list[Found]
# Processing: Search one place for repositories matching a query; each result says whether its licence passes the gate.
# Changed by: Claude Code
# Date: 2026-12-11
def discover(
    where: str, query: str, *, language: str | None = None, limit: int = 10,
    kind: str = "spaces", fetch_json: FetchJson = http_json,
) -> list[Found]:
    """Nothing is downloaded: this lists candidates for :func:`ml.ingest.library.add`.

    The licence shown is what the host reports. The gate runs again on the
    fetched files, because a host's detection is advisory.
    """
    where = where.lower()
    limit = max(1, min(int(limit), 50))
    if where == "github":
        return _discover_github(query, language, limit, fetch_json)
    if where == "gitlab":
        return _discover_gitlab(query, limit, fetch_json)
    if where in ("hf", "huggingface"):
        return _discover_huggingface(query, kind, limit, fetch_json)
    if where == "npm":
        return _discover_npm(query, limit, fetch_json)
    raise ConnectorError(f"cannot search {where!r}: use one of {', '.join(WHERE)} (PyPI packages are named directly, pypi:name)")


# Input: query (str), language (str | None), limit (int), fetch_json (FetchJson)
# Output: list[Found]
# Processing: GitHub repository search, narrowed to permissive licences server-side and re-checked per result.
# Changed by: Claude Code
# Date: 2026-12-11
def _discover_github(query: str, language: str | None, limit: int, fetch_json: FetchJson) -> list[Found]:
    terms = [query.strip(), "archived:false", "stars:>20"]
    if language:
        terms.append(f"language:{GITHUB_LANGUAGES.get(language.lower(), language)}")
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": " ".join(t for t in terms if t), "sort": "stars", "order": "desc", "per_page": min(limit * 3, 100)}
    )
    data = fetch_json(url, headers=github_headers()) or {}
    results: list[Found] = []
    for item in data.get("items", []):
        spdx = (item.get("license") or {}).get("spdx_id")
        ok, reason = verdict_of(spdx)
        owner, _, repo = item["full_name"].partition("/")
        results.append(Found(
            Source("github", owner, repo), description=item.get("description") or "",
            license=spdx, stars=item.get("stargazers_count"), language=item.get("language"),
            updated=item.get("pushed_at"), eligible=ok, reason=reason,
        ))
    # Eligible first, then by stars: the licence filter is not a search qualifier
    # GitHub honours for several licences at once, so it is applied here.
    results.sort(key=lambda f: (not f.eligible, -(f.stars or 0)))
    return results[:limit]


# Input: query (str), limit (int), fetch_json (FetchJson)
# Output: list[Found]
# Processing: GitLab project search, with each project's licence looked up.
# Changed by: Claude Code
# Date: 2026-12-11
def _discover_gitlab(query: str, limit: int, fetch_json: FetchJson) -> list[Found]:
    url = "https://gitlab.com/api/v4/projects?" + urllib.parse.urlencode(
        {"search": query, "order_by": "star_count", "sort": "desc", "per_page": limit, "simple": "true"}
    )
    results: list[Found] = []
    for item in fetch_json(url) or []:
        detail = fetch_json(f"https://gitlab.com/api/v4/projects/{item['id']}?license=true") or {}
        licence = detail.get("license") or {}
        spdx = licence.get("key")
        ok, reason = verdict_of(spdx)
        namespace, _, name = item["path_with_namespace"].rpartition("/")
        results.append(Found(
            Source("gitlab", namespace, name), description=item.get("description") or "",
            license=licence.get("nickname") or spdx, stars=item.get("star_count"),
            updated=item.get("last_activity_at"), eligible=ok, reason=reason,
        ))
    return results


# Input: info (dict)
# Output: str | None
# Processing: The licence a Hugging Face repo declares, from its card or its license: tag.
# Changed by: Claude Code
# Date: 2026-12-11
def hf_declared_license(info: dict[str, Any]) -> str | None:
    card = info.get("cardData") or {}
    declared = card.get("license")
    if isinstance(declared, list):
        declared = declared[0] if len(declared) == 1 else None
    if not declared:
        for tag in info.get("tags") or []:
            if isinstance(tag, str) and tag.startswith("license:"):
                declared = tag.split(":", 1)[1]
                break
    return declared or None


# Input: info (dict)
# Output: list[str]
# Processing: The code files in a Hugging Face repo listing, those the extractor can read.
# Changed by: Claude Code
# Date: 2026-12-11
def hf_code_files(info: dict[str, Any]) -> list[str]:
    names = [s.get("rfilename", "") for s in info.get("siblings") or []]
    return [n for n in names if language_for_path(n)][:HF_MAX_FILES]


# Input: query (str), kind (str), limit (int), fetch_json (FetchJson)
# Output: list[Found]
# Processing: Hugging Face search for Spaces, models or datasets that hold code, with their declared licences.
# Changed by: Claude Code
# Date: 2026-12-11
def _discover_huggingface(query: str, kind: str, limit: int, fetch_json: FetchJson) -> list[Found]:
    kind = kind if kind in HF_KINDS else "spaces"
    url = f"https://huggingface.co/api/{kind}?" + urllib.parse.urlencode(
        {"search": query, "limit": min(limit * 5, 100), "full": "true", "sort": "likes", "direction": "-1"}
    )
    results: list[Found] = []
    for info in fetch_json(url) or []:
        code = hf_code_files(info)
        if not code:
            continue  # weights or a static page: nothing for the library
        spdx = hf_declared_license(info)
        ok, reason = verdict_of(spdx)
        owner, _, name = info["id"].partition("/")
        results.append(Found(
            Source("huggingface", owner, name, kind=kind), description=(info.get("cardData") or {}).get("title") or "",
            license=spdx, stars=info.get("likes"), updated=info.get("lastModified"), eligible=ok,
            reason=reason + ("" if not ok else " (declared in the card; confirm before shipping)"),
            extra={"code_files": len(code), "sdk": info.get("sdk")},
        ))
    results.sort(key=lambda f: (not f.eligible, -(f.stars or 0)))
    return results[:limit]


# Input: query (str), limit (int), fetch_json (FetchJson)
# Output: list[Found]
# Processing: npm package search; each result resolves to its repository and the package's declared licence.
# Changed by: Claude Code
# Date: 2026-12-11
def _discover_npm(query: str, limit: int, fetch_json: FetchJson) -> list[Found]:
    url = "https://registry.npmjs.org/-/v1/search?" + urllib.parse.urlencode({"text": query, "size": limit})
    results: list[Found] = []
    for item in (fetch_json(url) or {}).get("objects", []):
        package = item.get("package") or {}
        found = repo_from_url((package.get("links") or {}).get("repository") or "")
        if not found:
            continue
        spdx = package.get("license")
        ok, reason = verdict_of(spdx)
        results.append(Found(
            replace(found, via=f"npm:{package['name']}"), description=package.get("description") or "",
            license=spdx, updated=package.get("date"), eligible=ok, reason=reason,
            extra={"package": package.get("name"), "downloads": (item.get("downloads") or {}).get("monthly")},
        ))
    return results


# -- Fetching -------------------------------------------------------------------------


# Input: source (Source), dest (Path), run (Callable)
# Output: Path
# Processing: Shallow-fetch one commit of a git repository into dest (the pinned one, or the default branch's head).
# Changed by: Claude Code
# Date: 2026-12-11
def clone_git(source: Source, dest: Path, run: Callable[..., Any] = subprocess.run) -> Path:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}

    # Input: *args (str)
    # Output: Any
    # Processing: Run one git command in dest, raising ConnectorError with git's message when it fails.
    # Changed by: Claude Code
    # Date: 2026-12-11
    def git(*args: str) -> Any:
        done = run(["git", "-C", str(dest), *args], capture_output=True, text=True, env=env)
        if done.returncode != 0:
            raise ConnectorError(f"git {args[0]} failed for {source.url}: {(done.stderr or '').strip()[:300]}")
        return done

    dest.mkdir(parents=True, exist_ok=True)
    if not (dest / ".git").exists():
        git("init", "-q")
        git("remote", "add", "origin", f"{source.url}.git")
    elif source.commit:
        head = git("rev-parse", "HEAD").stdout.strip()
        if head == source.commit:
            return dest
    git("fetch", "-q", "--depth", "1", "origin", source.commit or "HEAD")
    git("checkout", "-q", "--force", "FETCH_HEAD")
    return dest


_LICENSE_TEXT_CACHE: dict[str, str | None] = {}


# Input: spdx (str), fetch_json (FetchJson)
# Output: str | None
# Processing: The standard text of a licence, from GitHub's licence catalogue, or None when it has none.
# Changed by: Claude Code
# Date: 2026-12-11
def canonical_license_text(spdx: str, fetch_json: FetchJson = http_json) -> str | None:
    key = spdx.lower()
    if key not in _LICENSE_TEXT_CACHE:
        data = fetch_json(f"https://api.github.com/licenses/{key}", headers=github_headers()) or {}
        _LICENSE_TEXT_CACHE[key] = data.get("body")
    return _LICENSE_TEXT_CACHE[key]


# Input: source (Source), dest (Path), fetch_json (FetchJson), download (Callable)
# Output: LocalRepo
# Processing: Download a Hugging Face repo's code files at one SHA, with its licence (shipped file or declared in the card).
# Changed by: Claude Code
# Date: 2026-12-11
def hf_snapshot(
    source: Source, dest: Path, *, fetch_json: FetchJson = http_json,
    download: Callable[..., bytes | None] = http_bytes,
) -> LocalRepo:
    kind = source.kind or "models"
    api = f"https://huggingface.co/api/{kind}/{source.owner}/{source.repo}"
    info = fetch_json(api + (f"/revision/{source.commit}" if source.commit else ""))
    if not info:
        raise ConnectorError(f"Hugging Face has no {kind[:-1]} {source.owner}/{source.repo}")
    sha = info.get("sha") or source.commit
    if not sha:
        raise ConnectorError(f"Hugging Face did not report a commit for {source.url}")
    web = "https://huggingface.co" + ("" if kind == "models" else f"/{kind}")
    files_root = f"{web}/{source.owner}/{source.repo}/resolve/{sha}/"

    dest.mkdir(parents=True, exist_ok=True)
    names = [s.get("rfilename", "") for s in info.get("siblings") or []]
    license_text, basis = "", "file"
    for name in names:
        if "/" not in name and name.upper().startswith(("LICENSE", "LICENCE", "COPYING")):
            body = download(files_root + urllib.parse.quote(name))
            license_text = body.decode("utf-8", "replace") if body else ""
            break
    spdx = detect_license(license_text) if license_text else None
    if spdx is None:
        declared = hf_declared_license(info)
        verdict = classify_license(declared)
        standard = canonical_license_text(verdict.spdx_id, fetch_json) if verdict.usable else None
        if standard:
            basis = "declared"
            license_text = (
                f"Licence declared as {verdict.spdx_id} in the metadata of {source.url} at {sha}; "
                f"the repository ships no licence file. The standard {verdict.spdx_id} text follows.\n\n{standard}"
            )
    else:
        verdict = classify_license(spdx)

    for name in hf_code_files(info) if verdict.usable else []:
        body = download(files_root + urllib.parse.quote(name))
        if body is None:
            continue
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    (dest / ".plovane-source.json").write_text(json.dumps({"url": source.url, "sha": sha}))
    return LocalRepo(
        root=dest, owner=source.owner, repo=source.repo, commit_sha=sha,
        license_text=license_text, verdict=verdict,
        copyright_holder=extract_copyright_holder(license_text) if basis == "file" else None,
        host="huggingface", base_url=web, blob="blob", license_basis=basis,
    )


# Input: source (Source), dest_root (Path), fetch_json (FetchJson), download (Callable), run (Callable)
# Output: LocalRepo
# Processing: Fetch a source's code pinned to a commit and read its licence; the caller checks repo.verdict before harvesting.
# Changed by: Claude Code
# Date: 2026-12-11
def fetch(
    source: Source, *, dest_root: Path | None = None, fetch_json: FetchJson = http_json,
    download: Callable[..., bytes | None] = http_bytes, run: Callable[..., Any] = subprocess.run,
) -> LocalRepo:
    dest = (dest_root or SOURCES_DIR) / source.folder
    if source.host == "huggingface":
        return hf_snapshot(source, dest, fetch_json=fetch_json, download=download)
    clone_git(source, dest, run)
    repo = open_repo(dest)
    if repo is None:
        raise ConnectorError(f"could not read the clone of {source.url}")
    # The source's own names: open_repo reads them off the remote, which loses nested GitLab groups.
    repo = replace(repo, owner=source.owner, repo=source.repo, subdir=source.subdir)
    if source.subdir and not repo.verdict.usable:
        # A monorepo package can carry its own licence beside its code.
        text = read_license_file(dest / source.subdir)
        if text:
            repo = replace(repo, license_text=text, verdict=classify_license(detect_license(text)),
                           copyright_holder=extract_copyright_holder(text))
    if source.subdir and not (dest / source.subdir).is_dir():
        raise ConnectorError(f"{source.url} has no folder {source.subdir!r}")
    return repo
