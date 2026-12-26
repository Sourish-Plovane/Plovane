"""Score the whiteboard AI against projects' own architecture diagrams.

For each held-out repository (``split == "eval"`` in the harvested examples)
it clones the pinned commit, removes every Mermaid diagram from the docs (so
the AI cannot copy the answer), builds the board with the whiteboard AI, and
compares the board's parts and arrows with the authors' diagram.

    python -m ml.whiteboard_data.evaluate --limit 12 --use-saved-key

Scores per repository, then averaged:

* parts recall / precision / F1 -- the diagram's boxes matched by blocks the AI drew (words in common);
* arrow recall / precision -- the diagram's arrows (each pair once) joined on the board between boxes alike to its two ends, one drawn arrow per diagram arrow; same-way recall also checks direction;
* failed commands, duplicate names, share of the AI's arrows with a label, overlays switched on, long labels left;
* tokens and seconds.

Results go to ``ml/artifacts/whiteboard_eval.json`` and a table to ``ml/artifacts/whiteboard_eval.md``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ml.whiteboard_data.harvest import EXAMPLES, ROOT, words

CACHE = Path.home() / ".cache" / "plovane" / "whiteboard_repos"
"""Clones live outside the project, so their code is never scanned, tested or committed with it."""
RESULTS = ROOT / "ml" / "artifacts" / "whiteboard_eval.json"
TABLE = ROOT / "ml" / "artifacts" / "whiteboard_eval.md"
PART_KINDS = {"service", "server", "database", "queue", "external", "page"}
"""Top-level parts only: code-level steps and groups (from explaining a file) are not architecture."""
MAX_SOURCE_FILES = 1500
EMOJI = re.compile(r"[^\w\s/&+().,:'-]", re.UNICODE)


# Input: entry (dict[str, Any])
# Output: Path | None
# Processing: A clean checkout of a repository at its pinned commit (shallow, cached), with every Mermaid diagram removed from its docs.
# Changed by: Claude Code
# Date: 2026-11-26
def checkout(entry: dict[str, Any]) -> Path | None:
    from backend.whiteboard.mermaid import FENCE

    target = CACHE / entry["repo"].replace("/", "__")
    if not (target / ".git").is_dir():
        target.mkdir(parents=True, exist_ok=True)
        steps = [["git", "init", "-q"], ["git", "remote", "add", "origin", f"https://github.com/{entry['repo']}.git"],
                 ["git", "fetch", "-q", "--depth", "1", "origin", entry["commit"]]]
        for step in steps:
            if subprocess.run(step, cwd=target, capture_output=True, timeout=300).returncode != 0:
                shutil.rmtree(target, ignore_errors=True)
                return None
    subprocess.run(["git", "checkout", "-q", "-f", "FETCH_HEAD"], cwd=target, capture_output=True, timeout=120)
    subprocess.run(["git", "clean", "-q", "-fdx"], cwd=target, capture_output=True, timeout=120)
    for doc in list(target.rglob("*.md")) + list(target.rglob("*.mdx")):
        if ".git" in doc.parts:
            continue
        try:
            text = doc.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "```mermaid" in text.lower():
            doc.write_text(FENCE.sub("(diagram removed for evaluation)\n", text), encoding="utf-8")
    return target


SYNONYMS = {
    "db": "database", "dbs": "database", "databases": "database", "postgresql": "postgres", "pg": "postgres",
    "psql": "postgres", "mongo": "mongodb", "k8s": "kubernetes", "authentication": "auth", "authn": "auth",
    "authorization": "auth", "authz": "auth", "configuration": "config", "configurations": "config", "cfg": "config",
    "conf": "config", "repository": "repo", "repositories": "repo", "msg": "message", "msgs": "message",
    "svc": "service", "fe": "frontend", "be": "backend", "ws": "websocket", "websockets": "websocket",
    "mq": "queue", "gui": "ui", "application": "app", "apps": "app", "infra": "infrastructure",
    "administrator": "admin", "docs": "documentation", "doc": "documentation", "mgr": "manager", "img": "image",
    "imgs": "image", "llms": "llm", "env": "environment", "envs": "environment", "notif": "notification",
    "notifs": "notification", "util": "utils", "utilities": "utils", "utility": "utils", "eval": "evaluation",
    "evals": "evaluation", "info": "information", "stats": "statistics", "ml": "machine learning",
}
"""Abbreviations and spellings that mean the same part (db / database, postgresql / postgres)."""
IMPLIES = {
    "database": {"postgres", "mysql", "sqlite", "mongodb", "mariadb", "dynamodb", "firestore", "supabase", "cassandra",
                 "neo4j", "duckdb", "chromadb", "pinecone", "qdrant", "milvus", "prisma", "sql"},
    "queue": {"kafka", "rabbitmq", "sqs", "nats", "pubsub", "celery", "bullmq", "redpanda"},
    "cache": {"redis", "memcached", "valkey"},
    "llm": {"openai", "claude", "gpt", "gemini", "anthropic", "llama", "ollama", "deepseek", "mistral", "qwen"},
    "frontend": {"react", "vue", "svelte", "angular", "nextjs"},
}
"""A product name also says what kind of part it is, so "PostgreSQL" and "Database" are the same box (at the kind word's weight)."""
KIND_OF = {product: kind for kind, products in IMPLIES.items() for product in products}
FILLER_WORDS = frozenset("""the and for with from via into onto per its this that are of to in on at by or an as is
service services server servers system systems layer layers module modules component components manager managers
logic part parts box external internal src lib libs pkg handler handlers impl wrapper""".split())
"""Words that say what kind of box it is, not which: two boxes sharing only these ("Auth service", "Payment service") are not the same."""
GENERIC_WORDS = frozenset("""api apis data database cache queue frontend backend client clients ui web app store storage
model models config worker workers gateway index page pages router routes route controller utils helper helpers
interface platform network endpoint endpoints process processor pipeline job jobs task tasks main core file files log
logs output input result results response request requests user users event events message tool tools agent agents
script scripts http rest cli sdk local remote cloud browser admin dashboard engine node""".split())
"""Words found in most projects' diagrams: they count half."""
KNOWN_WHOLE = frozenset("""graphql mysql nosql mongodb dynamodb duckdb chromadb rabbitmq bullmq github gitlab openai
javascript typescript websocket fastapi oauth youtube linkedin iot devops macos ios""".split())
"""Mixed-case product names kept whole rather than cut at the capitals (FastAPI, GitHub, OAuth)."""
SHORT_WORDS = frozenset("ai ui db s3 ml ci cd mq ws os vm pg io ux qa fe be gpt llm k8s ec2 rds sqs sns gcs r2".split())
"""Two-letter (and other short) tokens that do name something; other one- and two-letter tokens are noise."""
FRAMEWORK_JS = re.compile(r"\b(next|node|nuxt|express|three|vue|d3|chart|socket|nest)\.js\b", re.IGNORECASE)
"""Next.js, Node.js: one product name, written "nextjs" by some."""
SOURCE_EXTENSION = re.compile(r"\.(?:py|ts|tsx|js|jsx|mjs|cjs|go|rs|java|kt|rb|php|cs|cpp|cc|c|h|hpp|qml|vue|svelte|swift|m|mm|"
                              r"scala|dart|ex|exs|sh|lua)\b", re.IGNORECASE)
CJK_RUN = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\uf900-\ufaff]+")
MARKUP = re.compile(r"<[^>]*>|\\n|\\r|\\t|&[a-z]+;", re.IGNORECASE)


