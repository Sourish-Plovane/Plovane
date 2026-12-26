"""A free, deterministic whiteboard baseline: no model, just the project's folders, imports and config.

What the trained whiteboard model has to beat. From a project checked out at its pinned
commit it draws ``/sketch`` lines the way the model answers:

* boxes  -- the main areas of the code (folders below holders like src/ or packages/, by lines
  of code; tests, docs, examples, config and vendored code skipped), split one level further
  when a project has too few, 4 to 14 in all, named from the folder (cleaned, or the README's
  heading for it when asked: off by default, it scored lower);
* arrows -- real imports between those areas (importer -> imported), plus arrows to outside
  services (databases, queues, APIs) found in the dependency files and imported by an area;
* externals -- Redis, PostgreSQL, Kafka, OpenAI, Stripe ... from package.json, requirements,
  pyproject, go.mod, Cargo.toml, docker-compose.

``tree`` mode uses only the file list and README (the model's own input: no imports, files
counted instead of lines). ``oracle`` draws the authors' boxes that the file tree can name,
and their arrows: the best any answer built from the tree's names can score.

    python -m ml.whiteboard_data.baseline --out DIR [--clones DIR ...] [--answers 14b=predictions.jsonl]

Scores every held-out diagram with ``evaluate.score_sketch`` (vs the authors' diagram) and
``check.check`` (vs the code), and writes ``DIR/baseline_results.json`` and the answers.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from ml.whiteboard_data.harvest import EXAMPLES, ROOT, words

SKIP_DIRS = {".git", "node_modules", "vendor", "vendors", "dist", "build", "target", "out", ".next", "__pycache__",
             ".venv", "venv", "env", "site-packages", "third_party", "thirdparty", "external", "coverage", "bin",
             "obj", "public", "static", "assets", "migrations", "generated", "gen"}
NOISE_DIRS = {"test", "tests", "__tests__", "spec", "specs", "testing", "e2e", "docs", "doc", "documentation",
              "example", "examples", "sample", "samples", "demo", "demos", "fixtures", "benchmark", "benchmarks",
              "bench", "scripts", "script", "tools", "config", "configs", "deploy", "deployment", "ci", "hack",
              "mocks", "mock", "stories", "storybook", "locales", "i18n", "types", "typings", "@types", "utils", "util",
              "helpers", "helper", "constants", "styles", "theme", "icons", "images", "notebooks", "experiments_old"}
"""Folders that are not architecture: tests, docs, examples, config and build scripts."""
CONTAINERS = {"src", "lib", "libs", "packages", "apps", "internal", "pkg", "cmd", "services", "modules", "source",
              "main", "java", "kotlin", "com", "org", "io", "net", "app", "crates", "projects", "components"}
"""Folders that only hold the real parts: the areas are the folders inside them (as in check.area_of)."""
TEST_FILE = re.compile(r"([._-](test|spec)s?\.[a-z]+$)|(^|/)test_[^/]+$|(^|/)conftest\.py$|\.d\.ts$|"
                       r"(^|/)(setup|manage|noxfile|fabfile)\.py$|(^|/)[^/]*\.config\.[cm]?[jt]s$")
CODE_FILE = re.compile(r"\.(py|[cm]?[jt]sx?|go|rs|java|kt|kts|swift|rb|php|cs|fs|cpp|cc|cxx|c|h|hpp|m|mm|scala|"
                       r"dart|vue|svelte|lua|ex|exs|erl|clj|hs|ml|zig|nim|jl|r|sol|groovy|ps1)$", re.IGNORECASE)
"""Source files by extension (the whiteboard's own language_of leaves out Go, Rust, C#, Ruby and PHP)."""
ACRONYMS = {"api", "ui", "cli", "db", "llm", "mcp", "sdk", "rpc", "grpc", "http", "sql", "ai", "ml", "gui", "tui",
            "aws", "gcp", "io", "ws", "rag", "orm", "jwt", "ssr", "url", "id", "os", "vm", "p2p", "ocr", "tts",
            "stt", "nlp", "etl", "crm", "cms", "erp", "sse", "mq", "iot", "gpu", "cpu"}
EXTERNALS: dict[str, tuple[str, str]] = {}
"""Dependency name (as written in a dependency file) -> (sketch kind, box name)."""
for _kind, _name, _keys in (
        ("database", "Redis", "redis ioredis redis-py aioredis go-redis"),
        ("database", "PostgreSQL", "pg psycopg2 psycopg psycopg2-binary asyncpg postgres postgresql pgx lib/pq "
                                   "postgres-js tokio-postgres"),
        ("database", "MySQL", "mysql mysql2 pymysql mysqlclient aiomysql go-sql-driver/mysql"),
        ("database", "MongoDB", "mongodb mongoose pymongo motor mongo-driver"),
        ("database", "SQLite", "sqlite3 better-sqlite3 sqlite aiosqlite rusqlite go-sqlite3"),
        ("database", "Elasticsearch", "elasticsearch @elastic/elasticsearch"),
        ("database", "Supabase", "supabase @supabase/supabase-js"),
        ("database", "ChromaDB", "chromadb"), ("database", "Qdrant", "qdrant-client @qdrant/js-client-rest"),
        ("database", "Pinecone", "pinecone pinecone-client @pinecone-database/pinecone"),
        ("database", "Neo4j", "neo4j neo4j-driver"), ("database", "DynamoDB", "@aws-sdk/client-dynamodb"),
        ("queue", "Kafka", "kafka kafkajs confluent-kafka kafka-python aiokafka sarama"),
        ("queue", "RabbitMQ", "amqplib pika aio-pika rabbitmq amqp"), ("queue", "Celery", "celery"),
        ("queue", "BullMQ", "bullmq bull"), ("queue", "NATS", "nats nats-py nats.go"),
        ("external", "OpenAI", "openai"), ("external", "Anthropic Claude", "anthropic @anthropic-ai/sdk"),
        ("external", "Gemini", "google-generativeai @google/generative-ai @google/genai google-genai"),
        ("external", "Ollama", "ollama"), ("external", "Stripe", "stripe"),
        ("external", "Firebase", "firebase firebase-admin"), ("external", "AWS S3", "@aws-sdk/client-s3 boto3"),
        ("external", "Telegram", "python-telegram-bot telegraf aiogram node-telegram-bot-api"),
        ("external", "Discord", "discord.js discord.py"), ("external", "Slack", "@slack/bolt slack-sdk slack_bolt"),
        ("external", "Twilio", "twilio"), ("external", "GitHub API", "@octokit/rest octokit pygithub"),
        ("external", "Hugging Face", "transformers huggingface-hub @huggingface/inference")):
    for _key in _keys.split():
        EXTERNALS[_key] = (_kind, _name)
INFRA = {"Redis": ("database", "redis"), "PostgreSQL": ("database", "postgres|postgresql|postgre"),
         "MySQL": ("database", "mysql"), "MongoDB": ("database", "mongodb|mongo"), "SQLite": ("database", "sqlite"),
         "Elasticsearch": ("database", "elasticsearch"), "Supabase": ("database", "supabase"),
         "TimescaleDB": ("database", "timescaledb"), "ClickHouse": ("database", "clickhouse"),
         "DynamoDB": ("database", "dynamodb"), "Neo4j": ("database", "neo4j"), "Qdrant": ("database", "qdrant"),
         "ChromaDB": ("database", "chromadb|chroma"), "Pinecone": ("database", "pinecone"), "MinIO": ("database", "minio"),
         "Kafka": ("queue", "kafka"), "RabbitMQ": ("queue", "rabbitmq"), "Celery": ("queue", "celery"),
         "NATS": ("queue", "nats"), "MQTT": ("queue", "mqtt|mosquitto"), "SQS": ("queue", "sqs"),
         "OpenAI": ("external", "openai|gpt-4o|gpt-4"), "Claude": ("external", "anthropic|claude"),
         "Gemini": ("external", "gemini"), "Ollama": ("external", "ollama"), "Stripe": ("external", "stripe"),
         "Firebase": ("external", "firebase"), "AWS S3": ("external", "s3"), "Telegram": ("external", "telegram"),
         "Discord": ("external", "discord"), "Slack": ("external", "slack"), "GitHub API": ("external", "github api"),
         "Grafana": ("external", "grafana"), "Prometheus": ("external", "prometheus"), "Kibana": ("external", "kibana"),
         "Nginx": ("external", "nginx"), "Docker": ("external", "docker"), "Kubernetes": ("external", "kubernetes|k8s"),
         "LLM": ("external", "llm|llms"), "WhatsApp": ("external", "whatsapp"), "Twilio": ("external", "twilio")}
"""Outside services a README may name (box name -> (kind, words that name it))."""
ACTOR_WORD = re.compile(r"(?i)\b(users?|browser|players?|customers?)\b")
FRONT_WORDS = {"frontend", "front", "web", "client", "ui", "app", "site", "www", "webapp", "portal", "dashboard", "cli"}
DEPENDENCY_FILES = {"package.json", "requirements.txt", "pyproject.toml", "setup.py", "setup.cfg", "pipfile", "go.mod",
                    "cargo.toml", "gemfile", "composer.json", "docker-compose.yml", "docker-compose.yaml",
                    "compose.yml", "compose.yaml", "pom.xml", "build.gradle", "build.gradle.kts"}
IMPORT_LINE = re.compile(r"^\s*(?:import|from|use|using|require|include|#include|export\s.*\bfrom|package)\b|"
                         r"\brequire\s*\(|\bimport\s*\(|^\s*mod\s+\w+", re.MULTILINE)
HEADING = re.compile(r"^#{1,4}\s+(.+?)\s*#*\s*$|^\s*[-*]\s+\*\*([^*]{2,40})\*\*", re.MULTILINE)
MAX_FILES = 3000
MAX_BYTES = 200_000
TARGET_AREAS = 8
MAX_AREAS = 10
MAX_EXTERNALS = 4


# Input: path (str)
# Output: bool
# Processing: Whether a project file is main code: a source file (by extension) outside tests, docs, examples, config, build and vendored folders.
# Changed by: Claude Code
# Date: 2026-12-25
def is_main_code(path: str) -> bool:
    parts = path.split("/")
    if any(p.startswith(".") or p.lower() in SKIP_DIRS or p.lower() in NOISE_DIRS for p in parts[:-1]):
        return False
    return not TEST_FILE.search(path.lower()) and bool(CODE_FILE.search(parts[-1]))


# Input: root (Path)
# Output: dict[str, int]
# Processing: The project's main code files (relative path -> lines of code), skipped folders never walked.
# Changed by: Claude Code
# Date: 2026-12-25
def code_sizes(root: Path) -> dict[str, int]:
    sizes: dict[str, int] = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in SKIP_DIRS)
        for name in sorted(names):
            rel = (Path(folder) / name).relative_to(root).as_posix()
            if len(sizes) >= MAX_FILES or not is_main_code(rel):
                continue
            try:
                data = (Path(folder) / name).read_bytes()[:MAX_BYTES]
            except OSError:
                continue
            sizes[rel] = max(1, data.count(b"\n"))
    return sizes


