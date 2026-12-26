"""Which parts of a project talk to each other, read from its code: evidence for the arrows of a diagram.

From a checked-out project, ``summary(root)`` gives a short text (at most ~40 lines) of which folders
import which, strongest first, and which outside services (redis, postgres, stripe, kafka, s3, an LLM
API, ...) the code and its config name, with the folders that use them. Imports are read with regular
expressions, no heavy dependencies: Python, JavaScript/TypeScript, Go, Java, Kotlin, Scala, Rust, C#,
Ruby, PHP and C/C++ ``#include "..."``.

    python -m ml.whiteboard_data.code_edges <project folder>

It only reads code, never a diagram, so it gives train and eval examples the same evidence.
"""

from __future__ import annotations

import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

LANG = {".py": "py", ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js", ".ts": "js", ".tsx": "js",
        ".vue": "js", ".svelte": "js", ".go": "go", ".java": "java", ".kt": "java", ".kts": "java",
        ".scala": "java", ".rs": "rs", ".cs": "cs", ".rb": "rb", ".php": "php",
        ".c": "c", ".h": "c", ".cc": "c", ".cpp": "c", ".hpp": "c", ".cxx": "c", ".hh": "c"}
SKIP_DIRS = {"node_modules", "vendor", "dist", "build", "out", "target", "venv", ".venv", "env", "site-packages",
             "third_party", "third-party", "external", "deps", "__pycache__", "migrations", "test", "tests",
             "__tests__", "__mocks__", "spec", "specs", "testing", "e2e", "fixtures", "docs", "doc", "examples",
             "example", "samples", "bin", "obj", "coverage", "public", "static", "assets", "generated"}
TEST_FILE = re.compile(r"(^test_.*\.py$|_test\.(py|go)$|\.(test|spec|stories)\.[jt]sx?$|Tests?\.(java|kt|cs)$|_spec\.rb$|\.d\.ts$)")
GENERIC = {"src", "lib", "source", "sources", "srcs"}
JVM_LAYOUT = re.compile(r"(^|/)src/(main|test)/(java|kotlin|scala|groovy)(/|$)")
MANIFESTS = re.compile(r"(^requirements.*\.txt$|^pyproject\.toml$|^setup\.py$|^Pipfile$|^package\.json$|^go\.mod$|"
                       r"^pom\.xml$|^build\.gradle(\.kts)?$|^Cargo\.toml$|^Gemfile$|^composer\.json$|\.csproj$|"
                       r"^docker-compose.*\.ya?ml$|^compose\.ya?ml$|^\.env\.example$|^\.env\.sample$|^env\.example$|"
                       r"^environment\.ya?ml$)")
MAX_FILES = 4000
MAX_BYTES = 120_000
MAX_LINES = 40
MAX_TARGETS = 6
MIN_UNITS = 4
MAX_CHARS = 1300
"""About 400 tokens: long folder paths (deep C# or Java trees) end the link list early."""
MAX_UNITS = 20
SPARSE = ["/**/*" + ext for ext in LANG] + ["/**/requirements*.txt", "/**/pyproject.toml", "/**/setup.py",
          "/**/package.json", "/**/tsconfig.json", "/**/go.mod", "/**/pom.xml", "/**/build.gradle",
          "/**/build.gradle.kts", "/**/Cargo.toml", "/**/Gemfile", "/**/composer.json", "/**/*.csproj",
          "/**/docker-compose*.yml", "/**/docker-compose*.yaml", "/**/compose.yml", "/**/compose.yaml",
          "/**/.env.example", "/**/.env.sample", "/**/env.example", "/**/Pipfile", "/**/environment.yml"]
"""Sparse checkout: only code and the manifests that name services, so a clone fetches no images or data."""

