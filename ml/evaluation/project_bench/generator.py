"""Generate realistic multi-file projects, small to large, in Python, JavaScript or TypeScript.

A project is a backend for one or more business domains (a bookstore, a clinic, a fleet...). Every entity
of a domain gets the layers a real service has: a model that validates, a repository that stores, a
service with the business rules, API routes, and tests. Around them sit the shared pieces (config,
database, errors, router, entry point), the general-purpose helpers the fields call for (slugs for titles,
email checks for emails, ...), and the config files (CI workflow, Dockerfile, compose file, manifest).

The output is real, runnable code: the generated tests pass (``python -m pytest`` or ``node --test``).
Generation is deterministic: the same domain, language, size and seed always give the same files.

Every file comes with a manifest entry saying what it is and what it was built from, which the benchmark
(:mod:`ml.evaluation.project_bench.bench`) replays as an agent building the project step by step.
"""

from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ml.evaluation.project_bench.catalog import BY_KEY, HELPERS, reference

LANGUAGES = ("python", "javascript", "typescript")

# Each field: (name, kind). The kind picks a type, a sample value and the helpers it needs.
DOMAINS: dict[str, dict[str, list[tuple[str, str]]]] = {
    "bookstore": {
        "book": [("title", "title"), ("author_name", "name"), ("price", "price"), ("tags", "tags"), ("edition", "edition"), ("summary", "text")],
        "author": [("name", "name"), ("email", "email"), ("bio", "text")],
        "customer": [("name", "name"), ("email", "email"), ("password", "password"), ("card_number", "card")],
        "order": [("customer_email", "email"), ("status", "status"), ("quantity", "quantity"), ("price", "price")],
        "review": [("title", "title"), ("rating", "rating"), ("body", "text")],
        "shelf": [("name", "name"), ("color", "color"), ("tags", "tags")],
        "coupon": [("code", "name"), ("price", "price"), ("duration", "duration")],
    },
    "clinic": {
        "patient": [("name", "name"), ("email", "email"), ("password", "password"), ("notes", "text")],
        "doctor": [("name", "name"), ("email", "email"), ("tags", "tags")],
        "appointment": [("title", "title"), ("status", "status"), ("duration", "duration")],
        "prescription": [("name", "name"), ("quantity", "quantity"), ("notes", "text")],
        "invoice": [("customer_email", "email"), ("price", "price"), ("status", "status"), ("card_number", "card")],
        "room": [("name", "name"), ("color", "color"), ("ip_address", "ip")],
        "lab_result": [("title", "title"), ("rating", "rating"), ("report", "text"), ("file_size", "size")],
    },
    "fleet": {
        "vehicle": [("name", "name"), ("status", "status"), ("color", "color"), ("firmware_version", "version")],
        "driver": [("name", "name"), ("email", "email"), ("rating", "rating")],
        "trip": [("title", "title"), ("duration", "duration"), ("status", "status")],
        "maintenance": [("title", "title"), ("price", "price"), ("notes", "text")],
        "depot": [("name", "name"), ("ip_address", "ip"), ("tags", "tags")],
        "fuel_log": [("quantity", "quantity"), ("price", "price"), ("import_line", "import")],
        "telemetry": [("title", "title"), ("file_size", "size"), ("firmware_version", "version")],
    },
    "events": {
        "event": [("title", "title"), ("summary", "text"), ("duration", "duration"), ("tags", "tags")],
        "venue": [("name", "name"), ("ip_address", "ip"), ("color", "color")],
        "ticket": [("customer_email", "email"), ("price", "price"), ("status", "status"), ("card_number", "card")],
        "speaker": [("name", "name"), ("email", "email"), ("bio", "text")],
        "sponsor": [("name", "name"), ("price", "price"), ("tags", "tags")],
        "session": [("title", "title"), ("rating", "rating"), ("duration", "duration")],
        "attendee": [("name", "name"), ("email", "email"), ("password", "password")],
    },
}

KIND_SAMPLES = {
    "title": "Hello World Guide", "name": "Ada Lovelace", "email": "ada@example.com", "password": "s3cret-pass",
    "price": 19.5, "tags": ["new", "sale", "new"], "edition": 3, "text": "<p>Plain <b>words</b> here</p>",
    "status": "open", "quantity": 4, "rating": 4, "card": "4539 1488 0343 6467", "color": "#ff8800",
    "duration": "1h30m", "ip": "10.0.0.7", "version": "1.4.2", "size": 1572864, "import": 'a,"b,c",d',
}
"""A valid value of each field kind, used for seed data and tests."""

UNIQUE_SAMPLES = {"email": "unique.{e}@example.com", "price": 987.25, "quantity": 987, "rating": 5, "edition": 7,
                  "size": 987654, "card": "4111 1111 1111 1111", "ip": "10.9.8.7", "version": "9.8.7",
                  "color": "#123456", "duration": "9h", "tags": ["unique"], "status": "done"}
"""A second valid value of each field kind, different from KIND_SAMPLES (for duplicate tests)."""


# Input: kind (str), entity (str)
# Output: object
# Processing: A valid value for a field kind that differs from the usual sample.
# Changed by: Claude Code
# Date: 2026-12-21
def unique_value(kind: str, entity: str):
    value = UNIQUE_SAMPLES.get(kind, f"Unique {pascal(entity)} Value")
    return value.format(e=entity) if isinstance(value, str) else value


PY_TYPES = {"price": "float", "tags": "list", "edition": "int", "quantity": "int", "rating": "int", "size": "int"}
TS_TYPES = {"price": "number", "tags": "string[]", "edition": "number", "quantity": "number", "rating": "number", "size": "number"}

# Field kind -> (helper key, how the service uses it). The use is one line of the service's create().
KIND_HELPERS: dict[str, list[str]] = {}
for _h in HELPERS:
    for _kind in _h.uses:
        KIND_HELPERS.setdefault(_kind, []).append(_h.key)
SHARED_HELPERS = ("deep_merge", "chunk", "pick", "omit", "camel_to_snake", "snake_to_camel", "deep_get",
                  "flatten_dict", "parse_query", "build_query")
"""Helpers every project's shared layer needs (config merging, pagination, request parsing...)."""

SIZES = {"small": (1, 3), "medium": (1, 7), "large": (3, 7)}
"""Size -> (domains, entities per domain)."""

PROFILES = ("default", "realistic")
"""default: every file short, as in results v1-v3. realistic: entities grow by a seeded maturity and helpers share
utility modules, so file lengths follow those measured in real projects (see realistic.py and sizes.py)."""


@dataclass
class FileSpec:
    """One generated file and how it came to be: what it is and which files and helpers it builds on."""

    path: str
    role: str  # config | helper | shared | model | repository | service | routes | router | entry | test
    deps: list[str] = field(default_factory=list)
    detail_deps: list[str] = field(default_factory=list)  # deps whose details (fields), not just signatures, are needed
    helper: str | None = None  # the catalogue key, for role == "helper"
    entity: str | None = None
    domain: str | None = None
    lines: list[int] | None = None  # for a helper sharing a module with others: its own line range (realistic profile)


@dataclass
class Project:
    """A generated project: where it is, and its manifest in build order."""

    name: str
    language: str
    size: str
    root: str
    files: list[FileSpec]
    entities: list[str]
    helpers: list[str]
    profile: str = "default"

    # Input: none
    # Output: dict
    # Processing: The manifest as plain JSON-ready data.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def manifest(self) -> dict:
        return {**{k: v for k, v in asdict(self).items() if k != "files"}, "files": [asdict(f) for f in self.files]}


# Input: text (str)
# Output: str
# Processing: snake_case to PascalCase.
# Changed by: Claude Code
# Date: 2026-12-21
def pascal(text: str) -> str:
    return "".join(p.title() for p in text.split("_"))


# Input: text (str)
# Output: str
# Processing: snake_case to camelCase.
# Changed by: Claude Code
# Date: 2026-12-21
def camel(text: str) -> str:
    head, *rest = text.split("_")
    return head + "".join(p.title() for p in rest)


# Input: entity (str)
# Output: str
# Processing: A simple English plural for route paths and table names.
# Changed by: Claude Code
# Date: 2026-12-21
def plural(entity: str) -> str:
    return entity[:-1] + "ies" if entity.endswith("y") and entity[-2] not in "aeiou" else entity + "s"


# ---------------------------------------------------------------- Python