# Input: path (str), depth (int)
# Output: str
# Processing: The area a file belongs to at a split depth: its first folder below holders like src/ (depth 0), one folder deeper per extra depth, or the file itself when it sits higher.
# Changed by: Claude Code
# Date: 2026-12-25
def area_at(path: str, depth: int) -> str:
    parts = path.split("/")
    start = 0
    while start < len(parts) - 1 and parts[start].lower() in CONTAINERS:
        start += 1
    end = start + 1 + depth
    return "/".join(parts[:end]) if end < len(parts) else path


# Input: depth_of (dict[str, int])
# Output: dict[str, list[str]]
# Processing: Files grouped by their area, each file at its own split depth.
# Changed by: Claude Code
# Date: 2026-12-25
def group_areas(depth_of: dict[str, int]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path, depth in depth_of.items():
        out.setdefault(area_at(path, depth), []).append(path)
    return out


# Input: sizes (dict[str, int]), target (int), most (int)
# Output: dict[str, list[str]]
# Processing: The main areas of the code (area -> its files): folders below holders, the biggest split one level further while there are fewer than target areas, then the biggest kept up to most (tiny ones dropped).
# Changed by: Claude Code
# Date: 2026-12-25
def choose_areas(sizes: dict[str, int], target: int = TARGET_AREAS, most: int = MAX_AREAS) -> dict[str, list[str]]:
    depth_of = {path: 0 for path in sizes}
    areas = group_areas(depth_of)
    weight = lambda files: sum(sizes[f] for f in files)  # noqa: E731
    for _ in range(12):
        if len(areas) >= target:
            break
        splittable = [(weight(f), a) for a, f in areas.items() if len({area_at(p, depth_of[p] + 1) for p in f}) > 1]
        if not splittable:
            break
        _, biggest = max(splittable)
        for path in areas[biggest]:
            depth_of[path] += 1
        areas = group_areas(depth_of)
    total = sum(sizes.values()) or 1
    ranked = sorted(areas.items(), key=lambda kv: (-weight(kv[1]), kv[0]))
    kept = [(a, f) for a, f in ranked if weight(f) >= 0.02 * total or len(ranked) <= target][:most]
    return dict(kept)


# Input: readme (str)
# Output: list[str]
# Processing: Short names the README gives its parts: headings and bold list items of one to four words.
# Changed by: Claude Code
# Date: 2026-12-25
def readme_terms(readme: str) -> list[str]:
    found = []
    for match in HEADING.finditer(readme or ""):
        text = re.sub(r"[`*_\[\]()#:]|<[^>]+>", " ", match.group(1) or match.group(2) or "")
        text = " ".join(re.sub(r"[^\w\s/&+.-]", " ", text).split())
        if 1 <= len(text.split()) <= 4 and len(text) <= 32:
            found.append(text)
    return found


# Input: area (str), terms (list[str])
# Output: str
# Processing: A plain box name for an area: the folder or file name split into words, acronyms upper-cased, others capitalised (kept as written when already mixed case); the README's heading instead when it names the same thing and adds a word.
# Changed by: Claude Code
# Date: 2026-12-25
def clean_name(area: str, terms: list[str] = ()) -> str:
    base = area.rstrip("/").split("/")[-1]
    stem = re.sub(r"\.(py|[cm]?[jt]sx?|go|rs|java|kt|swift|rb|php|cs|cpp|cc|c|h|hpp|scala|dart|vue|svelte|lua|ex|exs)$",
                  "", base, flags=re.IGNORECASE)
    if stem.lower() in {"index", "main", "__init__", "mod", "lib", "app", "src"} | CONTAINERS and "/" in area:
        stem = area.split("/")[-2]
    pieces = re.sub(r"([a-z0-9])([A-Z][a-z])", r"\1 \2", stem)
    tokens = [t for t in re.split(r"[\s_\-.]+", pieces) if t and not t.isdigit()] or [stem]
    name = " ".join(t.upper() if t.lower() in ACRONYMS else (t if any(c.isupper() for c in t[1:]) else t.capitalize())
                    for t in tokens)
    own = words(stem) or {stem.lower()}
    for term in terms:
        if own <= words(term) and len(words(term)) > len(own) and not re.search(r"(?i)install|usage|setup|licen|"
                                                                              r"contribut|test|quick|start", term):
            return term
    return name


# Input: readme (str)
# Output: dict[str, tuple[str, int]]
# Processing: Outside services the README names (box name -> (kind, times named)), named at least twice or in a heading or list line.
# Changed by: Claude Code
# Date: 2026-12-25
def readme_services(readme: str) -> dict[str, tuple[str, int]]:
    found = {}
    text = (readme or "").lower()
    for name, (kind, pattern) in INFRA.items():
        count = len(re.findall(r"(?<![\w-])(?:" + pattern + r")(?![\w-])", text))
        if count >= 2:
            found[name] = (kind, count)
    return found


# Input: root (Path)
# Output: dict[str, tuple[str, str]]
# Processing: Outside services the project depends on (dependency name -> (kind, box name)), read from its dependency and compose files.
# Changed by: Claude Code
# Date: 2026-12-25
def dependency_services(root: Path) -> dict[str, tuple[str, str]]:
    found: dict[str, tuple[str, str]] = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in SKIP_DIRS | NOISE_DIRS]
        if Path(folder).relative_to(root).parts.__len__() > 3:
            dirs[:] = []
        for name in names:
            if name.lower() not in DEPENDENCY_FILES and not name.lower().startswith("requirements"):
                continue
            try:
                text = (Path(folder) / name).read_text(encoding="utf-8", errors="replace")[:MAX_BYTES].lower()
            except OSError:
                continue
            for token in set(re.findall(r"[a-z0-9@][a-z0-9@/._-]*", text)):
                token = token.strip("._/-")
                key = token if token in EXTERNALS else token.split(":")[0].split("/")[-1]
                if key in EXTERNALS and (token in EXTERNALS or name.lower().startswith(("docker", "compose"))):
                    found[key] = EXTERNALS[key]
    return found