# Input: token (str)
# Output: str
# Processing: The stem of one lower-case word: synonyms mapped to one spelling, then a plural or -ing/-er/-ed/-ion ending dropped (profiler / profiling / profiles -> profil).
# Changed by: Claude Code
# Date: 2026-12-25
def stem(token: str) -> str:
    token = SYNONYMS.get(token, token)
    if token in SHORT_WORDS or token in KIND_OF or token in GENERIC_WORDS or token in FILLER_WORDS or len(token) <= 4:
        return token[:-1] if len(token) == 4 and token.endswith("s") and not token.endswith("ss") else token
    for suffix, repl in (("ies", "y"), ("ations", ""), ("ation", ""), ("ings", ""), ("ing", ""), ("ers", ""), ("er", ""),
                         ("ors", ""), ("or", ""), ("ions", ""), ("ion", ""), ("ed", ""), ("es", ""), ("s", "")):
        if token.endswith(suffix) and len(token) - len(suffix) + len(repl) >= 3 and not token.endswith("ss"):
            return token[: len(token) - len(suffix)] + repl
    return token


# Input: name (str)
# Output: dict[str, float]
# Processing: The weighted word stems of a part name: markup, emoji, file extensions and numbers dropped; camelCase, snake_case, kebab-case and paths split; synonyms joined; Chinese/Japanese/Korean runs cut into character pairs; filler words weigh 0.2, everyday words 0.5, a product's kind ("database" for PostgreSQL) 0.5, the rest 1.
# Changed by: Claude Code
# Date: 2026-12-25
def name_terms(name: str) -> dict[str, float]:
    import unicodedata

    text = SOURCE_EXTENSION.sub(" ", FRAMEWORK_JS.sub(r"\1js", MARKUP.sub(" ", name)))
    out: dict[str, float] = {}
    for run in CJK_RUN.findall(text):
        for gram in ([run] if len(run) == 1 else [run[i:i + 2] for i in range(len(run) - 1)]):
            out[gram] = 1.0
    text = CJK_RUN.sub(" ", text)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    pieces: list[str] = []
    for token in re.findall(r"[A-Za-z0-9]+", text):
        whole = token.lower()
        known = whole in SYNONYMS or whole in KIND_OF or whole in KNOWN_WHOLE  # PostgreSQL, GraphQL: one word
        pieces.extend([token] if known else re.sub(r"([a-z0-9])([A-Z])|([A-Z])([A-Z][a-z])", r"\1\3 \2\4", token).split())
    for piece in pieces:
        low = piece.lower()
        if low.isdigit() or (len(low) <= 2 and low not in SHORT_WORDS and low not in SYNONYMS):
            continue
        for word in SYNONYMS.get(low, low).split():
            word = stem(word)
            weight = 0.2 if word in FILLER_WORDS else 0.5 if word in GENERIC_WORDS else 1.0
            out[word] = max(out.get(word, 0.0), weight)
            kind = KIND_OF.get(word)
            if kind and kind not in out:
                out[kind] = 0.5
    return out


