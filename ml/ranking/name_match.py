"""Does a library entry's name say what the query asks for?

"debounce a function" and an entry named ``debounce`` is the strongest
evidence a search can get, and the learned stages can still miss it: keyword
search spreads the word over every file that mentions it, and the vector
search reads descriptions. This module turns that evidence into a number the
pipeline can use, so an entry named for the task always reaches the
cross-encoder and gets a fair look at the top.
"""

from __future__ import annotations

import re

STOPWORDS = frozenset(
    "a an the of to in into on for from with by and or as at is it its be this that these those "
    "using use my our your some any all each every one two number numbers "
    "so only once most per than then when while until after before without within given just very also but if".split()
)
"""Grammar words, never what a request is about: "once" in "runs at most once per interval" asks for a throttle, so a
function named once (run a function a single time) is not named for it."""
GENERIC = frozenset(
    "function func fn get set is has make do run value values data item items thing object obj "
    "string str list array dict map new create helper util utils main call apply load id default "
    "init setup handle handler process result key keys type types file files name names".split()
)
"""Words that name half the library; matching one of them alone says nothing."""


# Input: word (str)
# Output: str
# Processing: A crude stem: plural and common verb endings off, so "chunks" meets "chunk".
# Changed by: Claude Code
# Date: 2026-12-16
def stem(word: str) -> str:
    for suffix in ("ing", "ies", "es", "ed", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return word


# Input: name (str)
# Output: list[str]
# Processing: The words of an identifier: camelCase, PascalCase, snake_case and kebab-case split and lowercased.
# Changed by: Claude Code
# Date: 2026-12-16
def name_words(name: str) -> list[str]:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", name))
    return [w.lower() for w in re.split(r"[\s_\-.:$]+", spaced) if w]


# Input: query (str)
# Output: set[str]
# Processing: The stemmed content words of a query.
# Changed by: Claude Code
# Date: 2026-12-16
def query_words(query: str) -> set[str]:
    words = set()
    for word in re.findall(r"[A-Za-z][A-Za-z0-9]*", query):
        words.update(stem(w) for w in name_words(word))
    return {w for w in words if w not in STOPWORDS}


# Input: name (str), words (set[str])
# Output: float
# Processing: 1.0 when every content word of the name is in the query and one is specific (a config file's kind words never are); 0.5 for a specific partial match; else 0.
# Changed by: Claude
# Date: 2026-12-21
def name_match(name: str, words: set[str]) -> float:
    parts = [stem(w) for w in name_words(name.lstrip("_")) if w not in STOPWORDS]
    if not parts:
        return 0.0
    specific = [p for p in parts if p not in GENERIC and len(p) >= 3]
    if is_file_name(name):  # "Dockerfile" or "ci.yml" names the kind of file, which every template of it shares
        specific = [p for p in specific if p not in FILE_KIND_WORDS]
    hits = [p for p in parts if p in words]
    if not specific or not any(p in words for p in specific):
        return 0.0
    return 1.0 if len(hits) == len(parts) else 0.5


# Input: query (str), name (str), description (str)
# Output: bool
# Processing: Whether a specific word of the query (stemmed, not generic) appears in the entry's name or description.
# Changed by: Claude Code
# Date: 2026-12-16
def shares_words(query: str, name: str, description: str) -> bool:
    wanted = {w for w in query_words(query) if w not in GENERIC and len(w) >= 3}
    if not wanted:
        return True  # a query of generic words only: nothing to check against
    have = {stem(w) for w in name_words(name)} | query_words(description or "")
    return bool(wanted & have)


RARE_NAME_COUNT = 5
"""A name word used by at most this many library entries (names and descriptions) names one specific thing."""


# Input: entries (Iterable of objects with name and description)
# Output: collections.Counter
# Processing: For each stemmed word, how many entries use it in their name or description.
# Changed by: Claude Code
# Date: 2026-12-16
def word_counts(entries) -> "collections.Counter[str]":
    import collections

    counts: collections.Counter[str] = collections.Counter()
    for entry in entries:
        counts.update(query_words(entry.description or "") | {stem(w) for w in name_words(entry.name)})
    return counts


# Input: name (str), counts (Counter)
# Output: bool
# Processing: Whether every specific word of the name is rare in the library ("debounce" yes, "read" no).
# Changed by: Claude Code
# Date: 2026-12-16
def rare_name(name: str, counts) -> bool:
    parts = [stem(w) for w in name_words(name.lstrip("_")) if w not in STOPWORDS]
    parts = [p for p in parts if p not in GENERIC]
    return bool(parts) and all(counts.get(p, 0) <= RARE_NAME_COUNT for p in parts)


# Input: query (str), name (str), description (str), counts (dict), common (int)
# Output: bool
# Processing: True when a result shares words with the request but every shared word is used by more than common entries.
# Changed by: Claude Code
# Date: 2026-12-16
def common_words_only(query: str, name: str, description: str, counts, common: int) -> bool:
    if name_match(name, query_words(query)) == 1.0:
        return False  # its whole name is in the request: the strongest sign there is
    wanted = {w for w in query_words(query) if w not in GENERIC and len(w) >= 3}
    have = {stem(w) for w in name_words(name)} | query_words(description or "")
    shared = wanted & have
    return bool(shared) and all(counts.get(w, 0) > common for w in shared)


KEY_WORDS = 2
"""How many of a request's rarest words make up what it is about ("roman" and "numeral" in "convert an integer to a Roman numeral")."""
KEY_PREFIX = 5
"""Two words that start with the same this many letters count as one ("ellipsis" and "ellipsize")."""
KEY_RARE = 10
"""A request word used by at most this many library entries names the thing itself ("email", "debounce"): a result
that lacks it is about something else, whatever else it shares."""
"""Two words that start with the same this many letters count as one ("ellipsis" and "ellipsize")."""


# Input: query (str), name (str), description (str), counts (dict)
# Output: bool
# Processing: True when the result's name and description carry none of the request's rarest specific words (by library word counts), so it is likely about something else.
# Changed by: Claude Code
# Date: 2026-12-18
def misses_key_words(query: str, name: str, description: str, counts) -> bool:
    wanted = sorted((w for w in query_words(query) if w not in GENERIC and len(w) >= 3), key=lambda w: (counts.get(w, 0), w))
    if not wanted:
        return False
    have = {stem(w) for w in name_words(name)} | query_words(description or "")
    if counts.get(wanted[0], 0) <= KEY_RARE and not carried(wanted[0], have):
        return True  # the request's own rare word is absent: bsc_address for "a valid email address"
    return not any(carried(word, have) for word in wanted[:KEY_WORDS])


# Input: word (str), have (set[str])
# Output: bool
# Processing: Whether a stemmed word, or one starting with the same KEY_PREFIX letters, is among a result's words.
# Changed by: Claude Code
# Date: 2026-12-18
def carried(word: str, have: set[str]) -> bool:
    return word in have or (len(word) >= KEY_PREFIX and any(h[:KEY_PREFIX] == word[:KEY_PREFIX] for h in have))


PREDICATE = re.compile(r"^_*(is|has|can|should|check|validate|valid|verify)(_|[A-Z]|$)")
"""A function that answers yes or no about its input (is_uuid, hasKey, validate_email)."""
CHECK_NAME_WORDS = frozenset({"validator", "checker", "validate", "verify", "verifier"})
"""Name words that make any function a check (uuid_validator)."""
ASKS_A_CHECK = frozenset("is are has have can check checks whether valid validate validates verify test tests if".split())
"""Words that make a request ask for a yes-or-no answer."""


# Input: query (str), name (str)
# Output: bool
# Processing: True when the result is a yes-or-no check (is_uuid) but the request asks for something to be made or done ("generate a UUID").
# Changed by: Claude Code
# Date: 2026-12-18
def wrong_kind(query: str, name: str) -> bool:
    checks = bool(PREDICATE.match(name)) or bool({w.lower() for w in name_words(name)} & CHECK_NAME_WORDS)
    return checks and not (set(re.findall(r"[a-z]+", query.lower())) & ASKS_A_CHECK)


ECOSYSTEMS = {
    "python": "python pytest flake8 pip pipenv poetry uv pyproject conda django flask fastapi gunicorn uvicorn setuptools tox pylint mypy ruff",
    "node": "node nodejs npm npx yarn pnpm jest webpack express javascript typescript bun vite",
    "go": "go golang",
    "rust": "rust cargo clippy rustc rustup",
    "java": "java maven gradle ant jvm",
    "kotlin": "kotlin",
    "scala": "scala sbt",
    "clojure": "clojure lein leiningen",
    "ruby": "ruby rails gem bundler rake jekyll",
    "php": "php composer laravel symfony",
    "dotnet": "dotnet csharp fsharp nuget msbuild aspnet",
    "powershell": "powershell pwsh",
    "elixir": "elixir phoenix",
    "erlang": "erlang rebar",
    "swift": "swift xcode cocoapods",
    "dart": "dart flutter",
    "haskell": "haskell cabal",
    "deno": "deno",
    "perl": "perl cpan",
    "cpp": "cpp cmake",
}
"""Language ecosystems a config template is written for, and the words (tools, runtimes, frameworks, package
managers) that name each. A CI workflow, Dockerfile or project file is built around one ecosystem: one for Clojure
does not run a Python project, however much else ("CI", "workflow", "on push") it shares."""
ECOSYSTEM_OF = {word: eco for eco, words in ECOSYSTEMS.items() for word in words.split()}
"""Each ecosystem word, mapped to its ecosystem."""
FILE_KIND_WORDS = frozenset("dockerfile docker compose yml yaml toml json ci workflow workflows github action actions".split())
"""Words that name the kind of config file (a Dockerfile, a compose or CI file), never what it is for: every template
of that kind carries them, so a template named Dockerfile is not "named for" "Dockerfile for a Node.js web server"."""


# Input: text (str)
# Output: set[str]
# Processing: The ecosystems (python, node, go, rust, ...) a text names, by their words.
# Changed by: Claude
# Date: 2026-12-21
def ecosystems(text: str) -> set[str]:
    words = {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]*", text or "")}
    words |= {w for word in list(words) for w in name_words(word)}
    return {ECOSYSTEM_OF[w] for w in words if w in ECOSYSTEM_OF}


# Input: query (str), name (str), description (str)
# Output: int
# Processing: 1 when the template's ecosystems include one the request names, -1 when both name ecosystems and none is shared, else 0.
# Changed by: Claude
# Date: 2026-12-21
def ecosystem_fit(query: str, name: str, description: str) -> int:
    wanted = ecosystems(query)
    have = ecosystems(f"{name} {description or ''}")
    if not wanted or not have:
        return 0  # "docker compose with postgres" names no ecosystem; a bare compose file has none to conflict
    return 1 if wanted & have else -1


# Input: name (str)
# Output: bool
# Processing: Whether a name is a config file's path (python-app.yml, backend/Dockerfile, Cargo.toml) rather than an identifier.
# Changed by: Claude
# Date: 2026-12-21
def is_file_name(name: str) -> bool:
    base = name.rsplit("/", 1)[-1].lower()
    return "/" in name or base in {"dockerfile", "containerfile"} or base.endswith((".yml", ".yaml", ".toml", ".json"))


RARE_PART_SHARE = 0.06
"""A query word carried by more than this share of config templates (build, test, push, version, web, backend) is
not a part the request names: nearly every template has it, so finding it says nothing about fit."""
MIN_PARTS = 2
"""A request naming fewer parts than this is not scored for coverage: one rare word ("several Node versions") is
as likely filler as a service, and one word cannot tell a full template from a partial one."""


# Input: entries (Iterable[Entry])
# Output: dict[str, float]
# Processing: The share of config templates (yaml, dockerfile, toml) whose name, description or code uses each stemmed word.
# Changed by: Claude
# Date: 2026-12-21
def template_word_shares(entries) -> dict[str, float]:
    import collections

    counts: collections.Counter[str] = collections.Counter()
    total = 0
    for entry in entries:
        if (entry.language or "").lower() in {"yaml", "dockerfile", "toml"}:
            total += 1
            counts.update(query_words(f"{entry.name} {entry.description or ''} {entry.code or ''}"))
    return {word: n / total for word, n in counts.items()} if total else {}


# Input: query (str), shares (dict[str, float] | None)
# Output: set[str]
# Processing: The parts a config request names (services, tools, steps: postgres, adminer, pytest), stemmed, without file-kind, generic or common template words.
# Changed by: Claude
# Date: 2026-12-21
def requested_parts(query: str, shares: dict | None = None) -> set[str]:
    return {w for w in query_words(query) if len(w) >= 3 and w not in GENERIC and w not in FILE_KIND_WORDS
            and (shares is None or shares.get(w, 0.0) <= RARE_PART_SHARE)}


# Input: query (str), text (str), shares (dict[str, float] | None)
# Output: float
# Processing: Share of the parts a config request names that appear in a template's text (name, description and code); 0 when it names fewer than MIN_PARTS.
# Changed by: Claude
# Date: 2026-12-21
def parts_covered(query: str, text: str, shares: dict | None = None) -> float:
    """"docker compose with postgres, adminer and a backend service": a compose file with postgres and adminer covers
    1.0, a postgres-only one 1/2 (backend and service are in too many templates to count). Words are stemmed the same
    way on both sides; a request naming no part covers 0."""
    wanted = requested_parts(query, shares)
    if len(wanted) < MIN_PARTS:
        return 0.0
    return len(wanted & query_words(text or "")) / len(wanted)