# Input: text (str)
# Output: set[str]
# Processing: The lower-cased pieces of a file's import lines (module paths split on / . : and quotes).
# Changed by: Claude Code
# Date: 2026-12-25
def import_tokens(text: str) -> set[str]:
    out: set[str] = set()
    for line in text.splitlines():
        if IMPORT_LINE.search(line):
            out.update(t.lower() for t in re.split(r"[^A-Za-z0-9_@\-]+", line) if t)
            out.update(t.lower() for t in re.findall(r"[\"']([^\"']+)[\"']", line))
    return out


# Input: root (Path), areas (dict[str, list[str]]), services (dict[str, tuple[str, str]])
# Output: tuple[Counter, Counter]
# Processing: Imports between the areas ((importer, imported) -> files) and from areas to outside services ((area, service name) -> files), read from each area's files.
# Changed by: Claude Code
# Date: 2026-12-25
def import_edges(root: Path, areas: dict[str, list[str]], services: dict[str, tuple[str, str]]) -> tuple[Counter, Counter]:
    keys = {}
    for area in areas:
        base = re.sub(r"\.[A-Za-z0-9]+$", "", area.split("/")[-1]).lower()
        if base not in {"index", "main", "__init__", "mod", "lib", "app", "utils", "util", "common"} or "/" not in area:
            keys[area] = base
    inner: Counter = Counter()
    outer: Counter = Counter()
    for area, files in areas.items():
        for path in files[:300]:
            try:
                text = (root / path).read_bytes()[:MAX_BYTES].decode("utf-8", errors="replace")
            except OSError:
                continue
            tokens = import_tokens(text)
            for other, key in keys.items():
                if other != area and (key in tokens or any(t.endswith("/" + key) or t.startswith(key + "/")
                                                           or ("/" + key + "/") in t for t in tokens if "/" in t)):
                    inner[(area, other)] += 1
            for dep, (_, name) in services.items():
                if dep in tokens or dep.split("/")[-1] in tokens:
                    outer[(area, name)] += 1
    return inner, outer