# Input: a (str), b (str)
# Output: bool
# Processing: Whether two stems are the same word: equal, or one the start of the other with at least four letters and most of the longer word (cach / cache, servic / service, but not port / portal).
# Changed by: Claude Code
# Date: 2026-12-25
def same_stem(a: str, b: str) -> bool:
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    return len(short) >= 4 and long.startswith(short) and len(short) >= 0.7 * len(long)


# Input: a (str), b (str)
# Output: float
# Processing: How alike two part names are (0..1): 1.0 for the same characters ignoring case and punctuation; otherwise weighted shared stems averaged over the shorter and the longer name (so containment helps but extra words cost), 1.0 for the same words; halved when the names share only filler words.
# Changed by: Claude Code
# Date: 2026-12-25
def similarity(a: str, b: str) -> float:
    plain_a, plain_b = (re.sub(r"[\W_]+", "", MARKUP.sub(" ", x)).lower() for x in (a, b))
    if plain_a and plain_a == plain_b:
        return 1.0  # the same name, however spaced or cased ("HR", "axfs--")
    ta, tb = name_terms(a), name_terms(b)
    if not ta or not tb:
        return 0.0
    if set(ta) == set(tb):
        return 1.0
    shared, specific, used_a, used_b = 0.0, False, set(), set()
    for word, weight in sorted(ta.items(), key=lambda kv: -kv[1]):
        other = word if word in tb and word not in used_b else next(
            (w for w in tb if w not in used_b and same_stem(word, w)), None)
        if other is None:
            continue
        used_a.add(word)
        used_b.add(other)
        shared += min(weight, tb[other])
        specific = specific or min(weight, tb[other]) > 0.2
    for one, two, used_one, used_two in ((ta, tb, used_a, used_b), (tb, ta, used_b, used_a)):  # fast + api = "fastapi"
        rest = [w for w in two if w not in used_two]
        for word in [w for w in one if w not in used_one]:
            joined = next(((x, y) for x in rest for y in rest if x != y and x + y == word), None)
            if joined:
                shared += min(one[word], two[joined[0]] + two[joined[1]])
                specific = specific or one[word] > 0.2
                rest = [w for w in rest if w not in joined]
                used_one.add(word)
                used_two.update(joined)
    wa, wb = sum(ta.values()), sum(tb.values())
    score = 0.5 * shared / min(wa, wb) + 0.5 * shared / max(wa, wb)
    return round(min(1.0, score if specific else score * 0.5), 3)