SERVICES: dict[str, tuple[str, ...]] = {
    "postgres": ("psycopg2", "psycopg2-binary", "psycopg", "asyncpg", "pg", "pg-promise", "postgres", "postgresql",
                 "lib/pq", "jackc/pgx", "npgsql", "org.postgresql", "tokio-postgres", "pgvector", "@neondatabase",
                 "@vercel/postgres", "postgres-js"),
    "mysql": ("mysql", "mysql2", "pymysql", "mysqlclient", "go-sql-driver/mysql", "mysql-connector-python",
              "mysql-connector-java", "mariadb", "aiomysql"),
    "sqlite": ("sqlite3", "better-sqlite3", "rusqlite", "mattn/go-sqlite3", "aiosqlite", "sqlite", "glebarez/sqlite"),
    "mongodb": ("pymongo", "motor", "mongoose", "mongodb", "go.mongodb.org/mongo-driver", "mongo", "mongoid", "beanie"),
    "redis": ("redis", "ioredis", "aioredis", "go-redis/redis", "redis/go-redis", "jedis", "lettuce",
              "stackexchange.redis", "@upstash/redis", "upstash-redis", "rq"),
    "elasticsearch": ("elasticsearch", "@elastic/elasticsearch", "elastic/go-elasticsearch", "opensearch-py",
                      "opensearch", "@opensearch-project/opensearch"),
    "kafka": ("kafka", "kafka-python", "confluent_kafka", "confluent-kafka", "kafkajs", "sarama", "ibm/sarama",
              "segmentio/kafka-go", "kafka-clients", "rdkafka", "aiokafka", "spring-kafka"),
    "rabbitmq": ("pika", "amqplib", "amqp", "aio-pika", "aio_pika", "streadway/amqp", "rabbitmq/amqp091-go",
                 "rabbitmq", "bunny", "lapin", "spring-boot-starter-amqp"),
    "celery": ("celery",), "nats": ("nats", "nats-py", "nats.go", "nats-io/nats.go"),
    "s3": ("@aws-sdk/client-s3", "service/s3", "aws-sdk-go-v2/service/s3", "minio", "s3fs", "aws-sdk-s3", "boto3.s3"),
    "sqs": ("@aws-sdk/client-sqs", "service/sqs"), "dynamodb": ("@aws-sdk/client-dynamodb", "service/dynamodb",
                                                                "@aws-sdk/lib-dynamodb", "pynamodb"),
    "aws": ("boto3", "botocore", "aws-sdk", "aiobotocore", "aws-cdk-lib"),
    "gcp": ("google-cloud-storage", "google.cloud", "@google-cloud/storage", "cloud.google.com/go",
            "google-cloud-pubsub", "@google-cloud/pubsub", "google-cloud-bigquery"),
    "firebase": ("firebase", "firebase-admin", "firebase_admin", "@firebase/app"),
    "supabase": ("supabase", "@supabase/supabase-js", "supabase-py"),
    "stripe": ("stripe", "stripe-go", "stripe/stripe-go", "@stripe/stripe-js"),
    "twilio": ("twilio",), "sendgrid": ("sendgrid", "@sendgrid/mail"), "smtp": ("nodemailer", "smtplib", "aiosmtplib"),
    "openai": ("openai", "@ai-sdk/openai", "sashabaranov/go-openai", "langchain-openai", "langchain_openai", "azure-openai"),
    "anthropic": ("anthropic", "@anthropic-ai/sdk", "@ai-sdk/anthropic", "langchain-anthropic", "langchain_anthropic"),
    "gemini": ("google-generativeai", "google.generativeai", "google-genai", "google.genai", "@google/generative-ai",
               "@google/genai", "langchain-google-genai", "langchain_google_genai"),
    "ollama": ("ollama", "langchain-ollama", "langchain_ollama"), "groq": ("groq", "groq-sdk"),
    "mistral": ("mistralai", "@mistralai/mistralai"), "cohere": ("cohere",), "litellm": ("litellm",),
    "huggingface": ("huggingface_hub", "huggingface-hub", "@huggingface/inference"),
    "pinecone": ("pinecone", "pinecone-client", "@pinecone-database/pinecone"),
    "qdrant": ("qdrant-client", "qdrant_client", "@qdrant/js-client-rest", "qdrant"),
    "chroma": ("chromadb", "chroma"), "weaviate": ("weaviate", "weaviate-client"), "milvus": ("pymilvus", "milvus"),
    "neo4j": ("neo4j", "neo4j-driver", "py2neo"), "clickhouse": ("clickhouse-driver", "clickhouse_connect",
                                                               "clickhouse-connect", "@clickhouse/client", "clickhouse"),
    "cassandra": ("cassandra-driver", "cassandra", "gocql"), "influxdb": ("influxdb", "influxdb-client", "influxdb_client"),
    "prometheus": ("prometheus_client", "prometheus-client", "prom-client", "prometheus/client_golang", "prometheus"),
    "grafana": ("grafana",), "sentry": ("sentry-sdk", "sentry_sdk", "@sentry/node", "@sentry/react", "@sentry/nextjs",
                                        "getsentry/sentry-go", "sentry"),
    "mqtt": ("paho-mqtt", "paho", "mqtt", "eclipse/paho.mqtt.golang", "aiomqtt", "asyncio-mqtt", "rumqttc"),
    "telegram": ("python-telegram-bot", "telegram", "aiogram", "telegraf", "node-telegram-bot-api", "telethon",
                 "pyrogram", "grammy"),
    "discord": ("discord", "discord.py", "discord.js", "nextcord", "py-cord", "serenity", "bwmarrin/discordgo"),
    "slack": ("slack_sdk", "slack-sdk", "slack_bolt", "slack-bolt", "@slack/bolt", "@slack/web-api", "slack-go/slack"),
    "github api": ("pygithub", "github", "@octokit/rest", "octokit", "@octokit/core", "google/go-github"),
    "docker": ("docker", "dockerode", "docker/docker", "bollard"), "kubernetes": ("kubernetes", "@kubernetes/client-node",
                                                                                 "k8s.io/client-go", "kube"),
    "nginx": ("nginx",), "ros": ("rclpy", "rospy", "rclcpp", "roscpp", "rclnodejs", "r2r"),
    "auth0": ("auth0", "@auth0/nextjs-auth0", "@auth0/auth0-react"), "clerk": ("@clerk/nextjs", "@clerk/clerk-react",
                                                                             "clerk"),
    "zookeeper": ("zookeeper", "kazoo"), "temporal": ("temporalio", "@temporalio/client", "go.temporal.io/sdk"),
    "pulsar": ("pulsar-client", "pulsar"), "memcached": ("pymemcache", "memcached", "python-memcached"),
}
URL_SCHEMES = {"postgres": "postgres", "postgresql": "postgres", "mysql": "mysql", "mongodb": "mongodb",
               "mongodb+srv": "mongodb", "redis": "redis", "rediss": "redis", "amqp": "rabbitmq", "amqps": "rabbitmq",
               "kafka": "kafka", "s3": "s3", "nats": "nats", "mqtt": "mqtt", "bolt": "neo4j", "neo4j": "neo4j"}
