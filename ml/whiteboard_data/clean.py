"""Audit and clean whiteboard training examples so the model learns from good "parts" diagrams only.

    python -m ml.whiteboard_data.clean                         # ml/data/whiteboard_examples.jsonl -> --out
    python -m ml.whiteboard_data.clean --input ml/data/whiteboard_sft_eval.jsonl --split eval --out DIR

Reads harvested examples (``whiteboard_examples.jsonl``: tree, readme, chart, split) or chat rows
(``whiteboard_sft_*.jsonl``: messages; give ``--split``). Deterministic: the same input always gives the
same output. Never moves an example between splits: each split is cleaned on its own and written to its
own files, so the old eval and the cleaned eval can both be scored.

For each split it writes, into ``--out``:
  {split}_kept.jsonl      examples kept, target rewritten with normalised labels (``target_raw`` keeps the old one)
  {split}_dropped.jsonl   examples dropped, each with ``drop_reasons`` (first one decides) and ``problems``
  sft_{split}.jsonl       kept examples in prepare.py's chat format, ready for training / scoring
and ``report.json`` with counts per problem and per split.

Label normaliser: strips emoji, Font Awesome icons, HTML tags and entities, markdown, double quotes and
literal ``\\n``; keeps the name before a detail separator (``\\n``, `` · ``, `` • ``, `` | ``, `` — ``);
drops a trailing parenthetical from a long label; cuts what is still too long at a word boundary.
Arrows follow their nodes' new labels; two nodes that end up with the same label make arrows ambiguous
in /sketch (which names nodes by label), so such an example is dropped.

Drop reasons, in the order they are checked:
  duplicate_label     two boxes share a label, so arrows cannot say which one they mean
  dangling_arrow      an arrow names a box that is not drawn and cannot be repaired
  too_few_nodes / too_many_nodes   outside 3..30 boxes after cleaning
  process             most boxes are steps (numbered, questions, verbs, start/end), not parts
  non_english         a quarter or more of the boxes are in a non-Latin script
  description_boxes   a third or more of the labels are paragraphs (over 80 characters before their name is
                      picked out): boxes of prose, not named parts
  no_arrows / isolated_majority    no arrows, or more than half the boxes join nothing
  ungrounded          under half the boxes share a word with the prompt the model sees (trimmed tree + README)
  too_long            prompt + answer over --max-length tokens (the answer would be cut off)
  leak_eval_copy      a train example duplicating an eval example (fork, template, same diagram)
  duplicate           a later copy of an example in the same split
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "ml" / "data" / "whiteboard_examples.jsonl"
OUT = ROOT / "ml" / "data" / "whiteboard_clean"
MAX_LENGTH = 5120  # train_whiteboard_lora.py / prefer_whiteboard.py --max-length
DPO_PROMPT = MAX_LENGTH - 800  # prefer_whiteboard.py max_prompt_length
MAX_LABEL = 40
MAX_EDGE_LABEL = 30
MIN_NODES, MAX_NODES = 3, 30
MIN_GROUNDED = 0.5
NEAR_DUP = 0.8  # label-set Jaccard for the same diagram
FORK_DUP = 0.8  # README shingle and tree Jaccard for a fork or template copy

EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D\u20E3]")
FA_ICON = re.compile(r"\bfa[bsr]?:fa-[\w-]+|\bfa-[\w-]+")
HTML_BREAK = re.compile(r"<\s*br\s*/?\s*>|</?\s*(?:p|div|li)\b[^>]*>", re.IGNORECASE)
HTML_TAG = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>")
HTML_ENTITY = re.compile(r"&(?:[a-zA-Z]+|#\d+|#x[0-9a-fA-F]+);|#quot;|#\d+;")
MARKDOWN = re.compile(r"\*\*|__|~~|`|^#+\s*|^\s*[-*+]\s+|\[([^\]]*)\]\([^)]*\)")
SEPARATOR = re.compile(r"\\n|\n|\s+[·•|—–]\s+|\s*[·•]\s*")
PAREN = re.compile(r"\s*[\(\[][^()\[\]]*[\)\]]\s*$")
NODE_LINE = re.compile(r'^(service|database|queue|external) "(.*)"$')
ARROW_LINE = re.compile(r'^"(.*?)" -> "(.*?)"(?: "(.*)")?$')
STEP_START = re.compile(r"^\s*(?:\d+[\.\):]|step\s*\d|phase\s*\d|stage\s*\d)", re.IGNORECASE)
STEP_WORDS = {"start", "end", "begin", "finish", "done", "stop", "yes", "no", "success", "failure", "fail", "error"}
VERBS = {
    "add", "analyze", "analyse", "apply", "ask", "build", "calculate", "call", "calls", "check", "checks", "clean",
    "click", "clicks", "collect", "compare", "compute", "convert", "create", "creates", "decide", "delete", "deploy",
    "deploys", "detect", "download", "evaluate", "evolve", "extract", "fetch", "fetches", "filter", "find", "generate",
    "generates", "get", "handle", "install", "load", "loads", "login", "log", "merge", "open", "parse", "parses",
    "process", "push", "read", "reads", "receive", "receives", "redirect", "register", "remove", "render", "request",
    "retry", "return", "returns", "review", "run", "runs", "save", "saves", "scan", "select", "send", "sends", "set",
    "show", "split", "submit", "submits", "train", "transform", "update", "updates", "upload", "uploads", "validate",
    "validates", "verify", "wait", "write", "writes",
}
GENERIC = {"the", "and", "for", "with", "from", "api", "app", "data", "service", "server", "user", "users", "client",
           "system", "layer", "module", "core", "main", "src", "lib", "web", "file", "files", "new", "via"}
SKETCH_KIND = {"service": "service", "step": "service", "database": "database", "queue": "queue", "external": "external"}


# Input: text (str)
# Output: set[str]
# Processing: Lowercase words of a name or path, whole and camel-case pieces, longer than two letters (as harvest.words).
# Changed by: Claude Code
# Date: 2026-12-25
def words(text: str) -> set[str]:
    found: set[str] = set()
    for token in re.split(r"[^A-Za-z0-9]+", text):
        found.add(token.lower())
        found.update(re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", token).lower().split())
    return {w for w in found if len(w) > 2}


# Input: raw (str), limit (int)
# Output: tuple[str, set[str]]
# Processing: A plain label (no emoji, icons, HTML, markdown, quotes; name before a detail separator; cut to limit) and the fixes made.
# Changed by: Claude Code
# Date: 2026-12-25
def normalise_label(raw: str, limit: int = MAX_LABEL) -> tuple[str, set[str]]:
    fixes: set[str] = set()
    text = unicodedata.normalize("NFKC", raw or "")
    for name, pattern, repl in (("emoji", EMOJI, ""), ("icon", FA_ICON, ""), ("html", HTML_BREAK, " \\n "), ("html", HTML_TAG, ""),
                                ("html", HTML_ENTITY, " "), ("markdown", MARKDOWN, r"\1")):
        new = pattern.sub(repl, text)
        if new != text:
            fixes.add(name)
            text = new
    if '"' in text:
        fixes.add("quote")
        text = text.replace('"', "")
    parts = [" ".join(p.split()) for p in SEPARATOR.split(text)]
    parts = [p for p in parts if p.strip(" -:,;.")]
    if len(parts) > 1 and re.fullmatch(r"\W*\d{1,2}\W*|\W+", parts[0]):  # "0 · Orient": a step number, not a name
        parts[:2] = [f'{parts[0].strip(" .):")}. {parts[1]}' if any(c.isdigit() for c in parts[0]) else parts[1]]
    if len(parts) > 1:
        fixes.add("detail")
    text = parts[0].strip(" -:,;") if parts else ""
    if len(text) > 24 and PAREN.search(text) and PAREN.sub("", text).strip():
        fixes.add("paren")
        text = PAREN.sub("", text).strip()
    if len(text) > limit:
        fixes.add("truncated")
        cut = text[:limit + 1].rsplit(" ", 1)[0] if " " in text[:limit + 1] else text[:limit]
        text = cut.rstrip(" -:,;(/&")
    return " ".join(text.split()), fixes


# Input: label (str)
# Output: bool
# Processing: Whether a box label reads as a process step (numbered, a question, a verb first, start/end) rather than a part.
# Changed by: Claude Code
# Date: 2026-12-25
def is_step(label: str) -> bool:
    text = label.strip()
    first = text.split()[0].lower().strip(".:,") if text.split() else ""
    return bool(STEP_START.match(text)) or text.endswith("?") or text.lower() in STEP_WORDS or (
        first in VERBS and len(text.split()) > 1)


# Input: label (str)
# Output: bool
# Processing: Whether most letters of a label are outside the Latin script (Chinese, Korean, Cyrillic...).
# Changed by: Claude Code
# Date: 2026-12-25
def non_latin(label: str) -> bool:
    letters = [c for c in label if c.isalpha()]
    foreign = sum("LATIN" not in unicodedata.name(c, "") for c in letters)
    return bool(letters) and foreign * 2 > len(letters)


# Input: user (str)
# Output: tuple[list[str], str]
# Processing: The file list and README text inside a draw prompt (board_ai.draw_prompt's layout).
# Changed by: Claude Code
# Date: 2026-12-25
def split_prompt(user: str) -> tuple[list[str], str]:
    files = re.search(r"\nFiles:\n(.*?)\n\nREADME:\n", user, re.S)
    readme = re.search(r"\n\nREADME:\n(.*?)\n\nDraw the architecture\.$", user, re.S)
    return (files.group(1).splitlines() if files else []), (readme.group(1) if readme else "")


# Input: row (dict[str, Any]), split (str | None)
# Output: dict[str, Any]
# Processing: One example in a common shape: repo, diagram, split, tree, readme, nodes {id: {label, kind}}, edges, dangling count.
# Changed by: Claude Code
# Date: 2026-12-25
def to_record(row: dict[str, Any], split: str | None = None) -> dict[str, Any]:
    if "chart" in row:
        from backend.whiteboard.mermaid import kind_of
        chart = row["chart"]
        nodes = {nid: {"label": n.get("label") or "", "kind": SKETCH_KIND[kind_of(n)], "id": nid}
                 for nid, n in chart["nodes"].items()}
        edges = [(e["from"], e["to"], e.get("label") or "") for e in chart["edges"]]
        tree, readme = row.get("tree") or [], row.get("readme") or ""
        dup_lines = 0
    else:
        nodes, edges, dup_lines = {}, [], 0
        for line in row["messages"][2]["content"].splitlines():
            node, arrow = NODE_LINE.match(line), ARROW_LINE.match(line)
            if node:
                dup_lines += node.group(2) in nodes
                nodes[node.group(2)] = {"label": node.group(2), "kind": node.group(1), "id": node.group(2)}
            elif arrow:
                edges.append((arrow.group(1), arrow.group(2), arrow.group(3) or ""))
        tree, readme = split_prompt(row["messages"][1]["content"])
    dangling = sum(a not in nodes or b not in nodes for a, b, _ in edges)
    return {"row": row, "repo": row["repo"], "diagram": row.get("diagram"), "split": row.get("split") or split or "train",
            "stars": row.get("stars", 0), "tree": tree, "readme": readme, "nodes": nodes,
            "edges": [e for e in edges if e[0] in nodes and e[1] in nodes], "dangling": dangling, "dup_lines": dup_lines}


# Input: record (dict[str, Any])
# Output: tuple[list[str], list[str], Counter]
# Processing: Normalise labels in place and list problems: fatal ones (drop reasons, in check order) and the rest, plus label-fix counts.
# Changed by: Claude Code
# Date: 2026-12-25
def inspect(record: dict[str, Any]) -> tuple[list[str], list[str], Counter]:
    fatal, notes, fixes = [], [], Counter()
    nodes, raw_labels = record["nodes"], {}
    for nid, node in list(nodes.items()):
        raw_labels[nid] = node["label"]
        label, done = normalise_label(node["label"])
        fixes.update(done)
        if not label:  # emoji-only or empty: an id like "Redis" still names the part, "A" or "n1" does not
            fixes["empty"] += 1
            idl, _ = normalise_label(re.sub(r"[_-]+", " ", str(node.get("id") or "")))
            label = idl if len(idl) > 2 and not re.fullmatch(r"[A-Za-z]{0,2}\d*", idl) and idl != raw_labels[nid] else ""
        if not label:
            del nodes[nid]
            continue
        node["label"] = label
    edges, dropped_edges = [], 0
    for a, b, text in record["edges"]:
        if a not in nodes or b not in nodes:
            dropped_edges += 1
            continue
        label, done = normalise_label(text, MAX_EDGE_LABEL)
        if "truncated" in done or "detail" in done and len(label.split()) > 4:
            fixes["edge_label_dropped"] += 1
            label = ""
        if nodes[a]["label"] != nodes[b]["label"] and (a, b, label) not in edges:
            edges.append((a, b, label))
    record["edges"] = edges
    if dropped_edges:
        notes.append("arrow_to_removed_box")
    labels = [n["label"] for n in nodes.values()]
    if record["dup_lines"] or len(set(map(str.lower, labels))) < len(labels):
        fatal.append("duplicate_label")
    if record["dangling"]:
        fatal.append("dangling_arrow")
    if len(labels) < MIN_NODES:
        fatal.append("too_few_nodes")
    if len(labels) > MAX_NODES:
        fatal.append("too_many_nodes")
    if labels and sum(map(is_step, labels)) * 2 >= len(labels):
        fatal.append("process")
    if labels and sum(map(non_latin, labels)) * 4 >= len(labels):
        fatal.append("non_english")
    cut = sum(len(normalise_label(raw_labels[nid], 10 ** 6)[0]) > 2 * MAX_LABEL for nid in nodes)
    if labels and cut * 3 >= len(labels):
        fatal.append("description_boxes")
    used = {a for a, _, _ in edges} | {b for _, b, _ in edges}
    isolated = [nid for nid in nodes if nid not in used]
    if not edges:
        fatal.append("no_arrows")
    elif len(isolated) * 2 > len(nodes):
        fatal.append("isolated_majority")
    elif isolated:
        notes.append("isolated_node")
    known = words(messages_for(record)[1]["content"])  # what the model sees: the trimmed tree and README
    grounded = [bool((words(lab) - GENERIC) & known) or bool(words(lab) & known and not words(lab) - GENERIC)
                for lab in labels]
    record["grounded"] = round(sum(grounded) / max(len(grounded), 1), 2)
    if labels and record["grounded"] < MIN_GROUNDED:
        fatal.append("ungrounded")
    elif not all(grounded):
        notes.append("ungrounded_node")
    return fatal, notes, fixes


# Input: record (dict[str, Any])
# Output: str
# Processing: The cleaned /sketch answer: one line per box, then one per arrow, labels already normalised.
# Changed by: Claude Code
# Date: 2026-12-25
def sketch(record: dict[str, Any]) -> str:
    nodes = record["nodes"]
    lines = [f'{n["kind"]} "{n["label"]}"' for n in nodes.values()]
    lines += [f'"{nodes[a]["label"]}" -> "{nodes[b]["label"]}"' + (f' "{t}"' if t else "") for a, b, t in record["edges"]]
    return "\n".join(lines)


# Input: record (dict[str, Any])
# Output: list[dict[str, str]]
# Processing: The chat messages prepare.py would write for this example, with the cleaned answer.
# Changed by: Claude Code
# Date: 2026-12-25
def messages_for(record: dict[str, Any]) -> list[dict[str, str]]:
    row = record["row"]
    if "messages" in row:
        system, user = row["messages"][0]["content"], row["messages"][1]["content"]
    else:
        from backend.whiteboard.board_ai import DRAW_SYSTEM, draw_prompt
        system, user = DRAW_SYSTEM, draw_prompt(row["repo"], row.get("tree") or [], row.get("readme") or "")
    return [{"role": "system", "content": system}, {"role": "user", "content": user},
            {"role": "assistant", "content": sketch(record)}]


# Input: none
# Output: Callable[[str], int]
# Processing: A token counter for Qwen2.5 (the local Qwen2.5-Coder tokenizer, same vocabulary as the 14B); a char estimate without it.
# Changed by: Claude Code
# Date: 2026-12-25
def token_counter() -> Callable[[str], int]:
    try:
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer
        for name in ("Qwen/Qwen2.5-Coder-14B-Instruct", "Qwen/Qwen2.5-Coder-7B-Instruct"):
            try:
                tok = Tokenizer.from_file(hf_hub_download(name, "tokenizer.json", local_files_only=True))
                return lambda text: len(tok.encode(text, add_special_tokens=False).ids)
            except Exception:  # noqa: BLE001 - not cached: try the next one
                continue
    except ImportError:
        pass
    from backend.whiteboard.board_ai import char_cost
    return lambda text: (sum(map(char_cost, text)) + 2) // 3


# Input: messages (list[dict[str, str]]), count (Callable[[str], int])
# Output: tuple[int, int]
# Processing: Tokens of the whole chat and of the prompt alone, in Qwen2.5's ChatML template.
# Changed by: Claude Code
# Date: 2026-12-25
def chat_tokens(messages: list[dict[str, str]], count: Callable[[str], int]) -> tuple[int, int]:
    turns = [f"<|im_start|>{m['role']}\n{m['content']}<|im_end|>\n" for m in messages]
    prompt = count("".join(turns[:2]) + "<|im_start|>assistant\n")  # matches apply_chat_template exactly on Qwen2.5
    return prompt + count(messages[2]["content"] + "<|im_end|>\n"), prompt


# Input: text (str)
# Output: set[int]
# Processing: Hashed 8-word shingles of a README, for spotting forks and template copies.
# Changed by: Claude Code
# Date: 2026-12-25
def shingles(text: str) -> set[int]:
    tokens = re.findall(r"\w+", text.lower())
    return {int(hashlib.md5(" ".join(tokens[i:i + 8]).encode()).hexdigest()[:12], 16) for i in range(len(tokens) - 7)}


# Input: a (set), b (set)
# Output: float
# Processing: Jaccard similarity of two sets (0 when both are empty).
# Changed by: Claude Code
# Date: 2026-12-25
def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a or b else 0.0


# Input: records (list[dict[str, Any]])
# Output: dict[int, tuple[str, str]]
# Processing: Duplicates to drop, by record index: train copies of eval examples (leak) and later copies within a split.
# Changed by: Claude Code
# Date: 2026-12-25
def duplicates(records: list[dict[str, Any]]) -> dict[int, tuple[str, str]]:
    labels = [frozenset(n["label"].lower() for n in r["nodes"].values()) for r in records]
    repos = sorted({r["repo"] for r in records})
    first = {r["repo"]: r for r in records}
    shing = {repo: shingles(first[repo]["readme"]) for repo in repos}
    trees = {repo: set(first[repo]["tree"]) for repo in repos}
    forks = {(a, b) for i, a in enumerate(repos) for b in repos[i + 1:]
             if jaccard(shing[a], shing[b]) >= FORK_DUP and jaccard(trees[a], trees[b]) >= FORK_DUP}
    # keep order: eval before train, then more stars, then name, so the kept copy never depends on file order
    order = sorted(range(len(records)), key=lambda i: (records[i]["split"] != "eval", -(records[i]["stars"] or 0),
                                                       records[i]["repo"].lower(), records[i]["diagram"] or 0))
    drop: dict[int, tuple[str, str]] = {}
    kept: list[int] = []
    for i in order:
        r = records[i]
        for j in kept:
            k = records[j]
            pair = tuple(sorted((r["repo"], k["repo"])))
            same_diagram = len(labels[i] & labels[j]) >= 3 and jaccard(labels[i], labels[j]) >= NEAR_DUP
            fork = pair in forks and (same_diagram or r["diagram"] == k["diagram"])
            if same_diagram or fork:
                why = "leak_eval_copy" if r["split"] == "train" and k["split"] == "eval" else "duplicate"
                drop[i] = (why, f'{k["repo"]}#{k["diagram"]} ({k["split"]})' + (" fork" if pair in forks else ""))
                break
        else:
            kept.append(i)
    return drop


# Input: path (Path), split (str | None)
# Output: list[dict[str, Any]]
# Processing: The rows of a jsonl file as common records (split from the row, else the one given).
# Changed by: Claude Code
# Date: 2026-12-25
def load(path: Path, split: str | None = None) -> list[dict[str, Any]]:
    return [to_record(json.loads(line), split) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# Input: records (list[dict[str, Any]]), max_length (int), count (Callable[[str], int] | None)
# Output: tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]
# Processing: Clean every record (labels, checks, length, duplicates); returns kept rows, dropped rows and the counts.
# Changed by: Claude Code
# Date: 2026-12-25
def clean(records: list[dict[str, Any]], max_length: int = MAX_LENGTH,
          count: Callable[[str], int] | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    count = count or token_counter()
    stats: dict[str, Any] = {"problems": Counter(), "label_fixes": Counter(), "drop_reason": Counter(),
                             "splits": Counter(), "kept": Counter(), "dropped": Counter(), "tokens_max": 0}
    for r in records:
        fatal, notes, fixes = inspect(r)
        r["messages"] = messages_for(r)
        total, prompt = chat_tokens(r["messages"], count)
        r["tokens"], stats["tokens_max"] = total, max(stats["tokens_max"], total)
        if total > max_length:
            fatal.append("too_long")
        elif prompt > max_length - 800:
            notes.append("dpo_prompt_cut")
        r["fatal"], r["notes"] = fatal, notes
        stats["label_fixes"].update(fixes)
    for i, (why, other) in duplicates(records).items():
        records[i]["fatal"].append(why)
        records[i]["duplicate_of"] = other
    kept, dropped = [], []
    for r in records:
        stats["splits"][r["split"]] += 1
        stats["problems"].update(set(r["fatal"] + r["notes"]))
        row = {**r["row"], "split": r["split"], "target_raw": r["row"].get("target"), "target": sketch(r),
               "tokens": r["tokens"], "grounded": r.get("grounded"), "problems": r["notes"], "messages": r["messages"]}
        if r["fatal"]:
            row["drop_reasons"] = r["fatal"]
            if "duplicate_of" in r:
                row["duplicate_of"] = r["duplicate_of"]
            stats["drop_reason"][f'{r["split"]}:{r["fatal"][0]}'] += 1
            stats["dropped"][r["split"]] += 1
            dropped.append(row)
        else:
            stats["kept"][r["split"]] += 1
            kept.append(row)
    return kept, dropped, stats


# Input: kept (list[dict[str, Any]]), dropped (list[dict[str, Any]]), stats (dict[str, Any])
# Output: tuple[list[dict[str, Any]], list[dict[str, Any]]]
# Processing: Keep one diagram per repository and split (the most grounded, then the one with the most arrows), since a repository's prompt is the same for each of its diagrams and several answers to one prompt teach and score nothing.
# Changed by: Claude Code
# Date: 2026-12-26
def one_per_repo(kept: list[dict[str, Any]], dropped: list[dict[str, Any]],
                 stats: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    best: dict[tuple[str, str], dict[str, Any]] = {}
    for r in kept:
        key = (r["split"], r["repo"])
        rank = (r.get("grounded") or 0, r["target"].count("->"), -len(r["target"]))
        if key not in best or rank > best[key][0]:
            best[key] = (rank, r)
    chosen = {id(v[1]) for v in best.values()}
    stay = [r for r in kept if id(r) in chosen]
    for r in kept:
        if id(r) not in chosen:
            r["drop_reasons"] = ["same_repo_other_view"]
            stats["drop_reason"][f'{r["split"]}:same_repo_other_view'] += 1
            stats["kept"][r["split"]] -= 1
            stats["dropped"][r["split"]] += 1
            dropped.append(r)
    return stay, dropped


# Input: kept (list[dict[str, Any]]), dropped (list[dict[str, Any]]), stats (dict[str, Any]), out (Path)
# Output: dict[str, Any]
# Processing: Write the kept, dropped and chat files per split and report.json into out; returns the report.
# Changed by: Claude Code
# Date: 2026-12-25
def write(kept: list[dict[str, Any]], dropped: list[dict[str, Any]], stats: dict[str, Any], out: Path) -> dict[str, Any]:
    out.mkdir(parents=True, exist_ok=True)
    for split in sorted({r["split"] for r in kept + dropped}):
        mine = [r for r in kept if r["split"] == split]
        with (out / f"{split}_kept.jsonl").open("w", encoding="utf-8") as f:
            f.writelines(json.dumps({k: v for k, v in r.items() if k != "messages"}) + "\n" for r in mine)
        with (out / f"{split}_dropped.jsonl").open("w", encoding="utf-8") as f:
            f.writelines(json.dumps({k: v for k, v in r.items() if k not in ("messages", "tree", "readme", "chart")}) + "\n"
                         for r in dropped if r["split"] == split)
        with (out / f"sft_{split}.jsonl").open("w", encoding="utf-8") as f:
            f.writelines(json.dumps({"repo": r["repo"], "diagram": r.get("diagram"), "messages": r["messages"]}) + "\n"
                         for r in mine)
    report = {k: (dict(sorted(v.items())) if isinstance(v, Counter) else v) for k, v in stats.items()}
    report["eval_dropped"] = [{"repo": r["repo"], "diagram": r.get("diagram"), "drop_reasons": r["drop_reasons"]}
                              for r in dropped if r["split"] == "eval"]
    report["leaks"] = [{"train": f'{r["repo"]}#{r.get("diagram")}', "eval": r["duplicate_of"]}
                       for r in dropped if "leak_eval_copy" in r["drop_reasons"]]
    (out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


# Input: argv (list[str] | None)
# Output: dict[str, Any]
# Processing: Command line: clean an examples file into --out (one diagram per repository unless --all-views; prompts from --prompts when given) and print the per-split summary.
# Changed by: Claude Code
# Date: 2026-12-26
def main(argv: list[str] | None = None) -> dict[str, Any]:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--input", type=Path, default=EXAMPLES)
    parser.add_argument("--split", choices=("train", "eval"), help="split for rows that do not carry one (chat files)")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--max-length", type=int, default=MAX_LENGTH)
    parser.add_argument("--prompts", type=Path,
                        help="folder with prepare.py's whiteboard_sft_{train,eval}.jsonl: their prompts (code links "
                             "included) replace the plain ones in the kept rows")
    parser.add_argument("--all-views", action="store_true",
                        help="keep every diagram of a repository (default: one per repository and split)")
    args = parser.parse_args(argv)
    kept, dropped, stats = clean(load(args.input, args.split), args.max_length)
    if not args.all_views:
        kept, dropped = one_per_repo(kept, dropped, stats)
    if args.prompts:
        prompts = {}
        for split in ("train", "eval"):
            path = args.prompts / f"whiteboard_sft_{split}.jsonl"
            for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
                row = json.loads(line)
                prompts[(row["repo"], row.get("diagram"))] = row["messages"][1]["content"]
        for r in kept:
            if (r["repo"], r.get("diagram")) in prompts:
                r["messages"][1]["content"] = prompts[(r["repo"], r.get("diagram"))]
    report = write(kept, dropped, stats, args.out)
    print(json.dumps({k: report[k] for k in ("splits", "kept", "dropped", "drop_reason")}, indent=1))
    return report


if __name__ == "__main__":
    main()