# Input: name (str)
# Output: str
# Processing: A box name safe inside /sketch quotes.
# Changed by: Claude Code
# Date: 2026-12-25
def quoted(name: str) -> str:
    return '"' + name.replace('"', "'").strip() + '"'


# Input: boxes (list[tuple[str, str]]), arrows (list[tuple[str, str]])
# Output: str
# Processing: /sketch lines: one "kind "Name"" per box, then one ""From" -> "To"" per arrow, duplicates dropped.
# Changed by: Claude Code
# Date: 2026-12-25
def sketch(boxes: list[tuple[str, str]], arrows: list[tuple[str, str]]) -> str:
    seen: set[str] = set()
    lines = []
    for kind, name in boxes:
        if name.lower() not in seen:
            seen.add(name.lower())
            lines.append(f"{kind} {quoted(name)}")
    done: set[frozenset] = set()
    for a, b in arrows:
        if a.lower() != b.lower() and frozenset((a.lower(), b.lower())) not in done:
            done.add(frozenset((a.lower(), b.lower())))
            lines.append(f"{quoted(a)} -> {quoted(b)}")
    return "\n".join(lines)


# Input: areas (dict[str, list[str]]), terms (list[str])
# Output: dict[str, str]
# Processing: A distinct box name for each area (the parent folder added when two areas would share a name).
# Changed by: Claude Code
# Date: 2026-12-25
def area_names(areas: dict[str, list[str]], terms: list[str]) -> dict[str, str]:
    names = {a: clean_name(a, terms) for a in areas}
    counts = Counter(n.lower() for n in names.values())
    for area, name in list(names.items()):
        if counts[name.lower()] > 1 and "/" in area:
            names[area] = f"{clean_name(area.rsplit('/', 1)[0])} {name}"
    return names


