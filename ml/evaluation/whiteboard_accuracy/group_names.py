"""Are the whiteboard's group names any good?

A crowded whiteboard level (more than 12 files and folders) is gathered into
named groups by frontend/whiteboard/grouping.js, which names most of them with
naming.js. This runs grouping.js in node on every crowded folder level of a few
real projects (this repository's backend, frontend and ml folders, installed
Python packages and npm packages) and scores each group's name:

1. acceptable: it passes the rules below and holds one of the hand-written
   acceptable names (its words, in any order, with extra words allowed while
   one stray word allowed: "Theme & spinner" passes for "theme");
2. rules: it names what the files are about in 1-3 words, is no file-name
   fragment (no underscore, dot, extension or "…" range), does not end in
   "& more", and differs from its sibling groups' names.

Projects are split into a dev set and a held-out set up front (before any
change to naming.js is tuned on them). Labels were written on 2026-12-21 by
reading each group's files, keyed by the level and the group's grouping key
(role:tests, near:<file>, range:<first file>, ...) and by the files the group
held, so a renamed or regrouped group keeps its label while it holds most of
the same files (Jaccard >= 0.6); any other group shows up as unlabelled and is
only checked against the rules.

Free and offline: node runs grouping.js; summaries come from readable.free_summary.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
SITE = Path("/opt/miniconda3/lib/python3.11/site-packages")
NPM = ROOT / "frontend/desktop/node_modules"
MAX_CARDS = 12
SKIP = {"__pycache__", "node_modules", ".git", ".venv", "venv", "dist", "build", ".pytest_cache"}

# (name, base folder paths are relative to, project folder under base, set)
PROJECTS: list[tuple[str, Path, str, str]] = [
    ("backend", ROOT, "backend", "dev"),
    ("frontend", ROOT, "frontend", "dev"),
    ("rich", SITE, "rich", "dev"),
    ("flask", SITE, "flask", "dev"),
    ("jinja2", SITE, "jinja2", "dev"),
    ("types-node", NPM, "@types/node", "dev"),
    ("ml", ROOT, "ml", "heldout"),
    ("click", SITE, "click", "heldout"),
    ("requests", SITE, "requests", "heldout"),
    ("werkzeug", SITE, "werkzeug", "heldout"),
    ("urllib3", SITE, "urllib3", "heldout"),
    ("undici-types", NPM, "undici-types", "heldout"),
    ("type-fest", NPM, "type-fest", "heldout"),
]

# Runs grouping.js (with naming.js) on each level read from stdin and prints every group, nested ones too.
NODE = r"""
const dir = process.argv[1];
globalThis.PlovaneNaming = require(dir + '/naming.js');
const { group } = require(dir + '/grouping.js');
const levels = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const leaves = g => g.members.flatMap(m => m.isGroup ? leaves(m) : [m.path]);
const out = [];
for (const level of levels) {
  const units = group(level.blocks, level.edges) || [];
  const walk = (list, chain) => {
    const gs = list.filter(u => u.isGroup);
    for (const g of gs) {
      out.push({ level: level.id, key: [...chain, g.key].join(' > '), name: g.name, members: leaves(g),
                 siblings: gs.filter(s => s !== g).map(s => s.name) });
      walk(g.members, [...chain, g.key]);
    }
  };
  walk(units, []);
}
process.stdout.write(JSON.stringify(out));
"""

# Acceptable names per group: "project:level" -> {grouping key: [acceptable names]}. Written by reading the files.
LABELS: dict[str, dict[str, list[str]]] = {
    # ---- dev ----
    "backend:whiteboard": {
        "near:backend/whiteboard/engine.py": ["engine", "agent", "board engine"],
        "near:backend/whiteboard/board_ai.py": ["AI", "board AI", "commands", "code generation"],
        "near:backend/whiteboard/overlays.py": ["overlays", "model", "diagram model", "plo", "mermaid"],
        "near:backend/whiteboard/server.py": ["server", "live", "events", "presence", "realtime"],
        "word:overlay": ["overlay"],
    },
    "backend:whiteboard/ops": {
        "lang:Python modules": ["ops", "operations", "history", "logs"],
        "near:backend/whiteboard/ops/placement.py": ["placement", "templates"],
        "near:backend/whiteboard/ops/project.py": ["project", "blocks", "outline", "project outline"],
        "near:backend/whiteboard/ops/boardfile.py": ["views", "view", "board file", "board views"],
        "near:backend/whiteboard/ops/diagram.py": ["diagram", "routes", "outside APIs"],
        "word:nested": ["nested"],
    },
    "backend:whiteboard/tests": {
        "word:agent": ["agent"],
        "lang:Python modules": ["other tests", "more tests", "misc tests"],
        "lang:Python modules > range:test_ai_queue.py": ["AI", "autopilot", "diagram", "arrows", "bases", "queue"],
        "lang:Python modules > range:test_draw_prompt.py": ["explorer", "grouping", "legibility", "draw", "prompt",
                                                            "readable", "views"],
        "lang:Python modules > range:test_lod_js.py": ["lod", "logs", "mermaid", "multi agent", "outside APIs"],
        "lang:Python modules > range:test_overlays.py": ["overlays", "model", "plc", "plo language", "presence"],
        "lang:Python modules > range:test_project_shapes.py": ["project", "shapes", "rules", "reuse", "routes",
                                                               "tasks", "readable"],
        "lang:Python modules > range:test_trace.py": ["trace", "zoom"],
        "word:board": ["board"], "word:code": ["code"], "word:nested": ["nested"], "word:overlay": ["overlay"],
        "word:sketch": ["sketch"], "word:whiteboard": ["whiteboard"],
    },
    "frontend:landing": {
        "role:assets": ["images", "assets", "media"],
        "word:beta": ["beta", "beta access"],
        "lang:Pages": ["pages", "legal pages", "site pages", "policies"],
        "word:landing": ["landing"], "word:unsubscribe": ["unsubscribe"],
    },
    "frontend:landing/img": {
        "range:agents.jpg": ["images", "agents", "board", "dark", "desk", "laptop"],
        "range:layers.jpg": ["images", "layers", "logo", "opener", "end", "product", "room"],
        "range:security.jpg": ["images", "security", "steps", "tokens", "tree", "world"],
    },
    "frontend:landing-film/img": {
        "range:agents.jpg": ["images", "agents", "board", "dark", "desk", "laptop"],
        "range:layers.jpg": ["images", "layers", "logo", "opener", "end", "product", "room"],
        "range:security.jpg": ["images", "security", "steps", "tokens", "tree", "world"],
    },
    "frontend:whiteboard": {
        "range:Agent": ["panels", "agent", "code", "explorer", "grouping"],
        "range:Agent > word:agent": ["agent"], "range:Agent > word:code": ["code"],
        "range:Agent > word:explorer": ["explorer"],
        "range:Agent > near:frontend/whiteboard/grouping.js": ["grouping", "naming"],
        "range:JavaScript": ["library", "live", "lod", "memory", "arrows", "layout", "views"],
        "range:JavaScript > lang:JavaScript": ["arrows", "layout", "markdown", "nested"],
        "range:JavaScript > word:library": ["library"], "range:JavaScript > word:live": ["live", "live view"],
        "range:JavaScript > word:lod": ["lod", "level of detail"], "range:JavaScript > word:memory": ["memory"],
        "role:assets": ["images", "fonts", "assets"],
        "range:next": ["open", "overlays", "readable", "theme", "views"],
        "range:next > word:open": ["open", "open view"], "range:next > word:overlays": ["overlays"],
        "range:next > word:readable": ["readable"],
        "range:Sections": ["sections", "tasks", "setup", "view setup"],
        "range:Sections > word:sections": ["sections"], "range:Sections > word:tasks": ["tasks"],
        "range:Sections > word:view": ["view setup", "setup"],
        "range:Whiteboard": ["whiteboard", "widgets", "workbench"],
        "range:Whiteboard > word:whiteboard": ["whiteboard"], "range:Whiteboard > word:widgets": ["widgets"],
        "range:Whiteboard > word:workbench": ["workbench"],
    },
    "rich:.": {
        "role:package": ["package files", "package", "entry"],
        "near:rich/text.py": ["text", "markup", "text & cells"],
        "word:emoji": ["emoji"],
        "near:rich/console.py": ["console", "rendering", "output"],
        "near:rich/console.py > near:rich/console.py": ["console", "screen"],
        "near:rich/console.py > near:rich/pretty.py": ["pretty", "repr", "pretty printing", "traceback", "debug"],
        "near:rich/console.py > near:rich/highlighter.py": ["highlighter", "highlighting", "inspect", "JSON"],
        "near:rich/console.py > near:rich/logging.py": ["logging"],
        "near:rich/table.py": ["layout", "table", "renderables", "containers"],
        "near:rich/table.py > near:rich/tree.py": ["tree", "markdown"],
        "near:rich/table.py > near:rich/table.py": ["table", "layout"],
        "near:rich/table.py > near:rich/panel.py": ["panel", "box", "layout", "align", "columns"],
        "near:rich/table.py > near:rich/segment.py": ["segment", "syntax", "padding", "bar", "jupyter"],
        "near:rich/style.py": ["style", "theme", "color", "palette"],
        "word:windows": ["windows"], "word:color": ["color"], "word:live": ["live"], "word:progress": ["progress"],
    },
    "flask:.": {
        "role:package": ["package files", "package"],
        "near:flask/app.py": ["app", "application", "flask app"],
        "near:flask/wrappers.py": ["blueprints", "helpers", "wrappers", "request wrappers", "templating", "signals"],
        "near:flask/globals.py": ["context", "globals", "config", "app context"],
    },
    "jinja2:.": {
        "near:jinja2/environment.py": ["environment", "loaders", "template loading"],
        "near:jinja2/utils.py": ["lexer", "parser", "parsing"],
        "near:jinja2/runtime.py": ["runtime", "filters", "sandbox"],
        "near:jinja2/nodes.py": ["compiler", "nodes", "AST", "compilation"],
    },
    "types-node:.": {
        "role:docs": ["docs", "license", "readme"],
        "range:Around worker_threads": ["streams", "buffer", "stream"],
        "range:Around worker_threads > word:buffer": ["buffer"],
        "range:Around worker_threads > near:@types/node/worker_threads.d.ts": ["streams", "workers", "zlib"],
        "range:stream": ["TypeScript versions", "web globals", "misc"],
        "range:stream > lang:TypeScript": ["assert", "dns", "index"],
        "range:Around events": ["core modules", "node APIs"],
        "range:Around events > near:@types/node/process.d.ts": ["process", "hooks", "diagnostics", "runtime"],
        "range:Around events > near:@types/node/events.d.ts": ["events", "processes", "networking", "net",
                                                               "child process"],
        "range:Around events > near:@types/node/util.d.ts": ["util", "repl", "vm", "console"],
        "range:Around events > near:@types/node/fs.d.ts": ["fs", "file system", "os"],
        "range:Around events > near:@types/node/http.d.ts": ["HTTP", "networking", "web", "crypto"],
        "range:fs": ["globals", "inspector", "fs"],
        "range:fs > word:globals": ["globals"], "range:fs > word:inspector": ["inspector"],
    },
    # ---- heldout ----
    "ml:.": {
        "range:ranking": ["ranking", "retrieval", "reuse", "schemas", "search"],
        "range:ranking > word:schemas": ["schemas"],
        "range:Around __init__": ["data", "artifacts", "config", "ingest", "evaluation"],
        "range:Around __init__ > near:ml/__init__.py": ["config", "package", "setup"],
        "range:serving": ["serving", "training", "templates", "weights", "tests"],
    },
    "ml:evaluation/study_2026_12": {
        "role:assets": ["papers", "PDFs", "documents", "reports"],
        "role:docs": ["docs", "readme", "notes"],
        "word:analyze": ["analyze", "analysis"], "word:run": ["run", "runs", "runners"],
    },
    "ml:evaluation/study_2026_12/data": {
        "word:gold": ["gold", "gold labels"], "word:fresh": ["fresh", "fresh helpers"],
        "word:held": ["held-out", "heldout"], "word:live": ["live", "live helpers"],
        "word:nav": ["nav", "navigation"],
    },
    "ml:ingest": {
        "role:package": ["package files", "package"],
        "near:ml/ingest/local_source.py": ["local", "local source", "categorize", "description", "metrics"],
        "near:ml/ingest/connectors.py": ["connectors", "search", "code search", "extract", "find helpers"],
        "near:ml/ingest/library.py": ["dataset", "library"],
        "near:ml/ingest/harvest.py": ["harvest", "github", "licensing", "provenance"],
    },
    "ml:serving": {
        "role:docs": ["docs", "readme", "API docs"],
        "near:ml/serving/adoption.py": ["adoption", "sources", "federated"],
        "near:ml/serving/decision.py": ["decision", "fallback", "github fallback"],
        "near:ml/serving/engine.py": ["engine", "reuse"],
        "near:ml/serving/personal.py": ["personal", "outline"],
    },
    "ml:tests": {
        "near:ml/tests/check_comments.py": ["comments", "comment standard"],
        "lang:Python modules": ["other tests", "more tests", "misc tests"],
        "lang:Python modules > range:conftest.py": ["templates", "code search", "cross encoder", "decision",
                                                    "config templates"],
        "lang:Python modules > range:test_description.py": ["description", "diagram", "evaluation", "bundling",
                                                            "find helpers", "extract"],
        "lang:Python modules > range:test_fit_label.py": ["fit", "label", "github fallback", "handbook", "ingest",
                                                          "labelling"],
        "lang:Python modules > range:test_library_sources.py": ["library sources", "model service", "outline",
                                                                "languages", "ranking", "retrieval"],
        "lang:Python modules > range:test_stage3_training.py": ["training", "synthetic", "token savings", "vast"],
        "word:project": ["project bench", "bench", "project"], "word:reuse": ["reuse"],
        "word:template": ["templates"], "word:whiteboard": ["whiteboard"],
    },
    "ml:tests/fixtures/langs": {
        "lang:Java and Kotlin": ["java", "kotlin", "JVM"],
        "lang:Other files": ["other languages", "languages", "samples", "other files"],
    },
    "click:.": {
        "near:click/utils.py": ["decorators", "utils", "utilities", "exceptions"],
        "near:click/types.py": ["types", "param types", "compat", "testing"],
        "word:termui": ["termui", "terminal UI", "terminal"],
        "near:click/core.py": ["core", "parser", "parsing", "formatting", "completion"],
    },
    "requests:.": {
        "near:requests/__init__.py": ["API", "package", "version"],
        "near:requests/compat.py": ["adapters", "auth", "cookies", "transport"],
        "near:requests/utils.py": ["utils", "utilities", "certs", "exceptions"],
        "near:requests/sessions.py": ["sessions", "models", "hooks"],
    },
    "werkzeug:.": {
        "near:werkzeug/serving.py": ["serving", "dev server", "test client", "testing"],
        "near:werkzeug/_internal.py": ["HTTP", "form parser", "reloader", "internals"],
        "near:werkzeug/wsgi.py": ["wsgi", "utils", "security", "exceptions"],
    },
    "urllib3:.": {
        "near:urllib3/__init__.py": ["fields", "request", "form posts", "encoding"],
        "near:urllib3/connectionpool.py": ["connection pool", "connectionpool", "pool", "response"],
        "near:urllib3/connection.py": ["connection", "connections"],
    },
    "urllib3:util": {"word:ssl": ["ssl", "tls"]},
    "undici-types:.": {
        "role:docs": ["docs", "license", "readme"],
        "near:undici-types/dispatcher.d.ts": ["dispatcher", "clients", "agents"],
        "near:undici-types/index.d.ts": ["fetch", "API", "web APIs", "cache", "cookies"],
        "lang:TypeScript": ["handlers", "interceptors", "balanced pool", "webidl"],
        "role:config": ["package files", "package"],
        "near:undici-types/websocket.d.ts": ["websocket", "eventsource", "streams"],
        "word:global": ["global", "global dispatcher"], "word:mock": ["mock", "mocks"],
        "word:pool": ["pool"], "word:retry": ["retry"],
    },
    "type-fest:source": {
        "near:type-fest/source/async-return-type.d.ts": ["promise", "async", "promises"],
        "near:type-fest/source/basic.d.ts": ["deep", "basic", "deep types"],
        "word:conditional": ["conditional"],
        "lang:TypeScript": ["other types", "utility types", "misc"],
        "word:merge": ["merge"], "word:require": ["require"], "word:set": ["set", "set optional"],
    },
}


# The files each labelled group held when it was labelled (level -> key -> file names), so a label still finds
# its group after grouping.js changes the key: the group at the level sharing most of these files (Jaccard >= 0.6).
MEMBERS: dict[str, dict[str, str]] = {
    'backend:whiteboard': {
        'near:backend/whiteboard/engine.py': (
            'agent_chat.py auth.py autopilot.py engine.py explorer.py llm_agent.py plc.py store.py'
        ),
        'near:backend/whiteboard/board_ai.py': (
            'ai_queue.py board_ai.py codegen.py commands.py refactor.py registry.py sandbox.py '
            'sketch_tidy.py'
        ),
        'near:backend/whiteboard/overlays.py': 'bases.py mermaid.py model.py overlays.py plo.py',
        'near:backend/whiteboard/server.py': 'events.py presence.py server.py tasks.py widgets.py',
        'word:overlay': 'overlay_match.py overlay_rules.py overlay_templates.py',
    },
    'backend:whiteboard/ops': {
        'lang:Python modules': (
            '__init__.py batch.py contexts.py health.py history.py layers.py logs.py notes.py '
            'overlay_propose.py style.py tasks.py trace.py'
        ),
        'near:backend/whiteboard/ops/placement.py': 'agents.py placement.py templates.py',
        'near:backend/whiteboard/ops/project.py': (
            'arrows.py blocks.py code.py english.py library.py outline.py project.py sketch.py'
        ),
        'near:backend/whiteboard/ops/boardfile.py': (
            'bases.py boardfile.py endpoints.py flows.py legibility.py live.py overlays.py plo.py '
            'view.py views.py'
        ),
        'near:backend/whiteboard/ops/diagram.py': 'diagram.py outside_apis.py readable.py routes.py',
        'word:nested': 'nested_draw.py nested_sketch.py',
    },
    'backend:whiteboard/tests': {
        'word:agent': 'test_agent_access_map.py test_agent_chat.py test_agent_profile.py',
        'lang:Python modules': (
            'test_ai_queue.py test_arrows_js.py test_autopilot.py test_bases.py test_diagram.py '
            'test_draw_prompt.py test_explorer.py test_grouping_js.py test_legibility.py '
            'test_live_readable_views.py test_lod_js.py test_logs.py test_mermaid.py '
            'test_multi_agent.py test_outside_apis.py test_overlays.py test_own_model.py test_plc.py '
            'test_plo_language.py test_presence.py test_project_shapes.py test_readable_rules.py '
            'test_reuse_first.py test_route_scan.py test_tasks.py test_trace.py test_zoom_detail.py'
        ),
        'lang:Python modules > range:test_ai_queue.py': (
            'test_ai_queue.py test_arrows_js.py test_autopilot.py test_bases.py test_diagram.py'
        ),
        'lang:Python modules > range:test_draw_prompt.py': (
            'test_draw_prompt.py test_explorer.py test_grouping_js.py test_legibility.py '
            'test_live_readable_views.py'
        ),
        'lang:Python modules > range:test_lod_js.py': (
            'test_lod_js.py test_logs.py test_mermaid.py test_multi_agent.py test_outside_apis.py'
        ),
        'lang:Python modules > range:test_overlays.py': (
            'test_overlays.py test_own_model.py test_plc.py test_plo_language.py test_presence.py'
        ),
        'lang:Python modules > range:test_project_shapes.py': (
            'test_project_shapes.py test_readable_rules.py test_reuse_first.py test_route_scan.py '
            'test_tasks.py'
        ),
        'lang:Python modules > range:test_trace.py': 'test_trace.py test_zoom_detail.py',
        'word:board': 'test_board_ai.py test_board_file.py test_board_sync.py',
        'word:code': 'test_code_blocks_js.py test_code_view.py',
        'word:nested': 'test_nested_sketch.py test_nested_view_js.py test_nested_wiring.py',
        'word:overlay': 'test_overlay_match.py test_overlay_propose.py test_overlay_rules.py',
        'word:sketch': 'test_sketch.py test_sketch_tidy.py',
        'word:whiteboard': (
            'test_whiteboard_engine.py test_whiteboard_interfaces.py test_whiteboard_live.py '
            'test_whiteboard_ops.py test_whiteboard_outline.py test_whiteboard_refactor.py '
            'whiteboard_helpers.py'
        ),
    },
    'frontend:landing': {
        'role:assets': 'assets img media whiteboard.png',
        'word:beta': 'beta-access.html beta-access.js',
        'lang:Pages': 'contact.html cookies.html index.html privacy.html refunds.html research.html terms.html',
        'word:landing': 'landing.css landing.js',
        'word:unsubscribe': 'unsubscribe.html unsubscribe.js',
    },
    'frontend:landing/img': {
        'range:agents.jpg': 'agents.jpg board.jpg dark.jpg desk.jpg laptop.jpg',
        'range:layers.jpg': 'layers.jpg logo.png opener-end.jpg product.jpg room.jpg',
        'range:security.jpg': 'security.jpg steps.jpg tokens.jpg tree.jpg world.jpg',
    },
    'frontend:landing-film/img': {
        'range:agents.jpg': 'agents.jpg board.jpg dark.jpg desk.jpg laptop.jpg',
        'range:layers.jpg': 'layers.jpg logo.png opener-end.jpg product.jpg room.jpg',
        'range:security.jpg': 'security.jpg steps.jpg tokens.jpg tree.jpg world.jpg',
    },
    'frontend:whiteboard': {
        'range:Agent': (
            'agent-chat.css agent-chat.js agent-studio.css agent-studio.js code-blocks.js '
            'code-view.css code-view.js explorer.css explorer.js grouping.js naming.js index.html'
        ),
        'range:Agent > word:agent': 'agent-chat.css agent-chat.js agent-studio.css agent-studio.js',
        'range:Agent > word:code': 'code-blocks.js code-view.css code-view.js',
        'range:Agent > word:explorer': 'explorer.css explorer.js',
        'range:Agent > near:frontend/whiteboard/grouping.js': 'grouping.js naming.js',
        'range:JavaScript': (
            'arrows.js layout.js markdown.js nested-view.js library.css library.js live-view.css '
            'live-view.js lod.css lod.js memory-3d.js memory-board.css memory-board.js'
        ),
        'range:JavaScript > lang:JavaScript': 'arrows.js layout.js markdown.js nested-view.js',
        'range:JavaScript > word:library': 'library.css library.js',
        'range:JavaScript > word:live': 'live-view.css live-view.js',
        'range:JavaScript > word:lod': 'lod.css lod.js',
        'range:JavaScript > word:memory': 'memory-3d.js memory-board.css memory-board.js',
        'role:assets': 'fonts logo-dark.png',
        'range:next': (
            'next open-view.css open-view.js overlays.css overlays.js plovane-theme.css readable.css '
            'readable.js'
        ),
        'range:next > word:open': 'open-view.css open-view.js',
        'range:next > word:overlays': 'overlays.css overlays.js',
        'range:next > word:readable': 'readable.css readable.js',
        'range:Sections': 'sections.css sections.js tasks.css tasks.js tests vendor view-setup.css view-setup.js',
        'range:Sections > word:sections': 'sections.css sections.js',
        'range:Sections > word:tasks': 'tasks.css tasks.js',
        'range:Sections > word:view': 'view-setup.css view-setup.js',
        'range:Whiteboard': 'whiteboard.css whiteboard.js widgets.css widgets.js workbench.css workbench.js',
        'range:Whiteboard > word:whiteboard': 'whiteboard.css whiteboard.js',
        'range:Whiteboard > word:widgets': 'widgets.css widgets.js',
        'range:Whiteboard > word:workbench': 'workbench.css workbench.js',
    },
    'rich:.': {
        'role:package': '__init__.py __main__.py',
        'near:rich/text.py': (
            '_cell_widths.py _pick.py _wrap.py ansi.py cells.py containers.py file_proxy.py markup.py '
            'prompt.py rule.py text.py'
        ),
        'word:emoji': '_emoji_codes.py _emoji_replace.py emoji.py',
        'near:rich/console.py': (
            '_export_format.py _log_render.py _win32_console.py console.py pager.py protocol.py '
            'region.py screen.py _extension.py abc.py diagnose.py pretty.py repr.py scope.py '
            'traceback.py _fileno.py _inspect.py control.py highlighter.py json.py _null_file.py '
            'logging.py'
        ),
        'near:rich/console.py > near:rich/console.py': (
            '_export_format.py _log_render.py _win32_console.py console.py pager.py protocol.py '
            'region.py screen.py'
        ),
        'near:rich/console.py > near:rich/pretty.py': (
            '_extension.py abc.py diagnose.py pretty.py repr.py scope.py traceback.py'
        ),
        'near:rich/console.py > near:rich/highlighter.py': '_inspect.py control.py highlighter.py json.py',
        'near:rich/console.py > near:rich/logging.py': '_null_file.py logging.py',
        'near:rich/table.py': (
            '_loop.py _stack.py markdown.py tree.py _ratio.py _timer.py layout.py table.py align.py '
            'box.py columns.py constrain.py measure.py panel.py styled.py bar.py jupyter.py '
            'padding.py segment.py syntax.py'
        ),
        'near:rich/table.py > near:rich/tree.py': '_loop.py _stack.py markdown.py tree.py',
        'near:rich/table.py > near:rich/table.py': '_ratio.py _timer.py layout.py table.py',
        'near:rich/table.py > near:rich/panel.py': (
            'align.py box.py columns.py constrain.py measure.py panel.py styled.py'
        ),
        'near:rich/table.py > near:rich/segment.py': 'bar.py jupyter.py padding.py segment.py syntax.py',
        'near:rich/style.py': (
            '_palettes.py _spinners.py default_styles.py errors.py palette.py spinner.py status.py '
            'style.py terminal_theme.py theme.py themes.py'
        ),
        'word:windows': '_windows.py _windows_renderer.py',
        'word:color': 'color.py color_triplet.py',
        'word:live': 'live.py live_render.py',
        'word:progress': 'progress.py progress_bar.py',
    },
    'flask:.': {
        'role:package': '__init__.py __main__.py',
        'near:flask/app.py': 'app.py cli.py sessions.py testing.py',
        'near:flask/wrappers.py': 'blueprints.py debughelpers.py helpers.py signals.py templating.py wrappers.py',
        'near:flask/globals.py': 'config.py ctx.py globals.py logging.py typing.py views.py',
    },
    'jinja2:.': {
        'near:jinja2/environment.py': '__init__.py bccache.py environment.py loaders.py',
        'near:jinja2/utils.py': (
            '_identifier.py constants.py defaults.py ext.py lexer.py parser.py tests.py utils.py'
        ),
        'near:jinja2/runtime.py': 'async_utils.py debug.py exceptions.py filters.py runtime.py sandbox.py',
        'near:jinja2/nodes.py': 'compiler.py idtracking.py meta.py nativetypes.py nodes.py optimizer.py visitor.py',
    },
    'types-node:.': {
        'role:docs': 'LICENSE README.md',
        'range:Around worker_threads': (
            'assert buffer.buffer.d.ts buffer.d.ts compatibility dns stream.d.ts string_decoder.d.ts '
            'v8.d.ts worker_threads.d.ts zlib.d.ts'
        ),
        'range:Around worker_threads > word:buffer': 'buffer.buffer.d.ts buffer.d.ts',
        'range:Around worker_threads > near:@types/node/worker_threads.d.ts': (
            'stream.d.ts string_decoder.d.ts v8.d.ts worker_threads.d.ts zlib.d.ts'
        ),
        'range:stream': 'assert.d.ts dns.d.ts index.d.ts stream timers ts5.6 web-globals',
        'range:stream > lang:TypeScript': 'assert.d.ts dns.d.ts index.d.ts',
        'range:Around events': (
            'async_hooks.d.ts diagnostics_channel.d.ts path.d.ts perf_hooks.d.ts process.d.ts '
            'punycode.d.ts sea.d.ts sqlite.d.ts test.d.ts trace_events.d.ts wasi.d.ts '
            'child_process.d.ts cluster.d.ts dgram.d.ts domain.d.ts events.d.ts net.d.ts '
            'readline.d.ts timers.d.ts tty.d.ts console.d.ts module.d.ts repl.d.ts util.d.ts vm.d.ts '
            'constants.d.ts fs.d.ts os.d.ts crypto.d.ts http.d.ts http2.d.ts https.d.ts '
            'querystring.d.ts tls.d.ts url.d.ts'
        ),
        'range:Around events > near:@types/node/process.d.ts': (
            'async_hooks.d.ts diagnostics_channel.d.ts path.d.ts perf_hooks.d.ts process.d.ts '
            'punycode.d.ts sea.d.ts sqlite.d.ts test.d.ts trace_events.d.ts wasi.d.ts'
        ),
        'range:Around events > near:@types/node/events.d.ts': (
            'child_process.d.ts cluster.d.ts dgram.d.ts domain.d.ts events.d.ts net.d.ts '
            'readline.d.ts timers.d.ts tty.d.ts'
        ),
        'range:Around events > near:@types/node/util.d.ts': 'console.d.ts module.d.ts repl.d.ts util.d.ts vm.d.ts',
        'range:Around events > near:@types/node/fs.d.ts': 'constants.d.ts fs.d.ts os.d.ts',
        'range:Around events > near:@types/node/http.d.ts': (
            'crypto.d.ts http.d.ts http2.d.ts https.d.ts querystring.d.ts tls.d.ts url.d.ts'
        ),
        'range:fs': (
            'fs globals.d.ts globals.typedarray.d.ts inspector.d.ts inspector.generated.d.ts '
            'package.json readline'
        ),
        'range:fs > word:globals': 'globals.d.ts globals.typedarray.d.ts',
        'range:fs > word:inspector': 'inspector.d.ts inspector.generated.d.ts',
    },
    'ml:.': {
        'range:ranking': 'README.md ranking retrieval reuse schemas.py schemas_library.py',
        'range:ranking > word:schemas': 'schemas.py schemas_library.py',
        'range:Around __init__': '__init__.py config.py artifacts data evaluation ingest',
        'range:Around __init__ > near:ml/__init__.py': '__init__.py config.py',
        'range:serving': 'serving templates tests training weights',
    },
    'ml:evaluation/study_2026_12': {
        'role:assets': 'Fewer_tokens_same_code.pdf Token_Diet_Plovane.pdf',
        'role:docs': 'README.md linkedin_draft.md',
        'word:analyze': 'analyze_helpers.py analyze_live.py analyze_nav.py',
        'word:run': 'run_fallback.py run_helpers.py run_live_helpers.py run_nav.py run_nav_chars.py',
    },
    'ml:evaluation/study_2026_12/data': {
        'word:gold': 'gold_all.json gold_templates.json',
        'word:fresh': 'helpers_fresh_labels.json helpers_fresh_results.json helpers_fresh_summary.json',
        'word:held': 'helpers_held_labels.json helpers_held_results.json helpers_held_summary.json',
        'word:live': (
            'helpers_live_labels.json helpers_live_labels_attempt2.json helpers_live_results.json '
            'helpers_live_results_attempt1.json helpers_live_results_attempt2.json '
            'helpers_live_summary.json helpers_live_summary_attempt2.json'
        ),
        'word:nav': 'nav_results.json nav_results_chars_summary.json nav_results_summary.json',
    },
    'ml:ingest': {
        'role:package': '__init__.py __main__.py',
        'near:ml/ingest/local_source.py': 'categorize.py description.py local_source.py metrics.py quota.py',
        'near:ml/ingest/connectors.py': 'code_search.py connectors.py extract.py find_helpers.py',
        'near:ml/ingest/library.py': 'dataset.py library.py',
        'near:ml/ingest/harvest.py': 'github_client.py harvest.py licensing.py provenance.py',
    },
    'ml:serving': {
        'role:docs': 'API.md README.md',
        'near:ml/serving/adoption.py': 'adoption.py federated.py sources.py',
        'near:ml/serving/decision.py': 'decision.py github_fallback.py',
        'near:ml/serving/engine.py': 'engine.py reuse.py setup.py',
        'near:ml/serving/personal.py': 'outline.py personal.py',
    },
    'ml:tests': {
        'near:ml/tests/check_comments.py': 'check_comments.py test_comment_standard.py',
        'lang:Python modules': (
            'conftest.py test_code_search.py test_config_templates.py test_cross_encoder.py '
            'test_decision.py test_description.py test_diagram_generator.py test_evaluation.py '
            'test_extract_bundling.py test_find_helpers.py test_fit_label.py test_github_fallback.py '
            'test_handbook_contract.py test_ingest.py test_labelling.py test_library_sources.py '
            'test_model_service.py test_outline_languages.py test_ranking.py test_retrieval.py '
            'test_stage3_training.py test_synthetic.py test_token_savings.py test_training.py '
            'test_vast_run.py'
        ),
        'lang:Python modules > range:conftest.py': (
            'conftest.py test_code_search.py test_config_templates.py test_cross_encoder.py '
            'test_decision.py'
        ),
        'lang:Python modules > range:test_description.py': (
            'test_description.py test_diagram_generator.py test_evaluation.py '
            'test_extract_bundling.py test_find_helpers.py'
        ),
        'lang:Python modules > range:test_fit_label.py': (
            'test_fit_label.py test_github_fallback.py test_handbook_contract.py test_ingest.py '
            'test_labelling.py'
        ),
        'lang:Python modules > range:test_library_sources.py': (
            'test_library_sources.py test_model_service.py test_outline_languages.py test_ranking.py '
            'test_retrieval.py'
        ),
        'lang:Python modules > range:test_stage3_training.py': (
            'test_stage3_training.py test_synthetic.py test_token_savings.py test_training.py '
            'test_vast_run.py'
        ),
        'word:project': 'test_project_bench.py test_project_bench_audit.py',
        'word:reuse': 'test_reuse.py test_reuse_sourcing.py',
        'word:template': 'test_template_ranking.py test_template_recommender.py',
        'word:whiteboard': 'test_whiteboard_check.py test_whiteboard_data.py',
    },
    'ml:tests/fixtures/langs': {
        'lang:Java and Kotlin': 'A.java a.kt',
        'lang:Other files': 'a.c a.cs a.dart a.lua a.php a.scala a.swift',
    },
    'click:.': {
        'near:click/utils.py': '__init__.py decorators.py exceptions.py globals.py utils.py',
        'near:click/types.py': '_compat.py _winconsole.py testing.py types.py',
        'word:termui': '_termui_impl.py termui.py',
        'near:click/core.py': '_textwrap.py core.py formatting.py parser.py shell_completion.py',
    },
    'requests:.': {
        'near:requests/__init__.py': '__init__.py __version__.py api.py help.py packages.py',
        'near:requests/compat.py': '_internal_utils.py adapters.py auth.py compat.py cookies.py',
        'near:requests/utils.py': 'certs.py exceptions.py utils.py',
        'near:requests/sessions.py': 'hooks.py models.py sessions.py status_codes.py structures.py',
    },
    'werkzeug:.': {
        'near:werkzeug/serving.py': '__init__.py serving.py test.py testapp.py urls.py',
        'near:werkzeug/_internal.py': '_internal.py _reloader.py formparser.py http.py',
        'near:werkzeug/wsgi.py': 'exceptions.py local.py security.py utils.py wsgi.py',
    },
    'urllib3:.': {
        'near:urllib3/__init__.py': '__init__.py fields.py filepost.py request.py',
        'near:urllib3/connectionpool.py': '_collections.py connectionpool.py exceptions.py response.py',
        'near:urllib3/connection.py': '_version.py connection.py',
    },
    'urllib3:util': {
        'word:ssl': 'ssl_.py ssl_match_hostname.py',
    },
    'undici-types:.': {
        'role:docs': 'LICENSE README.md',
        'near:undici-types/dispatcher.d.ts': (
            'agent.d.ts client.d.ts connector.d.ts diagnostics-channel.d.ts dispatcher.d.ts '
            'errors.d.ts header.d.ts proxy-agent.d.ts readable.d.ts'
        ),
        'near:undici-types/index.d.ts': (
            'api.d.ts cache.d.ts content-type.d.ts cookies.d.ts fetch.d.ts file.d.ts formdata.d.ts '
            'index.d.ts util.d.ts'
        ),
        'lang:TypeScript': 'balanced-pool.d.ts handlers.d.ts interceptors.d.ts webidl.d.ts',
        'role:config': 'env-http-proxy-agent.d.ts package.json',
        'near:undici-types/websocket.d.ts': 'eventsource.d.ts filereader.d.ts patch.d.ts websocket.d.ts',
        'word:global': 'global-dispatcher.d.ts global-origin.d.ts',
        'word:mock': 'mock-agent.d.ts mock-client.d.ts mock-errors.d.ts mock-interceptor.d.ts mock-pool.d.ts',
        'word:pool': 'pool-stats.d.ts pool.d.ts',
        'word:retry': 'retry-agent.d.ts retry-handler.d.ts',
    },
    'type-fest:source': {
        'near:type-fest/source/async-return-type.d.ts': 'async-return-type.d.ts promise-value.d.ts',
        'near:type-fest/source/basic.d.ts': 'basic.d.ts literal-union.d.ts partial-deep.d.ts readonly-deep.d.ts',
        'word:conditional': 'conditional-except.d.ts conditional-keys.d.ts conditional-pick.d.ts',
        'lang:TypeScript': (
            'except.d.ts mutable.d.ts opaque.d.ts package-json.d.ts promisable.d.ts stringified.d.ts '
            'tsconfig-json.d.ts union-to-intersection.d.ts value-of.d.ts'
        ),
        'word:merge': 'merge-exclusive.d.ts merge.d.ts',
        'word:require': 'require-at-least-one.d.ts require-exactly-one.d.ts',
        'word:set': 'set-optional.d.ts set-required.d.ts',
    },
}

# Input: path (Path)
# Output: str
# Processing: The file's text, or "" when it cannot be read.
# Changed by: Claude
# Date: 2026-12-21
def read(path: Path) -> str:
    try:
        return path.read_text(errors="replace")[:200_000]
    except OSError:
        return ""


# Input: text (str), path (str)
# Output: set[str]
# Processing: The words a file's import lines name (Python imports, JS/TS import, require and export-from paths).
# Changed by: Claude
# Date: 2026-12-21
def imported_words(text: str, path: str) -> set[str]:
    lines = re.findall(r"^\s*(?:from\s+\S+\s+import\s+[^\n]+|import\s+[^\n]+)", text, re.M) if path.endswith(".py") \
        else re.findall(r"""(?:from|require\(|import\()\s*['"]([^'"]+)['"]""", text)
    return {w for line in lines for w in re.split(r"[^A-Za-z0-9_\-]+", line) if w}


# Input: base (Path), folder (Path)
# Output: dict[str, Any]
# Processing: One whiteboard level: the folder's files and folders as blocks, import arrows between them, summaries.
# Changed by: Claude
# Date: 2026-12-21
def level_blocks(base: Path, folder: Path) -> dict[str, Any]:
    from backend.whiteboard.ops.readable import free_summary
    children = sorted(c for c in folder.iterdir() if not c.name.startswith(".") and c.name not in SKIP
                      and not c.name.endswith(".pyc"))
    blocks, stems = [], {}
    for child in children:
        rel = child.relative_to(base).as_posix()
        block: dict[str, Any] = {"id": rel, "name": child.name, "path": rel,
                                 "kind": "folder" if child.is_dir() else "file"}
        if child.is_file():
            summary = free_summary(rel, read(child))
            if summary:
                block["meta"] = {"summary": summary}
        blocks.append(block)
        stems.setdefault(child.name.split(".")[0], rel)
    edges = []
    for child in children:
        if child.is_file():
            rel = child.relative_to(base).as_posix()
            for word in imported_words(read(child), child.name):
                target = stems.get(word)
                if target and target != rel:
                    edges.append([rel, target])
    return {"blocks": blocks, "edges": edges}


# Input: which (str)
# Output: list[dict[str, Any]]
# Processing: Every crowded level (more than MAX_CARDS files and folders) of the projects in a set (dev, heldout, all).
# Changed by: Claude
# Date: 2026-12-21
def crowded_levels(which: str = "all") -> list[dict[str, Any]]:
    levels = []
    for name, base, sub, split in PROJECTS:
        top = base / sub
        if which not in ("all", split) or not top.is_dir():
            continue
        for folder, dirs, files in os.walk(top):
            dirs[:] = sorted(d for d in dirs if d not in SKIP and not d.startswith("."))
            count = len(dirs) + len([f for f in files if not f.startswith(".") and not f.endswith(".pyc")])
            if count > MAX_CARDS:
                rel = Path(folder).relative_to(top).as_posix()
                levels.append({"id": f"{name}:{rel}", "project": name, "set": split,
                               **level_blocks(base, Path(folder))})
    return levels


# Input: levels (list[dict[str, Any]])
# Output: list[dict[str, Any]]
# Processing: Runs grouping.js in node on the levels and returns every group with its name, members and siblings.
# Changed by: Claude
# Date: 2026-12-21
def run_grouping(levels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    payload = json.dumps([{"id": lv["id"], "blocks": lv["blocks"], "edges": lv["edges"]} for lv in levels])
    done = subprocess.run(["node", "-e", NODE, str(ROOT / "frontend/whiteboard")], input=payload,
                          capture_output=True, text=True, check=True, timeout=300)
    return json.loads(done.stdout)


# Input: text (str)
# Output: set[str]
# Processing: The content words of a name, lower-case with plurals folded (so "Sessions" matches "session").
# Changed by: Claude
# Date: 2026-12-21
def name_words(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower().replace("&", " "))
    fold = lambda w: w[:-3] + "y" if w.endswith("ies") and len(w) > 4 else w[:-1] if len(w) > 3 and w.endswith("s") \
        and not w.endswith(("ss", "us", "is")) else w
    return {fold(w) for w in words if w not in {"and", "the", "of", "a", "an"}}


# Input: name (str), siblings (list[str])
# Output: list[str]
# Processing: Which naming rules a group name breaks: fragment, more, length, duplicate.
# Changed by: Claude
# Date: 2026-12-21
def rule_fails(name: str, siblings: list[str]) -> list[str]:
    fails = []
    if "_" in name or "…" in name or "..." in name or re.search(r"\.[a-z]{1,4}\b", name):
        fails.append("fragment")
    if re.search(r"&\s*more\b", name):
        fails.append("more")
    if not 1 <= len(re.findall(r"[A-Za-z0-9]+", name.replace("&", " "))) - len(re.findall(r"\band\b", name)) <= 3:
        fails.append("length")
    if name.strip().lower() in {s.strip().lower() for s in siblings}:
        fails.append("duplicate")
    return fails


# Input: name (str), ok (list[str])
# Output: bool
# Processing: Whether a name holds every word of one acceptable name, with at most one word no acceptable name uses.
# Changed by: Claude
# Date: 2026-12-21
def matches(name: str, ok: list[str]) -> bool:
    have = name_words(name)
    allowed = set().union(*(name_words(o) for o in ok))
    return any(name_words(o) <= have for o in ok) and len(have - allowed) <= 1


# Input: g (dict[str, Any])
# Output: list[str] | None
# Processing: A group's acceptable names: by its key, else by the labelled group at its level sharing most files.
# Changed by: Claude
# Date: 2026-12-21
def find_label(g: dict[str, Any]) -> list[str] | None:
    labels = LABELS.get(g["level"], {})
    if g["key"] in labels:
        return labels[g["key"]]
    have = {Path(m).name for m in g["members"]}
    best, score = None, 0.6
    for key, files in MEMBERS.get(g["level"], {}).items():
        want = set(files.split())
        jaccard = len(have & want) / len(have | want)
        if jaccard >= score and key in labels:
            best, score = key, jaccard
    return labels[best] if best else None


# Input: which (str)
# Output: dict[str, Any]
# Processing: Groups every crowded level of a set, judges each name, and totals the scores.
# Changed by: Claude
# Date: 2026-12-21
def evaluate(which: str = "dev") -> dict[str, Any]:
    levels = crowded_levels(which)
    rows = []
    for g in run_grouping(levels):
        ok = find_label(g)
        fails = rule_fails(g["name"], g["siblings"])
        accepted = None if ok is None else (not fails and matches(g["name"], ok))
        rows.append({**g, "ok": ok, "fails": fails, "accepted": accepted})
    labelled = [r for r in rows if r["accepted"] is not None]
    count = lambda reason: sum(reason in r["fails"] for r in rows)
    share = lambda n, d: n / d if d else 0.0
    return {"set": which, "levels": len(levels), "groups": len(rows), "labelled": len(labelled),
            "accepted": sum(r["accepted"] for r in labelled),
            "accept_rate": share(sum(r["accepted"] for r in labelled), len(labelled)),
            "fragment_rate": share(count("fragment"), len(rows)), "more_rate": share(count("more"), len(rows)),
            "length_rate": share(count("length"), len(rows)), "duplicate_rate": share(count("duplicate"), len(rows)),
            "rows": rows}


# Input: scores (dict[str, Any]), every (bool)
# Output: None
# Processing: Prints a set's scores, then each failing (or every) group name with a few of its files.
# Changed by: Claude
# Date: 2026-12-21
def report(scores: dict[str, Any], every: bool = False) -> None:
    s = scores
    print(f"\nGroup names ({s['set']} set): {s['accepted']}/{s['labelled']} acceptable ({s['accept_rate']:.1%}) "
          f"over {s['levels']} levels, {s['groups']} groups ({s['groups'] - s['labelled']} unlabelled); "
          f"fragments {s['fragment_rate']:.1%}, '& more' {s['more_rate']:.1%}, "
          f"over 3 words {s['length_rate']:.1%}, duplicate siblings {s['duplicate_rate']:.1%}")
    for r in s["rows"]:
        if every or not r["accepted"]:
            mark = "PASS" if r["accepted"] else "UNLABELLED" if r["accepted"] is None else "FAIL " + ",".join(r["fails"])
            files = ", ".join(Path(m).name for m in r["members"][:5]) + (" …" if len(r["members"]) > 5 else "")
            print(f"  [{mark}] {r['level']} {r['key']}: {r['name']!r}  ({len(r['members'])} files: {files})"
                  + (f"\n      want: {' / '.join(r['ok'])}" if r["ok"] else ""))