class PythonWriter:
    """Writes one project's files in Python (dataclasses, a small router, pytest)."""

    ext = ".py"

    # Input: package (str)
    # Output: None
    # Processing: Remember the top package name.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def __init__(self, package: str):
        self.pkg = package

    # Input: key (str)
    # Output: str
    # Processing: Path of one helper's module.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def helper_path(self, key: str) -> str:
        return f"{self.pkg}/utils/{key}.py"

    # Input: key (str)
    # Output: str
    # Processing: The helper module: its reference code under a one-line docstring.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def helper(self, key: str) -> str:
        code, _ = reference(BY_KEY[key], "python")
        return f'"""{BY_KEY[key].query[0].upper() + BY_KEY[key].query[1:]}."""\n\n{code}'

    # Input: key (str)
    # Output: str
    # Processing: The import line for a helper.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def helper_import(self, key: str) -> str:
        return f"from {self.pkg}.utils.{key} import {BY_KEY[key].py_name}"

    # Input: none
    # Output: dict[str, str]
    # Processing: The shared layer: package marker, config, database, errors, pagination.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def shared(self) -> dict[str, str]:
        p = self.pkg
        return {
            f"{p}/__init__.py": f'"""{p}: generated backend service."""\n',
            f"{p}/utils/__init__.py": '"""General-purpose helpers."""\n',
            f"{p}/config.py": f'''"""Settings: defaults, then a settings file, then environment variables."""

import json
import os

from {p}.utils.deep_merge import deep_merge
from {p}.utils.flatten_dict import flatten_dict
from {p}.utils.deep_get import deep_get

DEFAULTS = {{
    "app": {{"name": "{p}", "debug": False, "page_size": 20}},
    "database": {{"url": "memory://", "pool": {{"min": 1, "max": 5}}}},
    "auth": {{"token_ttl": "12h", "hash_rounds": 12}},
}}


def load_settings(path=None, environ=None):
    """Merge the defaults with an optional JSON file and APP__SECTION__KEY environment variables."""
    settings = DEFAULTS
    if path and os.path.exists(path):
        with open(path) as handle:
            settings = deep_merge(settings, json.load(handle))
    overrides = {{}}
    for key, value in (environ or {{}}).items():
        if key.startswith("APP__"):
            section, _, name = key[5:].lower().partition("__")
            overrides.setdefault(section, {{}})[name] = value
    return deep_merge(settings, overrides)


def setting(settings, dotted, default=None):
    """One setting by its dotted path, like "database.pool.max"."""
    return deep_get(settings, dotted, default)


def describe(settings):
    """Every setting as dotted key = value lines, for the startup log."""
    return [f"{{key}} = {{value}}" for key, value in sorted(flatten_dict(settings).items())]
''',
            f"{p}/errors.py": '''"""Errors the API turns into HTTP responses."""


class AppError(Exception):
    """Base error with an HTTP status."""

    status = 500

    def __init__(self, message, details=None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_dict(self):
        return {"error": type(self).__name__, "message": self.message, "details": self.details}


class ValidationError(AppError):
    status = 422


class NotFound(AppError):
    status = 404


class Conflict(AppError):
    status = 409
''',
            f"{p}/db.py": f'''"""A small in-memory database with tables, ids and simple queries."""

import itertools
import threading

from {p}.errors import NotFound


class Table:
    """One table: rows by id, with insert, get, update, delete and filtering."""

    def __init__(self, name):
        self.name = name
        self.rows = {{}}
        self.ids = itertools.count(1)
        self.lock = threading.Lock()

    def insert(self, row):
        with self.lock:
            row = dict(row, id=next(self.ids))
            self.rows[row["id"]] = row
            return dict(row)

    def get(self, row_id):
        row = self.rows.get(row_id)
        if row is None:
            raise NotFound(f"{{self.name}} {{row_id}} not found")
        return dict(row)

    def update(self, row_id, changes):
        with self.lock:
            row = self.get(row_id)
            row.update(changes)
            self.rows[row_id] = row
            return dict(row)

    def delete(self, row_id):
        with self.lock:
            self.get(row_id)
            del self.rows[row_id]

    def where(self, **conditions):
        return [dict(r) for r in self.rows.values() if all(r.get(k) == v for k, v in conditions.items())]

    def all(self):
        return [dict(r) for r in self.rows.values()]


class Database:
    """Tables by name, created on first use."""

    def __init__(self):
        self.tables = {{}}

    def table(self, name):
        if name not in self.tables:
            self.tables[name] = Table(name)
        return self.tables[name]


DB = Database()
''',
            f"{p}/pagination.py": f'''"""Pages of results and the links between them."""

from {p}.utils.chunk import chunk
from {p}.utils.build_query import build_query
from {p}.utils.parse_query import parse_query


def paginate(items, page=1, size=20):
    """One page of items plus the page count."""
    pages = chunk(items, size) or [[]]
    page = max(1, min(int(page), len(pages)))
    return {{"items": pages[page - 1], "page": page, "pages": len(pages), "total": len(items)}}


def page_links(path, query, result):
    """Links to the previous and next pages, keeping the rest of the query."""
    params = parse_query(query)
    links = {{}}
    if result["page"] > 1:
        links["prev"] = path + "?" + build_query(dict(params, page=result["page"] - 1))
    if result["page"] < result["pages"]:
        links["next"] = path + "?" + build_query(dict(params, page=result["page"] + 1))
    return links
''',
            f"{p}/serialize.py": f'''"""Turning rows into API responses and back."""

from {p}.utils.camel_to_snake import camel_to_snake
from {p}.utils.snake_to_camel import snake_to_camel
from {p}.utils.omit import omit
from {p}.utils.pick import pick

PRIVATE = ("password", "card_number")


def to_api(row):
    """A row as the API shows it: private fields dropped, keys in camelCase."""
    return {{snake_to_camel(k): v for k, v in omit(row, PRIVATE).items()}}


def from_api(payload, allowed):
    """A request body as a row: keys back to snake_case, unknown keys dropped."""
    return pick({{camel_to_snake(k): v for k, v in payload.items()}}, allowed)
''',
        }

    # Input: entity (str), fields (list[tuple[str, str]]), helpers (list[str])
    # Output: dict[str, str]
    # Processing: Model, repository, service, routes and tests for one entity.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def entity(self, entity: str, fields: list[tuple[str, str]], domain: str) -> dict[str, str]:
        p, E, ents = self.pkg, pascal(entity), plural(entity)
        mod = f"{p}.{domain}"
        names = [f for f, _ in fields]
        model_fields = "\n".join(f"    {f}: {PY_TYPES.get(k, 'str')} = None" for f, k in fields)
        checks = []
        uses: list[str] = []
        for f, k in fields:
            if k == "email":
                checks.append(f'        if self.{f} is not None and not is_valid_email(self.{f}):\n            problems["{f}"] = "not a valid email address"')
                uses.append("is_valid_email")
            elif k == "card":
                checks.append(f'        if self.{f} is not None and not luhn_valid(self.{f}):\n            problems["{f}"] = "card number fails its checksum"')
                uses.append("luhn")
            elif k == "ip":
                checks.append(f'        if self.{f} is not None and not is_ipv4(self.{f}):\n            problems["{f}"] = "not an IPv4 address"')
                uses.append("is_ipv4")
            elif k == "rating":
                checks.append(f'        if self.{f} is not None and clamp(self.{f}, 1, 5) != self.{f}:\n            problems["{f}"] = "must be between 1 and 5"')
                uses.append("clamp")
            elif k in ("price", "quantity"):
                checks.append(f'        if self.{f} is not None and self.{f} < 0:\n            problems["{f}"] = "cannot be negative"')
            elif k in ("title", "name"):
                checks.append(f'        if not self.{f}:\n            problems["{f}"] = "is required"')
        model_imports = "\n".join(self.helper_import(k) for k in dict.fromkeys(uses))
        model = f'''"""The {entity.replace("_", " ")} record and its validation rules."""

from dataclasses import asdict, dataclass

from {p}.errors import ValidationError
{model_imports}


@dataclass
class {E}:
    """One {entity.replace("_", " ")}."""

{model_fields}
    id: int = None

    def validate(self):
        """Raise ValidationError listing every field that is wrong."""
        problems = {{}}
{chr(10).join(checks) or "        pass"}
        if problems:
            raise ValidationError("invalid {entity.replace("_", " ")}", problems)
        return self

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(**{{k: v for k, v in data.items() if k in cls.__dataclass_fields__}})


FIELDS = {names!r}
'''
        search_field = next((f for f, k in fields if k in ("title", "name")), names[0])
        status_field = next((f for f, k in fields if k == "status"), None)
        repo = f'''"""Storage for {ents.replace("_", " ")}."""

from {p}.db import DB
from {mod}.models.{entity} import {E}

TABLE = "{ents}"


def add({entity}):
    """Store a new {entity.replace("_", " ")} and return it with its id."""
    return {E}.from_dict(DB.table(TABLE).insert({entity}.to_dict()))


def get({entity}_id):
    return {E}.from_dict(DB.table(TABLE).get({entity}_id))


def update({entity}_id, changes):
    return {E}.from_dict(DB.table(TABLE).update({entity}_id, changes))


def remove({entity}_id):
    DB.table(TABLE).delete({entity}_id)


def find(**conditions):
    return [{E}.from_dict(row) for row in DB.table(TABLE).where(**conditions)]


def all_{ents}():
    return [{E}.from_dict(row) for row in DB.table(TABLE).all()]


def find_by_{search_field}(value):
    """Every {entity.replace("_", " ")} whose {search_field.replace("_", " ")} matches exactly."""
    return find({search_field}=value)
'''
        svc_helpers: list[str] = []
        prepare = []
        extra = []
        for f, k in fields:
            if k == "title":
                prepare.append(f'    data["slug"] = slugify(data.get("{f}") or "")')
                svc_helpers.append("slugify")
            elif k == "text":
                prepare.append(f'    if data.get("{f}"):\n        data["{f}"] = truncate(strip_tags(data["{f}"]), 500)')
                svc_helpers += ["truncate", "strip_tags"]
                extra.append(f'''

def {f}_preview({entity}_id, limit=80):
    """The {f.replace("_", " ")} as safe, short HTML for a list view."""
    item = repository.get({entity}_id)
    return escape_html(truncate(item.{f} or "", limit))


def {f}_words({entity}_id):
    return word_count(repository.get({entity}_id).{f} or "")''')
                svc_helpers += ["escape_html", "word_count"]
            elif k == "tags":
                prepare.append(f'    data["{f}"] = unique(data.get("{f}") or [])')
                svc_helpers.append("unique")
            elif k == "name":
                prepare.append(f'    if data.get("{f}"):\n        data["{f}"] = title_case(data["{f}"].strip())')
                svc_helpers.append("title_case")
                extra.append(f'''

def suggest_{f}(query, limit=5):
    """The {ents.replace("_", " ")} whose {f.replace("_", " ")} is closest to a possibly misspelt query."""
    scored = sorted(repository.all_{ents}(), key=lambda item: levenshtein((item.{f} or "").lower(), query.lower()))
    return scored[:limit]''')
                svc_helpers.append("levenshtein")
            elif k == "duration":
                prepare.append(f'    if isinstance(data.get("{f}"), str):\n        data["{f}"] = parse_duration(data["{f}"])')
                svc_helpers.append("parse_duration")
                extra.append(f'''

def {f}_label({entity}_id):
    return format_duration(repository.get({entity}_id).{f} or 0)''')
                svc_helpers.append("format_duration")
            elif k == "size":
                extra.append(f'''

def {f}_label({entity}_id):
    return human_size(repository.get({entity}_id).{f} or 0)''')
                svc_helpers.append("human_size")
            elif k == "color":
                extra.append(f'''

def {f}_rgb({entity}_id):
    return hex_to_rgb(repository.get({entity}_id).{f} or "#000000")''')
                svc_helpers.append("hex_to_rgb")
            elif k == "version":
                extra.append(f'''

def newest(limit=10):
    """The {ents.replace("_", " ")} with the highest {f.replace("_", " ")} first."""
    import functools
    items = repository.all_{ents}()
    items.sort(key=functools.cmp_to_key(lambda a, b: compare_versions(b.{f} or "0", a.{f} or "0")))
    return items[:limit]''')
                svc_helpers.append("semver_compare")
            elif k == "email":
                extra.append(f'''

def masked_{f}({entity}_id):
    return mask_email(repository.get({entity}_id).{f} or "")''')
                svc_helpers.append("mask_email")
            elif k == "edition":
                extra.append(f'''

def {f}_label({entity}_id):
    return to_roman(repository.get({entity}_id).{f} or 1)''')
                svc_helpers.append("roman")
            elif k == "import":
                extra.append(f'''

def import_rows(lines):
    """Create one {entity.replace("_", " ")} per CSV line (header first)."""
    header, *rows = [parse_csv_line(line) for line in lines if line.strip()]
    return [create(dict(zip(header, row))) for row in rows]''')
                svc_helpers.append("parse_csv_line")
            elif k == "quantity":
                extra.append(f'''

def share_of_{f}({entity}_id):
    """This {entity.replace("_", " ")}'s share of the total {f.replace("_", " ")}, as a percentage."""
    total = sum(item.{f} or 0 for item in repository.all_{ents}())
    return format_percent(repository.get({entity}_id).{f} or 0, total)''')
                svc_helpers.append("percent")
            elif k in ("price",) and not any(e.startswith("\n\ndef median_") for e in extra):
                extra.append(f'''

def median_{f}():
    values = [item.{f} for item in repository.all_{ents}() if item.{f} is not None]
    return median(values) if values else None''')
                svc_helpers.append("median")
        if status_field:
            extra.append(f'''

def by_{status_field}():
    """The {ents.replace("_", " ")} grouped by {status_field.replace("_", " ")}, and how many of each."""
    rows = [item.to_dict() for item in repository.all_{ents}()]
    return {{"groups": group_by(rows, "{status_field}"), "counts": count_by(rows, "{status_field}")}}


def {status_field}_codes():
    """Short codes for each {status_field.replace("_", " ")}, and back."""
    codes = {{"open": "O", "done": "D", "cancelled": "C"}}
    return {{"to_code": codes, "from_code": invert_dict(codes)}}''')
            svc_helpers += ["group_by", "count_by", "invert_dict"]
        svc_helpers = list(dict.fromkeys(svc_helpers))
        svc_imports = "\n".join(self.helper_import(k) for k in svc_helpers)
        service = f'''"""Business rules for {ents.replace("_", " ")}: creating, changing, finding and reporting."""

from {p}.errors import Conflict
from {p}.pagination import paginate
{svc_imports}
from {mod}.models.{entity} import FIELDS, {E}
from {mod}.repositories import {entity}_repository as repository


def prepare(data):
    """Clean a {entity.replace("_", " ")} payload before it is validated."""
    data = dict(data)
{chr(10).join(prepare) or "    pass"}
    return {{k: v for k, v in data.items() if k in FIELDS}}


def create(data):
    item = {E}.from_dict(prepare(data)).validate()
    if repository.find_by_{search_field}(item.{search_field}):
        raise Conflict("{entity.replace("_", " ")} already exists", {{"{search_field}": item.{search_field}}})
    return repository.add(item)


def change({entity}_id, data):
    current = repository.get({entity}_id).to_dict()
    current.update(prepare(data))
    {E}.from_dict(current).validate()
    return repository.update({entity}_id, current)


def delete({entity}_id):
    repository.remove({entity}_id)


def listing(page=1, size=20, **filters):
    items = repository.find(**filters) if filters else repository.all_{ents}()
    return paginate([item.to_dict() for item in items], page, size)
{"".join(extra)}
'''
        routes = f'''"""HTTP routes for {ents.replace("_", " ")}."""

from {p}.errors import AppError
from {p}.pagination import page_links
from {p}.serialize import from_api, to_api
from {mod}.models.{entity} import FIELDS
from {mod}.services import {entity}_service as service

BASE = "/{ents.replace("_", "-")}"


def handle(call):
    """Run a service call and shape its answer, or the error, as (status, body)."""
    try:
        return call()
    except AppError as error:
        return error.status, error.to_dict()


def list_{ents}(request):
    query = request.get("query", "")
    result = service.listing(int(request.get("page", 1)))
    return 200, {{"items": [to_api(r) for r in result["items"]], "links": page_links(BASE, query, result)}}


def create_{entity}(request):
    return handle(lambda: (201, to_api(service.create(from_api(request["body"], FIELDS)).to_dict())))


def update_{entity}(request, {entity}_id):
    return handle(lambda: (200, to_api(service.change({entity}_id, from_api(request["body"], FIELDS)).to_dict())))


def delete_{entity}(request, {entity}_id):
    return handle(lambda: (service.delete({entity}_id), (204, None))[1])


ROUTES = [
    ("GET", BASE, list_{ents}),
    ("POST", BASE, create_{entity}),
    ("PUT", BASE + "/<id>", update_{entity}),
    ("DELETE", BASE + "/<id>", delete_{entity}),
]
'''
        sample = {f: KIND_SAMPLES[k] for f, k in fields}
        test = f'''"""Tests for {ents.replace("_", " ")}."""

import pytest

from {p}.errors import Conflict, ValidationError
from {mod}.services import {entity}_service as service

SAMPLE = {sample!r}


def test_create_and_list():
    created = service.create(SAMPLE)
    assert created.id
    assert service.listing()["total"] >= 1


def test_duplicate_is_refused():
    data = dict(SAMPLE, {search_field}={unique_value(dict(fields)[search_field], entity)!r})
    service.create(data)
    with pytest.raises(Conflict):
        service.create(data)


def test_bad_data_is_refused():
    bad = dict(SAMPLE)
    {"bad[" + repr(search_field) + "] = ''" if any(k in ("title", "name") for _, k in fields) else "bad = None"}
    with pytest.raises((ValidationError, TypeError, AttributeError)):
        service.create(bad)
'''
        base = f"{p}/{domain}"
        return {f"{base}/models/{entity}.py": model, f"{base}/repositories/{entity}_repository.py": repo,
                f"{base}/services/{entity}_service.py": service, f"{base}/routes/{entity}_routes.py": routes,
                f"tests/{domain}/test_{entity}.py": test,
                "__uses__": json.dumps({"model": list(dict.fromkeys(uses)), "service": svc_helpers})}

    # Input: domains (dict[str, list[str]])
    # Output: dict[str, str]
    # Processing: Package markers, the router that gathers every route, and the entry point.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def wiring(self, domains: dict[str, list[str]]) -> dict[str, str]:
        p = self.pkg
        out = {}
        for domain in domains:
            for sub in ("", "models", "repositories", "services", "routes"):
                out[f"{p}/{domain}/{sub + '/' if sub else ''}__init__.py"] = '"""Generated package."""\n'
        imports = "\n".join(f"from {p}.{d}.routes import {e}_routes" for d, es in domains.items() for e in es)
        tables = " + ".join(f"{e}_routes.ROUTES" for es in domains.values() for e in es)
        out[f"{p}/router.py"] = f'''"""Every route of the service, and matching a request to one."""

{imports}

ROUTES = {tables}


def match(method, path):
    """The handler and path arguments for a request, or (None, None)."""
    parts = path.rstrip("/").split("/")
    for verb, pattern, handler in ROUTES:
        want = pattern.split("/")
        if verb != method or len(want) != len(parts):
            continue
        args = [int(p) for w, p in zip(want, parts) if w == "<id>"]
        if all(w == p or w == "<id>" for w, p in zip(want, parts)):
            return handler, args
    return None, None


def dispatch(method, path, request=None):
    handler, args = match(method, path)
    if handler is None:
        return 404, {{"error": "NotFound", "message": f"no route for {{method}} {{path}}"}}
    return handler(request or {{}}, *args)
'''
        out[f"{p}/main.py"] = f'''"""Start the service: load settings, log them, and serve requests."""

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

from {p}.config import describe, load_settings
from {p}.router import dispatch


class Handler(BaseHTTPRequestHandler):
    def _serve(self):
        path, _, query = self.path.partition("?")
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{{}}") if length else {{}}
        status, payload = dispatch(self.command, path, {{"query": query, "body": body}})
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if payload is not None:
            self.wfile.write(json.dumps(payload).encode())

    do_GET = do_POST = do_PUT = do_DELETE = _serve


def main():
    settings = load_settings(os.environ.get("APP_SETTINGS"), os.environ)
    for line in describe(settings):
        print(line)
    HTTPServer(("0.0.0.0", int(os.environ.get("PORT", 8000))), Handler).serve_forever()


if __name__ == "__main__":
    main()
'''
        out["tests/__init__.py"] = ""
        for domain in domains:
            out[f"tests/{domain}/__init__.py"] = ""
        out["tests/test_router.py"] = f'''"""Routing tests."""

from {p}.router import ROUTES, dispatch


def test_every_route_has_a_handler():
    assert all(callable(handler) for _, _, handler in ROUTES)


def test_unknown_route_is_404():
    assert dispatch("GET", "/nope")[0] == 404
'''
        return out

    # Input: name (str), has_db (bool)
    # Output: dict[str, str]
    # Processing: Manifest, Dockerfile, CI workflow and compose file.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def configs(self, name: str) -> dict[str, str]:
        return {
            "pyproject.toml": f'''[project]
name = "{name}"
version = "0.1.0"
requires-python = ">=3.10"
dependencies = []

[project.optional-dependencies]
dev = ["pytest>=8", "flake8>=7"]

[tool.pytest.ini_options]
testpaths = ["tests"]
''',
            "Dockerfile": f'''FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml ./
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir .
COPY {self.pkg} ./{self.pkg}
EXPOSE 8000
CMD ["python", "-m", "{self.pkg}.main"]
''',
            ".github/workflows/ci.yml": '''name: Python application
on:
  push:
    branches: [ "main" ]
  pull_request:
    branches: [ "main" ]
permissions:
  contents: read
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
    - uses: actions/checkout@v4
    - name: Set up Python 3.12
      uses: actions/setup-python@v5
      with:
        python-version: "3.12"
    - name: Install dependencies
      run: |
        python -m pip install --upgrade pip
        pip install flake8 pytest
        if [ -f requirements.txt ]; then pip install -r requirements.txt; fi
    - name: Lint with flake8
      run: |
        flake8 . --count --select=E9,F63,F7,F82 --show-source --statistics
        flake8 . --count --exit-zero --max-complexity=10 --max-line-length=127 --statistics
    - name: Test with pytest
      run: |
        pytest
''',
            "docker-compose.yml": f'''services:
  db:
    image: postgres:16
    restart: always
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: change-me
      POSTGRES_DB: {name.replace("-", "_")}
    volumes:
      - db-data:/var/lib/postgresql/data
  adminer:
    image: adminer
    restart: always
    ports:
      - "8080:8080"
  backend:
    build: .
    depends_on:
      - db
    environment:
      APP__DATABASE__URL: postgresql://app:change-me@db/{name.replace("-", "_")}
    ports:
      - "8000:8000"
volumes:
  db-data:
''',
        }