# Input: root (Path), readme (str), target (int), use_readme (bool), actor (bool)
# Output: str
# Processing: The baseline drawing of a checked-out project: its main code areas as boxes, outside services from its dependency files, and arrows from real imports between them.
# Changed by: Claude Code
# Date: 2026-12-25
def draw(root: Path, readme: str = "", target: int = TARGET_AREAS, use_readme: bool = False, actor: bool = True) -> str:
    sizes = code_sizes(root)
    areas = choose_areas(sizes, target)
    names = area_names(areas, readme_terms(readme) if use_readme else [])
    services = dependency_services(root)
    inner, outer = import_edges(root, areas, services)
    used_services: Counter = Counter()
    for (_, service), n in outer.items():
        used_services[service] += n
    kinds = {name: kind for kind, name in services.values()}
    mentioned = readme_services(readme)
    for name, (kind, count) in mentioned.items():
        kinds.setdefault(name, kind)
    rank = {s: (used_services[s], s in {n for _, n in services.values()}, mentioned.get(s, ("", 0))[1]) for s in kinds}
    room = max(0, 14 - len(areas))
    chosen = sorted((s for s in kinds if rank[s][0] or rank[s][2]), key=lambda s: (-rank[s][0], -rank[s][2], s))
    chosen = chosen[:min(MAX_EXTERNALS, room)]
    if actor and readme and ACTOR_WORD.search(readme) and len(areas) + len(chosen) < 14:
        chosen.insert(0, "User")
        kinds["User"] = "external"
    boxes = [("service", names[a]) for a in areas] + [(kinds[s], s) for s in chosen]
    arrows = [(names[a], names[b]) for (a, b), _ in sorted(inner.items(), key=lambda kv: (-kv[1], kv[0]))]
    arrows = arrows[:2 * max(len(areas), 2)]
    arrows += [(names[a], s) for (a, s), _ in sorted(outer.items(), key=lambda kv: (-kv[1], kv[0])) if s in chosen]
    front = [names[a] for a in areas if words(a.split("/")[-1]) & FRONT_WORDS]
    if "User" in chosen and (front or areas):
        arrows.insert(0, ("User", front[0] if front else names[next(iter(areas))]))
    return sketch(boxes, arrows)


