"""Score a whiteboard drawing against the project's code, not against one person's diagram.

Drawings are a matter of taste: two people draw the same project with different
boxes and names, and both can be right. Comparing with the authors' diagram
(``evaluate.score_sketch``) punishes every honest difference. This checker asks
only what the code itself can settle:

* grounded -- does each box name something real (folders or files, or a term the code
  or its config uses, such as "redis" or "stripe")? Invented parts score 0;
* arrows   -- is each arrow backed by the code: does one side's code mention the other
  (an import path, a module or client name)? Drawing too few arrows also costs;
* coverage -- do the boxes reach the main parts of the code (the biggest folders)?
* tidy     -- a readable size (4 to 14 boxes), no duplicates, short names, no broken lines.

``score`` combines them (0..1). The checker is its own test: run on the held-out
projects, the authors' diagrams must clearly beat the same diagrams moved to the
wrong project.

    python -m ml.whiteboard_data.check --answers deepseek=ml/artifacts/whiteboard_sketch_deepseek.json \\
        --answers 14b=predictions-1.1.jsonl

Projects are read from the clone cache that ``evaluate`` fills (``--fetch`` clones the missing ones).
Results go to ``ml/artifacts/whiteboard_check.json``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from ml.whiteboard_data.evaluate import CACHE, SKETCH_ARROW, SKETCH_PART, checkout
from ml.whiteboard_data.harvest import EXAMPLES, ROOT, words

RESULTS = ROOT / "ml" / "artifacts" / "whiteboard_check.json"
WEIGHTS = {"grounded": 0.3, "arrows": 0.3, "coverage": 0.25, "tidy": 0.15}
MAX_FILES = 1500
MAX_FILE_BYTES = 100_000
SKIP_DIRS = {".git", "node_modules", "vendor", "dist", "build", "target", "out", ".next", "__pycache__", ".venv",
             "venv", "site-packages", "third_party", "coverage", ".idea", ".vscode"}
CONFIG_FILES = {"package.json", "requirements.txt", "pyproject.toml", "setup.py", "setup.cfg", "go.mod", "cargo.toml",
                "pom.xml", "build.gradle", "build.gradle.kts", "gemfile", "composer.json", "dockerfile",
                "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml", ".env.example",
                "application.yml", "application.properties", "settings.py", "config.py"}
CONTAINERS = {"src", "lib", "libs", "packages", "apps", "internal", "pkg", "cmd", "services", "modules", "source",
              "main", "java", "com", "org", "app"}
"""Folders that only hold the real parts (src/, packages/, ...): a project's areas are the folders inside them."""
ACTORS = {"user", "users", "browser", "client", "clients", "customer", "customers", "developer", "developers", "admin",
          "admins", "person", "people", "human", "operator", "visitor", "end", "you", "player", "players"}
"""Boxes for the people using the project: not in the code, and never wrong to draw."""
FILLER = {"the", "and", "for", "with", "from", "via", "service", "services", "server", "system", "layer", "module",
          "modules", "component", "components", "manager", "logic", "part", "parts", "box", "external", "internal"}
"""Words that say what kind of thing a box is, not which thing: they never ground a box on their own."""
GENERIC = frozenset("""config src test app json css index env package api main html example tests init components
dockerfile scripts compose toml utils client docker yml layout server tsx models service mjs data lib page pyproject
auth vite requirements setup core model context types services store integration agent txt check eslint dashboard run
web session search pipeline theme postcss cli use docs button frontend backend database db user users ui""".split())
"""Words in the paths of at least a fifth of the 132 held-out projects (measured 2026-11-30), plus a few
everyday ones (frontend, backend, database, ui). A box named only by these ("API", "Config") fits almost any
project, so it earns half the credit of a box with a specific name ("Stripe payments", "Kafka consumer")."""
CJK = re.compile(r"[^\x00-\x7f]{2,}")
IMPORT_LINE = re.compile(r"^[ \t]*(?:import|from|use|using|require|require_relative|include|#include|#import|@import|mod|"
                         r"export[^\n]*?\bfrom)\b[^\n]*$|(?:require|import)\(\s*['\"][^'\"]+['\"]\s*\)", re.MULTILINE)