# ---------------------------------------------------------------- JavaScript / TypeScript


class ScriptWriter:
    """Writes one project's files in JavaScript (CommonJS-free ES modules) or TypeScript, tested with node:test."""

    # Input: language (str)
    # Output: None
    # Processing: Pick the file extension and whether to add types.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def __init__(self, language: str):
        self.ts = language == "typescript"
        self.ext = ".ts" if self.ts else ".js"
        self.language = language

    # Input: name (str), kind (str)
    # Output: str
    # Processing: A type annotation (TypeScript) or nothing.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def t(self, kind: str) -> str:
        return f": {kind}" if self.ts else ""

    # Input: key (str)
    # Output: str
    # Processing: Path of one helper's module.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def helper_path(self, key: str) -> str:
        return f"src/utils/{BY_KEY[key].js_name}{self.ext}"

    # Input: key (str)
    # Output: str
    # Processing: The helper module: its reference code, exported.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def helper(self, key: str) -> str:
        code, name = reference(BY_KEY[key], self.language)
        return f"// {BY_KEY[key].query[0].upper() + BY_KEY[key].query[1:]}.\n\nexport {code}"

    # Input: key (str), depth (int)
    # Output: str
    # Processing: The import line for a helper from a file `depth` folders below src/.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def helper_import(self, key: str, depth: int) -> str:
        up = "../" * depth if depth else "./"
        return f"import {{ {BY_KEY[key].js_name} }} from '{up}utils/{BY_KEY[key].js_name}{self.ext}';"

    # Input: none
    # Output: dict[str, str]
    # Processing: The shared layer: config, database, errors, pagination, serialisation.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def shared(self) -> dict[str, str]:
        x, T = self.ext, self.t
        rec = "Record<string, any>"
        return {
            f"src/config{x}": f'''// Settings: defaults, then a settings file, then environment variables.
import {{ readFileSync, existsSync }} from 'node:fs';
{self.helper_import("deep_merge", 0)}
{self.helper_import("flatten_dict", 0)}
{self.helper_import("deep_get", 0)}

export const DEFAULTS{T(rec)} = {{
  app: {{ name: 'service', debug: false, pageSize: 20 }},
  database: {{ url: 'memory://', pool: {{ min: 1, max: 5 }} }},
  auth: {{ tokenTtl: '12h', hashRounds: 12 }},
}};

export function loadSettings(path{T("string | undefined")}, environ{T(rec)} = {{}}){T(rec)} {{
  let settings = DEFAULTS;
  if (path && existsSync(path)) settings = deepMerge(settings, JSON.parse(readFileSync(path, 'utf8')));
  const overrides{T(rec)} = {{}};
  for (const [key, value] of Object.entries(environ)) {{
    if (!key.startsWith('APP__')) continue;
    const [section, name] = key.slice(5).toLowerCase().split('__');
    (overrides[section] ||= {{}})[name] = value;
  }}
  return deepMerge(settings, overrides);
}}

export function setting(settings{T(rec)}, dotted{T("string")}, fallback{T("any")} = null) {{
  return deepGet(settings, dotted, fallback);
}}

export function describe(settings{T(rec)}){T("string[]")} {{
  return Object.entries(flattenDict(settings)).sort().map(([k, v]) => `${{k}} = ${{v}}`);
}}
''',
            f"src/errors{x}": f'''// Errors the API turns into HTTP responses.
export class AppError extends Error {{
  status{T("number")} = 500;
  details{T(rec)};
  constructor(message{T("string")}, details{T(rec)} = {{}}) {{
    super(message);
    this.details = details;
  }}
  toJSON() {{
    return {{ error: this.constructor.name, message: this.message, details: this.details }};
  }}
}}

export class ValidationError extends AppError {{ status = 422; }}
export class NotFound extends AppError {{ status = 404; }}
export class Conflict extends AppError {{ status = 409; }}
''',
            f"src/db{x}": f'''// A small in-memory database with tables, ids and simple queries.
import {{ NotFound }} from './errors{x}';

export class Table {{
  name{T("string")};
  rows{T("Map<number, " + rec + ">")} = new Map();
  nextId = 1;
  constructor(name{T("string")}) {{
    this.name = name;
  }}
  insert(row{T(rec)}) {{
    const stored = {{ ...row, id: this.nextId++ }};
    this.rows.set(stored.id, stored);
    return {{ ...stored }};
  }}
  get(id{T("number")}) {{
    const row = this.rows.get(id);
    if (!row) throw new NotFound(`${{this.name}} ${{id}} not found`);
    return {{ ...row }};
  }}
  update(id{T("number")}, changes{T(rec)}) {{
    const row = {{ ...this.get(id), ...changes }};
    this.rows.set(id, row);
    return {{ ...row }};
  }}
  delete(id{T("number")}) {{
    this.get(id);
    this.rows.delete(id);
  }}
  where(conditions{T(rec)}) {{
    return [...this.rows.values()].filter(r => Object.entries(conditions).every(([k, v]) => r[k] === v)).map(r => ({{ ...r }}));
  }}
  all() {{
    return [...this.rows.values()].map(r => ({{ ...r }}));
  }}
}}

const tables = new Map();

export function table(name{T("string")}){T("Table")} {{
  if (!tables.has(name)) tables.set(name, new Table(name));
  return tables.get(name);
}}
''',
            f"src/pagination{x}": f'''// Pages of results and the links between them.
{self.helper_import("chunk", 0)}
{self.helper_import("build_query", 0)}
{self.helper_import("parse_query", 0)}

export function paginate(items{T("any[]")}, page = 1, size = 20) {{
  const pages = chunk(items, size);
  if (!pages.length) pages.push([]);
  const current = Math.max(1, Math.min(Number(page), pages.length));
  return {{ items: pages[current - 1], page: current, pages: pages.length, total: items.length }};
}}

export function pageLinks(path{T("string")}, query{T("string")}, result{T("{ page: number, pages: number }")}) {{
  const params = parseQuery(query);
  const links{T("Record<string, string>")} = {{}};
  if (result.page > 1) links.prev = `${{path}}?${{buildQuery({{ ...params, page: result.page - 1 }})}}`;
  if (result.page < result.pages) links.next = `${{path}}?${{buildQuery({{ ...params, page: result.page + 1 }})}}`;
  return links;
}}
''',
            f"src/serialize{x}": f'''// Turning rows into API responses and back.
{self.helper_import("camel_to_snake", 0)}
{self.helper_import("snake_to_camel", 0)}
{self.helper_import("omit", 0)}
{self.helper_import("pick", 0)}

const PRIVATE = ['password', 'card_number'];

export function toApi(row{T(rec)}) {{
  return Object.fromEntries(Object.entries(omit(row, PRIVATE)).map(([k, v]) => [snakeToCamel(k), v]));
}}

export function fromApi(payload{T(rec)}, allowed{T("string[]")}) {{
  return pick(Object.fromEntries(Object.entries(payload).map(([k, v]) => [camelToSnake(k), v])), allowed);
}}
''',
        }

    # Input: entity (str), fields (list[tuple[str, str]]), domain (str)
    # Output: dict[str, str]
    # Processing: Model, repository, service, routes and tests for one entity.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def entity(self, entity: str, fields: list[tuple[str, str]], domain: str) -> dict[str, str]:
        x, T, E, ents = self.ext, self.t, pascal(entity), plural(entity)
        cE, cents = camel(entity), camel(ents)
        rec = "Record<string, any>"
        names = [f for f, _ in fields]
        uses: list[str] = []
        checks = []
        for f, k in fields:
            if k == "email":
                checks.append(f"  if (item.{f} != null && !isValidEmail(item.{f})) problems.{f} = 'not a valid email address';"); uses.append("is_valid_email")
            elif k == "card":
                checks.append(f"  if (item.{f} != null && !luhnValid(item.{f})) problems.{f} = 'card number fails its checksum';"); uses.append("luhn")
            elif k == "ip":
                checks.append(f"  if (item.{f} != null && !isIpv4(item.{f})) problems.{f} = 'not an IPv4 address';"); uses.append("is_ipv4")
            elif k == "rating":
                checks.append(f"  if (item.{f} != null && clamp(item.{f}, 1, 5) !== item.{f}) problems.{f} = 'must be between 1 and 5';"); uses.append("clamp")
            elif k in ("price", "quantity"):
                checks.append(f"  if (item.{f} != null && item.{f} < 0) problems.{f} = 'cannot be negative';")
            elif k in ("title", "name"):
                checks.append(f"  if (!item.{f}) problems.{f} = 'is required';")
        uses = list(dict.fromkeys(uses))
        iface = ""
        if self.ts:
            iface = "export interface " + E + " {\n  id?: number;\n" + "".join(
                f"  {f}?: {TS_TYPES.get(k, 'string')};\n" for f, k in fields) + "}\n\n"
        model = f'''// The {entity.replace("_", " ")} record and its validation rules.
import {{ ValidationError }} from '../../errors{x}';
{chr(10).join(self.helper_import(k, 2) for k in uses)}

{iface}export const FIELDS = {json.dumps(names)};

export function make{E}(data{T(rec)}){T(E if self.ts else "")} {{
  return Object.fromEntries(Object.entries(data).filter(([k]) => FIELDS.includes(k) || k === 'id'));
}}

export function validate{E}(item{T(E if self.ts else "")}) {{
  const problems{T("Record<string, string>")} = {{}};
{chr(10).join(checks)}
  if (Object.keys(problems).length) throw new ValidationError('invalid {entity.replace("_", " ")}', problems);
  return item;
}}
'''
        search_field = next((f for f, k in fields if k in ("title", "name")), names[0])
        status_field = next((f for f, k in fields if k == "status"), None)
        repo = f'''// Storage for {ents.replace("_", " ")}.
import {{ table }} from '../../db{x}';
import {{ make{E} }} from '../models/{cE}{x}';
{"import type { " + E + " } from '../models/" + cE + x + "';" if self.ts else ""}

const TABLE = '{ents}';

export function add(item{T(E if self.ts else "")}) {{
  return make{E}(table(TABLE).insert(item));
}}

export function get(id{T("number")}) {{
  return make{E}(table(TABLE).get(id));
}}

export function update(id{T("number")}, changes{T(rec)}) {{
  return make{E}(table(TABLE).update(id, changes));
}}

export function remove(id{T("number")}) {{
  table(TABLE).delete(id);
}}

export function find(conditions{T(rec)}) {{
  return table(TABLE).where(conditions).map(make{E});
}}

export function all{pascal(ents)}() {{
  return table(TABLE).all().map(make{E});
}}

export function findBy{pascal(search_field)}(value{T("any")}) {{
  return find({{ {search_field}: value }});
}}
'''
        helpers: list[str] = []
        prepare, extra = [], []
        for f, k in fields:
            if k == "title":
                prepare.append(f"  data.slug = slugify(data.{f} || '');"); helpers.append("slugify")
            elif k == "text":
                prepare.append(f"  if (data.{f}) data.{f} = truncate(stripTags(data.{f}), 500);"); helpers += ["truncate", "strip_tags"]
                extra.append(f'''
export function {camel(f)}Preview(id{T("number")}, limit = 80) {{
  return escapeHtml(truncate(repository.get(id).{f} || '', limit));
}}

export function {camel(f)}Words(id{T("number")}) {{
  return wordCount(repository.get(id).{f} || '');
}}
'''); helpers += ["escape_html", "word_count"]
            elif k == "tags":
                prepare.append(f"  data.{f} = unique(data.{f} || []);"); helpers.append("unique")
            elif k == "name":
                prepare.append(f"  if (data.{f}) data.{f} = titleCase(String(data.{f}).trim());"); helpers.append("title_case")
                extra.append(f'''
export function suggest{pascal(f)}(query{T("string")}, limit = 5) {{
  return repository.all{pascal(ents)}()
    .sort((a{T("any")}, b{T("any")}) => levenshtein((a.{f} || '').toLowerCase(), query.toLowerCase()) - levenshtein((b.{f} || '').toLowerCase(), query.toLowerCase()))
    .slice(0, limit);
}}
'''); helpers.append("levenshtein")
            elif k == "duration":
                prepare.append(f"  if (typeof data.{f} === 'string') data.{f} = parseDuration(data.{f});"); helpers.append("parse_duration")
                extra.append(f'''
export function {camel(f)}Label(id{T("number")}) {{
  return formatDuration(repository.get(id).{f} || 0);
}}
'''); helpers.append("format_duration")
            elif k == "size":
                extra.append(f'''
export function {camel(f)}Label(id{T("number")}) {{
  return humanSize(repository.get(id).{f} || 0);
}}
'''); helpers.append("human_size")
            elif k == "color":
                extra.append(f'''
export function {camel(f)}Rgb(id{T("number")}) {{
  return hexToRgb(repository.get(id).{f} || '#000000');
}}
'''); helpers.append("hex_to_rgb")
            elif k == "version":
                extra.append(f'''
export function newest(limit = 10) {{
  return repository.all{pascal(ents)}().sort((a{T("any")}, b{T("any")}) => compareVersions(b.{f} || '0', a.{f} || '0')).slice(0, limit);
}}
'''); helpers.append("semver_compare")
            elif k == "email":
                extra.append(f'''
export function masked{pascal(f)}(id{T("number")}) {{
  return maskEmail(repository.get(id).{f} || '');
}}
'''); helpers.append("mask_email")
            elif k == "edition":
                extra.append(f'''
export function {camel(f)}Label(id{T("number")}) {{
  return toRoman(repository.get(id).{f} || 1);
}}
'''); helpers.append("roman")
            elif k == "import":
                extra.append(f'''
export function importRows(lines{T("string[]")}) {{
  const [header, ...rows] = lines.filter(l => l.trim()).map(parseCsvLine);
  return rows.map(row => create(Object.fromEntries(header.map((h{T("string")}, i{T("number")}) => [h, row[i]]))));
}}
'''); helpers.append("parse_csv_line")
            elif k == "quantity":
                extra.append(f'''
export function shareOf{pascal(f)}(id{T("number")}) {{
  const total = repository.all{pascal(ents)}().reduce((sum{T("number")}, item{T("any")}) => sum + (item.{f} || 0), 0);
  return formatPercent(repository.get(id).{f} || 0, total);
}}
'''); helpers.append("percent")
            elif k == "price" and "median" not in helpers:
                extra.append(f'''
export function median{pascal(f)}() {{
  const values = repository.all{pascal(ents)}().map((i{T("any")}) => i.{f}).filter((v{T("any")}) => v != null);
  return values.length ? median(values) : null;
}}
'''); helpers.append("median")
        if status_field:
            extra.append(f'''
export function by{pascal(status_field)}() {{
  const rows = repository.all{pascal(ents)}();
  return {{ groups: groupBy(rows, '{status_field}'), counts: countBy(rows, '{status_field}') }};
}}

export function {camel(status_field)}Codes() {{
  const codes = {{ open: 'O', done: 'D', cancelled: 'C' }};
  return {{ toCode: codes, fromCode: invertDict(codes) }};
}}
'''); helpers += ["group_by", "count_by", "invert_dict"]
        helpers = list(dict.fromkeys(helpers))
        service = f'''// Business rules for {ents.replace("_", " ")}: creating, changing, finding and reporting.
import {{ Conflict }} from '../../errors{x}';
import {{ paginate }} from '../../pagination{x}';
{chr(10).join(self.helper_import(k, 2) for k in helpers)}
import {{ FIELDS, make{E}, validate{E} }} from '../models/{cE}{x}';
import * as repository from '../repositories/{cE}Repository{x}';

export function prepare(input{T(rec)}) {{
  const data{T(rec)} = {{ ...input }};
{chr(10).join(prepare)}
  return make{E}(data);
}}

export function create(input{T(rec)}) {{
  const item = validate{E}(prepare(input));
  if (repository.findBy{pascal(search_field)}(item.{search_field}).length) {{
    throw new Conflict('{entity.replace("_", " ")} already exists', {{ {search_field}: item.{search_field} }});
  }}
  return repository.add(item);
}}

export function change(id{T("number")}, input{T(rec)}) {{
  const merged = {{ ...repository.get(id), ...prepare(input) }};
  validate{E}(merged);
  return repository.update(id, merged);
}}

export function remove(id{T("number")}) {{
  repository.remove(id);
}}

export function listing(page = 1, size = 20, filters{T(rec)} = {{}}) {{
  const items = Object.keys(filters).length ? repository.find(filters) : repository.all{pascal(ents)}();
  return paginate(items, page, size);
}}
{"".join(extra)}'''
        routes = f'''// HTTP routes for {ents.replace("_", " ")}.
import {{ AppError }} from '../../errors{x}';
import {{ pageLinks }} from '../../pagination{x}';
import {{ fromApi, toApi }} from '../../serialize{x}';
import {{ FIELDS }} from '../models/{cE}{x}';
import * as service from '../services/{cE}Service{x}';

const BASE = '/{ents.replace("_", "-")}';

function handle(call{T("() => [number, any]")}){T("[number, any]")} {{
  try {{
    return call();
  }} catch (error) {{
    if (error instanceof AppError) return [error.status, error.toJSON()];
    throw error;
  }}
}}

export function list{pascal(ents)}(request{T(rec)}){T("[number, any]")} {{
  const result = service.listing(Number(request.page || 1));
  return [200, {{ items: result.items.map(toApi), links: pageLinks(BASE, request.query || '', result) }}];
}}

export function create{E}(request{T(rec)}) {{
  return handle(() => [201, toApi(service.create(fromApi(request.body, FIELDS)))]);
}}

export function update{E}(request{T(rec)}, id{T("number")}) {{
  return handle(() => [200, toApi(service.change(id, fromApi(request.body, FIELDS)))]);
}}

export function delete{E}(request{T(rec)}, id{T("number")}) {{
  return handle(() => {{ service.remove(id); return [204, null]; }});
}}

export const ROUTES = [
  ['GET', BASE, list{pascal(ents)}],
  ['POST', BASE, create{E}],
  ['PUT', `${{BASE}}/<id>`, update{E}],
  ['DELETE', `${{BASE}}/<id>`, delete{E}],
];
'''
        sample = {f: KIND_SAMPLES[k] for f, k in fields}
        has_required = any(k in ("title", "name") for _, k in fields)
        test = f'''// Tests for {ents.replace("_", " ")}.
import {{ test }} from 'node:test';
import assert from 'node:assert/strict';
import * as service from '../../src/{domain}/services/{cE}Service{x}';

const SAMPLE = {json.dumps(sample)};

test('create and list', () => {{
  const created = service.create(SAMPLE);
  assert.ok(created.id);
  assert.ok(service.listing().total >= 1);
}});

test('duplicates are refused', () => {{
  const data = {{ ...SAMPLE, {search_field}: {json.dumps(unique_value(dict(fields)[search_field], entity))} }};
  service.create(data);
  assert.throws(() => service.create(data));
}});
{"" if not has_required else f"""
test('bad data is refused', () => {{
  assert.throws(() => service.create({{ ...SAMPLE, {search_field}: '' }}));
}});
"""}'''
        base = f"src/{domain}"
        return {f"{base}/models/{cE}{x}": model, f"{base}/repositories/{cE}Repository{x}": repo,
                f"{base}/services/{cE}Service{x}": service, f"{base}/routes/{cE}Routes{x}": routes,
                f"test/{domain}/{cE}.test{x}": test,
                "__uses__": json.dumps({"model": uses, "service": helpers})}

    # Input: domains (dict[str, list[str]])
    # Output: dict[str, str]
    # Processing: The router that gathers every route, and the entry point.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def wiring(self, domains: dict[str, list[str]]) -> dict[str, str]:
        x, T = self.ext, self.t
        imports = "\n".join(f"import {{ ROUTES as {camel(e)}Routes }} from './{d}/routes/{camel(e)}Routes{x}';"
                            for d, es in domains.items() for e in es)
        spread = ", ".join(f"...{camel(e)}Routes" for es in domains.values() for e in es)
        router = f'''// Every route of the service, and matching a request to one.
{imports}

export const ROUTES{T("any[]")} = [{spread}];

export function match(method{T("string")}, path{T("string")}) {{
  const parts = path.replace(/\\/$/, '').split('/');
  for (const [verb, pattern, handler] of ROUTES) {{
    const want = pattern.split('/');
    if (verb !== method || want.length !== parts.length) continue;
    if (want.every((w{T("string")}, i{T("number")}) => w === parts[i] || w === '<id>')) {{
      return {{ handler, args: want.map((w{T("string")}, i{T("number")}) => (w === '<id>' ? Number(parts[i]) : null)).filter((a{T("any")}) => a !== null) }};
    }}
  }}
  return null;
}}

export function dispatch(method{T("string")}, path{T("string")}, request{T("Record<string, any>")} = {{}}) {{
  const found = match(method, path);
  if (!found) return [404, {{ error: 'NotFound', message: `no route for ${{method}} ${{path}}` }}];
  return found.handler(request, ...found.args);
}}
'''
        main = f'''// Start the service: load settings, log them, and serve requests.
import {{ createServer }} from 'node:http';
import {{ describe, loadSettings }} from './config{x}';
import {{ dispatch }} from './router{x}';

const settings = loadSettings(process.env.APP_SETTINGS, process.env);
for (const line of describe(settings)) console.log(line);

createServer((req, res) => {{
  let body = '';
  req.on('data', chunk => (body += chunk));
  req.on('end', () => {{
    const [path, query = ''] = (req.url || '/').split('?');
    const [status, payload] = dispatch(req.method || 'GET', path, {{ query, body: body ? JSON.parse(body) : {{}} }});
    res.writeHead(status, {{ 'Content-Type': 'application/json' }});
    res.end(payload == null ? '' : JSON.stringify(payload));
  }});
}}).listen(Number(process.env.PORT || 8000));
'''
        test = f'''// Routing tests.
import {{ test }} from 'node:test';
import assert from 'node:assert/strict';
import {{ ROUTES, dispatch }} from '../src/router{x}';

test('every route has a handler', () => {{
  assert.ok(ROUTES.every(r => typeof r[2] === 'function'));
}});

test('unknown route is 404', () => {{
  assert.equal(dispatch('GET', '/nope')[0], 404);
}});
'''
        return {f"src/router{x}": router, f"src/main{x}": main, f"test/router.test{x}": test}

    # Input: name (str)
    # Output: dict[str, str]
    # Processing: Manifest, Dockerfile, CI workflow and compose file.
    # Changed by: Claude Code
    # Date: 2026-12-21
    def configs(self, name: str) -> dict[str, str]:
        x = self.ext
        manifest = {"name": name, "version": "0.1.0", "private": True, "type": "module",
                    "scripts": {"start": f"node src/main{x}", "test": "node --test"},
                    "engines": {"node": ">=22.18"}}
        if self.ts:
            manifest["devDependencies"] = {"typescript": "^5.6.0", "@types/node": "^22.0.0"}
        files = {
            "package.json": json.dumps(manifest, indent=2) + "\n",
            "Dockerfile": f'''FROM node:22-alpine
WORKDIR /app
COPY package*.json ./
RUN npm ci --omit=dev || npm install --omit=dev
COPY src ./src
EXPOSE 8000
CMD ["node", "src/main{x}"]
''',
            ".github/workflows/ci.yml": '''name: Node.js CI
on:
  push:
    branches: [ "main" ]
  pull_request:
    branches: [ "main" ]
jobs:
  build:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        node-version: [22.x, 24.x]
    steps:
    - uses: actions/checkout@v4
    - name: Use Node.js ${{ matrix.node-version }}
      uses: actions/setup-node@v4
      with:
        node-version: ${{ matrix.node-version }}
        cache: 'npm'
    - run: npm ci
    - run: npm run build --if-present
    - run: npm test
''',
            "docker-compose.yml": f'''services:
  db:
    image: postgres:16
    restart: always
    environment:
      POSTGRES_USER: app
      POSTGRES_PASSWORD: change-me
      POSTGRES_DB: {name.replace("-", "_")}
    volumes:
      - db-data:/var/lib/postgresql/data
  adminer:
    image: adminer
    restart: always
    ports:
      - "8080:8080"
  backend:
    build: .
    depends_on:
      - db
    environment:
      APP__DATABASE__URL: postgresql://app:change-me@db/{name.replace("-", "_")}
    ports:
      - "8000:8000"
volumes:
  db-data:
''',
        }
        if self.ts:
            files["tsconfig.json"] = json.dumps({"compilerOptions": {
                "target": "ES2022", "module": "NodeNext", "moduleResolution": "NodeNext", "strict": False,
                "allowImportingTsExtensions": True, "noEmit": True, "skipLibCheck": True}, "include": ["src", "test"]},
                indent=2) + "\n"
        return files


