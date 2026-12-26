"""Draw several versions of each training prompt with vLLM, fast, for preference training.

Sampling with plain ``transformers`` took three hours for 472 prompts on an A100 and the
run timed out; vLLM batches the same work in minutes. It runs in its own virtual
environment on the box (its pinned libraries clash with the training ones), reads the
same prompts ``prefer_whiteboard.py`` uses, and writes one line per prompt:

    {"row": <index into the training rows>, "answers": [<version>, ...]}

    /root/vllm-env/bin/python ml/training/sample_whiteboard_vllm.py --model Qwen/Qwen2.5-Coder-14B-Instruct \\
        --adapter /root/adapter --limit 600 --out ml/artifacts/whiteboard_lora/samples_raw.jsonl

It also accepts the whole ``prefer_whiteboard.py`` flag list (``--limit-train``, ``--samples``,
``--temperature``, ``--seed``, ``--max-length``) and ignores the flags it has no use for, so the
box hands both scripts the same flags and they always draw and read the same prompts.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


# Input: answer (str)
# Output: str
# Processing: Tidy a generated answer the way the whiteboard does: blank and repeated lines dropped, at most 40 lines.
# Changed by: Claude Code
# Date: 2026-12-01
def tidy(answer: str) -> str:
    return "\n".join(list(dict.fromkeys(line.strip() for line in answer.splitlines() if line.strip()))[:40])


# Input: adapter (str)
# Output: int
# Processing: The LoRA rank the adapter was trained with (adapter_config.json), so vLLM is started with room for it; 16 when unreadable.
# Changed by: Claude Code
# Date: 2026-12-25
def adapter_rank(adapter: str) -> int:
    try:
        return int(json.loads((Path(adapter) / "adapter_config.json").read_text())["r"])
    except (OSError, KeyError, ValueError):
        return 16


# Input: argv (list[str] | None)
# Output: argparse.Namespace
# Processing: This script's flags; prefer_whiteboard.py's other flags are accepted and ignored, --limit-train counts as --limit.
# Changed by: Claude Code
# Date: 2026-12-25
def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", required=True)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--limit", "--limit-train", dest="limit", type=int, default=None)
    parser.add_argument("--samples", type=int, default=4)
    parser.add_argument("--temperature", type=float, default=0.9)
    parser.add_argument("--max-length", type=int, default=5120)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", required=True)
    args, _ignored = parser.parse_known_args(argv)
    return args


# Input: argv (list[str] | None)
# Output: int
# Processing: Load the base model with the adapter in vLLM (eager, no CUDA graphs, LoRA rank read from the adapter, seeded), draw --samples versions of each of the first --limit training prompts (the whiteboard's repetition penalty, sampled), and write them out.
# Changed by: Claude Code
# Date: 2026-12-25
def main(argv: list[str] | None = None) -> int:
    args = parse(argv)

    from vllm import LLM, SamplingParams
    from vllm.lora.request import LoRARequest

    path = ROOT / "ml" / "data" / "whiteboard_sft_train.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = rows[:args.limit] if args.limit else rows
    # Eager mode: with LoRA on, capturing CUDA graphs took 78 s each (67 of them, 1.5 hours) on an A100;
    # batching alone is what makes vLLM fast here.
    llm = LLM(model=args.model, enable_lora=True, max_lora_rank=max(16, adapter_rank(args.adapter)),
              max_model_len=args.max_length + 800, gpu_memory_utilization=0.88, dtype="bfloat16",
              enforce_eager=True, seed=args.seed)
    tokenizer = llm.get_tokenizer()
    prompts = [tokenizer.apply_chat_template(r["messages"][:2], tokenize=False, add_generation_prompt=True) for r in rows]
    params = SamplingParams(n=args.samples, temperature=args.temperature, top_p=0.95, repetition_penalty=1.1,
                            max_tokens=700)
    outputs = llm.generate(prompts, params, lora_request=LoRARequest("whiteboard", 1, args.adapter))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        for index, result in enumerate(outputs):
            handle.write(json.dumps({"row": index, "answers": [tidy(c.text) for c in result.outputs]}) + "\n")
    print(f"sampled {len(outputs)} prompts x {args.samples} versions", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