GO_IMPORTS = re.compile(r"^import\s*\(([^)]*)\)", re.MULTILINE)
"""Lines that load other code (import, from .. import, require(), use, #include, Go import blocks): an arrow backed by one is a real dependency."""
ARROW_CREDIT = {"import": 1.0, "import_generic": 0.6, "mention": 0.7, "mention_generic": 0.3, "outside": 0.4}
"""What an arrow earns by its best evidence: an import line naming the other side (specific or generic word), the
code only mentioning it, or two real things outside the code (a database and a queue)."""
MAX_ARROWS_PER_BOX = 2.0
"""More arrows than twice the boxes is a hairball, not an architecture: the arrows score shrinks in proportion beyond it."""


# Input: root (Path)
# Output: dict[str, Any]
# Processing: What the checker knows about a project: the words of each source and config file (camel-case split, lower-cased), of its import lines and of its path, the files' text (for names in Chinese and other scripts without spaces), and the words of its docs. Skipped folders (node_modules, .git) are never walked.
# Changed by: Claude Code
# Date: 2026-12-25
def facts(root: Path) -> dict[str, Any]:
    from backend.whiteboard.codegen import language_of

    files: dict[str, set[str]] = {}
    texts: dict[str, str] = {}
    imports: dict[str, set[str]] = {}
    docs: list[str] = []
    found = []
    for folder, dirs, names in os.walk(root):  # skipped folders (node_modules, .git) are never entered
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        found.extend(Path(folder) / n for n in names if not n.startswith(".") or n == ".env.example")
    for path in sorted(found, key=lambda p: (len(p.parts), str(p))):
        rel = path.relative_to(root)
        if not path.is_file():
            continue
        name = path.name.lower()
        is_doc = name.endswith((".md", ".mdx", ".rst"))
        if not (is_doc or language_of(name) or name in CONFIG_FILES or name.startswith("requirements")):
            continue
        try:
            text = path.read_bytes()[:MAX_FILE_BYTES].decode("utf-8", errors="replace")
        except OSError:
            continue
        if is_doc:
            docs.append(text)
        elif len(files) < MAX_FILES:
            files[rel.as_posix()] = words(text)
            texts[rel.as_posix()] = text.lower() if not text.isascii() else ""
            loads = " ".join(m.group(0) for m in IMPORT_LINE.finditer(text)) + " " + " ".join(GO_IMPORTS.findall(text))
            imports[rel.as_posix()] = words(loads) | set(CJK.findall(loads.lower()))
    doc_text = "\n".join(docs)
    return {"files": files, "texts": texts, "imports": imports, "code": set().union(*files.values()) if files else set(),
            "paths": {p: words(p) | set(CJK.findall(p.lower())) for p in files},
            "docs": words(doc_text), "doc_text": doc_text.lower()}


# Input: name (str)
# Output: list[str]
# Processing: The words of a box name that can identify it (filler like "service" dropped, unless the name is nothing else, as in "modules/"; runs of Chinese or other non-Latin script kept whole).
# Changed by: Claude Code
# Date: 2026-11-30
def terms(name: str) -> list[str]:
    found = {w for w in words(name) if w not in FILLER} | set(CJK.findall(name.lower()))
    return sorted(found or words(name))


# Input: name (str)
# Output: bool
# Processing: Whether a box stands for the people using the project (User, Browser, Client).
# Changed by: Claude Code
# Date: 2026-11-30
def is_actor(name: str) -> bool:
    found = terms(name)
    return bool(found) and all(t in ACTORS for t in found)


# Input: term (str), token (str)
# Output: bool
# Processing: Whether a box word names a path word: the same word, or one the start of the other with at least four letters in common (auth / authentication, user / users).
# Changed by: Claude Code
# Date: 2026-11-30
def same_word(term: str, token: str) -> bool:
    if term == token:
        return True
    short, long = sorted((term, token), key=len)
    return len(short) >= 4 and long.startswith(short)