URL_IN_CODE = re.compile(r"\b(" + "|".join(re.escape(s) for s in sorted(URL_SCHEMES, key=len, reverse=True)) + r")://")
HOSTS = {"api.openai.com": "openai", "api.anthropic.com": "anthropic", "generativelanguage.googleapis.com": "gemini",
         "api.stripe.com": "stripe", "api.telegram.org": "telegram", "api.github.com": "github api",
         "hooks.slack.com": "slack", "discord.com/api": "discord", "localhost:11434": "ollama",
         "api.groq.com": "groq", "openrouter.ai": "openrouter", "api.deepseek.com": "deepseek"}
HOST_IN_CODE = re.compile("|".join(re.escape(h) for h in HOSTS))


# Input: none
# Output: dict[str, str]
# Processing: Every known package or image name, lower-cased, mapped to the outside service it talks to.
# Changed by: Claude Code
# Date: 2026-12-25
def _service_index() -> dict[str, str]:
    return {name.lower(): service for service, names in SERVICES.items() for name in names}


SERVICE_OF = _service_index()


# Input: name (str)
# Output: str | None
# Processing: The outside service a package, import or image name stands for (exact name, then its first part, then a known path suffix), or None.
# Changed by: Claude Code
# Date: 2026-12-25
def service_for(name: str) -> str | None:
    name = name.strip().strip("'\"").lower()
    if not name:
        return None
    if name in SERVICE_OF:
        return SERVICE_OF[name]
    first = name.split("/")[0] if not name.startswith("@") else "/".join(name.split("/")[:2])
    if first in SERVICE_OF and not name.startswith(("github.com", "golang.org", "gopkg.in")):
        return SERVICE_OF[first]
    for dotted in (name.split(".")[0], ".".join(name.split(".")[:2])):
        if dotted in SERVICE_OF and "." in name and "/" not in name:
            return SERVICE_OF[dotted]
    for key, service in SERVICE_OF.items():
        if "/" in key and (name.endswith("/" + key) or ("/" + key + "/") in name or name.endswith(key) and "/" in name
                           and name.split("/")[-len(key.split("/")):] == key.split("/")):
            return service
    return None


# Input: root (Path)
# Output: tuple[list[str], list[str]]
# Processing: The project's source files (relative posix paths, tests, vendored and generated folders left out) and its manifest files.
# Changed by: Claude Code
# Date: 2026-12-25
def walk(root: Path) -> tuple[list[str], list[str]]:
    sources, manifests = [], []
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in SKIP_DIRS)
        rel = Path(folder).relative_to(root).as_posix()
        for name in sorted(files):
            path = name if rel == "." else f"{rel}/{name}"
            if MANIFESTS.search(name):
                manifests.append(path)
            elif Path(name).suffix in LANG and not TEST_FILE.search(name) and len(sources) < MAX_FILES:
                sources.append(path)
    return sources, manifests


# Input: root (Path), path (str)
# Output: str
# Processing: The start of a file as text (empty when it cannot be read).
# Changed by: Claude Code
# Date: 2026-12-25
def read(root: Path, path: str) -> str:
    try:
        with open(root / path, "rb") as handle:
            return handle.read(MAX_BYTES).decode("utf-8", errors="replace")
    except OSError:
        return ""


# Input: segs (list[str])
# Output: list[str]
# Processing: A file's folders without wrapper folders: the JVM src/main/java layout and the first src/lib-style folder.
# Changed by: Claude Code
# Date: 2026-12-25
def strip_wrappers(segs: list[str]) -> list[str]:
    joined = JVM_LAYOUT.sub(r"\1", "/".join(segs))
    segs = [s for s in joined.split("/") if s]
    for i, seg in enumerate(segs):
        if seg.lower() in GENERIC:
            return segs[:i] + segs[i + 1:]
    return segs


# Input: sources (list[str])
# Output: dict[str, str]
# Processing: Each source file's unit (the folder-level name it is shown under): generic wrappers (src, lib, main, java) and shared prefixes dropped, then the shallowest level (1-3, file names counting at the bottom) with at least MIN_UNITS units, without passing MAX_UNITS.
# Changed by: Claude Code
# Date: 2026-12-25
def units_for(sources: list[str]) -> dict[str, str]:
    parts = {}
    for path in sources:
        segs = strip_wrappers(path.split("/")[:-1])
        parts[path] = segs + [Path(path).stem if Path(path).stem not in ("__init__", "index", "mod", "main") or not segs
                              else ""]
    dirs = [p[:-1] for p in parts.values() if len(p) > 1]
    common = 0
    if dirs and len(dirs) == len(parts):
        while all(len(d) > common and d[common] == dirs[0][common] for d in dirs):
            common += 1
    by_top: dict[str, list[list[str]]] = defaultdict(list)
    for p in parts.values():
        p[:] = p[common:]
        if len(p) > 2:
            by_top[p[0]].append(p)
    for top, group in by_top.items():  # a top folder whose files all sit under one more folder: drop that folder
        while len(group) > 1 and all(len(g) > 3 for g in group) and len({g[1] for g in group}) == 1:
            for g in group:
                del g[1]
    best: dict[str, str] = {}
    for depth in (1, 2, 3):
        units = {path: "/".join(s for s in p[:depth] if s) or Path(path).stem for path, p in parts.items()}
        count = len(set(units.values()))
        if depth == 1 or count <= MAX_UNITS:
            best = units
        if count >= MIN_UNITS or count > MAX_UNITS:
            break
    return best