# Input: reference (dict[str, str]), drawn (dict[str, str])
# Output: dict[str, str]
# Processing: Pair diagram boxes with drawn blocks, best pairs first, one-to-one, keeping pairs at least half alike.
# Changed by: Claude Code
# Date: 2026-12-25
def match(reference: dict[str, str], drawn: dict[str, str]) -> dict[str, str]:
    pairs = sorted(((similarity(r, d), rid, did) for rid, r in reference.items() for did, d in drawn.items()), reverse=True)
    out: dict[str, str] = {}
    used: set[str] = set()
    for score, rid, did in pairs:
        if score < 0.5:
            break
        if rid not in out and did not in used:
            out[rid] = did
            used.add(did)
    return out


# Input: chart (dict[str, Any])
# Output: list[tuple[str, str, bool]]
# Processing: The diagram's arrows once each (from, to, both ways): self-loops, arrows to unknown boxes and repeats of the same pair dropped; a pair drawn both ways becomes one two-way arrow.
# Changed by: Claude Code
# Date: 2026-12-25
def reference_edges(chart: dict[str, Any]) -> list[tuple[str, str, bool]]:
    nodes, seen = chart["nodes"], {}
    for e in chart["edges"]:
        a, b = e["from"], e["to"]
        if a == b or a not in nodes or b not in nodes:
            continue
        key = frozenset((a, b))
        if key in seen:
            first = seen[key]
            seen[key] = (first[0], first[1], first[2] or first[0] != a or bool(e.get("both")))
        else:
            seen[key] = (a, b, bool(e.get("both")))
    return list(seen.values())


# Input: reference (dict[str, str]), edges (list[tuple[str, str, bool]]), drawn (dict[str, str]), arrows (list[tuple[str, str]]), pairs (dict[str, str])
# Output: dict[str, int]
# Processing: Match the diagram's arrows with drawn arrows one-to-one, best first: an arrow counts when each end is the box paired with that diagram box or any drawn box at least half alike to it (a drawing may merge two boxes into one); also counts those drawn the same way round.
# Changed by: Claude Code
# Date: 2026-12-25
def match_arrows(reference: dict[str, str], edges: list[tuple[str, str, bool]], drawn: dict[str, str],
                 arrows: list[tuple[str, str]], pairs: dict[str, str]) -> dict[str, int]:
    ends = {e for edge in edges for e in edge[:2]}
    near: dict[str, dict[str, float]] = {}
    for rid in ends:
        near[rid] = {did: s for did, d in drawn.items() if (s := similarity(reference[rid], d)) >= 0.5}
        if rid in pairs:
            near[rid][pairs[rid]] = max(near[rid].get(pairs[rid], 0.0), 1.0)  # its own pair always fits best
    options = []
    for i, (f, t, both) in enumerate(edges):
        for j, (a, b) in enumerate(arrows):
            forward = min(near[f].get(a, 0.0), near[t].get(b, 0.0))
            backward = min(near[f].get(b, 0.0), near[t].get(a, 0.0))
            if forward or backward:
                options.append((max(forward, backward), forward > 0 or both, i, j))
    hit = directed = 0
    done_edges, done_arrows = set(), set()
    for _, same_way, i, j in sorted(options, key=lambda o: (-o[0], not o[1])):
        if i in done_edges or j in done_arrows:
            continue
        done_edges.add(i)
        done_arrows.add(j)
        hit += 1
        directed += same_way
    return {"hit": hit, "directed": directed}


