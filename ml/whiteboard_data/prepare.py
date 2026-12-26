"""Turn harvested examples into chat-format training data for a small whiteboard model.

The task the model learns: given a project's file tree and its README (with
diagrams removed), draw the architecture as Plovane ``/sketch`` lines, the
way the project's authors drew it. One example per diagram.

    python -m ml.whiteboard_data.prepare        # writes ml/data/whiteboard_sft_{train,eval}.jsonl
    python -m ml.whiteboard_data.prepare --code-edges --clones DIR --out DIR   # adds code links to every prompt

Each line is ``{"messages": [system, user, assistant], "repo", "diagram"}``,
the format Hugging Face TRL's SFTTrainer reads. Labels are cleaned of emoji
and markdown so the model learns plain names.

With ``--code-edges`` every prompt (train and eval alike) also gets a short summary of which folders
import which and which outside services the code uses (``ml.whiteboard_data.code_edges``), read from
the project's code at its pinned commit, never from the diagram. Off by default.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from backend.whiteboard.board_ai import DRAW_SYSTEM as SYSTEM, draw_prompt  # training prompt = inference prompt
from ml.whiteboard_data.harvest import EXAMPLES, ROOT

TRAIN = ROOT / "ml" / "data" / "whiteboard_sft_train.jsonl"
EVAL = ROOT / "ml" / "data" / "whiteboard_sft_eval.jsonl"
CACHES = [Path.home() / ".cache" / "plovane" / "whiteboard_repos"]
"""Checkouts made earlier (by the evaluation) that code links may reuse when they sit at the pinned commit."""
LINKS_HEADER = "Code links (read from the code's imports and config):"
ASK = "\n\nDraw the architecture."
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]")


# Input: text (str)
# Output: str
# Processing: A sketch line with every quoted label cleaned of emoji and stray spaces.
# Changed by: Claude Code
# Date: 2026-11-26
def plain(text: str) -> str:
    text = re.sub(r'"([^"]*)"', lambda m: '"' + " ".join(EMOJI.sub("", m.group(1)).split()) + '"', text)
    return " ".join(EMOJI.sub("", text).split())


# Input: example (dict[str, Any]), links (str)
# Output: str
# Processing: The user message for one project: its file tree (trimmed), README (diagrams removed, trimmed) and, when given, the code links summary just before the request.
# Changed by: Claude Code
# Date: 2026-12-25
def prompt_for(example: dict[str, Any], links: str = "") -> str:
    prompt = draw_prompt(example["repo"], example["tree"], example["readme"])
    if links and prompt.endswith(ASK):
        prompt = prompt[:-len(ASK)] + f"\n\n{LINKS_HEADER}\n{links}" + ASK
    return prompt


# Input: example (dict[str, Any]), clones (Path), cache (dict[str, str])
# Output: str
# Processing: The code links summary for an example's project at its pinned commit (from its code only, never its diagram), cached per repository and commit; empty when it cannot be checked out.
# Changed by: Claude Code
# Date: 2026-12-25
def links_for(example: dict[str, Any], clones: Path, cache: dict[str, str]) -> str:
    from ml.whiteboard_data import code_edges

    key = f"{example['repo']}@{example['commit']}"
    if key not in cache:
        root = code_edges.checkout(example["repo"], example["commit"], clones, CACHES)
        cache[key] = code_edges.summary(root) if root else ""
    return cache[key]


# Input: example (dict[str, Any])
# Output: str
# Processing: The answer the model should give: the authors' diagram as /sketch lines, with plain labels.
# Changed by: Claude Code
# Date: 2026-11-26
def answer_for(example: dict[str, Any]) -> str:
    return "\n".join(plain(line) for line in example["target"].splitlines() if plain(line))


# Input: argv (list[str] | None)
# Output: dict[str, int]
# Processing: Write the train and eval chat files from the harvested examples (with code links in every prompt when asked, read from --links where precomputed); returns how many of each.
# Changed by: Claude Code
# Date: 2026-12-26
def main(argv: list[str] | None = None) -> dict[str, int]:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--code-edges", action="store_true", help="add the code links summary to every prompt")
    parser.add_argument("--clones", type=Path, help="folder for the projects' checkouts (needed with --code-edges)")
    parser.add_argument("--out", type=Path, help="write whiteboard_sft_{train,eval}.jsonl here instead of ml/data")
    parser.add_argument("--links", type=Path,
                        help="precomputed code links (repo@commit -> summary, e.g. ml/whiteboard_data/code_links.json): "
                             "projects found there are not checked out")
    args = parser.parse_args(argv or [])
    if args.code_edges and not args.clones:
        parser.error("--code-edges needs --clones")
    train_path = args.out / TRAIN.name if args.out else TRAIN
    eval_path = args.out / EVAL.name if args.out else EVAL
    cache: dict[str, str] = {}
    cache_path = (args.out or train_path.parent) / "code_edges_cache.json"
    if args.code_edges:
        args.clones.mkdir(parents=True, exist_ok=True)
        cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
        if args.links:
            cache = {**json.loads(args.links.read_text(encoding="utf-8")), **cache}
    train_path.parent.mkdir(parents=True, exist_ok=True)
    counts = {"train": 0, "eval": 0}
    with train_path.open("w", encoding="utf-8") as train, eval_path.open("w", encoding="utf-8") as held:
        for line in EXAMPLES.read_text(encoding="utf-8").splitlines():
            example = json.loads(line)
            links = links_for(example, args.clones, cache) if args.code_edges else ""
            row = {"repo": example["repo"], "diagram": example["diagram"], "messages": [
                {"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt_for(example, links)},
                {"role": "assistant", "content": answer_for(example)}]}
            (held if example["split"] == "eval" else train).write(json.dumps(row) + "\n")
            counts[example["split"]] += 1
    if args.code_edges:
        cache_path.write_text(json.dumps(cache, indent=0, sort_keys=True), encoding="utf-8")
        counts["with_links"] = sum(bool(v) for v in cache.values())
    print(json.dumps(counts))
    return counts


if __name__ == "__main__":
    main(sys.argv[1:])