# Input: term (str), tokens (set[str]), text (str)
# Output: bool
# Processing: Whether a word is used: a whole word of the code (or its plural or singular), or, for Chinese and other scripts without spaces, anywhere in the text.
# Changed by: Claude Code
# Date: 2026-11-30
def used(term: str, tokens: set[str], text: str = "") -> bool:
    if not term.isascii():
        return term in text
    return (term in tokens or term + "s" in tokens or term + "es" in tokens
            or (term.endswith("s") and term[:-1] in tokens))


# Input: name (str), known (dict[str, Any])
# Output: tuple[set[str], float, bool]
# Processing: The files a box stands for (any of its words in their path); how well its name is grounded -- the share of its words the project uses (in a path or the code: full; in the docs only: half), generic words weighing half, and halved again when no specific word is used; and whether a specific word is used in the code.
# Changed by: Claude Code
# Date: 2026-11-30
def ground(name: str, known: dict[str, Any]) -> tuple[set[str], float, bool]:
    found = terms(name)
    if is_actor(name):
        return set(), 1.0, True
    files: set[str] = set()
    earned = total = 0.0
    specific = False
    code_text = None
    for term in found:
        weight = 0.5 if term in GENERIC else 1.0
        total += weight
        hit = {p for p, tokens in known["paths"].items() if any(same_word(term, k) for k in tokens)}
        if not hit and not term.isascii():
            code_text = code_text if code_text is not None else "\n".join(known["texts"].values())
        if hit or used(term, known["code"], code_text or ""):
            strength = 1.0
            specific = specific or weight == 1.0
        elif used(term, known["docs"], known["doc_text"]):
            strength = 0.5
        else:
            strength = 0.0
        files |= hit
        earned += weight * strength
    # A name made only of generic words ("API", "Auth service") fits almost any project: half credit.
    return files, (earned / total if total else 0.0) * (1.0 if specific else 0.5), specific


# Input: text (str)
# Output: tuple[list[str], list[tuple[str, str]], int]
# Processing: The box names, arrows and broken lines of a /sketch answer.
# Changed by: Claude Code
# Date: 2026-11-30
def parse(text: str) -> tuple[list[str], list[tuple[str, str]], int]:
    names: dict[str, str] = {}
    arrows: list[tuple[str, str]] = []
    bad = 0
    for line in text.splitlines():
        if not line.strip() or line.strip().startswith("```"):
            continue
        part, arrow = SKETCH_PART.match(line), SKETCH_ARROW.match(line)
        if part:
            names.setdefault(part.group(2).lower(), part.group(2))
        elif arrow:
            for name in arrow.groups():
                names.setdefault(name.lower(), name)
            arrows.append((arrow.group(1).lower(), arrow.group(2).lower()))
        else:
            bad += 1
    return list(names.values()), arrows, bad


# Input: path (str)
# Output: str | None
# Processing: The area of the code a file belongs to: its first folder below holders like src/ or packages/; None for files at the top.
# Changed by: Claude Code
# Date: 2026-11-30
def area_of(path: str) -> str | None:
    folders = path.split("/")[:-1]
    for i, folder in enumerate(folders):
        if folder.lower() not in CONTAINERS:
            return "/".join(folders[:i + 1])
    return None


