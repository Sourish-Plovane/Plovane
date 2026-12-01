"""Teach the whiteboard model which of its own drawings are better (preference training, DPO).

Drawings are a matter of taste, so there is no single right answer to copy. Instead,
starting from a fine-tuned adapter, the model draws several versions of each training
project; the code checker (``ml.whiteboard_data.check``) scores each version against the
project's own code; and the best and worst versions become a pair the model learns to
tell apart. The reference the model is kept close to is the fine-tuned adapter it
started from, loaded a second time, so the result is still one adapter on the same
base model and serves exactly as before.

Runs on a rented GPU (``vast_run.py run --job whiteboard --prefer-from <release>``):

    python ml/training/prefer_whiteboard.py --model Qwen/Qwen2.5-Coder-14B-Instruct --adapter /root/adapter

Phases, each timed in ``metrics.json``: clone the projects at their pinned commits, draw
``--samples`` versions per training prompt, check them, build pairs, train, then answer
the held-out prompts (greedy, as the whiteboard does) and score them with both the
authors'-diagram scorer and the checker. Writes to ``ml/artifacts/whiteboard_lora/``:
``adapter/``, ``samples.jsonl``, ``predictions-<penalty>.jsonl`` and ``metrics.json``.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ml" / "training"))

from train_whiteboard_lora import OUT, answer_all, read_rows  # noqa: E402


# Input: answer (str)
# Output: str
# Processing: Tidy a generated answer the way the whiteboard does: blank and repeated lines dropped, at most 40 lines.
# Changed by: Claude Code
# Date: 2026-11-30
def tidy(answer: str) -> str:
    return "\n".join(list(dict.fromkeys(line.strip() for line in answer.splitlines() if line.strip()))[:40])


# Input: examples (list[dict]), workers (int)
# Output: dict[str, Path]
# Processing: Clean checkouts of every project the rows come from, at their pinned commits (several at once); projects that cannot be fetched are left out.
# Changed by: Claude Code
# Date: 2026-11-30
def clone_all(examples: list[dict], workers: int = 16) -> dict[str, Path]:
    from ml.whiteboard_data.evaluate import checkout

    first = {}
    for example in examples:
        first.setdefault(example["repo"], example)

    # Input: example (dict)
    # Output: tuple[str, Path | None]
    # Processing: One checkout; a failure is a missing project, not a stopped run.
    # Changed by: Claude Code
    # Date: 2026-11-30
    def one(example: dict) -> tuple[str, Path | None]:
        try:
            return example["repo"], checkout(example)
        except Exception:  # noqa: BLE001
            return example["repo"], None

    with ThreadPoolExecutor(workers) as pool:
        return {repo: root for repo, root in pool.map(one, first.values()) if root is not None}


# Input: model, tokenizer, rows (list[dict]), args (argparse.Namespace)
# Output: list[dict]
# Processing: Draw args.samples versions of each prompt (sampled, with the whiteboard's repetition penalty), args.gen_batch prompts at a time, similar lengths together; stops after args.sample_minutes with what it has. The slow fallback when vLLM is not available.
# Changed by: Claude Code
# Date: 2026-12-01
def sample_all(model, tokenizer, rows: list[dict], args: argparse.Namespace) -> list[dict]:
    import torch

    prompts = [tokenizer.apply_chat_template(r["messages"][:2], tokenize=False, add_generation_prompt=True) for r in rows]
    order = sorted(range(len(rows)), key=lambda i: len(prompts[i]))
    drawn = []
    deadline = time.time() + args.sample_minutes * 60
    for start in range(0, len(order), args.gen_batch):
        if time.time() > deadline:
            print(f"sampling time budget used: going on with {len(drawn)} prompts", flush=True)
            break
        batch = order[start:start + args.gen_batch]
        inputs = tokenizer([prompts[i] for i in batch], return_tensors="pt", padding=True, truncation=True,
                           max_length=args.max_length).to(model.device)
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16, enabled=not args.smoke):
            output = model.generate(**inputs, max_new_tokens=40 if args.smoke else 700, do_sample=True,
                                    temperature=args.temperature, top_p=0.95, repetition_penalty=1.1,
                                    num_return_sequences=args.samples, pad_token_id=tokenizer.pad_token_id)
        width = inputs["input_ids"].shape[1]
        for n, row_index in enumerate(batch):
            answers = [tidy(tokenizer.decode(output[n * args.samples + k][width:], skip_special_tokens=True))
                       for k in range(args.samples)]
            drawn.append({"row": row_index, "answers": answers})
        print(f"sampled {len(drawn)}/{len(rows)} prompts", flush=True)
    return drawn


# Input: rows (list[dict]), drawn (list[dict]), roots (dict[str, Path])
# Output: list[dict]
# Processing: Check every drawn version against its project's code (each project read once) and keep the scores beside the answers.
# Changed by: Claude Code
# Date: 2026-11-30
def check_all(rows: list[dict], drawn: list[dict], roots: dict[str, Path]) -> list[dict]:
    from ml.whiteboard_data.check import check, facts

    by_repo: dict[str, list[dict]] = {}
    for item in drawn:
        by_repo.setdefault(rows[item["row"]]["repo"], []).append(item)
    checked = []
    for repo, items in by_repo.items():
        if repo not in roots:
            continue
        known = facts(roots[repo])
        for item in items:
            row = rows[item["row"]]
            checks = [check(a, known) for a in item["answers"]]
            checked.append({"repo": repo, "diagram": row["diagram"], "messages": row["messages"][:2],
                            "answers": item["answers"], "scores": [c["score"] for c in checks]})
    return checked


# Input: checked (list[dict]), min_gap (float)
# Output: list[dict]
# Processing: One pair per prompt: its best-checked version as chosen, its worst as rejected, when they differ by at least min_gap.
# Changed by: Claude Code
# Date: 2026-11-30
def make_pairs(checked: list[dict], min_gap: float) -> list[dict]:
    pairs = []
    for item in checked:
        ranked = sorted(zip(item["scores"], item["answers"]), key=lambda pair: pair[0])
        (low, worst), (high, best) = ranked[0], ranked[-1]
        if high - low >= min_gap and best.strip() and best != worst:
            pairs.append({"prompt": item["messages"], "chosen": [{"role": "assistant", "content": best}],
                          "rejected": [{"role": "assistant", "content": worst}], "gap": round(high - low, 3)})
    return pairs


# Input: model (PeftModel), tokenizer, pairs (list[dict]), args (argparse.Namespace)
# Output: tuple[PeftModel, float]
# Processing: DPO on the pairs, within args.train_minutes: the "default" adapter learns, the "reference" copy of the starting adapter holds it close; save the learned adapter to OUT/adapter and return the model and its loss.
# Changed by: Claude Code
# Date: 2026-12-01
def prefer(model, tokenizer, pairs: list[dict], args: argparse.Namespace):
    from datasets import Dataset
    from transformers import TrainerCallback
    from trl import DPOConfig, DPOTrainer

    deadline = time.time() + args.train_minutes * 60

    # A slow run once lost everything to the box's time cap. Past the budget, training stops at the next
    # step; the adapter is saved and scored as it stands.
    class Budget(TrainerCallback):
        # Input: args, state, control (transformers TrainerCallback arguments)
        # Output: TrainerControl
        # Processing: Stop training once the time budget is spent.
        # Changed by: Claude Code
        # Date: 2026-12-01
        def on_step_end(self, _args, state, control, **kwargs):
            if time.time() > deadline:
                print(f"training time budget used at step {state.global_step}: stopping", flush=True)
                control.should_training_stop = True
            return control

    trainer = DPOTrainer(
        model=model,
        processing_class=tokenizer,
        train_dataset=Dataset.from_list([{k: p[k] for k in ("prompt", "chosen", "rejected")} for p in pairs]),
        args=DPOConfig(output_dir=str(OUT / "checkpoints"), beta=args.beta, learning_rate=args.lr,
                       num_train_epochs=args.epochs, per_device_train_batch_size=1,
                       gradient_accumulation_steps=args.accumulate, max_length=args.max_length,
                       max_prompt_length=args.max_length - 800, bf16=not args.smoke, gradient_checkpointing=not args.smoke,
                       logging_steps=1 if args.smoke else 5, save_strategy="no", report_to=[],
                       lr_scheduler_type="cosine", warmup_ratio=0.1, max_steps=2 if args.smoke else -1,
                       use_cpu=args.smoke, model_adapter_name="default", ref_adapter_name="reference"),
    )
    trainer.add_callback(Budget())
    result = trainer.train()
    trainer.model.save_pretrained(OUT / "adapter", selected_adapters=["default"])
    tokenizer.save_pretrained(OUT / "adapter")
    trainer.model.config.use_cache = True
    return trainer.model, round(result.training_loss, 4)


# Input: predictions (list[dict]), roots (dict[str, Path])
# Output: dict[str, float]
# Processing: The checker's mean scores for held-out answers, over the projects that could be fetched.
# Changed by: Claude Code
# Date: 2026-11-30
def check_predictions(predictions: list[dict], roots: dict[str, Path]) -> dict[str, float]:
    from ml.whiteboard_data.check import check, facts, mean

    results, cache = [], {}
    for p in predictions:
        if p["repo"] in roots:
            cache.setdefault(p["repo"], facts(roots[p["repo"]]))
            results.append(check(p["answer"], cache[p["repo"]]))
    return {**mean(results), "answers": len(results)}


# Input: argv (list[str] | None)
# Output: int
# Processing: Clone, sample (or read versions vLLM drew), check, pair, train with DPO, then score the held-out answers both ways and save adapter, samples, predictions and metrics.
# Changed by: Claude Code
# Date: 2026-12-01
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="Qwen/Qwen2.5-Coder-14B-Instruct")
    parser.add_argument("--adapter", required=True, help="the fine-tuned adapter to start from (a directory)")
    parser.add_argument("--samples", type=int, default=4, help="versions drawn per training prompt")
    parser.add_argument("--temperature", type=float, default=0.9)
    parser.add_argument("--gen-batch", type=int, default=8, help="training prompts sampled at once")
    parser.add_argument("--samples-file", default=None,
                        help="versions already drawn (sample_whiteboard_vllm.py); without it they are drawn here, slowly")
    parser.add_argument("--sample-minutes", type=float, default=45, help="time budget for drawing here")
    parser.add_argument("--min-gap", type=float, default=0.08, help="smallest checker gap between best and worst to make a pair")
    parser.add_argument("--beta", type=float, default=0.1)
    parser.add_argument("--lr", type=float, default=5e-6)
    parser.add_argument("--epochs", type=float, default=1)
    parser.add_argument("--train-minutes", type=float, default=75, help="time budget for training")
    parser.add_argument("--accumulate", type=int, default=8)
    parser.add_argument("--max-length", type=int, default=5120)
    parser.add_argument("--eval-batch", type=int, default=8)
    parser.add_argument("--limit-train", type=int, default=None, help="use only this many training prompts")
    parser.add_argument("--smoke", action="store_true", help="check the pipeline on a CPU: tiny model, few prompts, 2 steps")
    args = parser.parse_args(argv)

    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    from ml.whiteboard_data.harvest import EXAMPLES

    timings: dict[str, float] = {}
    clock = time.time()

    # Input: phase (str)
    # Output: None
    # Processing: Record how long the phase just finished took.
    # Changed by: Claude Code
    # Date: 2026-11-30
    def lap(phase: str) -> None:
        nonlocal clock
        timings[phase] = round(time.time() - clock, 1)
        clock = time.time()
        print(f"== {phase} done in {timings[phase]}s ==", flush=True)

    train_rows = read_rows(ROOT / "ml" / "data" / "whiteboard_sft_train.jsonl")
    eval_rows = read_rows(ROOT / "ml" / "data" / "whiteboard_sft_eval.jsonl")
    if args.limit_train:
        train_rows = train_rows[:args.limit_train]
    if args.smoke:
        eval_rows = eval_rows[:2]
    examples = read_rows(EXAMPLES)
    wanted = {r["repo"] for r in train_rows + eval_rows}
    roots = clone_all([e for e in examples if e["repo"] in wanted])
    charts = {(e["repo"], e["diagram"]): e["chart"] for e in examples}
    OUT.mkdir(parents=True, exist_ok=True)
    lap("clone")

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    tokenizer.padding_side = "left"
    load = {"dtype": torch.float32 if args.smoke else torch.bfloat16}
    if not args.smoke:
        load["device_map"] = "auto"
    base = AutoModelForCausalLM.from_pretrained(args.model, **load)
    model = PeftModel.from_pretrained(base, args.adapter, is_trainable=True)
    model.load_adapter(args.adapter, adapter_name="reference")
    model.set_adapter("default")
    model.eval()
    lap("load")

    if args.samples_file and Path(args.samples_file).is_file():
        rows = train_rows  # the file's row numbers index the (limited) training rows
        drawn = read_rows(Path(args.samples_file))
    else:
        rows = [r for r in train_rows if r["repo"] in roots]
        drawn = sample_all(model, tokenizer, rows, args)
    lap("sample")
    checked = check_all(rows, drawn, roots)
    with (OUT / "samples.jsonl").open("w", encoding="utf-8") as handle:
        for item in checked:
            handle.write(json.dumps({k: item[k] for k in ("repo", "diagram", "answers", "scores")}) + "\n")
    pairs = make_pairs(checked, args.min_gap)
    lap("check")
    if not pairs:
        print("no pairs: every version checked the same; nothing to learn", flush=True)
        return 1

    tokenizer.padding_side = "right"  # training pads on the right
    model.train()
    model, loss = prefer(model, tokenizer, pairs, args)
    lap("train")

    model.eval()
    tokenizer.padding_side = "left"
    predictions = answer_all(model, tokenizer, eval_rows, charts, penalty=1.1, args=args)
    keys = ("parts_recall", "parts_precision", "parts_f1", "arrow_recall", "bad_lines")
    held_out = {k: round(sum(p[k] for p in predictions) / len(predictions), 3) for k in keys} if predictions else {}
    held_out_check = check_predictions(predictions, roots)
    lap("score")

    flat = [s for item in checked for s in item["scores"]]
    metrics = {"model": args.model, "method": "dpo", "settings": vars(args), "train_prompts": len(checked),
               "projects_cloned": len(roots), "samples_checked": len(flat),
               "sample_check_mean": round(sum(flat) / len(flat), 3) if flat else None,
               "best_of_samples_mean": round(sum(max(i["scores"]) for i in checked) / len(checked), 3) if checked else None,
               "pairs": len(pairs), "pair_gap_mean": round(sum(p["gap"] for p in pairs) / len(pairs), 3),
               "train_loss": loss, "seconds": timings,
               "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
               "held_out": held_out, "held_out_check": held_out_check}
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n")
    print(json.dumps(metrics), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