# ---------------------------------------------------------------- generate


# Input: language (str), size (str), seed (int), out (Path), domains (list[str] | None), profile (str)
# Output: Project
# Processing: Write one project to disk and return its manifest in build order.
# Changed by: Claude
# Date: 2026-12-21
def generate(language: str, size: str, seed: int, out: Path, domains: list[str] | None = None,
             profile: str = "default") -> Project:
    if language not in LANGUAGES or size not in SIZES or profile not in PROFILES:
        raise ValueError(f"language must be one of {LANGUAGES}, size one of {tuple(SIZES)}, profile one of {PROFILES}")
    rng = random.Random(f"{language}:{size}:{seed}")
    n_domains, per_domain = SIZES[size]
    chosen = domains or rng.sample(sorted(DOMAINS), n_domains)
    picked = {d: sorted(rng.sample(sorted(DOMAINS[d]), per_domain), key=list(DOMAINS[d]).index) for d in chosen}
    name = f"{'-'.join(chosen)}-{size}-{language[:2]}{seed}" + ("-real" if profile == "realistic" else "")
    if profile == "realistic":
        return _generate_realistic(language, size, seed, out, picked, name)
    pkg = "app"
    writer = PythonWriter(pkg) if language == "python" else ScriptWriter(language)
    root = out / name
    files: dict[str, str] = {}
    specs: list[FileSpec] = []

    entity_files: dict[tuple[str, str], dict[str, str]] = {}
    needed: list[str] = list(SHARED_HELPERS)
    for domain, ents in picked.items():
        for e in ents:
            made = writer.entity(e, DOMAINS[domain][e], domain)
            uses = json.loads(made.pop("__uses__"))
            entity_files[(domain, e)] = made
            for key in uses["model"] + uses["service"]:
                if key not in needed:
                    needed.append(key)
            made["__uses__"] = uses  # type: ignore[assignment]

    # 1. Config files first (a real project starts there), then helpers, then the shared layer.
    for path, text in writer.configs(name).items():
        files[path] = text
        specs.append(FileSpec(path, "config"))
    helper_paths = {}
    for key in needed:
        path = writer.helper_path(key)
        files[path] = writer.helper(key)
        helper_paths[key] = path
        specs.append(FileSpec(path, "helper", helper=key))
    shared = writer.shared()
    for path, text in shared.items():
        files[path] = text
        if text.strip() and not path.endswith("__init__.py"):
            used = [helper_paths[k] for k in SHARED_HELPERS if BY_KEY[k].py_name in text or BY_KEY[k].js_name in text]
            specs.append(FileSpec(path, "shared", deps=used))
        elif text.strip():
            specs.append(FileSpec(path, "shared"))
    errors = next(p for p in shared if "errors" in p)
    db = next(p for p in shared if p.split("/")[-1].startswith("db"))
    pagination = next(p for p in shared if "pagination" in p)
    serialize = next(p for p in shared if "serialize" in p)

    # 2. Each entity: model, repository, service, routes, tests, each built on what came before it.
    for (domain, e), made in entity_files.items():
        uses = made.pop("__uses__")  # type: ignore[arg-type]
        paths = list(made)
        model, repo, service, routes, test = paths
        for path, text in made.items():
            files[path] = text
        specs.append(FileSpec(model, "model", deps=[errors] + [helper_paths[k] for k in uses["model"]],
                              entity=e, domain=domain))
        specs.append(FileSpec(repo, "repository", deps=[db, model], detail_deps=[model], entity=e, domain=domain))
        specs.append(FileSpec(service, "service", deps=[errors, pagination, model, repo] +
                              [helper_paths[k] for k in uses["service"]], detail_deps=[model], entity=e, domain=domain))
        specs.append(FileSpec(routes, "routes", deps=[errors, pagination, serialize, model, service],
                              entity=e, domain=domain))
        specs.append(FileSpec(test, "test", deps=[service, model], detail_deps=[model], entity=e, domain=domain))

    # 3. Wiring: package markers, router, entry point and the router test.
    wiring = writer.wiring(picked)
    route_files = [s.path for s in specs if s.role == "routes"]
    for path, text in wiring.items():
        files[path] = text
        if not text.strip() or path.endswith("__init__.py"):
            continue
        role = "router" if "router" in path and "test" not in path else ("test" if "test" in path else "entry")
        deps = route_files if role == "router" else [next(p for p in wiring if "router" in p and "test" not in p)]
        if role == "entry":
            deps += [next(p for p in shared if "config" in p)]
        specs.append(FileSpec(path, role, deps=deps))

    for path, text in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    project = Project(name=name, language=language, size=size, root=str(root), files=specs,
                      entities=[f"{d}.{e}" for d, es in picked.items() for e in es], helpers=needed)
    (root / "plovane-bench.json").write_text(json.dumps(project.manifest(), indent=2))
    return project