# Input: example (dict[str, Any]), ws (Workspace), result (dict[str, Any])
# Output: dict[str, Any]
# Processing: Compare the board the AI built with the authors' diagram (arrows matched as in score_sketch), and add the quality and cost measures.
# Changed by: Claude Code
# Date: 2026-12-25
def score(example: dict[str, Any], ws: Any, result: dict[str, Any]) -> dict[str, Any]:
    from backend.whiteboard.engine import USER
    from backend.whiteboard.overlays import active

    chart, board = example["chart"], ws.board
    reference = {nid: n["label"] for nid, n in chart["nodes"].items()}
    drawn = {b.id: b.meta.get("short_name") or b.name for b in board.blocks.values() if b.kind in PART_KINDS}
    pairs = match(reference, drawn)
    recall = len(pairs) / max(len(reference), 1)
    precision = len(pairs) / max(len(drawn), 1) if drawn else 0.0
    joined = list(dict.fromkeys((a.source, a.target) for a in board.arrows.values()
                                if a.source in drawn and a.target in drawn and a.source != a.target))
    edges = reference_edges(chart)
    hit = match_arrows(reference, edges, drawn, joined, pairs)["hit"]
    organise = result.get("organise") or {}
    commands = organise.get("commands") or []
    names = [n.lower() for n in drawn.values()]
    ai_arrows = [a for a in board.arrows.values() if a.source in drawn and a.target in drawn]
    custom_on = [o for o in active(board, USER) if board.overlays.get(o, {}).get("source") == "custom"]
    usage = dict(organise.get("usage") or {})
    for key, value in ((result.get("draw") or {}).get("usage") or {}).items():
        usage[key] = usage.get(key, 0) + value  # the one-shot draw call counts too
    return {
        "parts_recall": round(recall, 3), "parts_precision": round(precision, 3),
        "parts_f1": round(2 * recall * precision / (recall + precision), 3) if recall + precision else 0.0,
        "arrow_recall": round(hit / max(len(edges), 1), 3),
        "commands": len(commands), "failed": sum(not c.get("ok") for c in commands),
        "failed_examples": [f"{c.get('command', '')[:90]} -> {str(c.get('error'))[:90]}" for c in commands if not c.get("ok")][:6],
        "duplicates": len(names) - len(set(names)),
        "labelled_arrows": round(sum(bool(a.style.get("label")) for a in ai_arrows) / max(len(ai_arrows), 1), 3),
        "overlays_on": len(custom_on),
        "long_labels_left": sum(1 for b in board.blocks.values()
                                if len(b.name) > 28 and not b.meta.get("short_name") and b.kind != "agent"),
        "input_tokens": usage.get("input_tokens", 0), "output_tokens": usage.get("output_tokens", 0),
        "status": organise.get("status") or result.get("status"), "note": result.get("note"),
        "reference_parts": len(reference), "drawn_parts": len(drawn),
        "matched": {reference[r]: drawn[d] for r, d in pairs.items()},
    }


SKETCH_PART = re.compile(r'^\s*(service|database|queue|external|server)\s+"([^"]+)"', re.IGNORECASE)
SKETCH_ARROW = re.compile(r'^\s*"([^"]+)"\s*->\s*"([^"]+)"')


