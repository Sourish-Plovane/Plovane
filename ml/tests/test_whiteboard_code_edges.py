"""Tests for ml.whiteboard_data.code_edges: folder-level import links and outside services read from code."""

from __future__ import annotations

import json
from pathlib import Path

from ml.whiteboard_data import code_edges


# Input: root (Path), files (dict[str, str])
# Output: Path
# Processing: Write a small project (path -> text) under root and return root.
# Changed by: Claude Code
# Date: 2026-12-25
def make(root: Path, files: dict[str, str]) -> Path:
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text, encoding="utf-8")
    return root


# Input: tmp_path (Path)
# Output: none
# Processing: Python absolute and relative imports become folder links; redis and openai imports become services of the folders using them; tests are ignored.
# Changed by: Claude Code
# Date: 2026-12-25
def test_python_links_and_services(tmp_path) -> None:
    root = make(tmp_path, {
        "app/api/__init__.py": "", "app/api/routes.py": "from app.core import engine\nfrom ..db.models import User\nimport redis\n",
        "app/core/__init__.py": "", "app/core/engine.py": "from openai import OpenAI\nfrom . import helpers\n",
        "app/core/helpers.py": "", "app/db/__init__.py": "", "app/db/models.py": "import sqlalchemy\n",
        "app/worker/jobs.py": "from app.db import models\nfrom app.core.engine import run\n",
        "tests/test_api.py": "from app.api import routes\n", "requirements.txt": "stripe>=5\nfastapi\n"})
    graph = code_edges.analyse(root)
    assert graph["edges"][("api", "core")] == 1 and graph["edges"][("api", "db")] == 1
    assert graph["edges"][("worker", "db")] == 1 and graph["edges"][("worker", "core")] == 1
    assert set(graph["uses"]) == {"redis", "openai"} and graph["uses"]["redis"] == {"api": 1}
    assert graph["config_only"] == ["stripe"]
    text = code_edges.render(graph)
    assert "api -> core 1, db 1" in text and "redis <- api" in text and "named in config: stripe" in text


# Input: tmp_path (Path)
# Output: none
# Processing: JS/TS relative paths, the @/ alias, index files and workspace packages resolve; bare npm packages map to services.
# Changed by: Claude Code
# Date: 2026-12-25
def test_javascript_links(tmp_path) -> None:
    root = make(tmp_path, {
        "web/package.json": json.dumps({"name": "web", "dependencies": {"@supabase/supabase-js": "1"}}),
        "web/src/pages/home.tsx": "import { Card } from '@/components/card'\nimport api from '../lib/api'\nimport x from 'shared'\n",
        "web/src/components/card/index.tsx": "export const Card = 1\n",
        "web/src/lib/api.ts": "import Stripe from 'stripe'\nconst s = require('./util')\n", "web/src/lib/util.js": "",
        "shared/package.json": json.dumps({"name": "shared"}), "shared/src/index.ts": "import pg from 'pg'\n",
        "server/index.js": "const r = require('ioredis'); fetch('https://api.openai.com/v1')\n"})
    graph = code_edges.analyse(root)
    edges = graph["edges"]
    assert edges[("web/pages", "web/components")] == 1 and edges[("web/pages", "web/lib")] == 1
    assert ("web/pages", "shared") in edges
    assert graph["uses"]["stripe"] == {"web/lib": 1} and graph["uses"]["postgres"] == {"shared": 1}
    assert set(graph["uses"]) >= {"redis", "openai"} and "supabase" in graph["config_only"]


# Input: tmp_path (Path)
# Output: none
# Processing: Go imports resolve through go.mod, Java/Kotlin through package declarations, Rust through crate:: paths, C# through namespaces.
# Changed by: Claude Code
# Date: 2026-12-25
def test_go_java_rust_csharp(tmp_path) -> None:
    root = make(tmp_path, {
        "go.mod": "module github.com/acme/shop\n\ngo 1.22\n",
        "cmd/server/main.go": 'package main\n\nimport (\n\t"fmt"\n\t"github.com/acme/shop/internal/store"\n\t"github.com/redis/go-redis/v9"\n)\n',
        "internal/store/store.go": 'package store\n\nimport "github.com/jackc/pgx/v5"\n',
        "svc/src/main/java/com/acme/svc/api/Controller.java": "package com.acme.svc.api;\nimport com.acme.svc.repo.UserRepo;\nimport org.apache.kafka.clients.producer.KafkaProducer;\n",
        "svc/src/main/java/com/acme/svc/repo/UserRepo.java": "package com.acme.svc.repo;\n",
        "svc/src/main/kotlin/com/acme/svc/jobs/Sync.kt": "package com.acme.svc.jobs\nimport com.acme.svc.repo.*\n",
    })
    graph = code_edges.analyse(root)
    assert graph["edges"][("cmd/server", "internal/store")] == 1
    assert graph["uses"]["redis"] == {"cmd/server": 1} and graph["uses"]["postgres"] == {"internal/store": 1}
    assert graph["edges"][("svc/api", "svc/repo")] == 1 and graph["edges"][("svc/jobs", "svc/repo")] == 1
    rust = make(tmp_path / "rs", {
        "Cargo.toml": '[package]\nname = "engine"\n', "src/main.rs": "use crate::net::client;\nuse sqlx::PgPool;\n",
        "src/net/mod.rs": "", "src/net/client.rs": "use crate::store::Db;\n", "src/store.rs": "use redis::Client;\n"})
    graph = code_edges.analyse(rust)
    assert ("net/client", "store") in graph["edges"] and ("main", "net/client") in graph["edges"]
    assert graph["uses"]["redis"] == {"store": 1}
    cs = make(tmp_path / "cs", {
        "Api/Controllers/Orders.cs": "using Shop.Data;\nusing StackExchange.Redis;\nnamespace Shop.Api;\n",
        "Data/Db.cs": "namespace Shop.Data\n{\n}\n", "Api/Program.cs": "namespace Shop.Api;\n"})
    graph = code_edges.analyse(cs)
    assert any(dst.startswith("Data") for (_, dst) in graph["edges"]) and "redis" in graph["uses"]