# Input: language (str), size (str), seed (int), out (Path), picked (dict[str, list[str]]), name (str)
# Output: Project
# Processing: The realistic profile: grown entities, helpers grouped in utility modules, a router that checks ids.
# Changed by: Claude
# Date: 2026-12-21
def _generate_realistic(language: str, size: str, seed: int, out: Path, picked: dict[str, list[str]],
                        name: str) -> Project:
    from ml.evaluation.project_bench import realistic

    writer = PythonWriter("app") if language == "python" else ScriptWriter(language)
    root = out / name
    files: dict[str, str] = {}
    specs: list[FileSpec] = []
    entity_files: dict[tuple[str, str], dict] = {}
    needed: list[str] = list(SHARED_HELPERS)
    for domain, ents in picked.items():
        for e in ents:
            grow = random.Random(f"{language}:{size}:{seed}:{domain}:{e}")
            level = realistic.maturity(grow)
            fields = realistic.with_extra_fields(DOMAINS[domain][e], level, grow)
            made = writer.entity(e, fields, domain)
            uses = json.loads(made.pop("__uses__"))
            search_field = next((f for f, k in fields if k in ("title", "name")), fields[0][0])
            if language == "python":
                made = realistic.grow_python(e, plural(e), fields, search_field, level, made, writer.pkg)
            else:
                made = realistic.grow_script(e, plural(e), fields, search_field, level, made, writer.ts, writer.ext)
            entity_files[(domain, e)] = {"files": made, "uses": uses}
            for key in uses["model"] + uses["service"]:
                if key not in needed:
                    needed.append(key)
    if "parse_query" not in needed:
        needed.append("parse_query")

    ext = ".py" if language == "python" else writer.ext
    base = "app/utils" if language == "python" else "src/utils"
    module_path = {key: f"{base}/{realistic.helper_module(key)}{ext}" for key in needed}
    regroup = lambda text: realistic.regroup_imports(text, language)  # noqa: E731

    for path, text in writer.configs(name).items():
        files[path] = text
        specs.append(FileSpec(path, "config"))
    for module in dict.fromkeys(realistic.helper_module(k) for k in needed):
        keys = [k for k in needed if realistic.helper_module(k) == module]
        text, ranges = realistic.helper_module_text(module, keys, language)
        path = f"{base}/{module}{ext}"
        files[path] = text
        for key in keys:
            specs.append(FileSpec(path, "helper", helper=key, lines=ranges[key]))
    shared = {path: regroup(text) for path, text in writer.shared().items()}
    for path, text in shared.items():
        files[path] = text
        if text.strip() and not path.endswith("__init__.py"):
            used = list(dict.fromkeys(module_path[k] for k in SHARED_HELPERS
                                      if BY_KEY[k].py_name in text or BY_KEY[k].js_name in text))
            specs.append(FileSpec(path, "shared", deps=used))
        elif text.strip():
            specs.append(FileSpec(path, "shared"))
    errors = next(p for p in shared if "errors" in p)
    db = next(p for p in shared if p.split("/")[-1].startswith("db"))
    pagination = next(p for p in shared if "pagination" in p)
    serialize = next(p for p in shared if "serialize" in p)
    web = module_path["parse_query"]

    for (domain, e), entry in entity_files.items():
        made, uses = entry["files"], entry["uses"]
        model, repo, service, routes, test = list(made)
        for path, text in made.items():
            files[path] = regroup(text)
        helpers = lambda keys: list(dict.fromkeys(module_path[k] for k in keys))  # noqa: E731
        specs.append(FileSpec(model, "model", deps=[errors] + helpers(uses["model"]), entity=e, domain=domain))
        specs.append(FileSpec(repo, "repository", deps=[db, model], detail_deps=[model], entity=e, domain=domain))
        specs.append(FileSpec(service, "service", deps=[errors, pagination, model, repo] + helpers(uses["service"]),
                              detail_deps=[model], entity=e, domain=domain))
        route_deps = [errors, pagination, serialize, model, service] + ([web] if "parse_query" in files[routes]
                                                                       or "parseQuery" in files[routes] else [])
        specs.append(FileSpec(routes, "routes", deps=route_deps, entity=e, domain=domain))
        specs.append(FileSpec(test, "test", deps=[service, model], detail_deps=[model], entity=e, domain=domain))

    wiring = writer.wiring(picked)
    for path, text in wiring.items():
        wiring[path] = _check_ids(text)
    route_files = [s.path for s in specs if s.role == "routes"]
    for path, text in wiring.items():
        files[path] = text
        if not text.strip() or path.endswith("__init__.py"):
            continue
        role = "router" if "router" in path and "test" not in path else ("test" if "test" in path else "entry")
        deps = route_files if role == "router" else [next(p for p in wiring if "router" in p and "test" not in p)]
        if role == "entry":
            deps += [next(p for p in shared if "config" in p)]
        specs.append(FileSpec(path, role, deps=deps))

    for path, text in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    project = Project(name=name, language=language, size=size, root=str(root), files=specs,
                      entities=[f"{d}.{e}" for d, es in picked.items() for e in es], helpers=needed,
                      profile="realistic")
    (root / "plovane-bench.json").write_text(json.dumps(project.manifest(), indent=2))
    return project