# Input: text (str), known (dict[str, Any])
# Output: dict[str, Any]
# Processing: Score one /sketch answer against a project's code: grounded boxes, arrows the code backs (an import line most, a mention less; repeats once; shrunk past two arrows per box), coverage of its biggest areas, tidiness, and the weighted total.
# Changed by: Claude Code
# Date: 2026-12-25
def check(text: str, known: dict[str, Any]) -> dict[str, Any]:
    names, arrows, bad = parse(text)
    if not names:
        return {"score": 0.0, "grounded": 0.0, "arrows": 0.0, "coverage": 0.0, "tidy": 0.0, "parts": 0, "arrow_count": 0,
                "imported_arrows": 0, "invented": [], "unbacked": []}
    grounded = {n.lower(): ground(n, known) for n in names}
    files = {key: g[0] for key, g in grounded.items()}

    # Arrows: one side's own code loads (imports) or mentions the other. Files both boxes claim say nothing about the link.
    credit, counted, unbacked, imported = 0.0, 0, [], 0
    for a, b in dict.fromkeys(arrows):  # the same arrow drawn twice counts once
        if a == b or is_actor(a) or is_actor(b):
            continue
        counted += 1
        own_a, own_b = files[a] - files[b], files[b] - files[a]
        loads = [t for t in terms(b) if any(used(t, known.get("imports", {}).get(f, set())) for f in own_a)]
        loads += [t for t in terms(a) if any(used(t, known.get("imports", {}).get(f, set())) for f in own_b)]
        backing = [t for t in terms(b) if any(used(t, known["files"][f], known["texts"][f]) for f in own_a)]
        backing += [t for t in terms(a) if any(used(t, known["files"][f], known["texts"][f]) for f in own_b)]
        if any(t not in GENERIC for t in loads):
            credit += ARROW_CREDIT["import"]  # an import names the other side: a real dependency
            imported += 1
        elif loads:
            credit += ARROW_CREDIT["import_generic"]
        elif any(t not in GENERIC for t in backing):
            credit += ARROW_CREDIT["mention"]  # the code mentions it, but not on an import line
        elif backing:
            credit += ARROW_CREDIT["mention_generic"]  # only a generic word links them ("api", "data"): found in almost any code
        elif not own_a and not own_b and grounded[a][1] == 1.0 and grounded[b][1] == 1.0:
            credit += ARROW_CREDIT["outside"]  # two real things outside the code (a database and a queue): plausible, not shown
        else:
            unbacked.append(f"{a} -> {b}")
    things = sum(not is_actor(n) for n in names)
    wanted = max(counted, min(things - 1, 8), 1)
    # Arrows between everything are not an architecture: beyond twice the boxes the score shrinks in proportion.
    dense = min(1.0, MAX_ARROWS_PER_BOX * max(things, 1) / counted) if counted else 1.0

    # Coverage: the biggest areas of the code (by files), weighted by size.
    sizes: dict[str, int] = {}
    for path in known["files"]:
        area = area_of(path)
        if area:
            sizes[area] = sizes.get(area, 0) + 1
    top = sorted(sizes.items(), key=lambda kv: -kv[1])[:8]
    claimed = set().union(*files.values())
    named = set().union(*(g[0] for g in grounded.values() if g[2]))
    if len(top) >= 2:
        total = sum(n for _, n in top)
        # An area reached by a specifically named box counts in full; by generic names only, half.
        coverage = sum(n * (1.0 if any(p.startswith(area + "/") for p in named) else 0.5)
                       for area, n in top if any(p.startswith(area + "/") for p in claimed)) / total
    else:
        coverage = 1.0 if claimed or any(g[1] == 1.0 for g in grounded.values()) else 0.0

    count = len(names)
    size = 1.0 if 4 <= count <= 14 else max(0.0, 1 - 0.15 * (4 - count if count < 4 else count - 14))
    lowered = [n.lower().strip() for n in names]
    long_share = sum(len(n) > 32 or len(n.split()) > 5 for n in names) / count
    lines = count + len(arrows) + bad
    tidy = (size + (1 - (len(lowered) - len(set(lowered))) / count) + (1 - long_share) + (1 - bad / max(lines, 1))) / 4

    parts = {"grounded": sum(g[1] for g in grounded.values()) / count, "arrows": credit / wanted * dense,
             "coverage": coverage, "tidy": tidy}
    return {"score": round(sum(WEIGHTS[k] * v for k, v in parts.items()), 3),
            **{k: round(v, 3) for k, v in parts.items()}, "parts": count, "arrow_count": len(set(arrows)),
            "imported_arrows": imported,
            "invented": [n for n in names if grounded[n.lower()][1] == 0.0], "unbacked": unbacked[:6]}