# Input: text (str), chart (dict[str, Any])
# Output: dict[str, Any]
# Processing: Score /sketch lines (a model's one-shot answer) against the authors' diagram, with no board: parts F1, arrow recall (either way round), precision, F1 and same-way recall, and how many lines were not valid sketch.
# Changed by: Claude Code
# Date: 2026-12-25
def score_sketch(text: str, chart: dict[str, Any]) -> dict[str, Any]:
    drawn: dict[str, str] = {}
    arrows: list[tuple[str, str]] = []
    bad = 0
    lines = [line for line in text.splitlines() if line.strip() and not line.strip().startswith("```")]
    for line in lines:
        part, arrow = SKETCH_PART.match(line), SKETCH_ARROW.match(line)
        if part:
            drawn.setdefault(part.group(2).lower(), part.group(2))
        elif arrow:
            for name in arrow.groups():
                drawn.setdefault(name.lower(), name)
            pair = (arrow.group(1).lower(), arrow.group(2).lower())
            if pair[0] != pair[1] and pair not in arrows:
                arrows.append(pair)
        else:
            bad += 1
    reference = {nid: n["label"] for nid, n in chart["nodes"].items()}
    pairs = match(reference, drawn)
    recall = len(pairs) / max(len(reference), 1)
    precision = len(pairs) / max(len(drawn), 1) if drawn else 0.0
    edges = reference_edges(chart)
    hits = match_arrows(reference, edges, drawn, arrows, pairs)
    a_recall = hits["hit"] / len(edges) if edges else 0.0
    a_precision = hits["hit"] / len(arrows) if arrows else 0.0
    return {"parts_recall": round(recall, 3), "parts_precision": round(precision, 3),
            "parts_f1": round(2 * recall * precision / (recall + precision), 3) if recall + precision else 0.0,
            "arrow_recall": round(a_recall, 3), "arrow_precision": round(a_precision, 3),
            "arrow_f1": round(2 * a_recall * a_precision / (a_recall + a_precision), 3) if a_recall + a_precision else 0.0,
            "arrow_recall_directed": round(hits["directed"] / len(edges), 3) if edges else 0.0,
            "bad_lines": bad, "lines": len(lines), "drawn_parts": len(drawn), "reference_parts": len(reference),
            "reference_arrows": len(edges), "drawn_arrows": len(arrows)}


# Input: provider (str), model (str), limit (int)
# Output: dict[str, Any]
# Processing: The one-shot task (the same one a fine-tuned model learns) on every held-out diagram: prompt, answer, score.
# Changed by: Claude Code
# Date: 2026-11-26
def sketch_mode(provider: str, model: str, limit: int) -> dict[str, Any]:
    from backend.whiteboard import llm_agent
    from ml.whiteboard_data.prepare import SYSTEM, prompt_for

    rows = []
    for example in (json.loads(line) for line in EXAMPLES.read_text().splitlines()):
        if example["split"] != "eval" or len(rows) >= limit:
            continue
        started = time.time()
        try:
            text, usage = llm_agent.complete(provider, model, SYSTEM, prompt_for(example))
            rows.append({"repo": example["repo"], "diagram": example["diagram"], "seconds": round(time.time() - started, 1),
                         **usage, **score_sketch(text, example["chart"]), "answer": text})
        except Exception as exc:  # noqa: BLE001
            rows.append({"repo": example["repo"], "diagram": example["diagram"], "error": str(exc)[:300]})
        print(json.dumps({k: v for k, v in rows[-1].items() if k != "answer"}), file=sys.stderr, flush=True)
    scored = [r for r in rows if "error" not in r]
    keys = ("parts_recall", "parts_precision", "parts_f1", "arrow_recall", "bad_lines", "input_tokens", "output_tokens", "seconds")
    mean = {k: round(sum(r[k] for r in scored) / len(scored), 3) for k in keys} if scored else {}
    return {"mode": "sketch", "provider": provider, "model": model, "examples": len(rows), "scored": len(scored),
            "mean": mean, "rows": rows}