# Input: text (str)
# Output: str
# Processing: A router that matches <id> only to digits (grown services have literal routes beside <id> routes).
# Changed by: Claude
# Date: 2026-12-21
def _check_ids(text: str) -> str:
    text = text.replace(
        """        args = [int(p) for w, p in zip(want, parts) if w == "<id>"]
        if all(w == p or w == "<id>" for w, p in zip(want, parts)):
            return handler, args""",
        """        if all(w == p or (w == "<id>" and p.isdigit()) for w, p in zip(want, parts)):
            return handler, [int(p) for w, p in zip(want, parts) if w == "<id>"]""")
    return text.replace("w === parts[i] || w === '<id>'", "w === parts[i] || (w === '<id>' && /^\\d+$/.test(parts[i]))")


# Input: argv (list[str] | None)
# Output: None
# Processing: CLI: generate one project and print where it went.
# Changed by: Claude
# Date: 2026-12-21
def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Generate a realistic test project.")
    parser.add_argument("--language", choices=LANGUAGES, default="python")
    parser.add_argument("--size", choices=tuple(SIZES), default="medium")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", default="generated_projects")
    parser.add_argument("--profile", choices=PROFILES, default="default",
                        help="default: short files (results v1-v3); realistic: file lengths as in real projects")
    args = parser.parse_args(argv)
    project = generate(args.language, args.size, args.seed, Path(args.out), profile=args.profile)
    lines = sum(len((Path(project.root) / f.path).read_text().splitlines()) for f in project.files)
    print(json.dumps({"root": project.root, "files": len(project.files), "lines": lines,
                      "entities": len(project.entities), "helpers": len(project.helpers)}))


if __name__ == "__main__":
    main()