# Input: tree (list[str]), readme (str), target (int)
# Output: str
# Processing: The baseline from the model's own input only (file list and README): areas by file count, outside services and a User box the README names; no arrows (imports cannot be seen).
# Changed by: Claude Code
# Date: 2026-12-25
def draw_from_tree(tree: list[str], readme: str = "", target: int = TARGET_AREAS) -> str:
    sizes = {p: 1 for p in tree if is_main_code(p)}
    areas = choose_areas(sizes, target)
    names = area_names(areas, [])  # README headings as names scored lower on held-out diagrams (0.258 vs 0.270)
    readme_words = set(re.findall(r"[a-z0-9@][a-z0-9@/._-]*", (readme or "").lower()))
    services: dict[str, str] = {}
    readme_words = {w.strip("._/-") for w in readme_words}
    for key, (kind, name) in EXTERNALS.items():
        if key in readme_words and len(key) > 3 and len(services) < MAX_EXTERNALS:
            services.setdefault(name, kind)
    for name, (kind, _) in sorted(readme_services(readme).items(), key=lambda kv: -kv[1][1]):
        if len(services) < MAX_EXTERNALS:
            services.setdefault(name, kind)
    if readme and ACTOR_WORD.search(readme):
        services = {"User": "external", **services}
    boxes = [("service", names[a]) for a in areas] + [(k, n) for n, k in services.items()][:max(0, 14 - len(areas))]
    return sketch(boxes, [])