PY_IMPORT = re.compile(r"^\s*(?:from\s+(\.*[\w.]*)\s+import\s+([\w*, ()\s]+?)\s*(?:#.*)?$|import\s+([\w., ]+?)\s*(?:#.*)?$)",
                       re.MULTILINE)
JS_IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*|\bimport\s+)['"]([^'"\n]+)['"]""")
GO_IMPORT_BLOCK = re.compile(r"^import\s*\((.*?)\)", re.MULTILINE | re.DOTALL)
GO_IMPORT_ONE = re.compile(r'^import\s+(?:\w+\s+)?"([^"]+)"', re.MULTILINE)
JAVA_PACKAGE = re.compile(r"^\s*package\s+([\w.]+)", re.MULTILINE)
JAVA_IMPORT = re.compile(r"^\s*import\s+(?:static\s+)?(\w+(?:\.\w+)*(?:\.\*)?)", re.MULTILINE)
CS_NAMESPACE = re.compile(r"^\s*namespace\s+([\w.]+)", re.MULTILINE)
CS_USING = re.compile(r"^\s*using\s+(?:static\s+)?(?:\w+\s*=\s*)?([\w.]+)\s*;", re.MULTILINE)
RS_USE = re.compile(r"^\s*(?:pub\s+)?use\s+([\w:]+)", re.MULTILINE)
RB_REQUIRE = re.compile(r"^\s*(require_relative|require|load)\s*\(?\s*['\"]([^'\"]+)['\"]", re.MULTILINE)
PHP_NAMESPACE = re.compile(r"^\s*namespace\s+([\w\\]+)\s*;", re.MULTILINE)
PHP_USE = re.compile(r"^\s*use\s+([\w\\]+)", re.MULTILINE)
PHP_INCLUDE = re.compile(r"\b(?:require|include)(?:_once)?\b[^;]*?['\"]([^'\"]+\.php)['\"]")
C_INCLUDE = re.compile(r'^\s*#\s*include\s+"([^"]+)"', re.MULTILINE)
JS_EXTS = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte", "/index.ts", "/index.tsx",
           "/index.js", "/index.jsx", "/index.mjs")


class Resolver:
    """Finds the project file (or folder) an import names, per language, from indexes built once per project."""

    # Input: root (Path), sources (list[str]), texts (dict[str, str]), manifests (list[str])
    # Output: none
    # Processing: Build the lookup tables: Python dotted names, file set, Go modules, Java/C#/PHP namespaces, JS packages, Rust crates.
    # Changed by: Claude Code
    # Date: 2026-12-25
    def __init__(self, root: Path, sources: list[str], texts: dict[str, str], manifests: list[str]) -> None:
        self.files = set(sources)
        self.dirs = {posixpath.dirname(p) for p in sources}
        self.below: dict[str, str] = {}  # folder -> its shallowest source file (at any depth below)
        for path in sorted(sources, key=lambda f: (f.count("/"), f)):
            folder = posixpath.dirname(path)
            while folder:
                self.below.setdefault(folder, path)
                folder = posixpath.dirname(folder)
        self.tails: dict[str, list[str]] = defaultdict(list)  # every path suffix -> files ending with it
        for path in sources:
            bits = path.split("/")
            for i in range(len(bits)):
                self.tails["/".join(bits[i:])].append(path)
        self.py: dict[str, list[str]] = defaultdict(list)
        for path in sources:
            if path.endswith(".py"):
                mod = path[:-3].replace("/", ".")
                mod = mod[:-9] if mod.endswith(".__init__") else mod
                bits = mod.split(".")
                for i in range(len(bits)):
                    self.py[".".join(bits[i:])].append(path)
        self.go: list[tuple[str, str]] = []
        self.js_pkgs: dict[str, str] = {}
        self.crates: dict[str, str] = {}
        for man in manifests:
            text, base = read(root, man), posixpath.dirname(man)
            name = posixpath.basename(man)
            if name == "go.mod":
                found = re.search(r"^module\s+(\S+)", text, re.MULTILINE)
                if found:
                    self.go.append((found.group(1), base))
            elif name == "package.json":
                try:
                    pkg = json.loads(text).get("name")
                except (ValueError, AttributeError):
                    pkg = None
                if isinstance(pkg, str) and pkg:
                    self.js_pkgs[pkg] = base
            elif name == "Cargo.toml":
                found = re.search(r'^\[package\][^\[]*?^name\s*=\s*"([^"]+)"', text, re.MULTILINE | re.DOTALL)
                if found:
                    self.crates[found.group(1).replace("-", "_")] = base
        self.go.sort(key=lambda m: -len(m[0]))
        self.java: dict[str, str] = {}
        self.java_pkg: dict[str, list[str]] = defaultdict(list)
        self.cs: dict[str, list[str]] = defaultdict(list)
        self.php: dict[str, str] = {}
        for path in sources:
            lang, text = LANG[Path(path).suffix], texts.get(path, "")
            if lang == "java":
                pkg = JAVA_PACKAGE.search(text)
                if pkg:
                    self.java[pkg.group(1) + "." + Path(path).stem] = path
                    self.java_pkg[pkg.group(1)].append(path)
            elif lang == "cs":
                for ns in set(CS_NAMESPACE.findall(text)):
                    self.cs[ns].append(path)
            elif lang == "php":
                ns = PHP_NAMESPACE.search(text)
                self.php[((ns.group(1) + "\\") if ns else "") + Path(path).stem] = path

    # Input: path (str), names (list[str])
    # Output: str | None
    # Processing: The first candidate path that is a project source file.
    # Changed by: Claude Code
    # Date: 2026-12-25
    def first(self, names: list[str]) -> str | None:
        for name in names:
            name = posixpath.normpath(name)
            if name in self.files:
                return name
        return None

    # Input: path (str), module (str), names (str)
    # Output: list[str]
    # Processing: Project files a Python import names: relative imports from the file's package, absolute ones by dotted name (a suffix match only when unique or in the same top folder).
    # Changed by: Claude Code
    # Date: 2026-12-25
    def python(self, path: str, module: str, names: str = "") -> list[str]:
        if module.startswith("."):
            dots = len(module) - len(module.lstrip("."))
            base = posixpath.dirname(path).split("/") if posixpath.dirname(path) else []
            base = base[:len(base) - (dots - 1)] if dots > 1 else base
            rest = module.lstrip(".")
            stem = "/".join(base + (rest.split(".") if rest else []))
            out = []
            for name in ([n.strip() for n in names.replace("(", " ").replace(")", " ").split(",")] if not rest else [""]):
                target = stem + ("/" + name if name and name != "*" else "")
                hit = self.first([target + ".py", target + "/__init__.py", stem + ".py", stem + "/__init__.py"])
                if hit:
                    out.append(hit)
            return out
        bits = module.split(".")
        for i in range(len(bits), 0, -1):
            cands = self.py.get(".".join(bits[:i]), [])
            exact = [c for c in cands if c[:-3].replace("/", ".").removesuffix(".__init__") == ".".join(bits[:i])]
            if exact:
                return exact[:1]
            same_top = [c for c in cands if c.split("/")[0] == path.split("/")[0]]
            if len(cands) == 1 or len(same_top) == 1:
                return (same_top or cands)[:1]
        return []

    # Input: path (str), spec (str)
    # Output: str | None
    # Processing: The project file a JS/TS import names: relative paths, @/ and ~/ aliases, src-rooted bare paths and workspace packages.
    # Changed by: Claude Code
    # Date: 2026-12-25
    def js(self, path: str, spec: str) -> str | None:
        here = posixpath.dirname(path)
        bases = []
        if spec.startswith("."):
            bases = [posixpath.join(here, spec)]
        elif spec.startswith(("@/", "~/", "#/", "$lib/")):
            rest = spec.split("/", 1)[1]
            parts = here.split("/")
            for i in range(len(parts), -1, -1):
                prefix = "/".join(parts[:i])
                bases += [posixpath.join(prefix, "src", rest), posixpath.join(prefix, rest),
                          posixpath.join(prefix, "src/lib", rest), posixpath.join(prefix, "lib", rest)]
        else:
            for pkg, base in self.js_pkgs.items():
                if spec == pkg or spec.startswith(pkg + "/"):
                    rest = spec[len(pkg):].lstrip("/")
                    bases += [posixpath.join(base, "src", rest or "index"), posixpath.join(base, rest or "index"),
                              posixpath.join(base, "src")]
            first = spec.split("/")[0]
            if not bases and not spec.startswith("@"):
                parts = here.split("/")
                for i in range(len(parts), -1, -1):
                    prefix = "/".join(parts[:i])
                    if posixpath.join(prefix, first) in self.dirs or posixpath.join(prefix, "src", first) in self.dirs:
                        bases += [posixpath.join(prefix, spec), posixpath.join(prefix, "src", spec)]
        for base in bases:
            hit = self.first([base + ext for ext in JS_EXTS])
            if hit:
                return hit
            if posixpath.normpath(base) in self.dirs and posixpath.normpath(base) != ".":
                return self.dir_file(posixpath.normpath(base))
        return None

    # Input: folder (str)
    # Output: str | None
    # Processing: One source file in a folder (or below it), standing for the folder when an import names the folder itself.
    # Changed by: Claude Code
    # Date: 2026-12-25
    def dir_file(self, folder: str) -> str | None:
        return self.below.get(folder)

    # Input: spec (str)
    # Output: str | None
    # Processing: A file of the project folder a Go import path names, by the go.mod module prefix.
    # Changed by: Claude Code
    # Date: 2026-12-25
    def golang(self, spec: str) -> str | None:
        for module, base in self.go:
            if spec == module or spec.startswith(module + "/"):
                folder = posixpath.normpath(posixpath.join(base, spec[len(module):].lstrip("/")))
                return self.dir_file(folder)
        return None

    # Input: path (str), spec (str), lang (str)
    # Output: list[str]
    # Processing: Project files an import names in Java/Kotlin/Scala, C#, Rust, Ruby, PHP or C/C++.
    # Changed by: Claude Code
    # Date: 2026-12-25
    def other(self, path: str, spec: str, lang: str) -> list[str]:
        if lang == "java":
            if spec.endswith(".*"):
                return self.java_pkg.get(spec[:-2], [])[:1]
            bits = spec.split(".")
            for i in range(len(bits), 1, -1):
                hit = self.java.get(".".join(bits[:i]))
                if hit:
                    return [hit]
            return self.java_pkg.get(spec, [])[:1]
        if lang == "cs":
            return sorted({posixpath.dirname(p): p for p in self.cs.get(spec, [])}.values())[:3]
        if lang == "php":
            spec = spec.lstrip("\\")
            if spec.endswith(".php"):
                return [h for h in [self.first([posixpath.join(posixpath.dirname(path), spec.lstrip("/")),
                                                spec.lstrip("/")])] if h]
            hit = self.php.get(spec)
            return [hit] if hit else []
        if lang == "rs":
            bits = spec.split("::")
            crate_dir = next((b for c, b in sorted(self.crates.items(), key=lambda x: -len(x[1]))
                              if path.startswith(b + "/" if b else "")), "")
            if bits[0] == "crate":
                base, bits = posixpath.join(crate_dir, "src"), bits[1:]
            elif bits[0] in self.crates and self.crates[bits[0]] != crate_dir:
                base, bits = posixpath.join(self.crates[bits[0]], "src"), bits[1:]
                if not bits:
                    return [h for h in [self.first([base + "/lib.rs", base + "/main.rs"])] if h]
            else:
                return []
            for i in range(len(bits), 0, -1):
                stem = posixpath.join(base, *bits[:i])
                hit = self.first([stem + ".rs", stem + "/mod.rs"])
                if hit:
                    return [hit]
            return []
        if lang == "rb":
            kind, name = spec.split(":", 1)
            name = name if name.endswith(".rb") else name + ".rb"
            if kind == "require_relative":
                return [h for h in [self.first([posixpath.join(posixpath.dirname(path), name)])] if h]
            cands = self.tails.get(name, [])
            return cands[:1] if len(cands) <= 2 else []
        if lang == "c":
            hit = self.first([posixpath.join(posixpath.dirname(path), spec), spec])
            if hit:
                return [hit]
            cands = self.tails.get(posixpath.normpath(spec), [])
            return cands[:1] if len(cands) == 1 else []
        return []


# Input: spec (str), lang (str)
# Output: str
# Processing: The package name an external import refers to (python top module, npm package with scope, Go module path, Java/Rust root).
# Changed by: Claude Code
# Date: 2026-12-25
def package_of(spec: str, lang: str) -> str:
    if lang == "py":
        return spec.split(".")[0]
    if lang == "js":
        bits = spec.split("/")
        return "/".join(bits[:2]) if spec.startswith("@") else bits[0]
    if lang == "rs":
        return spec.split("::")[0]
    return spec


# Input: path (str), text (str), resolver (Resolver)
# Output: tuple[set[str], set[str]]
# Processing: The project files one source file imports, and the outside packages it imports (or names by URL/host) that stand for services.
# Changed by: Claude Code
# Date: 2026-12-25
def imports_of(path: str, text: str, resolver: Resolver) -> tuple[set[str], set[str]]:
    lang = LANG[Path(path).suffix]
    local: set[str] = set()
    external: list[tuple[str, str]] = []
    if lang == "py":
        for frm, names, plain in PY_IMPORT.findall(text):
            mods = [(frm, names)] if frm else [(m.split(" as ")[0].strip(), "") for m in plain.split(",")]
            for mod, nm in mods:
                if not mod:
                    continue
                hits = resolver.python(path, mod, nm)
                if not hits and frm and not mod.startswith("."):
                    hits = [h for n in nm.replace("(", " ").replace(")", " ").split(",")
                            for h in resolver.python(path, f"{mod}.{n.split(' as ')[0].strip()}")[:1] if n.strip()]
                local.update(hits)
                if not hits and not mod.startswith("."):
                    external.append((mod, lang))
                    if frm:  # from google import genai -> google.genai
                        external += [(f"{mod}.{n.strip().split(' ')[0]}", lang) for n in nm.split(",") if n.strip()]
    elif lang == "js":
        for spec in JS_IMPORT.findall(text):
            hit = resolver.js(path, spec)
            if hit:
                local.add(hit)
            elif not spec.startswith((".", "/")):
                external.append((spec, lang))
    elif lang == "go":
        specs = GO_IMPORT_ONE.findall(text)
        for block in GO_IMPORT_BLOCK.findall(text):
            specs += re.findall(r'"([^"]+)"', block)
        for spec in specs:
            hit = resolver.golang(spec)
            if hit:
                local.add(hit)
            else:
                external.append((spec, lang))
    else:
        if lang == "java":
            specs = JAVA_IMPORT.findall(text)
        elif lang == "cs":
            specs = CS_USING.findall(text)
        elif lang == "rs":
            specs = RS_USE.findall(text)
        elif lang == "rb":
            specs = [f"{k}:{n}" for k, n in RB_REQUIRE.findall(text)]
        elif lang == "php":
            specs = PHP_USE.findall(text) + PHP_INCLUDE.findall(text)
        else:
            specs = C_INCLUDE.findall(text)
        for spec in specs:
            hits = resolver.other(path, spec, lang)
            local.update(hits)
            if not hits:
                external.append((spec.split(":", 1)[-1] if lang == "rb" else spec, lang))
    services = set()
    for spec, lg in external:
        service = service_for(spec) or service_for(package_of(spec, lg))
        if service:
            services.add(service)
    for scheme in URL_IN_CODE.findall(text):
        services.add(URL_SCHEMES[scheme])
    for host in HOST_IN_CODE.findall(text):
        services.add(HOSTS[host])
    local.discard(path)
    return local, services


# Input: root (Path), manifests (list[str])
# Output: set[str]
# Processing: Services the project's manifests and config name: dependency names, docker-compose images and service names, URL schemes in env examples.
# Changed by: Claude Code
# Date: 2026-12-25
def manifest_services(root: Path, manifests: list[str]) -> set[str]:
    found: set[str] = set()
    for man in manifests:
        text, name = read(root, man), posixpath.basename(man)
        names: list[str] = []
        if name == "package.json":
            try:
                data = json.loads(text)
                for key in ("dependencies", "devDependencies", "peerDependencies"):
                    if key != "devDependencies":
                        names += list((data.get(key) or {}).keys())
            except (ValueError, AttributeError):
                pass
        elif name.startswith("requirements") or name in ("Pipfile", "environment.yml", "environment.yaml"):
            names = [re.split(r"[\s<>=!~\[;@]", line.strip().lstrip("- "), maxsplit=1)[0]
                     for line in text.splitlines() if line.strip() and not line.strip().startswith(("#", "-r", "-e"))]
        elif name in ("pyproject.toml", "setup.py", "Cargo.toml", "Gemfile", "composer.json", "pom.xml") or \
                name.startswith("build.gradle") or name.endswith(".csproj"):
            names = re.findall(r"""["']([\w.@/\-]+?)(?:[\s<>=!~\[;:'"^]|$)""", text)
            names += re.findall(r"^\s*([\w\-]+)\s*=", text, re.MULTILINE) if name == "Cargo.toml" else []
            names += re.findall(r"<artifactId>([^<]+)</artifactId>", text)
            names += re.findall(r'Include="([^"]+)"', text)
        elif name == "go.mod":
            names = re.findall(r"^\s*(?:require\s+)?([\w.\-]+\.[\w]+/[\w.\-/]+)\s+v", text, re.MULTILINE)
        elif "compose" in name:
            names = [i.split(":")[0].split("/")[-1] for i in re.findall(r"^\s*image:\s*['\"]?([^\s'\"]+)", text, re.MULTILINE)]
            in_services = re.search(r"^services:\s*\n((?:[ \t]+.*\n?|\s*\n)*)", text, re.MULTILINE)
            if in_services:
                indent = re.search(r"^([ \t]+)\S", in_services.group(1), re.MULTILINE)
                if indent:
                    names += re.findall(rf"^{indent.group(1)}([\w\-]+):\s*$", in_services.group(1), re.MULTILINE)
        else:
            names = []
            found.update(URL_SCHEMES[s] for s in URL_IN_CODE.findall(text))
            found.update(s for key, s in (("OPENAI", "openai"), ("ANTHROPIC", "anthropic"), ("STRIPE", "stripe"),
                                          ("REDIS", "redis"), ("GEMINI", "gemini"), ("SUPABASE", "supabase"),
                                          ("TELEGRAM", "telegram"), ("POSTGRES", "postgres")) if key in text)
        for item in names:
            service = service_for(item) if len(item) > 1 else None
            if service and not (service in ("github api", "docker", "kubernetes") and "compose" not in name
                                and name not in ("package.json",) and not name.startswith("requirements")):
                found.add(service)
    return found


# Input: root (Path)
# Output: dict[str, Any]
# Processing: The project's dependency graph at unit level: unit -> unit import counts (importing files), unit -> services, and services named only in config.
# Changed by: Claude Code
# Date: 2026-12-25
def analyse(root: Path) -> dict[str, Any]:
    sources, manifests = walk(root)
    texts = {path: read(root, path) for path in sources}
    resolver = Resolver(root, sources, texts, manifests)
    units = units_for(sources)
    edges: Counter = Counter()
    uses: dict[str, Counter] = defaultdict(Counter)
    for path in sources:
        local, services = imports_of(path, texts[path], resolver)
        here = units[path]
        for target in {units[t] for t in local if t in units}:
            related = target.startswith(here + "/") or here.startswith(target + "/")  # a package and its own modules
            if target != here and not related and "__init__" not in (here, target):
                edges[(here, target)] += 1
        for service in services:
            uses[service][here] += 1
    config = manifest_services(root, manifests)
    langs = Counter(LANG[Path(p).suffix] for p in sources)
    return {"edges": dict(edges), "uses": {s: dict(c) for s, c in uses.items()},
            "config_only": sorted(config - set(uses)), "units": sorted(set(units.values())),
            "languages": dict(langs), "files": len(sources), "file_units": units}


# Input: graph (dict[str, Any]), max_lines (int)
# Output: str
# Processing: The graph as short text: one line per importing unit (strongest first, at most 6 targets), then services with the units that use them, within max_lines and about MAX_CHARS characters.
# Changed by: Claude Code
# Date: 2026-12-25
def render(graph: dict[str, Any], max_lines: int = MAX_LINES) -> str:
    by_source: dict[str, Counter] = defaultdict(Counter)
    for (src, dst), count in graph["edges"].items():
        by_source[src][dst] = count
    services = sorted(graph["uses"].items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))
    service_lines = []
    for service, users in services[:12]:
        top = sorted(users.items(), key=lambda kv: (-kv[1], kv[0]))[:5]
        service_lines.append(f"{service} <- " + ", ".join(u for u, _ in top))
    if graph["config_only"]:
        service_lines.append("named in config: " + ", ".join(graph["config_only"][:12]))
    room = max_lines - len(service_lines) - (2 if service_lines else 1)
    order = sorted(by_source.items(), key=lambda kv: (-sum(kv[1].values()), kv[0]))
    edge_lines: list[str] = []
    spent = sum(len(line) + 1 for line in service_lines)
    for src, targets in order[:max(room, 0)]:
        top = sorted(targets.items(), key=lambda kv: (-kv[1], kv[0]))[:MAX_TARGETS]
        line = f"{src} -> " + ", ".join(f"{dst} {n}" for dst, n in top)
        if spent + len(line) + 1 > MAX_CHARS:
            break
        edge_lines.append(line)
        spent += len(line) + 1
    out = []
    if edge_lines:
        out += ["Code imports (folder -> folders it imports, number of files):"] + edge_lines
    if service_lines:
        out += ["Outside services (service <- folders that use it):"] + service_lines
    return "\n".join(out)


# Input: root (Path), max_lines (int)
# Output: str
# Processing: The short dependency summary of a checked-out project (empty when it has no readable code links or services).
# Changed by: Claude Code
# Date: 2026-12-25
def summary(root: Path, max_lines: int = MAX_LINES) -> str:
    return render(analyse(Path(root)), max_lines)


# Input: graph (dict[str, Any]), max_lines (int)
# Output: tuple[set[str], set[frozenset]]
# Processing: The names and (undirected) links actually shown in the rendered summary, for measuring how many diagram arrows it supports.
# Changed by: Claude Code
# Date: 2026-12-25
def shown(graph: dict[str, Any], max_lines: int = MAX_LINES) -> tuple[set[str], set[frozenset]]:
    names: set[str] = set()
    links: set[frozenset] = set()
    for line in render(graph, max_lines).splitlines()[1:]:
        if " -> " in line:
            src, rest = line.split(" -> ", 1)
            for item in rest.split(", "):
                dst = item.rsplit(" ", 1)[0]
                names |= {src, dst}
                links.add(frozenset((src, dst)))
        elif " <- " in line:
            service, rest = line.split(" <- ", 1)
            names.add(service)
            for user in rest.split(", "):
                names.add(user)
                links.add(frozenset((service, user)))
        elif line.startswith("named in config: "):
            names |= set(line[len("named in config: "):].split(", "))
    return names, links


# Input: graph (dict[str, Any])
# Output: dict[str, set[str]]
# Processing: For measuring only: every folder name and file name (no extension) of the project's code, mapped to the units it sits in, so a diagram part named after a file or folder reaches its unit.
# Changed by: Claude Code
# Date: 2026-12-25
def aliases(graph: dict[str, Any]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for path, unit in graph.get("file_units", {}).items():
        for seg in path.split("/")[:-1] + [Path(path).stem]:
            if seg.lower() not in GENERIC and seg not in ("__init__", "index"):
                out[seg].add(unit)
    for unit in graph.get("units", []):
        out[unit].add(unit)
    for service in list(graph.get("uses", {})) + list(graph.get("config_only", [])):
        out[service].add(service)
    return out


# Input: chart (dict[str, Any]), names (dict[str, set[str]]), links (set[frozenset])
# Output: dict[str, int]
# Processing: For measuring only: how many of a diagram's arrows have both ends matched (as the evaluation matches part names) to a name, and how many are also joined by a link between the units those names stand for.
# Changed by: Claude Code
# Date: 2026-12-25
def support(chart: dict[str, Any], names: dict[str, set[str]], links: set[frozenset]) -> dict[str, int]:
    from ml.whiteboard_data.evaluate import similarity

    spoken = {n: re.sub(r"[/_\-.]+", " ", n) for n in names}
    cands = {nid: set().union(*[names[n] for n, text in spoken.items() if similarity(node["label"], text) >= 0.5])
             for nid, node in chart["nodes"].items()}
    edges = [e for e in chart["edges"] if e["from"] != e["to"] and e["from"] in cands and e["to"] in cands]
    named = [e for e in edges if cands[e["from"]] and cands[e["to"]]]
    joined = [e for e in named if any(a != b and frozenset((a, b)) in links
                                      for a in cands[e["from"]] for b in cands[e["to"]])]
    return {"arrows": len(edges), "both_ends_named": len(named), "supported": len(joined)}


# Input: repo (str), commit (str), folder (Path), caches (list[Path])
# Output: Path | None
# Processing: A checkout of the repository at its pinned commit: an existing one in folder or a cache when its HEAD matches, else a new blobless sparse (code and manifests only) clone made under a temporary name and renamed when done.
# Changed by: Claude Code
# Date: 2026-12-25
def checkout(repo: str, commit: str, folder: Path, caches: list[Path] | None = None) -> Path | None:
    name = repo.replace("/", "__")
    for base in [folder] + list(caches or []):
        target = base / name
        if (target / ".git").exists():
            head = subprocess.run(["git", "-C", str(target), "rev-parse", "HEAD"], capture_output=True, text=True)
            if head.stdout.strip() == commit:
                return target
    target = folder / f"{name}@{commit[:12]}"
    if (target / ".git").exists():
        return target
    temp = folder / f".tmp-{name}-{os.getpid()}"
    shutil.rmtree(temp, ignore_errors=True)
    temp.mkdir(parents=True)
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    steps = [["git", "init", "-q"], ["git", "remote", "add", "origin", f"https://github.com/{repo}.git"],
             ["git", "config", "core.sparseCheckout", "true"],
             ["git", "fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit],
             ["git", "sparse-checkout", "set", "--no-cone", *SPARSE], ["git", "checkout", "-q", "FETCH_HEAD"]]
    for step in steps:
        try:
            done = subprocess.run(step, cwd=temp, capture_output=True, timeout=600, env=env)
        except subprocess.TimeoutExpired:
            done = None
        if done is None or done.returncode != 0:
            shutil.rmtree(temp, ignore_errors=True)
            return None
    temp.rename(target)
    return target


if __name__ == "__main__":
    print(summary(Path(sys.argv[1])))