# Input: argv (list[str] | None)
# Output: int
# Processing: Evaluate the whiteboard AI on the held-out repositories and write the results and a table.
# Changed by: Claude Code
# Date: 2026-11-26
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--provider", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--use-saved-key", action="store_true",
                        help="use the key saved with 'plovane connect' even if the environment has another")
    parser.add_argument("--mode", choices=("build", "sketch"), default="build",
                        help="build: the whiteboard AI builds a real board; sketch: one call, scored offline")
    parser.add_argument("--examples", default=None,
                        help="read examples from this file instead of the harvested set (to compare runs on a fixed set)")
    parser.add_argument("--rescore", action="store_true",
                        help="score the boards the last build run left in the clone cache again, without calling a model")
    args = parser.parse_args(argv)

    from backend.whiteboard import board_ai, llm_agent
    from backend.whiteboard.engine import Workspace
    from backend.whiteboard.ops.project import codegen

    if args.use_saved_key:
        for provider, key in llm_agent.saved_keys().items():
            os.environ[llm_agent.KEY_NAMES[provider]] = key
    llm_agent.load_saved_keys()
    provider, model = board_ai.provider_and_model(args.provider, args.model)
    if args.mode == "sketch":
        report = sketch_mode(provider, model, args.limit)
        out = RESULTS.with_name(f"whiteboard_sketch_{provider}.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=1) + "\n")
        print(json.dumps({"mode": "sketch", "provider": provider, "model": model, **report["mean"], "scored": report["scored"]}))
        return 0
    previous = {r["repo"]: r for r in json.loads(RESULTS.read_text())["rows"]} if args.rescore and RESULTS.exists() else {}
    seen, rows = set(), []
    source = Path(args.examples) if args.examples else EXAMPLES
    for example in (json.loads(line) for line in source.read_text().splitlines()):
        if example["split"] != "eval" or example["repo"] in seen:
            continue
        seen.add(example["repo"])
        if len(rows) >= args.limit:
            break
        if args.rescore:
            root = CACHE / example["repo"].replace("/", "__")
            old = previous.get(example["repo"])
            if not (root / "whiteboard.plo").exists() or not old or "error" in old:
                continue
            kept = {"organise": {"commands": [{"ok": True}] * (old["commands"] - old["failed"]) + [{"ok": False}] * old["failed"],
                                 "usage": {"input_tokens": old["input_tokens"], "output_tokens": old["output_tokens"]},
                                 "status": old.get("status")}, "note": old.get("note")}
            rows.append({"repo": example["repo"], "seconds": old["seconds"], **score(example, Workspace(root), kept)})
            continue
        root = checkout(example)
        if root is None:
            print(f"skip {example['repo']}: could not fetch", file=sys.stderr)
            continue
        sources = sum(1 for p in root.rglob("*") if p.is_file() and ".git" not in p.parts and codegen.language_of(p.name))
        if sources > MAX_SOURCE_FILES:
            print(f"skip {example['repo']}: {sources} source files", file=sys.stderr)
            continue
        started = time.time()
        try:
            ws = Workspace(root)
            result = board_ai.build(ws, provider=args.provider, model=args.model)
            row = {"repo": example["repo"], "seconds": round(time.time() - started, 1), **score(example, ws, result)}
        except Exception as exc:  # noqa: BLE001  (one bad project must not stop the run)
            row = {"repo": example["repo"], "error": f"{type(exc).__name__}: {exc}"[:300]}
        rows.append(row)
        print(json.dumps({k: v for k, v in row.items() if k != "matched"}), file=sys.stderr, flush=True)
    scored = [r for r in rows if "error" not in r]
    keys = ("parts_recall", "parts_precision", "parts_f1", "arrow_recall", "failed", "commands", "duplicates",
            "labelled_arrows", "overlays_on", "long_labels_left", "input_tokens", "output_tokens", "seconds")
    mean = {k: round(sum(r[k] for r in scored) / len(scored), 3) for k in keys} if scored else {}
    report = {"provider": provider, "model": model, "repositories": len(rows), "scored": len(scored),
              "mean": mean, "rows": rows}
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(report, indent=1) + "\n")
    head = "| Repository | Parts F1 | Recall | Precision | Arrows | Failed cmds | Tokens in | Seconds |\n|---|---|---|---|---|---|---|---|\n"
    body = "".join(f"| {r['repo']} | {r['parts_f1']} | {r['parts_recall']} | {r['parts_precision']} | {r['arrow_recall']} | "
                   f"{r['failed']}/{r['commands']} | {r['input_tokens']} | {r['seconds']} |\n" for r in scored)
    errors = "".join(f"| {r['repo']} | error: {r['error'][:80]} |||||||\n" for r in rows if "error" in r)
    total = (f"| **mean** | **{mean.get('parts_f1')}** | {mean.get('parts_recall')} | {mean.get('parts_precision')} | "
             f"{mean.get('arrow_recall')} | {mean.get('failed')}/{mean.get('commands')} | {mean.get('input_tokens')} | "
             f"{mean.get('seconds')} |\n") if mean else ""
    TABLE.write_text(f"# Whiteboard AI eval ({provider} {model})\n\nHeld-out projects scored against their own "
                     f"architecture diagrams (removed from their docs before the build).\n\n{head}{body}{errors}{total}")
    print(json.dumps({"provider": provider, "model": model, **mean, "scored": len(scored)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