# Input: tree (list[str])
# Output: list[str]
# Processing: Every name the file tree offers: each folder and file name (extension dropped), cleaned like a box name.
# Changed by: Claude Code
# Date: 2026-12-25
def tree_names(tree: list[str]) -> list[str]:
    found: set[str] = set()
    for path in tree:
        for part in path.split("/"):
            found.add(clean_name(part))
    return sorted(found)


# Input: chart (dict[str, Any]), names (list[str])
# Output: str
# Processing: The oracle drawing: the authors' boxes that some given name matches (as the scorer pairs names, at least half alike), under their own labels, and the authors' arrows between them.
# Changed by: Claude Code
# Date: 2026-12-25
def oracle(chart: dict[str, Any], names: list[str]) -> str:
    from ml.whiteboard_data.evaluate import similarity

    by_word: dict[str, list[str]] = {}
    for name in names:
        for w in words(name) | {w.lower() for w in re.split(r"[^A-Za-z0-9]+", name) if len(w) > 2}:
            by_word.setdefault(w, []).append(name)
    reachable = {}
    for nid, node in chart["nodes"].items():
        label = node["label"]
        candidates = {n for w in words(label) | {w.lower() for w in re.split(r"[^A-Za-z0-9]+", label) if len(w) > 2}
                      for n in by_word.get(w, [])}
        if any(similarity(label, c) >= 0.5 for c in candidates):
            reachable[nid] = label
    boxes = [("service", label) for label in reachable.values()]
    arrows = [(reachable[e["from"]], reachable[e["to"]]) for e in chart["edges"]
              if e["from"] in reachable and e["to"] in reachable]
    return sketch(boxes, arrows)


# Input: entry (dict[str, Any]), clone_dirs (list[Path])
# Output: Path | None
# Processing: An existing checkout of a repository at its pinned commit, from the first clone folder that has one.
# Changed by: Claude Code
# Date: 2026-12-25
def find_clone(entry: dict[str, Any], clone_dirs: list[Path]) -> Path | None:
    import subprocess

    for base in clone_dirs:
        for name in (entry["repo"].replace("/", "__"), entry["repo"].split("/")[-1]):
            path = base / name
            if (path / ".git").exists():
                head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path, capture_output=True, text=True).stdout
                if head.strip() == entry["commit"]:
                    return path
    return None