# Input: tmp_path (Path)
# Output: none
# Processing: Ruby require_relative, PHP use statements and docker-compose images and env URLs are read.
# Changed by: Claude Code
# Date: 2026-12-25
def test_ruby_php_and_config(tmp_path) -> None:
    root = make(tmp_path, {
        "lib/bot/runner.rb": "require_relative '../store/db'\nrequire 'sidekiq'\n", "lib/store/db.rb": "require 'pg'\n",
        "web/Http/Controller.php": "<?php\nnamespace App\\Http;\nuse App\\Models\\User;\n",
        "web/Models/User.php": "<?php\nnamespace App\\Models;\n",
        "docker-compose.yml": "services:\n  db:\n    image: postgres:16\n  cache:\n    image: redis:7\n  mq:\n    image: rabbitmq:3\n",
        ".env.example": "MONGO_URL=mongodb://localhost/x\n"})
    graph = code_edges.analyse(root)
    assert ("bot/runner", "store/db") in graph["edges"]  # few folders: one level deeper, down to files
    assert any("Http" in src and "Models" in dst for (src, dst) in graph["edges"])
    assert {"rabbitmq", "mongodb"} <= set(graph["config_only"]) and "postgres" in graph["uses"]


# Input: tmp_path (Path)
# Output: none
# Processing: The summary stays within its line budget on a project with many folders, strongest links first.
# Changed by: Claude Code
# Date: 2026-12-25
def test_summary_is_short_and_sorted(tmp_path) -> None:
    files = {f"pkg{i}/mod.py": "\n".join(f"from pkg{j} import mod" for j in range(60) if j != i) for i in range(60)}
    files["pkg0/extra.py"] = "from pkg1 import mod\n"
    text = code_edges.summary(make(tmp_path, files), max_lines=40)
    lines = text.splitlines()
    assert len(lines) <= 40 and lines[1].startswith("pkg0 -> pkg1 2")
    assert all(line.count(",") < code_edges.MAX_TARGETS for line in lines)


# Input: none
# Output: none
# Processing: Service names come from packages, scoped npm names and Go module paths, but not from unrelated names.
# Changed by: Claude Code
# Date: 2026-12-25
def test_service_for() -> None:
    assert code_edges.service_for("psycopg2-binary") == "postgres"
    assert code_edges.service_for("@aws-sdk/client-s3") == "s3"
    assert code_edges.service_for("github.com/redis/go-redis/v9") == "redis"
    assert code_edges.service_for("google.generativeai") == "gemini"
    assert code_edges.service_for("numpy") is None and code_edges.service_for("github.com/spf13/cobra") is None


# Input: none
# Output: none
# Processing: The measure counts a diagram arrow as supported only when both ends name linked units (directly or through a file or folder name).
# Changed by: Claude Code
# Date: 2026-12-25
def test_support_measure() -> None:
    chart = {"nodes": {"a": {"label": "API server"}, "b": {"label": "Database"}, "c": {"label": "Billing"}},
             "edges": [{"from": "a", "to": "b"}, {"from": "a", "to": "c"}, {"from": "a", "to": "a"}]}
    names = {"api": {"api"}, "database": {"db"}, "billing": {"billing"}}
    got = code_edges.support(chart, names, {frozenset(("api", "db"))})
    assert got == {"arrows": 2, "both_ends_named": 2, "supported": 1}


# Input: tmp_path (Path), monkeypatch (Any)
# Output: none
# Processing: prepare leaves prompts unchanged by default and, with --code-edges, puts the code links before the request in train and eval prompts alike.
# Changed by: Claude Code
# Date: 2026-12-25
def test_prepare_code_edges_option(tmp_path, monkeypatch) -> None:
    from ml.whiteboard_data import prepare

    project = make(tmp_path / "proj", {"api/routes.py": "from core import engine\nimport redis\n", "core/engine.py": ""})
    rows = [{"repo": "o/r", "commit": "c1", "diagram": 1, "split": split, "tree": ["api/routes.py"], "readme": "Hi",
             "target": 'service "API"\n"API" -> "Core"', "chart": {"nodes": {}, "edges": []}} for split in ("train", "eval")]
    examples = tmp_path / "examples.jsonl"
    examples.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    monkeypatch.setattr(prepare, "EXAMPLES", examples)
    monkeypatch.setattr(prepare.code_edges if hasattr(prepare, "code_edges") else code_edges, "checkout",
                        lambda repo, commit, folder, caches=None: project)
    plain = prepare.prompt_for(rows[0])
    assert prepare.LINKS_HEADER not in plain and plain.endswith("Draw the architecture.")
    out = tmp_path / "out"
    counts = prepare.main(["--code-edges", "--clones", str(tmp_path / "clones"), "--out", str(out)])
    assert counts["train"] == 1 and counts["eval"] == 1 and counts["with_links"] == 1
    for name in ("whiteboard_sft_train.jsonl", "whiteboard_sft_eval.jsonl"):
        user = json.loads((out / name).read_text(encoding="utf-8"))["messages"][1]["content"]
        assert "api/routes -> core/engine 1" in user and "redis <- api/routes" in user
        assert user.endswith("Draw the architecture.")
        assert user.index(prepare.LINKS_HEADER) > user.index("README:")