# Input: chart (dict[str, Any])
# Output: str
# Processing: The authors' diagram written as /sketch lines, so it can be checked like a model's answer.
# Changed by: Claude Code
# Date: 2026-11-30
def chart_sketch(chart: dict[str, Any]) -> str:
    nodes = chart["nodes"]
    label = {nid: n["label"].replace('"', "'") for nid, n in nodes.items()}
    lines = [f'service "{name}"' for name in label.values()]
    lines += [f'"{label[e["from"]]}" -> "{label[e["to"]]}"' for e in chart["edges"]
              if e["from"] in label and e["to"] in label]
    return "\n".join(lines)


# Input: path (Path)
# Output: dict[tuple[str, int], str]
# Processing: A model's answers keyed by (repository, diagram), from a training run's predictions file (JSON lines) or a sketch-mode eval report (JSON with rows).
# Changed by: Claude Code
# Date: 2026-11-30
def load_answers(path: Path) -> dict[tuple[str, int], str]:
    text = path.read_text()
    rows = json.loads(text)["rows"] if path.suffix == ".json" else [json.loads(line) for line in text.splitlines() if line]
    return {(r["repo"], r.get("diagram", 0)): r["answer"] for r in rows if "answer" in r}


# Input: values (list[dict[str, Any]])
# Output: dict[str, float]
# Processing: The mean of each score over the checked answers.
# Changed by: Claude Code
# Date: 2026-11-30
def mean(values: list[dict[str, Any]]) -> dict[str, float]:
    keys = ("score", "grounded", "arrows", "coverage", "tidy", "parts")
    return {k: round(sum(v[k] for v in values) / len(values), 3) for k in keys} if values else {}


# Input: argv (list[str] | None)
# Output: int
# Processing: Check every model's answers on the held-out projects, with the authors' diagrams and the same diagrams on the wrong project as the yardsticks; print and save the means.
# Changed by: Claude Code
# Date: 2026-11-30
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--answers", action="append", default=[], metavar="NAME=PATH",
                        help="a model's answers (predictions .jsonl or sketch-mode .json); repeat for several models")
    parser.add_argument("--fetch", action="store_true", help="clone projects missing from the cache")
    parser.add_argument("--limit", type=int, default=10_000)
    args = parser.parse_args(argv)

    models = {name: load_answers(Path(path)) for name, path in (a.split("=", 1) for a in args.answers)}
    examples = [e for e in (json.loads(line) for line in EXAMPLES.read_text().splitlines()) if e["split"] == "eval"]
    repos = sorted({e["repo"] for e in examples})[:args.limit]
    # The wrong-project control: each project's diagram is checked against the next project's code.
    shifted = {repo: repos[(i + 1) % len(repos)] for i, repo in enumerate(repos)}
    rows, known_by_repo = [], {}
    for repo in repos:
        root = CACHE / repo.replace("/", "__")
        if not (root / ".git").is_dir():
            if not args.fetch or checkout(next(e for e in examples if e["repo"] == repo)) is None:
                continue
        known_by_repo[repo] = facts(root)
    for example in examples:
        repo, key = example["repo"], (example["repo"], example["diagram"])
        if repo not in known_by_repo or shifted[repo] not in known_by_repo:
            continue
        reference = chart_sketch(example["chart"])
        row = {"repo": repo, "diagram": example["diagram"],
               "authors": check(reference, known_by_repo[repo]),
               "authors_wrong_project": check(reference, known_by_repo[shifted[repo]])}
        for name, answers in models.items():
            if key in answers:
                row[name] = check(answers[key], known_by_repo[repo])
        rows.append(row)
        print(json.dumps({"repo": repo, **{k: v["score"] for k, v in row.items() if isinstance(v, dict)}}),
              file=sys.stderr, flush=True)
    names = ["authors", "authors_wrong_project", *models]
    # Means over the diagrams every model answered, so the columns compare like with like.
    common = [r for r in rows if all(n in r for n in names)]
    summary = {n: mean([r[n] for r in common]) for n in names}
    report = {"projects": len(known_by_repo), "diagrams": len(common), "weights": WEIGHTS, "mean": summary, "rows": rows}
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps({"projects": len(known_by_repo), "diagrams": len(common), "mean": summary}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