# Input: rows (list[dict[str, Any]]), key (str)
# Output: dict[str, float]
# Processing: The mean of each numeric score of one scorer's results over the rows that have it.
# Changed by: Claude Code
# Date: 2026-12-25
def means(rows: list[dict[str, Any]], key: str) -> dict[str, float]:
    found = [r[key] for r in rows if key in r]
    names = [k for k, v in (found[0].items() if found else []) if isinstance(v, (int, float))]
    return {k: round(sum(f[k] for f in found) / len(found), 3) for k in names} if found else {}


# Input: argv (list[str] | None)
# Output: int
# Processing: Draw every held-out diagram with the baseline (clone and tree modes) and the oracle, score each answer (and any given model's) with both scorers, save the answers, rows and means.
# Changed by: Claude Code
# Date: 2026-12-25
def main(argv: list[str] | None = None) -> int:
    from ml.whiteboard_data import check, evaluate

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, help="folder for answers and results")
    parser.add_argument("--clones", action="append", default=[], help="folders holding clones (default: evaluate's cache)")
    parser.add_argument("--answers", action="append", default=[], metavar="NAME=PATH",
                        help="a model's answers to score alongside (predictions .jsonl)")
    parser.add_argument("--target", type=int, default=TARGET_AREAS)
    parser.add_argument("--limit", type=int, default=10_000)
    args = parser.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    clone_dirs = [Path(c) for c in args.clones] + [evaluate.CACHE]
    models = {n: check.load_answers(Path(p)) for n, p in (a.split("=", 1) for a in args.answers)}
    examples = [e for e in (json.loads(line) for line in EXAMPLES.read_text().splitlines()) if e["split"] == "eval"]
    known_by_root: dict[Path, dict[str, Any]] = {}
    rows, answers = [], {"clone": [], "tree": [], "oracle_tree": [], "oracle_tree_readme": []}
    for example in examples[:args.limit]:
        root = find_clone(example, clone_dirs)
        row: dict[str, Any] = {"repo": example["repo"], "diagram": example["diagram"]}
        drawn = {"tree": draw_from_tree(example["tree"], example["readme"], args.target),
                 "oracle_tree": oracle(example["chart"], tree_names(example["tree"])),
                 "oracle_tree_readme": oracle(example["chart"], tree_names(example["tree"]) + sorted(
                     {w for w in re.findall(r"[A-Za-z][A-Za-z0-9]{2,}", example["readme"])}))}
        if root is not None:
            drawn["clone"] = draw(root, example["readme"], args.target)
            if root not in known_by_root:
                known_by_root[root] = check.facts(root)
        drawn["authors"] = check.chart_sketch(example["chart"])
        for name, answers_of in models.items():
            if (example["repo"], example["diagram"]) in answers_of:
                drawn[name] = answers_of[(example["repo"], example["diagram"])]
        for name, text in drawn.items():
            row[name] = {**evaluate.score_sketch(text, example["chart"])}
            if root is not None:
                row[name].update({f"check_{k}": v for k, v in check.check(text, known_by_root[root]).items()
                                  if isinstance(v, (int, float))})
            if name in answers:
                answers[name].append({"repo": example["repo"], "diagram": example["diagram"], "answer": text})
        row["cloned"] = root is not None
        rows.append(row)
        print(json.dumps({"repo": example["repo"], **{k: v.get("parts_f1") for k, v in row.items()
                                                      if isinstance(v, dict)}}), file=sys.stderr, flush=True)
    names = ["clone", "tree", "oracle_tree", "oracle_tree_readme", "authors", *models]
    versions = {f: hashlib.sha256((ROOT / "ml" / "whiteboard_data" / f).read_bytes()).hexdigest()[:12]
                for f in ("evaluate.py", "check.py", "baseline.py")}
    report = {"examples": len(rows), "cloned": sum(r["cloned"] for r in rows), "target": args.target,
              "scorer_sha256": versions, "mean": {n: means(rows, n) for n in names}, "rows": rows}
    (out / "baseline_results.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    for name, items in answers.items():
        (out / f"answers_{name}.jsonl").write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
